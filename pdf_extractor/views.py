import json
import re
from pathlib import PurePosixPath

from django.http import HttpResponse, StreamingHttpResponse
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services.export import EXPORTERS
from .services.extractor import extract_fields
from .services.reader import read_pdf_content
from .services.template import learn_template
from .services.uploads import MAX_PDF_BYTES, collect_pdfs


def _parse_fields(raw_fields):
    if not raw_fields:
        return []
    parsed = json.loads(raw_fields)
    if not isinstance(parsed, list):
        raise ValueError("fields must be a JSON array.")
    fields_spec = []
    seen = set()
    for item in parsed:
        if isinstance(item, str):
            name = item.strip()
            example = ""
        elif isinstance(item, dict):
            raw_name = item.get("name", "")
            raw_example = item.get("example", "")
            if not isinstance(raw_name, str) or not isinstance(raw_example, str):
                raise ValueError("Each field name and example must be strings.")
            name = raw_name.strip()
            example = raw_example.strip()
        else:
            raise ValueError("Each field must be a string or an object with 'name' and optional 'example'.")
        if name and name not in seen:
            fields_spec.append({"name": name, "example": example})
            seen.add(name)
    return fields_spec


def _prepare_extract(request):
    uploaded_files = request.FILES.getlist("files")
    if not uploaded_files:
        return None, Response(
            {"error": "Please upload at least one PDF or ZIP file."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        fields_spec = _parse_fields(request.POST.get("fields", ""))
    except (json.JSONDecodeError, ValueError) as exc:
        return None, Response(
            {"error": f"Invalid fields list: {exc}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not fields_spec:
        return None, Response(
            {"error": "Please add at least one field to extract."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    errors = []
    sample_pages_words = None
    sample_file = request.FILES.get("sample_pdf")
    if sample_file is not None:
        sample_name = sample_file.name or "sample.pdf"
        if not sample_name.lower().endswith(".pdf"):
            return None, Response(
                {"error": "Sample file must be a PDF."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sample_bytes = sample_file.read(MAX_PDF_BYTES + 1)
        if len(sample_bytes) > MAX_PDF_BYTES:
            return None, Response(
                {"error": f"Sample PDF exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            _, _, sample_pages_words = read_pdf_content(sample_bytes)
        except Exception as exc:
            errors.append(f"Sample PDF ({sample_name}): {exc}")

    template_rules, template_info = learn_template(sample_pages_words, fields_spec)

    pdfs, upload_errors = collect_pdfs(uploaded_files)
    errors.extend(upload_errors)
    if not pdfs and errors:
        return None, Response({"error": " ".join(errors)}, status=status.HTTP_400_BAD_REQUEST)

    field_names = [spec["name"] for spec in fields_spec]
    columns = ["File", *field_names]
    return {
        "pdfs": pdfs,
        "field_names": field_names,
        "columns": columns,
        "template_rules": template_rules,
        "template_info": template_info,
        "errors": errors,
    }, None


@api_view(["POST"])
def extract_view(request):
    ctx, err_response = _prepare_extract(request)
    if err_response is not None:
        return err_response

    rows = []
    errors = list(ctx["errors"])
    for filename, pdf_bytes in ctx["pdfs"]:
        try:
            text, tables, pages_words = read_pdf_content(pdf_bytes)
            values = extract_fields(
                text,
                tables,
                ctx["field_names"],
                pages_words=pages_words,
                template_rules=ctx["template_rules"],
            )
            rows.append([filename, *values])
        except Exception as exc:
            errors.append(f"{filename}: {exc}")

    return Response(
        {
            "columns": ctx["columns"],
            "rows": rows,
            "errors": errors,
            "template_info": ctx["template_info"],
        }
    )


@api_view(["POST"])
def extract_stream_view(request):
    """Stream extraction progress as newline-delimited JSON (NDJSON)."""
    ctx, err_response = _prepare_extract(request)
    if err_response is not None:
        return err_response

    pdfs = ctx["pdfs"]
    total = len(pdfs)
    columns = ctx["columns"]
    field_names = ctx["field_names"]
    template_rules = ctx["template_rules"]
    template_info = ctx["template_info"]
    initial_errors = list(ctx["errors"])

    def event_stream():
        rows = []
        errors = list(initial_errors)
        yield (
            json.dumps(
                {
                    "type": "start",
                    "total": total,
                    "columns": columns,
                    "template_info": template_info,
                    "errors": initial_errors,
                }
            )
            + "\n"
        )

        for idx, (filename, pdf_bytes) in enumerate(pdfs, start=1):
            row = None
            err_msg = None
            try:
                text, tables, pages_words = read_pdf_content(pdf_bytes)
                values = extract_fields(
                    text,
                    tables,
                    field_names,
                    pages_words=pages_words,
                    template_rules=template_rules,
                )
                row = [filename, *values]
                rows.append(row)
            except Exception as exc:
                err_msg = f"{filename}: {exc}"
                errors.append(err_msg)

            event = {
                "type": "progress",
                "done": idx,
                "total": total,
                "current": filename,
            }
            if row is not None:
                event["row"] = row
            if err_msg is not None:
                event["error"] = err_msg
            yield json.dumps(event) + "\n"

        yield (
            json.dumps(
                {
                    "type": "complete",
                    "total": total,
                    "columns": columns,
                    "rows": rows,
                    "errors": errors,
                    "template_info": template_info,
                }
            )
            + "\n"
        )

    response = StreamingHttpResponse(event_stream(), content_type="application/x-ndjson")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def _sanitize_download_base(raw_name):
    if not raw_name or not isinstance(raw_name, str):
        return "details"
    stem = PurePosixPath(raw_name.replace("\\", "/")).stem.strip()
    safe = re.sub(r'[^A-Za-z0-9._ \-()]+', "_", stem).strip(" .")
    return safe[:120] or "details"


@api_view(["POST"])
def export_view(request, kind):
    exporter = EXPORTERS.get(kind.lower())
    if exporter is None:
        return Response({"error": f"Unsupported export format: {kind}"}, status=status.HTTP_400_BAD_REQUEST)

    columns = request.data.get("columns")
    rows = request.data.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return Response({"error": "Request body must include 'columns' and 'rows' lists."}, status=status.HTTP_400_BAD_REQUEST)

    if not columns:
        return Response({"error": "No columns provided to export."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        data, content_type, _ = exporter(columns, rows)
    except Exception as exc:
        return Response({"error": f"Export failed: {exc}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    base = _sanitize_download_base(request.data.get("filename"))
    download_name = f"{base}.{kind.lower()}"
    response = HttpResponse(data, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{download_name}"'
    return response

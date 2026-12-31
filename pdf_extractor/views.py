import json

from django.http import HttpResponse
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


@api_view(["POST"])
def extract_view(request):
    uploaded_files = request.FILES.getlist("files")
    if not uploaded_files:
        return Response({"error": "Please upload at least one PDF or ZIP file."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        fields_spec = _parse_fields(request.POST.get("fields", ""))
    except (json.JSONDecodeError, ValueError) as exc:
        return Response({"error": f"Invalid fields list: {exc}"}, status=status.HTTP_400_BAD_REQUEST)

    if not fields_spec:
        return Response({"error": "Please add at least one field to extract."}, status=status.HTTP_400_BAD_REQUEST)

    errors = []
    sample_pages_words = None
    sample_file = request.FILES.get("sample_pdf")
    if sample_file is not None:
        sample_name = sample_file.name or "sample.pdf"
        if not sample_name.lower().endswith(".pdf"):
            return Response({"error": "Sample file must be a PDF."}, status=status.HTTP_400_BAD_REQUEST)
        sample_bytes = sample_file.read(MAX_PDF_BYTES + 1)
        if len(sample_bytes) > MAX_PDF_BYTES:
            return Response(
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
        return Response({"error": " ".join(errors)}, status=status.HTTP_400_BAD_REQUEST)

    field_names = [spec["name"] for spec in fields_spec]
    columns = ["File", *field_names]
    rows = []

    for filename, pdf_bytes in pdfs:
        try:
            text, tables, pages_words = read_pdf_content(pdf_bytes)
            values = extract_fields(
                text,
                tables,
                field_names,
                pages_words=pages_words,
                template_rules=template_rules,
            )
            rows.append([filename, *values])
        except Exception as exc:
            errors.append(f"{filename}: {exc}")

    return Response(
        {
            "columns": columns,
            "rows": rows,
            "errors": errors,
            "template_info": template_info,
        }
    )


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
        data, content_type, filename = exporter(columns, rows)
    except Exception as exc:
        return Response({"error": f"Export failed: {exc}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    response = HttpResponse(data, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response

import io
import zipfile
from pathlib import PurePosixPath

MAX_PDFS_PER_ZIP = 400
MAX_PDF_FILES = 400
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = 500 * 1024 * 1024


def collect_pdfs(uploaded_files):
    """Expand uploaded PDF and ZIP files into a list of (filename, bytes) tuples."""
    pdfs = []
    errors = []
    total_zip_bytes = 0

    for uploaded in uploaded_files:
        raw_name = (uploaded.name or "upload").replace("\\", "/")
        base_name = PurePosixPath(raw_name).name
        lower = base_name.lower()

        if lower.endswith(".pdf"):
            if len(pdfs) >= MAX_PDF_FILES:
                errors.append(f"Skipped {base_name}: limit of {MAX_PDF_FILES} PDFs per upload exceeded.")
                continue
            if uploaded.size and uploaded.size > MAX_PDF_BYTES:
                errors.append(f"Skipped {base_name}: file exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB.")
                continue
            data = uploaded.read()
            if len(data) > MAX_PDF_BYTES:
                errors.append(f"Skipped {base_name}: file exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB.")
                continue
            pdfs.append((base_name, data))

        elif lower.endswith(".zip"):
            try:
                raw_zip = uploaded.read()
                with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
                    pdf_entries = []
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        entry_path = info.filename.replace("\\", "/")
                        if "__MACOSX/" in entry_path:
                            continue
                        entry_name = PurePosixPath(entry_path).name
                        if not entry_name or entry_name.startswith(".") or not entry_name.lower().endswith(".pdf"):
                            continue
                        pdf_entries.append((entry_name, info))

                    if len(pdf_entries) > MAX_PDFS_PER_ZIP:
                        errors.append(
                            f"Rejected {base_name}: contains {len(pdf_entries)} PDFs. "
                            f"Maximum allowed is {MAX_PDFS_PER_ZIP} PDFs per ZIP."
                        )
                        continue

                    for entry_name, info in pdf_entries:
                        if len(pdfs) >= MAX_PDF_FILES:
                            errors.append(f"Skipped {entry_name}: limit of {MAX_PDF_FILES} PDFs per upload exceeded.")
                            break
                        if info.file_size > MAX_PDF_BYTES:
                            errors.append(f"Skipped {entry_name}: file exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB.")
                            continue
                        total_zip_bytes += info.file_size
                        if total_zip_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                            errors.append(
                                f"Stopped reading {base_name}: uncompressed ZIP limit exceeded."
                            )
                            break
                        with zf.open(info) as f:
                            chunk = f.read(MAX_PDF_BYTES + 1)
                        if len(chunk) > MAX_PDF_BYTES:
                            errors.append(f"Skipped {entry_name}: file exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB.")
                            continue
                        pdfs.append((entry_name, chunk))
            except zipfile.BadZipFile:
                errors.append(f"Could not open {base_name}: invalid ZIP file.")
        else:
            errors.append(f"Skipped {base_name}: only PDF and ZIP files are supported.")

    return pdfs, errors

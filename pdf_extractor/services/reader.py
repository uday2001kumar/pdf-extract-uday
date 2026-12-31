import io

import pdfplumber
import pytesseract

MIN_TEXT_LENGTH = 20


def read_pdf_content(pdf_bytes):
    """Extract plain text, tables, and word coordinates from PDF bytes."""
    text_parts = []
    tables = []
    pages_words = []
    ocr_missing = False

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            page_text = (page.extract_text() or "").strip()
            page_tables = page.extract_tables() or []
            tables.extend(page_tables)

            if len(page_text) < MIN_TEXT_LENGTH:
                try:
                    image = page.to_image(resolution=200).original
                    ocr_text = (pytesseract.image_to_string(image) or "").strip()
                    if ocr_text:
                        page_text = ocr_text
                except pytesseract.TesseractNotFoundError:
                    ocr_missing = True
                pages_words.append([])
            else:
                pages_words.append(
                    page.extract_words(use_text_flow=False, keep_blank_chars=False) or []
                )

            if page_text:
                text_parts.append(page_text)

    full_text = "\n".join(text_parts)
    if not full_text.strip() and ocr_missing:
        raise RuntimeError(
            "Scanned PDF detected, but Tesseract OCR is not installed or not in PATH."
        )

    return full_text, tables, pages_words

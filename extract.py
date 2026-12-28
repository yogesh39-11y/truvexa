"""Phase 1: check an uploaded file and read its text."""
import io
import re
import zipfile
from collections import Counter

import pymupdf
import pytesseract
from docx import Document
from PIL import Image

MAX_MB = 10
MAX_PAGES = 50
MAX_OCR_PAGES = 15


class FileError(Exception):
    """A problem that we can explain to the user."""


def read_document(name, data):
    """Return a dict with the text of a PDF or DOCX file."""
    if not data:
        raise FileError("This file is empty.")
    if len(data) > MAX_MB * 1024 * 1024:
        raise FileError(f"This file is bigger than {MAX_MB} MB.")

    lower = name.lower()
    if lower.endswith(".pdf"):
        result = _read_pdf(data)
    elif lower.endswith(".docx"):
        result = _read_docx(data)
    else:
        raise FileError("Only PDF and DOCX files are allowed.")

    if not result["text"].strip():
        raise FileError("No readable text was found in this file.")
    return result


def _read_pdf(data):
    # Check the content, not only the file name
    if b"%PDF-" not in data[:1024]:
        raise FileError("This is not a real PDF file.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise FileError("This PDF is damaged and cannot be opened.")

    with doc:
        if doc.needs_pass:
            raise FileError("This PDF has a password. Remove it first.")
        if doc.page_count > MAX_PAGES:
            raise FileError(f"This PDF has more than {MAX_PAGES} pages.")

        pages, ocr_pages, skipped = [], [], []
        for number, page in enumerate(doc, start=1):
            text = page.get_text()
            # Very little text plus a picture means a scanned page
            if len(text.strip()) < 30 and page.get_images():
                if len(ocr_pages) < MAX_OCR_PAGES:
                    text = _ocr_page(page)
                    ocr_pages.append(number)
                else:
                    skipped.append(number)
            pages.append(text)

        return {
            "type": "PDF",
            "pages": doc.page_count,
            "ocr_pages": ocr_pages,
            "skipped_pages": skipped,
            "text": "\n".join(_remove_headers(pages)),
        }


def _remove_headers(pages):
    """Drop lines repeated at the top or bottom of many pages."""
    def key(line):
        return re.sub(r"\d+", "#", " ".join(line.split()))

    def edges(lines):
        filled = [i for i, line in enumerate(lines) if line.strip()]
        return set(filled[:3] + filled[-3:])

    split = [page.split("\n") for page in pages]
    counts = Counter()
    for lines in split:
        counts.update({key(lines[i]) for i in edges(lines)})
    needed = max(3, len(pages) // 2)
    repeated = {k for k, n in counts.items() if n >= needed}
    cleaned = []
    for lines in split:
        edge = edges(lines)
        cleaned.append("\n".join(
            line for i, line in enumerate(lines)
            if not (i in edge and key(line) in repeated)))
    return cleaned


def _ocr_page(page):
    picture = page.get_pixmap(dpi=250, colorspace=pymupdf.csGRAY)
    image = Image.open(io.BytesIO(picture.tobytes("png")))
    try:
        return pytesseract.image_to_string(image, lang="eng", timeout=60)
    except Exception:
        raise FileError("OCR failed on a scanned page. Try a clearer scan.")


def _read_docx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "word/document.xml" not in archive.namelist():
                raise FileError("This is not a real DOCX file.")
            if sum(i.file_size for i in archive.infolist()) > 100 * 1024 * 1024:
                raise FileError("This DOCX is too large when unpacked.")
        document = Document(io.BytesIO(data))
    except FileError:
        raise
    except Exception:
        raise FileError("This is not a real DOCX file, or it is damaged.")

    lines = []
    for block in document.iter_inner_content():
        if hasattr(block, "rows"):  # a table
            for row in block.rows:
                lines.append(" ".join(cell.text for cell in row.cells))
        else:  # a paragraph
            lines.append(block.text)

    return {
        "type": "DOCX",
        "pages": None,
        "ocr_pages": [],
        "skipped_pages": [],
        "text": "\n".join(lines),
    }

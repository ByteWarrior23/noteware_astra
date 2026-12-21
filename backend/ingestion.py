import logging
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

import numpy as np
import pdfplumber
import pymupdf as fitz
from docx import Document
from docx.table import Table
from PIL import Image, ImageOps

from config import settings

logger = logging.getLogger(__name__)
ocr_lock = Lock()
SUPPORTED = {"pdf", "docx", "doc", "md", "markdown", "txt", "csv", "tsv", "jpg", "jpeg", "png"}


class TextCleaner:
    MOJIBAKE_MAP = {
        "\u00e2\u20ac\u2122": "'",
        "\u00e2\u20ac\u02dc": "'",
        "\u00e2\u20ac\u0153": '"',
        "\u00e2\u20ac\u009d": '"',
        "\u00e2\u20ac\u2014": "—",
        "\u00e2\u20ac\u2013": "–",
        "\u00e2\u20ac\u00a6": "...",
        "\xa0": " ",
        "\u200b": "",
        "\ufeff": "",
    }

    PAGE_NUM_PATTERNS = [
        re.compile(r"^\s*page\s+\d+(\s+of\s+\d+)?\s*$", re.IGNORECASE),
        re.compile(r"^\s*-\s*\d+\s*-\s*$"),
        re.compile(r"^\s*\d+\s*/\s*\d+\s*$"),
    ]

    @classmethod
    def clean(cls, text: str) -> str:
        if not text:
            return ""
        for bad, good in cls.MOJIBAKE_MAP.items():
            if bad in text:
                text = text.replace(bad, good)

        text = unicodedata.normalize("NFKC", text)

        text = re.sub(r"([A-Za-z]{3,})-\n\s*([a-z]{3,})", r"\1\2", text)

        lines = [line.rstrip() for line in text.split("\n")]
        filtered_lines = [
            line for line in lines
            if not any(pattern.match(line.strip()) for pattern in cls.PAGE_NUM_PATTERNS)
        ]
        text = "\n".join(filtered_lines)

        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]{3,}", "  ", text)
        return text.strip()

    @classmethod
    def strip_recurring_headers_footers(cls, pages: list[dict]) -> list[dict]:
        if len(pages) < 3:
            return pages
        top_lines, bottom_lines = [], []
        for p in pages:
            lines = [l.strip() for l in p.get("text", "").split("\n") if l.strip()]
            if lines:
                top_lines.append(lines[0])
                if len(lines) > 1:
                    bottom_lines.append(lines[-1])


        recurring = set()
        for margin in (top_lines, bottom_lines):
            recurring.update(line for line, n in Counter(margin).items() if n >= max(3, len(pages) * .6))
        for page in pages:
            lines = page["text"].splitlines()
            if len(lines) >= 3:
                if lines[0].strip() in recurring:
                    lines.pop(0)
                if lines[-1].strip() in recurring:
                    lines.pop()
                page["text"] = "\n".join(lines).strip()
        return pages


def format_table_as_markdown(table: list[list[str | None]]) -> str:
    if not table or not table[0]:
        return ""
    cleaned_rows = []
    for row in table:
        cleaned_row = [str(c).strip().replace("\n", " ") if c is not None else "" for c in row]
        if any(cleaned_row):
            cleaned_rows.append(cleaned_row)
    if not cleaned_rows:
        return ""

    headers = cleaned_rows[0]
    md = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in cleaned_rows[1:]:
        if len(row) < len(headers):
            row.extend([""] * (len(headers) - len(row)))
        md.append("| " + " | ".join(row[:len(headers)]) + " |")
    return "\n".join(md)


@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr import RapidOCR
    return RapidOCR()


def warm_ocr():
    with ocr_lock:
        ocr_engine()


def read_image(image):
    if image.width * image.height > 32_000_000:
        raise ValueError("Image exceeds the 32 megapixel OCR limit.")
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    with ocr_lock:
        result = ocr_engine()(np.asarray(rgb)[:, :, ::-1].copy())
    return "\n".join(result.txts or [])


def pdf_text(page):
    # Keep the PDF's reading order. Sorting by vertical position separates subscripts.
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    lines = []
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            parts = []
            for index, span in enumerate(spans):
                text = span["text"]
                if index and re.fullmatch(r"[a-zA-Z0-9]{1,12}", text):
                    base = spans[index - 1]
                    offset = (span["origin"][1] - base["origin"][1]) / max(base["size"], 1)
                    if (re.fullmatch(r"[A-Za-z]", base["text"])
                            and span["size"] < .9 * base["size"] and .08 < offset < .6):
                        parts[-1] = f"${base['text']}_{{{text}}}$"
                        continue
                parts.append(text)
            lines.append("".join(parts))
    return "\n".join(lines).strip()


def may_have_table(page, text):
    if "\t" in text or text.count("|") >= 4:
        return True
    # Ignore filled slide backgrounds and banners. Look for actual grid lines.
    edges = 0
    for shape in page.get_cdrawings():
        left, top, right, bottom = shape["rect"]
        if shape["type"] == "f" and min(right - left, bottom - top) > 2:
            continue
        for item in shape["items"]:
            if item[0] == "l":
                edges += 1
            elif item[0] == "re":
                edges += 4
            if edges >= 6:
                return True
    return False


def parse_pdf(path):
    pages = []
    with fitz.open(path) as doc, pdfplumber.open(path) as plumber:
        if doc.needs_pass:
            raise ValueError("Unlock the PDF before uploading it.")
        if len(doc) > settings.MAX_PAGES_LIMIT:
            raise ValueError(f"PDF exceeds {settings.MAX_PAGES_LIMIT} pages. Split it first.")
        for number, page in enumerate(doc, 1):
            text = pdf_text(page)
            kind = "prose"
            if len(text) < 60 and (page.get_images() or not text or page.get_drawings()):
                scale = min(3, 3000 / max(page.rect.width, page.rect.height, 1))
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB)
                scanned = read_image(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
                if len(scanned.strip()) > len(text):
                    text, kind = scanned, "scanned_ocr"
            elif may_have_table(page, text):
                try:
                    pdf_page = plumber.pages[number - 1]
                    tables = [
                        table for table in pdf_page.find_tables()
                        if len(table.rows) > 1 and len(table.columns) > 1
                    ]
                    if tables:
                        outside = pdf_page
                        for table in tables:
                            outside = outside.outside_bbox(table.bbox, strict=False)
                        table_text = [format_table_as_markdown(t.extract()) for t in tables]
                        if any(table_text):
                            text = "\n\n".join([outside.extract_text() or "", *table_text])
                            kind = "table"
                except Exception:
                    logger.warning("Using plain PDF text on page %s after table extraction failed", number)
            pages.append(dict(page_number=number, text=text, content_type=kind))
    return pages


def word_text(path):
    with ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > 150_000_000:
            raise ValueError("Word document exceeds the expanded size limit.")
        if "word/document.xml" not in archive.namelist():
            raise ValueError("Expected a Word document.")
    blocks = []
    for block in Document(path).iter_inner_content():
        if isinstance(block, Table):
            blocks.append(format_table_as_markdown([[cell.text for cell in row.cells] for row in block.rows]))
        else:
            prefix = "## " if block.style and block.style.name.startswith("Heading") else ""
            blocks.append(prefix + block.text)
    return "\n\n".join(blocks)


def legacy_word_text(path):
    with tempfile.TemporaryDirectory() as folder:
        profile = (Path(folder) / "profile").as_uri()
        try:
            subprocess.run([settings.SOFFICE, f"-env:UserInstallation={profile}", "--headless",
                            "--convert-to", "docx", "--outdir", folder, str(path.resolve())],
                           timeout=60, check=True, capture_output=True)
        except FileNotFoundError as exc:
            raise RuntimeError("Legacy DOC needs LibreOffice. Configure SOFFICE or export to DOCX.") from exc
        except subprocess.SubprocessError as exc:
            raise ValueError("Legacy DOC conversion failed.") from exc
        converted = Path(folder) / (path.stem + ".docx")
        if not converted.exists():
            raise ValueError("Cannot convert this DOC file.")
        return word_text(converted)


def detect_type(path):
    ext = path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError("Unsupported format. Choose a PDF, Word file, image, Markdown, CSV, TSV or text file.")
    with path.open("rb") as stream:
        header = stream.read(1024)
    if not header:
        raise ValueError("Empty file.")
    signatures = {b"%PDF-": "pdf", b"PK\x03\x04": "docx", b"\xd0\xcf\x11\xe0": "doc",
                  b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png"}
    actual = next((kind for magic, kind in signatures.items() if header.startswith(magic)), None)
    if not actual and ext in {"md", "markdown", "txt", "csv", "tsv"}:
        return ext
    expected = "jpg" if ext == "jpeg" else ext
    if actual != expected:
        raise ValueError("File contents do not match the extension.")
    return ext


def parse_document(path):
    path = Path(path)
    kind = detect_type(path)
    try:
        if kind == "pdf":
            pages = parse_pdf(path)
        else:
            if kind in {"jpg", "jpeg", "png"}:
                with Image.open(path) as image:
                    text = read_image(image)
            elif kind in {"doc", "docx"}:
                text = word_text(path) if kind == "docx" else legacy_word_text(path)
            else:
                data = path.read_bytes()
                text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
                if "\0" in text:
                    raise ValueError("Expected a text file, not binary content.")
            pages = [dict(page_number=1, text=text, content_type=kind)]
    except UnicodeError as exc:
        raise ValueError("Save the text file as UTF-8 or UTF-16.") from exc
    except (RuntimeError, ValueError):
        raise
    except Exception as exc:
        raise ValueError(f"Cannot read {kind.upper()} content.") from exc
    for page in pages:
        page["text"] = TextCleaner.clean(page["text"])
    pages = TextCleaner.strip_recurring_headers_footers(pages)
    if not any(page["text"] for page in pages):
        raise ValueError("No readable text was found, including after OCR.")
    return pages


HEADING_REGEX = re.compile(
    r"^(?:#{1,6}\s+.*|[0-9]{1,2}(?:\.[0-9]{1,2})*\s+[A-Z][A-Za-z0-9\s]{2,50}|[A-Z\s]{4,40})$",
    re.MULTILINE,
)


def windows(text, size, overlap=0):
    if not 0 <= overlap < size:
        raise ValueError("Chunk overlap must be smaller than the chunk size.")
    start = 0
    while start < len(text):
        end = start + size
        if end >= len(text):
            yield text[start:].strip()
            break
        lower = start + max(size // 2, overlap + 1)
        for boundary in ("\n\n", "\n", ". ", " "):
            pos = text.rfind(boundary, lower, end)
            if pos >= 0:
                end = pos + len(boundary)
                break
        yield text[start:end].strip()
        start = end - overlap
        if overlap:
            word = text.find(" ", start, end)
            if word >= 0:
                start = word + 1


def sections(text, heading):
    block = []
    for line in text.splitlines():
        if HEADING_REGEX.fullmatch(line.strip()):
            if block:
                yield heading, "\n".join(block).strip()
            heading = line.lstrip("# ").strip()[:250]
            block = []
        block.append(line)
    if block:
        yield heading, "\n".join(block).strip()


def create_parent_child_chunks(pages, document_id, filename, parent_size=settings.PARENT_CHUNK_SIZE,
                               child_size=settings.CHILD_CHUNK_SIZE, child_overlap=settings.CHILD_CHUNK_OVERLAP,
                               uploaded_at=""):
    children, parents = [], []
    heading = "Overview"
    for page in pages:
        for heading, section in sections(page["text"], heading):
            for parent in windows(section, parent_size):
                if not parent:
                    continue
                pid = f"{document_id}:p{len(parents)}"
                shared = dict(document_id=document_id, parent_id=pid, page_number=page["page_number"],
                              section_heading=heading, content_type=page.get("content_type", "prose"))
                parents.append(dict(shared, filename=filename, text=parent))
                for child in windows(parent, child_size, child_overlap):
                    if not child:
                        continue
                    cid = f"{document_id}:c{len(children)}"
                    meta = dict(shared, source_filename=filename, chunk_id=cid, uploaded_at=uploaded_at,
                                file_type=Path(filename).suffix[1:].lower())
                    children.append(dict(id=cid, text=child, parent_id=pid, metadata=meta))
    return children, parents

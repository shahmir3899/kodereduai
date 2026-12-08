"""A PDF paper -> a picture of each page, and the text of its English pages (docs/PAPER_IMPORT_IMPROVEMENTS.md, Part D)."""
import io
import re
import threading
from typing import Dict, List, Tuple

from .paper_docx_reader import DocxError

MAX_PAGES = 15
PAGE_SIDE = 2400  # pixels on a page's long side: about 200 dpi on A4, sharp enough to cut drawings from

MSG_BROKEN = 'This PDF could not be opened. Save or scan it again as a PDF and retry.'
MSG_LOCKED = 'This PDF is locked with a password. Save a copy without the password and upload that.'
MSG_TOO_LONG = f'This PDF has more than {MAX_PAGES} pages. Upload one paper at a time.'
MSG_NO_PAGES = 'This PDF has no pages.'

# PDFium must never be used by two threads at once, and papers are read in threads.
_PDFIUM = threading.Lock()
_ARABIC = re.compile('[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]')
_LATIN = re.compile('[A-Za-z]')


class PdfPaper:
    """``pages``: page number -> JPEG. ``lines``: the text of the pages that are in English."""

    def __init__(self):
        self.pages: Dict[int, bytes] = {}
        self.lines: List[str] = []

    @property
    def text(self) -> str:
        return '\n'.join(self.lines)


def is_pdf(data: bytes) -> bool:
    return b'%PDF-' in data[:1024]


def _open(data: bytes):
    import pypdfium2 as pdfium
    if not is_pdf(data):
        raise DocxError(MSG_BROKEN)
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise DocxError(MSG_LOCKED if 'password' in str(exc).lower() else MSG_BROKEN)
    count = len(document)
    if not 0 < count <= MAX_PAGES:
        document.close()
        raise DocxError(MSG_TOO_LONG if count else MSG_NO_PAGES)
    return document


def _lines(page) -> List[str]:
    textpage = page.get_textpage()
    try:
        return [line.strip() for line in textpage.get_text_bounded().splitlines() if line.strip()]
    finally:
        textpage.close()


def _is_english(lines: List[str]) -> bool:
    """Urdu comes out of a PDF with its letters broken apart and out of order, so such a page is read from its picture only."""
    text = ' '.join(lines)
    return bool(_LATIN.search(text)) and len(_ARABIC.findall(text)) * 20 < len(_LATIN.findall(text))


def first_page_lines(data: bytes) -> List[str]:
    """Checks the file can be read (raises DocxError) and gives its first page's text, [] for a scan."""
    import pypdfium2 as pdfium
    with _PDFIUM:
        document = _open(data)
        try:
            page = document[0]
            try:
                return _lines(page)
            finally:
                page.close()
        except pdfium.PdfiumError:
            raise DocxError(MSG_BROKEN)
        finally:
            document.close()


def page_facts(data: bytes) -> List[Tuple[str, float]]:
    """Each page's text, and the share of the page its biggest picture covers. Raises DocxError."""
    import pypdfium2 as pdfium
    from pypdfium2 import raw
    out = []
    with _PDFIUM:
        document = _open(data)
        try:
            for index in range(len(document)):
                page = document[index]
                try:
                    width, height = page.get_size()
                    picture = 0.0
                    for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
                        left, bottom, right, top = item.get_bounds()
                        picture = max(picture, (right - left) * (top - bottom) / max(width * height, 1))
                    out.append((' '.join(_lines(page)), picture))
                finally:
                    page.close()
        except pdfium.PdfiumError:
            raise DocxError(MSG_BROKEN)
        finally:
            document.close()
    return out


def read_pdf(data: bytes) -> PdfPaper:
    import pypdfium2 as pdfium
    paper = PdfPaper()
    with _PDFIUM:
        document = _open(data)
        try:
            for index in range(len(document)):
                page = document[index]
                try:
                    lines = _lines(page)
                    if _is_english(lines):
                        paper.lines += lines
                    bitmap = page.render(scale=PAGE_SIDE / max(*page.get_size(), 1))
                    try:
                        buffer = io.BytesIO()
                        bitmap.to_pil().convert('RGB').save(buffer, format='JPEG', quality=90)
                    finally:
                        bitmap.close()
                    paper.pages[index + 1] = buffer.getvalue()
                finally:
                    page.close()
        except pdfium.PdfiumError:
            raise DocxError(MSG_BROKEN)
        finally:
            document.close()
    return paper

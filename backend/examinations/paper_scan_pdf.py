"""A PDF paper -> blocks for the review screen: as for a Word file, but the AI reads pictures of the pages."""
from typing import Any, Dict, List, Optional

from .paper_docx_reader import DocxError, picture_jpeg
from .paper_pdf_reader import PdfPaper, read_pdf
from .paper_scan_blocks import BOX_SCALE, CROP_PAD, ScanError, _gemini_picture
from .paper_scan_docx import _WordPictures, ask_for_paper
from .paper_scan_parts import build_parts_prompt

SHOWN_SIDE = 1700  # what the AI sees; drawings are cut from the bigger picture
NOTE_PROOFREAD = 'Read from pictures of the pages: compare the wording, numbers and drawings with your PDF.'


class _PagePictures(_WordPictures):
    """``{"page": 2, "crop": [...]}`` is one drawing cut from page 2. Never a whole page."""

    def _photo(self):
        # Pages are the same size, which is all the caller (_picture_shape) needs.
        if self._image is None and not self._image_failed:
            self._bytes = self.word_pictures[min(self.word_pictures)]
            return super(_WordPictures, self)._photo()
        return self._image

    def _crop(self, box: Any) -> Optional[str]:
        return None  # a box without its page could be on any page

    def _word_picture(self, number: int) -> Optional[str]:
        return None

    def _drawing(self, number: int, box: Any) -> Optional[str]:
        try:
            ymin, xmin, ymax, xmax = (float(v) / BOX_SCALE for v in box)
        except (TypeError, ValueError):
            return None
        # As for a photo: tiny or most of the page is not one drawing.
        if ymax <= ymin or xmax <= xmin or not 0.0004 <= (ymax - ymin) * (xmax - xmin) <= 0.6:
            return None
        return super()._drawing(number, [v * BOX_SCALE for v in (ymin - CROP_PAD, xmin - CROP_PAD, ymax + CROP_PAD, xmax + CROP_PAD)])

    def resolve(self, value: Any) -> Any:
        if isinstance(value, dict) and (value.get('crop') or value.get('box')):
            page = value.get('page') or (1 if len(self.word_pictures) == 1 else None)
            value = {**value, 'pic': page}
        return super().resolve(value)


def build_content(paper: PdfPaper, context: Dict[str, Any]) -> List[Dict[str, Any]]:
    content = [{'text': build_parts_prompt(context, pdf_text=paper.text)}]
    for number in sorted(paper.pages):
        jpeg = picture_jpeg(paper.pages[number], SHOWN_SIDE)
        if jpeg:
            content += [{'text': f'Page {number}:'}, _gemini_picture(jpeg)]
    return content


def scan_pdf(data: bytes, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PDF bytes -> the same result as ``scan_docx``. Raises ScanError."""
    context = context or {}
    try:
        paper = read_pdf(data)
    except DocxError as exc:
        raise ScanError(str(exc))
    result = ask_for_paper(build_content(paper, context), paper, context, 'pdf',
                           lambda: _PagePictures(paper.pages, context.get('school_id')))
    result['notes'].insert(0, NOTE_PROOFREAD)
    return result

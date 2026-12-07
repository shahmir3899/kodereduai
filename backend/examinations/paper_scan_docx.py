"""A Word paper -> blocks for the review screen (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 1).

``paper_docx_reader`` takes the text and pictures out of the file, one Gemini call turns them into questions, and the
photo scan's own cleaning (``clean_result``) makes them safe. Marks are never left to the AI alone: they are also read
from the file by our own code, and a question where the two differ is flagged for the teacher.
"""
import difflib
import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings

from .paper_blocks.registry import LAYOUT_BLOCKS
from .paper_docx_reader import DocxError, picture_jpeg, printed_questions, read_docx
from .paper_ocr_processor import MSG_AI_BUSY
from .paper_scan_blocks import ScanError, _gemini_picture, _PictureResolver, _unwrap_math, _UploadBuffer, ask_gemini, clean_result
from .paper_scan_parts import SHAPE_PARTS, build_parts_prompt

logger = logging.getLogger(__name__)

# The model sees small copies, enough to tell a logo or a tick from a drawing in a question.
MAX_PICTURES_SHOWN = 40
SHOWN_SIDE, LARGE_SIDE, STORED_SIDE = 320, 1500, 1000
MSG_NO_QUESTIONS = 'No questions could be read from this Word file.'
MSG_FAILED = 'We could not read this Word file. Please try again.'


class _WordPictures(_PictureResolver):
    """``{"pic": 3}`` is the third picture in the file, saved once however often the paper uses it."""

    def __init__(self, pictures: Dict[int, bytes], school_id: Optional[int]):
        super().__init__('', school_id, b'')
        self.word_pictures = pictures
        self.stored: Dict[int, Optional[str]] = {}

    def _photo(self):
        return None

    def _store(self, jpeg: bytes) -> Optional[str]:
        from core.storage import SupabaseStorageService
        try:
            return SupabaseStorageService().upload_file(
                file=_UploadBuffer(jpeg), folder=f'papers/{self.school_id or 0}/figures', filename=f'fig_{uuid.uuid4().hex}.jpg')
        except Exception:
            # The question is still worth keeping; its picture shows as a box to replace.
            logger.warning('Could not store a Word picture', exc_info=True)
            return None

    def _word_picture(self, number: int) -> Optional[str]:
        if number not in self.stored:
            jpeg = picture_jpeg(self.word_pictures[number], STORED_SIDE)
            self.stored[number] = self._store(jpeg) if jpeg else None
            if self.stored[number]:
                self.crops += 1
        return self.stored[number]

    def resolve(self, value: Any) -> Any:
        number = value.get('pic') if isinstance(value, dict) else value
        if isinstance(number, str):
            found = re.fullmatch(r'\[?\s*(?:pic\s*)?(\d+)\s*\]?', number.strip(), re.I)
            number = int(found.group(1)) if found else None
        if isinstance(number, int) and not isinstance(number, bool) and number in self.word_pictures:
            url = self._word_picture(number)
            if url:
                return {'url': url}
        return super().resolve(value)


def _plain(text: Any) -> str:
    text = re.sub(r'<[^>]+>', ' ', str(text or ''))
    return ' '.join(re.sub(r'[\W_]+', ' ', text.lower()).split())


def _empty_question() -> Dict[str, Any]:
    return {'type': 'custom', 'data': {'parts': [{'id': uuid.uuid4().hex[:8], 'kind': 'writing', 'style': 'lines', 'lines': 2}]}}


def _line_title(text: str) -> str:
    """A printed question line without its marks, pictures and equation signs."""
    text = re.sub(r'\[pic \d+\]', '', text)
    text = re.sub(r'\s*[(\[][^()\[\]]*\d[^()\[\]]*[)\]]\s*$', '', text)
    return ' '.join(_unwrap_math(text).split())[:500]


def check_marks(blocks: List[Dict[str, Any]], printed: List[Dict[str, Any]]) -> List[str]:
    """Compare what the AI read with the question lines in the file. Sets ``flag`` on a question to look at (the review
    shows it; saving drops it), fills a mark or number the AI missed, and adds a question that was not read, with empty
    lines, so no marks go missing from the paper. Returns notes about those it could not place."""
    start = 0
    found: Dict[int, Dict[str, Any]] = {}
    for block in blocks:
        heading = block['type'] == 'section_heading'
        if block['type'] in LAYOUT_BLOCKS and not heading:
            continue
        title = _plain(block.get('title'))
        label = str(block.get('label') or '').lower().replace(' ', '')
        best, best_score = None, 0.0
        for index in range(start, len(printed)):
            words = _plain(printed[index]['text'])
            score = difflib.SequenceMatcher(None, title[:120], words[:120]).ratio() if title and words else 0.0
            # The line may carry a word bank or the marks after the title.
            if title and words.startswith(title):
                score = 0.95
            if label and printed[index]['label'] == label:
                score += 0.3
            if score > best_score:
                best, best_score = index, score
        if heading:
            # "Q14. Table: oral (2)" has nothing inside, so it was taken for a heading; it still carries marks.
            if best is None or best_score < 0.9 or printed[best]['marks'] is None:
                continue
            block.update(_empty_question())
        if best is not None and best_score >= 0.65:
            line = printed[best]
            found[best] = block
            start = best + 1
            block.setdefault('label', line['label'])
            if line['marks'] is not None:
                if block.get('marks') is None:
                    block['marks'] = line['marks']
                elif float(block['marks']) != line['marks']:
                    block['flag'] = f"Read as {block['marks']:g} marks, but the line in the file ends with {line['marks']:g}."
        if block.get('marks') is None:
            block['flag'] = 'No marks are printed for this question.'
    notes = []
    labels = {str(block.get('label') or '').lower().replace(' ', '') for block in blocks}
    for index, line in enumerate(printed):
        if index in found or line['marks'] is None:
            continue
        if line['label'] in labels:
            notes.append(f"Question {line['label']} in the file ({line['text'][:60].strip()}) may be missing: check it is in the list.")
            continue
        block = {'id': uuid.uuid4().hex[:12], 'title': _line_title(line['text']), 'label': line['label'], 'marks': line['marks'],
                 'flag': 'Only the first line and marks could be read: add the rest in the editor.', **_empty_question()}
        before = [i for i in found if i < index]
        at = next(i for i, b in enumerate(blocks) if b is found[max(before)]) + 1 if before else 0
        blocks.insert(at, block)
        found[index] = block
    return notes


def build_content(paper, context: Dict[str, Any]) -> List[Dict[str, Any]]:
    content = [{'text': build_parts_prompt(context, word_text=paper.text)}]
    for number in sorted(paper.pictures)[:MAX_PICTURES_SHOWN]:
        jpeg = picture_jpeg(paper.pictures[number], LARGE_SIDE if number in paper.large else SHOWN_SIDE)
        if jpeg:
            content += [{'text': f'[pic {number}]:'}, _gemini_picture(jpeg)]
    return content


def clean_reply(raw: Dict[str, Any], paper, resolver) -> Dict[str, Any]:
    result = clean_result(raw, resolver)
    if not result['blocks']:
        raise ScanError(MSG_NO_QUESTIONS)
    result['notes'] += check_marks(result['blocks'], printed_questions(paper.lines))
    return result


def scan_docx(data: bytes, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Word file bytes -> the same result as ``scan_page``. Raises ScanError. Gemini only: the Groq fallback's free plan
    cannot return a whole paper."""
    context = context or {}
    try:
        paper = read_docx(data)
    except DocxError as exc:
        raise ScanError(str(exc))
    try:
        raw = ask_gemini(build_content(paper, context), timeout=300)
    except requests.JSONDecodeError:
        raise ScanError(MSG_FAILED)
    except requests.RequestException:
        logger.exception('Word paper: request failed')
        raise ScanError(MSG_AI_BUSY)
    except (ValueError, KeyError, IndexError):
        logger.exception('Word paper: unreadable reply')
        raise ScanError(MSG_FAILED)
    if not isinstance(raw, dict):
        raise ScanError(MSG_FAILED)
    usage = raw.pop('_usage', None)
    if isinstance(context.get('raw_replies'), list):
        context['raw_replies'].append(json.loads(json.dumps(raw)))
    resolver = context.get('picture_resolver') or _WordPictures(paper.pictures, context.get('school_id'))
    result = clean_reply(raw, paper, resolver)
    result.update(source='docx', provider='gemini', model=getattr(settings, 'PAPER_SCAN_GEMINI_MODEL', ''),
                  shape=SHAPE_PARTS, usage=usage)
    return result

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

from .paper_blocks.registry import LAYOUT_BLOCKS, validate_block
from .paper_docx_reader import DocxError, cut_picture, picture_jpeg, printed_marks, printed_questions, read_docx
from .paper_ocr_processor import MSG_AI_BUSY, MSG_GENERIC_FAILURE
from .paper_scan_blocks import BOX_SCALE, MAX_CROPS_PER_PAGE, ScanError, _gemini_picture, _PictureResolver, _unwrap_math, _UploadBuffer, ask_gemini, clean_result
from .paper_scan_parts import SHAPE_PARTS, build_parts_prompt

logger = logging.getLogger(__name__)

# The model sees small copies, enough to tell a logo or a tick from a drawing in a question.
MAX_PICTURES_SHOWN = 40
SHOWN_SIDE, LARGE_SIDE, STORED_SIDE = 320, 1500, 1000
MSG_NO_QUESTIONS = 'No questions could be read from this file.'
MSG_FAILED = 'We could not read this file. Please try again.'


class _WordPictures(_PictureResolver):
    """``{"pic": 3}`` is the third picture in the file, saved once however often the paper uses it. With a "crop" it is one
    drawing inside that picture (a sheet of drawings, or a scan of whole questions)."""

    def __init__(self, pictures: Dict[int, bytes], school_id: Optional[int]):
        super().__init__('', school_id, b'')
        self.word_pictures = pictures
        self.stored: Dict[Any, Optional[str]] = {}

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

    def _drawing(self, number: int, box: Any) -> Optional[str]:
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            return None
        try:
            ymin, xmin, ymax, xmax = (min(max(float(v) / BOX_SCALE, 0.0), 1.0) for v in box)
        except (TypeError, ValueError):
            return None
        if ymax <= ymin or xmax <= xmin:
            return None
        key = (number, ymin, xmin, ymax, xmax)
        if key not in self.stored:
            if len(self.stored) >= MAX_CROPS_PER_PAGE * 4:
                return None
            cut = cut_picture(self.word_pictures[number], (xmin, ymin, 1 - xmax, 1 - ymax))
            jpeg = picture_jpeg(cut, STORED_SIDE) if cut else None
            self.stored[key] = self._store(jpeg) if jpeg else None
            if self.stored[key]:
                self.crops += 1
        return self.stored[key]

    def resolve(self, value: Any) -> Any:
        number = value.get('pic') if isinstance(value, dict) else value
        if isinstance(number, str):
            found = re.fullmatch(r'\[?\s*(?:pic\s*)?(\d+)\s*\]?', number.strip(), re.I)
            number = int(found.group(1)) if found else None
        if isinstance(number, int) and not isinstance(number, bool) and number in self.word_pictures:
            box = (value.get('crop') or value.get('box')) if isinstance(value, dict) else None
            url = self._drawing(number, box) or self._word_picture(number)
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


# Asked aloud, so the paper has only a line for it. "املاء" (dictation) is written, so it keeps its lines.
_ORAL = re.compile(r'\b(?:oral|viva|reading|recitation|poems?)\b|زبانی|ناظرہ|پڑھائی', re.I)
_DICTATION = re.compile(r'\b(?:dictation|spellings?)\b|املا', re.I)
_SECTION = re.compile(r'^\W*(?:section|part)\b|^\W*حصہ', re.I)


def _unwritten(title: Any) -> Dict[str, Any]:
    """What an unread question gets to write on: nothing (an unseen frame) when it is oral."""
    if _ORAL.search(str(title or '')) and not _DICTATION.search(str(title or '')):
        return {'type': 'custom', 'data': {'parts': [
            {'id': uuid.uuid4().hex[:8], 'kind': 'frame', 'style': 'none', 'height': 20, 'children': []}]}}
    return _empty_question()


def oral_questions(blocks: List[Dict[str, Any]], lines: List[str]) -> None:
    """A short oral, reading or dictation line with nothing inside was taken for a heading and lost its marks ("ناظرہ:
    زبانی (5)", "Q10. Book Reading + Poem"). One with questions under it is a real heading and stays."""
    for index, block in enumerate(blocks):
        title = str(block.get('title') or '')
        if block['type'] != 'section_heading' or len(title) > 80 or _SECTION.search(title):
            continue
        if not (_ORAL.search(title) or _DICTATION.search(title)):
            continue
        if index + 1 < len(blocks) and blocks[index + 1]['type'] not in LAYOUT_BLOCKS:
            continue
        block.update(_unwritten(title))
        for line in lines:
            # A text box is written "[box: ...]".
            text = re.sub(r'^\[box:\s*|\]$', '', line.strip())
            if _plain(title) and _plain(title) in _plain(text):
                found = printed_questions([text])
                if found:
                    block.setdefault('label', found[0]['label'])
                if printed_marks(text) is not None:
                    block['marks'] = printed_marks(text)
                break
        if block.get('marks') is None:
            block['flag'] = 'No marks are printed for this question.'


def fill_notes(blocks: List[Dict[str, Any]]) -> List[str]:
    """Questions with an empty part: they save, but the paper will not print until it is filled."""
    notes, number = [], 0
    for block in blocks:
        if block['type'] in LAYOUT_BLOCKS:
            continue
        number += 1
        to_fill: List[str] = []
        validate_block(block, to_fill)
        if to_fill:
            name = block.get('label') or number
            notes.append(f"Question {name} ({str(block.get('title') or '')[:60].strip()}) has an empty part: "
                         'fill it in the editor, or the paper will not print.')
    return notes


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
            block.update(_unwritten(title))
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
                 'flag': 'Only the first line and marks could be read: add the rest in the editor.', **_unwritten(line['text'])}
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
    oral_questions(result['blocks'], paper.lines)
    result['notes'] += fill_notes(result['blocks'])
    return result


def scan_docx(data: bytes, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Word file bytes -> the same result as ``scan_page``. Raises ScanError. Gemini only: the Groq fallback's free plan
    cannot return a whole paper."""
    context = context or {}
    try:
        paper = read_docx(data)
    except DocxError as exc:
        raise ScanError(str(exc))
    return ask_for_paper(build_content(paper, context), paper, context, 'docx',
                         lambda: _WordPictures(paper.pictures, context.get('school_id')))


def ask_for_paper(content: List[Dict[str, Any]], paper, context: Dict[str, Any], source: str, make_resolver) -> Dict[str, Any]:
    """One Gemini call for a whole file (Word or PDF) -> its cleaned result."""
    try:
        raw = ask_gemini(content, timeout=300)
    except ScanError as exc:
        # The photo scan's words for an unknown failure ("a clearer photo") make no sense for a file.
        raise ScanError(MSG_FAILED) if str(exc) == MSG_GENERIC_FAILURE else exc
    except requests.JSONDecodeError:
        raise ScanError(MSG_FAILED)
    except requests.RequestException:
        logger.exception('Uploaded paper: request failed')
        raise ScanError(MSG_AI_BUSY)
    except (ValueError, KeyError, IndexError):
        logger.exception('Uploaded paper: unreadable reply')
        raise ScanError(MSG_FAILED)
    if not isinstance(raw, dict):
        raise ScanError(MSG_FAILED)
    usage = raw.pop('_usage', None)
    if isinstance(context.get('raw_replies'), list):
        context['raw_replies'].append(json.loads(json.dumps(raw)))
    resolver = context.get('picture_resolver') or make_resolver()
    result = clean_reply(raw, paper, resolver)
    result.update(source=source, provider='gemini', model=getattr(settings, 'PAPER_SCAN_GEMINI_MODEL', ''),
                  shape=SHAPE_PARTS, usage=usage)
    return result

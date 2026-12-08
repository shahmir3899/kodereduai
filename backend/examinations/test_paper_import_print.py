"""Printing uploaded papers (docs/PAPER_IMPORT_IMPROVEMENTS.md, Part B)."""
import io
from unittest.mock import MagicMock

import pytest

from examinations import paper_scan_blocks as scan
from examinations import paper_scan_parts as sp
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.html_renderer import render_html
from examinations.paper_blocks.parts import normalize_parts, validate_parts_block
from examinations.paper_blocks.pictures import PictureStore
from examinations.paper_blocks.text_blocks import attempt_note
from examinations.paper_ocr_processor import MSG_AI_OFF


def _block(*parts, title='Write A to F.', **extra):
    return {'id': 'q', 'type': 'custom', 'title': title, 'marks': 5, 'data': {'parts': list(parts)}, **extra}


def _document(*blocks, direction='ltr', **header):
    return {'direction': direction, 'header': {'school_name': 'Focus School', **header}, 'blocks': list(blocks)}


def _word(document):
    from docx import Document
    out = render_docx(document, PictureStore())
    return Document(io.BytesIO(out if isinstance(out, bytes) else out.getvalue()))


def _grid():
    return {'id': 'g', 'kind': 'table', 'rows': 2, 'cols': 3}


class TestBlankGrid:
    def test_is_not_still_to_fill(self):
        to_fill = []
        assert validate_parts_block(_block(_grid()), to_fill) == [] and to_fill == []

    def test_prints_on_the_page_and_in_word(self):
        document = _document(_block(_grid()))
        html = render_html(document, PictureStore())
        table = html[html.index('class="ptable'):]
        assert table[:table.index('</table>')].count('<td') == 6
        assert any(len(t.rows) == 2 and len(t.columns) == 3 for t in _word(document).tables)

    def test_the_editor_gets_empty_cells(self):
        parts = normalize_parts([_grid()])
        assert [len(row) for row in parts[0]['cells']] == [3, 3]


@pytest.mark.parametrize('title, shown', [
    ('Answer the questions. Attempt any two.', False), ('Write any 2 of these.', False),
    ('کوئی سے دو سوالات کے جواب دیں۔', False), ('درج ذیل میں سے ۲ کے جواب دیں۔', False),
    ('Answer the questions.', True), ('Attempt any three.', True), ('Does anytwo matter?', True),
])
def test_the_attempt_note_is_not_said_twice(title, shown):
    block = _block({'id': 'l', 'kind': 'list', 'attempt': 2, 'template': [{'id': 't', 'kind': 'text'}],
                    'items': [{'t': {'text': x}} for x in 'abc']}, title=title)
    assert bool(attempt_note(block)) is shown


class TestInWords:
    def _clean(self, title, texts):
        block = _block({'id': 'l', 'kind': 'list', 'template': [{'id': 'b', 'kind': 'blanks'}],
                        'items': [{'b': {'text': t}} for t in texts]}, title=title)
        sp.widen_blanks(block)
        return block['data']['parts'][0]

    def test_gets_a_full_line(self):
        block = self._clean('Write in words.', ['35,159 = ____', '7,001 ____'])
        assert [p['kind'] for p in block['template']] == ['text', 'answer_line']
        assert [i['b']['text'] for i in block['items']] == ['35,159', '7,001']

    @pytest.mark.parametrize('title, texts', [('Fill in the blanks.', ['35 = ____']), ('Write in words.', ['The ____ is red.'])])
    def test_other_blanks_are_left_alone(self, title, texts):
        assert self._clean(title, texts)['template'][0]['kind'] == 'blanks'


class TestUrduHeading:
    DOC = dict(direction='rtl', exam_title='2nd Term Exam 2026-27 - Playgroup', subject='Urdu', class_name='Playgroup')

    def test_the_page_keeps_the_title_together(self):
        html = render_html(_document(**self.DOC), PictureStore())
        assert html.count('<bdi>2<sup>') == 1, html[html.index('<body'):][:600]

    def test_word_keeps_the_title_left_to_right(self):
        from docx.oxml.ns import qn
        doc = _word(_document(**self.DOC))
        cells = [p for t in doc.tables for c in t._cells for p in c.paragraphs]
        line = next(p for p in list(doc.paragraphs) + cells if p.text.startswith('2nd Term'))
        assert line._p.find('.//' + qn('w:bidi')) is None and line._p.find('.//' + qn('w:rtl')) is None


@pytest.mark.parametrize('status', [401, 402, 403])
def test_no_credit_is_not_blamed_on_the_photo(status):
    answer = MagicMock(ok=False, status_code=status, text='{}')
    answer.json.return_value = {'error': {'message': 'no credit'}}
    with pytest.raises(scan.ScanError, match=MSG_AI_OFF):
        scan._raise_for(answer, 'gemini')

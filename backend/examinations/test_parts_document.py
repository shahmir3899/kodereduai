"""Question Parts Phase 1: parts questions saved through the API, kept in the question bank, printed, and the
``paper-parts/`` list. Uses the shared seed_data school."""
import io
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from examinations.models import ExamPaper, PaperQuestion, QuestionType, Worksheet, WorksheetItem

PAPERS = '/api/examinations/exam-papers/'
SHEETS = '/api/examinations/worksheets/'
FIXTURES = Path(__file__).resolve().parents[2] / 'docs' / 'paper-contract' / 'parts-fixtures.json'


def _fixture(name):
    questions = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']
    return deepcopy(next(q['block'] for q in questions if q['id'] == name))


def _document(*blocks):
    return {'header': {}, 'blocks': [{'type': 'section_heading', 'title': 'Part A'}, *blocks]}


def _ctx(seed_data):
    return seed_data['tokens']['admin'], seed_data['SID_A']


@pytest.fixture
def paper(api, seed_data):
    response = api.post(f'{PAPERS}ensure-draft/', {
        'class_obj': seed_data['classes'][0].id, 'subject': seed_data['subjects'][0].id,
        'paper_title': 'Parts paper', 'duration_minutes': 60,
    }, *_ctx(seed_data))
    assert response.status_code == 201, response.content
    return ExamPaper.objects.get(id=response.json()['id'])


def _autosave(api, seed_data, paper, document):
    return api.post(f'{PAPERS}{paper.id}/autosave/', {'document': document}, *_ctx(seed_data))


@pytest.mark.django_db
def test_an_uploaded_paper_with_no_time_prints_none(api, seed_data, paper):
    document = _document(_fixture('TS01'))
    for hide, shown in ((False, True), (True, False)):
        document['header'] = {'hide_time': hide}
        assert _autosave(api, seed_data, paper, document).status_code == 200
        page = api.post(f'{PAPERS}{paper.id}/preview/', {'document': document}, *_ctx(seed_data)).content.decode()
        assert ('Time: ' in page) is shown and 'Total Marks' in page


@pytest.mark.django_db
class TestSaving:
    def test_parts_questions_are_saved_with_ids_and_counted_in_the_total(self, api, seed_data, paper):
        table = _fixture('TS03')
        del table['data']['parts'][0]['cells'][0][0]['parts'][0]['id']
        response = _autosave(api, seed_data, paper, _document(_fixture('TS01'), table))
        assert response.status_code == 200, response.content
        saved = response.json()['document']
        assert saved['blocks'][1]['design'] == 'mcq'
        assert saved['blocks'][2]['data']['parts'][0]['cells'][0][0]['parts'][0]['id']
        paper.refresh_from_db()
        assert paper.total_marks == Decimal('10')

    def test_each_numbered_part_of_a_text_design_is_one_bank_question(self, api, seed_data, paper):
        saved = _autosave(api, seed_data, paper, _document(_fixture('TS01'))).json()['document']
        links = PaperQuestion.objects.filter(exam_paper=paper).select_related('question').order_by('question_order')
        assert links.count() == 4
        first = links[0].question
        assert first.question_type == QuestionType.MCQ and first.correct_answer == 'C'
        assert first.option_c == 'Arabic' and 'Masjid' in first.question_text
        assert all(link.marks_override == Decimal('1') for link in links)
        items = saved['blocks'][1]['data']['parts'][0]['items']
        assert [i['question_id'] for i in items] == [link.question_id for link in links]

    def test_saving_again_keeps_the_same_bank_questions(self, api, seed_data, paper):
        saved = _autosave(api, seed_data, paper, _document(_fixture('TS01'))).json()['document']
        ids = sorted(PaperQuestion.objects.filter(exam_paper=paper).values_list('question_id', flat=True))
        saved['blocks'][1]['data']['parts'][0]['items'][0]['p2']['text'] = '<p>Masjid is an Arabic word?</p>'
        assert _autosave(api, seed_data, paper, saved).status_code == 200
        assert sorted(PaperQuestion.objects.filter(exam_paper=paper).values_list('question_id', flat=True)) == ids

    def test_other_parts_questions_are_one_bank_question_each(self, api, seed_data, paper):
        matching = _fixture('TS02')
        matching['design'] = 'matching'
        _autosave(api, seed_data, paper, _document(matching, _fixture('TS03')))
        questions = [link.question for link in PaperQuestion.objects.filter(exam_paper=paper).order_by('question_order')]
        assert [q.question_type for q in questions] == [QuestionType.MATCHING, QuestionType.ACTIVITY]
        assert questions[0].type_data['left_items'][0] == 'Muslims worship'
        assert {'left': 0, 'right': 2} in questions[0].type_data['pairs']
        assert questions[1].type_data['block']['data']['parts'][0]['kind'] == 'table'

    def test_a_part_still_to_fill_is_saved_but_not_put_in_the_bank(self, api, seed_data, paper):
        half = _fixture('TS01')
        half['data']['parts'][0]['items'][3] = {'p2': {'text': ''}}
        assert _autosave(api, seed_data, paper, _document(half)).status_code == 200
        assert PaperQuestion.objects.filter(exam_paper=paper).count() == 3
        response = api.get(f'{PAPERS}{paper.id}/print-html/', *_ctx(seed_data))
        assert response.status_code == 400
        assert response.json()['document'][0].startswith('Still to fill: Question 1')

    def test_a_broken_parts_question_is_refused(self, api, seed_data, paper):
        bad = _fixture('TS01')
        bad['data']['parts'][0]['template'].append({'id': 'x', 'kind': 'hologram'})
        response = _autosave(api, seed_data, paper, _document(bad))
        assert response.status_code == 400
        assert 'hologram' in json.dumps(response.json())


@pytest.mark.django_db
class TestPrinting:
    def test_page_word_key_and_preview(self, api, seed_data, paper):
        from docx import Document
        _autosave(api, seed_data, paper, _document(_fixture('TS01'), _fixture('TS03'), _fixture('TS04')))
        token, sid = _ctx(seed_data)
        html = api.get(f'{PAPERS}{paper.id}/print-html/', token, sid).content.decode()
        assert 'Q1: Choose the correct option.' in html and 'opts boxed' in html and '501' in html
        word = Document(io.BytesIO(api.get(f'{PAPERS}{paper.id}/generate-docx/', token, sid).content))
        assert 'Masjid is a word from:' in '\n'.join(p.text for p in word.paragraphs)
        key = api.get(f'{PAPERS}{paper.id}/print-html/?answer_key=1', token, sid).content.decode()
        assert 'all places of worship' in key and 'Row 1: 8' in key
        preview = api.post(f'{PAPERS}{paper.id}/preview/', {'document': _document(_fixture('TS06'))}, token, sid)
        assert preview.status_code == 200 and 'data-block="q6"' in preview.content.decode()


@pytest.mark.django_db
class TestWorksheets:
    def test_a_worksheet_takes_parts_questions_too(self, api, seed_data):
        response = api.post(f'{SHEETS}ensure-draft/', {'class_obj': seed_data['classes'][0].id,
                                                        'subject': seed_data['subjects'][0].id, 'title': 'Parts sheet'},
                            *_ctx(seed_data))
        worksheet = Worksheet.objects.get(id=response.json()['id'])
        block = _fixture('TS20')
        block['design'] = 'true_false'  # not a list of true_false parts: whole question, one bank question
        saved = api.post(f'{SHEETS}{worksheet.id}/autosave/', {'document': _document(_fixture('TS01'), block)},
                         *_ctx(seed_data))
        assert saved.status_code == 200, saved.content
        assert WorksheetItem.objects.filter(worksheet=worksheet).count() == 4 + 3
        html = api.get(f'{SHEETS}{worksheet.id}/print-html/', *_ctx(seed_data)).content.decode()
        assert 'Wash your hands after play.' in html


@pytest.mark.django_db
def test_the_parts_list_is_served(api, seed_data):
    body = api.get('/api/examinations/paper-parts/', seed_data['tokens']['teacher'], seed_data['SID_A']).json()
    assert body['version'] == 2
    assert {'list', 'table', 'options', 'writing'} <= {k['kind'] for k in body['kinds']}
    assert [g['id'] for g in body['groups']] == ['layout', 'content', 'answers', 'diagrams', 'puzzles']
    assert 'mcq' in {d['id'] for d in body['designs']}

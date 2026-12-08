"""Saving a paper must not cost several database round trips for every part (docs/PAPER_IMPORT_IMPROVEMENTS.md, C1)."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from examinations.models import ExamPaper, Question

PAPERS = '/api/examinations/exam-papers/'


def _paper(api, seed_data):
    ctx = seed_data['tokens']['admin'], seed_data['SID_A']
    response = api.post(f'{PAPERS}ensure-draft/', {
        'class_obj': seed_data['classes'][0].id, 'subject': seed_data['subjects'][0].id, 'paper_title': 'Speed', 'duration_minutes': 60,
    }, *ctx)
    return ExamPaper.objects.get(id=response.json()['id']), ctx


def _document(count):
    return {'header': {}, 'blocks': [{
        'id': 'q', 'type': 'custom', 'design': 'short_answer', 'title': 'Answer.', 'marks': count, 'data': {'parts': [{
            'id': 'l', 'kind': 'list', 'template': [{'id': 't', 'kind': 'text'}],
            'items': [{'t': {'text': f'Question number {n}?'}} for n in range(count)]}]}}]}


def _save(api, seed_data, paper, ctx, count):
    with CaptureQueriesContext(connection) as queries:
        response = api.post(f'{PAPERS}{paper.id}/autosave/', {'document': _document(count)}, *ctx)
    assert response.status_code == 200, response.content
    return queries.captured_queries


@pytest.mark.django_db
def test_queries_per_question(api, seed_data):
    few, many = (len(_save(api, seed_data, *_paper(api, seed_data), n)) for n in (2, 12))
    assert (many - few) / 10 <= 1  # the new question itself
    question = Question.objects.filter(question_text__contains='Question number').latest('id')
    assert any(question.embedding) and question.paper_use_count == 1
    link = question.paper_assignments.get()
    assert link.question_snapshot['question_text'] == question.question_text and link.question_order == 12


@pytest.mark.django_db
def test_saving_again_keeps_the_links(api, seed_data):
    paper, ctx = _paper(api, seed_data)
    _save(api, seed_data, paper, ctx, 3)
    paper.refresh_from_db()
    ids = list(paper.paper_questions.values_list('id', flat=True))
    response = api.post(f'{PAPERS}{paper.id}/autosave/', {'document': paper.document}, *ctx)
    assert response.status_code == 200 and len(response.json()['paper_questions']) == 3
    assert list(paper.paper_questions.values_list('id', flat=True)) == ids


@pytest.mark.django_db
def test_a_changed_text_gets_a_new_vector(seed_data):
    question = Question.objects.create(school=seed_data['school_a'], subject=seed_data['subjects'][0], question_text='cat')
    before = list(question.embedding)
    question.question_text = 'dog'
    question.save(update_fields=['question_text'])
    question.refresh_from_db()
    assert list(question.embedding) != before

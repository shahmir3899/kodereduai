"""Uploading and linking existing papers (docs/PAPER_IMPORT_IMPROVEMENTS.md, Part C)."""
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from examinations.models import Exam, ExamGroup, ExamPaper, ExamSubject, ExamType
from examinations.paper_docx_guess import guess_class, guess_subject, heading_of, plain

PAPERS = '/api/examinations/exam-papers/'
CLASSES = [(1, 'Playgroup'), (2, 'Class 1'), (3, 'Class 4'), (4, 'Nursery'), (4, 'Junior 1')]
SUBJECTS = [(1, 'English'), (2, 'English Grammar'), (3, 'Mathematics'), (4, 'General Knowledge'), (5, 'Urdu'), (6, 'Islamiat')]


@pytest.mark.parametrize('heading, class_id', [
    ('2nd Term Examination Paper: G.K Class: ONE', 2), ('1st Term Class: 4 Name', 3), ('Class IV', 3), ('4th Class', 3),
    ('Play Group', 1), ('Class: Junior 1', 4), ('جماعت: چہارم', 3), ('Term 1', None),
])
def test_the_class_is_found_in_the_heading(heading, class_id):
    assert guess_class([heading], CLASSES) == class_id


def test_two_classes_of_one_name_are_not_guessed():
    assert guess_class(['Class 1'], [(2, 'Class 1'), (9, 'Class 1')]) is None


@pytest.mark.parametrize('heading, name, subject_id', [
    ('Paper: MATHS', '', 3), ('Paper: G.K', '', 4), ('Subject: English', 'English Grammar', 2), ('مضمون: اردو', '', 5),
    ('مضمون: اسلامیات', '', 6), ('', 'class4_eng', 1), ('Drawing', '', None),
])
def test_the_subject_is_found(heading, name, subject_id):
    assert guess_subject([heading, name], SUBJECTS) == subject_id


def test_only_the_heading_is_read():
    assert plain(heading_of(['Class: Four', '<table>', 'Q1. Write about Class 1', 'Class 5'])) == 'class 4'


@pytest.fixture
def exam(seed_data):
    school, year = seed_data['school_a'], seed_data['academic_year']
    kind = ExamType.objects.create(school=school, name='Link term', weight=10)
    group = ExamGroup.objects.create(school=school, academic_year=year, exam_type=kind, name='Link term')
    exam = Exam.objects.create(school=school, academic_year=year, exam_type=kind, class_obj=seed_data['classes'][0],
                               name='Link term', exam_group=group)
    for subject in seed_data['subjects'][:2]:
        ExamSubject.objects.create(school=school, exam=exam, subject=subject, total_marks=50, passing_marks=20)
    return exam


def _ctx(seed_data, who='admin'):
    return seed_data['tokens'][who], seed_data['SID_A']


def _draft(api, seed_data, **extra):
    response = api.post(f'{PAPERS}ensure-draft/', {
        'class_obj': seed_data['classes'][0].id, 'subject': seed_data['subjects'][0].id, 'paper_title': 'Link me',
        'duration_minutes': 60, **extra}, *_ctx(seed_data))
    assert response.status_code in (200, 201), response.content
    return ExamPaper.objects.get(id=response.json()['id'])


QUESTION = {'header': {}, 'blocks': [{'id': 'q', 'type': 'custom', 'title': 'Draw.', 'marks': 45, 'data': {'parts': [
    {'id': 't', 'kind': 'text', 'text': '<p>Draw a tree.</p>'}]}}]}


@pytest.mark.django_db
class TestExamSubjectLink:
    def test_follows_the_exam_and_subject(self, api, seed_data, exam):
        paper = _draft(api, seed_data, exam=exam.id)
        assert paper.exam_subject.subject_id == seed_data['subjects'][0].id
        paper = _draft(api, seed_data, draft_id=paper.id, exam=exam.id, subject=seed_data['subjects'][1].id)
        assert paper.exam_subject.subject_id == seed_data['subjects'][1].id
        paper = _draft(api, seed_data, draft_id=paper.id, exam=None)
        assert paper.exam_subject is None

    def test_taking_the_subject_off_the_exam_keeps_the_paper(self, api, seed_data, exam):
        paper = _draft(api, seed_data, exam=exam.id)
        response = api.delete(f'/api/examinations/exam-subjects/{paper.exam_subject_id}/', *_ctx(seed_data))
        assert response.status_code == 204
        paper.refresh_from_db()
        assert paper.exam_subject is None and paper.exam_id == exam.id


@pytest.mark.django_db
class TestStatus:
    def _states(self, api, seed_data, **params):
        query = '&'.join(f'{k}={v}' for k, v in params.items())
        response = api.get(f'{PAPERS}exam-status/?{query}', *_ctx(seed_data))
        assert response.status_code == 200, response.content
        return {row['subject']: row for row in response.json()}

    def test_missing_empty_draft_and_ready(self, api, seed_data, exam):
        first, second = (s.id for s in seed_data['subjects'][:2])
        rows = self._states(api, seed_data, group=exam.exam_group_id)
        assert {r['state'] for r in rows.values()} == {'missing'} and set(rows) == {first, second}
        paper = _draft(api, seed_data, exam=exam.id)
        assert self._states(api, seed_data, for_exam=exam.id)[first]['state'] == 'empty'
        assert api.post(f'{PAPERS}{paper.id}/autosave/', {'document': QUESTION}, *_ctx(seed_data)).status_code == 200
        row = self._states(api, seed_data, for_exam=exam.id)[first]
        assert row['state'] == 'draft' and row['papers'][0]['id'] == paper.id
        ExamPaper.objects.filter(id=paper.id).update(status='READY')
        assert self._states(api, seed_data, for_exam=exam.id)[first]['state'] == 'ready'

    def test_another_schools_exam_shows_nothing(self, api, seed_data, exam):
        response = api.get(f'{PAPERS}exam-status/?for_exam={exam.id}', seed_data['tokens']['admin_b'], seed_data['SID_B'])
        assert response.status_code == 403 or response.json() == []

    def test_an_exam_is_needed(self, api, seed_data):
        assert api.get(f'{PAPERS}exam-status/', *_ctx(seed_data)).status_code == 400

    def test_the_list_tells_the_exams_total(self, api, seed_data, exam):
        paper = _draft(api, seed_data, exam=exam.id)
        ExamPaper.objects.filter(id=paper.id).update(exam_subject=None)  # linked before this was saved
        rows = api.get(f'{PAPERS}?search=Link me', *_ctx(seed_data)).json()['results']
        assert float(rows[0]['exam_total_marks']) == 50


@pytest.mark.django_db
def test_a_word_files_class_and_subject_are_guessed(seed_data):
    from docx import Document
    from rest_framework.test import APIClient
    from academics.models import ClassSubject
    class_obj, subject = seed_data['classes'][0], seed_data['subjects'][0]
    ClassSubject.objects.get_or_create(school=seed_data['school_a'], class_obj=class_obj, subject=subject)
    doc, out = Document(), io.BytesIO()
    doc.add_paragraph(f'Class: {class_obj.name}   Paper: {subject.name}')
    doc.add_paragraph('Q1. Write your name. (5)')
    doc.save(out)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {seed_data['tokens']['admin']}", HTTP_X_SCHOOL_ID=str(seed_data['SID_A']))
    response = client.post('/api/examinations/paper-uploads/inspect-docx/', {'file': SimpleUploadedFile('x.docx', out.getvalue())})
    assert response.status_code == 200, response.content
    assert response.json() == {'class_obj': class_obj.id, 'subject': subject.id}

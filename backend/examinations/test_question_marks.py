"""Marks per question (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 2)."""
import io
from decimal import Decimal

import openpyxl
import pytest

from examinations.models import ExamPaper, StudentMark
from examinations.test_marks_bulk_entry_batching import URL, exam  # noqa: F401  (the shared class and exam subject)

pytestmark = pytest.mark.django_db

ROWS = [{'key': 'a', 'label': '1', 'title': 'Blanks', 'max': 60}, {'key': 'b', 'label': '2(a)', 'title': 'Sums', 'max': 40}]


@pytest.fixture
def ctx(exam):  # noqa: F811
    subject = exam['exam_subject']
    subject.marking_scheme = ROWS
    subject.save()
    return exam


def scheme_url(ctx):
    return f"/api/examinations/exam-subjects/{ctx['exam_subject'].id}/marking-scheme/"


def enter(api, ctx, student=None, **fields):
    student = student or ctx['students'][0]
    payload = {'exam_subject_id': ctx['exam_subject'].id, 'marks': [{'student_id': student.id, **fields}]}
    response = api.post(URL, payload, ctx['tokens']['admin'], ctx['SID_A'])
    assert response.status_code == 200, response.content
    return response.json()


def mark(ctx):
    return StudentMark.objects.get(student=ctx['students'][0], exam_subject=ctx['exam_subject'])


class TestMarks:
    def test_the_total_is_added_up(self, api, ctx):
        enter(api, ctx, question_marks={'a': '50.5', 'b': 30})
        assert mark(ctx).marks_obtained == Decimal('80.5') and mark(ctx).question_marks == {'a': 50.5, 'b': 30}

    def test_zero_is_a_mark(self, api, ctx):
        enter(api, ctx, question_marks={'a': 0, 'b': 0})
        assert mark(ctx).marks_obtained == 0

    def test_a_half_filled_row_has_no_total_yet(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': ''})
        assert mark(ctx).marks_obtained is None and mark(ctx).question_marks == {'a': 50}

    def test_a_half_filled_row_keeps_the_total_it_had(self, api, ctx):
        enter(api, ctx, marks_obtained=77)
        enter(api, ctx, question_marks={'a': 50})
        assert mark(ctx).marks_obtained == 77

    def test_clearing_the_row_clears_the_total_that_came_from_it(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        enter(api, ctx, question_marks={'a': None, 'b': None})
        assert mark(ctx).marks_obtained is None and mark(ctx).question_marks is None

    def test_absent_clears_the_row(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        enter(api, ctx, question_marks={'a': 50, 'b': 30}, is_absent=True)
        assert mark(ctx).is_absent and mark(ctx).marks_obtained is None and mark(ctx).question_marks is None

    @pytest.mark.parametrize('marks, message', [
        ({'a': 61, 'b': 1}, 'Question 1: marks must be between 0 and 60'), ({'a': -1}, 'between'), ({'a': 'x'}, 'number'),
        ({'a': 'NaN'}, 'number'), ({'a': 2.125, 'b': 1}, 'Question 1: Use at most 2 decimals'), ({'z': 1}, 'changed'), ([1], 'could not be read'),
    ])
    def test_wrong_marks_are_refused(self, api, ctx, marks, message):
        body = enter(api, ctx, question_marks=marks)
        assert message in body['errors'][0]['error'] and not StudentMark.objects.filter(exam_subject=ctx['exam_subject']).exists()

    def test_decimals_are_kept_as_typed(self, api, ctx):
        enter(api, ctx, question_marks={'a': 2.1, 'b': 2.7})
        assert mark(ctx).question_marks == {'a': 2.1, 'b': 2.7} and str(mark(ctx).marks_obtained) == '4.80'
        enter(api, ctx, marks_obtained=2.25)
        assert str(mark(ctx).marks_obtained) == '2.25'
        for wrong, message in [(2.125, '2 decimals'), ('x', 'number')]:
            assert message in enter(api, ctx, marks_obtained=wrong)['errors'][0]['error']
        assert str(mark(ctx).marks_obtained) == '2.25'

    def test_refused_until_the_questions_add_up(self, api, ctx):
        ctx['exam_subject'].total_marks = 90
        ctx['exam_subject'].save()
        assert 'add up' in enter(api, ctx, question_marks={'a': 1, 'b': 1})['errors'][0]['error']

    def test_a_total_from_an_old_app(self, api, ctx):
        """The same total keeps the question marks; a different one removes them."""
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        enter(api, ctx, marks_obtained=80)
        assert mark(ctx).question_marks == {'a': 50, 'b': 30}
        enter(api, ctx, marks_obtained=81)
        assert mark(ctx).question_marks is None and mark(ctx).marks_obtained == 81

    def test_changing_one_mark_directly(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        url = f'/api/examinations/marks/{mark(ctx).id}/'
        api.patch(url, {'remarks': 'Good'}, ctx['tokens']['admin'], ctx['SID_A'])
        assert mark(ctx).question_marks and mark(ctx).remarks == 'Good'
        api.patch(url, {'marks_obtained': 10}, ctx['tokens']['admin'], ctx['SID_A'])
        assert mark(ctx).question_marks is None

    def test_the_result_shows_the_total(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        body = api.get(f"/api/examinations/exams/{ctx['exam_subject'].exam_id}/results/", ctx['tokens']['admin'], ctx['SID_A']).json()
        row = next(r for r in body['results'] if r['student_id'] == ctx['students'][0].id)
        assert float(row['marks'][0]['marks_obtained']) == 80


class TestScheme:
    def put(self, api, ctx, rows, who='admin', **extra):
        return api.post(scheme_url(ctx), {'rows': rows, **extra}, ctx['tokens'][who], ctx['SID_A'])

    def test_save_read_and_remove(self, api, ctx):
        body = self.put(api, ctx, [*ROWS, {'label': 'Oral', 'title': '', 'max': 5}]).json()
        assert [r['label'] for r in body['rows']] == ['1', '2(a)', 'Oral'] and body['rows'][2]['key'] and not body['ready']
        assert self.put(api, ctx, ROWS).json()['ready']
        assert api.delete(scheme_url(ctx), ctx['tokens']['admin'], ctx['SID_A']).json()['rows'] == []

    @pytest.mark.parametrize('rows', [[], [{'key': 'a', 'max': 0}], [{'key': 'a', 'max': 1}, {'key': 'a', 'max': 1}], 'x', [1]])
    def test_bad_rows_are_refused(self, api, ctx, rows):
        assert self.put(api, ctx, rows).status_code == 400

    def test_marks_already_given_are_safe(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50})
        assert 'cannot be removed' in self.put(api, ctx, ROWS[1:]).json()['detail']
        assert 'cannot be lower' in self.put(api, ctx, [{**ROWS[0], 'max': 49}, {**ROWS[1], 'max': 51}]).json()['detail']
        assert api.delete(scheme_url(ctx), ctx['tokens']['admin'], ctx['SID_A']).status_code == 400
        assert self.put(api, ctx, [{**ROWS[0], 'max': 50}, {**ROWS[1], 'max': 50}]).json()['highest'] == {'a': 50}

    def test_who_may(self, api, ctx):
        assert self.put(api, ctx, ROWS, who='teacher').status_code in (403, 404)
        assert self.put(api, ctx, ROWS, who='staff').status_code == 403
        assert api.get(scheme_url(ctx), ctx['tokens']['admin_b'], ctx['SID_B']).status_code == 404

    def test_the_subject_list_does_not_show_the_questions(self, api, ctx):
        body = api.get(f"/api/examinations/exam-subjects/?exam={ctx['exam_subject'].exam_id}", ctx['tokens']['admin'], ctx['SID_A']).json()
        assert body['results'][0]['has_marking_scheme'] is True and 'Blanks' not in str(body)


class TestPaper:
    @pytest.fixture
    def paper(self, exam):  # noqa: F811
        subject = exam['exam_subject']
        blocks = [
            {'id': 'h', 'type': 'section_heading', 'title': 'Part A'},
            {'id': 'x1', 'type': 'custom', 'title': 'Fill <b>in</b>', 'label': '2', 'marks': 60, 'data': {'parts': []}},
            {'id': 'x2', 'type': 'custom', 'title': 'Solve', 'marks': 40, 'data': {'parts': []}},
        ]
        return ExamPaper.objects.create(
            school=exam['school_a'], class_obj=subject.exam.class_obj, subject=subject.subject, exam=subject.exam,
            paper_title='P', document={'version': 1, 'blocks': blocks}, generated_by=exam['users']['admin'])

    def url(self, paper):
        return f'/api/examinations/exam-papers/{paper.id}/marking/'

    def test_questions_and_exams_then_save(self, api, exam, paper):  # noqa: F811
        body = api.get(self.url(paper), exam['tokens']['admin'], exam['SID_A']).json()
        assert [(r['key'], r['label'], r['title'], r['max']) for r in body['rows']] == [('x1', '2', 'Fill in', 60), ('x2', '2', 'Solve', 40)]
        target = exam['exam_subject']
        assert [t['exam_subject'] for t in body['targets']] == [target.id]
        saved = api.post(self.url(paper), {'rows': body['rows'], 'exam_subjects': [target.id]}, exam['tokens']['admin'], exam['SID_A'])
        assert saved.status_code == 200 and saved.json()['targets'][0]['ready']
        target.refresh_from_db()
        assert target.marking_paper_id == paper.id
        # A later edit of the paper does not touch the scheme.
        paper.document = {'version': 1, 'blocks': []}
        paper.save()
        paper.delete()
        target.refresh_from_db()
        assert len(target.marking_scheme) == 2 and target.marking_paper_id is None

    def test_refused(self, api, exam, paper):  # noqa: F811
        for data in ({'rows': ROWS, 'exam_subjects': []}, {'rows': ROWS, 'exam_subjects': [999999]}, {'rows': [], 'exam_subjects': [exam['exam_subject'].id]}):
            assert api.post(self.url(paper), data, exam['tokens']['admin'], exam['SID_A']).status_code == 400
        assert api.get(self.url(paper), exam['tokens']['teacher'], exam['SID_A']).status_code in (403, 404)


class TestTemplate:
    def sheet(self, api, ctx, **params):
        query = '&'.join(f'{k}={v}' for k, v in {'exam_subject_id': ctx['exam_subject'].id, **params}.items())
        response = api.get(f'/api/examinations/marks/download_template/?{query}', ctx['tokens']['admin'], ctx['SID_A'])
        assert response.status_code == 200, response.content[:300]
        return openpyxl.load_workbook(io.BytesIO(response.content)).active

    def test_totals_only(self, api, ctx):
        sheet = self.sheet(api, ctx)
        assert [c.value for c in sheet[4]][2:] == ['Student Name', 'Marks (out of 100.00)', 'Absent (Y/N)', 'Remarks']

    def test_by_question(self, api, ctx):
        enter(api, ctx, question_marks={'a': 50, 'b': 30})
        sheet = self.sheet(api, ctx, by_question=1)
        assert [c.value for c in sheet[4]][3:6] == ['Q1 (60)', 'Q2(a) (40)', 'Marks (out of 100.00)']
        assert (sheet['D3'].value, sheet['E3'].value) == ('question:a', 'question:b')
        row = next(r for r in sheet.iter_rows(min_row=5) if r[0].value == ctx['students'][0].id)
        assert (row[3].value, row[4].value) == (50, 30) and row[5].value.startswith('=IF(COUNT(D')

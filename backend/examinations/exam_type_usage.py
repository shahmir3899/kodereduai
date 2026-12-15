"""Which exams use an exam type, for the Exam Types page (docs/EXAM_TYPE_USAGE_PLAN.md)."""
from collections import Counter, defaultdict

from .models import Exam, ExamGroup, Question


def exams_by_type(type_ids):
    """{exam type id: [row]}, one row per exam as the Exams page shows it: a group is one, whatever its class count.

    Not filtered by school or is_active: whatever is left out here would still make the database refuse the delete,
    and the page would offer a delete that fails.
    """
    class_exams = defaultdict(list)
    for exam in Exam.objects.filter(exam_type_id__in=type_ids).values(
        'id', 'exam_type_id', 'exam_group_id', 'exam_group__name', 'name', 'is_active',
        'start_date', 'end_date', 'academic_year__name', 'academic_year__start_date',
    ):
        group_id = exam['exam_group_id']
        class_exams[(exam['exam_type_id'], group_id, None if group_id else exam['id'])].append(exam)

    found = defaultdict(list)
    for (type_id, group_id, _), exams in class_exams.items():
        active = [e for e in exams if e['is_active']]
        shown = active or exams
        found[type_id].append({
            'name': shown[0]['exam_group__name'] if group_id else shown[0]['name'],
            'academic_year_name': shown[0]['academic_year__name'],
            'start_date': min((e['start_date'] for e in shown if e['start_date']), default=None),
            'end_date': max((d for e in shown if (d := e['end_date'] or e['start_date'])), default=None),
            'class_count': len(shown),
            'is_group': bool(group_id),
            'removed': not active,
            '_year_start': shown[0]['academic_year__start_date'],
        })

    # A group whose class exams are gone is on no screen, but it still holds its type (RESTRICT).
    with_exams = {(type_id, group_id) for type_id, group_id, _ in class_exams}
    for group in ExamGroup.objects.filter(exam_type_id__in=type_ids).values(
        'id', 'exam_type_id', 'name', 'start_date', 'end_date', 'academic_year__name', 'academic_year__start_date',
    ):
        if (group['exam_type_id'], group['id']) in with_exams:
            continue
        found[group['exam_type_id']].append({
            'name': group['name'],
            'academic_year_name': group['academic_year__name'],
            'start_date': group['start_date'],
            'end_date': group['end_date'] or group['start_date'],
            'class_count': 0,
            'is_group': True,
            'removed': True,
            '_year_start': group['academic_year__start_date'],
        })
    return found


def usage_by_type(type_ids):
    """{exam type id: the `usage` object of the exam types list}. Three queries, however many types."""
    found = exams_by_type(type_ids)
    questions = Counter(Question.objects.filter(exam_type_id__in=type_ids).values_list('exam_type_id', flat=True))
    usage = {}
    for type_id in type_ids:
        rows = found.get(type_id, [])
        live = [r for r in rows if not r['removed']]
        usage[type_id] = {
            'exam_count': len(live),
            'year_count': len({r['academic_year_name'] for r in live}),
            'latest_date': max((r['end_date'] for r in live if r['end_date']), default=None),
            'removed_count': len(rows) - len(live),
            'question_count': questions[type_id],
            'can_delete': not rows,
        }
    return usage


def exams_of_type(type_id):
    """The exams of one type, newest year first, then newest exam first (undated ones last)."""
    rows = exams_by_type([type_id]).get(type_id, [])
    rows.sort(key=lambda r: r['name'])
    rows.sort(key=lambda r: (r['_year_start'], r['end_date'] is not None, r['end_date'] or r['_year_start']), reverse=True)
    return [{k: v for k, v in r.items() if not k.startswith('_')} for r in rows]

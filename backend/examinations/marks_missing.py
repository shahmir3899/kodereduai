"""Which marks an exam still needs before its results can be announced (docs/ANNOUNCE_RESULTS_AND_DECIMAL_MARKS_PLAN.md)."""
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from . import marking
from .models import StudentMark

# A longer list does not help anyone decide what to do next; the rest are only counted.
NAMES_SHOWN = 5


def expected_enrollments(exam):
    """Who must have a mark in every subject. The same people as ``enrolled_count`` in
    views._annotate_marks_completion: if the two ever differ, the list says "nothing missing" while Announce is off."""
    from academic_sessions.models import StudentEnrollment

    rows = StudentEnrollment.objects.filter(is_active=True)
    if exam.session_class_id:
        rows = rows.filter(session_class_id=exam.session_class_id)
    else:
        rows = rows.filter(
            school_id=exam.school_id, class_obj_id=exam.class_obj_id, academic_year_id=exam.academic_year_id)
    last_day = exam.end_date or exam.start_date
    if last_day:
        rows = rows.filter(Q(student__admission_date__isnull=True) | Q(student__admission_date__lte=last_day))
    return rows.select_related('student')


def _roll_order(enrollment):
    roll = str(enrollment.roll_number or '')
    return (not roll.isdigit(), int(roll) if roll.isdigit() else 0, roll, enrollment.student.name)


def missing_marks(exam, sections_for):
    """``sections_for(exam_subject)``: the sections whose students the reader may see, None for all; raises
    PermissionDenied for a subject that is not theirs, which is then left out."""
    enrollments = sorted(expected_enrollments(exam), key=_roll_order)
    marks = {}
    for mark in StudentMark.objects.filter(exam_subject__exam=exam, exam_subject__is_active=True).only(
        'exam_subject_id', 'student_id', 'marks_obtained', 'is_absent', 'question_marks',
    ):
        marks[mark.exam_subject_id, mark.student_id] = mark

    subjects, expected = [], 0
    for exam_subject in exam.exam_subjects.filter(is_active=True).select_related('subject', 'exam').order_by('subject__name'):
        try:
            sections = sections_for(exam_subject)
        except PermissionDenied:
            continue
        roster = [e for e in enrollments if sections is None or e.session_class_id in sections]
        expected += len(roster)
        scheme = exam_subject.marking_scheme if marking.is_ready(exam_subject) else []
        left = []
        for enrollment in roster:
            mark = marks.get((exam_subject.id, enrollment.student_id))
            if mark and (mark.marks_obtained is not None or mark.is_absent):
                continue
            given = len(mark.question_marks or {}) if mark else 0
            left.append({
                'id': enrollment.student_id,
                'name': enrollment.student.name,
                # 0: nothing entered at all. Otherwise the student only looks finished: a blank question is not a zero.
                'questions_blank': max(len(scheme) - given, 0) if given else 0,
            })
        if left:
            # Half-filled students first: they are the ones nobody thinks are missing.
            left.sort(key=lambda s: not s['questions_blank'])
            subjects.append({
                'exam_subject': exam_subject.id,
                'subject_name': exam_subject.subject.name,
                'missing_count': len(left),
                'students': left[:NAMES_SHOWN],
            })
    return {
        'exam': exam.id,
        'missing_count': sum(s['missing_count'] for s in subjects),
        'expected_count': expected,
        'subjects': subjects,
    }

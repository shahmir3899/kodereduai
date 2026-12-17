import io
import logging

import re
from datetime import date
from decimal import Decimal
from core.cache_utils import cached_api
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, DateField, Exists, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from pgvector.django import CosineDistance
from academic_sessions.calendar_rules import sections_by_class
from academic_sessions.roster import placement_roll
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.mixins import TenantQuerySetMixin, ensure_tenant_school_id
from core.permissions import ADMIN_ROLES, IsSchoolAdmin, IsSchoolAdminOrReadOnly, HasSchoolAccess, ModuleAccessMixin, CanManageStudentAssessments, CanViewExamResults, CanViewStudentData, get_effective_role, get_teacher_combined_scope
from core.class_scope import resolve_class_scope
from core.school_time import school_today
from core.ai_jobs import complete_ai_job, create_ai_job, fail_ai_job
from core.embeddings import generate_text_embedding
from lms.models import Tag, QuestionTag

from .models import (
    ExamType, ExamGroup, Exam, ExamSubject, StudentMark, GradeScale,
    Question, ExamPaper, PaperQuestion, StudentResponse, PaperUpload, PaperFeedback,
    StudentTermAssessment, Worksheet, WorksheetItem, StudentExamComment,
    ReportCardPromotion, ReportCardOverride,
)
from .serializers import (
    ExamTypeSerializer, ExamTypeCreateSerializer,
    ExamSerializer, ExamCreateSerializer,
    BulkTestRequestSerializer,
    ExamSubjectSerializer, ExamSubjectCreateSerializer,
    StudentMarkSerializer, StudentMarkCreateSerializer,
    StudentMarkBulkEntrySerializer,
    StudentResponseSerializer, StudentResponseBulkSubmitSerializer,
    GradeScaleSerializer, GradeScaleCreateSerializer,
    ExamGroupSerializer, ExamGroupCreateSerializer,
    ExamGroupWizardCreateSerializer, DateSheetUpdateSerializer,
    QuestionSerializer, QuestionCreateUpdateSerializer,
    ExamPaperSerializer, ExamPaperCreateUpdateSerializer,
    ExamPaperDraftEnsureSerializer, ExamPaperDraftAutosaveSerializer,
    PaperUploadSerializer, PaperUploadCreateSerializer,
    StudentTermAssessmentSerializer,
    PaperFeedbackSerializer, QuestionReviewSerializer,
    WorksheetSerializer, WorksheetDraftEnsureSerializer, WorksheetDraftAutosaveSerializer,
)
from .class_names import class_order, exam_class_key, exam_class_label, exam_class_labels, section_exam_target
from .tasks import recompute_question_stats
from .overall_result import calculate_overall_pass, subject_is_pass
from .exam_type_usage import exams_of_type, usage_by_type
from .exam_off_days import default_auto_off_days, preview_off_days, sync_exam_off_days
from .term_periods import attendance_summaries, report_attendance_window as _report_attendance_window

logger = logging.getLogger(__name__)

# Long edge of stored paper-page photos; matches the web uploader's 2000px.
PAPER_IMAGE_MAX_DIMENSION = 2000


def _resolve_school_id(request):
    school_id = ensure_tenant_school_id(request)
    if school_id:
        return school_id
    # If X-School-ID header was sent but rejected, don't fall back
    if request.headers.get('X-School-ID'):
        return None
    sid = (
        request.query_params.get('school_id')
        or request.data.get('school_id')
        or request.data.get('school')
    )
    if sid:
        return int(sid)
    if request.user.school_id:
        return request.user.school_id
    return None


def _annotate_marks_completion(qs):
    """Annotate an Exam queryset with `enrolled_count` and `marks_entered_count`,
    used by ExamSerializer to compute marks_entry_complete (gates Announce Results).

    Both use correlated Subqueries rather than joined Count()s: the queryset already
    carries a `subjects_count = Count('exam_subjects', ...)` annotation (see
    ExamViewSet.get_queryset / ExamGroupViewSet's exams_prefetch_qs), and stacking a
    second Count() over a different join (exam_subjects -> student_marks) on the same
    query would cross-multiply with that join and inflate both counts.

    - enrolled_count: actively-enrolled students in this exam's (school, class, year)
      who were admitted by the exam's last day. Assumes every enrolled student sits
      every subject of the exam (no per-subject roster), matching
      StudentMarkCreateSerializer._resolve_enrollment's lookup. Admission bound only:
      a student who left mid-exam can't have marks entered (see _departed_mark_errors),
      so counting them would block Announce Results for good.
    - marks_entered_count: StudentMark rows across this exam's active subjects that
      have a value (marks_obtained set, or explicitly marked absent) -- a row with
      neither means "not entered yet".
    """
    from academic_sessions.models import StudentEnrollment

    # No exam dates at all means no admission bound (the far-future fallback).
    exam_last_day = Coalesce(
        OuterRef('end_date'), OuterRef('start_date'), Value(date.max), output_field=DateField(),
    )
    admitted = Q(student__admission_date__isnull=True) | Q(student__admission_date__lte=exam_last_day)

    class_enrolled = StudentEnrollment.objects.filter(
        admitted,
        school_id=OuterRef('school_id'),
        class_obj_id=OuterRef('class_obj_id'),
        academic_year_id=OuterRef('academic_year_id'),
        is_active=True,
    ).order_by().values('class_obj_id').annotate(c=Count('id')).values('c')
    # A section exam expects marks only from its section's students.
    section_enrolled = StudentEnrollment.objects.filter(
        admitted,
        session_class_id=OuterRef('session_class_id'),
        is_active=True,
    ).order_by().values('session_class_id').annotate(c=Count('id')).values('c')
    enrolled_subquery = Case(
        When(session_class__isnull=True, then=Subquery(class_enrolled[:1], output_field=IntegerField())),
        default=Subquery(section_enrolled[:1], output_field=IntegerField()),
        output_field=IntegerField(),
    )

    # Count only marks of students in the expected roster above. Marks of a student who has
    # since left stay in the DB, and counting them showed "152 of 144 entered" on past exams
    # and could mark an exam complete while a current student still had no mark.
    nested_last_day = Coalesce(
        OuterRef(OuterRef('end_date')), OuterRef(OuterRef('start_date')), Value(date.max),
        output_field=DateField(),
    )
    nested_admitted = Q(student__admission_date__isnull=True) | Q(student__admission_date__lte=nested_last_day)
    in_class_roster = StudentEnrollment.objects.filter(
        nested_admitted,
        student_id=OuterRef('student_id'),
        school_id=OuterRef(OuterRef('school_id')),
        class_obj_id=OuterRef(OuterRef('class_obj_id')),
        academic_year_id=OuterRef(OuterRef('academic_year_id')),
        is_active=True,
    )
    in_section_roster = StudentEnrollment.objects.filter(
        nested_admitted,
        student_id=OuterRef('student_id'),
        session_class_id=OuterRef(OuterRef('session_class_id')),
        is_active=True,
    )

    def entered_by(roster):
        counted = StudentMark.objects.filter(
            Exists(roster),
            exam_subject__exam_id=OuterRef('pk'),
            exam_subject__is_active=True,
        ).filter(
            Q(marks_obtained__isnull=False) | Q(is_absent=True)
        ).order_by().values('exam_subject__exam_id').annotate(c=Count('id')).values('c')
        return Subquery(counted[:1], output_field=IntegerField())

    # Two counts, one picked per exam. Never join the rosters as "(no section AND in class) OR (section
    # AND in section)": the live PostgreSQL then kept the first exam's students for every later exam in
    # the list, so complete classes read "0 of 130" and Announce Results stayed off (2026-12-15: wrong
    # for 24 of 61 exams). One exam alone, and SQLite in the tests, gave the right answer.
    entered_subquery = Case(
        When(session_class__isnull=True, then=entered_by(in_class_roster)),
        default=entered_by(in_section_roster),
        output_field=IntegerField(),
    )

    return qs.annotate(
        enrolled_count=Coalesce(enrolled_subquery, 0),
        marks_entered_count=Coalesce(entered_subquery, 0),
    )


def _marks_entry_complete(exam):
    """True when every active exam-subject has marks entered (or absence noted)
    for every actively-enrolled student. Requires `exam` to come from a queryset
    that ran through _annotate_marks_completion (plus the `subjects_count`
    annotation) -- see ExamViewSet.get_queryset / ExamGroupViewSet.get_queryset.
    Same formula as ExamSerializer.get_marks_entry_complete; kept here too since
    announce_results/announce_results_all enforce it server-side, not just display it.
    """
    expected = getattr(exam, 'subjects_count', 0) * getattr(exam, 'enrolled_count', 0)
    return expected > 0 and getattr(exam, 'marks_entered_count', 0) >= expected


def _apply_teacher_exam_scope(qs, request, class_field='class_obj_id', subject_field=None):
    """Apply dual-layer teacher scope for exam-related querysets.
    Uses section-class scope when teacher has session assignments."""
    if get_effective_role(request) != 'TEACHER':
        return qs

    school_id = _resolve_school_id(request)
    scope = get_teacher_combined_scope(request, school_id=school_id)
    all_class_ids = scope['all_class_ids']
    full_class_ids = scope['full_class_ids']
    session_ids = scope.get('full_session_class_ids', set())

    # A section-only exam belongs to that section's teachers (class teacher or
    # subject teacher of the section); class-level scope alone let a 2-B
    # teacher see and mark a 2-A exam. Whole-class exams are unaffected.
    from academics.models import ClassSubject

    teacher_sections = set(session_ids) | set(
        ClassSubject.objects.filter(
            school_id=school_id, teacher__user=request.user, is_active=True, session_class__isnull=False,
        ).values_list('session_class_id', flat=True)
    )
    section_field = class_field[:-len('class_obj_id')] + 'session_class'
    qs = qs.filter(
        Q(**{f'{section_field}__isnull': True}) | Q(**{f'{section_field}_id__in': teacher_sections})
    )

    # For class-level entities (Exam), visibility is union of full class scope and subject assignment classes.
    if not subject_field:
        if all_class_ids:
            return qs.filter(**{f'{class_field}__in': all_class_ids})
        return qs.none()

    predicates = Q()

    if session_ids:
        # Section-scoped: teacher's class-teacher assignment is section-level
        # Access exams only for those specific master class IDs
        if full_class_ids:
            predicates |= Q(**{f'{class_field}__in': full_class_ids})
    elif full_class_ids:
        predicates |= Q(**{f'{class_field}__in': full_class_ids})

    for class_id, subject_ids in scope['class_subject_map'].items():
        if subject_ids:
            predicates |= Q(**{class_field: class_id, f'{subject_field}__in': list(subject_ids)})

    if not predicates:
        return qs.none()
    return qs.filter(predicates)


def _get_teacher_class_subject_map(request, school_id=None):
    """Return {class_id: set(subject_ids)} for teacher-assigned subject scope."""
    if get_effective_role(request) != 'TEACHER':
        return {}
    school_id = school_id or _resolve_school_id(request)
    scope = get_teacher_combined_scope(request, school_id=school_id)
    return scope.get('class_subject_map', {})


def _get_teacher_allowed_subject_ids(request, school_id=None):
    """Flatten teacher class-subject assignments into a subject ID set."""
    class_subject_map = _get_teacher_class_subject_map(request, school_id=school_id)
    allowed = set()
    for subject_ids in class_subject_map.values():
        allowed.update(subject_ids)
    return allowed


def _is_teacher_allowed_for_class_subject(request, class_id, subject_id, school_id=None):
    """Check strict teacher assignment for a class-subject pair."""
    if get_effective_role(request) != 'TEACHER':
        return True
    if class_id is None or subject_id is None:
        return False
    class_subject_map = _get_teacher_class_subject_map(request, school_id=school_id)
    try:
        class_id = int(class_id)
        subject_id = int(subject_id)
    except (TypeError, ValueError):
        return False
    return subject_id in class_subject_map.get(class_id, set())


def _is_teacher_class_teacher_for_class(request, class_id, school_id=None):
    """Check whether current teacher has class-teacher scope for this class."""
    if get_effective_role(request) != 'TEACHER':
        return False
    try:
        class_id = int(class_id)
    except (TypeError, ValueError):
        return False
    scope = get_teacher_combined_scope(request, school_id=school_id)
    return class_id in scope.get('full_class_ids', set())


def _assert_can_bulk_generate_comments(request, exam, school_id):
    """Bulk generation touches every subject on the exam, so (unlike per-subject
    edit/regenerate) a subject teacher isn't enough -- only the class teacher or
    an admin role may trigger it."""
    role = get_effective_role(request)
    allowed = role in ADMIN_ROLES or (
        role == 'TEACHER'
        and _is_teacher_class_teacher_for_class(request, exam.class_obj_id, school_id=school_id)
    )
    if not allowed:
        raise PermissionDenied('Only admins or the class teacher can generate comments for this exam.')


def _can_manage_exam_scope(request, class_id=None, subject_id=None, school_id=None):
    """Return True when role is allowed to write exam-related data (papers, marks, ...)
    scoped to a given (class, subject) pair.

    A teacher may manage a resource for (class, subject) either as the class's
    class-teacher (homeroom-style, covers every subject taught in that class)
    or as the subject teacher specifically assigned to that class-subject
    pairing -- the same dual-layer scope _apply_teacher_exam_scope already
    grants for read access. Generic across exam papers, marks entry, etc.;
    originally exam-paper-specific (previously only the class-teacher branch
    was checked, so any class-teacher could create/edit/autosave exam papers
    for subjects they don't teach in that class).
    """
    role = get_effective_role(request)
    if role in ADMIN_ROLES or role == 'MANAGER':
        return True
    if role != 'TEACHER':
        return False
    return (
        _is_teacher_class_teacher_for_class(request, class_id, school_id=school_id)
        or _is_teacher_allowed_for_class_subject(request, class_id, subject_id, school_id=school_id)
    )


def _marking_sections(request, exam_subject):
    """The sections whose students this person may mark for ``exam_subject``: None for all of them, or a set of
    session class ids. _can_manage_exam_scope works per class, so without this a subject teacher of 2-A could
    save marks for 2-B (a section exam) or for 2-B's students (a whole-class exam).
    """
    if get_effective_role(request) != 'TEACHER':
        return None
    from academic_sessions.models import SessionClass
    from academics.models import ClassSubject, ClassTeacherAssignment

    exam = exam_subject.exam
    # The exam's own year: sections are per year, and so are the teacher's assignments to them.
    mine = Q(school_id=exam.school_id, teacher__user=request.user, is_active=True, class_obj_id=exam.class_obj_id) & (
        Q(academic_year_id=exam.academic_year_id) | Q(academic_year__isnull=True)
    )
    sections = set(ClassTeacherAssignment.objects.filter(mine).values_list('session_class_id', flat=True)) | set(
        ClassSubject.objects.filter(mine, subject_id=exam_subject.subject_id).values_list('session_class_id', flat=True)
    )
    if not sections:
        # Allowed by another year's assignment: only for an exam that is not one section's.
        return set() if exam.session_class_id else None
    if None in sections:
        return None  # assigned to the whole class
    # A class that is not split: nothing to keep apart (its students may have no section on record).
    split = SessionClass.objects.filter(
        school_id=exam.school_id, academic_year_id=exam.academic_year_id, class_obj_id=exam.class_obj_id, is_active=True,
    ).count() > 1
    return sections if split else None


def _check_marking_scope(request, exam_subject, school_id):
    """Refuse anyone who may not enter marks for ``exam_subject``; returns _marking_sections()."""
    exam = exam_subject.exam
    if not _can_manage_exam_scope(
        request, class_id=exam.class_obj_id, subject_id=exam_subject.subject_id, school_id=school_id,
    ):
        raise PermissionDenied(
            'Only School Admin, Principal, or assigned class/subject teachers can enter marks for this exam subject.'
        )
    sections = _marking_sections(request, exam_subject)
    if sections is not None and exam.session_class_id and exam.session_class_id not in sections:
        raise PermissionDenied('You can only enter marks for the sections you teach.')
    return sections


def _students_in_sections(exam, sections, student_ids):
    """Which of ``student_ids`` are in ``sections`` (None: all of them) in the exam's year."""
    if sections is None:
        return set(student_ids)
    from academic_sessions.models import StudentEnrollment

    return set(StudentEnrollment.objects.filter(
        school_id=exam.school_id, academic_year_id=exam.academic_year_id,
        session_class_id__in=sections, student_id__in=student_ids,
    ).values_list('student_id', flat=True))


def _class_roster(school_id, class_obj_id, academic_year_id, as_of_date=None, session_class_id=None,
                  admitted_by_date=None):
    """Students to show for a given (class, academic year) -- shared by the exam
    results/class-summary endpoints and the single-student report card's
    classmate stats (rank, class average).

    Scoped via StudentEnrollment, matching the Students/Attendance pages --
    NOT the student's current class_obj/is_active snapshot, which drifts once
    a student is later promoted or graduates (a student who graduated last
    year would otherwise still show up on -- or worse, vanish from -- a card
    from years before that, depending on their current is_active state;
    enrollment is the source of truth for "who was in this class, this year").

    `as_of_date` (typically the exam's own date) applies month-precision for a
    withdrawn/transferred student via enrollment_covers_month(): still included
    for their departure month and every month before, excluded after. Omit it
    to fall back to a plain is_active check (whole-year, no month cutoff) --
    used when there's no meaningful date to anchor to.

    `session_class_id` narrows the roster to one section. Exams are keyed by
    master class, so without it two sections sharing a master class (e.g.
    "Class 2 - A"/"Class 2 - B") were ranked and averaged as one class.

    `admitted_by_date` (typically the exam's last day) leaves out students admitted
    after it: they could not have sat the exam, and as blank rows they dragged
    down the class average and ranks.

    Falls back to the current class roster when this (class, year) has no
    enrollment rows at all (legacy data predating StudentEnrollment).
    Returns (students, {student_id: that year's roll_number}).
    """
    students, roll_by_student = _class_roster_unbounded(
        school_id, class_obj_id, academic_year_id, as_of_date, session_class_id,
    )
    if admitted_by_date and students:
        from academic_sessions.leaving import not_yet_admitted

        early = not_yet_admitted(school_id, [s.id for s in students], admitted_by_date)
        if early:
            students = [s for s in students if s.id not in early]
            roll_by_student = {sid: roll for sid, roll in roll_by_student.items() if sid not in early}
    return students, roll_by_student


def _class_roster_unbounded(school_id, class_obj_id, academic_year_id, as_of_date, session_class_id):
    from students.models import Student
    from academic_sessions.roster import enrollments_in_scope

    enrollment_qs = enrollments_in_scope(
        school_id,
        academic_year_id=academic_year_id,
        session_class_id=session_class_id,
        class_obj_id=class_obj_id,
        year=as_of_date.year if as_of_date else None,
        month=as_of_date.month if as_of_date else None,
    )
    enrollments = list(enrollment_qs.select_related('student')) if enrollment_qs is not None else []

    if enrollments or session_class_id:
        # An empty section is an empty roster: the legacy fallback below is
        # master-class wide and would list every section's students.
        roll_by_student = {e.student_id: e.roll_number for e in enrollments}
        students = sorted((e.student for e in enrollments), key=lambda s: roll_by_student[s.id])
        return students, roll_by_student

    students = list(Student.objects.filter(
        school_id=school_id, class_obj_id=class_obj_id, is_active=True,
    ).order_by('roll_number'))
    return students, {s.id: s.roll_number for s in students}


def _exam_class_subjects(exam):
    """ClassSubject rows that define an exam's subjects.

    A section exam takes its section's subjects. A whole-class exam takes the
    class's subjects for the exam's year (every section's). The auto-fill used
    to filter by class_obj alone, mixing in other years' and, for split classes,
    every section's pairings (CLASS_SYSTEM_GUIDE.md issue 3).
    """
    from academics.models import ClassSubject

    qs = ClassSubject.objects.filter(school_id=exam.school_id, is_active=True).select_related('subject')
    if exam.session_class_id:
        return qs.filter(session_class_id=exam.session_class_id)
    return qs.filter(class_obj_id=exam.class_obj_id).filter(
        Q(academic_year_id=exam.academic_year_id) | Q(academic_year__isnull=True)
    )


def _exam_roster(school_id, exam, session_class_id=None, for_entry=False):
    """_class_roster() for an Exam's own (class, academic year), anchored to
    the exam's own date for month-precision withdrawn/transferred handling.
    A section exam is always its section's roster.

    Students who withdrew or transferred are held to day precision:
    - ``for_entry`` (marks entry, the Excel template): never listed, since marks
      can't be entered for them.
    - results/report cards: kept only if they left after the exam started
      and have marks recorded for it. Otherwise a student who left before
      the exam, or whose marks were never entered, sat in the results as a
      blank row that pulled down averages and ranks.
    """
    students, roll_by_student = _class_roster(
        school_id, exam.class_obj_id, exam.academic_year_id,
        as_of_date=exam.start_date or exam.end_date,
        session_class_id=exam.session_class_id or session_class_id,
        admitted_by_date=exam.end_date or exam.start_date,
    )
    from academic_sessions.leaving import departed_in_year

    departed = departed_in_year(school_id, [s.id for s in students], exam.academic_year_id)
    if not departed:
        return students, roll_by_student
    if for_entry:
        drop = set(departed)
    else:
        start = exam.start_date or exam.end_date
        with_marks = set(
            StudentMark.objects.filter(exam_subject__exam=exam, student_id__in=departed)
            .filter(Q(marks_obtained__isnull=False) | Q(is_absent=True))
            .values_list('student_id', flat=True)
        )
        drop = {
            sid for sid, (_status, left) in departed.items()
            if sid not in with_marks or (start and left and left <= start)
        }
    students = [s for s in students if s.id not in drop]
    return students, {sid: roll for sid, roll in roll_by_student.items() if sid not in drop}


def _departed_mark_errors(school_id, exam, student_ids):
    """{student_id: message} for students marks can't be saved for: they
    withdrew or transferred out during the exam's year, or were admitted after
    the exam's last day."""
    from academic_sessions.leaving import admitted_message, departed_in_year, departed_message, not_yet_admitted
    from students.models import Student

    departed = departed_in_year(school_id, student_ids, exam.academic_year_id)
    last_day = exam.end_date or exam.start_date
    early = {
        sid: adm for sid, adm in not_yet_admitted(school_id, student_ids, last_day).items() if sid not in departed
    }
    if not departed and not early:
        return {}
    names = dict(Student.objects.filter(id__in=[*departed, *early]).values_list('id', 'name'))
    errors = {
        sid: departed_message(names.get(sid, 'This student'), status, left)
        for sid, (status, left) in departed.items()
    }
    errors.update({
        sid: admitted_message(names.get(sid, 'This student'), adm, what='marks')
        for sid, adm in early.items()
    })
    return errors


def _exam_section_param(request, school_id, exam):
    """Validated `session_class_id` query param for an exam's results, or None.

    Exam has no section of its own yet, so the caller names one; it must be a
    section of this exam's master class in this exam's year.
    """
    if exam.session_class_id:
        return exam.session_class_id
    raw = request.query_params.get('session_class_id')
    if not raw:
        return None
    from academic_sessions.models import SessionClass

    try:
        section_id = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({'session_class_id': 'Must be an integer.'})
    if not SessionClass.objects.filter(
        id=section_id,
        school_id=school_id,
        academic_year_id=exam.academic_year_id,
        class_obj_id=exam.class_obj_id,
    ).exists():
        raise ValidationError({'session_class_id': "Not a section of this exam's class and year."})
    return section_id


def _short_academic_year_name(name):
    return re.sub(r'^academic\s+year\s*', '', name or '', flags=re.IGNORECASE).strip()


def _generate_bulk_test_name(subject_name, term_name=None, academic_year_name=None):
    name = f'Test - {subject_name}'
    if term_name and term_name.lower() not in name.lower():
        name += f' - {term_name}'
    year_short = _short_academic_year_name(academic_year_name)
    if year_short:
        name += f' {year_short}'
    return name


def _assert_bulk_test_role(request):
    role = get_effective_role(request)
    if role not in ADMIN_ROLES and role != 'TEACHER':
        raise PermissionDenied('You do not have permission to manage tests.')


def _build_bulk_test_plan(request, data):
    school_id = _resolve_school_id(request)
    if not school_id:
        raise ValidationError({'detail': 'No school context.'})

    _assert_bulk_test_role(request)

    from academic_sessions.models import AcademicYear, Term
    from academic_sessions.utils import resolve_class_display_name
    from academics.models import ClassSubject, Subject
    from students.models import Class

    academic_year = AcademicYear.objects.filter(
        school_id=school_id,
        id=data['academic_year'],
        is_active=True,
    ).only('id', 'name').first()
    if not academic_year:
        raise ValidationError({'academic_year': 'Academic year is invalid for the active school.'})

    term = None
    if data.get('term'):
        term = Term.objects.filter(
            school_id=school_id,
            academic_year_id=academic_year.id,
            id=data['term'],
        ).only('id', 'name').first()
        if not term:
            raise ValidationError({'term': 'Term is invalid for the selected academic year.'})

    exam_type = ExamType.objects.filter(
        school_id=school_id,
        id=data['exam_type'],
        is_active=True,
    ).only('id', 'name', 'is_test').first()
    if not exam_type:
        raise ValidationError({'exam_type': 'Exam type is invalid for the active school.'})

    class_obj = Class.objects.filter(
        school_id=school_id,
        id=data['class_obj'],
        is_active=True,
    ).only('id', 'name', 'section').first()
    if not class_obj:
        raise ValidationError({'class_obj': 'Class is invalid for the active school.'})

    # A section of a split class gets its own tests; without one (or from an older app) it is the whole class.
    section, section_only = None, False
    if data.get('session_class'):
        section, section_only = section_exam_target(school_id, academic_year.id, data['session_class'])
        if not section or section.class_obj_id != class_obj.id:
            raise ValidationError({'session_class': 'Section is invalid for this class and academic year.'})

    role = get_effective_role(request)
    teacher_scope = get_teacher_combined_scope(
        request,
        school_id=school_id,
        academic_year_id=academic_year.id,
    )
    if role == 'TEACHER' and class_obj.id not in teacher_scope['all_class_ids']:
        raise PermissionDenied('You do not have access to this class.')

    requested_subject_ids = [row['subject_id'] for row in data['tests']]
    subjects_by_id = {
        subject.id: subject
        for subject in Subject.objects.filter(
            school_id=school_id,
            id__in=requested_subject_ids,
            is_active=True,
        ).only('id', 'name', 'code')
    }

    class_subjects_qs = ClassSubject.objects.filter(
        school_id=school_id,
        class_obj_id=class_obj.id,
        subject_id__in=requested_subject_ids,
        is_active=True,
    ).filter(
        Q(academic_year_id=academic_year.id) | Q(academic_year__isnull=True)
    ).select_related('subject')

    if section_only:
        class_subjects_qs = class_subjects_qs.filter(session_class_id=section.id)
    if role == 'TEACHER':
        class_subjects_qs = class_subjects_qs.filter(teacher__user=request.user)

    assigned_subjects = {}
    for class_subject in class_subjects_qs.order_by('-academic_year_id', '-id'):
        assigned_subjects.setdefault(class_subject.subject_id, class_subject)

    existing_tests_qs = ExamSubject.objects.filter(
        school_id=school_id,
        subject_id__in=requested_subject_ids,
        is_active=True,
        exam__school_id=school_id,
        exam__academic_year_id=academic_year.id,
        exam__class_obj_id=class_obj.id,
        exam__exam_type_id=exam_type.id,
        exam__exam_group__isnull=True,
        exam__is_active=True,
    ).select_related('exam', 'subject')
    if term:
        existing_tests_qs = existing_tests_qs.filter(exam__term_id=term.id)
    else:
        existing_tests_qs = existing_tests_qs.filter(exam__term__isnull=True)

    if section_only:
        # A whole-class test covers this section too; a sibling section's does not.
        existing_tests_qs = existing_tests_qs.filter(
            Q(exam__session_class__isnull=True) | Q(exam__session_class_id=section.id))

    # A test is repeated in a term (monthly), so only one with the same name clashes.
    existing_by_subject = {}
    existing_by_name = {}
    for exam_subject in existing_tests_qs:
        existing_by_subject.setdefault(exam_subject.subject_id, exam_subject)
        existing_by_name.setdefault((exam_subject.subject_id, exam_subject.exam.name.strip().lower()), exam_subject)

    items = []
    for row in data['tests']:
        subject = subjects_by_id.get(row['subject_id'])
        class_subject = assigned_subjects.get(row['subject_id'])
        existing_exam_subject = existing_by_subject.get(row['subject_id'])

        if not subject:
            items.append({
                'subject_id': row['subject_id'],
                'subject_name': None,
                'subject_code': None,
                'name': row.get('name', '').strip(),
                'exam_date': row['exam_date'],
                'total_marks': row['total_marks'],
                'start_time': row.get('start_time'),
                'end_time': row.get('end_time'),
                'status': 'invalid',
                'reason': 'Subject is invalid for the active school.',
            })
            continue

        resolved_name = row.get('name', '').strip() or _generate_bulk_test_name(
            subject.name,
            term_name=term.name if term else None,
            academic_year_name=academic_year.name,
        )

        if not class_subject:
            reason = 'You are not assigned to this class-subject pair.' if role == 'TEACHER' else 'Subject is not assigned to the selected class.'
            items.append({
                'subject_id': subject.id,
                'subject_name': subject.name,
                'subject_code': subject.code,
                'name': resolved_name,
                'exam_date': row['exam_date'],
                'total_marks': row['total_marks'],
                'start_time': row.get('start_time'),
                'end_time': row.get('end_time'),
                'status': 'forbidden' if role == 'TEACHER' else 'invalid',
                'reason': reason,
            })
            continue

        if exam_type.is_test:
            existing_exam_subject = existing_by_name.get((subject.id, resolved_name.lower()))
        if existing_exam_subject:
            items.append({
                'subject_id': subject.id,
                'subject_name': subject.name,
                'subject_code': subject.code,
                'name': resolved_name,
                'exam_date': row['exam_date'],
                'total_marks': row['total_marks'],
                'start_time': row.get('start_time'),
                'end_time': row.get('end_time'),
                'status': 'conflict',
                'reason': f'Active test "{existing_exam_subject.exam.name}" already exists for this subject.'
                          + (' Give this one another name.' if exam_type.is_test else ''),
                'existing_exam_id': existing_exam_subject.exam_id,
            })
            continue

        items.append({
            'subject_id': subject.id,
            'subject_name': subject.name,
            'subject_code': subject.code,
            'name': resolved_name,
            'exam_date': row['exam_date'],
            'total_marks': row['total_marks'],
            'start_time': row.get('start_time'),
            'end_time': row.get('end_time'),
            'status': 'create',
            'reason': '',
        })

    counts = {
        'requested': len(items),
        'create': sum(1 for item in items if item['status'] == 'create'),
        'conflict': sum(1 for item in items if item['status'] == 'conflict'),
        'forbidden': sum(1 for item in items if item['status'] == 'forbidden'),
        'invalid': sum(1 for item in items if item['status'] == 'invalid'),
    }

    return {
        'class_obj': class_obj.id,
        'session_class': section.id if section_only else None,
        'class_name': section.label if section else resolve_class_display_name(school_id, academic_year.id, class_obj),
        'academic_year': academic_year.id,
        'academic_year_name': academic_year.name,
        'term': term.id if term else None,
        'term_name': term.name if term else None,
        'exam_type': exam_type.id,
        'exam_type_name': exam_type.name,
        'counts': counts,
        'can_apply': counts['create'] > 0 and counts['conflict'] == 0 and counts['forbidden'] == 0 and counts['invalid'] == 0,
        'tests': items,
    }


def _filter_kind(qs, request):
    """`?kind=exam` or `?kind=test`, by the exam type. Anything else: both."""
    kind = request.query_params.get('kind')
    return qs.filter(exam_type__is_test=kind == 'test') if kind in ('exam', 'test') else qs


class ExamTypeViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = ExamType.objects.all()
    restricted_delete_hint = 'Rename it instead.'
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ExamTypeCreateSerializer
        return ExamTypeSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def get_queryset(self):
        return super().get_queryset()

    def _may_see_usage(self):
        # The counts are school-wide; a teacher's exam list is limited to their own classes.
        return get_effective_role(self.request) in (*ADMIN_ROLES, 'MANAGER')

    def list(self, request, *args, **kwargs):
        """`?with_usage=true` adds `usage` to each type. Opt-in: the exam pickers load this list too."""
        response = super().list(request, *args, **kwargs)
        if request.query_params.get('with_usage', '').lower() == 'true' and self._may_see_usage():
            rows = response.data['results'] if isinstance(response.data, dict) else response.data
            usage = usage_by_type([row['id'] for row in rows])
            for row in rows:
                row['usage'] = usage[row['id']]
        return response

    @action(detail=True, methods=['get'])
    def exams(self, request, pk=None):
        """GET /api/examinations/exam-types/{id}/exams/ - where this type is used."""
        if not self._may_see_usage():
            raise PermissionDenied('Only admins and managers can see where an exam type is used.')
        return Response(exams_of_type(self.get_object().id))


def _build_date_sheet_grid(group, school_id):
    """Pivot an ExamGroup's per-(class, subject) exam dates into a Date x Class grid.

    One column per section where the exam is section-only, else one per class.

    Subjects with no exam_date yet can't be placed on a date-indexed grid, so
    they're returned separately as 'unscheduled' rather than silently dropped.
    Two subjects landing on the same date for the same class (not prevented
    anywhere upstream) are joined into one cell rather than treated as an error.
    """
    exam_subjects = ExamSubject.objects.filter(
        exam__exam_group=group, exam__is_active=True,
        is_active=True, school_id=school_id,
    ).select_related('subject', 'exam', 'exam__class_obj', 'exam__session_class').order_by(
        'exam__class_obj__grade_level', 'exam__class_obj__name', 'subject__name',
    )

    year_sections = sections_by_class(school_id, group.academic_year_id)
    columns_by_id = {}
    cells = {}  # (date, column key) -> [subject_name, ...]
    unscheduled = []

    for es in exam_subjects:
        cls = es.exam.class_obj
        section = es.exam.session_class
        key = f'section-{section.id}' if section else cls.id
        if key not in columns_by_id:
            label = exam_class_label(es.exam, year_sections)
            columns_by_id[key] = {
                'key': key,
                'class_id': cls.id,
                'label': label,
                '_sort_key': exam_class_key(es.exam, year_sections),
            }
        if not es.exam_date:
            unscheduled.append((columns_by_id[key]['_sort_key'], es.subject.name, columns_by_id[key]['label']))
            continue
        cells.setdefault((es.exam_date, key), []).append(es.subject.name)

    columns = sorted(columns_by_id.values(), key=lambda c: c['_sort_key'])
    for col in columns:
        col.pop('_sort_key', None)

    distinct_dates = sorted({exam_date for (exam_date, _key) in cells.keys()})
    rows = []
    for exam_date in distinct_dates:
        row_cells = {}
        for col in columns:
            names = cells.get((exam_date, col['key']))
            row_cells[col['key']] = ' / '.join(names) if names else ''
        rows.append({
            'date': exam_date.isoformat(),
            'day_name': exam_date.strftime('%A'),
            'cells': row_cells,
        })

    unscheduled.sort()

    return {
        'columns': columns,
        'rows': rows,
        'unscheduled': [{'subject_name': name, 'class_name': label} for _key, name, label in unscheduled],
    }


def _students_with_marks(exam_ids):
    """{exam id: students with a mark or an absent entry}, for the given exams that have any."""
    from django.db.models import Count, Q

    rows = (StudentMark.objects.filter(exam_subject__exam_id__in=exam_ids)
            .filter(Q(marks_obtained__isnull=False) | Q(is_absent=True))
            .values('exam_subject__exam_id').annotate(n=Count('student_id', distinct=True)))
    return {row['exam_subject__exam_id']: row['n'] for row in rows}


def _refuse_if_marked(exams, subject=None):
    """Deleting an exam takes its marks with it, so an exam that has any is refused (409) until they are cleared
    on purpose with clear_marks. All or nothing: one marked exam stops the whole batch."""
    from core.views import DeleteBlocked, blocked_message, counted

    marked = _students_with_marks([exam.id for exam in exams])
    if not marked:
        return
    hint = 'Clear its marks first.'
    if subject is None and len(exams) == 1:
        exam = exams[0]
        raise DeleteBlocked(blocked_message(
            exam.name, [f"marks for {counted(marked[exam.id], 'student', 'students')}"], hint))
    exams = [exam for exam in exams if exam.id in marked]
    labels = exam_class_labels(exams)
    names = ', '.join(f'{exam.name} ({labels[exam.id]})' for exam in exams)
    if subject:
        raise DeleteBlocked(blocked_message(
            subject, [f"marks in {counted(len(marked), 'exam', 'exams')}"], f'Clear their marks first: {names}.'))
    raise DeleteBlocked(
        f"{counted(len(marked), 'of the chosen exams has', 'of the chosen exams have')} marks, so nothing was "
        f'deleted. Clear their marks first: {names}.')


class ExamGroupViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = ExamGroup.objects.all()
    # Read (list/retrieve, date-sheet GET, both date-sheet downloads) open to
    # every authenticated role -- matches ExamViewSet/ExamTypeViewSet. Writes
    # (create/update/delete, date-sheet PATCH, publish/announce/bulk actions,
    # all POST) stay admin-only via the same IsSchoolAdminOrReadOnly check.
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ExamGroupCreateSerializer
        return ExamGroupSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def get_queryset(self):
        from django.db.models import Prefetch
        from academic_sessions.utils import annotate_session_class_display
        qs = super().get_queryset().select_related(
            'school', 'academic_year', 'term', 'exam_type',
        )

        # Support active/inactive/all filter for exam groups
        exam_is_active = self.request.query_params.get('is_active')
        exam_filter = None
        if exam_is_active is not None:
            if exam_is_active.lower() == 'true':
                exam_filter = True
            elif exam_is_active.lower() == 'false':
                exam_filter = False

        exams_prefetch_qs = Exam.objects.select_related(
            'class_obj', 'session_class', 'exam_type', 'academic_year', 'term',
        ).annotate(
            subjects_count=Count('exam_subjects', filter=Q(exam_subjects__is_active=True)),
        )
        exams_prefetch_qs = _annotate_marks_completion(exams_prefetch_qs)
        # Without the year's names the phone listed "Nursery" where the school says "Junior 1", and
        # without an order the classes came back in whatever order the database kept them.
        exams_prefetch_qs = annotate_session_class_display(exams_prefetch_qs).order_by(*class_order(), 'id')
        if exam_filter is not None:
            exams_prefetch_qs = exams_prefetch_qs.filter(is_active=exam_filter)

        qs = qs.prefetch_related(
            Prefetch('exams', queryset=exams_prefetch_qs, to_attr='_prefetched_active_exams'),
        )

        academic_year = self.request.query_params.get('academic_year')
        if academic_year:
            qs = qs.filter(academic_year_id=academic_year)
        term = self.request.query_params.get('term')
        if term:
            qs = qs.filter(term_id=term)
        return _filter_kind(qs, self.request)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        sync_exam_off_days(serializer.instance.school_id, serializer.instance.academic_year_id)

    @action(detail=False, methods=['post'], url_path='off-day-preview')
    def off_day_preview(self, request):
        """The off days a date sheet would make, for the wizard. Saves nothing.

        Body: {academic_year, end_date, date_sheet: [{class_id | session_class_id, exam_date}]}
        """
        from django.utils.dateparse import parse_date

        def _int(value):
            return int(value) if str(value or '').isdigit() else None

        def _date(value):
            try:
                return parse_date(str(value or ''))
            except ValueError:
                return None

        rows = []
        sheet = request.data.get('date_sheet')
        for entry in sheet if isinstance(sheet, list) else []:
            day = _date(entry.get('exam_date')) if isinstance(entry, dict) else None
            if day:
                rows.append((_int(entry.get('class_id')), _int(entry.get('session_class_id')), day))
        year_id = _int(request.data.get('academic_year'))
        exam_type = ExamType.objects.filter(
            school_id=_resolve_school_id(request), id=_int(request.data.get('exam_type')),
        ).first()
        return Response({
            **preview_off_days(_resolve_school_id(request), year_id, rows, _date(request.data.get('end_date'))),
            'suggested': default_auto_off_days(exam_type),
        })

    def perform_destroy(self, instance):
        # Exam.exam_group is on_delete=SET_NULL (an exam can outlive its group,
        # e.g. after a group merge), so deleting the group alone would silently
        # orphan its per-class Exam rows instead of removing them -- they'd keep
        # blocking the wizard's per-class conflict check forever while no longer
        # being visible anywhere as a group. Explicitly delete them first; Exam
        # cascades (CASCADE) to ExamSubject -> StudentMark on its own.
        school_id, year_id = instance.school_id, instance.academic_year_id
        _refuse_if_marked(list(instance.exams.select_related('class_obj', 'session_class')), subject=instance.name)
        instance.exams.all().delete()
        instance.delete()  # its automatic off days go with it
        sync_exam_off_days(school_id, year_id)

    @action(detail=False, methods=['post'], url_path='bulk_delete')
    def bulk_delete(self, request):
        """POST /api/examinations/exam-groups/bulk_delete/  Body: {"ids": [1, 2, 3]}

        Same cascade-safety as perform_destroy above: Exam.exam_group is
        SET_NULL, so the child Exam rows are deleted explicitly rather than
        relying on queryset.delete() to cascade them.
        """
        ids = request.data.get('ids') or []
        if not isinstance(ids, list) or not ids:
            return Response({'detail': 'ids must be a non-empty list.'}, status=status.HTTP_400_BAD_REQUEST)
        queryset = self.get_queryset().filter(id__in=ids)
        group_ids = list(queryset.values_list('id', flat=True))
        years = set(queryset.values_list('school_id', 'academic_year_id'))
        exams = list(Exam.objects.filter(exam_group_id__in=group_ids).select_related('class_obj', 'session_class'))
        _refuse_if_marked(exams)
        Exam.objects.filter(exam_group_id__in=group_ids).delete()
        queryset.delete()
        for school_id, year_id in years:
            sync_exam_off_days(school_id, year_id)
        return Response({'requested_count': len(ids), 'deleted_count': len(group_ids)})

    @action(detail=False, methods=['post'], url_path='wizard-create')
    def wizard_create(self, request):
        """Create ExamGroup + per-class Exams + ExamSubjects in one transaction."""
        serializer = ExamGroupWizardCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school context.'}, status=status.HTTP_400_BAD_REQUEST)

        from django.db import transaction
        from academics.models import ClassSubject
        from students.models import Class

        from academic_sessions.models import SessionClass

        # Targets: whole classes (class_ids) and sections (session_class_ids).
        # `key` matches the class_subjects / date_sheet entries the client sent.
        class_ids = data['class_ids']
        valid_classes = list(Class.objects.filter(
            school_id=school_id, id__in=class_ids, is_active=True,
        ))
        if len(valid_classes) != len(class_ids):
            return Response(
                {'detail': 'One or more class IDs are invalid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        targets = [
            {'key': ('class', cls.id), 'class_obj': cls, 'session_class': None, 'label': cls.name}
            for cls in valid_classes
        ]

        section_ids = data['session_class_ids']
        sections = list(SessionClass.objects.filter(
            school_id=school_id, academic_year_id=data['academic_year'], id__in=section_ids,
            is_active=True, class_obj__isnull=False,
        ).select_related('class_obj'))
        if len(sections) != len(section_ids):
            return Response(
                {'detail': 'One or more sections are invalid for this academic year.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sections_per_class = {
            row['class_obj_id']: row['n']
            for row in SessionClass.objects.filter(
                school_id=school_id, academic_year_id=data['academic_year'], is_active=True,
                class_obj_id__in={sc.class_obj_id for sc in sections},
            ).values('class_obj_id').annotate(n=Count('id'))
        }
        for sc in sections:
            # Only a class split into sections gets section-only exams; the
            # only section of a class gets an ordinary whole-class exam.
            split = sections_per_class.get(sc.class_obj_id, 1) > 1
            targets.append({
                'key': ('section', sc.id), 'class_obj': sc.class_obj,
                'session_class': sc if split else None, 'label': sc.label,
            })

        # Check for conflicts (only active exams block new creation). Scoped to
        # the academic year (not just term) since a master class's id is
        # reused across years -- without this, two unrelated years' exams for
        # the same class/type with a blank term could look like a conflict. A
        # whole-class exam already covers each of its sections. An exam is sat
        # once a term; a test is repeated (monthly), so only the same name clashes.
        is_test = ExamType.objects.filter(
            school_id=school_id, id=data['exam_type'], is_test=True,
        ).exists()
        conflicts = []
        for target in targets:
            existing = Exam.objects.filter(
                school_id=school_id,
                academic_year_id=data['academic_year'],
                exam_type_id=data['exam_type'],
                class_obj=target['class_obj'],
                term_id=data.get('term'),
                is_active=True,
            )
            if is_test:
                name = data['name'].strip()
                existing = existing.filter(Q(exam_group__name__iexact=name) | Q(name__iexact=name))
            if target['session_class'] is not None:
                existing = existing.filter(
                    Q(session_class__isnull=True) | Q(session_class=target['session_class'])
                )
            existing = existing.first()
            if existing:
                conflicts.append({
                    'class_id': target['class_obj'].id,
                    'session_class_id': target['session_class'].id if target['session_class'] else None,
                    'class_name': target['label'],
                    'existing_exam': existing.name,
                })
        if conflicts:
            return Response({
                'detail': 'Some classes already have an active exam of this type for this term.',
                'conflicts': conflicts,
            }, status=status.HTTP_409_CONFLICT)

        # An exam group name is unique per (school, name, academic_year). Reuse
        # an existing group with a matching term/exam_type instead of erroring,
        # so a school can run the wizard multiple times -- once per batch of
        # classes -- under the same exam name (e.g. enrolling more classes into
        # "1st Term Exam 2026-27" later). A same-named group with a different
        # term/exam_type is a genuine naming collision, not a valid reuse.
        existing_group = ExamGroup.objects.filter(
            school_id=school_id,
            name=data['name'],
            academic_year_id=data['academic_year'],
        ).first()
        if existing_group and (
            existing_group.term_id != data.get('term')
            or existing_group.exam_type_id != data['exam_type']
        ):
            return Response({
                'detail': (
                    f'An exam group named "{data["name"]}" already exists for this '
                    'academic year with a different exam type or term. Please choose '
                    'a different name.'
                ),
            }, status=status.HTTP_400_BAD_REQUEST)

        # Build lookup: (class_id, subject_id) -> {exam_date, start_time, end_time}
        date_sheet_list = data.get('date_sheet', [])
        date_sheet_map = {}
        for entry in date_sheet_list:
            subject_id = entry.get('subject_id')
            if entry.get('session_class_id'):
                key = ('section', int(entry['session_class_id']))
            elif entry.get('class_id'):
                key = ('class', int(entry['class_id']))
            else:
                continue
            if subject_id:
                date_sheet_map[(key, int(subject_id))] = {
                    'exam_date': entry.get('exam_date'),
                    'start_time': entry.get('start_time'),
                    'end_time': entry.get('end_time'),
                }

        default_total = data.get('default_total_marks', 100)
        default_passing = data.get('default_passing_marks', 33)
        fail_threshold_subjects = data.get('fail_threshold_subjects', 3)

        off_day_settings = {
            f: data[f] for f in ('auto_off_days', 'off_after_last_paper') if data.get(f) is not None
        }
        if not existing_group and 'auto_off_days' not in off_day_settings:
            # A phone app from before this setting.
            exam_type = ExamType.objects.filter(school_id=school_id, id=data['exam_type']).first()
            off_day_settings['auto_off_days'] = default_auto_off_days(exam_type)

        try:
            with transaction.atomic():
                if existing_group and off_day_settings:
                    ExamGroup.objects.filter(pk=existing_group.pk).update(**off_day_settings)
                group = existing_group or ExamGroup.objects.create(
                    **off_day_settings,
                    school_id=school_id,
                    academic_year_id=data['academic_year'],
                    term_id=data.get('term'),
                    exam_type_id=data['exam_type'],
                    name=data['name'],
                    description=data.get('description', ''),
                    start_date=data.get('start_date'),
                    end_date=data.get('end_date'),
                )

                created_exams = []
                for target in targets:
                    exam = Exam.objects.create(
                        school_id=school_id,
                        academic_year_id=data['academic_year'],
                        term_id=data.get('term'),
                        exam_type_id=data['exam_type'],
                        class_obj=target['class_obj'],
                        session_class=target['session_class'],
                        exam_group=group,
                        name=f"{data['name']} - {target['label']}",
                        start_date=data.get('start_date'),
                        end_date=data.get('end_date'),
                        status=Exam.Status.SCHEDULED,
                        fail_threshold_subjects=fail_threshold_subjects,
                    )
                    created_exams.append((target['key'], exam))

                # Per-class/section subject restriction. A target present here is
                # filtered to exactly its listed subject_ids -- including an empty
                # list, which deliberately yields zero ExamSubjects rather than
                # falling back. A target absent entirely (older clients) keeps
                # every subject assigned to it.
                subject_restriction = {}
                for entry in (data.get('class_subjects') or []):
                    if entry.get('session_class_id'):
                        subject_restriction[('section', entry['session_class_id'])] = entry.get('subject_ids') or []
                    elif entry.get('class_id'):
                        subject_restriction[('class', entry['class_id'])] = entry.get('subject_ids') or []

                all_exam_subjects = []
                for key, exam in created_exams:
                    class_subjects = _exam_class_subjects(exam)
                    if key[0] == 'section' and exam.session_class_id is None:
                        # The only section of its class: its own pairings.
                        class_subjects = class_subjects.filter(session_class_id=key[1])
                    if key in subject_restriction:
                        class_subjects = class_subjects.filter(subject_id__in=subject_restriction[key])
                    for cs in class_subjects:
                        slot = date_sheet_map.get((key, cs.subject_id), {})
                        all_exam_subjects.append(ExamSubject(
                            school_id=school_id,
                            exam=exam,
                            subject=cs.subject,
                            total_marks=default_total,
                            passing_marks=default_passing,
                            exam_date=slot.get('exam_date'),
                            start_time=slot.get('start_time'),
                            end_time=slot.get('end_time'),
                        ))

                if all_exam_subjects:
                    ExamSubject.objects.bulk_create(all_exam_subjects, ignore_conflicts=True)
        except IntegrityError:
            return Response({
                'detail': (
                    'This exam could not be created because it conflicts with an '
                    'existing record. Please refresh the page and try again.'
                ),
            }, status=status.HTTP_400_BAD_REQUEST)

        sync_exam_off_days(school_id, data['academic_year'])
        return Response({
            'group_id': group.id,
            'group_name': group.name,
            'off_days_created': group.off_day_entries.filter(is_active=True).count(),
            'exams_created': len(created_exams),
            'subjects_created': len(all_exam_subjects),
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'patch'], url_path='date-sheet')
    def date_sheet(self, request, pk=None):
        """GET: subjects with dates. PATCH: bulk-update exam_date."""
        group = self.get_object()
        school_id = _resolve_school_id(request)

        if request.method == 'GET':
            exam_subjects = ExamSubject.objects.filter(
                exam__exam_group=group,
                exam__is_active=True,
                is_active=True,
                school_id=school_id,
            ).select_related('subject', 'exam', 'exam__class_obj', 'exam__session_class')
            year_sections = sections_by_class(school_id, group.academic_year_id)
            keys = {es.exam_id: exam_class_key(es.exam, year_sections) for es in exam_subjects}
            # Sent with every class: the apps list rows by date, so they need the class order itself.
            position = {exam_id: i for i, exam_id in enumerate(sorted(keys, key=keys.get))}
            exam_subjects = sorted(exam_subjects, key=lambda es: (es.subject.name, position[es.exam_id]))

            by_subject = {}
            for es in exam_subjects:
                sid = es.subject_id
                if sid not in by_subject:
                    by_subject[sid] = {
                        'subject_id': sid,
                        'subject_name': es.subject.name,
                        'subject_code': es.subject.code,
                        'exam_date': str(es.exam_date) if es.exam_date else None,
                        'classes': [],
                    }
                by_subject[sid]['classes'].append({
                    'exam_subject_id': es.id,
                    'exam_id': es.exam_id,
                    'class_name': exam_class_label(es.exam, year_sections),
                    'class_order': position[es.exam_id],
                    'exam_date': str(es.exam_date) if es.exam_date else None,
                    'start_time': str(es.start_time) if es.start_time else None,
                    'end_time': str(es.end_time) if es.end_time else None,
                })

            return Response({
                'group_id': group.id,
                'group_name': group.name,
                'start_date': group.start_date,
                'end_date': group.end_date,
                'auto_off_days': group.auto_off_days,
                'off_after_last_paper': group.off_after_last_paper,
                'subjects': list(by_subject.values()),
            })

        # PATCH
        serializer = DateSheetUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated_count = 0
        for entry in serializer.validated_data['date_sheet']:
            es_id = entry.get('exam_subject_id')
            if not es_id:
                continue
            update_fields = {}
            if 'exam_date' in entry:
                update_fields['exam_date'] = entry['exam_date']
            if 'start_time' in entry:
                update_fields['start_time'] = entry['start_time']
            if 'end_time' in entry:
                update_fields['end_time'] = entry['end_time']
            if update_fields:
                count = ExamSubject.objects.filter(
                    id=es_id, exam__exam_group=group, school_id=school_id,
                ).update(**update_fields)
                updated_count += count

        sync_exam_off_days(school_id, group.academic_year_id)
        return Response({'updated_count': updated_count})

    @action(detail=True, methods=['post'], url_path='update-date-by-subject')
    def update_date_by_subject(self, request, pk=None):
        """Set the same exam_date for a subject across ALL classes in the group."""
        group = self.get_object()
        school_id = _resolve_school_id(request)
        subject_id = request.data.get('subject_id')
        exam_date = request.data.get('exam_date')

        if not subject_id:
            return Response({'detail': 'subject_id required.'}, status=status.HTTP_400_BAD_REQUEST)

        count = ExamSubject.objects.filter(
            exam__exam_group=group, subject_id=subject_id, school_id=school_id,
        ).update(exam_date=exam_date or None)
        sync_exam_off_days(school_id, group.academic_year_id)

        return Response({'updated_count': count})

    @action(detail=True, methods=['get'], url_path='download-date-sheet')
    def download_date_sheet(self, request, pk=None):
        """Generate and return the date sheet as an Excel calendar grid
        (one row per exam date, one column per class)."""
        group = self.get_object()
        school_id = _resolve_school_id(request)
        grid = _build_date_sheet_grid(group, school_id)

        import openpyxl
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

        from .pdf_generator import _load_logo_stream

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Date Sheet'

        last_col = 2 + len(grid['columns'])  # Date + Day + one per class

        # Logo (if available) pushes the title/subtitle rows down so it doesn't
        # overlap them -- same _load_logo_stream helper the PDF export uses, so
        # a bad/unreachable logo degrades to "no logo" here too instead of
        # failing the whole export.
        row_offset = 0
        logo_stream = _load_logo_stream(group.school)
        if logo_stream:
            try:
                xl_logo = XLImage(logo_stream)
                xl_logo.width = 60
                xl_logo.height = 60
                ws.add_image(xl_logo, 'A1')
                ws.row_dimensions[1].height = 46
                row_offset = 3
            except Exception as e:
                logger.warning(f"Could not embed school logo in date sheet Excel: {str(e)}")

        title_row = 1 + row_offset
        subtitle_row = 2 + row_offset

        ws.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=last_col)
        ws.cell(row=title_row, column=1, value=f'Date Sheet - {group.name}').font = Font(bold=True, size=14)

        ws.merge_cells(start_row=subtitle_row, start_column=1, end_row=subtitle_row, end_column=last_col)
        period = ''
        if group.start_date and group.end_date:
            period = f' | {group.start_date} to {group.end_date}'
        ws.cell(row=subtitle_row, column=1, value=f'Exam Type: {group.exam_type.name}{period}').font = Font(size=10, color='555555')

        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        header_font = Font(bold=True, color='FFFFFF', size=10)
        thin_border = Border(
            left=Side(style='thin'), right=Side(style='thin'),
            top=Side(style='thin'), bottom=Side(style='thin'),
        )

        header_row = 4 + row_offset
        headers = ['Date', 'Day'] + [col['label'] for col in grid['columns']]
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=header_row, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center', wrap_text=True)
            cell.border = thin_border

        row_idx = header_row + 1
        for row in grid['rows']:
            ws.cell(row=row_idx, column=1, value=row['date']).border = thin_border
            ws.cell(row=row_idx, column=2, value=row['day_name']).border = thin_border
            for col_idx, col in enumerate(grid['columns'], 3):
                value = row['cells'].get(col['key'], '')
                cell = ws.cell(row=row_idx, column=col_idx, value=value or '-')
                cell.alignment = Alignment(horizontal='center')
                cell.border = thin_border
            row_idx += 1

        ws.column_dimensions['A'].width = 14
        ws.column_dimensions['B'].width = 12
        for col_idx in range(3, last_col + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = 18

        if grid['unscheduled']:
            row_idx += 1
            ws.cell(row=row_idx, column=1, value='Not yet scheduled:').font = Font(bold=True, size=10)
            for item in grid['unscheduled']:
                row_idx += 1
                ws.cell(row=row_idx, column=1, value=f"{item['subject_name']} ({item['class_name']})")

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        filename = f'DateSheet_{group.name.replace(" ", "_")}.xlsx'
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    @action(detail=True, methods=['get'], url_path='download-date-sheet-pdf')
    def download_date_sheet_pdf(self, request, pk=None):
        """Generate and return the date sheet as a printable PDF calendar grid."""
        from .pdf_generator import DateSheetPDFGenerator

        group = self.get_object()
        school_id = _resolve_school_id(request)
        grid = _build_date_sheet_grid(group, school_id)

        try:
            generator = DateSheetPDFGenerator(group, grid)
            pdf_bytes = generator.generate()

            filename = f'DateSheet_{group.name.replace(" ", "_")}.pdf'
            response = HttpResponse(pdf_bytes, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
        except Exception as e:
            return Response(
                {'detail': f'Error generating PDF: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=True, methods=['post'], url_path='publish-schedule-all')
    def publish_schedule_all(self, request, pk=None):
        """Publish schedules for every exam in the group -- see Exam.publish_schedule."""
        from django.utils import timezone
        from notifications.triggers import trigger_exam_schedule_published

        group = self.get_object()
        exams = list(
            group.exams.filter(is_active=True).select_related('school', 'class_obj', 'academic_year')
        )
        now = timezone.now()
        Exam.objects.filter(id__in=[exam.id for exam in exams]).update(schedule_published_at=now)
        for exam in exams:
            exam.schedule_published_at = now
            try:
                trigger_exam_schedule_published(exam)
            except Exception:
                # Do not block publish if notification fanout fails.
                pass
        return Response({'published_count': len(exams)})

    @action(detail=True, methods=['post'], url_path='unpublish-schedule-all')
    def unpublish_schedule_all(self, request, pk=None):
        """Hide schedules for every exam in the group again -- see Exam.unpublish_schedule."""
        group = self.get_object()
        exams = list(group.exams.filter(is_active=True))
        Exam.objects.filter(id__in=[exam.id for exam in exams]).update(schedule_published_at=None)
        return Response({'unpublished_count': len(exams)})

    @action(detail=True, methods=['post'], url_path='announce-results-all')
    def announce_results_all(self, request, pk=None):
        """Announce results for every exam in the group -- this is what the old
        'publish-all' action used to do -- see Exam.announce_results.

        A group spans several classes (exams), each with independent marks-entry
        progress, so this can't hard-block the whole request the way the single-exam
        announce_results does: it publishes whichever exams have complete marks and
        reports the rest as skipped, mirroring bulk_delete_skips_papers_outside_manage_scope's
        "do what's allowed, report what's not" shape.
        """
        from notifications.triggers import trigger_exam_result_published

        group = self.get_object()
        exams_qs = group.exams.filter(is_active=True).select_related(
            'school', 'class_obj', 'session_class', 'academic_year',
        ).annotate(
            subjects_count=Count('exam_subjects', filter=Q(exam_subjects__is_active=True)),
        )
        exams_qs = _annotate_marks_completion(exams_qs)
        year_sections = sections_by_class(group.school_id, group.academic_year_id)
        exams = sorted(exams_qs, key=lambda exam: exam_class_key(exam, year_sections))

        # Already-announced classes are left alone: re-publishing them would re-send
        # the results notification to their parents/students/teachers.
        pending = [exam for exam in exams if exam.status != Exam.Status.PUBLISHED]
        ready = [exam for exam in pending if _marks_entry_complete(exam)]
        skipped = [exam for exam in pending if not _marks_entry_complete(exam)]

        Exam.objects.filter(id__in=[exam.id for exam in ready]).update(status=Exam.Status.PUBLISHED)
        for exam in ready:
            exam.status = Exam.Status.PUBLISHED
            try:
                trigger_exam_result_published(exam)
            except Exception:
                # Do not block publish if notification fanout fails.
                pass
        return Response({
            'published_count': len(ready),
            'skipped': [
                {
                    'id': exam.id,
                    'class_name': exam_class_label(exam, year_sections),
                    'marks_entered_count': exam.marks_entered_count,
                    'marks_expected_count': exam.subjects_count * exam.enrolled_count,
                }
                for exam in skipped
            ],
        })

    @action(detail=True, methods=['post'], url_path='unpublish-results-all')
    def unpublish_results_all(self, request, pk=None):
        """Withdraw announced results for every exam in the group -- see Exam.unpublish_results."""
        group = self.get_object()
        exams = list(group.exams.filter(is_active=True))
        Exam.objects.filter(id__in=[exam.id for exam in exams]).update(status=Exam.Status.COMPLETED)
        return Response({'unpublished_count': len(exams)})


class StudentResponseViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = StudentResponse.objects.all()
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action == 'create':
            return StudentResponseBulkSubmitSerializer
        return StudentResponseSerializer

    def get_queryset(self):
        queryset = self.queryset.select_related('student', 'question', 'exam_paper', 'exam_paper__school')
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(exam_paper__school_id=school_id)
        elif self.request.headers.get('X-School-ID'):
            return queryset.none()

        exam_paper_id = self.request.query_params.get('exam_paper')
        if exam_paper_id:
            queryset = queryset.filter(exam_paper_id=exam_paper_id)

        student_id = self.request.query_params.get('student')
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        question_id = self.request.query_params.get('question')
        if question_id:
            queryset = queryset.filter(question_id=question_id)

        return queryset

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        exam_paper = serializer.validated_data['exam_paper_obj']
        student = serializer.validated_data['student_obj']
        responses = serializer.validated_data['responses']
        school_id = _resolve_school_id(request)
        if school_id and exam_paper.school_id != school_id:
            raise ValidationError({'exam_paper': 'Exam paper is outside the active school context.'})

        created_count = 0
        updated_count = 0
        changed_question_ids = set()
        saved_responses = []

        with transaction.atomic():
            for entry in responses:
                response_obj, created = StudentResponse.objects.update_or_create(
                    student=student,
                    question_id=entry['question'],
                    exam_paper=exam_paper,
                    defaults={
                        'response_text': entry.get('response_text', ''),
                        'marks_awarded': entry.get('marks_awarded'),
                        'is_correct': entry.get('is_correct'),
                        'time_taken_seconds': entry.get('time_taken_seconds'),
                    },
                )
                saved_responses.append(response_obj)
                changed_question_ids.add(response_obj.question_id)
                if created:
                    created_count += 1
                else:
                    updated_count += 1

        from core.task_utils import call_task
        for question_id in changed_question_ids:
            call_task(recompute_question_stats, question_id)

        response_serializer = StudentResponseSerializer(saved_responses, many=True)
        return Response(
            {
                'created_count': created_count,
                'updated_count': updated_count,
                'responses': response_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )


class ExamViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = Exam.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ExamCreateSerializer
        return ExamSerializer

    def get_permissions(self):
        # edit/regenerate-comment and the bulk comment-generation actions enforce
        # class/subject scope themselves (_comment_target / _assert_can_bulk_generate_comments),
        # so teachers must get past the admin-only default here.
        if self.action in (
            'bulk_test_preview', 'bulk_test_apply', 'edit_comment', 'regenerate_comment',
            'generate_comments', 'comment_job', 'cancel_comment_job',
        ):
            return [IsAuthenticated(), HasSchoolAccess()]
        if self.action == 'results':
            return [IsAuthenticated(), CanViewExamResults(), HasSchoolAccess()]
        if self.action == 'marks_missing':
            # Per-student marks: not for roles that only read exam definitions.
            return [IsAuthenticated(), CanViewStudentData(), HasSchoolAccess()]
        return super().get_permissions()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def get_queryset(self):
        from academic_sessions.utils import annotate_session_class_display

        qs = super().get_queryset().select_related(
            'school', 'academic_year', 'term', 'exam_type', 'class_obj', 'session_class', 'exam_group',
        ).annotate(
            subjects_count=Count('exam_subjects', filter=Q(exam_subjects__is_active=True)),
        )
        # The two correlated subqueries in _annotate_marks_completion are only
        # needed by ExamsPage's announce-results badges -- every other caller
        # (exam pickers on MarksEntryPage/ResultsPage/ReportCardPage/etc.) just
        # reads id/name and never touches marks_entry_complete, so skip them
        # unless the caller explicitly asks (ExamSerializer defaults those
        # fields to 0/False when the annotations are absent). announce_results
        # reads exam.enrolled_count directly (not via getattr), so it always
        # needs the annotation regardless of query params -- it reaches this
        # queryset through get_object(), not a list request.
        if self.action == 'announce_results' or self.request.query_params.get('include_marks_status', '').lower() == 'true':
            qs = _annotate_marks_completion(qs)
        # Django ignores Meta.ordering on a query with an aggregate (GROUP BY), so the order is set here.
        # Classes of one exam share its start date: they follow the class order. id breaks the last ties
        # so pages never repeat or skip rows.
        qs = annotate_session_class_display(qs).order_by('-start_date', '-exam_group_id', *class_order(), '-id')
        qs = _apply_teacher_exam_scope(qs, self.request, class_field='class_obj_id')
        scope = resolve_class_scope(
            self.request,
            school_id=_resolve_school_id(self.request),
            class_param_names=('class_obj', 'class_id'),
        )
        if scope['invalid']:
            return qs.none()

        academic_year = scope['academic_year_id'] or self.request.query_params.get('academic_year')
        if academic_year:
            qs = qs.filter(academic_year_id=academic_year)
        term = self.request.query_params.get('term')
        if term:
            qs = qs.filter(term_id=term)
        class_obj = scope['class_obj_id']
        if class_obj:
            qs = qs.filter(class_obj_id=class_obj)
        if scope['session_class_id']:
            # A section sees whole-class exams plus its own section exams,
            # not a sibling section's.
            qs = qs.filter(Q(session_class__isnull=True) | Q(session_class_id=scope['session_class_id']))
        exam_type = self.request.query_params.get('exam_type')
        if exam_type:
            qs = qs.filter(exam_type_id=exam_type)
        qs = _filter_kind(qs, self.request)
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        # An exam stays SCHEDULED after its dates pass, until its results are announced, so the
        # status alone counted finished exams as upcoming on the dashboard.
        if self.request.query_params.get('upcoming', '').lower() == 'true':
            today = school_today(_resolve_school_id(self.request))
            qs = qs.filter(Q(start_date__isnull=True) | Q(start_date__gt=today), status=Exam.Status.SCHEDULED)
        exam_group = self.request.query_params.get('exam_group')
        if exam_group:
            qs = qs.filter(exam_group_id=exam_group)
        ungrouped = self.request.query_params.get('ungrouped')
        if ungrouped and ungrouped.lower() == 'true':
            qs = qs.filter(exam_group__isnull=True)
        schedule_published = self.request.query_params.get('schedule_published')
        if schedule_published is not None:
            qs = qs.filter(schedule_published_at__isnull=not (schedule_published.lower() == 'true'))
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)
        return qs

    def perform_create(self, serializer):
        super().perform_create(serializer)
        exam = serializer.instance
        # Auto-create ExamSubject entries from the class's (or section's) subjects
        class_subjects = _exam_class_subjects(exam)
        exam_subjects = [
            ExamSubject(
                school_id=exam.school_id,
                exam=exam,
                subject=cs.subject,
            )
            for cs in class_subjects
        ]
        if exam_subjects:
            ExamSubject.objects.bulk_create(exam_subjects, ignore_conflicts=True)

    @action(detail=False, methods=['post'], url_path='bulk-test-preview')
    def bulk_test_preview(self, request):
        serializer = BulkTestRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preview = _build_bulk_test_plan(request, serializer.validated_data)
        return Response(preview)

    @action(detail=False, methods=['post'], url_path='bulk-test-apply')
    def bulk_test_apply(self, request):
        serializer = BulkTestRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preview = _build_bulk_test_plan(request, serializer.validated_data)
        if not preview['can_apply']:
            return Response(
                {
                    **preview,
                    'detail': 'Preview contains conflicts or inaccessible subjects. Resolve them before applying.',
                },
                status=status.HTTP_409_CONFLICT,
            )

        school_id = _resolve_school_id(request)
        created_tests = []
        try:
            with transaction.atomic():
                for item in preview['tests']:
                    exam = Exam.objects.create(
                        school_id=school_id,
                        academic_year_id=preview['academic_year'],
                        term_id=preview['term'],
                        exam_type_id=preview['exam_type'],
                        class_obj_id=preview['class_obj'],
                        session_class_id=preview['session_class'],
                        exam_group=None,
                        name=item['name'],
                        start_date=item['exam_date'],
                        end_date=item['exam_date'],
                        status=Exam.Status.SCHEDULED,
                    )
                    ExamSubject.objects.create(
                        school_id=school_id,
                        exam=exam,
                        subject_id=item['subject_id'],
                        total_marks=item.get('total_marks') or Decimal('100.00'),
                        passing_marks=((item.get('total_marks') or Decimal('100.00')) * Decimal('0.33')).quantize(Decimal('0.01')),
                        exam_date=item['exam_date'],
                        start_time=item.get('start_time'),
                        end_time=item.get('end_time'),
                    )
                    created_tests.append({
                        'exam_id': exam.id,
                        'name': exam.name,
                        'subject_id': item['subject_id'],
                        'subject_name': item['subject_name'],
                        'exam_date': item['exam_date'],
                        'total_marks': item.get('total_marks') or Decimal('100.00'),
                    })
        except IntegrityError as exc:
            message = str(exc)
            legacy_constraint = 'examinations_exam_school_id_exam_type_id_c_bf67c535_uniq'
            if legacy_constraint in message:
                return Response(
                    {
                        **preview,
                        'detail': (
                            'Your database still enforces the legacy standalone-test uniqueness constraint. '
                            'Run examinations migrations (including 0015+) and retry.'
                        ),
                        'constraint': legacy_constraint,
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            return Response(
                {
                    **preview,
                    'detail': 'A database integrity error occurred while creating tests. Please retry.',
                },
                status=status.HTTP_409_CONFLICT,
            )

        sync_exam_off_days(school_id, preview['academic_year'])
        return Response({
            'created_count': len(created_tests),
            'created_tests': created_tests,
            'class_name': preview['class_name'],
            'exam_type_name': preview['exam_type_name'],
            'academic_year_name': preview['academic_year_name'],
            'term_name': preview['term_name'],
        }, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        sync_exam_off_days(serializer.instance.school_id, serializer.instance.academic_year_id)

    def perform_destroy(self, instance):
        _refuse_if_marked([instance])
        instance.delete()  # Cascades to ExamSubject → StudentMark
        sync_exam_off_days(instance.school_id, instance.academic_year_id)

    @action(detail=True, methods=['post'], url_path='clear_marks',
            permission_classes=[IsAuthenticated, IsSchoolAdmin, HasSchoolAccess])
    def clear_marks(self, request, pk=None):
        """POST /api/examinations/exams/{id}/clear_marks/  Body: {"confirm_name": "<exam name>"}

        The one deliberate way to remove every mark of an exam, so that it can then be deleted. Typing the name
        is the guard against a wrong click; the audit log keeps who removed how many.
        """
        from core.audit import log_admin_action

        exam = self.get_object()
        if str(request.data.get('confirm_name') or '').strip() != exam.name.strip():
            return Response({'detail': 'Type the exam name exactly to confirm.'}, status=status.HTTP_400_BAD_REQUEST)
        marks = StudentMark.objects.filter(exam_subject__exam=exam)
        count = marks.count()
        marks.delete()
        log_admin_action(request, 'clear_marks', exam, metadata={'marks_removed': count})
        return Response({'marks_removed': count})

    @action(detail=False, methods=['post'], url_path='bulk_delete')
    def bulk_delete(self, request):
        """POST /api/examinations/exams/bulk_delete/  Body: {"ids": [1, 2, 3]}"""
        ids = request.data.get('ids') or []
        if not isinstance(ids, list) or not ids:
            return Response({'detail': 'ids must be a non-empty list.'}, status=status.HTTP_400_BAD_REQUEST)
        queryset = self.get_queryset().filter(id__in=ids)
        _refuse_if_marked(list(queryset.select_related('class_obj', 'session_class')))
        deleted_count = queryset.count()
        years = set(queryset.order_by().values_list('school_id', 'academic_year_id'))
        queryset.delete()  # Cascades (CASCADE) to ExamSubject -> StudentMark
        for school_id, year_id in years:
            sync_exam_off_days(school_id, year_id)
        return Response({'requested_count': len(ids), 'deleted_count': deleted_count})

    @action(detail=True, methods=['post'], url_path='publish-schedule')
    def publish_schedule(self, request, pk=None):
        """Make this class's exam dates visible to its own students/parents/teachers.

        Deliberately independent of `status`/results -- see Exam.schedule_published_at.
        """
        from django.utils import timezone
        from notifications.triggers import trigger_exam_schedule_published

        exam = self.get_object()
        exam.schedule_published_at = timezone.now()
        exam.save(update_fields=['schedule_published_at'])
        try:
            trigger_exam_schedule_published(exam)
        except Exception:
            # Do not block publish if notification fanout fails.
            pass
        return Response(ExamSerializer(exam).data)

    @action(detail=True, methods=['post'], url_path='unpublish-schedule')
    def unpublish_schedule(self, request, pk=None):
        """Hide this class's exam dates again (e.g. dates are being reworked)."""
        exam = self.get_object()
        exam.schedule_published_at = None
        exam.save(update_fields=['schedule_published_at'])
        return Response(ExamSerializer(exam).data)

    @action(detail=True, methods=['get'], url_path='marks-missing')
    def marks_missing(self, request, pk=None):
        """Why Announce Results is off: the subjects and students still without a mark. Asked for one exam at a
        time, when someone opens it, so the exam list stays as fast as it was."""
        from .marks_missing import missing_marks

        exam = self.get_object()
        return Response(missing_marks(exam, lambda es: _check_marking_scope(request, es, exam.school_id)))

    @action(detail=True, methods=['post'], url_path='announce-results')
    def announce_results(self, request, pk=None):
        """Publish this exam's results/report card. This is what the old
        'publish' action used to do -- see Exam.Status.PUBLISHED.

        Hard-blocked until marks entry is complete (no force-override): announcing
        partial results would show students/parents an incomplete report card.
        """
        exam = self.get_object()
        if exam.status == Exam.Status.PUBLISHED:
            # Two pages can announce the same exam; a second go must not notify the parents again.
            return Response(ExamSerializer(exam).data)
        if not _marks_entry_complete(exam):
            expected = exam.subjects_count * exam.enrolled_count
            return Response(
                {
                    'detail': f'Marks entry is incomplete ({exam.marks_entered_count}/{expected} entered). '
                              'Enter all marks before announcing results.',
                    'marks_entered_count': exam.marks_entered_count,
                    'marks_expected_count': expected,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        exam.status = Exam.Status.PUBLISHED
        exam.save(update_fields=['status'])
        try:
            from notifications.triggers import trigger_exam_result_published
            trigger_exam_result_published(exam)
        except Exception:
            # Do not block publish if notification fanout fails.
            pass
        return Response(ExamSerializer(exam).data)

    @action(detail=True, methods=['post'], url_path='unpublish-results')
    def unpublish_results(self, request, pk=None):
        """Withdraw an announced result, reverting to COMPLETED (marks are
        entered/finalized, just not announced)."""
        exam = self.get_object()
        exam.status = Exam.Status.COMPLETED
        exam.save(update_fields=['status'])
        return Response(ExamSerializer(exam).data)

    @action(detail=True, methods=['post'], url_path='generate-comments')
    def generate_comments(self, request, pk=None):
        """AI: Generate personalized report card comments for all marks in this exam.

        Uses AI to generate 2-3 sentence comments based on each student's marks,
        grade, and attendance record. Comments can be edited by teachers after generation.
        Skips marks that already have AI comments (use force=true to regenerate all).
        """
        exam = self.get_object()
        school_id = _resolve_school_id(request)
        force = request.data.get('force', False)

        if not school_id:
            return Response({'detail': 'No school selected.'}, status=status.HTTP_400_BAD_REQUEST)
        _assert_can_bulk_generate_comments(request, exam, school_id)

        # If force=true, clear existing generated comments first -- but never ones a
        # person has edited by hand.
        if force:
            StudentMark.objects.filter(
                exam_subject__exam=exam,
                school_id=school_id,
            ).exclude(ai_comment_source='EDITED').update(
                ai_comment='', ai_comment_generated_at=None, ai_comment_source=None, ai_model=None,
            )
            StudentExamComment.objects.filter(
                exam=exam, school_id=school_id,
            ).exclude(source='EDITED').delete()

        from . import comment_jobs
        task, started = comment_jobs.start_job(exam, school_id, request.user)
        return Response(
            {**comment_jobs.job_payload(task), 'started': started},
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=['get'], url_path='comment-job')
    def comment_job(self, request, pk=None):
        """Progress of the latest comment-generation run for this exam."""
        from . import comment_jobs
        exam = self.get_object()
        task = comment_jobs.latest_job(exam.id, _resolve_school_id(request))
        return Response(comment_jobs.job_payload(task))

    @action(detail=True, methods=['post'], url_path='cancel-comment-job')
    def cancel_comment_job(self, request, pk=None):
        """Ask the running generation to stop after the students already in flight."""
        from . import comment_jobs
        exam = self.get_object()
        school_id = _resolve_school_id(request)
        _assert_can_bulk_generate_comments(request, exam, school_id)
        task = comment_jobs.request_cancel(exam.id, school_id)
        return Response(comment_jobs.job_payload(task))

    def _comment_target(self, request, exam):
        """Resolve + authorise the comment being edited/regenerated.

        subject_id omitted/null = the student's overall comment (class-teacher or
        admin only); otherwise that subject's comment (class teacher or the assigned
        subject teacher, same scope as marks entry). Returns (school_id, student_id,
        subject_id, mark_or_None) or raises PermissionDenied / ValidationError.
        """
        # A manager reads results but changes nothing on them. Checked here because
        # _can_manage_exam_scope below lets MANAGER through for the Paper Builder.
        if get_effective_role(request) == 'MANAGER':
            raise PermissionDenied('Only admins and teachers can change comments.')
        school_id = _resolve_school_id(request)
        student_id = request.data.get('student_id')
        subject_id = request.data.get('subject_id') or None
        if not student_id:
            raise ValidationError({'detail': 'student_id is required.'})
        student_id = int(student_id)
        if subject_id is None:
            role = get_effective_role(request)
            allowed = role in ADMIN_ROLES or (
                role == 'TEACHER'
                and _is_teacher_class_teacher_for_class(request, exam.class_obj_id, school_id=school_id)
            )
            if not allowed:
                raise PermissionDenied('Only admins or the class teacher can change the overall comment.')
            return school_id, student_id, None, None
        subject_id = int(subject_id)
        if not _can_manage_exam_scope(
            request, class_id=exam.class_obj_id, subject_id=subject_id, school_id=school_id,
        ):
            raise PermissionDenied('You can only change comments for your own class and subject.')
        mark = StudentMark.objects.filter(
            exam_subject__exam=exam, exam_subject__subject_id=subject_id,
            student_id=student_id, school_id=school_id,
        ).first()
        if not mark:
            raise ValidationError({'detail': 'No marks found for that student and subject.'})
        return school_id, student_id, subject_id, mark

    @action(detail=True, methods=['post'], url_path='edit-comment')
    def edit_comment(self, request, pk=None):
        """Save a hand-edited subject or overall comment (source becomes EDITED, so
        regeneration never overwrites it)."""
        exam = self.get_object()
        school_id, student_id, subject_id, mark = self._comment_target(request, exam)
        text = (request.data.get('comment') or '').strip()
        if len(text) > 800:
            return Response({'detail': 'Comment is too long (800 characters max).'}, status=400)
        now = timezone.now()
        if subject_id is None:
            StudentExamComment.objects.update_or_create(
                exam=exam, student_id=student_id, school_id=school_id,
                defaults={'comment': text, 'source': 'EDITED', 'generated_at': now, 'ai_model': None},
            )
        else:
            mark.ai_comment = text
            mark.ai_comment_source = 'EDITED' if text else None
            mark.ai_comment_generated_at = now if text else None
            mark.ai_model = None
            mark.save(update_fields=['ai_comment', 'ai_comment_source', 'ai_comment_generated_at', 'ai_model'])
        return Response({'saved': True, 'source': 'EDITED' if text else None})

    @action(detail=True, methods=['post'], url_path='regenerate-comment')
    def regenerate_comment(self, request, pk=None):
        """Regenerate ONE comment (explicit request, so it may replace a hand edit)."""
        exam = self.get_object()
        school_id, student_id, subject_id, mark = self._comment_target(request, exam)
        if subject_id is None:
            StudentExamComment.objects.filter(exam=exam, student_id=student_id, school_id=school_id).delete()
        else:
            mark.ai_comment = ''
            mark.ai_comment_source = None
            mark.ai_comment_generated_at = None
            mark.ai_model = None
            mark.save(update_fields=['ai_comment', 'ai_comment_source', 'ai_comment_generated_at', 'ai_model'])
        from schools.models import School
        from .ai_comments_service import ReportCardCommentGenerator
        result = ReportCardCommentGenerator(School.objects.get(id=school_id)).generate_for_exam(
            exam.id, only_student_id=student_id,
        )
        return Response(result)

    @action(detail=True, methods=['post'], url_path='populate-subjects')
    def populate_subjects(self, request, pk=None):
        """Re-sync exam subjects from the class's current ClassSubject assignments."""
        exam = self.get_object()
        school_id = _resolve_school_id(request)

        class_subjects = _exam_class_subjects(exam)

        existing_subject_ids = set(
            exam.exam_subjects.filter(is_active=True).values_list('subject_id', flat=True)
        )

        new_exam_subjects = [
            ExamSubject(school_id=school_id, exam=exam, subject=cs.subject)
            for cs in class_subjects
            if cs.subject_id not in existing_subject_ids
        ]

        created = []
        if new_exam_subjects:
            created = ExamSubject.objects.bulk_create(new_exam_subjects, ignore_conflicts=True)

        return Response({
            'added_count': len(created),
            'total_count': exam.exam_subjects.filter(is_active=True).count(),
        })

    @action(detail=True, methods=['get'])
    def results(self, request, pk=None):
        exam = self.get_object()
        school_id = _resolve_school_id(request)
        exam_subjects = exam.exam_subjects.filter(
            is_active=True
        ).select_related('subject')

        students, roll_by_student = _exam_roster(
            school_id,
            exam,
            session_class_id=_exam_section_param(
                request,
                school_id,
                exam
            ),
        )

        grade_scales = list(
            GradeScale.objects.filter(
                school_id=school_id,
                is_active=True,
            ).order_by('-min_percentage')
        )

        # Prefetch all marks in one query and build lookup dict
        all_marks = StudentMark.objects.filter(
            exam_subject__in=exam_subjects,
            school_id=school_id,
        ).select_related('exam_subject')

        marks_lookup = {
            (m.student_id, m.exam_subject_id): m
            for m in all_marks
        }

        overall_comments = {
            c.student_id: c
            for c in StudentExamComment.objects.filter(
                exam=exam,
                school_id=school_id
            )
        }

        results = []

        for student in students:
            marks_list = []

            total_obtained = Decimal('0')
            total_possible = Decimal('0')

            # Count actual failed subjects.
            # A subject is failed if:
            # 1. Student is absent
            # 2. Marks are below passing marks
            # 3. Marks are missing
            #failed_subjects = 0

            is_incomplete = False

            for es in exam_subjects:
                mark = marks_lookup.get(
                    (student.id, es.id)
                )

                obtained = (
                    mark.marks_obtained
                    if mark and not mark.is_absent
                    else None
                )

                is_absent = (
                    mark.is_absent
                    if mark
                    else False
                )

                # Missing marks (not absent) means the result
                # is incomplete.
                if obtained is None and not is_absent:
                    is_incomplete = True

                # Subject-level pass/fail
                #
                # Pass only when:
                # - marks exist
                # - student is not absent
                # - obtained marks >= passing marks
                #
                # Therefore:
                # 0 marks = Fail
                # Absent = Fail
                is_subject_pass = subject_is_pass(obtained, es.passing_marks)

                # Count failed subjects.
                #
                # Absent = Failed
                # Marks below passing = Failed
                # Missing marks = Failed for overall calculation,
                # while is_incomplete separately records that
                # the result is unfinished.
                #if not subject_is_pass:
                 #   failed_subjects += 1

                marks_list.append({
                    'subject_id': es.subject_id,
                    'subject_name': es.subject.name,
                    'total_marks': float(es.total_marks),
                    'passing_marks': float(es.passing_marks),
                    'marks_obtained': (
                        float(obtained)
                        if obtained is not None
                        else None
                    ),
                    'is_absent': is_absent,
                    'is_pass': is_subject_pass,
                    'ai_comment': (
                        mark.ai_comment
                        if mark
                        else ''
                    ),
                    'comment_source': (
                        (mark.ai_comment_source or None)
                        if mark
                        else None
                    ),
                    'comment_at': (
                        mark.ai_comment_generated_at.isoformat()
                        if mark
                        and mark.ai_comment_generated_at
                        else None
                    ),
                    'comment_model': (
                        (mark.ai_model or None)
                        if mark
                        else None
                    ),
                })

                # Only actual obtained marks contribute to
                # the percentage.
                if obtained is not None:
                    total_obtained += obtained
                    total_possible += es.total_marks
                else:
                    # The subject still contributes to the
                    # possible total, even if absent.
                    total_possible += es.total_marks

            overall_is_pass = calculate_overall_pass(marks_list, exam.fail_threshold_subjects)

            failed_subjects = sum(
                1 for subject in marks_list
                if not subject['is_pass']
            )
            percentage = (
                float(
                    total_obtained /
                    total_possible *
                    100
                )
                if total_possible > 0
                else 0
            )

            grade_label = GradeScale.grade_for(
                percentage,
                grade_scales
            )

            results.append({
                'student_id': student.id,
                'student_name': student.name,
                'roll_number': (
                    roll_by_student.get(student.id)
                    or placement_roll(None, student)
                ),
                'marks': marks_list,
                'total_obtained': float(total_obtained),
                'total_possible': float(total_possible),
                'percentage': round(percentage, 2),
                'grade': grade_label,

                # Overall exam-level result
                'is_pass': overall_is_pass,

                # Number of failed subjects
                'failed_subjects': failed_subjects,

                # Separately identify incomplete results
                'is_incomplete': is_incomplete,

                'overall_comment': (
                    overall_comments[student.id].comment
                    if student.id in overall_comments
                    else ''
                ),
                'overall_comment_source': (
                    overall_comments[student.id].source
                    if student.id in overall_comments
                    else None
                ),
                'overall_comment_model': (
                    overall_comments[student.id].ai_model
                    if student.id in overall_comments
                    else None
                ),
                'overall_comment_at': (
                    overall_comments[student.id].generated_at.isoformat()
                    if (
                        student.id in overall_comments
                        and overall_comments[student.id].generated_at
                    )
                    else None
                ),
            })

        # Dense ranking:
        # equal percentages share a rank and the next distinct
        # score gets the next rank (1,1,1,2).
        #
        # Students with incomplete results remain unranked.
        results.sort(
            key=lambda x: (
                x['is_incomplete'],
                -x['percentage']
            )
        )

        prev_pct = None
        current_rank = 0

        for r in results:
            if r['is_incomplete']:
                r['rank'] = None
                continue

            pct = round(
                r['percentage'],
                2
            )

            if pct != prev_pct:
                current_rank += 1
                prev_pct = pct

            r['rank'] = current_rank

        return Response({
            'exam': ExamSerializer(exam).data,
            'exam_type_weight': float(
                exam.exam_type.weight
            ),
            'subjects': ExamSubjectSerializer(
                exam_subjects,
                many=True
            ).data,
            'results': results,
        })


class ExamSubjectViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = ExamSubject.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ExamSubjectCreateSerializer
        return ExamSubjectSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def get_queryset(self):
        qs = super().get_queryset().select_related('school', 'exam', 'exam__exam_group', 'subject')
        qs = _apply_teacher_exam_scope(
            qs,
            self.request,
            class_field='exam__class_obj_id',
            subject_field='subject_id',
        )
        scope = resolve_class_scope(
            self.request,
            school_id=_resolve_school_id(self.request),
            class_param_names=('class_obj', 'class_id'),
        )
        if scope['invalid']:
            return qs.none()

        exam = self.request.query_params.get('exam')
        if exam:
            qs = qs.filter(exam_id=exam)
        class_obj = scope['class_obj_id']
        if class_obj:
            qs = qs.filter(exam__class_obj_id=class_obj)
        academic_year = scope['academic_year_id'] or self.request.query_params.get('academic_year')
        if academic_year:
            qs = qs.filter(exam__academic_year_id=academic_year)
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)
        return qs

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._sync_off_days(serializer.instance)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        self._sync_off_days(serializer.instance)

    def perform_destroy(self, instance):
        # exam_subject is CASCADE on papers: without this, taking a subject off an exam deleted its papers.
        instance.exam_papers.update(exam_subject=None)
        instance.delete()  # Cascades to StudentMark
        self._sync_off_days(instance)

    @staticmethod
    def _sync_off_days(exam_subject):
        sync_exam_off_days(exam_subject.school_id, exam_subject.exam.academic_year_id)

    @action(detail=True, methods=['get'], url_path='marks-roster',
            permission_classes=[IsAuthenticated, CanViewStudentData, HasSchoolAccess])
    def marks_roster(self, request, pk=None):
        """The students to enter marks for: id, name and roll number only. The students list shows a subject teacher
        nobody (it holds whole student records, for class teachers), so Marks Entry needs its own list."""
        exam_subject = self.get_object()
        sections = _check_marking_scope(request, exam_subject, exam_subject.school_id)
        students, roll_by_student = _exam_roster(exam_subject.school_id, exam_subject.exam, for_entry=True)
        mine = _students_in_sections(exam_subject.exam, sections, [s.id for s in students])
        return Response([
            {'id': s.id, 'name': s.name, 'roll_number': roll_by_student.get(s.id) or ''} for s in students if s.id in mine
        ])

    @action(detail=True, methods=['get', 'post', 'delete'], url_path='marking-scheme',
            permission_classes=[IsAuthenticated, CanViewStudentData, HasSchoolAccess])
    def marking_scheme(self, request, pk=None):
        """The questions marks are entered for (examinations/marking.py). POST {rows, paper?}; same people as marks entry."""
        from . import marking
        exam_subject = self.get_object()
        _check_marking_scope(request, exam_subject, exam_subject.school_id)
        if request.method != 'GET':
            paper = None
            try:
                rows = marking.clean_rows(request.data.get('rows')) if request.method == 'POST' else []
                paper_id = request.data.get('paper')
                if rows and paper_id:
                    paper = ExamPaper.objects.filter(
                        pk=paper_id, school_id=exam_subject.school_id, class_obj_id=exam_subject.exam.class_obj_id,
                        subject_id=exam_subject.subject_id,
                    ).first() if str(paper_id).isdigit() else None
                    if paper is None:
                        raise marking.MarkingError('This paper is not for this class and subject.')
                marking.save_scheme(exam_subject, rows, paper)
            except marking.MarkingError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        rows = exam_subject.marking_scheme or []
        return Response({
            'exam_subject': exam_subject.id,
            'rows': rows,
            'paper': exam_subject.marking_paper_id,
            'total_marks': marking.as_json(exam_subject.total_marks),
            'ready': marking.is_ready(exam_subject),
            # The lowest each maximum may be set to; a question listed here cannot be removed.
            'highest': {key: marking.as_json(value) for key, value in marking.highest_marks(exam_subject).items()},
        })


def _save_student_marks(school_id, exam_subject, to_save, errors, existing):
    """Write a subject's marks as one upsert instead of a lookup plus update_or_create
    per student (~5 round trips each, ~0.1s apiece to the Singapore DB). Falls back to
    the row-by-row path if the batch fails, so one bad row still only reports itself.
    Only the entered fields are updated: AI comments on existing marks are untouched.
    """
    from academic_sessions.models import StudentEnrollment

    if not to_save:
        return 0, 0
    exam = exam_subject.exam
    enrollment_by_student = {}
    for enrollment in StudentEnrollment.objects.filter(
        school_id=school_id, student_id__in=to_save,
        academic_year_id=exam.academic_year_id, class_obj_id=exam.class_obj_id,
    ).order_by('-is_active', '-created_at'):
        enrollment_by_student.setdefault(enrollment.student_id, enrollment)

    rows = [
        StudentMark(
            school_id=school_id, exam_subject=exam_subject, student_id=sid,
            enrollment=enrollment_by_student.get(sid), **values,
        )
        for sid, values in to_save.items()
    ]
    try:
        with transaction.atomic():
            StudentMark.objects.bulk_create(
                rows, update_conflicts=True, unique_fields=['school', 'exam_subject', 'student'],
                update_fields=['marks_obtained', 'question_marks', 'is_absent', 'remarks', 'entered_by', 'enrollment', 'updated_at'],
            )
    except Exception:
        return _save_student_marks_one_by_one(school_id, exam_subject, to_save, enrollment_by_student, errors)
    updated = sum(1 for sid in to_save if sid in existing)
    return len(to_save) - updated, updated


def _save_student_marks_one_by_one(school_id, exam_subject, to_save, enrollment_by_student, errors):
    created = updated = 0
    for student_id, values in to_save.items():
        try:
            _, was_created = StudentMark.objects.update_or_create(
                school_id=school_id, exam_subject=exam_subject, student_id=student_id,
                defaults={**values, 'enrollment': enrollment_by_student.get(student_id)},
            )
            if was_created:
                created += 1
            else:
                updated += 1
        except Exception as e:
            errors.append({'student_id': student_id, 'error': str(e)})
    return created, updated


class StudentMarkViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = StudentMark.objects.all()
    # Write access isn't admin-only: a teacher may enter marks for their own
    # class-teacher or assigned-subject scope. IsSchoolAdminOrReadOnly would
    # block that, so scoping is enforced per-action via _can_manage_exam_scope
    # in perform_create/perform_update/perform_destroy/bulk_entry instead.
    # CanViewStudentData keeps finance_manager/manager/staff/driver out of marks entirely.
    permission_classes = [IsAuthenticated, CanViewStudentData, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return StudentMarkCreateSerializer
        return StudentMarkSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def _check_exam_subject_scope(self, exam_subject, school_id, student=None):
        sections = _check_marking_scope(self.request, exam_subject, school_id)
        if student is not None and not _students_in_sections(exam_subject.exam, sections, [student.id]):
            raise PermissionDenied('You can only enter marks for the sections you teach.')
        return sections

    def _refuse_departed(self, exam_subject, student, school_id):
        if exam_subject is None or student is None:
            return
        errors = _departed_mark_errors(school_id, exam_subject.exam, [student.id])
        if errors:
            raise ValidationError({'student': [errors[student.id]]})

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        exam_subject = serializer.validated_data.get('exam_subject')
        self._check_exam_subject_scope(exam_subject, school_id, serializer.validated_data.get('student'))
        self._refuse_departed(exam_subject, serializer.validated_data.get('student'), school_id)
        serializer.validated_data['entered_by'] = self.request.user
        # TenantQuerySetMixin.perform_create resolves/validates school_id and saves.
        super().perform_create(serializer)

    def perform_update(self, serializer):
        school_id = _resolve_school_id(self.request)
        # The mark as it is and as it would be: changing its subject or student must not reach another teacher's.
        self._check_exam_subject_scope(serializer.instance.exam_subject, school_id, serializer.instance.student)
        exam_subject = serializer.validated_data.get('exam_subject', serializer.instance.exam_subject)
        self._check_exam_subject_scope(
            exam_subject, school_id, serializer.validated_data.get('student', serializer.instance.student),
        )
        self._refuse_departed(
            exam_subject, serializer.validated_data.get('student', serializer.instance.student), school_id,
        )
        from .marking import kept_question_marks
        old, data = serializer.instance, serializer.validated_data
        kept = kept_question_marks(
            old, data.get('marks_obtained', old.marks_obtained), data.get('is_absent', old.is_absent),
        )
        serializer.save(entered_by=self.request.user, question_marks=kept)

    def perform_destroy(self, instance):
        school_id = _resolve_school_id(self.request)
        self._check_exam_subject_scope(instance.exam_subject, school_id, instance.student)
        instance.delete()

    def get_queryset(self):
        qs = super().get_queryset().select_related(
            'school', 'exam_subject', 'exam_subject__subject',
            'exam_subject__exam', 'student', 'enrollment',
        )
        qs = _apply_teacher_exam_scope(
            qs,
            self.request,
            class_field='exam_subject__exam__class_obj_id',
            subject_field='exam_subject__subject_id',
        )
        scope = resolve_class_scope(
            self.request,
            school_id=_resolve_school_id(self.request),
            class_param_names=('class_obj', 'class_id'),
        )
        if scope['invalid']:
            return qs.none()

        exam_subject = self.request.query_params.get('exam_subject')
        if exam_subject:
            qs = qs.filter(exam_subject_id=exam_subject)
        student = self.request.query_params.get('student')
        if student:
            qs = qs.filter(student_id=student)
        class_obj = scope['class_obj_id']
        if class_obj:
            qs = qs.filter(exam_subject__exam__class_obj_id=class_obj)

        academic_year = scope['academic_year_id'] or self.request.query_params.get('academic_year')
        if academic_year:
            qs = qs.filter(exam_subject__exam__academic_year_id=academic_year)
        return qs

    @action(detail=False, methods=['post'])
    def bulk_entry(self, request):
        serializer = StudentMarkBulkEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        school_id = _resolve_school_id(request)
        exam_subject_id = serializer.validated_data['exam_subject_id']
        marks_data = serializer.validated_data['marks']

        try:
            exam_subject = ExamSubject.objects.get(
                pk=exam_subject_id, school_id=school_id,
            )
        except ExamSubject.DoesNotExist:
            return Response(
                {'detail': 'Exam subject not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        sections = self._check_exam_subject_scope(exam_subject, school_id)
        in_sections = _students_in_sections(
            exam_subject.exam, sections, [e.get('student_id') for e in marks_data if e.get('student_id')],
        )

        errors = []

        from students.models import Student

        departed_errors = _departed_mark_errors(
            school_id, exam_subject.exam, [e.get('student_id') for e in marks_data],
        )
        # Marks of a removed student stay on file, but nothing new may be saved for
        # them; the entry grid never lists them, so only a direct API call gets here.
        removed_ids = set(
            Student.all_objects.filter(
                school_id=school_id, deleted_at__isnull=False,
                id__in=[e.get('student_id') for e in marks_data if e.get('student_id')],
            ).values_list('id', flat=True)
        )

        from . import marking

        existing = {
            m.student_id: m
            for m in StudentMark.objects.filter(
                exam_subject=exam_subject, student_id__in=[e.get('student_id') for e in marks_data if e.get('student_id')],
            )
        }
        by_question = marking.is_ready(exam_subject)

        to_save = {}  # student_id -> values; a repeated student keeps the last entry
        for entry in marks_data:
            student_id = entry.get('student_id')
            marks_obtained = entry.get('marks_obtained')
            is_absent = entry.get('is_absent', False)
            remarks = entry.get('remarks', '')

            if sections is not None and student_id not in in_sections:
                errors.append({'student_id': student_id, 'error': 'You can only enter marks for the sections you teach.'})
                continue
            if student_id in removed_ids:
                errors.append({'student_id': student_id, 'error': 'This student has been removed; restore them first.'})
                continue
            if student_id in departed_errors:
                errors.append({'student_id': student_id, 'error': departed_errors[student_id]})
                continue

            old = existing.get(student_id)
            question_marks = None
            if entry.get('question_marks') is not None and not is_absent:
                try:
                    if not by_question:
                        raise marking.MarkingError('Marks by question are not set up for this subject, or do not add up to its total.')
                    question_marks = marking.clean_question_marks(entry['question_marks'], exam_subject.marking_scheme)
                except marking.MarkingError as exc:
                    errors.append({'student_id': student_id, 'error': str(exc)})
                    continue
                marks_obtained = marking.total_after(question_marks, exam_subject.marking_scheme, old)
                question_marks = question_marks or None
            elif marks_obtained is not None:
                try:
                    marks_obtained = marking.typed_mark(marks_obtained)
                except marking.MarkingError as exc:
                    errors.append({'student_id': student_id, 'error': str(exc)})
                    continue
                # bulk_create skips the serializer's range check, so enforce it here.
                if marks_obtained is not None and not 0 <= marks_obtained <= exam_subject.total_marks:
                    errors.append({
                        'student_id': student_id,
                        'error': f'Marks must be between 0 and {exam_subject.total_marks}.',
                    })
                    continue
                question_marks = marking.kept_question_marks(old, marks_obtained, is_absent)
            else:
                question_marks = marking.kept_question_marks(old, None, is_absent)
            to_save[student_id] = {
                'marks_obtained': None if is_absent else marks_obtained,
                'question_marks': question_marks,
                'is_absent': is_absent,
                'remarks': remarks,
                'entered_by': request.user,
            }

        created, updated = _save_student_marks(school_id, exam_subject, to_save, errors, existing)

        return Response({
            'created': created,
            'updated': updated,
            'errors': errors,
            'message': f'{created + updated} marks saved.',
        })

    @action(detail=False, methods=['get'])
    def download_template(self, request):
        """Generate Excel template pre-filled with student names for marks entry."""
        school_id = _resolve_school_id(request)
        exam_subject_id = request.query_params.get('exam_subject_id')
        if not exam_subject_id:
            return Response(
                {'detail': 'exam_subject_id param required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            exam_subject = ExamSubject.objects.select_related(
                'exam', 'exam__class_obj', 'subject',
            ).get(pk=exam_subject_id, school_id=school_id)
        except ExamSubject.DoesNotExist:
            return Response(
                {'detail': 'Exam subject not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        sections = self._check_exam_subject_scope(exam_subject, school_id)

        # Same roster as results: the exam's year and, for a section exam, its
        # section. This matched the Student snapshot class plus an enrollment
        # in the year in *any* class, and listed every section's students.
        students, roll_by_student = _exam_roster(school_id, exam_subject.exam, for_entry=True)
        mine = _students_in_sections(exam_subject.exam, sections, [s.id for s in students])
        students = [s for s in students if s.id in mine]

        # Also check for existing marks
        existing_marks = {
            m.student_id: m
            for m in StudentMark.objects.filter(
                school_id=school_id,
                exam_subject=exam_subject,
            )
        }

        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Marks Entry'

        # Header info rows
        header_font = Font(bold=True, size=12)
        info_font = Font(size=10, color='555555')
        ws.merge_cells('A1:E1')
        ws['A1'] = f'Marks Entry - {exam_subject.exam.name}'
        ws['A1'].font = header_font
        from academic_sessions.utils import resolve_class_display_name

        ws.merge_cells('A2:E2')
        ws['A2'] = (
            f'Subject: {exam_subject.subject.name} | '
            f'Class: {resolve_class_display_name(exam_subject.exam.school_id, exam_subject.exam.academic_year_id, exam_subject.exam.class_obj)} | '
            f'Total Marks: {exam_subject.total_marks} | '
            f'Passing: {exam_subject.passing_marks}'
        )
        ws['A2'].font = info_font

        # Hidden metadata row for upload parsing
        ws['A3'] = 'exam_subject_id'
        ws['B3'] = str(exam_subject.id)
        ws.row_dimensions[3].hidden = True

        # Column headers
        # by_question=1: one column per question before the marks column, which then adds them up. The hidden row 3 holds
        # each question's key, so the upload knows the columns however the headings are edited.
        from . import marking
        question_rows = []
        if request.query_params.get('by_question') in ('1', 'true') and marking.is_ready(exam_subject):
            question_rows = exam_subject.marking_scheme
        for col_idx, row in enumerate(question_rows, 4):
            ws.cell(row=3, column=col_idx, value=f"question:{row['key']}")
        marks_col = 4 + len(question_rows)

        headers = ['Student ID', 'Roll Number', 'Student Name', *[f"{'Q' if row['label'][:1].isdigit() else ''}{row['label']} ({row['max']})" for row in question_rows],
                   f'Marks (out of {exam_subject.total_marks})', 'Absent (Y/N)', 'Remarks']
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        header_font_white = Font(bold=True, color='FFFFFF', size=10)
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin'),
        )

        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=4, column=col_idx, value=header)
            cell.font = header_font_white
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')
            cell.border = thin_border

        # Student rows
        for row_idx, student in enumerate(students, 5):
            existing = existing_marks.get(student.id)
            ws.cell(row=row_idx, column=1, value=student.id).border = thin_border
            ws.cell(row=row_idx, column=2, value=roll_by_student.get(student.id) or '').border = thin_border
            name_cell = ws.cell(row=row_idx, column=3, value=student.name)
            name_cell.border = thin_border
            name_cell.font = Font(size=10)

            given = (existing.question_marks if existing else None) or {}
            for col_idx, row in enumerate(question_rows, 4):
                question_cell = ws.cell(row=row_idx, column=col_idx, value=given.get(row['key']))
                question_cell.border = thin_border
                question_cell.alignment = Alignment(horizontal='center')

            marks_cell = ws.cell(row=row_idx, column=marks_col)
            if question_rows:
                first = f"{openpyxl.utils.get_column_letter(4)}{row_idx}"
                last = f"{openpyxl.utils.get_column_letter(marks_col - 1)}{row_idx}"
                marks_cell.value = f'=IF(COUNT({first}:{last})={len(question_rows)},SUM({first}:{last}),"")'
            elif existing and existing.marks_obtained is not None:
                marks_cell.value = float(existing.marks_obtained)
            marks_cell.border = thin_border
            marks_cell.alignment = Alignment(horizontal='center')

            absent_cell = ws.cell(row=row_idx, column=marks_col + 1)
            if existing and existing.is_absent:
                absent_cell.value = 'Y'
            absent_cell.border = thin_border
            absent_cell.alignment = Alignment(horizontal='center')

            remarks_cell = ws.cell(row=row_idx, column=marks_col + 2)
            if existing and existing.remarks:
                remarks_cell.value = existing.remarks
            remarks_cell.border = thin_border

        # Column widths
        ws.column_dimensions['A'].width = 12
        ws.column_dimensions['B'].width = 14
        ws.column_dimensions['C'].width = 30
        for col_idx, width in enumerate([*[10] * len(question_rows), 20, 14, 25], 4):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width
        if question_rows:
            ws.freeze_panes = 'D5'

        # Lock student ID and name columns (read-only visual cue)
        lock_fill = PatternFill(start_color='F2F2F2', end_color='F2F2F2', fill_type='solid')
        for row_idx in range(5, 5 + len(students)):
            ws.cell(row=row_idx, column=1).fill = lock_fill
            ws.cell(row=row_idx, column=2).fill = lock_fill
            ws.cell(row=row_idx, column=3).fill = lock_fill

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        filename = (
            f'Marks_Template_{exam_subject.exam.name}_'
            f'{exam_subject.subject.code}.xlsx'
        ).replace(' ', '_')

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    @action(detail=False, methods=['get'], url_path='my-classes')
    def my_classes(self, request):
        """The classes a teacher enters marks for: class teacher of, or teaches a subject in. ``session_class_ids``
        are the sections, or null for the whole class. Not lesson-plans/my_classes: that one needs the LMS module."""
        from academic_sessions.utils import get_session_class_label_map, resolve_current_academic_year_id
        from academics.models import ClassSubject, ClassTeacherAssignment
        from students.models import Class

        if get_effective_role(request) != 'TEACHER':
            return Response([])
        school_id = _resolve_school_id(request)
        year_id = request.query_params.get('academic_year')
        if year_id and not year_id.isdigit():
            raise ValidationError({'academic_year': 'Must be a number.'})
        year_id = year_id or resolve_current_academic_year_id(school_id)
        mine = Q(school_id=school_id, teacher__user=request.user, is_active=True)
        if year_id:
            mine &= Q(academic_year_id=year_id) | Q(academic_year__isnull=True)
        sections = {}
        for model in (ClassTeacherAssignment, ClassSubject):
            for class_id, section_id in model.objects.filter(mine).values_list('class_obj_id', 'session_class_id'):
                sections.setdefault(class_id, set()).add(section_id)
        classes = list(Class.objects.filter(id__in=sections, is_active=True).order_by('grade_level', 'section', 'name'))
        labels = get_session_class_label_map(school_id, year_id, [c.id for c in classes])
        return Response([{
            'id': c.id,
            'name': labels[c.id]['name'] if labels.get(c.id) else c.name,
            'section': labels[c.id]['section'] if labels.get(c.id) else c.section,
            'grade_level': c.grade_level,
            'session_class_ids': None if None in sections[c.id] else sorted(sections[c.id]),
        } for c in classes])

    @action(detail=False, methods=['get'])
    def by_student(self, request):
        student_id = request.query_params.get('student_id')
        if not student_id:
            return Response(
                {'detail': 'student_id param required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = self.get_queryset().filter(student_id=student_id)
        serializer = StudentMarkSerializer(qs, many=True)
        return Response(serializer.data)


class GradeScaleViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'examinations'
    queryset = GradeScale.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return GradeScaleCreateSerializer
        return GradeScaleSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['school_id'] = _resolve_school_id(self.request)
        return ctx

    def get_queryset(self):
        qs = super().get_queryset()
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)
        return qs

    @cached_api('grade_scales', timeout=180)
    def list(self, request, *args, **kwargs):
        # Small, slow-changing reference list; invalidated by examinations/signals.py.
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        # (school, grade_label) is unique and delete only deactivates, so re-adding a deleted
        # grade revives that row instead of failing with an IntegrityError.
        school_id = _resolve_school_id(self.request)
        label = serializer.validated_data.get('grade_label')
        old = GradeScale.objects.filter(school_id=school_id, grade_label=label, is_active=False).first()
        if old is None:
            return super().perform_create(serializer)
        for field, value in serializer.validated_data.items():
            setattr(old, field, value)
        old.is_active = True
        old.save()
        serializer.instance = old

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save()


class StudentTermAssessmentView(ModuleAccessMixin, APIView):
    """
    Skills/behaviour ratings + remarks for one student's academic year + month (upsert).
    GET  ?student_id=&academic_year=&month= -> existing row, or a blank shape if none yet.
    POST {student, academic_year, month, ...ratings, teacher_remark, principal_remark} -> create/update.
    """
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanManageStudentAssessments, HasSchoolAccess]

    RATING_FIELDS = [
        'listening', 'speaking', 'writing', 'reading', 'participation', 'confidence', 'social_skills',
        'discipline', 'respect', 'teamwork', 'class_participation', 'responsibility',
    ]

    @staticmethod
    def _parse_month(raw_month):
        try:
            month = int(raw_month)
        except (TypeError, ValueError):
            return None
        return month if 1 <= month <= 12 else None

    def _teacher_can_access_class(self, request, school_id, academic_year_id, class_obj_id=None, session_class_id=None):
        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True
        if role != 'TEACHER':
            return False

        scope = get_teacher_combined_scope(request, school_id=school_id, academic_year_id=academic_year_id)
        allowed_class_ids = set(scope.get('all_class_ids', set()))
        allowed_session_ids = set(scope.get('full_session_class_ids', set()))

        if session_class_id:
            return int(session_class_id) in allowed_session_ids or int(class_obj_id or 0) in allowed_class_ids
        if class_obj_id:
            return int(class_obj_id) in allowed_class_ids
        return False

    def _teacher_can_access_student(self, request, school_id, student_id, academic_year_id):
        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True
        if role != 'TEACHER':
            return False

        from academic_sessions.models import StudentEnrollment

        enrollment = StudentEnrollment.objects.filter(
            school_id=school_id,
            student_id=student_id,
            academic_year_id=academic_year_id,
            is_active=True,
        ).select_related('session_class', 'class_obj').first()
        if not enrollment:
            return False

        return self._teacher_can_access_class(
            request,
            school_id,
            academic_year_id,
            class_obj_id=enrollment.class_obj_id,
            session_class_id=enrollment.session_class_id,
        )

    def _build_defaults(self, request, row, existing=None):
        role = get_effective_role(request)
        defaults = {
            field: (None if row.get(field) in (None, '') else row.get(field))
            for field in self.RATING_FIELDS
        }
        defaults['teacher_remark'] = row.get('teacher_remark', '')
        if role in ADMIN_ROLES:
            defaults['principal_remark'] = row.get('principal_remark', '')
        elif existing is not None:
            defaults['principal_remark'] = existing.principal_remark or ''
        else:
            defaults['principal_remark'] = ''
        defaults['updated_by'] = request.user
        return defaults

    def _reject_no_access(self):
        return Response({'detail': 'You are not assigned to this student/class for the selected academic year.'}, status=403)

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        student_id = request.query_params.get('student_id')
        academic_year_id = request.query_params.get('academic_year')
        month = self._parse_month(request.query_params.get('month'))
        if not student_id or not academic_year_id or month is None:
            return Response({'error': 'student_id, academic_year, and month (1-12) are required'}, status=400)

        if not self._teacher_can_access_student(request, school_id, student_id, academic_year_id):
            return self._reject_no_access()

        assessment = StudentTermAssessment.objects.filter(
            school_id=school_id,
            student_id=student_id,
            academic_year_id=academic_year_id,
            month=month,
        ).first()
        if not assessment:
            blank = {f: None for f in self.RATING_FIELDS}
            blank.update({
                'exists': False,
                'student': int(student_id),
                'academic_year': int(academic_year_id),
                'month': month,
                'teacher_remark': '', 'principal_remark': '',
            })
            return Response(blank)

        data = StudentTermAssessmentSerializer(assessment).data
        data['exists'] = True
        return Response(data)

    def post(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        student_id = request.data.get('student')
        academic_year_id = request.data.get('academic_year')
        month = self._parse_month(request.data.get('month'))
        if not student_id or not academic_year_id or month is None:
            return Response({'error': 'student, academic_year, and month (1-12) are required'}, status=400)

        if not self._teacher_can_access_student(request, school_id, student_id, academic_year_id):
            return self._reject_no_access()

        existing = StudentTermAssessment.objects.filter(
            school_id=school_id,
            student_id=student_id,
            academic_year_id=academic_year_id,
            month=month,
        ).first()
        defaults = self._build_defaults(request, request.data, existing=existing)

        assessment, _created = StudentTermAssessment.objects.update_or_create(
            school_id=school_id,
            student_id=student_id,
            academic_year_id=academic_year_id,
            month=month,
            defaults=defaults,
        )
        data = StudentTermAssessmentSerializer(assessment).data
        data['exists'] = True
        return Response(data)


class StudentTermAssessmentRosterView(ModuleAccessMixin, APIView):
    """
    Class/month roster for student assessments.
    GET ?academic_year=&month=&session_class= (or class_obj=) -> one row per enrolled student
    with existing monthly assessment data merged in.
    """
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanManageStudentAssessments, HasSchoolAccess]

    RATING_FIELDS = StudentTermAssessmentView.RATING_FIELDS

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        academic_year_id = request.query_params.get('academic_year')
        month = StudentTermAssessmentView._parse_month(request.query_params.get('month'))
        session_class_id = request.query_params.get('session_class')
        class_obj_id = request.query_params.get('class_obj')

        if not academic_year_id or month is None:
            return Response({'error': 'academic_year and month (1-12) are required'}, status=400)
        if not session_class_id and not class_obj_id:
            return Response({'error': 'session_class or class_obj is required'}, status=400)

        if not StudentTermAssessmentView()._teacher_can_access_class(
            request,
            school_id,
            academic_year_id,
            class_obj_id=class_obj_id,
            session_class_id=session_class_id,
        ):
            return Response({'detail': 'You are not assigned to this class for the selected academic year.'}, status=403)

        from academic_sessions.models import StudentEnrollment

        enrollments = StudentEnrollment.objects.filter(
            school_id=school_id,
            academic_year_id=academic_year_id,
            is_active=True,
        ).select_related('student', 'session_class', 'class_obj')

        if session_class_id:
            enrollments = enrollments.filter(session_class_id=session_class_id)
        else:
            enrollments = enrollments.filter(class_obj_id=class_obj_id)

        # roll_number is text, so the DB sorts 1, 10, 11, 2; sort by its number
        # instead (blank/non-numeric rolls last, by name).
        def _roll_key(e):
            roll = str(e.roll_number or '').strip()
            return (0, int(roll), e.student.name or '') if roll.isdigit() else (1, roll, e.student.name or '')
        enrollments = sorted(enrollments, key=_roll_key)
        student_ids = [e.student_id for e in enrollments]

        assessments = StudentTermAssessment.objects.filter(
            school_id=school_id,
            academic_year_id=academic_year_id,
            month=month,
            student_id__in=student_ids,
        ).select_related('updated_by')
        assessments_by_student = {row.student_id: row for row in assessments}

        results = []
        for enrollment in enrollments:
            assessment = assessments_by_student.get(enrollment.student_id)
            if assessment:
                row = StudentTermAssessmentSerializer(assessment).data
                row['exists'] = True
            else:
                row = {f: None for f in self.RATING_FIELDS}
                row.update({
                    'exists': False,
                    'student': enrollment.student_id,
                    'academic_year': int(academic_year_id),
                    'month': month,
                    'teacher_remark': '',
                    'principal_remark': '',
                    'updated_by': None,
                    'updated_by_name': None,
                    'updated_at': None,
                })

            row['student_name'] = enrollment.student.name
            row['roll_number'] = enrollment.roll_number
            row['enrollment_id'] = enrollment.id
            row['class_obj'] = enrollment.class_obj_id
            row['session_class'] = enrollment.session_class_id
            results.append(row)

        return Response({
            'academic_year': int(academic_year_id),
            'month': month,
            'class_obj': int(class_obj_id) if class_obj_id else None,
            'session_class': int(session_class_id) if session_class_id else None,
            'count': len(results),
            'results': results,
        })


class StudentTermAssessmentBulkSaveView(ModuleAccessMixin, APIView):
    """
    Bulk upsert student assessments for a selected class + month.
    POST {
      academic_year, month, session_class|class_obj,
      assessments: [{student, ...rating_fields, teacher_remark, principal_remark}]
    }
    """
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanManageStudentAssessments, HasSchoolAccess]

    RATING_FIELDS = StudentTermAssessmentView.RATING_FIELDS

    def post(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        academic_year_id = request.data.get('academic_year')
        month = StudentTermAssessmentView._parse_month(request.data.get('month'))
        session_class_id = request.data.get('session_class')
        class_obj_id = request.data.get('class_obj')
        rows = request.data.get('assessments') or []

        if not academic_year_id or month is None:
            return Response({'error': 'academic_year and month (1-12) are required'}, status=400)
        if not session_class_id and not class_obj_id:
            return Response({'error': 'session_class or class_obj is required'}, status=400)
        if not isinstance(rows, list):
            return Response({'error': 'assessments must be a list'}, status=400)

        if not StudentTermAssessmentView()._teacher_can_access_class(
            request,
            school_id,
            academic_year_id,
            class_obj_id=class_obj_id,
            session_class_id=session_class_id,
        ):
            return Response({'detail': 'You are not assigned to this class for the selected academic year.'}, status=403)

        from academic_sessions.models import StudentEnrollment

        enrollments = StudentEnrollment.objects.filter(
            school_id=school_id,
            academic_year_id=academic_year_id,
            is_active=True,
        )
        if session_class_id:
            enrollments = enrollments.filter(session_class_id=session_class_id)
        else:
            enrollments = enrollments.filter(class_obj_id=class_obj_id)

        allowed_student_ids = set(enrollments.values_list('student_id', flat=True))
        if not allowed_student_ids:
            return Response({
                'error': 'No active enrollments found for selected class and academic year',
            }, status=400)

        created = 0
        updated = 0
        errors = []
        saved_results = []

        existing_map = {
            row.student_id: row
            for row in StudentTermAssessment.objects.filter(
                school_id=school_id,
                academic_year_id=academic_year_id,
                month=month,
                student_id__in=allowed_student_ids,
            )
        }

        with transaction.atomic():
            for index, row in enumerate(rows):
                student_id = row.get('student')
                if not student_id:
                    errors.append({'index': index, 'error': 'student is required'})
                    continue
                if student_id not in allowed_student_ids:
                    errors.append({
                        'index': index,
                        'student': student_id,
                        'error': 'student is not enrolled in selected class/academic_year',
                    })
                    continue

                defaults = StudentTermAssessmentView()._build_defaults(request, row, existing=existing_map.get(student_id))

                obj, was_created = StudentTermAssessment.objects.update_or_create(
                    school_id=school_id,
                    student_id=student_id,
                    academic_year_id=academic_year_id,
                    month=month,
                    defaults=defaults,
                )
                if was_created:
                    created += 1
                else:
                    updated += 1

                payload = StudentTermAssessmentSerializer(obj).data
                payload['exists'] = True
                saved_results.append(payload)

        return Response({
            'academic_year': int(academic_year_id),
            'month': month,
            'class_obj': int(class_obj_id) if class_obj_id else None,
            'session_class': int(session_class_id) if session_class_id else None,
            'submitted_count': len(rows),
            'created': created,
            'updated': updated,
            'error_count': len(errors),
            'errors': errors,
            'results': saved_results,
        })


class StudentTermAssessmentAIRemarkView(ModuleAccessMixin, APIView):
    """
    Draft a teacher/principal remark from a student's current skill/behaviour ratings.
    POST {ratings: {field_label: rating_value(1-5)}, remark_type: 'teacher'|'principal'} -> {remark, fallback}
    """
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanManageStudentAssessments, HasSchoolAccess]

    def post(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        ratings = request.data.get('ratings')
        remark_type = request.data.get('remark_type') or 'teacher'
        if not isinstance(ratings, dict):
            return Response({'error': 'ratings (object) is required'}, status=400)
        if remark_type not in ('teacher', 'principal'):
            return Response({'error': "remark_type must be 'teacher' or 'principal'"}, status=400)

        from .ai_comments_service import generate_term_assessment_remark

        from schools.models import School
        remark, fallback = generate_term_assessment_remark(
            ratings, remark_type=remark_type,
            school=School.objects.filter(id=school_id).first(),
            other_remark=request.data.get('teacher_remark') or '',
        )
        if remark is None:
            return Response(
                {'error': 'Rate at least one skill or behaviour before requesting an AI suggestion.'},
                status=400,
            )
        return Response({'remark': remark, 'fallback': fallback})


REPORT_CARD_MAX_EXAMS = 4


def _exam_sort_key(exam):
    """Tests, then exams, each oldest -> newest; the last one is a report card's main exam, so a test added by hand
    never takes that place from an exam. Needs exam_type."""
    return (not exam.exam_type.is_test, exam.end_date or exam.start_date or date.min, exam.start_date or date.min, exam.id)


def _parse_exam_ids(value):
    if value in (None, ''):
        return []
    if isinstance(value, str):
        value = [x for x in value.split(',') if x.strip()]
    return list(value)


def _report_exams_for(school_id, class_obj_id, year_id, exam_ids, published_only=False,
                      session_class_id=None):
    """The exams on one report card, oldest first, validated against the student's class
    and year. The last one is the main exam. Raises ValidationError on anything invalid.
    With session_class_id, a sibling section's section-only exams are not available."""
    try:
        ids = sorted({int(x) for x in exam_ids})
    except (TypeError, ValueError):
        raise ValidationError({'exam_ids': 'Must be a list of exam ids.'})
    if not ids:
        raise ValidationError({'exam_ids': 'Pick at least one exam.'})
    if len(ids) > REPORT_CARD_MAX_EXAMS:
        raise ValidationError({'exam_ids': f'A report card can combine at most {REPORT_CARD_MAX_EXAMS} exams.'})
    qs = Exam.objects.filter(
        school_id=school_id, class_obj_id=class_obj_id, academic_year_id=year_id,
        is_active=True, pk__in=ids,
    ).select_related('exam_type', 'academic_year', 'term')
    if session_class_id:
        qs = qs.filter(Q(session_class__isnull=True) | Q(session_class_id=session_class_id))
    if published_only:
        qs = qs.filter(status=Exam.Status.PUBLISHED)
    found = sorted(qs, key=_exam_sort_key)
    if len(found) != len(ids):
        raise ValidationError({'exam_ids': 'One or more exams are not available for this student.'})
    return found


class ReportCardView(ModuleAccessMixin, APIView):
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanViewExamResults, HasSchoolAccess]

    @staticmethod
    def _months_in_range(start_date, end_date):
        """Calendar month numbers spanned by [start_date, end_date], in chronological
        order (duplicates if the range exceeds 12 months, which we don't expect here)."""
        months = []
        cur = date(start_date.year, start_date.month, 1)
        end = date(end_date.year, end_date.month, 1)
        while cur <= end:
            months.append(cur.month)
            cur = date(cur.year + 1, 1, 1) if cur.month == 12 else date(cur.year, cur.month + 1, 1)
        return months

    # The 12 fields a teacher rates on the Assessments page (1-5 stars each),
    # grouped the same way that page groups them.
    ASSESSMENT_SKILL_FIELDS = [
        ('listening', 'Listening'), ('speaking', 'Speaking'), ('writing', 'Writing'),
        ('reading', 'Reading'), ('participation', 'Participation'), ('confidence', 'Confidence'),
        ('social_skills', 'Social Skills'),
    ]
    ASSESSMENT_BEHAVIOUR_FIELDS = [
        ('discipline', 'Discipline'), ('respect', 'Respect'), ('teamwork', 'Teamwork'),
        ('class_participation', 'Class Participation'), ('responsibility', 'Responsibility'),
    ]

    @staticmethod
    def _compute_overall_stats(student_id, exams, es_by_exam, marks_by_key, weighted):
        """A student's result on this card, keyed so it can run once per classmate for
        ranking as well as for the report's own student. `exams` is oldest -> newest and
        the last one is the main exam.

        Not weighted: the main exam alone. Weighted: earlier exams count too, each by its
        exam-type weight (normalised over the exams the student actually has marks for).
        obtained/possible are always the main exam's; only percentage blends."""
        main = exams[-1]

        def exam_totals(exam):
            obtained, possible, has_marks = Decimal('0'), Decimal('0'), False
            for es_item in es_by_exam.get(exam.id, []):
                mark = marks_by_key.get((student_id, es_item.id))
                if mark is not None:
                    has_marks = True
                if mark and mark.marks_obtained is not None and not mark.is_absent:
                    obtained += mark.marks_obtained
                possible += es_item.total_marks
            return obtained, possible, has_marks

        main_obtained, main_possible, _ = exam_totals(main)
        if not weighted:
            if main_possible <= 0:
                return None
            return {
                'obtained': float(main_obtained), 'possible': float(main_possible),
                'percentage': float(main_obtained / main_possible * 100),
            }

        weighted_sum, total_weight = Decimal('0'), Decimal('0')
        for exam in exams:
            obtained, possible, has_marks = exam_totals(exam)
            if not has_marks or possible <= 0:
                continue
            weight = exam.exam_type.weight
            weighted_sum += (obtained / possible * 100) * weight
            total_weight += weight
        if total_weight <= 0:
            return None
        return {
            'obtained': float(main_obtained), 'possible': float(main_possible),
            'percentage': float(weighted_sum / total_weight),
        }

    @staticmethod
    def _subject_result_pct(student_id, subj_id, exams, es_by_exam, marks_by_key, weighted):
        """One subject's result %: the main exam's, or (weighted) the exam-type-weighted
        blend across the exams where the student has a mark row for that subject."""

        def pct_for(exam):
            for es_item in es_by_exam.get(exam.id, []):
                if es_item.subject_id == subj_id:
                    mark = marks_by_key.get((student_id, es_item.id))
                    got = mark.marks_obtained if mark and mark.marks_obtained is not None and not mark.is_absent else Decimal('0')
                    return mark is not None, (got / es_item.total_marks * 100) if es_item.total_marks > 0 else None
            return False, None

        if not weighted:
            _, pct = pct_for(exams[-1])
            return float(pct) if pct is not None else None
        weighted_sum, total_weight = Decimal('0'), Decimal('0')
        for exam in exams:
            has_mark, pct = pct_for(exam)
            if not has_mark or pct is None:
                continue
            weighted_sum += pct * exam.exam_type.weight
            total_weight += exam.exam_type.weight
        return float(weighted_sum / total_weight) if total_weight > 0 else None

    @staticmethod
    def _print_details(student, enrollment, main_exam):
        """Promotion status + hand-set print details for this report. Both follow the
        main exam: promotion only applies when it is a final exam type (otherwise it is
        always NOT_APPLICABLE and the card hides it)."""
        applicable = bool(main_exam and main_exam.exam_type.is_final)
        promotion = ReportCardPromotion.objects.filter(
            student=student, academic_year_id=enrollment.academic_year_id,
        ).first() if applicable else None
        override = ReportCardOverride.objects.filter(student=student, exam=main_exam).first() if main_exam else None
        return {
            'promotion_applicable': applicable,
            'promotion_status': promotion.status if promotion else ReportCardPromotion.Status.NOT_APPLICABLE,
            'issue_date': override.issue_date.isoformat() if override and override.issue_date else None,
            'signature_labels': override.signature_labels if override else {},
        }

    def get(self, request):
        student_id = request.query_params.get('student_id')
        academic_year_id = request.query_params.get('academic_year_id')
        term_id = request.query_params.get('term_id')
        enrollment_id = request.query_params.get('enrollment_id')

        if not student_id:
            return Response({'detail': 'student_id required.'}, status=400)
        if not academic_year_id and not enrollment_id:
            return Response(
                {'detail': 'academic_year_id or enrollment_id is required.'},
                status=400,
            )

        school_id = _resolve_school_id(request)

        from students.models import Student
        from academic_sessions.models import StudentEnrollment
        try:
            student = Student.objects.select_related('class_obj', 'school').get(
                pk=student_id, school_id=school_id,
            )
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=404)

        enrollment_qs = StudentEnrollment.objects.select_related('class_obj', 'academic_year', 'session_class').filter(
            school_id=school_id,
            student_id=student.id,
        )
        if enrollment_id:
            enrollment_qs = enrollment_qs.filter(pk=enrollment_id)
        else:
            enrollment_qs = enrollment_qs.filter(academic_year_id=academic_year_id)

        enrollment = enrollment_qs.order_by('-created_at').first()
        if not enrollment:
            return Response(
                {'detail': 'No enrollment found for the selected student/session.'},
                status=404,
            )

        # Exams on this card, oldest first. The last is the main exam: it alone drives
        # totals, position and everything else printed as a result; earlier ones are shown
        # as history (unless weighting is on, which blends them). Without exam_ids the card
        # is the latest exam only (of term_id when given) - never a combination.
        # Staff can preview marks before results are announced (flagged is_draft below);
        # any other role only ever sees announced results.
        from users.models import User as _User
        staff_roles = {
            _User.Role.SUPER_ADMIN, _User.Role.SCHOOL_ADMIN, _User.Role.PRINCIPAL,
            _User.Role.MANAGER, _User.Role.TEACHER, _User.Role.STAFF,
        }
        published_only = request.user.role not in staff_roles
        raw_exam_ids = _parse_exam_ids(request.query_params.get('exam_ids'))
        if raw_exam_ids:
            exams = _report_exams_for(
                school_id, enrollment.class_obj_id, enrollment.academic_year_id, raw_exam_ids, published_only,
                session_class_id=enrollment.session_class_id,
            )
        else:
            # Tests are only on a card when someone picks them.
            fallback = Exam.objects.filter(
                exam_type__is_test=False, school_id=school_id, class_obj=enrollment.class_obj, is_active=True,
                academic_year_id=enrollment.academic_year_id,
            ).filter(
                Q(session_class__isnull=True) | Q(session_class_id=enrollment.session_class_id)
            ).select_related('exam_type', 'academic_year', 'term')
            if published_only:
                fallback = fallback.filter(status=Exam.Status.PUBLISHED)
            if term_id:
                fallback = fallback.filter(term_id=term_id)
            exams = sorted(fallback, key=_exam_sort_key)[-1:]
        main_exam = exams[-1] if exams else None

        grade_scales = list(GradeScale.objects.filter(
            school_id=school_id, is_active=True,
        ).order_by('-min_percentage'))

        # Prefetch all exam subjects and marks for this student in one query
        all_exam_subjects = ExamSubject.objects.filter(
            exam__in=exams, is_active=True,
        ).select_related('subject')
        student_marks = StudentMark.objects.filter(
            exam_subject__in=all_exam_subjects,
            student=student,
            school_id=school_id,
        )
        marks_lookup = {m.exam_subject_id: m for m in student_marks}

        # Group exam subjects by exam
        es_by_exam = {}
        for es in all_exam_subjects:
            es_by_exam.setdefault(es.exam_id, []).append(es)

        all_subjects = {}
        exam_data = []

        for exam in exams:
            exam_subjects = es_by_exam.get(exam.id, [])
            exam_marks = {}

            for es in exam_subjects:
                if es.subject_id not in all_subjects:
                    all_subjects[es.subject_id] = es.subject.name

                mark = marks_lookup.get(es.id)
                exam_marks[es.subject_id] = {
                    'total_marks': float(es.total_marks),
                    'marks_obtained': float(mark.marks_obtained) if mark and mark.marks_obtained is not None else None,
                    'is_absent': mark.is_absent if mark else False,
                    'ai_comment': mark.ai_comment if mark else '',
                }

            exam_data.append({
                'exam_id': exam.id,
                'exam_name': exam.name,
                'exam_type': exam.exam_type.name,
                'term': exam.term.name if exam.term else None,
                'weight': float(exam.exam_type.weight),
                'is_main': exam.id == main_exam.id,
                'end_date': (exam.end_date or exam.start_date).isoformat() if (exam.end_date or exam.start_date) else None,
                'marks': exam_marks,
            })

        # Determine weighted vs simple calculation
        from schools.models import School
        school = School.objects.get(pk=school_id)
        use_weighted = (school.exam_config or {}).get('weighted_average_enabled', False)
        # A single exam is always just that exam; only a multi-exam card can blend.
        weighted_calc = use_weighted and len(exams) > 1

        # Rank and class average are among the student's own section.
        class_students, _roll_by_student = _class_roster(
            school_id, enrollment.class_obj_id, enrollment.academic_year_id,
            as_of_date=(main_exam.start_date or main_exam.end_date) if main_exam else None,
            session_class_id=enrollment.session_class_id,
            admitted_by_date=(main_exam.end_date or main_exam.start_date) if main_exam else None,
        )
        class_marks = StudentMark.objects.filter(exam_subject__in=all_exam_subjects, school_id=school_id)
        marks_by_key = {(m.student_id, m.exam_subject_id): m for m in class_marks}

        own_stats = self._compute_overall_stats(student.id, exams, es_by_exam, marks_by_key, weighted_calc) if exams else None
        grand_total_obtained = Decimal(str(own_stats['obtained'])) if own_stats else Decimal('0')
        grand_total_possible = Decimal(str(own_stats['possible'])) if own_stats else Decimal('0')
        overall_pct = own_stats['percentage'] if own_stats else 0

        overall_grade = GradeScale.grade_for(overall_pct, grade_scales)

        # Subject rows come from the main exam; earlier exams only add their columns
        # (exam_data above). Pass/fail is the main exam's own criteria.
        main_es_by_subject = {es.subject_id: es for es in es_by_exam.get(main_exam.id, [])} if main_exam else {}
        subject_summaries = []
        for subj_id, es_item in main_es_by_subject.items():
            mark = marks_lookup.get(es_item.id)
            subj_obtained = Decimal('0')
            subj_absent = False
            subj_pass = True
            if mark and mark.marks_obtained is not None and not mark.is_absent:
                subj_obtained = mark.marks_obtained
                if mark.marks_obtained < es_item.passing_marks:
                    subj_pass = False
            else:
                subj_pass = False
                if mark and mark.is_absent:
                    subj_absent = True

            subj_pct = self._subject_result_pct(student.id, subj_id, exams, es_by_exam, marks_by_key, weighted_calc) or 0
            subj_grade = GradeScale.grade_for(subj_pct, grade_scales)

            # Class average: of the main exam's marks, or (weighted) of classmates' blended %.
            # A missing/absent mark isn't a zero - it would drag the average down.
            values = []
            for classmate in class_students:
                if weighted_calc:
                    value = self._subject_result_pct(classmate.id, subj_id, exams, es_by_exam, marks_by_key, True)
                else:
                    cm = marks_by_key.get((classmate.id, es_item.id))
                    value = float(cm.marks_obtained) if cm and cm.marks_obtained is not None and not cm.is_absent else None
                if value is not None:
                    values.append(value)

            subject_summaries.append({
                'subject_id': subj_id,
                'comment_exam_id': main_exam.id,
                'subject_name': all_subjects[subj_id],
                'total_marks': float(es_item.total_marks),
                'marks_obtained': float(subj_obtained),
                'percentage': round(subj_pct, 2),
                'grade': subj_grade,
                'is_pass': subj_pass,
                'is_absent': subj_absent,
                'comment': mark.ai_comment if mark and mark.ai_comment else '',
                'class_avg': round(sum(values) / len(values), 2) if values else None,
            })

        overall_comment_row = StudentExamComment.objects.filter(
            exam=main_exam, student=student, school_id=school_id,
        ).exclude(comment='').order_by('-updated_at').first() if main_exam else None

        from academic_sessions.utils import resolve_class_display_name, resolve_current_academic_year_id

        enrollment_class_name = (
            enrollment.session_class.display_name
            if enrollment.session_class_id and enrollment.session_class.display_name
            else enrollment.class_obj.name
        )
        # "Current class" is the latest placement -- after promotion that is
        # next year's class, which is exactly what the Student snapshot holds.
        current_class_name = resolve_class_display_name(
            school_id, resolve_current_academic_year_id(school_id), student.class_obj,
        )

        # The card is named after its main exam; everything term-scoped (attendance,
        # assessments) follows that exam's term.
        report_term = main_exam.term if main_exam and main_exam.term else None
        if not report_term and term_id:
            from academic_sessions.models import Term
            report_term = Term.objects.filter(pk=term_id, school_id=school_id).first()

        exam_names = [e.name for e in exams]
        exam_display = main_exam.name if main_exam else None

        # Attendance and the monthly teacher assessment are both scoped to this term's
        # date range (or the whole academic year when no term filter was given).
        if report_term:
            period_start, period_end = report_term.start_date, report_term.end_date
        else:
            period_start, period_end = enrollment.academic_year.start_date, enrollment.academic_year.end_date

        # Working days exclude Sundays and student-affecting OFF_DAY calendar entries,
        # and stop at today so an in-progress term doesn't count future days as unmarked.
        from attendance.models import AttendanceRecord
        from academic_sessions.calendar_rules import build_student_off_day_set
        from .term_periods import attendance_period
        # Assessments keep the wider whole-term window: a term stored as just its exam
        # window would otherwise hide assessments entered in earlier months.
        assess_start, assess_end = attendance_period(school_id, report_term, enrollment.academic_year)
        # Attendance itself is strictly the term(s)/month of the ticked exams.
        period_start_att, period_end_att = _report_attendance_window(exams, enrollment.academic_year)
        attendance = None
        if period_start_att and period_end_att:
            attendance = attendance_summaries(
                school_id, [student.id], period_start_att, period_end_att,
                enrollment.class_obj_id,
            ).get(student.id)

        # Position (rank): the same calculation run for every other student in this
        # class - not a filtered subset - so the student with the highest result is
        # Position 1. Not weighted: the main exam's total marks. Weighted: the blended %
        # (raw sums aren't comparable across differently-weighted exams).
        is_weighted_calc = weighted_calc
        class_stats = []
        for classmate in class_students if exams else []:
            stats = self._compute_overall_stats(classmate.id, exams, es_by_exam, marks_by_key, weighted_calc)
            if stats is not None:
                class_stats.append((classmate.id, stats))

        def _rank_key(stats):
            return round(stats['percentage'] if is_weighted_calc else stats['obtained'], 2)

        class_stats.sort(key=lambda item: _rank_key(item[1]), reverse=True)
        # Dense ranking: tied students share a position and the next score is +1 (1,1,1,2).
        rank = None
        class_size = len(class_stats)
        current_rank, prev_key = 0, None
        for sid, stats in class_stats:
            key = _rank_key(stats)
            if key != prev_key:
                current_rank += 1
                prev_key = key
            if sid == student.id:
                rank = current_rank
                break

        # Latest teacher-entered assessment (conduct ratings + remarks) whose month
        # falls inside this term - per product decision, "latest" wins over averaging.
        # Same whole-term window as attendance: a term stored as just its exam window
        # (e.g. 14-22 Sept) would otherwise hide assessments entered for earlier months.
        term_months = self._months_in_range(assess_start or period_start, assess_end or period_end)
        assessments = list(StudentTermAssessment.objects.filter(
            school_id=school_id, student=student, academic_year_id=enrollment.academic_year_id,
            month__in=term_months,
        ))
        latest_assessment = None
        if assessments:
            month_order = {m: i for i, m in enumerate(term_months)}
            latest_assessment = max(assessments, key=lambda a: month_order.get(a.month, -1))

        conduct_assessment = None
        if latest_assessment:
            rating_labels = dict(StudentTermAssessment.Rating.choices)

            def _ratings(fields):
                return [
                    {
                        'field': field,
                        'label': label,
                        'rating': getattr(latest_assessment, field),
                        'rating_label': rating_labels.get(getattr(latest_assessment, field)),
                    }
                    for field, label in fields
                ]

            conduct_assessment = {
                'month': latest_assessment.month,
                'skills': _ratings(self.ASSESSMENT_SKILL_FIELDS),
                'behaviour': _ratings(self.ASSESSMENT_BEHAVIOUR_FIELDS),
                'teacher_remark': latest_assessment.teacher_remark,
                'principal_remark': latest_assessment.principal_remark,
            }

        return Response({
            'student_name': student.name,
            'roll_number': placement_roll(enrollment, student),
            'class_name': enrollment_class_name,
            'school_name': student.school.name,
            'academic_year_name': enrollment.academic_year.name,
            'term_name': report_term.name if report_term else None,
            'exam_display': exam_display,
            'exam_names': exam_names,
            'exam_ids': [e.id for e in exams],
            'main_exam': {
                'id': main_exam.id, 'name': main_exam.name, 'exam_type': main_exam.exam_type.name,
                'is_final': main_exam.exam_type.is_final,
                'fail_threshold_subjects': main_exam.fail_threshold_subjects,
            } if main_exam else None,
            'earlier_exam_names': exam_names[:-1],
            'weighted': weighted_calc,
            'class_avg_unit': 'percent' if weighted_calc else 'marks',
            'is_draft': any(e.status != Exam.Status.PUBLISHED for e in exams),
            'guardian_name': student.guardian_name or student.parent_name or '',
            'photo_url': student.photo_url or '',
            'attendance': attendance,
            'class_size': class_size,
            'conduct_assessment': conduct_assessment,
            **self._print_details(student, enrollment, main_exam),
            'enrollment_info': {
                'enrollment_id': enrollment.id,
                'class_at_report_session': enrollment_class_name,
                'current_class': current_class_name,
                'academic_year_id': enrollment.academic_year_id,
                'academic_year_name': enrollment.academic_year.name,
            },
            'student': {
                'id': student.id,
                'name': student.name,
                'roll_number': placement_roll(enrollment, student),
                'class_name': enrollment_class_name,
                'school_name': student.school.name,
            },
            'subjects': subject_summaries,
            'overall_comment': overall_comment_row.comment if overall_comment_row else '',
            'overall_comment_exam_id': main_exam.id if main_exam else None,
            'exams': exam_data,
            'summary': {
                'total_marks': float(grand_total_possible),
                'obtained_marks': float(grand_total_obtained),
                'total_obtained': float(grand_total_obtained),
                'total_possible': float(grand_total_possible),
                'percentage': round(overall_pct, 2),
                'grade': overall_grade,
                'rank': rank,
                'overall_pass': (
                    calculate_overall_pass(subject_summaries, main_exam.fail_threshold_subjects)
                    if subject_summaries and main_exam else False
                ),
                'calculation_mode': 'weighted' if weighted_calc else ('main_only' if len(exams) > 1 else 'simple'),
            },
            'grade_scales': [
                {
                    'grade_label': gs.grade_label,
                    'min_percentage': float(gs.min_percentage),
                    'max_percentage': float(gs.max_percentage),
                    'gpa_points': float(gs.gpa_points),
                }
                for gs in grade_scales
            ],
        })


class ReportCardMetaView(ModuleAccessMixin, APIView):
    """Saves the hand-editable parts of a report card: promotion status (final exams
    only), issue date and signature captions. All of it belongs to the card's main
    (last) exam, so exam_ids is required. Admins edit within their school; a
    teacher only for students in a class they are class teacher of."""
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanViewStudentData, HasSchoolAccess]

    SIGNATURE_KEYS = ('class_teacher', 'principal', 'parent')

    def post(self, request):
        from students.models import Student
        from academic_sessions.models import StudentEnrollment
        from datetime import date as _date

        school_id = _resolve_school_id(request)
        data = request.data
        student_id, year_id = data.get('student_id'), data.get('academic_year_id')
        if not student_id or not year_id:
            raise ValidationError({'detail': 'student_id and academic_year_id are required.'})

        student = Student.objects.filter(pk=student_id, school_id=school_id).first()
        if not student:
            return Response({'detail': 'Student not found.'}, status=404)
        enrollment = StudentEnrollment.objects.filter(
            school_id=school_id, student=student, academic_year_id=year_id,
        ).order_by('-created_at').first()
        if not enrollment:
            return Response({'detail': 'No enrollment found for that student and year.'}, status=404)

        role = get_effective_role(request)
        allowed = role in ADMIN_ROLES or (
            role == 'TEACHER'
            and _is_teacher_class_teacher_for_class(request, enrollment.class_obj_id, school_id=school_id)
        )
        if not allowed:
            raise PermissionDenied('Only admins or the class teacher can edit report card details.')

        main_exam = _report_exams_for(
            school_id, enrollment.class_obj_id, year_id, _parse_exam_ids(data.get('exam_ids')),
            session_class_id=enrollment.session_class_id,
        )[-1]

        with transaction.atomic():
            if 'promotion_status' in data:
                new_status = data['promotion_status']
                if new_status not in ReportCardPromotion.Status.values:
                    raise ValidationError({'promotion_status': 'Invalid status.'})
                if not main_exam.exam_type.is_final and new_status != ReportCardPromotion.Status.NOT_APPLICABLE:
                    raise ValidationError({'promotion_status': 'Promotion can only be set for a final exam.'})
                ReportCardPromotion.objects.update_or_create(
                    student=student, academic_year_id=year_id,
                    defaults={'school_id': school_id, 'status': new_status, 'updated_by': request.user},
                )

            if 'issue_date' in data or 'signature_labels' in data:
                override = ReportCardOverride.objects.filter(student=student, exam=main_exam).first() or ReportCardOverride(
                    school_id=school_id, student=student, academic_year_id=year_id, exam=main_exam,
                )
                if 'issue_date' in data:
                    raw = data['issue_date']
                    try:
                        override.issue_date = _date.fromisoformat(raw) if raw else None
                    except (TypeError, ValueError):
                        raise ValidationError({'issue_date': 'Use YYYY-MM-DD.'})
                if 'signature_labels' in data:
                    labels = data['signature_labels'] or {}
                    if not isinstance(labels, dict):
                        raise ValidationError({'signature_labels': 'Must be an object.'})
                    override.signature_labels = {
                        k: str(labels[k]).strip()[:40] for k in self.SIGNATURE_KEYS if labels.get(k)
                    }
                override.updated_by = request.user
                override.save()
        return Response({'saved': True})


class ReportCardBulkMetaView(ModuleAccessMixin, APIView):
    """Class-level version of ReportCardMetaView: promotion per student plus one issue date
    and one set of signature captions applied to many students in a single save.

    Takes explicit student_ids (the page already lists the class roster) and exam_ids
    (the card's exams; the last is the main exam everything is stored against). Exams
    belong to one class, so every student must be enrolled in that class. Authorisation
    is checked against each student's own enrollment class, like the single endpoint."""
    required_module = 'examinations'
    permission_classes = [IsAuthenticated, CanViewStudentData, HasSchoolAccess]

    MAX_STUDENTS = 200

    def _load(self, request, school_id, year_id, student_ids, exam_ids):
        from academic_sessions.models import StudentEnrollment
        if not year_id or not student_ids:
            raise ValidationError({'detail': 'academic_year_id and student_ids are required.'})
        try:
            student_ids = sorted({int(x) for x in student_ids})
        except (TypeError, ValueError):
            raise ValidationError({'student_ids': 'Must be a list of ids.'})
        if len(student_ids) > self.MAX_STUDENTS:
            raise ValidationError({'student_ids': f'At most {self.MAX_STUDENTS} students per request.'})

        enrollments = {}
        for e in StudentEnrollment.objects.filter(
            school_id=school_id, academic_year_id=year_id, student_id__in=student_ids,
        ).order_by('created_at'):
            enrollments[e.student_id] = e
        missing = [sid for sid in student_ids if sid not in enrollments]
        if missing:
            raise ValidationError({'student_ids': f'No enrollment for students: {missing[:5]}.'})

        class_ids = {e.class_obj_id for e in enrollments.values()}
        if len(class_ids) != 1:
            raise ValidationError({'student_ids': 'Bulk edit works on one class at a time.'})
        class_id = next(iter(class_ids))

        role = get_effective_role(request)
        if role not in ADMIN_ROLES:
            if role != 'TEACHER' or not _is_teacher_class_teacher_for_class(request, class_id, school_id=school_id):
                raise PermissionDenied('Only admins or the class teacher can edit report card details.')

        section_ids = {e.session_class_id for e in enrollments.values()}
        main_exam = _report_exams_for(
            school_id, class_id, year_id, _parse_exam_ids(exam_ids),
            session_class_id=next(iter(section_ids)) if len(section_ids) == 1 else None,
        )[-1]
        return student_ids, enrollments, main_exam

    def get(self, request):
        school_id = _resolve_school_id(request)
        year_id = request.query_params.get('academic_year_id')
        raw_ids = [x for x in (request.query_params.get('student_ids') or '').split(',') if x]
        student_ids, enrollments, main_exam = self._load(
            request, school_id, year_id, raw_ids, request.query_params.get('exam_ids'),
        )
        promotions = dict(ReportCardPromotion.objects.filter(
            academic_year_id=year_id, student_id__in=student_ids,
        ).values_list('student_id', 'status'))
        issue_dates = dict(ReportCardOverride.objects.filter(
            exam=main_exam, student_id__in=student_ids,
        ).values_list('student_id', 'issue_date'))
        applicable = main_exam.exam_type.is_final
        return Response({
            'main_exam': {'id': main_exam.id, 'name': main_exam.name},
            'students': {
                str(sid): {
                    'promotion_applicable': applicable,
                    'promotion_status': promotions.get(sid, ReportCardPromotion.Status.NOT_APPLICABLE),
                    'issue_date': issue_dates[sid].isoformat() if issue_dates.get(sid) else None,
                }
                for sid in student_ids
            },
        })

    def post(self, request):
        from datetime import date as _date
        school_id = _resolve_school_id(request)
        data = request.data
        year_id = data.get('academic_year_id')
        student_ids, enrollments, main_exam = self._load(
            request, school_id, year_id, data.get('student_ids'), data.get('exam_ids'),
        )

        promotions = data.get('promotions') or {}
        if not isinstance(promotions, dict):
            raise ValidationError({'promotions': 'Must be an object of student_id -> status.'})
        for status_value in promotions.values():
            if status_value not in ReportCardPromotion.Status.values:
                raise ValidationError({'promotions': 'Invalid status.'})

        issue_date = None
        if data.get('issue_date'):
            try:
                issue_date = _date.fromisoformat(data['issue_date'])
            except (TypeError, ValueError):
                raise ValidationError({'issue_date': 'Use YYYY-MM-DD.'})

        labels = None
        if data.get('signature_labels'):
            raw = data['signature_labels']
            if not isinstance(raw, dict):
                raise ValidationError({'signature_labels': 'Must be an object.'})
            labels = {k: str(raw[k]).strip()[:40] for k in ReportCardMetaView.SIGNATURE_KEYS if raw.get(k)}

        # overwrite=False only fills students that have nothing set yet.
        overwrite = data.get('overwrite', True) is not False
        is_final = main_exam.exam_type.is_final

        with transaction.atomic():
            for sid_raw, status_value in promotions.items():
                sid = int(sid_raw)
                if sid not in enrollments:
                    raise ValidationError({'promotions': f'Student {sid} is not in this request.'})
                if status_value != ReportCardPromotion.Status.NOT_APPLICABLE and not is_final:
                    raise ValidationError({'promotions': 'Promotion can only be set for a final exam.'})
                existing = ReportCardPromotion.objects.filter(student_id=sid, academic_year_id=year_id).first()
                if existing and not overwrite and existing.status != ReportCardPromotion.Status.NOT_APPLICABLE:
                    continue
                ReportCardPromotion.objects.update_or_create(
                    student_id=sid, academic_year_id=year_id,
                    defaults={'school_id': school_id, 'status': status_value, 'updated_by': request.user},
                )

            if issue_date or labels:
                for sid in student_ids:
                    override = ReportCardOverride.objects.filter(student_id=sid, exam=main_exam).first() or ReportCardOverride(
                        school_id=school_id, student_id=sid, academic_year_id=year_id, exam=main_exam,
                    )
                    if issue_date and (overwrite or not override.issue_date):
                        override.issue_date = issue_date
                    if labels:
                        merged = dict(override.signature_labels or {})
                        for key, value in labels.items():
                            if overwrite or key not in merged:
                                merged[key] = value
                        override.signature_labels = merged
                    override.updated_by = request.user
                    override.save()
        return Response({'saved': True, 'students': len(student_ids)})


# ===========================================
# Question Paper Builder ViewSets
# ===========================================


class QuestionViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """ViewSet for Question management."""
    required_module = 'examinations'
    queryset = Question.objects.all()
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return QuestionCreateUpdateSerializer
        return QuestionSerializer

    def get_queryset(self):
        qs = super().get_queryset()

        scope = resolve_class_scope(
            self.request,
            school_id=_resolve_school_id(self.request),
            class_param_names=('class_obj', 'class_id'),
        )
        if scope['invalid']:
            return qs.none()

        class_id = scope['class_obj_id']
        chapter_id = self.request.query_params.get('chapter_id')
        book_id = self.request.query_params.get('book_id')

        if get_effective_role(self.request) == 'TEACHER':
            school_id = _resolve_school_id(self.request)
            class_subject_map = _get_teacher_class_subject_map(self.request, school_id=school_id)
            if class_id:
                allowed_subject_ids = class_subject_map.get(class_id, set())
            else:
                allowed_subject_ids = _get_teacher_allowed_subject_ids(self.request, school_id=school_id)
            if not allowed_subject_ids:
                return qs.none()
            qs = qs.filter(subject_id__in=allowed_subject_ids)

            if class_id and class_id not in class_subject_map:
                return qs.none()

        if class_id:
            qs = qs.filter(tested_topics__chapter__book__class_obj_id=class_id)
        
        # Filter by subject
        subject_id = self.request.query_params.get('subject')
        if subject_id:
            qs = qs.filter(subject_id=subject_id)

        if book_id:
            qs = qs.filter(tested_topics__chapter__book_id=book_id)

        if chapter_id:
            qs = qs.filter(tested_topics__chapter_id=chapter_id)
        
        # Filter by exam type
        exam_type_id = self.request.query_params.get('exam_type')
        if exam_type_id:
            qs = qs.filter(exam_type_id=exam_type_id)
        
        # Filter by question type
        question_type = self.request.query_params.get('question_type')
        if question_type:
            qs = qs.filter(question_type=question_type)
        
        # Filter by difficulty
        difficulty = self.request.query_params.get('difficulty') or self.request.query_params.get('difficulty_level')
        if difficulty:
            qs = qs.filter(difficulty_level=difficulty)

        bloom_level = self.request.query_params.get('bloom_level')
        if bloom_level:
            qs = qs.filter(bloom_level=bloom_level)
        
        # Filter by active status
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)
        
        # Search by question text
        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(question_text__icontains=search)

        topic_id = self.request.query_params.get('topic_id')
        if topic_id:
            qs = qs.filter(tested_topics__id=topic_id).distinct()

        topic_ids = self.request.query_params.getlist('topics')
        if topic_ids:
            qs = qs.filter(tested_topics__id__in=topic_ids).distinct()

        tag_id = self.request.query_params.get('tag_id')
        if tag_id:
            qs = qs.filter(question_tags__tag_id=tag_id).distinct()

        ordering = self.request.query_params.get('ordering')
        if ordering in {'paper_use_count', '-paper_use_count'}:
            qs = qs.order_by(ordering, 'id')

        if class_id or book_id or chapter_id:
            qs = qs.distinct()

        return qs.select_related('subject', 'exam_type', 'created_by', 'stats')

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if get_effective_role(self.request) == 'TEACHER':
            subject = serializer.validated_data.get('subject')
            allowed_subject_ids = _get_teacher_allowed_subject_ids(self.request, school_id=school_id)
            if not subject or subject.id not in allowed_subject_ids:
                raise PermissionDenied('You can only create questions for your assigned subjects.')
        serializer.save(school_id=school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        school_id = _resolve_school_id(self.request)
        if get_effective_role(self.request) == 'TEACHER':
            subject = serializer.validated_data.get('subject', serializer.instance.subject)
            allowed_subject_ids = _get_teacher_allowed_subject_ids(self.request, school_id=school_id)
            if not subject or subject.id not in allowed_subject_ids:
                raise PermissionDenied('You can only edit questions for your assigned subjects.')
        serializer.instance._revision_changed_by = self.request.user
        serializer.save()

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save()

    @action(detail=True, methods=['post'], url_path='add_tag')
    def add_tag(self, request, pk=None):
        question = self.get_object()
        tag_id = request.data.get('tag_id')
        if not tag_id:
            return Response({'detail': 'tag_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            tag = Tag.objects.get(id=tag_id)
        except Tag.DoesNotExist:
            return Response({'detail': 'Tag not found.'}, status=status.HTTP_404_NOT_FOUND)

        if tag.school_id and tag.school_id != question.school_id:
            return Response({'detail': 'Tag does not belong to the same school.'}, status=status.HTTP_400_BAD_REQUEST)

        if request.data.get('remove'):
            deleted, _ = QuestionTag.objects.filter(question=question, tag=tag).delete()
            return Response({'removed': bool(deleted)})

        relation, created = QuestionTag.objects.get_or_create(question=question, tag=tag)
        return Response({'created': created, 'id': relation.id}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='semantic_search')
    def semantic_search(self, request):
        query = (request.query_params.get('q') or '').strip()
        if not query:
            return Response([])

        try:
            limit = max(1, min(int(request.query_params.get('limit', 10)), 50))
        except (TypeError, ValueError):
            limit = 10

        queryset = self.get_queryset().filter(embedding__isnull=False)
        if not queryset.exists():
            return Response([])

        query_embedding = generate_text_embedding(query)
        matches = list(
            queryset.prefetch_related('tested_topics__chapter__book')
            .annotate(similarity_distance=CosineDistance('embedding', query_embedding))
            .order_by('similarity_distance')[:limit]
        )

        results = []
        for question in matches:
            first_topic = next(iter(question.tested_topics.all()), None)
            chapter = first_topic.chapter if first_topic else None
            book = chapter.book if chapter else None
            results.append({
                'id': question.id,
                'question_text': question.question_text,
                'question_type': question.question_type,
                'difficulty_level': question.difficulty_level,
                'marks': str(question.marks),
                'similarity_score': max(0.0, 1.0 - float(question.similarity_distance)),
                'chapter_title': chapter.title if chapter else '',
                'topic_title': first_topic.title if first_topic else '',
                'book_title': book.title if book else '',
            })

        return Response(results)
    
    @action(detail=False, methods=['post'])
    def generate_from_lesson(self, request):
        """
        Generate AI questions from a lesson plan.
        
        Body: {
            lesson_plan_id: int,
            question_count: int (5-20),
            question_type: str (MCQ/SHORT/ESSAY/TRUE_FALSE),
            difficulty_level: str (EASY/MEDIUM/HARD)
        }
        
        Returns: {questions: [...], message: "..."}
        """
        from django.conf import settings
        from rest_framework import status
        from lms.models import LessonPlan
        import requests
        import json
        import re
        
        lesson_plan_id = request.data.get('lesson_plan_id')
        question_count = request.data.get('question_count', 5)
        question_type = request.data.get('question_type', 'MCQ')
        difficulty_level = request.data.get('difficulty_level', 'MEDIUM')
        
        # Validate inputs
        if not lesson_plan_id:
            return Response(
                {'error': 'lesson_plan_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not (5 <= question_count <= 20):
            return Response(
                {'error': 'question_count must be between 5 and 20'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Fetch lesson plan
        try:
            lesson = LessonPlan.objects.get(
                id=lesson_plan_id,
                school=request.tenant_school
            )
        except LessonPlan.DoesNotExist:
            return Response(
                {'error': 'Lesson plan not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        school_id = _resolve_school_id(request)
        if not _is_teacher_allowed_for_class_subject(
            request,
            lesson.class_obj_id,
            lesson.subject_id,
            school_id=school_id,
        ):
            return Response(
                {'error': 'You can only generate questions for your assigned class-subjects.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        
        # Get topics
        topics = lesson.planned_topics.select_related(
            'chapter', 'chapter__book'
        ).all()
        
        if not topics:
            return Response(
                {'error': 'Lesson plan has no topics selected'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Build AI prompt
        topics_text = '\n'.join([
            f"- Chapter {t.chapter.chapter_number}: {t.chapter.title}\n"
            f"  Topic {t.topic_number}: {t.title}\n"
            f"  Description: {t.description or 'N/A'}"
            for t in topics
        ])
        
        prompt = f"""You are an expert educator creating {question_type} questions for {lesson.subject.name} exam at {lesson.class_obj.name} level, {difficulty_level.lower()} difficulty.

Generate exactly {question_count} questions based on these topics:

{topics_text}

For each question:
1. Write clear, concise question text
2. For MCQ: provide 4 options (A, B, C, D) with one correct answer
3. Specify which topic (e.g., "3.2") it tests
4. Assign marks

Respond with ONLY a JSON array, no extra text:
[
  {{
    "question_text": "...",
    "question_type": "{question_type}",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "tested_topic_number": "3.2",
    "marks": 2
  }}
]
"""

        ai_job = create_ai_job(
            job_type='generate_questions',
            triggered_by=request.user,
            school=lesson.school,
            input_data={
                'lesson_plan_id': lesson_plan_id,
                'question_count': question_count,
                'question_type': question_type,
                'difficulty_level': difficulty_level,
            },
            model_used=getattr(settings, 'GROQ_MODEL', 'unknown'),
        )
        
        # Call Groq API
        try:
            from assistant import llm
            ai_text = llm.legacy_text(prompt, tag='examinations.views', max_tokens=2048, temperature=0.7, timeout=30).strip()

            # Extract JSON from response
            json_match = re.search(r'\[.*\]', ai_text, re.DOTALL)
            if json_match:
                questions_data = json.loads(json_match.group())
            else:
                questions_data = json.loads(ai_text)
            
            # Create Question objects
            created_questions = []
            for q_data in questions_data:
                # Parse topic number "3.2"
                topic_num_str = q_data.get('tested_topic_number', '')
                parts = topic_num_str.split('.')
                tested_topic = None
                
                if len(parts) == 2:
                    try:
                        ch_num, t_num = int(parts[0]), int(parts[1])
                        for t in topics:
                            if (t.chapter.chapter_number == ch_num and 
                                t.topic_number == t_num):
                                tested_topic = t
                                break
                    except ValueError:
                        pass
                
                # Create question
                question = Question.objects.create(
                    school=request.tenant_school,
                    subject=lesson.subject,
                    question_text=q_data.get('question_text', ''),
                    question_type=question_type,
                    difficulty_level=difficulty_level,
                    marks=q_data.get('marks', 1),
                    option_a=q_data.get('options', {}).get('A', ''),
                    option_b=q_data.get('options', {}).get('B', ''),
                    option_c=q_data.get('options', {}).get('C', ''),
                    option_d=q_data.get('options', {}).get('D', ''),
                    correct_answer=q_data.get('correct_answer', ''),
                    created_by=request.user,
                )
                
                # Link to topic
                if tested_topic:
                    question.tested_topics.add(tested_topic)
                
                created_questions.append(question)
            
            serializer = QuestionSerializer(created_questions, many=True)
            complete_ai_job(
                ai_job,
                output_data={
                    'question_ids': [question.id for question in created_questions],
                    'question_count': len(created_questions),
                },
                accepted=True,
            )
            return Response({
                'message': f'Generated {len(created_questions)} questions',
                'ai_job_id': ai_job.id,
                'questions': serializer.data,
            }, status=status.HTTP_201_CREATED)
            
        except requests.RequestException as e:
            fail_ai_job(ai_job, error_message=e)
            return Response(
                {'error': f'API error: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        except json.JSONDecodeError as e:
            fail_ai_job(ai_job, error_message=e)
            return Response(
                {'error': f'Invalid JSON from AI: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        except Exception as e:
            fail_ai_job(ai_job, error_message=e)
            return Response(
                {'error': f'Generation failed: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=False, methods=['get'])
    def by_lesson_plan(self, request):
        """
        Get all questions for a lesson plan's topics.
        Query params: lesson_plan_id (required)
        """
        from lms.models import LessonPlan
        
        lesson_plan_id = request.query_params.get('lesson_plan_id')
        if not lesson_plan_id:
            return Response(
                {'error': 'lesson_plan_id required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            lesson = LessonPlan.objects.get(
                id=lesson_plan_id,
                school=request.tenant_school
            )
        except LessonPlan.DoesNotExist:
            return Response(
                {'error': 'Lesson plan not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        school_id = _resolve_school_id(request)
        if not _is_teacher_allowed_for_class_subject(
            request,
            lesson.class_obj_id,
            lesson.subject_id,
            school_id=school_id,
        ):
            return Response(
                {'error': 'You can only access questions for your assigned class-subjects.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        
        topic_ids = lesson.planned_topics.values_list('id', flat=True)
        qs = self.get_queryset().filter(tested_topics__id__in=topic_ids).distinct()
        
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    # Diagram Mode (Paper Builder): a drawn/pasted figure attaches to one of these
    # slots -- the question body, one of the four MCQ options, or the model answer
    # -- each stored as its own Question.*_image_url field rather than embedded in
    # question_text, so PDF/DOCX export renders it as an Image flowable (see
    # pdf_generator.py) instead of it being silently stripped by html_sanitize.py.
    DIAGRAM_SLOT_FIELDS = {
        'question': 'question_image_url',
        'option_a': 'option_a_image_url',
        'option_b': 'option_b_image_url',
        'option_c': 'option_c_image_url',
        'option_d': 'option_d_image_url',
        'answer': 'answer_image_url',
    }

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser])
    def diagram(self, request, pk=None):
        """Upload (or replace) a Diagram Mode image for one slot on this question."""
        from core.storage import storage_service, validate_photo_upload

        question = self.get_object()

        slot = request.data.get('slot')
        field_name = self.DIAGRAM_SLOT_FIELDS.get(slot)
        if not field_name:
            return Response(
                {'error': f"slot must be one of: {', '.join(self.DIAGRAM_SLOT_FIELDS)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if 'file' not in request.FILES:
            return Response({'error': 'No file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        file = request.FILES['file']
        try:
            validate_photo_upload(file)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            # Unlike upload_photo's fixed path-per-entity, upload_question_diagram
            # mints a fresh URL per upload -- so the old file is now orphaned and
            # needs an explicit delete rather than being overwritten in place.
            old_url = getattr(question, field_name)
            if old_url:
                old_path = storage_service._extract_storage_path(old_url)
                if old_path:
                    storage_service.delete_file(old_path)

            url = storage_service.upload_question_diagram(file, question.school_id, question.id, slot)
            setattr(question, field_name, url)
            question.save(update_fields=[field_name, 'updated_at'])

            return Response({'slot': slot, field_name: url, 'message': 'Diagram uploaded successfully.'})
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], url_path='remove_diagram')
    def remove_diagram(self, request, pk=None):
        """Remove a Diagram Mode image from one slot on this question."""
        from core.storage import storage_service

        question = self.get_object()

        slot = request.data.get('slot')
        field_name = self.DIAGRAM_SLOT_FIELDS.get(slot)
        if not field_name:
            return Response(
                {'error': f"slot must be one of: {', '.join(self.DIAGRAM_SLOT_FIELDS)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_url = getattr(question, field_name)
        if old_url:
            old_path = storage_service._extract_storage_path(old_url)
            if old_path:
                storage_service.delete_file(old_path)
            setattr(question, field_name, None)
            question.save(update_fields=[field_name, 'updated_at'])

        return Response({'slot': slot, 'message': 'Diagram removed.'})


class BlockDocumentActionsMixin:
    """The block editor's read endpoints, shared by papers and worksheets (Paper Builder v2; worksheets
    since Phase 6b): ``document/``, ``preview/``, ``print-html/``. ``paper_document`` handles either kind."""

    @staticmethod
    def _picture_store(request, document, owner, embed=False):
        # Uploads are looked up for the paper's own school, never the one named in the request.
        # embed: library pictures go inside the page instead of being linked. The phone asks for this
        # when it prints, because Android's expo-print can make the PDF before linked pictures load.
        from .paper_pictures import LIBRARY_URL, build_picture_store
        link_base = '' if embed else request.build_absolute_uri(LIBRARY_URL)
        return build_picture_store(document, owner.school_id, link_base=link_base)

    @staticmethod
    def _html_response(html):
        response = HttpResponse(html, content_type='text/html; charset=utf-8')
        # Teacher text is cleaned before it reaches the page; this stops the page itself from loading
        # anything but pictures and the maths script, if it is ever opened on its own.
        response['Content-Security-Policy'] = (
            "default-src 'none'; img-src https: data:; style-src 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src https://cdn.jsdelivr.net; script-src https://cdn.jsdelivr.net 'unsafe-inline'"
        )
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    @action(detail=True, methods=['get'], url_path='document')
    def block_document(self, request, pk=None):
        """The paper (or worksheet) as blocks for the editor. An old-style one is converted on the fly
        (nothing is saved until the editor autosaves it)."""
        from .paper_document import document_for_editor, render_document
        owner = self.get_object()
        document, converted = document_for_editor(owner)
        return Response({
            'document': document,
            'converted': converted,
            'header': render_document(owner, document)['header'],
        })

    @action(detail=True, methods=['post'], url_path='preview')
    def block_preview(self, request, pk=None):
        """HTML of an unsaved block list with this paper's header, for the editor's live preview.
        ``?embed=1``: library pictures inside the page. The editors ask for it because their preview frame is
        sandboxed (no origin), and Chrome will not let such a frame load pictures from a local API address;
        it adds only the pictures the paper uses (about 10-15 KB), and each file is read once (pictures._encode)."""
        from .paper_blocks.html_renderer import render_html
        from .paper_document import check_document, render_document
        owner = self.get_object()
        document = request.data.get('document')
        problems = check_document(document)
        if problems:
            return Response({'document': problems}, status=status.HTTP_400_BAD_REQUEST)
        embed = request.query_params.get('embed') in ('1', 'true')
        show = str(request.query_params.get('show') or '')[:40]
        return self._html_response(render_html(render_document(owner, document),
                                               self._picture_store(request, document, owner, embed=embed),
                                               interactive=True, show=show))

    @staticmethod
    def _wants_answer_key(request):
        return request.query_params.get('answer_key') in ('1', 'true')

    def _check_answer_key_access(self, owner):
        # The key is for the people who may edit this paper or worksheet, never for every user who can open it.
        if not _can_manage_exam_scope(self.request, class_id=owner.class_obj_id, subject_id=owner.subject_id,
                                      school_id=_resolve_school_id(self.request)):
            raise PermissionDenied('Only School Admin, Principal, or the assigned teachers can see the answer key.')

    @action(detail=True, methods=['get'], url_path='print-html')
    def block_print_html(self, request, pk=None):
        """The saved paper (or worksheet) as one HTML page, printed to PDF on the device.
        ``?answer_key=1``: its answer key instead (Paper Builder v2 step 7b), for those who may edit it."""
        from .paper_blocks.html_renderer import render_html
        from .paper_document import document_for_editor, render_document
        owner = self.get_object()
        document, _ = document_for_editor(owner)
        unfinished = _unfinished_response(owner, document)
        if unfinished is not None:
            return unfinished
        if self._wants_answer_key(request):
            from .paper_blocks.answer_key import render_key_html
            self._check_answer_key_access(owner)
            return self._html_response(render_key_html(render_document(owner, document)))
        embed = request.query_params.get('embed') in ('1', 'true')
        return self._html_response(render_html(render_document(owner, document), self._picture_store(request, document, owner, embed=embed)))


# Paper Builder v2 Phase 7: every paper and worksheet is printed on the device from print-html and its Word file
# comes from the block renderer. Only an app build from before Phase 6 still calls the removed paths.
UPDATE_APP_DETAIL = 'This was removed in the new paper builder. Update the app, or open it on the website.'


def _block_docx_bytes(owner, answer_key=False):
    """Word file from the block list; an old-style paper or worksheet is converted first (not saved).
    answer_key: its answer key instead (the caller checks who may have it)."""
    from .paper_blocks.docx_renderer import render_docx
    from .paper_document import document_for_editor, render_document
    from .paper_pictures import build_picture_store
    document = render_document(owner, document_for_editor(owner)[0])
    if answer_key:
        from .paper_blocks.answer_key import render_key_docx
        return render_key_docx(document)
    return render_docx(document, build_picture_store(document, owner.school_id))


def _unfinished_response(owner, document):
    """400 listing what is still empty, for a draft that is printed or downloaded before it is written in full
    (autosave takes a half-written paper since the Structure step). None when it can be printed."""
    from .paper_document import print_problems
    problems = print_problems(owner, document)
    if not problems:
        return None
    return Response({'detail': 'Some questions are still to fill.', 'document': problems},
                    status=status.HTTP_400_BAD_REQUEST)


def _block_document_problems(owner, document):
    from .paper_document import check_document, owner_problems
    return check_document(document) or owner_problems(owner, document)


class ExamPaperViewSet(BlockDocumentActionsMixin, ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """ViewSet for ExamPaper management."""
    required_module = 'examinations'
    queryset = ExamPaper.objects.all()
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ExamPaperCreateUpdateSerializer
        return ExamPaperSerializer

    def get_queryset(self):
        qs = super().get_queryset()

        if get_effective_role(self.request) == 'TEACHER':
            school_id = _resolve_school_id(self.request)
            class_subject_map = _get_teacher_class_subject_map(self.request, school_id=school_id)
            predicates = Q()
            for class_id, subject_ids in class_subject_map.items():
                if subject_ids:
                    predicates |= Q(class_obj_id=class_id, subject_id__in=list(subject_ids))
            if not predicates:
                return qs.none()
            qs = qs.filter(predicates)
        
        # Filter by class
        class_id = self.request.query_params.get('class_obj')
        if class_id:
            qs = qs.filter(class_obj_id=class_id)
        
        # Filter by subject
        subject_id = self.request.query_params.get('subject')
        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        
        # Filter by exam
        exam_id = self.request.query_params.get('exam')
        if exam_id:
            qs = qs.filter(exam_id=exam_id)
        
        # Filter by status
        paper_status = self.request.query_params.get('status')
        if paper_status:
            qs = qs.filter(status=paper_status)
        
        # Filter by active status
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)
        
        # Search by title
        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(paper_title__icontains=search)

        # Who made it: "Mine only" for anyone, a chosen maker for those who see the whole school. Narrowing only:
        # the role scope above has already decided what may be seen.
        if self.request.query_params.get('mine') in ('1', 'true'):
            qs = qs.filter(generated_by=self.request.user)
        made_by = self.request.query_params.get('made_by')
        if made_by and str(made_by).isdigit():
            qs = qs.filter(generated_by_id=int(made_by))

        return qs.select_related(
            'class_obj', 'subject', 'exam', 'exam_subject', 'generated_by'
        ).prefetch_related('paper_questions__question').annotate(linked_exam_total=Subquery(
            ExamSubject.objects.filter(exam_id=OuterRef('exam_id'), subject_id=OuterRef('subject_id'), is_active=True)
            .values('total_marks')[:1]))

    @action(detail=False, methods=['get'], url_path='exam-status')
    def exam_status(self, request):
        """Which subjects of an exam have a paper. ?group=<exam group> or ?for_exam=<exam> (not ``exam``: that narrows
        the papers themselves). state: missing, empty (a draft with no question), draft or ready."""
        from .paper_blocks.registry import question_blocks

        if get_effective_role(request) not in (*ADMIN_ROLES, 'MANAGER', 'TEACHER'):
            raise PermissionDenied('Only staff who work with exam papers can see this.')
        group, exam = request.query_params.get('group'), request.query_params.get('for_exam')
        wanted = {'exam__exam_group_id': group} if group else {'exam_id': exam}
        if not str(group or exam or '').isdigit():
            raise ValidationError({'group': ['Choose an exam.']})
        school_id = _resolve_school_id(request)
        targets = list(_apply_teacher_exam_scope(
            ExamSubject.objects.filter(school_id=school_id, is_active=True, exam__is_active=True, **wanted),
            request, class_field='exam__class_obj_id', subject_field='subject_id',
        ).select_related('exam', 'exam__class_obj', 'exam__session_class', 'subject'))
        years = {y: sections_by_class(school_id, y) for y in {t.exam.academic_year_id for t in targets}}
        targets.sort(key=lambda t: (exam_class_key(t.exam, years[t.exam.academic_year_id]), t.subject.name))
        # Sections (2-A, 2-B) have separate exams but sit one paper, linked to the first of them.
        near = Q(exam__in=[t.exam_id for t in targets]) | Q(id__in=[t.marking_paper_id for t in targets if t.marking_paper_id])
        groups = {t.exam.exam_group_id for t in targets if t.exam.exam_group_id}
        papers = list(self.get_queryset().prefetch_related(None).filter(near | Q(exam__exam_group__in=groups))
                      .annotate(linked_questions=Count('paper_questions')))

        def serves(paper, target):
            if paper.id == target.marking_paper_id:
                return True
            if paper.subject_id != target.subject_id or paper.class_obj_id != target.exam.class_obj_id:
                return False
            return paper.exam_id == target.exam_id or (
                target.exam.exam_group_id and paper.exam and paper.exam.exam_group_id == target.exam.exam_group_id)

        rows = []
        for target in targets:
            found = []
            for paper in papers:
                if serves(paper, target):
                    empty = not paper.linked_questions and not question_blocks(paper.document or {})
                    state = 'empty' if empty else 'draft' if paper.status == ExamPaper.Status.DRAFT else 'ready'
                    found.append({'id': paper.id, 'title': paper.paper_title, 'state': state, 'total_marks': paper.total_marks})
            found.sort(key=lambda p: ('ready', 'draft', 'empty').index(p['state']))
            class_name = exam_class_label(target.exam, years[target.exam.academic_year_id])
            rows.append({
                'exam_subject': target.id, 'exam': target.exam_id, 'class_obj': target.exam.class_obj_id,
                'class_name': class_name, 'subject': target.subject_id, 'subject_name': target.subject.name,
                'total_marks': target.total_marks, 'state': found[0]['state'] if found else 'missing', 'papers': found,
            })
        return Response(rows)

    @action(detail=False, methods=['get'], url_path='makers')
    def makers(self, request):
        """People who made the papers this user may see, for the list's "Made by" filter."""
        from django.contrib.auth import get_user_model
        from .serializers import paper_maker_name
        ids = (self.get_queryset().exclude(generated_by=None).order_by()
               .values_list('generated_by_id', flat=True).distinct())
        users = get_user_model().objects.filter(id__in=list(ids))
        rows = sorted(({'id': u.id, 'name': paper_maker_name(u)} for u in users), key=lambda r: r['name'].lower())
        return Response(rows)

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        class_obj = serializer.validated_data.get('class_obj')
        subject = serializer.validated_data.get('subject')
        if not _can_manage_exam_scope(
            self.request,
            class_id=getattr(class_obj, 'id', None),
            subject_id=getattr(subject, 'id', None),
            school_id=school_id,
        ):
            raise PermissionDenied('Only School Admin, Principal, or assigned class teachers can create exam papers.')
        serializer.save(school_id=school_id, generated_by=self.request.user)

    def perform_update(self, serializer):
        school_id = _resolve_school_id(self.request)
        class_obj = serializer.validated_data.get('class_obj', serializer.instance.class_obj)
        subject = serializer.validated_data.get('subject', serializer.instance.subject)
        if not _can_manage_exam_scope(
            self.request,
            class_id=getattr(class_obj, 'id', None),
            subject_id=getattr(subject, 'id', None),
            school_id=school_id,
        ):
            raise PermissionDenied('Only School Admin, Principal, or assigned class teachers can edit exam papers.')
        serializer.save()

    def perform_destroy(self, instance):
        # Enforce the same class/subject manage-scope as create/update — this was
        # previously missing, letting any authenticated school user (e.g. a teacher
        # not assigned to the paper's class/subject) soft-delete any paper.
        self._validate_paper_manage_scope(instance.class_obj, instance.subject)
        instance.is_active = False
        instance.save()

    @action(detail=False, methods=['post'], url_path='bulk_delete')
    def bulk_delete(self, request):
        ids = request.data.get('ids') or []
        if not isinstance(ids, list) or not ids:
            raise ValidationError({'ids': ['Provide a non-empty list of exam paper ids.']})

        # Scope to what the caller can already see (tenant + teacher-scope from
        # get_queryset), so an id outside that scope is reported as skipped rather
        # than leaking existence via a 404/403 distinction.
        papers = self.get_queryset().filter(id__in=ids).select_related('class_obj', 'subject')
        found_by_id = {paper.id: paper for paper in papers}

        deleted = []
        skipped = []
        for raw_id in ids:
            try:
                paper_id = int(raw_id)
            except (TypeError, ValueError):
                skipped.append({'id': raw_id, 'reason': 'Invalid id.'})
                continue
            paper = found_by_id.get(paper_id)
            if paper is None:
                skipped.append({'id': paper_id, 'reason': 'Not found.'})
                continue
            try:
                self._validate_paper_manage_scope(paper.class_obj, paper.subject)
            except PermissionDenied:
                skipped.append({'id': paper_id, 'reason': 'Not permitted to delete this paper.'})
                continue
            paper.is_active = False
            paper.save(update_fields=['is_active'])
            deleted.append(paper_id)

        return Response({'deleted': deleted, 'skipped': skipped})

    def _validate_paper_manage_scope(self, class_obj, subject):
        school_id = _resolve_school_id(self.request)
        if not _can_manage_exam_scope(
            self.request,
            class_id=getattr(class_obj, 'id', None),
            subject_id=getattr(subject, 'id', None),
            school_id=school_id,
        ):
            raise PermissionDenied('Only School Admin, Principal, or assigned class teachers can create or edit exam papers.')
        return school_id

    @action(detail=True, methods=['get', 'post'], url_path='marking')
    def marking(self, request, pk=None):
        """Use this paper for marks entry (examinations/marking.py). GET: its questions and the exams it can serve.
        POST {rows, exam_subjects: [ids]}: saved to all of them or none."""
        from academic_sessions.models import AcademicYear
        from . import marking
        paper = self.get_object()
        school_id = self._validate_paper_manage_scope(paper.class_obj, paper.subject)
        # Every exam of this class and subject: sections (2-A, 2-B) have separate exams but sit the same paper.
        targets = ExamSubject.objects.filter(
            school_id=school_id, subject_id=paper.subject_id, exam__class_obj_id=paper.class_obj_id, is_active=True,
            exam__is_active=True,
        ).select_related('exam', 'exam__session_class').order_by('-exam__start_date', '-exam_id')
        year_id = paper.exam.academic_year_id if paper.exam_id else (
            AcademicYear.objects.filter(school_id=school_id, is_current=True).values_list('id', flat=True).first())
        if year_id:
            targets = targets.filter(exam__academic_year_id=year_id)

        if request.method == 'POST':
            ids = request.data.get('exam_subjects')
            if not isinstance(ids, list) or not ids:
                return Response({'detail': 'Choose at least one exam.'}, status=status.HTTP_400_BAD_REQUEST)
            ids = {str(i) for i in ids}
            chosen = [target for target in targets if str(target.id) in ids]
            if len(chosen) != len(ids):
                return Response({'detail': 'An exam was not found for this class and subject.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                rows = marking.clean_rows(request.data.get('rows'))
                with transaction.atomic():
                    for target in chosen:
                        marking.save_scheme(target, rows, paper)
            except marking.MarkingError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'paper': paper.id,
            'exam': paper.exam_id,
            'rows': marking.rows_from_paper(paper),
            'targets': [{
                'exam_subject': target.id,
                'exam': target.exam_id,
                'exam_name': target.exam.name,
                'section': target.exam.session_class.label if target.exam.session_class_id else '',
                'total_marks': marking.as_json(target.total_marks),
                'paper': target.marking_paper_id,
                'rows': target.marking_scheme or [],
                'ready': marking.is_ready(target),
            } for target in targets],
        })

    @action(detail=True, methods=['get'], url_path='source-pages')
    def source_pages(self, request, pk=None):
        """The scanned photos a paper was built from, in page order (only for papers
        created from an image capture). get_object() is school-scoped, so another
        school's paper id is a 404."""
        exam_paper = self.get_object()
        uploads = exam_paper.uploads.exclude(image_url='').order_by('group_id', 'page_number', 'id')  # '' = a Word file
        return Response([
            {'upload_id': u.id, 'page_number': u.page_number, 'image_url': u.image_url}
            for u in uploads
        ])

    @action(detail=False, methods=['post'], url_path='ensure-draft')
    def ensure_draft(self, request):
        """Create or refresh a server-backed draft paper before autosave begins."""
        draft_id = request.data.get('draft_id') or request.data.get('id')
        exam_paper = None

        if draft_id:
            exam_paper = self.get_queryset().filter(pk=draft_id).first()
            if exam_paper is None:
                return Response({'detail': 'Draft paper not found.'}, status=status.HTTP_404_NOT_FOUND)
            if exam_paper.status != ExamPaper.Status.DRAFT:
                return Response(
                    {'detail': 'Only draft papers can be resumed for autosave.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        serializer = ExamPaperDraftEnsureSerializer(
            instance=exam_paper,
            data=request.data,
            partial=exam_paper is not None,
        )
        serializer.is_valid(raise_exception=True)

        class_obj = serializer.validated_data.get('class_obj', getattr(exam_paper, 'class_obj', None))
        subject = serializer.validated_data.get('subject', getattr(exam_paper, 'subject', None))
        school_id = self._validate_paper_manage_scope(class_obj, subject)

        with transaction.atomic():
            if exam_paper is None:
                exam_paper = serializer.save(
                    school_id=school_id,
                    generated_by=request.user,
                    status=ExamPaper.Status.DRAFT,
                )
                http_status = status.HTTP_201_CREATED
            else:
                exam_paper = serializer.save(status=ExamPaper.Status.DRAFT)
                http_status = status.HTTP_200_OK

        return Response(ExamPaperSerializer(exam_paper).data, status=http_status)

    @action(detail=True, methods=['post'])
    def autosave(self, request, pk=None):
        """Autosave draft details and the block list (questions are kept in the bank by save_document)."""
        exam_paper = self.get_object()
        if exam_paper.status != ExamPaper.Status.DRAFT:
            return Response(
                {'detail': 'Only draft papers can be autosaved.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ExamPaperDraftAutosaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        manual_questions = validated.pop('manual_questions', None)
        document = validated.pop('document', None)

        class_obj = validated.get('class_obj', exam_paper.class_obj)
        subject = validated.get('subject', exam_paper.subject)
        self._validate_paper_manage_scope(class_obj, subject)
        from .serializers import link_exam_subject
        link_exam_subject(validated, exam_paper)

        if manual_questions is not None:
            # Only an app build from before Phase 6 still sends the old question list; the block list is the paper now.
            return Response({'detail': UPDATE_APP_DETAIL}, status=status.HTTP_409_CONFLICT)

        if document is not None:
            from .paper_document import check_document
            problems = check_document(document)
            if problems:
                return Response({'document': problems}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for attr, value in validated.items():
                setattr(exam_paper, attr, value)
            exam_paper.save()

            if document is not None:
                from .paper_document import save_document
                save_document(exam_paper, document, request.user)

        exam_paper = ExamPaper.objects.select_related(
            'class_obj', 'subject', 'exam', 'exam_subject', 'generated_by'
        ).prefetch_related('paper_questions__question').get(pk=exam_paper.pk)
        return Response(ExamPaperSerializer(exam_paper).data)

    @action(detail=True, methods=['get'], url_path='generate-pdf')
    def generate_pdf(self, request, pk=None):
        """Removed in Phase 7: papers print on the device from print-html. An app build from Phase 6 on prints on
        the phone when it gets this 409; older builds show the message."""
        self.get_object()
        return Response({'detail': UPDATE_APP_DETAIL}, status=status.HTTP_409_CONFLICT)

    @action(detail=True, methods=['get'], url_path='generate-docx')
    def generate_docx(self, request, pk=None):
        """Generate and download DOCX for this exam paper."""
        exam_paper = self.get_object()
        answer_key = self._wants_answer_key(request)
        if answer_key:
            self._check_answer_key_access(exam_paper)

        from .paper_document import document_for_editor
        unfinished = _unfinished_response(exam_paper, document_for_editor(exam_paper)[0])
        if unfinished is not None:
            return unfinished
        try:
            docx_bytes = _block_docx_bytes(exam_paper, answer_key=answer_key)

            filename = f"{exam_paper.paper_title.replace(' ', '_')}{'_answer_key' if answer_key else ''}.docx"

            response = HttpResponse(
                docx_bytes,
                content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            return Response(
                {'detail': f'Error generating DOCX: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=['post'])
    def link_lesson_plans(self, request, pk=None):
        """
        Link lesson plans to this exam paper.
        Body: {lesson_plan_ids: [1, 2, 3]}
        """
        from lms.models import LessonPlan
        
        exam_paper = self.get_object()
        lesson_plan_ids = request.data.get('lesson_plan_ids', [])
        
        lesson_plans = LessonPlan.objects.filter(
            id__in=lesson_plan_ids,
            school=request.tenant_school
        )
        
        exam_paper.lesson_plans.set(lesson_plans)
        
        serializer = self.get_serializer(exam_paper)
        return Response({
            'message': f'Linked {lesson_plans.count()} lesson plans',
            'exam_paper': serializer.data
        })
    
    @action(detail=True, methods=['get'])
    def coverage_stats(self, request, pk=None):
        """
        Get coverage statistics for this exam paper.
        Returns: topics count, covered topics, lesson plans, SLO coverage, etc.

        `planned_topics_coverage` inlines every topic planned across the paper's
        linked lesson plans, each with its SLOs and whether this paper covers it.
        Added so the frontend coverage panel can render entirely from this one
        response instead of firing a separate request per linked lesson plan and
        per distinct topic (the old approach fanned out via useQueries).
        """
        from lms.models import Topic

        exam_paper = self.get_object()
        covered_topic_ids = set(exam_paper.covered_topics.values_list('id', flat=True))
        slo_coverage_count = exam_paper.covered_topics.filter(
            standard_alignments__isnull=False,
        ).values('standard_alignments__objective_id').distinct().count()

        planned_topics = Topic.objects.filter(
            lesson_plans__in=exam_paper.lesson_plans.all(),
        ).distinct().select_related('chapter').prefetch_related('standard_alignments__objective')

        planned_topics_coverage = []
        all_slo_ids = set()
        for topic in planned_topics:
            is_covered = topic.id in covered_topic_ids
            slos = [
                {
                    'id': alignment.objective_id,
                    'code': alignment.objective.code,
                    'statement': alignment.objective.statement,
                }
                for alignment in topic.standard_alignments.all()
            ]
            all_slo_ids.update(slo['id'] for slo in slos)
            planned_topics_coverage.append({
                'topic_id': topic.id,
                'chapter': f"{topic.chapter.chapter_number}: {topic.chapter.title}",
                'topic': f"{topic.topic_number}: {topic.title}",
                'is_covered': is_covered,
                'slos': slos,
            })

        return Response({
            'exam_paper_id': exam_paper.id,
            'paper_title': exam_paper.paper_title,
            'total_questions': exam_paper.question_count,
            'total_marks': exam_paper.total_marks,
            'covered_topics': [
                {
                    'id': t.id,
                    'chapter': f"{t.chapter.chapter_number}: {t.chapter.title}",
                    'topic': f"{t.topic_number}: {t.title}",
                    'questions_count': t.test_questions.filter(
                        paper_assignments__exam_paper=exam_paper
                    ).count(),
                }
                for t in exam_paper.covered_topics
            ],
            'linked_lesson_plans': [
                {
                    'id': lp.id,
                    'title': lp.title,
                    'lesson_date': lp.lesson_date,
                }
                for lp in exam_paper.lesson_plans.all()
            ],
            'planned_topics_coverage': planned_topics_coverage,
            'total_slo_count': len(all_slo_ids),
            'topic_count': exam_paper.covered_topics.count(),
            'slo_coverage_count': slo_coverage_count,
            # Backward-compatible aliases used by older clients/tests.
            'covered_slos': slo_coverage_count,
            'slo_coverage': slo_coverage_count,
        })
    
    @action(detail=False, methods=['post'])
    def create_from_lessons(self, request):
        """
        Create exam paper from lesson plans.
        
        Body: {
            lesson_plan_ids: [1, 2, 3],
            class_id: 5,
            subject_id: 10,
            paper_title: "Mid-Term Exam",
            instructions: "...",
            total_marks: 100,
            duration_minutes: 60,
            question_type: "MCQ",
            difficulty_balance: {"EASY": 0.3, "MEDIUM": 0.5, "HARD": 0.2}
        }
        """
        from lms.models import LessonPlan
        
        lesson_plan_ids = request.data.get('lesson_plan_ids', [])
        class_id = request.data.get('class_id')
        subject_id = request.data.get('subject_id')
        paper_title = request.data.get('paper_title')
        instructions = request.data.get('instructions', '')
        total_marks = request.data.get('total_marks', 100)
        duration_minutes = request.data.get('duration_minutes', 60)
        
        if not (lesson_plan_ids and class_id and subject_id and paper_title):
            return Response(
                {'error': 'Missing required fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        school_id = _resolve_school_id(request)
        if not _can_manage_exam_scope(
            request,
            class_id=class_id,
            subject_id=subject_id,
            school_id=school_id,
        ):
            return Response(
                {'error': 'Only School Admin, Principal, or assigned class teachers can create exam papers.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        
        # Fetch lesson plans
        lesson_plans = LessonPlan.objects.filter(
            id__in=lesson_plan_ids,
            school=request.tenant_school
        )
        
        if not lesson_plans.exists():
            return Response(
                {'error': 'No lesson plans found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get topics from lesson plans
        topic_ids = set()
        for lp in lesson_plans:
            topic_ids.update(lp.planned_topics.values_list('id', flat=True))
        
        if not topic_ids:
            return Response(
                {'error': 'Selected lesson plans have no topics'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Get questions for those topics
        questions_qs = Question.objects.filter(
            school=request.tenant_school,
            subject_id=subject_id,
            tested_topics__id__in=topic_ids,
            is_active=True
        ).distinct()
        
        if not questions_qs.exists():
            return Response(
                {'error': 'No questions available for selected topics'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Create exam paper
        exam_paper = ExamPaper.objects.create(
            school=request.tenant_school,
            class_obj_id=class_id,
            subject_id=subject_id,
            paper_title=paper_title,
            instructions=instructions,
            total_marks=total_marks,
            duration_minutes=duration_minutes,
            status='DRAFT',
            generated_by=request.user,
        )
        
        # Link lesson plans
        exam_paper.lesson_plans.set(lesson_plans)
        
        # Add questions (balance by difficulty if needed)
        selected_questions = list(questions_qs[:15])  # Default: up to 15 questions
        
        for idx, q in enumerate(selected_questions):
            paper_question = PaperQuestion.objects.create(
                exam_paper=exam_paper,
                question=q,
                question_order=idx + 1,
                marks_override=q.marks,
            )
            paper_question.sync_question_snapshot()
        
        serializer = ExamPaperSerializer(exam_paper)
        return Response({
            'message': f'Created paper with {len(selected_questions)} questions',
            'exam_paper': serializer.data,
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'], url_path='review-questions')
    def review_questions(self, request):
        """AI-powered grammar and spelling review for questions."""
        from .paper_ocr_processor import QuestionReviewAI
        
        serializer = QuestionReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        question_texts = serializer.validated_data['questions']
        
        try:
            reviewer = QuestionReviewAI()
            results = reviewer.review_questions(question_texts)
            
            return Response({'results': results}, status=status.HTTP_200_OK)
        
        except Exception as e:
            return Response(
                {'detail': f'Error reviewing questions: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class PaperUploadViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """ViewSet for PaperUpload management (image uploads for OCR)."""
    required_module = 'examinations'
    queryset = PaperUpload.objects.all()
    permission_classes = [IsAuthenticated, HasSchoolAccess]
    serializer_class = PaperUploadSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        
        # Filter by status
        upload_status = self.request.query_params.get('status')
        if upload_status:
            qs = qs.filter(status=upload_status)
        
        # Filter by uploaded user
        if self.request.query_params.get('my_uploads') == 'true':
            qs = qs.filter(uploaded_by=self.request.user)
        
        return qs.select_related('school', 'exam_paper', 'uploaded_by').order_by('-created_at')

    @action(detail=False, methods=['post'], url_path='upload-image')
    def upload_image(self, request):
        """Upload paper image and trigger OCR processing.

        Multi-page capture: omit group_id for page 1 (a new one is generated and
        returned in the response); pass that same group_id back for page 2, 3, ...
        so the OCR task can build continuation context from the prior page(s) of
        this group. page_number is auto-computed server-side when omitted.
        """
        from core.storage import SupabaseStorageService
        
        serializer = PaperUploadCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        image_file = serializer.validated_data['image']
        context_class_id = serializer.validated_data.get('class_obj')
        context_subject_id = serializer.validated_data.get('subject')
        school_id = _resolve_school_id(request)

        if not school_id:
            return Response(
                {'detail': 'School ID is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if request.data.get('mode') != 'blocks':
            # The old questions-only scan was removed in Paper Builder v2 Phase 7; only an app build from
            # before Phase 6 still sends no mode.
            return Response({'detail': UPDATE_APP_DETAIL}, status=status.HTTP_409_CONFLICT)

        # Multi-page capture: no group_id means this is page 1 of a new session --
        # generate one for the frontend to echo back on subsequent pages. When a
        # group_id IS given, compute the next page_number server-side (rather than
        # trusting the client's own count) so a retried/duplicate request can't
        # collide with or skip a page number already used in this group.
        import uuid as uuid_lib
        group_id = serializer.validated_data.get('group_id')
        page_number = serializer.validated_data.get('page_number')
        if group_id is None:
            group_id = uuid_lib.uuid4()
            page_number = 1
        elif page_number is None:
            last_page_number = PaperUpload.objects.filter(
                school_id=school_id, group_id=group_id
            ).order_by('-page_number').values_list('page_number', flat=True).first()
            page_number = (last_page_number or 0) + 1

        try:
            # Upload to Supabase storage
            storage_service = SupabaseStorageService()
            
            # Use a folder structure: papers/{school_id}/{timestamp}
            from datetime import datetime
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            folder_path = f"papers/{school_id}"
            
            # Always stored as a compressed JPEG (long edge 2000px), so the name says .jpg
            # whatever the source format was.
            stem = image_file.name.rsplit('.', 1)[0]
            try:
                image_url = storage_service.upload_file(
                    file=image_file,
                    folder=folder_path,
                    filename=f"paper_{timestamp}_{stem}.jpg",
                    max_image_dimension=PAPER_IMAGE_MAX_DIMENSION,
                )
            except ValueError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            
            # Create PaperUpload record
            upload = PaperUpload.objects.create(
                school_id=school_id,
                uploaded_by=request.user,
                image_url=image_url,
                group_id=group_id,
                page_number=page_number,
                context_class_id=context_class_id,
                context_subject_id=context_subject_id,
                status=PaperUpload.Status.PENDING,
                # Kept in the JSON field (no migration); the task reads it to know the page is a block scan.
                ai_extracted_json={'scan_mode': 'blocks'},
            )
            
            # Trigger async OCR processing
            from .tasks import start_paper_ocr
            start_paper_ocr(upload.id)
            
            return Response(
                PaperUploadSerializer(upload).data,
                status=status.HTTP_201_CREATED
            )
        
        except Exception:
            # Raw exception text stays in the log; it can carry provider/storage internals.
            logger.exception("Paper image upload failed")
            return Response(
                {'detail': 'Could not upload the image. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=False, methods=['post'], url_path='inspect-docx')
    def inspect_docx(self, request):
        """Which class and subject a Word or PDF paper is for, guessed from its heading and file name, for uploading many at
        once. Nothing is saved and no AI is used. Null = could not tell."""
        from academic_sessions.models import SessionClass
        from academics.models import ClassSubject
        from students.models import Class
        from .paper_docx_guess import guess_class, guess_subject, heading_of
        from .paper_docx_reader import MAX_FILE_BYTES, MSG_NOT_PAPER, MSG_TOO_BIG, DocxError, read_docx
        from .paper_pdf_reader import first_page_lines

        school_id = _resolve_school_id(request)
        word_file = request.FILES.get('file')
        if not school_id or word_file is None or not word_file.name.lower().endswith(('.docx', '.pdf')):
            return Response({'detail': MSG_NOT_PAPER}, status=status.HTTP_400_BAD_REQUEST)
        if word_file.size > MAX_FILE_BYTES:
            return Response({'detail': MSG_TOO_BIG}, status=status.HTTP_400_BAD_REQUEST)
        try:
            data = word_file.read()
            heading = heading_of(first_page_lines(data) if word_file.name.lower().endswith('.pdf') else read_docx(data).lines)
        except DocxError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        texts = [heading, word_file.name.rsplit('.', 1)[0]]

        # This year's classes only: a school can keep old classes of the same name.
        this_year = list(SessionClass.objects.filter(school_id=school_id, is_active=True, academic_year__is_current=True).values_list(
            'class_obj_id', 'display_name'))
        classes = Class.objects.filter(school_id=school_id, is_active=True)
        if this_year:
            classes = classes.filter(id__in=[class_id for class_id, _ in this_year])
        class_id = guess_class(texts, this_year + list(classes.values_list('id', 'name')))
        subject_id = None
        if class_id:
            subjects = ClassSubject.objects.filter(school_id=school_id, class_obj_id=class_id, is_active=True).values_list(
                'subject_id', 'subject__name')
            allowed = [(s, name) for s, name in set(subjects)
                       if _can_manage_exam_scope(request, class_id=class_id, subject_id=s, school_id=school_id)]
            subject_id = guess_subject(texts, allowed)
            if not allowed:
                class_id = None  # not this person's class
        return Response({'class_obj': class_id, 'subject': subject_id})

    @action(detail=False, methods=['post'], url_path='upload-docx')
    def upload_docx(self, request):
        """A finished Word (.docx) or PDF paper. A Word file or an English text PDF is read without AI unless ``ai=1``; any other PDF uses it. Read in the background; poll group-status with total_pages=1."""
        import uuid as uuid_lib
        from academics.models import Subject
        from students.models import Class
        from .paper_docx_reader import MAX_FILE_BYTES, MSG_NOT_PAPER, MSG_TOO_BIG, DocxError, read_docx
        from .paper_pdf_reader import first_page_lines

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'School ID is required'}, status=status.HTTP_400_BAD_REQUEST)
        word_file = request.FILES.get('file')
        pdf = word_file is not None and word_file.name.lower().endswith('.pdf')
        if word_file is None or not (pdf or word_file.name.lower().endswith('.docx')):
            return Response({'detail': MSG_NOT_PAPER}, status=status.HTTP_400_BAD_REQUEST)
        if word_file.size > MAX_FILE_BYTES:
            return Response({'detail': MSG_TOO_BIG}, status=status.HTTP_400_BAD_REQUEST)
        try:
            class_id, subject_id = int(request.data.get('class_obj')), int(request.data.get('subject'))
        except (TypeError, ValueError):
            return Response({'detail': 'Choose the class and the subject.'}, status=status.HTTP_400_BAD_REQUEST)
        if not (Class.objects.filter(id=class_id, school_id=school_id).exists()
                and Subject.objects.filter(id=subject_id, school_id=school_id).exists()):
            return Response({'detail': 'The class or subject was not found.'}, status=status.HTTP_400_BAD_REQUEST)
        if not _can_manage_exam_scope(request, class_id=class_id, subject_id=subject_id, school_id=school_id):
            raise PermissionDenied('Only School Admin, Principal, or assigned class teachers can upload exam papers.')

        # A file that can never be read is refused now, not after a wait.
        data = word_file.read()
        try:
            (first_page_lines if pdf else read_docx)(data)
        except DocxError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        ai = str(request.data.get('ai', '')).lower() in ('1', 'true')
        from . import paper_ai_status
        if not paper_ai_status.is_available():
            from .paper_pdf_rules import is_free
            if ai or (pdf and not is_free(data)):
                # Not a 5xx: the website would show its own "server error" over this message.
                return Response({'detail': paper_ai_status.MSG_OFF if ai else paper_ai_status.MSG_OFF_NEEDED}, status=status.HTTP_400_BAD_REQUEST)

        upload = PaperUpload.objects.create(
            school_id=school_id, uploaded_by=request.user, image_url='', group_id=uuid_lib.uuid4(), page_number=1,
            context_class_id=class_id, context_subject_id=subject_id, status=PaperUpload.Status.PENDING,
            ai_extracted_json={'scan_mode': 'blocks', 'source': 'pdf' if pdf else 'docx'},
        )
        from .tasks import start_word_paper
        start_word_paper(upload.id, data, ai=ai)
        upload.refresh_from_db()
        return Response(PaperUploadSerializer(upload).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get', 'post'], url_path='ai-status')
    def ai_status(self, request):
        """Whether "Read with AI" can be used. POST (super admin) asks Google again, after a top-up."""
        from . import paper_ai_status
        detail = ''
        if request.method == 'POST':
            if not request.user.is_super_admin:
                raise PermissionDenied('Only Super Admins can perform this action.')
            detail = paper_ai_status.check_now()
        return Response({'available': paper_ai_status.is_available(), 'detail': detail})

    @action(detail=False, methods=['get'], url_path='group-status')
    def group_status(self, request):
        """Progress of a multi-page capture whose page count was declared up front.

        Query: group_id (uuid) and total_pages (1..30). Returns one row per expected page
        (latest upload wins when a page was retried), which pages are missing or failed,
        and -- once every page is EXTRACTED -- the pages' blocks joined into one result.
        """
        import uuid as uuid_lib

        try:
            group_id = uuid_lib.UUID(str(request.query_params.get('group_id', '')))
            total_pages = int(request.query_params.get('total_pages', ''))
        except (ValueError, TypeError):
            return Response({'detail': 'group_id and total_pages are required.'}, status=status.HTTP_400_BAD_REQUEST)
        if not 1 <= total_pages <= 30:
            return Response({'detail': 'total_pages must be between 1 and 30.'}, status=status.HTTP_400_BAD_REQUEST)

        # get_queryset is school-scoped, so a guessed group_id never reads another school's pages.
        latest = {}
        for upload in self.get_queryset().filter(group_id=group_id).order_by('created_at'):
            latest[upload.page_number] = upload

        pages = []
        for number in range(1, total_pages + 1):
            upload = latest.get(number)
            pages.append({
                'page_number': number,
                'upload_id': upload.id if upload else None,
                'image_url': upload.image_url if upload else None,
                'status': upload.status if upload else 'MISSING',
                'error_message': (upload.error_message or '') if upload else '',
                # Read, or tried, without AI: the screen can offer "Read with AI".
                'free': bool(upload and (upload.ai_extracted_json or {}).get('provider') == 'rules'),
            })

        extra_pages = sorted(n for n in latest if n > total_pages)
        complete = all(p['status'] == PaperUpload.Status.EXTRACTED for p in pages)
        result = None
        # A group read by the old questions scan (before Phase 7) has no result any more; it is never complete
        # as a block scan, so the client asks the teacher to scan again.
        if complete and all((latest[n].ai_extracted_json or {}).get('scan_mode') == 'blocks' for n in range(1, total_pages + 1)):
            from .paper_scan_blocks import merge_pages
            result = merge_pages([(n, latest[n].ai_extracted_json or {}) for n in range(1, total_pages + 1)])

        return Response({
            'group_id': str(group_id),
            'total_pages': total_pages,
            'pages': pages,
            'missing_pages': [p['page_number'] for p in pages if p['status'] == 'MISSING'],
            'failed_pages': [p['page_number'] for p in pages if p['status'] == PaperUpload.Status.FAILED],
            'extra_pages': extra_pages,
            'complete': complete,
            'result': result,
        })

    @action(detail=True, methods=['post'], url_path='confirm')
    def confirm_extraction(self, request, pk=None):
        """Confirm extracted questions.

        The editor has already added the scanned blocks to the paper (exam_paper_id) or worksheet
        (worksheet_id); this only records the PaperFeedback learning-loop row and marks/links the upload.
        It never creates papers or questions itself (the old one-shot flow was removed in Phase 7).
        """
        upload = self.get_object()

        if upload.status != PaperUpload.Status.EXTRACTED:
            return Response(
                {'detail': 'Upload must be in EXTRACTED status'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Get confirmed data from request
        confirmed_json = request.data.get('confirmed_data')
        paper_metadata = request.data.get('paper_metadata', {})
        exam_paper_id = request.data.get('exam_paper_id')

        if not confirmed_json:
            return Response(
                {'detail': 'confirmed_data is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            school_id = _resolve_school_id(request)

            worksheet_id = request.data.get('worksheet_id')
            if worksheet_id and not exam_paper_id:
                # A block worksheet scanned through the paper scan (Phase 6b): the editor already added the
                # blocks; this records the feedback row. PaperUpload has no worksheet link (no new column),
                # so the upload is only marked confirmed.
                worksheet = Worksheet.objects.filter(id=worksheet_id, school_id=school_id, is_active=True).first()
                if worksheet is None:
                    return Response({'detail': 'worksheet_id was not found for this school.'}, status=status.HTTP_404_NOT_FOUND)
                if not _can_manage_exam_scope(request, class_id=worksheet.class_obj_id, subject_id=worksheet.subject_id,
                                              school_id=school_id):
                    return Response(
                        {'detail': 'Only School Admin, Principal, or assigned class teachers can confirm worksheets.'},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                blocks = confirmed_json.get('blocks') or confirmed_json.get('questions') or []
                PaperFeedback.objects.create(
                    paper_upload=upload,
                    ai_extracted_json=upload.ai_extracted_json,
                    user_confirmed_json=confirmed_json,
                    accuracy_metrics={'total_questions': len(blocks), 'extraction_confidence': upload.extraction_confidence,
                                      'worksheet_id': worksheet.id},
                    confirmed_by=request.user,
                )
                upload.status = PaperUpload.Status.CONFIRMED
                upload.save(update_fields=['status'])
                return Response({'detail': 'Worksheet scan confirmed', 'worksheet_id': worksheet.id}, status=status.HTTP_200_OK)

            if exam_paper_id:
                exam_paper = ExamPaper.objects.filter(id=exam_paper_id, school_id=school_id).first()
                if exam_paper is None:
                    return Response(
                        {'detail': 'exam_paper_id was not found for this school.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )

                if not _can_manage_exam_scope(
                    request,
                    class_id=exam_paper.class_obj_id,
                    subject_id=exam_paper.subject_id,
                    school_id=school_id,
                ):
                    return Response(
                        {'detail': 'Only School Admin, Principal, or assigned class teachers can confirm exam papers.'},
                        status=status.HTTP_403_FORBIDDEN,
                    )

                # A block scan (Paper Builder v2) sends the kept blocks instead of questions.
                questions = confirmed_json.get('questions') or confirmed_json.get('blocks') or []

                # Feedback-only: the draft pipeline already created the paper/questions.
                PaperFeedback.objects.create(
                    paper_upload=upload,
                    ai_extracted_json=upload.ai_extracted_json,
                    user_confirmed_json=confirmed_json,
                    accuracy_metrics={
                        'total_questions': len(questions),
                        'extraction_confidence': upload.extraction_confidence
                    },
                    confirmed_by=request.user
                )

                upload.status = PaperUpload.Status.CONFIRMED
                upload.exam_paper = exam_paper
                upload.save()

                return Response(
                    {
                        'detail': 'Paper successfully confirmed',
                        'exam_paper_id': exam_paper.id,
                        'questions_created': exam_paper.question_count,
                    },
                    status=status.HTTP_200_OK
                )

            return Response({'detail': 'exam_paper_id or worksheet_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response(
                {'detail': f'Error confirming extraction: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


def _start_compact(worksheet):
    """New worksheets start with the compact header (logo + one box), as schools print one-page sheets (user
    decision 2026-11-23); older worksheets keep the standard header until changed."""
    if worksheet.document:
        return
    # Only the header choice: no "blocks" key, so the worksheet still counts as not yet started (an old app
    # adding items to it is converted as before); document_for_editor keeps this header when it starts the list.
    worksheet.document = {'header': {'header_style': 'compact'}}
    worksheet.save(update_fields=['document'])


class WorksheetViewSet(BlockDocumentActionsMixin, ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """ViewSet for Worksheet management -- sibling of ExamPaperViewSet, reusing
    the same manage-scope check (_can_manage_exam_scope is generic to
    class/subject, not exam-paper specific) but with no exam-lifecycle fields."""
    required_module = 'examinations'
    queryset = Worksheet.objects.all()
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return WorksheetDraftEnsureSerializer
        return WorksheetSerializer

    def get_queryset(self):
        qs = super().get_queryset()

        if get_effective_role(self.request) == 'TEACHER':
            school_id = _resolve_school_id(self.request)
            class_subject_map = _get_teacher_class_subject_map(self.request, school_id=school_id)
            predicates = Q()
            for class_id, subject_ids in class_subject_map.items():
                if subject_ids:
                    predicates |= Q(class_obj_id=class_id, subject_id__in=list(subject_ids))
                    predicates |= Q(class_obj_id=class_id, subject_id__isnull=True)
            if not predicates:
                return qs.none()
            qs = qs.filter(predicates)

        class_id = self.request.query_params.get('class_obj')
        if class_id:
            qs = qs.filter(class_obj_id=class_id)

        subject_id = self.request.query_params.get('subject')
        if subject_id:
            qs = qs.filter(subject_id=subject_id)

        worksheet_status = self.request.query_params.get('status')
        if worksheet_status:
            qs = qs.filter(status=worksheet_status)

        topic_id = self.request.query_params.get('tested_topics')
        if topic_id:
            qs = qs.filter(tested_topics__id=topic_id)

        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == 'true')
        else:
            qs = qs.filter(is_active=True)

        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(title__icontains=search)

        # Who made it: same "Mine only" / "Made by" narrowing as the papers list (role scope already applied above).
        if self.request.query_params.get('mine') in ('1', 'true'):
            qs = qs.filter(created_by=self.request.user)
        made_by = self.request.query_params.get('made_by')
        if made_by and str(made_by).isdigit():
            qs = qs.filter(created_by_id=int(made_by))

        return qs.select_related('class_obj', 'subject', 'created_by').prefetch_related(
            'items__question', 'tested_topics__chapter',
        ).distinct()

    @action(detail=False, methods=['get'], url_path='makers')
    def makers(self, request):
        """People who made the worksheets this user may see, for the list's "Made by" filter."""
        from django.contrib.auth import get_user_model
        from .serializers import paper_maker_name
        ids = (self.get_queryset().exclude(created_by=None).order_by()
               .values_list('created_by_id', flat=True).distinct())
        users = get_user_model().objects.filter(id__in=list(ids))
        rows = sorted(({'id': u.id, 'name': paper_maker_name(u)} for u in users), key=lambda r: r['name'].lower())
        return Response(rows)

    def _validate_manage_scope(self, class_obj, subject):
        school_id = _resolve_school_id(self.request)
        if not _can_manage_exam_scope(
            self.request,
            class_id=getattr(class_obj, 'id', None),
            subject_id=getattr(subject, 'id', None),
            school_id=school_id,
        ):
            raise PermissionDenied('Only School Admin, Principal, or assigned class teachers can create or edit worksheets.')
        return school_id

    def perform_create(self, serializer):
        class_obj = serializer.validated_data.get('class_obj')
        subject = serializer.validated_data.get('subject')
        school_id = self._validate_manage_scope(class_obj, subject)
        _start_compact(serializer.save(school_id=school_id, created_by=self.request.user))

    def perform_update(self, serializer):
        class_obj = serializer.validated_data.get('class_obj', serializer.instance.class_obj)
        subject = serializer.validated_data.get('subject', serializer.instance.subject)
        self._validate_manage_scope(class_obj, subject)
        serializer.save()

    def perform_destroy(self, instance):
        self._validate_manage_scope(instance.class_obj, instance.subject)
        instance.is_active = False
        instance.save()

    @action(detail=False, methods=['post'], url_path='ensure-draft')
    def ensure_draft(self, request):
        """Create or refresh a server-backed draft worksheet before autosave begins."""
        draft_id = request.data.get('draft_id') or request.data.get('id')
        worksheet = None

        if draft_id:
            worksheet = self.get_queryset().filter(pk=draft_id).first()
            if worksheet is None:
                return Response({'detail': 'Draft worksheet not found.'}, status=status.HTTP_404_NOT_FOUND)
            if worksheet.status != Worksheet.Status.DRAFT:
                return Response(
                    {'detail': 'Only draft worksheets can be resumed for autosave.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        serializer = WorksheetDraftEnsureSerializer(
            instance=worksheet,
            data=request.data,
            partial=worksheet is not None,
        )
        serializer.is_valid(raise_exception=True)

        class_obj = serializer.validated_data.get('class_obj', getattr(worksheet, 'class_obj', None))
        subject = serializer.validated_data.get('subject', getattr(worksheet, 'subject', None))
        school_id = self._validate_manage_scope(class_obj, subject)

        with transaction.atomic():
            if worksheet is None:
                worksheet = serializer.save(
                    school_id=school_id,
                    created_by=request.user,
                    status=Worksheet.Status.DRAFT,
                )
                _start_compact(worksheet)
                http_status = status.HTTP_201_CREATED
            else:
                worksheet = serializer.save(status=Worksheet.Status.DRAFT)
                http_status = status.HTTP_200_OK

        return Response(WorksheetSerializer(worksheet).data, status=http_status)

    @action(detail=True, methods=['post'])
    def autosave(self, request, pk=None):
        """Autosave draft details and the block list (questions are kept in the bank by save_document)."""
        worksheet = self.get_object()
        if worksheet.status != Worksheet.Status.DRAFT:
            return Response(
                {'detail': 'Only draft worksheets can be autosaved.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = WorksheetDraftAutosaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        manual_items = validated.pop('manual_items', None)
        tested_topics = validated.pop('tested_topics', None)
        document = validated.pop('document', None)

        class_obj = validated.get('class_obj', worksheet.class_obj)
        subject = validated.get('subject', worksheet.subject)
        self._validate_manage_scope(class_obj, subject)

        if manual_items is not None:
            # Only an app build from before Phase 6 still sends the old item list.
            return Response({'detail': UPDATE_APP_DETAIL}, status=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            for attr, value in validated.items():
                setattr(worksheet, attr, value)
            worksheet.save()

            if document is not None:
                # After the details, so a subject chosen in the same request counts.
                problems = _block_document_problems(worksheet, document)
                if problems:
                    transaction.set_rollback(True)
                    return Response({'document': problems}, status=status.HTTP_400_BAD_REQUEST)

            if tested_topics is not None:
                worksheet.tested_topics.set(tested_topics)

            if document is not None:
                from .paper_document import save_document
                save_document(worksheet, document, request.user)

        worksheet.refresh_from_db()
        return Response(WorksheetSerializer(worksheet).data)

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        """Duplicate a worksheet (with its items) as a new draft -- handy for
        reusing one worksheet across sections of the same class."""
        source = self.get_object()
        self._validate_manage_scope(source.class_obj, source.subject)

        with transaction.atomic():
            clone = Worksheet.objects.create(
                school=source.school,
                class_obj=source.class_obj,
                subject=source.subject,
                title=f"{source.title} (Copy)",
                instructions=source.instructions,
                structure=source.structure,
                render_options=source.render_options,
                document=source.document,
                status=Worksheet.Status.DRAFT,
                source=source.source,
                created_by=request.user,
            )
            clone.tested_topics.set(source.tested_topics.all())
            for item in source.items.all():
                WorksheetItem.objects.create(
                    worksheet=clone,
                    question=item.question,
                    item_order=item.item_order,
                    section_key=item.section_key,
                    marks_override=item.marks_override,
                    item_snapshot=item.item_snapshot,
                )

        return Response(WorksheetSerializer(clone).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path='generate-pdf')
    def generate_pdf(self, request, pk=None):
        """Removed in Phase 7: worksheets print on the device from print-html (see the paper's generate_pdf)."""
        self.get_object()
        return Response({'detail': UPDATE_APP_DETAIL}, status=status.HTTP_409_CONFLICT)

    @action(detail=True, methods=['get'], url_path='generate-docx')
    def generate_docx(self, request, pk=None):
        """Word file of this worksheet from the block renderer (an old worksheet is converted first)."""
        worksheet = self.get_object()
        answer_key = self._wants_answer_key(request)
        if answer_key:
            self._check_answer_key_access(worksheet)
        from .paper_document import document_for_editor
        unfinished = _unfinished_response(worksheet, document_for_editor(worksheet)[0])
        if unfinished is not None:
            return unfinished
        try:
            docx_bytes = _block_docx_bytes(worksheet, answer_key=answer_key)
            filename = f"{worksheet.title.replace(' ', '_')}{'_answer_key' if answer_key else ''}.docx"
            response = HttpResponse(
                docx_bytes,
                content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
        except Exception as e:
            return Response(
                {'detail': f'Error generating DOCX: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class PaperFeedbackViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ReadOnlyModelViewSet):
    """ViewSet for PaperFeedback (read-only for analytics)."""
    required_module = 'examinations'
    queryset = PaperFeedback.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]
    serializer_class = PaperFeedbackSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.select_related('paper_upload', 'confirmed_by').order_by('-created_at')


class AcademicRiskView(APIView):
    """AI Academic Risk Predictor - identifies students trending toward failing grades.

    School-wide, so admin/principal only. Teachers get their own sections via
    ClassTeacherAssignmentViewSet.my_students_at_risk.
    """
    permission_classes = [IsAuthenticated, HasSchoolAccess, IsSchoolAdmin]

    def get(self, request):
        from .academic_risk_service import AcademicRiskService
        from academic_sessions.models import AcademicYear

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'detail': 'No school context found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        academic_year_id = request.query_params.get('academic_year')

        if not academic_year_id:
            current = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True,
            ).first()
            if not current:
                return Response(
                    {'detail': 'No current academic year set for this school.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            academic_year_id = current.id

        explicit_threshold = request.query_params.get('threshold')
        service = AcademicRiskService(school_id, int(academic_year_id))
        if explicit_threshold is None:
            result = service.get_at_risk_students()
        else:
            result = service.get_at_risk_students(threshold=float(explicit_threshold))

        return Response(result)

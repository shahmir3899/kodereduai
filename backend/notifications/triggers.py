"""
Notification trigger functions.
Called by other modules to fire notifications through the engine.
"""

import logging
from django.db.models import Q
from django.utils import timezone
from notifications.recipients import (
    get_admin_users,
    get_parent_users_for_student,
    get_school_membership_users,
    get_student_user,
)

logger = logging.getLogger(__name__)

FEE_PENDING_STATUSES = ['UNPAID', 'PARTIAL', 'PENDING']


def _daily_notification_already_sent(
    *,
    school,
    event_type,
    channel,
    recipient_user,
    title,
    body,
    target_date,
    student=None,
):
    """Return True when the same daily notification already exists for a recipient."""
    from .models import NotificationLog

    filters = {
        'school': school,
        'event_type': event_type,
        'channel': channel,
        'recipient_user': recipient_user,
        'title': title,
        'body': body,
        'created_at__date': target_date,
        'status__in': ['PENDING', 'SCHEDULED', 'SENT', 'DELIVERED', 'READ'],
    }
    if student is not None:
        filters['student'] = student
    return NotificationLog.objects.filter(**filters).exists()


def _monthly_notification_already_sent(
    *,
    school,
    event_type,
    channel,
    recipient_user,
    title,
    body,
    month,
    year,
    student=None,
):
    """Return True when the same monthly notification already exists for a recipient."""
    from .models import NotificationLog

    filters = {
        'school': school,
        'event_type': event_type,
        'channel': channel,
        'recipient_user': recipient_user,
        'title': title,
        'body': body,
        'created_at__month': month,
        'created_at__year': year,
        'status__in': ['PENDING', 'SCHEDULED', 'SENT', 'DELIVERED', 'READ'],
    }
    if student is not None:
        filters['student'] = student
    return NotificationLog.objects.filter(**filters).exists()


def _get_config(school):
    """Get school notification config, returns None if not configured."""
    from .models import SchoolNotificationConfig
    try:
        return SchoolNotificationConfig.objects.get(school=school)
    except SchoolNotificationConfig.DoesNotExist:
        return None


def trigger_fee_pending_in_app(school, month, year):
    """
    Consolidated in-app fee pending notifications.

    Recipients:
    - SCHOOL_ADMIN / PRINCIPAL: one message per class with pending total
    - Class teacher: one message for each assigned class with pending total
    - Parent users linked to student: self-only pending amount
    - Student user (if linked): self-only pending amount
    """
    config = _get_config(school)
    if config and not config.fee_reminder_enabled:
        logger.info(f"Fee pending notifications disabled for {school.name}, skipping")
        return 0

    from finance.models import FeePayment
    from academics.models import ClassTeacherAssignment
    from .engine import NotificationEngine

    engine = NotificationEngine(school)
    pending_payments = (
        FeePayment.objects
        .filter(
            school=school,
            month=month,
            year=year,
            status__in=FEE_PENDING_STATUSES,
            student__is_active=True,
        )
        .select_related('student', 'student__class_obj')
    )
    if not pending_payments.exists():
        return 0

    # Group by the section each student was in for the payment's own year:
    # the Student.class_obj snapshot pooled every section of a master class
    # into one "Class 2" total.
    from academic_sessions.roster import placement_group, placements_for

    pending_payments = list(pending_payments)
    placements = placements_for(school.id, ((p.student_id, p.academic_year_id) for p in pending_payments))

    class_totals = {}
    student_totals = {}
    student_by_id = {}
    for payment in pending_payments:
        student = payment.student
        due = float(payment.amount_due or 0)
        paid = float(payment.amount_paid or 0)
        balance = max(due - paid, 0)
        if balance <= 0:
            continue
        key, label, master_id = placement_group(
            placements.get((student.id, payment.academic_year_id)), student,
        )
        class_totals.setdefault(key, {'class_name': label, 'class_obj_id': master_id, 'amount': 0.0})
        class_totals[key]['amount'] += balance
        student_totals[student.id] = student_totals.get(student.id, 0.0) + balance
        student_by_id[student.id] = student

    if not class_totals and not student_totals:
        return 0

    sent = 0
    # Admin/principal: one message per class.
    admin_users = _get_admin_users(school)
    for class_id, payload in class_totals.items():
        class_name = payload['class_name']
        amount_label = f"{payload['amount']:,.0f}"
        title = f"Fee Pending — {class_name}"
        body = f"An amount of Rs {amount_label} is pending for {class_name}."
        for admin_user in admin_users:
            if _monthly_notification_already_sent(
                school=school,
                event_type='FEE_DUE',
                channel='IN_APP',
                recipient_user=admin_user,
                title=title,
                body=body,
                month=month,
                year=year,
            ):
                continue
            engine.send(
                event_type='FEE_DUE',
                channel='IN_APP',
                context={},
                recipient_identifier=str(admin_user.id),
                recipient_type='ADMIN',
                recipient_user=admin_user,
                title=title,
                body=body,
            )
            sent += 1

    # Class teachers: only assigned classes. Section-scoped assignments
    # (session_class set) only see their own section's pending total.
    from academic_sessions.models import StudentEnrollment
    teacher_assignments = (
        ClassTeacherAssignment.objects
        .filter(school=school, is_active=True)
        .filter(Q(academic_year__is_current=True) | Q(academic_year__isnull=True))
        .select_related('teacher__user', 'class_obj', 'session_class')
    )
    for assignment in teacher_assignments:
        teacher_user = getattr(getattr(assignment, 'teacher', None), 'user', None)
        if not teacher_user:
            continue

        if assignment.session_class_id:
            section_student_ids = set(
                StudentEnrollment.objects.filter(
                    session_class_id=assignment.session_class_id,
                    is_active=True,
                ).values_list('student_id', flat=True)
            )
            relevant_ids = section_student_ids & student_totals.keys()
            if not relevant_ids:
                continue
            amount = sum(student_totals[sid] for sid in relevant_ids)
            class_name = assignment.class_obj.name if assignment.class_obj else ''
            if assignment.session_class.section:
                class_name = f"{class_name} - {assignment.session_class.section}"
        else:
            # Assignment without a section covers the whole master class.
            groups = [p for p in class_totals.values() if p['class_obj_id'] == assignment.class_obj_id]
            if not groups:
                continue
            class_name = assignment.class_obj.name if assignment.class_obj else groups[0]['class_name']
            amount = sum(p['amount'] for p in groups)

        amount_label = f"{amount:,.0f}"
        title = f"Fee Pending — {class_name}"
        body = f"An amount of Rs {amount_label} is pending for {class_name}."
        if _monthly_notification_already_sent(
            school=school,
            event_type='FEE_DUE',
            channel='IN_APP',
            recipient_user=teacher_user,
            title=title,
            body=body,
            month=month,
            year=year,
        ):
            continue
        engine.send(
            event_type='FEE_DUE',
            channel='IN_APP',
            context={},
            recipient_identifier=str(teacher_user.id),
            recipient_type='STAFF',
            recipient_user=teacher_user,
            title=title,
            body=body,
        )
        sent += 1

    # Parent + student self notifications.
    for student_id, amount in student_totals.items():
        student = student_by_id.get(student_id)
        if not student:
            continue
        amount_label = f"{amount:,.0f}"
        title = f"Fee Pending — {student.name}"
        body = f"Dear {student.name}, your fee amounting to Rs {amount_label} is pending."
        for parent_user in get_parent_users_for_student(student):
            if _monthly_notification_already_sent(
                school=school,
                event_type='FEE_DUE',
                channel='IN_APP',
                recipient_user=parent_user,
                title=title,
                body=body,
                month=month,
                year=year,
                student=student,
            ):
                continue
            engine.send(
                event_type='FEE_DUE',
                channel='IN_APP',
                context={},
                recipient_identifier=str(parent_user.id),
                recipient_type='PARENT',
                recipient_user=parent_user,
                student=student,
                title=title,
                body=body,
            )
            sent += 1

        student_user = get_student_user(student)
        if student_user and not _monthly_notification_already_sent(
            school=school,
            event_type='FEE_DUE',
            channel='IN_APP',
            recipient_user=student_user,
            title=title,
            body=body,
            month=month,
            year=year,
            student=student,
        ):
            engine.send(
                event_type='FEE_DUE',
                channel='IN_APP',
                context={},
                recipient_identifier=str(student_user.id),
                recipient_type='PARENT',
                recipient_user=student_user,
                student=student,
                title=title,
                body=body,
            )
            sent += 1

    logger.info(f"Fee pending in-app notifications sent: {sent} for {school.name} ({month}/{year})")
    return sent



def trigger_exam_result(student, exam):
    """
    Backward-compatible per-student exam result notification.
    """
    from .engine import NotificationEngine

    school = student.school

    config = _get_config(school)
    if config and not config.exam_result_enabled:
        logger.info(f"Exam result notifications disabled for {school.name}, skipping")
        return None

    engine = NotificationEngine(school)
    exam_name = exam.name if hasattr(exam, 'name') else str(exam)
    title = f"Exam Results Published — {exam_name}"
    body = f"Result for {exam_name} exam has been published. Please log in to see more details."

    sent_log = None
    for parent_user in get_parent_users_for_student(student):
        sent_log = engine.send(
            event_type='EXAM_RESULT',
            channel='IN_APP',
            context={},
            recipient_identifier=str(parent_user.id),
            recipient_type='PARENT',
            recipient_user=parent_user,
            student=student,
            title=title,
            body=body,
        )
    student_user = get_student_user(student)
    if student_user:
        sent_log = engine.send(
            event_type='EXAM_RESULT',
            channel='IN_APP',
            context={},
            recipient_identifier=str(student_user.id),
            recipient_type='PARENT',
            recipient_user=student_user,
            student=student,
            title=title,
            body=body,
        )
    return sent_log


def _exam_section_q(exam):
    """Narrow a section exam's audience (enrollments, class/subject teachers)
    to its section; whole-class exams keep the whole class."""
    return Q(session_class_id=exam.session_class_id) if exam.session_class_id else Q()


def _students_for_exam(exam):
    """Students to notify for this exam: scoped to the exam's own academic year
    via StudentEnrollment, not the student's current class_obj/is_active
    snapshot -- which drifts once a student is later promoted or graduates
    (a student who has since graduated would otherwise still get pinged about
    a class they've left, since their raw class_obj/is_active never update on
    graduation by design -- see examinations.views._class_roster for the same
    fix on the exam results/report card side).
    Falls back to the current class roster when the exam's academic year has
    no enrollment rows at all (legacy data predating StudentEnrollment).
    A withdrawn/transferred student is still notified for their departure
    month and earlier, not after (see academic_sessions.utils.enrollment_covers_month).
    """
    from students.models import Student
    from academic_sessions.models import StudentEnrollment
    from academic_sessions.utils import enrollment_covers_month

    exam_date = exam.start_date or exam.end_date
    enrollment_filter = Q(school=exam.school, academic_year_id=exam.academic_year_id, class_obj=exam.class_obj)
    enrollment_filter &= _exam_section_q(exam)
    enrollment_filter &= enrollment_covers_month(exam_date.year, exam_date.month) if exam_date else Q(is_active=True)
    # Not students admitted after the exam's last day: they could not have sat it.
    exam_last_day = exam.end_date or exam.start_date
    if exam_last_day:
        enrollment_filter &= Q(student__admission_date__isnull=True) | Q(student__admission_date__lte=exam_last_day)

    enrolled_ids = list(StudentEnrollment.objects.filter(enrollment_filter).values_list('student_id', flat=True))

    if enrolled_ids or exam.session_class_id:
        return Student.objects.filter(id__in=enrolled_ids).select_related('user_profile__user')

    return Student.objects.filter(
        school=exam.school, class_obj=exam.class_obj, is_active=True,
    ).select_related('user_profile__user')


def trigger_exam_result_published(exam):
    """
    Notify admins, principals, assigned class teachers, parents, and students
    when an exam is published.
    """
    from academics.models import ClassTeacherAssignment
    from .engine import NotificationEngine

    school = exam.school
    config = _get_config(school)
    if config and not config.exam_result_enabled:
        logger.info(f"Exam result notifications disabled for {school.name}, skipping")
        return 0

    exam_name = exam.name if hasattr(exam, 'name') else str(exam)
    title = "Exam Results Published"
    body = f"Result for {exam_name} exam has been published. Please log in to see more details."
    engine = NotificationEngine(school)
    sent = 0
    today = timezone.localdate()

    # Admin + principal
    for admin_user in _get_admin_users(school):
        if _daily_notification_already_sent(
            school=school,
            event_type='EXAM_RESULT',
            channel='IN_APP',
            recipient_user=admin_user,
            title=title,
            body=body,
            target_date=today,
        ):
            continue
        engine.send(
            event_type='EXAM_RESULT',
            channel='IN_APP',
            context={},
            recipient_identifier=str(admin_user.id),
            recipient_type='ADMIN',
            recipient_user=admin_user,
            title=title,
            body=body,
        )
        sent += 1

    # Assigned class teachers
    teacher_assignments = (
        ClassTeacherAssignment.objects
        .filter(school=school, class_obj=exam.class_obj, is_active=True)
        .filter(_exam_section_q(exam))
        .filter(Q(academic_year__isnull=True) | Q(academic_year_id=exam.academic_year_id))
        .select_related('teacher__user')
    )
    for assignment in teacher_assignments:
        teacher_user = getattr(getattr(assignment, 'teacher', None), 'user', None)
        if not teacher_user:
            continue
        if _daily_notification_already_sent(
            school=school,
            event_type='EXAM_RESULT',
            channel='IN_APP',
            recipient_user=teacher_user,
            title=title,
            body=body,
            target_date=today,
        ):
            continue
        engine.send(
            event_type='EXAM_RESULT',
            channel='IN_APP',
            context={},
            recipient_identifier=str(teacher_user.id),
            recipient_type='STAFF',
            recipient_user=teacher_user,
            title=title,
            body=body,
        )
        sent += 1

    # Parents + students in this class
    students = _students_for_exam(exam)
    for student in students:
        for parent_user in get_parent_users_for_student(student):
            if _daily_notification_already_sent(
                school=school,
                event_type='EXAM_RESULT',
                channel='IN_APP',
                recipient_user=parent_user,
                title=title,
                body=body,
                target_date=today,
                student=student,
            ):
                continue
            engine.send(
                event_type='EXAM_RESULT',
                channel='IN_APP',
                context={},
                recipient_identifier=str(parent_user.id),
                recipient_type='PARENT',
                recipient_user=parent_user,
                student=student,
                title=title,
                body=body,
            )
            sent += 1

        student_user = get_student_user(student)
        if student_user and not _daily_notification_already_sent(
            school=school,
            event_type='EXAM_RESULT',
            channel='IN_APP',
            recipient_user=student_user,
            title=title,
            body=body,
            target_date=today,
            student=student,
        ):
            engine.send(
                event_type='EXAM_RESULT',
                channel='IN_APP',
                context={},
                recipient_identifier=str(student_user.id),
                recipient_type='PARENT',
                recipient_user=student_user,
                student=student,
                title=title,
                body=body,
            )
            sent += 1

    return sent


def trigger_exam_schedule_published(exam):
    """
    Notify a class's teachers, parents, and students when that class's exam
    dates are announced -- distinct from trigger_exam_result_published, which
    fires later once marks are actually announced. Deliberately excludes
    admins/principals: they set the schedule themselves, so notifying them
    back would just be noise.

    Recipients cover every teacher connected to the class (its assigned class
    teacher(s) *and* every subject teacher, per get_teacher_combined_scope's
    "any class they teach" convention used elsewhere), not just the class
    teacher -- a subject teacher needs to know their own exam dates too.
    """
    from academics.models import ClassTeacherAssignment, ClassSubject
    from .engine import NotificationEngine

    school = exam.school
    config = _get_config(school)
    # Reuses exam_result_enabled as the umbrella "exam notifications" toggle
    # rather than adding a dedicated exam_schedule_enabled column -- schedule
    # and result notifications are different events but the same on/off
    # decision for a school in practice.
    if config and not config.exam_result_enabled:
        logger.info(f"Exam notifications disabled for {school.name}, skipping schedule notice")
        return 0

    exam_name = exam.name if hasattr(exam, 'name') else str(exam)
    date_str = exam.start_date.strftime('%d %b %Y') if exam.start_date else 'soon'
    title = "Upcoming Exam"
    body = f"{exam_name} starts from {date_str}. Check your Exam Schedule for details."
    engine = NotificationEngine(school)
    sent = 0
    today = timezone.localdate()

    academic_year_filter = Q(academic_year__isnull=True) | Q(academic_year_id=exam.academic_year_id)

    teacher_users = {}
    for assignment in (
        ClassTeacherAssignment.objects
        .filter(school=school, class_obj=exam.class_obj, is_active=True)
        .filter(_exam_section_q(exam))
        .filter(academic_year_filter)
        .select_related('teacher__user')
    ):
        teacher_user = getattr(getattr(assignment, 'teacher', None), 'user', None)
        if teacher_user:
            teacher_users[teacher_user.id] = teacher_user
    for class_subject in (
        ClassSubject.objects
        .filter(school=school, class_obj=exam.class_obj, is_active=True, teacher__isnull=False)
        .filter(_exam_section_q(exam))
        .filter(academic_year_filter)
        .select_related('teacher__user')
    ):
        teacher_user = getattr(class_subject.teacher, 'user', None)
        if teacher_user:
            teacher_users[teacher_user.id] = teacher_user

    for teacher_user in teacher_users.values():
        if _daily_notification_already_sent(
            school=school, event_type='EXAM_SCHEDULE', channel='IN_APP',
            recipient_user=teacher_user, title=title, body=body, target_date=today,
        ):
            continue
        engine.send(
            event_type='EXAM_SCHEDULE', channel='IN_APP', context={},
            recipient_identifier=str(teacher_user.id), recipient_type='STAFF',
            recipient_user=teacher_user, title=title, body=body,
        )
        sent += 1

    students = _students_for_exam(exam)
    for student in students:
        for parent_user in get_parent_users_for_student(student):
            if _daily_notification_already_sent(
                school=school, event_type='EXAM_SCHEDULE', channel='IN_APP',
                recipient_user=parent_user, title=title, body=body,
                target_date=today, student=student,
            ):
                continue
            engine.send(
                event_type='EXAM_SCHEDULE', channel='IN_APP', context={},
                recipient_identifier=str(parent_user.id), recipient_type='PARENT',
                recipient_user=parent_user, student=student, title=title, body=body,
            )
            sent += 1

        student_user = get_student_user(student)
        if student_user and not _daily_notification_already_sent(
            school=school, event_type='EXAM_SCHEDULE', channel='IN_APP',
            recipient_user=student_user, title=title, body=body,
            target_date=today, student=student,
        ):
            engine.send(
                event_type='EXAM_SCHEDULE', channel='IN_APP', context={},
                recipient_identifier=str(student_user.id), recipient_type='PARENT',
                recipient_user=student_user, student=student, title=title, body=body,
            )
            sent += 1

    return sent


def trigger_general(school, title, body, recipient_users=None):
    """
    Send a general announcement to staff/admins.

    Args:
        school: School instance
        title: Notification title
        body: Notification body
        recipient_users: List of User objects (defaults to all admins)
    """
    from schools.models import UserSchoolMembership
    from .engine import NotificationEngine

    engine = NotificationEngine(school)

    if recipient_users is None:
        recipient_users = get_school_membership_users(
            school,
            roles=[
                UserSchoolMembership.Role.SCHOOL_ADMIN,
                UserSchoolMembership.Role.PRINCIPAL,
                UserSchoolMembership.Role.TEACHER,
            ],
        )

    sent = 0
    for user in recipient_users:
        recipient_type = 'ADMIN' if user.role in {'SCHOOL_ADMIN', 'PRINCIPAL'} else 'STAFF'
        engine.send(
            event_type='GENERAL',
            channel='IN_APP',
            context={},
            recipient_identifier=str(user.id),
            recipient_type=recipient_type,
            recipient_user=user,
            title=title,
            body=body,
        )
        sent += 1

    return sent


def _get_admin_users(school):
    """Backward-compatible local wrapper for admin recipient resolution."""
    return get_admin_users(school)


def trigger_class_teacher_attendance_pending(school, target_date=None):
    """
    Notify class teachers if student attendance is still not marked for the day.
    Admin-triggered on demand (see notifications "Remind Teachers to Mark
    Attendance" action) — no longer runs on a fixed 11:00 schedule.

    Conditions:
    1) Day is NOT an OFF day for that class
    2) Teacher is marked PRESENT for that date
    3) No student attendance record exists for that class/date
    """
    from django.db.models import Q
    from academic_sessions.calendar_rules import is_off_day_for_date
    from academics.models import ClassTeacherAssignment
    from attendance.models import AttendanceRecord
    from hr.models import StaffAttendance
    from students.models import Student
    from .engine import NotificationEngine
    from .models import NotificationLog

    local_now = timezone.localtime()
    target_date = target_date or local_now.date()

    config = _get_config(school)
    if config and not config.class_teacher_attendance_reminder_enabled:
        return 0

    engine = NotificationEngine(school)
    assignments = (
        ClassTeacherAssignment.objects
        .filter(
            school=school,
            is_active=True,
        )
        .filter(Q(academic_year__isnull=True) | Q(academic_year__is_current=True))
        .select_related('teacher', 'teacher__user', 'class_obj', 'session_class')
    )

    sent = 0
    for assignment in assignments:
        teacher = assignment.teacher
        teacher_user = getattr(teacher, 'user', None)
        if not teacher_user:
            continue

        class_obj = assignment.class_obj
        if not class_obj:
            continue

        if is_off_day_for_date(
            school.id, target_date, class_id=class_obj.id, session_class_id=assignment.session_class_id,
        ):
            continue

        is_teacher_present = StaffAttendance.objects.filter(
            school=school,
            staff_member=teacher,
            date=target_date,
            status=StaffAttendance.Status.PRESENT,
        ).exists()
        if not is_teacher_present:
            continue

        students_qs = Student.objects.filter(
            school=school,
            is_active=True,
        )
        attendance_qs = AttendanceRecord.objects.filter(
            school=school,
            date=target_date,
        )

        # Section, or master class in the assignment's year (current year when
        # it has none), through one enrollment subquery.
        from academic_sessions.roster import enrollments_in_scope

        enrollments = enrollments_in_scope(
            school.id,
            academic_year_id=assignment.academic_year_id,
            session_class_id=assignment.session_class_id,
            class_obj_id=class_obj.id,
        )
        if enrollments is None:
            students_qs = students_qs.filter(class_obj=class_obj)
            attendance_qs = attendance_qs.filter(student__class_obj=class_obj)
        else:
            in_scope = enrollments.values('student_id')
            students_qs = students_qs.filter(id__in=in_scope)
            attendance_qs = attendance_qs.filter(student_id__in=in_scope)

        if not students_qs.exists():
            continue
        if attendance_qs.exists():
            continue

        class_label = class_obj.name
        if assignment.session_class and assignment.session_class.section:
            class_label = f"{class_obj.name} - {assignment.session_class.section}"

        full_name = teacher.full_name
        title = f"Attendance Reminder - {class_label}"
        body = f"Dear {full_name}, you are class teacher of class {class_label}, Please mark attendance"

        already_sent = NotificationLog.objects.filter(
            school=school,
            channel='IN_APP',
            event_type='GENERAL',
            recipient_user=teacher_user,
            title=title,
            body=body,
            created_at__date=target_date,
        ).exists()
        if already_sent:
            continue

        engine.send(
            event_type='GENERAL',
            channel='IN_APP',
            context={},
            recipient_identifier=str(teacher_user.id),
            recipient_type='STAFF',
            recipient_user=teacher_user,
            title=title,
            body=body,
        )
        sent += 1

    logger.info(
        f"Class-teacher attendance reminders sent: {sent} for {school.name} on {target_date}"
    )
    return sent



def trigger_lesson_plan_published(lesson_plan):
    """
    Notify all active students in the lesson plan's class when a lesson plan
    is published. Uses IN_APP channel targeting student User accounts.

    Args:
        lesson_plan: LessonPlan instance (status=PUBLISHED)
    """
    config = _get_config(lesson_plan.school)
    if config and not getattr(config, 'lesson_plan_notification_enabled', True):
        logger.info(f"Lesson plan notifications disabled for {lesson_plan.school.name}, skipping")
        return 0

    from students.models import Student
    from .engine import NotificationEngine

    engine = NotificationEngine(lesson_plan.school)

    subject_name = lesson_plan.subject.name if lesson_plan.subject else 'a subject'
    date_label = lesson_plan.lesson_date.strftime('%d %B %Y') if lesson_plan.lesson_date else ''

    title = f"New Lesson Plan: {lesson_plan.title}"
    body = (
        f"A new {subject_name} lesson plan has been published"
        + (f" for {date_label}" if date_label else "")
        + "."
    )
    if lesson_plan.objectives:
        body += f"\n\nObjectives: {lesson_plan.objectives[:200]}"

    if lesson_plan.session_class_id:
        # Section-scoped plan: notify only students enrolled in that section
        # (for the plan's academic year, if known), not the whole master class.
        enrollment_filter = {
            'enrollments__session_class_id': lesson_plan.session_class_id,
            'enrollments__is_active': True,
        }
        if lesson_plan.academic_year_id:
            enrollment_filter['enrollments__academic_year_id'] = lesson_plan.academic_year_id
        students = (
            Student.objects
            .filter(
                school=lesson_plan.school,
                is_active=True,
                **enrollment_filter,
            )
            .distinct()
            .select_related('user_profile__user')
        )
    else:
        # No session_class set: legacy behavior — applies to every section
        # of the master class.
        students = (
            Student.objects
            .filter(
                class_obj=lesson_plan.class_obj,
                school=lesson_plan.school,
                is_active=True,
            )
            .select_related('user_profile__user')
        )

    sent = 0
    target_date = timezone.localdate()
    for student in students:
        # Only notify students with a linked StudentProfile user account.
        student_user = get_student_user(student)
        if not student_user:
            continue
        try:
            if _daily_notification_already_sent(
                school=lesson_plan.school,
                event_type='GENERAL',
                channel='IN_APP',
                recipient_user=student_user,
                student=student,
                title=title,
                body=body,
                target_date=target_date,
            ):
                logger.info(
                    "Skipped lesson plan notification",
                    extra={'reason_code': 'skipped_due_to_dedupe', 'student_id': student.id},
                )
                continue

            engine.send(
                event_type='GENERAL',
                channel='IN_APP',
                context={},
                recipient_identifier=str(student_user.id),
                recipient_type='PARENT',
                recipient_user=student_user,
                student=student,
                title=title,
                body=body,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Lesson plan notification failed for student {student.id}: {e}")

    logger.info(
        f"Lesson plan '{lesson_plan.title}' notifications sent: {sent} students "
        f"in {lesson_plan.class_obj.name} for {lesson_plan.school.name}"
    )
    return sent


def trigger_enrollment_drift_alert(school, flagged):
    """
    Tell SCHOOL_ADMIN/PRINCIPAL users that some students' class records
    disagree (see academic_sessions.drift). Called nightly by
    academic_sessions.tasks.check_enrollment_drift, once per school with
    anything flagged; at most one alert per admin per day.

    `flagged` is [(title, count, [student names...])] for the non-empty checks.
    """
    from .engine import NotificationEngine

    total = sum(count for _title, count, _names in flagged)
    if not total:
        return 0

    today = timezone.localdate()
    lines = []
    for title, count, names in flagged:
        sample = ', '.join(names[:5]) + (f', and {count - 5} more' if count > 5 else '')
        lines.append(f"{title}: {count} ({sample})")
    title = f"Class records need attention — {total} student record{'s' if total != 1 else ''}"
    body = (
        f"The nightly check found students whose class, section or roll number disagree "
        f"between their records at {school.name}. " + ' | '.join(lines)
        + ". Ask your administrator to run: python manage.py report_enrollment_drift "
        f"--school-id {school.id}"
    )
    engine = NotificationEngine(school)
    sent = 0
    for admin_user in _get_admin_users(school):
        try:
            if _daily_notification_already_sent(
                school=school, event_type='GENERAL', channel='IN_APP',
                recipient_user=admin_user, title=title, body=body, target_date=today,
            ):
                continue
            engine.send(
                event_type='GENERAL', channel='IN_APP', context={},
                recipient_identifier=str(admin_user.id), recipient_type='ADMIN',
                recipient_user=admin_user, title=title, body=body,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Enrollment drift alert failed for admin {admin_user.id}: {e}")
    return sent


def trigger_kuickpay_reconciliation_alert(school, lines):
    """
    Tell SCHOOL_ADMIN/PRINCIPAL users that Kuickpay money or bills need attention (see
    finance.kuickpay.reconciliation). Counts only: no consumer numbers or student names go into a
    notification. At most one alert per admin per day. Uses the GENERAL event type so no new
    notification event type (and migration) is needed.
    """
    from .engine import NotificationEngine

    if not lines:
        return 0
    today = timezone.localdate()
    title = f"Kuickpay payments need attention at {school.name}"
    body = (
        ' | '.join(lines)
        + f". Ask your administrator to run: python manage.py kuickpay_reconcile --school-id {school.id}"
    )
    engine = NotificationEngine(school)
    sent = 0
    for admin_user in _get_admin_users(school):
        try:
            if _daily_notification_already_sent(
                school=school, event_type='GENERAL', channel='IN_APP',
                recipient_user=admin_user, title=title, body=body, target_date=today,
            ):
                continue
            engine.send(
                event_type='GENERAL', channel='IN_APP', context={},
                recipient_identifier=str(admin_user.id), recipient_type='ADMIN',
                recipient_user=admin_user, title=title, body=body,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Kuickpay reconciliation alert failed for admin {admin_user.id}: {e}")
    return sent


def trigger_attendance_risk_alerts(school, risk_report):
    """
    Send a single aggregated in-app alert to SCHOOL_ADMIN/PRINCIPAL users when
    the nightly Attendance Risk Predictor snapshot finds HIGH-severity
    students. Called from academic_sessions.tasks.recompute_attendance_risk_snapshots
    once per school per night — never from the live dashboard request path.
    """
    from .engine import NotificationEngine

    config = _get_config(school)
    if config and not config.attendance_risk_alert_enabled:
        return 0

    high_risk = [s for s in risk_report.get('students', []) if s.get('severity') == 'HIGH']
    if not high_risk:
        return 0

    today = timezone.localdate()
    names = ', '.join(s['student_name'] for s in high_risk[:10])
    if len(high_risk) > 10:
        names += f', and {len(high_risk) - 10} more'
    title = f"Attendance Risk Alert — {len(high_risk)} student{'s' if len(high_risk) != 1 else ''} HIGH risk"
    body = (
        f"{len(high_risk)} student(s) at {school.name} are at HIGH risk of falling below the "
        f"attendance threshold: {names}. Review the Attendance Risk Monitor for details."
    )
    engine = NotificationEngine(school)
    sent = 0
    for admin_user in _get_admin_users(school):
        try:
            if _daily_notification_already_sent(
                school=school, event_type='ATTENDANCE_RISK', channel='IN_APP',
                recipient_user=admin_user, title=title, body=body, target_date=today,
            ):
                continue
            engine.send(
                event_type='ATTENDANCE_RISK', channel='IN_APP', context={},
                recipient_identifier=str(admin_user.id), recipient_type='ADMIN',
                recipient_user=admin_user, title=title, body=body,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Attendance risk alert failed for admin {admin_user.id}: {e}")
    return sent


def trigger_attendance_risk_alerts_to_parents(school, risk_report):
    """
    Notify each HIGH-risk student's own parents with their child's specific
    attendance rate/trend — companion to trigger_attendance_risk_alerts, which
    only sends admins/principals one aggregated summary. Same call site
    (recompute_attendance_risk_snapshots), same nightly cadence.
    """
    from students.models import Student
    from .engine import NotificationEngine

    config = _get_config(school)
    if config and not config.attendance_risk_alert_enabled:
        return 0

    high_risk = [s for s in risk_report.get('students', []) if s.get('severity') == 'HIGH']
    if not high_risk:
        return 0

    today = timezone.localdate()
    engine = NotificationEngine(school)
    student_ids = [s['student_id'] for s in high_risk if s.get('student_id')]
    students_by_id = {
        s.id: s for s in Student.objects.filter(id__in=student_ids, school=school)
    }

    sent = 0
    for entry in high_risk:
        student = students_by_id.get(entry.get('student_id'))
        if not student:
            continue
        rate = entry.get('current_rate')
        rate_label = f"{rate}%" if rate is not None else 'below the school threshold'
        suggestion = entry.get('suggested_action') or 'Please encourage regular attendance.'
        title = f"Attendance Risk — {student.name}"
        body = (
            f"Dear Parent, {student.name}'s attendance rate is currently {rate_label}, "
            f"which is at HIGH risk of falling further. {suggestion}"
        )
        for parent_user in get_parent_users_for_student(student):
            try:
                if _daily_notification_already_sent(
                    school=school, event_type='ATTENDANCE_RISK', channel='IN_APP',
                    recipient_user=parent_user, title=title, body=body,
                    target_date=today, student=student,
                ):
                    continue
                engine.send(
                    event_type='ATTENDANCE_RISK', channel='IN_APP', context={},
                    recipient_identifier=str(parent_user.id), recipient_type='PARENT',
                    recipient_user=parent_user, student=student, title=title, body=body,
                )
                sent += 1
            except Exception as e:
                logger.error(f"Attendance risk parent alert failed for student {student.id}: {e}")
    return sent


def trigger_fee_overdue_in_app(school, as_of=None):
    """
    Admin on-demand equivalent of trigger_fee_pending_in_app for fees that are
    overdue rather than merely pending. FeePayment has no per-payment due
    date, so "overdue" is defined as: unpaid/partial and more than
    config.fee_overdue_grace_days days past that fee's month-end.

    Recipients mirror trigger_fee_pending_in_app: admin/principal (per class),
    class teacher (per assigned class), parent + student self (per student) —
    but grouped per (class_or_student, month, year) since overdue rows can
    span several months at once.
    """
    from calendar import monthrange
    from datetime import date as date_cls
    from finance.models import FeePayment
    from academics.models import ClassTeacherAssignment
    from .engine import NotificationEngine

    config = _get_config(school)
    if config and not config.fee_overdue_enabled:
        logger.info(f"Fee overdue notifications disabled for {school.name}, skipping")
        return 0
    grace_days = config.fee_overdue_grace_days if config else 10
    as_of = as_of or timezone.localdate()

    engine = NotificationEngine(school)
    candidates = (
        FeePayment.objects
        .filter(school=school, status__in=['UNPAID', 'PARTIAL'], month__gte=1, month__lte=12, student__is_active=True)
        .select_related('student', 'student__class_obj')
    )

    # class_totals / student_totals keyed by (group, month, year) so different
    # overdue periods for the same class/student are reported separately. The
    # group is the section the student was in for the payment's own year: the
    # Student.class_obj snapshot put last year's dues under this year's class
    # and pooled every section of a master class.
    from academic_sessions.roster import placement_group, placements_for

    candidates = list(candidates)
    placements = placements_for(school.id, ((p.student_id, p.academic_year_id) for p in candidates))

    class_totals = {}
    student_totals = {}
    student_by_id = {}
    for payment in candidates:
        month_end = date_cls(payment.year, payment.month, monthrange(payment.year, payment.month)[1])
        if (as_of - month_end).days < grace_days:
            continue
        student = payment.student
        balance = max(float(payment.amount_due or 0) - float(payment.amount_paid or 0), 0)
        if balance <= 0:
            continue
        group, label, master_id = placement_group(
            placements.get((student.id, payment.academic_year_id)), student,
        )
        key = (group, payment.month, payment.year)
        class_totals.setdefault(key, {'class_name': label, 'class_obj_id': master_id, 'amount': 0.0})
        class_totals[key]['amount'] += balance
        skey = (student.id, payment.month, payment.year)
        student_totals[skey] = student_totals.get(skey, 0.0) + balance
        student_by_id[student.id] = student

    if not class_totals and not student_totals:
        return 0

    sent = 0
    admin_users = _get_admin_users(school)
    for (class_id, month, year), payload in class_totals.items():
        class_name = payload['class_name']
        amount_label = f"{payload['amount']:,.0f}"
        title = f"Fee Overdue — {class_name} ({month}/{year})"
        body = f"An overdue amount of Rs {amount_label} remains unpaid for {class_name} ({month}/{year})."
        for admin_user in admin_users:
            if _monthly_notification_already_sent(
                school=school, event_type='FEE_OVERDUE', channel='IN_APP',
                recipient_user=admin_user, title=title, body=body, month=month, year=year,
            ):
                continue
            engine.send(
                event_type='FEE_OVERDUE', channel='IN_APP', context={},
                recipient_identifier=str(admin_user.id), recipient_type='ADMIN',
                recipient_user=admin_user, title=title, body=body,
            )
            sent += 1

    teacher_assignments = (
        ClassTeacherAssignment.objects
        .filter(school=school, is_active=True)
        .filter(Q(academic_year__is_current=True) | Q(academic_year__isnull=True))
        .select_related('teacher__user', 'class_obj')
    )
    for assignment in teacher_assignments:
        teacher_user = getattr(getattr(assignment, 'teacher', None), 'user', None)
        if not teacher_user or not assignment.class_obj_id:
            continue
        for (group, month, year), payload in class_totals.items():
            # A section teacher only gets their own section's total; an
            # assignment without a section covers the master class.
            if assignment.session_class_id:
                if group != ('section', assignment.session_class_id):
                    continue
            elif payload['class_obj_id'] != assignment.class_obj_id:
                continue
            class_name = payload['class_name']
            amount_label = f"{payload['amount']:,.0f}"
            title = f"Fee Overdue — {class_name} ({month}/{year})"
            body = f"An overdue amount of Rs {amount_label} remains unpaid for {class_name} ({month}/{year})."
            if _monthly_notification_already_sent(
                school=school, event_type='FEE_OVERDUE', channel='IN_APP',
                recipient_user=teacher_user, title=title, body=body, month=month, year=year,
            ):
                continue
            engine.send(
                event_type='FEE_OVERDUE', channel='IN_APP', context={},
                recipient_identifier=str(teacher_user.id), recipient_type='STAFF',
                recipient_user=teacher_user, title=title, body=body,
            )
            sent += 1

    for (student_id, month, year), amount in student_totals.items():
        student = student_by_id.get(student_id)
        if not student:
            continue
        amount_label = f"{amount:,.0f}"
        title = f"Fee Overdue — {student.name} ({month}/{year})"
        body = f"Dear {student.name}, your fee of Rs {amount_label} for {month}/{year} is now overdue."
        for parent_user in get_parent_users_for_student(student):
            if _monthly_notification_already_sent(
                school=school, event_type='FEE_OVERDUE', channel='IN_APP',
                recipient_user=parent_user, title=title, body=body,
                month=month, year=year, student=student,
            ):
                continue
            engine.send(
                event_type='FEE_OVERDUE', channel='IN_APP', context={},
                recipient_identifier=str(parent_user.id), recipient_type='PARENT',
                recipient_user=parent_user, student=student, title=title, body=body,
            )
            sent += 1

        student_user = get_student_user(student)
        if student_user and not _monthly_notification_already_sent(
            school=school, event_type='FEE_OVERDUE', channel='IN_APP',
            recipient_user=student_user, title=title, body=body,
            month=month, year=year, student=student,
        ):
            engine.send(
                event_type='FEE_OVERDUE', channel='IN_APP', context={},
                recipient_identifier=str(student_user.id), recipient_type='PARENT',
                recipient_user=student_user, student=student, title=title, body=body,
            )
            sent += 1

    logger.info(f"Fee overdue in-app notifications sent: {sent} for {school.name}")
    return sent


def trigger_assignment_due_soon(school, window_hours=48):
    """
    Admin on-demand: notify students (student portal accounts) whose class has
    a PUBLISHED assignment due within window_hours and who have not yet
    submitted it. requires_submission=False assignments (e.g. DIARY) are
    skipped — there's nothing for the student to be "behind" on.
    """
    from datetime import timedelta
    from academic_sessions.models import StudentEnrollment
    from lms.models import Assignment, AssignmentSubmission
    from students.models import Student
    from .engine import NotificationEngine

    config = _get_config(school)
    if config and not config.assignment_due_reminder_enabled:
        logger.info(f"Assignment due reminders disabled for {school.name}, skipping")
        return 0

    now = timezone.now()
    window_end = now + timedelta(hours=window_hours)
    assignments = (
        Assignment.objects
        .filter(
            school=school,
            status=Assignment.Status.PUBLISHED,
            is_active=True,
            requires_submission=True,
            due_date__gte=now,
            due_date__lte=window_end,
        )
        .select_related('class_obj', 'subject')
    )
    if not assignments.exists():
        return 0

    engine = NotificationEngine(school)
    today = timezone.localdate()
    sent = 0
    for assignment in assignments:
        submitted_student_ids = set(
            AssignmentSubmission.objects
            .filter(assignment=assignment)
            .values_list('student_id', flat=True)
        )
        # Scoped to the assignment's own academic year via StudentEnrollment when
        # known, not the student's current class_obj/is_active snapshot -- which
        # drifts once a student is later promoted or graduates (same pattern as
        # examinations.views._class_roster). Falls back to the raw class roster
        # when the assignment has no academic_year, or that (class, year) has no
        # enrollment rows at all (legacy data predating StudentEnrollment).
        enrolled_ids = []
        if assignment.academic_year_id:
            # Day-precise on today (a reminder goes out before the due date): not a student
            # who has already left, and not one inside a break. Admitted-by-due-date holds
            # for anyone enrolled today.
            from academic_sessions.leaving import enrolled_on_q

            enrollment_filter = Q(
                school=school, academic_year_id=assignment.academic_year_id, class_obj=assignment.class_obj,
            ) & enrolled_on_q(today)
            if assignment.session_class_id:
                # A section-only assignment reminds only that section.
                enrollment_filter &= Q(session_class_id=assignment.session_class_id)
            enrolled_ids = list(StudentEnrollment.objects.filter(enrollment_filter).values_list('student_id', flat=True))

        if enrolled_ids or assignment.session_class_id:
            student_qs = Student.objects.filter(id__in=enrolled_ids)
        else:
            student_qs = Student.objects.filter(
                school=school, class_obj=assignment.class_obj, is_active=True,
            )
        students = (
            student_qs
            .exclude(id__in=submitted_student_ids)
            .select_related('user_profile__user')
        )
        if not students.exists():
            continue

        hours_left = max(round((assignment.due_date - now).total_seconds() / 3600), 0)
        subject_name = assignment.subject.name if assignment.subject else 'your subject'
        title = f"Assignment Due Soon: {assignment.title}"
        body = (
            f"Your {subject_name} assignment '{assignment.title}' is due in about {hours_left} "
            f"hour(s) and you haven't submitted it yet."
        )
        for student in students:
            student_user = get_student_user(student)
            if not student_user:
                continue
            try:
                if _daily_notification_already_sent(
                    school=school, event_type='ASSIGNMENT_DUE', channel='IN_APP',
                    recipient_user=student_user, title=title, body=body,
                    target_date=today, student=student,
                ):
                    continue
                engine.send(
                    event_type='ASSIGNMENT_DUE', channel='IN_APP', context={},
                    recipient_identifier=str(student_user.id), recipient_type='PARENT',
                    recipient_user=student_user, student=student, title=title, body=body,
                )
                sent += 1
            except Exception as e:
                logger.error(f"Assignment due reminder failed for student {student.id}: {e}")

    logger.info(f"Assignment due-soon notifications sent: {sent} for {school.name}")
    return sent


def trigger_leave_decision(school, recipient_user, recipient_type, status, start_date, end_date, remarks=''):
    """
    One-shot transactional notice fired the moment a leave request (staff
    LeaveApplication or parent-submitted ParentLeaveRequest) is approved or
    rejected. No dedupe needed -- it's tied to a single approve/reject action,
    not a periodic scan, so it can't naturally double-fire.
    """
    from .engine import NotificationEngine

    if not recipient_user:
        return None

    verb = 'approved' if status == 'APPROVED' else 'rejected'
    date_range = f"{start_date} to {end_date}" if start_date and end_date else ''
    title = f"Leave Request {status.title()}"
    body = f"Your leave request{f' ({date_range})' if date_range else ''} has been {verb}."
    if remarks:
        body += f" Remarks: {remarks}"

    engine = NotificationEngine(school)
    return engine.send(
        event_type='LEAVE_DECISION',
        channel='IN_APP',
        context={},
        recipient_identifier=str(recipient_user.id),
        recipient_type=recipient_type,
        recipient_user=recipient_user,
        title=title,
        body=body,
    )


def trigger_daily_school_report(school, date):
    """
    Build and send a comprehensive daily school report to all SCHOOL_ADMIN
    and PRINCIPAL users.  Covers:
      - Student attendance (present / absent / rate)
      - Lesson plans submitted today (published + draft)
      - Current-month pending fee count
      - Teachers on approved leave today

    Args:
        school: School instance
        date:   datetime.date — the report date (usually today)
    """
    config = _get_config(school)
    if config and not getattr(config, 'daily_report_enabled', True):
        logger.info(f"Daily report disabled for {school.name}, skipping")
        return 0

    from .engine import NotificationEngine
    from attendance.models import AttendanceRecord
    from lms.models import LessonPlan

    engine = NotificationEngine(school)

    # --- Student attendance ---
    present = AttendanceRecord.objects.filter(school=school, date=date, status='PRESENT').count()
    absent = AttendanceRecord.objects.filter(school=school, date=date, status='ABSENT').count()
    on_leave = AttendanceRecord.objects.filter(school=school, date=date, status='LEAVE').count()
    total_att = present + absent + on_leave
    att_rate = round(present / total_att * 100, 1) if total_att else 0

    # --- Lesson plans ---
    published_plans = LessonPlan.objects.filter(
        school=school, lesson_date=date, status='PUBLISHED', is_active=True,
    ).count()
    draft_plans = LessonPlan.objects.filter(
        school=school, lesson_date=date, status='DRAFT', is_active=True,
    ).count()

    # --- Pending fees (current month) ---
    try:
        from finance.models import FeePayment
        pending_fees = FeePayment.objects.filter(
            school=school,
            month=date.month,
            year=date.year,
            status__in=['PENDING', 'PARTIAL'],
        ).values('student_id').distinct().count()
    except Exception:
        pending_fees = None

    # --- Teachers on leave today ---
    try:
        from hr.models import LeaveApplication
        teachers_on_leave = LeaveApplication.objects.filter(
            school=school,
            status='APPROVED',
            start_date__lte=date,
            end_date__gte=date,
        ).count()
    except Exception:
        teachers_on_leave = None

    # --- Build report body ---
    date_label = date.strftime('%d %B %Y')
    lines = [f"Daily School Report — {school.name} ({date_label})", ""]
    lines.append("📋 Student Attendance")
    if total_att:
        lines.append(f"  Present: {present}  |  Absent: {absent}  |  Leave: {on_leave}  |  Total: {total_att}  |  Rate: {att_rate}%")
    else:
        lines.append("  No attendance records for today.")

    lines.append("")
    lines.append("📚 Lesson Plans")
    lines.append(f"  Published: {published_plans}  |  Draft: {draft_plans}")

    if pending_fees is not None:
        lines.append("")
        lines.append("💰 Fee Status (this month)")
        lines.append(f"  Students with pending/partial fees: {pending_fees}")

    if teachers_on_leave is not None:
        lines.append("")
        lines.append("🏖 Staff Leave")
        lines.append(f"  Staff on approved leave today: {teachers_on_leave}")

    title = f"Daily Report — {date_label}"
    body = "\n".join(lines)

    admin_users = _get_admin_users(school)
    sent = 0
    for admin_user in admin_users:
        try:
            if _daily_notification_already_sent(
                school=school,
                event_type='GENERAL',
                channel='IN_APP',
                recipient_user=admin_user,
                title=title,
                body=body,
                target_date=timezone.localdate(),
            ):
                logger.info(
                    "Skipped daily school report",
                    extra={'reason_code': 'skipped_due_to_dedupe', 'recipient_user_id': admin_user.id},
                )
                continue

            engine.send(
                event_type='GENERAL',
                channel='IN_APP',
                context={},
                recipient_identifier=str(admin_user.id),
                recipient_type='ADMIN',
                recipient_user=admin_user,
                title=title,
                body=body,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Daily report failed for user {admin_user.id}: {e}")

    logger.info(f"Daily school report sent: {sent} admins for {school.name} on {date}")
    return sent


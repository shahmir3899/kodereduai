"""
Parent module views for registration, child management, leave requests,
messaging, and admin-facing parent/child administration.
"""

import logging
import uuid
from decimal import Decimal

from django.db import models as db_models
from django.db.models import Sum, Count, Q, Avg
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.generics import ListAPIView, CreateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated

from core.permissions import (
    IsParent, IsParentOrAdmin, IsSchoolAdmin, HasSchoolAccess,
    ModuleAccessMixin, get_effective_role, ADMIN_ROLES,
)
from core.mixins import ensure_tenant_school_id, ensure_tenant_schools
from students.models import Student
from .models import (
    ParentProfile,
    ParentChild,
    ParentInvite,
    ParentLeaveRequest,
    ParentMessage,
)
from .serializers import (
    ParentProfileSerializer,
    ParentRegistrationSerializer,
    ParentChildSerializer,
    ParentInviteSerializer,
    ParentLeaveRequestSerializer,
    ParentLeaveReviewSerializer,
    ParentMessageSerializer,
    ChildOverviewSerializer,
)

logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────

def get_parent_profile(request):
    """Return the ParentProfile for the authenticated user, or None."""
    try:
        return request.user.parent_profile
    except ParentProfile.DoesNotExist:
        return None


def get_parent_children_ids(request):
    """
    Return a set of student IDs linked to the requesting parent.
    Used for security checks -- parents must only access their own children.
    """
    profile = get_parent_profile(request)
    if not profile:
        return set()
    return set(
        ParentChild.objects.filter(parent=profile).values_list('student_id', flat=True)
    )


def _resolve_school_id(request):
    """Resolve school_id from header, params, or user."""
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


def _verify_child_access(request, student_id):
    """
    Verify the requesting parent has access to the given student.
    Admins bypass this check.
    """
    role = get_effective_role(request)
    if role in ADMIN_ROLES:
        # An admin sees the children of their OWN schools only. This used to return True
        # for any student id, so an admin of one school could read another school's child.
        if request.user.is_super_admin:
            return True
        return Student.objects.filter(
            id=student_id, school_id__in=ensure_tenant_schools(request) or [],
        ).exists()
    return student_id in get_parent_children_ids(request)


# =============================================================================
# Parent-facing views
# =============================================================================


class ParentRegistrationView(APIView):
    """
    POST register/
    Public endpoint -- register a new parent account using an invite code.
    Creates User + ParentProfile + ParentChild + UserSchoolMembership.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ParentRegistrationSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        return Response(result, status=status.HTTP_201_CREATED)


class MyChildrenView(APIView):
    """
    GET my-children/
    List all children linked to the requesting parent.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request):
        profile = get_parent_profile(request)
        if not profile:
            return Response(
                {'error': 'Parent profile not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        links = ParentChild.objects.filter(
            parent=profile,
        ).select_related('student', 'student__class_obj', 'school')

        school_id = _resolve_school_id(request)
        if school_id:
            links = links.filter(school_id=school_id)

        serializer = ParentChildSerializer(links, many=True)
        return Response(serializer.data)


class ChildOverviewView(APIView):
    """
    GET children/<int:student_id>/overview/
    Aggregated child dashboard: year-scoped attendance (with today's status),
    outstanding fees, latest/previous published exam, next exam, today's
    calendar status and pending leave count. See parents/overview.py.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            student = Student.objects.select_related('class_obj', 'school').get(id=student_id)
        except Student.DoesNotExist:
            return Response(
                {'error': 'Student not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        from academic_sessions.roster import current_placement, placement_label, placement_roll, placement_scope
        from . import overview as ov

        today = timezone.localdate()
        class_obj_id, academic_year_id = placement_scope(student)
        from students import timeline
        segments = timeline.student_timeline(student)
        latest_exam, previous_exam = ov.latest_exams(student, academic_year_id, segments)

        placement = current_placement(student)
        data = {
            'student_id': student.id,
            'student_name': student.name,
            'photo_url': student.photo_url or '',
            'class_name': placement_label(placement, student),
            'roll_number': placement_roll(placement, student),
            'school_name': student.school.name,
            'attendance_summary': ov.attendance_summary(student, academic_year_id, today, segments),
            'fee_summary': ov.fee_summary(student, segments),
            'latest_exam': latest_exam,
            'previous_exam': previous_exam,
            'next_exam': ov.next_exam(student, academic_year_id, class_obj_id, today),
            'today': ov.today_status(
                student.school_id, class_obj_id, today, getattr(placement, 'session_class_id', None),
            ),
            'pending_leave_count': ov.pending_leave_count(student),
        }

        serializer = ChildOverviewSerializer(data)
        return Response(serializer.data)


class ChildAttendanceView(APIView):
    """
    GET children/<int:student_id>/attendance/?month=&year=
    Attendance records for a child, filterable by month/year. A plain list, or
    {records, summary} with ?with_summary=1: installed older apps expect the list.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        from students import history

        try:
            student = Student.objects.select_related('school').get(id=student_id)
        except Student.DoesNotExist:
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Every branch the child has been at; earlier branches' records are tagged.
        read = history.attendance_month if request.query_params.get('with_summary') == '1' else history.attendance_rows
        return Response(read(
            student, month=request.query_params.get('month'), year=request.query_params.get('year'),
        ))


class ChildFeesView(APIView):
    """
    GET children/<int:student_id>/fees/
    Fee payment records for a child. A plain list, or {records, summary} with
    ?with_summary=1: installed older apps expect the list.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        from students import history

        try:
            student = Student.objects.select_related('school').get(id=student_id)
        except Student.DoesNotExist:
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Both branches' ledgers; what is still owed is only the current branch's.
        read = history.fee_page if request.query_params.get('with_summary') == '1' else history.fee_rows
        return Response(read(student))


class ParentPayFeeView(APIView):
    """
    POST children/<int:student_id>/pay-fee/ — DEPRECATED (2026-05-13).
    School-level payment gateway integration has been discontinued.
    See: backend/finance/_deprecated_payment_gateway/README.md
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def post(self, request, student_id):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )


class ChildTimetableView(APIView):
    """
    GET children/<int:student_id>/timetable/
    Timetable entries for a child's class.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            student = Student.objects.select_related('class_obj').get(id=student_id)
        except Student.DoesNotExist:
            return Response(
                {'error': 'Student not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        from academics.timetable_scope import student_timetable

        # The child's section timetable: its overrides over the class's shared entries.
        entries = student_timetable(student).select_related(
            'slot', 'subject', 'teacher',
        ).order_by('day', 'slot__order')

        result = []
        for entry in entries:
            result.append({
                'id': entry.id,
                'day': entry.day,
                'day_display': entry.get_day_display(),
                'slot_name': entry.slot.name,
                'start_time': str(entry.slot.start_time),
                'end_time': str(entry.slot.end_time),
                'slot_applicable_days': entry.slot.applicable_days,
                'subject': entry.subject.name if entry.subject else None,
                'teacher': entry.teacher.full_name if entry.teacher else None,
                'room': entry.room,
            })

        return Response(result)


class ChildLibraryView(APIView):
    """
    GET children/<int:student_id>/library/
    Book issue history (current + past) for a child.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        from library.models import BookIssue

        issues = BookIssue.objects.filter(
            student_id=student_id, borrower_type='STUDENT',
        ).select_related('book').order_by('-issue_date')

        result = []
        for issue in issues:
            result.append({
                'id': issue.id,
                'book_title': issue.book.title,
                'book_author': issue.book.author,
                'issue_date': issue.issue_date,
                'due_date': issue.due_date,
                'return_date': issue.return_date,
                'status': issue.status,
                'fine_amount': str(issue.fine_amount),
                'is_overdue': issue.status in ('ISSUED', 'OVERDUE') and issue.due_date < timezone.localdate(),
            })

        return Response(result)


class ChildTransportView(APIView):
    """
    GET children/<int:student_id>/transport/
    Current transport (bus route/stop/vehicle) assignment for a child.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        from transport.models import TransportAssignment
        from transport.map_data import route_map

        assignment = TransportAssignment.objects.filter(
            student_id=student_id, is_active=True,
        ).select_related('route', 'stop', 'vehicle').first()

        if not assignment:
            return Response(None)

        route = assignment.route
        stop = assignment.stop
        vehicle = assignment.vehicle

        return Response({
            'transport_type': assignment.transport_type,
            'route': {
                'name': route.name,
                'start_location': route.start_location,
                'end_location': route.end_location,
                'distance_km': str(route.distance_km) if route.distance_km is not None else None,
                'estimated_duration_minutes': route.estimated_duration_minutes,
            },
            'stop': {
                'name': stop.name,
                'address': stop.address,
                'stop_order': stop.stop_order,
                'pickup_time': str(stop.pickup_time),
                'drop_time': str(stop.drop_time),
            },
            'vehicle': {
                'vehicle_number': vehicle.vehicle_number,
                'vehicle_type': vehicle.vehicle_type,
                'driver_name': vehicle.driver_name,
                'driver_phone': vehicle.driver_phone,
            } if vehicle else None,
            'map': route_map(route, stop),
        })


class ChildExamScheduleView(APIView):
    """
    GET children/<int:student_id>/exam-schedule/
    Exam schedule (date sheet) for a child's class -- only exams whose
    schedule has been published for that class, per Exam.schedule_published_at.
    Deliberately separate from ChildExamResultsView, which gates on
    Exam.status=PUBLISHED instead.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            student = Student.objects.select_related('class_obj', 'school').get(id=student_id)
        except Student.DoesNotExist:
            return Response(
                {'error': 'Student not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        from examinations.models import Exam
        from academic_sessions.roster import current_year_q, own_section_q, placement_scope

        # This year's exams only: the same master class also has last year's
        # (a previous cohort's) published schedules.
        class_obj_id, year_id = placement_scope(student)
        exams = Exam.objects.filter(
            school=student.school,
            class_obj_id=class_obj_id,
            is_active=True,
            schedule_published_at__isnull=False,
        ).filter(current_year_q(year_id)).filter(own_section_q(student)).select_related('exam_type', 'exam_group').order_by('start_date').prefetch_related(
            'exam_subjects__subject',
        )

        result = []
        for exam in exams:
            subjects = [
                {
                    'subject_name': es.subject.name,
                    'subject_code': es.subject.code,
                    'exam_date': str(es.exam_date) if es.exam_date else None,
                    'start_time': str(es.start_time) if es.start_time else None,
                    'end_time': str(es.end_time) if es.end_time else None,
                }
                for es in exam.exam_subjects.filter(is_active=True).order_by('exam_date')
            ]
            result.append({
                'exam_id': exam.id,
                'exam_name': exam.name,
                'exam_type': exam.exam_type.name if exam.exam_type else None,
                'exam_group_name': exam.exam_group.name if exam.exam_group else None,
                'start_date': str(exam.start_date) if exam.start_date else None,
                'end_date': str(exam.end_date) if exam.end_date else None,
                'subjects': subjects,
            })

        return Response(result)


class ChildExamResultsView(APIView):
    """
    GET children/<int:student_id>/exam-results/
    Exam results for a child, grouped by exam.
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def get(self, request, student_id):
        if not _verify_child_access(request, student_id):
            return Response(
                {'error': 'You do not have access to this child.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        from students import history

        try:
            student = Student.objects.select_related('school').get(id=student_id)
        except Student.DoesNotExist:
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Published results at every branch the child has been at (earlier ones tagged).
        # This used to sort on a field Exam does not have; the error was swallowed and
        # parents always saw an empty list.
        return Response(history.portal_exam_results(student))


class ParentLeaveRequestViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """
    CRUD for a parent's own leave requests.
    Parents can create, list, retrieve, update (cancel), and delete their own requests.
    """
    required_module = 'parents'
    permission_classes = [IsAuthenticated, IsParentOrAdmin]
    serializer_class = ParentLeaveRequestSerializer


    def get_queryset(self):
        profile = get_parent_profile(self.request)
        if not profile:
            return ParentLeaveRequest.objects.none()

        qs = ParentLeaveRequest.objects.filter(
            parent=profile,
        ).select_related('student', 'reviewed_by')

        school_id = _resolve_school_id(self.request)
        if school_id:
            qs = qs.filter(school_id=school_id)

        return qs

    def perform_create(self, serializer):
        profile = get_parent_profile(self.request)
        if not profile:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Parent profile not found.")

        student_id = self.request.data.get('student')
        if student_id and int(student_id) not in get_parent_children_ids(self.request):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have access to this child.")

        student = Student.objects.get(id=student_id)
        serializer.save(
            parent=profile,
            school=student.school,
        )

    def perform_update(self, serializer):
        """Parents can only cancel their own pending requests."""
        instance = self.get_object()
        if instance.status != 'PENDING':
            from rest_framework.exceptions import ValidationError
            raise ValidationError("Only pending requests can be modified.")
        serializer.save()

    def perform_destroy(self, instance):
        """Parents can only delete pending requests (soft-cancel)."""
        if instance.status != 'PENDING':
            from rest_framework.exceptions import ValidationError
            raise ValidationError("Only pending requests can be deleted.")
        instance.status = 'CANCELLED'
        instance.save(update_fields=['status'])


class ParentMessageViewSet(viewsets.ViewSet):
    """
    Parent messaging:
    - GET  messages/threads/           -- list message threads
    - GET  messages/threads/<uuid>/    -- get messages in a thread
    - POST messages/                   -- send a new message
    - PATCH messages/<int:pk>/read/    -- mark a message as read
    """
    permission_classes = [IsAuthenticated, IsParentOrAdmin]

    def list_threads(self, request):
        """List distinct message threads for the current user."""
        user = request.user
        school_id = _resolve_school_id(request)

        messages_qs = ParentMessage.objects.filter(
            db_models.Q(sender_user=user) | db_models.Q(recipient_user=user),
        )
        if school_id:
            messages_qs = messages_qs.filter(school_id=school_id)

        # Get distinct threads with latest message
        thread_ids = messages_qs.values_list('thread_id', flat=True).distinct()

        threads = []
        for tid in thread_ids:
            latest = ParentMessage.objects.filter(
                thread_id=tid,
            ).select_related(
                'sender_user', 'recipient_user', 'student',
            ).order_by('-created_at').first()

            if latest:
                unread_count = ParentMessage.objects.filter(
                    thread_id=tid,
                    recipient_user=user,
                    is_read=False,
                ).count()

                threads.append({
                    'thread_id': str(latest.thread_id),
                    'latest_message': latest.message,
                    'latest_message_at': latest.created_at,
                    'sender': latest.sender_user.get_full_name() or latest.sender_user.username,
                    'recipient': latest.recipient_user.get_full_name() or latest.recipient_user.username,
                    'student_name': latest.student.name,
                    'student_id': latest.student_id,
                    'unread_count': unread_count,
                })

        # Sort threads by latest message time descending
        threads.sort(key=lambda t: t['latest_message_at'], reverse=True)
        return Response(threads)

    def get_thread(self, request, thread_id):
        """Get all messages in a specific thread."""
        user = request.user
        messages = ParentMessage.objects.filter(
            thread_id=thread_id,
        ).filter(
            db_models.Q(sender_user=user) | db_models.Q(recipient_user=user),
        ).select_related(
            'sender_user', 'recipient_user', 'student',
        ).order_by('created_at')

        if not messages.exists():
            return Response(
                {'error': 'Thread not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ParentMessageSerializer(messages, many=True)
        return Response(serializer.data)

    def send_message(self, request):
        """Send a new message (creates new thread or continues existing)."""
        serializer = ParentMessageSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)

        recipient_user_id = request.data.get('recipient_user')
        student_id = request.data.get('student')

        # Verify parent has access to this student
        role = get_effective_role(request)
        if role not in ADMIN_ROLES:
            if student_id and int(student_id) not in get_parent_children_ids(request):
                return Response(
                    {'error': 'You do not have access to this child.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Determine thread_id: re-use existing or create new
        thread_id = request.data.get('thread_id')
        if not thread_id:
            # Check for existing thread between these two users for this student
            existing = ParentMessage.objects.filter(
                student_id=student_id,
            ).filter(
                db_models.Q(
                    sender_user=request.user,
                    recipient_user_id=recipient_user_id,
                ) | db_models.Q(
                    sender_user_id=recipient_user_id,
                    recipient_user=request.user,
                )
            ).values_list('thread_id', flat=True).first()

            thread_id = existing or uuid.uuid4()

        school_id = _resolve_school_id(request)
        student = Student.objects.get(id=student_id)
        school_id = school_id or student.school_id

        msg = ParentMessage.objects.create(
            school_id=school_id,
            thread_id=thread_id,
            sender_user=request.user,
            recipient_user_id=recipient_user_id,
            student_id=student_id,
            message=request.data.get('message', ''),
        )

        return Response(
            ParentMessageSerializer(msg).data,
            status=status.HTTP_201_CREATED,
        )

    def mark_read(self, request, pk):
        """Mark a message as read."""
        try:
            msg = ParentMessage.objects.get(
                id=pk,
                recipient_user=request.user,
            )
        except ParentMessage.DoesNotExist:
            return Response(
                {'error': 'Message not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        msg.is_read = True
        msg.read_at = timezone.now()
        msg.save(update_fields=['is_read', 'read_at'])

        return Response(ParentMessageSerializer(msg).data)


# =============================================================================
# Admin-facing views
# =============================================================================


class AdminParentListView(APIView):
    """
    GET admin/parents/
    List all parents linked to the current school.
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'error': 'school_id is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        parent_links = ParentChild.objects.filter(
            school_id=school_id,
        ).select_related(
            'parent', 'parent__user', 'student', 'student__class_obj',
        )

        from academic_sessions.roster import current_placements_for, placement_label, placement_roll

        parent_links = list(parent_links)
        placements = current_placements_for(school_id, [link.student_id for link in parent_links])

        # Group by parent
        parents_map = {}
        for link in parent_links:
            pid = link.parent_id
            if pid not in parents_map:
                parents_map[pid] = {
                    'parent': ParentProfileSerializer(link.parent).data,
                    'children': [],
                    'child_count': 0,
                }
            parents_map[pid]['child_count'] += 1
            parents_map[pid]['children'].append({
                'link_id': link.id,
                'student_id': link.student_id,
                'student_name': link.student.name,
                'class_name': placement_label(placements.get(link.student_id), link.student),
                'roll_number': placement_roll(placements.get(link.student_id), link.student),
                'relation': link.relation,
                'is_primary': link.is_primary,
                'can_pickup': link.can_pickup,
            })

        results = list(parents_map.values())

        search = (request.query_params.get('search') or '').strip().lower()
        if search:
            search_digits = _digits(search)

            def _matches(entry):
                p = entry['parent']
                haystack = ' '.join(
                    str(p.get(k) or '') for k in ('user_name', 'full_name', 'username', 'email', 'phone')
                ).lower()
                if search in haystack:
                    return True
                if search_digits and search_digits in _digits(p.get('phone') or ''):
                    return True
                return any(search in (c['student_name'] or '').lower() for c in entry['children'])

            results = [r for r in results if _matches(r)]

        # none can't occur here (the list is built from existing links), but
        # parents whose children were all unlinked are simply absent; "multi"
        # is the useful filter for spotting sibling groups.
        children_filter = request.query_params.get('children')
        if children_filter == 'multi':
            results = [r for r in results if r['child_count'] >= 2]
        elif children_filter == 'single':
            results = [r for r in results if r['child_count'] == 1]

        return Response(results)


def _digits(value):
    return ''.join(ch for ch in str(value or '') if ch.isdigit())


def _norm_name(value):
    return ' '.join(str(value or '').split()).lower()


def _school_student_or_404(request, student_id):
    """Student of the active school, or None. Link/unlink used to look records
    up by bare id, so an admin of one school could touch another school's."""
    school_id = _resolve_school_id(request)
    if not school_id:
        return None
    return Student.objects.select_related('school').filter(id=student_id, school_id=school_id).first()


def _school_parent_or_none(request, parent_profile_id):
    """A parent profile reachable from the active school: already linked to a
    child here, or holding an invite from here. Keeps the picker school-scoped."""
    school_id = _resolve_school_id(request)
    if not school_id:
        return None
    profile = ParentProfile.objects.filter(id=parent_profile_id).first()
    if not profile:
        return None
    in_school = (
        ParentChild.objects.filter(parent=profile, school_id=school_id).exists()
        or ParentInvite.objects.filter(used_by=profile, school_id=school_id).exists()
    )
    return profile if in_school else None


class AdminLinkChildView(APIView):
    """
    POST admin/link-child/
    Link an existing parent to a student.
    Body: {parent_profile_id, student_id, relation, is_primary?, can_pickup?}
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def post(self, request):
        parent_profile_id = request.data.get('parent_profile_id')
        student_id = request.data.get('student_id')
        relation = request.data.get('relation', 'FATHER')
        is_primary = request.data.get('is_primary', False)
        can_pickup = request.data.get('can_pickup', True)

        if not parent_profile_id or not student_id:
            return Response(
                {'error': 'parent_profile_id and student_id are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile = _school_parent_or_none(request, parent_profile_id)
        if not profile:
            return Response(
                {'error': 'Parent profile not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        student = _school_student_or_404(request, student_id)
        if not student:
            return Response(
                {'error': 'Student not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if ParentChild.objects.filter(parent=profile, student=student).exists():
            return Response(
                {'error': 'This parent-child link already exists.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        link = ParentChild.objects.create(
            parent=profile,
            student=student,
            school=student.school,
            relation=relation,
            is_primary=is_primary,
            can_pickup=can_pickup,
        )

        return Response(
            ParentChildSerializer(link).data,
            status=status.HTTP_201_CREATED,
        )


class AdminUnlinkChildView(APIView):
    """
    DELETE admin/unlink-child/<int:pk>/
    Remove a parent-child link.
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def delete(self, request, pk):
        link = ParentChild.objects.filter(id=pk, school_id=_resolve_school_id(request)).first()
        if not link:
            return Response(
                {'error': 'Parent-child link not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        link.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _clear_other_primary(link):
    """One primary parent per child: promoting a link demotes the rest."""
    ParentChild.objects.filter(student=link.student, is_primary=True).exclude(id=link.id).update(is_primary=False)


class AdminLinkChildrenView(APIView):
    """
    POST admin/link-children/
    Link one parent to several students (siblings) in one call. Already-linked
    students are skipped rather than failing the whole batch.
    Body: {parent_profile_id, student_ids[], relation, is_primary?, can_pickup?}
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def post(self, request):
        parent_profile_id = request.data.get('parent_profile_id')
        student_ids = request.data.get('student_ids') or []
        relation = request.data.get('relation', 'FATHER')
        is_primary = bool(request.data.get('is_primary', False))
        can_pickup = bool(request.data.get('can_pickup', True))

        if not parent_profile_id or not isinstance(student_ids, list) or not student_ids:
            return Response(
                {'error': 'parent_profile_id and a non-empty student_ids list are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if relation not in dict(ParentChild.RELATION_CHOICES):
            return Response({'error': 'Invalid relation.'}, status=status.HTTP_400_BAD_REQUEST)

        profile = _school_parent_or_none(request, parent_profile_id)
        if not profile:
            return Response({'error': 'Parent profile not found.'}, status=status.HTTP_404_NOT_FOUND)

        school_id = _resolve_school_id(request)
        students = {
            s.id: s for s in Student.objects.filter(id__in=student_ids, school_id=school_id)
        }
        already = set(
            ParentChild.objects.filter(parent=profile, student_id__in=students).values_list('student_id', flat=True)
        )

        linked, skipped = [], []
        for sid in student_ids:
            student = students.get(sid)
            if not student:
                skipped.append({'student_id': sid, 'reason': 'not_found'})
            elif sid in already:
                skipped.append({'student_id': sid, 'reason': 'already_linked'})
            else:
                link = ParentChild.objects.create(
                    parent=profile, student=student, school_id=school_id,
                    relation=relation, is_primary=is_primary, can_pickup=can_pickup,
                )
                if is_primary:
                    _clear_other_primary(link)
                linked.append(link)

        return Response(
            {'linked': ParentChildSerializer(linked, many=True).data, 'skipped': skipped},
            status=status.HTTP_201_CREATED if linked else status.HTTP_200_OK,
        )


class AdminLinkUpdateView(APIView):
    """
    PATCH admin/links/<pk>/
    Edit relation / primary / can-pickup on an existing link.
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def patch(self, request, pk):
        link = ParentChild.objects.filter(id=pk, school_id=_resolve_school_id(request)).first()
        if not link:
            return Response({'error': 'Parent-child link not found.'}, status=status.HTTP_404_NOT_FOUND)

        if 'relation' in request.data:
            if request.data['relation'] not in dict(ParentChild.RELATION_CHOICES):
                return Response({'error': 'Invalid relation.'}, status=status.HTTP_400_BAD_REQUEST)
            link.relation = request.data['relation']
        if 'is_primary' in request.data:
            link.is_primary = bool(request.data['is_primary'])
        if 'can_pickup' in request.data:
            link.can_pickup = bool(request.data['can_pickup'])
        link.save()
        if link.is_primary:
            _clear_other_primary(link)
        return Response(ParentChildSerializer(link).data)


class AdminSiblingSuggestionsView(APIView):
    """
    GET admin/sibling-suggestions/?student_id=<id>[&parent_profile_id=<id>]
    Students likely to be siblings of the given one: a guardian NAME and PHONE
    on their record both match (a shared phone alone is not enough — one phone
    often serves unrelated families). Already linked to parent_profile_id are
    left out. Only a hint; nothing is linked from here.
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def get(self, request):
        student = _school_student_or_404(request, request.query_params.get('student_id'))
        if not student:
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        def pairs(s):
            out = set()
            for name, phone in ((s.parent_name, s.parent_phone), (s.guardian_name, s.guardian_phone)):
                n, p = _norm_name(name), _digits(phone)
                if n and p:
                    out.add((n, p))
            return out

        source_pairs = pairs(student)
        if not source_pairs:
            return Response([])

        names = {n for n, _ in source_pairs}
        candidates = Student.objects.filter(school_id=student.school_id, is_active=True).exclude(id=student.id)
        # DB prefilter on the first name token only (stray inner whitespace
        # defeats iexact); the exact name+phone check runs in Python below.
        name_q = Q()
        for n in names:
            token = n.split(' ')[0]
            name_q |= Q(parent_name__icontains=token) | Q(guardian_name__icontains=token)
        candidates = candidates.filter(name_q)

        already = set()
        parent_profile_id = request.query_params.get('parent_profile_id')
        if parent_profile_id:
            already = set(
                ParentChild.objects.filter(parent_id=parent_profile_id, school_id=student.school_id)
                .values_list('student_id', flat=True)
            )

        from academic_sessions.roster import current_placements_for, placement_label

        matched = [
            c for c in candidates.select_related('class_obj')
            if c.id not in already and pairs(c) & source_pairs
        ]
        placements = current_placements_for(student.school_id, [c.id for c in matched])
        return Response([
            {
                'student_id': c.id,
                'student_name': c.name,
                'class_name': placement_label(placements.get(c.id), c),
                'already_linked_to_other': c.parent_links.exists(),
            }
            for c in matched
        ])


class AdminGenerateInviteView(APIView):
    """
    POST admin/generate-invite/
    Generate a new parent invite code.
    Body: {student_id, relation, parent_phone?}
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def post(self, request):
        serializer = ParentInviteSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        if not _school_student_or_404(request, serializer.validated_data['student_id']):
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)
        invite = serializer.save()
        return Response(
            ParentInviteSerializer(invite).data,
            status=status.HTTP_201_CREATED,
        )

    def get(self, request):
        """Open (unused, unexpired) invites for a student, so admins can see
        and revoke them from the parent drawer."""
        student = _school_student_or_404(request, request.query_params.get('student_id'))
        if not student:
            return Response({'error': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)
        invites = ParentInvite.objects.filter(
            student=student, school_id=student.school_id, is_used=False, expires_at__gt=timezone.now(),
        ).order_by('-created_at')
        return Response(ParentInviteSerializer(invites, many=True).data)


class AdminParentStatusView(APIView):
    """
    GET admin/parent-status/
    {student_id: {linked, pending}} for the active school, so the Students list
    can show a portal pill per row without N requests. Students with neither
    are omitted (the client treats a missing key as "not linked").
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        out = {}
        for row in (
            ParentChild.objects.filter(school_id=school_id)
            .values('student_id').annotate(n=Count('id'))
        ):
            out.setdefault(row['student_id'], {'linked': 0, 'pending': 0})['linked'] = row['n']
        for row in (
            ParentInvite.objects.filter(school_id=school_id, is_used=False, expires_at__gt=timezone.now())
            .values('student_id').annotate(n=Count('id'))
        ):
            out.setdefault(row['student_id'], {'linked': 0, 'pending': 0})['pending'] = row['n']
        return Response(out)


class AdminRevokeInviteView(APIView):
    """DELETE admin/invites/<pk>/ — revoke an unused invite."""
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def delete(self, request, pk):
        invite = ParentInvite.objects.filter(
            id=pk, school_id=_resolve_school_id(request), is_used=False,
        ).first()
        if not invite:
            return Response({'error': 'Invite not found.'}, status=status.HTTP_404_NOT_FOUND)
        invite.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminLeaveRequestListView(APIView):
    """
    GET  admin/leave-requests/         -- list all leave requests for the school
    PATCH admin/leave-requests/<pk>/review/  -- approve/reject a leave request
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'error': 'school_id is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = ParentLeaveRequest.objects.filter(
            school_id=school_id,
        ).select_related('parent', 'parent__user', 'student', 'reviewed_by')

        # Optional filters
        status_filter = request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter.upper())

        student_id = request.query_params.get('student_id')
        if student_id:
            qs = qs.filter(student_id=student_id)

        serializer = ParentLeaveRequestSerializer(qs, many=True)
        return Response(serializer.data)


class AdminLeaveReviewView(APIView):
    """
    PATCH admin/leave-requests/<int:pk>/review/
    Approve or reject a parent leave request.
    """
    permission_classes = [IsAuthenticated, IsSchoolAdmin]

    def patch(self, request, pk):
        # Scoped to the admin's own schools: an unscoped get() let an admin of one school
        # approve another school's leave request by id.
        qs = ParentLeaveRequest.objects.all()
        if not request.user.is_super_admin:
            qs = qs.filter(school_id__in=ensure_tenant_schools(request) or [])
        try:
            leave_request = qs.get(id=pk)
        except ParentLeaveRequest.DoesNotExist:
            return Response(
                {'error': 'Leave request not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if leave_request.status != 'PENDING':
            return Response(
                {'error': 'Only pending requests can be reviewed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ParentLeaveReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        leave_request.status = serializer.validated_data['status']
        leave_request.review_note = serializer.validated_data.get('review_note', '')
        leave_request.reviewed_by = request.user
        leave_request.reviewed_at = timezone.now()
        leave_request.save(update_fields=[
            'status', 'review_note', 'reviewed_by', 'reviewed_at',
        ])

        # Best-effort in-app notice to the parent — never blocks the review response.
        try:
            from notifications.triggers import trigger_leave_decision
            parent_user = getattr(leave_request.parent, 'user', None)
            trigger_leave_decision(
                leave_request.school, parent_user, 'PARENT', leave_request.status,
                leave_request.start_date, leave_request.end_date,
                remarks=leave_request.review_note,
            )
        except Exception as e:
            logger.error(f"Leave decision notification failed for request {leave_request.id}: {e}")

        return Response(ParentLeaveRequestSerializer(leave_request).data)

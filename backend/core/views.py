from collections import Counter
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError, RestrictedError
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import exception_handler

from core.mixins import ensure_tenant_school_id
from core.permissions import HasSchoolAccess

from .models import AIJob, BackgroundTask
from .serializers import AIJobSerializer, BackgroundTaskSerializer


class BackgroundTaskViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """List and retrieve background tasks for the authenticated user."""

    serializer_class = BackgroundTaskSerializer
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    lookup_field = 'celery_task_id'

    def get_queryset(self):
        school_id = ensure_tenant_school_id(self.request)
        qs = BackgroundTask.objects.filter(triggered_by=self.request.user)
        if school_id:
            qs = qs.filter(school_id=school_id)
        cutoff = timezone.now() - timedelta(hours=24)
        return qs.filter(created_at__gte=cutoff)

    @action(detail=True, methods=['post'])
    def cancel(self, request, celery_task_id=None):
        """Cancel a pending/in-progress task. Revokes Celery task and marks as FAILED."""
        task = self.get_object()
        if task.status in (BackgroundTask.Status.SUCCESS, BackgroundTask.Status.FAILED):
            return Response({'detail': 'Task already finished.'}, status=400)

        # Try to cancel DB-backed queued job first (if present).
        try:
            from .job_queue import cancel_queued_job
            cancel_queued_job(task.celery_task_id)
        except Exception:
            pass

        # Try to revoke the Celery task
        try:
            from config.celery import app as celery_app
            celery_app.control.revoke(task.celery_task_id, terminate=True)
        except Exception:
            pass  # Celery may not be reachable; still mark as failed

        task.status = BackgroundTask.Status.FAILED
        task.error_message = 'Cancelled by user'
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'error_message', 'completed_at', 'updated_at'])
        return Response({'detail': 'Task cancelled.'})


class AIJobViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = AIJobSerializer
    permission_classes = [IsAuthenticated, HasSchoolAccess]

    def get_queryset(self):
        school_id = ensure_tenant_school_id(self.request)
        qs = AIJob.objects.filter(triggered_by=self.request.user)
        if school_id:
            qs = qs.filter(school_id=school_id)
        return qs

    @action(detail=True, methods=['post'], url_path='feedback')
    def feedback(self, request, pk=None):
        job = self.get_object()
        accepted = request.data.get('accepted')
        if accepted is None:
            return Response({'detail': 'accepted is required.'}, status=status.HTTP_400_BAD_REQUEST)
        job.accepted = bool(accepted)
        job.save(update_fields=['accepted'])
        return Response({'id': job.id, 'accepted': job.accepted})


# What to call the records that stop a delete, in the order they are mentioned. Exam groups are
# counted only when they hold no exams, or one exam would be mentioned twice.
RESTRICTING_RECORDS = [
    ('Exam', 'exam', 'exams'),
    ('ExamGroup', 'exam group', 'exam groups'),
    ('StudentTermAssessment', 'student assessment', 'student assessments'),
    ('ReportCardOverride', 'saved report card', 'saved report cards'),
    ('ReportCardPromotion', 'promotion result', 'promotion results'),
    ('StudentEnrollment', 'student', 'students'),
    ('SessionClass', 'class section', 'class sections'),
    ('Transfer', 'transfer', 'transfers'),
    ('StudentDiscount', 'student discount', 'student discounts'),
    ('StudentFeeEnrollment', 'student fee sign-up', 'student fee sign-ups'),
    ('HostelAllocation', 'hostel allocation', 'hostel allocations'),
    ('TransportAssignment', 'student on it', 'students on it'),
    ('TransportAttendance', 'transport attendance record', 'transport attendance records'),
    ('StockTransaction', 'stock movement', 'stock movements'),
    ('ItemAssignment', 'item hand-out', 'item hand-outs'),
]


class DeleteBlocked(APIException):
    """A delete refused by a view check rather than a RESTRICT link, e.g. an exam that has marks."""
    status_code = status.HTTP_409_CONFLICT
    default_code = 'delete_blocked'


def blocked_message(subject, found, hint=''):
    """'Math Test has marks for 34 students, so it can't be deleted. Clear its marks first.'"""
    what = ' and '.join(filter(None, [', '.join(found[:-1]), *found[-1:]])) or 'other records'
    return f"{subject} has {what}, so it can't be deleted. {hint}".strip()


def counted(n, one, many):
    return f'{n} {one if n == 1 else many}'


def delete_subject(obj, default='This record'):
    return getattr(obj, 'name', None) or getattr(obj, 'label', None) or default


def restricted_delete_message(exc, context):
    """'Term 1 has 8 exams, so it can't be deleted. Change its name or dates instead.'"""
    counts = Counter(type(obj).__name__ for obj in exc.restricted_objects)
    if counts['Exam']:
        counts.pop('ExamGroup', None)
    found = [counted(counts[key], one, many) for key, one, many in RESTRICTING_RECORDS if counts[key]]
    view = context.get('view')
    subject = 'This record'
    if getattr(view, 'action', None) == 'destroy':
        subject = delete_subject(view.get_queryset().filter(pk=view.kwargs.get('pk')).first())
    return blocked_message(subject, found, getattr(view, 'restricted_delete_hint', ''))


def custom_exception_handler(exc, context):
    """
    Convert Django model ValidationError into a DRF-style 400 response
    so that model-level safeguards (period locks, field validation) return
    clean JSON errors instead of 500s.
    """
    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, 'message_dict'):
            detail = exc.message_dict
        elif hasattr(exc, 'messages'):
            detail = exc.messages
        else:
            detail = [str(exc)]
        return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)

    if isinstance(exc, RestrictedError):
        return Response({'detail': restricted_delete_message(exc, context)}, status=status.HTTP_409_CONFLICT)

    if isinstance(exc, ProtectedError):
        # A protected foreign key (e.g. a fee row holding confirmed Kuickpay money) refused a delete.
        return Response(
            {'detail': 'This record is referenced by other records and cannot be deleted.'},
            status=status.HTTP_409_CONFLICT,
        )

    return exception_handler(exc, context)

"""
Finance views for fee structures, payments, expenses, reports, and AI chat.
"""

import calendar
import logging
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from django.db import transaction
from django.db.models import Sum, Count, Q, Prefetch, F, IntegerField, OuterRef, Subquery
from django.db.models.functions import Coalesce
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.http import FileResponse

from core.permissions import IsSchoolAdmin, IsSchoolAdminOrFinanceManager, FinanceRoleAccessPermission, HasSchoolAccess, get_effective_role, ModuleAccessMixin, ADMIN_ROLES, _is_data_restricted_user, get_teacher_class_scope, get_teacher_master_only_class_scope, get_teacher_session_class_scope, _get_session_class_student_ids
from core.mixins import TenantQuerySetMixin, ensure_tenant_schools, ensure_tenant_school_id, ListETagMixin
from core.class_scope import resolve_class_scope
from students.models import Student, Class
from students.status_groups import ENROLLED_STATUSES
from django.utils import timezone
from django.utils.dateparse import parse_date
from .models import (
    KuickpayBill, KuickpayPaymentAllocation, KuickpaySchoolMapping,
    Account, Transfer, FeeStructure, FeePayment, Expense, OtherIncome,
    ExpenseCategory, IncomeCategory, AnnualFeeCategory, MonthlyFeeCategory,
    DEFAULT_EXPENSE_CATEGORIES, DEFAULT_INCOME_CATEGORIES, SUGGESTED_ANNUAL_CATEGORIES, SUGGESTED_MONTHLY_CATEGORIES,
    FinanceAIChatMessage, MonthlyClosing, AccountSnapshot,
    Discount, Scholarship, StudentDiscount, PaymentGatewayConfig, OnlinePayment,
    StudentFeeEnrollment,
    resolve_fee_amount,
)
from .serializers import (
    AccountSerializer, AccountCreateSerializer,
    TransferSerializer, TransferCreateSerializer,
    FeeStructureSerializer, FeeStructureCreateSerializer, BulkFeeStructureSerializer, BulkStudentFeeStructureSerializer,
    FeePaymentSerializer, FeePaymentCreateSerializer, FeePaymentUpdateSerializer,
    GenerateMonthlySerializer, GenerateOnetimeFeesSerializer, GenerateAnnualFeesSerializer, GenerateSingleFeeSerializer,
    ExpenseCategorySerializer, IncomeCategorySerializer, AnnualFeeCategorySerializer, MonthlyFeeCategorySerializer,
    ExpenseSerializer, ExpenseCreateSerializer,
    OtherIncomeSerializer, OtherIncomeCreateSerializer,
    FinanceAIChatMessageSerializer, FinanceAIChatInputSerializer,
    CloseMonthSerializer, MonthlyClosingSerializer,
    DiscountSerializer, ScholarshipSerializer,
    StudentDiscountSerializer, StudentDiscountCreateSerializer, StudentFeeEnrollmentSerializer,
    PaymentGatewayConfigSerializer,
    OnlinePaymentSerializer, OnlinePaymentInitiateSerializer,
    FeeBreakdownSerializer,
)
from .generation_planner import build_preview_plan
from .class_resolution import resolve_unambiguous_session_class
from .fee_month_summary import month_payments, summarize, summarize_schools

logger = logging.getLogger(__name__)

# Page-driven batches: small enough that one request stays a few seconds on the Starter plan.
GENERATION_BATCH_SIZE = 25
GENERATION_BATCH_MAX = 50
# Missing Kuickpay numbers issued inside one voucher PDF request; more goes through voucher_numbers.
VOUCHER_INLINE_ISSUE_MAX = 25


def can_edit_finance_entry(request, entry):
    """Allow edits only for admins or the original recorder."""
    role = get_effective_role(request)
    if role in ADMIN_ROLES:
        return True
    return getattr(entry, 'recorded_by_id', None) == request.user.id


def _resolve_school_id(request):
    """
    Resolve school_id from: X-School-ID header → request params → user.school_id → fallback.
    """
    # 1. Active school from header (handles JWT auth timing)
    tenant_sid = ensure_tenant_school_id(request)
    if tenant_sid:
        return tenant_sid

    # 2. Explicit request params (super admin use-case)
    school_id = (
        request.query_params.get('school_id')
        or request.data.get('school_id')
        or request.data.get('school')
    )
    if school_id:
        return int(school_id)

    # 3. User's school FK (deprecated but still works)
    if request.user.school_id:
        return request.user.school_id

    # 4. Super admin fallback: if only one school exists, use it
    if request.user.is_super_admin:
        from schools.models import School
        schools = list(School.objects.filter(is_active=True).values_list('id', flat=True)[:2])
        if len(schools) == 1:
            return schools[0]

    return None


def _is_staff_user(request):
    """Check if current user is a staff-level member (not admin/superadmin)."""
    from core.permissions import STAFF_LEVEL_ROLES
    role = get_effective_role(request)
    return role in STAFF_LEVEL_ROLES




def _get_staff_visible_accounts(school_id):
    """Return account IDs that are visible to staff."""
    return list(
        Account.objects.filter(
            school_id=school_id, is_active=True, staff_visible=True
        ).values_list('id', flat=True)
    )



def _current_students_in_classes_q(school_id, class_ids):
    """Q on `student` for students currently enrolled in `class_ids`, from the
    enrollment; the Student.class_obj snapshot only for legacy years without
    enrollment rows."""
    from academic_sessions.roster import current_student_ids_in_classes

    student_ids = current_student_ids_in_classes(school_id, class_ids)
    if student_ids is None:
        return Q(student__class_obj_id__in=class_ids)
    return Q(student_id__in=student_ids)

def _filter_students_by_scope(queryset, school_id, class_id=None, academic_year_id=None,
                              session_class_id=None, year=None, month=None):
    """Apply class/year scope consistently for student selections in finance flows.

    Delegates to academic_sessions.roster: the old chained enrollment filters
    matched a student's enrollment from *any* year for the class condition, so
    generating fees for "Class 1, 2026-27" also reached last year's Class 1
    cohort (now in Class 2), and delete_recreate could reset their paid rows.
    """
    from academic_sessions.roster import filter_students_in_scope

    return filter_students_in_scope(
        queryset,
        school_id,
        academic_year_id=academic_year_id,
        session_class_id=session_class_id,
        class_obj_id=class_id,
        year=year,
        month=month,
    )


def _get_previous_month_balance(school_id, student_id, month, year, monthly_category_id, lock=False):
    """Balance carried into (month, year): the student's latest earlier row of this category, so a
    missing intervening month does not lose it. One implementation, shared with bulk generation."""
    from . import ledger
    return ledger.carry_in_balance(school_id, student_id, monthly_category_id, year, month, lock=lock)


def _scope_student_override_categories(school_id, fee_type, students_data):
    """Every student monthly override must name its category once the school has categories. An
    uncategorised one used to switch off all of the student's per-category overrides and was then
    charged as the fallback for every monthly fee (Fee Setup 'By Student', 2026-11-26). With exactly
    one category the choice is unambiguous, so older app builds keep working; with several we refuse.
    Fills item['monthly_category'] in place; returns an error message or None."""
    model = AnnualFeeCategory if fee_type == 'ANNUAL' else MonthlyFeeCategory
    key = 'annual_category' if fee_type == 'ANNUAL' else 'monthly_category'
    given = {item.get(key) for item in students_data if item.get(key)}
    if given:
        known = set(model.objects.filter(school_id=school_id, id__in=given).values_list('id', flat=True))
        if given - known:
            return 'One or more fee categories do not belong to this school.'
    if fee_type != 'MONTHLY' or all(item.get(key) for item in students_data):
        return None
    active = list(model.objects.filter(school_id=school_id, is_active=True).values_list('id', flat=True)[:2])
    if len(active) > 1:
        return 'Choose which monthly fee (category) these student amounts are for.'
    if active:
        for item in students_data:
            item[key] = item.get(key) or active[0]
    return None


class FeeStructureViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for fee structures (class-level and student-level)."""
    required_module = 'finance'
    queryset = FeeStructure.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return FeeStructureCreateSerializer
        return FeeStructureSerializer

    def get_queryset(self):
        queryset = FeeStructure.objects.select_related('school', 'class_obj', 'student', 'academic_year', 'annual_category', 'monthly_category')

        # Only return active structures unless explicitly requested
        if self.request.query_params.get('show_inactive') != 'true':
            queryset = queryset.filter(is_active=True)

        # Filter by active school (works for all users including super admin)
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        academic_year = self.request.query_params.get('academic_year')
        if academic_year:
            queryset = queryset.filter(Q(academic_year_id=academic_year) | Q(academic_year__isnull=True))

        class_id = self.request.query_params.get('class_id')
        session_class_id = self.request.query_params.get('session_class_id')
        if session_class_id:
            scope = resolve_class_scope(self.request, school_id=school_id)
            if scope['invalid']:
                return queryset.none()
            class_id = scope['class_obj_id'] or class_id
        if class_id:
            # Class-level structures, plus per-student overrides of the students
            # in this class/section for the selected (or current) year. The
            # Student.class_obj snapshot listed overrides under the student's
            # current class instead.
            from academic_sessions.roster import enrollments_in_scope

            enrollments = enrollments_in_scope(
                school_id, academic_year_id=academic_year, session_class_id=session_class_id,
                class_obj_id=class_id, include_inactive=True,
            ) if school_id else None
            if enrollments is None:
                queryset = queryset.filter(Q(class_obj_id=class_id) | Q(student__class_obj_id=class_id))
            else:
                queryset = queryset.filter(Q(class_obj_id=class_id) | Q(student_id__in=enrollments.values('student_id')))

        student_id = self.request.query_params.get('student_id')
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        fee_type = self.request.query_params.get('fee_type')
        if fee_type:
            queryset = queryset.filter(fee_type=fee_type.upper())

        return queryset

    def perform_create(self, serializer):
        from academic_sessions.models import AcademicYear
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})

        extra_kwargs = {'school_id': school_id}

        # Auto-resolve current academic year if not provided
        if not serializer.validated_data.get('academic_year'):
            academic_year = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True,
            ).first()
            if academic_year:
                extra_kwargs['academic_year'] = academic_year

        serializer.save(**extra_kwargs)

    @action(detail=False, methods=['post'])
    def bulk_set(self, request):
        """Bulk set fee structures for multiple classes at once."""
        serializer = BulkFeeStructureSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with user.'}, status=400)

        effective_from = serializer.validated_data['effective_from']
        structures = serializer.validated_data['structures']
        created_count = 0

        # Resolve academic year
        from academic_sessions.models import AcademicYear
        academic_year_id = serializer.validated_data.get('academic_year')
        if not academic_year_id:
            ay = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True,
            ).first()
            if ay:
                academic_year_id = ay.id

        try:
            for item in structures:
                class_id = item['class_obj']
                monthly_amount = item['monthly_amount']
                fee_type = item.get('fee_type', 'MONTHLY')
                annual_category_id = item.get('annual_category')
                monthly_category_id = item.get('monthly_category')

                # Deactivate existing active class-level fee structures for this class + fee_type
                qs = FeeStructure.objects.filter(
                    school_id=school_id,
                    class_obj_id=class_id,
                    student__isnull=True,
                    fee_type=fee_type,
                    is_active=True,
                )
                if fee_type == 'ANNUAL' and annual_category_id:
                    qs = qs.filter(annual_category_id=annual_category_id)
                elif fee_type == 'MONTHLY' and monthly_category_id:
                    qs = qs.filter(monthly_category_id=monthly_category_id)
                elif fee_type == 'MONTHLY' and not monthly_category_id:
                    # Global monthly class-level override should replace all
                    # active monthly class-level rows regardless of category.
                    qs = qs
                qs.update(is_active=False)

                # Create new fee structure
                FeeStructure.objects.create(
                    school_id=school_id,
                    class_obj_id=class_id,
                    fee_type=fee_type,
                    annual_category_id=annual_category_id if fee_type == 'ANNUAL' else None,
                    monthly_category_id=monthly_category_id if fee_type == 'MONTHLY' else None,
                    monthly_amount=monthly_amount,
                    effective_from=effective_from,
                    academic_year_id=academic_year_id,
                )
                created_count += 1
        except Exception as e:
            logger.error(f"Bulk fee structure error: {e}")
            return Response({'detail': str(e)}, status=400)

        return Response({'created': created_count})

    @action(detail=False, methods=['post'], url_path='bulk_set_students')
    def bulk_set_students(self, request):
        """Bulk set student-level fee structure overrides for a class."""
        serializer = BulkStudentFeeStructureSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with user.'}, status=400)

        class_id = serializer.validated_data['class_id']
        fee_type = serializer.validated_data['fee_type']
        effective_from = serializer.validated_data['effective_from']
        students_data = serializer.validated_data['students']

        logger.info(
            "bulk_set_students request: school=%s class=%s fee_type=%s rows=%s effective_from=%s",
            school_id,
            class_id,
            fee_type,
            len(students_data),
            effective_from,
        )

        category_error = _scope_student_override_categories(school_id, fee_type, students_data)
        if category_error:
            return Response({'detail': category_error}, status=400)

        created_count = 0

        try:
            with transaction.atomic():
                student_ids = [item['student_id'] for item in students_data]

                # Validate all students in one query (avoid per-row lookup).
                valid_ids = set(Student.objects.filter(
                    id__in=student_ids,
                    school_id=school_id,
                    class_obj_id=class_id,
                ).values_list('id', flat=True))
                missing_ids = sorted(set(student_ids) - valid_ids)
                if missing_ids:
                    return Response(
                        {
                            'detail': (
                                'Some students do not belong to this school/class context. '
                                f'Refresh and retry. Invalid IDs: {missing_ids[:10]}'
                            )
                        },
                        status=400,
                    )

                # Group updates by scope to reduce query count.
                # Key: category id (or None). Value: list of student ids.
                grouped_student_ids = defaultdict(list)
                for item in students_data:
                    if fee_type == 'ANNUAL':
                        scope_key = item.get('annual_category')
                    else:
                        scope_key = item.get('monthly_category')
                    grouped_student_ids[scope_key].append(item['student_id'])

                for scope_key, scoped_student_ids in grouped_student_ids.items():
                    qs = FeeStructure.objects.filter(
                        school_id=school_id,
                        student_id__in=scoped_student_ids,
                        fee_type=fee_type,
                        is_active=True,
                    )
                    if fee_type == 'ANNUAL':
                        qs = qs.filter(annual_category_id=scope_key)
                    elif scope_key:
                        qs = qs.filter(monthly_category_id=scope_key)
                    else:
                        # Global monthly override (no category selected) should replace
                        # all monthly student-level overrides regardless of category.
                        qs = qs.filter(monthly_category__isnull=True) if fee_type != 'MONTHLY' else qs
                    qs.update(is_active=False)

                # Bulk create new student-level fee structures.
                to_create = []
                for item in students_data:
                    to_create.append(FeeStructure(
                        school_id=school_id,
                        student_id=item['student_id'],
                        fee_type=fee_type,
                        annual_category_id=item.get('annual_category') if fee_type == 'ANNUAL' else None,
                        monthly_category_id=item.get('monthly_category') if fee_type == 'MONTHLY' else None,
                        monthly_amount=item['monthly_amount'],
                        effective_from=effective_from,
                    ))

                FeeStructure.objects.bulk_create(to_create, batch_size=1000)
                created_count = len(to_create)

        except Exception as e:
            logger.error(f"Bulk student fee structure error: {e}")
            return Response({'detail': str(e)}, status=400)

        logger.info(
            "bulk_set_students success: school=%s class=%s created=%s",
            school_id,
            class_id,
            created_count,
        )
        return Response({'created': created_count})


class FeePaymentViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD + bulk generation + summaries for fee payments."""
    required_module = 'finance'
    queryset = FeePayment.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return FeePaymentCreateSerializer
        if self.action in ('update', 'partial_update'):
            return FeePaymentUpdateSerializer
        return FeePaymentSerializer

    def get_queryset(self):
        from academic_sessions.models import StudentEnrollment

        queryset = FeePayment.objects.select_related(
            'school', 'student', 'student__class_obj', 'collected_by', 'account',
            'academic_year', 'annual_category', 'monthly_category',
        ).prefetch_related(
            Prefetch(
                'student__enrollments',
                # Not filtered to is_active=True: a student withdrawn mid-year still needs
                # their enrollment resolved here so their earlier months' fee records group
                # under their real class instead of falling back to a separate bucket
                # (see fee_summary's class_buckets below for the same fix).
                queryset=StudentEnrollment.objects.select_related('session_class', 'academic_year')
                .order_by('-is_active', '-updated_at', '-id'),
                to_attr='prefetched_enrollments',
            ),
            # The "received via Kuickpay" label: one query for the page, not one per row.
            Prefetch(
                'kuickpay_allocations',
                queryset=KuickpayPaymentAllocation.objects.select_related('transaction'),
            ),
            # The payable consumer number column: one query for the page. A suspended or replaced bill
            # is not payable, so it never shows a number.
            Prefetch(
                'student__kuickpay_bills',
                queryset=KuickpayBill.objects.filter(status=KuickpayBill.Status.ACTIVE),
                to_attr='prefetched_kuickpay_bills',
            ),
        )

        # Filter by active school (works for all users including super admin)
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Staff: restrict to payments linked to visible accounts (or no account)
        if _is_staff_user(self.request):
            school_id = school_id or _resolve_school_id(self.request)
            if school_id:
                visible_accounts = _get_staff_visible_accounts(school_id)
                queryset = queryset.filter(
                    Q(account_id__in=visible_accounts) | Q(account__isnull=True)
                )

        # TEACHER: restrict to fees for students in teacher's assigned class sections
        role = get_effective_role(self.request)
        if role == 'TEACHER':
            school_id = school_id or _resolve_school_id(self.request)
            if school_id:
                session_ids = get_teacher_session_class_scope(self.request, school_id=school_id)
                if session_ids:
                    # Section-scoped: students enrolled in assigned sections, plus
                    # master classes only from assignments that have no section
                    # (all class-teacher classes would re-open every section).
                    enrolled_ids = _get_session_class_student_ids(session_ids)
                    legacy_classes = get_teacher_master_only_class_scope(self.request, school_id=school_id)
                    queryset = queryset.filter(
                        Q(student_id__in=enrolled_ids) |
                        _current_students_in_classes_q(school_id, legacy_classes)
                    )
                else:
                    teacher_classes = get_teacher_class_scope(self.request, school_id=school_id)
                    queryset = queryset.filter(_current_students_in_classes_q(school_id, teacher_classes))

        # Filters
        academic_year = self.request.query_params.get('academic_year')
        month = self.request.query_params.get('month')
        year = self.request.query_params.get('year')
        class_id = self.request.query_params.get('class_id')
        session_class_id = self.request.query_params.get('session_class_id')
        fee_status = self.request.query_params.get('status')
        student_id = self.request.query_params.get('student_id')

        if academic_year:
            queryset = queryset.filter(academic_year_id=academic_year)

        if month:
            include_annual = self.request.query_params.get('include_annual', '').lower() in ('true', '1')
            if include_annual:
                queryset = queryset.filter(Q(month=month) | Q(month=0))
            else:
                queryset = queryset.filter(month=month)
        if year:
            queryset = queryset.filter(year=year)
        if (class_id or session_class_id) and school_id:
            # Scope by that year's enrollment only. Filtering class_id on the
            # Student.class_obj snapshot (the student's *current* class) hid a
            # past year's rows once students were promoted -- e.g. 2025-26
            # Playgroup showed 0 of 60 records. Inactive enrollments stay in, so
            # a withdrawn student's earlier fee rows still list.
            from academic_sessions.roster import enrollments_in_scope

            enrollments = enrollments_in_scope(
                school_id,
                academic_year_id=academic_year,
                session_class_id=session_class_id,
                class_obj_id=class_id,
                include_inactive=True,
            )
            if enrollments is None:
                queryset = queryset.filter(student__class_obj_id=class_id)
            else:
                queryset = queryset.filter(student_id__in=enrollments.values('student_id'))
        elif session_class_id:
            # No single school to scope by (super admin across schools): the
            # section already pins school and year.
            queryset = queryset.filter(
                student__enrollments__session_class_id=session_class_id,
            ).distinct()
        elif class_id:
            queryset = queryset.filter(student__class_obj_id=class_id)
        if fee_status:
            queryset = queryset.filter(status=fee_status.upper())
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        fee_type = self.request.query_params.get('fee_type')
        if fee_type:
            queryset = queryset.filter(fee_type=fee_type.upper())

        annual_category = self.request.query_params.get('annual_category')
        if annual_category:
            queryset = queryset.filter(annual_category_id=annual_category)

        monthly_category = self.request.query_params.get('monthly_category')
        if monthly_category:
            queryset = queryset.filter(monthly_category_id=monthly_category)

        return queryset

    def perform_create(self, serializer):
        from academic_sessions.models import AcademicYear
        school_id = self.request.data.get('school') or _resolve_school_id(self.request)
        extra_kwargs = {'collected_by': self.request.user}
        if school_id:
            extra_kwargs['school_id'] = school_id
        # Auto-resolve academic year if not provided
        if not serializer.validated_data.get('academic_year'):
            if school_id:
                ay = AcademicYear.objects.filter(
                    school_id=school_id, is_current=True, is_active=True
                ).first()
                if ay:
                    extra_kwargs['academic_year'] = ay
        serializer.save(**extra_kwargs)

    def perform_update(self, serializer):
        instance = serializer.instance
        amount_paid = serializer.validated_data.get('amount_paid', instance.amount_paid)
        # Row lock held until the save commits, so two simultaneous edits (or an edit during fee
        # generation) are applied one after the other instead of overwriting each other.
        with transaction.atomic():
            FeePayment.objects.select_for_update().get(pk=instance.pk)
            if amount_paid and amount_paid > 0 and not serializer.validated_data.get('payment_date') and not instance.payment_date:
                serializer.save(collected_by=self.request.user, payment_date=timezone.localdate())
            else:
                serializer.save(collected_by=self.request.user)

    @action(detail=False, methods=['post'], url_path='generate_single')
    @transaction.atomic
    def generate_single(self, request):
        """Generate a single fee record from fee structure using bulk-consistent calculations."""
        response = self._generate_single(request)
        record = response.data.get('record') if isinstance(response.data, dict) else None
        if response.status_code < 400 and record and record.get('fee_type') == 'MONTHLY':
            # Created, updated or already there: the student needs this cycle's Kuickpay bill either
            # way (pressing it again repairs a student who has none). Runs after commit, never fails it.
            from .kuickpay.bills import issue_after_fee_change
            issue_after_fee_change(record['school'], record['student'], record['year'], record['month'])
        return response

    def _generate_single(self, request):
        serializer = GenerateSingleFeeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        data = serializer.validated_data
        student_id = data['student']
        fee_type = data['fee_type']
        year = data['year']
        month = data.get('month') if fee_type == 'MONTHLY' else 0
        annual_category_id = data.get('annual_category')
        monthly_category_id = data.get('monthly_category')
        conflict_strategy = data.get('conflict_strategy', 'skip')
        amount_paid = data.get('amount_paid') or Decimal('0')

        try:
            student = Student.objects.get(id=student_id, school_id=school_id, is_active=True)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=404)

        # Auto-resolve academic year if omitted
        from academic_sessions.models import AcademicYear
        academic_year_id = data.get('academic_year')
        if not academic_year_id:
            current_ay = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True
            ).first()
            if current_ay:
                academic_year_id = current_ay.id

        # Validate category ownership
        if fee_type == 'MONTHLY':
            if MonthlyClosing.objects.filter(school_id=school_id, year=year, month=month).exists():
                return Response({'detail': f'Period {year}/{month:02d} is closed. Reopen it before generating fees.'}, status=400)

            category_exists = MonthlyFeeCategory.objects.filter(
                id=monthly_category_id,
                school_id=school_id,
                is_active=True,
            ).exists()
            if not category_exists:
                return Response({'monthly_category': 'Monthly category is invalid, inactive, or from another school.'}, status=400)
        else:
            category_exists = AnnualFeeCategory.objects.filter(
                id=annual_category_id,
                school_id=school_id,
                is_active=True,
            ).exists()
            if not category_exists:
                return Response({'annual_category': 'Annual category is invalid, inactive, or from another school.'}, status=400)

        # Validate account ownership if payment is being recorded
        account_id = data.get('account')
        if amount_paid > 0:
            if not Account.objects.filter(id=account_id, school_id=school_id, is_active=True).exists():
                return Response({'account': 'Account is invalid, inactive, or from another school.'}, status=400)

        base_amount = resolve_fee_amount(
            student,
            fee_type,
            annual_category_id=annual_category_id,
            monthly_category_id=monthly_category_id,
            academic_year_id=academic_year_id,
            year=year,
            month=month,
        )
        if base_amount is None:
            from . import optional_fees
            category = optional_fees.category_for(fee_type, annual_category_id, monthly_category_id)
            if optional_fees.is_enrolled_only(category):
                return Response({'detail': f'{student.name} is not enrolled in {category.name} for this period, or it has no price.'}, status=400)
            return Response({'detail': 'No fee structure found for the selected student/type/category.'}, status=400)

        # Discounts covering this fee come off the charge, as in bulk generation.
        from . import fee_discounts, optional_fees
        discount_category = optional_fees.category_for(fee_type, annual_category_id, monthly_category_id)
        first_day, last_day = optional_fees.billing_period(fee_type, year, month or None, academic_year_id)
        discount_amount, discount_detail = fee_discounts.apply(
            base_amount,
            fee_discounts.rules_for(
                school_id, [student.id], discount_category, first_day, last_day, academic_year_id,
            ).get(student.id),
        )
        base_amount = base_amount - discount_amount

        previous_balance = Decimal('0')
        base_monthly_fee = None
        if fee_type == 'MONTHLY':
            previous_balance = _get_previous_month_balance(
                school_id=school_id,
                student_id=student.id,
                month=month,
                year=year,
                monthly_category_id=monthly_category_id,
                lock=True,
            )
            base_monthly_fee = base_amount
            amount_due = previous_balance + base_amount
        else:
            amount_due = base_amount

        existing_payment = FeePayment.objects.filter(
            school_id=school_id,
            student_id=student.id,
            fee_type=fee_type,
            month=month,
            year=year,
            annual_category_id=annual_category_id,
            monthly_category_id=monthly_category_id,
        ).order_by('id').select_for_update().first()

        if existing_payment:
            if existing_payment.carried_from_exit_id:
                # Took over a balance from another branch (transfer): never regenerated.
                same_computed_values = True
            elif fee_type == 'MONTHLY':
                same_computed_values = (
                    (existing_payment.previous_balance or Decimal('0')) == previous_balance
                    and (existing_payment.base_monthly_fee or Decimal('0')) == base_monthly_fee
                    and (existing_payment.amount_due or Decimal('0')) == amount_due
                )
            else:
                same_computed_values = (existing_payment.amount_due or Decimal('0')) == amount_due

            if same_computed_values:
                return Response({
                    'created': False,
                    'updated': False,
                    'skipped': True,
                    'message': 'Fee record already exists and matches current fee structure.',
                    'record': FeePaymentSerializer(existing_payment, context={'request': request}).data,
                })

            if conflict_strategy == 'skip':
                return Response({
                    'created': False,
                    'updated': False,
                    'skipped': True,
                    'message': 'Conflicting fee record exists and was skipped.',
                    'record': FeePaymentSerializer(existing_payment, context={'request': request}).data,
                })

            if conflict_strategy == 'update':
                if (existing_payment.amount_paid or Decimal('0')) > amount_due:
                    return Response({
                        'created': False,
                        'updated': False,
                        'skipped': True,
                        'protected_conflict': True,
                        'message': 'Existing record has amount_paid greater than recalculated amount_due; skipped for safety.',
                        'record': FeePaymentSerializer(existing_payment, context={'request': request}).data,
                    }, status=409)

                existing_payment.amount_due = amount_due
                existing_payment.discount_amount = discount_amount
                existing_payment.discount_detail = discount_detail
                if fee_type == 'MONTHLY':
                    existing_payment.previous_balance = previous_balance
                    existing_payment.base_monthly_fee = base_monthly_fee
                if data.get('notes') is not None:
                    existing_payment.notes = data.get('notes')
                existing_payment.save()
                return Response({
                    'created': False,
                    'updated': True,
                    'skipped': False,
                    'message': 'Existing fee record updated using current fee structure.',
                    'record': FeePaymentSerializer(existing_payment, context={'request': request}).data,
                })

            # delete_recreate re-inserts the row with nothing paid, so a row with a recorded
            # payment is protected exactly like the 'update' case above.
            from .tasks import _allocated_fee_row_ids, _has_recorded_payment
            if _has_recorded_payment(existing_payment, _allocated_fee_row_ids([existing_payment.id])):
                return Response({
                    'created': False,
                    'updated': False,
                    'skipped': True,
                    'protected_conflict': True,
                    'message': 'Existing record has a recorded payment; it was not deleted or recreated.',
                    'record': FeePaymentSerializer(existing_payment, context={'request': request}).data,
                }, status=409)
            existing_payment.delete()

        create_kwargs = {
            'school_id': school_id,
            'student': student,
            'fee_type': fee_type,
            'month': month,
            'year': year,
            'annual_category_id': annual_category_id,
            'monthly_category_id': monthly_category_id,
            'academic_year_id': academic_year_id,
            'amount_due': amount_due,
            'discount_amount': discount_amount,
            'discount_detail': discount_detail,
            'amount_paid': amount_paid,
            'notes': data.get('notes', ''),
            'collected_by': request.user,
        }
        if fee_type == 'MONTHLY':
            create_kwargs['previous_balance'] = previous_balance
            create_kwargs['base_monthly_fee'] = base_monthly_fee

        if amount_paid > 0:
            create_kwargs['account_id'] = account_id
            create_kwargs['payment_method'] = data.get('payment_method', 'CASH')
            create_kwargs['payment_date'] = data.get('payment_date')
            create_kwargs['receipt_number'] = data.get('receipt_number', '')

        payment = FeePayment.objects.create(**create_kwargs)
        return Response({
            'created': True,
            'updated': False,
            'skipped': False,
            'message': 'Fee record created from fee structure.',
            'record': FeePaymentSerializer(payment, context={'request': request}).data,
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def resolve_amount(self, request):
        """Resolve fee amount for a student + fee_type and optional category from FeeStructure."""
        student_id = request.query_params.get('student_id')
        fee_type = request.query_params.get('fee_type', 'MONTHLY')
        annual_category_id = request.query_params.get('annual_category')
        monthly_category_id = request.query_params.get('monthly_category')

        if not student_id:
            return Response({'detail': 'student_id is required.'}, status=400)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school context.'}, status=400)

        try:
            student = Student.objects.get(id=student_id, school_id=school_id)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=404)

        amount = resolve_fee_amount(
            student,
            fee_type,
            annual_category_id=annual_category_id,
            monthly_category_id=monthly_category_id,
            academic_year_id=request.query_params.get('academic_year') or None,
        )
        source = None
        if amount is not None:
            today = timezone.localdate()
            extra_filters = {}
            if fee_type == 'ANNUAL' and annual_category_id:
                extra_filters['annual_category_id'] = annual_category_id
            elif fee_type == 'MONTHLY' and monthly_category_id:
                extra_filters['monthly_category_id'] = monthly_category_id

            has_student_override = FeeStructure.objects.filter(
                school_id=school_id,
                student=student,
                fee_type=fee_type,
                is_active=True,
                effective_from__lte=today,
                **extra_filters,
            ).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=today)
            ).exists()
            source = 'student_override' if has_student_override else 'class_default'

        return Response({
            'student_id': int(student_id),
            'fee_type': fee_type,
            'annual_category': int(annual_category_id) if annual_category_id else None,
            'monthly_category': int(monthly_category_id) if monthly_category_id else None,
            'amount': str(amount) if amount is not None else None,
            'source': source,
        })

    @action(detail=False, methods=['get'])
    def preview_generation(self, request):
        """Dry-run preview: shows what generate would create without making changes."""
        fee_type = request.query_params.get('fee_type', 'MONTHLY')
        class_id = request.query_params.get('class_id')
        session_class_id = request.query_params.get('session_class_id')
        year_param = request.query_params.get('year', timezone.localdate().year)
        month_param = request.query_params.get('month', timezone.localdate().month)
        academic_year_id = request.query_params.get('academic_year')
        annual_categories = request.query_params.get('annual_categories', '')
        monthly_categories = request.query_params.get('monthly_categories', '')

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school context.'}, status=400)

        month = int(month_param) if fee_type == 'MONTHLY' else 0
        year = int(year_param)

        # Same month cutoff as generate_monthly_fees_task, so the preview
        # counts exactly the students the task will bill.
        students = _filter_students_by_scope(
            Student.objects.filter(school_id=school_id, is_active=True),
            school_id,
            class_id=class_id,
            academic_year_id=academic_year_id,
            session_class_id=session_class_id,
            year=year if month else None,
            month=month or None,
        ).select_related('class_obj')

        # Parse annual category IDs for ANNUAL preview
        cat_ids = []
        if fee_type == 'ANNUAL' and annual_categories:
            cat_ids = [int(x) for x in annual_categories.split(',') if x.strip().isdigit()]

        # Parse monthly category IDs for MONTHLY preview
        monthly_cat_ids = []
        if fee_type == 'MONTHLY' and monthly_categories:
            monthly_cat_ids = [int(x) for x in monthly_categories.split(',') if x.strip().isdigit()]

        preview = build_preview_plan(
            school_id=school_id,
            students=students,
            fee_type=fee_type,
            year=year,
            month=month,
            annual_category_ids=cat_ids,
            monthly_category_ids=monthly_cat_ids,
            academic_year_id=academic_year_id,
        )
        if fee_type == 'MONTHLY':
            # Existing records without a Kuickpay number (e.g. a run stopped before step 2), so the
            # page can offer to issue just those.
            from .kuickpay.bills import enabled_mapping, students_missing_bill
            preview['missing_kuickpay_numbers'] = len(students_missing_bill(
                school_id, year, month, students.values_list('id', flat=True),
            )) if enabled_mapping(school_id) is not None else 0
        return Response(preview)

    @action(detail=False, methods=['post'])
    def generate_monthly(self, request):
        """Bulk generate fee payment records (background task)."""
        serializer = GenerateMonthlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        month = serializer.validated_data['month']
        year = serializer.validated_data['year']
        class_id = serializer.validated_data.get('class_id')
        session_class_id = serializer.validated_data.get('session_class_id')
        academic_year_id = serializer.validated_data.get('academic_year')
        monthly_category_ids = serializer.validated_data.get('monthly_category_ids')
        conflict_strategy = serializer.validated_data.get('conflict_strategy', 'skip')

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        # Quick validation — block closed periods before dispatching task
        if MonthlyClosing.objects.filter(school_id=school_id, year=year, month=month).exists():
            return Response({
                'detail': f'Period {year}/{month:02d} is closed. Reopen it before generating fees.'
            }, status=400)

        requested_category_ids = set(monthly_category_ids or [])
        valid_monthly_categories = MonthlyFeeCategory.objects.filter(
            id__in=requested_category_ids,
            school_id=school_id,
            is_active=True,
        )
        valid_monthly_category_ids = set(valid_monthly_categories.values_list('id', flat=True))
        missing_category_ids = sorted(requested_category_ids - valid_monthly_category_ids)
        if missing_category_ids:
            return Response({
                'monthly_category_ids': (
                    'Some monthly categories are invalid, inactive, or from another school: '
                    f'{missing_category_ids}'
                )
            }, status=400)

        from core.models import BackgroundTask
        from .tasks import generate_monthly_fees_task

        task_kwargs = {
            'school_id': school_id,
            'month': month,
            'year': year,
            'class_id': class_id,
            'session_class_id': session_class_id,
            'academic_year_id': academic_year_id,
            'monthly_category_ids': list(valid_monthly_category_ids),
            'conflict_strategy': conflict_strategy,
        }
        title = f"Generating fees for {month}/{year}"

        if request.data.get('batch_offset') is not None:
            return self._generate_monthly_batch(request, school_id, task_kwargs)

        # Production runs no queue worker (no Celery, nothing consuming the DB job queue), so a
        # dispatched job would wait forever. The web page uses the batched mode above; this one-shot
        # path always runs inline. Kept for scripts and any caller that has not moved to batches.
        from core.task_utils import run_task_sync
        try:
            bg_task = run_task_sync(
                generate_monthly_fees_task, BackgroundTask.TaskType.FEE_GENERATION,
                title, school_id, request.user, task_kwargs=task_kwargs,
            )
        except Exception as e:
            return Response({'detail': str(e)}, status=500)
        return Response({
            'task_id': bg_task.celery_task_id,
            'message': bg_task.result_data.get('message', 'Fees generated.') if bg_task.result_data else 'Fees generated.',
            'result': bg_task.result_data,
        })

    def _scope_student_ids(self, school_id, data, year, month):
        """Scope students in a stable order, so batches by offset never skip or repeat anyone."""
        def _int(key):
            value = data.get(key)
            return int(value) if value not in (None, '') else None
        qs = _filter_students_by_scope(
            Student.objects.filter(school_id=school_id, is_active=True), school_id,
            class_id=_int('class_id'), academic_year_id=_int('academic_year'),
            session_class_id=_int('session_class_id'), year=year, month=month,
        )
        return list(qs.order_by('id').values_list('id', flat=True))

    @staticmethod
    def _batch_window(data):
        try:
            offset = max(0, int(data.get('batch_offset') or 0))
            size = int(data.get('batch_size') or GENERATION_BATCH_SIZE)
        except (TypeError, ValueError):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'batch_offset': 'batch_offset and batch_size must be numbers.'})
        return offset, min(max(size, 1), GENERATION_BATCH_MAX)

    def _generate_monthly_batch(self, request, school_id, task_kwargs):
        """One batch of the page-driven generation: the page calls again with next_offset until it
        is null, drawing a progress bar from done/total. Each call is short, so no worker is needed."""
        import uuid
        from .tasks import generate_monthly_fees_task

        year, month = task_kwargs['year'], task_kwargs['month']
        all_ids = self._scope_student_ids(school_id, request.data, year, month)
        offset, size = self._batch_window(request.data)
        batch = all_ids[offset:offset + size]
        # Clamped: an offset past the end (a repeated or stale call) must not report done > total.
        done = min(offset + len(batch), len(all_ids))
        is_last = done >= len(all_ids)

        result = {}
        if batch:
            result = generate_monthly_fees_task.apply(
                kwargs={**task_kwargs, 'only_student_ids': batch, 'activate_kuickpay': False, 'notify': False},
                task_id=f'batch-{uuid.uuid4()}',
            ).get()
            if result.get('error'):
                return Response({'detail': result['error']}, status=400)

        changed = bool(result.get('created') or result.get('updated')) or bool(request.data.get('changed_before'))
        if is_last and changed:
            # Once per run, as the one-shot task does; a failure here never fails the generation.
            try:
                from schools.models import School
                from notifications.triggers import trigger_fee_pending_in_app
                trigger_fee_pending_in_app(School.objects.get(pk=school_id), month, year)
            except Exception:
                logger.exception('Fee-pending notification failed for school %s (%s/%s)', school_id, month, year)

        return Response({
            'total': len(all_ids), 'done': done, 'next_offset': None if is_last else done,
            'result': result,
        })

    @action(detail=False, methods=['post'], url_path='issue_kuickpay_bills')
    def issue_kuickpay_bills(self, request):
        """Issue this month's Kuickpay bills in batches (page-driven, like batched generation).

        Body: year, month, batch_offset, optional batch_size/class_id/session_class_id/academic_year.
        Only scope students who have a monthly row that month are counted. Safe to repeat: a student
        who already has the bill is counted as unchanged. A school without Kuickpay returns enabled=false.
        """
        from .kuickpay.bills import enabled_mapping, issue_bills_batch

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)
        try:
            year, month = int(request.data.get('year')), int(request.data.get('month'))
        except (TypeError, ValueError):
            return Response({'detail': 'year and month are required.'}, status=400)
        if enabled_mapping(school_id) is None:
            return Response({'enabled': False, 'total': 0, 'done': 0, 'next_offset': None, 'counts': {}})

        scope = self._scope_student_ids(school_id, request.data, year, month)
        with_rows = set(FeePayment.objects.filter(
            school_id=school_id, fee_type='MONTHLY', year=year, month=month, student_id__in=scope,
        ).values_list('student_id', flat=True))
        all_ids = [sid for sid in scope if sid in with_rows]
        offset, size = self._batch_window(request.data)
        batch = all_ids[offset:offset + size]
        done = min(offset + len(batch), len(all_ids))
        return Response({
            'enabled': True, 'total': len(all_ids), 'done': done,
            'next_offset': None if done >= len(all_ids) else done,
            'counts': issue_bills_batch(school_id, year, month, batch),
        })

    @action(detail=False, methods=['post'], url_path='generate_onetime_fees')
    def generate_onetime_fees(self, request):
        """Generate one-time fee records (ADMISSION, ANNUAL, BOOKS, etc.) for specified students."""
        serializer = GenerateOnetimeFeesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        student_ids = serializer.validated_data.get('student_ids') or []
        class_id = serializer.validated_data.get('class_id')
        fee_types = serializer.validated_data['fee_types']
        year = serializer.validated_data['year']
        month_for_monthly = serializer.validated_data.get('month', 0)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        if any(ft in ('MONTHLY', 'ANNUAL') for ft in fee_types):
            return Response({
                'fee_types': 'MONTHLY and ANNUAL generation require category selection. Use monthly/annual generation endpoints.'
            }, status=400)

        # Resolve academic year
        from academic_sessions.models import AcademicYear
        academic_year_id = serializer.validated_data.get('academic_year')
        if not academic_year_id:
            ay = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True
            ).first()
            if ay:
                academic_year_id = ay.id

        students = Student.objects.filter(
            school_id=school_id,
            is_active=True,
        )
        if student_ids:
            students = students.filter(id__in=student_ids)
        students = _filter_students_by_scope(
            students,
            school_id,
            class_id=None if student_ids else class_id,
            academic_year_id=academic_year_id,
        )

        from core.models import BackgroundTask
        from .tasks import generate_onetime_fees_task

        task_kwargs = {
            'school_id': school_id,
            'fee_types': fee_types,
            'year': year,
            'month_for_monthly': month_for_monthly,
            'class_id': class_id,
            'student_ids': student_ids,
            'academic_year_id': academic_year_id,
        }
        title = f"Generating one-time fees for {year}"

        operation_count = students.count() * len(fee_types)
        sync_threshold = 300

        if operation_count < sync_threshold:
            from core.task_utils import run_task_sync
            try:
                bg_task = run_task_sync(
                    generate_onetime_fees_task,
                    BackgroundTask.TaskType.FEE_GENERATION,
                    title,
                    school_id,
                    request.user,
                    task_kwargs=task_kwargs,
                )
            except Exception as e:
                return Response({'detail': str(e)}, status=500)

            return Response({
                'task_id': bg_task.celery_task_id,
                'message': bg_task.result_data.get('message', 'Fees generated.') if bg_task.result_data else 'Fees generated.',
                'result': bg_task.result_data,
            })

        from core.task_utils import dispatch_background_task
        bg_task = dispatch_background_task(
            celery_task_func=generate_onetime_fees_task,
            task_type=BackgroundTask.TaskType.FEE_GENERATION,
            title=title,
            school_id=school_id,
            user=request.user,
            task_kwargs=task_kwargs,
        )
        return Response({
            'task_id': bg_task.celery_task_id,
            'message': 'Fee generation started.',
        }, status=202)

    @action(detail=False, methods=['post'], url_path='generate_annual_fees')
    def generate_annual_fees(self, request):
        """Generate ANNUAL fee payment records per-class, per-category.

        Creates one FeePayment per (student, category) combo. Uses resolve_fee_amount
        with annual_category_id to find the correct amount from FeeStructure.
        """
        serializer = GenerateAnnualFeesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        class_id = serializer.validated_data.get('class_id')
        session_class_id = serializer.validated_data.get('session_class_id')
        cat_ids = serializer.validated_data['annual_category_ids']
        year = serializer.validated_data['year']
        conflict_strategy = serializer.validated_data.get('conflict_strategy', 'skip')

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        # Resolve academic year
        from academic_sessions.models import AcademicYear
        academic_year_id = serializer.validated_data.get('academic_year')
        if not academic_year_id:
            ay = AcademicYear.objects.filter(
                school_id=school_id, is_current=True, is_active=True
            ).first()
            if ay:
                academic_year_id = ay.id

        # Validate categories belong to this school
        valid_cats = AnnualFeeCategory.objects.filter(
            id__in=cat_ids, school_id=school_id, is_active=True,
        )
        valid_cat_ids = set(valid_cats.values_list('id', flat=True))
        missing_cat_ids = sorted(set(cat_ids) - valid_cat_ids)
        if missing_cat_ids:
            return Response({
                'annual_category_ids': (
                    'Some annual categories are invalid, inactive, or from another school: '
                    f'{missing_cat_ids}'
                )
            }, status=400)
        if not valid_cat_ids:
            return Response({'detail': 'No valid annual categories found.'}, status=400)

        students = Student.objects.filter(
            school_id=school_id,
            is_active=True,
        )
        students = _filter_students_by_scope(
            students,
            school_id,
            class_id=class_id,
            academic_year_id=academic_year_id,
            session_class_id=session_class_id,
        )

        from core.models import BackgroundTask
        from .tasks import generate_annual_fees_task

        task_kwargs = {
            'school_id': school_id,
            'year': year,
            'annual_category_ids': list(valid_cat_ids),
            'class_id': class_id,
            'session_class_id': session_class_id,
            'academic_year_id': academic_year_id,
            'conflict_strategy': conflict_strategy,
        }
        title = f"Generating annual fees for {year}"

        operation_count = students.count() * len(valid_cat_ids)
        sync_threshold = 300

        if operation_count < sync_threshold:
            from core.task_utils import run_task_sync
            try:
                bg_task = run_task_sync(
                    generate_annual_fees_task,
                    BackgroundTask.TaskType.FEE_GENERATION,
                    title,
                    school_id,
                    request.user,
                    task_kwargs=task_kwargs,
                )
            except Exception as e:
                return Response({'detail': str(e)}, status=500)

            return Response({
                'task_id': bg_task.celery_task_id,
                'message': bg_task.result_data.get('message', 'Annual fees generated.') if bg_task.result_data else 'Annual fees generated.',
                'result': bg_task.result_data,
            })

        from core.task_utils import dispatch_background_task
        bg_task = dispatch_background_task(
            celery_task_func=generate_annual_fees_task,
            task_type=BackgroundTask.TaskType.FEE_GENERATION,
            title=title,
            school_id=school_id,
            user=request.user,
            task_kwargs=task_kwargs,
        )
        return Response({
            'task_id': bg_task.celery_task_id,
            'message': 'Annual fee generation started.',
        }, status=202)

    @action(detail=False, methods=['post'])
    def bulk_update(self, request):
        """Bulk update amount_paid for multiple fee payment records.

        Supports two modes:
        - Normal: records=[{id, amount_paid, account, ...}]
        - Pay full: pay_full=true, ids=[...], account=N, payment_method=...
          Sets each record's amount_paid = amount_due automatically.
        """
        pay_full = request.data.get('pay_full', False)
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        if pay_full:
            ids = request.data.get('ids', [])
            account_id = request.data.get('account')
            payment_method = request.data.get('payment_method', 'CASH')
            if not ids:
                return Response({'detail': 'No IDs provided.'}, status=400)
            if not account_id:
                return Response({'detail': 'Please select account'}, status=400)

            payment_ids = list(
                FeePayment.objects.filter(id__in=ids, school_id=school_id)
                .order_by('id').values_list('id', flat=True)
            )
            updated_count = 0
            for payment_id in payment_ids:
                # One lock per record (id order): a concurrent edit or generation waits instead of racing.
                with transaction.atomic():
                    payment = FeePayment.objects.select_for_update().get(pk=payment_id)
                    payment.amount_paid = payment.amount_due
                    payment.account_id = account_id
                    payment.payment_method = payment_method
                    payment.collected_by = request.user
                    if not payment.payment_date:
                        payment.payment_date = timezone.localdate()
                    payment.save()
                updated_count += 1
            return Response({'updated': updated_count, 'errors': []})

        records = request.data.get('records', [])
        if not records:
            return Response({'detail': 'No records provided.'}, status=400)

        # Validate that all records have an account
        for item in records:
            if not item.get('account'):
                return Response({'detail': 'Please select account'}, status=400)

        updated_count = 0
        errors = []
        for item in records:
            try:
                with transaction.atomic():
                    payment = FeePayment.objects.select_for_update().get(id=item['id'], school_id=school_id)
                    if 'amount_paid' in item:
                        payment.amount_paid = Decimal(str(item['amount_paid']))
                    if 'payment_date' in item:
                        payment.payment_date = item['payment_date']
                    elif Decimal(str(item.get('amount_paid', 0))) > 0 and not payment.payment_date:
                        payment.payment_date = timezone.localdate()
                    if 'payment_method' in item:
                        payment.payment_method = item['payment_method']
                    if 'account' in item:
                        payment.account_id = item['account']
                    payment.collected_by = request.user
                    payment.save()
                updated_count += 1
            except FeePayment.DoesNotExist:
                errors.append(f"Record {item.get('id')} not found")
            except Exception as e:
                errors.append(f"Record {item.get('id')}: {str(e)}")

        return Response({'updated': updated_count, 'errors': errors})

    @action(detail=False, methods=['post'])
    def bulk_delete(self, request):
        """Bulk delete fee payment records by IDs."""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'detail': 'No IDs provided.'}, status=400)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        payments = FeePayment.objects.filter(id__in=ids, school_id=school_id)
        deleted_count = 0
        errors = []
        for payment in payments:
            try:
                payment.delete()
                deleted_count += 1
            except Exception as e:
                errors.append(f"Record {payment.id}: {str(e)}")

        result = {'deleted': deleted_count}
        if errors:
            result['errors'] = errors
        return Response(result)

    @action(detail=False, methods=['get'])
    def monthly_summary(self, request):
        """Get aggregated summary for a month/year."""
        month = request.query_params.get('month', timezone.localdate().month)
        year = request.query_params.get('year', timezone.localdate().year)
        school_id = _resolve_school_id(request)

        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        payments = month_payments(
            [school_id], month, year,
            academic_year_id=request.query_params.get('academic_year'),
            fee_type=request.query_params.get('fee_type'),
        )

        monthly_category = request.query_params.get('monthly_category')
        if monthly_category:
            payments = payments.filter(monthly_category_id=monthly_category)

        summary = summarize(payments)

        # Per-class breakdown, by the section each student was in for the
        # payment's own academic year (same rule fee_summary uses). Grouping on
        # Student.class_obj put a past year's totals under the class students
        # were promoted into. Students with no enrollment that year fall back to
        # the snapshot class.
        from academic_sessions.models import SessionClass, StudentEnrollment

        year_enrollment = StudentEnrollment.objects.filter(
            student_id=OuterRef('student_id'),
            academic_year_id=OuterRef('academic_year_id'),
        ).order_by('-is_active', '-updated_at', '-id')
        by_class_rows = list(
            payments.order_by()
            .annotate(
                placement_session_class_id=Subquery(year_enrollment.values('session_class_id')[:1]),
                placement_class_id=Coalesce(
                    Subquery(year_enrollment.values('class_obj_id')[:1]),
                    F('student__class_obj_id'),
                    output_field=IntegerField(),
                ),
            )
            .values('placement_session_class_id', 'placement_class_id')
            .annotate(
                total_due=Sum('amount_due'),
                total_collected=Sum('amount_paid'),
                count=Count('id'),
            )
        )
        section_labels = {
            sc.id: sc.label
            for sc in SessionClass.objects.filter(
                id__in={r['placement_session_class_id'] for r in by_class_rows if r['placement_session_class_id']},
            )
        }
        class_names = dict(Class.objects.filter(
            id__in={r['placement_class_id'] for r in by_class_rows if r['placement_class_id']},
        ).values_list('id', 'name'))
        by_class = sorted(
            (
                {
                    'class_id': r['placement_class_id'],
                    'session_class_id': r['placement_session_class_id'],
                    'class_name': (
                        section_labels.get(r['placement_session_class_id'])
                        or class_names.get(r['placement_class_id'])
                    ),
                    'total_due': r['total_due'],
                    'total_collected': r['total_collected'],
                    'count': r['count'],
                }
                for r in by_class_rows
            ),
            key=lambda item: item['class_name'] or '',
        )

        return Response({
            'month': int(month),
            'year': int(year),
            **summary,
            'by_class': by_class,
        })

    @action(detail=False, methods=['get'])
    def fee_summary(self, request):
        """Canonical fee summary endpoint.

        Returns aggregated totals, status counts, and by-class / by-category
        breakdowns with deterministic ordering.  Both Fee Overview and Fee
        Collect pages should consume this single endpoint for stat cards so
        that class ordering is always consistent.

        Accepted query params (all optional, applied by get_queryset):
            month, year, fee_type, class_id, session_class_id,
            academic_year, annual_category, monthly_category, status
        """
        from academic_sessions.models import SessionClass, StudentEnrollment

        # A monthly row's amount_due already carries the previous month's balance, so
        # summing across months would count it again; the totals below only make sense
        # for one month (month=0 selects annual-type rows).
        if request.query_params.get('month') in (None, ''):
            return Response({'detail': 'month is required (use month=0 for annual fees).'}, status=400)

        qs = self.get_queryset()

        # --- Global aggregates ---
        totals = qs.aggregate(
            total_due=Sum('amount_due'),
            total_collected=Sum('amount_paid'),
        )
        total_due = totals['total_due'] or Decimal('0')
        total_collected = totals['total_collected'] or Decimal('0')

        status_counts = qs.values('status').annotate(count=Count('id'))
        counts = {item['status']: item['count'] for item in status_counts}

        # Count unique students
        total_students = qs.values('student_id').distinct().count()

        # --- Resolve academic year for session class lookup ---
        academic_year_id = request.query_params.get('academic_year')

        # Build a mapping: student_id → session_class for the active academic year
        school_id = _resolve_school_id(request)
        student_session_map = {}
        session_class_meta = {}   # session_class_id → {display_name, section, grade_level, label}

        if academic_year_id and school_id:
            enrollments = (
                StudentEnrollment.objects
                .filter(
                    academic_year_id=academic_year_id,
                    session_class__school_id=school_id,
                    session_class__is_active=True,
                )
                .select_related('session_class')
                # Not filtered to is_active=True: a student withdrawn mid-year still needs
                # their session_class resolved so their earlier months' fee records group
                # under their real class instead of falling into the master-class fallback
                # bucket below (produced two rows for the same visible class name). Ordered
                # so that if a student has more than one enrollment row for the year, the
                # active one (if any) is processed last and wins the dict assignment.
                .order_by('is_active', 'id')
            )
            for enrollment in enrollments:
                sc = enrollment.session_class
                student_session_map[enrollment.student_id] = sc.id
                if sc.id not in session_class_meta:
                    label = f"{sc.display_name} - {sc.section}" if sc.section else sc.display_name
                    session_class_meta[sc.id] = {
                        'display_name': sc.display_name,
                        'section': sc.section,
                        'grade_level': sc.grade_level,
                        'label': label,
                    }

        # --- By-class breakdown (session-class-aware) ---
        # Memoized per class_obj_id: covers students with no StudentEnrollment row at
        # all for this academic year (not just an inactive one — the enrollments query
        # above already handles that case). Same fallback used by
        # FeePaymentSerializer._get_session_class so the class_key produced here always
        # matches what the payment list returns for expand-row matching.
        fallback_session_class_cache = {}

        def _get_fallback_session_class(class_obj_id):
            if not academic_year_id or not school_id:
                return None
            if class_obj_id not in fallback_session_class_cache:
                fallback_session_class_cache[class_obj_id] = resolve_unambiguous_session_class(
                    class_obj_id, academic_year_id, school_id,
                )
            return fallback_session_class_cache[class_obj_id]

        class_buckets = {}  # key → {class_name, grade_level, section, students: set, total_due, total_collected}
        for payment in qs.values('student_id', 'student__class_obj_id', 'student__class_obj__name',
                                  'student__class_obj__section', 'student__class_obj__grade_level',
                                  'student__status', 'amount_due', 'amount_paid'):
            sid = payment['student_id']
            sc_id = student_session_map.get(sid)
            if not sc_id:
                fallback_sc = _get_fallback_session_class(payment['student__class_obj_id'])
                if fallback_sc:
                    sc_id = fallback_sc.id
                    if sc_id not in session_class_meta:
                        label = f"{fallback_sc.display_name} - {fallback_sc.section}" if fallback_sc.section else fallback_sc.display_name
                        session_class_meta[sc_id] = {
                            'display_name': fallback_sc.display_name,
                            'section': fallback_sc.section,
                            'grade_level': fallback_sc.grade_level,
                            'label': label,
                        }
            # A student is "left" (no longer currently enrolled) for any status outside
            # ENROLLED_STATUSES — WITHDRAWN, TRANSFERRED or GRADUATED. These students still
            # count toward the class's totals (they were billed while enrolled), but are
            # reported separately so staff can tell a still-open balance from a still-current
            # family apart from one that has already left.
            is_left = payment['student__status'] not in ENROLLED_STATUSES

            if sc_id and sc_id in session_class_meta:
                meta = session_class_meta[sc_id]
                key = f"sc:{sc_id}"
                # class_key must match frontend getPaymentClassKey() format
                class_key = f"session:{sc_id}"
                class_name = meta['label']
                grade_level = meta['grade_level']
                section = meta['section']
            else:
                master_id = payment['student__class_obj_id']
                master_name = payment['student__class_obj__name'] or 'Unknown'
                master_section = payment['student__class_obj__section'] or ''
                grade_level = payment['student__class_obj__grade_level'] or 0
                key = f"mc:{master_id}" if master_id else f"name:{master_name}"
                class_key = f"class:{master_name}" if master_name else f"id:{master_id}"
                class_name = f"{master_name} - {master_section}" if master_section else master_name
                section = master_section

            if key not in class_buckets:
                class_buckets[key] = {
                    'class_key': class_key,
                    'class_name': class_name,
                    'grade_level': grade_level,
                    'section': section,
                    'students': set(),
                    'left_students': set(),
                    'total_due': Decimal('0'),
                    'total_collected': Decimal('0'),
                    'left_total_due': Decimal('0'),
                    'left_total_collected': Decimal('0'),
                    'record_count': 0,
                }
            bucket = class_buckets[key]
            bucket['students'].add(sid)
            bucket['total_due'] += payment['amount_due'] or Decimal('0')
            bucket['total_collected'] += payment['amount_paid'] or Decimal('0')
            bucket['record_count'] += 1
            if is_left:
                bucket['left_students'].add(sid)
                bucket['left_total_due'] += payment['amount_due'] or Decimal('0')
                bucket['left_total_collected'] += payment['amount_paid'] or Decimal('0')

        def _section_sort_key(s):
            s = (s or '').strip()
            if not s:
                return (-1, '')
            try:
                return (int(s), '')
            except ValueError:
                return (0, s.upper())

        by_class = sorted(
            class_buckets.values(),
            key=lambda b: (b['grade_level'], _section_sort_key(b['section']), b['class_name']),
        )
        by_class_response = [
            {
                'class_key': b['class_key'],
                'class_name': b['class_name'],
                'students': len(b['students']),
                'count': len(b['students']),
                'total_due': b['total_due'],
                'total_collected': b['total_collected'],
                # Sub-total for students no longer currently enrolled (WITHDRAWN/
                # TRANSFERRED/GRADUATED), already included in the totals
                # above — additive, so existing consumers of this endpoint that
                # ignore these fields keep working unchanged.
                'left_count': len(b['left_students']),
                'left_total_due': b['left_total_due'],
                'left_total_collected': b['left_total_collected'],
            }
            for b in by_class
        ]

        # --- By-category breakdown ---
        by_category_qs = qs.exclude(
            monthly_category__isnull=True, annual_category__isnull=True
        )
        category_buckets = {}
        for payment in by_category_qs.values(
            'monthly_category__id', 'monthly_category__name',
            'annual_category__id', 'annual_category__name',
            'amount_due', 'amount_paid',
        ):
            cat_id = payment['monthly_category__id'] or payment['annual_category__id']
            cat_name = payment['monthly_category__name'] or payment['annual_category__name'] or 'Uncategorized'
            cat_key = cat_id or cat_name
            if cat_key not in category_buckets:
                category_buckets[cat_key] = {
                    'category_id': cat_id,
                    'category_name': cat_name,
                    'total_due': Decimal('0'),
                    'total_collected': Decimal('0'),
                    'count': 0,
                }
            cb = category_buckets[cat_key]
            cb['total_due'] += payment['amount_due'] or Decimal('0')
            cb['total_collected'] += payment['amount_paid'] or Decimal('0')
            cb['count'] += 1

        by_category = sorted(category_buckets.values(), key=lambda c: c['category_name'])

        # --- Month/year from query params (echo back for frontend) ---
        month_param = request.query_params.get('month')
        year_param = request.query_params.get('year')

        return Response({
            'month': int(month_param) if month_param else None,
            'year': int(year_param) if year_param else None,
            'total_students': total_students,
            'total_due': total_due,
            'total_collected': total_collected,
            'total_pending': max(Decimal('0'), total_due - total_collected),
            'paid_count': counts.get('PAID', 0),
            'partial_count': counts.get('PARTIAL', 0),
            'unpaid_count': counts.get('UNPAID', 0),
            'advance_count': counts.get('ADVANCE', 0),
            'by_class': by_class_response,
            'by_category': by_category,
        })

    @action(detail=False, methods=['get'])
    def student_ledger(self, request):
        """Get all payment records for a specific student."""
        student_id = request.query_params.get('student_id')
        if not student_id:
            return Response({'detail': 'student_id is required.'}, status=400)

        payments = self.get_queryset().filter(student_id=student_id).order_by('-year', '-month')
        serializer = FeePaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='monthly_summary_all')
    def monthly_summary_all(self, request):
        """Fee collection summary across all accessible schools in the org.

        Same fields as monthly_summary per school (and combined under
        ``grand``), so the dashboards read one shape either way.
        """
        from schools.models import School
        month = int(request.query_params.get('month', timezone.localdate().month))
        year = int(request.query_params.get('year', timezone.localdate().year))

        school_ids = ensure_tenant_schools(request)
        if not school_ids:
            return Response({'detail': 'No schools accessible.'}, status=400)

        schools = list(School.objects.filter(id__in=school_ids, is_active=True))
        per_school, grand = summarize_schools(
            schools, month, year, fee_type=request.query_params.get('fee_type'),
        )
        return Response({
            'month': month,
            'year': year,
            'schools': per_school,
            'grand': grand,
        })

    @action(detail=False, methods=['get'], url_path='vouchers')
    def vouchers(self, request):
        """A4 PDF of fee vouchers (School copy | Student copy, 3 students per page).

        Students are those with a MONTHLY row in ?month&year inside this viewset's scope (school,
        class/section filters, teacher sections), optionally narrowed by ?student_ids=1,2. Totals
        come from finance.vouchers, the same rules as the student's pending balance.
        """
        from . import vouchers as voucher_mod

        try:
            month = int(request.query_params.get('month'))
            year = int(request.query_params.get('year'))
        except (TypeError, ValueError):
            return Response({'detail': 'month and year are required.'}, status=400)
        if not 1 <= month <= 12:
            return Response({'detail': 'month must be 1-12.'}, status=400)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)
        from schools.models import School
        school = School.objects.get(id=school_id)

        scope = self.get_queryset().filter(fee_type='MONTHLY', month=month, year=year)
        raw_ids = request.query_params.get('student_ids')
        if raw_ids:
            try:
                wanted = [int(x) for x in raw_ids.split(',') if x.strip()]
            except ValueError:
                return Response({'detail': 'student_ids must be comma-separated numbers.'}, status=400)
            scope = scope.filter(student_id__in=wanted)
        student_ids = list(scope.values_list('student_id', flat=True).distinct())

        only_unpaid = request.query_params.get('only_unpaid', '1').lower() not in ('0', 'false')
        due_date = None
        if request.query_params.get('due_date'):
            due_date = parse_date(request.query_params['due_date'])
            if not due_date:
                return Response({'detail': 'due_date must be YYYY-MM-DD.'}, status=400)
        from .kuickpay.bills import enabled_mapping, issue_bills_batch, paused_bills, students_missing_bill
        config = voucher_mod.voucher_config(school.finance_config)
        # A school that does not print the number must not wait for numbers to be issued before printing.
        kuickpay_live = config['print_kuickpay'] and enabled_mapping(school_id) is not None
        missing = students_missing_bill(school_id, year, month, student_ids) if kuickpay_live else []
        is_json = request.query_params.get('format') == 'json'
        if missing and not is_json and len(missing) <= VOUCHER_INLINE_ISSUE_MAX:
            # Safety net for prints that skipped the page's pre-step (mobile app, direct download):
            # a handful of numbers is a few seconds, so issue them rather than print a slip without one.
            issue_bills_batch(school_id, year, month, missing)
            missing = students_missing_bill(school_id, year, month, student_ids)

        vouchers = voucher_mod.build_vouchers(
            school, student_ids, year, month, only_unpaid=only_unpaid, due_date=due_date,
        )
        if is_json:
            # In-app preview: the first few vouchers as data, drawn by the web page.
            from . import voucher_stamp
            from .models import Account
            accounts = voucher_mod.voucher_accounts(school, config)
            bank = accounts[0] if accounts else None  # phone apps installed before there could be two
            return Response({
                'count': len(vouchers),
                'school_name': school.name,
                'logo': school.logo or '',
                'note': config['voucher_note'] or '',
                'show': config['voucher_show'],
                'stamp': voucher_stamp.stamp_data(school, config),
                'office_line': config['print_office_line'],
                'contact': voucher_mod.school_contact_line(school) if config['voucher_show']['contact'] else '',
                'bank': {f: getattr(bank, f) for f in Account.BANK_DETAIL_FIELDS} if bank else None,
                'accounts': [voucher_mod.account_json(a, config) for a in accounts],
                'transfer_line': voucher_mod.transfer_line(accounts, config),
                'strips_per_page': voucher_mod.strips_per_page(accounts),
                'vouchers': [voucher_mod.voucher_json(v) for v in vouchers[:3]],
                'kuickpay': {
                    'enabled': kuickpay_live,
                    'missing_numbers': len(missing),
                    'not_payable': [
                        {'student_id': sid, 'reason': reason}
                        for sid, reason in sorted(paused_bills(school_id, student_ids).items())
                    ] if kuickpay_live else [],
                },
            })
        student_only = request.query_params.get('copies') == 'student'
        pdf = voucher_mod.render_vouchers_pdf(school, vouchers, student_copies_only=student_only)
        filename = f"fee-vouchers-{year}-{month:02d}{'-student-copies' if student_only else ''}.pdf"
        response = FileResponse(BytesIO(pdf), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['X-Voucher-Count'] = str(len(vouchers))
        response['X-Kuickpay-Missing'] = str(len(missing))
        return response

    @action(detail=False, methods=['post'], url_path='voucher_numbers')
    def voucher_numbers(self, request):
        """Issue missing Kuickpay numbers for the vouchers about to be printed, one batch per call.

        Same scope as ``vouchers`` (query params: month, year, class/section filters, student_ids; a
        teacher reaches only their sections). Works on the students still missing a number, so the
        page just calls again until ``remaining`` is 0. Returns {enabled, issued, remaining, counts}.
        """
        from .kuickpay.bills import enabled_mapping, issue_bills_batch, students_missing_bill

        try:
            month = int(request.query_params.get('month'))
            year = int(request.query_params.get('year'))
        except (TypeError, ValueError):
            return Response({'detail': 'month and year are required.'}, status=400)
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)
        if enabled_mapping(school_id) is None:
            return Response({'enabled': False, 'issued': 0, 'remaining': 0, 'counts': {}})

        scope = self.get_queryset().filter(fee_type='MONTHLY', month=month, year=year)
        raw_ids = request.query_params.get('student_ids')
        if raw_ids:
            try:
                scope = scope.filter(student_id__in=[int(x) for x in raw_ids.split(',') if x.strip()])
            except ValueError:
                return Response({'detail': 'student_ids must be comma-separated numbers.'}, status=400)
        student_ids = list(scope.values_list('student_id', flat=True).distinct())
        missing = students_missing_bill(school_id, year, month, student_ids)
        counts = issue_bills_batch(school_id, year, month, missing[:GENERATION_BATCH_SIZE])
        remaining = len(students_missing_bill(school_id, year, month, student_ids))
        return Response({
            'enabled': True, 'issued': counts.get('created', 0), 'remaining': remaining, 'counts': counts,
        })


class _VoucherSettingsBase(ModuleAccessMixin, APIView):
    """What the voucher settings endpoints share: who may use them, the school, and checking input."""
    required_module = 'finance'
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def _school(self, request):
        from schools.models import School
        school_id = _resolve_school_id(request)
        return School.objects.filter(id=school_id).first() if school_id else None

    def _clean(self, school, data):
        """(updates, error message): only known settings, checked. voucher_show may be partial."""
        from .vouchers import COPIES
        from .voucher_stamp import NAME_MAX, STAMPS
        from schools.models import default_finance_config
        updates = {}

        if 'due_day' in data:
            try:
                due_day = int(data['due_day'])
            except (TypeError, ValueError):
                return None, 'Due day must be a number.'
            if not 1 <= due_day <= 28:
                return None, 'Due day must be between 1 and 28.'
            updates['due_day'] = due_day

        error = self._clean_accounts(school, data, updates)
        if error:
            return None, error

        if 'voucher_note' in data:
            voucher_note = str(data['voucher_note'] or '').strip()
            if len(voucher_note) > 150:
                return None, 'Note must be 150 characters or fewer.'
            updates['voucher_note'] = voucher_note

        for key in ('print_kuickpay', 'print_office_line', 'default_only_unpaid'):
            if key in data:
                if not isinstance(data[key], bool):
                    return None, f'{key} must be true or false.'
                updates[key] = data[key]

        if 'default_copies' in data:
            if data['default_copies'] not in COPIES:
                return None, f"default_copies must be one of: {', '.join(COPIES)}."
            updates['default_copies'] = data['default_copies']

        if 'voucher_stamp' in data:
            if data['voucher_stamp'] not in STAMPS:
                return None, f"voucher_stamp must be one of: {', '.join(STAMPS)}."
            updates['voucher_stamp'] = data['voucher_stamp']

        if 'stamp_name' in data:
            stamp_name = ' '.join(str(data['stamp_name'] or '').split())
            if len(stamp_name) > NAME_MAX:
                return None, f'The name on the stamp must be {NAME_MAX} characters or fewer.'
            try:
                stamp_name.encode('cp1252')  # the PDF's own fonts have nothing else
            except UnicodeEncodeError:
                return None, 'Use English letters for the name on the stamp.'
            updates['stamp_name'] = stamp_name

        if 'voucher_show' in data:
            show = data['voucher_show']
            known = default_finance_config()['voucher_show']
            if not isinstance(show, dict) or any(k not in known or not isinstance(v, bool) for k, v in show.items()):
                return None, f"voucher_show takes true or false for: {', '.join(known)}."
            updates['voucher_show'] = show
        return updates, None

    @staticmethod
    def _clean_accounts(school, data, updates):
        """Which accounts print, and the number parents send their transfer screenshot to."""
        from .vouchers import MAX_ACCOUNTS, voucher_config
        config = voucher_config(school.finance_config)
        saved_ids, saved_number = config['voucher_bank_account_ids'], config['transfer_proof_number']

        ids = None
        if 'voucher_bank_account_ids' in data:
            ids = data['voucher_bank_account_ids']
            if not isinstance(ids, list) or not all(str(i).isdigit() for i in ids):
                return 'voucher_bank_account_ids must be a list of account ids.'
            ids = list(dict.fromkeys(int(i) for i in ids))
        elif 'voucher_bank_account_id' in data:
            # A phone app installed before there could be two accounts: it knows only the first and sends
            # it back with every other change, which must not drop the second.
            one = data['voucher_bank_account_id'] or None
            if one is not None and not str(one).isdigit():
                return 'Pick an active bank account of this school.'
            if (int(one) if one else None) != config['voucher_bank_account_id']:
                ids = [int(one)] if one else []
        if ids is not None:
            if len(ids) > MAX_ACCOUNTS:
                return f'A voucher has room for {MAX_ACCOUNTS} accounts.'
            added = [i for i in ids if i not in saved_ids]
            if Account.objects.filter(
                id__in=added, school_id=school.id, is_active=True, account_type=Account.AccountType.BANK,
            ).count() != len(added):
                return 'Pick an active bank account of this school.'
            updates['voucher_bank_account_ids'] = ids
            updates['voucher_bank_account_id'] = ids[0] if ids else None

        if 'transfer_proof_number' in data:
            number = ' '.join(str(data['transfer_proof_number'] or '').split())
            if number and (not re.fullmatch(r'\+?[0-9 -]{10,20}', number) or sum(ch.isdigit() for ch in number) < 10):
                return 'Enter a full phone number for the transfer screenshot, such as 0300 1234567.'
            updates['transfer_proof_number'] = number

        # Schools that printed an account before this number existed keep printing it until they change it.
        now_ids = updates.get('voucher_bank_account_ids', saved_ids)
        number = updates.get('transfer_proof_number', saved_number)
        if now_ids and not number and (saved_number or any(i not in saved_ids for i in now_ids)):
            return ('Add the number parents send their transfer screenshot to (Settings > Finance). '
                    'Transfers are not marked paid automatically.')
        return None

    @staticmethod
    def _merged(config, updates):
        from .vouchers import voucher_config
        config = voucher_config(config)
        show = {**config['voucher_show'], **updates.get('voucher_show', {})}
        return {**config, **updates, 'voucher_show': show}


class FeeVoucherSettingsView(_VoucherSettingsBase):
    """GET/PUT the school's voucher settings (School.finance_config).

    Anyone with finance read access can read; only admins change it, matching
    FinanceRoleAccessPermission (a finance MANAGER is read-only). The due day is also copied to
    the Kuickpay mapping so the bank and the paper voucher never show different due dates.
    Every real change is logged (AdminActionLog): these settings decide where parents send money.
    """
    LOG_ACTION = 'voucher_settings_update'

    def get_permissions(self):
        # A teacher may print vouchers for their sections, so they need the due day and print defaults;
        # get() gives them nothing else.
        if self.request.method == 'GET' and self._is_teacher(self.request):
            return [IsAuthenticated(), HasSchoolAccess()]
        return super().get_permissions()

    @staticmethod
    def _is_teacher(request):
        return request.user.is_authenticated and get_effective_role(request) == 'TEACHER'

    def _payload(self, school):
        from .kuickpay.bills import enabled_mapping
        from . import voucher_qr, voucher_stamp
        from .vouchers import due_day_for, school_contact_line, strips_per_page, voucher_accounts, voucher_config
        config = voucher_config(school.finance_config)
        config['due_day'] = due_day_for(school)
        banks = Account.objects.filter(
            school_id=school.id, is_active=True, account_type=Account.AccountType.BANK,
        ).order_by('name')
        printed = voucher_accounts(school, config)
        # What will really print: a closed account stays in the saved list but is not offered as chosen.
        config['voucher_bank_account_ids'] = [a.id for a in printed]
        config['voucher_bank_account_id'] = printed[0].id if printed else None
        config.pop('voucher_qr', None)
        saved = school.finance_config or {}
        kuickpay_account = KuickpaySchoolMapping.objects.filter(
            school_id=school.id).values_list('settlement_account_id', flat=True).first()

        def qr(account):
            text = voucher_qr.saved_text(saved, account)
            return voucher_qr.matrix(text) if text else None

        return {
            **config,
            'bank_details_locked': False,  # read by phone apps installed while a lock existed
            'contact_line': school_contact_line(school),
            'stamp_name_default': voucher_stamp.short_name(school.name),
            'strips_per_page': strips_per_page(printed),
            'bank_accounts': [
                {'id': a.id, 'name': a.name, 'bank_name': a.bank_name, 'account_title': a.account_title,
                 'account_number': a.account_number, 'iban': a.iban,
                 'qr': qr(a), 'qr_outdated': voucher_qr.is_outdated(saved, a),
                 # Printing it is allowed, but both kinds of payment then share one bank statement.
                 'receives_kuickpay': a.id == kuickpay_account}
                for a in banks
            ],
            'kuickpay_enabled': enabled_mapping(school.id) is not None,
            'last_change': self._last_change(school),
        }

    def _last_change(self, school):
        from core.models import AdminActionLog
        entry = (
            AdminActionLog.objects.select_related('actor')
            .filter(action=self.LOG_ACTION, school_id=school.id).order_by('-created_at', '-id').first()
        )
        if not entry:
            return None
        by = (entry.actor.get_full_name() or entry.actor.username) if entry.actor else ''
        return {'at': entry.created_at, 'by': by}

    @staticmethod
    def _changes(school, old, new):
        """{setting: [old, new]} for what this save really changes; accounts by name, not just id."""
        def flat(config):
            return {**{k: v for k, v in config.items() if k not in ('voucher_show', 'voucher_bank_account_id')},
                    **{f'voucher_show.{k}': v for k, v in config['voucher_show'].items()}}

        old, new = flat(old), flat(new)
        changes = {key: [old.get(key), value] for key, value in new.items() if old.get(key) != value}
        if 'voucher_bank_account_ids' in changes:
            both = changes['voucher_bank_account_ids']
            names = dict(Account.objects.filter(
                school_id=school.id, id__in=[i for ids in both for i in ids],
            ).values_list('id', 'name'))
            changes['voucher_bank_account_ids'] = [
                ', '.join(f'{names.get(i, "?")} (#{i})' for i in ids) or None for ids in both]
        return changes

    def get(self, request):
        school = self._school(request)
        if not school:
            return Response({'detail': 'No school selected.'}, status=400)
        if self._is_teacher(request):
            from .vouchers import due_day_for, strips_per_page, voucher_accounts, voucher_config
            config = voucher_config(school.finance_config)
            return Response({
                'due_day': due_day_for(school),
                'strips_per_page': strips_per_page(voucher_accounts(school, config)),
                'default_copies': config['default_copies'], 'default_only_unpaid': config['default_only_unpaid'],
            })
        return Response(self._payload(school))

    def put(self, request):
        school = self._school(request)
        if not school:
            return Response({'detail': 'No school selected.'}, status=400)
        updates, error = self._clean(school, request.data)
        if error:
            return Response({'detail': error}, status=400)

        from core.audit import log_admin_action
        from schools.models import School
        from .vouchers import voucher_config
        with transaction.atomic():
            # Re-read under a lock: a super admin's due day change writes the same JSON.
            school = School.objects.select_for_update().get(id=school.id)
            saved = school.finance_config or {}
            changes = self._changes(school, voucher_config(saved), self._merged(saved, updates))
            # Only what the school really set is stored, so a later change of a default still reaches it.
            if 'voucher_show' in updates:
                updates['voucher_show'] = {**(saved.get('voucher_show') or {}), **updates['voucher_show']}
            school.finance_config = {**saved, **updates}
            school.save(update_fields=['finance_config', 'updated_at'])
            if 'due_day' in updates:
                KuickpaySchoolMapping.objects.filter(school_id=school.id).update(
                    due_day=updates['due_day'], updated_at=timezone.now(),
                )
            if changes:
                log_admin_action(request, self.LOG_ACTION, school, metadata={'changes': changes}, school_id=school.id)
        return Response(self._payload(school))


class VoucherSampleView(_VoucherSettingsBase):
    """POST: a PDF of one made-up voucher, drawn by the real printer code with the settings sent (saved
    or not), so a school sees exactly what it will print. Saves nothing."""

    def post(self, request):
        from .vouchers import render_vouchers_pdf, sample_voucher
        school = self._school(request)
        if not school:
            return Response({'detail': 'No school selected.'}, status=400)
        updates, error = self._clean(school, request.data)
        if error:
            return Response({'detail': error}, status=400)
        config = self._merged(school.finance_config, updates)
        pdf = render_vouchers_pdf(
            school, [sample_voucher(school, config)],
            student_copies_only=config['default_copies'] == 'student', config=config,
        )
        return FileResponse(BytesIO(pdf), content_type='application/pdf', filename='fee-voucher-sample.pdf')


class VoucherQRView(FeeVoucherSettingsView):
    """The QR code printed beside one of the school's accounts. POST {account, image}: read it from a
    picture. DELETE ?account=: remove it. Both return the voucher settings."""
    http_method_names = ['post', 'delete', 'options']
    parser_classes = [MultiPartParser]

    def post(self, request):
        from . import voucher_qr
        school, account, error = self._account(request, request.data.get('account'))
        if error:
            return error
        image = request.FILES.get('image')
        if not image:
            return Response({'detail': 'Choose a picture of the QR code.'}, status=400)
        try:
            text = voucher_qr.read_image(image)
            voucher_qr.check_matches(text, account)
        except voucher_qr.QRError as problem:
            return Response({'detail': str(problem)}, status=400)
        return self._save(request, school, account, {'text': text, 'for': voucher_qr.account_key(account)})

    def delete(self, request):
        school, account, error = self._account(request, request.query_params.get('account'))
        return error or self._save(request, school, account, None)

    def _account(self, request, account_id):
        school = self._school(request)
        if not school:
            return None, None, Response({'detail': 'No school selected.'}, status=400)
        account = Account.objects.filter(
            id=account_id, school_id=school.id, is_active=True, account_type=Account.AccountType.BANK,
        ).first() if str(account_id or '').isdigit() else None
        if not account:
            return None, None, Response({'detail': 'Pick an active bank account of this school.'}, status=400)
        return school, account, None

    def _save(self, request, school, account, entry):
        from core.audit import log_admin_action
        from schools.models import School
        with transaction.atomic():
            school = School.objects.select_for_update().get(id=school.id)
            config = school.finance_config or {}
            codes = dict(config.get('voucher_qr') or {})
            old = codes.pop(str(account.id), None)
            if entry:
                codes[str(account.id)] = entry
            if old != entry:
                school.finance_config = {**config, 'voucher_qr': codes}
                school.save(update_fields=['finance_config', 'updated_at'])
                after = 'removed' if not entry else 'replaced' if old else 'added'
                log_admin_action(request, self.LOG_ACTION, school, school_id=school.id, metadata={
                    'changes': {f'QR code: {account.name} (#{account.id})': ['set' if old else None, after]}})
        return Response(self._payload(school))


def _seed_expense_categories(school_id):
    """Create default expense categories for a school if none exist."""
    for code, name in DEFAULT_EXPENSE_CATEGORIES:
        ExpenseCategory.objects.get_or_create(
            school_id=school_id, name=name, defaults={'code': code},
        )


def _seed_income_categories(school_id):
    """Create default income categories for a school if none exist."""
    for code, name in DEFAULT_INCOME_CATEGORIES:
        IncomeCategory.objects.get_or_create(
            school_id=school_id, name=name, defaults={'code': code},
        )


class ExpenseCategoryViewSet(ListETagMixin, ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for school expense categories. Auto-seeds defaults on first access."""
    required_module = 'finance'
    queryset = ExpenseCategory.objects.all()
    serializer_class = ExpenseCategorySerializer
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def get_queryset(self):
        qs = super().get_queryset()
        if _is_data_restricted_user(self.request):
            qs = qs.filter(is_sensitive=False)
        return qs

    def list(self, request, *args, **kwargs):
        school_id = _resolve_school_id(request)
        if school_id and not ExpenseCategory.objects.filter(school_id=school_id).exists():
            _seed_expense_categories(school_id)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if serializer.validated_data.get('is_sensitive'):
            user_role = get_effective_role(self.request)
            if user_role not in ADMIN_ROLES:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("Only administrators can mark categories as sensitive.")
        serializer.save(school_id=school_id)

    def perform_update(self, serializer):
        if 'is_sensitive' in serializer.validated_data:
            user_role = get_effective_role(self.request)
            if user_role not in ADMIN_ROLES:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("Only administrators can change sensitive flag.")
        serializer.save()


class IncomeCategoryViewSet(ListETagMixin, ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for school income categories. Auto-seeds defaults on first access."""
    required_module = 'finance'
    queryset = IncomeCategory.objects.all()
    serializer_class = IncomeCategorySerializer
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def list(self, request, *args, **kwargs):
        school_id = _resolve_school_id(request)
        if school_id and not IncomeCategory.objects.filter(school_id=school_id).exists():
            _seed_income_categories(school_id)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        serializer.save(school_id=school_id)


def _seed_annual_categories(school_id):
    """Create suggested annual fee categories for a school if none exist."""
    for suggestion in SUGGESTED_ANNUAL_CATEGORIES:
        AnnualFeeCategory.objects.get_or_create(
            school_id=school_id,
            name=suggestion['name'],
            defaults={'description': suggestion.get('description', '')},
        )


def _seed_monthly_categories(school_id):
    """Create a default monthly fee category for a school if none exist."""
    MonthlyFeeCategory.objects.get_or_create(
        school_id=school_id,
        name='Tuition Fee',
        defaults={'description': 'Default monthly tuition charge'},
    )


class AnnualFeeCategoryViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for school annual fee categories with suggested defaults."""
    restricted_delete_hint = 'Mark it inactive instead.'
    required_module = 'finance'
    queryset = AnnualFeeCategory.objects.all()
    serializer_class = AnnualFeeCategorySerializer
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        # Attach suggestions to the response so the frontend can offer them
        data = response.data
        if isinstance(data, dict):
            items = data.get('results', [])
        elif isinstance(data, list):
            items = data
        else:
            items = []
        existing_names = {item['name'] for item in items if isinstance(item, dict) and 'name' in item}
        suggestions = [
            s for s in SUGGESTED_ANNUAL_CATEGORIES
            if s['name'] not in existing_names
        ]
        if isinstance(response.data, dict):
            response.data['suggestions'] = suggestions
        return response

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        serializer.save(school_id=school_id)

    @action(detail=False, methods=['get'], url_path='suggestions')
    def suggestions(self, request):
        """Return suggested annual charge category names not yet created for this school."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'suggestions': SUGGESTED_ANNUAL_CATEGORIES})
        existing_names = set(
            AnnualFeeCategory.objects.filter(school_id=school_id).values_list('name', flat=True)
        )
        available = [s for s in SUGGESTED_ANNUAL_CATEGORIES if s['name'] not in existing_names]
        return Response({'suggestions': available})


class MonthlyFeeCategoryViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for school monthly fee categories with suggested defaults."""
    restricted_delete_hint = 'Mark it inactive instead.'
    required_module = 'finance'
    queryset = MonthlyFeeCategory.objects.all()
    serializer_class = MonthlyFeeCategorySerializer
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def list(self, request, *args, **kwargs):
        school_id = _resolve_school_id(request)
        # Auto-seed a default category if the school has none yet
        if school_id and not MonthlyFeeCategory.objects.filter(school_id=school_id).exists():
            _seed_monthly_categories(school_id)
        response = super().list(request, *args, **kwargs)
        # Attach suggestions to the response so the frontend can offer them
        data = response.data
        if isinstance(data, dict):
            items = data.get('results', [])
        elif isinstance(data, list):
            items = data
        else:
            items = []
        existing_names = {item['name'] for item in items if isinstance(item, dict) and 'name' in item}
        suggestions = [
            s for s in SUGGESTED_MONTHLY_CATEGORIES
            if s['name'] not in existing_names
        ]
        if isinstance(response.data, dict):
            response.data['suggestions'] = suggestions
        return response

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        serializer.save(school_id=school_id)

    @action(detail=False, methods=['get'], url_path='suggestions')
    def suggestions(self, request):
        """Return suggested monthly charge category names not yet created for this school."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'suggestions': SUGGESTED_MONTHLY_CATEGORIES})
        existing_names = set(
            MonthlyFeeCategory.objects.filter(school_id=school_id).values_list('name', flat=True)
        )
        available = [s for s in SUGGESTED_MONTHLY_CATEGORIES if s['name'] not in existing_names]
        return Response({'suggestions': available})


class StudentFeeEnrollmentViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """Who takes an optional (enrolled-only) fee such as Robotics or Karate, and from when.

    Filters: ?monthly_category / ?annual_category / ?student, ?status=active (default) | ended | all.
    Admins write; a finance manager reads (FinanceRoleAccessPermission). Ending or deleting an
    enrollment never changes bills already generated.
    """
    required_module = 'finance'
    serializer_class = StudentFeeEnrollmentSerializer
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]
    pagination_class = None

    def get_queryset(self):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            return StudentFeeEnrollment.objects.none()
        qs = StudentFeeEnrollment.objects.filter(school_id=school_id).select_related(
            'student', 'monthly_category', 'annual_category',
        )
        params = self.request.query_params
        for field in ('monthly_category', 'annual_category', 'student'):
            if params.get(field):
                qs = qs.filter(**{f'{field}_id': params[field]})
        if self.action == 'list':
            status_filter = params.get('status', 'active')
            today = timezone.localdate()
            current = Q(end_date__isnull=True) | Q(end_date__gte=today)
            if status_filter == 'active':
                qs = qs.filter(current)
            elif status_filter == 'ended':
                qs = qs.exclude(current)
        return qs.order_by('student__name', '-start_date')

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action == 'list':
            from academic_sessions.roster import current_placements_for
            school_id = _resolve_school_id(self.request)
            ids = list(self.get_queryset().values_list('student_id', flat=True))
            context['placements'] = current_placements_for(school_id, ids) if school_id else {}
        return context

    def _category(self, school_id, monthly_id=None, annual_id=None):
        """The enrolled-only category named in a request, or raise ValidationError."""
        from rest_framework.exceptions import ValidationError
        if bool(monthly_id) == bool(annual_id):
            raise ValidationError({'detail': 'Pick exactly one fee category.'})
        model = MonthlyFeeCategory if monthly_id else AnnualFeeCategory
        category = model.objects.filter(id=monthly_id or annual_id, school_id=school_id).first()
        if not category:
            raise ValidationError({'detail': 'Fee category not found in this school.'})
        if category.billing_mode != 'ENROLLED':
            raise ValidationError({'detail': f'{category.name} bills every student. Switch it to "Enrolled students only" first.'})
        return category

    def perform_create(self, serializer):
        from rest_framework.exceptions import ValidationError
        from . import optional_fees
        school_id = _resolve_school_id(self.request)
        data = serializer.validated_data
        category = self._category(
            school_id,
            getattr(data.get('monthly_category'), 'id', None),
            getattr(data.get('annual_category'), 'id', None),
        )
        student = data['student']
        if student.school_id != school_id:
            raise ValidationError({'student': 'Student not found in this school.'})
        if optional_fees.overlapping_enrollment(school_id, student.id, category, data['start_date'], data.get('end_date')):
            raise ValidationError({'detail': f'{student.name} is already enrolled in {category.name} for these dates.'})
        serializer.save(school_id=school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        from rest_framework.exceptions import ValidationError
        from . import optional_fees
        instance = serializer.instance
        start = serializer.validated_data.get('start_date', instance.start_date)
        end = serializer.validated_data.get('end_date', instance.end_date)
        if optional_fees.overlapping_enrollment(
            instance.school_id, instance.student_id, instance.category, start, end, exclude_id=instance.id,
        ):
            raise ValidationError({'detail': 'These dates overlap another enrollment of this student in this fee.'})
        serializer.save()

    @action(detail=False, methods=['post'])
    def bulk_enroll(self, request):
        """Enroll many students at once: {monthly_category|annual_category, student_ids, start_date,
        amount?, academic_year?}. Students already enrolled for those dates are skipped."""
        from . import optional_fees
        school_id = _resolve_school_id(request)
        category = self._category(school_id, request.data.get('monthly_category'), request.data.get('annual_category'))
        start_date = parse_date(str(request.data.get('start_date') or ''))
        if not start_date:
            return Response({'detail': 'start_date (YYYY-MM-DD) is required.'}, status=400)
        amount = request.data.get('amount')
        if amount in ('', None):
            amount = None
        else:
            try:
                amount = Decimal(str(amount))
            except Exception:
                return Response({'detail': 'Price must be a number.'}, status=400)
            if amount < 0:
                return Response({'detail': 'Price cannot be negative.'}, status=400)
        try:
            wanted = {int(x) for x in request.data.get('student_ids') or []}
        except (TypeError, ValueError):
            return Response({'detail': 'student_ids must be a list of numbers.'}, status=400)
        if not wanted:
            return Response({'detail': 'Pick at least one student.'}, status=400)

        students = list(Student.objects.filter(school_id=school_id, id__in=wanted))
        is_monthly = isinstance(category, MonthlyFeeCategory)
        created, skipped = [], []
        with transaction.atomic():
            for student in students:
                if optional_fees.overlapping_enrollment(school_id, student.id, category, start_date, None):
                    skipped.append(student.name)
                    continue
                created.append(StudentFeeEnrollment(
                    school_id=school_id, student=student,
                    monthly_category=category if is_monthly else None,
                    annual_category=None if is_monthly else category,
                    academic_year_id=request.data.get('academic_year') or None,
                    start_date=start_date, amount=amount, created_by=request.user,
                ))
            StudentFeeEnrollment.objects.bulk_create(created)
        return Response({
            'created': len(created),
            'skipped': len(skipped),
            'skipped_names': skipped[:20],
            'not_found': len(wanted) - len(students),
        }, status=201 if created else 200)

    @action(detail=False, methods=['post'])
    def end(self, request):
        """End enrollments: {ids, end_date}. Months after end_date are no longer billed."""
        school_id = _resolve_school_id(request)
        end_date = parse_date(str(request.data.get('end_date') or ''))
        if not end_date:
            return Response({'detail': 'end_date (YYYY-MM-DD) is required.'}, status=400)
        ids = request.data.get('ids') or []
        rows = StudentFeeEnrollment.objects.filter(school_id=school_id, id__in=ids)
        too_early = rows.filter(start_date__gt=end_date).count()
        ended = rows.filter(start_date__lte=end_date).update(end_date=end_date, updated_at=timezone.now())
        return Response({'ended': ended, 'skipped_starts_after_end': too_early})


class ExpenseViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD + category summaries for school expenses."""
    required_module = 'finance'
    queryset = Expense.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return ExpenseCreateSerializer
        return ExpenseSerializer

    def get_queryset(self):
        queryset = Expense.objects.select_related('school', 'recorded_by', 'account', 'category')

        # Filter by active school (works for all users including super admin)
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Staff + PRINCIPAL: hide sensitive expenses and restrict to visible accounts
        if _is_data_restricted_user(self.request):
            queryset = queryset.filter(is_sensitive=False)
            if school_id:
                visible_accounts = _get_staff_visible_accounts(school_id)
                queryset = queryset.filter(
                    Q(account_id__in=visible_accounts) | Q(account__isnull=True)
                )

        # Filters
        category = self.request.query_params.get('category')
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if category:
            queryset = queryset.filter(category_id=category)
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        return queryset

    def perform_create(self, serializer):
        from rest_framework.exceptions import PermissionDenied
        
        school_id = self.request.data.get('school') or _resolve_school_id(self.request)
        
        # Plan 2: Only ADMIN_ROLES can mark expenses as sensitive
        if 'is_sensitive' in self.request.data and self.request.data.get('is_sensitive'):
            user_role = get_effective_role(self.request)
            if user_role not in ADMIN_ROLES:
                raise PermissionDenied(
                    "Only administrators can mark expenses as sensitive."
                )
        
        if school_id:
            serializer.save(school_id=school_id, recorded_by=self.request.user)
        else:
            serializer.save(recorded_by=self.request.user)

    def perform_update(self, serializer):
        from rest_framework.exceptions import PermissionDenied

        instance = serializer.instance
        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only edit expenses you recorded. Contact an admin to modify this entry.'
            )
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import PermissionDenied

        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only delete expenses you recorded. Contact an admin to remove this entry.'
            )
        instance.delete()

    @action(detail=False, methods=['get'])
    def category_summary(self, request):
        """Get expenses grouped by category for a date range."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')
        is_restricted = _is_data_restricted_user(request)

        queryset = Expense.objects.filter(school_id=school_id).select_related('category')

        # Staff + PRINCIPAL: hide sensitive expenses and restrict to visible accounts
        if is_restricted:
            queryset = queryset.filter(is_sensitive=False)
            visible_accounts = _get_staff_visible_accounts(school_id)
            queryset = queryset.filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )

        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        summary = queryset.values('category', 'category__name').annotate(
            total_amount=Sum('amount'),
            count=Count('id'),
        ).order_by('-total_amount')

        result = [
            {
                'category': item['category'],
                'category_display': item['category__name'] or 'Uncategorized',
                'total_amount': item['total_amount'],
                'count': item['count'],
            }
            for item in summary
        ]

        total = queryset.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        payload = {
            'categories': result,
            'total': total,
        }
        return Response(payload)


class OtherIncomeViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for non-student-linked income (book sales, donations, etc.)."""
    required_module = 'finance'
    queryset = OtherIncome.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return OtherIncomeCreateSerializer
        return OtherIncomeSerializer

    def get_queryset(self):
        queryset = OtherIncome.objects.select_related('school', 'recorded_by', 'account', 'category')

        # Filter by active school (works for all users including super admin)
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Staff + PRINCIPAL: hide sensitive income and restrict to visible accounts
        if _is_data_restricted_user(self.request):
            queryset = queryset.filter(is_sensitive=False)
            if school_id:
                visible_accounts = _get_staff_visible_accounts(school_id)
                queryset = queryset.filter(
                    Q(account_id__in=visible_accounts) | Q(account__isnull=True)
                )

        category = self.request.query_params.get('category')
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if category:
            queryset = queryset.filter(category=category.upper())
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        return queryset

    def perform_create(self, serializer):
        from rest_framework.exceptions import PermissionDenied
        
        school_id = _resolve_school_id(self.request)
        
        # Plan 2: Only ADMIN_ROLES can mark income as sensitive
        if 'is_sensitive' in self.request.data and self.request.data.get('is_sensitive'):
            user_role = get_effective_role(self.request)
            if user_role not in ADMIN_ROLES:
                raise PermissionDenied(
                    "Only administrators can mark income as sensitive."
                )
        
        serializer.save(school_id=school_id, recorded_by=self.request.user)

    def perform_update(self, serializer):
        from rest_framework.exceptions import PermissionDenied

        instance = serializer.instance
        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only edit income entries you recorded. Contact an admin to modify this entry.'
            )
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import PermissionDenied

        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only delete income entries you recorded. Contact an admin to remove this entry.'
            )
        instance.delete()


def _person_name(user):
    # Full name when the account has one, else the username: many staff accounts have no first or
    # last name, and get_full_name() alone made those entries look unrecorded.
    if not user:
        return None
    return user.get_full_name() or user.username

class AccountViewSet(ListETagMixin, ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for accounts + balance computation."""
    required_module = 'finance'
    restricted_delete_hint = 'Mark it inactive instead.'
    queryset = Account.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def perform_destroy(self, instance):
        # Payments, expenses and income only lose their account (SET_NULL), which silently breaks the
        # balances; transfers are held by a RESTRICT link instead.
        from core.views import DeleteBlocked, blocked_message, counted

        found = [counted(n, one, many) for n, one, many in [
            (instance.fee_payments.count(), 'fee payment', 'fee payments'),
            (instance.expenses.count(), 'expense', 'expenses'),
            (instance.other_incomes.count(), 'income entry', 'income entries'),
        ] if n]
        if found:
            raise DeleteBlocked(blocked_message(instance.name, found, self.restricted_delete_hint))
        instance.delete()

    def get_serializer_class(self):
        if self.action == 'create':
            return AccountCreateSerializer
        return AccountSerializer

    def get_queryset(self):
        user = self.request.user
        # PRINCIPAL is branch-scoped: never sees org-level shared accounts,
        # matching the exclusion balances() already applies (see _resolve_school_id
        # callers below) — kept in sync here so list/CRUD/ledger/exports agree.
        role = get_effective_role(self.request)
        is_principal = role == 'PRINCIPAL'

        # Allow admin to fetch inactive accounts via ?include_inactive=true (for gateway config)
        include_inactive = self.request.query_params.get('include_inactive', 'false').lower() == 'true'
        queryset = Account.objects.all() if include_inactive else Account.objects.filter(is_active=True)

        # Filter by active school + org-level shared accounts
        school_id = _resolve_school_id(self.request)
        if school_id:
            from schools.models import School
            try:
                org_id = School.objects.values_list('organization_id', flat=True).get(id=school_id)
            except School.DoesNotExist:
                org_id = None
            q = Q(school_id=school_id)
            if org_id and not is_principal:
                q |= Q(school__isnull=True, organization_id=org_id)
            queryset = queryset.filter(q)
        elif not user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                org_id = user.organization_id
                q = Q(school_id__in=tenant_schools)
                if org_id and not is_principal:
                    q |= Q(school__isnull=True, organization_id=org_id)
                queryset = queryset.filter(q)
            else:
                return queryset.none()

        # Plan 2: Non-admin users see only accounts they own or marked as staff_visible
        if role not in ADMIN_ROLES:
            queryset = queryset.filter(
                Q(staff_visible=True) | Q(account_owner=user)
            )

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)

    def perform_update(self, serializer):
        """Bank details are printed on fee vouchers, so a change to them is logged (numbers masked)."""
        from core.audit import log_admin_action

        def shown(field, value):
            return f'...{value[-4:]}' if value and field in ('account_number', 'iban') else value

        before = {f: getattr(serializer.instance, f) for f in Account.BANK_DETAIL_FIELDS}
        with transaction.atomic():
            account = serializer.save()
            changes = {
                f: [shown(f, old), shown(f, getattr(account, f))]
                for f, old in before.items() if old != getattr(account, f)
            }
            if changes:
                log_admin_action(self.request, 'account_bank_details_update', account, metadata={'changes': changes})

    @staticmethod
    def _parse_iso_date(value, field_name):
        if not value:
            return None, None
        try:
            return date.fromisoformat(str(value)), None
        except ValueError:
            return None, f'{field_name} must be YYYY-MM-DD.'

    @staticmethod
    def _find_prior_snapshot(account_id, school_id, before_year, before_month):
        """Find the latest AccountSnapshot whose closing month is strictly
        before the given (year, month). Returns snapshot or None."""
        q = (
            Q(closing__year__lt=before_year) |
            Q(closing__year=before_year, closing__month__lt=before_month)
        )
        return (
            AccountSnapshot.objects
            .filter(q, account_id=account_id, closing__school_id=school_id)
            .select_related('closing')
            .order_by('-closing__year', '-closing__month')
            .first()
        )

    @staticmethod
    def _compute_account_balance(account, scope_ids, date_from=None, date_to=None,
                                  is_staff=False, snapshot_school_id=None):
        """Compute balance for a single account across given school IDs.

        If snapshot_school_id is provided, attempts to use a prior monthly
        snapshot as the BBF starting point to avoid scanning all historical
        transactions. Falls back to account.opening_balance if no snapshot.
        """
        base_bbf = account.opening_balance
        txn_start = None  # None = sum from beginning of time

        # --- Snapshot lookup ---
        if snapshot_school_id:
            if date_from:
                dt = date_from if isinstance(date_from, date) else date.fromisoformat(str(date_from))
                snap_year, snap_month = dt.year, dt.month
            elif date_to:
                # For as-of queries (date_to only), anchor snapshot selection to date_to.
                dt = date_to if isinstance(date_to, date) else date.fromisoformat(str(date_to))
                snap_year, snap_month = dt.year, dt.month
            else:
                snap_year, snap_month = 9999, 12

            snapshot = AccountViewSet._find_prior_snapshot(
                account.id, snapshot_school_id, snap_year, snap_month
            )
            if snapshot:
                base_bbf = snapshot.closing_balance
                last_day = calendar.monthrange(snapshot.closing.year, snapshot.closing.month)[1]
                snapshot_end = date(snapshot.closing.year, snapshot.closing.month, last_day)
                txn_start = snapshot_end + timedelta(days=1)

        # --- Build base querysets ---
        fee_qs = FeePayment.objects.filter(school_id__in=scope_ids, account=account)
        income_qs = OtherIncome.objects.filter(school_id__in=scope_ids, account=account)
        expense_qs = Expense.objects.filter(school_id__in=scope_ids, account=account)
        tfr_in_qs = Transfer.objects.filter(school_id__in=scope_ids, to_account=account)
        tfr_out_qs = Transfer.objects.filter(school_id__in=scope_ids, from_account=account)

        if is_staff:
            income_qs = income_qs.filter(is_sensitive=False)
            expense_qs = expense_qs.filter(is_sensitive=False)
            tfr_in_qs = tfr_in_qs.filter(is_sensitive=False)
            tfr_out_qs = tfr_out_qs.filter(is_sensitive=False)

        # Apply date floor: txn_start (from snapshot) or date_from (user filter)
        # When snapshot exists, txn_start is the floor — NULLs are EXCLUDED (already in snapshot).
        # When no snapshot, date_from is the floor — NULLs are INCLUDED (real payments without date).
        effective_floor = txn_start or (date_from if date_from else None)
        if effective_floor:
            if txn_start:
                fee_qs = fee_qs.filter(payment_date__gte=effective_floor)
            else:
                fee_qs = fee_qs.filter(Q(payment_date__gte=effective_floor) | Q(payment_date__isnull=True))
            income_qs = income_qs.filter(date__gte=effective_floor)
            expense_qs = expense_qs.filter(date__gte=effective_floor)
            tfr_in_qs = tfr_in_qs.filter(date__gte=effective_floor)
            tfr_out_qs = tfr_out_qs.filter(date__gte=effective_floor)

        # Apply date_to ceiling
        # Include NULL payment_dates for FeePayment (they have no date but are real payments)
        if date_to:
            fee_qs = fee_qs.filter(Q(payment_date__lte=date_to) | Q(payment_date__isnull=True))
            income_qs = income_qs.filter(date__lte=date_to)
            expense_qs = expense_qs.filter(date__lte=date_to)
            tfr_in_qs = tfr_in_qs.filter(date__lte=date_to)
            tfr_out_qs = tfr_out_qs.filter(date__lte=date_to)

        # Compute totals for full range (txn_start..date_to)
        all_receipts = (
            (fee_qs.aggregate(t=Sum('amount_paid'))['t'] or Decimal('0')) +
            (income_qs.aggregate(t=Sum('amount'))['t'] or Decimal('0'))
        )
        all_payments = expense_qs.aggregate(t=Sum('amount'))['t'] or Decimal('0')
        all_tfr_in = tfr_in_qs.aggregate(t=Sum('amount'))['t'] or Decimal('0')
        all_tfr_out = tfr_out_qs.aggregate(t=Sum('amount'))['t'] or Decimal('0')

        # If date_from is set and there's a gap between txn_start and date_from,
        # fold gap transactions into effective BBF so displayed columns only
        # show the user's requested period.
        if date_from and txn_start and str(txn_start) < str(date_from):
            pre_end = (date.fromisoformat(str(date_from)) - timedelta(days=1)).isoformat()
            pre_filters = {'date__gte': txn_start, 'date__lte': pre_end}

            pre_fee = FeePayment.objects.filter(
                school_id__in=scope_ids, account=account,
                payment_date__gte=txn_start, payment_date__lte=pre_end,
            )
            pre_income = OtherIncome.objects.filter(school_id__in=scope_ids, account=account, **pre_filters)
            pre_expense = Expense.objects.filter(school_id__in=scope_ids, account=account, **pre_filters)
            pre_tfr_in = Transfer.objects.filter(school_id__in=scope_ids, to_account=account, **pre_filters)
            pre_tfr_out = Transfer.objects.filter(school_id__in=scope_ids, from_account=account, **pre_filters)

            if is_staff:
                pre_income = pre_income.filter(is_sensitive=False)
                pre_expense = pre_expense.filter(is_sensitive=False)
                pre_tfr_in = pre_tfr_in.filter(is_sensitive=False)
                pre_tfr_out = pre_tfr_out.filter(is_sensitive=False)

            pre_receipts = (
                (pre_fee.aggregate(t=Sum('amount_paid'))['t'] or Decimal('0')) +
                (pre_income.aggregate(t=Sum('amount'))['t'] or Decimal('0'))
            )
            pre_payments = pre_expense.aggregate(t=Sum('amount'))['t'] or Decimal('0')
            pre_tfr_in_amt = pre_tfr_in.aggregate(t=Sum('amount'))['t'] or Decimal('0')
            pre_tfr_out_amt = pre_tfr_out.aggregate(t=Sum('amount'))['t'] or Decimal('0')

            effective_bbf = base_bbf + pre_receipts - pre_payments + pre_tfr_in_amt - pre_tfr_out_amt
            receipts = all_receipts - pre_receipts
            payments = all_payments - pre_payments
            transfers_in = all_tfr_in - pre_tfr_in_amt
            transfers_out = all_tfr_out - pre_tfr_out_amt
        else:
            effective_bbf = base_bbf
            receipts = all_receipts
            payments = all_payments
            transfers_in = all_tfr_in
            transfers_out = all_tfr_out

        return {
            'id': account.id,
            'name': account.name,
            'account_type': account.account_type,
            'opening_balance': effective_bbf,
            'receipts': receipts,
            'payments': payments,
            'transfers_in': transfers_in,
            'transfers_out': transfers_out,
            'net_balance': effective_bbf + receipts - payments + transfers_in - transfers_out,
            'is_shared': account.school_id is None,
        }

    @staticmethod
    def _compute_balances_batch(accounts, scope_ids, date_from=None, date_to=None,
                                snapshot_school_id=None):
        """Same figures as _compute_account_balance (non-staff), for many accounts at once.

        That function costs ~7 queries per account (a snapshot lookup plus five
        aggregates), so the all-schools balances page ran 51 queries for 7 accounts.
        Here the snapshots come in one query and the five aggregates are grouped by
        account, once per distinct snapshot floor (usually one). An account whose
        snapshot sits before date_from needs the gap folded into its opening balance;
        that rare case still goes through the single-account function.
        """
        accounts = list(accounts)
        if not accounts:
            return []
        ids = [a.id for a in accounts]
        zero = Decimal('0')

        latest = {}
        if snapshot_school_id:
            anchor = date_from or date_to
            if anchor:
                dt = anchor if isinstance(anchor, date) else date.fromisoformat(str(anchor))
                snap_year, snap_month = dt.year, dt.month
            else:
                snap_year, snap_month = 9999, 12
            prior = (
                Q(closing__year__lt=snap_year) |
                Q(closing__year=snap_year, closing__month__lt=snap_month)
            )
            snapshots = (
                AccountSnapshot.objects
                .filter(prior, account_id__in=ids, closing__school_id=snapshot_school_id)
                .select_related('closing')
                .order_by('-closing__year', '-closing__month')
            )
            for snapshot in snapshots:
                latest.setdefault(snapshot.account_id, snapshot)

        results = {}
        by_floor = {}  # txn_start -> accounts sharing that snapshot floor
        base_bbf = {}
        for account in accounts:
            snapshot = latest.get(account.id)
            txn_start = None
            base_bbf[account.id] = account.opening_balance
            if snapshot:
                base_bbf[account.id] = snapshot.closing_balance
                last_day = calendar.monthrange(snapshot.closing.year, snapshot.closing.month)[1]
                txn_start = date(snapshot.closing.year, snapshot.closing.month, last_day) + timedelta(days=1)
            if date_from and txn_start and str(txn_start) < str(date_from):
                results[account.id] = AccountViewSet._compute_account_balance(
                    account, scope_ids, date_from, date_to, snapshot_school_id=snapshot_school_id,
                )
                continue
            by_floor.setdefault(txn_start, []).append(account)

        def totals(qs, account_field, amount_field):
            return dict(
                qs.order_by().values(account_field).annotate(t=Sum(amount_field)).values_list(account_field, 't')
            )

        for txn_start, group in by_floor.items():
            group_ids = [a.id for a in group]
            floor = txn_start or (date_from if date_from else None)

            fee_qs = FeePayment.objects.filter(school_id__in=scope_ids, account_id__in=group_ids)
            income_qs = OtherIncome.objects.filter(school_id__in=scope_ids, account_id__in=group_ids)
            expense_qs = Expense.objects.filter(school_id__in=scope_ids, account_id__in=group_ids)
            tfr_in_qs = Transfer.objects.filter(school_id__in=scope_ids, to_account_id__in=group_ids)
            tfr_out_qs = Transfer.objects.filter(school_id__in=scope_ids, from_account_id__in=group_ids)

            # Same floor rules as the single-account path: after a snapshot, undated
            # payments are already in it; with a plain date_from they still count.
            if floor:
                if txn_start:
                    fee_qs = fee_qs.filter(payment_date__gte=floor)
                else:
                    fee_qs = fee_qs.filter(Q(payment_date__gte=floor) | Q(payment_date__isnull=True))
                income_qs = income_qs.filter(date__gte=floor)
                expense_qs = expense_qs.filter(date__gte=floor)
                tfr_in_qs = tfr_in_qs.filter(date__gte=floor)
                tfr_out_qs = tfr_out_qs.filter(date__gte=floor)
            if date_to:
                fee_qs = fee_qs.filter(Q(payment_date__lte=date_to) | Q(payment_date__isnull=True))
                income_qs = income_qs.filter(date__lte=date_to)
                expense_qs = expense_qs.filter(date__lte=date_to)
                tfr_in_qs = tfr_in_qs.filter(date__lte=date_to)
                tfr_out_qs = tfr_out_qs.filter(date__lte=date_to)

            fees = totals(fee_qs, 'account_id', 'amount_paid')
            incomes = totals(income_qs, 'account_id', 'amount')
            expenses = totals(expense_qs, 'account_id', 'amount')
            tfr_in = totals(tfr_in_qs, 'to_account_id', 'amount')
            tfr_out = totals(tfr_out_qs, 'from_account_id', 'amount')

            for account in group:
                receipts = (fees.get(account.id) or zero) + (incomes.get(account.id) or zero)
                payments = expenses.get(account.id) or zero
                transfers_in = tfr_in.get(account.id) or zero
                transfers_out = tfr_out.get(account.id) or zero
                opening = base_bbf[account.id]
                results[account.id] = {
                    'id': account.id,
                    'name': account.name,
                    'account_type': account.account_type,
                    'opening_balance': opening,
                    'receipts': receipts,
                    'payments': payments,
                    'transfers_in': transfers_in,
                    'transfers_out': transfers_out,
                    'net_balance': opening + receipts - payments + transfers_in - transfers_out,
                    'is_shared': account.school_id is None,
                }
        return [results[a.id] for a in accounts]

    @action(detail=False, methods=['get'])
    def balances(self, request):
        """Get all accounts with computed balances for the active school.

        School-specific accounts: transactions filtered to that school only.
        Org-level shared accounts (school=NULL): transactions across ALL schools in the org.
        """
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')

        effective_role = get_effective_role(request)
        is_staff = _is_staff_user(request)

        from schools.models import School
        try:
            school_obj = School.objects.select_related('organization').get(id=school_id)
            org_id = school_obj.organization_id
        except School.DoesNotExist:
            org_id = None

        # PRINCIPAL sees only their school's accounts (no shared/org-level)
        # SCHOOL_ADMIN and SUPER_ADMIN see all (school + shared)
        is_principal = effective_role == 'PRINCIPAL'

        q = Q(school_id=school_id, is_active=True)
        if org_id and not is_principal:
            q |= Q(school__isnull=True, organization_id=org_id, is_active=True)
        accounts = Account.objects.filter(q)

        if is_staff:
            accounts = accounts.filter(staff_visible=True)

        if org_id:
            org_school_ids = list(School.objects.filter(organization_id=org_id).values_list('id', flat=True))
        else:
            org_school_ids = [school_id]

        results = []
        for account in accounts:
            scope_ids = org_school_ids if account.school_id is None else [account.school_id]
            results.append(self._compute_account_balance(
                account, scope_ids, date_from, date_to, is_staff,
                snapshot_school_id=school_id,
            ))

        grand_total = sum(r['net_balance'] for r in results)

        payload = {
            'accounts': results,
            'grand_total': grand_total,
            'date_from': date_from,
            'date_to': date_to,
        }
        return Response(payload)

    @action(detail=False, methods=['get'], url_path='ledger')
    def ledger(self, request):
        """Detailed running ledger for a single account with optional date range."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        account_id = request.query_params.get('account_id')
        if not account_id:
            return Response({'detail': 'account_id is required.'}, status=400)

        try:
            account_id = int(account_id)
        except (TypeError, ValueError):
            return Response({'detail': 'account_id must be an integer.'}, status=400)

        account = self.get_queryset().filter(id=account_id).first()
        if not account:
            return Response({'detail': 'Account not found or not accessible.'}, status=404)

        date_from_raw = request.query_params.get('date_from')
        date_to_raw = request.query_params.get('date_to')

        date_from, err = self._parse_iso_date(date_from_raw, 'date_from')
        if err:
            return Response({'detail': err}, status=400)

        date_to, err = self._parse_iso_date(date_to_raw, 'date_to')
        if err:
            return Response({'detail': err}, status=400)

        if date_from and date_to and date_from > date_to:
            return Response({'detail': 'date_from cannot be after date_to.'}, status=400)

        ordering = request.query_params.get('ordering', 'asc').lower()
        if ordering not in ('asc', 'desc'):
            ordering = 'asc'

        limit_raw = request.query_params.get('limit')
        limit = None
        if limit_raw:
            try:
                limit = int(limit_raw)
                if limit < 1:
                    limit = None
            except (TypeError, ValueError):
                pass

        from schools.models import School
        if account.school_id is None and account.organization_id:
            scope_ids = list(
                School.objects.filter(organization_id=account.organization_id, is_active=True)
                .values_list('id', flat=True)
            )
            if not scope_ids:
                scope_ids = [school_id]
        else:
            scope_ids = [account.school_id]

        is_staff = _is_staff_user(request)

        opening_balance = account.opening_balance or Decimal('0')
        if date_from:
            prev_day = date_from - timedelta(days=1)
            prev_balance = self._compute_account_balance(
                account,
                scope_ids,
                date_from=None,
                date_to=prev_day,
                is_staff=is_staff,
                snapshot_school_id=school_id,
            )
            opening_balance = prev_balance['net_balance']

        fee_qs = FeePayment.objects.filter(school_id__in=scope_ids, account=account, amount_paid__gt=0).select_related('student', 'school')
        income_qs = OtherIncome.objects.filter(school_id__in=scope_ids, account=account).select_related('school', 'category')
        expense_qs = Expense.objects.filter(school_id__in=scope_ids, account=account).select_related('school', 'category')
        tfr_in_qs = Transfer.objects.filter(school_id__in=scope_ids, to_account=account).select_related('school', 'from_account')
        tfr_out_qs = Transfer.objects.filter(school_id__in=scope_ids, from_account=account).select_related('school', 'to_account')

        if is_staff:
            income_qs = income_qs.filter(is_sensitive=False)
            expense_qs = expense_qs.filter(is_sensitive=False)
            tfr_in_qs = tfr_in_qs.filter(is_sensitive=False)
            tfr_out_qs = tfr_out_qs.filter(is_sensitive=False)

        if date_from:
            fee_qs = fee_qs.filter(Q(payment_date__gte=date_from) | Q(payment_date__isnull=True))
            income_qs = income_qs.filter(date__gte=date_from)
            expense_qs = expense_qs.filter(date__gte=date_from)
            tfr_in_qs = tfr_in_qs.filter(date__gte=date_from)
            tfr_out_qs = tfr_out_qs.filter(date__gte=date_from)

        if date_to:
            fee_qs = fee_qs.filter(Q(payment_date__lte=date_to) | Q(payment_date__isnull=True))
            income_qs = income_qs.filter(date__lte=date_to)
            expense_qs = expense_qs.filter(date__lte=date_to)
            tfr_in_qs = tfr_in_qs.filter(date__lte=date_to)
            tfr_out_qs = tfr_out_qs.filter(date__lte=date_to)

        entries = []

        for fp in fee_qs.order_by('payment_date', 'updated_at', 'id'):
            fee_type_display = fp.get_fee_type_display()
            if fp.fee_type == 'MONTHLY':
                month_label = fee_type_display
                if fp.month and fp.year:
                    try:
                        month_label = date(int(fp.year), int(fp.month), 1).strftime('%B %Y')
                    except (TypeError, ValueError):
                        month_label = fee_type_display
                detail_label = month_label
            elif fp.fee_type == 'ANNUAL':
                detail_label = fp.annual_category.name if fp.annual_category else 'Uncategorized'
            else:
                detail_label = fp.fee_type
            entries.append({
                'id': fp.id,
                'type': 'fee_payment',
                'date': fp.payment_date,
                'timestamp': fp.updated_at,
                'school_id': fp.school_id,
                'school_name': fp.school.name if fp.school else None,
                'description': f"{fp.student.name if fp.student else 'Unknown'} ({fee_type_display} - {detail_label})",
                'reference': fp.receipt_number,
                'credit': fp.amount_paid,
                'debit': Decimal('0'),
                'amount_delta': fp.amount_paid,
            })

        for oi in income_qs.order_by('date', 'created_at', 'id'):
            entries.append({
                'id': oi.id,
                'type': 'other_income',
                'date': oi.date,
                'timestamp': oi.created_at,
                'school_id': oi.school_id,
                'school_name': oi.school.name if oi.school else None,
                'description': f"{oi.category.name if oi.category else 'Other Income'}{(' — ' + oi.description) if oi.description else ''}",
                'reference': None,
                'credit': oi.amount,
                'debit': Decimal('0'),
                'amount_delta': oi.amount,
            })

        for exp in expense_qs.order_by('date', 'created_at', 'id'):
            entries.append({
                'id': exp.id,
                'type': 'expense',
                'date': exp.date,
                'timestamp': exp.created_at,
                'school_id': exp.school_id,
                'school_name': exp.school.name if exp.school else None,
                'description': f"{exp.category.name if exp.category else 'Expense'}{(' — ' + exp.description) if exp.description else ''}",
                'reference': None,
                'credit': Decimal('0'),
                'debit': exp.amount,
                'amount_delta': -exp.amount,
            })

        for tfr in tfr_in_qs.order_by('date', 'created_at', 'id'):
            entries.append({
                'id': tfr.id,
                'type': 'transfer_in',
                'date': tfr.date,
                'timestamp': tfr.created_at,
                'school_id': tfr.school_id,
                'school_name': tfr.school.name if tfr.school else None,
                'description': f"Transfer from {tfr.from_account.name if tfr.from_account else 'Unknown'}{(' — ' + tfr.description) if tfr.description else ''}",
                'reference': None,
                'credit': tfr.amount,
                'debit': Decimal('0'),
                'amount_delta': tfr.amount,
            })

        for tfr in tfr_out_qs.order_by('date', 'created_at', 'id'):
            entries.append({
                'id': tfr.id,
                'type': 'transfer_out',
                'date': tfr.date,
                'timestamp': tfr.created_at,
                'school_id': tfr.school_id,
                'school_name': tfr.school.name if tfr.school else None,
                'description': f"Transfer to {tfr.to_account.name if tfr.to_account else 'Unknown'}{(' — ' + tfr.description) if tfr.description else ''}",
                'reference': None,
                'credit': Decimal('0'),
                'debit': tfr.amount,
                'amount_delta': -tfr.amount,
            })

        entries.sort(key=lambda item: (
            item['date'] or date.min,
            item['timestamp'] or timezone.now(),
            item['type'],
            item['id'],
        ))

        running = opening_balance
        total_credits = Decimal('0')
        total_debits = Decimal('0')

        for item in entries:
            total_credits += item['credit']
            total_debits += item['debit']
            running += item['amount_delta']
            item['running_balance'] = running

        if ordering == 'desc':
            entries.reverse()

        if limit:
            entries = entries[:limit]

        return Response({
            'account': {
                'id': account.id,
                'name': account.name,
                'account_type': account.account_type,
                'is_shared': account.school_id is None,
            },
            'scope_school_ids': scope_ids,
            'date_from': date_from,
            'date_to': date_to,
            'opening_balance': opening_balance,
            'total_credits': total_credits,
            'total_debits': total_debits,
            'closing_balance': running,
            'entries': entries,
        })

    @action(detail=False, methods=['get'], url_path='export-ledger')
    def export_ledger(self, request):
        """Export account ledger as Excel file."""
        try:
            account_id = request.query_params.get('account_id')
            if not account_id:
                return Response({'error': 'account_id is required'}, status=status.HTTP_400_BAD_REQUEST)

            account = Account.objects.get(id=account_id)

            # Get data from ledger endpoint (this enforces tenant/role access —
            # bail out before touching `account` any further if it's inaccessible).
            ledger_response = self.ledger(request)
            if getattr(ledger_response, 'status_code', status.HTTP_200_OK) >= 400:
                return ledger_response
            ledger_data = ledger_response.data

            # Create workbook
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = 'Ledger'

            # Define styles
            header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
            header_font = Font(bold=True, color='FFFFFF')
            summary_fill = PatternFill(start_color='D9E1F2', end_color='D9E1F2', fill_type='solid')
            summary_font = Font(bold=True)
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            center_align = Alignment(horizontal='center', vertical='center')
            right_align = Alignment(horizontal='right', vertical='center')

            # Title
            ws.merge_cells('A1:H1')
            title_cell = ws['A1']
            title_cell.value = f"Account Ledger - {account.name}"
            title_cell.font = Font(bold=True, size=14)
            title_cell.alignment = center_align

            # Summary section
            row = 3
            ws[f'A{row}'].value = 'Opening Balance:'
            ws[f'B{row}'].value = float(ledger_data['opening_balance'])
            ws[f'B{row}'].number_format = '0.00'

            row += 1
            ws[f'A{row}'].value = 'Total Credits:'
            ws[f'B{row}'].value = float(ledger_data['total_credits'])
            ws[f'B{row}'].number_format = '0.00'

            row += 1
            ws[f'A{row}'].value = 'Total Debits:'
            ws[f'B{row}'].value = float(ledger_data['total_debits'])
            ws[f'B{row}'].number_format = '0.00'

            row += 1
            ws[f'A{row}'].value = 'Closing Balance:'
            ws[f'B{row}'].value = float(ledger_data['closing_balance'])
            ws[f'B{row}'].number_format = '0.00'
            for cell in [ws[f'A{row}'], ws[f'B{row}']]:
                cell.fill = summary_fill
                cell.font = summary_font
                cell.border = border

            # Headers for transactions
            row = 7
            headers = ['Date', 'Type', 'Description', 'School', 'Reference', 'Credit', 'Debit', 'Running Balance']
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=row, column=col)
                cell.value = header
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
                cell.border = border

            # Data rows
            row = 8
            for entry in ledger_data['entries']:
                ws.cell(row=row, column=1).value = entry['date']
                ws.cell(row=row, column=2).value = entry['type']
                ws.cell(row=row, column=3).value = entry['description']
                ws.cell(row=row, column=4).value = entry['school_name']
                ws.cell(row=row, column=5).value = entry['reference']
                ws.cell(row=row, column=6).value = float(entry['credit'])
                ws.cell(row=row, column=7).value = float(entry['debit'])
                ws.cell(row=row, column=8).value = float(entry['running_balance'])

                for col in range(1, 9):
                    cell = ws.cell(row=row, column=col)
                    cell.border = border
                    if col in [6, 7, 8]:  # Credit, Debit, Running Balance columns
                        cell.number_format = '0.00'
                        cell.alignment = right_align
                    elif col == 4:  # School — wrap so full name is visible
                        cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)
                    else:
                        cell.alignment = Alignment(horizontal='left', vertical='center')

                row += 1

            # Column widths — School column (D) widened to accommodate full names
            ws.column_dimensions['A'].width = 12
            ws.column_dimensions['B'].width = 15
            ws.column_dimensions['C'].width = 35
            ws.column_dimensions['D'].width = 32
            ws.column_dimensions['E'].width = 18
            ws.column_dimensions['F'].width = 14
            ws.column_dimensions['G'].width = 14
            ws.column_dimensions['H'].width = 18

            # Create file response
            output = BytesIO()
            wb.save(output)
            output.seek(0)

            filename = f"Ledger_{account.name}_{timezone.localdate().strftime('%Y%m%d')}.xlsx"
            response = FileResponse(output, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response

        except Account.DoesNotExist:
            return Response({'error': 'Account not found'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error exporting ledger: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['get'], url_path='export-ledger-pdf')
    def export_ledger_pdf(self, request):
        """Export account ledger as PDF file."""
        try:
            account_id = request.query_params.get('account_id')
            if not account_id:
                return Response({'error': 'account_id is required'}, status=status.HTTP_400_BAD_REQUEST)

            account = Account.objects.get(id=account_id)

            # Reuse ledger endpoint data so filters and permissions stay consistent.
            ledger_response = self.ledger(request)
            if getattr(ledger_response, 'status_code', status.HTTP_200_OK) >= 400:
                return ledger_response
            ledger_data = ledger_response.data

            from fpdf import FPDF

            def safe_text(value):
                text = str(value or '')
                # Replace common Unicode typographic chars that Helvetica can't render.
                # Do this before encode() because fpdf2 validates chars ahead of encoding.
                replacements = {
                    '\u2014': '-', '\u2013': '-',   # em dash, en dash
                    '\u2018': "'", '\u2019': "'",   # left/right single quotes
                    '\u201c': '"', '\u201d': '"',   # left/right double quotes
                    '\u2026': '...', '\u00a0': ' ', # ellipsis, non-breaking space
                    '\u2022': '*', '\u2192': '->', '\u2190': '<-',
                }
                for char, repl in replacements.items():
                    text = text.replace(char, repl)
                return text.encode('latin-1', 'replace').decode('latin-1')

            def format_amount(value):
                return f"{float(value or 0):,.2f}"

            type_labels = {
                'fee_payment': 'Fee Payment',
                'other_income': 'Other Income',
                'expense': 'Expense',
                'transfer_in': 'Transfer In',
                'transfer_out': 'Transfer Out',
            }

            pdf = FPDF(orientation='L', unit='mm', format='A4')
            pdf.set_auto_page_break(auto=True, margin=10)
            pdf.add_page()

            # The active school's logo beside the title (the ledger can span an organisation's accounts,
            # so the school comes from the request, not the account).
            from core.pdf_branding import fpdf_logo
            ledger_school = getattr(request, 'tenant_school', None) or getattr(account, 'school', None)
            text_x = fpdf_logo(pdf, ledger_school, x=10, y=8, height_mm=14)
            if text_x != 10:
                pdf.set_xy(text_x, 8)

            pdf.set_font('Helvetica', 'B', 14)
            pdf.cell(0, 8, safe_text(f"Account Ledger - {account.name}"), ln=1)
            pdf.set_x(text_x)
            pdf.set_font('Helvetica', '', 10)
            pdf.cell(0, 6, safe_text(f"Generated: {timezone.localdate().isoformat()}"), ln=1)
            pdf.ln(2)

            pdf.set_font('Helvetica', '', 10)
            pdf.cell(70, 6, safe_text(f"Opening Balance: {format_amount(ledger_data.get('opening_balance'))}"))
            pdf.cell(60, 6, safe_text(f"Total Credits: {format_amount(ledger_data.get('total_credits'))}"))
            pdf.cell(60, 6, safe_text(f"Total Debits: {format_amount(ledger_data.get('total_debits'))}"))
            pdf.cell(0, 6, safe_text(f"Closing Balance: {format_amount(ledger_data.get('closing_balance'))}"), ln=1)
            pdf.ln(3)

            headers = ['Account', 'Date', 'Type', 'Description', 'School', 'Credit', 'Debit', 'Running']
            # Widened school (52→60) and description (72→76) to allow full text; reduced account (32→28)
            col_widths = [28, 22, 24, 76, 60, 20, 20, 25]
            row_aligns = ['L', 'L', 'L', 'L', 'L', 'R', 'R', 'R']
            line_h = 5

            pdf.set_font('Helvetica', 'B', 9)
            for header, width in zip(headers, col_widths):
                pdf.cell(width, 7, safe_text(header), border=1)
            pdf.ln()

            def _draw_pdf_row(row_data):
                """Draw one table row with automatic text wrapping."""
                y0 = pdf.get_y()
                pdf.set_font('Helvetica', '', 8)

                # Calculate how many lines each column needs so all cells in the
                # row share the same total height.
                max_lines = 1
                for text, width in zip(row_data, col_widths):
                    s = safe_text(text)  # must sanitise before get_string_width validates chars
                    usable = width - 2
                    line_w = 0.0
                    lines = 1
                    for word in s.split():
                        ww = pdf.get_string_width(word + ' ')
                        if line_w + ww > usable and line_w > 0:
                            lines += 1
                            line_w = ww
                        else:
                            line_w += ww
                    max_lines = max(max_lines, lines)

                row_h = max_lines * line_h

                # Manual page-break: if row overflows, add a page and re-draw headers.
                if y0 + row_h > pdf.h - pdf.b_margin:
                    pdf.add_page()
                    pdf.set_font('Helvetica', 'B', 9)
                    for header, width in zip(headers, col_widths):
                        pdf.cell(width, 7, safe_text(header), border=1)
                    pdf.ln()
                    pdf.set_font('Helvetica', '', 8)
                    y0 = pdf.get_y()

                x = pdf.l_margin
                for text, width, align in zip(row_data, col_widths, row_aligns):
                    s = safe_text(str(text or ''))
                    pdf.set_xy(x, y0)
                    if max_lines > 1:
                        # Draw the border box, then fill text with multi_cell
                        pdf.rect(x, y0, width, row_h)
                        pdf.set_xy(x, y0)
                        pdf.multi_cell(width, line_h, s, border=0, align=align)
                    else:
                        pdf.cell(width, row_h, s, border=1, align=align)
                    x += width

                pdf.set_xy(pdf.l_margin, y0 + row_h)

            for entry in ledger_data.get('entries', []):
                _draw_pdf_row([
                    account.name,
                    entry.get('date') or '-',
                    type_labels.get(entry.get('type'), entry.get('type') or '-'),
                    entry.get('description') or '-',
                    entry.get('school_name') or '-',
                    format_amount(entry.get('credit')),
                    format_amount(entry.get('debit')),
                    format_amount(entry.get('running_balance')),
                ])

            output = BytesIO()
            output.write(pdf.output(dest='S'))
            output.seek(0)

            filename = f"Ledger_{account.name}_{timezone.localdate().strftime('%Y%m%d')}.pdf"
            response = FileResponse(output, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response

        except Account.DoesNotExist:
            return Response({'error': 'Account not found'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error exporting ledger PDF: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['get'], url_path='balances_all')
    def balances_all(self, request):
        """Get account balances across ALL accessible schools, grouped by school.

        For admins with multiple schools: returns per-school sections + shared accounts.
        Staff users get 403 — they should use the regular balances endpoint.
        """
        if _is_staff_user(request):
            return Response({'detail': 'Staff members should use the regular balances endpoint.'}, status=403)

        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')

        from schools.models import School
        tenant_schools = ensure_tenant_schools(request)
        if not tenant_schools:
            return Response({'detail': 'No schools accessible.'}, status=400)

        is_principal_role = get_effective_role(request) == 'PRINCIPAL'

        schools = School.objects.filter(id__in=tenant_schools, is_active=True).order_by('name')

        # Determine org for shared accounts
        org_ids = set(schools.values_list('organization_id', flat=True))
        org_ids.discard(None)
        if org_ids:
            org_school_ids = list(School.objects.filter(organization_id__in=org_ids).values_list('id', flat=True))
        else:
            org_school_ids = list(tenant_schools)

        # Build per-school groups
        groups = []
        seen_shared_ids = set()

        for school_obj in schools:
            school_accounts = Account.objects.filter(school_id=school_obj.id, is_active=True)
            account_results = self._compute_balances_batch(
                school_accounts, [school_obj.id], date_from, date_to,
                snapshot_school_id=school_obj.id,
            )

            subtotal = sum(r['net_balance'] for r in account_results)
            groups.append({
                'school_id': school_obj.id,
                'school_name': school_obj.name,
                'accounts': account_results,
                'subtotal': subtotal,
            })

        # Shared (org-level) accounts — PRINCIPAL is branch-scoped and never
        # sees these, same exclusion as balances()/get_queryset().
        shared_accounts = Account.objects.filter(
            school__isnull=True, organization_id__in=org_ids, is_active=True
        ) if (org_ids and not is_principal_role) else Account.objects.none()

        shared_results = self._compute_balances_batch(
            shared_accounts, org_school_ids, date_from, date_to,
        )

        shared_subtotal = sum(r['net_balance'] for r in shared_results)
        grand_total = sum(g['subtotal'] for g in groups) + shared_subtotal

        payload = {
            'groups': groups,
            'shared': {
                'accounts': shared_results,
                'subtotal': shared_subtotal,
            },
            'grand_total': grand_total,
            'date_from': date_from,
            'date_to': date_to,
        }
        return Response(payload)

    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated, IsSchoolAdmin, HasSchoolAccess])
    def close_month(self, request):
        """Close a month: compute and store balance snapshots for all accounts."""
        serializer = CloseMonthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        year = serializer.validated_data['year']
        month = serializer.validated_data['month']
        notes = serializer.validated_data.get('notes', '')

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        # --- Safeguard 3: pre-close validation ---
        # Compute date range first
        last_day = calendar.monthrange(year, month)[1]
        month_start = date(year, month, 1)
        month_end_date = date(year, month, last_day)
        
        # Reject close if any fee payments in the target month have dirty data
        # Use payment_date (not month/year fields) to match balance calculation logic
        dirty_fees = FeePayment.objects.filter(
            school_id=school_id,
            amount_paid__gt=0,
            payment_date__gte=month_start,
            payment_date__lte=month_end_date,
        ).filter(
            Q(account__isnull=True)
        )
        
        # Also check for fees with NULL payment_date but amount_paid > 0
        fees_without_date = FeePayment.objects.filter(
            school_id=school_id,
            amount_paid__gt=0,
            payment_date__isnull=True,
        )
        
        dirty_count = dirty_fees.count() + fees_without_date.count()
        if dirty_count > 0:
            samples = list(
                dirty_fees.select_related('student')
                .values_list('student__name', flat=True)[:3]
            )
            samples += list(
                fees_without_date.select_related('student')
                .values_list('student__name', flat=True)[:2]
            )
            return Response({
                'detail': (
                    f"Cannot close {year}/{month:02d}: {dirty_count} fee payment(s) "
                    f"have amount_paid > 0 but are missing payment_date or account. "
                    f"Fix them first before closing."
                ),
                'dirty_count': dirty_count,
                'sample_students': samples[:5],
            }, status=400)

        # Reject close if there are no transactions at all for this month
        # (month_start, month_end_date already calculated above)
        has_fees = FeePayment.objects.filter(
            school_id=school_id, 
            payment_date__gte=month_start, 
            payment_date__lte=month_end_date,
            amount_paid__gt=0,
        ).exists()
        has_expenses = Expense.objects.filter(
            school_id=school_id, date__gte=month_start, date__lte=month_end_date,
        ).exists()
        has_income = OtherIncome.objects.filter(
            school_id=school_id, date__gte=month_start, date__lte=month_end_date,
        ).exists()
        if not has_fees and not has_expenses and not has_income:
            return Response({
                'detail': (
                    f"Cannot close {year}/{month:02d}: no transactions found for this month. "
                    f"There must be at least some data before closing."
                ),
            }, status=400)

        month_end = month_end_date.isoformat()

        from schools.models import School
        try:
            school_obj = School.objects.select_related('organization').get(id=school_id)
            org_id = school_obj.organization_id
        except School.DoesNotExist:
            org_id = None

        q = Q(school_id=school_id, is_active=True)
        if org_id:
            q |= Q(school__isnull=True, organization_id=org_id, is_active=True)
        accounts = Account.objects.filter(q)

        if org_id:
            org_school_ids = list(School.objects.filter(organization_id=org_id).values_list('id', flat=True))
        else:
            org_school_ids = [school_id]

        from django.utils import timezone as tz
        with transaction.atomic():
            closing, created = MonthlyClosing.objects.update_or_create(
                school_id=school_id, year=year, month=month,
                defaults={
                    'closed_by': request.user,
                    'closed_at': tz.now(),
                    'notes': notes,
                },
            )
            if not created:
                closing.snapshots.all().delete()

            snapshots = []
            for account in accounts:
                scope_ids = org_school_ids if account.school_id is None else [account.school_id]
                result = self._compute_account_balance(
                    account, scope_ids,
                    date_from=None, date_to=month_end,
                    is_staff=False, snapshot_school_id=school_id,
                )
                snapshots.append(AccountSnapshot(
                    closing=closing,
                    account=account,
                    closing_balance=result['net_balance'],
                    opening_balance_used=result['opening_balance'],
                    receipts=result['receipts'],
                    payments=result['payments'],
                    transfers_in=result['transfers_in'],
                    transfers_out=result['transfers_out'],
                ))
            AccountSnapshot.objects.bulk_create(snapshots)

        return Response({
            'id': closing.id,
            'year': year,
            'month': month,
            'accounts_closed': len(snapshots),
            'closed_at': closing.closed_at.isoformat(),
        })

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated, IsSchoolAdminOrFinanceManager, HasSchoolAccess])
    def closings(self, request):
        """List all monthly closings for the active school. Read-only: closing/reopening stays admin-only."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        qs = (
            MonthlyClosing.objects
            .filter(school_id=school_id)
            .select_related('closed_by')
            .order_by('-year', '-month')
        )
        serializer = MonthlyClosingSerializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['delete'], url_path='reopen',
            permission_classes=[IsAuthenticated, IsSchoolAdmin, HasSchoolAccess])
    def reopen_month(self, request, pk=None):
        """Delete a monthly closing and its snapshots (reopen the month)."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        try:
            closing = MonthlyClosing.objects.get(id=pk, school_id=school_id)
        except MonthlyClosing.DoesNotExist:
            return Response({'detail': 'Closing not found.'}, status=404)

        year, month = closing.year, closing.month
        closing.delete()

        return Response({'detail': f'Month {year}/{month:02d} reopened.', 'year': year, 'month': month})

    @action(detail=False, methods=['get'], url_path='recent_entries',
            permission_classes=[IsAuthenticated, IsSchoolAdminOrFinanceManager, HasSchoolAccess])
    def recent_entries(self, request):
        """Return recent finance entries across all transaction types. Admin+ and Finance manager (dashboard feed).

        Optional, for the phone's Transaction History ("Load more" and a month filter):
          offset             entries to skip (newest first), capped at 2000
          date_from, date_to YYYY-MM-DD, on each entry's own date (payment date, entry date)
        Same answer shape as before: a list. A page shorter than `limit` means there is no more.
        """
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        limit = min(int(request.query_params.get('limit', 20)), 50)
        offset = max(0, min(int(request.query_params.get('offset', 0) or 0), 2000))
        # Each of the four sources is read up to offset + limit rows: the merged page can only come
        # from those, since every source is already newest first.
        take = offset + limit
        date_from = parse_date(request.query_params.get('date_from') or '')
        date_to = parse_date(request.query_params.get('date_to') or '')

        def dated(qs, field):
            if date_from:
                qs = qs.filter(**{f'{field}__gte': date_from})
            if date_to:
                qs = qs.filter(**{f'{field}__lte': date_to})
            return qs

        entries = []

        # Recent fee payments (where money was actually received)
        fee_payments = list(
            dated(FeePayment.objects.filter(school_id=school_id, amount_paid__gt=0), 'payment_date')
            .select_related('student', 'student__class_obj', 'account', 'collected_by')
            .order_by('-updated_at')[:take]
        )
        # Label each payment with the class the student was in for its own year.
        from academic_sessions.roster import placement_group, placements_for
        fee_placements = placements_for(school_id, ((fp.student_id, fp.academic_year_id) for fp in fee_payments))
        for fp in fee_payments:
            # Map fee_type to readable label
            fee_type_label = {
                'MONTHLY': 'Monthly Fee',
                'ADMISSION': 'Admission Fee',
                'ANNUAL': 'Annual Fee',
                'BOOKS': 'Books Fee',
                'FINE': 'Fine',
                'TRANSPORT': 'Transport Fee',
                'UNIFORM': 'Uniform Fee',
                'ACTIVITY': 'Activity Fee',
                'EXAM': 'Exam Fee',
            }.get(fp.fee_type, fp.fee_type)
            
            entries.append({
                'type': 'fee_payment',
                'id': fp.id,
                'fee_type': fp.fee_type,
                'fee_type_label': fee_type_label,
                'description': f"{fp.student.name} ({placement_group(fee_placements.get((fp.student_id, fp.academic_year_id)), fp.student)[1] or 'N/A'})",
                'amount': float(fp.amount_paid),
                'date': str(fp.payment_date) if fp.payment_date else None,
                'account_name': fp.account.name if fp.account else None,
                'recorded_by': _person_name(fp.collected_by),
                'timestamp': fp.updated_at.isoformat(),
            })

        # Recent other income
        other_income = (
            dated(OtherIncome.objects.filter(school_id=school_id), 'date')
            .select_related('account', 'recorded_by', 'category')
            .order_by('-created_at')[:take]
        )
        for oi in other_income:
            entries.append({
                'type': 'other_income',
                'id': oi.id,
                'description': f"{oi.category.name if oi.category else 'Uncategorized'}{(' — ' + oi.description) if oi.description else ''}",
                'amount': float(oi.amount),
                'date': str(oi.date),
                'account_name': oi.account.name if oi.account else None,
                'category': oi.category.name if oi.category else None,
                'note': oi.description or None,
                'recorded_by': _person_name(oi.recorded_by),
                'timestamp': oi.created_at.isoformat(),
            })

        # Recent expenses
        expenses = (
            dated(Expense.objects.filter(school_id=school_id), 'date')
            .select_related('account', 'recorded_by', 'category')
            .order_by('-created_at')[:take]
        )
        for exp in expenses:
            entries.append({
                'type': 'expense',
                'id': exp.id,
                'description': f"{exp.category.name if exp.category else 'Uncategorized'}{(' — ' + exp.description) if exp.description else ''}",
                'amount': float(exp.amount),
                'date': str(exp.date),
                'account_name': exp.account.name if exp.account else None,
                'category': exp.category.name if exp.category else None,
                'note': exp.description or None,
                'recorded_by': _person_name(exp.recorded_by),
                'timestamp': exp.created_at.isoformat(),
            })

        # Recent transfers
        transfers = (
            dated(Transfer.objects.filter(school_id=school_id), 'date')
            .select_related('from_account', 'to_account', 'recorded_by')
            .order_by('-created_at')[:take]
        )
        for tfr in transfers:
            entries.append({
                'type': 'transfer',
                'id': tfr.id,
                'description': f"{tfr.from_account.name} → {tfr.to_account.name}{(' — ' + tfr.description) if tfr.description else ''}",
                'amount': float(tfr.amount),
                'date': str(tfr.date),
                'account_name': None,
                'recorded_by': _person_name(tfr.recorded_by),
                'timestamp': tfr.created_at.isoformat(),
            })

        # Sort all by timestamp descending, take the requested page
        entries.sort(key=lambda e: e['timestamp'], reverse=True)
        return Response(entries[offset:offset + limit])


class TransferViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for inter-account transfers."""
    required_module = 'finance'
    queryset = Transfer.objects.all()
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in {'create', 'update', 'partial_update'}:
            return TransferCreateSerializer
        return TransferSerializer

    def _validate_sensitive_write(self, serializer):
        if 'is_sensitive' not in serializer.validated_data and 'is_sensitive' not in self.request.data:
            return

        user_role = get_effective_role(self.request)
        if user_role not in ADMIN_ROLES:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Only administrators can change the sensitive flag for transfers."
            )

    def _validate_account_access(self, serializer, school_id):
        from rest_framework.exceptions import ValidationError
        from schools.models import School

        try:
            org_id = School.objects.values_list('organization_id', flat=True).get(id=school_id)
        except School.DoesNotExist:
            org_id = None

        accessible_q = Q(school_id=school_id, is_active=True)
        if org_id:
            accessible_q |= Q(school__isnull=True, organization_id=org_id, is_active=True)
        accessible_ids = set(Account.objects.filter(accessible_q).values_list('id', flat=True))

        instance = getattr(serializer, 'instance', None)
        from_account = serializer.validated_data.get('from_account', getattr(instance, 'from_account', None))
        to_account = serializer.validated_data.get('to_account', getattr(instance, 'to_account', None))

        if from_account and from_account.id not in accessible_ids:
            raise ValidationError({'from_account': 'This account is not accessible for your school.'})
        if to_account and to_account.id not in accessible_ids:
            raise ValidationError({'to_account': 'This account is not accessible for your school.'})

    def get_queryset(self):
        queryset = Transfer.objects.select_related(
            'from_account', 'to_account', 'recorded_by'
        )

        # Filter by active school (works for all users including super admin)
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Staff + PRINCIPAL: hide sensitive transfers and restrict to visible accounts
        if _is_data_restricted_user(self.request):
            queryset = queryset.filter(is_sensitive=False)
            if school_id:
                visible_accounts = _get_staff_visible_accounts(school_id)
                queryset = queryset.filter(
                    from_account_id__in=visible_accounts,
                    to_account_id__in=visible_accounts,
                )

        account_id = self.request.query_params.get('account_id')
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if account_id:
            queryset = queryset.filter(
                Q(from_account_id=account_id) | Q(to_account_id=account_id)
            )
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        return queryset

    def perform_create(self, serializer):
        from rest_framework.exceptions import ValidationError
        school_id = _resolve_school_id(self.request)
        if not school_id:
            raise ValidationError({'detail': 'No school associated with your account.'})

        self._validate_sensitive_write(serializer)
        self._validate_account_access(serializer, school_id)

        serializer.save(school_id=school_id, recorded_by=self.request.user)

    def perform_update(self, serializer):
        from rest_framework.exceptions import PermissionDenied

        instance = serializer.instance
        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only edit transfers you recorded. Contact an admin to modify this entry.'
            )

        self._validate_sensitive_write(serializer)
        self._validate_account_access(serializer, instance.school_id)
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import PermissionDenied

        if not can_edit_finance_entry(self.request, instance):
            raise PermissionDenied(
                'You can only delete transfers you recorded. Contact an admin to remove this entry.'
            )
        instance.delete()


class FinanceReportsView(ModuleAccessMixin, APIView):
    """Financial reports: summary and monthly trends."""
    required_module = 'finance'
    permission_classes = [IsAuthenticated, FinanceRoleAccessPermission, HasSchoolAccess]

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        report_type = request.query_params.get('type', 'summary')

        if report_type == 'monthly_trend':
            return self._monthly_trend(request, school_id)
        return self._summary(request, school_id)

    def _summary(self, request, school_id):
        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')
        is_staff = _is_staff_user(request)


        # Income from fee payments
        fee_qs = FeePayment.objects.filter(school_id=school_id)
        expense_qs = Expense.objects.filter(school_id=school_id)
        other_income_qs = OtherIncome.objects.filter(school_id=school_id)

        # Staff: filter to visible accounts and non-sensitive transactions
        if is_staff:
            visible_accounts = _get_staff_visible_accounts(school_id)
            fee_qs = fee_qs.filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )
            expense_qs = expense_qs.filter(
                is_sensitive=False
            ).filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )
            other_income_qs = other_income_qs.filter(
                is_sensitive=False
            ).filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )

        if date_from:
            fee_qs = fee_qs.filter(Q(payment_date__gte=date_from) | Q(payment_date__isnull=True))
            expense_qs = expense_qs.filter(date__gte=date_from)
            other_income_qs = other_income_qs.filter(date__gte=date_from)
        if date_to:
            fee_qs = fee_qs.filter(Q(payment_date__lte=date_to) | Q(payment_date__isnull=True))
            expense_qs = expense_qs.filter(date__lte=date_to)
            other_income_qs = other_income_qs.filter(date__lte=date_to)

        fee_income = fee_qs.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0')
        other_income = other_income_qs.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        total_income = fee_income + other_income
        total_expenses = expense_qs.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        payload = {
            'total_income': total_income,
            'fee_income': fee_income,
            'other_income': other_income,
            'total_expenses': total_expenses,
            'balance': total_income - total_expenses,
            'date_from': date_from,
            'date_to': date_to,
        }
        return Response(payload)

    def _monthly_trend(self, request, school_id):
        """Get month-by-month income/expense data.

        Grouped into one query per source table instead of one query per
        month (previously `months_count` iterations x 3 aggregates each —
        18 queries for the default 6-month trend).
        """
        months_count = int(request.query_params.get('months', 6))
        today = timezone.localdate()
        is_staff = _is_staff_user(request)
        visible_accounts = _get_staff_visible_accounts(school_id) if is_staff else None

        month_pairs = []
        for i in range(months_count - 1, -1, -1):
            m = today.month - i
            y = today.year
            while m <= 0:
                m += 12
                y -= 1
            month_pairs.append((y, m))

        range_start = date(month_pairs[0][0], month_pairs[0][1], 1)
        last_y, last_m = month_pairs[-1]
        range_end = date(last_y, last_m, calendar.monthrange(last_y, last_m)[1])

        # FeePayment has no continuous date field to range-filter on (just
        # plain year/month columns), so match the exact set of months instead.
        fee_month_q = Q()
        for y, m in month_pairs:
            fee_month_q |= Q(year=y, month=m)
        fee_qs = FeePayment.objects.filter(school_id=school_id).filter(fee_month_q)
        other_qs = OtherIncome.objects.filter(school_id=school_id, date__gte=range_start, date__lte=range_end)
        expense_qs = Expense.objects.filter(school_id=school_id, date__gte=range_start, date__lte=range_end)

        if is_staff:
            fee_qs = fee_qs.filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )
            other_qs = other_qs.filter(is_sensitive=False).filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )
            expense_qs = expense_qs.filter(is_sensitive=False).filter(
                Q(account_id__in=visible_accounts) | Q(account__isnull=True)
            )

        fee_by_month = {
            (row['year'], row['month']): row['total']
            for row in fee_qs.values('year', 'month').annotate(total=Sum('amount_paid'))
        }
        other_by_month = {
            (row['date__year'], row['date__month']): row['total']
            for row in other_qs.values('date__year', 'date__month').annotate(total=Sum('amount'))
        }
        expense_by_month = {
            (row['date__year'], row['date__month']): row['total']
            for row in expense_qs.values('date__year', 'date__month').annotate(total=Sum('amount'))
        }

        trend = []
        for y, m in month_pairs:
            fee_income = fee_by_month.get((y, m)) or Decimal('0')
            other_income = other_by_month.get((y, m)) or Decimal('0')
            income = fee_income + other_income
            expense = expense_by_month.get((y, m)) or Decimal('0')

            trend.append({
                'month': m,
                'year': y,
                'income': income,
                'fee_income': fee_income,
                'other_income': other_income,
                'expenses': expense,
                'balance': income - expense,
            })

        return Response({'trend': trend})


class FinanceAIChatView(ModuleAccessMixin, APIView):
    """AI chat assistant for financial queries."""
    required_module = 'finance'
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get(self, request):
        """Get chat history."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        messages = FinanceAIChatMessage.objects.filter(
            school_id=school_id, user=request.user
        ).order_by('created_at')[:100]

        serializer = FinanceAIChatMessageSerializer(messages, many=True)
        return Response(serializer.data)

    def post(self, request):
        """Send a message and get AI response."""
        serializer = FinanceAIChatInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_message = serializer.validated_data['message']
        school_id = _resolve_school_id(request)

        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        # Save user message
        FinanceAIChatMessage.objects.create(
            school_id=school_id,
            user=request.user,
            role='user',
            content=user_message,
        )

        # Get AI response
        try:
            from .ai_agent import FinanceAIAgent
            agent = FinanceAIAgent(school_id=school_id, role=get_effective_role(request))
            response_text = agent.process_query(user_message, user=request.user)
        except Exception as e:
            logger.error(f"Finance AI agent error: {e}")
            response_text = "I'm sorry, I encountered an error processing your question. Please try again."

        # Save assistant message
        assistant_msg = FinanceAIChatMessage.objects.create(
            school_id=school_id,
            user=request.user,
            role='assistant',
            content=response_text,
        )

        return Response({
            'response': response_text,
            'message': FinanceAIChatMessageSerializer(assistant_msg).data,
        })

    def delete(self, request):
        """Clear chat history for the current user."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account. Please contact an administrator.'}, status=400)

        deleted_count, _ = FinanceAIChatMessage.objects.filter(
            school_id=school_id, user=request.user
        ).delete()

        return Response({'deleted': deleted_count})


class FeePredictorView(ModuleAccessMixin, APIView):
    """AI fee default predictions."""
    required_module = 'finance'
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get(self, request):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'school_id required'}, status=400)

        month = request.query_params.get('month')
        year = request.query_params.get('year')

        from .fee_predictor_service import FeeCollectionPredictorService
        service = FeeCollectionPredictorService(school_id)
        predictions = service.predict_defaults(
            target_month=int(month) if month else None,
            target_year=int(year) if year else None,
        )
        return Response(predictions)


# =============================================================================
# Phase 3: Discount & Scholarship ViewSets
# =============================================================================

class DiscountViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """CRUD for discount rules."""
    restricted_delete_hint = 'Turn it off instead.'
    required_module = 'finance'
    queryset = Discount.objects.all()
    serializer_class = DiscountSerializer
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]


    def get_queryset(self):
        queryset = Discount.objects.select_related(
            'school', 'academic_year', 'target_class',
        ).prefetch_related('monthly_categories', 'annual_categories').annotate(
            usage_count=Count('student_assignments', filter=Q(student_assignments__is_active=True)),
        )
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Optional filters
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        academic_year = self.request.query_params.get('academic_year')
        if academic_year:
            queryset = queryset.filter(academic_year_id=academic_year)

        applies_to = self.request.query_params.get('applies_to')
        if applies_to:
            queryset = queryset.filter(applies_to=applies_to.upper())

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)

    def perform_update(self, serializer):
        serializer.save()


class ScholarshipViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """CRUD for scholarship programs."""
    restricted_delete_hint = 'Turn it off instead.'
    required_module = 'finance'
    queryset = Scholarship.objects.all()
    serializer_class = ScholarshipSerializer
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]


    def get_queryset(self):
        queryset = Scholarship.objects.select_related('school', 'academic_year').prefetch_related(
            'monthly_categories', 'annual_categories',
        ).annotate(
            recipient_count=Count('student_assignments', filter=Q(student_assignments__is_active=True)),
        )
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        academic_year = self.request.query_params.get('academic_year')
        if academic_year:
            queryset = queryset.filter(academic_year_id=academic_year)

        scholarship_type = self.request.query_params.get('scholarship_type')
        if scholarship_type:
            queryset = queryset.filter(scholarship_type=scholarship_type.upper())

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)

    def perform_update(self, serializer):
        serializer.save()


class StudentDiscountViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """CRUD for student discount/scholarship assignments + bulk assign."""
    required_module = 'finance'
    queryset = StudentDiscount.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return StudentDiscountCreateSerializer
        return StudentDiscountSerializer

    def get_queryset(self):
        queryset = StudentDiscount.objects.select_related(
            'school', 'student', 'student__class_obj',
            'discount', 'scholarship', 'academic_year', 'approved_by',
        )
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Optional filters
        student_id = self.request.query_params.get('student_id')
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        discount_id = self.request.query_params.get('discount_id')
        if discount_id:
            queryset = queryset.filter(discount_id=discount_id)

        scholarship_id = self.request.query_params.get('scholarship_id')
        if scholarship_id:
            queryset = queryset.filter(scholarship_id=scholarship_id)

        academic_year = self.request.query_params.get('academic_year')
        if academic_year:
            queryset = queryset.filter(academic_year_id=academic_year)

        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        return queryset

    def perform_create(self, serializer):
        from django.utils import timezone as tz
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})

        data = serializer.validated_data
        StudentDiscount.objects.create(
            school_id=school_id,
            student_id=data['student_id'],
            discount_id=data.get('discount_id'),
            scholarship_id=data.get('scholarship_id'),
            academic_year_id=data['academic_year_id'],
            approved_by=self.request.user,
            approved_at=tz.now(),
            is_active=True,
            notes=data.get('notes', ''),
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response({'detail': 'Student discount assigned successfully.'}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def bulk_assign(self, request):
        """Assign a discount to all students in a class or grade level."""
        from django.utils import timezone as tz

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        discount_id = request.data.get('discount_id')
        scholarship_id = request.data.get('scholarship_id')
        class_id = request.data.get('class_id')
        # A section wins over its master class: "Class 2-B" must not reach 2-A.
        session_class_id = request.data.get('session_class_id')
        grade_level = request.data.get('grade_level')
        academic_year_id = request.data.get('academic_year_id')

        if not discount_id and not scholarship_id:
            return Response(
                {'detail': 'Either discount_id or scholarship_id is required.'},
                status=400,
            )
        if not academic_year_id:
            return Response({'detail': 'academic_year_id is required.'}, status=400)
        if not class_id and not session_class_id and grade_level is None:
            return Response(
                {'detail': 'Either session_class_id, class_id or grade_level is required.'},
                status=400,
            )

        # Validate FKs belong to the same school (multi-tenancy)
        if discount_id and not Discount.objects.filter(id=discount_id, school_id=school_id).exists():
            return Response({'detail': 'Discount not found for your school.'}, status=400)
        if scholarship_id and not Scholarship.objects.filter(id=scholarship_id, school_id=school_id).exists():
            return Response({'detail': 'Scholarship not found for your school.'}, status=400)
        from academic_sessions.models import AcademicYear
        if not AcademicYear.objects.filter(id=academic_year_id, school_id=school_id).exists():
            return Response({'detail': 'Academic year not found for your school.'}, status=400)

        # Build student queryset from the chosen year's enrollment: the discount
        # is for that year, and Student.class_obj is only the current class.
        from academic_sessions.roster import enrollments_in_scope

        if session_class_id:
            from academic_sessions.models import SessionClass
            if not SessionClass.objects.filter(
                id=session_class_id, school_id=school_id, academic_year_id=academic_year_id,
            ).exists():
                return Response({'detail': 'Section not found for this academic year.'}, status=400)

        students_qs = Student.objects.filter(school_id=school_id, is_active=True)
        enrollments = enrollments_in_scope(
            school_id, academic_year_id=academic_year_id,
            session_class_id=session_class_id or None, class_obj_id=class_id or None,
        )
        if session_class_id:
            # Sections have enrollment rows by definition; never fall back to the class snapshot.
            students_qs = students_qs.filter(id__in=enrollments.values('student_id'))
        elif enrollments is not None:
            if not class_id:
                enrollments = enrollments.filter(class_obj__grade_level=grade_level)
            students_qs = students_qs.filter(id__in=enrollments.values('student_id'))
        elif class_id:
            # Year with no enrollment rows (legacy data): the snapshot is the
            # only placement there is.
            students_qs = students_qs.filter(class_obj_id=class_id)
        else:
            students_qs = students_qs.filter(class_obj__grade_level=grade_level)

        now = tz.now()

        student_ids = list(students_qs.values_list('id', flat=True))
        existing_student_ids = set(
            StudentDiscount.objects.filter(
                school_id=school_id,
                student_id__in=student_ids,
                discount_id=discount_id if discount_id else None,
                scholarship_id=scholarship_id if scholarship_id else None,
                academic_year_id=academic_year_id,
                is_active=True,
            ).values_list('student_id', flat=True)
        )

        to_create = [
            StudentDiscount(
                school_id=school_id,
                student_id=student_id,
                discount_id=discount_id,
                scholarship_id=scholarship_id,
                academic_year_id=academic_year_id,
                approved_by=request.user,
                approved_at=now,
                is_active=True,
            )
            for student_id in student_ids
            if student_id not in existing_student_ids
        ]
        StudentDiscount.objects.bulk_create(to_create)

        return Response({
            'created': len(to_create),
            'skipped': len(existing_student_ids),
            'total_students': len(student_ids),
        })


# =============================================================================
# Phase 3: Payment Gateway ViewSets
# =============================================================================

class PaymentGatewayConfigViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """Payment gateway configuration — DEPRECATED (2026-05-13).
    School-level gateway configuration is no longer supported.
    See: backend/finance/_deprecated_payment_gateway/README.md
    """
    required_module = 'finance'
    queryset = PaymentGatewayConfig.objects.none()
    serializer_class = PaymentGatewayConfigSerializer
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def list(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def retrieve(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def create(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def update(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def partial_update(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    def destroy(self, request, *args, **kwargs):
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )


class OnlinePaymentViewSet(ModuleAccessMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only listing of online payments with initiate, verify, and reconcile actions."""
    required_module = 'finance'
    queryset = OnlinePayment.objects.all()
    serializer_class = OnlinePaymentSerializer
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]


    def get_queryset(self):
        queryset = OnlinePayment.objects.select_related(
            'school', 'fee_payment', 'student', 'initiated_by',
        )
        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Optional filters
        payment_status = self.request.query_params.get('status')
        if payment_status:
            queryset = queryset.filter(status=payment_status.upper())

        gateway = self.request.query_params.get('gateway')
        if gateway:
            queryset = queryset.filter(gateway=gateway.upper())

        student_id = self.request.query_params.get('student_id')
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        return queryset

    @action(detail=False, methods=['post'])
    def initiate(self, request):
        """Online payment initiation — DEPRECATED (2026-05-13).
        School-level payment gateway integration has been discontinued.
        """
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    @action(detail=True, methods=['post'])
    def verify(self, request, pk=None):
        """Online payment verification — DEPRECATED (2026-05-13).
        School-level payment gateway integration has been discontinued.
        """
        return Response(
            {'detail': 'School-level payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )

    @action(detail=False, methods=['get'])
    def reconcile(self, request):
        """List all payments with status breakdown for reconciliation."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        payments = OnlinePayment.objects.filter(school_id=school_id)

        status_breakdown = payments.values('status').annotate(
            count=Count('id'),
            total_amount=Sum('amount'),
        ).order_by('status')

        total = payments.aggregate(
            total_count=Count('id'),
            total_amount=Sum('amount'),
        )

        return Response({
            'status_breakdown': [
                {
                    'status': item['status'],
                    'count': item['count'],
                    'total_amount': item['total_amount'] or Decimal('0'),
                }
                for item in status_breakdown
            ],
            'total_count': total['total_count'] or 0,
            'total_amount': total['total_amount'] or Decimal('0'),
        })


# =============================================================================
# Phase 3: Fee Breakdown
# =============================================================================

class FeeBreakdownView(ModuleAccessMixin, APIView):
    """
    GET: a student's fees for this month, per fee type, with the discounts and scholarships that
    cut each one (finance.fee_discounts, the same rules fee generation uses). Takes student_id from
    the URL path; ?year=&month= pick another month.

    The top-level base_amount / discount_total / final_amount are the monthly totals, so older
    callers still read one figure per month.
    """
    required_module = 'finance'
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get(self, request, student_id):
        from . import fee_discounts, optional_fees
        from academic_sessions.roster import current_placement, placement_label

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated with your account.'}, status=400)

        try:
            student = Student.objects.select_related('class_obj').get(id=student_id, school_id=school_id)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=404)

        today = timezone.localdate()
        try:
            year = int(request.query_params.get('year') or today.year)
            month = int(request.query_params.get('month') or today.month)
        except ValueError:
            return Response({'detail': 'year and month must be numbers.'}, status=400)

        from academic_sessions.models import AcademicYear
        ay = AcademicYear.objects.filter(school_id=school_id, is_current=True).first()
        ay_id = ay.id if ay else None

        fees = []
        categories = [('MONTHLY', c) for c in MonthlyFeeCategory.objects.filter(school_id=school_id, is_active=True)]
        categories += [('ANNUAL', c) for c in AnnualFeeCategory.objects.filter(school_id=school_id, is_active=True)]
        for fee_type, category in categories:
            gross = resolve_fee_amount(
                student, fee_type,
                monthly_category_id=category.id if fee_type == 'MONTHLY' else None,
                annual_category_id=category.id if fee_type == 'ANNUAL' else None,
                academic_year_id=ay_id, year=year, month=month,
            )
            if gross is None:
                continue
            first_day, last_day = optional_fees.billing_period(fee_type, year, month if fee_type == 'MONTHLY' else None, ay_id)
            discount, detail = fee_discounts.apply(gross, fee_discounts.rules_for(
                school_id, [student.id], category, first_day, last_day, ay_id,
            ).get(student.id))
            fees.append({
                'fee_type': fee_type, 'category_id': category.id, 'category_name': category.name,
                'gross': str(gross), 'discount': str(discount), 'net': str(gross - discount),
                'discounts': detail,
            })

        monthly = [f for f in fees if f['fee_type'] == 'MONTHLY']
        base = sum((Decimal(f['gross']) for f in monthly), Decimal('0'))
        off = sum((Decimal(f['discount']) for f in monthly), Decimal('0'))
        return Response({
            'student_id': student.id,
            'student_name': student.name,
            'class_name': placement_label(current_placement(student), student),
            'year': year,
            'month': month,
            'fees': fees,
            'base_amount': str(base) if monthly else None,
            'discount_total': str(off),
            'final_amount': str(base - off) if monthly else None,
        })


# =============================================================================
# Phase 6: Payment Gateway Callbacks & Status
# =============================================================================

class JazzCashCallbackView(APIView):
    """
    JazzCash callback — DEPRECATED (2026-05-13).
    Payment gateway integration has been discontinued.
    """
    permission_classes = []
    authentication_classes = []

    def post(self, request):
        return Response(
            {'detail': 'Payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )


class EasypaisaCallbackView(APIView):
    """
    Easypaisa callback — DEPRECATED (2026-05-13).
    Payment gateway integration has been discontinued.
    """
    permission_classes = []
    authentication_classes = []

    def post(self, request):
        return Response(
            {'detail': 'Payment gateway integration has been discontinued.'},
            status=status.HTTP_410_GONE,
        )


class PaymentStatusView(APIView):
    """
    GET /api/finance/payment-status/<order_id>/
    Check the status of an online payment by order ID.
    Accessible by authenticated users (parents checking their payment).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id):
        try:
            online_payment = OnlinePayment.objects.select_related(
                'student', 'fee_payment',
            ).get(gateway_order_id=order_id)
        except OnlinePayment.DoesNotExist:
            return Response({'detail': 'Payment not found.'}, status=404)

        return Response({
            'order_id': online_payment.gateway_order_id,
            'status': online_payment.status,
            'status_display': online_payment.get_status_display(),
            'amount': str(online_payment.amount),
            'currency': online_payment.currency,
            'gateway': online_payment.gateway,
            'student_name': online_payment.student.name,
            'fee_month': online_payment.fee_payment.month,
            'fee_year': online_payment.fee_payment.year,
            'initiated_at': online_payment.initiated_at,
            'completed_at': online_payment.completed_at,
            'failure_reason': online_payment.failure_reason,
        })

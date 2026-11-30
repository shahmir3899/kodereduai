"""
Simplified admission views: enquiries CRUD, status updates, batch conversion,
notes, and followups.
"""

from django.utils import timezone
from datetime import date

from django.db import transaction, IntegrityError
from django.db.models import Count, Q
from rest_framework import viewsets, status
from rest_framework.exceptions import NotFound
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.permissions import IsSchoolAdmin, IsSchoolAdminOrReadOnly, HasSchoolAccess, ModuleAccessMixin
from core.mixins import TenantQuerySetMixin, ensure_tenant_school_id
from .models import AdmissionEnquiry, AdmissionNote
from .serializers import (
    EnquiryListSerializer,
    EnquiryDetailSerializer,
    EnquiryCreateSerializer,
    EnquiryStatusSerializer,
    BatchConvertSerializer,
    AdmissionNoteSerializer,
)


def _resolve_school_id(request):
    """Resolve the active school id from header / params / user fallback."""
    sid = ensure_tenant_school_id(request)
    if sid:
        return sid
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


# -- Enquiry ViewSet --

class AdmissionEnquiryViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD + status updates + batch conversion for admission enquiries."""
    required_module = 'admissions'
    queryset = AdmissionEnquiry.objects.all()
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get_serializer_class(self):
        if self.action == 'list':
            return EnquiryListSerializer
        if self.action in ('create', 'update', 'partial_update'):
            return EnquiryCreateSerializer
        if self.action == 'update_status':
            return EnquiryStatusSerializer
        if self.action == 'batch_convert':
            return BatchConvertSerializer
        return EnquiryDetailSerializer

    def get_queryset(self):
        queryset = super().get_queryset().select_related('school', 'converted_student')

        if self.action == 'retrieve':
            queryset = queryset.prefetch_related('activity_notes__user')

        params = self.request.query_params

        status_filter = params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter.upper())

        grade_level = params.get('grade_level')
        if grade_level:
            queryset = queryset.filter(applying_for_grade_level=grade_level)

        source = params.get('source')
        if source:
            queryset = queryset.filter(source=source.upper())

        date_from = params.get('date_from')
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)

        date_to = params.get('date_to')
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        search = params.get('search')
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(father_name__icontains=search)
                | Q(mobile__icontains=search)
            )

        return queryset

    @action(detail=False, methods=['get'], url_path='status-counts')
    def status_counts(self, request):
        """Enquiry counts per status in one query.

        The enquiries page used to make a separate list request per status just to
        read `count` off each; this is the same numbers for the price of one.
        """
        scoped = super().get_queryset()  # tenant-scoped, without the list filters
        counts = {code: 0 for code, _ in AdmissionEnquiry.STATUS_CHOICES}
        for row in scoped.order_by().values('status').annotate(n=Count('id')):
            counts[row['status']] = row['n']
        return Response({**counts, 'total': sum(counts.values())})

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        extra = {}
        if school_id:
            extra['school_id'] = school_id
        instance = serializer.save(**extra)

        AdmissionNote.objects.create(
            enquiry=instance,
            user=self.request.user,
            note=f"Enquiry created for {instance.name}",
            note_type='SYSTEM',
        )

    @action(detail=True, methods=['patch'], url_path='update-status')
    def update_status(self, request, pk=None):
        """Change enquiry status (NEW -> CONFIRMED, any -> CANCELLED, etc.)."""
        enquiry = self.get_object()
        serializer = EnquiryStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        old_status = enquiry.get_status_display()
        new_status_code = serializer.validated_data['status']

        if enquiry.status == 'CONVERTED':
            return Response(
                {'detail': 'Cannot change status of a converted enquiry.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        enquiry.status = new_status_code
        enquiry.save(update_fields=['status', 'updated_at'])

        new_status = enquiry.get_status_display()
        note_text = serializer.validated_data.get('note', '')
        log_msg = f"Status changed from {old_status} to {new_status}"
        if note_text:
            log_msg += f": {note_text}"

        AdmissionNote.objects.create(
            enquiry=enquiry,
            user=request.user,
            note=log_msg,
            note_type='STATUS_CHANGE',
        )

        return Response(EnquiryDetailSerializer(enquiry).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='batch-convert')
    def batch_convert(self, request):
        """Convert multiple CONFIRMED enquiries into Student + StudentEnrollment.
        Optionally generate fee records (ADMISSION, ANNUAL, BOOKS, MONTHLY).
        """
        serializer = BatchConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        enquiry_ids = serializer.validated_data['enquiry_ids']
        academic_year_id = serializer.validated_data['academic_year_id']
        session_class_id = serializer.validated_data.get('session_class_id')
        class_id = serializer.validated_data.get('class_id')
        generate_fees = serializer.validated_data.get('generate_fees', False)
        fee_types_to_generate = serializer.validated_data.get('fee_types', [])

        from students.models import Student, Class as StudentClass
        from academic_sessions.models import StudentEnrollment, AcademicYear, SessionClass

        school_id = _resolve_school_id(request)

        try:
            academic_year = AcademicYear.objects.get(id=academic_year_id, school_id=school_id)
        except AcademicYear.DoesNotExist:
            return Response(
                {'detail': 'Academic year not found in this school.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # The section decides everything (class, roll bucket, fees). Never pick one
        # for the user: two sections can share a master class, and .first() put
        # Class 2-B admissions into 2-A.
        session_class = None
        if session_class_id:
            session_class = SessionClass.objects.filter(
                id=session_class_id,
                school_id=school_id,
                academic_year_id=academic_year.id,
                is_active=True,
            ).select_related('class_obj').first()
            if not session_class or not session_class.class_obj_id:
                return Response(
                    {'detail': 'Section not found for this academic year, or it is not linked to a class.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            class_obj = session_class.class_obj
        else:
            try:
                class_obj = StudentClass.objects.get(id=class_id, school_id=school_id)
            except StudentClass.DoesNotExist:
                return Response(
                    {'detail': 'Class not found in this school.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            sections = list(SessionClass.objects.filter(
                school_id=school_id,
                academic_year_id=academic_year.id,
                class_obj_id=class_obj.id,
                is_active=True,
            )[:2])
            if len(sections) > 1:
                return Response(
                    {'detail': 'This class has more than one section. Choose a section.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            session_class = sections[0] if sections else None

        section_label = class_obj.name
        if session_class:
            section_label = session_class.display_name
            if session_class.section:
                section_label = f"{section_label} - {session_class.section}"

        monthly_generation_category = None
        annual_generation_category = None
        if generate_fees and 'MONTHLY' in fee_types_to_generate:
            from finance.models import MonthlyFeeCategory
            monthly_generation_category = MonthlyFeeCategory.objects.filter(
                school_id=school_id,
                is_active=True,
            ).first()
            if not monthly_generation_category:
                return Response(
                    {'fee_types': 'Monthly category is required. Create and activate at least one monthly category first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if generate_fees and 'ANNUAL' in fee_types_to_generate:
            from finance.models import AnnualFeeCategory
            annual_generation_category = AnnualFeeCategory.objects.filter(
                school_id=school_id,
                is_active=True,
            ).first()
            if not annual_generation_category:
                return Response(
                    {'fee_types': 'Annual category is required. Create and activate at least one annual category first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        enquiries = AdmissionEnquiry.objects.filter(
            id__in=enquiry_ids,
            school_id=school_id,
            status='CONFIRMED',
        )

        if not enquiries.exists():
            return Response(
                {'detail': 'No confirmed enquiries found with the given IDs.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_students = []
        errors_list = []
        fees_generated_count = 0

        from academic_sessions.roll_allocator_service import RollAllocatorService
        allocator = RollAllocatorService(
            school_id=school_id,
            academic_year_id=academic_year.id,
            class_obj_id=class_obj.id,
            session_class_id=session_class.id if session_class else None,
        )

        for enquiry in enquiries:
            try:
                student = None
                student_fees = []
                roll_number = ''

                for attempt in range(3):
                    try:
                        with transaction.atomic():
                            roll_number = allocator.resolve_roll()

                            student = Student.objects.create(
                                school_id=school_id,
                                class_obj=class_obj,
                                roll_number=roll_number,
                                name=enquiry.name,
                                parent_name=enquiry.father_name,
                                parent_phone=enquiry.mobile,
                                admission_date=timezone.localdate(),
                            )

                            StudentEnrollment.objects.create(
                                school_id=school_id,
                                student=student,
                                academic_year=academic_year,
                                class_obj=class_obj,
                                session_class=session_class,
                                roll_number=roll_number,
                                status='ACTIVE',
                            )

                            enquiry.status = 'CONVERTED'
                            enquiry.converted_student = student
                            enquiry.save(update_fields=['status', 'converted_student', 'updated_at'])

                            AdmissionNote.objects.create(
                                enquiry=enquiry,
                                user=request.user,
                                note=f"Converted to student #{student.id} (Roll: {roll_number}, Class: {section_label})",
                                note_type='STATUS_CHANGE',
                            )

                            # Generate fee records if requested
                            if generate_fees and fee_types_to_generate:
                                from finance.models import FeePayment, resolve_fee_amount
                                current_date = timezone.localdate()

                                for ft in fee_types_to_generate:
                                    m = current_date.month if ft == 'MONTHLY' else 0
                                    y = current_date.year

                                    annual_category_id = annual_generation_category.id if ft == 'ANNUAL' and annual_generation_category else None
                                    monthly_category_id = monthly_generation_category.id if ft == 'MONTHLY' and monthly_generation_category else None

                                    amount = resolve_fee_amount(
                                        student,
                                        ft,
                                        annual_category_id=annual_category_id,
                                        monthly_category_id=monthly_category_id,
                                        academic_year_id=academic_year.id,
                                    )
                                    # No discounts here: a student converted this moment has no discount
                                    # or scholarship assigned yet (they are assigned afterwards).
                                    from finance import optional_fees
                                    generation_category = optional_fees.category_for(ft, annual_category_id, monthly_category_id)
                                    # An enrolled-only category (e.g. Robotics) must never take the
                                    # uncategorised tuition amount below; a new student is not enrolled yet.
                                    if amount is None and ft in ('MONTHLY', 'ANNUAL') and not optional_fees.is_enrolled_only(generation_category):
                                        # Backward compatibility: allow legacy uncategorized structures
                                        # as source amount, but always create categorized fee records.
                                        amount = resolve_fee_amount(student, ft, academic_year_id=academic_year.id)
                                    if amount is not None:
                                        FeePayment.objects.create(
                                            school_id=school_id,
                                            student=student,
                                            fee_type=ft,
                                            annual_category_id=annual_category_id,
                                            monthly_category_id=monthly_category_id,
                                            month=m,
                                            year=y,
                                            amount_due=amount,
                                            amount_paid=0,
                                            academic_year_id=academic_year_id,
                                        )
                                        if ft == 'MONTHLY':
                                            # Kuickpay number on the new student's first voucher.
                                            from finance.kuickpay.bills import issue_after_fee_change
                                            issue_after_fee_change(school_id, student.id, y, m)
                                        fees_generated_count += 1
                                        student_fees.append(ft)
                        break
                    except IntegrityError:
                        if attempt == 2:
                            raise
                        continue

                created_students.append({
                    'enquiry_id': enquiry.id,
                    'student_id': student.id,
                    'name': student.name,
                    'roll_number': roll_number,
                    'fees_generated': student_fees,
                })
            except Exception as e:
                errors_list.append({
                    'enquiry_id': enquiry.id,
                    'name': enquiry.name,
                    'error': str(e),
                })

        fee_msg = f' ({fees_generated_count} fee records created)' if fees_generated_count else ''
        resp_status = status.HTTP_201_CREATED if created_students else status.HTTP_400_BAD_REQUEST
        return Response(
            {
                'detail': f'{len(created_students)} students created successfully.{fee_msg}',
                'converted': created_students,
                'converted_count': len(created_students),
                'fees_generated_count': fees_generated_count,
                'errors': errors_list,
            },
            status=resp_status,
        )


# -- Admission Note ViewSet --

class AdmissionNoteViewSet(ModuleAccessMixin, viewsets.ModelViewSet):
    """CRUD for notes / activity log on an admission enquiry."""
    required_module = 'admissions'
    queryset = AdmissionNote.objects.all()
    serializer_class = AdmissionNoteSerializer
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get_queryset(self):
        queryset = super().get_queryset().select_related('user')
        enquiry_pk = self.kwargs.get('enquiry_pk')
        if enquiry_pk:
            queryset = queryset.filter(enquiry_id=enquiry_pk)

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(enquiry__school_id=school_id)

        return queryset

    def perform_create(self, serializer):
        extra = {'user': self.request.user}
        enquiry_pk = self.kwargs.get('enquiry_pk')
        if enquiry_pk:
            # The URL id used to be trusted as-is, so a note could be attached to another
            # school's enquiry just by guessing its id.
            school_id = _resolve_school_id(self.request)
            if not school_id or not AdmissionEnquiry.objects.filter(
                id=enquiry_pk, school_id=school_id,
            ).exists():
                raise NotFound('Enquiry not found.')
            extra['enquiry_id'] = enquiry_pk
        serializer.save(**extra)


# -- Followups --

class FollowupView(ModuleAccessMixin, APIView):
    """Followup reminders: today's and overdue followups."""
    required_module = 'admissions'
    permission_classes = [IsAuthenticated, IsSchoolAdminOrReadOnly, HasSchoolAccess]

    def get(self, request, followup_type=None):
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'detail': 'No school associated with your account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        base_qs = AdmissionEnquiry.objects.filter(
            school_id=school_id,
        ).exclude(
            status__in=['CONVERTED', 'CANCELLED'],
        )

        today = timezone.localdate()

        if followup_type == 'today':
            queryset = base_qs.filter(next_followup_date=today)
        elif followup_type == 'overdue':
            queryset = base_qs.filter(next_followup_date__lt=today)
        else:
            return Response(
                {'detail': 'Invalid followup type. Use "today" or "overdue".'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = EnquiryListSerializer(queryset, many=True)
        return Response(serializer.data)


class ConversionLikelihoodView(ModuleAccessMixin, APIView):
    """AI Admissions Conversion Likelihood - scores open enquiries by likelihood to convert.

    Admin/principal only, like the web route: it exposes every open enquiry's family details,
    and it used to be readable by any staff role and with the module switched off."""
    required_module = 'admissions'
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get(self, request):
        from .conversion_likelihood_service import ConversionLikelihoodService

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'detail': 'No school context found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        service = ConversionLikelihoodService(school_id)
        result = service.get_scored_enquiries()

        return Response(result)

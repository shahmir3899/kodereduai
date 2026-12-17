"""
Finance serializers for fee structures, payments, expenses, other income, and AI chat.
"""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from core.mixins import ensure_tenant_school_id
from core.permissions import ADMIN_ROLES, _is_data_restricted_user, get_effective_role, has_finance_access
from academic_sessions.roster import current_placement, placement_class_id, placement_label, placement_roll
from .class_resolution import resolve_unambiguous_session_class
from .models import (
    Account, Transfer, FeeStructure, FeePayment, Expense, OtherIncome,
    ExpenseCategory, IncomeCategory, AnnualFeeCategory, MonthlyFeeCategory,
    FinanceAIChatMessage, MonthlyClosing, AccountSnapshot,
    Discount, Scholarship, StudentDiscount, PaymentGatewayConfig, OnlinePayment,
    StudentFeeEnrollment,
)


def _serializer_school_id(serializer_instance):
    """Extract school_id from serializer request context."""
    request = serializer_instance.context.get('request')
    if not request:
        return None
    return ensure_tenant_school_id(request)


BANK_DETAIL_ROLES = ADMIN_ROLES  # plus finance-enabled managers, checked via has_finance_access


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = [
            'id', 'school', 'name', 'account_type',
            'opening_balance', 'is_active', 'staff_visible',
            'bank_name', 'account_title', 'account_number', 'iban',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request and hasattr(request.user, 'is_staff_member') and request.user.is_staff_member:
            fields.pop('staff_visible', None)
        # The title, number and IBAN are for the people who run the books; a teacher or driver who can
        # list accounts must not read them. The bank's name alone is harmless, so it stays.
        if request and get_effective_role(request) not in BANK_DETAIL_ROLES and not has_finance_access(request):
            for hidden in ('account_title', 'account_number', 'iban'):
                fields.pop(hidden, None)
        return fields


class AccountCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = ['id', 'name', 'account_type', 'opening_balance', 'bank_name', 'account_title', 'account_number', 'iban']


class TransferSerializer(serializers.ModelSerializer):
    from_account_name = serializers.CharField(source='from_account.name', read_only=True)
    to_account_name = serializers.CharField(source='to_account.name', read_only=True)
    recorded_by_name = serializers.CharField(source='recorded_by.username', read_only=True, default=None)

    class Meta:
        model = Transfer
        fields = [
            'id', 'school',
            'from_account', 'from_account_name',
            'to_account', 'to_account_name',
            'amount', 'date', 'description',
            'recorded_by', 'recorded_by_name',
            'is_sensitive',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        # Hide is_sensitive from PRINCIPAL + staff roles
        if request and _is_data_restricted_user(request):
            fields.pop('is_sensitive', None)
        return fields


class TransferCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transfer
        fields = ['from_account', 'to_account', 'amount', 'date', 'description', 'is_sensitive']

    def get_fields(self):
        """Plan 2: Only admins can see and set is_sensitive field"""
        fields = super().get_fields()
        request = self.context.get('request')
        if request:
            from core.permissions import get_effective_role, ADMIN_ROLES
            user_role = get_effective_role(request)
            if user_role not in ADMIN_ROLES:
                fields.pop('is_sensitive', None)
        return fields

    def validate(self, attrs):
        instance = getattr(self, 'instance', None)
        from_account = attrs.get('from_account', getattr(instance, 'from_account', None))
        to_account = attrs.get('to_account', getattr(instance, 'to_account', None))
        amount = attrs.get('amount', getattr(instance, 'amount', None))

        if from_account and to_account and from_account == to_account:
            raise serializers.ValidationError("Cannot transfer to the same account.")
        if amount is not None and amount <= 0:
            raise serializers.ValidationError({"amount": "Amount must be positive."})
        return attrs


class FeeStructureSerializer(serializers.ModelSerializer):
    class_name = serializers.CharField(source='class_obj.name', read_only=True, default=None)
    student_name = serializers.CharField(source='student.name', read_only=True, default=None)
    school_name = serializers.CharField(source='school.name', read_only=True)
    academic_year_name = serializers.CharField(source='academic_year.name', read_only=True, default=None)
    fee_type_display = serializers.CharField(source='get_fee_type_display', read_only=True)
    annual_category_name = serializers.CharField(source='annual_category.name', read_only=True, default=None)
    monthly_category_name = serializers.CharField(source='monthly_category.name', read_only=True, default=None)

    class Meta:
        model = FeeStructure
        fields = [
            'id', 'school', 'school_name',
            'class_obj', 'class_name',
            'student', 'student_name',
            'academic_year', 'academic_year_name',
            'fee_type', 'fee_type_display',
            'annual_category', 'annual_category_name',
            'monthly_category', 'monthly_category_name',
            'monthly_amount', 'effective_from', 'effective_to',
            'is_active', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class FeeStructureCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeStructure
        fields = ['class_obj', 'student', 'fee_type', 'annual_category', 'monthly_category', 'monthly_amount', 'effective_from', 'effective_to']

    def validate(self, attrs):
        if not attrs.get('class_obj') and not attrs.get('student'):
            raise serializers.ValidationError("Either class_obj or student must be set.")
        if attrs.get('class_obj') and attrs.get('student'):
            raise serializers.ValidationError(
                "Set either class_obj (for class-level fee) or student (for student-level override), not both."
            )
        return attrs


class BulkFeeStructureItemSerializer(serializers.Serializer):
    class_obj = serializers.IntegerField()
    monthly_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    fee_type = serializers.ChoiceField(
        choices=[('MONTHLY', 'Monthly'), ('ANNUAL', 'Annual')],
        default='MONTHLY',
        required=False,
    )
    annual_category = serializers.IntegerField(required=False, allow_null=True)
    monthly_category = serializers.IntegerField(required=False, allow_null=True)


class BulkFeeStructureSerializer(serializers.Serializer):
    structures = BulkFeeStructureItemSerializer(many=True)
    effective_from = serializers.DateField()
    academic_year = serializers.IntegerField(
        required=False, allow_null=True,
        help_text='Academic year ID. Auto-resolved to current if not provided.',
    )


class BulkStudentFeeStructureItemSerializer(serializers.Serializer):
    student_id = serializers.IntegerField()
    monthly_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    annual_category = serializers.IntegerField(required=False, allow_null=True)
    monthly_category = serializers.IntegerField(required=False, allow_null=True)


class BulkStudentFeeStructureSerializer(serializers.Serializer):
    class_id = serializers.IntegerField()
    fee_type = serializers.ChoiceField(
        choices=[('MONTHLY', 'Monthly'), ('ANNUAL', 'Annual')],
    )
    effective_from = serializers.DateField()
    students = BulkStudentFeeStructureItemSerializer(many=True)

    def validate(self, attrs):
        fee_type = attrs.get('fee_type')
        students = attrs.get('students', [])

        if fee_type == 'ANNUAL':
            missing_rows = [idx + 1 for idx, item in enumerate(students) if not item.get('annual_category')]
            if missing_rows:
                raise serializers.ValidationError({
                    'students': f'Annual category is required for ANNUAL overrides (rows: {missing_rows}).'
                })

        return attrs


class FeePaymentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.name', read_only=True, default='Deleted Student')
    student_roll = serializers.SerializerMethodField()
    # Student lifecycle status (ACTIVE/WITHDRAWN/TRANSFERRED/...) at the time this payment
    # is viewed — lets the frontend split a class's students into "currently enrolled" vs.
    # "left" without a second bucket in the class-wise breakdown (see fee_summary below).
    student_status = serializers.CharField(source='student.status', read_only=True, default='ACTIVE')
    class_name = serializers.SerializerMethodField()
    session_class_id = serializers.SerializerMethodField()
    session_class_name = serializers.SerializerMethodField()
    session_class_section = serializers.SerializerMethodField()
    session_class_label = serializers.SerializerMethodField()
    class_obj_id = serializers.SerializerMethodField()
    collected_by_name = serializers.CharField(source='collected_by.username', read_only=True, default=None)
    account_name = serializers.CharField(source='account.name', read_only=True, default=None)
    academic_year_name = serializers.CharField(source='academic_year.name', read_only=True, default=None)
    fee_type_display = serializers.CharField(source='get_fee_type_display', read_only=True)
    # Money received through Kuickpay on this record (amount, coverage, references), or null.
    kuickpay = serializers.SerializerMethodField()

    def get_kuickpay(self, obj):
        from finance.kuickpay.received import received_summary
        return received_summary(obj)

    # The consumer number a payer quotes at the bank, on the one monthly row it was issued for. Read
    # from a list prefetch only: other callers without it get null rather than a query per row.
    kuickpay_consumer_number = serializers.SerializerMethodField()

    def get_kuickpay_consumer_number(self, obj):
        if obj.fee_type != 'MONTHLY' or not obj.student_id:
            return None
        for bill in getattr(obj.student, 'prefetched_kuickpay_bills', ()):
            if (bill.year, bill.month) == (obj.year, obj.month):
                return bill.consumer_number
        return None

    def _get_active_enrollment(self, obj):
        if not obj.student or not obj.academic_year:
            return None

        prefetched = getattr(obj.student, 'prefetched_enrollments', None)
        if prefetched is not None:
            for enrollment in prefetched:
                if enrollment.academic_year_id == obj.academic_year_id:
                    return enrollment
            return None

        try:
            # Not filtered to is_active=True: a withdrawn student's enrollment must still
            # resolve here so their earlier months' fee records group under their real
            # class instead of a separate fallback bucket. Active enrollments are still
            # preferred via ordering when more than one row exists for the year.
            return obj.student.enrollments.select_related('session_class').filter(
                academic_year_id=obj.academic_year_id,
            ).order_by('-is_active', '-updated_at', '-id').first()
        except Exception:
            return None

    def _get_session_class(self, obj):
        enrollment = self._get_active_enrollment(obj)
        if enrollment and enrollment.session_class:
            return enrollment.session_class

        # No enrollment row (or none linked to a session_class) resolved for this
        # student/year — this happens when the enrollment record was never created
        # for the year at all, not just deactivated (e.g. a student who left before
        # session-class tracking was rolled out for their year). Fall back to the
        # student's master class: if it maps to exactly one active SessionClass for
        # this academic year, that's an unambiguous placement, so use it rather than
        # letting the student fall into a separate "master class" bucket that visually
        # duplicates the class in fee_summary's by_class breakdown. See
        # finance/class_resolution.py for why this only resolves the unambiguous case.
        if not obj.student or not obj.academic_year:
            return None
        if not hasattr(self, '_fallback_session_class_cache'):
            self._fallback_session_class_cache = {}
        class_obj_id = placement_class_id(None, obj.student)
        cache_key = (obj.school_id, obj.academic_year_id, class_obj_id)
        if cache_key not in self._fallback_session_class_cache:
            self._fallback_session_class_cache[cache_key] = resolve_unambiguous_session_class(
                class_obj_id, obj.academic_year_id, obj.school_id,
            )
        return self._fallback_session_class_cache[cache_key]

    def _build_session_class_label(self, session_class):
        if not session_class:
            return None
        if session_class.section:
            return f"{session_class.display_name} - {session_class.section}"
        return session_class.display_name

    def get_student_roll(self, obj):
        """Roll number for the payment's own year; the snapshot is the current one."""
        return placement_roll(self._get_active_enrollment(obj), obj.student)

    def get_class_obj_id(self, obj):
        """Master class for the payment's own year, not the student's current one.

        The fee page filters rows client-side by this id; taking it from the
        Student.class_obj snapshot (e.g. Nursery after promotion) hid every
        2025-26 Playgroup row when that class was selected.
        """
        return placement_class_id(self._get_active_enrollment(obj), obj.student)

    def get_session_class_id(self, obj):
        session_class = self._get_session_class(obj)
        return session_class.id if session_class else None

    def get_session_class_name(self, obj):
        session_class = self._get_session_class(obj)
        return session_class.display_name if session_class else None

    def get_session_class_section(self, obj):
        session_class = self._get_session_class(obj)
        return session_class.section if session_class else None

    def get_session_class_label(self, obj):
        """Get the session-specific class label if available."""
        session_class = self._get_session_class(obj)
        if session_class:
            return self._build_session_class_label(session_class)
        return None

    def get_class_name(self, obj):
        """Prefer session_class_label if available, fall back to master class."""
        session_label = self.get_session_class_label(obj)
        if session_label:
            return session_label
        return placement_label(self._get_active_enrollment(obj), obj.student) or None

    annual_category_name = serializers.CharField(source='annual_category.name', read_only=True, default=None)
    monthly_category_name = serializers.CharField(source='monthly_category.name', read_only=True, default=None)

    class Meta:
        model = FeePayment
        fields = [
            'id', 'school', 'student',
            'student_name', 'student_roll', 'student_status', 'class_name',
            'session_class_id', 'session_class_name', 'session_class_section', 'session_class_label',
            'class_obj_id',
            'academic_year', 'academic_year_name',
            'fee_type', 'fee_type_display',
            'annual_category', 'annual_category_name',
            'monthly_category', 'monthly_category_name',
            'month', 'year', 'previous_balance', 'amount_due', 'amount_paid',
            'discount_amount', 'discount_detail',
            'status', 'payment_date', 'payment_method',
            'receipt_number', 'notes',
            'collected_by', 'collected_by_name',
            'account', 'account_name',
            'kuickpay', 'kuickpay_consumer_number',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'status', 'created_at', 'updated_at']


class FeePaymentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeePayment
        fields = [
            'school', 'student', 'fee_type', 'annual_category', 'monthly_category',
            'month', 'year',
            'academic_year', 'amount_due', 'amount_paid',
            'payment_date', 'payment_method',
            'receipt_number', 'notes',
            'account',
        ]

    def validate(self, attrs):
        fee_type = attrs.get('fee_type', 'MONTHLY')
        month = attrs.get('month')
        annual_category = attrs.get('annual_category')
        monthly_category = attrs.get('monthly_category')

        school_id = _serializer_school_id(self)
        if not school_id:
            school = attrs.get('school')
            if school:
                school_id = school.id

        if fee_type == 'MONTHLY':
            if month is not None and (month < 1 or month > 12):
                raise serializers.ValidationError({'month': 'Month must be between 1 and 12 for monthly fees.'})
            if not monthly_category:
                raise serializers.ValidationError({'monthly_category': 'Monthly category is required for monthly fees.'})
            if annual_category:
                raise serializers.ValidationError({'annual_category': 'Annual category is not allowed for monthly fees.'})
        else:
            # ANNUAL, ADMISSION, BOOKS, FINE use month=0
            if month is not None and month != 0:
                raise serializers.ValidationError({'month': 'Month should be 0 for non-monthly fee types.'})
            if fee_type == 'ANNUAL' and not annual_category:
                raise serializers.ValidationError({'annual_category': 'Annual category is required for annual fees.'})
            if fee_type == 'ANNUAL' and monthly_category:
                raise serializers.ValidationError({'monthly_category': 'Monthly category is not allowed for annual fees.'})

        # Validate category belongs to the same school (multi-tenancy)
        if school_id and annual_category and annual_category.school_id != school_id:
            raise serializers.ValidationError({'annual_category': 'Annual category does not belong to your school.'})
        if school_id and monthly_category and monthly_category.school_id != school_id:
            raise serializers.ValidationError({'monthly_category': 'Monthly category does not belong to your school.'})

        # Validate account belongs to the same school (multi-tenancy)
        account = attrs.get('account')
        if school_id and account:
            if account.school_id and account.school_id != school_id:
                raise serializers.ValidationError({'account': 'Account does not belong to your school.'})

        return attrs


class FeePaymentUpdateSerializer(serializers.ModelSerializer):
    """For recording/updating a payment on an existing FeePayment record."""
    class Meta:
        model = FeePayment
        fields = [
            'amount_due', 'previous_balance', 'amount_paid', 'payment_date', 'payment_method',
            'receipt_number', 'notes', 'account'
        ]

    def validate(self, attrs):
        amount = attrs.get('amount_paid')
        account = attrs.get('account')
        # If amount_paid > 0, require an account (either in payload or already on the record)
        if amount is not None and amount > 0:
            if not account and (not self.instance or not self.instance.account):
                raise serializers.ValidationError({'account': 'Please select account'})

        # Confirmed Kuickpay money on this record can never be edited away (FeePayment.save() also
        # enforces this; checking here gives the API a field-level message).
        if amount is not None and self.instance is not None:
            allocated = self.instance.kuickpay_allocated_total()
            if allocated and amount < allocated:
                raise serializers.ValidationError({
                    'amount_paid': f'Cannot be less than {allocated}, already credited by confirmed Kuickpay payments.'
                })

        # Validate account belongs to the same school (multi-tenancy)
        school_id = _serializer_school_id(self)
        if school_id and account:
            if account.school_id and account.school_id != school_id:
                raise serializers.ValidationError({'account': 'Account does not belong to your school.'})

        return attrs


class GenerateMonthlySerializer(serializers.Serializer):
    month = serializers.IntegerField(min_value=1, max_value=12)
    year = serializers.IntegerField(min_value=2020, max_value=2100)
    class_id = serializers.IntegerField(required=False)
    session_class_id = serializers.IntegerField(required=False)
    academic_year = serializers.IntegerField(required=False)
    conflict_strategy = serializers.ChoiceField(
        choices=['skip', 'update', 'delete_recreate'],
        required=False,
        default='skip',
        help_text='How to handle existing records when regenerated amounts differ.',
    )
    monthly_category_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        required=True,
        help_text='List of MonthlyFeeCategory IDs to generate.',
    )

    def validate_monthly_category_ids(self, value):
        if not value:
            raise serializers.ValidationError('Select at least one monthly category.')
        return list(dict.fromkeys(value))


class GenerateOnetimeFeesSerializer(serializers.Serializer):
    """For generating ADMISSION/ANNUAL/BOOKS fee records for specific students."""
    student_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        required=False,
        help_text='List of student IDs to generate fees for.',
    )
    class_id = serializers.IntegerField(
        required=False,
        help_text='Optional class ID to generate fees for. Omit for all classes.',
    )
    fee_types = serializers.ListField(
        child=serializers.ChoiceField(
            choices=['ADMISSION', 'ANNUAL', 'BOOKS', 'FINE', 'MONTHLY'],
        ),
        min_length=1,
        help_text='Which fee types to generate.',
    )
    year = serializers.IntegerField(min_value=2020, max_value=2100)
    month = serializers.IntegerField(
        min_value=0, max_value=12,
        required=False,
        default=0,
        help_text='Month for monthly fee (1-12). Use 0 for annual/admission/books/fine.',
    )
    academic_year = serializers.IntegerField(
        required=False,
        help_text='Academic year ID. Auto-resolved to current if not provided.',
    )

    def validate(self, attrs):
        student_ids = attrs.get('student_ids') or []
        class_id = attrs.get('class_id')
        fee_types = attrs.get('fee_types') or []

        if student_ids and class_id:
            raise serializers.ValidationError('Provide either student_ids or class_id, not both.')

        if any(ft in ('MONTHLY', 'ANNUAL') for ft in fee_types):
            raise serializers.ValidationError({
                'fee_types': 'MONTHLY and ANNUAL generation require category selection. Use dedicated monthly/annual generation endpoints.'
            })

        return attrs


class GenerateAnnualFeesSerializer(serializers.Serializer):
    """For generating ANNUAL fee records per-class, per-category."""
    class_id = serializers.IntegerField(
        required=False,
        help_text='Optional class ID to generate annual fees for. Omit for all classes.',
    )
    session_class_id = serializers.IntegerField(
        required=False,
        help_text='Optional session class ID to generate annual fees for. Takes precedence over class_id.',
    )
    annual_category_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        help_text='List of AnnualFeeCategory IDs to generate.',
    )
    year = serializers.IntegerField(min_value=2020, max_value=2100)
    academic_year = serializers.IntegerField(
        required=False,
        help_text='Academic year ID. Auto-resolved to current if not provided.',
    )
    conflict_strategy = serializers.ChoiceField(
        choices=['skip', 'update', 'delete_recreate'],
        required=False,
        default='skip',
        help_text='How to handle existing records when regenerated amounts differ.',
    )


class GenerateSingleFeeSerializer(serializers.Serializer):
    """Generate a single fee payment record from fee structure."""

    student = serializers.IntegerField()
    fee_type = serializers.ChoiceField(choices=['MONTHLY', 'ANNUAL'])
    year = serializers.IntegerField(min_value=2020, max_value=2100)
    month = serializers.IntegerField(min_value=0, max_value=12, required=False)
    annual_category = serializers.IntegerField(required=False, allow_null=True)
    monthly_category = serializers.IntegerField(required=False, allow_null=True)
    academic_year = serializers.IntegerField(required=False)
    conflict_strategy = serializers.ChoiceField(
        choices=['skip', 'update', 'delete_recreate'],
        required=False,
        default='skip',
        help_text='How to handle existing records when regenerated amounts differ.',
    )
    amount_paid = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=Decimal('0'))
    payment_date = serializers.DateField(required=False)
    payment_method = serializers.ChoiceField(choices=FeePayment.PaymentMethod.choices, required=False, default='CASH')
    receipt_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    notes = serializers.CharField(required=False, allow_blank=True)
    account = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        fee_type = attrs.get('fee_type')
        month = attrs.get('month')
        annual_category = attrs.get('annual_category')
        monthly_category = attrs.get('monthly_category')
        amount_paid = attrs.get('amount_paid') or Decimal('0')
        account = attrs.get('account')
        payment_date = attrs.get('payment_date')

        if fee_type == 'MONTHLY':
            if month is None or month < 1 or month > 12:
                raise serializers.ValidationError({'month': 'Month must be between 1 and 12 for monthly fees.'})
            if not monthly_category:
                raise serializers.ValidationError({'monthly_category': 'Monthly category is required for monthly fees.'})
            if annual_category:
                raise serializers.ValidationError({'annual_category': 'Annual category is not allowed for monthly fees.'})
        else:
            if month not in (None, 0):
                raise serializers.ValidationError({'month': 'Month should be 0 for annual fees.'})
            if not annual_category:
                raise serializers.ValidationError({'annual_category': 'Annual category is required for annual fees.'})
            if monthly_category:
                raise serializers.ValidationError({'monthly_category': 'Monthly category is not allowed for annual fees.'})

        if amount_paid > 0:
            if not account:
                raise serializers.ValidationError({'account': 'Please select account when recording payment.'})
            if not payment_date:
                raise serializers.ValidationError({'payment_date': 'Payment date is required when recording payment.'})

        return attrs


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ['id', 'name', 'code', 'is_active', 'is_sensitive']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request and _is_data_restricted_user(request):
            fields.pop('is_sensitive', None)
        return fields


class IncomeCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomeCategory
        fields = ['id', 'name', 'code', 'is_active']


class _BillingModeFields(serializers.ModelSerializer):
    """billing_mode / default_amount / enrolled_count, shared by both fee category serializers."""
    enrolled_count = serializers.SerializerMethodField()

    def get_enrolled_count(self, obj):
        if obj.billing_mode != 'ENROLLED':
            return None
        today = timezone.localdate()
        return obj.enrollments.filter(start_date__lte=today).filter(
            Q(end_date__isnull=True) | Q(end_date__gte=today)
        ).values('student_id').distinct().count()

    def validate_default_amount(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Price cannot be negative.')
        return value


class AnnualFeeCategorySerializer(_BillingModeFields):
    class Meta:
        model = AnnualFeeCategory
        fields = ['id', 'name', 'description', 'is_active', 'billing_mode', 'default_amount', 'enrolled_count',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class MonthlyFeeCategorySerializer(_BillingModeFields):
    class Meta:
        model = MonthlyFeeCategory
        fields = ['id', 'name', 'description', 'is_active', 'billing_mode', 'default_amount', 'enrolled_count',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class StudentFeeEnrollmentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.name', read_only=True)
    student_roll = serializers.SerializerMethodField()
    class_label = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    fee_type = serializers.SerializerMethodField()
    is_active = serializers.SerializerMethodField()

    class Meta:
        model = StudentFeeEnrollment
        fields = [
            'id', 'student', 'student_name', 'student_roll', 'class_label',
            'monthly_category', 'annual_category', 'category_name', 'fee_type',
            'academic_year', 'start_date', 'end_date', 'amount', 'notes', 'is_active',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def _placement(self, obj):
        placements = self.context.get('placements') or {}
        return placements.get(obj.student_id)

    def get_class_label(self, obj):
        from academic_sessions.roster import placement_label
        return placement_label(self._placement(obj), obj.student) or ''

    def get_student_roll(self, obj):
        from academic_sessions.roster import placement_roll
        return placement_roll(self._placement(obj), obj.student) or ''

    def get_category_name(self, obj):
        return getattr(obj.category, 'name', '')

    def get_fee_type(self, obj):
        return 'MONTHLY' if obj.monthly_category_id else 'ANNUAL'

    def get_is_active(self, obj):
        today = timezone.localdate()
        return obj.start_date <= today and (obj.end_date is None or obj.end_date >= today)

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': 'End date cannot be before the start date.'})
        amount = attrs.get('amount')
        if amount is not None and amount < 0:
            raise serializers.ValidationError({'amount': 'Price cannot be negative.'})
        if self.instance is None:
            if bool(attrs.get('monthly_category')) == bool(attrs.get('annual_category')):
                raise serializers.ValidationError('Pick exactly one fee category.')
        else:
            # The category and student are what the enrollment is; change them by ending it and enrolling again.
            for field in ('student', 'monthly_category', 'annual_category'):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: 'Cannot be changed. End this enrollment and add a new one.'})
        return attrs


class ExpenseSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.CharField(source='recorded_by.username', read_only=True, default=None)
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)
    account_name = serializers.CharField(source='account.name', read_only=True, default=None)

    class Meta:
        model = Expense
        fields = [
            'id', 'school', 'category', 'category_name',
            'amount', 'date', 'description',
            'recorded_by', 'recorded_by_name',
            'account', 'account_name',
            'is_sensitive',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        # Hide is_sensitive from PRINCIPAL + staff roles
        if request and _is_data_restricted_user(request):
            fields.pop('is_sensitive', None)
        return fields

    def validate(self, attrs):
        # On update, require account
        account = attrs.get('account', getattr(self.instance, 'account', None) if self.instance else None)
        if not account:
            raise serializers.ValidationError({'account': 'Please select account'})
        return attrs


class ExpenseCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = ['school', 'category', 'amount', 'date', 'description', 'account', 'is_sensitive']
        extra_kwargs = {
            'school': {'required': False},
        }

    def get_fields(self):
        """Plan 2: Only admins can see and set is_sensitive field"""
        fields = super().get_fields()
        request = self.context.get('request')
        if request:
            from core.permissions import get_effective_role, ADMIN_ROLES
            user_role = get_effective_role(request)
            if user_role not in ADMIN_ROLES:
                fields.pop('is_sensitive', None)
        return fields

    def validate(self, attrs):
        if not attrs.get('account'):
            raise serializers.ValidationError({'account': 'Please select account'})
        return attrs


class FinanceAIChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinanceAIChatMessage
        fields = ['id', 'role', 'content', 'metadata', 'created_at']
        read_only_fields = ['id', 'created_at']


class OtherIncomeSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.CharField(source='recorded_by.username', read_only=True, default=None)
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)
    account_name = serializers.CharField(source='account.name', read_only=True, default=None)

    class Meta:
        model = OtherIncome
        fields = [
            'id', 'school', 'category', 'category_name',
            'amount', 'date', 'description',
            'recorded_by', 'recorded_by_name',
            'account', 'account_name',
            'is_sensitive',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        # Hide is_sensitive from PRINCIPAL + staff roles
        if request and _is_data_restricted_user(request):
            fields.pop('is_sensitive', None)
        return fields


class OtherIncomeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = OtherIncome
        fields = ['category', 'amount', 'date', 'description', 'account', 'is_sensitive']

    def get_fields(self):
        """Plan 2: Only admins can see and set is_sensitive field"""
        fields = super().get_fields()
        request = self.context.get('request')
        if request:
            from core.permissions import get_effective_role, ADMIN_ROLES
            user_role = get_effective_role(request)
            if user_role not in ADMIN_ROLES:
                fields.pop('is_sensitive', None)
        return fields

    def validate(self, attrs):
        if not attrs.get('account'):
            raise serializers.ValidationError({'account': 'Please select account'})
        return attrs


class FinanceAIChatInputSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=1000)


class CloseMonthSerializer(serializers.Serializer):
    year = serializers.IntegerField(min_value=2020, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class MonthlyClosingSerializer(serializers.ModelSerializer):
    closed_by_name = serializers.CharField(
        source='closed_by.username', read_only=True, default=None
    )

    class Meta:
        model = MonthlyClosing
        fields = [
            'id', 'school', 'year', 'month',
            'closed_by', 'closed_by_name', 'closed_at',
            'notes',
        ]
        read_only_fields = ['id', 'closed_at']


# =============================================================================
# Phase 3: Discount & Scholarship Serializers
# =============================================================================

class _FeeTypeTargets(serializers.ModelSerializer):
    """monthly_categories / annual_categories (which fees a discount or scholarship cuts), shared.

    Written as id lists, read back as ids plus fee_types [{id, name, kind}] for display.
    """
    monthly_categories = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=MonthlyFeeCategory.objects.all(),
    )
    annual_categories = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=AnnualFeeCategory.objects.all(),
    )
    fee_types = serializers.SerializerMethodField()

    def get_fee_types(self, obj):
        return (
            [{'id': c.id, 'name': c.name, 'kind': 'MONTHLY'} for c in obj.monthly_categories.all()]
            + [{'id': c.id, 'name': c.name, 'kind': 'ANNUAL'} for c in obj.annual_categories.all()]
        )

    def _validate_categories(self, attrs):
        school_id = _serializer_school_id(self)
        for field in ('monthly_categories', 'annual_categories'):
            for category in attrs.get(field) or []:
                if school_id and category.school_id != school_id:
                    raise serializers.ValidationError({field: 'Fee category does not belong to your school.'})
        return attrs


class DiscountSerializer(_FeeTypeTargets):
    """Full CRUD serializer for Discount model."""
    discount_type_display = serializers.CharField(
        source='get_discount_type_display', read_only=True
    )
    applies_to_display = serializers.CharField(
        source='get_applies_to_display', read_only=True
    )
    target_class_name = serializers.CharField(
        source='target_class.name', read_only=True, default=None
    )
    academic_year_name = serializers.CharField(
        source='academic_year.name', read_only=True, default=None
    )
    usage_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Discount
        fields = [
            'id', 'school', 'academic_year', 'academic_year_name',
            'name', 'discount_type', 'discount_type_display',
            'value', 'applies_to', 'applies_to_display',
            'target_grade_level',
            'target_class', 'target_class_name',
            'start_date', 'end_date', 'is_active',
            'max_uses', 'stackable', 'usage_count',
            'monthly_categories', 'annual_categories', 'fee_types',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']

    def validate(self, attrs):
        applies_to = attrs.get('applies_to', getattr(self.instance, 'applies_to', 'ALL'))
        if applies_to == 'GRADE_LEVEL' and attrs.get('target_grade_level') is None and getattr(self.instance, 'target_grade_level', None) is None:
            raise serializers.ValidationError(
                {'target_grade_level': 'Target grade level is required when applies_to is GRADE_LEVEL.'}
            )
        if applies_to == 'CLASS' and not attrs.get('target_class') and not getattr(self.instance, 'target_class_id', None):
            raise serializers.ValidationError(
                {'target_class': 'Target class is required when applies_to is CLASS.'}
            )
        discount_type = attrs.get('discount_type', getattr(self.instance, 'discount_type', None))
        value = attrs.get('value', getattr(self.instance, 'value', None))
        if discount_type == 'PERCENTAGE' and value is not None:
            if value < 0 or value > 100:
                raise serializers.ValidationError(
                    {'value': 'Percentage value must be between 0 and 100.'}
                )

        # Validate target_class and academic_year belong to the same school (multi-tenancy)
        school_id = _serializer_school_id(self)
        if school_id:
            target_class = attrs.get('target_class')
            if target_class and target_class.school_id != school_id:
                raise serializers.ValidationError({'target_class': 'Class does not belong to your school.'})
            academic_year = attrs.get('academic_year')
            if academic_year and academic_year.school_id != school_id:
                raise serializers.ValidationError({'academic_year': 'Academic year does not belong to your school.'})

        return self._validate_categories(attrs)


class ScholarshipSerializer(_FeeTypeTargets):
    """Full CRUD serializer for Scholarship model."""
    scholarship_type_display = serializers.CharField(
        source='get_scholarship_type_display', read_only=True
    )
    coverage_display = serializers.CharField(
        source='get_coverage_display', read_only=True
    )
    academic_year_name = serializers.CharField(
        source='academic_year.name', read_only=True, default=None
    )
    recipient_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Scholarship
        fields = [
            'id', 'school', 'academic_year', 'academic_year_name',
            'name', 'description',
            'scholarship_type', 'scholarship_type_display',
            'coverage', 'coverage_display',
            'value', 'max_recipients', 'is_active',
            'recipient_count',
            'monthly_categories', 'annual_categories', 'fee_types',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']

    def validate(self, attrs):
        coverage = attrs.get('coverage', getattr(self.instance, 'coverage', None))
        value = attrs.get('value', getattr(self.instance, 'value', None))
        if coverage == 'PERCENTAGE' and value is not None:
            if value < 0 or value > 100:
                raise serializers.ValidationError(
                    {'value': 'Percentage value must be between 0 and 100.'}
                )
        return self._validate_categories(attrs)


class StudentDiscountSerializer(serializers.ModelSerializer):
    """Read serializer for StudentDiscount with nested names."""
    student_name = serializers.CharField(source='student.name', read_only=True, default='Deleted Student')
    student_roll = serializers.SerializerMethodField()
    class_name = serializers.SerializerMethodField()
    discount_name = serializers.CharField(source='discount.name', read_only=True, default=None)
    scholarship_name = serializers.CharField(source='scholarship.name', read_only=True, default=None)
    academic_year_name = serializers.CharField(source='academic_year.name', read_only=True, default=None)
    approved_by_name = serializers.CharField(source='approved_by.username', read_only=True, default=None)

    class Meta:
        model = StudentDiscount
        fields = [
            'id', 'school',
            'student', 'student_name', 'student_roll', 'class_name',
            'discount', 'discount_name',
            'scholarship', 'scholarship_name',
            'academic_year', 'academic_year_name',
            'approved_by', 'approved_by_name', 'approved_at',
            'is_active', 'notes', 'created_at',
        ]
        read_only_fields = ['id', 'school', 'approved_by', 'approved_at', 'created_at']

    def _placement(self, obj):
        """The student's enrollment in the discount's year, looked up once for a
        whole list (the Student.class_obj snapshot is the current class)."""
        if not hasattr(self, '_placements'):
            from academic_sessions.roster import placements_for

            listing = isinstance(self.parent, serializers.ListSerializer) and self.parent.instance is not None
            instances = list(self.parent.instance) if listing else [obj]
            self._placements = placements_for(
                obj.school_id, ((d.student_id, d.academic_year_id) for d in instances),
            )
        return self._placements.get((obj.student_id, obj.academic_year_id))

    def get_student_roll(self, obj):
        return placement_roll(self._placement(obj), obj.student)

    def get_class_name(self, obj):
        return placement_label(self._placement(obj), obj.student) or None


class StudentDiscountCreateSerializer(serializers.Serializer):
    """Create serializer for assigning a discount or scholarship to a student."""
    student_id = serializers.IntegerField()
    discount_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    scholarship_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    academic_year_id = serializers.IntegerField()
    notes = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if not attrs.get('discount_id') and not attrs.get('scholarship_id'):
            raise serializers.ValidationError(
                'Either discount_id or scholarship_id must be provided.'
            )
        if attrs.get('discount_id') and attrs.get('scholarship_id'):
            raise serializers.ValidationError(
                'Provide either discount_id or scholarship_id, not both.'
            )

        # Validate FKs belong to the same school (multi-tenancy)
        school_id = _serializer_school_id(self)
        if school_id:
            if attrs.get('discount_id'):
                if not Discount.objects.filter(id=attrs['discount_id'], school_id=school_id).exists():
                    raise serializers.ValidationError({'discount_id': 'Discount not found for your school.'})
            if attrs.get('scholarship_id'):
                if not Scholarship.objects.filter(id=attrs['scholarship_id'], school_id=school_id).exists():
                    raise serializers.ValidationError({'scholarship_id': 'Scholarship not found for your school.'})
            from academic_sessions.models import AcademicYear
            if attrs.get('academic_year_id'):
                if not AcademicYear.objects.filter(id=attrs['academic_year_id'], school_id=school_id).exists():
                    raise serializers.ValidationError({'academic_year_id': 'Academic year not found for your school.'})
            from students.models import Student
            if attrs.get('student_id'):
                if not Student.objects.filter(id=attrs['student_id'], school_id=school_id).exists():
                    raise serializers.ValidationError({'student_id': 'Student not found for your school.'})

        return attrs


# =============================================================================
# Phase 3: Payment Gateway Serializers
# =============================================================================

class PaymentGatewayConfigSerializer(serializers.ModelSerializer):
    """Admin serializer for PaymentGatewayConfig. Hides sensitive config on read."""
    gateway_display = serializers.CharField(source='get_gateway_display', read_only=True)

    class Meta:
        model = PaymentGatewayConfig
        fields = [
            'id', 'school', 'gateway', 'gateway_display',
            'is_active', 'is_default', 'config', 'currency',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        # On read (list/retrieve), mask sensitive config keys
        if request and request.method in ('GET', 'HEAD', 'OPTIONS'):
            config = data.get('config', {})
            if isinstance(config, dict):
                masked = {}
                for key, val in config.items():
                    if isinstance(val, str) and len(val) > 4:
                        masked[key] = val[:4] + '****'
                    else:
                        masked[key] = '****'
                data['config'] = masked
        return data


class OnlinePaymentSerializer(serializers.ModelSerializer):
    """Read-only serializer for OnlinePayment."""
    student_name = serializers.CharField(source='student.name', read_only=True, default='Deleted Student')
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    fee_payment_month = serializers.IntegerField(source='fee_payment.month', read_only=True)
    fee_payment_year = serializers.IntegerField(source='fee_payment.year', read_only=True)
    initiated_by_name = serializers.CharField(source='initiated_by.username', read_only=True, default=None)

    class Meta:
        model = OnlinePayment
        fields = [
            'id', 'school',
            'fee_payment', 'fee_payment_month', 'fee_payment_year',
            'student', 'student_name',
            'gateway', 'gateway_order_id', 'gateway_payment_id',
            'amount', 'currency', 'status', 'status_display',
            'initiated_by', 'initiated_by_name',
            'initiated_at', 'completed_at', 'failure_reason',
        ]
        read_only_fields = fields


class OnlinePaymentInitiateSerializer(serializers.Serializer):
    """Serializer for initiating an online payment."""
    fee_payment_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    gateway = serializers.ChoiceField(choices=[
        ('STRIPE', 'Stripe'),
        ('RAZORPAY', 'Razorpay'),
        ('JAZZCASH', 'JazzCash'),
        ('EASYPAISA', 'Easypaisa'),
        ('MANUAL', 'Manual/Offline'),
    ])

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be positive.')
        return value


# =============================================================================
# Phase 3: Fee Breakdown & Sibling Detection Serializers
# =============================================================================

class DiscountAppliedSerializer(serializers.Serializer):
    """Represents a single discount applied in a fee breakdown."""
    id = serializers.IntegerField()
    name = serializers.CharField()
    type = serializers.CharField()  # 'discount' or 'scholarship'
    discount_type = serializers.CharField()  # PERCENTAGE / FIXED / FULL
    value = serializers.DecimalField(max_digits=10, decimal_places=2)
    amount_off = serializers.DecimalField(max_digits=10, decimal_places=2)


class FeeBreakdownSerializer(serializers.Serializer):
    """Computed fee breakdown for a student."""
    student_id = serializers.IntegerField()
    student_name = serializers.CharField()
    class_name = serializers.CharField()
    base_amount = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    discounts_applied = DiscountAppliedSerializer(many=True)
    scholarship_applied = DiscountAppliedSerializer(allow_null=True)
    discount_total = serializers.DecimalField(max_digits=10, decimal_places=2)
    final_amount = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)


class SiblingStudentSerializer(serializers.Serializer):
    """A sibling student detected by matching phone."""
    id = serializers.IntegerField()
    name = serializers.CharField()
    class_name = serializers.CharField()
    roll_number = serializers.CharField()
    parent_phone = serializers.CharField()
    guardian_phone = serializers.CharField()


class SiblingDetectionSerializer(serializers.Serializer):
    """Response serializer for sibling detection."""
    student_id = serializers.IntegerField()
    student_name = serializers.CharField()
    matched_phone = serializers.CharField()
    siblings = SiblingStudentSerializer(many=True)
    sibling_group = serializers.DictField(allow_null=True, required=False)
    pending_suggestions_count = serializers.IntegerField(required=False, default=0)


# =============================================================================
# Sibling Group & Suggestion Serializers
# =============================================================================

class SiblingGroupMemberSerializer(serializers.Serializer):
    """Read-only representation of a sibling group member."""
    id = serializers.IntegerField(source='student.id')
    name = serializers.CharField(source='student.name')
    class_name = serializers.SerializerMethodField()
    roll_number = serializers.SerializerMethodField()
    order_index = serializers.IntegerField()
    has_sibling_discount = serializers.SerializerMethodField()

    def get_class_name(self, obj):
        return placement_label(current_placement(obj.student), obj.student)

    def get_roll_number(self, obj):
        return placement_roll(current_placement(obj.student), obj.student)

    def get_has_sibling_discount(self, obj):
        from finance.models import StudentDiscount
        return StudentDiscount.objects.filter(
            student=obj.student,
            discount__applies_to='SIBLING',
            is_active=True,
        ).exists()


class SiblingGroupSerializer(serializers.Serializer):
    """Read-only serializer for a confirmed sibling group."""
    id = serializers.IntegerField()
    name = serializers.CharField()
    is_active = serializers.BooleanField()
    confirmed_by_name = serializers.SerializerMethodField()
    confirmed_at = serializers.DateTimeField()
    member_count = serializers.SerializerMethodField()
    members = SiblingGroupMemberSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField()

    def get_confirmed_by_name(self, obj):
        return obj.confirmed_by.username if obj.confirmed_by else None

    def get_member_count(self, obj):
        return obj.members.count()


class SiblingSuggestionSerializer(serializers.Serializer):
    """Read-only serializer for sibling suggestions."""
    id = serializers.IntegerField()
    student_a = serializers.IntegerField(source='student_a.id')
    student_a_name = serializers.CharField(source='student_a.name')
    student_a_class = serializers.SerializerMethodField()
    student_a_roll = serializers.CharField(source='student_a.roll_number')
    student_b = serializers.IntegerField(source='student_b.id')
    student_b_name = serializers.CharField(source='student_b.name')
    student_b_class = serializers.SerializerMethodField()
    student_b_roll = serializers.CharField(source='student_b.roll_number')
    confidence_score = serializers.IntegerField()
    match_signals = serializers.JSONField()
    status = serializers.CharField()
    reviewed_by_name = serializers.SerializerMethodField()
    reviewed_at = serializers.DateTimeField()
    sibling_group = serializers.IntegerField(source='sibling_group.id', allow_null=True, default=None)
    created_at = serializers.DateTimeField()

    def get_student_a_class(self, obj):
        return obj.student_a.class_obj.name if obj.student_a.class_obj else ''

    def get_student_b_class(self, obj):
        return obj.student_b.class_obj.name if obj.student_b.class_obj else ''

    def get_reviewed_by_name(self, obj):
        return obj.reviewed_by.username if obj.reviewed_by else None

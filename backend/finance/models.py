from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone


# Bank account numbers and IBANs: letters, digits, spaces and hyphens only (no markup, no symbols).
BANK_REF_VALIDATOR = RegexValidator(r'^[A-Za-z0-9 -]*$', 'Letters, digits, spaces and hyphens only.')


class FeeType(models.TextChoices):
    MONTHLY = 'MONTHLY', 'Monthly'
    ANNUAL = 'ANNUAL', 'Annual'
    # Deprecated: kept for backward compatibility with existing data only.
    # Do not use for new fee structures.
    ADMISSION = 'ADMISSION', 'Admission (Deprecated)'
    BOOKS = 'BOOKS', 'Books (Deprecated)'
    FINE = 'FINE', 'Fine (Deprecated)'


class FeeBillingMode(models.TextChoices):
    """Who a fee category bills: every student (class/student price), or only students enrolled
    in it (electives such as Robotics or Karate, transport for bus users)."""
    ALL = 'ALL', 'All students'
    ENROLLED = 'ENROLLED', 'Enrolled students only'


SUGGESTED_ANNUAL_CATEGORIES = [
    {'name': 'School Fee', 'description': 'Primary annual education fee'},
    {'name': 'Sports & Games', 'description': 'Extra-curricular sports activities'},
    {'name': 'Lab Fee', 'description': 'Science/Computer lab usage'},
    {'name': 'Books & Stationery', 'description': 'Textbooks and study materials'},
    {'name': 'Computer Fee', 'description': 'Computer lab and IT resources'},
    {'name': 'Library Fee', 'description': 'Library membership and resources'},
    {'name': 'Transport', 'description': 'School bus transportation'},
    {'name': 'Uniform & Dress Code', 'description': 'Uniforms and dress code items'},
    {'name': 'Examination Fee', 'description': 'Board exams and test fees'},
]

SUGGESTED_MONTHLY_CATEGORIES = [
    {'name': 'Tuition Fee', 'description': 'Core monthly tuition charge'},
    {'name': 'Transport', 'description': 'Monthly school bus / transport charge'},
    {'name': 'Hostel', 'description': 'Monthly boarding/hostel charge'},
    {'name': 'Canteen', 'description': 'Monthly canteen / meal charge'},
]


class Account(models.Model):
    """
    Represents a cash account, bank account, or person account
    through which money flows in or out.
    """
    class AccountType(models.TextChoices):
        CASH = 'CASH', 'Cash'
        BANK = 'BANK', 'Bank'
        PERSON = 'PERSON', 'Person'

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='accounts',
        help_text="School this account belongs to (null = shared across org)",
    )
    organization = models.ForeignKey(
        'schools.Organization',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='accounts',
        help_text="Organization this account belongs to (for shared accounts)",
    )
    account_owner = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_accounts',
        help_text="User who owns this account (e.g., personal account for a staff member)",
    )
    name = models.CharField(
        max_length=100,
        help_text="e.g. Principal Branch 1, Fund Branch 1, Shah Mir"
    )
    account_type = models.CharField(
        max_length=10,
        choices=AccountType.choices,
        default=AccountType.CASH
    )
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Beginning Balance Forward (BBF)"
    )
    is_active = models.BooleanField(default=True)
    staff_visible = models.BooleanField(
        default=True,
        help_text="Whether staff members can see this account and its transactions"
    )
    # Where the money really sits. Optional bookkeeping text for Bank accounts; nothing reads these
    # to move money. The number and IBAN are hidden from non-finance roles (see AccountSerializer).
    bank_name = models.CharField(max_length=100, blank=True, default='')
    account_title = models.CharField(max_length=100, blank=True, default='')
    account_number = models.CharField(max_length=34, blank=True, default='', validators=[BANK_REF_VALIDATOR])
    iban = models.CharField(max_length=34, blank=True, default='', validators=[BANK_REF_VALIDATOR])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Account'
        verbose_name_plural = 'Accounts'
        indexes = [
            models.Index(fields=['school', 'is_active']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['school', 'name'],
                condition=models.Q(school__isnull=False),
                name='unique_account_name_per_school',
            ),
            models.UniqueConstraint(
                fields=['organization', 'name'],
                condition=models.Q(school__isnull=True),
                name='unique_account_name_per_org',
            ),
        ]

    BANK_DETAIL_FIELDS = ('bank_name', 'account_title', 'account_number', 'iban')

    def save(self, *args, **kwargs):
        # Only a Bank account holds bank details: whatever a client sends for a cash or person
        # account (or what is left when an account is switched away from Bank) is cleared here.
        if self.account_type != self.AccountType.BANK:
            for field in self.BANK_DETAIL_FIELDS:
                setattr(self, field, '')
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = {*update_fields, *self.BANK_DETAIL_FIELDS}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.get_account_type_display()})"


class Transfer(models.Model):
    """
    Records a transfer of money between two accounts.
    """
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='transfers'
    )
    from_account = models.ForeignKey(
        Account,
        on_delete=models.RESTRICT,  # blocks the delete instead of erasing this history (docs/DELETE_SAFEGUARDS_PLAN.md)
        related_name='transfers_out'
    )
    to_account = models.ForeignKey(
        Account,
        on_delete=models.RESTRICT,  # blocks the delete instead of erasing this history (docs/DELETE_SAFEGUARDS_PLAN.md)
        related_name='transfers_in'
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )
    date = models.DateField(
        help_text="Date of the transfer"
    )
    description = models.TextField(
        blank=True,
        help_text="Reason or notes for the transfer"
    )
    recorded_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='recorded_transfers'
    )
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Hide this transfer from staff members"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        verbose_name = 'Transfer'
        verbose_name_plural = 'Transfers'
        indexes = [
            models.Index(fields=['school', 'date']),
        ]

    def save(self, *args, **kwargs):
        """Safeguard 2: reject writes to closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id,
                year=self.date.year,
                month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before modifying transfers."
                )
        
        # Safeguard 3: Audit trail validation - recorded_by is required
        if not self.recorded_by_id:
            raise ValidationError(
                "Audit trail violation: 'recorded_by' user is required for all transfers. "
                "Transfers must be submitted via the API with proper user context."
            )
        
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Block deletion of transfers in closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id, year=self.date.year, month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before deleting transfers."
                )
        super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.from_account.name} -> {self.to_account.name}: {self.amount} ({self.date})"


DEFAULT_EXPENSE_CATEGORIES = [
    ('SALARY', 'Salary'),
    ('RENT', 'Rent'),
    ('UTILITIES', 'Utilities'),
    ('SUPPLIES', 'Supplies'),
    ('MAINTENANCE', 'Maintenance'),
    ('MISC', 'Miscellaneous'),
]

DEFAULT_INCOME_CATEGORIES = [
    ('SALE', 'Sale (Books/Copies/Uniform)'),
    ('DONATION', 'Donation'),
    ('EVENT', 'Event Income'),
    ('MISC', 'Miscellaneous'),
]


class ExpenseCategory(models.Model):
    """Custom expense categories per school."""
    school = models.ForeignKey(
        'schools.School', on_delete=models.CASCADE, related_name='expense_categories',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=30, blank=True, help_text="Short code (e.g. SALARY)")
    is_active = models.BooleanField(default=True)
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Hide this category and its expenses from staff members",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']
        verbose_name = 'Expense Category'
        verbose_name_plural = 'Expense Categories'

    def __str__(self):
        return self.name


class IncomeCategory(models.Model):
    """Custom income categories per school."""
    school = models.ForeignKey(
        'schools.School', on_delete=models.CASCADE, related_name='income_categories',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=30, blank=True, help_text="Short code (e.g. SALE)")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']
        verbose_name = 'Income Category'
        verbose_name_plural = 'Income Categories'

    def __str__(self):
        return self.name


class AnnualFeeCategory(models.Model):
    """Custom annual charge categories per school (e.g. School Fee, Sports, Lab Fee)."""
    school = models.ForeignKey(
        'schools.School', on_delete=models.CASCADE, related_name='annual_fee_categories',
    )
    name = models.CharField(max_length=100, help_text="Display name for this annual charge (e.g. School Fee)")
    description = models.CharField(max_length=255, blank=True, help_text="Optional description")
    billing_mode = models.CharField(
        max_length=10, choices=FeeBillingMode.choices, default=FeeBillingMode.ALL,
        help_text="ALL bills every student; ENROLLED bills only students with a StudentFeeEnrollment",
    )
    # One price for every enrolled student, used when no class or student price is set.
    # Only read for ENROLLED categories: an ALL category keeps needing a class price, so turning
    # this on cannot suddenly bill a whole school.
    default_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']
        verbose_name = 'Annual Fee Category'
        verbose_name_plural = 'Annual Fee Categories'

    def __str__(self):
        return self.name


class MonthlyFeeCategory(models.Model):
    """Custom monthly charge categories per school (e.g. Tuition Fee, Transport, Hostel)."""
    school = models.ForeignKey(
        'schools.School', on_delete=models.CASCADE, related_name='monthly_fee_categories',
    )
    name = models.CharField(max_length=100, help_text="Display name for this monthly charge (e.g. Tuition Fee)")
    description = models.CharField(max_length=255, blank=True, help_text="Optional description")
    billing_mode = models.CharField(
        max_length=10, choices=FeeBillingMode.choices, default=FeeBillingMode.ALL,
        help_text="ALL bills every student; ENROLLED bills only students with a StudentFeeEnrollment",
    )
    # One price for every enrolled student, used when no class or student price is set.
    # Only read for ENROLLED categories: an ALL category keeps needing a class price, so turning
    # this on cannot suddenly bill a whole school.
    default_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']
        verbose_name = 'Monthly Fee Category'
        verbose_name_plural = 'Monthly Fee Categories'

    def __str__(self):
        return self.name


class FeeStructure(models.Model):
    """
    Defines monthly fee amount. Can be set at class level or overridden per student.
    Student-level FeeStructure takes precedence over class-level.

    Deliberately Master-Class-scoped only (no session_class field): fee amounts are
    a billing policy set per grade and apply uniformly to every section of that
    grade. If a school ever needs to charge different sections of the same grade
    different amounts, that's a per-student FeeStructure override, not a schema gap.
    """
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='fee_structures'
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_structures',
        help_text="Academic year this fee structure applies to"
    )
    class_obj = models.ForeignKey(
        'students.Class',
        on_delete=models.CASCADE,
        related_name='fee_structures',
        verbose_name='Class',
        null=True,
        blank=True,
        help_text="Set fee for an entire class (leave student blank)"
    )
    student = models.ForeignKey(
        'students.Student',
        on_delete=models.SET_NULL,
        related_name='fee_structures',
        null=True,
        blank=True,
        help_text="Override fee for a specific student (takes precedence over class fee)"
    )
    fee_type = models.CharField(
        max_length=20,
        choices=FeeType.choices,
        default=FeeType.MONTHLY,
        help_text="Type of fee: monthly recurring or annual"
    )
    annual_category = models.ForeignKey(
        'finance.AnnualFeeCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_structures',
        help_text="Annual charge category (only used when fee_type=ANNUAL)"
    )
    monthly_category = models.ForeignKey(
        'finance.MonthlyFeeCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_structures',
        help_text="Monthly charge category (only used when fee_type=MONTHLY)"
    )
    monthly_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Fee amount (field name kept for backward compat; stores amount for any fee type)"
    )
    effective_from = models.DateField(
        help_text="Date from which this fee structure is effective"
    )
    effective_to = models.DateField(
        null=True,
        blank=True,
        help_text="Date until which this fee is effective (null = indefinite)"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-effective_from']
        verbose_name = 'Fee Structure'
        verbose_name_plural = 'Fee Structures'
        indexes = [
            models.Index(fields=['school', 'class_obj']),
            models.Index(fields=['school', 'student']),
        ]

    def __str__(self):
        target = self.student.name if self.student else (self.class_obj.name if self.class_obj else 'Unknown')
        type_label = self.get_fee_type_display()
        return f"{target} - {self.monthly_amount} ({type_label})"


class StudentFeeEnrollment(models.Model):
    """A student taking an optional (ENROLLED-billed) fee: Robotics, Karate, transport...

    Billing reads these by date: a month is billed when the enrollment overlaps any day of it, so
    joining mid-month is charged the full month (school decision, 2026-11-26). Ending one never
    touches bills already generated.
    """
    school = models.ForeignKey('schools.School', on_delete=models.CASCADE, related_name='fee_enrollments')
    student = models.ForeignKey('students.Student', on_delete=models.CASCADE, related_name='fee_enrollments')
    monthly_category = models.ForeignKey(
        MonthlyFeeCategory, on_delete=models.RESTRICT, null=True, blank=True, related_name='enrollments',
    )
    annual_category = models.ForeignKey(
        AnnualFeeCategory, on_delete=models.RESTRICT, null=True, blank=True, related_name='enrollments',
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='fee_enrollments',
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True, help_text="Last day enrolled; blank = still enrolled")
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Price for this student only; blank = student/class price, then the category price",
    )
    notes = models.CharField(max_length=200, blank=True, default='')
    created_by = models.ForeignKey('users.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date', '-id']
        indexes = [
            models.Index(fields=['school', 'monthly_category'], name='feeenr_school_monthly_idx'),
            models.Index(fields=['school', 'annual_category'], name='feeenr_school_annual_idx'),
            models.Index(fields=['school', 'student'], name='feeenr_school_student_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(monthly_category__isnull=False, annual_category__isnull=True)
                    | Q(monthly_category__isnull=True, annual_category__isnull=False)
                ),
                name='feeenr_exactly_one_category',
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F('start_date')),
                name='feeenr_end_after_start',
            ),
        ]

    @property
    def category(self):
        return self.monthly_category or self.annual_category

    def __str__(self):
        return f"{self.student_id} - {self.category} from {self.start_date}"


def resolve_fee_amount(student, fee_type='MONTHLY', annual_category_id=None, monthly_category_id=None,
                       academic_year_id=None, year=None, month=None):
    """
    Resolve the fee for a student by fee_type (and optionally annual_category or monthly_category).
    Priority: student-level FeeStructure > class-level FeeStructure.
    Returns Decimal amount or None if no fee structure found.

    Enrolled-only categories (finance.optional_fees): None unless the student is enrolled during
    the billing period (year/month, default this month); then enrollment price > student >
    class > category default price.

    The class is the student's class in `academic_year_id` (default: current
    year) from their enrollment. Pricing by the Student.class_obj snapshot
    charged a promoted student's past-year fee at their new class's price.
    """
    from datetime import date
    from academic_sessions.roster import class_id_for_year
    today = timezone.localdate()

    school_id = student.school_id
    class_obj_id = class_id_for_year(student, academic_year_id)

    from . import optional_fees
    category = optional_fees.category_for(fee_type, annual_category_id, monthly_category_id)
    enrolled_only = optional_fees.is_enrolled_only(category)
    if enrolled_only:
        if fee_type == 'MONTHLY' and not month:
            year, month = today.year, today.month
        first_day, last_day = optional_fees.billing_period(
            fee_type, year or today.year, month if fee_type == 'MONTHLY' else None, academic_year_id,
        )
        enrollment = optional_fees.enrollments_in_period(
            school_id, category, first_day, last_day, student_ids=[student.pk],
        ).get(student.pk)
        if enrollment is None:
            return None
        if enrollment.amount is not None:
            return enrollment.amount

    extra_filters = {}
    if fee_type == 'ANNUAL' and annual_category_id:
        extra_filters['annual_category_id'] = annual_category_id
    elif fee_type == 'MONTHLY' and monthly_category_id:
        extra_filters['monthly_category_id'] = monthly_category_id

    # Try student-level first
    student_fee = FeeStructure.objects.filter(
        school_id=school_id,
        student_id=student.pk,
        fee_type=fee_type,
        is_active=True,
        effective_from__lte=today,
        **extra_filters,
    ).filter(
        models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=today)
    ).order_by('-effective_from').first()

    if student_fee:
        return student_fee.monthly_amount

    # Fall back to class-level
    class_fee = FeeStructure.objects.filter(
        school_id=school_id,
        class_obj_id=class_obj_id,
        student__isnull=True,
        fee_type=fee_type,
        is_active=True,
        effective_from__lte=today,
        **extra_filters,
    ).filter(
        models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=today)
    ).order_by('-effective_from').first()

    if class_fee:
        return class_fee.monthly_amount

    if enrolled_only:
        return category.default_amount
    return None


class FeePayment(models.Model):
    """
    Records a fee payment for a specific student and month.
    """
    class PaymentStatus(models.TextChoices):
        PAID = 'PAID', 'Paid'
        PARTIAL = 'PARTIAL', 'Partial'
        UNPAID = 'UNPAID', 'Unpaid'
        ADVANCE = 'ADVANCE', 'Advance'

    class PaymentMethod(models.TextChoices):
        CASH = 'CASH', 'Cash'
        BANK_TRANSFER = 'BANK_TRANSFER', 'Bank Transfer'
        ONLINE = 'ONLINE', 'Online Payment'
        OTHER = 'OTHER', 'Other'

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='fee_payments'
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_payments',
        help_text="Academic year this payment belongs to"
    )
    student = models.ForeignKey(
        'students.Student',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_payments'
    )
    fee_type = models.CharField(
        max_length=20,
        choices=FeeType.choices,
        default=FeeType.MONTHLY,
        help_text="Type of fee this payment record belongs to"
    )
    annual_category = models.ForeignKey(
        'finance.AnnualFeeCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_payments',
        help_text="Annual charge category (only used when fee_type=ANNUAL)"
    )
    monthly_category = models.ForeignKey(
        'finance.MonthlyFeeCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_payments',
        help_text="Monthly charge category (only used when fee_type=MONTHLY)"
    )
    month = models.IntegerField(help_text="Month number (1-12 for monthly, 0 for annual/admission/books/fine)")
    year = models.IntegerField(help_text="Year (e.g. 2026)")
    amount_due = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Total amount due for this month"
    )
    previous_balance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Carried-forward balance from previous month"
    )
    # Discount taken off this row's own charge, already subtracted: base_monthly_fee (monthly) or
    # amount_due (annual) is what is charged after it. Kept as a separate figure only so bills and
    # vouchers can show "fee, less discount"; the carry-forward ledger never reads it.
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_detail = models.JSONField(default=list, blank=True, help_text="[{name, kind, amount}] applied")
    base_monthly_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Original monthly fee from fee structure. Helps reconstruct amount_due when overridden."
    )
    amount_paid = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Amount actually paid"
    )
    status = models.CharField(
        max_length=10,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID
    )
    payment_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when payment was received"
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH
    )
    receipt_number = models.CharField(
        max_length=50,
        blank=True,
        help_text="Manual receipt number for reference"
    )
    notes = models.TextField(
        blank=True,
        help_text="Any notes about this payment"
    )
    collected_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_collections'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fee_payments',
        help_text="Account that received this payment"
    )
    # Branch transfers: the balance moves from one school's books to another's.
    # handed_over_to_exit is set on the SOURCE row (it still shows what was billed and
    # paid, but its balance is no longer owed here); carried_from_exit is set on the
    # DESTINATION row that took the balance over (never regenerated or overwritten).
    handed_over_to_exit = models.ForeignKey(
        'student_exits.StudentExit', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='handed_over_fee_rows',
    )
    carried_from_exit = models.ForeignKey(
        'student_exits.StudentExit', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='carried_fee_rows',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'student', 'month', 'year', 'fee_type', 'annual_category', 'monthly_category')
        ordering = ['-year', '-month', 'student__class_obj', 'student__roll_number']
        verbose_name = 'Fee Payment'
        verbose_name_plural = 'Fee Payments'
        indexes = [
            models.Index(fields=['school', 'year', 'month']),
            models.Index(fields=['school', 'status']),
            models.Index(fields=['school', 'fee_type']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['school', 'student', 'year', 'month', 'monthly_category'],
                condition=Q(fee_type='MONTHLY'),
                name='uniq_monthly_fee_per_student_period_category',
            ),
            models.UniqueConstraint(
                fields=['school', 'student', 'year', 'annual_category'],
                condition=Q(fee_type='ANNUAL'),
                name='uniq_annual_fee_per_student_year_category',
            ),
            # The deprecated one-off types have no category, and unique_together never matches NULL
            # categories, so a second identical Admission/Books/Fine row slipped in (2026-11-27).
            models.UniqueConstraint(
                fields=['school', 'student', 'year', 'month', 'fee_type'],
                condition=Q(fee_type__in=['ADMISSION', 'BOOKS', 'FINE']),
                name='uniq_oneoff_fee_per_student_period_type',
            ),
        ]

    def __str__(self):
        type_label = self.get_fee_type_display() if self.fee_type != 'MONTHLY' else ''
        prefix = f"[{type_label}] " if type_label else ''
        student_name = self.student.name if self.student else 'Deleted Student'
        return f"{prefix}{student_name} - {self.month}/{self.year}: {self.get_status_display()}"

    def compute_status(self):
        """Derive PAID/PARTIAL/UNPAID/ADVANCE from amount_due/amount_paid, clearing
        payment metadata when the result is UNPAID.

        Single source of truth for this rule -- save() calls it below, and the
        bulk fee-generation task (finance.tasks) also calls it directly before
        a bulk_update(), which bypasses save() entirely. Don't let that task
        re-derive its own copy of this logic.
        """
        if self.amount_due == 0 and self.amount_paid == 0:
            self.status = self.PaymentStatus.PAID
        elif self.amount_due <= 0:
            # Covered by advance from previous month
            self.status = self.PaymentStatus.ADVANCE
        elif self.amount_paid >= self.amount_due:
            self.status = self.PaymentStatus.PAID
        elif self.amount_paid > 0:
            self.status = self.PaymentStatus.PARTIAL
        else:
            self.status = self.PaymentStatus.UNPAID

        # Clear payment metadata when fee becomes UNPAID
        if self.status == self.PaymentStatus.UNPAID:
            self.payment_date = None
            self.account = None
            self.receipt_number = ''

    def save(self, *args, **kwargs):
        """Validate payment fields, check period locks, then auto-compute status."""
        # --- Safeguard 1: enforce payment_date + account when money received ---
        if self.amount_paid and self.amount_paid > 0:
            missing = []
            if not self.payment_date:
                missing.append('payment_date')
            if not self.account_id:
                missing.append('account')
            if missing:
                raise ValidationError(
                    f"Cannot record payment without: {', '.join(missing)}. "
                    f"amount_paid={self.amount_paid} requires both payment_date and account."
                )

        # --- Safeguard 3: confirmed Kuickpay money cannot be written away ---
        # An edit that lowers amount_paid below what Kuickpay already credited to this row would
        # silently erase real money. Only rows that already exist can hold allocations.
        if self.pk:
            allocated = self.kuickpay_allocated_total()
            if allocated and (self.amount_paid or 0) < allocated:
                raise ValidationError(
                    f"amount_paid cannot be less than the {allocated} already credited to this record "
                    f"by confirmed Kuickpay payments."
                )

        # --- Safeguard 2: reject writes to closed periods ---
        # Only check period lock for MONTHLY fees (month 1-12).
        # ANNUAL/ADMISSION/BOOKS/FINE use month=0 and are not tied to a calendar month.
        if self.month >= 1 and self.month <= 12:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id,
                year=self.year,
                month=self.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.year}/{self.month:02d} is closed. "
                    f"Reopen it before modifying fee records."
                )

        self.compute_status()

        super().save(*args, **kwargs)

    def kuickpay_allocated_total(self):
        """Sum of confirmed Kuickpay allocations credited to this row (one indexed query)."""
        return KuickpayPaymentAllocation.objects.filter(
            fee_payment_id=self.pk,
        ).aggregate(t=Sum('amount'))['t'] or 0

    def delete(self, *args, **kwargs):
        """Block deletion of fee records in closed periods (monthly only), and of records that
        hold confirmed Kuickpay payments."""
        if self.pk and self.kuickpay_allocated_total():
            raise ValidationError(
                "This fee record holds confirmed Kuickpay payments and cannot be deleted."
            )
        if self.month >= 1 and self.month <= 12:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id, year=self.year, month=self.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.year}/{self.month:02d} is closed. "
                    f"Reopen it before deleting fee records."
                )
        super().delete(*args, **kwargs)


class Expense(models.Model):
    """
    Tracks school expenses with simple category-based classification.
    """
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='expenses'
    )
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name='expenses',
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )
    date = models.DateField(
        help_text="Date the expense was incurred"
    )
    description = models.TextField(
        blank=True,
        help_text="Description of the expense"
    )
    recorded_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='recorded_expenses'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='expenses',
        help_text="Account from which this expense was paid"
    )
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Hide this expense from staff members"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        verbose_name = 'Expense'
        verbose_name_plural = 'Expenses'
        indexes = [
            models.Index(fields=['school', 'date']),
        ]

    def save(self, *args, **kwargs):
        """Safeguard 2: reject writes to closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id,
                year=self.date.year,
                month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before modifying expenses."
                )
        
        # Safeguard 3: Audit trail validation - recorded_by is required
        if not self.recorded_by_id:
            raise ValidationError(
                "Audit trail violation: 'recorded_by' user is required for all expenses. "
                "Expenses must be submitted via the API with proper user context."
            )
        
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Block deletion of expenses in closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id, year=self.date.year, month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before deleting expenses."
                )
        super().delete(*args, **kwargs)

    def __str__(self):
        cat_name = self.category.name if self.category else 'Uncategorized'
        return f"{cat_name} - {self.amount} ({self.date})"


class FinanceAIChatMessage(models.Model):
    """
    Stores chat messages between users and the Finance AI assistant.
    """
    class Role(models.TextChoices):
        USER = 'user', 'User'
        ASSISTANT = 'assistant', 'Assistant'

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='finance_chat_messages'
    )
    user = models.ForeignKey(
        'users.User',
        on_delete=models.CASCADE,
        related_name='finance_chat_messages'
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField()
    metadata = models.JSONField(
        null=True,
        blank=True,
        help_text="Optional metadata: query data used, tokens, etc."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Finance AI Chat Message'
        verbose_name_plural = 'Finance AI Chat Messages'
        indexes = [
            models.Index(fields=['school', 'user', 'created_at']),
        ]

    def __str__(self):
        return f"{self.user.username} [{self.role}]: {self.content[:50]}"


class OtherIncome(models.Model):
    """
    Tracks non-student-linked income (book sales, donations, events, etc.).
    """
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='other_incomes'
    )
    category = models.ForeignKey(
        IncomeCategory,
        on_delete=models.PROTECT,
        related_name='incomes',
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )
    date = models.DateField(
        help_text="Date the income was received"
    )
    description = models.TextField(
        blank=True,
        help_text="Description of the income"
    )
    recorded_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='recorded_other_incomes'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='other_incomes',
        help_text="Account that received this income"
    )
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Hide this income from staff members"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        verbose_name = 'Other Income'
        verbose_name_plural = 'Other Incomes'
        indexes = [
            models.Index(fields=['school', 'date']),
        ]

    def save(self, *args, **kwargs):
        """Safeguard 2: reject writes to closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id,
                year=self.date.year,
                month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before modifying income records."
                )
        
        # Safeguard 3: Audit trail validation - recorded_by is required
        if not self.recorded_by_id:
            raise ValidationError(
                "Audit trail violation: 'recorded_by' user is required for all income records. "
                "Income records must be submitted via the API with proper user context."
            )
        
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Block deletion of income records in closed periods."""
        if self.date:
            is_locked = MonthlyClosing.objects.filter(
                school_id=self.school_id, year=self.date.year, month=self.date.month,
            ).exists()
            if is_locked:
                raise ValidationError(
                    f"Period {self.date.year}/{self.date.month:02d} is closed. "
                    f"Reopen it before deleting income records."
                )
        super().delete(*args, **kwargs)

    def __str__(self):
        cat_name = self.category.name if self.category else 'Uncategorized'
        return f"{cat_name} - {self.amount} ({self.date})"


class MonthlyClosing(models.Model):
    """
    Represents the closing of a calendar month for a school.
    Creates AccountSnapshot records with pre-computed balances so that
    future balance queries only need to sum transactions after the snapshot.
    """
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='monthly_closings',
    )
    year = models.IntegerField(help_text="Calendar year, e.g. 2026")
    month = models.IntegerField(help_text="Calendar month (1-12)")
    closed_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='closed_months',
    )
    closed_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        unique_together = ('school', 'year', 'month')
        ordering = ['-year', '-month']
        verbose_name = 'Monthly Closing'
        verbose_name_plural = 'Monthly Closings'

    def __str__(self):
        return f"{self.school} - {self.year}/{self.month:02d}"


class AccountSnapshot(models.Model):
    """
    Per-account balance snapshot at the end of a closed month.
    closing_balance is the net balance as of the last day of the month.
    """
    closing = models.ForeignKey(
        MonthlyClosing,
        on_delete=models.CASCADE,
        related_name='snapshots',
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name='snapshots',
    )
    closing_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Net balance as of last day of the closed month",
    )
    opening_balance_used = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="BBF used to compute this snapshot",
    )
    receipts = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payments = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transfers_in = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transfers_out = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('closing', 'account')
        ordering = ['account__name']
        verbose_name = 'Account Snapshot'
        verbose_name_plural = 'Account Snapshots'

    def __str__(self):
        return f"{self.account.name} @ {self.closing.year}/{self.closing.month:02d}: {self.closing_balance}"


# =============================================================================
# Phase 3: Discount & Scholarship Models
# =============================================================================

class Discount(models.Model):
    """Defines a discount rule that can be applied to fee structures."""
    DISCOUNT_TYPE_CHOICES = [
        ('PERCENTAGE', 'Percentage'),
        ('FIXED', 'Fixed Amount'),
    ]
    APPLIES_TO_CHOICES = [
        ('ALL', 'All Students'),
        ('GRADE_LEVEL', 'All classes at a grade level'),
        ('CLASS', 'Specific Class'),
        ('STUDENT', 'Individual Student'),
        ('SIBLING', 'Siblings (auto-detect)'),
    ]

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='discounts',
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='discounts',
    )
    name = models.CharField(max_length=100)
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPE_CHOICES)
    value = models.DecimalField(max_digits=10, decimal_places=2)
    applies_to = models.CharField(max_length=20, choices=APPLIES_TO_CHOICES, default='ALL')
    target_grade_level = models.IntegerField(
        null=True,
        blank=True,
        help_text="Grade level to apply discount to (when applies_to=GRADE_LEVEL)",
    )
    target_class = models.ForeignKey(
        'students.Class',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='discounts',
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    max_uses = models.IntegerField(null=True, blank=True)
    stackable = models.BooleanField(default=False)
    # Which fees this cuts (decision 2026-11-26: discounts are per fee type, any monthly or annual
    # category, optional fees included). None picked = it cuts nothing: discounts made before this
    # change never reduced a bill, so they stay inert until a school picks their fees.
    monthly_categories = models.ManyToManyField(
        'finance.MonthlyFeeCategory', blank=True, related_name='%(class)s_set',
    )
    annual_categories = models.ManyToManyField(
        'finance.AnnualFeeCategory', blank=True, related_name='%(class)s_set',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Discount'
        verbose_name_plural = 'Discounts'
        indexes = [models.Index(fields=['school', 'is_active'])]

    def __str__(self):
        return f"{self.name} ({self.get_discount_type_display()}: {self.value})"


class Scholarship(models.Model):
    """Named scholarship programs with eligibility criteria."""
    TYPE_CHOICES = [
        ('MERIT', 'Merit-Based'),
        ('NEED', 'Need-Based'),
        ('SPORTS', 'Sports'),
        ('STAFF_CHILD', 'Staff Child'),
        ('OTHER', 'Other'),
    ]
    COVERAGE_CHOICES = [
        ('FULL', 'Full Fee Waiver'),
        ('PERCENTAGE', 'Percentage Off'),
        ('FIXED', 'Fixed Amount Off'),
    ]

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='scholarships',
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='scholarships',
    )
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default='')
    scholarship_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    coverage = models.CharField(max_length=20, choices=COVERAGE_CHOICES)
    value = models.DecimalField(max_digits=10, decimal_places=2)
    max_recipients = models.IntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    # Which fees this cuts (decision 2026-11-26: discounts are per fee type, any monthly or annual
    # category, optional fees included). None picked = it cuts nothing: discounts made before this
    # change never reduced a bill, so they stay inert until a school picks their fees.
    monthly_categories = models.ManyToManyField(
        'finance.MonthlyFeeCategory', blank=True, related_name='%(class)s_set',
    )
    annual_categories = models.ManyToManyField(
        'finance.AnnualFeeCategory', blank=True, related_name='%(class)s_set',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Scholarship'
        verbose_name_plural = 'Scholarships'
        indexes = [models.Index(fields=['school', 'is_active'])]

    def __str__(self):
        return f"{self.name} ({self.get_scholarship_type_display()})"


class StudentDiscount(models.Model):
    """Tracks which discounts/scholarships are applied to which students."""
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
    )
    student = models.ForeignKey(
        'students.Student',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='student_discounts',
    )
    discount = models.ForeignKey(
        Discount,
        null=True,
        blank=True,
        on_delete=models.RESTRICT,  # blocks the delete instead of erasing this history (docs/DELETE_SAFEGUARDS_PLAN.md)
        related_name='student_assignments',
    )
    scholarship = models.ForeignKey(
        Scholarship,
        null=True,
        blank=True,
        on_delete=models.RESTRICT,  # blocks the delete instead of erasing this history (docs/DELETE_SAFEGUARDS_PLAN.md)
        related_name='student_assignments',
    )
    academic_year = models.ForeignKey(
        'academic_sessions.AcademicYear',
        on_delete=models.RESTRICT,  # blocks the delete instead of erasing this history (docs/DELETE_SAFEGUARDS_PLAN.md)
    )
    approved_by = models.ForeignKey(
        'users.User',
        null=True,
        on_delete=models.SET_NULL,
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Student Discount'
        verbose_name_plural = 'Student Discounts'
        indexes = [
            models.Index(fields=['school', 'student', 'academic_year']),
        ]

    def __str__(self):
        target = self.discount.name if self.discount else (self.scholarship.name if self.scholarship else 'N/A')
        student_name = self.student.name if self.student else 'Deleted Student'
        return f"{student_name} - {target}"


# =============================================================================
# Phase 3b: Sibling Detection & Grouping Models
# =============================================================================

class SiblingGroup(models.Model):
    """A confirmed group of sibling students within a school."""
    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='sibling_groups',
    )
    name = models.CharField(
        max_length=200,
        blank=True,
        default='',
        help_text="Auto-generated label, e.g. 'Khan Family (3 siblings)'",
    )
    confirmed_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Sibling Group'
        verbose_name_plural = 'Sibling Groups'
        indexes = [
            models.Index(fields=['school', 'is_active']),
        ]

    def __str__(self):
        return self.name or f"Sibling Group #{self.id}"


class SiblingGroupMember(models.Model):
    """Links a student to a sibling group. order_index determines discount priority."""
    group = models.ForeignKey(
        SiblingGroup,
        on_delete=models.CASCADE,
        related_name='members',
    )
    student = models.OneToOneField(
        'students.Student',
        on_delete=models.CASCADE,
        related_name='sibling_membership',
    )
    order_index = models.PositiveIntegerField(
        default=0,
        help_text="0 = eldest/first enrolled (pays full), 1+ = gets sibling discount",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order_index']
        unique_together = ('group', 'student')
        verbose_name = 'Sibling Group Member'
        verbose_name_plural = 'Sibling Group Members'
        indexes = [
            models.Index(fields=['student']),
        ]

    def __str__(self):
        return f"{self.student.name} in {self.group} (order={self.order_index})"


class SiblingSuggestion(models.Model):
    """Pending sibling detection for admin review."""
    STATUS_CHOICES = [
        ('PENDING', 'Pending Review'),
        ('CONFIRMED', 'Confirmed'),
        ('REJECTED', 'Rejected'),
        ('DISMISSED', 'Dismissed'),
    ]

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='sibling_suggestions',
    )
    student_a = models.ForeignKey(
        'students.Student',
        on_delete=models.CASCADE,
        related_name='sibling_suggestions_as_a',
    )
    student_b = models.ForeignKey(
        'students.Student',
        on_delete=models.CASCADE,
        related_name='sibling_suggestions_as_b',
    )
    confidence_score = models.IntegerField(
        help_text="Computed match score (0-100)",
    )
    match_signals = models.JSONField(
        default=dict,
        help_text="Which signals matched: {'parent_phone': true, 'parent_name': true, ...}",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING',
    )
    reviewed_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_sibling_suggestions',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    sibling_group = models.ForeignKey(
        SiblingGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Set when suggestion is confirmed and group is created/joined",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-confidence_score', '-created_at']
        verbose_name = 'Sibling Suggestion'
        verbose_name_plural = 'Sibling Suggestions'
        indexes = [
            models.Index(fields=['school', 'status']),
            models.Index(fields=['student_a']),
            models.Index(fields=['student_b']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['school', 'student_a', 'student_b'],
                condition=models.Q(status='PENDING'),
                name='unique_pending_suggestion_pair',
            ),
        ]

    def __str__(self):
        return f"Suggestion: {self.student_a.name} <-> {self.student_b.name} ({self.confidence_score}%)"


# =============================================================================
# Phase 3: Payment Gateway Models
# =============================================================================

class PaymentGatewayConfig(models.Model):
    """Per-school payment gateway configuration."""
    GATEWAY_CHOICES = [
        ('STRIPE', 'Stripe'),
        ('RAZORPAY', 'Razorpay'),
        ('JAZZCASH', 'JazzCash'),
        ('EASYPAISA', 'Easypaisa'),
        ('MANUAL', 'Manual/Offline'),
    ]

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='payment_gateways',
    )
    gateway = models.CharField(max_length=20, choices=GATEWAY_CHOICES)
    is_active = models.BooleanField(default=False)
    is_default = models.BooleanField(default=False)
    config = models.JSONField(
        default=dict,
        help_text='Gateway-specific config: api_key, secret, webhook_secret',
    )
    currency = models.CharField(max_length=3, default='PKR')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'gateway')
        verbose_name = 'Payment Gateway Config'
        verbose_name_plural = 'Payment Gateway Configs'

    def __str__(self):
        return f"{self.school.name} - {self.get_gateway_display()}"


class OnlinePayment(models.Model):
    """Tracks individual online payment transactions."""
    STATUS_CHOICES = [
        ('INITIATED', 'Initiated'),
        ('PENDING', 'Pending'),
        ('SUCCESS', 'Success'),
        ('FAILED', 'Failed'),
        ('REFUNDED', 'Refunded'),
        ('EXPIRED', 'Expired'),
    ]

    school = models.ForeignKey(
        'schools.School',
        on_delete=models.CASCADE,
        related_name='online_payments',
    )
    fee_payment = models.ForeignKey(
        FeePayment,
        on_delete=models.CASCADE,
        related_name='online_payments',
    )
    student = models.ForeignKey(
        'students.Student',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='online_payments',
    )
    gateway = models.CharField(max_length=20)
    gateway_order_id = models.CharField(max_length=100, unique=True)
    gateway_payment_id = models.CharField(max_length=100, blank=True, default='')
    gateway_signature = models.CharField(max_length=255, blank=True, default='')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='PKR')
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='INITIATED',
    )
    gateway_response = models.JSONField(default=dict)
    initiated_by = models.ForeignKey(
        'users.User',
        null=True,
        on_delete=models.SET_NULL,
    )
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-initiated_at']
        verbose_name = 'Online Payment'
        verbose_name_plural = 'Online Payments'
        indexes = [
            models.Index(fields=['school', 'status']),
            models.Index(fields=['gateway_order_id']),
            models.Index(fields=['student', 'status']),
        ]

    def __str__(self):
        student_name = self.student.name if self.student else 'Deleted Student'
        return f"{student_name} - {self.amount} {self.currency} ({self.get_status_display()})"


# =============================================================================
# Kuickpay (End-to-End) integration — additive models.
#
# FeePayment stays the only fee-liability ledger. These models hold the payable
# reference (consumer number), the durable payment records and the audit trail;
# none of them stores a balance of its own. See docs/KUICKPAY_TECHNICAL_ASSESSMENT.md §10.
#
# PROTECT is deliberate on every audit-bearing reference: a bill, callback or allocation
# must never disappear because a student, school or fee row was deleted.
# =============================================================================

_DIGITS_ONLY = RegexValidator(r'^[0-9]+$', 'Digits only.')


class KuickpayBiller(models.Model):
    """Biller identity as Kuickpay knows it. Says nothing about where funds settle."""

    class Mode(models.TextChoices):
        UAT = 'UAT', 'UAT'
        PROD = 'PROD', 'Production'

    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=5, validators=[_DIGITS_ONLY])
    institution_id = models.CharField(max_length=32, blank=True, default='')
    # Null until Kuickpay confirms the maximum length (assessment K-1).
    consumer_number_length = models.PositiveSmallIntegerField(null=True, blank=True)
    check_digit_scheme = models.CharField(max_length=20, default='NONE')
    mode = models.CharField(max_length=4, choices=Mode.choices, default=Mode.UAT)
    # Suffix of the environment variables holding this biller's credentials. Never a secret itself.
    credentials_key = models.CharField(max_length=50, blank=True, default='')
    is_enabled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['prefix', 'mode']
        constraints = [
            models.UniqueConstraint(fields=['prefix', 'mode'], name='uniq_kuickpay_biller_prefix_mode'),
        ]

    def __str__(self):
        return f"{self.name} ({self.prefix}, {self.mode})"


class KuickpaySchoolMapping(models.Model):
    """School -> biller, plus the internal bookkeeping account its receipts are posted to.

    settlement_account is Education AI bookkeeping only (FeePayment.save() requires an
    account); it does not describe how Kuickpay actually settles funds.
    """
    school = models.OneToOneField(
        'schools.School', on_delete=models.PROTECT, related_name='kuickpay_mapping',
    )
    biller = models.ForeignKey(KuickpayBiller, on_delete=models.PROTECT, related_name='school_mappings')
    settlement_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='kuickpay_school_mappings',
    )
    # Day of the billing month printed as the bill's due date (Kuickpay requires one; fee rows have none).
    # Capped at 28 so it exists in every month.
    due_day = models.PositiveSmallIntegerField(default=10)
    # Off by default: a printed IBAN next to the Kuickpay number led a parent to transfer straight to the
    # bank (2026-12-09), which Kuickpay never reports, so the fee stayed unpaid. Only a super admin opens it.
    allow_voucher_bank_details = models.BooleanField(default=False)
    is_enabled = models.BooleanField(default=False)
    enabled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(due_day__gte=1, due_day__lte=28), name='kuickpay_mapping_due_day_1_28',
            ),
        ]

    def clean(self):
        account = self.settlement_account if self.settlement_account_id else None
        if account is not None:
            if account.school_id != self.school_id:
                raise ValidationError({'settlement_account': 'Account must belong to the same school.'})
            if account.account_type != Account.AccountType.BANK:
                raise ValidationError({'settlement_account': 'Settlement account must be a Bank account.'})
        if self.is_enabled:
            self._validate_contact_details()

    def _validate_contact_details(self):
        """Kuickpay's inquiry response requires an email (max 30) and a phone number starting 92 or 03.
        We send the school's own office details, never a parent's, so the school must have valid ones."""
        school = self.school
        email = (school.contact_email or '').strip()
        phone = ''.join(ch for ch in (school.contact_phone or '') if ch.isdigit())
        if phone.startswith('0092'):
            phone = phone[2:]
        problems = []
        if not email or len(email) > 30:
            problems.append("School contact email is required and must be at most 30 characters.")
        if not phone.startswith(('92', '03')):
            problems.append("School contact phone is required and must start with 92 or 03.")
        if problems:
            raise ValidationError({'__all__': problems})

    def __str__(self):
        return f"{self.school} -> {self.biller}"


class KuickpayBill(models.Model):
    """One payable reference per student per monthly cycle.

    The member fee rows are resolved from the ledger at runtime, never stored here, so
    regenerating a fee row cannot orphan the consumer number.
    """

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        SUSPENDED = 'SUSPENDED', 'Suspended'
        SUPERSEDED = 'SUPERSEDED', 'Superseded'

    OPEN_STATUSES = (Status.ACTIVE, Status.SUSPENDED)

    school = models.ForeignKey('schools.School', on_delete=models.PROTECT, related_name='kuickpay_bills')
    biller = models.ForeignKey(KuickpayBiller, on_delete=models.PROTECT, related_name='bills')
    student = models.ForeignKey(
        'students.Student', on_delete=models.SET_NULL, null=True, blank=True, related_name='kuickpay_bills',
    )
    # Denormalised so the bill still identifies its student after the student row is deleted.
    student_ref = models.PositiveIntegerField()
    year = models.SmallIntegerField()
    month = models.SmallIntegerField()
    consumer_number = models.CharField(max_length=19, validators=[_DIGITS_ONLY])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    suspend_reason = models.CharField(max_length=40, blank=True, default='')
    suspended_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(default=timezone.now)
    superseded_at = models.DateTimeField(null=True, blank=True)
    superseded_by = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True, related_name='supersedes',
    )
    # Per-row due/paid at activation. Audit only: payable is always recomputed from the ledger.
    activation_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-year', '-month', 'student_ref']
        indexes = [
            models.Index(fields=['school', 'status'], name='kpbill_school_status_idx'),
            models.Index(fields=['student_ref'], name='kpbill_student_ref_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['consumer_number'], name='uniq_kuickpay_bill_consumer_number'),
            # Superseded bills are left out so a cycle can be reissued under a new biller (mapping
            # switch, e.g. UAT -> PROD): the old number stays on record, the new one is the bill.
            models.UniqueConstraint(
                fields=['school', 'student_ref', 'year', 'month'], name='uniq_kuickpay_bill_student_cycle',
                condition=~Q(status='SUPERSEDED'),
            ),
            # The hard guarantee behind "only the latest bill is payable".
            models.UniqueConstraint(
                fields=['school', 'student_ref'],
                condition=Q(status__in=['ACTIVE', 'SUSPENDED']),
                name='uniq_kuickpay_one_open_bill_per_student',
            ),
            models.CheckConstraint(
                condition=Q(month__gte=1, month__lte=12), name='kuickpay_bill_month_1_12',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='SUPERSEDED', superseded_at__isnull=False)
                    | (~Q(status='SUPERSEDED') & Q(superseded_at__isnull=True))
                ),
                name='kuickpay_bill_superseded_consistent',
            ),
        ]

    def __str__(self):
        return f"{self.consumer_number} {self.month}/{self.year} ({self.status})"


class KuickpayTransaction(models.Model):
    """Durable record of one authenticated payment callback, stored before any ledger work."""

    class Status(models.TextChoices):
        RECEIVED = 'RECEIVED', 'Received'
        POSTED = 'POSTED', 'Posted'
        PENDING_PERIOD_LOCK = 'PENDING_PERIOD_LOCK', 'Pending (closed period)'
        PENDING_RETRY = 'PENDING_RETRY', 'Pending retry'
        HELD = 'HELD', 'Held for reconciliation'
        EXCEPTIONAL_EXPIRED = 'EXCEPTIONAL_EXPIRED', 'Exceptional (after expiry)'
        REJECTED = 'REJECTED', 'Rejected'

    bill = models.ForeignKey(KuickpayBill, on_delete=models.PROTECT, related_name='transactions')
    consumer_number = models.CharField(max_length=19)
    # Width is provisional until the specification is confirmed (K-11); not unique on its own.
    tran_auth_id = models.CharField(max_length=16)
    tran_date = models.DateField()
    tran_time = models.TimeField()
    bank_mnemonic = models.CharField(max_length=8, blank=True, default='')
    # tran_date/tran_time interpreted in the configured Kuickpay zone, stored as an aware UTC instant.
    tran_at = models.DateTimeField(null=True, blank=True)
    timestamp_reliable = models.BooleanField(default=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    allocated_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    held_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.RECEIVED)
    reason = models.CharField(max_length=60, blank=True, default='')
    bill_status_at_receipt = models.CharField(max_length=12, blank=True, default='')
    superseded_at_snapshot = models.DateTimeField(null=True, blank=True)
    urgent = models.BooleanField(default=False)
    request_payload = models.JSONField(default=dict, blank=True)
    response_snapshot = models.JSONField(default=dict, blank=True)
    ledger_error = models.TextField(blank=True, default='')
    received_at = models.DateTimeField(default=timezone.now)
    posted_at = models.DateTimeField(null=True, blank=True)
    posting_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-received_at']
        indexes = [
            models.Index(fields=['status', 'received_at'], name='kptxn_status_received_idx'),
            models.Index(fields=['bill'], name='kptxn_bill_idx'),
        ]
        constraints = [
            # Kuickpay's duplicate rule compares consumer number, authorization id, amount and payment
            # DATE (time is not compared), and the authorization id is unique within a date.
            models.UniqueConstraint(
                fields=['consumer_number', 'tran_auth_id', 'tran_date'],
                name='uniq_kuickpay_txn_identity',
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name='kuickpay_txn_amount_positive'),
            models.CheckConstraint(
                condition=Q(allocated_amount__gte=0, held_amount__gte=0),
                name='kuickpay_txn_parts_non_negative',
            ),
            models.CheckConstraint(
                condition=Q(allocated_amount__lte=models.F('amount') - models.F('held_amount')),
                name='kuickpay_txn_parts_within_amount',
            ),
        ]

    def __str__(self):
        return f"{self.consumer_number} {self.tran_auth_id} {self.amount} ({self.status})"


class KuickpayPaymentAllocation(models.Model):
    """Part of a transaction credited to one fee row. Independent, idempotent, never deleted."""
    transaction = models.ForeignKey(
        KuickpayTransaction, on_delete=models.PROTECT, related_name='allocations',
    )
    # PROTECT: a fee row holding confirmed Kuickpay money cannot be deleted by any path.
    fee_payment = models.ForeignKey(
        FeePayment, on_delete=models.PROTECT, related_name='kuickpay_allocations',
    )
    fee_payment_ref = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    period_year = models.SmallIntegerField()
    period_month = models.SmallIntegerField()
    category_id = models.PositiveIntegerField(null=True, blank=True)
    row_balance_before = models.DecimalField(max_digits=12, decimal_places=2)
    row_balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    posting_date = models.DateField()
    posted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['transaction_id', 'id']
        indexes = [
            models.Index(fields=['fee_payment_ref'], name='kpalloc_feepayment_ref_idx'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['transaction', 'fee_payment_ref'], name='uniq_kuickpay_alloc_txn_row',
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name='kuickpay_alloc_amount_positive'),
        ]

    def __str__(self):
        return f"txn {self.transaction_id} -> fee {self.fee_payment_ref}: {self.amount}"


class KuickpayCallbackLog(models.Model):
    """Append-only evidence of every request to the Kuickpay endpoints (redacted)."""
    endpoint = models.CharField(max_length=20)
    received_at = models.DateTimeField(default=timezone.now)
    remote_ip = models.GenericIPAddressField(null=True, blank=True)
    auth_ok = models.BooleanField(default=False)
    consumer_number = models.CharField(max_length=19, blank=True, default='')
    result_code = models.CharField(max_length=20, blank=True, default='')
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    redacted_request = models.JSONField(default=dict, blank=True)
    redacted_response = models.JSONField(default=dict, blank=True)
    transaction = models.ForeignKey(
        KuickpayTransaction, on_delete=models.SET_NULL, null=True, blank=True, related_name='callback_logs',
    )
    bill = models.ForeignKey(
        KuickpayBill, on_delete=models.SET_NULL, null=True, blank=True, related_name='callback_logs',
    )

    class Meta:
        ordering = ['-received_at']
        indexes = [
            models.Index(fields=['consumer_number', 'received_at'], name='kplog_consumer_received_idx'),
        ]

    def __str__(self):
        return f"{self.endpoint} {self.received_at:%Y-%m-%d %H:%M:%S} ({self.result_code})"


class KuickpayReconciliationEvent(models.Model):
    """Append-only record of every manual or automated reconciliation decision."""

    class Action(models.TextChoices):
        POSTED = 'POSTED', 'Posted'
        HELD = 'HELD', 'Held'
        REFUND_REQUESTED = 'REFUND_REQUESTED', 'Refund requested'
        REFUNDED = 'REFUNDED', 'Refunded'
        NOTE = 'NOTE', 'Note'

    transaction = models.ForeignKey(
        KuickpayTransaction, on_delete=models.PROTECT, related_name='reconciliation_events',
    )
    actor = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='kuickpay_reconciliation_events',
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f"txn {self.transaction_id}: {self.action}"

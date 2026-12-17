from django.db import models

from core.module_registry import get_default_modules, ALL_MODULE_KEYS
from core.school_time import validate_timezone_name


class Organization(models.Model):
    """
    Top-level entity grouping multiple schools/branches.
    E.g. "The Focus Montessori" owns Branch 1 and Branch 2.
    """
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=50, unique=True)
    logo = models.URLField(blank=True, null=True)

    # Module ceiling: which modules are available to all schools in this org
    allowed_modules = models.JSONField(
        default=get_default_modules,
        help_text="Module ceiling for this org. Schools can only enable modules allowed here."
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Organization'
        verbose_name_plural = 'Organizations'

    def __str__(self):
        return self.name

    def get_allowed_module(self, module_name: str) -> bool:
        """Check if a specific module is allowed for this organization."""
        return self.allowed_modules.get(module_name, False)

    def cascade_disabled_modules(self):
        """When org disables a module, auto-disable it on all org's schools."""
        for school in self.schools.all():
            changed = False
            for key in ALL_MODULE_KEYS:
                if not self.allowed_modules.get(key, False) and school.enabled_modules.get(key, False):
                    school.enabled_modules[key] = False
                    changed = True
            if changed:
                school.save(update_fields=['enabled_modules', 'updated_at'])


class UserSchoolMembership(models.Model):
    """
    Many-to-many pivot: a user can belong to multiple schools
    with a per-school role. Replaces the old 1:1 User→School FK.
    """
    class Role(models.TextChoices):
        SCHOOL_ADMIN = 'SCHOOL_ADMIN', 'School Admin'
        PRINCIPAL = 'PRINCIPAL', 'Principal'
        MANAGER = 'MANAGER', 'Manager'
        TEACHER = 'TEACHER', 'Teacher'
        STAFF = 'STAFF', 'Staff'
        DRIVER = 'DRIVER', 'Driver'
        PARENT = 'PARENT', 'Parent'
        STUDENT = 'STUDENT', 'Student'

    user = models.ForeignKey(
        'users.User',
        on_delete=models.CASCADE,
        related_name='school_memberships',
    )
    school = models.ForeignKey(
        'School',
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STAFF,
    )
    is_default = models.BooleanField(
        default=False,
        help_text="Which school loads on login",
    )
    # Finance access is a capability on a MANAGER membership, not a role of its own.
    can_manage_finance = models.BooleanField(
        default=False,
        help_text="Managers only: grants finance and fee access",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'school')
        verbose_name = 'User School Membership'
        verbose_name_plural = 'User School Memberships'

    def __str__(self):
        return f"{self.user.username} @ {self.school.name} ({self.get_role_display()})"

    def save(self, *args, **kwargs):
        # Ensure only one default per user
        if self.is_default:
            UserSchoolMembership.objects.filter(
                user=self.user, is_default=True,
            ).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)


def default_mark_mappings():
    """Default attendance mark mappings."""
    return {
        "PRESENT": ["P", "p", "✓", "✔", "/", "1"],
        "ABSENT": ["A", "a", "✗", "✘", "X", "x", "0", "-"],
        "LATE": ["L", "l"],
        "LEAVE": ["Le", "LE", "le"],
        "default": "ABSENT"  # What to use for blank/unrecognized marks
    }


def default_register_config():
    """Default register format configuration."""
    return {
        "orientation": "rows_are_students",  # or "columns_are_students"
        "date_header_row": 0,  # Which row contains date headers (0-indexed)
        "student_name_col": 0,  # Which column has student names
        "roll_number_col": 1,  # Which column has roll numbers (-1 if none)
        "data_start_row": 1,  # First row of actual attendance data
        "data_start_col": 2,  # First column of attendance marks
    }


def default_exam_config():
    """Default examination configuration per school."""
    return {
        "weighted_average_enabled": False,
    }


def default_attendance_config():
    """Default attendance configuration per school."""
    return {
        "risk_threshold": 75.0,
    }


def default_academic_risk_config():
    """Default academic risk predictor configuration per school."""
    return {
        "risk_pass_threshold": 40.0,
    }


def default_inventory_config():
    """Default inventory configuration per school."""
    return {
        "reorder_lookahead_days": 14,
    }


def default_finance_config():
    """Default finance configuration per school (fee vouchers). Read it through
    finance.vouchers.voucher_config, which fills in keys a saved row does not have yet."""
    return {
        "due_day": 10,
        "voucher_bank_account_ids": [],  # at most two, bank or wallet
        # Where a parent sends the screenshot of a transfer, so staff can record it by hand.
        "transfer_proof_number": "",
        "voucher_note": "",
        "print_kuickpay": True,
        "print_office_line": False,
        "voucher_show": {
            "logo": True, "contact": False, "parent_name": True, "discount": True, "signature": True,
        },
        # What voucher_show.signature prints: a line to sign on, or the digital stamp.
        "voucher_stamp": "line",
        "stamp_name": "",  # empty = the school's name, shortened
        # What the print window starts with; whoever prints can still choose otherwise.
        "default_copies": "both",
        "default_only_unpaid": True,
    }


def default_ai_config():
    """Default AI pipeline configuration per school."""
    return {
        "thresholds": {
            "fuzzy_name_match": 0.45,
            "rule_confidence": 0.7,
            "high_confidence": 0.8,
            "uncertain_threshold": 0.6,
            "student_match_score": 70,
            "row_tolerance": 15,
            "col_tolerance": 10,
        },
        "pipeline": {
            "primary": "google",
            "fallback_chain": ["groq", "tesseract"],
            "voting_enabled": False,
        },
        "auto_tune_enabled": False,
        "last_tuned_at": None,
        "tune_history": [],
    }


class School(models.Model):
    """
    Tenant model - each school is a separate tenant in the platform.
    All data is isolated by school_id.
    """
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='schools',
        help_text="Parent organization (group of branches)",
    )
    name = models.CharField(max_length=200)
    subdomain = models.CharField(
        max_length=50,
        unique=True,
        help_text="Unique subdomain for the school (e.g., 'focus' for focus.kodereduai.pk)"
    )
    logo = models.URLField(blank=True, null=True)
    letterhead_url = models.URLField(blank=True, null=True)
    address = models.TextField(blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)

    # The school's own clock. Every "today", due date, "this month" and timestamp shown for the
    # school follows it (see core/school_time.py). Existing and new schools default to Pakistan time.
    timezone = models.CharField(
        max_length=64,
        default='Asia/Karachi',
        validators=[validate_timezone_name],
        help_text="IANA time zone name, e.g. 'Asia/Karachi'",
    )

    # Whether the school shows up in the phone app's school search. Off by default: a school that has
    # not agreed to be listed is still reachable by typing its exact code, so nobody can list the
    # platform's customers by installing the app.
    listed_in_app = models.BooleanField(
        default=False,
        help_text="Show this school in the mobile app's school search",
    )

    # WhatsApp Integration
    whatsapp_sender_id = models.CharField(
        max_length=100,
        blank=True,
        help_text="WhatsApp Business API sender ID for this school"
    )

    # Register format configuration (school-specific)
    mark_mappings = models.JSONField(
        default=default_mark_mappings,
        help_text='Maps symbols to status: {"PRESENT": ["P", "✓"], "ABSENT": ["A", "✗"], "default": "ABSENT"}'
    )
    register_config = models.JSONField(
        default=default_register_config,
        help_text="Register layout: orientation, header positions, data start positions"
    )

    # Feature flags per school
    enabled_modules = models.JSONField(
        default=get_default_modules,
        help_text="Per-school module toggles: {'attendance': true, 'finance': true, ...}"
    )

    # Fine-grained capability entitlements per module — DEPRECATED (2026-05-13)
    # Field kept in DB to avoid migration; no longer used as a commercial gate.
    # All capabilities are now available to all schools on the flat plan.
    module_entitlements = models.JSONField(
        default=dict,
        blank=True,
        help_text="DEPRECATED: Per-school capability lists. No longer used as a commercial gate."
    )

    # AI pipeline configuration (per-school thresholds, pipeline settings, auto-tuning)
    ai_config = models.JSONField(
        default=default_ai_config,
        blank=True,
        help_text="Per-school AI pipeline config: thresholds, providers, auto-tune settings"
    )

    # Examination configuration (per-school weighted average toggle, etc.)
    exam_config = models.JSONField(
        default=default_exam_config,
        blank=True,
        help_text="Per-school exam config: weighted average toggle, etc."
    )

    # Attendance configuration (per-school AI risk-predictor threshold, etc.)
    attendance_config = models.JSONField(
        default=default_attendance_config,
        blank=True,
        help_text="Per-school attendance config: AI risk threshold, etc."
    )

    # Academic risk predictor configuration (per-school pass threshold)
    academic_risk_config = models.JSONField(
        default=default_academic_risk_config,
        blank=True,
        help_text="Per-school academic risk config: AI pass-rate threshold, etc."
    )

    # Inventory configuration (per-school reorder lookahead window, etc.)
    inventory_config = models.JSONField(
        default=default_inventory_config,
        blank=True,
        help_text="Per-school inventory config: AI reorder lookahead window, etc."
    )

    # Finance configuration: fee voucher due day, bank account printed on vouchers, note.
    # Kept on School (not a finance model) like the other per-school configs; finance owns the
    # endpoint that edits it (finance.views.FeeVoucherSettingsView).
    finance_config = models.JSONField(
        default=default_finance_config,
        blank=True,
        help_text="Per-school finance config: voucher due day, bank account, note",
    )

    # Status
    is_active = models.BooleanField(default=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'School'
        verbose_name_plural = 'Schools'

    def __str__(self):
        return self.name

    def get_attendance_risk_threshold(self) -> float:
        """The attendance percentage below which a student counts as at-risk.

        Single source of truth for this school's policy -- read this instead
        of re-deriving it from attendance_config, so the risk dashboard,
        session health stats, and promotion advisor can't silently disagree.
        """
        return float((self.attendance_config or {}).get('risk_threshold', 75.0))

    def get_academic_risk_pass_threshold(self) -> float:
        """The average marks below which a student counts as academically at-risk.

        Single source of truth for this school's policy -- read this instead
        of re-deriving it from academic_risk_config, so the Academic Risk
        report and the composite Student Risk Score can't silently disagree.
        """
        return float((self.academic_risk_config or {}).get('risk_pass_threshold', 40.0))

    def has_capability(self, module_key: str, capability_key: str) -> bool:
        """Check if a specific capability is unlocked for this school."""
        if not self.get_enabled_module(module_key):
            return False
        entitlements = self.module_entitlements or {}
        module_caps = entitlements.get(module_key, [])
        return capability_key in module_caps

    def get_enabled_module(self, module_name: str) -> bool:
        """Check if a specific module is enabled for this school (respects org ceiling)."""
        if not self.enabled_modules.get(module_name, False):
            return False
        # If school belongs to an org, check org ceiling
        if self.organization_id:
            return self.organization.allowed_modules.get(module_name, False)
        return True

    def get_effective_modules(self) -> dict:
        """Return final module state: intersection of org ceiling and school toggles."""
        result = {}
        for key in ALL_MODULE_KEYS:
            school_enabled = self.enabled_modules.get(key, False)
            if self.organization_id:
                org_allowed = self.organization.allowed_modules.get(key, False)
                result[key] = school_enabled and org_allowed
            else:
                result[key] = school_enabled
        return result

    def get_status_for_mark(self, mark: str) -> str:
        """
        Convert an attendance mark to a status using school's mappings.

        Args:
            mark: The symbol found in the register (e.g., "P", "✓", "A")

        Returns:
            Status string: "PRESENT", "ABSENT", "LATE", "LEAVE"
        """
        if not mark or not mark.strip():
            return self.mark_mappings.get("default", "ABSENT")

        mark = mark.strip()

        for status, symbols in self.mark_mappings.items():
            if status == "default":
                continue
            if isinstance(symbols, list) and mark in symbols:
                return status

        return self.mark_mappings.get("default", "ABSENT")


from django.db.models.signals import post_save  # noqa: E402
from django.dispatch import receiver  # noqa: E402


@receiver(post_save, sender=School)
def _drop_cached_school_timezone(sender, instance, **kwargs):
    """A changed zone must apply at once, not after the one-minute cache."""
    from core.school_time import forget_school_timezone
    forget_school_timezone(instance.id)

"""
Custom permission classes for role-based and tenant-based access control.
"""

from rest_framework import permissions
from django.db.models import Q
from core.mixins import ensure_tenant_schools, ensure_tenant_school_id

# Role lists live in core/roles.py (single source of truth); re-exported here because most
# of the codebase already imports them from core.permissions.
from core.roles import (  # noqa: E402,F401
    ADMIN_ROLES, STAFF_LEVEL_ROLES, PARENT_ROLES, STUDENT_ROLES, ROLE_HIERARCHY,
)


def has_finance_access(request):
    """True for a MANAGER whose membership has can_manage_finance (finance access is a capability, not a role).

    Admins are not covered on purpose: callers already test ADMIN_ROLES first, and a flag on an
    admin membership means nothing.
    """
    user = request.user
    if not user.is_authenticated or get_effective_role(request) != 'MANAGER':
        return False
    school_id = ensure_tenant_school_id(request)
    return bool(school_id) and user.has_capability_for_school(school_id, 'can_manage_finance')


def get_parent_children_ids(request):
    """
    Return a set of student IDs linked to the requesting parent.

    Shared here (rather than importing parents.views' own copy) so any app
    can scope a PARENT's reads to their own children without a cross-app
    view-module import — same convention as the teacher-scope helpers below.
    Used to close a real gap (2026-09): library/BookIssueViewSet and
    transport/TransportAssignmentViewSet both used IsSchoolAdminOrReadOnly,
    which lets any authenticated PARENT/STUDENT read every student's book
    issues or bus assignment in the school, not just their own child's/self.
    """
    from parents.models import ParentProfile, ParentChild

    try:
        profile = request.user.parent_profile
    except ParentProfile.DoesNotExist:
        return set()
    return set(
        ParentChild.objects.filter(parent=profile).values_list('student_id', flat=True)
    )


def _resolve_scope_academic_year_id(request, school_id):
    """Resolve academic year for teacher scope checks.

    Priority: query param academic_year -> current school year -> None.
    """
    academic_year_id = request.query_params.get('academic_year')
    if academic_year_id:
        return int(academic_year_id)

    from academic_sessions.models import AcademicYear
    current_year = AcademicYear.objects.filter(
        school_id=school_id,
        is_current=True,
        is_active=True,
    ).only('id').first()
    return current_year.id if current_year else None


def get_teacher_class_scope(request, school_id=None, academic_year_id=None):
    """Return master class IDs where current teacher is assigned as class teacher.
    
    This resolves SessionClass assignments to master Class IDs for backward compatibility.
    For section-aware filtering, use get_teacher_session_class_scope() instead.
    """
    user = request.user
    if not user.is_authenticated:
        return set()

    school_id = school_id or ensure_tenant_school_id(request) or user.school_id
    if not school_id:
        return set()

    academic_year_id = academic_year_id or _resolve_scope_academic_year_id(request, school_id)

    from academics.models import ClassTeacherAssignment
    queryset = ClassTeacherAssignment.objects.filter(
        school_id=school_id,
        teacher__user=user,
        is_active=True,
    )
    if academic_year_id:
        queryset = queryset.filter(
            Q(academic_year_id=academic_year_id) | Q(academic_year__isnull=True)
        )

    # Resolve SessionClass to master Class, deduplicate
    return set(queryset.values_list('class_obj_id', flat=True).distinct())


def get_teacher_session_class_scope(request, school_id=None, academic_year_id=None):
    """Return SessionClass IDs where current teacher is assigned.
    
    Returns section-level granularity: if teacher assigned to Class 2-A and Class 2-B,
    returns both session class IDs (not just master class 2).
    
    Use this for true section-scoped access control.
    """
    user = request.user
    if not user.is_authenticated:
        return set()

    school_id = school_id or ensure_tenant_school_id(request) or user.school_id
    if not school_id:
        return set()

    academic_year_id = academic_year_id or _resolve_scope_academic_year_id(request, school_id)

    from academics.models import ClassTeacherAssignment
    queryset = ClassTeacherAssignment.objects.filter(
        school_id=school_id,
        teacher__user=user,
        is_active=True,
        session_class__isnull=False,  # Only return assignments with session_class
    )
    if academic_year_id:
        queryset = queryset.filter(
            Q(academic_year_id=academic_year_id) | Q(academic_year__isnull=True)
        )

    return set(queryset.values_list('session_class_id', flat=True).distinct())


def get_teacher_master_only_class_scope(request, school_id=None, academic_year_id=None):
    """Master class IDs from class-teacher assignments that have NO section.

    The master-class fallback for section-scoped views must come from these
    legacy assignments only. get_teacher_class_scope() also resolves
    section assignments to their master class, so OR-ing it with the section
    scope let a Class 2-A teacher see every section of Class 2.
    """
    user = request.user
    if not user.is_authenticated:
        return set()

    school_id = school_id or ensure_tenant_school_id(request) or user.school_id
    if not school_id:
        return set()

    academic_year_id = academic_year_id or _resolve_scope_academic_year_id(request, school_id)

    from academics.models import ClassTeacherAssignment
    queryset = ClassTeacherAssignment.objects.filter(
        school_id=school_id,
        teacher__user=user,
        is_active=True,
        session_class__isnull=True,
    )
    if academic_year_id:
        queryset = queryset.filter(
            Q(academic_year_id=academic_year_id) | Q(academic_year__isnull=True)
        )
    return set(queryset.values_list('class_obj_id', flat=True).distinct())


def get_teacher_subject_scope(request, school_id=None, academic_year_id=None):
    """Return subject-teacher scope as class_ids and class->subject map."""
    user = request.user
    if not user.is_authenticated:
        return {'class_ids': set(), 'class_subject_map': {}}

    school_id = school_id or ensure_tenant_school_id(request) or user.school_id
    if not school_id:
        return {'class_ids': set(), 'class_subject_map': {}}

    academic_year_id = academic_year_id or _resolve_scope_academic_year_id(request, school_id)

    from academics.models import ClassSubject
    queryset = ClassSubject.objects.filter(
        school_id=school_id,
        teacher__user=user,
        is_active=True,
    )
    if academic_year_id:
        queryset = queryset.filter(
            Q(academic_year_id=academic_year_id) | Q(academic_year__isnull=True)
        )

    class_subject_map = {}
    for class_id, subject_id in queryset.values_list('class_obj_id', 'subject_id'):
        class_subject_map.setdefault(class_id, set()).add(subject_id)

    return {
        'class_ids': set(class_subject_map.keys()),
        'class_subject_map': class_subject_map,
    }

def _get_session_class_student_ids(session_class_ids, academic_year_id=None):
    """
    Given a set of session_class IDs, return the set of student IDs enrolled
    in those sessions. Used by multiple modules for section-scoped filtering.
    """
    from academic_sessions.models import StudentEnrollment
    qs = StudentEnrollment.objects.filter(
        session_class_id__in=session_class_ids,
        is_active=True,
    )
    if academic_year_id:
        qs = qs.filter(academic_year_id=academic_year_id)
    return set(qs.values_list('student_id', flat=True).distinct())

def get_teacher_combined_scope(request, school_id=None, academic_year_id=None):
    """Return combined class-teacher and subject-teacher scope.
    
    Returns both master class level (backward compat) and session class level (section-scoped).
    This allows endpoints to choose the granularity they need.
    """
    class_teacher_class_ids = get_teacher_class_scope(
        request,
        school_id=school_id,
        academic_year_id=academic_year_id,
    )
    class_teacher_session_class_ids = get_teacher_session_class_scope(
        request,
        school_id=school_id,
        academic_year_id=academic_year_id,
    )
    subject_scope = get_teacher_subject_scope(
        request,
        school_id=school_id,
        academic_year_id=academic_year_id,
    )

    return {
        # Master class level (for backward compatibility)
        'full_class_ids': class_teacher_class_ids,
        # Session class level (for section-scoped filtering)
        'full_session_class_ids': class_teacher_session_class_ids,
        # Subject-teacher scope (master class level)
        'subject_class_ids': subject_scope['class_ids'],
        'class_subject_map': subject_scope['class_subject_map'],
        # Combined master class level
        'all_class_ids': class_teacher_class_ids.union(subject_scope['class_ids']),
    }


def teacher_has_student_access(request, student, school_id=None):
    """
    Whether the requesting teacher can access `student`, using the same
    session-scoped-first-then-master-class-fallback rule as StudentViewSet.get_queryset.
    """
    scope = get_teacher_combined_scope(request, school_id=school_id)
    session_ids = scope.get('full_session_class_ids', set())
    if session_ids and student.id in _get_session_class_student_ids(session_ids):
        return True
    # Current placement, not the Student snapshot (the latest class, which is
    # next year's right after promotion).
    from academic_sessions.roster import current_placement, placement_class_id

    return placement_class_id(current_placement(student), student) in scope.get('full_class_ids', set())


def _is_data_restricted_user(request):
    """
    Check if current user has data-restricted access (PRINCIPAL + staff roles).
    These roles cannot see sensitive financial data.
    """
    role = get_effective_role(request)
    # Include PRINCIPAL with staff for sensitive data hiding
    data_restricted = STAFF_LEVEL_ROLES + ('PRINCIPAL',)
    return role in data_restricted


def _is_portal_account(user):
    if user.role in ('STUDENT', 'PARENT'):
        return True
    # Accounts created before those base roles existed are stored as STAFF: the profile gives them away.
    # Reverse one-to-one lookups raise (an AttributeError subclass) when the profile is absent.
    return hasattr(user, 'student_profile') or hasattr(user, 'parent_profile')


def get_effective_role(request):
    """
    Return the user's effective role for the current active school.
    Uses membership role, falling back to User.role for backward compat.
    """
    user = request.user
    if not user.is_authenticated:
        return None
    if user.is_super_admin:
        return 'SUPER_ADMIN'

    school_id = ensure_tenant_school_id(request)
    # Permission classes and the view each ask for the role; a request's role can't
    # change mid-request, so look it up once (it was a membership query per call).
    cached = getattr(request, '_effective_role_cache', None)
    if cached is not None and cached[0] == (user.pk, school_id):
        return cached[1]

    role = user.get_role_for_school(school_id) if school_id else None
    if not role:
        # A student or parent account without an active membership must resolve to no role,
        # never fall back to its base role (older accounts are still stored as STAFF).
        role = None if _is_portal_account(user) else user.role
    request._effective_role_cache = ((user.pk, school_id), role)
    return role


class IsSuperAdmin(permissions.BasePermission):
    """
    Permission class that only allows Super Admins.
    Use for platform-wide management endpoints.
    """
    message = "Only Super Admins can perform this action."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated and
            request.user.is_super_admin
        )


class IsSchoolAdmin(permissions.BasePermission):
    """
    Permission class that allows School Admins, Principals (and Super Admins).
    Uses membership role for the active school.
    """
    message = "Only School Admins can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES


class IsSchoolAdminOrFinanceManager(permissions.BasePermission):
    """
    School Admins, Principals, Super Admins and Managers with finance access.
    For read-only finance feeds the finance dashboard needs; keeps Driver,
    Teacher, Manager and Staff out (unlike FinanceRoleAccessPermission, which
    lets Driver read all finance data).
    """
    message = "Only School Admins and Managers with finance access can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or has_finance_access(request)


class IsSchoolAdminOrReadOnly(permissions.BasePermission):
    """
    School Admins/Principals can edit, others can only read.
    Uses membership role for the active school.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        if request.method in permissions.SAFE_METHODS:
            return True

        role = get_effective_role(request)
        return role in ADMIN_ROLES


class IsSchoolAdminOrManagerOrReadOnly(permissions.BasePermission):
    """
    Like IsSchoolAdminOrReadOnly, but a MANAGER may write too. Used only for the
    promotion workflow, which the school owner wants Managers to run end to end;
    every other academic-session write stays admin/principal.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        if request.method in permissions.SAFE_METHODS:
            return True

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'MANAGER'


class CanManageStudentAssessments(permissions.BasePermission):
    """Allow teachers and admin roles to access student monthly assessments."""
    message = "Only teachers, principals, school admins, or super admins can access student assessments."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanManageStudentPhoto(permissions.BasePermission):
    """
    Permission for uploading/removing a student's profile photo.
    - SUPER_ADMIN, SCHOOL_ADMIN, PRINCIPAL: any student in the school
    - TEACHER: only students within their assigned scope (enforced by the
      ViewSet's tenant-scoped get_queryset/get_object, same as other
      teacher-facing student actions)
    """
    message = "You don't have permission to manage this student's photo."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanViewStudentRecords(permissions.BasePermission):
    """
    Read/write gate for the general Student and Class rosters (list/retrieve/
    create/destroy — narrower actions like update, photo, and portal-account
    creation are re-gated separately via get_permissions() overrides).

    Security fix (2026-09): IsSchoolAdminOrReadOnly used to sit here, which
    lets SAFE_METHODS through for *any* authenticated user regardless of
    role — so STAFF/DRIVER (frontend-blocked from /students via
    canAccessManagementRoute) and even PARENT/STUDENT portal accounts could
    pull the full student roster, PII included, straight from the API,
    bypassing the intended lockout entirely. This restricts read access to
    the roles the frontend actually intends to allow in:
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: full read + write
    - TEACHER and finance-enabled MANAGER: read only
    - STAFF/DRIVER/PARENT/STUDENT: no access — PARENT/STUDENT already have
      their own scoped self-service endpoints for their own/child's record
      and have no legitimate reason to hit the general roster.
    """
    message = "You don't have permission to view student records."

    # MANAGER is not here: it has no student-level data. A view that lists non-student
    # records (ClassViewSet) opts it back in with `extra_read_roles`.
    READ_ROLES = ADMIN_ROLES + ('TEACHER',)

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)

        if request.method in permissions.SAFE_METHODS:
            return (
                role in self.READ_ROLES + tuple(getattr(view, 'extra_read_roles', ()))
                or has_finance_access(request)
            )

        return role in ADMIN_ROLES


class CanViewStudentData(permissions.BasePermission):
    """Student-level attendance, marks and results: admins and teachers only.

    Teachers are narrowed to their own classes/sections by each view's queryset; this
    class only keeps every other role (manager, staff, driver) out.
    """
    message = "Only admins and teachers can view student attendance, marks and results."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanViewExamResults(permissions.BasePermission):
    """Exam results and report cards, read only: admins, teachers and managers.

    Separate from CanViewStudentData because a manager may read results (2026-12-16) but
    still has no access to attendance records or marks entry, which that class guards.
    Teachers are narrowed to their own classes by each view.
    """
    message = "Only admins, teachers and managers can view exam results."

    def has_permission(self, request, view):
        if not request.user.is_authenticated or request.method not in permissions.SAFE_METHODS:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role in ('TEACHER', 'MANAGER')


class CanEditStudentRecord(permissions.BasePermission):
    """
    Student profile-edit policy for the update/partial_update actions:
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: full field set (StudentUpdateSerializer)
    - TEACHER: restricted field set (StudentTeacherUpdateSerializer — no class
      reassignment or lifecycle status changes), and only for students within
      their assigned scope (enforced by the ViewSet's tenant-scoped
      get_queryset/get_object, same pattern as CanManageStudentPhoto)
    """
    message = "You don't have permission to edit this student's data."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanManageStudentExit(permissions.BasePermission):
    """Starting, clearing, waiving and finalizing a student's exit (withdrawal or
    transfer): Principal and school admins only."""
    message = "Only a Principal or school admin can manage student exits."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        return get_effective_role(request) in ADMIN_ROLES


class CanCreateStudentAccount(permissions.BasePermission):
    """
    Permission for creating a student's portal (user) account, single or bulk.
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: any student in the school
    - TEACHER: only students within their assigned scope (single: enforced by
      get_object/get_queryset; bulk: enforced by an explicit teacher-scope
      filter in the view)
    """
    message = "You don't have permission to create a portal account for this student."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanEditCurriculum(permissions.BasePermission):
    """
    Curriculum edit policy:
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: full access
    - TEACHER/MANAGER: full access for curriculum workflows
    - Others: read-only
    """
    message = "Only admins, principals, teachers, or managers can modify curriculum data."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        if request.method in permissions.SAFE_METHODS:
            return True

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role in ('TEACHER', 'MANAGER')


class HasSchoolAccess(permissions.BasePermission):
    """
    Permission class that checks if user has access to a specific school.
    Used for endpoints that operate on school-specific resources.
    """
    message = "You don't have access to this school's data."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        # Super admin has access to all
        if request.user.is_super_admin:
            return True

        # Parent and student accounts belong to the school, but the school-wide read-only
        # endpoints (staff, enquiries, every student's attendance...) were open to them.
        # They get their own portal APIs; a view that a portal page really calls opts in
        # with `allow_portal_roles = True`, or a set of action names for just those actions.
        allowed = getattr(view, 'allow_portal_roles', False)
        if isinstance(allowed, (set, frozenset, list, tuple)):
            allowed = getattr(view, 'action', None) in allowed
        if get_effective_role(request) in PARENT_ROLES + STUDENT_ROLES and not allowed:
            self.message = "Parent and student accounts can only use the portal."
            return False

        # Ensure tenant_schools is populated (handles JWT auth timing)
        tenant_schools = ensure_tenant_schools(request)

        # Check if school_id is in the request. A JSON body of `null` (axios post(url, null)) parses to
        # None: the web and phone call voucher_numbers that way, and every school admin got a 500.
        data = request.data if request.data is not None else {}
        school_id = (
            view.kwargs.get('school_id') or
            request.query_params.get('school_id') or
            data.get('school_id') or
            data.get('school')
        )

        if school_id:
            return int(school_id) in tenant_schools

        # If no school_id specified, allow (queryset will filter)
        return True

    def has_object_permission(self, request, view, obj):
        """Check object-level permission for tenant resources."""
        if request.user.is_super_admin:
            return True

        # Get school_id from object
        school_id = getattr(obj, 'school_id', None)
        if school_id is None and hasattr(obj, 'school'):
            school_id = obj.school.id if obj.school else None

        if school_id is None:
            return True

        # Ensure tenant_schools is populated (handles JWT auth timing)
        tenant_schools = ensure_tenant_schools(request)
        return school_id in tenant_schools


class IsSchoolAdminOrStaffReadOnly(permissions.BasePermission):
    """
    School Admins/Principals get full access. Staff members get read-only access.
    Used for finance endpoints where staff can view but not modify.
    """
    message = "Staff members have read-only access to finance data."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True

        # Staff-level roles can only read
        if role in STAFF_LEVEL_ROLES:
            return request.method in permissions.SAFE_METHODS

        return False


class FinanceRoleAccessPermission(permissions.BasePermission):
    """
    Finance access policy:
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: full access
    - finance-enabled MANAGER with finance access/DRIVER: read-only
    - TEACHER: only fee-collection scoped actions
    - STAFF and MANAGER without can_manage_finance: no finance access
    """
    message = "You don't have permission to access this finance resource."

    # ViewSet class name -> allowed actions for TEACHER role.
    TEACHER_ALLOWED_ACTIONS = {
        # voucher_numbers only issues Kuickpay numbers for the vouchers they may print (no money moves).
        'FeePaymentViewSet': {'list', 'retrieve', 'update', 'partial_update', 'fee_summary', 'vouchers', 'voucher_numbers'},
        'AccountViewSet': {'list', 'retrieve'},
        'AnnualFeeCategoryViewSet': {'list', 'retrieve', 'suggestions'},
        'MonthlyFeeCategoryViewSet': {'list', 'retrieve', 'suggestions'},
    }

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True

        if role == 'DRIVER' or has_finance_access(request):
            return request.method in permissions.SAFE_METHODS

        if role in ('STAFF', 'MANAGER'):
            self.message = "This role is not allowed to access finance endpoints."
            return False

        if role == 'TEACHER':
            action = getattr(view, 'action', None)
            allowed_actions = self.TEACHER_ALLOWED_ACTIONS.get(view.__class__.__name__, set())
            if action in allowed_actions:
                return True
            self.message = "Teachers can only access fee collection for assigned classes."
            return False

        return False


class InventoryRoleAccessPermission(permissions.BasePermission):
    """
    Inventory access policy:
    - SUPER_ADMIN/SCHOOL_ADMIN/PRINCIPAL: full access
    - finance-enabled MANAGER with finance access/DRIVER: read-only
    - TEACHER/STAFF: only their own assignment reads
    - other MANAGERs: no access
    """
    message = "You don't have permission to access this inventory resource."

    TEACHER_STAFF_ALLOWED_ACTIONS = {
        'ItemAssignmentViewSet': {'list', 'retrieve', 'by_user'},
    }

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True

        if role == 'DRIVER' or has_finance_access(request):
            return request.method in permissions.SAFE_METHODS

        if role in ('TEACHER', 'STAFF'):
            action = getattr(view, 'action', None)
            allowed_actions = self.TEACHER_STAFF_ALLOWED_ACTIONS.get(view.__class__.__name__, set())
            return request.method in permissions.SAFE_METHODS and action in allowed_actions

        return False


class CanManageAttendance(permissions.BasePermission):
    """
    Permission for attendance-related operations.
    Admins/Principals get full access, Staff-level roles get read-only.
    """
    message = "You don't have permission to manage attendance."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        if role in ADMIN_ROLES:
            return True

        if role in STAFF_LEVEL_ROLES:
            return request.method in permissions.SAFE_METHODS

        return False


class CanConfirmAttendance(permissions.BasePermission):
    """
    Admins/Principals and Teachers can confirm attendance uploads.
    Teachers can only confirm uploads for their assigned classes (enforced in view).
    """
    message = "You don't have permission to confirm attendance."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanUploadAttendance(permissions.BasePermission):
    """
    Permission for uploading attendance images and managing uploads.
    - SUPER_ADMIN, SCHOOL_ADMIN, PRINCIPAL: full access to all classes
    - TEACHER: can upload for assigned classes only (enforced in view)
    """
    message = "You don't have permission to upload attendance."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class CanManualAttendance(permissions.BasePermission):
    """
    Permission for manual attendance entry.
    - SUPER_ADMIN, SCHOOL_ADMIN, PRINCIPAL: can mark any class
    - TEACHER: can mark assigned classes only (enforced in view)
    """
    message = "You don't have permission to enter manual attendance."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'TEACHER'


class IsDriverOrAdmin(permissions.BasePermission):
    """Allow drivers (for journey operations) or admins."""
    message = "Only drivers or admins can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role == 'DRIVER'


class IsParent(permissions.BasePermission):
    """Permission class that only allows Parent users."""
    message = "Only parents can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in PARENT_ROLES


class IsParentOrAdmin(permissions.BasePermission):
    """Allow parents (own data) or admins (all data)."""
    message = "Only parents or admins can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role in PARENT_ROLES


class IsStudent(permissions.BasePermission):
    """Permission class that only allows Student users."""
    message = "Only students can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in STUDENT_ROLES


class IsStudentOrAdmin(permissions.BasePermission):
    """Allow students (own data) or admins (all data)."""
    message = "Only students or admins can perform this action."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        role = get_effective_role(request)
        return role in ADMIN_ROLES or role in STUDENT_ROLES


class ModuleAccessMixin:
    """
    DRF ViewSet mixin that gates access based on the school's enabled modules.
    Set `required_module` on the ViewSet class.

    Example:
        class StaffViewSet(ModuleAccessMixin, ModelViewSet):
            required_module = 'hr'

    Returns 403 if the module is disabled for the current school.
    Super admins bypass this check (they access admin endpoints, not school endpoints).

    School resolution deliberately mirrors ensure_tenant_school_id rather than
    trusting request.tenant_school directly: TenantMiddleware.process_view()
    only populates tenant_school when request.user is already authenticated
    *at middleware time*, which is only true for session auth. JWT auth runs
    later, inside the view (APIView.initial() -> perform_authentication()),
    so for every JWT-only request — the only auth path real traffic in this
    app uses — tenant_school was never set and this check was silently a
    no-op. ensure_tenant_school_id() re-derives the school id lazily, once
    the JWT user is known, by re-checking the X-School-ID header against
    that user's accessible schools; when a session already populated
    tenant_school/tenant_school_id correctly, ensure_tenant_school_id()
    short-circuits to the existing id, so that path's behavior is unchanged.
    """
    required_module = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.required_module and not request.user.is_super_admin:
            school_id = ensure_tenant_school_id(request)
            school = getattr(request, 'tenant_school', None)
            if school_id and (not school or school.id != school_id):
                from schools.models import School
                # select_related: get_enabled_module reads the organization's ceiling.
                school = School.objects.select_related('organization').filter(id=school_id).first()
                # Cache the resolved school so any other code later in this
                # request's lifecycle that reads request.tenant_school sees
                # a consistent value instead of the stale None middleware left.
                request.tenant_school = school

            if school and not school.get_enabled_module(self.required_module):
                from rest_framework.exceptions import PermissionDenied
                from core.module_registry import MODULE_REGISTRY
                label = MODULE_REGISTRY.get(self.required_module, {}).get('label', self.required_module)
                raise PermissionDenied(
                    f"The {label} module is not enabled for this school."
                )

"""
HR & Staff Management views.
"""

from django.utils import timezone
import logging
import uuid
from datetime import date, timedelta


from django.db import transaction
from core.cache_utils import cached_api
from django.db.models import Count, Q, Sum
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.permissions import HasSchoolAccess, get_effective_role, ModuleAccessMixin, ROLE_HIERARCHY, ADMIN_ROLES
from core.mixins import TenantQuerySetMixin, ensure_tenant_schools, ensure_tenant_school_id
from academic_sessions.calendar_rules import is_off_day_for_date, off_day_types_for_date, build_off_day_date_set
from .models import (
    StaffDepartment, StaffDesignation, StaffMember,
    SalaryStructure, Payslip, LeavePolicy, LeaveApplication,
    StaffAttendance, PerformanceAppraisal, StaffQualification, StaffDocument,
)
from .serializers import (
    StaffDepartmentSerializer, StaffDepartmentCreateSerializer,
    StaffDesignationSerializer, StaffDesignationCreateSerializer,
    StaffMemberSerializer, StaffMemberCreateSerializer, StaffMemberUpdateSerializer,
    SalaryStructureSerializer, SalaryStructureCreateSerializer,
    PayslipSerializer, PayslipCreateSerializer,
    LeavePolicySerializer, LeavePolicyCreateSerializer,
    LeaveApplicationSerializer, LeaveApplicationCreateSerializer,
    StaffAttendanceSerializer, StaffAttendanceCreateSerializer,
    PerformanceAppraisalSerializer, PerformanceAppraisalCreateSerializer,
    StaffQualificationSerializer, StaffQualificationCreateSerializer,
    StaffDocumentSerializer, StaffDocumentCreateSerializer,
)
from core.permissions import IsSchoolAdmin
from .permissions import (
    is_own_only,
    IsManagerOrAdminOrReadOnly,
    IsAdminOnlyOrReadOnly,
    CanManageOwnLeaveApplication,
    HR_SELF_SERVICE_ROLES,
)

logger = logging.getLogger(__name__)


def _resolve_school_id(request):
    """Resolve school_id from header → params → user fallback.

    If X-School-ID header is explicitly set but the user doesn't have access
    to that school, return None (don't fall back to user's default school).
    """
    tenant_sid = ensure_tenant_school_id(request)
    if tenant_sid:
        return tenant_sid

    # If X-School-ID header was explicitly sent but didn't resolve
    # (user lacks access), don't fall back — return None for isolation.
    if request.headers.get('X-School-ID'):
        return None

    school_id = (
        request.query_params.get('school_id')
        or request.data.get('school_id')
        or request.data.get('school')
    )
    if school_id:
        return int(school_id)

    if request.user.school_id:
        return request.user.school_id

    if request.user.is_super_admin:
        from schools.models import School
        schools = list(School.objects.filter(is_active=True).values_list('id', flat=True)[:2])
        if len(schools) == 1:
            return schools[0]

    return None


def _is_school_header_rejected(request):
    """Return True if X-School-ID was sent but user lacks access to it."""
    header = request.headers.get('X-School-ID')
    if not header:
        return False
    return ensure_tenant_school_id(request) is None


# ── Department ViewSet ────────────────────────────────────────────────────────


def _finance_flag(request, role, key='can_manage_finance'):
    """The finance capability only exists on MANAGER memberships (finance access is a capability, not a role)."""
    raw = request.data.get(key)
    on = raw is True or str(raw).lower() in ('1', 'true', 'yes', 'on')
    return on and role == 'MANAGER'


class StaffDepartmentViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for staff departments."""
    required_module = 'hr'
    queryset = StaffDepartment.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_serializer_class(self):
        if self.action == 'create':
            return StaffDepartmentCreateSerializer
        if self.action in ('update', 'partial_update'):
            return StaffDepartmentCreateSerializer
        return StaffDepartmentSerializer

    def get_queryset(self):
        queryset = StaffDepartment.objects.select_related('school').annotate(
            staff_count=Count('staff_members', filter=Q(staff_members__is_active=True)),
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)


# ── Designation ViewSet ───────────────────────────────────────────────────────

class StaffDesignationViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for staff designations."""
    required_module = 'hr'
    queryset = StaffDesignation.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]


    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return StaffDesignationCreateSerializer
        return StaffDesignationSerializer

    def get_queryset(self):
        queryset = StaffDesignation.objects.select_related('school', 'department')
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filter by department if provided
        department = self.request.query_params.get('department')
        if department:
            queryset = queryset.filter(department_id=department)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)


# ── Staff Member ViewSet ──────────────────────────────────────────────────────

class StaffMemberViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for staff members with search, filter, and dashboard stats."""
    required_module = 'hr'
    queryset = StaffMember.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action == 'create':
            return StaffMemberCreateSerializer
        if self.action in ('update', 'partial_update'):
            return StaffMemberUpdateSerializer
        return StaffMemberSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        # Non-admins get the peer directory (name, designation, department) for
        # everyone but themselves; StaffMemberSerializer trims the rest.
        context['peer_view'] = is_own_only(self.request)
        return context

    def get_queryset(self):
        queryset = StaffMember.objects.select_related(
            'school', 'department', 'designation', 'user',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        department = self.request.query_params.get('department')
        if department:
            queryset = queryset.filter(department_id=department)

        employment_status = self.request.query_params.get('employment_status')
        if employment_status:
            queryset = queryset.filter(employment_status=employment_status.upper())

        employment_type = self.request.query_params.get('employment_type')
        if employment_type:
            queryset = queryset.filter(employment_type=employment_type.upper())

        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        role = self.request.query_params.get('role')
        if role:
            queryset = queryset.filter(user__role=role.upper())

        is_teaching = self.request.query_params.get('is_teaching')
        if is_teaching is not None:
            queryset = queryset.filter(is_teaching=is_teaching.lower() == 'true')

        # The self-lookup the Staff/Driver dashboards and the login prefetch make
        # (?user=<me>); this filter did not exist, so they got the school's first row.
        user_param = self.request.query_params.get('user')
        if user_param:
            queryset = queryset.filter(user_id=user_param)

        # Name search
        search = self.request.query_params.get('search')
        if search:
            if is_own_only(self.request):
                # Peers must not be able to probe email / employee id by search.
                queryset = queryset.filter(
                    Q(first_name__icontains=search) | Q(last_name__icontains=search)
                )
            else:
                queryset = queryset.filter(
                    Q(first_name__icontains=search) |
                    Q(last_name__icontains=search) |
                    Q(email__icontains=search) |
                    Q(employee_id__icontains=search)
                )

        return queryset

    def _generate_next_employee_id(self, school_id):
        """Generate next employee ID like EMP-001, EMP-002, etc."""
        last = (
            StaffMember.objects.filter(school_id=school_id, employee_id__startswith='EMP-')
            .order_by('-employee_id')
            .values_list('employee_id', flat=True)
            .first()
        )
        if last:
            try:
                num = int(last.split('-', 1)[1]) + 1
            except (ValueError, IndexError):
                num = 1
        else:
            num = 1
        return f'EMP-{num:03d}'

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        if not serializer.validated_data.get('employee_id'):
            serializer.validated_data['employee_id'] = self._generate_next_employee_id(school_id)

        # Optionally create a linked user account
        create_user = self.request.data.get('create_user_account', False)
        linked_user = None
        if create_user:
            from django.contrib.auth import get_user_model
            User = get_user_model()

            username = self.request.data.get('username', '')
            password = self.request.data.get('password', '')
            confirm_password = self.request.data.get('confirm_password', '')
            user_role = self.request.data.get('user_role', 'STAFF')

            if not username or not password:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({'detail': 'username and password are required for user account creation.'})
            if password != confirm_password:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({'detail': "Passwords don't match."})
            if len(password) < 8:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({'detail': 'Password must be at least 8 characters.'})
            if User.objects.filter(username=username).exists():
                from rest_framework.exceptions import ValidationError
                raise ValidationError({'detail': 'This username is already taken.'})

            first_name = serializer.validated_data.get('first_name', '')
            last_name = serializer.validated_data.get('last_name', '')
            email = serializer.validated_data.get('email', '')

            linked_user = User(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                role=user_role,
                school_id=school_id,
            )
            linked_user.set_password(password)
            linked_user.save()

            from schools.models import UserSchoolMembership
            UserSchoolMembership.objects.get_or_create(
                user=linked_user,
                school_id=school_id,
                defaults={'role': user_role, 'is_default': True, 'is_active': True,
                          'can_manage_finance': _finance_flag(self.request, user_role)},
            )

        extra = {}
        # A TEACHER login implies teaching staff unless the form said otherwise.
        if linked_user and linked_user.role == 'TEACHER' and 'is_teaching' not in self.request.data:
            extra['is_teaching'] = True
        staff = serializer.save(school_id=school_id, user=linked_user, **extra) if linked_user else serializer.save(school_id=school_id)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.employment_status = 'TERMINATED'
        instance.save(update_fields=['is_active', 'employment_status'])

    @action(detail=True, methods=['post'])
    def reactivate(self, request, pk=None):
        """Reverse a deactivation: restore is_active and employment_status."""
        instance = self.get_object()
        instance.is_active = True
        instance.employment_status = 'ACTIVE'
        instance.save(update_fields=['is_active', 'employment_status'])
        return Response(StaffMemberSerializer(instance).data)

    @action(detail=True, methods=['post'], url_path='create-user-account')
    def create_user_account(self, request, pk=None):
        """Create a User account for an existing staff member."""
        from django.contrib.auth import get_user_model
        from rest_framework.exceptions import ValidationError as DRFValidationError
        User = get_user_model()

        staff = self.get_object()
        if staff.user is not None:
            return Response(
                {'error': 'This staff member already has a user account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        username = request.data.get('username', '')
        password = request.data.get('password', '')
        confirm_password = request.data.get('confirm_password', '')
        user_role = request.data.get('user_role', 'STAFF')

        if not username or not password:
            return Response(
                {'error': 'username and password are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if password != confirm_password:
            return Response(
                {'error': "Passwords don't match."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(password) < 8:
            return Response(
                {'error': 'Password must be at least 8 characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if User.objects.filter(username=username).exists():
            return Response(
                {'error': 'This username is already taken.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Enforce role hierarchy
        creator_role = get_effective_role(request)
        allowed_roles = ROLE_HIERARCHY.get(creator_role, [])
        if user_role not in allowed_roles:
            return Response(
                {'error': f'You cannot create users with the {user_role} role.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        user = User(
            username=username,
            email=staff.email or '',
            first_name=staff.first_name,
            last_name=staff.last_name,
            role=user_role,
            school_id=staff.school_id,
        )
        user.set_password(password)
        user.save()

        from schools.models import UserSchoolMembership
        UserSchoolMembership.objects.get_or_create(
            user=user,
            school_id=staff.school_id,
            defaults={'role': user_role, 'is_default': True, 'is_active': True,
                          'can_manage_finance': _finance_flag(request, user_role)},
        )

        staff.user = user
        staff.save(update_fields=['user'])

        return Response({
            'message': 'User account created successfully.',
            'user_id': user.id,
            'username': user.username,
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='link-user-account')
    def link_user_account(self, request, pk=None):
        """Link an existing User account to a staff member."""
        from django.contrib.auth import get_user_model
        User = get_user_model()

        staff = self.get_object()
        if staff.user is not None:
            return Response(
                {'error': 'This staff member already has a linked user account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_id = request.data.get('user_id')
        if not user_id:
            return Response(
                {'error': 'user_id is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response(
                {'error': 'User not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Check that the user isn't already linked to another staff member
        existing_link = StaffMember.objects.filter(user=user).exclude(pk=staff.pk).first()
        if existing_link:
            return Response(
                {'error': f'This user is already linked to staff member: {existing_link.first_name} {existing_link.last_name} ({existing_link.employee_id}).'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # The user must belong to this staff member's school: an active membership there (or the
        # legacy school field). The old check only compared user.school_id when it was set, so
        # a user who is a member of another school but has no school field slipped through, and a
        # link never gave the person access to the school it was meant for.
        if user.is_super_admin or staff.school_id not in user.get_accessible_school_ids():
            return Response(
                {'error': "This user does not belong to this staff member's school."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not user.school_id:
            user.school_id = staff.school_id
            user.save(update_fields=['school'])

        staff.user = user
        staff.save(update_fields=['user'])

        return Response({
            'message': 'User account linked successfully.',
            'user_id': user.id,
            'username': user.username,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unlink-user-account')
    def unlink_user_account(self, request, pk=None):
        """Unlink a User account from a staff member (does not delete the user)."""
        staff = self.get_object()
        if staff.user is None:
            return Response(
                {'error': 'This staff member has no linked user account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_username = staff.user.username
        old_user_id = staff.user.id
        staff.user = None
        staff.save(update_fields=['user'])

        return Response({
            'message': f'User account "{old_username}" has been unlinked from this staff member.',
            'unlinked_user_id': old_user_id,
            'unlinked_username': old_username,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='update-user-role')
    def update_user_role(self, request, pk=None):
        """Update linked user role for a staff member (ERP/system setting)."""
        staff = self.get_object()
        if staff.user is None:
            return Response(
                {'error': 'This staff member has no linked user account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_role = (request.data.get('user_role') or '').upper().strip()
        if not user_role:
            return Response({'error': 'user_role is required.'}, status=status.HTTP_400_BAD_REQUEST)

        creator_role = get_effective_role(request)
        allowed_roles = ROLE_HIERARCHY.get(creator_role, [])
        if not request.user.is_super_admin and user_role not in allowed_roles:
            return Response(
                {'error': f'You cannot assign users with the {user_role} role.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        staff.user.role = user_role
        staff.user.save(update_fields=['role'])

        from schools.models import UserSchoolMembership
        UserSchoolMembership.objects.filter(user=staff.user, school_id=staff.school_id).update(
            role=user_role, can_manage_finance=_finance_flag(request, user_role),
        )
        if user_role == 'TEACHER' and not staff.is_teaching:
            staff.is_teaching = True
            staff.save(update_fields=['is_teaching'])

        return Response({
            'message': 'User role updated successfully.',
            'user_id': staff.user.id,
            'username': staff.user.username,
            'role': staff.user.role,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser])
    def upload_photo(self, request, pk=None):
        """Upload (or replace) a staff member's photo."""
        from PIL import UnidentifiedImageError
        from core.storage import storage_service, validate_photo_upload

        staff = self.get_object()

        if 'file' not in request.FILES:
            return Response({'error': 'No file provided.'}, status=status.HTTP_400_BAD_REQUEST)

        file = request.FILES['file']
        try:
            validate_photo_upload(file)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            if staff.photo_url:
                old_path = storage_service._extract_storage_path(staff.photo_url)
                if old_path:
                    storage_service.delete_file(old_path)

            url = storage_service.upload_staff_photo(file, staff.school_id, staff.id)
            staff.photo_url = url
            staff.save(update_fields=['photo_url', 'updated_at'])

            return Response({'photo_url': url, 'message': 'Photo uploaded successfully.'})
        except UnidentifiedImageError:
            return Response(
                {'error': 'Could not process image file. It may be corrupted or in an unsupported format.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], url_path='remove_photo')
    def remove_photo(self, request, pk=None):
        """Remove a staff member's photo."""
        from core.storage import storage_service

        staff = self.get_object()
        if staff.photo_url:
            old_path = storage_service._extract_storage_path(staff.photo_url)
            if old_path:
                storage_service.delete_file(old_path)
            staff.photo_url = ''
            staff.save(update_fields=['photo_url', 'updated_at'])

        return Response({'message': 'Photo removed.'})

    @action(detail=False, methods=['post'], url_path='bulk-create-accounts')
    def bulk_create_accounts(self, request):
        """Bulk create user accounts for multiple staff members."""
        import re
        from django.contrib.auth import get_user_model
        User = get_user_model()

        staff_ids = request.data.get('staff_ids', [])
        default_password = request.data.get('default_password', '')
        default_role = request.data.get('default_role', 'TEACHER')

        if not staff_ids:
            return Response({'error': 'staff_ids is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if not default_password or len(default_password) < 8:
            return Response({'error': 'default_password must be at least 8 characters.'}, status=status.HTTP_400_BAD_REQUEST)

        # Enforce role hierarchy
        creator_role = get_effective_role(request)
        allowed_roles = ROLE_HIERARCHY.get(creator_role, [])
        if default_role not in allowed_roles:
            return Response(
                {'error': f'You cannot create users with the {default_role} role.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'error': 'No school associated.'}, status=status.HTTP_400_BAD_REQUEST)

        staff_members = StaffMember.objects.filter(
            id__in=staff_ids, school_id=school_id,
        ).select_related('user')

        created = []
        skipped = []
        errors = []

        for staff in staff_members:
            if staff.user is not None:
                skipped.append({'staff_id': staff.id, 'name': f'{staff.first_name} {staff.last_name}', 'reason': 'Already has account'})
                continue

            # Auto-generate username
            base = re.sub(r'[^a-z0-9_]', '', f'{staff.first_name}_{staff.last_name}'.lower().replace(' ', '_'))
            if not base:
                base = 'staff'
            username = base
            if User.objects.filter(username=username).exists():
                username = re.sub(r'[^a-z0-9_]', '', staff.employee_id.lower().replace('-', '_')) if staff.employee_id else f'{base}_{staff.id}'
            if User.objects.filter(username=username).exists():
                username = f'{base}_{staff.id}'
            if User.objects.filter(username=username).exists():
                errors.append({'staff_id': staff.id, 'name': f'{staff.first_name} {staff.last_name}', 'error': 'Could not generate unique username'})
                continue

            try:
                user = User(
                    username=username,
                    email=staff.email or '',
                    first_name=staff.first_name,
                    last_name=staff.last_name,
                    role=default_role,
                    school_id=school_id,
                )
                user.set_password(default_password)
                user.save()

                from schools.models import UserSchoolMembership
                UserSchoolMembership.objects.get_or_create(
                    user=user,
                    school_id=school_id,
                    defaults={'role': default_role, 'is_default': True, 'is_active': True},
                )

                staff.user = user
                if default_role == 'TEACHER':
                    staff.is_teaching = True
                staff.save(update_fields=['user', 'is_teaching'])

                created.append({
                    'staff_id': staff.id,
                    'username': username,
                    'name': f'{staff.first_name} {staff.last_name}',
                })
            except Exception as e:
                errors.append({'staff_id': staff.id, 'name': f'{staff.first_name} {staff.last_name}', 'error': str(e)})

        return Response({
            'created_count': len(created),
            'skipped_count': len(skipped),
            'error_count': len(errors),
            'created': created,
            'skipped': skipped,
            'errors': errors,
        })

    @action(detail=False, methods=['get'], url_path='next-employee-id',
            permission_classes=[IsAuthenticated, IsSchoolAdmin, HasSchoolAccess])
    def next_employee_id(self, request):
        """Return the next auto-generated employee ID."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)
        return Response({'next_employee_id': self._generate_next_employee_id(school_id)})

    @action(detail=False, methods=['get'],
            permission_classes=[IsAuthenticated, IsSchoolAdmin, HasSchoolAccess])
    @cached_api('hr_dashboard', timeout=60)
    def dashboard_stats(self, request):
        """
        HR dashboard summary stats.

        Cached for 60s — this runs 6+ aggregate queries across staff,
        payslips, leave, and attendance on every dashboard load. Deliberately
        excludes payroll amounts: money is never served from the cache.
        """
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        staff_qs = StaffMember.objects.filter(school_id=school_id)
        today = timezone.localdate()
        thirty_days_ago = today - timedelta(days=30)

        staff_counts = staff_qs.aggregate(
            total_staff=Count('id'),
            active_staff=Count('id', filter=Q(is_active=True, employment_status='ACTIVE')),
            recent_joiners=Count('id', filter=Q(date_of_joining__gte=thirty_days_ago)),
        )

        # Department breakdown
        department_breakdown = list(
            staff_qs.filter(is_active=True, department__isnull=False)
            .values('department__id', 'department__name')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        # Employment status breakdown
        status_breakdown = list(
            staff_qs.filter(is_active=True)
            .values('employment_status')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        # Employment type breakdown
        type_breakdown = list(
            staff_qs.filter(is_active=True)
            .values('employment_type')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        # Total departments
        total_departments = StaffDepartment.objects.filter(
            school_id=school_id, is_active=True,
        ).count()

        # Payroll approvals (current month) — a count only, no amounts
        pending_payroll_approvals = Payslip.objects.filter(
            school_id=school_id, month=today.month, year=today.year, status='DRAFT',
        ).count()

        # Leave stats
        leave_stats = LeaveApplication.objects.filter(
            school_id=school_id,
        ).aggregate(
            pending_leave_applications=Count('id', filter=Q(status='PENDING')),
            staff_on_leave_today=Count(
                'id',
                filter=Q(status='APPROVED', start_date__lte=today, end_date__gte=today),
            ),
        )

        # Attendance today
        attendance_stats = StaffAttendance.objects.filter(
            school_id=school_id,
            date=today,
        ).aggregate(
            attendance_present=Count('id', filter=Q(status__in=('PRESENT', 'LATE'))),
            attendance_marked=Count('id'),
        )

        payload = {
            'total_staff': staff_counts.get('total_staff', 0),
            'active_staff': staff_counts.get('active_staff', 0),
            'total_departments': total_departments,
            'recent_joiners': staff_counts.get('recent_joiners', 0),
            'department_breakdown': department_breakdown,
            'status_breakdown': status_breakdown,
            'type_breakdown': type_breakdown,
            'pending_payroll_approvals': pending_payroll_approvals,
            'pending_leave_applications': leave_stats.get('pending_leave_applications', 0),
            'staff_on_leave_today': leave_stats.get('staff_on_leave_today', 0),
            'attendance_present_today': attendance_stats.get('attendance_present', 0),
            'attendance_marked_today': attendance_stats.get('attendance_marked', 0),
        }
        return Response(payload)


# ── Salary Structure ViewSet ─────────────────────────────────────────────────

class SalaryStructureViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for salary structures."""
    required_module = 'hr'
    queryset = SalaryStructure.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return SalaryStructureCreateSerializer
        return SalaryStructureSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = SalaryStructure.objects.select_related(
            'school', 'staff_member', 'staff_member__department',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(staff_member__first_name__icontains=search) |
                Q(staff_member__last_name__icontains=search) |
                Q(staff_member__employee_id__icontains=search)
            )

        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save()

    @action(detail=False, methods=['get'])
    def current(self, request):
        """Get the current active salary structure for a staff member."""
        staff_member = request.query_params.get('staff_member')
        if not staff_member:
            return Response({'detail': 'staff_member query param required.'}, status=400)

        school_id = _resolve_school_id(request)
        today = timezone.localdate()
        # Not routed through get_queryset, so the own-record rule is applied here too.
        own = SalaryStructure.objects.all()
        if is_own_only(request):
            own = own.filter(staff_member__user=request.user)
        salary = own.filter(
            school_id=school_id,
            staff_member_id=staff_member,
            is_active=True,
            effective_from__lte=today,
        ).filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=today)
        ).select_related('staff_member', 'staff_member__department').first()

        if not salary:
            return Response({'detail': 'No active salary structure found.'}, status=404)

        return Response(SalaryStructureSerializer(salary).data)


# ── Payslip ViewSet ───────────────────────────────────────────────────────────

class PayslipViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for payslips with bulk generation, approval, and payment actions."""
    required_module = 'hr'
    queryset = Payslip.objects.all()
    permission_classes = [IsAuthenticated, IsManagerOrAdminOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return PayslipCreateSerializer
        return PayslipSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = Payslip.objects.select_related(
            'school', 'staff_member', 'staff_member__department',
            'staff_member__designation', 'generated_by',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        month = self.request.query_params.get('month')
        year = self.request.query_params.get('year')
        if month:
            queryset = queryset.filter(month=int(month))
        if year:
            queryset = queryset.filter(year=int(year))

        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter.upper())

        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        # Self-service: every non-admin role only ever sees their own payslips
        # (was Manager only; Teacher/Staff/Driver could read all).
        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id, generated_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.status != 'DRAFT':
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': f'Cannot delete payslip with status {instance.status}. Only DRAFT payslips can be deleted.'})
        instance.delete()

    @action(detail=False, methods=['post'])
    def bulk_delete(self, request):
        """Bulk delete DRAFT payslips by IDs."""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'detail': 'No IDs provided.'}, status=400)

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        payslips = Payslip.objects.filter(id__in=ids, school_id=school_id, status='DRAFT')
        deleted_count = payslips.count()
        payslips.delete()
        return Response({'deleted': deleted_count})

    @action(detail=False, methods=['post'])
    def bulk_approve(self, request):
        """Approve many DRAFT payslips at once; other statuses are skipped."""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'detail': 'No IDs provided.'}, status=400)
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        qs = Payslip.objects.filter(id__in=ids, school_id=school_id)
        total = qs.count()
        approved = qs.filter(status='DRAFT').update(status='APPROVED')
        return Response({'approved': approved, 'skipped': total - approved})

    @action(detail=False, methods=['post'])
    def bulk_mark_paid(self, request):
        """Mark many DRAFT/APPROVED payslips as paid; other statuses are skipped."""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'detail': 'No IDs provided.'}, status=400)
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        payment_date = request.data.get('payment_date') or timezone.localdate()
        qs = Payslip.objects.filter(id__in=ids, school_id=school_id)
        total = qs.count()
        paid = qs.filter(status__in=('DRAFT', 'APPROVED')).update(
            status='PAID', payment_date=payment_date,
        )
        return Response({'paid': paid, 'skipped': total - paid})

    @action(detail=False, methods=['post'])
    def generate_payslips(self, request):
        """Bulk generate payslips for all active staff."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        month = request.data.get('month')
        year = request.data.get('year')
        if not month or not year:
            return Response({'detail': 'month and year are required.'}, status=400)

        from .tasks import generate_payslips_task

        active_count = StaffMember.objects.filter(
            school_id=school_id, is_active=True, employment_status='ACTIVE',
        ).count()

        task_kwargs = {
            'school_id': school_id,
            'user_id': request.user.id,
            'month': int(month),
            'year': int(year),
        }

        from core.models import BackgroundTask
        title = f"Generating payslips for {int(month)}/{int(year)}"

        if active_count < 50:
            from core.task_utils import run_task_sync
            try:
                bg_task = run_task_sync(
                    generate_payslips_task, BackgroundTask.TaskType.PAYSLIP_GENERATION,
                    title, school_id, request.user, task_kwargs=task_kwargs,
                )
            except Exception as e:
                return Response({'detail': str(e)}, status=500)
            return Response({
                'task_id': bg_task.celery_task_id,
                'message': bg_task.result_data.get('message', 'Payslips generated.') if bg_task.result_data else 'Payslips generated.',
                'result': bg_task.result_data,
            })
        else:
            from core.task_utils import dispatch_background_task
            bg_task = dispatch_background_task(
                celery_task_func=generate_payslips_task,
                task_type=BackgroundTask.TaskType.PAYSLIP_GENERATION,
                title=title, school_id=school_id, user=request.user,
                task_kwargs=task_kwargs,
            )
            return Response({
                'task_id': bg_task.celery_task_id,
                'message': 'Payslip generation started.',
            }, status=202)

    @action(detail=False, methods=['get'])
    def net_pay_history(self, request):
        """
        Last `months` months of net pay per staff member, ending at the given
        month/year (defaults to current month). One grouped query instead of
        the frontend firing a separate getPayslips call per month per staff
        member — the payroll cards' trend strip needs this for every staff
        member on the page at once, not just one.
        """
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school associated.'}, status=400)

        try:
            months_back = min(max(int(request.query_params.get('months', 6)), 1), 12)
        except (TypeError, ValueError):
            months_back = 6

        today = timezone.localdate()
        try:
            end_month = int(request.query_params.get('month', today.month))
            end_year = int(request.query_params.get('year', today.year))
        except (TypeError, ValueError):
            end_month, end_year = today.month, today.year

        periods = []
        y, m = end_year, end_month
        for _ in range(months_back):
            periods.append((y, m))
            m -= 1
            if m == 0:
                m, y = 12, y - 1

        period_filter = Q()
        for y, m in periods:
            period_filter |= Q(year=y, month=m)

        scoped = Payslip.objects.filter(school_id=school_id)
        if is_own_only(request):
            scoped = scoped.filter(staff_member__user=request.user)
        rows = scoped.filter(period_filter).values(
            'staff_member_id', 'month', 'year', 'net_salary',
        )

        history = {}
        for row in rows:
            history.setdefault(str(row['staff_member_id']), []).append({
                'month': row['month'], 'year': row['year'], 'net_salary': row['net_salary'],
            })

        return Response({
            'periods': [{'month': m, 'year': y} for y, m in reversed(periods)],
            'history': history,
        })

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve a draft payslip."""
        payslip = self.get_object()
        if payslip.status != 'DRAFT':
            return Response(
                {'detail': f'Cannot approve payslip with status {payslip.status}.'},
                status=400,
            )
        payslip.status = 'APPROVED'
        payslip.save()
        return Response(PayslipSerializer(payslip).data)

    @action(detail=True, methods=['post'])
    def mark_paid(self, request, pk=None):
        """Mark a payslip as paid."""
        payslip = self.get_object()
        if payslip.status not in ('DRAFT', 'APPROVED'):
            return Response(
                {'detail': f'Cannot mark payslip as paid with status {payslip.status}.'},
                status=400,
            )
        payslip.status = 'PAID'
        payslip.payment_date = request.data.get('payment_date', timezone.localdate())
        payslip.save()
        return Response(PayslipSerializer(payslip).data)

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess])
    def payroll_summary(self, request):
        """Get payroll summary for a given month/year.

        2026-09: Admin-only override — this is a school-wide aggregate
        (unlike the rest of PayslipViewSet, which Manager can read self-
        scoped to their own payslip), so it stays outside Manager's
        self-service tier.
        """
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        month = request.query_params.get('month', timezone.localdate().month)
        year = request.query_params.get('year', timezone.localdate().year)

        payslips = Payslip.objects.filter(
            school_id=school_id, month=int(month), year=int(year),
        )

        totals = payslips.aggregate(
            total_basic=Sum('basic_salary'),
            total_allowances=Sum('total_allowances'),
            total_deductions=Sum('total_deductions'),
            total_net=Sum('net_salary'),
        )

        status_counts = dict(
            payslips.values_list('status').annotate(count=Count('id')).values_list('status', 'count')
        )

        return Response({
            'month': int(month),
            'year': int(year),
            'total_payslips': payslips.count(),
            'total_basic': str(totals['total_basic'] or 0),
            'total_allowances': str(totals['total_allowances'] or 0),
            'total_deductions': str(totals['total_deductions'] or 0),
            'total_net': str(totals['total_net'] or 0),
            'draft_count': status_counts.get('DRAFT', 0),
            'approved_count': status_counts.get('APPROVED', 0),
            'paid_count': status_counts.get('PAID', 0),
        })

    @action(detail=True, methods=['get'], url_path='download-pdf')
    def download_pdf(self, request, pk=None):
        """Generate and return a PDF payslip."""
        payslip = self.get_object()
        school = payslip.school

        from fpdf import FPDF
        from django.http import HttpResponse
        from datetime import datetime
        import io
        import httpx
        import logging

        logger = logging.getLogger(__name__)

        MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
                  'July', 'August', 'September', 'October', 'November', 'December']

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        # School logo + header
        logo_height = 0
        if school.logo:
            try:
                resp = httpx.get(school.logo, timeout=10, follow_redirects=True)
                resp.raise_for_status()
                logo_path = io.BytesIO(resp.content)
                logo_height = 18
                pdf.image(logo_path, x=(210 - logo_height) / 2, y=pdf.get_y(), h=logo_height)
                pdf.ln(logo_height + 2)
            except Exception as e:
                logger.warning("Failed to fetch school logo for payslip: %s", e)

        pdf.set_font('Helvetica', 'B', 16)
        pdf.cell(0, 10, school.name, ln=True, align='C')
        if school.address:
            pdf.set_font('Helvetica', '', 9)
            pdf.cell(0, 5, school.address, ln=True, align='C')
        contact_parts = []
        if school.contact_email:
            contact_parts.append(school.contact_email)
        if school.contact_phone:
            contact_parts.append(school.contact_phone)
        if contact_parts:
            pdf.set_font('Helvetica', '', 8)
            pdf.cell(0, 5, ' | '.join(contact_parts), ln=True, align='C')

        pdf.ln(3)
        pdf.set_draw_color(0, 0, 0)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(5)

        # Title
        pdf.set_font('Helvetica', 'B', 14)
        month_name = MONTHS[payslip.month - 1] if 1 <= payslip.month <= 12 else str(payslip.month)
        pdf.cell(0, 10, f'Payslip - {month_name} {payslip.year}', ln=True, align='C')
        pdf.ln(5)

        # Staff details
        staff = payslip.staff_member
        details = [
            ('Employee Name', staff.full_name),
            ('Employee ID', staff.employee_id or 'N/A'),
            ('Department', staff.department.name if staff.department else 'N/A'),
            ('Designation', staff.designation.name if staff.designation else 'N/A'),
            ('Status', payslip.get_status_display()),
        ]
        if payslip.payment_date:
            details.append(('Payment Date', str(payslip.payment_date)))

        for label, value in details:
            pdf.set_font('Helvetica', 'B', 10)
            pdf.cell(50, 7, f'{label}:', 0, 0)
            pdf.set_font('Helvetica', '', 10)
            pdf.cell(0, 7, str(value), ln=True)

        pdf.ln(5)

        # Earnings table
        col_w = [130, 60]
        pdf.set_font('Helvetica', 'B', 11)
        pdf.cell(0, 8, 'Earnings', ln=True)
        pdf.set_font('Helvetica', '', 10)
        pdf.cell(col_w[0], 7, 'Basic Salary', 1)
        pdf.cell(col_w[1], 7, str(payslip.basic_salary), 1, ln=True, align='R')

        if payslip.allowances_breakdown:
            for key, value in payslip.allowances_breakdown.items():
                label = key.replace('_', ' ').title()
                pdf.cell(col_w[0], 7, label, 1)
                pdf.cell(col_w[1], 7, str(value), 1, ln=True, align='R')

        pdf.set_font('Helvetica', 'B', 10)
        gross = float(payslip.basic_salary) + float(payslip.total_allowances)
        pdf.cell(col_w[0], 7, 'Gross Salary', 1)
        pdf.cell(col_w[1], 7, f'{gross:,.2f}', 1, ln=True, align='R')

        pdf.ln(5)

        # Deductions table
        pdf.set_font('Helvetica', 'B', 11)
        pdf.cell(0, 8, 'Deductions', ln=True)
        pdf.set_font('Helvetica', '', 10)

        if payslip.deductions_breakdown:
            for key, value in payslip.deductions_breakdown.items():
                label = key.replace('_', ' ').title()
                pdf.cell(col_w[0], 7, label, 1)
                pdf.cell(col_w[1], 7, str(value), 1, ln=True, align='R')

        pdf.set_font('Helvetica', 'B', 10)
        pdf.cell(col_w[0], 7, 'Total Deductions', 1)
        pdf.cell(col_w[1], 7, str(payslip.total_deductions), 1, ln=True, align='R')

        pdf.ln(8)

        # Net salary
        pdf.set_font('Helvetica', 'B', 12)
        pdf.set_fill_color(240, 240, 240)
        pdf.cell(col_w[0], 10, 'Net Salary', 1, 0, fill=True)
        pdf.cell(col_w[1], 10, str(payslip.net_salary), 1, ln=True, align='R', fill=True)

        pdf.ln(15)

        # Signatures
        pdf.set_font('Helvetica', '', 10)
        pdf.cell(95, 7, '_________________________', 0, 0, align='C')
        pdf.cell(95, 7, '_________________________', 0, ln=True, align='C')
        pdf.cell(95, 7, 'Employee Signature', 0, 0, align='C')
        pdf.cell(95, 7, 'Authorized Signature', 0, ln=True, align='C')

        pdf.ln(10)

        # Footer
        pdf.set_font('Helvetica', 'I', 8)
        pdf.cell(0, 5, f'Generated on {timezone.localtime().strftime("%d %B %Y at %I:%M %p")}', ln=True, align='C')

        staff_name = staff.full_name.replace(' ', '_')
        filename = f"payslip_{staff_name}_{payslip.month}_{payslip.year}.pdf"
        response = HttpResponse(bytes(pdf.output()), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


# ── Leave Policy ViewSet ─────────────────────────────────────────────────────

class LeavePolicyViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for leave policies."""
    required_module = 'hr'
    queryset = LeavePolicy.objects.all()
    # Stays IsManagerOrAdminOrReadOnly (read-only for everyone, not
    # IsAdminOnlyOrReadOnly): Manager/Teacher/Staff all need to read the
    # available leave TYPES to apply for their own leave (self-service form),
    # same as before 2026-09 — only write (defining/editing policies) is
    # admin-only, enforced by HR_WRITE_ROLES no longer including MANAGER.
    permission_classes = [IsAuthenticated, IsManagerOrAdminOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return LeavePolicyCreateSerializer
        return LeavePolicySerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = LeavePolicy.objects.annotate(
            applications_count=Count('applications'),
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        return queryset.filter(is_active=True)

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save()


# ── Leave Application ViewSet ────────────────────────────────────────────────

class LeaveApplicationViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    """CRUD for leave applications with approve/reject/cancel actions."""
    required_module = 'hr'
    queryset = LeaveApplication.objects.all()
    permission_classes = [IsAuthenticated, CanManageOwnLeaveApplication, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return LeaveApplicationCreateSerializer
        return LeaveApplicationSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = LeaveApplication.objects.select_related(
            'school', 'staff_member', 'leave_policy', 'approved_by',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter.upper())

        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(staff_member__first_name__icontains=search) |
                Q(staff_member__last_name__icontains=search) |
                Q(staff_member__employee_id__icontains=search)
            )

        # Self-service: Teacher/Staff/Manager only ever see their own leave
        # applications, never the whole school's — matches
        # CanManageOwnLeaveApplication's create/cancel-own-only write policy.
        # Manager joined this tier 2026-09 (used to see/approve everyone's).
        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})

        if is_own_only(self.request):
            from rest_framework.exceptions import ValidationError
            staff_member = getattr(self.request.user, 'staff_profile', None)
            if not staff_member:
                raise ValidationError({'detail': 'No staff profile linked to your account.'})
            # Force to their own profile regardless of what was submitted —
            # the frontend won't offer the picker for Teacher/Staff, but this
            # is the actual enforcement so a crafted request can't apply
            # leave on someone else's behalf.
            serializer.save(school_id=school_id, staff_member=staff_member)
            return

        serializer.save(school_id=school_id)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve a pending leave application."""
        leave = self.get_object()
        if leave.status != 'PENDING':
            return Response(
                {'detail': f'Cannot approve leave with status {leave.status}.'},
                status=400,
            )
        leave.status = 'APPROVED'
        leave.approved_by = request.user
        leave.admin_remarks = request.data.get('admin_remarks', '')
        leave.save()
        self._notify_decision(leave)
        return Response(LeaveApplicationSerializer(leave).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Reject a pending leave application."""
        leave = self.get_object()
        if leave.status != 'PENDING':
            return Response(
                {'detail': f'Cannot reject leave with status {leave.status}.'},
                status=400,
            )
        leave.status = 'REJECTED'
        leave.approved_by = request.user
        leave.admin_remarks = request.data.get('admin_remarks', '')
        leave.save()
        self._notify_decision(leave)
        return Response(LeaveApplicationSerializer(leave).data)

    @staticmethod
    def _notify_decision(leave):
        """Best-effort in-app notice to the staff member — never blocks the approve/reject response."""
        try:
            from notifications.triggers import trigger_leave_decision
            staff_user = getattr(leave.staff_member, 'user', None)
            trigger_leave_decision(
                leave.school, staff_user, 'STAFF', leave.status,
                leave.start_date, leave.end_date, remarks=leave.admin_remarks,
            )
        except Exception as e:
            logger.error(f"Leave decision notification failed for leave {leave.id}: {e}")

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel a leave application (pending or approved)."""
        leave = self.get_object()
        if leave.status not in ('PENDING', 'APPROVED'):
            return Response(
                {'detail': f'Cannot cancel leave with status {leave.status}.'},
                status=400,
            )
        leave.status = 'CANCELLED'
        leave.save()
        return Response(LeaveApplicationSerializer(leave).data)

    @action(detail=False, methods=['get'])
    def leave_balance(self, request):
        """Get leave balance for a staff member across all policies."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        staff_member = request.query_params.get('staff_member')
        if not staff_member:
            return Response({'detail': 'staff_member query param required.'}, status=400)

        # Self-service (2026-09): Teacher/Staff/Manager can only ever ask
        # for their own leave balance — this action had no ownership check
        # at all before, so any staff_member id could be passed regardless
        # of who was asking.
        if is_own_only(request):
            owns_record = StaffMember.objects.filter(
                id=staff_member, user_id=request.user.id,
            ).exists()
            if not owns_record:
                return Response({'detail': 'You can only view your own leave balance.'}, status=403)

        current_year = timezone.localdate().year
        policies = LeavePolicy.objects.filter(school_id=school_id, is_active=True)

        balances = []
        for policy in policies:
            used = LeaveApplication.objects.filter(
                school_id=school_id,
                staff_member_id=staff_member,
                leave_policy=policy,
                status='APPROVED',
                start_date__year=current_year,
            ).count()

            # Sum actual days used
            approved_leaves = LeaveApplication.objects.filter(
                school_id=school_id,
                staff_member_id=staff_member,
                leave_policy=policy,
                status='APPROVED',
                start_date__year=current_year,
            )
            days_used = sum(la.total_days for la in approved_leaves)

            balances.append({
                'policy_id': policy.id,
                'policy_name': policy.name,
                'leave_type': policy.leave_type,
                'leave_type_display': policy.get_leave_type_display(),
                'days_allowed': policy.days_allowed,
                'days_used': days_used,
                'days_remaining': max(0, policy.days_allowed - days_used),
                'applications_count': used,
            })

        return Response(balances)


# ── Staff Attendance ViewSet ─────────────────────────────────────────────────

class StaffAttendanceViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'hr'
    """CRUD for staff attendance with bulk marking and summary."""
    queryset = StaffAttendance.objects.all()
    permission_classes = [IsAuthenticated, IsManagerOrAdminOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return StaffAttendanceCreateSerializer
        return StaffAttendanceSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = StaffAttendance.objects.select_related(
            'school', 'staff_member', 'staff_member__department', 'marked_by',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        att_date = self.request.query_params.get('date')
        if att_date:
            queryset = queryset.filter(date=att_date)

        # Range filters (added for the self-service "My Attendance" view,
        # which needs a date_from/date_to window rather than a single day —
        # the summary action already supported this, the list endpoint didn't.
        date_from = self.request.query_params.get('date_from')
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        date_to = self.request.query_params.get('date_to')
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter.upper())

        # Self-service (2026-09): Teacher/Staff/Manager only ever see their
        # own attendance record, never the whole school's — this endpoint had
        # no self-scoping at all before (any authenticated read-only role
        # could pull every staff member's attendance), same gap Leave had
        # prior to its own self-service pass. Manager joined this tier
        # 2026-09 after losing full HR write access.
        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})

        staff_member = serializer.validated_data.get('staff_member')
        att_date = serializer.validated_data.get('date')
        status_value = serializer.validated_data.get('status')

        class_ids = self._resolve_teacher_class_ids(staff_member)
        if is_off_day_for_date(school_id, att_date, class_ids=class_ids, for_staff=True):
            off_types = off_day_types_for_date(school_id, att_date, class_ids=class_ids, for_staff=True)
            if status_value != StaffAttendance.Status.ON_LEAVE:
                serializer.validated_data['status'] = StaffAttendance.Status.ON_LEAVE
            note = serializer.validated_data.get('notes') or ''
            auto_note = f"Auto-marked ON_LEAVE (OFF day: {', '.join(off_types)})"
            serializer.validated_data['notes'] = f"{note} | {auto_note}".strip(' |')

        serializer.save(school_id=school_id, marked_by=self.request.user)

    @staticmethod
    def _resolve_teacher_class_ids(staff_member):
        if not staff_member or not staff_member.user_id:
            return []

        from academics.models import ClassSubject

        return list(
            ClassSubject.objects.filter(
                school_id=staff_member.school_id,
                teacher__user_id=staff_member.user_id,
                is_active=True,
            ).values_list('class_obj_id', flat=True).distinct()
        )

    @action(detail=False, methods=['post'])
    def bulk_mark(self, request):
        """Bulk mark attendance for multiple staff on a given date."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        records = request.data.get('records', [])
        att_date_raw = request.data.get('date')
        try:
            att_date = date.fromisoformat(str(att_date_raw))
        except Exception:
            return Response({'detail': 'Invalid date format. Use YYYY-MM-DD.'}, status=400)
        if not records or not att_date:
            return Response({'detail': 'date and records are required.'}, status=400)

        respect_calendar = request.data.get('respect_calendar', True)

        normalized_records = {}
        for record in records:
            staff_id = record.get('staff_member')
            att_status = record.get('status')
            if not staff_id or not att_status:
                continue

            normalized_records[int(staff_id)] = {
                'status': att_status,
                'check_in': record.get('check_in') or None,
                'check_out': record.get('check_out') or None,
                'notes': record.get('notes', ''),
            }

        if not normalized_records:
            return Response({'detail': 'No valid attendance records provided.'}, status=400)

        staff_ids = list(normalized_records.keys())
        staff_members = StaffMember.objects.filter(
            school_id=school_id,
            id__in=staff_ids,
        ).only('id', 'user_id', 'school_id')
        staff_map = {member.id: member for member in staff_members}

        teacher_class_cache = {}
        if respect_calendar:
            for staff_id, payload in normalized_records.items():
                member = staff_map.get(staff_id)
                class_ids = []
                if member and member.user_id:
                    if member.user_id not in teacher_class_cache:
                        teacher_class_cache[member.user_id] = self._resolve_teacher_class_ids(member)
                    class_ids = teacher_class_cache[member.user_id]

                if is_off_day_for_date(school_id, att_date, class_ids=class_ids, for_staff=True):
                    payload['status'] = StaffAttendance.Status.ON_LEAVE
                    off_types = off_day_types_for_date(school_id, att_date, class_ids=class_ids, for_staff=True)
                    extra_note = f"Auto-marked ON_LEAVE (OFF day: {', '.join(off_types)})"
                    payload['notes'] = f"{payload['notes']} | {extra_note}".strip(' |')
        existing_records = StaffAttendance.objects.filter(
            school_id=school_id,
            date=att_date,
            staff_member_id__in=staff_ids,
        )
        existing_by_staff = {rec.staff_member_id: rec for rec in existing_records}

        to_create = []
        to_update = []

        for staff_id, payload in normalized_records.items():
            existing = existing_by_staff.get(staff_id)
            if existing:
                existing.status = payload['status']
                existing.check_in = payload['check_in']
                existing.check_out = payload['check_out']
                existing.notes = payload['notes']
                existing.marked_by = request.user
                to_update.append(existing)
            else:
                to_create.append(StaffAttendance(
                    school_id=school_id,
                    staff_member_id=staff_id,
                    date=att_date,
                    status=payload['status'],
                    check_in=payload['check_in'],
                    check_out=payload['check_out'],
                    notes=payload['notes'],
                    marked_by=request.user,
                ))

        with transaction.atomic():
            if to_create:
                StaffAttendance.objects.bulk_create(to_create, batch_size=500)
            if to_update:
                StaffAttendance.objects.bulk_update(
                    to_update,
                    ['status', 'check_in', 'check_out', 'notes', 'marked_by'],
                    batch_size=500,
                )

        created = len(to_create)
        updated = len(to_update)

        return Response({
            'created': created,
            'updated': updated,
            'message': f'{created} created, {updated} updated.',
        })

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Attendance summary for a date range."""
        school_id = _resolve_school_id(request)
        if not school_id:
            return Response({'detail': 'No school selected.'}, status=400)

        date_from_raw = request.query_params.get('date_from')
        date_to_raw = request.query_params.get('date_to')
        if not date_from_raw or not date_to_raw:
            return Response({'detail': 'date_from and date_to are required.'}, status=400)

        try:
            date_from = date.fromisoformat(str(date_from_raw))
            date_to = date.fromisoformat(str(date_to_raw))
        except Exception:
            return Response({'detail': 'Invalid date format. Use YYYY-MM-DD.'}, status=400)

        if date_from > date_to:
            return Response({'detail': 'date_from cannot be after date_to.'}, status=400)

        staff_filter = {'school_id': school_id, 'is_active': True}

        # Self-service (2026-09): Teacher/Staff/Manager only ever get their
        # own summary row — this action previously ignored the
        # `staff_member` query param entirely and returned every staff
        # member's summary, same gap as get_queryset had (the Staff
        # dashboard widget already sends `staff_member=<own id>` and just
        # picks its own row out of the full-school response client-side).
        # Manager joined this tier 2026-09; admins can still pass
        # `staff_member` to scope the summary to one person.
        if is_own_only(request):
            staff_filter['user'] = request.user
        else:
            staff_member_param = request.query_params.get('staff_member')
            if staff_member_param:
                staff_filter['id'] = staff_member_param

        staff_members = list(
            StaffMember.objects.filter(**staff_filter)
            .only('id', 'first_name', 'last_name', 'employee_id', 'user_id', 'school_id')
        )
        if not staff_members:
            return Response([])

        staff_ids = [member.id for member in staff_members]
        aggregated_records = list(
            StaffAttendance.objects.filter(
                school_id=school_id,
                staff_member_id__in=staff_ids,
                date__gte=date_from,
                date__lte=date_to,
            ).values('staff_member_id', 'status').annotate(count=Count('id'))
        )

        by_staff = {}
        for row in aggregated_records:
            sid = row['staff_member_id']
            by_staff.setdefault(sid, {})[row['status']] = row['count']

        total_days_in_range = (date_to - date_from).days + 1
        summary = []

        for staff in staff_members:
            counts = by_staff.get(staff.id, {})
            present = counts.get(StaffAttendance.Status.PRESENT, 0)
            absent = counts.get(StaffAttendance.Status.ABSENT, 0)
            late = counts.get(StaffAttendance.Status.LATE, 0)
            half_day = counts.get(StaffAttendance.Status.HALF_DAY, 0)
            on_leave = counts.get(StaffAttendance.Status.ON_LEAVE, 0)

            class_ids = self._resolve_teacher_class_ids(staff)
            off_days = build_off_day_date_set(
                for_staff=True,
                school_id=school_id,
                date_from=date_from,
                date_to=date_to,
                class_ids=class_ids,
            )
            off_days_count = len(off_days)
            working_days = max(total_days_in_range - off_days_count, 0)

            recorded_days = present + absent + late + half_day + on_leave
            unmarked_working_days = max(working_days - recorded_days, 0)
            attendance_points = present + late + (half_day * 0.5)
            attendance_rate = round((attendance_points / working_days) * 100, 1) if working_days else None

            summary.append({
                'staff_member': staff.id,
                'staff_member__first_name': staff.first_name,
                'staff_member__last_name': staff.last_name,
                'staff_member__employee_id': staff.employee_id,
                'present': present,
                'absent': absent,
                'late': late,
                'half_day': half_day,
                'on_leave': on_leave,
                'total': recorded_days,
                'working_days': working_days,
                'off_days': off_days_count,
                'unmarked_working_days': unmarked_working_days,
                'attendance_rate': attendance_rate,
            })

        summary.sort(key=lambda item: (item.get('staff_member__first_name') or '').lower())
        return Response(summary)

    def _month_data(self, request):
        """The month asked for (year, month; optional department, staff_member, search)."""
        from rest_framework.exceptions import ValidationError
        from core.school_time import school_today
        from .attendance_month import build_month

        school_id = _resolve_school_id(request)
        if not school_id:
            raise ValidationError({'detail': 'No school selected.'})
        today = school_today(school_id)
        params = request.query_params

        def number(key, default=None):
            raw = params.get(key)
            if raw in (None, ''):
                return default
            try:
                return int(raw)
            except ValueError:
                raise ValidationError({'detail': f'{key} must be a number.'})

        year, month = number('year', today.year), number('month', today.month)
        if not (1 <= month <= 12 and 2000 <= year) or (year, month) > (today.year, today.month):
            raise ValidationError({'detail': 'Choose a month up to the current one.'})
        data = build_month(
            school_id, year, month,
            user=request.user if is_own_only(request) else None,
            staff_id=number('staff_member'), department_id=number('department'), search=params.get('search', ''),
        )
        return school_id, data

    @action(detail=False, methods=['get'])
    def month(self, request):
        """A whole month day by day, compared with the month before. Non-admins get their own row only."""
        return Response(self._month_data(request)[1])

    @action(detail=False, methods=['get'])
    def month_export(self, request):
        """The same month as a file: ?file=pdf (default) or xlsx. Not `format`, which DRF reserves."""
        from django.http import HttpResponse
        from schools.models import School
        from .attendance_month import render_pdf, render_xlsx

        kind = request.query_params.get('file', 'pdf').lower()
        if kind not in ('pdf', 'xlsx'):
            return Response({'detail': 'file must be pdf or xlsx.'}, status=400)
        school_id, data = self._month_data(request)
        school_name = School.objects.get(id=school_id).name
        if kind == 'pdf':
            content, mime = render_pdf(school_name, data), 'application/pdf'
        else:
            content = render_xlsx(school_name, data)
            mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        response = HttpResponse(content, content_type=mime)
        response['Content-Disposition'] = (
            f'attachment; filename="staff-attendance-{data["year"]}-{data["month"]:02d}.{kind}"'
        )
        return response


# ── Performance Appraisal ViewSet ────────────────────────────────────────────

class PerformanceAppraisalViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'hr'
    """CRUD for performance appraisals."""
    queryset = PerformanceAppraisal.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return PerformanceAppraisalCreateSerializer
        return PerformanceAppraisalSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = PerformanceAppraisal.objects.select_related(
            'school', 'staff_member', 'staff_member__department', 'reviewer',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        # Filters
        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(staff_member__first_name__icontains=search) |
                Q(staff_member__last_name__icontains=search) |
                Q(staff_member__employee_id__icontains=search)
            )

        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id, reviewer=self.request.user)


# ── Staff Qualification ViewSet ──────────────────────────────────────────────

class StaffQualificationViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'hr'
    """CRUD for staff qualifications."""
    queryset = StaffQualification.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]


    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return StaffQualificationCreateSerializer
        return StaffQualificationSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def get_queryset(self):
        queryset = StaffQualification.objects.select_related(
            'school', 'staff_member',
        )
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        q_type = self.request.query_params.get('qualification_type')
        if q_type:
            queryset = queryset.filter(qualification_type=q_type.upper())

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(staff_member__first_name__icontains=search) |
                Q(staff_member__last_name__icontains=search)
            )

        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)


# ── Staff Document ViewSet ───────────────────────────────────────────────────

class StaffDocumentViewSet(ModuleAccessMixin, TenantQuerySetMixin, viewsets.ModelViewSet):
    required_module = 'hr'
    """CRUD for staff documents."""
    queryset = StaffDocument.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOnlyOrReadOnly, HasSchoolAccess]
    # JSON for edits that only touch title/notes/expiry_date; multipart when the
    # request carries a new/replacement file (see create()/update() below).
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return StaffDocumentCreateSerializer
        return StaffDocumentSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['school_id'] = _resolve_school_id(self.request)
        return context

    def _upload_and_stamp_file_url(self, request, data):
        """
        If this request carries a `file` part, validate + upload it to Supabase
        storage and stamp the resulting URL onto `data['file_url']`. Returns an
        error Response to short-circuit on, or None to continue.

        `file_url` is a required model field set at creation time (unlike a
        profile photo, which starts blank and is filled in after the record
        already exists), so upload has to happen inline here rather than as a
        separate post-creation action like StaffMemberViewSet.upload_photo.
        """
        file = request.FILES.get('file')
        if not file:
            return None

        from core.storage import storage_service, validate_document_upload

        try:
            validate_document_upload(file)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        school_id = _resolve_school_id(request) or data.get('school') or data.get('school_id')
        staff_member_id = data.get('staff_member')
        ext = file.name.rsplit('.', 1)[-1].lower() if '.' in file.name else 'bin'
        filename = f"{uuid.uuid4().hex}.{ext}"

        try:
            url = storage_service.upload_file(
                file, folder=f"hr-documents/{school_id}/{staff_member_id}", filename=filename,
            )
        except Exception as e:
            return Response({'error': f'Failed to upload file: {e}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        data['file_url'] = url
        return None

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        error = self._upload_and_stamp_file_url(request, data)
        if error:
            return error
        if 'file_url' not in data or not data['file_url']:
            return Response({'error': 'A file is required.'}, status=status.HTTP_400_BAD_REQUEST)

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        data = request.data.copy()
        error = self._upload_and_stamp_file_url(request, data)
        if error:
            return error

        serializer = self.get_serializer(instance, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        from .document_intake import sync_qualification
        doc = serializer.instance
        # A person has now looked at this record, so it no longer needs review.
        if doc.scan_status == StaffDocument.ScanStatus.NEEDS_REVIEW:
            doc.scan_status, doc.scan_note = StaffDocument.ScanStatus.DONE, ''
            doc.save(update_fields=['scan_status', 'scan_note'])
        sync_qualification(doc, **{
            name: data.get(name)
            for name in ('institution', 'year_of_completion', 'grade_or_percentage') if name in data
        })
        return Response(self._full(doc.id))

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def _full(self, doc_id):
        doc = self.get_queryset().get(id=doc_id)
        return StaffDocumentSerializer(doc, context=self.get_serializer_context()).data

    def perform_destroy(self, instance):
        from .document_intake import delete_document
        delete_document(instance)

    @action(detail=False, methods=['post'], url_path='scan', parser_classes=[MultiPartParser, FormParser])
    def scan(self, request):
        """Image-only upload: store the file, create the record, and read the rest
        from the image. Body: staff_member, file, optional qualification (attach the
        file to a qualification that was typed earlier with no file)."""
        from core.storage import validate_document_upload
        from .document_intake import intake

        school_id = _resolve_school_id(request)
        staff = StaffMember.objects.filter(
            school_id=school_id, id=request.data.get('staff_member') or 0,
        ).first() if school_id else None
        if staff is None:
            return Response({'error': 'Choose a staff member.'}, status=status.HTTP_400_BAD_REQUEST)
        file = request.FILES.get('file')
        if not file:
            return Response({'error': 'A file is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_document_upload(file)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        qualification = None
        if request.data.get('qualification'):
            qualification = StaffQualification.objects.filter(
                id=request.data.get('qualification'), staff_member=staff, document__isnull=True,
            ).first()
            if qualification is None:
                return Response({'error': 'That qualification was not found.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            doc, duplicate = intake(staff, file, request.user, qualification=qualification)
        except Exception as e:
            return Response({'error': f'Failed to upload file: {e}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(
            {'duplicate': duplicate, 'document': self._full(doc.id) if doc is not None else None},
            status=status.HTTP_200_OK if duplicate else status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='rescan')
    def rescan(self, request, pk=None):
        """Read the image again (a record stuck on Reading, or one that needs review)."""
        from .document_intake import rescan

        doc = rescan(self.get_object())
        return Response({'duplicate': doc is None, 'document': self._full(doc.id) if doc is not None else None})

    def get_queryset(self):
        queryset = StaffDocument.objects.select_related(
            'school', 'staff_member', 'uploaded_by',
        ).prefetch_related('qualifications')
        if _is_school_header_rejected(self.request):
            return queryset.none()

        school_id = _resolve_school_id(self.request)
        if school_id:
            queryset = queryset.filter(school_id=school_id)
        elif not self.request.user.is_super_admin:
            tenant_schools = ensure_tenant_schools(self.request)
            if tenant_schools:
                queryset = queryset.filter(school_id__in=tenant_schools)
            else:
                return queryset.none()

        staff_member = self.request.query_params.get('staff_member')
        if staff_member:
            queryset = queryset.filter(staff_member_id=staff_member)

        doc_type = self.request.query_params.get('document_type')
        if doc_type:
            queryset = queryset.filter(document_type=doc_type.upper())

        scan_status = self.request.query_params.get('scan_status')
        if scan_status:
            queryset = queryset.filter(scan_status=scan_status.upper())

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(staff_member__first_name__icontains=search) |
                Q(staff_member__last_name__icontains=search) |
                Q(title__icontains=search)
            )

        if is_own_only(self.request):
            queryset = queryset.filter(staff_member__user=self.request.user)

        return queryset

    def perform_create(self, serializer):
        school_id = _resolve_school_id(self.request)
        if not school_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'detail': 'No school associated with your account.'})
        serializer.save(school_id=school_id)


class StaffRiskView(APIView):
    """AI Staff Attrition / Leave-Abuse Risk Predictor."""
    permission_classes = [IsAuthenticated, IsSchoolAdmin, HasSchoolAccess]

    def get(self, request):
        from .staff_risk_service import StaffRiskService

        school_id = _resolve_school_id(request)
        if not school_id:
            return Response(
                {'detail': 'No school context found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        window_days = int(request.query_params.get('window_days', 90))

        service = StaffRiskService(school_id)
        result = service.get_at_risk_staff(window_days=window_days)

        return Response(result)

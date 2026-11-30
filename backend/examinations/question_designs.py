"""Question designs saved for the whole school (Question Parts Phase 2, docs/QUESTION_PARTS_PHASE2.md).

Everyone in the school sees them; any teacher can save one; only the teacher who saved it, or a school admin or
principal, can rename or delete it (user decision 3). The content is stripped on the server, so a saved design never
carries one paper's questions or answers.
"""
from django.db import IntegrityError
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.mixins import TenantQuerySetMixin, ensure_tenant_school_id
from core.permissions import ADMIN_ROLES, HasSchoolAccess, ModuleAccessMixin, get_effective_role

from .models import QuestionDesign
from .paper_blocks.parts import strip_content, validate_parts_block

MAX_DESIGNS_PER_SCHOOL = 300


class QuestionDesignSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    can_change = serializers.SerializerMethodField()

    class Meta:
        model = QuestionDesign
        fields = ['id', 'name', 'parts', 'based_on', 'created_by', 'created_by_name', 'can_change', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_by', 'created_by_name', 'can_change', 'created_at', 'updated_at']

    def get_created_by_name(self, obj):
        user = obj.created_by
        return (user.get_full_name() or user.username) if user else ''

    def get_can_change(self, obj):
        request = self.context.get('request')
        return bool(request) and _may_change(request, obj)

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Give the design a name.')
        return value[:120]

    def validate_parts(self, value):
        to_fill = []
        errors = validate_parts_block({'type': 'custom', 'data': {'parts': value}}, to_fill)
        if errors:
            raise serializers.ValidationError(errors)
        return strip_content(value)

    def validate_based_on(self, value):
        return (value or '')[:40]


def _may_change(request, design) -> bool:
    return get_effective_role(request) in ADMIN_ROLES or design.created_by_id == request.user.id


class QuestionDesignViewSet(
    ModuleAccessMixin,
    TenantQuerySetMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    required_module = 'examinations'
    queryset = QuestionDesign.objects.select_related('created_by')
    serializer_class = QuestionDesignSerializer
    permission_classes = [IsAuthenticated, HasSchoolAccess]
    # A school keeps a few dozen designs: the picker shows them all at once.
    pagination_class = None

    def create(self, request, *args, **kwargs):
        school_id = ensure_tenant_school_id(request)
        if not school_id:
            return Response({'error': 'School ID is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if QuestionDesign.objects.filter(school_id=school_id).count() >= MAX_DESIGNS_PER_SCHOOL:
            return Response({'error': 'This school has reached its design limit. Delete designs no one uses.'},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            design = serializer.save(school_id=school_id, created_by=request.user)
        except IntegrityError:
            return Response({'name': ['A design with this name already exists. Choose another name.']},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(design).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        if not _may_change(self.request, serializer.instance):
            raise PermissionDenied('Only the teacher who saved this design, or an admin, can change it.')
        try:
            serializer.save()
        except IntegrityError:
            raise serializers.ValidationError({'name': ['A design with this name already exists. Choose another name.']})

    def perform_destroy(self, instance):
        if not _may_change(self.request, instance):
            raise PermissionDenied('Only the teacher who saved this design, or an admin, can delete it.')
        instance.delete()

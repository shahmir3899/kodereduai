from rest_framework import serializers
from decimal import Decimal
from core.mixins import ensure_tenant_school_id
from core.permissions import get_effective_role, get_teacher_combined_scope
from lms.models import Topic
from .class_names import section_exam_target
from .exam_off_days import looks_like_test
from .models import (
    ExamType, ExamGroup, Exam, ExamSubject, StudentMark, GradeScale,
    Question, ExamPaper, PaperQuestion, StudentResponse, QuestionStats, PaperUpload, PaperFeedback,
    StudentTermAssessment, Worksheet, WorksheetItem,
)


def _coerce_int(value, default=0, min_value=0):
    try:
        coerced = int(value)
    except (TypeError, ValueError):
        coerced = default
    return max(min_value, coerced)


def _coerce_decimal(value, default='0'):
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(str(default))


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {'true', '1', 'yes', 'y', 'on'}:
            return True
        if lowered in {'false', '0', 'no', 'n', 'off'}:
            return False
    return bool(value)



def check_leaving_draft(instance, data):
    """A paper or worksheet still being written (empty parts, allowed while it is a draft since the Structure
    step) cannot become Ready or Published until those parts are filled."""
    new_status = data.get('status')
    if instance is None or not new_status or new_status == 'DRAFT' or getattr(instance, 'status', None) != 'DRAFT':
        return
    from .paper_document import document_for_editor, print_problems
    problems = print_problems(instance, document_for_editor(instance)[0])
    if problems:
        raise serializers.ValidationError({'status': ['Some questions are still to fill.'] + problems[:20]})

class PaperStructureValidationMixin:
    """Shared normalization for ExamPaper structure/render options payloads."""

    def _normalize_structure(self, structure):
        if structure is None:
            return None
        if not isinstance(structure, list):
            raise serializers.ValidationError({'structure': 'structure must be a list of section objects.'})

        normalized = []
        for index, section in enumerate(structure):
            if not isinstance(section, dict):
                raise serializers.ValidationError({'structure': [f'Item at index {index} must be an object.']})

            key = str(section.get('key', '')).strip()
            if not key:
                raise serializers.ValidationError({'structure': [f'Item at index {index} requires key.']})

            entry_type = str(section.get('type', 'question_group') or 'question_group').strip().lower()
            if entry_type == 'divider':
                # A plain print-layout separator (e.g. "Section A") -- no marks/slots/
                # questions attach to it, so it's exempt from the question_type/slots checks.
                normalized.append({
                    'key': key,
                    'type': 'divider',
                    'title': str(section.get('title', '') or ''),
                })
                continue

            question_type = str(section.get('question_type', '')).strip().upper()
            if not question_type:
                raise serializers.ValidationError({'structure': [f'Item at index {index} requires question_type.']})

            slots_shown = _coerce_int(section.get('slots_shown', 0), default=0, min_value=0)
            slots_counted = _coerce_int(
                section.get('slots_counted', slots_shown),
                default=slots_shown,
                min_value=0,
            )
            marks_per_question = _coerce_decimal(section.get('marks_per_question', '0'), default='0')

            normalized.append({
                'key': key,
                'type': 'question_group',
                'title': str(section.get('title', '') or ''),
                'instruction': str(section.get('instruction', '') or ''),
                'question_type': question_type,
                'slots_shown': slots_shown,
                'slots_counted': slots_counted,
                'marks_per_question': str(marks_per_question),
            })

        return normalized

    def _normalize_render_options(self, render_options):
        if render_options is None:
            return None
        if not isinstance(render_options, dict):
            raise serializers.ValidationError({'render_options': 'render_options must be an object.'})

        normalized = dict(render_options)
        if 'answer_lines' in normalized:
            normalized['answer_lines'] = _coerce_bool(normalized.get('answer_lines'))
        return normalized


# ── ExamType ──────────────────────────────────────────────────

class ExamTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamType
        fields = [
            'id', 'school', 'name', 'weight', 'is_final', 'is_test',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']


class ExamTypeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamType
        # id is in the reply so a caller can select the type it just made (the exam wizards do).
        fields = ['id', 'name', 'weight', 'is_final', 'is_test']
        read_only_fields = ['id']

    def validate(self, data):
        is_final = data.get('is_final', getattr(self.instance, 'is_final', False))
        is_test = data.get('is_test', getattr(self.instance, 'is_test', False))
        if is_final and is_test:
            raise serializers.ValidationError({'is_test': 'A test cannot be a final exam. Choose one of them.'})
        if self.instance is None and 'is_test' not in data:
            # An app from before this setting: go by the name, as off days did for it.
            data['is_test'] = not is_final and looks_like_test(data.get('name'))
        return data

    def validate_name(self, value):
        school_id = self.context.get('school_id')
        if school_id:
            qs = ExamType.objects.filter(school_id=school_id, name=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('An exam type with this name already exists.')
        return value


# ── Exam ──────────────────────────────────────────────────────

class ExamSerializer(serializers.ModelSerializer):
    exam_type_name = serializers.CharField(source='exam_type.name', read_only=True)
    is_test = serializers.BooleanField(source='exam_type.is_test', read_only=True)
    class_name = serializers.SerializerMethodField()
    academic_year_name = serializers.CharField(source='academic_year.name', read_only=True)
    term_name = serializers.CharField(source='term.name', read_only=True, default=None)
    subjects_count = serializers.IntegerField(read_only=True, default=0)
    exam_group = serializers.PrimaryKeyRelatedField(read_only=True)
    exam_group_name = serializers.CharField(source='exam_group.name', read_only=True, default=None)
    marks_entered_count = serializers.IntegerField(read_only=True, default=0)
    marks_expected_count = serializers.SerializerMethodField()
    marks_entry_complete = serializers.SerializerMethodField()

    def get_class_name(self, obj):
        if obj.session_class_id:
            return obj.session_class.label
        session_name = getattr(obj, 'session_display_name', None)
        if session_name:
            section = getattr(obj, 'session_display_section', None)
            return f"{session_name} - {section}" if section else session_name
        # A year without session classes: two master sections would otherwise both read "Class 1".
        cls = obj.class_obj
        return f'{cls.name} - {cls.section}' if cls.section else cls.name

    def get_marks_expected_count(self, obj):
        # subjects_count/enrolled_count come from the ExamViewSet/ExamGroupViewSet
        # annotations (_annotate_marks_completion) -- 0 if the instance wasn't
        # fetched through get_queryset (e.g. a bare unsaved instance).
        return getattr(obj, 'subjects_count', 0) * getattr(obj, 'enrolled_count', 0)

    def get_marks_entry_complete(self, obj):
        expected = self.get_marks_expected_count(obj)
        return expected > 0 and getattr(obj, 'marks_entered_count', 0) >= expected

    class Meta:
        model = Exam
        fields = [
            'id', 'school', 'academic_year', 'academic_year_name',
            'term', 'term_name', 'exam_type', 'exam_type_name', 'is_test',
            'class_obj', 'session_class', 'class_name', 'exam_group', 'exam_group_name',
            'name', 'start_date', 'end_date', 'status', 'schedule_published_at',
            'subjects_count', 'marks_entered_count', 'marks_expected_count',
            'marks_entry_complete', 'fail_threshold_subjects',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']


class ExamCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exam
        fields = [
            'academic_year', 'term', 'exam_type', 'class_obj', 'session_class',
            'name', 'start_date', 'end_date', 'status',
            'fail_threshold_subjects',
        ]

    def validate(self, data):
        section = data.pop('session_class', None)
        if self.instance is None and section:
            # Fixed once the exam exists: its subjects and marks belong to the section it was made for.
            found, section_only = section_exam_target(
                self.context.get('school_id'), data['academic_year'].id, section.id)
            if not found or found.class_obj_id != data['class_obj'].id:
                raise serializers.ValidationError(
                    {'session_class': 'Section is invalid for this class and academic year.'})
            if section_only:
                data['session_class'] = found
        if data.get('start_date') and data.get('end_date'):
            if data['start_date'] > data['end_date']:
                raise serializers.ValidationError(
                    {'end_date': 'End date must be on or after start date.'}
                )
        # PUBLISHED means "results announced". Setting it through a plain edit skipped the
        # announce step (marks-complete check, parent notifications), and both the web and
        # phone edit forms offered it as an ordinary status. Unchanged PUBLISHED is fine:
        # the web edit form sends the current status back on every save.
        if 'status' in data:
            published = Exam.Status.PUBLISHED
            current = getattr(self.instance, 'status', None)
            new = data['status']
            if new == published and current != published:
                raise serializers.ValidationError(
                    {'status': 'Results are published with Announce Results, not by editing the status.'}
                )
            if current == published and new != published:
                raise serializers.ValidationError(
                    {'status': 'Results are announced. Use Withdraw Results (Unpublish Results) to change this.'}
                )
        return data


class BulkTestEntrySerializer(serializers.Serializer):
    subject_id = serializers.IntegerField()
    name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    exam_date = serializers.DateField()
    total_marks = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, min_value=Decimal('0.01'), default=Decimal('100.00'))
    start_time = serializers.TimeField(required=False, allow_null=True)
    end_time = serializers.TimeField(required=False, allow_null=True)

    def validate(self, data):
        if data.get('start_time') and data.get('end_time') and data['start_time'] > data['end_time']:
            raise serializers.ValidationError(
                {'end_time': 'End time must be on or after start time.'}
            )
        return data


class BulkTestRequestSerializer(serializers.Serializer):
    academic_year = serializers.IntegerField()
    term = serializers.IntegerField(required=False, allow_null=True)
    exam_type = serializers.IntegerField()
    class_obj = serializers.IntegerField()
    session_class = serializers.IntegerField(required=False, allow_null=True)
    tests = BulkTestEntrySerializer(many=True, min_length=1)

    def validate(self, data):
        seen_subject_ids = set()
        duplicates = []
        for row in data['tests']:
            subject_id = row['subject_id']
            if subject_id in seen_subject_ids:
                duplicates.append(subject_id)
            seen_subject_ids.add(subject_id)
        if duplicates:
            raise serializers.ValidationError({
                'tests': f'Duplicate subject selections are not allowed: {sorted(set(duplicates))}.'
            })
        return data


# ── ExamSubject ───────────────────────────────────────────────

class ExamSubjectSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_code = serializers.CharField(source='subject.code', read_only=True)
    exam_name = serializers.CharField(source='exam.name', read_only=True)
    exam_group = serializers.IntegerField(source='exam.exam_group_id', read_only=True, allow_null=True)
    exam_group_name = serializers.CharField(source='exam.exam_group.name', read_only=True, default='')
    class_obj = serializers.IntegerField(source='exam.class_obj_id', read_only=True)
    # Not the questions themselves: this list is open to more people than may see an unsat paper.
    has_marking_scheme = serializers.SerializerMethodField()

    def get_has_marking_scheme(self, obj):
        return bool(obj.marking_scheme)

    class Meta:
        model = ExamSubject
        fields = [
            'id', 'school', 'exam', 'exam_name', 'exam_group', 'exam_group_name', 'class_obj', 'has_marking_scheme',
            'subject', 'subject_name', 'subject_code',
            'total_marks', 'passing_marks', 'exam_date', 'start_time', 'end_time',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']


class ExamSubjectCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamSubject
        fields = ['exam', 'subject', 'total_marks', 'passing_marks', 'exam_date', 'start_time', 'end_time']

    def validate(self, data):
        if data.get('passing_marks') and data.get('total_marks'):
            if data['passing_marks'] > data['total_marks']:
                raise serializers.ValidationError(
                    {'passing_marks': 'Passing marks cannot exceed total marks.'}
                )
        school_id = self.context.get('school_id')
        exam = data.get('exam')
        subject = data.get('subject')
        if school_id and exam and subject:
            qs = ExamSubject.objects.filter(
                school_id=school_id, exam=exam, subject=subject,
            )
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    'This subject is already added to the exam.'
                )
        return data


# ── StudentMark ───────────────────────────────────────────────

class StudentMarkSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.name', read_only=True)
    # Roll from the mark's own enrollment (the exam year), not the current one.
    student_roll_number = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source='exam_subject.subject.name', read_only=True)
    total_marks = serializers.DecimalField(
        source='exam_subject.total_marks', read_only=True,
        max_digits=6, decimal_places=2,
    )
    passing_marks = serializers.DecimalField(
        source='exam_subject.passing_marks', read_only=True,
        max_digits=6, decimal_places=2,
    )
    percentage = serializers.FloatField(read_only=True)
    is_pass = serializers.BooleanField(read_only=True)

    class Meta:
        model = StudentMark
        fields = [
            'id', 'school', 'exam_subject', 'student', 'enrollment',
            'student_name', 'student_roll_number',
            'subject_name', 'total_marks', 'passing_marks',
            'marks_obtained', 'question_marks', 'is_absent', 'remarks',
            'percentage', 'is_pass',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'question_marks', 'created_at', 'updated_at']

    def get_student_roll_number(self, obj):
        from academic_sessions.roster import placement_roll

        return placement_roll(obj.enrollment, obj.student)


class StudentMarkCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentMark
        fields = ['exam_subject', 'student', 'marks_obtained', 'is_absent', 'remarks']

    def validate(self, data):
        exam_subject = data.get('exam_subject')
        marks = data.get('marks_obtained')
        if marks is not None and exam_subject:
            if marks < 0:
                raise serializers.ValidationError(
                    {'marks_obtained': 'Marks cannot be negative.'}
                )
            if marks > exam_subject.total_marks:
                raise serializers.ValidationError(
                    {'marks_obtained': f'Marks cannot exceed total marks ({exam_subject.total_marks}).'}
                )
        # Check unique_together (school, exam_subject, student)
        school_id = self.context.get('school_id')
        student = data.get('student')
        if school_id and exam_subject and student and not self.instance:
            if StudentMark.objects.filter(
                school_id=school_id, exam_subject=exam_subject, student=student,
            ).exists():
                raise serializers.ValidationError(
                    'A mark already exists for this student and exam subject.'
                )
        return data

    def _resolve_enrollment(self, exam_subject, student):
        from academic_sessions.models import StudentEnrollment

        return StudentEnrollment.objects.filter(
            school_id=exam_subject.school_id,
            student=student,
            academic_year_id=exam_subject.exam.academic_year_id,
            class_obj_id=exam_subject.exam.class_obj_id,
        ).order_by('-is_active', '-created_at').first()

    def create(self, validated_data):
        exam_subject = validated_data['exam_subject']
        student = validated_data['student']
        enrollment = self._resolve_enrollment(exam_subject, student)
        if enrollment:
            validated_data['enrollment'] = enrollment
        return super().create(validated_data)

    def update(self, instance, validated_data):
        exam_subject = validated_data.get('exam_subject', instance.exam_subject)
        student = validated_data.get('student', instance.student)
        enrollment = self._resolve_enrollment(exam_subject, student)
        instance.enrollment = enrollment
        return super().update(instance, validated_data)


class StudentMarkBulkEntrySerializer(serializers.Serializer):
    exam_subject_id = serializers.IntegerField()
    marks = serializers.ListField(
        child=serializers.DictField(),
        help_text="List of {student_id, marks_obtained or question_marks {key: marks}, is_absent, remarks}",
    )


# ── GradeScale ────────────────────────────────────────────────

class GradeScaleSerializer(serializers.ModelSerializer):
    class Meta:
        model = GradeScale
        fields = [
            'id', 'school', 'grade_label',
            'min_percentage', 'max_percentage', 'gpa_points',
            'order', 'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']


class GradeScaleCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = GradeScale
        fields = ['grade_label', 'min_percentage', 'max_percentage', 'gpa_points', 'order']

    def validate_grade_label(self, value):
        school_id = self.context.get('school_id')
        if school_id:
            # Deleted grades are only deactivated; create() revives them, so they must not block the label.
            qs = GradeScale.objects.filter(school_id=school_id, grade_label=value, is_active=True)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('A grade with this label already exists.')
        return value

    def validate(self, data):
        if data.get('min_percentage') is not None and data.get('max_percentage') is not None:
            if data['min_percentage'] > data['max_percentage']:
                raise serializers.ValidationError(
                    {'min_percentage': 'Min percentage cannot exceed max percentage.'}
                )
        return data


# ── ExamGroup ────────────────────────────────────────────────

class ExamGroupSerializer(serializers.ModelSerializer):
    exam_type_name = serializers.CharField(source='exam_type.name', read_only=True)
    is_test = serializers.BooleanField(source='exam_type.is_test', read_only=True)
    exam_type_weight = serializers.DecimalField(
        source='exam_type.weight', read_only=True, max_digits=5, decimal_places=2,
    )
    academic_year_name = serializers.CharField(source='academic_year.name', read_only=True)
    term_name = serializers.CharField(source='term.name', read_only=True, default=None)
    classes_count = serializers.IntegerField(read_only=True, default=0)
    exams = ExamSerializer(many=True, read_only=True, source='_prefetched_active_exams')

    class Meta:
        model = ExamGroup
        fields = [
            'id', 'school', 'academic_year', 'academic_year_name',
            'term', 'term_name', 'exam_type', 'exam_type_name', 'exam_type_weight', 'is_test',
            'name', 'description', 'start_date', 'end_date',
            'classes_count', 'exams', 'auto_off_days', 'off_after_last_paper',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'created_at', 'updated_at']


class ExamGroupCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamGroup
        fields = ['academic_year', 'term', 'exam_type', 'name', 'description', 'start_date', 'end_date',
                  'auto_off_days', 'off_after_last_paper']

    def validate(self, data):
        # Fall back to the existing instance's values for fields a partial_update
        # (e.g. just {'end_date': ...} when shrinking the date-sheet range) didn't
        # submit -- data.get(...) alone would raise a bare KeyError below on those,
        # since name/academic_year are otherwise unconditionally required.
        start_date = data.get('start_date', self.instance.start_date if self.instance else None)
        end_date = data.get('end_date', self.instance.end_date if self.instance else None)
        if start_date and end_date and start_date > end_date:
            raise serializers.ValidationError(
                {'end_date': 'End date must be on or after start date.'}
            )
        school_id = self.context.get('school_id')
        if school_id:
            name = data.get('name', self.instance.name if self.instance else None)
            academic_year = data.get('academic_year', self.instance.academic_year_id if self.instance else None)
            qs = ExamGroup.objects.filter(
                school_id=school_id, name=name, academic_year=academic_year,
            )
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    'An exam group with this name already exists for this academic year.'
                )
        return data


class ClassSubjectSelectionSerializer(serializers.Serializer):
    """One class's (or section's) subject restriction within
    ExamGroupWizardCreateSerializer.class_subjects -- class_id or session_class_id."""
    class_id = serializers.IntegerField(required=False)
    session_class_id = serializers.IntegerField(required=False)
    subject_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list,
    )


class ExamGroupWizardCreateSerializer(serializers.Serializer):
    """Accepts group details + class IDs for the wizard-create action."""
    academic_year = serializers.IntegerField()
    term = serializers.IntegerField(required=False, allow_null=True)
    exam_type = serializers.IntegerField()
    name = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    class_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list,
    )
    session_class_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list,
        help_text="Sections to create exams for. A section of a class split into several "
                  "sections gets its own section-only exam; the only section of a class "
                  "gets an ordinary whole-class exam.",
    )
    class_subjects = serializers.ListField(
        child=ClassSubjectSelectionSerializer(),
        required=False,
        default=list,
        help_text="Optional: per-class subject restriction, e.g. "
                   "[{'class_id': 1, 'subject_ids': [10, 11]}, ...]. A class omitted here "
                   "keeps the default of every ClassSubject assigned to it; a class listed "
                   "with an empty subject_ids gets none (deliberate, not a fallback).",
    )
    default_total_marks = serializers.DecimalField(
        max_digits=6, decimal_places=2, default=100.00, required=False,
    )
    default_passing_marks = serializers.DecimalField(
        max_digits=6, decimal_places=2, default=33.00, required=False,
    )
    fail_threshold_subjects = serializers.IntegerField(
        default=3, required=False, min_value=1,
        help_text="Applied to every Exam this wizard creates: fail overall if this "
                   "many subjects (or more) are failed.",
    )
    date_sheet = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        default=list,
        help_text="List of {class_id | session_class_id, subject_id, exam_date, start_time, end_time} entries",
    )
    auto_off_days = serializers.BooleanField(required=False, allow_null=True, default=None)
    off_after_last_paper = serializers.BooleanField(required=False, allow_null=True, default=None)

    def validate(self, data):
        if not data.get('class_ids') and not data.get('session_class_ids'):
            raise serializers.ValidationError({'class_ids': 'Select at least one class.'})
        if data.get('start_date') and data.get('end_date'):
            if data['start_date'] > data['end_date']:
                raise serializers.ValidationError(
                    {'end_date': 'End date must be on or after start date.'}
                )
        return data


class DateSheetEntrySerializer(serializers.Serializer):
    exam_subject_id = serializers.IntegerField()
    exam_date = serializers.DateField(allow_null=True, required=False)
    start_time = serializers.TimeField(allow_null=True, required=False)
    end_time = serializers.TimeField(allow_null=True, required=False)


class DateSheetUpdateSerializer(serializers.Serializer):
    """Bulk-update exam_date/start_time/end_time on ExamSubjects."""
    date_sheet = serializers.ListField(
        child=DateSheetEntrySerializer(),
        help_text="List of {exam_subject_id, exam_date, start_time, end_time} entries",
    )


# ===========================================
# Question Paper Builder Serializers
# ===========================================


class QuestionSerializer(serializers.ModelSerializer):
    """Serializer for Question model."""
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    exam_type_name = serializers.CharField(source='exam_type.name', read_only=True, allow_null=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True, allow_null=True)
    tested_topics = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    real_difficulty = serializers.FloatField(source='stats.real_difficulty', read_only=True, allow_null=True)
    
    # NEW: Curriculum topics - read-only expanded details + write support via list of IDs
    tested_topics_details = serializers.SerializerMethodField()
    
    def get_tested_topics_details(self, obj):
        """Return full topic details."""
        return [
            {
                'id': t.id,
                'title': t.title,
                'chapter_number': t.chapter.chapter_number,
                'topic_number': t.topic_number,
                'chapter_title': t.chapter.title,
                'book_title': t.chapter.book.title,
            }
            for t in obj.tested_topics.select_related('chapter', 'chapter__book').all()
        ]

    class Meta:
        model = Question
        fields = [
            'id', 'school', 'subject', 'subject_name', 'exam_type', 'exam_type_name',
            'question_text', 'question_image_url', 'question_type', 'difficulty_level', 'bloom_level',
            'marks', 'option_a', 'option_b', 'option_c', 'option_d',
            # Diagram Mode -- read-only here too (only /diagram/ and /remove_diagram/
            # write these; see QuestionCreateUpdateSerializer's own omission of them).
            'option_a_image_url', 'option_b_image_url', 'option_c_image_url', 'option_d_image_url',
            'correct_answer', 'answer_text', 'answer_image_url', 'type_data', 'tested_topics',
            'source_content_block', 'paper_use_count', 'last_used_in', 'last_used_at',
            'is_ai_generated', 'verified_by', 'verified_at',
            'tested_topics_details', 'real_difficulty',
            'created_by', 'created_by_name', 'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'school', 'created_by', 'created_by_name', 'created_at', 'updated_at',
            'tested_topics_details', 'real_difficulty',
            'option_a_image_url', 'option_b_image_url', 'option_c_image_url', 'option_d_image_url',
            'answer_image_url',
        ]


class StudentResponseSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.name', read_only=True)
    question_text = serializers.CharField(source='question.question_text', read_only=True)

    class Meta:
        model = StudentResponse
        fields = [
            'id', 'student', 'student_name', 'question', 'question_text', 'exam_paper',
            'response_text', 'marks_awarded', 'is_correct', 'time_taken_seconds', 'submitted_at',
        ]
        read_only_fields = ['id', 'submitted_at', 'student_name', 'question_text']


class StudentResponseEntrySerializer(serializers.Serializer):
    question = serializers.IntegerField()
    response_text = serializers.CharField(required=False, allow_blank=True, default='')
    marks_awarded = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True)
    is_correct = serializers.BooleanField(required=False, allow_null=True)
    time_taken_seconds = serializers.IntegerField(required=False, allow_null=True, min_value=0)


class StudentResponseBulkSubmitSerializer(serializers.Serializer):
    student = serializers.IntegerField()
    exam_paper = serializers.IntegerField()
    responses = StudentResponseEntrySerializer(many=True, min_length=1)

    def validate(self, attrs):
        from students.models import Student

        try:
            exam_paper = ExamPaper.objects.select_related('school').get(id=attrs['exam_paper'])
        except ExamPaper.DoesNotExist as exc:
            raise serializers.ValidationError({'exam_paper': 'Exam paper not found.'}) from exc

        try:
            student = Student.objects.get(id=attrs['student'])
        except Student.DoesNotExist as exc:
            raise serializers.ValidationError({'student': 'Student not found.'}) from exc

        if student.school_id != exam_paper.school_id:
            raise serializers.ValidationError({'student': 'Student must belong to the same school as the exam paper.'})

        question_ids = [entry['question'] for entry in attrs['responses']]
        if len(question_ids) != len(set(question_ids)):
            raise serializers.ValidationError({'responses': 'Duplicate question IDs are not allowed in a single submission.'})

        paper_question_ids = set(exam_paper.paper_questions.values_list('question_id', flat=True))
        invalid_question_ids = [question_id for question_id in question_ids if question_id not in paper_question_ids]
        if invalid_question_ids:
            raise serializers.ValidationError({'responses': f'Questions not linked to this paper: {sorted(invalid_question_ids)}.'})

        attrs['exam_paper_obj'] = exam_paper
        attrs['student_obj'] = student
        return attrs


class QuestionCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating questions."""
    tested_topics = serializers.PrimaryKeyRelatedField(
        many=True,
        required=False,
        queryset=Topic.objects.filter(is_active=True).select_related('chapter__book'),
    )

    class Meta:
        model = Question
        fields = [
            # 'id' is required here (not just implicit) -- ModelSerializer only
            # auto-includes it when `fields` isn't spelled out, and this list is.
            # Its absence meant a create response never carried the new row's id --
            # QuestionsPage.jsx's post-create tag-attach (`response.data.id`) was
            # silently a no-op, and Diagram Mode's "create on first attach" flow
            # (QuestionSlotEditor.jsx) needs this id immediately after create too.
            'id', 'subject', 'exam_type', 'question_text', 'question_image_url',
            'question_type', 'difficulty_level', 'bloom_level', 'marks',
            'option_a', 'option_b', 'option_c', 'option_d', 'correct_answer',
            'answer_text', 'type_data', 'tested_topics',
            'source_content_block', 'is_ai_generated', 'verified_by', 'verified_at',
        ]

    def validate(self, data):
        errors = {}

        question_type = str(
            data.get('question_type') or getattr(self.instance, 'question_type', 'SHORT')
        ).upper()
        subject = data.get('subject') or getattr(self.instance, 'subject', None)
        type_data = data.get('type_data', getattr(self.instance, 'type_data', {})) or {}
        answer_text = data.get('answer_text', getattr(self.instance, 'answer_text', ''))
        correct_answer = data.get('correct_answer', getattr(self.instance, 'correct_answer', ''))

        if not isinstance(type_data, dict):
            errors['type_data'] = 'type_data must be a JSON object.'

        if question_type == 'MCQ':
            option_a = data.get('option_a', getattr(self.instance, 'option_a', ''))
            option_b = data.get('option_b', getattr(self.instance, 'option_b', ''))
            option_c = data.get('option_c', getattr(self.instance, 'option_c', ''))
            option_d = data.get('option_d', getattr(self.instance, 'option_d', ''))
            if not (str(option_a).strip() and str(option_b).strip()):
                errors['option_a'] = 'MCQ requires at least options A and B.'
            if str(correct_answer).strip() and str(correct_answer).strip().upper() not in {'A', 'B', 'C', 'D'}:
                errors['correct_answer'] = 'MCQ correct_answer must be one of A/B/C/D.'
            answer_key = str(correct_answer).strip().upper()
            option_map = {'A': option_a, 'B': option_b, 'C': option_c, 'D': option_d}
            if answer_key in option_map and not str(option_map[answer_key]).strip():
                errors['correct_answer'] = f'MCQ correct_answer {answer_key} requires option {answer_key} text.'

        elif question_type == 'TRUE_FALSE':
            if str(correct_answer).strip().lower() not in {'true', 'false'}:
                errors['correct_answer'] = 'TRUE_FALSE correct_answer must be TRUE or FALSE.'

        # FILL_BLANK accepted_answers is optional -- a blank can be created without a
        # known answer and filled in later; grading just can't auto-check it until set.

        elif question_type == 'MATCHING':
            left_items = type_data.get('left_items') if isinstance(type_data, dict) else None
            right_items = type_data.get('right_items') if isinstance(type_data, dict) else None
            pairs = type_data.get('pairs') if isinstance(type_data, dict) else None
            if not isinstance(left_items, list) or len(left_items) < 2:
                errors['type_data'] = 'MATCHING requires type_data.left_items with at least two entries.'
            elif not isinstance(right_items, list) or len(right_items) < 2:
                errors['type_data'] = 'MATCHING requires type_data.right_items with at least two entries.'
            elif not isinstance(pairs, list) or len(pairs) < 2:
                errors['type_data'] = 'MATCHING requires type_data.pairs with at least two mappings.'

        topics = data.get('tested_topics', None)
        if topics is None and self.instance:
            topics = self.instance.tested_topics.select_related('chapter__book').all()
        if subject and topics:
            invalid_topic_ids = [
                topic.id for topic in topics
                if topic.chapter.book.subject_id != subject.id
            ]
            if invalid_topic_ids:
                errors['tested_topics'] = (
                    'All tested_topics must belong to the same subject as the question. '
                    f'Invalid topic IDs: {invalid_topic_ids}'
                )

        request = self.context.get('request')
        if request and get_effective_role(request) == 'TEACHER' and subject:
            school_id = ensure_tenant_school_id(request) or request.user.school_id
            scope = get_teacher_combined_scope(request, school_id=school_id)
            allowed_subject_ids = {
                subj_id
                for subj_ids in scope.get('class_subject_map', {}).values()
                for subj_id in subj_ids
            }
            if subject.id not in allowed_subject_ids:
                errors['subject'] = 'You can only create or edit questions for your assigned subjects.'

        if errors:
            raise serializers.ValidationError(errors)

        return data


class PaperQuestionSerializer(serializers.ModelSerializer):
    """Serializer for PaperQuestion through model."""
    question_text = serializers.SerializerMethodField()
    question_type = serializers.SerializerMethodField()
    option_a = serializers.SerializerMethodField()
    option_b = serializers.SerializerMethodField()
    option_c = serializers.SerializerMethodField()
    option_d = serializers.SerializerMethodField()
    question_image_url = serializers.SerializerMethodField()
    answer_text = serializers.SerializerMethodField()
    correct_answer = serializers.SerializerMethodField()
    difficulty_level = serializers.SerializerMethodField()
    type_data = serializers.SerializerMethodField()
    question_snapshot = serializers.JSONField(read_only=True)
    marks = serializers.SerializerMethodField()
    bloom_level = serializers.SerializerMethodField()

    class Meta:
        model = PaperQuestion
        fields = [
            'id', 'question', 'question_order', 'section_key', 'marks_override', 'marks',
            'question_text', 'question_type', 'option_a', 'option_b',
            'option_c', 'option_d', 'question_image_url', 'answer_text',
            'correct_answer', 'difficulty_level', 'type_data', 'bloom_level',
            'question_snapshot', 'created_at',
        ]

    def get_bloom_level(self, obj):
        # Not in the question snapshot; read from the bank question (the paper's Bloom chart uses it).
        return obj.question.bloom_level or ''

    def get_marks(self, obj):
        """Return override marks or default question marks."""
        return obj.get_marks()

    def _snapshot_value(self, obj, key, fallback=''):
        return obj.get_question_data().get(key, fallback)

    def get_question_text(self, obj):
        return self._snapshot_value(obj, 'question_text')

    def get_question_type(self, obj):
        return self._snapshot_value(obj, 'question_type')

    def get_option_a(self, obj):
        return self._snapshot_value(obj, 'option_a')

    def get_option_b(self, obj):
        return self._snapshot_value(obj, 'option_b')

    def get_option_c(self, obj):
        return self._snapshot_value(obj, 'option_c')

    def get_option_d(self, obj):
        return self._snapshot_value(obj, 'option_d')

    def get_question_image_url(self, obj):
        return self._snapshot_value(obj, 'question_image_url', None)

    def get_answer_text(self, obj):
        return self._snapshot_value(obj, 'answer_text')

    def get_correct_answer(self, obj):
        return self._snapshot_value(obj, 'correct_answer')

    def get_difficulty_level(self, obj):
        return self._snapshot_value(obj, 'difficulty_level')

    def get_type_data(self, obj):
        return self._snapshot_value(obj, 'type_data', {})


def paper_maker_name(user):
    """Who made a paper, as the papers list shows it: the full name, else the username."""
    if user is None:
        return None
    return (user.get_full_name() or '').strip() or user.username


class ExamPaperSerializer(serializers.ModelSerializer):
    """Serializer for ExamPaper with nested questions."""
    class_name = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    exam_name = serializers.CharField(source='exam.name', read_only=True, allow_null=True)
    generated_by_name = serializers.CharField(source='generated_by.username', read_only=True, allow_null=True)
    made_by_name = serializers.SerializerMethodField()
    paper_questions = PaperQuestionSerializer(many=True, read_only=True)
    question_count = serializers.IntegerField(read_only=True)
    calculated_total_marks = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)
    structure_marks_total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    marks_reconciled = serializers.SerializerMethodField()
    uses_blocks = serializers.SerializerMethodField()
    exam_total_marks = serializers.SerializerMethodField()

    # NEW: Curriculum alignment - read-only expanded details
    lesson_plans_details = serializers.SerializerMethodField()
    covered_topics = serializers.SerializerMethodField()
    question_topics_summary = serializers.SerializerMethodField()
    overused_questions = serializers.SerializerMethodField()

    def get_class_name(self, obj):
        from .paper_document import resolve_exam_paper_class_name
        return resolve_exam_paper_class_name(obj)

    def get_uses_blocks(self, obj):
        """Made with the block-based editor: printed on the device, not by generate-pdf."""
        return bool((obj.document or {}).get('blocks'))

    def get_exam_total_marks(self, obj):
        """What the linked exam says this subject is out of; None when no exam is linked."""
        if obj.exam_subject_id:
            return obj.exam_subject.total_marks
        if not obj.exam_id:
            return None
        if hasattr(obj, 'linked_exam_total'):  # the list's own query, to save one per paper
            return obj.linked_exam_total
        return ExamSubject.objects.filter(
            exam_id=obj.exam_id, subject_id=obj.subject_id, is_active=True).values_list('total_marks', flat=True).first()

    def get_marks_reconciled(self, obj):
        """Whether structure_marks_total matches total_marks -- mirrors the
        client-side confirm check in QuestionPaperBuilderPage's step 2->3
        transition, persisted here so a dismissed/skipped confirm is still
        visible on any later read of the paper (e.g. a resumed draft, or
        before export/publish)."""
        total = obj.total_marks or 0
        if not total:
            return True
        return obj.structure_marks_total == total

    def get_lesson_plans_details(self, obj):
        """Return lesson plan details."""
        return [
            {
                'id': lp.id,
                'title': lp.title,
                'lesson_date': lp.lesson_date,
                'class': lp.class_obj.name,
                'subject': lp.subject.name,
            }
            for lp in obj.lesson_plans.select_related('class_obj', 'subject').all()
        ]
    
    def get_covered_topics(self, obj):
        """Topics tested via questions."""
        return [
            {
                'id': t.id,
                'chapter_number': t.chapter.chapter_number,
                'topic_number': t.topic_number,
                'title': t.title,
            }
            for t in obj.covered_topics
        ]
    
    def get_question_topics_summary(self, obj):
        """Question count per topic."""
        return obj.question_topics_summary

    def get_overused_questions(self, obj):
        return [
            {
                'question_id': paper_question.question_id,
                'paper_use_count': paper_question.question.paper_use_count,
            }
            for paper_question in obj.paper_questions.select_related('question').all()
            if paper_question.question.paper_use_count > 3
        ]

    class Meta:
        model = ExamPaper
        fields = [
            'id', 'school', 'exam', 'exam_name', 'exam_subject',
            'class_obj', 'class_name', 'subject', 'subject_name',
            'paper_title', 'instructions', 'structure', 'render_options', 'document', 'uses_blocks',
            'total_marks', 'exam_total_marks', 'duration_minutes',
            'paper_questions', 'question_count', 'calculated_total_marks',
            'structure_marks_total', 'marks_reconciled',
            'lesson_plans_details', 'covered_topics', 'question_topics_summary', 'overused_questions',
            'status', 'generated_by', 'generated_by_name', 'made_by_name',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'school', 'document', 'generated_by', 'generated_by_name', 'created_at', 'updated_at', 
                           'lesson_plans_details', 'covered_topics', 'question_topics_summary', 'overused_questions']

    def get_made_by_name(self, obj):
        return paper_maker_name(obj.generated_by)


def link_exam_subject(data, instance=None):
    """A paper for an exam also points at that exam's own subject (its total marks), whichever screen saved it."""
    if 'exam_subject' in data or not ('exam' in data or 'subject' in data):
        return
    exam = data.get('exam', getattr(instance, 'exam', None))
    subject = data.get('subject', getattr(instance, 'subject', None))
    data['exam_subject'] = (
        ExamSubject.objects.filter(exam=exam, subject=subject, is_active=True).first() if exam and subject else None)


class ExamPaperCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating exam papers."""
    questions_data = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="List of {question_id, question_order, marks_override}"
    )

    class Meta:
        model = ExamPaper
        fields = [
            'exam', 'exam_subject', 'class_obj', 'subject',
            'paper_title', 'instructions', 'total_marks',
            'duration_minutes', 'status', 'questions_data',
        ]

    def validate(self, data):
        check_leaving_draft(self.instance, data)
        link_exam_subject(data, self.instance)
        # Ensure class and subject are consistent
        class_obj = data.get('class_obj')
        subject = data.get('subject')
        
        # If exam_subject is provided, validate it matches exam
        exam_subject = data.get('exam_subject')
        exam = data.get('exam')
        if exam_subject and exam:
            if exam_subject.exam != exam:
                raise serializers.ValidationError(
                    'ExamSubject must belong to the specified Exam.'
                )
        
        return data

    def create(self, validated_data):
        questions_data = validated_data.pop('questions_data', [])
        exam_paper = ExamPaper.objects.create(**validated_data)
        
        # Create PaperQuestion entries
        for q_data in questions_data:
            PaperQuestion.objects.create(
                exam_paper=exam_paper,
                question_id=q_data['question_id'],
                question_order=q_data.get('question_order', 1),
                marks_override=q_data.get('marks_override'),
            )
        
        return exam_paper

    def update(self, instance, validated_data):
        questions_data = validated_data.pop('questions_data', None)
        
        # Update basic fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        # Update questions if provided
        if questions_data is not None:
            # Clear existing questions
            instance.paper_questions.all().delete()
            # Create new ones
            for q_data in questions_data:
                PaperQuestion.objects.create(
                    exam_paper=instance,
                    question_id=q_data['question_id'],
                    question_order=q_data.get('question_order', 1),
                    marks_override=q_data.get('marks_override'),
                )
        
        return instance


class ExamPaperDraftEnsureSerializer(PaperStructureValidationMixin, serializers.ModelSerializer):
    """Serializer for creating or refreshing server-backed draft papers."""

    class Meta:
        model = ExamPaper
        fields = [
            'exam', 'exam_subject', 'class_obj', 'subject',
            'paper_title', 'instructions', 'structure', 'render_options', 'total_marks',
            'duration_minutes', 'status',
        ]

    def validate(self, data):
        check_leaving_draft(self.instance, data)
        link_exam_subject(data, self.instance)
        exam_subject = data.get('exam_subject', getattr(self.instance, 'exam_subject', None))
        exam = data.get('exam', getattr(self.instance, 'exam', None))
        if exam_subject and exam and exam_subject.exam != exam:
            raise serializers.ValidationError('ExamSubject must belong to the specified Exam.')
        if 'structure' in data:
            data['structure'] = self._normalize_structure(data.get('structure'))
        if 'render_options' in data:
            data['render_options'] = self._normalize_render_options(data.get('render_options'))
        return data


class ExamPaperDraftAutosaveSerializer(PaperStructureValidationMixin, serializers.Serializer):
    """Serializer for autosaving editable paper metadata and manual questions."""

    exam = serializers.PrimaryKeyRelatedField(
        queryset=Exam.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    exam_subject = serializers.PrimaryKeyRelatedField(
        queryset=ExamSubject.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    class_obj = serializers.PrimaryKeyRelatedField(
        queryset=ExamPaper._meta.get_field('class_obj').remote_field.model.objects.all(),
        required=False,
    )
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Question._meta.get_field('subject').remote_field.model.objects.filter(is_active=True),
        required=False,
    )
    paper_title = serializers.CharField(required=False, allow_blank=False)
    instructions = serializers.CharField(required=False, allow_blank=True)
    structure = serializers.JSONField(required=False)
    render_options = serializers.JSONField(required=False)
    total_marks = serializers.DecimalField(max_digits=6, decimal_places=2, required=False)
    duration_minutes = serializers.IntegerField(min_value=1, required=False)
    manual_questions = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        help_text='Full list of manual draft questions to upsert into the paper and question bank.',
    )
    document = serializers.JSONField(
        required=False,
        help_text='Block-based Paper Builder: the whole block list. Checked and synced to the question bank.',
    )

    def validate(self, data):
        if 'document' in data and 'manual_questions' in data:
            raise serializers.ValidationError('Send either document or manual_questions, not both.')
        exam_subject = data.get('exam_subject')
        exam = data.get('exam')
        if exam_subject and exam and exam_subject.exam != exam:
            raise serializers.ValidationError('ExamSubject must belong to the specified Exam.')

        if 'structure' in data:
            data['structure'] = self._normalize_structure(data.get('structure'))
        if 'render_options' in data:
            data['render_options'] = self._normalize_render_options(data.get('render_options'))

        manual_questions = data.get('manual_questions')
        if manual_questions is not None:
            normalized_questions = []
            for item in manual_questions:
                if not isinstance(item, dict):
                    raise serializers.ValidationError({'manual_questions': 'Each manual question must be an object.'})
                normalized = dict(item)
                section_key = normalized.get('section_key', '')
                if section_key is None:
                    section_key = ''
                normalized['section_key'] = str(section_key)[:50]
                normalized_questions.append(normalized)
            data['manual_questions'] = normalized_questions

        return data


class PaperUploadSerializer(serializers.ModelSerializer):
    """Serializer for PaperUpload."""
    uploaded_by_name = serializers.CharField(source='uploaded_by.username', read_only=True, allow_null=True)
    exam_paper_title = serializers.CharField(source='exam_paper.paper_title', read_only=True, allow_null=True)
    context_class_name = serializers.CharField(source='context_class.name', read_only=True, allow_null=True)
    context_subject_name = serializers.CharField(source='context_subject.name', read_only=True, allow_null=True)

    class Meta:
        model = PaperUpload
        fields = [
            'id', 'school', 'exam_paper', 'exam_paper_title',
            'uploaded_by', 'uploaded_by_name', 'image_url',
            'group_id', 'page_number',
            'context_class', 'context_class_name', 'context_subject', 'context_subject_name',
            'ai_extracted_json', 'extraction_confidence', 'extraction_notes',
            'status', 'error_message', 'created_at', 'processed_at',
        ]
        read_only_fields = [
            'id', 'school', 'uploaded_by', 'context_class', 'context_subject',
            'ai_extracted_json', 'extraction_confidence', 'extraction_notes', 'status',
            'error_message', 'created_at', 'processed_at',
            # group_id/page_number are set once at creation (upload-image view) and
            # never change afterward -- read-only here so a client can't reassign a
            # page to a different multi-page session via a later PATCH.
            'group_id', 'page_number',
        ]


class PaperUploadCreateSerializer(serializers.Serializer):
    """Serializer for uploading paper image."""
    image = serializers.ImageField(required=True)
    class_obj = serializers.IntegerField(required=False, help_text="Class ID for context")
    subject = serializers.IntegerField(required=False, help_text="Subject ID for context")
    # Multi-page capture: omitted on page 1 (the view generates a new group_id and
    # returns it); the frontend echoes that same group_id back on page 2, 3, ... so
    # the OCR task can find and build on the prior pages' extraction.
    group_id = serializers.UUIDField(required=False, help_text="Reuse the group_id returned from page 1's upload to add a page to the same multi-page capture.")
    page_number = serializers.IntegerField(required=False, min_value=1, help_text="1-based page order within group_id. Defaults to 1 (or the next number in the group if group_id is given without one).")


class PaperFeedbackSerializer(serializers.ModelSerializer):
    """Serializer for PaperFeedback."""
    confirmed_by_name = serializers.CharField(source='confirmed_by.username', read_only=True, allow_null=True)

    class Meta:
        model = PaperFeedback
        fields = [
            'id', 'paper_upload', 'ai_extracted_json', 'user_confirmed_json',
            'accuracy_metrics', 'correction_notes', 'confirmed_by',
            'confirmed_by_name', 'created_at',
        ]
        read_only_fields = ['id', 'confirmed_by', 'created_at']


# ── Worksheets ────────────────────────────────────────────────

class WorksheetItemSerializer(serializers.ModelSerializer):
    """Serializer for WorksheetItem through model -- mirrors PaperQuestionSerializer's
    snapshot-first field shape so the frontend's QuestionSlotEditor can render either
    without a separate mapping layer."""
    question_text = serializers.SerializerMethodField()
    question_type = serializers.SerializerMethodField()
    option_a = serializers.SerializerMethodField()
    option_b = serializers.SerializerMethodField()
    option_c = serializers.SerializerMethodField()
    option_d = serializers.SerializerMethodField()
    question_image_url = serializers.SerializerMethodField()
    answer_text = serializers.SerializerMethodField()
    correct_answer = serializers.SerializerMethodField()
    difficulty_level = serializers.SerializerMethodField()
    type_data = serializers.SerializerMethodField()
    item_snapshot = serializers.JSONField(read_only=True)
    marks = serializers.SerializerMethodField()

    class Meta:
        model = WorksheetItem
        fields = [
            'id', 'question', 'item_order', 'section_key', 'marks_override', 'marks',
            'question_text', 'question_type', 'option_a', 'option_b',
            'option_c', 'option_d', 'question_image_url', 'answer_text',
            'correct_answer', 'difficulty_level', 'type_data',
            'item_snapshot', 'created_at',
        ]

    def get_marks(self, obj):
        return obj.get_marks()

    def _snapshot_value(self, obj, key, fallback=''):
        return obj.get_question_data().get(key, fallback)

    def get_question_text(self, obj):
        return self._snapshot_value(obj, 'question_text')

    def get_question_type(self, obj):
        return self._snapshot_value(obj, 'question_type')

    def get_option_a(self, obj):
        return self._snapshot_value(obj, 'option_a')

    def get_option_b(self, obj):
        return self._snapshot_value(obj, 'option_b')

    def get_option_c(self, obj):
        return self._snapshot_value(obj, 'option_c')

    def get_option_d(self, obj):
        return self._snapshot_value(obj, 'option_d')

    def get_question_image_url(self, obj):
        return self._snapshot_value(obj, 'question_image_url', None)

    def get_answer_text(self, obj):
        return self._snapshot_value(obj, 'answer_text')

    def get_correct_answer(self, obj):
        return self._snapshot_value(obj, 'correct_answer')

    def get_difficulty_level(self, obj):
        return self._snapshot_value(obj, 'difficulty_level')

    def get_type_data(self, obj):
        return self._snapshot_value(obj, 'type_data', {})


class WorksheetSerializer(serializers.ModelSerializer):
    """Read serializer for Worksheet with nested items."""
    class_name = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source='subject.name', read_only=True, allow_null=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True, allow_null=True)
    made_by_name = serializers.SerializerMethodField()
    items = WorksheetItemSerializer(many=True, read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    tested_topics_details = serializers.SerializerMethodField()
    uses_blocks = serializers.SerializerMethodField()

    def get_uses_blocks(self, obj):
        """Made with the block-based editor: printed on the device, not by generate-pdf."""
        return bool((obj.document or {}).get('blocks'))

    def get_class_name(self, obj):
        from academic_sessions.utils import resolve_class_display_name, resolve_current_academic_year_id
        academic_year_id = resolve_current_academic_year_id(obj.school_id)
        return resolve_class_display_name(obj.school_id, academic_year_id, obj.class_obj)

    def get_tested_topics_details(self, obj):
        return [
            {
                'id': topic.id,
                'chapter_number': topic.chapter.chapter_number,
                'topic_number': topic.topic_number,
                'title': topic.title,
            }
            for topic in obj.tested_topics.select_related('chapter').all()
        ]

    class Meta:
        model = Worksheet
        fields = [
            'id', 'school', 'class_obj', 'class_name', 'subject', 'subject_name',
            'title', 'tested_topics', 'tested_topics_details', 'instructions',
            'structure', 'render_options', 'document', 'uses_blocks', 'items', 'item_count',
            'status', 'source', 'created_by', 'created_by_name', 'made_by_name',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'school', 'document', 'created_by', 'created_by_name', 'created_at', 'updated_at',
            'tested_topics_details',
        ]

    def get_made_by_name(self, obj):
        return paper_maker_name(obj.created_by)


class WorksheetDraftEnsureSerializer(PaperStructureValidationMixin, serializers.ModelSerializer):
    """Create or refresh a server-backed draft worksheet before autosave begins --
    mirrors ExamPaperDraftEnsureSerializer, minus the exam-lifecycle fields
    (exam/exam_subject/total_marks/duration_minutes) worksheets don't have."""

    class Meta:
        model = Worksheet
        fields = [
            'class_obj', 'subject', 'title', 'instructions',
            'structure', 'render_options', 'status', 'source', 'tested_topics',
        ]

    def validate(self, data):
        check_leaving_draft(self.instance, data)
        if 'structure' in data:
            data['structure'] = self._normalize_structure(data.get('structure'))
        if 'render_options' in data:
            data['render_options'] = self._normalize_render_options(data.get('render_options'))
        return data


class WorksheetDraftAutosaveSerializer(PaperStructureValidationMixin, serializers.Serializer):
    """Autosave draft metadata and manual-entry items -- mirrors
    ExamPaperDraftAutosaveSerializer."""

    class_obj = serializers.PrimaryKeyRelatedField(
        queryset=Worksheet._meta.get_field('class_obj').remote_field.model.objects.all(),
        required=False,
    )
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Question._meta.get_field('subject').remote_field.model.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    title = serializers.CharField(required=False, allow_blank=False)
    instructions = serializers.CharField(required=False, allow_blank=True)
    structure = serializers.JSONField(required=False)
    render_options = serializers.JSONField(required=False)
    tested_topics = serializers.PrimaryKeyRelatedField(queryset=Topic.objects.all(), many=True, required=False)
    manual_items = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        help_text='Full list of manual draft items to upsert into the worksheet and question bank.',
    )
    document = serializers.JSONField(
        required=False,
        help_text='Block-based builder: the whole block list. Checked and synced to the question bank.',
    )

    def validate(self, data):
        check_leaving_draft(self.instance, data)
        if 'document' in data and 'manual_items' in data:
            raise serializers.ValidationError('Send either document or manual_items, not both.')
        if 'structure' in data:
            data['structure'] = self._normalize_structure(data.get('structure'))
        if 'render_options' in data:
            data['render_options'] = self._normalize_render_options(data.get('render_options'))

        manual_items = data.get('manual_items')
        if manual_items is not None:
            normalized_items = []
            for item in manual_items:
                if not isinstance(item, dict):
                    raise serializers.ValidationError({'manual_items': 'Each manual item must be an object.'})
                normalized = dict(item)
                section_key = normalized.get('section_key', '')
                if section_key is None:
                    section_key = ''
                normalized['section_key'] = str(section_key)[:50]
                normalized_items.append(normalized)
            data['manual_items'] = normalized_items

        return data


class QuestionReviewSerializer(serializers.Serializer):
    """Serializer for AI grammar/spelling review."""
    questions = serializers.ListField(
        child=serializers.CharField(),
        help_text="List of question texts to review"
    )


class QuestionReviewResponseSerializer(serializers.Serializer):
    """Response serializer for question review."""
    question_text = serializers.CharField()
    has_errors = serializers.BooleanField()
    suggestions = serializers.ListField(child=serializers.CharField())
    corrected_text = serializers.CharField()
    clarity_score = serializers.IntegerField()


class StudentTermAssessmentSerializer(serializers.ModelSerializer):
    """Skills/behaviour ratings + remarks for one student's academic year — feeds the report PDF."""
    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StudentTermAssessment
        fields = [
            'id', 'student', 'academic_year', 'month', 'term',
            'listening', 'speaking', 'writing', 'reading',
            'participation', 'confidence', 'social_skills',
            'discipline', 'respect', 'teamwork', 'class_participation', 'responsibility',
            'teacher_remark', 'principal_remark',
            'updated_by', 'updated_by_name', 'updated_at',
        ]
        read_only_fields = ['id', 'updated_by', 'updated_by_name', 'updated_at']

    def get_updated_by_name(self, obj):
        if obj.updated_by:
            return obj.updated_by.get_full_name() or obj.updated_by.username
        return None

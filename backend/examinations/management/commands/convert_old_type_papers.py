"""Question Parts Phase 4 (docs/QUESTION_PARTS_PHASE4.md): papers and worksheets still holding old-type questions
(saved before Phase 4, or made with the old wizard) saved again as questions made of parts.

The user chose to convert them rather than delete them (2026-11-29). Dry run by default: it lists what it would change
and changes nothing. ``--apply`` saves each one through the normal save path (``paper_document.save_document``), one
transaction per paper, so its question-bank links are kept exactly as a teacher's save would keep them. A paper with
student responses is listed but never changed (none existed when this was written).
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from examinations.models import ExamPaper, StudentResponse, Worksheet
from examinations.paper_blocks.registry import BLOCK_TYPES


def _old_blocks(document):
    return [b for b in ((document or {}).get('blocks') or [])
            if isinstance(b, dict) and b.get('type') in BLOCK_TYPES and b.get('type') != 'section_heading']


class Command(BaseCommand):
    help = 'Save papers and worksheets that still hold old-type questions as questions made of parts (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the converted documents (default: only list them).')

    def handle(self, *args, **options):
        from examinations.paper_document import check_document, document_for_editor, owner_problems, save_document
        apply = options['apply']
        found = converted = skipped = 0
        for model, author in ((ExamPaper, 'generated_by'), (Worksheet, 'created_by')):
            for owner in model.objects.select_related('school').order_by('school_id', 'id'):
                saved_old = _old_blocks(owner.document)
                has_document = bool(owner.document and owner.document.get('blocks') is not None)
                document, from_wizard = document_for_editor(owner)
                if not saved_old and not (from_wizard and document.get('blocks')):
                    continue
                found += 1
                kind = 'paper' if model is ExamPaper else 'worksheet'
                how = f'{len(saved_old)} old-type block(s)' if has_document else 'old wizard questions'
                label = f'{kind} {owner.id} (school {owner.school_id}, {getattr(owner, "status", "-")}) "{getattr(owner, "paper_title", None) or getattr(owner, "title", "")}": {how}'
                responses = StudentResponse.objects.filter(exam_paper=owner).count() if model is ExamPaper else 0
                if responses:
                    skipped += 1
                    self.stdout.write(self.style.WARNING(f'SKIP {label}: {responses} student responses'))
                    continue
                problems = check_document(document) or owner_problems(owner, document)
                if problems:
                    skipped += 1
                    self.stdout.write(self.style.WARNING(f'SKIP {label}: {problems[:2]}'))
                    continue
                if not apply:
                    self.stdout.write(f'WOULD CONVERT {label}')
                    continue
                with transaction.atomic():
                    save_document(owner, document, getattr(owner, author, None))
                converted += 1
                self.stdout.write(self.style.SUCCESS(f'CONVERTED {label}'))
        verb = 'converted' if apply else 'would be converted'
        self.stdout.write(f'{found} found; {converted if apply else found - skipped} {verb}; {skipped} skipped.')

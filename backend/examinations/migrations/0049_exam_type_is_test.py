import re

from django.db import migrations, models

# The words the exam off-day rule used to recognise a test by the name of its type.
TEST_WORDS = re.compile(r'\b(tests?|quiz(zes)?|monthly|weekly|assessments?)\b', re.IGNORECASE)


def mark_tests(apps, schema_editor):
    ExamType = apps.get_model('examinations', 'ExamType')
    rows = ExamType.objects.filter(is_final=False).values_list('id', 'name')
    ids = [pk for pk, name in rows if TEST_WORDS.search(name or '')]
    ExamType.objects.filter(id__in=ids).update(is_test=True)


class Migration(migrations.Migration):

    dependencies = [
        ('examinations', '0048_restrict_section_exam_delete'),
    ]

    operations = [
        migrations.AddField(
            model_name='examtype',
            name='is_test',
            field=models.BooleanField(db_default=False, default=False, help_text='A class test, not an exam: exams of this type are listed under Tests and never picked by default for a report card.'),
        ),
        migrations.RunPython(mark_tests, migrations.RunPython.noop),
    ]

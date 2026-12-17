"""`?upcoming=true` on the exam list (docs/UPCOMING_EXAMS_COUNT_PLAN.md)."""
from datetime import date
from unittest.mock import patch

import pytest

from examinations.models import Exam
from examinations.test_exam_or_test import world  # noqa: F401 (fixture)


pytestmark = pytest.mark.django_db

TODAY = date(2025, 12, 17)


@pytest.fixture
def names(world):  # noqa: F811
    world.exam(world.exam_type, 'Finished', date(2025, 12, 4))
    world.exam(world.exam_type, 'Today', TODAY)
    world.exam(world.exam_type, 'Tomorrow', date(2025, 12, 18))
    world.exam(world.exam_type, 'Undated', None)
    world.exam(world.exam_type, 'Announced', date(2025, 12, 20), status=Exam.Status.PUBLISHED)
    world.exam(world.test_type, 'FutureTest', date(2025, 12, 18))

    def fetch(query):
        with patch('examinations.views.school_today', return_value=TODAY):
            res = world.call('get', f'/api/examinations/exams/?page_size=9999&{query}')
        assert res.status_code == 200, res.content
        return {r['name'].replace('SEED_TEST_', '') for r in res.json()['results']}
    return fetch


def test_upcoming_is_scheduled_and_not_started(names):
    assert names('upcoming=true') == {'Tomorrow', 'Undated', 'FutureTest'}


def test_the_dashboard_call_leaves_out_finished_exams_and_tests(names, world):  # noqa: F811
    query = f'kind=exam&status=SCHEDULED&upcoming=true&academic_year={world.year_id}'
    assert names(query) == {'Tomorrow', 'Undated'}


def test_without_upcoming_the_list_is_unchanged(names):
    everything = {'Finished', 'Today', 'Tomorrow', 'Undated', 'Announced', 'FutureTest'}
    assert names('') == everything
    assert names('status=SCHEDULED') == everything - {'Announced'}

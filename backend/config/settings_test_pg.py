"""
The test settings on a local, throwaway PostgreSQL instead of SQLite.

For queries whose answer depends on PostgreSQL itself: the marks count behind Announce Results was
wrong there only, and every SQLite test passed (2026-12-15). The address is fixed to this machine on
purpose, so a test run can never reach the live database.

    docker run --rm -d --name eduai-test-pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:55433:5432 pgvector/pgvector:pg17
    docker exec eduai-test-pg psql -U postgres -d template1 -c "CREATE EXTENSION vector"
    pytest --ds=config.settings_test_pg examinations/test_exam_status_and_marks_count.py
    docker stop eduai-test-pg
"""

from .settings_test import *  # noqa: F401, F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': '127.0.0.1',
        'PORT': '55433',
        'NAME': 'postgres',
        'USER': 'postgres',
        'PASSWORD': 'test',
    }
}

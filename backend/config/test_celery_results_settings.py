"""Inline task runs must never open a Redis results store. Render sets CELERY_RESULT_BACKEND to a
rediss:// URL while the broker is plain redis://; Celery then crashed after the task's work was
saved, so Aura showed "Failed" on monthly fees that had been generated (2026-11-30)."""
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

SCRIPT = '''
import django; django.setup()
from config.celery import app, debug_task
print(type(app.backend).__name__)
print(debug_task.apply().state)
'''


def test_inline_task_ignores_rediss_result_backend_env():
    # Fresh interpreter: settings.py reads the environment at import time.
    env = {**os.environ, 'DJANGO_SETTINGS_MODULE': 'config.settings', 'ENVIRONMENT': 'production',
           'CELERY_BROKER_URL': 'redis://localhost:6379/0',
           'CELERY_RESULT_BACKEND': 'rediss://u:p@example.invalid:6379/0'}
    out = subprocess.run([sys.executable, '-c', SCRIPT], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    lines = out.stdout.strip().splitlines()
    assert 'DisabledBackend' in lines
    assert lines[-1] == 'SUCCESS'

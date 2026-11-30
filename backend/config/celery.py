"""
Celery configuration for EducationAI Platform.
"""

import os
from celery import Celery

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# No results store, whatever CELERY_RESULT_BACKEND says. It must be set here: Celery reads that
# env var ahead of Django settings (even ahead of Celery(backend=...)); backend_cls is what Celery
# checks first when it builds the store. Nothing reads task results (progress lives in
# core.BackgroundTask), but Celery opens the store after every task, even inline .apply() runs.
# Render's rediss:// URL made that crash after the work was saved: Aura showed "Failed" on monthly
# fees that had been generated (2026-11-30).
app = Celery('educationai')
app.backend_cls = 'disabled'

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django apps.
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')

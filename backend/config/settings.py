"""
Django settings for EducationAI Platform.
"""

import os
import re
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# =============================================================================
# Environment Toggle: set ENVIRONMENT=production in your .env to harden everything
# =============================================================================
ENVIRONMENT = os.getenv('ENVIRONMENT', 'local')
IS_PRODUCTION = ENVIRONMENT == 'production'

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv(
    'EDU_DJANGO_SECRET_KEY',
    'django-insecure-dev-key-change-in-production' if not IS_PRODUCTION else '',
)
if IS_PRODUCTION and not SECRET_KEY:
    raise ValueError('EDU_DJANGO_SECRET_KEY must be set in production!')

# DEBUG follows ENVIRONMENT by default, but APP_DEBUG overrides it on its own. The live
# service runs ENVIRONMENT=local (flipping that also shortens logins, locks CORS and
# switches email backends), so DEBUG used to be on in production and served debug
# pages that list every URL. Set APP_DEBUG=false there to turn only debug off.
DEBUG = os.getenv('APP_DEBUG', str(not IS_PRODUCTION)).strip().lower() in ('1', 'true', 'yes')

# Domains the school SPAs are served from (apex + wildcard school subdomains + www/portal).
# Env-driven so a domain move is a config change, not a code change; keep the old domain
# listed while it still redirects, then drop it.
BASE_DOMAINS = [
    d.strip().lower()
    for d in os.getenv('BASE_DOMAINS', 'kodereduai.pk,educationai.pk,educationai.com.pk').split(',')
    if d.strip()
]

# ALLOWED_HOSTS includes:
#   - localhost for dev
#   - every BASE_DOMAINS apex plus its wildcard subdomains
#   - kodereduai-api.onrender.com for production backend
#   - Any additional hosts from environment variable
ALLOWED_HOSTS = [
    'localhost',
    '127.0.0.1',
    *BASE_DOMAINS,
    *(f'.{d}' for d in BASE_DOMAINS),  # Wildcard for all subdomains (www, portal, schools)
    'kodereduai-api.onrender.com',
]
# Add any additional hosts from environment
if env_hosts := os.getenv('ALLOWED_HOSTS'):
    ALLOWED_HOSTS.extend([h.strip() for h in env_hosts.split(',') if h.strip()])

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',
    'django_celery_beat',
    'pgvector.django',

    # Local apps
    'core',
    'schools',
    'users',
    'students',
    'attendance',
    'notifications',
    'finance',
    'hr',
    'academics',
    'academic_sessions',
    'examinations',
    'reports',
    'parents',
    'admissions',
    'lms',
    'transport',
    'library',
    'guide_progress',
    'hostel',
    'student_exits',
    'inventory',
    'face_attendance',
    'messaging',
    'brochure',
    'assistant',
]

MIDDLEWARE = [
    'core.db_retry_middleware.DatabaseRetryMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'core.middleware.TenantMiddleware',  # Custom multi-tenancy middleware
    'core.audit.AuditRequestMiddleware',  # who/where for delete audit signals
    'core.cache_middleware.APICacheControlMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
# Use PostgreSQL in production, SQLite for development
if os.getenv('DATABASE_URL'):
    import dj_database_url
    DATABASES = {
        'default': dj_database_url.config(
            default=os.getenv('DATABASE_URL'),
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=True,
        )
    }
    # Transaction pooler (port 6543) doesn't support server-side cursors
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
    # Keepalive settings to prevent connection drops
    DATABASES['default'].setdefault('OPTIONS', {}).update({
        'keepalives': 1,
        'keepalives_idle': 30,
        'keepalives_interval': 10,
        'keepalives_count': 5,
    })
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Custom User Model
AUTH_USER_MODEL = 'users.User'

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Karachi'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Media files
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# =============================================================================
# Django REST Framework
# =============================================================================
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'EXCEPTION_HANDLER': 'core.views.custom_exception_handler',
    'DEFAULT_PAGINATION_CLASS': 'core.pagination.FlexiblePageNumberPagination',
    'PAGE_SIZE': 20,
    # Throttling disabled: enable only after properly configuring Redis on Render
    'DEFAULT_THROTTLE_CLASSES': [],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '30/minute',
        'user': '120/minute',
        'ocr_toc': '20/hour',      # Phase 5: OCR endpoint rate limit (per user)
        'suggest_toc': '30/hour',  # Phase 5: AI suggest endpoint rate limit (per user)
    },
}

# =============================================================================
# JWT Settings
# =============================================================================
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    # Without this User.last_login was never written, so Profile showed "Never" and nobody could tell who had signed in.
    'UPDATE_LAST_LOGIN': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
}

# How long a phone stays signed in without being opened. The refresh token is renewed each time the
# app refreshes it, so this is days of inactivity, not days since sign-in. Only sessions that sign in
# with the mobile header get it; the web keeps SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].
MOBILE_REFRESH_DAYS = int(os.getenv('MOBILE_REFRESH_DAYS', '30'))

# =============================================================================
# CORS Settings
# =============================================================================

# Comma-separated explicit origins from env (useful on Render dashboard)
_env_cors_origins = [o.strip() for o in os.getenv('CORS_ALLOWED_ORIGINS', '').split(',') if o.strip()]

# Production HTTPS fronts not always present in dashboard env vars; merge so school subdomains
# (e.g. focus.<base domain>) still work if regex matching ever fails upstream.
_DEFAULT_PRODUCTION_SCHOOL_FRONTENDS = tuple(
    f'https://{sub}.{d}' for d in BASE_DOMAINS for sub in ('demo', 'focus')
)

if IS_PRODUCTION:
    # Production must only trust explicit HTTPS origins.
    _explicit_https_origins = [o for o in _env_cors_origins if o.startswith('https://')]
    CORS_ALLOWED_ORIGINS = list(
        dict.fromkeys(_explicit_https_origins + list(_DEFAULT_PRODUCTION_SCHOOL_FRONTENDS)),
    )

    # Allow HTTPS regex patterns for multi-subdomain and migration paths.
    CORS_ALLOWED_ORIGIN_REGEXES = [
        # Per base domain: apex, plus subdomains with at least one label (hyphens allowed;
        # the wildcard already covers www and portal)
        *(rf'^https://([a-z0-9][a-z0-9.-]*\.)?{re.escape(d)}$' for d in BASE_DOMAINS),
        r'^https://[a-z0-9][a-z0-9.-]*\.onrender\.com$',  # Render preview / service URLs
    ]
else:
    # Local development supports HTTP localhost clients.
    CORS_ALLOWED_ORIGINS = [
        'http://localhost:3000',
        'http://localhost:8000',
        'http://localhost:4321',
        'http://127.0.0.1:3000',
        'http://127.0.0.1:8000',
        'http://127.0.0.1:4321',
        *_env_cors_origins,
    ]

    CORS_ALLOWED_ORIGIN_REGEXES = [
        *(rf'^https?://(.*\.)?{re.escape(d)}$' for d in BASE_DOMAINS),
        r'^https?://.*\.onrender\.com$',
    ]

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-school-id',
    'x-client',  # the mobile app sends it at login; browser builds of the app need it allowed
    # The in-browser "auto camera" (Capture Devices -> Start auto camera) authenticates the
    # live-match call with a device key instead of a user login; without this the cross-origin
    # preflight in production rejects it.
    'x-device-key',
    # The phone app's school name search sends the ETag of the school list it already has
    # (GET /api/schools/directory/), so an unchanged list is an empty 304.
    'if-none-match',
]
# ...and reads the ETag back to keep with its copy (browsers hide other headers from scripts).
CORS_EXPOSE_HEADERS = ['etag']

# =============================================================================
# Celery Configuration
# =============================================================================
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')
# No results store; the switch that counts is in config/celery.py (the env var outranks settings).
CELERY_RESULT_BACKEND = None
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'Asia/Karachi'
# Progress for long tasks is tracked in PostgreSQL via core.task_utils
# (BackgroundTask model), not via Celery's result backend. Storing results /
# STARTED states in Redis costs ~3–4 extra ops per task and serves no consumer
# in this codebase. Disable both to cut Upstash request usage substantially.
# If a future feature needs result.get() / result.ready(), opt-in per task
# with @shared_task(ignore_result=False).
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_TRACK_STARTED = False
# Short result TTL for the rare tasks that DO store a result (opt-in).
CELERY_RESULT_EXPIRES = 60 * 60  # 1 hour
CELERY_TASK_TIME_LIMIT = 30 * 60  # 30 minutes
# Silence "broker will retry on startup" deprecation warning and quiet a few
# noisy idle-time round trips to Redis.
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_SEND_TASK_EVENTS = False
# Increase BRPOP blocking timeout to reduce idle polling ops on Upstash Redis.
# Default socket_timeout is 3s → ~28,800 ops/day per worker just from idle polls.
# 30s → ~2,880 ops/day (10× reduction). Tasks queued between polls start within
# ≤30s; acceptable for all scheduled and most user-triggered tasks.
CELERY_BROKER_TRANSPORT_OPTIONS = {
    'visibility_timeout': 3600,   # 1-hour redelivery window (same as default)
    'socket_timeout': 30,         # BRPOP blocks 30s before reissuing; was 3s
    'socket_keepalive': True,
    'socket_connect_timeout': 10,
}

# Local dev: run tasks synchronously inside Django (no worker/Redis needed)
# Production: tasks run in separate Celery worker via start.sh
if ENVIRONMENT == 'local':
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# Set ENABLE_CELERY=true in production when start.sh spawns a Celery worker (see render.yaml).
# Notification beat tasks (absence digests, fee reminders, scheduled in-app dispatch, etc.)
# require ENABLE_CELERY=true + ENABLE_CELERY_BEAT=true to fire.
ENABLE_CELERY = os.getenv('ENABLE_CELERY', 'false').lower() in ('1', 'true', 'yes')
# If true, POST ocr_toc/?async=1 runs OCR synchronously inside the request instead of returning
# a 202 + job (use for debugging). The default async path always uses an in-process daemon
# thread (see lms.views._process_toc_job_in_background) so TOC OCR is independent of Celery
# worker health — flipping ENABLE_CELERY no longer changes how OCR is dispatched.
LMS_TOC_OCR_FORCE_SYNC = os.getenv('LMS_TOC_OCR_FORCE_SYNC', '').lower() in ('1', 'true', 'yes')

# Disable throttling if Redis is using localhost (not properly configured on Render)
if CELERY_BROKER_URL.startswith('redis://localhost'):
    REST_FRAMEWORK['DEFAULT_THROTTLE_CLASSES'] = []

# SSL settings for rediss:// URLs (Upstash, Render Redis, etc.)
if CELERY_BROKER_URL.startswith('rediss://'):
    import ssl
    CELERY_BROKER_USE_SSL = {'ssl_cert_reqs': ssl.CERT_NONE}

# Celery Beat — periodic task schedule
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    # Fee-pending (in-app), daily school report, and the absence digest used to
    # poll here (day-5/8, every-10-min window, 8/9/10 scan). They're event-driven
    # now — see finance.tasks.generate_monthly_fees_task and
    # attendance.views.AttendanceRecordViewSet.bulk_entry — or admin-triggered
    # from the Notifications page (RunNotificationJobView). The underlying task
    # functions (notifications.tasks.send_fee_pending_in_app_notifications,
    # send_daily_absence_summary, run_scheduled_absence_in_app_digest) remain as
    # manual `run_scheduled_jobs` backfills, just unregistered from Beat.
    'process-notification-queue': {
        'task': 'notifications.tasks.process_notification_queue',
        'schedule': crontab(minute='*/10'),
    },
    # Kuickpay: both are no-ops until a school's KuickpaySchoolMapping is enabled (pilot gating).
    'kuickpay-bill-sweep': {
        'task': 'finance.tasks.kuickpay_sweep_task',
        'schedule': crontab(minute='*/30'),
    },
    'kuickpay-post-pending': {
        'task': 'finance.tasks.kuickpay_post_pending_task',
        'schedule': crontab(minute='*/5'),
    },
    'kuickpay-reconciliation-alerts': {
        'task': 'finance.tasks.kuickpay_reconciliation_task',
        'schedule': crontab(minute='15', hour='*/6'),
    },
    'cleanup-old-uploads': {
        'task': 'attendance.tasks.cleanup_old_uploads',
        'schedule': crontab(day_of_week='sunday', hour='2', minute='0'),
        'kwargs': {'days': 90},
    },
    'retry-failed-uploads': {
        # Bug fix: crontab(hour='*/6') with no minute arg defaults to minute='*'
        # (runs every minute of those hours = 240x/day). Explicit minute=0 = 4x/day.
        'task': 'attendance.tasks.retry_failed_uploads',
        'schedule': crontab(hour='*/6', minute=0),
        'kwargs': {'hours': 24},
    },
    # Aura learning loop: retention (90 days) and the weekly grouping of "could not do" requests.
    'assistant-gap-cleanup': {
        'task': 'assistant.tasks.cleanup_expired_gaps',
        'schedule': crontab(hour=3, minute=30),
    },
    'assistant-gap-grouping': {
        'task': 'assistant.tasks.group_new_gaps',
        'schedule': crontab(day_of_week='sunday', hour=4, minute=0),
    },
    'cleanup-location-data': {
        'task': 'transport.tasks.cleanup_old_location_data',
        'schedule': crontab(hour=3, minute=0, day_of_week='sunday'),
        'kwargs': {'days': 7},
    },
    'auto-end-stale-journeys': {
        'task': 'transport.tasks.auto_end_stale_journeys',
        'schedule': crontab(minute=0),  # Every hour
        'kwargs': {'hours': 2},
    },
    'weekly-auto-tune-thresholds': {
        'task': 'attendance.tasks.auto_tune_thresholds',
        'schedule': crontab(day_of_week='sunday', hour=3, minute=0),
    },
    'dispatch-scheduled-notifications': {
        'task': 'notifications.tasks.dispatch_scheduled_notifications',
        'schedule': crontab(minute='*/15'),
    },
    'mark-stale-toc-jobs-timed-out': {
        # Safety-net sweep; staleness threshold is max_age_minutes kwarg (5 min)
        # not this poll interval. Every 15 min is sufficient.
        'task': 'lms.tasks.mark_stale_toc_jobs_timed_out',
        'schedule': crontab(minute='*/15'),
        'kwargs': {'max_age_minutes': 15},
    },
    # Accuracy drift + anomaly detection tasks intentionally unscheduled —
    # too noisy for daily in-app alerts. Tasks kept in attendance/tasks.py
    # and can be re-enabled manually or per-school as needed.
    #
    # class-teacher-attendance-reminder-11am removed — "still not marked by
    # 11am" is admin-triggered on demand now (RunNotificationJobView,
    # job='attendance_reminder'); notifications.tasks.send_class_teacher_attendance_reminders
    # remains as a manual `run_scheduled_jobs` backfill.
    'monthly-teacher-performance-snapshot': {
        # Freezes last month's teacher performance report (hr/performance/snapshots.py) and tells each
        # teacher. 03:15 on the 1st: after the 2am nightly snapshots, clear of the 3am weekly cleanups.
        'task': 'hr.tasks.freeze_teacher_performance',
        'schedule': crontab(day_of_month=1, hour=3, minute=15),
    },
    'nightly-attendance-risk-snapshot': {
        'task': 'academic_sessions.tasks.recompute_attendance_risk_snapshots',
        'schedule': crontab(hour=2, minute=0),
    },
    'nightly-student-risk-snapshot': {
        # Staggered 30 min after the attendance snapshot job to spread DB load.
        'task': 'academic_sessions.tasks.recompute_student_risk_snapshots',
        'schedule': crontab(hour=2, minute=30),
    },
    'nightly-enrollment-drift-check': {
        # Class/section/roll records that disagree -> log + one admin alert.
        # After the risk snapshots, before the 3am weekly cleanups.
        'task': 'academic_sessions.tasks.check_enrollment_drift',
        'schedule': crontab(hour=2, minute=50),
    },
    'cleanup-old-face-sessions': {
        # Existed since Phase 2 but was never scheduled (flagged in the
        # original investigation and design doc §8) — fixing that omission
        # here alongside the new live-detection-event purge below.
        'task': 'face_attendance.tasks.cleanup_old_face_sessions',
        'schedule': crontab(hour=1, minute=0),
    },
    'cleanup-old-live-detection-events': {
        # No 'hours' kwarg on purpose — the task reads
        # FACE_RECOGNITION_SETTINGS['LIVE_EVENT_RETENTION_HOURS'] itself, so
        # tuning the retention window doesn't require touching this schedule.
        # Staggered 30 min after the face-session cleanup above.
        'task': 'face_attendance.tasks.cleanup_old_live_detection_events',
        'schedule': crontab(hour=1, minute=30),
    },
    'cleanup-old-face-audit-logs': {
        # No 'days' kwarg on purpose, same reasoning as the live-detection
        # cleanup above — see FACE_RECOGNITION_SETTINGS['AUDIT_LOG_RETENTION_DAYS'].
        # Staggered 30 min after the live-detection-event purge; this is a
        # much smaller/slower-growing table so a nightly run is plenty.
        'task': 'face_attendance.tasks.cleanup_old_face_audit_logs',
        'schedule': crontab(hour=1, minute=45),
    },
}

CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# =============================================================================
# Cache Configuration
# =============================================================================
REDIS_URL = os.getenv('REDIS_URL', '')


def _redis_url_with_db(url, db='1'):
    """
    Return `url` pointed at database `db`, replacing any existing path.

    Plain `url.rsplit('/', 1)[0] + '/db'` breaks when `url` has no path
    segment (e.g. `rediss://user:pass@host:6379`, the shape Upstash gives
    us) — the last '/' in that string is the second slash of the `rediss://`
    scheme separator, not a path separator, so the rsplit silently produces
    `rediss://db` with the host and credentials stripped out entirely.
    """
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f'/{db}', '', ''))


# Redis is the cache ONLY when REDIS_URL is set on purpose. It used to fall back to
# CELERY_BROKER_URL, which silently made a remote Upstash instance the cache and added
# a network round trip to every cached read (the cached dashboards got slower than the
# queries they were caching).
if REDIS_URL:
    _cache_location = _redis_url_with_db(REDIS_URL)
else:
    _cache_location = ''

if _cache_location:
    import ssl as _ssl

    # Without short socket timeouts, a misconfigured or unreachable Redis (common when
    # CELERY_BROKER_URL points to a dead URL) can block cache.get/set for many minutes.
    # That stalls views that use the cache (e.g. OCRRateThrottle, TOC job blob staging).
    _redis_pool_kwargs = {
        'socket_connect_timeout': int(os.getenv('REDIS_SOCKET_CONNECT_TIMEOUT', '3')),
        'socket_timeout': int(os.getenv('REDIS_SOCKET_TIMEOUT', '3')),
        'health_check_interval': int(os.getenv('REDIS_HEALTH_CHECK_INTERVAL', '30')),
    }
    if _cache_location.startswith('rediss://'):
        _redis_pool_kwargs['ssl_cert_reqs'] = _ssl.CERT_NONE
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': _cache_location,
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
                'CONNECTION_POOL_KWARGS': _redis_pool_kwargs,
            },
            'KEY_PREFIX': 'eduai',
            'TIMEOUT': 300,
        }
    }
    DJANGO_REDIS_IGNORE_EXCEPTIONS = True
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'eduai-cache',
        }
    }

def mask_url(url):
    """Hide the password (and username) in a connection URL so it is safe to log.

    Startup used to log the broker URL verbatim, which put the Upstash password in
    the Render logs for anyone with log access.
    """
    from urllib.parse import urlsplit, urlunsplit
    try:
        parts = urlsplit(url or '')
        if parts.username or parts.password:
            host = parts.hostname or ''
            if parts.port:
                host = f'{host}:{parts.port}'
            return urlunsplit((parts.scheme, f'***@{host}', parts.path, '', ''))
        return url or ''
    except ValueError:
        return '<unparseable url>'


# Log key environment variables for debugging (especially on Render)
import logging
logging.getLogger(__name__).info("ENVIRONMENT=%s", ENVIRONMENT)
logging.getLogger(__name__).info("CELERY_BROKER_URL=%r", mask_url(CELERY_BROKER_URL))
logging.getLogger(__name__).info("REDIS_URL=%r", mask_url(REDIS_URL))

# =============================================================================
# AI / LLM Configuration
# =============================================================================
# =============================================================================
# Kuickpay (End-to-End billing) — see docs/KUICKPAY_TECHNICAL_ASSESSMENT.md
# Nothing is enabled by default. Credentials come only from the environment.
# =============================================================================
KUICKPAY_ENABLED = os.getenv('EDU_KUICKPAY_ENABLED', 'false').lower() in ('1', 'true', 'yes')
KUICKPAY_USERNAME = os.getenv('EDU_KUICKPAY_USERNAME', '')
KUICKPAY_PASSWORD = os.getenv('EDU_KUICKPAY_PASSWORD', '')
# Zone of Kuickpay's tran_date/tran_time. The guide does not state it (question K-9).
KUICKPAY_TIMEZONE = os.getenv('EDU_KUICKPAY_TIMEZONE', 'Asia/Karachi')
# Unit of transaction_amount: RUPEES or MINOR (paisa). The guide does not state it (K-25), so while
# this is blank every payment is refused rather than credited at a guessed amount.
KUICKPAY_AMOUNT_UNIT = os.getenv('EDU_KUICKPAY_AMOUNT_UNIT', '').upper()
# Reject plain-HTTP calls. Turn off only for local development.
KUICKPAY_REQUIRE_HTTPS = os.getenv('EDU_KUICKPAY_REQUIRE_HTTPS', 'true').lower() in ('1', 'true', 'yes')

GROQ_API_KEY = os.getenv('EDU_GROQ_API_KEY', '')
GROQ_MODEL = os.getenv('EDU_GROQ_MODEL', 'openai/gpt-oss-120b')

# ── Second model provider: Cerebras (assistant only for now) ────────────────────────────────────
# Groq's free tier allows 200K tokens/day and 8K tokens/minute; Cerebras' allows 1M/day but only
# 5 requests/minute. The assistant calls LLM_PRIMARY first and falls back to the other provider on
# a rate limit or outage. Small calls (router, summaries) prefer Groq so they do not spend
# Cerebras' scarce requests. See assistant/llm.py.
CEREBRAS_API_KEY = os.getenv('EDU_CEREBRAS_API_KEY', '')
CEREBRAS_MODEL = os.getenv('EDU_CEREBRAS_MODEL', 'gpt-oss-120b')
# Blank = use the main model for the "fast" tier too (router, summaries). Set a smaller model to save tokens.
CEREBRAS_FAST_MODEL = os.getenv('EDU_CEREBRAS_FAST_MODEL', '')
GROQ_FAST_MODEL = os.getenv('EDU_GROQ_FAST_MODEL', '')
# Kill switch: false = Groq only, exactly the behaviour before Cerebras was added. Off by default since 2026-12-09: the
# Cerebras account ran out of credit (402 on every call) and, with no env var set on the server, it kept being tried first.
LLM_CEREBRAS_ENABLED = os.getenv('EDU_LLM_CEREBRAS_ENABLED', 'false').lower() in ('1', 'true', 'yes')
LLM_PRIMARY = os.getenv('EDU_LLM_PRIMARY', 'groq')              # 'cerebras' or 'groq'
# Local guard so we do not burn a request on a certain 429 (per server process; a 429 still falls back).
LLM_CEREBRAS_RPM = int(os.getenv('EDU_LLM_CEREBRAS_RPM', '5'))
# Blank omits the field. Set per what `manage.py llm_probe` reports the provider accepts.
GROQ_REASONING_EFFORT = os.getenv('EDU_GROQ_REASONING_EFFORT', 'low')
CEREBRAS_REASONING_EFFORT = os.getenv('EDU_CEREBRAS_REASONING_EFFORT', 'low')
GROQ_MAX_TOKENS_PARAM = os.getenv('EDU_GROQ_MAX_TOKENS_PARAM', 'max_tokens')
CEREBRAS_MAX_TOKENS_PARAM = os.getenv('EDU_CEREBRAS_MAX_TOKENS_PARAM', 'max_tokens')
# More providers (Google AI Studio, OpenRouter, GitHub Models, paid fallbacks) and every provider's privacy flags live in
# assistant/llm_providers.json; point this at another file to change them without a code change. Blank = that file.
LLM_PROVIDERS_FILE = os.getenv('EDU_LLM_PROVIDERS_FILE', '')
# ── Voice (speech-to-text through Groq Whisper) ─────────────────────────────────────────────────
# Audio is sent to Groq for the request only; it is never stored. Kill switch: EDU_VOICE_ENABLED=false.
VOICE_ENABLED = os.getenv('EDU_VOICE_ENABLED', 'true').lower() in ('1', 'true', 'yes')
# whisper-large-v3-turbo is faster and cheaper; whisper-large-v3 is more accurate. Pick with `manage.py stt_probe`.
STT_MODEL = os.getenv('EDU_STT_MODEL', 'whisper-large-v3-turbo')
# Blank = detect the language. 'ur' forces Urdu (Roman-Urdu speech is Urdu speech); the client can override per request.
STT_LANGUAGE = os.getenv('EDU_STT_LANGUAGE', '')
# A few words that bias Whisper toward the vocabulary of a school; not student names or any personal data.
STT_PROMPT = os.getenv('EDU_STT_PROMPT', 'School assistant. hazri, ghair hazir, chutti, fee, class 5A, lesson plan, diary, attendance, expense.')
STT_MAX_BYTES = int(os.getenv('EDU_STT_MAX_BYTES', str(4 * 1024 * 1024)))
VOICE_DAILY_PER_USER = int(os.getenv('EDU_VOICE_DAILY_PER_USER', '150'))     # transcriptions + spoken rewrites

# Per-school switch default when a school has no explicit setting (School.ai_config['assistant_enabled']).
# Production rollout: set false, then turn schools on one by one with `manage.py assistant_switch`.
ASSISTANT_DEFAULT_ENABLED = os.getenv('EDU_ASSISTANT_DEFAULT_ENABLED', 'true').lower() in ('1', 'true', 'yes')
# Older per-feature text calls (digest, student summary, ...) go through the assistant gateway, on Groq only
# (no school data to Cerebras until the owner has read its terms). false = the old direct Groq SDK call, no redeploy of code.
LEGACY_VIA_GATEWAY = os.getenv('EDU_LEGACY_VIA_GATEWAY', 'true').lower() in ('1', 'true', 'yes')
# Per-person daily model-token allowance (all schools together); 0 = no cap. At ~7k tokens a question,
# 60k is about 8 questions a day for staff and 250k about 35 for school leaders.
USER_DAILY_TOKENS = int(os.getenv('EDU_USER_DAILY_TOKENS', '60000'))
ADMIN_DAILY_TOKENS = int(os.getenv('EDU_ADMIN_DAILY_TOKENS', '250000'))

# Daily token budgets, only used to show "percent used" in `manage.py llm_status`.
LLM_DAILY_BUDGETS = {'groq': int(os.getenv('EDU_GROQ_DAILY_TOKENS', '200000')),
                     'cerebras': int(os.getenv('EDU_CEREBRAS_DAILY_TOKENS', '1000000'))}

# Attendance Register OCR — PARKED (2026-05-13)
# Set OCR_ENABLED=true only to re-activate the AI register scan feature.
# See: backend/attendance/_deprecated_ocr/README.md
OCR_ENABLED = os.getenv('OCR_ENABLED', 'False').lower() in ('true', '1', 'yes')

# Calendar "Suggested holidays" reads Google's public Holidays in Pakistan feed (no key needed).
# Set to false to switch the feature off without a deploy.
HOLIDAY_SUGGESTIONS_ENABLED = os.getenv('HOLIDAY_SUGGESTIONS_ENABLED', 'True').lower() in ('true', '1', 'yes')

# Vision Pipeline: Use vision AI instead of OCR for handwritten registers
# Set to False to use legacy Tesseract OCR pipeline
# NOTE: Unused while OCR_ENABLED=False. Kept for future re-activation.
USE_VISION_PIPELINE = os.getenv('USE_VISION_PIPELINE', 'True').lower() in ('true', '1', 'yes')

# Vision provider: 'google' (recommended), 'groq'
# Google Vision has specialized handwriting detection - best for handwritten registers
VISION_PROVIDER = os.getenv('VISION_PROVIDER', 'google')
# Paper OCR rebuilds the page from Google Vision's word positions (margin marks, stacked fractions, side-by-side
# parts, drawings, boxes for the photo highlight) before the LLM reads it. Off by default; any failure in it
# falls back to the flat OCR text.
PAPER_LAYOUT_V2 = os.getenv('PAPER_LAYOUT_V2', 'false').lower() in ('1', 'true', 'yes')

# Groq Vision model (if using groq provider)
GROQ_VISION_MODEL = os.getenv('GROQ_VISION_MODEL', 'llama-3.2-11b-vision-preview')

# Paper Builder v2 scan (photo -> blocks). Separate from GROQ_VISION_MODEL so the old text-only scan
# (still used by the phone until Phase 6) is not changed by trying models here. The Groq default was
# Groq's vision model on 2026-11-16 (Llama 4 Scout was retired); Groq retires models often, so it is overridable.
# Main scan service, then the fallback used when it is busy, out of quota or not set up (user decision
# 2026-11-16 after testing both on the Play Group papers). Set PAPER_SCAN_FALLBACK='' for no fallback.
PAPER_SCAN_PROVIDER = os.getenv('PAPER_SCAN_PROVIDER', 'gemini')  # 'gemini' or 'groq'
PAPER_SCAN_FALLBACK = os.getenv('PAPER_SCAN_FALLBACK', 'groq')
# Question Parts Phase 7: 'parts' asks the main provider for questions made of parts; 'blocks' goes back to the old
# block types (one setting, no deploy, if the parts scan reads real papers worse). Groq always uses the old blocks.
PAPER_SCAN_SHAPE = os.getenv('PAPER_SCAN_SHAPE', 'parts')
# 'crop' (default): a picture on the photo is cut out; a library picture is used only when no box can be cut.
# 'library': a library picture with the same name wins (the pre-Phase-7 rule).
PAPER_SCAN_PICTURES = os.getenv('PAPER_SCAN_PICTURES', 'crop')
PAPER_SCAN_GROQ_MODEL = os.getenv('PAPER_SCAN_GROQ_MODEL', 'qwen/qwen3.8-27b')
PAPER_SCAN_GROQ_MAX_TOKENS = int(os.getenv('PAPER_SCAN_GROQ_MAX_TOKENS', '1000'))
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
PAPER_SCAN_GEMINI_MODEL = os.getenv('PAPER_SCAN_GEMINI_MODEL', 'gemini-3.8-flash')

# Google Cloud Vision API Configuration
# Option 1: Use API Key (simpler setup)
GOOGLE_VISION_API_KEY = os.getenv('GOOGLE_VISION_API_KEY', '')
# Option 2: Use Service Account JSON file (more secure, supports more features)
GOOGLE_APPLICATION_CREDENTIALS = os.getenv('GOOGLE_APPLICATION_CREDENTIALS', '')

# OCR Configuration (legacy - used when USE_VISION_PIPELINE=False)
TESSERACT_CMD = os.getenv('TESSERACT_CMD', r'C:\Program Files\Tesseract-OCR\tesseract.exe')

# =============================================================================
# Supabase Configuration (for file storage)
# =============================================================================
SUPABASE_URL = os.getenv('SUPABASE_URL', '').strip()
SUPABASE_KEY = os.getenv('SUPABASE_KEY', '').strip()
SUPABASE_BUCKET = os.getenv('SUPABASE_BUCKET', 'atten-reg').strip()

# =============================================================================
# WhatsApp Configuration — DEPRECATED (2026-05-13)
# WhatsApp integration removed. In-app notifications and future push notifications
# are now the primary alert channels. See: backend/core/_deprecated_whatsapp/README.md
# Uncomment and configure ONLY if re-enabling the integration.
# =============================================================================
# WHATSAPP_PROVIDER = os.getenv('WHATSAPP_PROVIDER', 'http').strip().lower()
# WHATSAPP_API_URL = os.getenv('WHATSAPP_API_URL', '')
# WHATSAPP_API_KEY = os.getenv('WHATSAPP_API_KEY', '')

# =============================================================================
# Email / SMTP Configuration
# =============================================================================
EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if ENVIRONMENT == 'local' else 'django.core.mail.backends.smtp.EmailBackend',
).strip().strip('"').strip("'")
EMAIL_HOST = os.getenv('EDU_EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EDU_EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EDU_EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.getenv('EDU_EMAIL_HOST_PASSWORD', '').strip()
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'true').lower() in ('true', '1', 'yes')
EMAIL_USE_SSL = os.getenv('EDU_EMAIL_USE_SSL', 'false').lower() in ('true', '1', 'yes')
EMAIL_TIMEOUT = int(os.getenv('EMAIL_TIMEOUT', '20'))
DEFAULT_FROM_EMAIL = os.getenv('EDU_DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'noreply@koderkids.pk').strip()

# Base URL of the web app for links sent by email (password reset). Without this the views fell
# back to http://localhost:3000, so reset emails sent from production pointed at localhost.
FRONTEND_URL = os.getenv('FRONTEND_URL', 'https://www.educationai.pk').strip().rstrip('/')

# =============================================================================
# Careers Application Email Configuration
# =============================================================================
CAREERS_EMAIL_RECIPIENT = os.getenv('CAREERS_EMAIL_RECIPIENT', 'admin@koderkids.pk').strip()
CAREERS_EMAIL_SENDER = os.getenv(
    'CAREERS_EMAIL_SENDER',
    DEFAULT_FROM_EMAIL,
).strip()
CAREERS_SAVE_TO_DB = os.getenv('CAREERS_SAVE_TO_DB', 'true').lower() in ('true', '1', 'yes')
LANDING_FORMS_EMAIL_RECIPIENT = os.getenv(
    'LANDING_FORMS_EMAIL_RECIPIENT',
    CAREERS_EMAIL_RECIPIENT,
).strip()
LANDING_FORMS_EMAIL_SENDER = os.getenv(
    'LANDING_FORMS_EMAIL_SENDER',
    CAREERS_EMAIL_SENDER,
).strip()

# Optional: after a public demo form submission, email the visitor demo login details.
DEMO_ACCESS_EMAIL_ENABLED = os.getenv('DEMO_ACCESS_EMAIL_ENABLED', 'false').lower() in (
    'true',
    '1',
    'yes',
)
DEMO_ACCESS_LOGIN_URL = os.getenv('DEMO_ACCESS_LOGIN_URL', '').strip()
DEMO_ACCESS_USERNAME = os.getenv('DEMO_ACCESS_USERNAME', '').strip()
DEMO_ACCESS_PASSWORD = os.getenv('DEMO_ACCESS_PASSWORD', '').strip()
DEMO_ACCESS_EMAIL_SUBJECT = os.getenv(
    'DEMO_ACCESS_EMAIL_SUBJECT',
    'Your Education AI demo access',
).strip()
DEMO_ACCESS_EMAIL_SENDER = os.getenv(
    'DEMO_ACCESS_EMAIL_SENDER',
    LANDING_FORMS_EMAIL_SENDER,
).strip()

# School ID of the public demo tenant (see docs/DEMO_SHOWCASE_DATA.md) — used to
# scope LoginEvent aggregates on the SuperAdmin dashboard's demo_insights endpoint.
DEMO_SCHOOL_ID = int(os.getenv('DEMO_SCHOOL_ID', '42'))

# Optional: notify the team whenever someone signs into the demo school, so a
# superadmin knows demo credentials are actually being used, not just sent out.
DEMO_LOGIN_ALERT_EMAIL_ENABLED = os.getenv('DEMO_LOGIN_ALERT_EMAIL_ENABLED', 'false').lower() in (
    'true',
    '1',
    'yes',
)
DEMO_LOGIN_ALERT_EMAIL_RECIPIENT = os.getenv(
    'DEMO_LOGIN_ALERT_EMAIL_RECIPIENT',
    LANDING_FORMS_EMAIL_RECIPIENT,
).strip()

# =============================================================================
# Attendance AI Settings
# =============================================================================
ATTENDANCE_AI_SETTINGS = {
    'MIN_IMAGE_WIDTH': 300,
    'MIN_IMAGE_HEIGHT': 300,
    'OCR_CONFIDENCE_THRESHOLD': 0.7,
    'FUZZY_MATCH_THRESHOLD': 70,  # Minimum score for fuzzy name matching
}

# =============================================================================
# Face Recognition Settings
# =============================================================================
FACE_RECOGNITION_SETTINGS = {
    # Distance thresholds (L2 / Euclidean), keyed by embedding_version.
    # Different embedding models produce numerically incomparable vector
    # spaces with different score distributions, so thresholds cannot be
    # shared across versions — add a new key here for each new model.
    # Lower distance = better match. Anything >= medium is IGNORED.
    'THRESHOLDS': {
        'dlib_v1': {
            'HIGH_CONFIDENCE_THRESHOLD': 0.40,   # Auto-match (very confident)
            'MEDIUM_CONFIDENCE_THRESHOLD': 0.55,  # Flag for review
        },
        # face-api.js's face-recognition model is a direct TF.js port of the
        # same dlib ResNet architecture, so its L2 distance distribution is
        # expected to be close to dlib_v1's — these values reuse dlib_v1's
        # numbers as a starting point ONLY. Design doc §2 flags this as
        # needing empirical validation once real faceapi_v1 enrollment/match
        # data exists; do not treat these as tuned.
        'faceapi_v1': {
            'HIGH_CONFIDENCE_THRESHOLD': 0.40,
            'MEDIUM_CONFIDENCE_THRESHOLD': 0.55,
        },
    },
    'DEFAULT_EMBEDDING_VERSION': 'dlib_v1',

    # Face detection constraints
    # 60, not 15: a normal classroom photo has 25-45 faces, and the old cap
    # failed the whole session outright (the UI already only warns past 25).
    'MAX_FACES_PER_IMAGE': 60,
    'MIN_FACE_SIZE': 60,  # Minimum face width/height in pixels
    # HOG upsampling passes. 1 = dlib default. 2 finds smaller/back-row faces
    # but is ~4x slower per photo — keep at 1 until real classroom photos show
    # missed faces (see scripts/face_eval).
    'DETECTION_UPSAMPLE': 1,

    # Multi-sample enrollment (Phase 2). The matcher scores a student by their
    # closest sample, so a few varied samples raise auto-match rates without
    # adding wrong matches (measured on LFW: 1 -> 5 samples, 32% -> 64% auto).
    'MAX_SAMPLES_PER_STUDENT': 5,       # per embedding version; extras are deactivated, never deleted
    'RECOMMENDED_SAMPLES': 3,           # below this the coverage view says "add more"
    # A new sample farther than this from the student's existing samples is
    # probably a different person (the same-person p95 on LFW is ~0.58).
    'SAMPLE_CONSISTENCY_MAX_DISTANCE': 0.60,
    # Nearly identical to an existing sample = a repeated frame, no new information.
    'SAMPLE_DUPLICATE_MIN_DISTANCE': 0.03,
    'REFRESH_AFTER_DAYS': 365,          # children change; flag enrollments older than this

    # Quality filtering
    'MIN_BLUR_SCORE': 50.0,  # Laplacian variance threshold

    # Embedding
    'EMBEDDING_MODEL': 'dlib_v1',  # face_recognition default (128-d)
    'NUM_JITTERS': 1,  # Number of times to re-sample face for encoding (1=fast, 10=accurate)

    # Storage
    'FACE_CROPS_FOLDER': 'face-crops',  # Supabase folder for cropped faces
    'ENROLLMENT_FOLDER': 'face-enrollment',  # Supabase folder for enrollment photos

    # Retention (design doc §8/§9.3): a FaceLiveDetectionEvent row is only
    # needed for same-day dedup + same-day admin troubleshooting (Phase 2.5's
    # live-events log) — once that window passes it's purged regardless of
    # resulted_in_attendance, since the actual outcome already lives
    # permanently in AttendanceRecord. See face_attendance.tasks.cleanup_old_live_detection_events.
    'LIVE_EVENT_RETENTION_HOURS': 48,

    # FaceAuditLog (Phase 3a) keeps actor/student identity attached — unlike
    # FaceMatchThresholdSample, it isn't stripped of who's involved — so it
    # follows FaceLiveDetectionEvent's data-minimization precedent rather
    # than being kept indefinitely. A year is long enough for a school's own
    # audit/compliance needs while still bounding the table's growth. See
    # face_attendance.tasks.cleanup_old_face_audit_logs.
    'AUDIT_LOG_RETENTION_DAYS': 365,
}

# =============================================================================
# Production Security Settings
# =============================================================================
if IS_PRODUCTION:
    # HTTPS: Render handles SSL at the load balancer — no redirect needed inside Django.
    # SECURE_SSL_REDIRECT is intentionally False to avoid breaking Render health checks.
    SECURE_SSL_REDIRECT = False
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

    # HSTS (HTTP Strict Transport Security)
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

    # Cookie security
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True

    # Content security
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = 'DENY'

    # Tighten JWT in production
    SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'] = timedelta(hours=1)
    SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'] = timedelta(days=1)

# =============================================================================
# Logging Configuration
# =============================================================================
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO' if not IS_PRODUCTION else 'WARNING',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO' if not IS_PRODUCTION else 'WARNING',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING' if not IS_PRODUCTION else 'ERROR',
            'propagate': False,
        },
        'django.server': {
            'handlers': ['console'],
            'level': 'WARNING' if not IS_PRODUCTION else 'ERROR',
            'propagate': False,
        },
        'django.db.backends': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'attendance': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'finance': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'schools': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'users': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'brochure': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

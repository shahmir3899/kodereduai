"""Whether "Read with AI" can be used (docs/PAPER_UPLOAD_NEXT_PLAN.md, step 3).

Our key cannot ask Google for its balance, so a refusal is remembered for an hour, for all schools. If the cache is lost the
button is simply on: a teacher sees one error, and that sets it again.
"""
import logging

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

KEY = 'paper_ai_refused'
SECONDS = 60 * 60
REFUSED = (401, 402, 403)  # no credit, or a bad key; "busy" (429, 5xx) passes by itself

MSG_OFF = 'AI reading is not available right now.'
MSG_OFF_NEEDED = f'{MSG_OFF} This file can only be read by AI. Upload the Word file if you have it.'


def is_available() -> bool:
    return bool(getattr(settings, 'GEMINI_API_KEY', '')) and not cache.get(KEY)


def note(status_code: int) -> None:
    """What Gemini answered to a call."""
    if status_code in REFUSED:
        cache.set(KEY, status_code, SECONDS)
    elif status_code == 200:
        cache.delete(KEY)


def check_now() -> str:
    """One tiny Gemini call, after a top-up. Returns what to tell the super admin."""
    from .paper_scan_blocks import GEMINI_URL

    key = getattr(settings, 'GEMINI_API_KEY', '')
    if not key:
        return 'No Gemini key is set on this server.'
    try:
        response = requests.post(
            GEMINI_URL.format(model=getattr(settings, 'PAPER_SCAN_GEMINI_MODEL', '')), timeout=30,
            headers={'x-goog-api-key': key}, json={'contents': [{'parts': [{'text': 'Hi'}]}], 'generationConfig': {'maxOutputTokens': 16}})
    except requests.RequestException:
        logger.exception('AI check: request failed')
        return 'Google could not be reached. Please try again.'
    note(response.status_code)
    if response.status_code == 200:
        return 'AI reading is working.'
    if response.status_code in REFUSED:
        return f'Google refused the request (error {response.status_code}): no credit left, or a wrong key.'
    return f'Google did not answer properly (error {response.status_code}). Please try again later.'

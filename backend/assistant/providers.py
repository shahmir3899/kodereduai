"""The model providers behind the assistant: Groq and Cerebras built in, others from llm_providers.json.

All speak the OpenAI chat-completions dialect, so one small httpx client serves both. Using
httpx directly (not the Groq SDK) matters for two reasons: the SDK silently retries a 429 with its
own back-off (seconds lost, invisible to us), and it hides the response headers that say how much
budget is left. Keys come from the environment only and are never logged.
"""
import logging
import re

import httpx
from django.conf import settings

from . import provider_config
from .provider_config import CEREBRAS, GROQ

logger = logging.getLogger(__name__)

BASE_URLS = {
    GROQ: 'https://api.groq.com/openai/v1',
    CEREBRAS: 'https://api.cerebras.ai/v1',
}
DEFAULT_TIMEOUT = 40.0


class ProviderError(Exception):
    """A provider call failed. `kind` tells the gateway what to do next:
    rate_limit -> rest this provider until `retry_after` and use the other
    server / network -> rest it briefly and use the other
    bad_request -> the request itself was refused (e.g. a malformed tool call): retry once, then give up on it
    context_length -> the prompt is too long for this model: only a model with a larger context can help
    auth -> misconfigured key: never retry on this provider
    billing -> out of credit (402): a retry cannot help, so rest it for the longest rest"""

    def __init__(self, provider, kind, message, status=None, retry_after=None):
        super().__init__(f'{provider}: {message}')
        self.provider, self.kind, self.status, self.retry_after = provider, kind, status, retry_after


def base_url(provider):
    if provider in BASE_URLS:
        return BASE_URLS[provider]
    spec = provider_config.get(provider)
    return spec.base_url if spec else ''


def api_keys(provider):
    return provider_config.keys_for(provider)


def api_key(provider):
    """The first key: for one-off tools (probe, voice). The gateway rotates through api_keys()."""
    keys = api_keys(provider)
    return keys[0] if keys else ''


def model_for(provider, tier='main'):
    """The model id for a provider and tier ('main', 'fast' or 'reasoning'). A blank fast model means "same as main"."""
    if provider in (GROQ, CEREBRAS):
        if provider == GROQ:
            main, fast = settings.GROQ_MODEL, getattr(settings, 'GROQ_FAST_MODEL', '')
        else:
            main, fast = settings.CEREBRAS_MODEL, getattr(settings, 'CEREBRAS_FAST_MODEL', '')
        return (fast or main) if tier == 'fast' else main
    spec = provider_config.get(provider)
    models = (spec.models if spec else {}) or {}
    main = models.get('default', '')
    if tier == 'fast':
        return models.get('fast') or main
    if tier == 'reasoning':
        return models.get('reasoning') or main
    return main


def reasoning_effort_for(provider):
    """'low' keeps answers quick. Blank omits the field (for a model that rejects it). Only the built-ins send it."""
    if provider == GROQ:
        return settings.GROQ_REASONING_EFFORT or None
    if provider == CEREBRAS:
        return settings.CEREBRAS_REASONING_EFFORT or None
    return None


def max_tokens_param(provider):
    if provider == GROQ:
        return settings.GROQ_MAX_TOKENS_PARAM
    if provider == CEREBRAS:
        return settings.CEREBRAS_MAX_TOKENS_PARAM
    spec = provider_config.get(provider)
    return spec.max_tokens_param if spec else 'max_tokens'


_CONTEXT_TOO_LONG = re.compile(r'context[ _-]?(length|window)|maximum context|too many tokens|prompt is too long|reduce the length',
                               re.IGNORECASE)
_RETRY_IN = re.compile(r'try again in\s+(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:([\d.]+)s)?', re.IGNORECASE)


def parse_retry_after(headers, message=''):
    """Seconds to wait, from `retry-after` or from text like "try again in 5m41.28s". None if unknown."""
    raw = (headers or {}).get('retry-after')
    if raw:
        try:
            return max(float(raw), 1.0)
        except ValueError:
            pass
    match = _RETRY_IN.search(message or '')
    if match and any(match.groups()):
        h, m, s = (float(g) if g else 0.0 for g in match.groups())
        return max(h * 3600 + m * 60 + s, 1.0)
    return None


def parse_duration(text):
    """"6s", "1m30.5s", "2h" or a plain number of seconds -> seconds, or None."""
    if text is None:
        return None
    text = str(text).strip()
    try:
        return float(text)
    except ValueError:
        pass
    match = re.fullmatch(r'(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?', text)
    if not match or not any(match.groups()):
        return None
    h, m, s, ms = (float(g) if g else 0.0 for g in match.groups())
    return h * 3600 + m * 60 + s + ms / 1000


def _classify(provider, response):
    try:
        body = response.json()
        message = (body.get('error') or {}).get('message') if isinstance(body.get('error'), dict) else str(body)[:300]
    except Exception:
        message = response.text[:300]
    message = message or f'HTTP {response.status_code}'
    status = response.status_code
    retry_after = parse_retry_after(response.headers, message)
    if status == 429:
        return ProviderError(provider, 'rate_limit', message[:300], status, retry_after)
    if status in (401, 403):
        # A 403 is often not the key at all (e.g. "model blocked at the project level"), so keep the
        # provider's own reason - minus the key, in case an error body ever echoed it.
        reason = message if status == 403 else 'the API key was refused'
        for key in api_keys(provider):
            reason = reason.replace(key, '***')
        return ProviderError(provider, 'auth', reason[:300], status)
    if status == 402:
        # Seen 2026-12-09: Cerebras answered 402 "payment required" on every call and, filed as bad_request, was retried and
        # tried again on each new message, adding ~1.5s before every Groq fallback.
        return ProviderError(provider, 'billing', message[:300], status)
    if status >= 500:
        return ProviderError(provider, 'server', message[:300], status)
    if status in (400, 413) and _CONTEXT_TOO_LONG.search(message):
        return ProviderError(provider, 'context_length', message[:300], status)
    return ProviderError(provider, 'bad_request', message[:300], status)


def _headers(provider, key=None):
    key = key or api_key(provider)
    return {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}


def post_chat(provider, payload, timeout=DEFAULT_TIMEOUT, key=None):
    """POST /chat/completions with `key` (default: the provider's first). Returns (json, response_headers) or raises
    ProviderError. This is the only function that talks to a model API, so tests patch it (and a tripwire guards it)."""
    try:
        response = httpx.post(f'{base_url(provider)}/chat/completions', json=payload, headers=_headers(provider, key), timeout=timeout)
    except httpx.TimeoutException:
        raise ProviderError(provider, 'server', 'timed out')
    except httpx.HTTPError as exc:
        raise ProviderError(provider, 'server', f'network error: {type(exc).__name__}')
    if response.status_code != 200:
        raise _classify(provider, response)
    try:
        return response.json(), dict(response.headers)
    except ValueError:
        raise ProviderError(provider, 'server', 'invalid JSON in the response')


def list_models(provider, timeout=15.0):
    """GET /models: the model ids this key can use (used by the probe)."""
    try:
        response = httpx.get(f'{base_url(provider)}/models', headers=_headers(provider), timeout=timeout)
    except httpx.HTTPError as exc:
        raise ProviderError(provider, 'server', f'network error: {type(exc).__name__}')
    if response.status_code != 200:
        raise _classify(provider, response)
    data = response.json()
    return sorted(m.get('id', '') for m in data.get('data', data if isinstance(data, list) else []))


def post_transcription(audio, filename, content_type, model, language='', prompt='', timeout=60.0):
    """POST /audio/transcriptions (Groq Whisper). Returns the verbose_json dict (text, language, duration).
    Speech-to-text exists only on Groq here; Cerebras has no audio API. Like post_chat, this is the single
    function that sends audio out, so tests patch it and the test tripwire guards it. The audio is only held
    in memory for the request - never written to disk or logged."""
    data = {'model': model, 'response_format': 'verbose_json', 'temperature': '0'}
    if language:
        data['language'] = language
    if prompt:
        data['prompt'] = prompt
    headers = {'Authorization': f'Bearer {api_key(GROQ)}'}
    try:
        response = httpx.post(f'{BASE_URLS[GROQ]}/audio/transcriptions', data=data, headers=headers,
                              files={'file': (filename, audio, content_type)}, timeout=timeout)
    except httpx.TimeoutException:
        raise ProviderError(GROQ, 'server', 'timed out')
    except httpx.HTTPError as exc:
        raise ProviderError(GROQ, 'server', f'network error: {type(exc).__name__}')
    if response.status_code != 200:
        raise _classify(GROQ, response)
    try:
        return response.json()
    except ValueError:
        raise ProviderError(GROQ, 'server', 'invalid JSON in the response')


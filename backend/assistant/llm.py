"""The model gateway for the assistant: one `complete()` call, Groq + Cerebras and any providers in llm_providers.json.

Lean by design - primary with fallback, no balancing maths:
  * `main` calls (the tool loop, big prompts) go to LLM_PRIMARY first, `fast` calls (router,
    summaries: tiny prompts) go to the OTHER provider first, so Cerebras' 5 requests/minute are
    kept for the calls that need its 90K tokens/minute.
  * A 429 or an outage rests that provider (for as long as it asked) and the call moves to the
    other one. If both are resting the user gets the normal "temporarily unavailable" answer.
  * Rest state and the request guard are per server process: no shared-cache traffic per call.
    The only shared write is one counter increment per call (tokens used today).
  * Kill switch: EDU_LLM_CEREBRAS_ENABLED=false makes this Groq-only again.
  * Other providers (assistant/llm_providers.json) come after the built-ins, by priority; `is_paid_fallback` ones only
    after every free one failed, with a short jittered pause between them.
  * A provider may have several keys (comma-separated); they are used in turn. A 429 pauses that key only, a refused
    key (401/403) is dropped until the process restarts, and the next key or provider is tried at once.
  * `sensitive=True` uses only providers the owner marked zero_retention (or paid) and not allows_training.
Tests mock `complete` (and a tripwire guards `providers.post_chat`).
"""
import json
import logging
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from django.conf import settings
from django.core.cache import cache

from . import provider_config, providers, usage
from .providers import CEREBRAS, GROQ, ProviderError

logger = logging.getLogger(__name__)

DEFAULT_REST_SECONDS = 60.0         # a 429 that does not say how long
SERVER_REST_SECONDS = 20.0          # an outage or timeout
MAX_REST_SECONDS = 3600.0
COUNTER_TTL = 2 * 24 * 3600
BUSY_WAIT_CAP = 60.0                # the longest wait the screen counts down; past that "try again later" is more honest


@dataclass
class LLMReply:
    content: str = ''
    # [{id, name, arguments (dict or None if unparseable), raw_arguments (str)}]
    tool_calls: list = field(default_factory=list)
    provider: str = ''
    model: str = ''
    usage: dict = field(default_factory=dict)


class LLMUnavailable(Exception):
    pass


class LLMBusy(LLMUnavailable):
    """Every provider is out of room for now but will be back: `retry_after` seconds (capped at a minute) is
    what the screen counts down. A subclass, so callers that only know LLMUnavailable keep working."""

    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = int(min(max(retry_after, 1.0), BUSY_WAIT_CAP)) + 1


class AllProvidersExhaustedError(LLMUnavailable):
    """Every provider in the plan was tried and none answered. A subclass, so existing callers keep working."""


_lock = threading.Lock()
_resting_until = {}                  # provider -> time.monotonic() when it may be used again
_key_resting_until = {}              # (provider, key index) -> time.monotonic() when that key may be used again
_key_disabled = set()                # (provider, key index) refused as invalid: unused until the process restarts
_key_cursor = {}                     # provider -> how many calls have started on it (round-robin position)
_recent_cerebras = deque()           # monotonic timestamps of Cerebras requests in the last minute


# ── provider choice ──────────────────────────────────────────────────────────

def configured(provider):
    spec = provider_config.get(provider)
    if not spec or not spec.enabled or not providers.api_keys(provider):
        return False
    return settings.LLM_CEREBRAS_ENABLED if provider == CEREBRAS else True


def _builtin_order(tier):
    primary = settings.LLM_PRIMARY if settings.LLM_PRIMARY in (GROQ, CEREBRAS) else CEREBRAS
    other = GROQ if primary == CEREBRAS else CEREBRAS
    order = [primary, other]
    if tier == 'fast' and primary == CEREBRAS:
        order = [GROQ, CEREBRAS]           # spend Groq's cheap requests on small calls
    return order


def order_for(tier):
    """Built-ins first (LLM_PRIMARY decides between them), then other free providers by priority, then paid ones."""
    specs = provider_config.load().values()
    by_priority = lambda spec: (spec.priority, spec.name)     # noqa: E731
    free = sorted((s for s in specs if not s.builtin and not s.is_paid_fallback), key=by_priority)
    paid = sorted((s for s in specs if not s.builtin and s.is_paid_fallback), key=by_priority)
    order = _builtin_order(tier) + [s.name for s in free] + [s.name for s in paid]
    return [p for p in order if configured(p)]


def key_alias(provider, index):
    keys = providers.api_keys(provider)
    return f'{provider}#{index + 1} {provider_config.mask(keys[index] if index < len(keys) else "")}'


def key_rest_remaining(provider, index):
    with _lock:
        return max(_key_resting_until.get((provider, index), 0.0) - time.monotonic(), 0.0)


def rest_remaining(provider):
    """Seconds until the provider can take a call: its own rest, or the soonest of its keys. A provider whose every
    key was refused counts as resting for the longest rest."""
    count = len(providers.api_keys(provider))
    now = time.monotonic()
    with _lock:
        whole = max(_resting_until.get(provider, 0.0) - now, 0.0)
        usable = [i for i in range(count) if (provider, i) not in _key_disabled]
        if count and not usable:
            return MAX_REST_SECONDS
        keys = min((max(_key_resting_until.get((provider, i), 0.0) - now, 0.0) for i in usable), default=0.0)
    return max(whole, keys)


def rest(provider, seconds, key_index=None):
    """Rest a whole provider (an outage) or, with `key_index`, one of its keys (that key's rate limit)."""
    seconds = min(max(seconds, 1.0), MAX_REST_SECONDS)
    with _lock:
        if key_index is None:
            _resting_until[provider] = time.monotonic() + seconds
        else:
            _key_resting_until[(provider, key_index)] = time.monotonic() + seconds
    who = provider if key_index is None else key_alias(provider, key_index)
    logger.warning('llm provider %s resting for %.0fs', who, seconds)


def disable_key(provider, index):
    with _lock:
        _key_disabled.add((provider, index))
    logger.warning('llm key %s was refused (invalid or revoked); not used again until restart', key_alias(provider, index))


def _keys_in_turn(provider):
    """Usable, awake key indexes, starting one further along on every call so the load is spread across keys."""
    count = len(providers.api_keys(provider))
    if not count:
        return []
    now = time.monotonic()
    with _lock:
        start = _key_cursor.get(provider, 0)
        _key_cursor[provider] = start + 1
        turn = [(start + k) % count for k in range(count)]
        return [i for i in turn if (provider, i) not in _key_disabled and _key_resting_until.get((provider, i), 0.0) <= now]


def _paid_backoff(tries):
    """A short jittered pause between paid fallbacks only: free providers are tried back to back."""
    return random.uniform(0.5, 1.0) * min(0.25 * 2 ** tries, 2.0)


def _guard_blocks(provider):
    """True when this process has already used the provider's per-minute request allowance."""
    if provider != CEREBRAS or settings.LLM_CEREBRAS_RPM <= 0:
        return False
    cutoff = time.monotonic() - 60.0
    with _lock:
        while _recent_cerebras and _recent_cerebras[0] < cutoff:
            _recent_cerebras.popleft()
        return len(_recent_cerebras) >= settings.LLM_CEREBRAS_RPM


def _note_request(provider):
    if provider == CEREBRAS:
        with _lock:
            _recent_cerebras.append(time.monotonic())


def reset_state():
    """For tests and `llm_status --reset`."""
    with _lock:
        _resting_until.clear()
        _key_resting_until.clear()
        _key_disabled.clear()
        _key_cursor.clear()
        _recent_cerebras.clear()
        _last_limits.clear()
        _limits_seen_at.clear()


# ── what the server says is left ─────────────────────────────────────────────

_last_limits = {}                    # provider -> {header: value} from the latest answer (this process)
_limits_seen_at = {}                 # provider -> time.monotonic() when _last_limits was stored
LOW_TOKENS = 1500                    # below this many tokens left in a window, stop sending big prompts there


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _learn_from_headers(provider, headers, key_index=None):
    """Rest a provider the moment the server reports an empty window, instead of finding out by a 429.
    Cerebras reports remaining requests/tokens per minute, hour and day; Groq reports remaining requests
    and tokens plus when each resets."""
    h = {str(k).lower(): v for k, v in (headers or {}).items() if str(k).lower().startswith('x-ratelimit')}
    if not h:
        return
    if len(providers.api_keys(provider)) <= 1:      # with several keys each has its own window: do not mix them
        with _lock:
            _last_limits[provider] = h
            _limits_seen_at[provider] = time.monotonic()
    if provider == CEREBRAS:
        if _int(h.get('x-ratelimit-remaining-tokens-day')) is not None and _int(h['x-ratelimit-remaining-tokens-day']) < LOW_TOKENS:
            rest(provider, MAX_REST_SECONDS, key_index)                       # the day's budget is spent
        elif _int(h.get('x-ratelimit-remaining-requests-minute')) == 0:
            rest(provider, 30.0, key_index)
        elif _int(h.get('x-ratelimit-remaining-tokens-minute')) is not None and _int(h['x-ratelimit-remaining-tokens-minute']) < LOW_TOKENS:
            rest(provider, 20.0, key_index)
    else:
        if _int(h.get('x-ratelimit-remaining-requests')) == 0:
            rest(provider, providers.parse_duration(h.get('x-ratelimit-reset-requests')) or DEFAULT_REST_SECONDS, key_index)
        elif _int(h.get('x-ratelimit-remaining-tokens')) is not None and _int(h['x-ratelimit-remaining-tokens']) < LOW_TOKENS:
            rest(provider, providers.parse_duration(h.get('x-ratelimit-reset-tokens')) or 10.0, key_index)


# ── will this call fit? ──────────────────────────────────────────────────────

def estimate_tokens(messages, tools=None, max_tokens=0):
    """Rough size of one call as the provider counts it: ~4 characters a token for the prompt and tool specs, plus the
    reply length asked for (Groq's per-minute limit counts the requested max_tokens, not only what comes back)."""
    chars = len(json.dumps(messages, ensure_ascii=False)) + (len(json.dumps(tools, ensure_ascii=False)) if tools else 0)
    return chars // 4 + (max_tokens or 0)


def tokens_left(provider):
    """(left_now, limit, seconds_to_full) for a provider's per-minute token window, from the last answer's headers with
    a straight-line refill since then. None when the provider has not told us (Cerebras' headers are per minute/day and
    already handled by resting)."""
    with _lock:
        h, seen = dict(_last_limits.get(provider) or {}), _limits_seen_at.get(provider)
    remaining, limit = _int(h.get('x-ratelimit-remaining-tokens')), _int(h.get('x-ratelimit-limit-tokens'))
    reset = providers.parse_duration(h.get('x-ratelimit-reset-tokens'))
    if remaining is None or not limit or seen is None:
        return None
    reset = reset if reset and reset > 0 else 60.0
    elapsed = time.monotonic() - seen
    if elapsed >= reset:
        return limit, limit, 0.0
    left = remaining + (limit - remaining) * elapsed / reset
    return int(left), limit, reset - elapsed


def wait_for(provider, needed):
    """Seconds until `needed` tokens fit in the provider's window (0 = fits now, None = never fits a whole window)."""
    state = tokens_left(provider)
    if not state:
        return 0.0
    left, limit, to_full = state
    if needed <= left:
        return 0.0
    if needed > limit:
        return None
    return max(to_full * (needed - left) / max(limit - left, 1), 1.0)


# ── usage ────────────────────────────────────────────────────────────────────

def usage_key(provider, day=None):
    return f'llm:tokens:{provider}:{day or datetime.now(timezone.utc).strftime("%Y-%m-%d")}'


def count_tokens(provider, total):
    """One cache write per call. Best effort: counting must never break an answer."""
    if not total:
        return
    key = usage_key(provider)
    try:
        cache.incr(key, total)
    except ValueError:
        try:
            cache.set(key, total, COUNTER_TTL)
        except Exception:
            pass
    except Exception:
        pass


def tokens_today(provider):
    try:
        return int(cache.get(usage_key(provider)) or 0)
    except Exception:
        return 0


# ── the call ─────────────────────────────────────────────────────────────────

def _payload(provider, tier, messages, tools, max_tokens, temperature, json_mode=False):
    payload = {'model': providers.model_for(provider, tier), 'messages': messages, 'temperature': temperature,
               providers.max_tokens_param(provider): max_tokens}
    effort = providers.reasoning_effort_for(provider)
    if effort:
        payload['reasoning_effort'] = effort
    if tools:
        payload['tools'] = tools
        payload['tool_choice'] = 'auto'
    if json_mode:
        payload['response_format'] = {'type': 'json_object'}
    return payload


def _parse(provider, data, payload):
    message = data['choices'][0]['message']
    calls = []
    for tc in (message.get('tool_calls') or []):
        raw = (tc.get('function') or {}).get('arguments') or '{}'
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            parsed = None
        calls.append({'id': tc.get('id'), 'name': (tc.get('function') or {}).get('name'), 'arguments': parsed, 'raw_arguments': raw})
    # `content` can legitimately be null when the model only emits tool calls.
    return LLMReply(content=(message.get('content') or '').strip(), tool_calls=calls, provider=provider,
                    model=payload['model'], usage=data.get('usage') or {})


def _log_attempt(provider, model, key_index, started, status, fallback_count, detail=''):
    level = logging.INFO if status == 'success' else logging.WARNING
    logger.log(level, 'llm_attempt provider=%s model=%s key=%s latency_ms=%d status=%s fallback_count=%d%s',
               provider, model, key_alias(provider, key_index), (time.monotonic() - started) * 1000, status, fallback_count,
               f' detail={detail}' if detail else '')


def complete(messages, tools=None, max_tokens=1500, temperature=0.3, retries=2, tier='main', only=None, timeout=None,
             json_mode=False, sensitive=False) -> LLMReply:
    """One model call with native tool calling. `tier` is 'main' (default), 'fast' (small calls) or 'reasoning'.
    `only` limits the providers (e.g. ('groq',)); `timeout` is seconds for one request, default the transport's.
    `json_mode` asks for a JSON object; `sensitive` keeps the call to providers cleared for school data."""
    order = [p for p in order_for(tier) if not only or p in only]
    if not order:
        raise LLMUnavailable('no model provider is configured')
    if sensitive:
        order = [p for p in order if provider_config.get(p).cleared_for_sensitive()]
        if not order:
            raise LLMUnavailable('no model provider is cleared for sensitive data (zero_retention or paid, not allows_training)')
    awake = [p for p in order if rest_remaining(p) <= 0]
    if not awake:
        wait = min(rest_remaining(p) for p in order)
        if wait <= BUSY_WAIT_CAP:
            raise LLMBusy(f'every model provider is rate-limited; the first is back in about {int(wait) + 1}s', wait)
        raise LLMUnavailable(f'every model provider is rate-limited; the first is back in about {int(wait) + 1}s')
    # Skip a provider whose token window cannot take this call yet, instead of sending it and learning so from a 429.
    needed = estimate_tokens(messages, tools, max_tokens)
    waits = {p: wait_for(p, needed) for p in awake}
    fitting = [p for p in awake if waits[p] == 0]
    if not fitting:
        known = [w for w in waits.values() if w is not None]
        if known:
            raise LLMBusy(f'not enough model tokens left this minute (~{needed} needed)', min(known))
        fitting = awake        # bigger than a whole window: let the server say no rather than guess
    awake = fitting
    # A provider our own guard says is full goes last, not nowhere: the guard is per process, the server decides.
    plan = [p for p in awake if not _guard_blocks(p)] + [p for p in awake if _guard_blocks(p)]

    last = None
    failures = 0                 # failed attempts so far in this call (logged as fallback_count)
    providers_tried = 0
    paid_tried = 0
    min_context = None           # set by a "prompt too long": only a provider with a larger known window may follow
    for provider in plan:
        spec = provider_config.get(provider)
        if min_context is not None and not (spec.context_window and spec.context_window > min_context):
            continue
        if spec.is_paid_fallback:
            if paid_tried:
                time.sleep(_paid_backoff(paid_tried))
            paid_tried += 1
        payload = _payload(provider, tier, messages, tools, max_tokens, temperature, json_mode)
        keys = providers.api_keys(provider)
        fallback = providers_tried > 0
        providers_tried += 1
        move_on = False
        for key_index in _keys_in_turn(provider):
            for attempt in range(2 if retries else 1):
                started = time.monotonic()
                try:
                    _note_request(provider)
                    data, _headers = providers.post_chat(provider, payload, key=keys[key_index],
                                                         **({'timeout': timeout} if timeout else {}))
                    reply = _parse(provider, data, payload)
                except ProviderError as exc:
                    last = exc
                    _log_attempt(provider, payload['model'], key_index, started,
                                 'rate_limited' if exc.kind == 'rate_limit' else 'failed', failures, f'{exc.kind}/{exc.status}')
                    failures += 1
                    if exc.kind == 'rate_limit':
                        rest(provider, exc.retry_after or DEFAULT_REST_SECONDS, key_index)
                        break                                   # this key is out: the next key, then the next provider
                    if exc.kind == 'auth':
                        disable_key(provider, key_index)
                        break
                    if exc.kind == 'billing':
                        rest(provider, MAX_REST_SECONDS, key_index)
                        break
                    if exc.kind == 'context_length':           # the same limit would refuse it again
                        min_context = max(min_context or 0, spec.context_window or 0)
                        move_on = True
                        break
                    if attempt == 0 and retries:             # one quick retry for a hiccup or a malformed tool call
                        time.sleep(0.5)
                        continue
                    if exc.kind == 'server':
                        rest(provider, SERVER_REST_SECONDS)
                    move_on = True
                    break
                except (KeyError, IndexError, TypeError, AttributeError) as exc:
                    last = ProviderError(provider, 'server', f'unexpected response shape ({type(exc).__name__})')
                    _log_attempt(provider, payload['model'], key_index, started, 'failed', failures, 'bad_shape')
                    failures += 1
                    move_on = True
                    break
                _learn_from_headers(provider, _headers, key_index)
                total = reply.usage.get('total_tokens') or 0
                count_tokens(provider, total)
                usage.record_call(total, fallback=fallback)
                logger.info('llm_call provider=%s model=%s key=%s tier=%s prompt=%s completion=%s total=%s latency_ms=%d '
                            'status=success fallback_count=%d tools=%d',
                            provider, payload['model'], key_alias(provider, key_index), tier, reply.usage.get('prompt_tokens'),
                            reply.usage.get('completion_tokens'), total, (time.monotonic() - started) * 1000, failures,
                            len(reply.tool_calls))
                return reply
            if move_on:
                break
    if last is not None and last.kind == 'rate_limit':
        resting = [rest_remaining(p) for p in plan if rest_remaining(p) > 0]
        if resting and min(resting) <= BUSY_WAIT_CAP:
            raise LLMBusy(str(last), min(resting))
    raise AllProvidersExhaustedError(str(last) if last else 'no provider answered')


TASK_TIERS = {'default': 'main', 'fast': 'fast', 'reasoning': 'reasoning'}


def generate_completion(messages, task_type='default', json_mode=False, temperature=0.3, max_tokens=1024, sensitive=False,
                        **kwargs) -> LLMReply:
    """The plain entry point: `task_type` 'default', 'fast' or 'reasoning' picks each provider's model for that job.
    Raises AllProvidersExhaustedError (or LLMBusy) when nothing answered; extra kwargs go to complete()."""
    if task_type not in TASK_TIERS:
        raise ValueError(f'unknown task_type {task_type!r}; use one of {", ".join(TASK_TIERS)}')
    return complete(messages, max_tokens=max_tokens, temperature=temperature, tier=TASK_TIERS[task_type],
                    json_mode=json_mode, sensitive=sensitive, **kwargs)


def get_router_health():
    """Per provider: 'active', 'cooldown' or 'disabled', seconds left, and each key (masked) with its own state.
    Per server process, like the rest state itself."""
    out = {}
    for name, spec in provider_config.load().items():
        keys = []
        for index in range(len(providers.api_keys(name))):
            wait = key_rest_remaining(name, index)
            with _lock:
                dropped = (name, index) in _key_disabled
            keys.append({'alias': key_alias(name, index), 'cooldown_seconds': int(wait),
                         'status': 'disabled' if dropped else ('cooldown' if wait > 0 else 'active')})
        wait = rest_remaining(name) if configured(name) else 0.0
        all_dropped = bool(keys) and all(k['status'] == 'disabled' for k in keys)
        status = 'disabled' if not configured(name) or all_dropped else ('cooldown' if wait > 0 else 'active')
        out[name] = {'status': status, 'cooldown_seconds': int(wait), 'paid_fallback': spec.is_paid_fallback,
                     'allows_training': spec.allows_training, 'zero_retention': spec.zero_retention, 'keys': keys}
    return out


def snapshot():
    """Plain facts for `llm_status`: what is configured, what is resting, tokens used today."""
    out = {'primary': settings.LLM_PRIMARY, 'cerebras_enabled': settings.LLM_CEREBRAS_ENABLED, 'providers': {}}
    for provider in provider_config.names():
        budget = settings.LLM_DAILY_BUDGETS.get(provider) or 0
        used = tokens_today(provider)
        out['providers'][provider] = {
            'configured': configured(provider), 'model': providers.model_for(provider),
            'fast_model': providers.model_for(provider, 'fast'), 'resting_seconds': int(rest_remaining(provider)),
            'tokens_today': used, 'budget': budget, 'server_says': dict(_last_limits.get(provider, {})), 'percent': round(100 * used / budget, 1) if budget else None,
        }
    out['order'] = {tier: order_for(tier) for tier in ('main', 'fast')}
    out['health'] = get_router_health()
    return out


# ── older features outside the assistant ─────────────────────────────────────

def legacy_text(prompt, *, tag, max_tokens, temperature=0.3, timeout=None, tier='fast') -> str:
    """One plain text answer for a feature that is not the assistant (digest, student summary, ...).

    Goes through the gateway on Groq ONLY: these prompts carry school data and the Cerebras terms are not yet
    reviewed, and a failure must stay a failure the caller already handles (it raises, as the SDK did).
    EDU_LEGACY_VIA_GATEWAY=false restores the direct SDK call. Either way the tokens are counted under `tag`."""
    messages = prompt if isinstance(prompt, list) else [{'role': 'user', 'content': prompt}]
    if settings.LEGACY_VIA_GATEWAY:
        reply = complete(messages, max_tokens=max_tokens, temperature=temperature, retries=0, tier=tier,
                         only=(GROQ,), timeout=timeout)
        usage.record_external(tag, {'usage': reply.usage}, count_provider=False)    # complete() already counted the provider
        return reply.content
    from groq import Groq

    client = Groq(api_key=settings.GROQ_API_KEY, **({'timeout': timeout} if timeout else {}))
    response = client.chat.completions.create(model=settings.GROQ_MODEL, messages=messages, temperature=temperature, max_tokens=max_tokens)
    return (response.choices[0].message.content or '').strip()

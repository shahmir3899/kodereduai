"""The provider list behind the model gateway, read from llm_providers.json (or EDU_LLM_PROVIDERS_FILE).

Groq and Cerebras stay "built in": their keys, models and order keep coming from settings, so a missing or broken
file changes nothing for them. A broken file is logged and ignored rather than raised: the assistant must not go
down because of a typo in an optional provider. Keys are read from the environment at call time, never stored here.
"""
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

GROQ = 'groq'
CEREBRAS = 'cerebras'
BUILTINS = (GROQ, CEREBRAS)
DEFAULT_FILE = Path(__file__).with_name('llm_providers.json')


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    builtin: bool = False
    enabled: bool = True
    base_url: str = ''
    api_key_env: str = ''
    models: dict = field(default_factory=dict)       # task type ('fast', 'default', 'reasoning') -> model id
    priority: int = 100
    is_paid_fallback: bool = False
    allows_training: bool = False
    zero_retention: bool = False
    context_window: int | None = None
    max_tokens_param: str = 'max_tokens'

    def cleared_for_sensitive(self):
        return not self.allows_training and (self.zero_retention or self.is_paid_fallback)


_cache = {}          # (path, mtime) -> {name: ProviderSpec}


def _path():
    return Path(getattr(settings, 'LLM_PROVIDERS_FILE', '') or DEFAULT_FILE)


def _spec(entry):
    name = str(entry['name']).strip()
    builtin = name in BUILTINS
    if not builtin and not entry.get('base_url'):
        raise ValueError(f'provider {name!r} has no base_url')
    window = entry.get('context_window')
    return ProviderSpec(
        name=name, builtin=builtin, enabled=bool(entry.get('enabled', True)),
        base_url=str(entry.get('base_url') or '').rstrip('/'), api_key_env=str(entry.get('api_key_env') or ''),
        models=dict(entry.get('models') or {}), priority=int(entry.get('priority', 100)),
        is_paid_fallback=bool(entry.get('is_paid_fallback', False)), allows_training=bool(entry.get('allows_training', False)),
        zero_retention=bool(entry.get('zero_retention', False)), context_window=int(window) if window else None,
        max_tokens_param=str(entry.get('max_tokens_param') or 'max_tokens'),
    )


def load():
    """{name: ProviderSpec}, built-ins always present. Re-read only when the file changes."""
    path = _path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = None
    key = (str(path), mtime)
    if key in _cache:
        return _cache[key]
    specs = {name: ProviderSpec(name=name, builtin=True) for name in BUILTINS}
    if mtime is not None:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            for entry in data.get('providers', []):
                spec = _spec(entry)
                specs[spec.name] = spec
        except Exception:
            logger.exception('llm provider file %s could not be read; using groq and cerebras only', path)
            specs = {name: ProviderSpec(name=name, builtin=True) for name in BUILTINS}
    _cache.clear()
    _cache[key] = specs
    return specs


def get(name):
    return load().get(name)


def names():
    return list(load())


def keys_for(name):
    """Every key set up for a provider, in order. A variable may hold several keys separated by commas."""
    if name == GROQ:
        raw = settings.GROQ_API_KEY
    elif name == CEREBRAS:
        raw = settings.CEREBRAS_API_KEY
    else:
        spec = get(name)
        raw = os.getenv(spec.api_key_env, '') if spec and spec.api_key_env else ''
    return [k.strip() for k in (raw or '').split(',') if k.strip()]


def mask(key):
    """'...1234': enough to tell keys apart in a log, never enough to use one."""
    return f'...{key[-4:]}' if key and len(key) >= 8 else '...'

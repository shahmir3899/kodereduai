"""The model gateway: Cerebras primary, Groq fallback, kill switch, limits. No network - the transport
(`providers.post_chat`) is replaced by a script, and the HTTP layer is tested with a fake httpx."""
import json
from unittest.mock import patch

import httpx
import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError

from assistant import llm, memory, providers, router
from assistant.providers import CEREBRAS, GROQ, ProviderError
from assistant.providers import post_chat as real_post_chat     # imported before the tripwire replaces it

MSGS = [{'role': 'user', 'content': 'hi'}]


@pytest.fixture(autouse=True)
def gateway(settings):
    settings.GROQ_API_KEY, settings.CEREBRAS_API_KEY = 'g-key', 'c-key'
    settings.LLM_CEREBRAS_ENABLED, settings.LLM_PRIMARY, settings.LLM_CEREBRAS_RPM = True, 'cerebras', 5
    settings.GROQ_MODEL, settings.CEREBRAS_MODEL = 'openai/gpt-oss-120b', 'gpt-oss-120b'
    settings.GROQ_FAST_MODEL = settings.CEREBRAS_FAST_MODEL = ''
    settings.GROQ_REASONING_EFFORT = settings.CEREBRAS_REASONING_EFFORT = 'low'
    settings.GROQ_MAX_TOKENS_PARAM = settings.CEREBRAS_MAX_TOKENS_PARAM = 'max_tokens'
    llm.reset_state()
    cache.clear()
    with patch('assistant.llm.time.sleep'):          # retry pauses are not worth waiting for
        yield
    llm.reset_state()


def ok(content='hello', tool_calls=None, total=100, headers=None):
    msg = {'role': 'assistant', 'content': content}
    if tool_calls is not None:
        msg['tool_calls'] = tool_calls
    return ({'choices': [{'message': msg}], 'usage': {'prompt_tokens': total - 10, 'completion_tokens': 10, 'total_tokens': total}}, headers or {})


def tool_call(name='get_balance', args='{}', call_id='c1'):
    return {'id': call_id, 'type': 'function', 'function': {'name': name, 'arguments': args}}


class Transport:
    """Scripted stand-in for providers.post_chat: one entry per provider, consumed in order."""

    def __init__(self, **script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []
        self.keys = []

    def __call__(self, provider, payload, timeout=None, key=None):
        self.calls.append((provider, payload))
        self.keys.append(key)
        item = self.script[provider].pop(0) if len(self.script.get(provider, [])) > 1 else self.script[provider][0]
        if isinstance(item, Exception):
            raise item
        return item


def run(transport, **kw):
    with patch('assistant.providers.post_chat', transport):
        return llm.complete(MSGS, **kw)


def providers_called(transport):
    return [p for p, _ in transport.calls]


class TestChoice:
    def test_main_calls_go_to_cerebras_first_with_its_model(self):
        t = Transport(cerebras=[ok('from cerebras')], groq=[ok('from groq')])
        reply = run(t)
        assert providers_called(t) == [CEREBRAS] and reply.content == 'from cerebras'
        assert (reply.provider, reply.model) == (CEREBRAS, 'gpt-oss-120b')

    def test_fast_calls_go_to_groq_first_to_spare_cerebras_requests(self):
        t = Transport(cerebras=[ok()], groq=[ok('quick')])
        assert run(t, tier='fast').provider == GROQ and providers_called(t) == [GROQ]

    def test_with_groq_as_primary_both_tiers_start_on_groq(self, settings):
        settings.LLM_PRIMARY = 'groq'
        for tier in ('main', 'fast'):
            t = Transport(cerebras=[ok()], groq=[ok()])
            run(t, tier=tier)
            assert providers_called(t) == [GROQ]

    def test_fast_tier_can_use_a_smaller_model(self, settings):
        settings.GROQ_FAST_MODEL = 'llama-3.1-8b-instant'
        t = Transport(groq=[ok()], cerebras=[ok()])
        run(t, tier='fast')
        assert t.calls[0][1]['model'] == 'llama-3.1-8b-instant'
        t = Transport(groq=[ok()], cerebras=[ok()])
        run(t, tier='main')
        assert t.calls[0][1]['model'] == 'gpt-oss-120b'

    def test_payload_shape(self):
        t = Transport(cerebras=[ok()])
        run(t, tools=[{'type': 'function', 'function': {'name': 'x'}}], max_tokens=77, temperature=0.1)
        payload = t.calls[0][1]
        assert payload['max_tokens'] == 77 and payload['temperature'] == 0.1 and payload['reasoning_effort'] == 'low'
        assert payload['tool_choice'] == 'auto' and payload['tools'][0]['function']['name'] == 'x'

    def test_no_tools_means_no_tool_fields(self):
        t = Transport(cerebras=[ok()])
        run(t)
        assert 'tools' not in t.calls[0][1] and 'tool_choice' not in t.calls[0][1]

    def test_reasoning_effort_can_be_omitted_and_the_token_field_renamed(self, settings):
        settings.CEREBRAS_REASONING_EFFORT, settings.CEREBRAS_MAX_TOKENS_PARAM = '', 'max_completion_tokens'
        t = Transport(cerebras=[ok()])
        run(t, max_tokens=50)
        payload = t.calls[0][1]
        assert 'reasoning_effort' not in payload and payload['max_completion_tokens'] == 50 and 'max_tokens' not in payload


class TestParsing:
    def test_tool_calls_keep_the_raw_arguments_and_parse_the_good_ones(self):
        t = Transport(cerebras=[ok(None, [tool_call('get_pending_fees', '{"class_name": "Class 5"}'), tool_call('bad', '{oops', 'c2')])])
        reply = run(t)
        assert reply.content == ''                       # a null content is an empty string, not a crash
        assert reply.tool_calls[0] == {'id': 'c1', 'name': 'get_pending_fees', 'arguments': {'class_name': 'Class 5'},
                                       'raw_arguments': '{"class_name": "Class 5"}'}
        assert reply.tool_calls[1]['arguments'] is None and reply.tool_calls[1]['raw_arguments'] == '{oops'

    def test_a_tool_call_with_no_arguments_is_an_empty_object(self):
        reply = run(Transport(cerebras=[ok('', [tool_call('get_balance', '')])]))
        assert reply.tool_calls[0]['arguments'] == {}

    def test_usage_is_returned(self):
        assert run(Transport(cerebras=[ok(total=321)])).usage['total_tokens'] == 321


class TestFallback:
    def test_a_rate_limit_moves_the_call_to_groq_and_rests_cerebras(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'rate_limit', 'too many', 429, retry_after=45)], groq=[ok('groq answered')])
        reply = run(t)
        assert reply.content == 'groq answered' and providers_called(t) == [CEREBRAS, GROQ]
        assert 40 <= llm.rest_remaining(CEREBRAS) <= 45

    def test_a_resting_provider_is_skipped_by_the_next_call(self):
        llm.rest(CEREBRAS, 30)
        t = Transport(cerebras=[ok()], groq=[ok('g')])
        assert run(t).provider == GROQ and providers_called(t) == [GROQ]

    def test_without_a_stated_wait_it_rests_for_a_minute(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'rate_limit', 'x', 429)], groq=[ok()])
        run(t)
        assert 55 <= llm.rest_remaining(CEREBRAS) <= llm.DEFAULT_REST_SECONDS

    def test_both_rate_limited_is_unavailable_and_the_next_call_does_not_even_try(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'rate_limit', 'x', 429, retry_after=30)],
                      groq=[ProviderError(GROQ, 'rate_limit', 'x', 429, retry_after=300)])
        with pytest.raises(llm.LLMUnavailable):
            run(t)
        t2 = Transport(cerebras=[ok()], groq=[ok()])
        with pytest.raises(llm.LLMUnavailable, match='rate-limited'):
            run(t2)
        assert t2.calls == []

    def test_a_server_error_gets_one_retry_on_the_same_provider(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'server', 'boom', 503), ok('recovered')], groq=[ok('groq')])
        reply = run(t)
        assert reply.content == 'recovered' and providers_called(t) == [CEREBRAS, CEREBRAS]
        assert llm.rest_remaining(CEREBRAS) == 0

    def test_a_server_error_that_repeats_moves_on_and_rests_briefly(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'server', 'boom', 503)], groq=[ok('groq')])
        reply = run(t)
        assert reply.provider == GROQ and providers_called(t) == [CEREBRAS, CEREBRAS, GROQ]
        assert 0 < llm.rest_remaining(CEREBRAS) <= llm.SERVER_REST_SECONDS

    def test_a_refused_request_is_retried_once_then_the_other_provider_tries(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'bad_request', 'tool_use_failed', 400)], groq=[ok('groq')])
        reply = run(t)
        assert providers_called(t) == [CEREBRAS, CEREBRAS, GROQ] and reply.provider == GROQ
        assert llm.rest_remaining(CEREBRAS) == 0           # a bad request is not the provider's fault

    def test_retries_off_means_one_attempt_per_provider(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'server', 'boom', 503)], groq=[ok('groq')])
        run(t, retries=0)
        assert providers_called(t) == [CEREBRAS, GROQ]

    def test_a_refused_key_rests_the_provider_for_an_hour(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'auth', 'the API key was refused', 401)], groq=[ok('groq')])
        run(t)
        assert llm.rest_remaining(CEREBRAS) > 3000 and providers_called(t) == [CEREBRAS, GROQ]

    def test_an_unexpected_response_shape_falls_back(self):
        t = Transport(cerebras=[({'oops': True}, {})], groq=[ok('groq')])
        assert run(t).provider == GROQ

    def test_every_provider_failing_raises_unavailable_with_the_last_reason(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'server', 'down', 500)], groq=[ProviderError(GROQ, 'server', 'also down', 500)])
        with pytest.raises(llm.LLMUnavailable, match='also down'):
            run(t)


class TestOutOfCreditAndBusy:
    def test_a_402_is_billing_not_retried_and_rests_the_provider_for_an_hour(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'billing', 'payment required', 402)], groq=[ok('groq')])
        assert run(t).provider == GROQ
        assert providers_called(t) == [CEREBRAS, GROQ] and llm.rest_remaining(CEREBRAS) > 3000

    def test_the_http_layer_files_a_402_as_billing(self):
        response = httpx.Response(402, json={'message': 'Payment required'}, request=httpx.Request('POST', 'https://x'))
        assert providers._classify(CEREBRAS, response).kind == 'billing'

    def test_both_rate_limited_for_a_short_while_is_busy_with_seconds(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'rate_limit', 'slow', 429, retry_after=8)],
                      groq=[ProviderError(GROQ, 'rate_limit', 'slow', 429, retry_after=7.4)])
        with pytest.raises(llm.LLMBusy) as busy:
            run(t)
        assert 7 <= busy.value.retry_after <= 10

    def test_a_long_rest_is_plain_unavailable_not_a_countdown(self):
        t = Transport(cerebras=[ProviderError(CEREBRAS, 'rate_limit', 'slow', 429, retry_after=600)],
                      groq=[ProviderError(GROQ, 'rate_limit', 'slow', 429, retry_after=900)])
        with pytest.raises(llm.LLMUnavailable) as err:
            run(t)
        assert not isinstance(err.value, llm.LLMBusy)

    def test_a_call_that_will_not_fit_the_token_window_is_not_sent(self, settings):
        settings.LLM_CEREBRAS_ENABLED = False
        run(Transport(groq=[ok(headers={'x-ratelimit-limit-tokens': '8000', 'x-ratelimit-remaining-tokens': '2000',
                                        'x-ratelimit-reset-tokens': '45s', 'x-ratelimit-remaining-requests': '900'})]))
        t = Transport(groq=[ok()])
        with pytest.raises(llm.LLMBusy) as busy:
            run(t, max_tokens=5000)
        assert t.calls == [] and 1 <= busy.value.retry_after <= 61

    def test_a_call_that_fits_is_sent(self, settings):
        settings.LLM_CEREBRAS_ENABLED = False
        run(Transport(groq=[ok(headers={'x-ratelimit-limit-tokens': '8000', 'x-ratelimit-remaining-tokens': '7000',
                                        'x-ratelimit-reset-tokens': '5s'})]))
        assert run(Transport(groq=[ok('fine')]), max_tokens=1000).content == 'fine'

    def test_the_estimate_counts_the_reply_length_asked_for(self):
        assert llm.estimate_tokens([{'role': 'user', 'content': 'x' * 400}], max_tokens=1000) > 1100


class TestKillSwitchAndConfig:
    def test_switching_cerebras_off_makes_it_groq_only(self, settings):
        settings.LLM_CEREBRAS_ENABLED = False
        t = Transport(cerebras=[ok('never')], groq=[ok('groq only')])
        assert run(t).provider == GROQ and providers_called(t) == [GROQ]
        assert llm.order_for('main') == [GROQ] and llm.order_for('fast') == [GROQ]

    def test_a_missing_cerebras_key_is_the_same_as_off(self, settings):
        settings.CEREBRAS_API_KEY = ''
        assert llm.order_for('main') == [GROQ]

    def test_a_missing_groq_key_runs_on_cerebras_alone(self, settings):
        settings.GROQ_API_KEY = ''
        t = Transport(cerebras=[ok('alone')])
        assert run(t, tier='fast').provider == CEREBRAS

    def test_no_keys_at_all(self, settings):
        settings.GROQ_API_KEY = settings.CEREBRAS_API_KEY = ''
        with pytest.raises(llm.LLMUnavailable, match='no model provider'):
            run(Transport())

    def test_an_unknown_primary_falls_back_to_cerebras_first(self, settings):
        settings.LLM_PRIMARY = 'banana'
        assert llm.order_for('main') == [CEREBRAS, GROQ]


class TestRequestGuard:
    def test_cerebras_requests_per_minute_are_spaced_out_by_sending_the_overflow_to_groq(self, settings):
        settings.LLM_CEREBRAS_RPM = 2
        t = Transport(cerebras=[ok('c')], groq=[ok('g')])
        got = [run(t).provider for _ in range(4)]
        assert got == [CEREBRAS, CEREBRAS, GROQ, GROQ]

    def test_the_guard_is_a_preference_not_a_wall(self, settings):
        settings.LLM_CEREBRAS_RPM = 1
        run(Transport(cerebras=[ok()], groq=[ok()]))          # uses the one allowed request
        llm.rest(GROQ, 60)                                    # and Groq is unavailable
        t = Transport(cerebras=[ok('still tried')], groq=[ok()])
        assert run(t).content == 'still tried'

    def test_the_guard_can_be_turned_off(self, settings):
        settings.LLM_CEREBRAS_RPM = 0
        t = Transport(cerebras=[ok()], groq=[ok()])
        assert [run(t).provider for _ in range(8)] == [CEREBRAS] * 8


class TestHeaders:
    def test_cerebras_reporting_no_requests_left_this_minute_rests_it(self):
        run(Transport(cerebras=[ok(headers={'x-ratelimit-remaining-requests-minute': '0', 'x-ratelimit-remaining-tokens-day': '900000'})], groq=[ok()]))
        assert 25 <= llm.rest_remaining(CEREBRAS) <= 30

    def test_cerebras_day_budget_spent_rests_it_for_the_maximum(self):
        run(Transport(cerebras=[ok(headers={'x-ratelimit-remaining-tokens-day': '900'})], groq=[ok()]))
        assert llm.rest_remaining(CEREBRAS) > 3000

    def test_cerebras_minute_tokens_nearly_gone_gives_a_short_rest(self):
        run(Transport(cerebras=[ok(headers={'x-ratelimit-remaining-tokens-minute': '800', 'x-ratelimit-remaining-requests-minute': '3'})], groq=[ok()]))
        assert 0 < llm.rest_remaining(CEREBRAS) <= 20

    def test_healthy_headers_change_nothing_but_are_kept_for_the_status_page(self):
        run(Transport(cerebras=[ok(headers={'X-RateLimit-Remaining-Tokens-Day': '990000', 'x-ratelimit-remaining-requests-minute': '4'})]))
        assert llm.rest_remaining(CEREBRAS) == 0
        assert llm.snapshot()['providers']['cerebras']['server_says']['x-ratelimit-remaining-tokens-day'] == '990000'

    def test_groq_out_of_requests_rests_until_its_stated_reset(self, settings):
        settings.LLM_PRIMARY = 'groq'
        run(Transport(groq=[ok(headers={'x-ratelimit-remaining-requests': '0', 'x-ratelimit-reset-requests': '12s'})], cerebras=[ok()]))
        assert 10 <= llm.rest_remaining(GROQ) <= 12

    def test_groq_nearly_out_of_tokens_rests_until_the_minute_resets(self, settings):
        settings.LLM_PRIMARY = 'groq'
        run(Transport(groq=[ok(headers={'x-ratelimit-remaining-tokens': '200', 'x-ratelimit-reset-tokens': '6.5s',
                                        'x-ratelimit-remaining-requests': '900'})], cerebras=[ok()]))
        assert 5 <= llm.rest_remaining(GROQ) <= 6.5

    def test_missing_or_odd_headers_are_ignored(self):
        run(Transport(cerebras=[ok(headers={'x-ratelimit-remaining-requests-minute': 'soon'})]))
        assert llm.rest_remaining(CEREBRAS) == 0


class TestUsageCounter:
    def test_tokens_are_counted_per_provider_per_day(self):
        run(Transport(cerebras=[ok(total=120)]))
        run(Transport(cerebras=[ok(total=80)]))
        run(Transport(groq=[ok(total=30)]), tier='fast')
        assert llm.tokens_today(CEREBRAS) == 200 and llm.tokens_today(GROQ) == 30

    def test_a_broken_cache_never_breaks_an_answer(self):
        with patch('assistant.llm.cache.incr', side_effect=RuntimeError('redis down')), \
                patch('assistant.llm.cache.get', side_effect=RuntimeError('redis down')):
            assert run(Transport(cerebras=[ok('fine')])).content == 'fine'
            assert llm.tokens_today(CEREBRAS) == 0

    def test_snapshot_reports_percent_of_the_daily_budget(self, settings):
        settings.LLM_DAILY_BUDGETS = {'groq': 200000, 'cerebras': 1000000}
        run(Transport(cerebras=[ok(total=250000)]))
        info = llm.snapshot()
        assert info['providers']['cerebras']['percent'] == 25.0 and info['providers']['groq']['tokens_today'] == 0
        assert info['order']['main'] == [CEREBRAS, GROQ] and info['order']['fast'] == [GROQ, CEREBRAS]

    def test_llm_status_command_prints_the_picture(self, capsys):
        run(Transport(cerebras=[ok(total=1500)]))
        call_command('llm_status')
        out = capsys.readouterr().out
        assert 'main calls: cerebras -> groq' in out and 'tokens today: 1,500' in out and 'c-key' not in out


class TestCallers:
    def test_the_router_and_the_summary_use_the_fast_tier(self):
        seen = []

        def spy(messages, **kw):
            seen.append(kw.get('tier'))
            return llm.LLMReply(content='finance')

        with patch('assistant.llm.complete', spy):
            router.pick_agents({'finance': [1], 'academics': [1]}, 'fee?')
        assert seen == ['fast']


def fake_response(status=200, body=None, headers=None, text=None):
    return httpx.Response(status, json=body if text is None else None, text=text, headers=headers or {},
                          request=httpx.Request('POST', 'https://x'))


class TestHttpLayer:
    def post(self, provider=CEREBRAS, **resp):
        with patch('assistant.providers.httpx.post', return_value=fake_response(**resp)) as mocked:
            result = real_post_chat(provider, {'model': 'm'})
        return result, mocked

    def test_success_returns_json_and_headers_and_sends_the_key_as_a_bearer_token(self):
        (data, headers), mocked = self.post(body={'choices': []}, headers={'x-ratelimit-remaining-tokens-day': '5'})
        assert data == {'choices': []} and headers['x-ratelimit-remaining-tokens-day'] == '5'
        assert mocked.call_args.args[0] == 'https://api.cerebras.ai/v1/chat/completions'
        assert mocked.call_args.kwargs['headers']['Authorization'] == 'Bearer c-key'

    def test_groq_uses_its_own_url_and_key(self):
        _, mocked = self.post(GROQ, body={})
        assert mocked.call_args.args[0] == 'https://api.groq.com/openai/v1/chat/completions'
        assert mocked.call_args.kwargs['headers']['Authorization'] == 'Bearer g-key'

    @pytest.mark.parametrize('status, kind', [(429, 'rate_limit'), (401, 'auth'), (403, 'auth'), (500, 'server'), (503, 'server'), (400, 'bad_request'), (422, 'bad_request')])
    def test_errors_are_classified(self, status, kind):
        with pytest.raises(ProviderError) as exc:
            self.post(status=status, body={'error': {'message': 'nope'}})
        assert exc.value.kind == kind and exc.value.status == status

    def test_a_429_reads_the_wait_from_the_header_or_from_the_message(self):
        with pytest.raises(ProviderError) as exc:
            self.post(status=429, body={'error': {'message': 'x'}}, headers={'retry-after': '17'})
        assert exc.value.retry_after == 17
        with pytest.raises(ProviderError) as exc:
            self.post(status=429, body={'error': {'message': 'Rate limit reached. Please try again in 5m41.28s.'}})
        assert round(exc.value.retry_after) == 341

    def test_an_error_message_never_contains_the_key(self):
        with pytest.raises(ProviderError) as exc:
            self.post(status=400, body={'error': {'message': 'bad'}})
        assert 'c-key' not in str(exc.value)

    def test_timeouts_and_network_errors_are_server_errors(self):
        for failure in (httpx.ReadTimeout('slow'), httpx.ConnectError('down')):
            with patch('assistant.providers.httpx.post', side_effect=failure):
                with pytest.raises(ProviderError) as exc:
                    real_post_chat(CEREBRAS, {})
            assert exc.value.kind == 'server'

    def test_a_non_json_success_is_a_server_error(self):
        with pytest.raises(ProviderError) as exc:
            self.post(status=200, text='<html>gateway</html>')
        assert exc.value.kind == 'server'

    def test_non_json_error_bodies_are_still_classified(self):
        with pytest.raises(ProviderError) as exc:
            self.post(status=502, text='Bad gateway')
        assert exc.value.kind == 'server'

    def test_parse_helpers(self):
        assert providers.parse_duration('6s') == 6 and providers.parse_duration('1m30.5s') == 90.5
        assert providers.parse_duration('250ms') == 0.25 and providers.parse_duration('2h') == 7200
        assert providers.parse_duration(None) is None and providers.parse_duration('soon') is None
        assert providers.parse_retry_after({}, 'nothing here') is None
        assert providers.parse_retry_after({'retry-after': '0'}, '') == 1.0


class TestProbeCommand:
    def probe_transport(self):
        def post(provider, payload, timeout=None):
            if payload.get('tools'):
                if any(m.get('role') == 'tool' for m in payload['messages']):
                    return ok('Class 5 mein 48,000 pending hai.')[0], {}
                return ok(None, [tool_call('get_pending_fees', '{"class_name": "Class 5"}')])[0], {}
            return ok('ok')[0], {'x-ratelimit-remaining-tokens-day': '999000', 'x-ratelimit-limit-tokens-day': '1000000'}
        return post

    def test_a_healthy_provider_passes_without_printing_the_key(self, capsys):
        with patch('assistant.providers.post_chat', self.probe_transport()), \
                patch('assistant.providers.list_models', return_value=['gpt-oss-120b', 'qwen-3.8-27b']):
            call_command('llm_probe', provider='cerebras')
        out = capsys.readouterr().out
        assert 'tool call: get_pending_fees' in out and 'x-ratelimit-remaining-tokens-day = 999000' in out
        assert 'c-key' not in out and 'FAIL' not in out

    def test_an_unlisted_model_fails_the_probe(self):
        with patch('assistant.providers.post_chat', self.probe_transport()), \
                patch('assistant.providers.list_models', return_value=['something-else']):
            with pytest.raises(CommandError):
                call_command('llm_probe', provider='cerebras')

    def test_it_finds_the_parameter_variant_a_model_accepts(self, capsys):
        base = self.probe_transport()

        def picky(provider, payload, timeout=None):
            if 'reasoning_effort' in payload:
                raise ProviderError(provider, 'bad_request', 'unsupported parameter reasoning_effort', 400)
            return base(provider, payload, timeout)

        with patch('assistant.providers.post_chat', picky), patch('assistant.providers.list_models', return_value=['gpt-oss-120b']):
            with pytest.raises(CommandError):
                call_command('llm_probe', provider='cerebras')
        out = capsys.readouterr().out
        assert 'without reasoning_effort' in out and 'EDU_CEREBRAS_REASONING_EFFORT=' in out

    def test_a_missing_key_is_reported(self, settings):
        settings.CEREBRAS_API_KEY = ''
        with pytest.raises(CommandError):
            call_command('llm_probe', provider='cerebras')

    def test_urdu_in_a_reply_cannot_crash_the_printout(self, capsys):
        base = self.probe_transport()

        def urdu(provider, payload, timeout=None):
            if payload.get('tools') and any(m.get('role') == 'tool' for m in payload['messages']):
                return ok('کلاس 5 کی فیس 48,000 باقی ہے')[0], {}
            return base(provider, payload, timeout)

        with patch('assistant.providers.post_chat', urdu), patch('assistant.providers.list_models', return_value=['gpt-oss-120b']):
            call_command('llm_probe', provider='cerebras')
        assert 'answer after the tool result' in capsys.readouterr().out


# ── more providers from llm_providers.json ───────────────────────────────────

def entry(name, priority=10, **kw):
    spec = {'name': name, 'base_url': f'https://{name}.example/v1', 'api_key_env': f'TEST_{name.upper()}_KEYS',
            'models': {'default': f'{name}-main', 'fast': f'{name}-small', 'reasoning': f'{name}-think'}, 'priority': priority}
    spec.update(kw)
    return spec


@pytest.fixture
def registry(settings, tmp_path, monkeypatch):
    """Write a provider file and its keys. By default the built-ins have no keys, so only the listed providers run."""
    def make(*entries, keys=None, builtins=False):
        if not builtins:
            settings.GROQ_API_KEY = settings.CEREBRAS_API_KEY = ''
        for e in entries:
            monkeypatch.setenv(e['api_key_env'], (keys or {}).get(e['name'], f'{e["name"]}-key-0001'))
        path = tmp_path / 'providers.json'
        path.write_text(json.dumps({'providers': list(entries)}), encoding='utf-8')
        settings.LLM_PROVIDERS_FILE = str(path)
    return make


def rate_limited(provider, retry_after=None):
    return ProviderError(provider, 'rate_limit', 'slow down', 429, retry_after)


class TestRegistryRouting:
    def test_providers_are_tried_by_priority(self, registry):
        registry(entry('beta', 20), entry('alpha', 10))
        t = Transport(alpha=[ok('a')], beta=[ok('b')])
        reply = run(t)
        assert providers_called(t) == ['alpha'] and (reply.provider, reply.model) == ('alpha', 'alpha-main')
        assert t.calls[0][1]['max_tokens'] == 1500 and 'reasoning_effort' not in t.calls[0][1]

    def test_built_ins_come_first_then_free_then_paid(self, registry):
        registry(entry('paid', 1, is_paid_fallback=True), entry('alpha', 10), builtins=True)
        assert llm.order_for('main') == [CEREBRAS, GROQ, 'alpha', 'paid']

    def test_a_disabled_or_keyless_provider_is_left_out(self, registry, monkeypatch):
        registry(entry('alpha', 10, enabled=False), entry('beta', 20))
        monkeypatch.setenv('TEST_BETA_KEYS', '')
        assert llm.order_for('main') == []

    def test_a_429_on_the_first_provider_moves_to_the_next_without_an_error(self, registry):
        registry(entry('alpha', 10), entry('beta', 20))
        t = Transport(alpha=[rate_limited('alpha', 30)], beta=[ok('from beta')])
        reply = run(t)
        assert reply.content == 'from beta' and providers_called(t) == ['alpha', 'beta']
        assert 25 <= llm.rest_remaining('alpha') <= 30

    def test_a_cooling_provider_is_skipped_until_its_cooldown_ends(self, registry):
        registry(entry('alpha', 10), entry('beta', 20))
        clock = [1000.0]
        with patch('assistant.llm.time.monotonic', lambda: clock[0]):
            run(Transport(alpha=[rate_limited('alpha')], beta=[ok()]))          # no retry-after: the 60s default
            t = Transport(alpha=[ok('a')], beta=[ok('b')])
            assert run(t).provider == 'beta' and providers_called(t) == ['beta']
            clock[0] += llm.DEFAULT_REST_SECONDS + 1
            t = Transport(alpha=[ok('a')], beta=[ok('b')])
            assert run(t).provider == 'alpha' and providers_called(t) == ['alpha']

    @pytest.mark.parametrize('kind', ['server', 'rate_limit', 'auth'])
    def test_when_every_provider_fails_the_error_is_all_providers_exhausted(self, registry, kind):
        registry(entry('alpha', 10), entry('beta', 20))
        t = Transport(alpha=[ProviderError('alpha', kind, 'down', 503)], beta=[ProviderError('beta', kind, 'down', 503)])
        with pytest.raises(llm.LLMUnavailable) as exc:      # a rate limit of a minute or less is LLMBusy, also an LLMUnavailable
            run(t)
        if kind != 'rate_limit':
            assert isinstance(exc.value, llm.AllProvidersExhaustedError)
        assert set(providers_called(t)) == {'alpha', 'beta'}

    def test_all_exhausted_is_still_an_llm_unavailable_for_old_callers(self):
        assert issubclass(llm.AllProvidersExhaustedError, llm.LLMUnavailable)

    def test_a_broken_provider_file_leaves_groq_and_cerebras_working(self, settings, tmp_path):
        bad = tmp_path / 'bad.json'
        bad.write_text('{not json', encoding='utf-8')
        settings.LLM_PROVIDERS_FILE = str(bad)
        assert llm.order_for('main') == [CEREBRAS, GROQ]
        assert run(Transport(cerebras=[ok('still fine')])).content == 'still fine'


class TestKeyRotation:
    def test_keys_are_used_in_turn(self, registry):
        registry(entry('alpha'), keys={'alpha': 'alpha-key-0001, alpha-key-0002'})
        t = Transport(alpha=[ok()])
        for _ in range(3):
            run(t)
        assert t.keys == ['alpha-key-0001', 'alpha-key-0002', 'alpha-key-0001']

    def test_a_429_rests_only_that_key_and_the_next_key_answers(self, registry):
        registry(entry('alpha'), entry('beta', 20), keys={'alpha': 'alpha-key-0001,alpha-key-0002'})
        t = Transport(alpha=[rate_limited('alpha', 40), ok('second key')], beta=[ok('beta')])
        reply = run(t)
        assert reply.content == 'second key' and providers_called(t) == ['alpha', 'alpha']
        assert t.keys == ['alpha-key-0001', 'alpha-key-0002']
        assert llm.rest_remaining('alpha') == 0 and 35 <= llm.key_rest_remaining('alpha', 0) <= 40
        t = Transport(alpha=[ok('again')])
        run(t)
        assert t.keys == ['alpha-key-0002']                 # the resting key is skipped

    def test_a_refused_key_is_dropped_for_good_and_the_provider_keeps_its_other_key(self, registry):
        registry(entry('alpha'), keys={'alpha': 'alpha-key-0001,alpha-key-0002'})
        t = Transport(alpha=[ProviderError('alpha', 'auth', 'the API key was refused', 401), ok('ok')])
        assert run(t).content == 'ok'
        for _ in range(3):
            t = Transport(alpha=[ok()])
            run(t)
            assert t.keys == ['alpha-key-0002']
        health = llm.get_router_health()['alpha']
        assert health['status'] == 'active'
        assert [k['status'] for k in health['keys']] == ['disabled', 'active']

    def test_every_key_refused_means_the_provider_is_out(self, registry):
        registry(entry('alpha'), entry('beta', 20))
        run(Transport(alpha=[ProviderError('alpha', 'auth', 'refused', 403)], beta=[ok()]))
        assert llm.get_router_health()['alpha']['status'] == 'disabled'
        t = Transport(alpha=[ok()], beta=[ok()])
        assert run(t).provider == 'beta' and providers_called(t) == ['beta']


class TestSensitive:
    def test_sensitive_calls_skip_providers_that_train_on_prompts(self, registry):
        registry(entry('freebie', 10, allows_training=True), entry('private', 20, zero_retention=True), builtins=True)
        t = Transport(freebie=[ok()], private=[ok('kept private')], groq=[ok()], cerebras=[ok()])
        reply = run(t, sensitive=True)
        assert reply.content == 'kept private' and providers_called(t) == ['private']

    def test_a_paid_provider_counts_as_cleared_unless_it_trains(self, registry):
        registry(entry('paid', 10, is_paid_fallback=True), entry('paidtrain', 20, is_paid_fallback=True, allows_training=True))
        t = Transport(paid=[ProviderError('paid', 'server', 'down', 503)], paidtrain=[ok()])
        with pytest.raises(llm.AllProvidersExhaustedError):
            run(t, sensitive=True)
        assert providers_called(t) == ['paid', 'paid']      # one retry, never the training one

    def test_with_nothing_cleared_a_sensitive_call_refuses_instead_of_leaking(self, registry):
        registry(entry('freebie', 10, allows_training=True), builtins=True)
        t = Transport(freebie=[ok()], groq=[ok()], cerebras=[ok()])
        with pytest.raises(llm.LLMUnavailable, match='cleared for sensitive'):
            run(t, sensitive=True)
        assert t.calls == []


class TestContextLengthAndPaidTier:
    def test_too_long_skips_same_size_models_and_tries_a_larger_one(self, registry):
        registry(entry('small', 10, context_window=8000), entry('same', 20, context_window=8000),
                 entry('large', 30, context_window=128000))
        t = Transport(small=[ProviderError('small', 'context_length', 'context length exceeded', 400)],
                      same=[ok('never')], large=[ok('fits')])
        assert run(t).content == 'fits' and providers_called(t) == ['small', 'large']

    def test_too_long_with_no_larger_model_stops_without_retrying(self, registry):
        registry(entry('small', 10, context_window=8000), entry('same', 20, context_window=8000))
        t = Transport(small=[ProviderError('small', 'context_length', 'context length exceeded', 400)], same=[ok()])
        with pytest.raises(llm.AllProvidersExhaustedError):
            run(t)
        assert providers_called(t) == ['small']

    def test_paid_fallbacks_run_last_with_a_pause_only_between_them(self, registry):
        registry(entry('free', 10), entry('paid1', 1, is_paid_fallback=True), entry('paid2', 2, is_paid_fallback=True))
        down = lambda name: ProviderError(name, 'rate_limit', 'busy', 429, 3000)          # noqa: E731
        t = Transport(free=[down('free')], paid1=[down('paid1')], paid2=[ok('paid answer')])
        with patch('assistant.llm.time.sleep') as sleep:
            assert run(t).content == 'paid answer'
        assert providers_called(t) == ['free', 'paid1', 'paid2']
        assert sleep.call_count == 1 and 0 < sleep.call_args.args[0] <= 2.0


class TestGenerateCompletion:
    def test_task_type_picks_the_model_and_json_mode_asks_for_json(self, registry):
        registry(entry('alpha'))
        t = Transport(alpha=[ok('{"a": 1}')])
        with patch('assistant.providers.post_chat', t):
            reply = llm.generate_completion(MSGS, task_type='reasoning', json_mode=True, max_tokens=64, temperature=0)
        payload = t.calls[0][1]
        assert reply.content == '{"a": 1}' and payload['model'] == 'alpha-think'
        assert payload['response_format'] == {'type': 'json_object'} and payload['max_tokens'] == 64

    def test_defaults_and_fast(self, registry):
        registry(entry('alpha'))
        t = Transport(alpha=[ok()])
        with patch('assistant.providers.post_chat', t):
            llm.generate_completion(MSGS)
            llm.generate_completion(MSGS, task_type='fast')
        assert [c[1]['model'] for c in t.calls] == ['alpha-main', 'alpha-small']
        assert t.calls[0][1]['max_tokens'] == 1024 and 'response_format' not in t.calls[0][1]

    def test_an_unknown_task_type_is_a_programming_error(self):
        with pytest.raises(ValueError):
            llm.generate_completion(MSGS, task_type='creative')

    def test_built_ins_use_their_main_model_for_reasoning(self):
        t = Transport(cerebras=[ok()])
        with patch('assistant.providers.post_chat', t):
            llm.generate_completion(MSGS, task_type='reasoning')
        assert t.calls[0][1]['model'] == 'gpt-oss-120b'


class TestObservability:
    def test_every_attempt_is_logged_with_a_masked_key_and_never_the_key(self, registry, caplog):
        registry(entry('alpha'), entry('beta', 20), keys={'alpha': 'secret-alpha-9999', 'beta': 'secret-beta-1234'})
        with caplog.at_level('INFO', logger='assistant.llm'):
            run(Transport(alpha=[rate_limited('alpha')], beta=[ok()]))
        text = '\n'.join(r.getMessage() for r in caplog.records)
        assert 'provider=alpha model=alpha-main key=alpha#1 ...9999' in text and 'status=rate_limited fallback_count=0' in text
        assert 'provider=beta' in text and 'status=success fallback_count=1' in text and 'latency_ms=' in text
        assert 'secret-alpha' not in text and 'secret-beta' not in text

    def test_router_health_reports_active_and_cooldown(self, registry):
        registry(entry('alpha'), entry('beta', 20, enabled=False))
        llm.rest('alpha', 30)
        health = llm.get_router_health()
        assert health['alpha']['status'] == 'cooldown' and 25 <= health['alpha']['cooldown_seconds'] <= 30
        assert health['beta']['status'] == 'disabled' and health['alpha']['keys'][0]['alias'] == 'alpha#1 ...0001'
        assert GROQ in health and CEREBRAS in health


class TestExtraProviderHttp:
    def test_post_chat_uses_the_provider_url_and_the_key_given(self, registry):
        registry(entry('alpha'))
        with patch('assistant.providers.httpx.post', return_value=fake_response(body={})) as mocked:
            real_post_chat('alpha', {'model': 'm'}, key='alpha-key-0002')
        assert mocked.call_args.args[0] == 'https://alpha.example/v1/chat/completions'
        assert mocked.call_args.kwargs['headers']['Authorization'] == 'Bearer alpha-key-0002'

    def test_a_too_long_prompt_is_classified_apart_from_other_bad_requests(self):
        with patch('assistant.providers.httpx.post', return_value=fake_response(
                400, {'error': {'message': "This model's maximum context length is 8192 tokens"}})):
            with pytest.raises(ProviderError) as exc:
                real_post_chat(CEREBRAS, {})
        assert exc.value.kind == 'context_length'

"""OpenAICompatLLM: retry with backoff on 429 rate limits (free tiers like Groq hit these)."""

from types import SimpleNamespace

import pytest

openai = pytest.importorskip("openai")  # optional extra: `uv sync --extra openai`
import httpx2  # noqa: E402  (ships with openai; used to build a fake 429 response)

from scout.llm import Meter, OpenAICompatLLM  # noqa: E402


def rate_limit(retry_after: str | None = None):
    headers = {"retry-after": retry_after} if retry_after else {}
    resp = httpx2.Response(429, headers=headers, request=httpx2.Request("POST", "https://x"))
    return openai.RateLimitError("rate limited", response=resp, body=None)


def ok_reply(content: str = '{"fit": 70}'):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
    )


class FakeClient:
    """Plays back a script of exceptions and replies, one per create() call."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls += 1
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make(script, max_attempts=4):
    sleeps: list[float] = []
    llm = OpenAICompatLLM(
        Meter(prices={}, budget_usd=1.0),
        base_url="https://example.invalid/v1",
        model="free-model",
        client=FakeClient(script),
        sleep=sleeps.append,  # record waits instead of really sleeping
        max_attempts=max_attempts,
    )
    return llm, sleeps


def call(llm):
    return llm.json(model="m", system="s", prompt="p", schema={}, tool_name="score")


def test_retries_429_then_succeeds_with_growing_backoff():
    llm, sleeps = make([rate_limit(), rate_limit(), ok_reply()])
    data, _ = call(llm)
    assert data == {"fit": 70}
    assert llm.client.calls == 3
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0]  # exponential, not fixed


def test_honours_retry_after_header():
    llm, sleeps = make([rate_limit(retry_after="7"), ok_reply()])
    call(llm)
    assert sleeps == [7.0]


def test_gives_up_after_max_attempts_as_quota_exhausted():
    # Raised as a BudgetExceeded so the run stops scoring instead of repeating ~4 min of
    # retries on every remaining role (17 Dec: the run sat idle for 25 min this way).
    from scout.llm import BudgetExceeded, QuotaExhausted

    llm, sleeps = make([rate_limit()] * 3, max_attempts=3)
    with pytest.raises(QuotaExhausted) as exc:
        call(llm)
    assert isinstance(exc.value, BudgetExceeded)
    assert llm.client.calls == 3 and len(sleeps) == 2  # no pointless sleep after the last try


def test_retry_after_beyond_the_cap_stops_at_once():
    # A daily quota says "come back in hours": waiting 60s and asking again cannot help.
    from scout.llm import QuotaExhausted

    llm, sleeps = make([rate_limit(retry_after="3600"), ok_reply()])
    with pytest.raises(QuotaExhausted, match="3600"):
        call(llm)
    assert llm.client.calls == 1 and sleeps == []


def test_other_errors_are_not_retried():
    llm, sleeps = make([ValueError("bad request")])
    with pytest.raises(ValueError):
        call(llm)
    assert llm.client.calls == 1 and sleeps == []


def test_reads_key_from_the_configured_variable(monkeypatch):
    # The key can live under the provider's own name (GROQ_API_KEY), set in config.
    monkeypatch.setenv("SCOUT_T_GROQ", "gsk_test")
    llm = OpenAICompatLLM(
        Meter(prices={}, budget_usd=1.0), "https://example.invalid/v1", "m", key_env="SCOUT_T_GROQ"
    )
    assert llm.client.api_key == "gsk_test"


def test_missing_key_names_the_variable(monkeypatch):
    # Before: a missing key silently became "none" and the provider answered 401.
    monkeypatch.delenv("SCOUT_T_GROQ", raising=False)
    with pytest.raises(ValueError, match="SCOUT_T_GROQ"):
        OpenAICompatLLM(
            Meter(prices={}, budget_usd=1.0), "https://x.invalid/v1", "m", key_env="SCOUT_T_GROQ"
        )


def json_failed():
    # Groq answers 400 when the model's reply isn't valid JSON (seen on 16 Dec, gpt-oss-120b).
    resp = httpx2.Response(400, request=httpx2.Request("POST", "https://x"))
    body = {
        "error": {
            "message": "Failed to generate JSON. Please adjust your prompt.",
            "code": "json_validate_failed",
        }
    }
    return openai.BadRequestError("Failed to generate JSON", response=resp, body=body)


def test_invalid_json_from_the_provider_is_bad_output_not_a_crash():
    from scout.llm import BadModelOutput

    llm, _ = make([json_failed()])
    with pytest.raises(BadModelOutput):
        call(llm)


def test_unparseable_reply_is_bad_output():
    from scout.llm import BadModelOutput

    llm, _ = make([ok_reply("not json {")])
    with pytest.raises(BadModelOutput):
        call(llm)

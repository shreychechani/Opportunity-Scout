"""LLM gateway: one interface for every model call.

Why a gateway: switching models, adding a free provider, counting tokens and capping spend
all happen here, and tests swap in FakeLLM so nothing needs a network or an API key.

Structured output: the model is forced to "call" a tool whose input schema is the JSON we
want back. The SDK returns that input as a dict, and callers validate it with Pydantic.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


class BudgetExceeded(RuntimeError):
    pass


class QuotaExhausted(BudgetExceeded):
    """The provider's rate limit will not lift soon (e.g. a free tier's daily quota).

    A BudgetExceeded, so the pipeline stops scoring and keeps what it has, instead of
    spending minutes of retries on every remaining role.
    """


class BadModelOutput(ValueError):
    """The model answered, but not with usable JSON. Worth one retry, like a schema error."""


@dataclass
class Meter:
    """Counts tokens and dollars for one run and stops calls past the daily budget."""

    prices: dict[str, dict[str, float]]
    budget_usd: float
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)

    def check(self) -> None:
        if self.cost_usd >= self.budget_usd:
            raise BudgetExceeded(f"daily budget ${self.budget_usd:.2f} reached")

    def add(self, model: str, tin: int, tout: int) -> float:
        p = self.prices.get(model, {"input": 0.0, "output": 0.0})  # cli.check_prices() makes
        # sure real models always have a price, so the budget cap can't be bypassed
        cost = tin * p["input"] / 1e6 + tout * p["output"] / 1e6
        self.tokens_in += tin
        self.tokens_out += tout
        self.cost_usd += cost
        self.by_model[model] = self.by_model.get(model, 0.0) + cost
        return cost


class LLM(Protocol):
    meter: Meter

    def json(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: dict,
        tool_name: str,
        max_tokens: int = 1000,
    ) -> tuple[dict, float]:
        """Return (parsed JSON dict, cost of this call in USD)."""
        ...


def wrap_untrusted(text: str, tag: str) -> str:
    """Mark scraped text as data, so instructions planted in a job post are not followed."""
    return f"<{tag}>\n{text}\n</{tag}>"


class AnthropicLLM:
    def __init__(self, meter: Meter):
        import anthropic

        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self.meter = meter

    def json(self, *, model, system, prompt, schema, tool_name, max_tokens=1000):
        self.meter.check()
        msg = self.client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            tools=[
                {
                    "name": tool_name,
                    "description": f"Return the {tool_name} result.",
                    "input_schema": schema,
                }
            ],
            tool_choice={"type": "tool", "name": tool_name},
        )
        cost = self.meter.add(model, msg.usage.input_tokens, msg.usage.output_tokens)
        for block in msg.content:
            if block.type == "tool_use":
                return dict(block.input), cost
        raise ValueError(f"{model} returned no tool_use block (stop_reason={msg.stop_reason})")

    def agent(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        tools: list[dict],
        handlers: dict[str, Callable[[dict], str]],
        max_calls: int = 5,
    ) -> tuple[str, float]:
        """A small, bounded tool-use loop. Returns the final text and its cost."""
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        total = 0.0
        for _ in range(max_calls + 1):
            self.meter.check()
            msg = self.client.messages.create(
                model=model, max_tokens=1000, system=system, messages=messages, tools=tools
            )
            total += self.meter.add(model, msg.usage.input_tokens, msg.usage.output_tokens)
            if msg.stop_reason != "tool_use":
                return "".join(b.text for b in msg.content if b.type == "text"), total
            messages.append({"role": "assistant", "content": msg.content})
            results = []
            for b in msg.content:
                if b.type == "tool_use":
                    fn = handlers.get(b.name)
                    out = fn(dict(b.input)) if fn else f"unknown tool {b.name}"
                    results.append(
                        {"type": "tool_result", "tool_use_id": b.id, "content": out[:6000]}
                    )
            messages.append({"role": "user", "content": results})
        return "", total


class OpenAICompatLLM:
    """Any OpenAI-compatible endpoint (a free tier, a local model server, and so on)."""

    # Free tiers cap tokens per minute (Groq: 8K TPM on gpt-oss-120b), so a scoring run
    # hits 429s often. The SDK's own retry gives up after 2 short waits; we retry longer
    # and honour the server's Retry-After, which says exactly when the window resets.
    MAX_WAIT_S = 60.0

    def __init__(
        self,
        meter: Meter,
        base_url: str,
        model: str,
        *,
        client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 5,
        key_env: str = "OPENAI_API_KEY",
    ):
        if client is None:
            from openai import OpenAI  # pip install "opportunity-scout[openai]"

            # Fail here, naming the variable: a missing key used to become the placeholder
            # "none" and a confusing 401 "Invalid API Key" from the provider.
            key = os.environ.get(key_env, "")
            if not key:
                raise ValueError(
                    f"{key_env} is not set. Add {key_env}=... to your .env, or set "
                    "llm.openai_api_key_env in data/config.yaml to the variable you use "
                    "(any value works for a local server that needs no key)."
                )
            # max_retries=0: retries happen in _create below, in one place we can test.
            client = OpenAI(base_url=base_url, api_key=key, max_retries=0)
        self.client = client
        self.model_override = model
        self.meter = meter
        self.sleep = sleep
        self.max_attempts = max_attempts

    def _create(self, **kw):
        """chat.completions.create with retry and exponential backoff on 429 only.

        Other errors (bad request, auth) would fail the same way again, so they surface now.
        """
        from openai import RateLimitError

        for attempt in range(1, self.max_attempts + 1):
            try:
                return self.client.chat.completions.create(**kw)
            except RateLimitError as e:
                wait = self._server_wait(e)
                if wait is not None and wait > self.MAX_WAIT_S:
                    raise QuotaExhausted(
                        f"rate limit: provider says retry in {wait:.0f}s; stopping this run"
                    ) from e
                if attempt == self.max_attempts:
                    raise QuotaExhausted(
                        f"rate limit: still limited after {attempt} tries; stopping this run"
                    ) from e
                self.sleep(self._wait_seconds(e, attempt))
        raise AssertionError("unreachable")

    @staticmethod
    def _server_wait(err: Exception) -> float | None:
        """The Retry-After header in seconds, or None when the server gave no hint."""
        headers = getattr(getattr(err, "response", None), "headers", {}) or {}
        try:
            return float(headers.get("retry-after", ""))
        except ValueError:
            return None

    def _wait_seconds(self, err: Exception, attempt: int) -> float:
        server_says = self._server_wait(err)
        # 2s, 4s, 8s ... when the server gives no hint; never more than MAX_WAIT_S.
        wait = server_says if server_says is not None else 2.0**attempt
        return min(wait, self.MAX_WAIT_S)

    def json(self, *, model, system, prompt, schema, tool_name, max_tokens=1000):
        from openai import BadRequestError

        self.meter.check()
        model = self.model_override or model
        sys = (
            f"{system}\n\nReply with only a JSON object matching this schema:\n{json.dumps(schema)}"
        )
        try:
            r = self._create(
                model=model,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": sys}, {"role": "user", "content": prompt}],
            )
        except BadRequestError as e:
            # Groq reports "the model's reply wasn't valid JSON" as a 400. That is bad output,
            # not a bad request: asking again usually works, so let the step retry it.
            if "Failed to generate JSON" in str(e) or "json_validate_failed" in str(e.body):
                raise BadModelOutput(str(e)[:300]) from e
            raise
        u = r.usage
        cost = self.meter.add(model, u.prompt_tokens if u else 0, u.completion_tokens if u else 0)
        try:
            return json.loads(r.choices[0].message.content or "{}"), cost
        except json.JSONDecodeError as e:
            raise BadModelOutput(f"reply was not JSON: {e}") from e


class FakeLLM:
    """Deterministic stand-in for tests and `scout run --dry-run`. No network, no key.

    Pass `responders={"score": fn, ...}` keyed by tool_name to control outputs in tests.
    """

    def __init__(
        self, meter: Meter | None = None, responders: dict[str, Callable[[str], dict]] | None = None
    ):
        self.meter = meter or Meter(prices={}, budget_usd=1e9)
        self.responders = responders or {}
        self.calls: list[str] = []

    def json(self, *, model, system, prompt, schema, tool_name, max_tokens=1000):
        self.calls.append(tool_name)
        fn = self.responders.get(tool_name) or DEFAULTS.get(tool_name)
        if fn is None:
            raise KeyError(f"FakeLLM has no responder for '{tool_name}'")
        self.meter.add(model, len(prompt) // 4, 100)
        return fn(prompt), 0.0


def _fake_score(prompt: str) -> dict:
    low = prompt.split("\nJOB\n", 1)[-1].lower()  # look at the job, not the profile
    hits = len(set(re.findall(r"\b(python|llm|llms|rag|agents?|ml|ai)\b", low)))
    return {
        "fit": min(95, 40 + 9 * hits),
        "why_fit": "Keyword overlap (fake model).",
        "missing": ["(fake) check requirements by hand"],
        "evidence_ids": ["ev1"],
        "level_ok": "senior" not in low,
    }


def _fake_draft(prompt: str) -> dict:
    company = "your team"
    for line in prompt.splitlines():
        if line.startswith("Company:"):
            company = line.split(":", 1)[1].strip()
    return {
        "message": (
            f"Hi, I saw {company} is hiring and I build LLM systems. "
            "At my internship I cut LLM costs on a RAG product (ev1). "
            "Could I send a 2-minute demo of a related project?"
        ),
        "cited_evidence_ids": ["ev1"],
        "company_fact": f"{company} is hiring",
    }


DEFAULTS: dict[str, Callable[[str], dict]] = {
    "score": _fake_score,
    "draft": _fake_draft,
    "followup": lambda p: {
        "message": "Following up on my note last week, happy to share a short demo if useful.",
        "cited_evidence_ids": [],
        "company_fact": "",
    },
    "critique": lambda p: {"generic": False, "invented_claims": [], "notes": ""},
    "contact": lambda p: {
        "name": "",
        "role": "",
        "channel": "form",
        "url": "",
        "confidence": "low",
        "source_url": "",
    },
    "profile": lambda p: {"headline": "", "skills": [], "evidence": []},
}


def make_llm(
    provider: str,
    meter: Meter,
    base_url: str = "",
    model: str = "",
    key_env: str = "OPENAI_API_KEY",
) -> LLM:
    if provider == "anthropic":
        return AnthropicLLM(meter)
    if provider == "openai_compat":
        return OpenAICompatLLM(meter, base_url, model, key_env=key_env)
    if provider == "fake":
        return FakeLLM(meter)
    raise ValueError(f"unknown llm provider '{provider}'")

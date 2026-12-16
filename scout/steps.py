"""The model-backed steps: score, pick, find a contact, draft, critique, follow up.

Each step builds a prompt, calls the gateway for JSON, and validates it with Pydantic.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from scout.llm import LLM, BadModelOutput, wrap_untrusted
from scout.models import Contact, CriticResult, Draft, Job, Profile, Score

PROMPTS = Path(__file__).parent / "prompts"

BANNED = [
    "hope this finds you well",
    "hope you are doing well",
    "passionate",
    "esteemed",
    "i am writing to express",
    "dear sir",
    "dear madam",
    "kindly",
    "synergy",
    "rockstar",
    "ninja",
    "guru",
    "to whom it may concern",
    "revert back",
    "do the needful",
]
MAX_WORDS = 120
MAX_FOLLOWUP_WORDS = 60


def prompt_file(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text()


def profile_text(p: Profile) -> str:
    return yaml.safe_dump(p.model_dump(), sort_keys=False, allow_unicode=True)


def job_text(j: Job, limit: int = 5000) -> str:
    head = (
        f"Company: {j.company}\nTitle: {j.title}\nLocation: {j.location}"
        f"\nRemote: {j.remote}\nURL: {j.url}\nPosted: {j.posted_at}"
    )
    return head + "\n\n" + wrap_untrusted(j.description[:limit], "untrusted_job_posting")


def _call(llm: LLM, model: str, name: str, user: str, schema: dict, tool: str, cls, retries=1):
    """Call the model and validate; on bad output, retry once with the error attached."""
    system = prompt_file(name)
    last_err = ""
    total = 0.0
    for _ in range(retries + 1):
        prompt = user if not last_err else f"{user}\n\nYour last answer was invalid: {last_err}"
        try:
            data, cost = llm.json(
                model=model, system=system, prompt=prompt, schema=schema, tool_name=tool
            )
        except BadModelOutput as e:  # the provider couldn't produce JSON: same as a bad answer
            last_err = f"your reply was not valid JSON ({e}). Reply with only the JSON object."
            continue
        total += cost
        try:
            return cls.model_validate(data), total
        except ValidationError as e:
            last_err = str(e)[:500]
    raise ValueError(f"{tool}: model output failed validation twice: {last_err}")


SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "fit": {"type": "integer", "minimum": 0, "maximum": 100},
        "why_fit": {"type": "string"},
        "missing": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "evidence_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
        "level_ok": {"type": "boolean"},
    },
    "required": ["fit", "why_fit", "missing", "evidence_ids", "level_ok"],
}


def score(llm: LLM, model: str, profile: Profile, job: Job) -> tuple[Score, float]:
    user = f"CANDIDATE PROFILE\n{profile_text(profile)}\n\nJOB\n{job_text(job)}"
    s, cost = _call(llm, model, "score", user, SCORE_SCHEMA, "score", Score)
    s.evidence_ids = [e for e in s.evidence_ids if e in profile.evidence_ids()]
    if not s.level_ok:
        s.fit = min(s.fit, 39)
    return s, cost


def pick(
    scored: list[tuple[Job, Score]], n: int, min_fit: int, cooldown_companies: set[str]
) -> list[tuple[Job, Score]]:
    """Top n by fit, at most one per company, skipping companies pitched recently."""
    out, seen = [], set(cooldown_companies)
    for job, s in sorted(scored, key=lambda x: x[1].fit, reverse=True):
        # roles you added by hand have no real company name yet, so never group them
        key = job.fingerprint if job.source == "manual" else job.company.lower()
        if s.fit < min_fit or key in seen:
            continue
        out.append((job, s))
        seen.add(key)
        if len(out) == n:
            break
    return out


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def contact_from_posting(job: Job) -> Contact:
    """No-model fallback: an email published in the posting, else the apply form."""
    m = EMAIL_RE.search(job.description)
    if m:
        return Contact(
            channel="email",
            url=f"mailto:{m.group(0)}",
            confidence="medium",
            source_url=job.url,
            role="published in the posting",
        )
    return Contact(channel="form", url=job.url, confidence="low", source_url=job.url)


def find_contact(llm: LLM, model: str, job: Job, fetch_page=None) -> tuple[Contact, float]:
    """Use the small tool-using agent when available; otherwise fall back to the posting.

    The agent's answer is checked against what it actually read: its source must be a page
    it fetched (or the posting), and any email or profile URL must appear in that text.
    Anything else is treated as invented and replaced by the posting fallback.
    """
    agent = getattr(llm, "agent", None)
    if agent is None or fetch_page is None:
        return contact_from_posting(job), 0.0
    fetched: dict[str, str] = {}

    def handler(args: dict) -> str:
        url = str(args.get("url", ""))
        text = fetch_page(url)
        fetched[url] = text
        return wrap_untrusted(text, "untrusted_web_page")

    tools = [
        {
            "name": "fetch_page",
            "description": "Fetch a public web page as text.",
            "input_schema": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        }
    ]
    text, cost = agent(
        model=model,
        system=prompt_file("contact"),
        prompt=job_text(job, 3000),
        tools=tools,
        handlers={"fetch_page": handler},
    )
    try:
        m = re.search(r"\{.*\}", text, re.S)
        c = Contact.model_validate(json.loads(m.group(0))) if m else contact_from_posting(job)
    except (ValueError, ValidationError):
        c = contact_from_posting(job)
    if not contact_is_grounded(c, job, fetched):
        c = contact_from_posting(job)  # we never pass on a contact we can't trace
    return c, cost


def contact_is_grounded(c: Contact, job: Job, fetched: dict[str, str]) -> bool:
    if c.channel == "form":
        return True
    sources = {job.url: job.description, **fetched}
    if c.source_url not in sources:
        return False
    page = sources[c.source_url]
    if c.channel == "email":
        address = c.url.removeprefix("mailto:").strip().lower()
        return bool(address) and address in page.lower()
    if c.url:
        return c.url.rstrip("/").lower() in page.lower()
    return bool(c.name) and c.name.lower() in page.lower()


DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string"},
        "cited_evidence_ids": {"type": "array", "items": {"type": "string"}},
        "company_fact": {"type": "string"},
    },
    "required": ["message", "cited_evidence_ids", "company_fact"],
}


# Two ways to end a message, compared in January. Scout assigns them in rotation (see
# next_style) instead of letting the model choose: a model would pick "demo" for some kinds of
# jobs and "question" for others, and the comparison would then measure job types, not styles.
STYLES = {
    "demo-ask": "End by asking permission to send a 2-minute demo or a link to the closest "
    "project. Nothing bigger: no call, no referral.",
    "question-ask": "End with one specific question about their product or team that the "
    "person can answer in a single line. No call, no demo, no request for a referral.",
}


def next_style(counts: dict[str, int]) -> str:
    """The style used least so far; ties go to the first in STYLES. Keeps the two groups even."""
    return min(STYLES, key=lambda s: (counts.get(s, 0), list(STYLES).index(s)))


def draft(
    llm: LLM,
    model: str,
    profile: Profile,
    job: Job,
    s: Score,
    contact: Contact,
    examples: list[str],
    fix_notes: list[str] | None = None,
    style: str = "demo-ask",
) -> tuple[Draft, float]:
    parts = [
        f"CANDIDATE PROFILE\n{profile_text(profile)}",
        f"JOB\n{job_text(job, 3000)}",
        f"FIT NOTES\nWhy: {s.why_fit}\nCite: {', '.join(s.evidence_ids) or 'your choice'}",
        f"CONTACT\n{contact.name or 'unknown'} ({contact.role or 'no role'}) via {contact.channel}",
    ]
    if examples:
        parts.append("EXAMPLES THAT GOT REPLIES\n" + "\n---\n".join(examples))
    parts.append(f"ASK STYLE\n{STYLES[style]}")
    if fix_notes:
        parts.append("FIX THESE PROBLEMS FROM THE LAST DRAFT\n- " + "\n- ".join(fix_notes))
    d, cost = _call(llm, model, "draft", "\n\n".join(parts), DRAFT_SCHEMA, "draft", Draft)
    d.style = style
    return d, cost


def followup(llm: LLM, model: str, profile: Profile, job: Job, first: str) -> tuple[Draft, float]:
    user = (
        f"CANDIDATE PROFILE\n{profile_text(profile)}\n\nJOB\n{job_text(job, 1500)}"
        f"\n\nFIRST MESSAGE\n{first}"
    )
    return _call(llm, model, "followup", user, DRAFT_SCHEMA, "followup", Draft)


def rule_check(d: Draft, job: Job, profile: Profile, max_words: int = MAX_WORDS) -> list[str]:
    """Checks that need no model. Each problem is a sentence the drafter can act on."""
    problems = []
    words = len(d.message.split())
    if words > max_words:
        problems.append(f"Too long: {words} words; the limit is {max_words}.")
    low = d.message.lower()
    for b in BANNED:
        if b in low:
            problems.append(f"Remove the stock phrase '{b}'.")
    if max_words == MAX_WORDS:
        unknown = [e for e in d.cited_evidence_ids if e not in profile.evidence_ids()]
        if not d.cited_evidence_ids:
            problems.append("Cite at least one evidence item from the profile.")
        if unknown:
            problems.append(f"Cited ids not in the profile: {', '.join(unknown)}.")
        if not d.company_fact.strip():
            problems.append("Name one specific thing about the company in the hook.")
        if job.company.lower() not in low and d.company_fact.lower()[:20] not in low:
            problems.append("The message never refers to this company specifically.")
    return problems


CRITIQUE_SCHEMA = {
    "type": "object",
    "properties": {
        "generic": {"type": "boolean"},
        "invented_claims": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "string"},
    },
    "required": ["generic", "invented_claims", "notes"],
}


def critique(
    llm: LLM, model: str, d: Draft, job: Job, profile: Profile, use_model: bool = True
) -> tuple[CriticResult, float]:
    problems = rule_check(d, job, profile)
    cost = 0.0
    if use_model:
        user = (
            f"CANDIDATE PROFILE\n{profile_text(profile)}\n\nCOMPANY: {job.company}"
            f"\n\nMESSAGE\n{d.message}"
        )
        data, cost = llm.json(
            model=model,
            system=prompt_file("critique"),
            prompt=user,
            schema=CRITIQUE_SCHEMA,
            tool_name="critique",
        )
        if data.get("generic"):
            problems.append("Reads as generic. " + (data.get("notes") or ""))
        for claim in data.get("invented_claims") or []:
            problems.append(f"Not supported by the profile: '{claim}'. Remove it.")
    return CriticResult(passed=not problems, problems=problems), cost

"""Golden-set evaluation: does the scorer put clear fits high and clear misfits low, and do
drafts for the fits pass the critic? Run offline with the fake model, or `--live`.

Add a case to evals/golden.jsonl whenever Scout gets one wrong in real use.
"""

from __future__ import annotations

import json

from scout import steps
from scout.config import load_config, load_profile, root
from scout.llm import FakeLLM, Meter, make_llm
from scout.models import Contact, Draft, Job

HIGH, LOW = 60, 45


def main(live: bool = False) -> int:
    cfg = load_config()
    profile = load_profile(cfg)
    meter = Meter(prices=cfg.prices_per_million, budget_usd=max(cfg.llm.daily_budget_usd, 1.0))
    llm = (
        make_llm(
            cfg.llm.provider,
            meter,
            cfg.llm.openai_base_url,
            cfg.llm.openai_model,
            cfg.llm.openai_api_key_env,
        )
        if live
        else FakeLLM(meter)
    )
    cases = [
        json.loads(ln)
        for ln in (root() / "evals" / "golden.jsonl").read_text().splitlines()
        if ln.strip()
    ]
    band_ok = draft_ok = drafts = critic_ok = critics = 0
    for c in cases:
        if c.get("kind") == "critic":
            ok, line = critic_case(llm, cfg, profile, c, live)
            if ok is not None:
                critics += 1
                critic_ok += ok
            print(line)
            continue
        if skip_offline(c, live):
            print(f"{c['id']}  expect {c['expect']:<4}  skipped (real posting: needs --live)")
            continue
        ok, line, passed = score_case(llm, cfg, profile, c, live, with_draft=True)
        band_ok += ok
        if passed is not None:
            drafts += 1
            draft_ok += passed
        print(line)
    scored = sum(1 for c in cases if c.get("kind") != "critic" and not skip_offline(c, live))
    critic_part = f"   Critic verdicts: {critic_ok}/{critics}" if critics else ""
    print(
        f"\nScore bands: {band_ok}/{scored}   Drafts passing critic: {draft_ok}/{drafts}"
        f"{critic_part}   Cost: ${meter.cost_usd:.4f}"
    )
    target_ok = (
        band_ok == scored
        and (drafts == 0 or draft_ok / drafts >= 0.8)
        and critic_ok == critics  # the critic must get every known case right
    )
    return 0 if target_ok else 1


def critic_case(llm, cfg, profile, case: dict, live: bool) -> tuple[bool | None, str]:
    """Run the critic on a saved real draft and check its verdict. Returns (ok, report line).

    ok is None offline: without the model only the rule check runs, and it can't tell an
    invented or mis-credited claim from a true one, so these cases would mean nothing.
    """
    head = f"{case['id']}  critic must {case['expect']:<4}"
    if not live:
        return None, f"{head}  skipped (needs --live)"
    job = Job.model_validate(case["job"])
    d = Draft.model_validate(case["draft"])
    v, _ = steps.critique(llm, cfg.llm.critic_model, d, job, profile, use_model=True)
    ok = v.passed == (case["expect"] == "pass")
    verdict = "passed" if v.passed else "failed: " + "; ".join(v.problems)
    return ok, f"{head}  {'ok ' if ok else 'BAD'}  critic {verdict}"


def skip_offline(case: dict, live: bool) -> bool:
    """Real postings (live_only) only mean something to a real model: the fake one scores by
    keyword overlap. Offline, the eval just checks that the code runs end to end."""
    return case.get("live_only", False) and not live


def score_case(llm, cfg, profile, case: dict, live: bool, with_draft: bool = False):
    """Score one case, and for a "high" case draft and critique it too.

    Returns (band_ok, report line) or, with with_draft, (band_ok, line, draft_passed or None).
    Any error counts as a miss for this case only, so one bad answer can't stop the eval.
    """
    head = f"{case['id']}  expect {case['expect']:<4}"
    passed = None
    try:
        job = Job.model_validate(case["job"])
        s, _ = steps.score(llm, cfg.llm.score_model, profile, job)
        ok = s.fit >= HIGH if case["expect"] == "high" else s.fit <= LOW
        line = f"{head}  fit {s.fit:>3}  {'ok ' if ok else 'BAD'}"
        if with_draft and case["expect"] == "high":
            d, _ = steps.draft(llm, cfg.llm.draft_model, profile, job, s, Contact(), [])
            v, _ = steps.critique(llm, cfg.llm.critic_model, d, job, profile, use_model=live)
            passed = v.passed
            line += f"  draft {'pass' if v.passed else 'FAIL ' + '; '.join(v.problems)}"
    except Exception as e:  # BudgetExceeded included: report it and carry on
        ok, line = False, f"{head}  ERROR {type(e).__name__}: {str(e)[:160]}"
        passed = False if with_draft and case["expect"] == "high" else None
    return (ok, line, passed) if with_draft else (ok, line)

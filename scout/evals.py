"""Golden-set evaluation: does the scorer put clear fits high and clear misfits low, and do
drafts for the fits pass the critic? Run offline with the fake model, or `--live`.

Add a case to evals/golden.jsonl whenever Scout gets one wrong in real use.
"""

from __future__ import annotations

import json

from scout import steps
from scout.config import load_config, load_profile, root
from scout.llm import FakeLLM, Meter, make_llm
from scout.models import Contact, Job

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
    band_ok = draft_ok = drafts = 0
    for c in cases:
        job = Job.model_validate(c["job"])
        s, _ = steps.score(llm, cfg.llm.score_model, profile, job)
        ok = s.fit >= HIGH if c["expect"] == "high" else s.fit <= LOW
        band_ok += ok
        line = f"{c['id']}  expect {c['expect']:<4}  fit {s.fit:>3}  {'ok ' if ok else 'BAD'}"
        if c["expect"] == "high":
            d, _ = steps.draft(llm, cfg.llm.draft_model, profile, job, s, Contact(), [])
            v, _ = steps.critique(llm, cfg.llm.critic_model, d, job, profile, use_model=live)
            drafts += 1
            draft_ok += v.passed
            line += f"  draft {'pass' if v.passed else 'FAIL ' + '; '.join(v.problems)}"
        print(line)
    print(
        f"\nScore bands: {band_ok}/{len(cases)}   Drafts passing critic: {draft_ok}/{drafts}"
        f"   Cost: ${meter.cost_usd:.4f}"
    )
    target_ok = band_ok == len(cases) and (drafts == 0 or draft_ok / drafts >= 0.8)
    return 0 if target_ok else 1

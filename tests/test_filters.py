from datetime import UTC, datetime, timedelta

from scout import filters
from scout.models import Job


def job(**kw):
    base = dict(
        source="manual",
        company="X",
        title="AI Engineer",
        location="Remote",
        remote=True,
        posted_at=datetime.now(UTC),
        description="Python LLM work",
    )
    return Job(**{**base, **kw})


def test_keeps_good_job(cfg):
    kept, dropped = filters.apply([job()], cfg.filters)
    assert len(kept) == 1 and not dropped


def test_drops_old_senior_offtopic_and_wrong_place(cfg):
    jobs = [
        job(title="AI Engineer A", posted_at=datetime.now(UTC) - timedelta(days=30)),
        job(title="Senior AI Engineer"),
        job(title="Account Executive", description="sales quota"),
        job(title="AI Engineer B", location="London", remote=False),
    ]
    kept, dropped = filters.apply(jobs, cfg.filters)
    assert kept == []
    reasons = sorted(dropped.values())
    assert any("older" in r for r in reasons)
    assert any("senior" in r for r in reasons)
    assert any("keyword" in r for r in reasons)
    assert any("London" in r for r in reasons)


def test_unknown_location_and_age_pass(cfg):
    kept, _ = filters.apply([job(location="", remote=False, posted_at=None)], cfg.filters)
    assert len(kept) == 1


def test_keyword_needs_word_boundary(cfg):
    # "ai" must not match inside "mail" or "detail"
    j = job(title="Retail detail mail clerk", description="paperwork")
    _, dropped = filters.apply([j], cfg.filters)
    assert dropped

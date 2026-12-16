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


def test_remote_inside_one_other_country_is_dropped(cfg):
    # Real case, 16 Dec 2026: ElevenLabs "remote" roles that "can be executed in any location
    # in Poland" were flagged remote=True with location "Poland" and reached the picks.
    kept, dropped = filters.apply([job(location="Poland", remote=True)], cfg.filters)
    assert kept == [] and "Poland" in next(iter(dropped.values()))


def test_remote_with_an_allowed_or_missing_location_passes(cfg):
    jobs = [
        job(title="AI Engineer A", location="Remote", remote=True),
        job(title="AI Engineer B", location="REMOTE (US or anywhere)", remote=True),
        job(title="AI Engineer C", location="", remote=True),
    ]
    kept, _ = filters.apply(jobs, cfg.filters)
    assert len(kept) == 3


def test_board_roles_are_not_dropped_for_an_old_posting_date(cfg):
    # Real case: Enterpret's ML Intern (Bengaluru) was posted in May and still open in
    # December. A Greenhouse/Lever/Ashby board only lists open roles, so its date is no age.
    old = datetime.now(UTC) - timedelta(days=200)
    kept, _ = filters.apply([job(source="greenhouse", posted_at=old)], cfg.filters)
    assert len(kept) == 1


def test_old_hn_posts_are_still_dropped(cfg):
    old = datetime.now(UTC) - timedelta(days=30)
    kept, dropped = filters.apply([job(source="hn", posted_at=old)], cfg.filters)
    assert kept == [] and "older" in next(iter(dropped.values()))


def test_junior_roles_are_scored_first():
    now = datetime.now(UTC)
    jobs = [
        job(title="AI Engineer", posted_at=now),
        job(title="Machine Learning Intern", posted_at=now - timedelta(days=200)),
        job(title="Backend Engineer", posted_at=now - timedelta(days=1)),
        job(title="New Grad Software Engineer", posted_at=now - timedelta(days=3)),
    ]
    order = [j.title for j in filters.scoring_order(jobs)]
    assert order == [
        "New Grad Software Engineer",  # junior, newer
        "Machine Learning Intern",  # junior, older
        "AI Engineer",
        "Backend Engineer",
    ]

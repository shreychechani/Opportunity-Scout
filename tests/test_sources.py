from conftest import load

from scout.sources import ashby, detect_board, greenhouse, hn, html_to_text, lever


def test_greenhouse_parse():
    jobs = greenhouse.parse(load("greenhouse.json"), "Acme")
    assert [j.title for j in jobs] == ["AI Engineer Intern", "Senior Staff Engineer"]
    # The watchlist name wins over the board's `company_name` ("Acme AI"): pick cooldowns,
    # the critic's company check and cross-source dedupe all match on this name.
    assert jobs[0].company == "Acme"
    assert greenhouse.parse(load("greenhouse.json"), "")[0].company == "Acme AI"  # fallback
    assert "LLM agents" in jobs[0].description and "<" not in jobs[0].description
    assert jobs[0].posted_at is not None and jobs[1].remote


def test_lever_parse():
    jobs = lever.parse(load("lever.json"), "BetaCo")
    assert jobs[0].remote and jobs[0].location == "India"
    assert jobs[0].posted_at.year == 2025 or jobs[0].posted_at.year == 2026


def test_ashby_parse_skips_unlisted():
    jobs = ashby.parse(load("ashby.json"), "GammaCo")
    assert [j.title for j in jobs] == ["Software Engineer, AI Platform"]
    assert jobs[0].posted_at.tzinfo is not None


def test_hn_parse():
    assert hn.latest_thread_id(load("hn_search.json")) == 999
    jobs = hn.parse_thread(load("hn_item.json"))
    assert len(jobs) == 1
    assert (jobs[0].company, jobs[0].title, jobs[0].remote) == ("DeltaLabs", "AI Engineer", True)


def test_detect_board():
    assert detect_board("https://job-boards.greenhouse.io/acmeai") == ("greenhouse", "acmeai")
    assert detect_board("https://boards.greenhouse.io/acmeai/jobs/1") == ("greenhouse", "acmeai")
    assert detect_board("https://jobs.lever.co/betaco/abc") == ("lever", "betaco")
    assert detect_board("https://jobs.ashbyhq.com/gammaco") == ("ashby", "gammaco")
    assert detect_board("https://www.linkedin.com/jobs/view/1") is None


def test_html_to_text():
    assert html_to_text("&lt;p&gt;a&lt;/p&gt;&lt;p&gt;b&lt;/p&gt;") == "a\nb"


# ---- Real responses saved from live boards on 12 Dec 2026 (see tests/fixtures/*_live.json) --


def _looks_complete(jobs, n):
    assert len(jobs) == n
    for j in jobs:
        assert j.title and j.url.startswith("https://") and j.location and j.posted_at
        assert (
            len(j.description) > 200 and "<p>" not in j.description and "&lt;" not in j.description
        )


def test_greenhouse_parse_live_response():
    jobs = greenhouse.parse(load("greenhouse_live.json"), "Prodigal")
    _looks_complete(jobs, 8)
    assert {j.company for j in jobs} == {"Prodigal"}


def test_lever_parse_live_response_keeps_requirement_lists():
    data = load("lever_live.json")
    jobs = lever.parse(data, "Turgon AI")
    _looks_complete(jobs, 8)
    # Lever keeps Requirements/Responsibilities in `lists`; they must reach the scorer.
    for raw, job in zip(data, jobs, strict=True):
        for section in raw.get("lists") or []:
            assert section["text"].strip() in job.description
            first_item = html_to_text(section["content"]).splitlines()[0]
            assert first_item in job.description


def test_ashby_parse_live_response():
    jobs = ashby.parse(load("ashby_live.json"), "Metaforms")
    _looks_complete(jobs, 4)


def test_lever_falls_back_to_html_when_plain_text_is_empty():
    # Seen live (Mindtickle, 12 Dec 2026): descriptionPlain "" but description holds HTML.
    job = {
        "text": "SDE-III",
        "hostedUrl": "https://jobs.lever.co/x/1",
        "descriptionPlain": "",
        "description": "<div><b>About the role</b></div><ul><li>Build LLM tools</li></ul>",
    }
    desc = lever.parse([job], "Mindtickle")[0].description
    assert "About the role" in desc and "Build LLM tools" in desc and "<" not in desc

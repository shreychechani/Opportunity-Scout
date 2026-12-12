"""Validated watchlist: `watch add` checks the board before saving; `watch check` and
`watch remove` keep the list honest. All offline: the network is faked."""

from dataclasses import replace

import httpx
import pytest
from conftest import load
from typer.testing import CliRunner

from scout import cli
from scout.sources import BoardCheck, ashby, check_board, greenhouse, lever, summarize_board

HEADER = "company,ats,token,notes\n# a comment line that must survive edits\n"


# ---- summarize_board: pure -------------------------------------------------------------


def test_summarize_shows_count_samples_and_name():
    jobs = greenhouse.parse(load("greenhouse.json"), "Acme")
    chk = summarize_board("greenhouse", "acmeai", jobs, name="Acme AI")
    assert (chk.count, chk.name, chk.problem) == (2, "Acme AI", "")
    assert chk.samples == [
        "AI Engineer Intern [Bengaluru, India]",
        "Senior Staff Engineer [Remote]",
    ]


def test_summarize_caps_samples_at_three_and_flags_empty_boards():
    jobs = lever.parse(load("lever.json"), "BetaCo") * 2  # 4 jobs
    assert len(summarize_board("lever", "betaco", jobs).samples) == 3
    assert summarize_board("ashby", "x", ashby.parse({"jobs": []}, "X")).problem == "no open jobs"


# ---- check_board: network mapped to plain-language problems ---------------------------


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_check_board_maps_404_to_not_found():
    chk = check_board(_client(lambda req: httpx.Response(404)), "lever", "nosuchboard")
    assert chk.problem == "board not found (404)" and chk.count == 0


def test_check_board_reads_greenhouse_board_name():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/jobs"):
            return httpx.Response(200, json=load("greenhouse.json"))
        return httpx.Response(200, json={"name": "Acme AI", "content": "<p>hi</p>"})

    chk = check_board(_client(handler), "greenhouse", "acmeai")
    assert (chk.name, chk.count, chk.problem) == ("Acme AI", 2, "")


def test_check_board_reports_network_errors():
    def handler(req):
        raise httpx.ConnectError("down")

    chk = check_board(_client(handler), "ashby", "gammaco")
    assert chk.problem == "could not reach board: ConnectError"


# ---- CLI: watch add / check / remove ---------------------------------------------------


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "config.yaml").write_text("timezone: Asia/Kolkata\n")
    (tmp_path / "data" / "watchlist.csv").write_text(HEADER)
    monkeypatch.setenv("SCOUT_HOME", str(tmp_path))
    return tmp_path / "data" / "watchlist.csv"


def fake_boards(monkeypatch, results: dict[str, BoardCheck]):
    monkeypatch.setattr(cli, "check_board", lambda c, ats, token: results[token])


def ok(ats="ashby", token="gammaco", count=5, name=""):
    return BoardCheck(ats, token, name, count, ["Software Engineer [Pune]"], "")


def bad(problem, ats="greenhouse", token="nurix"):
    return BoardCheck(ats, token, "", 0, [], problem)


runner = CliRunner()


def test_add_refuses_missing_board(home, monkeypatch):
    fake_boards(monkeypatch, {"nurix": bad("board not found (404)")})
    r = runner.invoke(cli.app, ["watch", "add", "https://job-boards.greenhouse.io/nurix"])
    assert r.exit_code == 1 and "board not found" in r.output
    assert home.read_text() == HEADER


def test_add_refuses_empty_board(home, monkeypatch):
    fake_boards(monkeypatch, {"nurix": bad("no open jobs")})
    r = runner.invoke(cli.app, ["watch", "add", "https://job-boards.greenhouse.io/nurix", "--yes"])
    assert r.exit_code == 1 and home.read_text() == HEADER


def test_add_asks_before_saving(home, monkeypatch):
    fake_boards(monkeypatch, {"gammaco": ok()})
    url = "https://jobs.ashbyhq.com/gammaco"
    r = runner.invoke(cli.app, ["watch", "add", url, "--company", "Gamma"], input="n\n")
    assert "5 open jobs" in r.output and "Software Engineer [Pune]" in r.output
    assert home.read_text() == HEADER
    runner.invoke(cli.app, ["watch", "add", url, "--company", "Gamma"], input="y\n")
    assert home.read_text().endswith("Gamma,ashby,gammaco,\n")


def test_add_yes_skips_the_prompt(home, monkeypatch):
    fake_boards(monkeypatch, {"gammaco": ok()})
    r = runner.invoke(cli.app, ["watch", "add", "https://jobs.ashbyhq.com/gammaco", "--yes"])
    assert r.exit_code == 0 and "gammaco,ashby,gammaco" in home.read_text()


def test_add_saves_tags_in_notes_and_list_shows_them(home, monkeypatch):
    fake_boards(monkeypatch, {"gammaco": ok()})
    url = "https://jobs.ashbyhq.com/gammaco"
    runner.invoke(
        cli.app, ["watch", "add", url, "--company", "Gamma", "--notes", "yc, S23", "--yes"]
    )
    assert home.read_text().endswith('Gamma,ashby,gammaco,"yc, S23"\n')  # comma safely quoted
    assert "yc, S23" in runner.invoke(cli.app, ["watch", "list"]).output


def test_check_reports_every_row_and_fails_on_missing_boards(home, monkeypatch):
    home.write_text(
        HEADER + "Gamma,ashby,gammaco,\nAcme,greenhouse,acme,\nNurix,greenhouse,nurix,\n"
    )
    fake_boards(
        monkeypatch,
        {
            "gammaco": ok(),
            "acme": replace(
                ok("greenhouse", "acme", count=0, name="Acme AI"), problem="no open jobs"
            ),
            "nurix": bad("board not found (404)"),
        },
    )
    r = runner.invoke(cli.app, ["watch", "check"])
    lines = [ln for ln in r.output.splitlines() if ln[:4] in ("OK  ", "WARN", "FAIL")]
    assert [ln[:4] for ln in lines] == ["OK  ", "WARN", "FAIL"]
    assert "Acme AI" in r.output and r.exit_code == 1


def test_remove_deletes_only_that_row(home, monkeypatch):
    home.write_text(HEADER + "Gamma,ashby,gammaco,\nNurix,greenhouse,nurix,\n")
    r = runner.invoke(cli.app, ["watch", "remove", "nurix"])
    assert r.exit_code == 0
    assert home.read_text() == HEADER + "Gamma,ashby,gammaco,\n"
    assert runner.invoke(cli.app, ["watch", "remove", "nope"]).exit_code == 1

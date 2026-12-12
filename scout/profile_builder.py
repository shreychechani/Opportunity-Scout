"""Build a first draft of profile.yaml from a resume PDF and public GitHub repos.

The output is a draft: read it, fix it and add numbers to each `proof` line by hand. The
quality of every message Scout writes depends on this file.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from scout.llm import LLM
from scout.models import Evidence, Profile

GITHUB = "https://api.github.com/users/{user}/repos?per_page=100&sort=updated"


def resume_text(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def github_repos(user: str, token: str = "") -> list[dict]:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = httpx.get(GITHUB.format(user=user), headers=headers, timeout=20)
    r.raise_for_status()
    repos = [x for x in r.json() if not x.get("fork")]
    return sorted(
        repos, key=lambda x: (x.get("stargazers_count", 0), x.get("pushed_at", "")), reverse=True
    )


def repos_as_evidence(repos: list[dict], start: int = 1, limit: int = 6) -> list[Evidence]:
    out = []
    for i, r in enumerate(repos[:limit], start):
        out.append(
            Evidence(
                id=f"ev{i}",
                title=r.get("name", ""),
                proof=(r.get("description") or "TODO: one checkable line, with a number").strip(),
                link=r.get("html_url", ""),
                skills=[s for s in [r.get("language")] + (r.get("topics") or [])[:3] if s],
            )
        )
    return out


PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "skills": {"type": "array", "items": {"type": "string"}},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "proof": {"type": "string"},
                    "link": {"type": "string"},
                    "skills": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "title", "proof"],
            },
        },
    },
    "required": ["headline", "skills", "evidence"],
}


def build(
    base: Profile,
    llm: LLM,
    model: str,
    resume: Path | None,
    github_user: str,
    github_token: str = "",
) -> Profile:
    from scout.steps import prompt_file

    repos = github_repos(github_user, github_token) if github_user else []
    text = resume_text(resume) if resume else ""
    if text:
        repo_lines = "\n".join(
            f"- {r['name']}: {r.get('description') or ''} ({r['html_url']})" for r in repos[:15]
        )
        data, _ = llm.json(
            model=model,
            system=prompt_file("profile"),
            prompt=f"RESUME\n{text[:12000]}\n\nGITHUB REPOS\n{repo_lines}",
            schema=PROFILE_SCHEMA,
            tool_name="profile",
        )
        evidence = [Evidence.model_validate(e) for e in data.get("evidence", [])]
        if evidence:
            return base.model_copy(
                update={
                    "headline": data.get("headline") or base.headline,
                    "skills": data.get("skills") or base.skills,
                    "evidence": evidence,
                }
            )
    # No resume or no model output: fall back to repos only.
    return base.model_copy(update={"evidence": base.evidence or repos_as_evidence(repos)})

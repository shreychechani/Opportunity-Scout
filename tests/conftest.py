import json
from pathlib import Path

import pytest

from scout.config import Config
from scout.models import Evidence, Profile

FIX = Path(__file__).parent / "fixtures"


def load(name: str):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def profile() -> Profile:
    return Profile(
        name="Test Student",
        skills=["Python", "LLMs", "RAG"],
        evidence=[
            Evidence(id="ev1", title="RAG cost optimisation", proof="Cut cost per query 40%"),
            Evidence(id="ev2", title="Ravel code graph tool", proof="Graphs 50k-line repos"),
        ],
    )


@pytest.fixture
def cfg() -> Config:
    c = Config()
    c.filters.include_keywords = ["ai", "ml", "llm", "python", "software"]
    c.filters.exclude_keywords = ["senior", "staff", "10+ years"]
    c.filters.locations_allow = ["india", "bengaluru", "pune", "remote"]
    return c

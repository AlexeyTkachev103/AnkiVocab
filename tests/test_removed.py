"""Regression guard: the Obsidian integration must stay gone."""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("module", ["awt.obsidian", "awt.jobs"])
def test_module_is_gone(module):
    assert importlib.util.find_spec(module) is None


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/words"),
        ("post", "/api/delete_word"),
        ("post", "/api/push_all"),
        ("get", "/api/jobs/abc123"),
    ],
)
def test_removed_endpoints_404(client, method, path):
    assert getattr(client, method)(path).status_code == 404


def test_no_obsidian_references_in_source():
    tracked = [
        *(REPO_ROOT / "awt").rglob("*.py"),
        *(REPO_ROOT / "awt" / "templates").rglob("*.html"),
        *(REPO_ROOT / "awt" / "static").rglob("*.js"),
        *(REPO_ROOT / "awt" / "static").rglob("*.css"),
        REPO_ROOT / "README.md",
    ]
    offenders = [
        p.relative_to(REPO_ROOT)
        for p in tracked
        if p.is_file() and "obsidian" in p.read_text(encoding="utf-8").lower()
    ]
    assert offenders == []

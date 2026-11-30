"""The resource gds2palace://agents-guide: AGENTS.md of the installed gds2palace, without network."""

import os
import urllib.request

import pytest

import gds2palace
from gds2palace import utilities
from gds2palace_mcp import server


def test_agents_guide_comes_from_the_installed_gds2palace(monkeypatch):
    clone = os.path.join(os.path.dirname(gds2palace.__file__), "..", "..", "AGENTS.md")
    if not hasattr(utilities, "get_agents_guide_path") and not os.path.isfile(clone):
        pytest.skip("gds2palace before 0.13.1, installed without the repository: the guide comes from GitHub")

    def offline(*args, **kwargs):
        raise OSError("no network in this test")
    monkeypatch.setattr(urllib.request, "urlopen", offline)
    text = server._agents_guide()
    assert "# AGENTS.md: helping users with gds2palace" in text[:600]

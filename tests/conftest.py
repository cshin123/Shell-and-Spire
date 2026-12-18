"""Runs before any test module is imported: keep tests away from real saves and devices."""
import os
import tempfile

os.environ["SHELL_SPIRE_HOME"] = tempfile.mkdtemp(prefix="ss_test_")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def app_content():
    from pathlib import Path

    from game.learning.content import load_content
    return load_content(Path(__file__).resolve().parent.parent / "content")

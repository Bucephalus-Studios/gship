"""
Set-up every test shares. Each test runs in its own temporary folder, with gship's environment variables
cleared and uploadTools.toml pointed into that folder, so no test reads this computer's real settings or
runs its real store tools.
"""

import os
from pathlib import Path

import pytest

from gship.config import CONFIG_NAME
from gship.manifest import write_manifest
from helpers import FakeTools


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("GSHIP_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GSHIP_UPLOAD_TOOLS", str(tmp_path / "uploadTools.toml"))
    # Tools on this computer's PATH (e.g. a real butler) must never be found
    monkeypatch.setattr("gship.tools.shutil.which", lambda name: None)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def upload_tools(tmp_path):
    """Writes uploadTools.toml (the one GSHIP_UPLOAD_TOOLS points at) and returns its path."""
    def write(text: str) -> Path:
        path = tmp_path / "uploadTools.toml"
        path.write_text(text, encoding="utf-8")
        return path
    return write


@pytest.fixture
def fake_tools(tmp_path, monkeypatch) -> FakeTools:
    """Every store's tool, faked, succeeding, and found by gship."""
    tools = FakeTools(tmp_path / "tools", monkeypatch)
    for name in ("steamcmd", "butler", "pipeline_builder", "gjpush"):
        tools.install(name)
    return tools


@pytest.fixture
def make_game(tmp_path):
    """
    Makes a game: a repo folder with a build per platform, the build manifest the game's build would have
    written, and a gship-config.toml with the given text. Returns the game's folder.
    """
    def make(config: str, platforms=("windows", "linux"), version="1.2.0", stage="Demo") -> Path:
        root = tmp_path / "MyGame"
        (root / ".git").mkdir(parents=True, exist_ok=True)  # where the search for the config stops
        builds = {}
        for platform in platforms:
            build = root / "export" / platform
            (build / "data").mkdir(parents=True, exist_ok=True)
            (build / "mygame").write_text("the game", encoding="utf-8")
            (build / "data" / "level1.dat").write_text("a level", encoding="utf-8")
            builds[platform] = build
        (root / CONFIG_NAME).write_text(config, encoding="utf-8")
        write_manifest(root / "release" / "build-manifest.json", version, builds, stage=stage, commit="abc1234")
        return root
    return make

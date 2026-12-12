"""The `gship` command, run as a user would: init, upload-tools, manifest, and ship."""

import json

import pytest

from gship.cli import main
from gship.config import CONFIG_NAME, load_config, read_upload_tools
from gship.stores import STORES
from helpers import GAME, ITCH, STEAM


def answer(monkeypatch, reply: str) -> None:
    """Answers gship's "Ship to ...? (y/N)" question."""
    monkeypatch.setattr("builtins.input", lambda question: reply)


def fails(argv: list[str]) -> None:
    """Runs gship, expecting it to stop with an error."""
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 1


# ── gship init / upload-tools ─────────────────────────────────────────────────

def test_init_makes_a_config_that_loads(tmp_path, capsys):
    main(["init"])
    config = load_config(tmp_path / CONFIG_NAME, STORES)
    assert set(config.stores) == set(STORES)  # the template shows every store
    assert "Made" in capsys.readouterr().out


def test_init_never_overwrites(tmp_path, capsys):
    (tmp_path / CONFIG_NAME).write_text("mine", encoding="utf-8")
    fails(["init"])
    assert "already exists" in capsys.readouterr().err
    assert (tmp_path / CONFIG_NAME).read_text(encoding="utf-8") == "mine"


def test_upload_tools_makes_its_file_and_lists_the_tools(tmp_path, capsys):
    main(["upload-tools"])
    path = tmp_path / "uploadTools.toml"
    assert read_upload_tools(path, STORES) == {key: {} for key in STORES}  # every setting commented out
    output = capsys.readouterr().out
    assert f"Made {path}" in output
    for store in STORES.values():
        assert f"{store.title} ({store.tool}):" in output


# ── gship manifest ────────────────────────────────────────────────────────────

def test_manifest_is_written_where_the_config_says(make_game, monkeypatch):
    root = make_game(GAME)
    monkeypatch.chdir(root / "export")  # anywhere inside the game
    main(["manifest", "--build", "linux=linux", "--version", "2.0.0", "--stage", "Beta", "--commit", "def5678"])
    data = json.loads((root / "release" / "build-manifest.json").read_text(encoding="utf-8"))
    assert (data["version"], data["stage"], data["commit"]) == ("2.0.0", "Beta", "def5678")
    assert data["builds"] == {"linux": "../export/linux"}


def test_manifest_version_from_a_project_file(make_game, monkeypatch):
    root = make_game(GAME)
    monkeypatch.chdir(root)
    (root / "project.godot").write_text('config/version="3.1.4"\n', encoding="utf-8")
    main(["manifest", "--build", "linux=export/linux", "--version-file", "project.godot",
          "--version-pattern", 'config/version="(.*)"', "--commit", "def5678"])
    assert json.loads((root / "release" / "build-manifest.json").read_text(encoding="utf-8"))["version"] == "3.1.4"


@pytest.mark.parametrize("arguments, problem", [
    (["--build", "linux", "--version", "1.0.0"], "should be PLATFORM=FOLDER"),
    (["--build", "linux=export/linux", "--version-file", "project.godot"], "needs --version-pattern"),
])
def test_manifest_problems(make_game, monkeypatch, capsys, arguments, problem):
    monkeypatch.chdir(make_game(GAME))
    fails(["manifest", *arguments])
    assert problem in capsys.readouterr().err


# ── gship ship ────────────────────────────────────────────────────────────────

def test_ship_to_every_store(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    answer(monkeypatch, "y")
    main(["ship"])
    assert len(fake_tools.calls("steamcmd")) == 1
    assert len(fake_tools.calls("butler")) == 2
    output = capsys.readouterr().out
    assert "Shipping MyGame Demo 1.2.0 (windows, linux)" in output
    assert "Steam: shipped" in output and "itch.io: shipped" in output


def test_ship_uploads_nothing_unless_told_yes(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    answer(monkeypatch, "")  # just pressing Enter is "no"
    main(["ship"])
    assert fake_tools.calls() == []
    assert "Cancelled." in capsys.readouterr().out


def test_one_store_failing_doesnt_stop_the_others(make_game, fake_tools, monkeypatch, capsys):
    fake_tools.install("butler", fail=True)
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    answer(monkeypatch, "y")
    fails(["ship"])
    assert len(fake_tools.calls("steamcmd")) == 1
    output = capsys.readouterr().out
    assert "Steam: shipped" in output and "itch.io: FAILED" in output


def test_a_store_that_cant_ship_is_left_out(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.delenv("GSHIP_STEAMCMD")  # Steam's tool isn't installed
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    answer(monkeypatch, "y")
    fails(["ship"])
    assert fake_tools.calls("steamcmd") == []
    assert len(fake_tools.calls("butler")) == 2
    output = capsys.readouterr().out
    assert "Steam: CAN'T SHIP - steamcmd" in output
    assert "itch.io: shipped" in output and "Steam: not shipped" in output


def test_ship_only_some_stores_and_platforms(make_game, fake_tools, monkeypatch):
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    answer(monkeypatch, "y")
    main(["ship", "--stores", "itch", "--platforms", "linux"])
    assert fake_tools.calls("steamcmd") == []
    assert [call["args"][2] for call in fake_tools.calls("butler")] == ["me/mygame:linux"]


@pytest.mark.parametrize("config, arguments, problem", [
    (GAME + ITCH, ["--platforms", "macos"], "has no macos build"),
    (GAME + ITCH + "[epic]\nid = 1\n", [], "Unknown store tables"),
    (GAME + ITCH, ["--stores", "steam"], r"has no [steam] table"),
    (GAME, [], "has no store tables"),
])
def test_ship_problems(make_game, fake_tools, monkeypatch, capsys, config, arguments, problem):
    monkeypatch.chdir(make_game(config))
    fails(["ship", *arguments])
    assert problem in capsys.readouterr().err
    assert fake_tools.calls() == []


def test_nothing_to_ship(make_game, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + STEAM))  # and no steamcmd
    fails(["ship"])
    assert "Nothing to ship" in capsys.readouterr().err

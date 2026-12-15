"""The `gship` command, run as a user would: init, setup-tools, manifest, and ship."""

import json

import pytest

import gship.tools
from gship.cli import main
from gship.config import CONFIG_NAME, load_config, read_upload_tools
from gship.stores import STORES
from helpers import GAME, GAMEJOLT, GOG, ITCH, STEAM


def answer(monkeypatch, reply: str) -> None:
    """Answers gship's "Ship to ...? (y/N)" question."""
    monkeypatch.setattr("builtins.input", lambda question: reply)


def fails(argv: list[str]) -> None:
    """Runs gship, expecting it to stop with an error."""
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 1


# ── gship init / setup-tools ──────────────────────────────────────────────────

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
    main(["setup-tools"])
    path = tmp_path / "tools.toml"
    assert read_upload_tools(path, STORES) == {key: {} for key in STORES}  # every setting commented out
    output = capsys.readouterr().out
    assert f"Made your tools file: {path}" in output
    assert "shared by all projects" in output
    for store in STORES.values():
        assert f"{store.title} ({store.tool}):" in output
    # One short line per tool it can't find
    assert "  itch.io (butler): not found - set [itch] butler or GSHIP_BUTLER, or put butler on your PATH\n" \
        in output


def test_setup_tools_again_shows_the_file_with_secrets_hidden(tmp_path, capsys):
    path = tmp_path / "tools.toml"
    mine = '[itch]\nbutler = "~/butler"\napi_key = "itch-secret"\n\n[gamejolt]\n  token=\'gj-secret\'\n'
    path.write_text(mine, encoding="utf-8")
    main(["setup-tools"])
    output = capsys.readouterr().out
    assert f"Your tools file is already set up at {path}" in output
    assert "Delete it to make a fresh one with `gship setup-tools`." in output
    assert 'butler = "~/butler"' in output
    assert 'api_key = "(hidden)"' in output and "token='(hidden)'" in output
    assert "itch-secret" not in output and "gj-secret" not in output
    assert path.read_text(encoding="utf-8") == mine  # left as it was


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
    (GAME + ITCH + "[epic]\nid = 1\n", [], "Unknown tables"),
    (GAME.replace('["mygame"]', '["MyGame.x86_64"]') + ITCH, [], "lists MyGame.x86_64 for linux, but there's no"),
    (GAME + ITCH, ["--stores", "steam"], r"has no [steam] table"),
    (GAME, [], "has no store tables"),
])
def test_ship_problems(make_game, fake_tools, monkeypatch, capsys, config, arguments, problem):
    monkeypatch.chdir(make_game(config))
    fails(["ship", *arguments])
    assert problem in capsys.readouterr().err
    assert fake_tools.calls() == []


def test_ctrl_c_mid_ship_still_sums_up(make_game, fake_tools, monkeypatch, capsys):
    """Ctrl-C while itch.io uploads: Steam's already shipped, itch.io's stopped, Game Jolt's never started."""
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH + GAMEJOLT))
    answer(monkeypatch, "y")
    run_tool = gship.tools.run_tool

    def ctrl_c_during_butler(command):
        if "push" in command.arguments:
            raise KeyboardInterrupt
        return run_tool(command)
    monkeypatch.setattr("gship.tools.run_tool", ctrl_c_during_butler)

    fails(["ship"])
    assert len(fake_tools.calls("steamcmd")) == 1
    assert fake_tools.calls("gjpush") == []
    summary = capsys.readouterr().out.split("Summary")[1]
    assert "Steam: shipped" in summary
    assert "itch.io: STOPPED (Ctrl-C)" in summary and "Check the store before shipping again" in summary
    assert "Game Jolt: not shipped (Ctrl-C)" in summary


def test_ctrl_c_at_the_question_cancels(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + ITCH))

    def ctrl_c(question):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", ctrl_c)
    with pytest.raises(SystemExit) as stopped:
        main(["ship"])
    assert stopped.value.code == 130
    assert "Cancelled." in capsys.readouterr().out
    assert fake_tools.calls() == []


def test_a_config_mistake_comes_before_a_missing_manifest(make_game, monkeypatch, capsys):
    root = make_game(GAME + '[itch]\nchannels = "linux"\n')
    (root / "release" / "build-manifest.json").unlink()  # not built yet
    monkeypatch.chdir(root)
    fails(["ship"])
    assert "[itch] channels" in capsys.readouterr().err


def test_nothing_to_ship(make_game, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + STEAM))  # and no steamcmd
    fails(["ship"])
    assert "Nothing to ship" in capsys.readouterr().err


def never_asked(monkeypatch) -> None:
    """Fails the test if gship asks anything."""
    def ask(question):
        raise AssertionError(f"gship asked: {question}")
    monkeypatch.setattr("builtins.input", ask)


def test_yes_ships_without_asking(make_game, fake_tools, monkeypatch):
    monkeypatch.chdir(make_game(GAME + ITCH))
    never_asked(monkeypatch)
    main(["ship", "-y"])
    assert len(fake_tools.calls("butler")) == 2


def test_with_no_one_to_answer_nothing_ships(make_game, fake_tools, monkeypatch, capsys):
    """E.g. in CI, where nobody can answer: gship stops, and says to pass --yes."""
    monkeypatch.chdir(make_game(GAME + ITCH))

    def no_one_there(question):
        raise EOFError
    monkeypatch.setattr("builtins.input", no_one_there)
    fails(["ship"])
    assert "--yes" in capsys.readouterr().err
    assert fake_tools.calls() == []


def test_short_flags(make_game, fake_tools, monkeypatch):
    root = make_game(GAME + STEAM + ITCH)
    config = root / "elsewhere.toml"
    config.write_text((root / CONFIG_NAME).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(root)
    main(["ship", "-c", str(config), "-s", "itch", "-p", "windows", "-y"])
    assert fake_tools.calls("steamcmd") == []
    assert [call["args"][2] for call in fake_tools.calls("butler")] == ["me/mygame:windows"]


def test_experimental_stores_say_so(make_game, fake_tools, monkeypatch, capsys):
    root = make_game(GAME + ITCH + GOG)
    (root / "gog").mkdir()
    (root / "gog" / "windows.json").write_text("{}", encoding="utf-8")
    monkeypatch.chdir(root)
    answer(monkeypatch, "n")
    main(["ship"])
    output = capsys.readouterr().out
    assert "GOG (experimental - never yet tested with a real upload):" in output
    assert "itch.io:" in output and "itch.io (experimental" not in output


# ── gship ship --dry-run ──────────────────────────────────────────────────────

def test_dry_run_runs_no_tool(make_game, fake_tools, monkeypatch, upload_tools, capsys):
    upload_tools('[itch]\napi_key = "secret-key-123"\n')
    root = make_game(GAME + STEAM + ITCH)
    monkeypatch.chdir(root)
    never_asked(monkeypatch)

    def run_tool(command):
        raise AssertionError(f"a dry run ran {command.describe()}")
    monkeypatch.setattr("gship.tools.run_tool", run_tool)

    main(["ship", "--dry-run"])
    assert fake_tools.calls() == []
    output = capsys.readouterr().out
    assert "DRY RUN - nothing will be uploaded" in output
    assert output.count("Would run:") == 3  # steamcmd once, butler for each platform
    assert "+run_app_build" in output and "me/mygame:linux" in output
    assert "with BUTLER_API_KEY set in its environment (not shown)" in output
    assert "secret-key-123" not in output
    assert "Nothing was uploaded" in output

    # What would have been uploaded is all there, to look over
    work = root / "release" / "gship"
    assert sorted(path.name for path in (work / "zips").iterdir()) == \
        ["MyGame-Demo-1.2.0-Linux.zip", "MyGame-Demo-1.2.0-Windows.zip"]
    assert (work / "steam" / "app_build_1234560.vdf").is_file()


def test_dry_run_fails_when_a_store_cant_ship(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.delenv("GSHIP_STEAMCMD")
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    fails(["ship", "--dry-run"])
    assert fake_tools.calls() == []
    output = capsys.readouterr().out
    assert "Steam: CAN'T SHIP" in output and "Would run:" in output


# ── Bare `gship` ──────────────────────────────────────────────────────────────

def test_bare_gship_ships_inside_a_game(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + ITCH) / "export")
    answer(monkeypatch, "y")
    main([])
    assert len(fake_tools.calls("butler")) == 2


def test_bare_gship_takes_ships_options(make_game, fake_tools, monkeypatch):
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH))
    never_asked(monkeypatch)
    main(["-y", "-s", "itch", "-p", "windows"])
    assert fake_tools.calls("steamcmd") == []
    assert [call["args"][2] for call in fake_tools.calls("butler")] == ["me/mygame:windows"]


def test_help_shows_ships_options_and_each_commands_usage(capsys):
    """Plain `gship` takes ship's options, so its help has to say so."""
    with pytest.raises(SystemExit):
        main(["--help"])
    output = capsys.readouterr().out
    assert "gship [SHIP OPTIONS]" in output and "--dry-run" in output
    with pytest.raises(SystemExit):
        main(["ship", "--help"])
    assert capsys.readouterr().out.startswith("usage: gship ship [-h]")


def test_bare_gship_dry_run(make_game, fake_tools, monkeypatch, capsys):
    monkeypatch.chdir(make_game(GAME + ITCH))
    main(["--dry-run"])
    assert fake_tools.calls() == []
    assert "Dry run finished" in capsys.readouterr().out


def test_bare_gship_elsewhere_shows_help(fake_tools, monkeypatch, capsys):
    never_asked(monkeypatch)
    main([])
    assert fake_tools.calls() == []
    output = capsys.readouterr().out
    assert "usage: gship" in output and "gship init" in output


def test_output_no_longer_read_stops_quietly(monkeypatch):
    """E.g. `gship setup-tools | head`: no traceback, and stdout is sent nowhere so exiting can't fail."""
    def reader_went_away(args):
        raise BrokenPipeError

    class Stdout:
        def fileno(self):
            return 1
    redirected = []
    monkeypatch.setattr("gship.cli.setup_tools_command", reader_went_away)
    monkeypatch.setattr("sys.stdout", Stdout())
    monkeypatch.setattr("gship.cli.os.open", lambda path, flags: 99)
    monkeypatch.setattr("gship.cli.os.dup2", lambda source, target: redirected.append((source, target)))
    with pytest.raises(SystemExit) as stopped:
        main(["setup-tools"])
    assert stopped.value.code == 1
    assert redirected == [(99, 1)]


# ── [ship] defaults ───────────────────────────────────────────────────────────

def test_ship_defaults_choose_stores_and_platforms(make_game, fake_tools, monkeypatch, capsys):
    defaults = '[ship]\nstores = ["itch"]\nplatforms = ["linux"]\n'
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH + defaults))
    answer(monkeypatch, "y")
    main(["ship"])
    assert fake_tools.calls("steamcmd") == []
    assert [call["args"][2] for call in fake_tools.calls("butler")] == ["me/mygame:linux"]
    assert "stores itch and platforms linux: the defaults in [ship]" in capsys.readouterr().out


def test_flags_beat_the_ship_defaults(make_game, fake_tools, monkeypatch, capsys):
    defaults = '[ship]\nstores = ["itch"]\nplatforms = ["linux"]\n'
    monkeypatch.chdir(make_game(GAME + STEAM + ITCH + defaults))
    answer(monkeypatch, "y")
    main(["ship", "-s", "steam", "-p", "windows", "linux"])
    assert len(fake_tools.calls("steamcmd")) == 1
    assert fake_tools.calls("butler") == []
    assert "the defaults in [ship]" not in capsys.readouterr().out


@pytest.mark.parametrize("defaults, problem", [
    ('[ship]\nstores = ["steam"]\n', "lists steam, but the config has no [steam] table"),
    ('[ship]\nstores = "itch"\n', "should be a list"),
    ('[ship]\nplatforms = ["macos"]\n', "has no macos build"),
])
def test_ship_default_problems(make_game, fake_tools, monkeypatch, capsys, defaults, problem):
    monkeypatch.chdir(make_game(GAME + ITCH + defaults))
    fails(["ship"])
    assert problem in capsys.readouterr().err
    assert fake_tools.calls() == []

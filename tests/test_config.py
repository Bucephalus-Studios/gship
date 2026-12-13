"""Finding and reading the game's config, uploadTools.toml, and the game's override of it."""

from pathlib import Path

import pytest

from gship import ConfigError
from gship.config import (CONFIG_NAME, OVERRIDE_NAME, config_path, find_config, gship_home, load_config,
                          read_toml)
from gship.stores import STORES
from helpers import GAME, ITCH, STEAM


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ── Finding the game's config ─────────────────────────────────────────────────

def test_found_in_this_folder_or_any_above_it_in_the_repo(tmp_path):
    (tmp_path / "game" / ".git").mkdir(parents=True)
    config = write(tmp_path / "game" / CONFIG_NAME, GAME)
    (tmp_path / "game" / "src" / "ui").mkdir(parents=True)
    assert find_config(tmp_path / "game") == config
    assert find_config(tmp_path / "game" / "src" / "ui") == config


def test_never_found_above_the_repo_root(tmp_path):
    # Another game's config, in a folder above this repo, must never be used
    write(tmp_path / CONFIG_NAME, GAME)
    (tmp_path / "other-game" / ".git").mkdir(parents=True)
    assert find_config(tmp_path / "other-game") is None


def test_found_above_when_not_in_a_repo(tmp_path):
    config = write(tmp_path / CONFIG_NAME, GAME)
    (tmp_path / "scripts").mkdir()
    assert find_config(tmp_path / "scripts") == config


def test_config_path_order(tmp_path, monkeypatch):
    found = write(tmp_path / CONFIG_NAME, GAME)
    assert config_path(None) == found.resolve()
    monkeypatch.setenv("GSHIP_CONFIG", "from-env.toml")
    assert config_path(None) == Path("from-env.toml")
    assert config_path(Path("given.toml")) == Path("given.toml")


def test_config_path_when_there_is_none(tmp_path):
    (tmp_path / ".git").mkdir()
    with pytest.raises(ConfigError, match="gship init"):
        config_path(None)


# ── Reading it ────────────────────────────────────────────────────────────────

def test_load(tmp_path):
    config = load_config(write(tmp_path / CONFIG_NAME, GAME + STEAM + ITCH), STORES)
    assert config.game_name == "MyGame"
    assert config.manifest_path == (tmp_path / "release" / "build-manifest.json").resolve()
    assert config.work_dir == config.manifest_path.parent / "gship"  # beside the manifest by default
    assert config.executables == {"linux": ["mygame"]}
    assert config.store("steam")["app_id"] == "1234560"
    assert config.store("gog") == {}


def test_work_dir_can_be_set(tmp_path):
    text = GAME.replace('[game]\n', '[game]\nwork_dir = "out/gship"\n')
    assert load_config(write(tmp_path / CONFIG_NAME, text), STORES).work_dir == (tmp_path / "out" / "gship").resolve()


@pytest.mark.parametrize("text, problem", [
    ('[game]\nmanifest = "m.json"\n', r"\[game\] name isn't set"),
    ('[game]\nname = "MyGame"\n', r"\[game\] manifest isn't set"),
    ("[game\nname = ", "isn't valid TOML"),
])
def test_load_problems(tmp_path, text, problem):
    with pytest.raises(ConfigError, match=problem):
        load_config(write(tmp_path / CONFIG_NAME, text), STORES)


def test_load_a_missing_config(tmp_path):
    with pytest.raises(ConfigError, match="gship init"):
        load_config(tmp_path / CONFIG_NAME, STORES)
    with pytest.raises(ConfigError, match="No file"):
        read_toml(tmp_path / "missing.toml")


# ── Checking it ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, problem", [
    # Each says what the setting should be, and shows one written right
    (GAME + '[steam]\ndepots = "1234561"\n',
     r"\[steam\] depots .* should be a table with an id for each platform, e\.g\. depots = \{ windows"),
    (GAME + '[itch]\nchannels = "linux"\n', r"\[itch\] channels .* should be a table with text for each"),
    (GAME + "[itch]\nzip = \"yes\"\n", r"\[itch\] zip .* should be true or false"),
    (GAME + "[steam]\nexclude = \"*.pdb\"\n", r"\[steam\] exclude .* should be a list of text"),
    (GAME + "[steam]\napp_id = true\n", r"\[steam\] app_id .* should be an id"),
    (GAME.replace('name = "MyGame"', "name = 5"), r"\[game\] name .* should be text in quotes"),
    (GAME.replace('{ linux = ["mygame"] }', '["mygame"]'), r"\[game\] executables .* should be a table"),
    ('name = "MyGame"\n' + GAME, r"name in .* should be under a table"),
    (GAME + '[stean]\napp_id = "1"\n', r"Unknown tables in .*: \[stean\]\. gship knows: \[game\], \[ship\], \[steam\]"),
])
def test_config_mistakes(tmp_path, text, problem):
    with pytest.raises(ConfigError, match=problem):
        load_config(write(tmp_path / CONFIG_NAME, text), STORES)


def test_ids_may_be_numbers(tmp_path):
    text = GAME + "[steam]\napp_id = 1234560\nuser = \"me\"\ndepots = { windows = 1234561 }\n"
    assert load_config(write(tmp_path / CONFIG_NAME, text), STORES).store("steam")["app_id"] == 1234560


def test_unknown_settings_are_warned_about(tmp_path, capsys):
    text = GAME.replace("[game]\n", '[game]\nnmae = "x"\n') + STEAM + 'exlude = ["*.log"]\n'
    load_config(write(tmp_path / CONFIG_NAME, text), STORES)
    warnings = capsys.readouterr().err
    assert "sets [game] nmae, which gship doesn't use - is it misspelled?" in warnings
    assert "sets [steam] exlude" in warnings and "[steam] settings: app_id, user, depots, exclude" in warnings


def test_known_settings_raise_no_warnings(tmp_path, capsys):
    load_config(write(tmp_path / CONFIG_NAME, GAME + STEAM + ITCH + '[ship]\nstores = ["itch"]\n'), STORES)
    assert capsys.readouterr().err == ""


def test_executables_are_written_as_in_the_zip(tmp_path):
    text = GAME.replace('["mygame"]', r'["./mygame", "bin\\tool.sh", "launch.sh"]')
    config = load_config(write(tmp_path / CONFIG_NAME, text), STORES)
    assert config.executables == {"linux": ["mygame", "bin/tool.sh", "launch.sh"]}


# ── uploadTools.toml and the game's override of it ────────────────────────────

def test_upload_tool_settings_join_the_store_settings(tmp_path, upload_tools):
    upload_tools('[itch]\nbutler = "programs/butler.exe"\napi_key = "machine-key"\n')
    config = load_config(write(tmp_path / "game" / CONFIG_NAME, GAME + ITCH), STORES)
    itch = config.store("itch")
    assert itch["project"] == "me/mygame"
    assert itch["api_key"] == "machine-key"
    # A relative tool path is relative to uploadTools.toml, wherever gship is run from
    assert itch["butler"] == str((tmp_path / "programs" / "butler.exe").resolve())


def test_the_override_beats_upload_tools(tmp_path, upload_tools):
    upload_tools('[itch]\nbutler = "machine/butler"\napi_key = "machine-key"\n')
    game = tmp_path / "game"
    write(game / OVERRIDE_NAME, '[itch]\napi_key = "this-game-key"\n')
    itch = load_config(write(game / CONFIG_NAME, GAME + ITCH), STORES).store("itch")
    assert itch["api_key"] == "this-game-key"
    assert itch["butler"] == str((tmp_path / "machine" / "butler").resolve())


def test_an_upload_tool_setting_in_the_game_config_is_refused(tmp_path):
    text = GAME + ITCH + 'api_key = "oops"\n'
    with pytest.raises(ConfigError, match=r"\[itch\] api_key .* upload tool setting, which must never be committed"):
        load_config(write(tmp_path / CONFIG_NAME, text), STORES)


@pytest.mark.parametrize("text, problem", [
    ('[steam]\napp_id = "1"\n', r"sets \[steam\] app_id, which belongs in the game's"),
    ('[epic]\nsdk = "x"\n', r"has \[epic\], but it only holds upload tool settings"),
    ("[itch]\nbutler = 5\n", "should be a path in quotes"),
    ("[itch]\napi_key = 5\n", "should be text in quotes"),
])
def test_upload_tools_problems(tmp_path, upload_tools, text, problem):
    upload_tools(text)
    with pytest.raises(ConfigError, match=problem):
        load_config(write(tmp_path / CONFIG_NAME, GAME), STORES)


# ── Where uploadTools.toml lives ──────────────────────────────────────────────

def test_gship_home(monkeypatch, tmp_path):
    monkeypatch.setattr("gship.config.sys.platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert gship_home() == tmp_path / "Roaming" / "gship"

    monkeypatch.setattr("gship.config.sys.platform", "darwin")
    assert gship_home() == Path.home() / "Library" / "Application Support" / "gship"

    monkeypatch.setattr("gship.config.sys.platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert gship_home() == tmp_path / "xdg" / "gship"
    monkeypatch.delenv("XDG_CONFIG_HOME")
    assert gship_home() == Path.home() / ".config" / "gship"

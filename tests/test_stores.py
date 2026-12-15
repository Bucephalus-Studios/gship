"""
Each store: what its plan says, the checks it makes before anything is uploaded, and exactly how it runs its
upload tool (a fake one here, which uploads nothing).
"""

import re

import pytest

from gship import ShipError
from gship.stores.gamejolt import GameJolt
from gship.stores.gog import Gog
from gship.stores.itch import Itch
from gship.stores.steam import Steam, vdf_string
from helpers import GAME, GAMEJOLT, GOG, ITCH, STEAM, ship_context


# ── Steam ─────────────────────────────────────────────────────────────────────

def test_steam_plan(make_game, fake_tools):
    lines = Steam().prepare(ship_context(make_game(GAME + STEAM)))
    assert "  Build label : MyGame Demo 1.2.0" in lines
    assert "  Depot 1234561 <- windows" in lines
    assert "  Depot 1234562 <- linux" in lines


def test_steam_refuses_a_build_missing_a_platform(make_game, fake_tools):
    root = make_game(GAME + STEAM, platforms=("linux",))
    with pytest.raises(ShipError, match="no windows.*--allow-partial"):
        Steam().prepare(ship_context(root))
    # ...or shipping only some of the manifest's platforms
    with pytest.raises(ShipError, match="no windows"):
        Steam().prepare(ship_context(make_game(GAME + STEAM), platforms=("linux",)))


def test_steam_partial_build_when_allowed(make_game, fake_tools):
    lines = Steam().prepare(ship_context(make_game(GAME + STEAM, platforms=("linux",)), allow_partial=True))
    assert "  Depot 1234562 <- linux" in lines
    assert any("PARTIAL" in line and "don't set this build live" in line for line in lines)


def test_steam_needs_a_depot_for_something_being_shipped(make_game, fake_tools):
    root = make_game(GAME + STEAM.replace('windows = "1234561", linux = "1234562"', 'macos = "1234563"'))
    with pytest.raises(ShipError):
        Steam().prepare(ship_context(root, allow_partial=True))


def test_steam_build_scripts(make_game, fake_tools):
    ctx = ship_context(make_game(GAME + STEAM))
    steam = Steam()
    steam.prepare(ctx)
    app_script = steam.write_build_scripts(ctx)

    app = app_script.read_text(encoding="utf-8")
    assert re.search(r'"AppID"\s+"1234560"', app)
    assert re.search(r'"Desc"\s+"MyGame Demo 1.2.0"', app)
    assert re.search(r'"SetLive"\s+""', app)  # never set live by gship
    assert re.search(r'"Preview"\s+"0"', app)
    assert re.search(r'"1234561"\s+"depot_build_1234561.vdf"', app)

    depot = (app_script.parent / "depot_build_1234562.vdf").read_text(encoding="utf-8")
    assert re.search(r'"DepotID"\s+"1234562"', depot)
    assert f'"{ctx.manifest.builds["linux"].as_posix()}"' in depot
    assert re.search(r'"FileExclusion"\s+"\*\.pdb"', depot)


def test_steam_build_scripts_refuse_double_quotes_and_backslashes():
    for value in ('My "Game"', "bin\\*.pdb"):
        with pytest.raises(ShipError, match="double quotes or backslashes"):
            vdf_string(value)


def test_steam_ship(make_game, fake_tools):
    ctx = ship_context(make_game(GAME + STEAM))
    steam = Steam()
    steam.prepare(ctx)
    lines = steam.ship(ctx)

    [call] = fake_tools.calls("steamcmd")
    assert call["args"][:3] == ["+login", "builder", "+run_app_build"]
    assert call["args"][3].endswith("app_build_1234560.vdf")
    assert call["args"][4] == "+quit"
    assert "BuildID 4242" in lines[0]
    assert "Not live yet" in lines[1]


def test_steam_failure_is_read_from_its_log(make_game, fake_tools):
    fake_tools.install("steamcmd", fail=True)  # exits without writing a successful build log
    ctx = ship_context(make_game(GAME + STEAM))
    steam = Steam()
    steam.prepare(ctx)
    with pytest.raises(ShipError, match="didn't report success"):
        steam.ship(ctx)


def test_steam_never_mistakes_the_last_uploads_log_for_this_ones(make_game, fake_tools):
    fake_tools.install("steamcmd", fail=True)
    ctx = ship_context(make_game(GAME + STEAM))
    steam = Steam()
    steam.prepare(ctx)
    old_log = steam.build_log(ctx)
    old_log.parent.mkdir(parents=True)
    old_log.write_text("Successfully finished AppID 1234560 build (BuildID 1111)\n", encoding="utf-8")
    with pytest.raises(ShipError, match="didn't report success"):
        steam.ship(ctx)


@pytest.mark.parametrize("platform, in_sdk", [
    ("win32", "builder/steamcmd.exe"),
    ("darwin", "builder_osx/steamcmd.sh"),
    ("linux", "builder_linux/steamcmd.sh"),
])
def test_steam_finds_steamcmd_in_the_sdk(tmp_path, monkeypatch, platform, in_sdk):
    monkeypatch.setattr("gship.stores.steam.sys.platform", platform)
    steamcmd = tmp_path / "sdk" / "tools" / "ContentBuilder" / in_sdk
    steamcmd.parent.mkdir(parents=True)
    steamcmd.touch()
    steamcmd.chmod(0o755)
    assert Steam().find_tool({"sdk": str(tmp_path / "sdk")}) == steamcmd


# ── itch.io ───────────────────────────────────────────────────────────────────

def test_itch_pushes_a_zip_per_channel(make_game, fake_tools, upload_tools):
    upload_tools('[itch]\napi_key = "secret-key"\n')
    ctx = ship_context(make_game(GAME + ITCH))
    itch = Itch()
    lines = itch.prepare(ctx)
    assert '  me/mygame:windows <- windows zip, as "Demo 1.2.0"' in lines
    itch.ship(ctx)

    calls = fake_tools.calls("butler")
    assert [call["args"][2] for call in calls] == ["me/mygame:windows", "me/mygame:linux"]
    for call, platform in zip(calls, ("Windows", "Linux")):
        assert call["args"][0] == "push"
        assert call["args"][1].endswith(f"MyGame-Demo-1.2.0-{platform}.zip")
        assert call["args"][3:] == ["--userversion", "Demo 1.2.0"]
        # The API key is handed over in the environment, never on the command line
        assert call["env"]["BUTLER_API_KEY"] == "secret-key"
        assert "secret-key" not in call["args"]


def test_itch_can_push_the_build_folders(make_game, fake_tools):
    ctx = ship_context(make_game(GAME + ITCH + "zip = false\n"))
    itch = Itch()
    itch.prepare(ctx)
    itch.ship(ctx)
    assert [call["args"][1] for call in fake_tools.calls("butler")] == \
        [str(ctx.manifest.builds["windows"]), str(ctx.manifest.builds["linux"])]


def test_itch_failure_names_the_platforms(make_game, fake_tools):
    fake_tools.install("butler", fail=True)
    ctx = ship_context(make_game(GAME + ITCH))
    itch = Itch()
    itch.prepare(ctx)
    with pytest.raises(ShipError, match="butler failed for windows, linux"):
        itch.ship(ctx)


def test_itch_needs_a_channel_for_something_being_shipped(make_game, fake_tools):
    root = make_game(GAME + ITCH.replace('windows = "windows", linux = "linux"', 'web = "html5"'))
    with pytest.raises(ShipError, match="None of the platforms"):
        Itch().prepare(ship_context(root))


# ── GOG ───────────────────────────────────────────────────────────────────────

def test_gog_needs_its_project_files(make_game, fake_tools):
    with pytest.raises(ShipError, match="Build Creator"):
        Gog().prepare(ship_context(make_game(GAME + GOG)))


def test_gog_ship(make_game, fake_tools):
    root = make_game(GAME + GOG)
    (root / "gog").mkdir()
    (root / "gog" / "windows.json").write_text("{}", encoding="utf-8")
    ctx = ship_context(root)
    gog = Gog()
    lines = gog.prepare(ctx)
    assert "  (no entry for linux - skipped)" in lines
    gog.ship(ctx)

    [call] = fake_tools.calls("pipeline_builder")
    assert call["args"] == ["build-game", str((root / "gog" / "windows.json").resolve()),
                            "--version", "Demo 1.2.0", "--branch", "testing"]


# ── Game Jolt ─────────────────────────────────────────────────────────────────

def test_game_jolt_needs_a_plain_version(make_game, fake_tools):
    with pytest.raises(ShipError, match="x.y.z"):
        GameJolt().prepare(ship_context(make_game(GAME + GAMEJOLT, version="1.2.0-beta")))


def test_game_jolt_ship(make_game, fake_tools, upload_tools):
    upload_tools('[gamejolt]\ntoken = "secret-token"\n')
    ctx = ship_context(make_game(GAME + GAMEJOLT))
    game_jolt = GameJolt()
    game_jolt.prepare(ctx)
    game_jolt.ship(ctx)

    calls = fake_tools.calls("gjpush")
    assert len(calls) == 2
    for call, platform in zip(calls, ("Windows", "Linux")):
        assert call["args"][:6] == ["--game", "111", "--package", "222", "--release", "1.2.0"]
        assert call["args"][6].endswith(f"MyGame-Demo-1.2.0-{platform}.zip")
        assert call["env"]["GJPUSH_TOKEN"] == "secret-token"


def test_game_jolt_can_take_only_some_platforms(make_game, fake_tools):
    ctx = ship_context(make_game(GAME + GAMEJOLT + 'platforms = ["windows"]\n', platforms=("windows", "linux", "web")))
    game_jolt = GameJolt()
    plan = game_jolt.prepare(ctx)
    assert "  (no entry for web - skipped)" in plan
    game_jolt.ship(ctx)
    assert [call["args"][6].rsplit("-", 1)[1] for call in fake_tools.calls("gjpush")] == ["Windows.zip"]


# ── Every store ───────────────────────────────────────────────────────────────

def test_a_store_says_which_required_settings_arent_set(make_game, fake_tools):
    ctx = ship_context(make_game(GAME + '[steam]\nuser = "builder"\n'))
    with pytest.raises(ShipError, match=r"\[steam\] app_id, depots aren't set in gship-config.toml, e\.g\. "
                                        r'app_id = "1234560"; depots = \{'):
        Steam().prepare(ctx)


def test_every_store_setting_has_an_example_that_passes_its_own_check():
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib
    for store in (Steam, Itch, Gog, GameJolt):
        for name, setting in store.config_settings.items():
            value = tomllib.loads(setting.example)[name]
            assert setting.kind.check(value), f"[{store.key}] {name}: {setting.example}"
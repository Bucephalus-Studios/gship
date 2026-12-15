"""
Finds and reads gship's three settings files:

- gship-config.toml: the game's config - what it is, where its build manifest is, and its ids on
  each store. In the game's repo, written by hand and committed. Found by looking in the current folder,
  then each folder above it, stopping at the repo root.
- tools.toml: gship's own file, one per computer - where each store's upload tool is and the
  keys they sign in with, shared by every game. `gship setup-tools` makes it and says where it is.
- gship-tools-override.toml: optional, beside a game's config and git-ignored - tools.toml
  settings for that game only, e.g. a different itch.io account's API key.

A store's settings are its table from the game's config plus its upload tool settings, the override's
beating tools.toml's. Each kind of setting belongs in only one kind of file, so a misplaced one is
an error rather than silently applied.

Every table's settings are listed once, with what each must be (GAME_SETTINGS, SHIP_SETTINGS, and each
store's config_settings). The game's config is checked against those lists when it's loaded - before the
build manifest is read - so a mistake in it is reported first, and a setting gship doesn't know (most
likely a typo) is warned about rather than silently ignored.
"""

import os
import sys
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: tomli is what became tomllib in 3.11
    import tomli as tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath, Path

from .console import warn
from .errors import ConfigError

CONFIG_NAME = "gship-config.toml"
OVERRIDE_NAME = "gship-tools-override.toml"
TOOLS_NAME = "tools.toml"


# ── What each setting must be ─────────────────────────────────────────────────

@dataclass(frozen=True)
class Kind:
    """A kind of value a setting holds, e.g. text, or a table with an id per platform."""
    description: str
    check: Callable


def is_id(value) -> bool:
    """Store ids may be written as text or as a number."""
    return isinstance(value, (str, int)) and not isinstance(value, bool)


def is_text(value) -> bool:
    return isinstance(value, str)


def is_text_list(value) -> bool:
    return isinstance(value, list) and all(map(is_text, value))


TEXT = Kind("text in quotes", is_text)
ID = Kind("an id", is_id)
TRUE_OR_FALSE = Kind("true or false", lambda value: isinstance(value, bool))
TEXT_LIST = Kind("a list of text", is_text_list)
ID_PER_PLATFORM = Kind("a table with an id for each platform",
                       lambda value: isinstance(value, dict) and all(map(is_id, value.values())))
TEXT_PER_PLATFORM = Kind("a table with text for each platform",
                         lambda value: isinstance(value, dict) and all(map(is_text, value.values())))
TEXT_LIST_PER_PLATFORM = Kind("a table with a list of text for each platform",
                              lambda value: isinstance(value, dict) and all(map(is_text_list, value.values())))


@dataclass(frozen=True)
class Setting:
    """One setting of a table in the game's config."""
    kind: Kind
    example: str  # the setting as it's written in the config, for messages
    required: bool = False


GAME_SETTINGS = {
    "name": Setting(TEXT, 'name = "MyGame"', required=True),
    "manifest": Setting(TEXT, 'manifest = "release/build-manifest.json"', required=True),
    "work_dir": Setting(TEXT, 'work_dir = "release/gship"'),
    "executables": Setting(TEXT_LIST_PER_PLATFORM, 'executables = { linux = ["mygame"] }'),
}
SHIP_SETTINGS = {
    "stores": Setting(TEXT_LIST, 'stores = ["steam", "itch"]'),
    "platforms": Setting(TEXT_LIST, 'platforms = ["windows", "linux"]'),
}


def unset(value) -> bool:
    return value in (None, "", {}, [])


def missing_settings(table: dict, known: dict[str, Setting]) -> list[str]:
    """The required settings `table` doesn't set."""
    return [name for name, setting in known.items() if setting.required and unset(table.get(name))]


def missing_message(file_name: str, table_name: str, known: dict[str, Setting], missing: list[str]) -> str:
    """Says which required settings aren't set, and how they're written."""
    examples = "; ".join(known[name].example for name in missing)
    names = ", ".join(missing)
    return f"[{table_name}] {names} {'is' if len(missing) == 1 else 'are'}n't set in {file_name}, e.g. {examples}"


def check_table(path: Path, table_name: str, table: dict, known: dict[str, Setting],
                elsewhere: tuple[str, ...] = ()) -> None:
    """
    Checks each setting of a table in the game's config against `known`, what its settings must be: one of
    the wrong kind is an error, and one gship doesn't know is warned about. `elsewhere` are its settings
    that belong in another file, which the caller reports.
    """
    for name, value in table.items():
        setting = known.get(name)
        if setting is None:
            if name not in elsewhere:
                warn(f"{path.name} sets [{table_name}] {name}, which gship doesn't use - is it misspelled? "
                     f"[{table_name}] settings: {', '.join(known)}.")
        elif not setting.kind.check(value):
            raise ConfigError(f"[{table_name}] {name} in {path} should be {setting.kind.description}, e.g. "
                              f"{setting.example}")


@dataclass
class Config:
    path: Path
    game_name: str
    manifest_path: Path
    work_dir: Path
    # Per platform, the files in its build that must be executable (paths inside the build folder)
    executables: dict[str, list[str]] = field(default_factory=dict)
    # Each store's table from the game's config, plus its upload tool settings
    stores: dict[str, dict] = field(default_factory=dict)
    # [ship]: what `gship ship` ships when not told which stores or platforms. Empty means all of them.
    default_stores: list[str] = field(default_factory=list)
    default_platforms: list[str] = field(default_factory=list)

    def store(self, key: str) -> dict:
        return self.stores.get(key, {})

    def resolve(self, path: str) -> Path:
        """A path from the config, relative to the config file's folder."""
        return (self.path.parent / path).resolve()


def gship_home() -> Path:
    """gship's own folder for this user, where tools.toml lives: wherever each OS keeps
    programs' settings."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "gship"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "gship"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gship"


def upload_tools_path() -> Path:
    """tools.toml: in gship's own folder, or wherever GSHIP_TOOLS says (e.g. on a
    build server)."""
    configured = os.environ.get("GSHIP_TOOLS")
    return Path(configured) if configured else gship_home() / TOOLS_NAME


def find_config(start: Path) -> Path | None:
    """
    The game's config: in `start` or the nearest folder above it. The search stops at the repo root (the
    folder holding .git), so it never finds another project's config in a folder above yours.
    """
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / CONFIG_NAME).is_file():
            return folder / CONFIG_NAME
        if (folder / ".git").exists():
            return None
    return None


def config_path(given: Path | None) -> Path:
    """The game's config: --config if given, else GSHIP_CONFIG, else found from the current folder."""
    if given:
        return given
    if os.environ.get("GSHIP_CONFIG"):
        return Path(os.environ["GSHIP_CONFIG"])
    found = find_config(Path.cwd())
    if not found:
        raise ConfigError(f"No {CONFIG_NAME} in this folder or the folders above it (up to the repo root). "
                          "Run gship inside your game's folder, pass --config <file>, or make one with "
                          "`gship init`.")
    return found


def read_toml(path: Path) -> dict:
    try:
        with open(path, "rb") as file:
            return tomllib.load(file)
    except FileNotFoundError:
        raise ConfigError(f"No file at {path}.")
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} isn't valid TOML: {error}")


def upload_tool_keys(store) -> tuple[str, ...]:
    """The settings of a store that belong in tools.toml rather than the game's config."""
    return (*store.upload_tool_paths, *store.upload_tool_secrets)


def read_upload_tools(path: Path, stores: dict[str, type]) -> dict[str, dict]:
    """
    tools.toml, or a game's override of it: each store's upload tool settings, with tool paths made
    absolute (relative ones are relative to the file). Fails on anything that isn't an upload tool setting.
    """
    if not path.is_file():
        return {}
    settings = {}
    for key, table in read_toml(path).items():
        store = stores.get(key)
        if store is None or not isinstance(table, dict):
            raise ConfigError(f"{path} has [{key}], but it only holds upload tool settings, in the tables "
                              f"{', '.join(f'[{known}]' for known in stores)}.")
        misplaced = [name for name in table if name not in upload_tool_keys(store)]
        if misplaced:
            raise ConfigError(f"{path} sets [{key}] {', '.join(misplaced)}, which belongs in the game's "
                              f"{CONFIG_NAME}. Its upload tool settings for [{key}] are: "
                              f"{', '.join(upload_tool_keys(store))}.")
        settings[key] = {}
        for name, value in table.items():
            if not isinstance(value, str):
                what = "a path" if name in store.upload_tool_paths else "text"
                raise ConfigError(f"[{key}] {name} in {path} should be {what} in quotes.")
            if name in store.upload_tool_paths:
                value = str((path.parent / Path(value).expanduser()).resolve())
            settings[key][name] = value
    return settings


def manifest_location(path: Path, game: dict) -> Path:
    """Where the game's config says the build manifest is."""
    if not game.get("manifest"):
        raise ConfigError(f"[game] manifest isn't set in {path} - it's the build-manifest.json your build "
                          "writes.")
    return (path.parent / game["manifest"]).resolve()


def load_config(path: Path, stores: dict[str, type]) -> Config:
    """
    The game's config at `path`, checked, with each store's upload tool settings from tools.toml and
    the game's override of it. `stores` maps each store's table name to its Store class. A store's required
    settings are checked when it's shipped (Store.read_settings), so one unfinished store table doesn't stop
    the others shipping.
    """
    if not path.is_file():
        raise ConfigError(f"No game config at {path}. Make one with `gship init`.")
    path = path.resolve()
    settings = read_toml(path)
    upload_tools = read_upload_tools(upload_tools_path(), stores)
    override = read_upload_tools(path.parent / OVERRIDE_NAME, stores)

    loose = [key for key, value in settings.items() if not isinstance(value, dict)]
    if loose:
        raise ConfigError(f"{', '.join(loose)} in {path} should be under a table, e.g. [game] - TOML puts "
                          "each setting in the table above it.")
    unknown = [key for key in settings if key not in ("game", "ship", *stores)]
    if unknown:
        raise ConfigError(f"Unknown tables in {path}: [{'], ['.join(unknown)}]. gship knows: [game], [ship], "
                          f"[{'], ['.join(stores)}].")

    game = settings.get("game", {})
    check_table(path, "game", game, GAME_SETTINGS)
    missing = missing_settings(game, GAME_SETTINGS)
    if missing:
        raise ConfigError(missing_message(path.name, "game", GAME_SETTINGS, missing))
    manifest_path = manifest_location(path, game)
    # Each executable as it appears in a zip: forward slashes, no leading "./"
    executables = {platform: [PurePosixPath(name.replace("\\", "/")).as_posix() for name in names]
                   for platform, names in game.get("executables", {}).items()}

    store_settings = {}
    for key, store in stores.items():
        if key not in settings:
            continue
        table = settings[key]
        check_table(path, key, table, store.config_settings, elsewhere=upload_tool_keys(store))
        misplaced = [name for name in table if name in upload_tool_keys(store)]
        if misplaced:
            raise ConfigError(f"[{key}] {', '.join(misplaced)} is set in {path}, but it's an upload tool "
                              f"setting, which must never be committed. Put it in gship's {TOOLS_NAME} "
                              "(`gship setup-tools` shows where) or, for this game only, in "
                              f"{OVERRIDE_NAME} beside the config, git-ignored.")
        store_settings[key] = {**table, **upload_tools.get(key, {}), **override.get(key, {})}

    ship = settings.get("ship", {})
    check_table(path, "ship", ship, SHIP_SETTINGS)
    unconfigured = [key for key in ship.get("stores", []) if key not in store_settings]
    if unconfigured:
        raise ConfigError(f"[ship] stores in {path} lists {', '.join(unconfigured)}, but the config has no "
                          f"[{'], ['.join(unconfigured)}] table.")

    # Where gship writes what it makes (zips, Steam build scripts): beside the manifest by default
    work_dir = (path.parent / game["work_dir"]).resolve() if game.get("work_dir") else \
        manifest_path.parent / "gship"
    return Config(path=path, game_name=game["name"], manifest_path=manifest_path, work_dir=work_dir,
                  executables=executables, stores=store_settings,
                  default_stores=ship.get("stores", []), default_platforms=ship.get("platforms", []))

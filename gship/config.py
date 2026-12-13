"""
Finds and reads gship's three settings files:

- gship-config.toml: the game's config - what it is, where its build manifest is, and its ids on
  each store. In the game's repo, written by hand and committed. Found by looking in the current folder,
  then each folder above it, stopping at the repo root.
- uploadTools.toml: gship's own file, one per computer - where each store's upload tool is and the
  keys they sign in with, shared by every game. `gship upload-tools` makes it and says where it is.
- gship-uploadTools-override.toml: optional, beside a game's config and git-ignored - uploadTools.toml
  settings for that game only, e.g. a different itch.io account's API key.

A store's settings are its table from the game's config plus its upload tool settings, the override's
beating uploadTools.toml's. Each kind of setting belongs in only one kind of file, so a misplaced one is
an error rather than silently applied.
"""

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .tools import ConfigError, ShipError

CONFIG_NAME = "gship-config.toml"
OVERRIDE_NAME = "gship-uploadTools-override.toml"
UPLOAD_TOOLS_NAME = "uploadTools.toml"


@dataclass
class Config:
    path: Path
    game_name: str
    manifest_path: Path
    work_dir: Path
    # Per platform, the files in its build that must be executable (paths inside the build folder)
    executables: dict = field(default_factory=dict)
    # Each store's table from the game's config, plus its upload tool settings
    stores: dict = field(default_factory=dict)
    # [ship]: what `gship ship` ships when not told which stores or platforms. Empty means all of them.
    default_stores: list = field(default_factory=list)
    default_platforms: list = field(default_factory=list)

    def store(self, key: str) -> dict:
        return self.stores.get(key, {})

    def resolve(self, path: str) -> Path:
        """A path from the config, relative to the config file's folder."""
        return (self.path.parent / path).resolve()


def gship_home() -> Path:
    """gship's own folder for this user, where uploadTools.toml lives: wherever each OS keeps
    programs' settings."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "gship"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "gship"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gship"


def upload_tools_path() -> Path:
    """uploadTools.toml: in gship's own folder, or wherever GSHIP_UPLOAD_TOOLS says (e.g. on a
    build server)."""
    configured = os.environ.get("GSHIP_UPLOAD_TOOLS")
    return Path(configured) if configured else gship_home() / UPLOAD_TOOLS_NAME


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


def require(settings: dict, key: str, table: str):
    """A setting a store can't work without. Raises ShipError naming the missing config line."""
    value = settings.get(key)
    if value in (None, "", {}, []):
        raise ShipError(f"[{table}] {key} isn't set in {CONFIG_NAME}.")
    return value


def upload_tool_keys(store) -> tuple:
    """The settings of a store that belong in uploadTools.toml rather than the game's config."""
    return (*store.upload_tool_paths, *store.upload_tool_secrets)


def read_upload_tools(path: Path, stores: dict) -> dict:
    """
    uploadTools.toml, or a game's override of it: each store's upload tool settings, with tool paths made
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
            if name in store.upload_tool_paths:
                if not isinstance(value, str):
                    raise ConfigError(f"[{key}] {name} in {path} should be a path in quotes.")
                value = str((path.parent / Path(value).expanduser()).resolve())
            settings[key][name] = value
    return settings


def manifest_location(path: Path, game: dict) -> Path:
    """Where the game's config says the build manifest is."""
    if not game.get("manifest"):
        raise ConfigError(f"[game] manifest isn't set in {path} - it's the build-manifest.json your build "
                          "writes.")
    return (path.parent / game["manifest"]).resolve()


def load_config(path: Path, stores: dict) -> Config:
    """The game's config at `path`, with each store's upload tool settings from uploadTools.toml and the
    game's override of it. `stores` maps each store's table name to its Store class."""
    if not path.is_file():
        raise ConfigError(f"No game config at {path}. Make one with `gship init`.")
    path = path.resolve()
    settings = read_toml(path)
    upload_tools = read_upload_tools(upload_tools_path(), stores)
    override = read_upload_tools(path.parent / OVERRIDE_NAME, stores)

    game = settings.get("game", {})
    if not game.get("name"):
        raise ConfigError(f"[game] name isn't set in {path}.")
    manifest_path = manifest_location(path, game)

    store_settings = {}
    for key, table in settings.items():
        if key in ("game", "ship") or not isinstance(table, dict):
            continue
        misplaced = [name for name in table if key in stores and name in upload_tool_keys(stores[key])]
        if misplaced:
            raise ConfigError(f"[{key}] {', '.join(misplaced)} is set in {path}, but it's an upload tool "
                              f"setting, which must never be committed. Put it in {UPLOAD_TOOLS_NAME} "
                              "(`gship upload-tools` shows where) or, for this game only, in "
                              f"{OVERRIDE_NAME} beside the config, git-ignored.")
        store_settings[key] = {**table, **upload_tools.get(key, {}), **override.get(key, {})}

    ship = settings.get("ship", {})
    for name, example in (("stores", '["steam", "itch"]'), ("platforms", '["windows", "linux"]')):
        value = ship.get(name, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ConfigError(f"[ship] {name} in {path} should be a list, e.g. {name} = {example}")
    unconfigured = [key for key in ship.get("stores", []) if key not in store_settings]
    if unconfigured:
        raise ConfigError(f"[ship] stores in {path} lists {', '.join(unconfigured)}, but the config has no "
                          f"[{'], ['.join(unconfigured)}] table.")

    # Where gship writes what it makes (zips, Steam build scripts): beside the manifest by default
    work_dir = (path.parent / game["work_dir"]).resolve() if game.get("work_dir") else \
        manifest_path.parent / "gship"
    return Config(path=path, game_name=game["name"], manifest_path=manifest_path, work_dir=work_dir,
                  executables=game.get("executables", {}), stores=store_settings,
                  default_stores=ship.get("stores", []), default_platforms=ship.get("platforms", []))

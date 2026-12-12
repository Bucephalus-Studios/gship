"""Small helpers shared by every part of gship: messages, prompts, and finding store tools."""

import os
import shutil
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


class GshipError(Exception):
    """
    Something gship can't carry on past. The message says what to do about it. The `gship` command prints
    it as "Error: ..." and exits; a program calling gship's functions (e.g. a build script calling
    write_manifest()) can catch it.
    """


class ConfigError(GshipError):
    """A problem with the game's config, uploadTools.toml, or the game's override of it."""


class ManifestError(GshipError):
    """A problem with the build manifest: writing it, reading it, its builds, or the version for it."""


class ShipError(GshipError):
    """A store can't be shipped to: something's missing from the config, a tool isn't installed, or an
    upload failed. gship carries on with the other stores."""


def warn(message: str) -> None:
    print(f"Warning: {message}", file=sys.stderr)


def section(title: str) -> None:
    print()
    print(f"==================== {title} ====================")


def confirm(question: str) -> bool:
    """Asks a y/N question. Anything but "y" means no."""
    return input(f"{question} (y/N) ").strip().lower() == "y"


def find_program(description: str, configured: str | None, env_var: str, path_names: tuple) -> Path:
    """
    Finds a store's tool from, in order: the GSHIP_* environment variable, the path set in
    uploadTools.toml (or the game's override of it), then the PATH. Raises ShipError saying how to point at it.
    """
    program = (os.environ.get(env_var) or configured
               or next(filter(None, map(shutil.which, path_names)), None))
    if not program or not Path(program).is_file():
        raise ShipError(f"{description} not found. Set its path in uploadTools.toml (`gship upload-tools` "
                        f"shows where it is), set {env_var}, or put {path_names[0]} on your PATH.")
    return Path(program)


def tool_environment(variables: dict) -> dict:
    """This process's environment plus `variables`, skipping unset ones - for handing a store tool a
    secret without putting it on the command line, where other users of the machine could see it."""
    return {**os.environ, **{name: value for name, value in variables.items() if value}}

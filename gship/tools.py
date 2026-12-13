"""Small helpers shared by every part of gship: messages, prompts, and finding store tools."""

import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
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
    try:
        return input(f"{question} (y/N) ").strip().lower() == "y"
    except EOFError:  # nobody at a keyboard, e.g. on a build server
        raise GshipError("No one can answer that here (there's no keyboard input). To ship without being "
                         "asked, pass --yes (-y).")


@dataclass
class ToolCommand:
    """One run of a store's upload tool: the program and its arguments, the platform it ships (if it ships
    one), and secrets handed to it in its environment, never on its command line."""
    arguments: list
    platform: str = ""
    secrets: dict = field(default_factory=dict)

    def describe(self) -> str:
        """The command as it would be typed. Secrets aren't part of it."""
        arguments = [str(argument) for argument in self.arguments]
        return subprocess.list2cmdline(arguments) if IS_WINDOWS else shlex.join(arguments)

    def secret_names(self) -> list:
        return [name for name, value in self.secrets.items() if value]


def run_tool(command: ToolCommand) -> bool:
    """
    Runs a store's upload tool, its output going straight to the console. True if it exited successfully.
    The only place gship runs one - and --dry-run never gets here.
    """
    arguments = [str(argument) for argument in command.arguments]
    return subprocess.run(arguments, env=tool_environment(command.secrets)).returncode == 0


class ToolNotFound(ShipError):
    """A store's tool isn't where gship looked. `brief` says what's wrong in a few words, for
    `gship upload-tools`' list; the message also says how to fix it."""

    def __init__(self, message: str, brief: str):
        super().__init__(message)
        self.brief = brief


def find_program(description: str, configured: str | None, setting: str, env_var: str,
                 path_names: tuple) -> Path:
    """
    Finds a store's tool from, in order: the GSHIP_* environment variable, the path from `setting` (e.g.
    "[itch] butler") in uploadTools.toml or the game's override of it, then the PATH. Raises ToolNotFound
    saying where it looked and how to point gship at it.
    """
    if os.environ.get(env_var):
        program, source = Path(os.environ[env_var]), env_var
    elif configured:
        program, source = Path(configured), setting
    else:
        found = next(filter(None, map(shutil.which, path_names)), None)
        if not found:
            raise ToolNotFound(f"{description} not found. Set {setting} in uploadTools.toml (`gship upload-tools` "
                               f"shows where it is) or {env_var}, or put {path_names[0]} on your PATH.",
                               f"not found - set {setting} or {env_var}, or put {path_names[0]} on your PATH")
        program, source = Path(found), "your PATH"

    if not program.is_file():
        where = "uploadTools.toml or this game's override of it" if source == setting else "your environment"
        raise ToolNotFound(f"{description} isn't at {program}, where {source} points. Fix {source} in {where}.",
                           f"not at {program}, where {source} points")
    if not IS_WINDOWS and not os.access(program, os.X_OK):
        raise ToolNotFound(f"{program} ({description}) isn't executable. Fix it with: chmod +x '{program}'",
                           f"{program} isn't executable - fix it with: chmod +x '{program}'")
    return program


def tool_environment(variables: dict) -> dict:
    """This process's environment plus `variables`, skipping unset ones - for handing a store tool a
    secret without putting it on the command line, where other users of the machine could see it."""
    return {**os.environ, **{name: value for name, value in variables.items() if value}}

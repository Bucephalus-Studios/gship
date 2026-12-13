"""The interface every store implements."""

from abc import ABC, abstractmethod
from collections.abc import Collection
from pathlib import Path

from .. import tools
from ..config import Setting, missing_message, missing_settings
from ..context import ShipContext
from ..errors import ShipError
from ..tools import ToolCommand


class Store(ABC):
    """
    One store. gship calls prepare() for every store before asking to ship, so problems (a missing tool,
    an unset id) show up before anything is uploaded; then ship() for each store that was ready.

    prepare() keeps what it found (its settings, its tool's path, the platforms it ships) on the store, for
    the methods after it; each store lists those attributes at the top of its class.

    Shipping is split in two: commands() makes what the upload needs (zips, build scripts) and says how its
    tool will be run, and ship() runs it. --dry-run calls only commands(), so it can never upload.
    """
    key: str = ""    # its table in gship-config.toml and uploadTools.toml, e.g. "steam"
    title: str = ""  # e.g. "Steam"
    tool: str = ""   # its upload tool, e.g. "steamcmd"
    # Its settings in the game's config: what each must be, and whether it's required
    config_settings: dict[str, Setting] = {}
    # Its settings that go in uploadTools.toml (or a game's override of it), never in the game's config:
    # paths to its tool, and keys the tool signs in with
    upload_tool_paths: tuple[str, ...] = ()
    upload_tool_secrets: tuple[str, ...] = ()
    # A store gship has never shipped a real build to: its plan says so
    experimental: bool = False

    # Set by prepare(): the platforms being shipped that this store ships
    platforms: tuple[str, ...] = ()

    @abstractmethod
    def find_tool(self, settings: dict) -> Path:
        """Its upload tool, from the store's settings or the environment. Raises ToolNotFound saying how to
        point gship at it."""

    @abstractmethod
    def prepare(self, ctx: ShipContext) -> list[str]:
        """Checks the store can be shipped to and returns the lines describing what will be uploaded.
        Raises ShipError if it can't."""

    @abstractmethod
    def commands(self, ctx: ShipContext) -> list[ToolCommand]:
        """Makes what the upload needs (zips, build scripts) and returns the ToolCommands that upload it,
        without running them. Raises ShipError if it can't."""

    def read_settings(self, ctx: ShipContext) -> dict:
        """The store's settings, once its required ones are known to be set. (load_config has already
        checked each is the right kind of value.) Raises ShipError naming any that aren't set."""
        settings = ctx.config.store(self.key)
        missing = missing_settings(settings, self.config_settings)
        if missing:
            raise ShipError(missing_message(ctx.config.path.name, self.key, self.config_settings, missing))
        return settings

    def next_steps(self, ctx: ShipContext) -> list[str]:
        """Lines saying what's left to do by hand once it's shipped (e.g. "set it live")."""
        return []

    def ship(self, ctx: ShipContext) -> list[str]:
        """Uploads, running each of its commands, and returns its next steps. Raises ShipError if any
        failed, naming the platforms they were for."""
        failed = []
        for command in self.commands(ctx):
            if not tools.run_tool(command):
                failed.append(command.platform)
        if failed:
            raise ShipError(f"{self.tool} failed for {', '.join(failed)}. See its output above.")
        return self.next_steps(ctx)


def platforms_for(ctx: ShipContext, wanted: Collection[str]) -> tuple[tuple[str, ...], list[str]]:
    """
    The platforms being shipped that this store has an entry for in `wanted` (its depots, channels...), and
    lines noting any being shipped that it has no entry for, which it skips.
    """
    platforms = tuple(platform for platform in ctx.platforms if platform in wanted)
    notes = [f"  (no entry for {platform} - skipped)" for platform in ctx.platforms if platform not in wanted]
    return platforms, notes

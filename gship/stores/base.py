"""The interface every store implements."""

from pathlib import Path

from .. import tools
from ..config import missing_message, missing_settings
from ..context import ShipContext
from ..tools import ShipError


class Store:
    """
    One store. gship calls prepare() for every store before asking to ship, so problems (a missing tool,
    an unset id) show up before anything is uploaded; then ship() for each store that was ready.
    A store object keeps what prepare() found (e.g. its tool's path) for the methods after it to use.

    Shipping is split in two: commands() makes what the upload needs (zips, build scripts) and says how its
    tool will be run, and ship() runs it. --dry-run calls only commands(), so it can never upload.
    """
    key = ""    # its table in gship-config.toml and uploadTools.toml, e.g. "steam"
    title = ""  # e.g. "Steam"
    tool = ""   # its upload tool, e.g. "steamcmd"
    # Its settings in the game's config: name -> config.Setting (what it must be, and if it's required)
    config_settings = {}
    # Its settings that go in uploadTools.toml (or a game's override of it), never in the game's config:
    # paths to its tool, and keys the tool signs in with
    upload_tool_paths = ()
    upload_tool_secrets = ()
    # A store gship has never shipped a real build to: its plan says so
    experimental = False

    def find_tool(self, settings: dict) -> Path:
        """Its upload tool, from the store's settings or the environment. Raises ShipError saying how to
        point gship at it."""
        raise NotImplementedError

    def read_settings(self, ctx: ShipContext) -> dict:
        """The store's settings, once its required ones are known to be set. (load_config has already
        checked each is the right kind of value.) Raises ShipError naming any that aren't set."""
        settings = ctx.config.store(self.key)
        missing = missing_settings(settings, self.config_settings)
        if missing:
            raise ShipError(missing_message(self.key, self.config_settings, missing))
        return settings

    def prepare(self, ctx: ShipContext) -> list:
        """Checks the store can be shipped to and returns the lines describing what will be uploaded.
        Raises ShipError if it can't."""
        raise NotImplementedError

    def commands(self, ctx: ShipContext) -> list:
        """Makes what the upload needs (zips, build scripts) and returns the ToolCommands that upload it,
        without running them. Raises ShipError if it can't."""
        raise NotImplementedError

    def next_steps(self, ctx: ShipContext) -> list:
        """Lines saying what's left to do by hand once it's shipped (e.g. "set it live")."""
        return []

    def ship(self, ctx: ShipContext) -> list:
        """Uploads, running each of its commands, and returns its next steps. Raises ShipError if any
        failed, naming the platforms they were for."""
        failed = []
        for command in self.commands(ctx):
            if not tools.run_tool(command):
                failed.append(command.platform)
        if failed:
            raise ShipError(f"{self.tool} failed for {', '.join(failed)}. See its output above.")
        return self.next_steps(ctx)


def platforms_for(ctx: ShipContext, mapping: dict) -> tuple:
    """
    The platforms being shipped that this store has an entry for in `mapping` (depots, channels...), and
    lines noting any being shipped that it has no entry for, which it skips.
    """
    platforms = tuple(platform for platform in ctx.platforms if platform in mapping)
    notes = [f"  (no entry for {platform} - skipped)" for platform in ctx.platforms if platform not in mapping]
    return platforms, notes

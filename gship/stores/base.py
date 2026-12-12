"""The interface every store implements."""

from pathlib import Path

from ..context import ShipContext


class Store:
    """
    One store. gship calls prepare() for every store before asking to ship, so problems (a missing
    tool, an unset id) show up before anything is uploaded; then ship() for each store that was ready.
    A store object keeps what prepare() found (e.g. its tool's path) for ship() to use.
    """
    key = ""    # its table in gship-config.toml and uploadTools.toml, e.g. "steam"
    title = ""  # e.g. "Steam"
    tool = ""   # its upload tool, e.g. "steamcmd"
    # Its settings that go in uploadTools.toml (or a game's override of it), never in the game's config:
    # paths to its tool, and keys the tool signs in with
    upload_tool_paths = ()
    upload_tool_secrets = ()

    def find_tool(self, settings: dict) -> Path:
        """Its upload tool, from the store's settings or the environment. Raises ShipError saying how to
        point gship at it."""
        raise NotImplementedError

    def prepare(self, ctx: ShipContext) -> list:
        """Checks the store can be shipped to and returns the lines describing what will be uploaded.
        Raises ShipError if it can't."""
        raise NotImplementedError

    def ship(self, ctx: ShipContext) -> list:
        """Uploads, and returns lines saying what's left to do (e.g. "set it live"). Raises ShipError if
        the upload failed."""
        raise NotImplementedError


def platforms_for(ctx: ShipContext, mapping: dict) -> tuple:
    """
    The platforms being shipped that this store has an entry for in `mapping` (depots, channels...), and
    lines noting any being shipped that it has no entry for, which it skips.
    """
    platforms = tuple(platform for platform in ctx.platforms if platform in mapping)
    notes = [f"  (no entry for {platform} - skipped)" for platform in ctx.platforms if platform not in mapping]
    return platforms, notes

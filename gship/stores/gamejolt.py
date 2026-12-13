"""
Game Jolt, with gjpush (https://github.com/gamejolt/cli - experimental, last released 2021, and its
README says tokens only go to testers). Every platform's zip goes into one release of one package,
numbered with the version, which Game Jolt requires to be plain x.y.z. Game Jolt keeps the zips' names,
so players download e.g. MyGame-Demo-1.1.0-Windows.zip.

By default every platform being shipped goes to Game Jolt; `platforms` in [gamejolt] limits it to some.

gjpush doesn't say which platform a build is for: check each is marked on the package's page.
"""

from pathlib import Path

from ..config import ID, TEXT_LIST, Setting
from ..context import ShipContext
from ..errors import ShipError
from ..tools import ToolCommand, find_program
from .base import Store, platforms_for


class GameJolt(Store):
    key = "gamejolt"
    title = "Game Jolt"
    tool = "gjpush"
    config_settings = {
        "game_id": Setting(ID, 'game_id = "123456"', required=True),
        "package_id": Setting(ID, 'package_id = "654321"', required=True),
        "platforms": Setting(TEXT_LIST, 'platforms = ["windows", "linux"]'),
    }
    upload_tool_paths = ("gjpush",)
    # Optional: otherwise gjpush reads GJPUSH_TOKEN or ~/.gj/credentials.json itself
    upload_tool_secrets = ("token",)
    experimental = True

    # Set by prepare()
    game_id: str
    package_id: str
    token: str | None
    gjpush: Path

    def find_tool(self, settings: dict) -> Path:
        return find_program("gjpush", settings.get("gjpush"), "[gamejolt] gjpush", "GSHIP_GJPUSH", ("gjpush",))

    def prepare(self, ctx: ShipContext) -> list[str]:
        settings = self.read_settings(ctx)
        self.game_id = str(settings["game_id"])
        self.package_id = str(settings["package_id"])
        self.token = settings.get("token")
        self.gjpush = self.find_tool(settings)
        if not ctx.manifest.is_plain_version:
            raise ShipError(f"Game Jolt needs an x.y.z version, but the manifest's is \"{ctx.manifest.version}\".")

        self.platforms, notes = platforms_for(ctx, settings.get("platforms") or ctx.platforms)
        if not self.platforms:
            raise ShipError("None of the platforms being shipped is in [gamejolt] platforms.")
        return [f"  Game {self.game_id}, package {self.package_id}, release {ctx.manifest.version}:"] + \
               [f"  <- {platform} zip" for platform in self.platforms] + notes

    def commands(self, ctx: ShipContext) -> list[ToolCommand]:
        return [ToolCommand([self.gjpush, "--game", self.game_id, "--package", self.package_id,
                             "--release", ctx.manifest.version, ctx.zip_for(platform)],
                            platform=platform, secrets={"GJPUSH_TOKEN": self.token})
                for platform in self.platforms]

    def next_steps(self, ctx: ShipContext) -> list[str]:
        return ["On the package's page, check each build is marked with its platform and the release is published."]

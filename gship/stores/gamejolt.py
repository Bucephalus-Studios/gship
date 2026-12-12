"""
Game Jolt, with gjpush (https://github.com/gamejolt/cli - experimental, last released 2021, and its
README says tokens only go to testers). Every platform's zip goes into one release of one package,
numbered with the version, which Game Jolt requires to be plain x.y.z. Game Jolt keeps the zips' names,
so players download e.g. CultGame-Alpha-Demo-1.1.0-Windows.zip.

gjpush doesn't say which platform a build is for: check each is marked on the package's page.
"""

import subprocess
from pathlib import Path

from ..config import require
from ..context import ShipContext
from ..tools import ShipError, find_program, tool_environment
from .base import Store


class GameJolt(Store):
    key = "gamejolt"
    title = "Game Jolt"
    tool = "gjpush"
    upload_tool_paths = ("gjpush",)
    # Optional: otherwise gjpush reads GJPUSH_TOKEN or ~/.gj/credentials.json itself
    upload_tool_secrets = ("token",)

    def find_tool(self, settings: dict) -> Path:
        return find_program("gjpush", settings.get("gjpush"), "GSHIP_GJPUSH", ("gjpush",))

    def prepare(self, ctx: ShipContext) -> list:
        settings = ctx.config.store(self.key)
        self.game_id = str(require(settings, "game_id", self.key))
        self.package_id = str(require(settings, "package_id", self.key))
        self.token = settings.get("token")
        self.gjpush = self.find_tool(settings)
        if not ctx.manifest.is_plain_version:
            raise ShipError(f"Game Jolt needs an x.y.z version, but the manifest's is \"{ctx.manifest.version}\".")

        return [f"  Game {self.game_id}, package {self.package_id}, release {ctx.manifest.version}:"] + \
               [f"  <- {platform} zip" for platform in ctx.platforms]

    def ship(self, ctx: ShipContext) -> list:
        failed = []
        for platform in ctx.platforms:
            result = subprocess.run([str(self.gjpush), "--game", self.game_id, "--package", self.package_id,
                                     "--release", ctx.manifest.version, str(ctx.zip_for(platform))],
                                    env=tool_environment({"GJPUSH_TOKEN": self.token}))
            if result.returncode != 0:
                failed.append(platform)
        if failed:
            raise ShipError(f"gjpush failed for {', '.join(failed)}. See its output above.")
        return ["On the package's page, check each build is marked with its platform and the release is published."]

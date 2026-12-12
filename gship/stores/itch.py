"""
itch.io, with butler. Each platform goes to its own channel, labelled with the version, and goes live as
soon as itch.io processes it - there's no "set live" step.

By default each build is pushed as a zip gship makes (zip = true): unzipping gives players a folder
named with the game and version, and Linux programs keep their "executable" permission even when pushed
from Windows. butler unpacks the zip and pushes its contents, so only what changed is uploaded either way.

itch.io names the download itself (e.g. cultgame-linux.zip), after the game and channel, whatever the zip
is called. TODO: if butler or itch.io adds a way to set a pushed upload's filename, use the zip's name.
"""

import subprocess
from pathlib import Path

from ..config import require
from ..context import ShipContext
from ..tools import IS_WINDOWS, ShipError, find_program, tool_environment, warn
from .base import Store, platforms_for


class Itch(Store):
    key = "itch"
    title = "itch.io"
    tool = "butler"
    upload_tool_paths = ("butler",)
    # Optional: an API key instead of "butler login", e.g. on a build server
    upload_tool_secrets = ("api_key",)

    def find_tool(self, settings: dict) -> Path:
        return find_program("butler", settings.get("butler"), "GSHIP_BUTLER", ("butler",))

    def prepare(self, ctx: ShipContext) -> list:
        settings = ctx.config.store(self.key)
        self.project = require(settings, "project", self.key)
        self.channels = require(settings, "channels", self.key)
        self.zip = settings.get("zip", True)
        self.api_key = settings.get("api_key")
        self.butler = self.find_tool(settings)

        self.platforms, notes = platforms_for(ctx, self.channels)
        if not self.platforms:
            raise ShipError("None of the platforms being shipped has a channel in [itch] channels.")
        for platform in self.platforms:
            if not self.zip and IS_WINDOWS and ctx.config.executables.get(platform):
                warn(f"Pushing the {platform} build from Windows without zipping loses its executable "
                     "permissions. Set zip = true under [itch].")

        source = "zip" if self.zip else "folder"
        lines = [f"  {self.project}:{self.channels[platform]} <- {platform} {source}, as \"{ctx.manifest.label}\""
                 for platform in self.platforms]
        return lines + ["  Goes live as soon as itch.io processes it."] + notes

    def ship(self, ctx: ShipContext) -> list:
        failed = []
        for platform in self.platforms:
            source = ctx.zip_for(platform) if self.zip else ctx.manifest.builds[platform]
            result = subprocess.run([str(self.butler), "push", str(source),
                                     f"{self.project}:{self.channels[platform]}",
                                     "--userversion", ctx.manifest.label],
                                    env=tool_environment({"BUTLER_API_KEY": self.api_key}))
            if result.returncode != 0:
                failed.append(platform)
        if failed:
            raise ShipError(f"butler failed for {', '.join(failed)}. See its output above.")
        return [f"itch.io is processing it - check with: butler status {self.project}"]

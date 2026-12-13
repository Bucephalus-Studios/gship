"""
itch.io, with butler. Each platform goes to its own channel, labelled with the version, and goes live as
soon as itch.io processes it - there's no "set live" step.

By default each build is pushed as a zip gship makes (zip = true): unzipping gives players a folder
named with the game and version, and Linux programs keep their "executable" permission even when pushed
from Windows. butler unpacks the zip and pushes its contents, so only what changed is uploaded either way.

itch.io names the download itself (e.g. mygame-linux.zip), after the game and channel, whatever the zip
is called. TODO: if butler or itch.io adds a way to set a pushed upload's filename, use the zip's name.
"""

from pathlib import Path

from ..config import TEXT, TEXT_PER_PLATFORM, TRUE_OR_FALSE, Setting
from ..context import ShipContext
from ..console import warn
from ..errors import ShipError
from ..tools import IS_WINDOWS, ToolCommand, find_program
from .base import Store, platforms_for


class Itch(Store):
    key = "itch"
    title = "itch.io"
    tool = "butler"
    config_settings = {
        "project": Setting(TEXT, 'project = "myname/mygame"', required=True),
        "channels": Setting(TEXT_PER_PLATFORM, 'channels = { windows = "windows", linux = "linux" }',
                            required=True),
        "zip": Setting(TRUE_OR_FALSE, "zip = true"),
    }
    upload_tool_paths = ("butler",)
    # Optional: an API key instead of "butler login", e.g. on a build server
    upload_tool_secrets = ("api_key",)

    # Set by prepare()
    project: str
    channels: dict[str, str]  # platform -> channel
    push_zips: bool  # push zips gship makes, rather than the build folders
    api_key: str | None
    butler: Path

    def find_tool(self, settings: dict) -> Path:
        return find_program("butler", settings.get("butler"), "[itch] butler", "GSHIP_BUTLER", ("butler",))

    def prepare(self, ctx: ShipContext) -> list[str]:
        settings = self.read_settings(ctx)
        self.project = settings["project"]
        self.channels = settings["channels"]
        self.push_zips = settings.get("zip", True)
        self.api_key = settings.get("api_key")
        self.butler = self.find_tool(settings)

        self.platforms, notes = platforms_for(ctx, self.channels)
        if not self.platforms:
            raise ShipError("None of the platforms being shipped has a channel in [itch] channels.")
        for platform in self.platforms:
            if not self.push_zips and IS_WINDOWS and ctx.config.executables.get(platform):
                warn(f"Pushing the {platform} build from Windows without zipping loses its executable "
                     "permissions. Set zip = true under [itch].")

        source = "zip" if self.push_zips else "folder"
        lines = [f"  {self.project}:{self.channels[platform]} <- {platform} {source}, as \"{ctx.manifest.label}\""
                 for platform in self.platforms]
        return lines + ["  Goes live as soon as itch.io processes it."] + notes

    def commands(self, ctx: ShipContext) -> list[ToolCommand]:
        return [ToolCommand([self.butler, "push",
                             ctx.zip_for(platform) if self.push_zips else ctx.manifest.builds[platform],
                             f"{self.project}:{self.channels[platform]}", "--userversion", ctx.manifest.label],
                            platform=platform, secrets={"BUTLER_API_KEY": self.api_key})
                for platform in self.platforms]

    def next_steps(self, ctx: ShipContext) -> list[str]:
        return [f"itch.io is processing it - check with: butler status {self.project}"]

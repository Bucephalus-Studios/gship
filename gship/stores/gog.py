"""
GOG, with GOG's Pipeline Builder. Each platform is uploaded with its own project file, made with GOG's
Build Creator (GOG's recommended way; the format isn't documented well enough to generate). Each project
file's game folder must be that platform's build folder.

Pipeline Builder can't publish to Master or any other public branch - publish on the GOG Developer Portal.
"branch" in [gog] publishes to a private branch for testing instead.
"""

import subprocess
from pathlib import Path

from ..config import require
from ..context import ShipContext
from ..tools import ShipError, find_program
from .base import Store, platforms_for


class Gog(Store):
    key = "gog"
    title = "GOG"
    tool = "Pipeline Builder"
    upload_tool_paths = ("pipeline_builder",)

    def find_tool(self, settings: dict) -> Path:
        return find_program("GOG Pipeline Builder", settings.get("pipeline_builder"),
                            "GSHIP_GOG_PIPELINE_BUILDER",
                            ("GOGGalaxyPipelineBuilder", "GOGGalaxyPipelineBuilder.exe"))

    def prepare(self, ctx: ShipContext) -> list:
        settings = ctx.config.store(self.key)
        project_files = require(settings, "project_files", self.key)
        self.branch = settings.get("branch")
        self.pipeline_builder = self.find_tool(settings)

        self.platforms, notes = platforms_for(ctx, project_files)
        if not self.platforms:
            raise ShipError("None of the platforms being shipped has a project file in [gog] project_files.")
        self.project_files = {platform: ctx.config.resolve(project_files[platform]) for platform in self.platforms}
        for project_file in self.project_files.values():
            if not project_file.is_file():
                raise ShipError(f"{project_file} is missing - make it with GOG's Build Creator.")

        lines = [f"  {platform} <- {self.project_files[platform].name}, as \"{ctx.manifest.label}\""
                 for platform in self.platforms]
        lines.append(f"  Publishing to the private branch \"{self.branch}\"" if self.branch
                     else "  Uploaded only, not published")
        return lines + notes

    def ship(self, ctx: ShipContext) -> list:
        failed = []
        for platform in self.platforms:
            command = [str(self.pipeline_builder), "build-game", str(self.project_files[platform]),
                       "--version", ctx.manifest.label]
            if self.branch:
                command += ["--branch", self.branch]
            if subprocess.run(command).returncode != 0:
                failed.append(platform)
        if failed:
            raise ShipError(f"Pipeline Builder failed for {', '.join(failed)}. See its output above.")
        return ["To release it, publish the builds to Master on the GOG Developer Portal (Build & Branches)."]

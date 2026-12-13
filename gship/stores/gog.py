"""
GOG, with GOG's Pipeline Builder. Each platform is uploaded with its own project file, made with GOG's
Build Creator (GOG's recommended way; the format isn't documented well enough to generate). Each project
file's game folder must be that platform's build folder.

Pipeline Builder can't publish to Master or any other public branch - publish on the GOG Developer Portal.
"branch" in [gog] publishes to a private branch for testing instead.
"""

from pathlib import Path

from ..config import TEXT, TEXT_PER_PLATFORM, Setting
from ..context import ShipContext
from ..errors import ShipError
from ..tools import ToolCommand, find_program
from .base import Store, platforms_for


class Gog(Store):
    key = "gog"
    title = "GOG"
    tool = "Pipeline Builder"
    config_settings = {
        "project_files": Setting(TEXT_PER_PLATFORM, 'project_files = { windows = "gog/windows.json" }',
                                 required=True),
        "branch": Setting(TEXT, 'branch = "testing"'),
    }
    upload_tool_paths = ("pipeline_builder",)
    experimental = True

    # Set by prepare()
    project_files: dict[str, Path]  # platform -> its Build Creator project file
    branch: str | None
    pipeline_builder: Path

    def find_tool(self, settings: dict) -> Path:
        return find_program("GOG Pipeline Builder", settings.get("pipeline_builder"), "[gog] pipeline_builder",
                            "GSHIP_GOG_PIPELINE_BUILDER",
                            ("GOGGalaxyPipelineBuilder",))

    def prepare(self, ctx: ShipContext) -> list[str]:
        settings = self.read_settings(ctx)
        project_files = settings["project_files"]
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

    def commands(self, ctx: ShipContext) -> list[ToolCommand]:
        branch = ["--branch", self.branch] if self.branch else []
        return [ToolCommand([self.pipeline_builder, "build-game", self.project_files[platform],
                             "--version", ctx.manifest.label, *branch], platform=platform)
                for platform in self.platforms]

    def next_steps(self, ctx: ShipContext) -> list[str]:
        return ["To release it, publish the builds to Master on the GOG Developer Portal (Build & Branches)."]

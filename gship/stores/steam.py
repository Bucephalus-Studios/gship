"""
Steam, with steamcmd from the Steamworks SDK. gship writes the SteamPipe build scripts (.vdf) itself
from the game's config, uploads, and leaves the build NOT live: set it live on the Steamworks Builds page.

A Steam build holds every platform's depot at once, and setting it live switches every platform on that
branch to it - so a build missing a platform would leave that platform's players with nothing. gship
refuses one unless --allow-partial is passed, for test uploads that won't be set live.
"""

import re
import sys
from pathlib import Path

from .. import tools
from ..config import ID, ID_PER_PLATFORM, TEXT, TEXT_LIST, Setting
from ..context import ShipContext
from ..errors import ShipError
from ..tools import ToolCommand, find_program
from .base import Store, platforms_for

# Where steamcmd is in the Steamworks SDK, for each OS (others: Linux's)
STEAMCMD_IN_SDK = {"win32": "builder/steamcmd.exe", "darwin": "builder_osx/steamcmd.sh"}
LINUX_STEAMCMD_IN_SDK = "builder_linux/steamcmd.sh"


def vdf_string(value: str) -> str:
    """A quoted .vdf value. .vdf files treat backslashes as escapes, so paths are written with forward
    slashes, which steamcmd accepts everywhere, and values with a backslash or double quote are refused."""
    if '"' in value or "\\" in value:
        raise ShipError(f"Steam build scripts can't contain double quotes or backslashes (use / in paths): {value}")
    return f'"{value}"'


class Steam(Store):
    key = "steam"
    title = "Steam"
    tool = "steamcmd"
    config_settings = {
        "app_id": Setting(ID, 'app_id = "1234560"', required=True),
        "user": Setting(TEXT, 'user = "my_steam_account"', required=True),
        "depots": Setting(ID_PER_PLATFORM, 'depots = { windows = "1234561", linux = "1234562" }', required=True),
        "exclude": Setting(TEXT_LIST, 'exclude = ["*.pdb"]'),
    }
    upload_tool_paths = ("sdk",)

    # Set by prepare()
    app_id: str
    user: str
    depots: dict[str, str]  # platform -> depot id
    exclude: list[str]
    steamcmd: Path

    def find_tool(self, settings: dict) -> Path:
        sdk = settings.get("sdk")
        in_sdk = STEAMCMD_IN_SDK.get(sys.platform, LINUX_STEAMCMD_IN_SDK)
        configured = str(Path(sdk) / "tools" / "ContentBuilder" / in_sdk) if sdk else None
        return find_program("steamcmd (from the Steamworks SDK)", configured, "[steam] sdk", "GSHIP_STEAMCMD",
                            ("steamcmd",))

    def prepare(self, ctx: ShipContext) -> list[str]:
        settings = self.read_settings(ctx)
        self.app_id = str(settings["app_id"])
        self.user = settings["user"]
        self.depots = {platform: str(depot) for platform, depot in settings["depots"].items()}
        self.exclude = settings.get("exclude", [])
        self.steamcmd = self.find_tool(settings)

        self.platforms, notes = platforms_for(ctx, self.depots)
        missing = [platform for platform in self.depots if platform not in self.platforms]
        if missing and not ctx.allow_partial:
            raise ShipError(f"This build has no {', '.join(missing)}. A Steam build replaces every platform at "
                            "once, so ship them all, or pass --allow-partial for a test upload you won't set live.")
        if not self.platforms:
            raise ShipError("None of the platforms being shipped has a depot in [steam] depots.")

        lines = [f"  Build label : {ctx.release_name}"]
        lines += [f"  Depot {self.depots[platform]} <- {platform}" for platform in self.platforms]
        if missing:
            lines.append(f"  PARTIAL: no {', '.join(missing)} - don't set this build live")
        return lines + notes

    def build_output(self, ctx: ShipContext) -> Path:
        """Where steamcmd writes its logs for the upload."""
        return ctx.config.work_dir / "steam" / "buildoutput"

    def build_log(self, ctx: ShipContext) -> Path:
        return self.build_output(ctx) / f"app_build_{self.app_id}.log"

    def write_build_scripts(self, ctx: ShipContext) -> Path:
        """Writes the app build script and one depot script per platform, returning the app script's path."""
        work_dir = ctx.config.work_dir / "steam"
        build_output = self.build_output(ctx)
        build_output.mkdir(parents=True, exist_ok=True)

        depot_lines = []
        for platform in self.platforms:
            depot_id = self.depots[platform]
            exclusions = "".join(f'\t"FileExclusion"\t\t{vdf_string(pattern)}\n' for pattern in self.exclude)
            (work_dir / f"depot_build_{depot_id}.vdf").write_text(
                '"DepotBuildConfig"\n{\n'
                f'\t"DepotID"\t\t{vdf_string(depot_id)}\n'
                f'\t"ContentRoot"\t{vdf_string(ctx.manifest.builds[platform].as_posix())}\n'
                '\t"FileMapping"\n\t{\n'
                '\t\t"LocalPath"\t"*"\n\t\t"DepotPath"\t"."\n\t\t"recursive"\t"1"\n'
                '\t}\n'
                f'{exclusions}'
                '}\n', encoding="utf-8")
            depot_lines.append(f'\t\t{vdf_string(depot_id)}\t{vdf_string(f"depot_build_{depot_id}.vdf")}\n')

        app_build = work_dir / f"app_build_{self.app_id}.vdf"
        app_build.write_text(
            '"AppBuild"\n{\n'
            f'\t"AppID"\t\t\t{vdf_string(self.app_id)}\n'
            f'\t"Desc"\t\t\t{vdf_string(ctx.release_name)}\n'
            f'\t"BuildOutput"\t{vdf_string(build_output.as_posix())}\n'
            # Blank: upload without setting the build live anywhere
            '\t"SetLive"\t\t""\n'
            '\t"Preview"\t\t"0"\n'
            '\t"Depots"\n\t{\n'
            f'{"".join(depot_lines)}'
            '\t}\n'
            '}\n', encoding="utf-8")
        return app_build

    def commands(self, ctx: ShipContext) -> list[ToolCommand]:
        app_build = self.write_build_scripts(ctx)
        return [ToolCommand([self.steamcmd, "+login", self.user, "+run_app_build", app_build, "+quit"])]

    def ship(self, ctx: ShipContext) -> list[str]:
        [command] = self.commands(ctx)
        # steamcmd's exit code isn't reliable for build failures, so success is read from its build log.
        # The last upload's log is deleted first, so any log afterwards is this upload's.
        build_log = self.build_log(ctx)
        build_log.unlink(missing_ok=True)
        tools.run_tool(command)

        build_id = None
        if build_log.is_file():
            log = build_log.read_text(encoding="utf-8", errors="replace")
            matches = re.findall(rf"Successfully finished AppID {self.app_id} build \(BuildID (\d+)\)", log)
            build_id = matches[-1] if matches else None
        if not build_id:
            raise ShipError(f"steamcmd didn't report success. See its output above and {build_log}")

        depots = ", ".join(self.depots[platform] for platform in self.platforms)
        return [f"Uploaded as BuildID {build_id} ({ctx.release_name}).",
                f"Not live yet: on the Steamworks Builds page, check it lists depots {depots}, then set it live."]

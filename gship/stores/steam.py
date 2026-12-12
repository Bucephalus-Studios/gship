"""
Steam, with steamcmd from the Steamworks SDK. gship writes the SteamPipe build scripts (.vdf) itself
from config.toml, uploads, and leaves the build NOT live: set it live on the Steamworks Builds page.

A Steam build holds every platform's depot at once, and setting it live switches every platform on that
branch to it - so a build missing a platform would leave that platform's players with nothing. gship
refuses one unless --allow-partial is passed, for test uploads that won't be set live.
"""

import re
import subprocess
import time
from pathlib import Path

from ..config import require
from ..context import ShipContext
from ..tools import IS_WINDOWS, ShipError, find_program
from .base import Store, platforms_for


def vdf_string(value: str) -> str:
    """A quoted .vdf value. Paths are written with forward slashes, which steamcmd accepts everywhere and
    which avoid .vdf's backslash escapes."""
    if '"' in value:
        raise ShipError(f"Steam build scripts can't contain double quotes: {value}")
    return f'"{value}"'


class Steam(Store):
    key = "steam"
    title = "Steam"
    tool = "steamcmd"
    upload_tool_paths = ("sdk",)

    def find_tool(self, settings: dict) -> Path:
        sdk = settings.get("sdk")
        builder = Path(sdk or ".") / "tools" / "ContentBuilder"
        configured = str(builder / "builder" / "steamcmd.exe" if IS_WINDOWS
                         else builder / "builder_linux" / "steamcmd.sh") if sdk else None
        return find_program("steamcmd (from the Steamworks SDK)", configured, "GSHIP_STEAMCMD",
                            ("steamcmd",))

    def prepare(self, ctx: ShipContext) -> list:
        settings = ctx.config.store(self.key)
        self.app_id = str(require(settings, "app_id", self.key))
        self.user = require(settings, "user", self.key)
        self.depots = {platform: str(depot) for platform, depot in require(settings, "depots", self.key).items()}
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

    def write_build_scripts(self, ctx: ShipContext) -> tuple:
        """Writes the app build script and one depot script per platform, returning the app script's path
        and the build log steamcmd will write."""
        work_dir = ctx.config.work_dir / "steam"
        build_output = work_dir / "buildoutput"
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
        return app_build, build_output / f"app_build_{self.app_id}.log"

    def ship(self, ctx: ShipContext) -> list:
        app_build, build_log = self.write_build_scripts(ctx)
        upload_start = time.time()
        subprocess.run([str(self.steamcmd), "+login", self.user, "+run_app_build", str(app_build), "+quit"])

        # steamcmd's exit code isn't reliable for build failures, so confirm success from its build log.
        build_id = None
        if build_log.is_file() and build_log.stat().st_mtime >= upload_start:
            log = build_log.read_text(encoding="utf-8", errors="replace")
            matches = re.findall(rf"Successfully finished AppID {self.app_id} build \(BuildID (\d+)\)", log)
            build_id = matches[-1] if matches else None
        if not build_id:
            raise ShipError(f"steamcmd didn't report success. See its output above and {build_log}")

        depots = " and ".join(self.depots[platform] for platform in self.platforms)
        return [f"Uploaded as BuildID {build_id} ({ctx.release_name}).",
                f"Not live yet: on the Steamworks Builds page, check it lists depots {depots}, then set it live."]

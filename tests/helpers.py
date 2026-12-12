"""Building blocks the tests share: config snippets, fake store tools, and a shipping context for a game."""

import json
import sys
from pathlib import Path

from gship.config import CONFIG_NAME, load_config
from gship.context import ShipContext
from gship.manifest import load_manifest
from gship.stores import STORES

# A game's config, a table at a time. Tests add together the stores they need.
GAME = """\
[game]
name = "MyGame"
manifest = "release/build-manifest.json"
executables = { linux = ["mygame"] }
"""
STEAM = """\
[steam]
app_id = "1234560"
user = "builder"
depots = { windows = "1234561", linux = "1234562" }
exclude = ["*.pdb"]
"""
ITCH = """\
[itch]
project = "me/mygame"
channels = { windows = "windows", linux = "linux" }
"""
GOG = """\
[gog]
project_files = { windows = "gog/windows.json" }
branch = "testing"
"""
GAMEJOLT = """\
[gamejolt]
game_id = "111"
package_id = "222"
"""

# What every fake tool runs: it records how it was called, then succeeds or fails as told. Like the real
# steamcmd, the fake one writes a build log saying the upload succeeded - unless it's told to fail.
FAKE_TOOL = """\
import json, os, re, sys
from pathlib import Path

args = sys.argv[1:]
call = {"tool": __NAME__, "args": args,
        "env": {name: os.environ.get(name) for name in ("BUTLER_API_KEY", "GJPUSH_TOKEN")}}
with open(os.environ["GSHIP_TEST_CALLS"], "a", encoding="utf-8") as calls:
    calls.write(json.dumps(call) + "\\n")

if "+run_app_build" in args and not __FAIL__:
    script = Path(args[args.index("+run_app_build") + 1]).read_text(encoding="utf-8")
    app_id = re.search(r'"AppID"\\s+"(\\d+)"', script).group(1)
    output = Path(re.search(r'"BuildOutput"\\s+"([^"]+)"', script).group(1))
    (output / f"app_build_{app_id}.log").write_text(
        f"Successfully finished AppID {app_id} build (BuildID 4242)\\n", encoding="utf-8")
sys.exit(1 if __FAIL__ else 0)
"""

# Each store's tool, and the environment variable that points gship at it
TOOL_VARIABLES = {"steamcmd": "GSHIP_STEAMCMD", "butler": "GSHIP_BUTLER",
                  "pipeline_builder": "GSHIP_GOG_PIPELINE_BUILDER", "gjpush": "GSHIP_GJPUSH"}


class FakeTools:
    """
    Stand-ins for the stores' upload tools: tiny programs that record how gship ran them, then succeed or
    fail as told. They never touch the internet, so nothing is ever uploaded.
    """

    def __init__(self, folder: Path, monkeypatch):
        self.folder = folder
        self.monkeypatch = monkeypatch
        self.calls_file = folder / "calls.jsonl"
        folder.mkdir()
        monkeypatch.setenv("GSHIP_TEST_CALLS", str(self.calls_file))

    def make(self, name: str, fail: bool = False) -> Path:
        """Makes a fake tool and returns the program to run."""
        script = self.folder / f"{name}.py"
        script.write_text(FAKE_TOOL.replace("__NAME__", repr(name)).replace("__FAIL__", repr(fail)),
                          encoding="utf-8")
        if sys.platform == "win32":
            program = self.folder / f"{name}.bat"
            program.write_text(f'@"{sys.executable}" "{script}" %*\r\n@exit /b %ERRORLEVEL%\r\n')
        else:
            program = self.folder / name
            program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            program.chmod(0o755)
        return program

    def install(self, name: str, fail: bool = False) -> Path:
        """Makes a fake tool and points gship at it, through its GSHIP_* environment variable."""
        program = self.make(name, fail)
        self.monkeypatch.setenv(TOOL_VARIABLES[name], str(program))
        return program

    def calls(self, name: str | None = None) -> list[dict]:
        """How the fake tools were run, in order: each call's tool, arguments and secrets it was given."""
        if not self.calls_file.exists():
            return []
        calls = [json.loads(line) for line in self.calls_file.read_text(encoding="utf-8").splitlines()]
        return [call for call in calls if name is None or call["tool"] == name]


def ship_context(root: Path, platforms: tuple | None = None, allow_partial: bool = False) -> ShipContext:
    """What `gship ship` would ship from the game at `root`."""
    config = load_config(root / CONFIG_NAME, STORES)
    manifest = load_manifest(config.manifest_path)
    return ShipContext(config, manifest, tuple(platforms or manifest.builds), allow_partial)

"""
Writes and reads build-manifest.json: what the game's own build last produced. It's the whole hand-off
between a game's build scripts and gship, written fresh by the build every time it succeeds -
with write_manifest() from a Python build, or `gship manifest` from anything else:

    {
      "manifest_version": 1,
      "version": "1.1.0",
      "stage": "Alpha Demo",
      "builds": { "windows": "windows/cultgame", "linux": "linux/cultgame" },
      "built_at": "2026-11-02T10:14:00",
      "commit": "3ca7c646"
    }

"stage" is optional (leave it out or empty for a full release), as are "built_at" and "commit", which are
only shown before shipping. "builds" maps each platform to its build folder, relative to the manifest.

"version" is the game's. "manifest_version" is the version of this file's layout, so a later gship can
change it and still read older manifests; a manifest without one is version 1. A gship reading a newer
manifest_version than it knows says to update gship.
"""

import datetime
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .tools import ManifestError, warn

MANIFEST_VERSION = 1  # the manifest layout this gship writes, and the newest it reads


@dataclass(frozen=True)
class Manifest:
    path: Path
    version: str
    stage: str
    builds: dict  # platform -> build folder
    built_at: str | None
    commit: str | None

    @property
    def label(self) -> str:
        """The version as players see it: "Alpha Demo 1.1.0", or just "1.1.0" with no stage."""
        return f"{self.stage} {self.version}".strip()

    @property
    def is_plain_version(self) -> bool:
        """True for an x.y.z version, which some stores (Game Jolt) require."""
        return re.fullmatch(r"\d+\.\d+\.\d+", self.version) is not None


def read_version_file(file: Path, pattern: str) -> str:
    """
    The version written in one of the project's own files: what `pattern` (a regular expression) matches
    there - its first group if it has one, e.g. r'config/version="(.*)"' for a Godot project.godot.
    """
    if not file.is_file():
        raise ManifestError(f"No version file at {file}.")
    try:
        match = re.search(pattern, file.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
    except re.error as error:
        raise ManifestError(f"The version pattern {pattern!r} isn't a valid regular expression: {error}")
    if not match:
        raise ManifestError(f"The version pattern {pattern!r} matches nothing in {file}.")
    version = (match.group(1) if match.groups() else match.group(0)).strip()
    if not version:
        raise ManifestError(f"The version pattern {pattern!r} matched an empty version in {file}.")
    return version


def current_commit(folder: Path) -> str | None:
    """The git commit `folder` is at (short form, with "-dirty" if files in the repo have uncommitted
    changes - like `git describe --dirty`, new files git doesn't track don't count), or None if it isn't in
    a git repo or git isn't installed."""
    def git(*args) -> str | None:
        try:
            result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, encoding="utf-8",
                                    errors="replace")
        except FileNotFoundError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    commit = git("rev-parse", "--short", "HEAD")
    if commit and git("status", "--porcelain", "--untracked-files=no"):
        commit += "-dirty"
    return commit


def write_manifest(path: Path, version: str, builds: dict, stage: str = "", commit: str | None = None) -> None:
    """
    Writes the build manifest at `path`. `builds` maps each platform to its build folder; they're stored
    relative to the manifest. `commit` defaults to the git commit the manifest's folder is at.
    "built_at" is now.
    """
    if not str(version).strip():
        raise ManifestError("The build manifest needs a version.")
    if not builds:
        raise ManifestError("The build manifest needs at least one build.")

    relative_builds = {}
    for platform, folder in builds.items():
        build_dir = Path(folder).resolve()
        if not build_dir.is_dir() or not any(build_dir.iterdir()):
            raise ManifestError(f"The {platform} build folder {build_dir} is missing or empty.")
        try:
            relative_builds[platform] = Path(os.path.relpath(build_dir, path.resolve().parent)).as_posix()
        except ValueError:
            relative_builds[platform] = build_dir.as_posix()  # on another Windows drive: no relative path

    path.parent.mkdir(parents=True, exist_ok=True)
    if commit is None:
        commit = current_commit(path.parent)
        if commit and commit.endswith("-dirty"):
            warn("Uncommitted changes in the repo - this build won't match any commit exactly.")
    manifest = {"manifest_version": MANIFEST_VERSION, "version": str(version).strip(), "stage": stage, "builds": relative_builds,
                "built_at": datetime.datetime.now().isoformat(timespec="seconds"), "commit": commit}
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def load_manifest(path: Path) -> Manifest:
    if not path.is_file():
        raise ManifestError(f"No build manifest at {path}, where [game] manifest in the game's config points. "
                            "Build the game first - your build writes it when it succeeds (`gship manifest`).")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ManifestError(f"{path} isn't valid JSON: {error}")
    if not isinstance(data, dict):
        raise ManifestError(f"{path} isn't a build manifest: it should be a JSON object, {{ ... }}.")

    manifest_version = data.get("manifest_version", 1)
    if not isinstance(manifest_version, int) or isinstance(manifest_version, bool) or manifest_version < 1:
        raise ManifestError(f"{path} has \"manifest_version\": {json.dumps(manifest_version)}, which should be "
                            "a whole number, e.g. 1.")
    if manifest_version > MANIFEST_VERSION:
        raise ManifestError(f"{path} is manifest_version {manifest_version}, from a newer gship than this one, "
                            f"which reads up to {MANIFEST_VERSION}. Update gship: pip install --upgrade gship")

    if not data.get("version"):
        raise ManifestError(f"{path} has no \"version\".")
    if not data.get("builds"):
        raise ManifestError(f"{path} lists no \"builds\".")

    builds = {}
    for platform, folder in data["builds"].items():
        build_dir = (path.parent / folder).resolve()
        if not build_dir.is_dir() or not any(build_dir.iterdir()):
            raise ManifestError(f"The {platform} build folder {build_dir} is missing or empty. "
                                "Build the game again.")
        builds[platform] = build_dir

    return Manifest(path=path, version=str(data["version"]), stage=data.get("stage") or "", builds=builds,
                    built_at=data.get("built_at"), commit=data.get("commit"))

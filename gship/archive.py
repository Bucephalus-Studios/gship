"""Zips a build folder for the stores that take one file (Game Jolt, and itch.io by default)."""

import shutil
import stat
import zipfile
from pathlib import Path

from .tools import IS_WINDOWS


def make_zip(build_dir: Path, zip_path: Path, folder: str, executables: list[str]) -> None:
    """
    Zips `build_dir` with its files inside one folder, `folder`, so unzipping gives players a folder named
    with the game and version rather than loose files.

    Each file keeps its Unix permissions, which unzip and butler restore. Files on Windows have none, so
    they're zipped as ordinary files - except `executables` (paths inside the build), which are always
    marked executable, so a Linux build zipped on Windows still runs.
    """
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(build_dir.rglob("*")):
            if not path.is_file():
                continue
            relative_name = path.relative_to(build_dir).as_posix()
            mode = 0o644 if IS_WINDOWS else stat.S_IMODE(path.stat().st_mode)
            if relative_name in executables:
                mode |= 0o111
            # Zips can't hold dates before 1980: files dated earlier (e.g. by some build tools) get 1980
            entry = zipfile.ZipInfo.from_file(path, f"{folder}/{relative_name}", strict_timestamps=False)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3  # Unix, so the permissions are read
            entry.external_attr = (stat.S_IFREG | mode) << 16
            with open(path, "rb") as source, archive.open(entry, "w") as destination:
                shutil.copyfileobj(source, destination, 1024 * 1024)

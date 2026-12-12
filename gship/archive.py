"""Zips a build folder for the stores that take one file (Game Jolt, and itch.io by default)."""

import shutil
import zipfile
from pathlib import Path


def make_zip(build_dir: Path, zip_path: Path, folder: str, executables: list) -> None:
    """
    Zips `build_dir` with its files inside one folder, `folder`, so unzipping gives players a folder named
    with the game and version rather than loose files. `executables` (paths inside the build) get Unix
    "executable" permissions, which unzip and butler restore - so a Linux build zipped on Windows, whose
    files carry no Unix permissions, still runs.
    """
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(build_dir.rglob("*")):
            if not path.is_file():
                continue
            relative_name = path.relative_to(build_dir).as_posix()
            entry = zipfile.ZipInfo.from_file(path, f"{folder}/{relative_name}")
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3  # Unix, so the permissions below are read
            entry.external_attr = (0o100755 if relative_name in executables else 0o100644) << 16
            with open(path, "rb") as source, archive.open(entry, "w") as destination:
                shutil.copyfileobj(source, destination, 1024 * 1024)

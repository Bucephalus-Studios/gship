"""The zips gship makes for itch.io and Game Jolt."""

import os
import sys
import zipfile

import pytest

from gship.archive import make_zip
from helpers import GAME, ITCH, ship_context


def permissions(info: zipfile.ZipInfo) -> int:
    return (info.external_attr >> 16) & 0o777


def test_files_sit_in_one_folder_named_with_the_release(tmp_path):
    build = tmp_path / "build"
    (build / "data").mkdir(parents=True)
    (build / "mygame").write_text("the game", encoding="utf-8")
    (build / "data" / "level1.dat").write_text("a level", encoding="utf-8")
    zip_path = tmp_path / "out" / "MyGame.zip"
    make_zip(build, zip_path, "MyGame Demo 1.2.0", ["mygame"])

    with zipfile.ZipFile(zip_path) as archive:
        entries = {info.filename: info for info in archive.infolist()}
        assert set(entries) == {"MyGame Demo 1.2.0/mygame", "MyGame Demo 1.2.0/data/level1.dat"}
        assert archive.read("MyGame Demo 1.2.0/data/level1.dat") == b"a level"
    # Listed executables keep Unix "executable" permission, even when zipped on Windows
    assert entries["MyGame Demo 1.2.0/mygame"].create_system == 3
    assert permissions(entries["MyGame Demo 1.2.0/mygame"]) == 0o755
    assert permissions(entries["MyGame Demo 1.2.0/data/level1.dat"]) & 0o111 == 0


def test_files_dated_before_1980_are_zipped(tmp_path):
    """Zips can't hold dates before 1980; such a file is zipped dated 1980 rather than failing."""
    build = tmp_path / "build"
    build.mkdir()
    (build / "old.dat").write_text("old", encoding="utf-8")
    os.utime(build / "old.dat", (86400, 86400))  # 2 January 1970
    zip_path = tmp_path / "MyGame.zip"
    make_zip(build, zip_path, "MyGame", executables=[])
    with zipfile.ZipFile(zip_path) as archive:
        assert archive.getinfo("MyGame/old.dat").date_time[0] == 1980


@pytest.mark.skipif(sys.platform == "win32", reason="Windows files have no Unix permissions to keep")
def test_files_are_zipped_as_executable_or_not(tmp_path):
    """Only 755 or 644, so the zip doesn't depend on this computer's umask (e.g. 002 making files 775)."""
    build = tmp_path / "build"
    build.mkdir()
    for name, mode in (("tool.sh", 0o775), ("readme.txt", 0o664), ("private.cfg", 0o600)):
        (build / name).write_text(name, encoding="utf-8")
        (build / name).chmod(mode)
    zip_path = tmp_path / "MyGame.zip"
    make_zip(build, zip_path, "MyGame", executables=[])  # none listed: executable as on disk

    with zipfile.ZipFile(zip_path) as archive:
        modes = {info.filename: permissions(info) for info in archive.infolist()}
    assert modes == {"MyGame/tool.sh": 0o755, "MyGame/readme.txt": 0o644, "MyGame/private.cfg": 0o644}


def test_zip_names_spell_platforms_properly(make_game):
    ctx = ship_context(make_game(GAME + ITCH, platforms=("macos", "steamdeck")))
    assert ctx.zip_for("macos").name == "MyGame-Demo-1.2.0-macOS.zip"
    assert ctx.zip_for("steamdeck").name == "MyGame-Demo-1.2.0-steamdeck.zip"  # unknown: as written


def test_each_platform_is_zipped_once_per_run(make_game):
    ctx = ship_context(make_game(GAME + ITCH))
    stale = ctx.config.work_dir / "zips" / "MyGame-Demo-1.1.0-Linux.zip"
    stale.parent.mkdir(parents=True)
    stale.write_text("last run's zip", encoding="utf-8")

    ctx.clear_zips()  # what `gship ship` does first
    assert not stale.exists()  # the previous run's zips are gone
    linux = ctx.zip_for("linux")
    assert linux.name == "MyGame-Demo-1.2.0-Linux.zip"
    modified = linux.stat().st_mtime_ns
    assert ctx.zip_for("linux") == linux  # asked again (e.g. by another store): the same zip, not remade
    assert linux.stat().st_mtime_ns == modified

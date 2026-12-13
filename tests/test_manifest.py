"""The build manifest: writing it at the end of a game's build, reading it back, and reading the version."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from gship import ManifestError
from gship.manifest import current_commit, load_manifest, read_version_file, write_manifest


def make_build(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "game").write_text("the game", encoding="utf-8")
    return folder


# ── Writing and reading ───────────────────────────────────────────────────────

def test_round_trip(tmp_path):
    windows = make_build(tmp_path / "export" / "windows")
    path = tmp_path / "release" / "build-manifest.json"
    written = write_manifest(path, " 1.2.0 ", {"windows": windows}, stage="Alpha Demo", commit="abc1234")
    assert written == load_manifest(path)

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["manifest_version"] == 1
    assert data["version"] == "1.2.0"
    assert data["stage"] == "Alpha Demo"
    assert data["builds"] == {"windows": "../export/windows"}  # relative to the manifest
    assert data["commit"] == "abc1234"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", data["built_at"])  # with its time zone

    manifest = load_manifest(path)
    assert manifest.version == "1.2.0"
    assert manifest.builds == {"windows": windows.resolve()}
    assert manifest.label == "Alpha Demo 1.2.0"
    assert manifest.commit == "abc1234"


def test_label_without_a_stage_is_just_the_version(tmp_path):
    path = tmp_path / "build-manifest.json"
    write_manifest(path, "1.2.0", {"linux": make_build(tmp_path / "linux")}, commit="abc1234")
    assert load_manifest(path).label == "1.2.0"


@pytest.mark.parametrize("version, plain", [("1.2.0", True), ("10.0.25", True), ("1.2", False),
                                            ("1.2.0-beta", False), ("v1.2.0", False)])
def test_plain_version(tmp_path, version, plain):
    path = tmp_path / "build-manifest.json"
    write_manifest(path, version, {"linux": make_build(tmp_path / "linux")}, commit="abc1234")
    assert load_manifest(path).is_plain_version is plain


def test_write_refuses_a_missing_or_empty_build(tmp_path):
    (tmp_path / "empty").mkdir()
    for folder in (tmp_path / "missing", tmp_path / "empty"):
        with pytest.raises(ManifestError, match="missing or empty"):
            write_manifest(tmp_path / "build-manifest.json", "1.0.0", {"linux": folder})
    assert not (tmp_path / "build-manifest.json").exists()


def test_write_needs_a_version_and_a_build(tmp_path):
    with pytest.raises(ManifestError, match="needs a version"):
        write_manifest(tmp_path / "m.json", "  ", {"linux": make_build(tmp_path / "linux")})
    with pytest.raises(ManifestError, match="at least one build"):
        write_manifest(tmp_path / "m.json", "1.0.0", {})


def test_load_a_missing_manifest(tmp_path):
    with pytest.raises(ManifestError, match="Build the game first"):
        load_manifest(tmp_path / "build-manifest.json")


@pytest.mark.parametrize("text, problem", [
    ("{not json", "isn't valid JSON"),
    ("[1, 2]", "should be a JSON object"),
    ('{"builds": {"linux": "linux"}}', 'no "version"'),
    ('{"version": "1.0.0"}', 'no "builds"'),
    ('{"manifest_version": "1", "version": "1.0.0", "builds": {"linux": "linux"}}', "should be a whole number"),
    ('{"manifest_version": 2, "version": "1.0.0", "builds": {"linux": "linux"}}',
     "manifest_version 2, from a newer gship than this one, which reads up to 1. Update gship"),
])
def test_load_a_broken_manifest(tmp_path, text, problem):
    make_build(tmp_path / "linux")
    path = tmp_path / "build-manifest.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ManifestError, match=problem):
        load_manifest(path)


def test_a_manifest_without_a_manifest_version_is_version_1(tmp_path):
    """Manifests written before manifest_version existed still load."""
    make_build(tmp_path / "linux")
    path = tmp_path / "build-manifest.json"
    path.write_text('{"version": "1.0.0", "builds": {"linux": "linux"}}', encoding="utf-8")
    assert load_manifest(path).version == "1.0.0"


def test_load_notices_a_build_deleted_since(tmp_path):
    path = tmp_path / "build-manifest.json"
    linux = make_build(tmp_path / "linux")
    write_manifest(path, "1.0.0", {"linux": linux}, commit="abc1234")
    shutil.rmtree(linux)
    with pytest.raises(ManifestError, match="missing or empty"):
        load_manifest(path)


# ── Reading the version from a project file ───────────────────────────────────

@pytest.mark.parametrize("pattern, expected", [
    (r'config/version="(.*)"', "1.4.2"),  # its first group, if it has one
    (r"\d+\.\d+\.\d+", "1.4.2"),          # otherwise the whole match
])
def test_read_version_file(tmp_path, pattern, expected):
    file = tmp_path / "project.godot"
    file.write_text('[application]\nconfig/name="MyGame"\nconfig/version="1.4.2"\n', encoding="utf-8")
    assert read_version_file(file, pattern) == expected


@pytest.mark.parametrize("pattern, problem", [
    (r'version="(.*)"(', "isn't a valid regular expression"),
    (r"nothing like this", "matches nothing"),
    (r'empty="(.*)"', "empty version"),
])
def test_read_version_file_problems(tmp_path, pattern, problem):
    file = tmp_path / "project.godot"
    file.write_text('version="1.4.2"\nempty=""\n', encoding="utf-8")
    with pytest.raises(ManifestError, match=problem):
        read_version_file(file, pattern)


def test_read_version_file_that_is_missing(tmp_path):
    with pytest.raises(ManifestError, match="No version file"):
        read_version_file(tmp_path / "project.godot", "(.*)")


# ── The commit a build was made from ──────────────────────────────────────────

@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_current_commit(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com",
                        *args], check=True, capture_output=True)

    assert current_commit(tmp_path) is None  # not a repo yet
    git("init", "-q")
    (tmp_path / "game.txt").write_text("v1", encoding="utf-8")
    git("add", "game.txt")
    git("commit", "-q", "-m", "first")
    commit = current_commit(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{7,}", commit)

    # A new file git doesn't track (e.g. notes, or the build itself) isn't a change to what was built
    (tmp_path / "notes.txt").write_text("untracked", encoding="utf-8")
    assert current_commit(tmp_path) == commit

    (tmp_path / "game.txt").write_text("v2", encoding="utf-8")
    assert current_commit(tmp_path) == f"{commit}-dirty"

"""Finding the stores' upload tools, and handing them secrets."""

import os
import sys

import pytest

from gship import ShipError
from gship.tools import ToolNotFound, find_program, tool_environment


def find(configured=None):
    return find_program("butler", configured, "[itch] butler", "GSHIP_BUTLER", ("butler",))


def program(path):
    """Makes a stand-in program file, executable."""
    path.touch()
    path.chmod(0o755)
    return path


def test_the_environment_variable_comes_first(tmp_path, monkeypatch):
    from_env, from_config = program(tmp_path / "env-butler"), program(tmp_path / "config-butler")
    monkeypatch.setenv("GSHIP_BUTLER", str(from_env))
    assert find(str(from_config)) == from_env


def test_then_upload_tools_then_the_path(tmp_path, monkeypatch):
    from_config, on_path = program(tmp_path / "config-butler"), program(tmp_path / "path-butler")
    monkeypatch.setattr("gship.tools.shutil.which", lambda name: str(on_path) if name == "butler" else None)
    assert find(str(from_config)) == from_config
    assert find(None) == on_path


def test_not_found_says_how_to_point_gship_at_it():
    with pytest.raises(ToolNotFound, match=r"butler not found\. Set \[itch\] butler in gship's tools.toml.*"
                                           r"GSHIP_BUTLER.*PATH") as error:
        find(None)
    assert isinstance(error.value, ShipError)  # a store that can't ship, not the end of the run
    assert error.value.brief == "not found - set [itch] butler or GSHIP_BUTLER, or put butler on your PATH"


def test_a_wrong_path_says_where_it_came_from(tmp_path, monkeypatch):
    missing = tmp_path / "no-such-butler"
    with pytest.raises(ToolNotFound, match=r"isn't at .*no-such-butler, where \[itch\] butler points\. Fix "
                                           r"\[itch\] butler in gship's tools.toml or this game's override"):
        find(str(missing))
    monkeypatch.setenv("GSHIP_BUTLER", str(missing))
    with pytest.raises(ToolNotFound, match=r"where GSHIP_BUTLER points\. Fix GSHIP_BUTLER in your environment"):
        find(str(missing))


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no executable permission to forget")
def test_a_tool_that_isnt_executable_says_how_to_fix_it(tmp_path):
    butler = tmp_path / "butler"
    butler.write_text("#!/bin/sh\n", encoding="utf-8")
    butler.chmod(0o644)
    with pytest.raises(ToolNotFound, match=r"isn't executable\. Fix it with: chmod \+x"):
        find(str(butler))


def test_tool_environment_adds_only_set_secrets(monkeypatch):
    monkeypatch.setenv("ALREADY_HERE", "yes")
    environment = tool_environment({"BUTLER_API_KEY": "secret", "GJPUSH_TOKEN": None, "EMPTY": ""})
    assert environment["BUTLER_API_KEY"] == "secret"
    assert environment["ALREADY_HERE"] == "yes"
    assert "GJPUSH_TOKEN" not in environment and "EMPTY" not in environment
    assert "BUTLER_API_KEY" not in os.environ  # this process's own environment is untouched

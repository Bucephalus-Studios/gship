"""Finding the stores' upload tools, and handing them secrets."""

import os

import pytest

from gship import ShipError
from gship.tools import find_program, tool_environment


def find(configured=None):
    return find_program("butler", configured, "GSHIP_BUTLER", ("butler",))


def test_the_environment_variable_comes_first(tmp_path, monkeypatch):
    from_env, from_config = tmp_path / "env-butler", tmp_path / "config-butler"
    from_env.touch()
    from_config.touch()
    monkeypatch.setenv("GSHIP_BUTLER", str(from_env))
    assert find(str(from_config)) == from_env


def test_then_upload_tools_then_the_path(tmp_path, monkeypatch):
    from_config, on_path = tmp_path / "config-butler", tmp_path / "path-butler"
    from_config.touch()
    on_path.touch()
    monkeypatch.setattr("gship.tools.shutil.which", lambda name: str(on_path) if name == "butler" else None)
    assert find(str(from_config)) == from_config
    assert find(None) == on_path


def test_not_found_says_how_to_point_gship_at_it(tmp_path, monkeypatch):
    with pytest.raises(ShipError, match="butler not found.*uploadTools.toml.*GSHIP_BUTLER.*PATH"):
        find(None)
    monkeypatch.setenv("GSHIP_BUTLER", str(tmp_path / "no-such-butler"))
    with pytest.raises(ShipError, match="butler not found"):
        find(None)


def test_tool_environment_adds_only_set_secrets(monkeypatch):
    monkeypatch.setenv("ALREADY_HERE", "yes")
    environment = tool_environment({"BUTLER_API_KEY": "secret", "GJPUSH_TOKEN": None, "EMPTY": ""})
    assert environment["BUTLER_API_KEY"] == "secret"
    assert environment["ALREADY_HERE"] == "yes"
    assert "GJPUSH_TOKEN" not in environment and "EMPTY" not in environment
    assert "BUTLER_API_KEY" not in os.environ  # this process's own environment is untouched

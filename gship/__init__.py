"""
gship: uploads a game's packaged builds to the stores it's sold on (Steam, itch.io, GOG, Game Jolt),
using each store's own command-line tool. See README.md.

A build script written in Python can write the build manifest directly, and catch gship's errors:

    from gship import GshipError
    from gship.manifest import write_manifest
"""

from .errors import ConfigError, GshipError, ManifestError, ShipError

__all__ = ["ConfigError", "GshipError", "ManifestError", "ShipError"]

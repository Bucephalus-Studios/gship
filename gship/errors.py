"""What gship raises when it can't carry on. Every message says what to do about the problem."""


class GshipError(Exception):
    """
    Something gship can't carry on past. The message says what to do about it. The `gship` command prints
    it as "Error: ..." and exits; a program calling gship's functions (e.g. a build script calling
    write_manifest()) can catch it.
    """


class ConfigError(GshipError):
    """A problem with the game's config, uploadTools.toml, or the game's override of it."""


class ManifestError(GshipError):
    """A problem with the build manifest: writing it, reading it, its builds, or the version for it."""


class ShipError(GshipError):
    """A store can't be shipped to: something's missing from the config, a tool isn't installed, or an
    upload failed. gship carries on with the other stores."""

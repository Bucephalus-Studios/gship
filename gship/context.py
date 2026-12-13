"""What one shipping run knows: the config, the build manifest, which platforms to ship, and the zips made
so far (shared, so itch.io and Game Jolt don't each zip the same build)."""

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .archive import make_zip
from .config import Config
from .manifest import Manifest

# How platforms are written in zip names; any other platform is written as it is in the manifest
PLATFORM_NAMES = {"windows": "Windows", "linux": "Linux", "macos": "macOS", "mac": "Mac", "osx": "OSX",
                  "web": "Web", "android": "Android", "ios": "iOS"}


@dataclass
class ShipContext:
    config: Config
    manifest: Manifest
    platforms: tuple[str, ...]
    # --allow-partial: ship a store that replaces every platform at once (Steam) with only some of them
    allow_partial: bool = False
    _zips: dict[str, Path] = field(default_factory=dict)

    @property
    def release_name(self) -> str:
        """The game and its version, e.g. "MyGame Early Access 1.1.0"."""
        return f"{self.config.game_name} {self.manifest.label}"

    @property
    def zips_dir(self) -> Path:
        return self.config.work_dir / "zips"

    def clear_zips(self) -> None:
        """Deletes the last run's zips, possibly of another version, so the zips folder holds only this
        run's. Called once, before anything is zipped."""
        shutil.rmtree(self.zips_dir, ignore_errors=True)
        self._zips.clear()

    def zip_for(self, platform: str) -> Path:
        """
        The zip of a platform's build, made the first time it's asked for, e.g.
        MyGame-Early-Access-1.1.0-Linux.zip holding a "MyGame Early Access 1.1.0" folder.
        """
        if platform not in self._zips:
            name = PLATFORM_NAMES.get(platform, platform)
            zip_path = self.zips_dir / f"{self.release_name.replace(' ', '-')}-{name}.zip"
            print(f"Zipping the {platform} build -> {zip_path.name}")
            make_zip(self.manifest.builds[platform], zip_path, self.release_name,
                     self.config.executables.get(platform, []))
            self._zips[platform] = zip_path
        return self._zips[platform]

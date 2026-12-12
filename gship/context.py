"""What one shipping run knows: the config, the build manifest, which platforms to ship, and the zips made
so far (shared, so itch.io and Game Jolt don't each zip the same build)."""

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .archive import make_zip
from .config import Config
from .manifest import Manifest


@dataclass
class ShipContext:
    config: Config
    manifest: Manifest
    platforms: tuple
    # --allow-partial: ship a store that replaces every platform at once (Steam) with only some of them
    allow_partial: bool = False
    _zips: dict = field(default_factory=dict)

    @property
    def release_name(self) -> str:
        """The game and its version, e.g. "CultGame Alpha Demo 1.1.0"."""
        return f"{self.config.game_name} {self.manifest.label}"

    def zip_for(self, platform: str) -> Path:
        """
        The zip of a platform's build, made the first time it's asked for, e.g.
        CultGame-Alpha-Demo-1.1.0-Linux.zip holding a "CultGame Alpha Demo 1.1.0" folder.
        """
        if platform not in self._zips:
            zips_dir = self.config.work_dir / "zips"
            if not self._zips and zips_dir.exists():
                shutil.rmtree(zips_dir)  # the previous run's zips, possibly of another version
            zip_path = zips_dir / f"{self.release_name.replace(' ', '-')}-{platform.capitalize()}.zip"
            print(f"Zipping the {platform} build -> {zip_path.name}")
            make_zip(self.manifest.builds[platform], zip_path, self.release_name,
                     self.config.executables.get(platform, []))
            self._zips[platform] = zip_path
        return self._zips[platform]

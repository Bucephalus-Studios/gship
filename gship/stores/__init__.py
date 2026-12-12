"""Every store gship can ship to, keyed by its table in gship-config.toml, in shipping order."""

from .gamejolt import GameJolt
from .gog import Gog
from .itch import Itch
from .steam import Steam

STORES = {store.key: store for store in (Steam, Itch, Gog, GameJolt)}

"""What gship prints and asks."""

import sys

from .errors import GshipError


def warn(message: str) -> None:
    print(f"Warning: {message}", file=sys.stderr)


def section(title: str) -> None:
    print()
    print(f"==================== {title} ====================")


def confirm(question: str) -> bool:
    """Asks a y/N question. Anything but "y" means no."""
    try:
        return input(f"{question} (y/N) ").strip().lower() == "y"
    except EOFError:  # nobody at a keyboard, e.g. on a build server
        raise GshipError("No one can answer that here (there's no keyboard input). To ship without being "
                         "asked, pass --yes (-y).")

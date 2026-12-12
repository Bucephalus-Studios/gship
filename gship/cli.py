"""
The `gship` command:

    gship init            makes a gship-config.toml for your game, in this folder
    gship upload-tools    makes or shows uploadTools.toml, and which upload tools gship finds
    gship manifest ...    writes the build manifest, as the last step of your game's build
    gship ship ...        ships the build to every store in your game's config

Shipping reads the config and build manifest, checks every store before anything is uploaded, shows the
plan, asks once, then ships each store - carrying on past one that fails, so a problem with one store
never holds up the others - and sums up at the end.
"""

import argparse
import sys
from importlib import metadata, resources
from pathlib import Path

from .config import (CONFIG_NAME, OVERRIDE_NAME, config_path, find_config, load_config, manifest_location,
                     read_toml, read_upload_tools, upload_tools_path)
from .context import ShipContext
from .manifest import load_manifest, read_version_file, write_manifest
from .stores import STORES
from .tools import ConfigError, GshipError, ShipError, confirm, section


def template(name: str) -> str:
    return resources.files(__package__).joinpath("templates", name).read_text(encoding="utf-8")


def installed_version() -> str:
    try:
        return metadata.version("gship")
    except metadata.PackageNotFoundError:
        return "(not installed)"


# ── gship init ──────────────────────────────────────────────────────────

def init_command(args: argparse.Namespace) -> None:
    path = args.folder.resolve() / CONFIG_NAME
    if path.exists():
        raise GshipError(f"{path} already exists.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(CONFIG_NAME), encoding="utf-8")
    print(f"Made {path}")
    print("Fill it in and commit it. gship finds it from this folder or any folder inside it.")
    print(f"Git-ignore {OVERRIDE_NAME} and gship's work folder (see [game] work_dir).")


# ── gship upload-tools ──────────────────────────────────────────────────

def upload_tools_command(args: argparse.Namespace) -> None:
    path = upload_tools_path()
    if path.exists():
        print(f"gship's upload tools: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template("uploadTools.toml"), encoding="utf-8")
        print(f"Made {path}")
        print("Fill in where each store's upload tool is on this computer.")
    settings = read_upload_tools(path, STORES)

    # Inside a game's folder, show what that game would use, its override included
    game_config = find_config(Path.cwd())
    override_path = game_config.parent / OVERRIDE_NAME if game_config else None
    if override_path and override_path.is_file():
        print(f"With this game's override: {override_path}")
        for key, table in read_upload_tools(override_path, STORES).items():
            settings[key] = {**settings.get(key, {}), **table}

    print()
    for key, store in STORES.items():
        try:
            print(f"  {store.title} ({store.tool}): {store().find_tool(settings.get(key, {}))}")
        except ShipError as error:
            print(f"  {store.title} ({store.tool}): {error}")


# ── gship manifest ──────────────────────────────────────────────────────

def manifest_command(args: argparse.Namespace) -> None:
    builds = {}
    for build in args.build:
        platform, separator, folder = build.partition("=")
        if not separator or not platform or not folder:
            raise GshipError(f"--build {build!r} should be PLATFORM=FOLDER, e.g. linux=export/linux.")
        builds[platform] = Path(folder)

    if args.version_file:
        if not args.version_pattern:
            raise GshipError("--version-file needs --version-pattern, saying where in the file the version is.")
        version = read_version_file(args.version_file, args.version_pattern)
    else:
        version = args.version

    # Written where the game's config says, so its location is only ever set there
    output = args.output
    if not output:
        path = config_path(args.config)
        output = manifest_location(path, read_toml(path).get("game", {}))

    write_manifest(output, version, builds, stage=args.stage, commit=args.commit)
    label = f"{args.stage} {version}".strip()
    print(f"Wrote {output}: {label}, {', '.join(builds)}")


# ── gship ship ──────────────────────────────────────────────────────────

def ship_command(args: argparse.Namespace) -> None:
    config = load_config(config_path(args.config), STORES)
    manifest = load_manifest(config.manifest_path)

    platforms = tuple(args.platforms or manifest.builds)
    unbuilt = [platform for platform in platforms if platform not in manifest.builds]
    if unbuilt:
        raise GshipError(f"The build manifest has no {', '.join(unbuilt)} build. "
                         f"It has: {', '.join(manifest.builds)}.")
    ctx = ShipContext(config, manifest, platforms, args.allow_partial)

    unknown = [key for key in config.stores if key not in STORES]
    if unknown:
        raise ConfigError(f"Unknown store tables in {config.path.name}: {', '.join(unknown)}. "
                          f"gship knows: {', '.join(STORES)}.")
    unconfigured = [key for key in args.stores or () if key not in config.stores]
    if unconfigured:
        raise ConfigError(f"{config.path.name} has no [{'], ['.join(unconfigured)}] table.")
    stores = [store() for key, store in STORES.items() if key in (args.stores or config.stores)]
    if not stores:
        raise ConfigError(f"{config.path.name} has no store tables, e.g. [steam] or [itch].")

    # ── Check every store before uploading anything ───────────────────────────
    print()
    print(f"Shipping {ctx.release_name} ({', '.join(platforms)})")
    print(f"  config: {config.path}")
    built = ", ".join(filter(None, [manifest.built_at and f"built {manifest.built_at}",
                                    manifest.commit and f"from commit {manifest.commit}"]))
    if built:
        print(f"  {built}")
    ready, problems = [], []
    for store in stores:
        try:
            plan = store.prepare(ctx)
        except ShipError as error:
            problems.append(store)
            print(f"\n{store.title}: CAN'T SHIP - {error}")
            continue
        ready.append(store)
        print(f"\n{store.title}:")
        print("\n".join(plan))

    if not ready:
        raise GshipError("Nothing to ship - fix the problems above.")
    print()
    question = f"Ship to {', '.join(store.title for store in ready)}?"
    if problems:
        question = f"Ship to the stores that are ready ({', '.join(store.title for store in ready)})?"
    if not confirm(question):
        print("Cancelled.")
        return

    # ── Ship ──────────────────────────────────────────────────────────────────
    results = {}
    for store in ready:
        section(store.title)
        try:
            results[store.title] = (True, store.ship(ctx))
        except ShipError as error:
            results[store.title] = (False, [str(error)])

    section("Summary")
    for store_title, (succeeded, lines) in results.items():
        print(f"{store_title}: {'shipped' if succeeded else 'FAILED'}")
        for line in lines:
            print(f"  {line}")
    for store in problems:
        print(f"{store.title}: not shipped (see the problem above)")
    if problems or not all(succeeded for succeeded, _ in results.values()):
        sys.exit(1)


# ── Arguments ─────────────────────────────────────────────────────────────────

def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="gship", description="Uploads your game's builds to Steam, itch.io, GOG and Game Jolt.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {installed_version()}")
    commands = parser.add_subparsers(metavar="COMMAND", required=True)
    config_help = (f"the game's {CONFIG_NAME} (default: GSHIP_CONFIG, or the one in this folder or the "
                   "nearest folder above it, up to the repo root)")

    command = commands.add_parser("init", help=f"make a {CONFIG_NAME} for your game")
    command.add_argument("folder", nargs="?", type=Path, default=Path("."),
                         help="where to make it (default: this folder)")
    command.set_defaults(handler=init_command)

    command = commands.add_parser("upload-tools",
                                  help="make or show uploadTools.toml, and which upload tools gship finds")
    command.set_defaults(handler=upload_tools_command)

    command = commands.add_parser("manifest", help="write the build manifest, at the end of your game's build")
    command.add_argument("--build", action="append", required=True, metavar="PLATFORM=FOLDER",
                         help="a platform's build folder, e.g. linux=export/linux (repeat for each platform)")
    version = command.add_mutually_exclusive_group(required=True)
    version.add_argument("--version", help="the version, e.g. 1.2.0")
    version.add_argument("--version-file", type=Path, help="a project file the version is written in")
    command.add_argument("--version-pattern",
                         help="with --version-file: a regular expression matching the version in it; its first "
                              "group is the version, e.g. 'config/version=\"(.*)\"'")
    command.add_argument("--stage", default="", help="e.g. \"Early Access\" (default: none, a full release)")
    command.add_argument("--commit", help="the commit it was built from (default: asks git)")
    command.add_argument("--output", type=Path,
                         help=f"where to write it (default: [game] manifest in the game's {CONFIG_NAME})")
    command.add_argument("--config", type=Path, help=config_help)
    command.set_defaults(handler=manifest_command)

    command = commands.add_parser("ship", help="ship the build to the stores in your game's config")
    command.add_argument("--config", type=Path, help=config_help)
    command.add_argument("--stores", nargs="+", choices=STORES, metavar="STORE",
                         help=f"ship only to these: {', '.join(STORES)} (default: every store in the config)")
    command.add_argument("--platforms", nargs="+", metavar="PLATFORM",
                         help="ship only these of the manifest's builds (default: all of them)")
    command.add_argument("--allow-partial", action="store_true",
                         help="let Steam upload a build missing some platforms, for a test you won't set live")
    command.set_defaults(handler=ship_command)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    # Print each line as it's written, so gship's output stays in order with the store tools it runs
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    args = parse_arguments(argv)
    try:
        args.handler(args)
    except GshipError as error:
        print(f"\nError: {error}", file=sys.stderr)
        sys.exit(1)

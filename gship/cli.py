"""
The `gship` command:

    gship [options]       inside a game's folder: the same as `gship ship [options]`
    gship init            makes a gship-config.toml for your game, in this folder
    gship setup-tools     makes or shows tools.toml, and which upload tools gship finds
    gship manifest ...    writes the build manifest, as the last step of your game's build
    gship ship ...        ships the build to the stores in your game's config

Shipping reads the config and build manifest, checks every store before anything is uploaded, shows the
plan, asks once, then ships each store - carrying on past one that fails, so a problem with one store
never holds up the others - and sums up at the end.
"""

import argparse
import os
import re
import sys
from importlib import metadata, resources
from pathlib import Path

from .config import (CONFIG_NAME, OVERRIDE_NAME, config_path, find_config, load_config, manifest_location,
                     read_toml, read_upload_tools, upload_tools_path)
from .console import confirm, section
from .context import ShipContext
from .errors import ConfigError, GshipError, ShipError
from .manifest import load_manifest, read_version_file, write_manifest
from .stores import STORES
from .stores.base import Store
from .tools import ToolNotFound


def template(name: str) -> str:
    return resources.files(__package__).joinpath("templates", name).read_text(encoding="utf-8")


def installed_version() -> str:
    try:
        return metadata.version("gship")
    except metadata.PackageNotFoundError:
        return "(not installed)"


# ── gship init ────────────────────────────────────────────────────────────────

def init_command(args: argparse.Namespace) -> None:
    path = args.folder.resolve() / CONFIG_NAME
    if path.exists():
        raise GshipError(f"{path} already exists.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(CONFIG_NAME), encoding="utf-8")
    print(f"Made {path}")
    print("Fill it in and commit it. gship finds it from this folder or any folder inside it.")
    print(f"Git-ignore {OVERRIDE_NAME} and gship's work folder (see [game] work_dir).")


# ── gship setup-tools ─────────────────────────────────────────────────────────

def hide_secrets(text: str) -> str:
    """tools.toml as it's shown, with the value of every secret setting (API keys, tokens) hidden, so
    it's safe to show while streaming or in a build server's logs."""
    names = "|".join(sorted({name for store in STORES.values() for name in store.upload_tool_secrets}))
    return re.sub(rf'^(\s*(?:{names})\s*=\s*)(["\']).+?\2', r"\1\2(hidden)\2", text, flags=re.MULTILINE)


def setup_tools_command(args: argparse.Namespace) -> None:
    path = upload_tools_path()
    if path.exists():
        print(f"Your tools file is already set up at {path}")
        print("Delete it to make a fresh one with `gship setup-tools`.")
        print()
        print(hide_secrets(path.read_text(encoding="utf-8")).rstrip())
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template("tools.toml"), encoding="utf-8")
        print(f"Made your tools file: {path}")
        print()
        print("Next:")
        print("  1. Download the upload tool of each store you ship to "
              "(where to get each: https://github.com/Bucephalus-Studios/gship#steam).")
        print("  2. Open the file above and fill in where each tool is. Its comments explain each setting.")
        print("  3. Run `gship setup-tools` again to check gship finds them.")
        print("It's shared by all projects on this computer.")
    settings = read_upload_tools(path, STORES)

    # Inside a game's folder, show what that game would use, its override included
    game_config = find_config(Path.cwd())
    override_path = game_config.parent / OVERRIDE_NAME if game_config else None
    if override_path and override_path.is_file():
        print(f"With this game's override: {override_path}")
        for key, table in read_upload_tools(override_path, STORES).items():
            settings[key] = {**settings.get(key, {}), **table}

    print()
    print("The upload tools gship finds:")
    for key, store in STORES.items():
        try:
            print(f"  {store.title} ({store.tool}): {store().find_tool(settings.get(key, {}))}")
        except ToolNotFound as error:
            print(f"  {store.title} ({store.tool}): {error.brief}")


# ── gship manifest ────────────────────────────────────────────────────────────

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

    manifest = write_manifest(output, version, builds, stage=args.stage, commit=args.commit)
    print(f"Wrote {output}: {manifest.label}, {', '.join(manifest.builds)}")


# ── gship ship ────────────────────────────────────────────────────────────────

def ship_command(args: argparse.Namespace) -> None:
    config = load_config(config_path(args.config), STORES)
    manifest = load_manifest(config.manifest_path)

    # What to ship: what -s / -p say, else the config's [ship] defaults, else everything
    platforms = tuple(args.platforms or config.default_platforms or manifest.builds)
    unbuilt = [platform for platform in platforms if platform not in manifest.builds]
    if unbuilt:
        raise GshipError(f"The build manifest has no {', '.join(unbuilt)} build. "
                         f"It has: {', '.join(manifest.builds)}.")
    ctx = ShipContext(config, manifest, platforms, args.allow_partial)
    for platform in platforms:
        build = manifest.builds[platform]
        absent = [name for name in config.executables.get(platform, []) if not (build / name).is_file()]
        if absent:
            raise ConfigError(f"[game] executables in {config.path.name} lists {', '.join(absent)} for "
                              f"{platform}, but there's no such file in the {platform} build ({build}). They're "
                              "paths inside the build folder, e.g. executables = { linux = [\"mygame\"] }")

    unconfigured = [key for key in args.stores or () if key not in config.stores]
    if unconfigured:
        raise ConfigError(f"{config.path.name} has no [{'], ['.join(unconfigured)}] table.")
    chosen = args.stores or config.default_stores or config.stores
    stores = [store() for key, store in STORES.items() if key in chosen]
    if not stores:
        raise ConfigError(f"{config.path.name} has no store tables, e.g. [steam] or [itch].")

    # ── Check every store before uploading anything ───────────────────────────
    print()
    print(f"Shipping {ctx.release_name} ({', '.join(platforms)})")
    if args.dry_run:
        print("  DRY RUN - nothing will be uploaded")
    print(f"  config: {config.path}")
    defaults = [f"{name} {', '.join(values)}"
                for name, given, values in (("stores", args.stores, config.default_stores),
                                            ("platforms", args.platforms, config.default_platforms))
                if values and not given]
    if defaults:
        print(f"  {' and '.join(defaults)}: the defaults in [ship]")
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
        experimental = " (experimental - never yet tested with a real upload)" if store.experimental else ""
        print(f"\n{store.title}{experimental}:")
        print("\n".join(plan))

    if not ready:
        raise GshipError("Nothing to ship - fix the problems above.")
    if args.dry_run:
        ctx.clear_zips()
        dry_run(ctx, ready, problems)
        return
    print()
    question = f"Ship to {', '.join(store.title for store in ready)}?"
    if problems:
        question = f"Ship to the stores that are ready ({', '.join(store.title for store in ready)})?"
    if not args.yes and not confirm(question):
        print("Cancelled.")
        return

    # ── Ship ──────────────────────────────────────────────────────────────────
    ctx.clear_zips()
    results = []  # (store title, what happened, lines to show under it)
    for index, store in enumerate(ready):
        section(store.title)
        try:
            results.append((store.title, "shipped", store.ship(ctx)))
        except ShipError as error:
            results.append((store.title, "FAILED", [str(error)]))
        except KeyboardInterrupt:
            # Ctrl-C reaches the store's tool too, so it stops; say what did and didn't ship
            results.append((store.title, "STOPPED (Ctrl-C)",
                            ["Some of it may have been uploaded. Check the store before shipping again."]))
            results += [(later.title, "not shipped (Ctrl-C)", []) for later in ready[index + 1:]]
            break

    section("Summary")
    for store_title, outcome, lines in results:
        print(f"{store_title}: {outcome}")
        for line in lines:
            print(f"  {line}")
    for store in problems:
        print(f"{store.title}: not shipped (see the problem above)")
    if problems or any(outcome != "shipped" for _, outcome, _ in results):
        sys.exit(1)


def dry_run(ctx: ShipContext, ready: list[Store], problems: list[Store]) -> None:
    """
    Makes what shipping would upload (zips, Steam build scripts) and shows the commands that would upload
    it - without running any store's tool. It never calls a store's ship(), which is what runs them.
    """
    failed = []
    for store in ready:
        section(f"{store.title} (dry run)")
        try:
            commands = store.commands(ctx)
        except ShipError as error:
            failed.append(store)
            print(f"CAN'T SHIP - {error}")
            continue
        for command in commands:
            print(f"Would run: {command.describe()}")
            if command.secret_names():
                print(f"  with {', '.join(command.secret_names())} set in its environment (not shown)")

    section("Dry run finished")
    print("Nothing was uploaded, and no store's tool was run.")
    print(f"What gship made for the upload is in {ctx.config.work_dir}")
    if problems or failed:
        sys.exit(1)


# ── Arguments ─────────────────────────────────────────────────────────────────

def make_parser() -> argparse.ArgumentParser:
    # Plain `gship` takes ship's options (see main()), so the help shows both forms and the most used options
    parser = argparse.ArgumentParser(
        prog="gship", formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="%(prog)s [SHIP OPTIONS]    ship the game in this folder (the same as `gship ship`)\n"
              "       %(prog)s COMMAND ...",
        description="Uploads your game's builds to Steam, itch.io, GOG and Game Jolt.",
        epilog="ship options, the most used (all of them: gship ship --help):\n"
               "  --dry-run          check everything and show what would be uploaded, uploading nothing\n"
               "  -y, --yes          ship without asking first\n"
               "  -s STORE ...       ship only to some stores: steam, itch, gog, gamejolt\n"
               "  -p PLATFORM ...    ship only some of the build's platforms\n\n"
               "Start with `gship init` in your game's folder. More: https://github.com/Bucephalus-Studios/gship")
    parser.add_argument("--version", action="version", version=f"%(prog)s {installed_version()}")
    # prog: each command's usage starts "gship ship", not with the custom usage above
    commands = parser.add_subparsers(metavar="COMMAND", prog="gship")
    config_help = (f"the game's {CONFIG_NAME} (default: GSHIP_CONFIG, or the one in this folder or the "
                   "nearest folder above it, up to the repo root)")

    command = commands.add_parser("init", help=f"make a {CONFIG_NAME} for your game")
    command.add_argument("folder", nargs="?", type=Path, default=Path("."),
                         help="where to make it (default: this folder)")
    command.set_defaults(handler=init_command)

    command = commands.add_parser("setup-tools",
                                  help="make or show gship's tools.toml, and which upload tools gship finds")
    command.set_defaults(handler=setup_tools_command)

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
    command.add_argument("-c", "--config", type=Path, help=config_help)
    command.set_defaults(handler=manifest_command)

    command = commands.add_parser("ship", help="ship the build to the stores in your game's config (what plain "
                                               "`gship` does)")
    command.add_argument("-c", "--config", type=Path, help=config_help)
    command.add_argument("-s", "--stores", nargs="+", choices=STORES, metavar="STORE",
                         help=f"ship only to these: {', '.join(STORES)} (default: [ship] stores in the config, "
                              "else every store in it)")
    command.add_argument("-p", "--platforms", nargs="+", metavar="PLATFORM",
                         help="ship only these of the manifest's builds (default: [ship] platforms in the "
                              "config, else every build)")
    command.add_argument("-y", "--yes", action="store_true", help="ship without asking first")
    command.add_argument("--dry-run", action="store_true",
                         help="check everything and make what would be uploaded, but upload nothing: no store's "
                              "tool is run")
    command.add_argument("--allow-partial", action="store_true",
                         help="let Steam upload a build missing some platforms, for a test you won't set live")
    command.set_defaults(handler=ship_command)
    return parser


def main(argv: list[str] | None = None) -> None:
    # Print each line as it's written, so gship's output stays in order with the store tools it runs
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    parser = make_parser()
    argv = sys.argv[1:] if argv is None else list(argv)
    # `gship -y`, `gship --dry-run`...: gship's own options aside, options with no command are ship's
    if argv and argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
        argv.insert(0, "ship")
    args = parser.parse_args(argv)
    if not hasattr(args, "handler"):
        # Bare `gship`: ship, inside a game's folder; anywhere else, say how to start
        if not (os.environ.get("GSHIP_CONFIG") or find_config(Path.cwd())):
            parser.print_help()
            print(f"\nThere's no {CONFIG_NAME} in this folder or the folders above it. Run gship inside your "
                  "game's folder, or make one with `gship init`.")
            return
        args = parser.parse_args(["ship"])
    try:
        args.handler(args)
    except GshipError as error:
        print(f"\nError: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:  # Ctrl-C before shipping started, e.g. at the question: nothing was uploaded
        print("\nCancelled.")
        sys.exit(130)  # the usual exit code for Ctrl-C
    except BrokenPipeError:
        # What gship prints stopped being read, e.g. `gship setup-tools | head`: stop quietly, not with a
        # traceback. Python's own recipe: stdout goes nowhere, so flushing it on the way out can't fail again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)

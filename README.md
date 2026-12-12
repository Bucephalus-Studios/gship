# gship

A handy tool which uploads game builds to multiple online stores all at once. Oneshot your game build uploads!

| Store | Tool |
|---|---|
| Steam | steamcmd, from the Steamworks SDK |
| itch.io | butler |
| GOG | Pipeline Builder |
| Game Jolt | gjpush |

All of these stores have their own upload documentation, and that's annoying. We've handled that all for you here by putting it into a black box. Here's all you have to do:


1. Create a **config file** for your game with 'gship init'
2. Edit your your own build scripts so they create a **build manifest** file that matches with the sample 
[show sample filesystem for project using gship]
3. Run 'gship ship' to ship your game to all of the stores you set up in the config file

## Install

Use pip[link to pip] to install gship with:
'pip gship'

## Shipping

```
python ship.py --config path/to/config.toml
```

1. It reads the config and the build manifest.
2. It checks every store in the config before uploading anything: tools installed, ids set, builds
   present. It prints what it will upload where, and any store it can't ship to and why.
3. It asks once, then ships each store that's ready. A store that fails doesn't stop the others.
4. It sums up, including what's left to do by hand (e.g. setting a Steam build live).

| Option | |
|---|---|
| `--config <file>` | The config file. Default: the `GSHIP_CONFIG` environment variable, or `config.toml` in the current folder. |
| `--stores itch steam ...` | Ship only to some of the config's stores: `steam`, `itch`, `gog`, `gamejolt`. |
| `--platforms linux ...` | Ship only some of the manifest's builds. |
| `--allow-partial` | Let Steam upload a build missing some platforms (see "Steam"). |

### Running it from your game's own script

So you never type `--config`, your game can have its own small `ship.py` that runs gship with
its config. All the options above still work:

```python
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "gship"))   # wherever gship is

from gship.cli import run

if __name__ == "__main__":
    run(default_config=HERE / "config.toml")
```

## The build manifest (written by your build)

Your build writes this JSON file every time it succeeds, with gship's own helper (see "Writing
the manifest"). It's the whole hand-off between the build and gship:

```json
{
  "version": "1.1.0",
  "stage": "Alpha Demo",
  "builds": { "windows": "windows/mygame", "linux": "linux/mygame" },
  "built_at": "2026-11-02T10:14:00",
  "commit": "3ca7c646"
}
```

- `version` (required): the version number.
- `stage` (optional): e.g. `Alpha Demo`. Leave it out for a full release. Players see the version as
  "stage version", e.g. `Alpha Demo 1.1.0`, or just `1.1.0`.
- `builds` (required): each platform's build folder, relative to the manifest. Platform names are
  yours to choose; use the same names in the config.
- `built_at`, `commit` (optional): only shown before shipping, so you can tell builds apart.

Have the build delete the manifest when it starts and write it only once everything has succeeded, so
a failed build can never be shipped.

### Writing the manifest

Add one step to the end of your build that runs `make_manifest.py`, telling it where each platform's
build is and the version. `built_at` is filled in for you, and so is `commit` if the project is in git.

The version can be given:

```
python make_manifest.py --output export/build-manifest.json \
    --build windows=export/windows --build linux=export/linux \
    --version 1.2.0 --stage "Early Access"
```

or read from a file in your project, so it's only ever set in one place. `--version-pattern` is a
regular expression matching the version in that file; its first group (the part in brackets) is the
version:

```
python make_manifest.py --output export/build-manifest.json \
    --build windows=export/windows --build linux=export/linux \
    --version-file project.godot --version-pattern 'config/version="(.*)"'
```

| Option | |
|---|---|
| `--output <file>` | Where to write the manifest. Default: `build-manifest.json` in the current folder. |
| `--build <platform>=<folder>` | A platform's build folder. Repeat it for each platform. |
| `--version <version>` | The version, e.g. `1.2.0`. |
| `--version-file <file>` + `--version-pattern <regex>` | Or read the version from a project file. |
| `--stage <stage>` | Optional, e.g. `"Early Access"`. Leave it out for a full release. |
| `--commit <commit>` | Optional. Default: asks git. |

**A build written in Python** can call the same code directly instead:

```python
from gship.manifest import write_manifest

write_manifest(Path("export/build-manifest.json"), "1.2.0",
               {"windows": Path("export/windows"), "linux": Path("export/linux")}, stage="Early Access")
```

CultGame's `shipping/package.py` does this: it reads its own version (spread across several constants
in `Version.hpp`) and passes it in.

**TODO:** recipes for writing the manifest from each engine's build - where Godot, Unity and Unreal
keep the version (and the `--version-pattern` for each), and how to run `make_manifest.py` after their
command-line builds. Engines that only export from the editor run it by hand after exporting.

## The config file (written by you)

`config.toml` holds the game's store settings. It's [TOML](https://toml.io): `[section]` headings,
`key = value` lines, and `#` comments. Copy `example.config.toml`, which explains every setting, and
commit it with your game. Paths in it are relative to the file.

Leave out the section of any store you don't ship to; `ship.py` ships to every store that has one.

### Secrets and this machine's tool paths

These never go in `config.toml`. Most stores' tools keep their own sign-in on the machine:

| Store | Sign-in | Set up with |
|---|---|---|
| Steam | steamcmd remembers it after the first sign-in and Steam Guard code | the first upload |
| itch.io | butler's own credentials file | `butler login` |
| GOG | Pipeline Builder remembers it after the first sign-in | the first upload |
| Game Jolt | `GJPUSH_TOKEN`, or `~/.gj/credentials.json` | you, once |

Anything else machine-specific goes in **`config.local.toml`** beside `config.toml`. **Git-ignore it.**
Its sections are laid over `config.toml`'s:

```toml
[steam]
sdk = "/home/me/Programs/steamworks-sdk-1.65"

[itch]
butler = "/home/me/Programs/butler/butler"
api_key = "..."   # optional, instead of "butler login" (e.g. on a build server)

[gog]
pipeline_builder = "/home/me/Programs/gog/GOGGalaxyPipelineBuilder"

[gamejolt]
gjpush = "/home/me/Programs/gjpush"
token = "..."     # optional, instead of GJPUSH_TOKEN
```

gship hands secrets to the tools through environment variables, never on the command line, where
other users of the machine could see them.

### Finding the tools

Each tool is found from its environment variable first, then `config.local.toml`, then the `PATH`:

| Tool | Environment variable | `config.local.toml` | On the `PATH` as |
|---|---|---|---|
| steamcmd | `GSHIP_STEAMCMD` (the program) | `[steam] sdk` (the SDK folder) | `steamcmd` |
| butler | `GSHIP_BUTLER` | `[itch] butler` | `butler` |
| Pipeline Builder | `GSHIP_GOG_PIPELINE_BUILDER` | `[gog] pipeline_builder` | `GOGGalaxyPipelineBuilder` |
| gjpush | `GSHIP_GJPUSH` | `[gamejolt] gjpush` | `gjpush` |

Keep them outside your repo: they're large, separately licensed, and update on their own schedule.

## What gship makes

In `work_dir` (by default a `gship` folder beside the manifest; git-ignore it):

- **Zips**, for Game Jolt and (by default) itch.io, e.g. `MyGame-Alpha-Demo-1.1.0-Linux.zip`. The files
  sit inside one folder named `MyGame Alpha Demo 1.1.0`, so players unzip a folder named with the
  version rather than loose files. Files listed in `[game] executables` keep their Unix "executable"
  permission, even when zipped on Windows.
- **Steam build scripts** (`.vdf`), written from the config for every upload. There are none to keep
  by hand.

## Steam

1. Download the Steamworks SDK from <https://partner.steamgames.com/downloads/list> (partner sign-in)
   and unzip it outside your repo. Point `[steam] sdk` in `config.local.toml` at it.
2. On Linux, unzipping can drop the "executable" permission. If steamcmd fails with "Permission
   denied", run `chmod -R +x tools/ContentBuilder/builder_linux` inside the SDK folder.
3. The `user` account needs permission to upload builds for the app on Steamworks. The first upload on
   a machine asks for its password and a Steam Guard code; steamcmd remembers the sign-in after that.

- The build is labelled e.g. `MyGame Alpha Demo 1.1.0` on the Steamworks Builds page.
- **It's uploaded but not live.** Set it live on the Builds page after checking it lists every depot.
- **Every platform ships together.** A Steam build holds all its depots, and setting it live switches
  every platform on that branch to it. A build missing a platform would leave that platform's players
  with nothing, so gship refuses one. `--allow-partial` allows it for a test upload you won't
  set live (e.g. to a private branch).

## itch.io

1. Download butler from <https://itchio.itch.io/butler> and unzip it outside your repo. Keep the files
   that come with it in the same folder; on Windows it needs `7z.dll` and `c7zip.dll`.
2. Sign in once: `butler login` (it opens a browser). `butler logout` removes the sign-in.

- Each platform goes to its own channel, labelled with the version. **It goes live as soon as itch.io
  processes it.** `butler status <project>` shows progress.
- butler uploads only what changed since the last push, zipped or not. (The versioned folder in the zip
  is renamed each release, but butler matches file contents, not names.)
- **The download's name can't include the version (yet).** itch.io names a pushed download after the
  game and channel (e.g. `mygame-linux.zip`), whatever the zip is called. The version shows on the
  game's page and on the folder inside the zip. Putting the version in the channel name would work
  around it, but every release would then be a new upload rather than an update, losing patching for
  itch app players and leaving old uploads to hide by hand.
  **TODO:** if butler or itch.io adds a way to set a pushed upload's filename, use the zip's name.
- **Switching from web uploads:** butler can't take over a file uploaded through the website. The first
  push to each channel creates a new download; then hide or delete the old manual uploads.

## GOG

GOG only gives access to its upload tools once it accepts a game.

1. On the GOG Developer Portal, download **Build Creator** and **Pipeline Builder** from GOG GALAXY
   Components (Windows and Linux versions exist). If they aren't listed, the account has no access yet.
2. Unzip Pipeline Builder outside your repo. On Linux, `chmod +x GOGGalaxyPipelineBuilder`.
3. In Build Creator, make one project per platform, with that platform's build folder as the game
   folder, and save them where `[gog] project_files` points. GOG recommends making them with Build
   Creator rather than by hand.
4. The first upload asks for the GOG account's sign-in.

- Project files can hold the product's client secret: **git-ignore them** and copy them between
  machines privately.
- Each build is labelled with the version, overriding the project file's `versionName`.
- **Pipeline Builder can't publish to Master** or any public branch. Publish on the Developer Portal
  (Build & Branches). `[gog] branch` publishes to a private branch for testing.
- GOG Galaxy doesn't run on Linux. GOG makes Linux installers from the build on Master, and only offers
  them once the game is released.

## Game Jolt

gjpush is Game Jolt's own uploader, but its README calls it experimental and says tokens only go to
testers, and its last release was in 2021. Ask Game Jolt for a token before relying on it.

1. Download gjpush from <https://github.com/gamejolt/cli/releases> and unzip it outside your repo.
2. Give it the token: `GJPUSH_TOKEN`, `~/.gj/credentials.json` (`{"token": "..."}`), or `[gamejolt]
   token` in `config.local.toml`.
3. Make the game and a package on Game Jolt, and put their ids in `[gamejolt]` (they're in the URL of
   the package's page).

- Every platform's zip goes into one release, numbered with the version. Game Jolt needs plain `x.y.z`
  versions; the stage isn't part of it.
- Game Jolt keeps the zips' names, so players download e.g. `MyGame-Alpha-Demo-1.1.0-Windows.zip`.
- gjpush doesn't say which platform a build is for. Check each build is marked on the package's page,
  and that the release is published.
- Keep a demo and the full game in separate packages: a package's releases are ordered by version, and
  the full game usually starts again at `1.0.0`.

## Layout

| | |
|---|---|
| `ship.py` | Ships to the stores |
| `make_manifest.py` | Writes the build manifest, at the end of your build |
| `example.config.toml` | A config to copy, explaining every setting |
| `gship/cli.py` | What `ship.py` runs: check, plan, ask, ship, sum up |
| `gship/config.py` | Reads the config |
| `gship/manifest.py` | Writes and reads the build manifest |
| `gship/context.py`, `archive.py` | One run's state; making zips |
| `gship/stores/` | One file per store, all with the same `prepare()` / `ship()` interface (`base.py`) |
| `gship/_vendor/` | Bundled third-party code (tomli, for Python 3.10) |

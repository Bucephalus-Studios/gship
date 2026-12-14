# gship

**Upload your games to multiple stores with one CLI command!**

Every store has its own upload tool, its own settings and its own documentation. gship knows them
all. You describe your game once in a config file, have your build write a small manifest file, and then run `gship`:

```
$ gship

Shipping MyGame Early Access 0.3.1 (windows, linux)
  config: /home/me/mygame/gship-config.toml
  built 2026-12-14T09:43:44-05:00 from commit 3ca7c646

Steam:
  Build label : MyGame Early Access 0.3.1
  Depot 1234561 <- windows
  Depot 1234562 <- linux

itch.io:
  myname/mygame:windows <- windows zip, as "Early Access 0.3.1"
  myname/mygame:linux <- linux zip, as "Early Access 0.3.1"
  Goes live as soon as itch.io processes it.

Ship to Steam, itch.io? (y/N)
```

- **Checks before it uploads.** Every store is checked first: its upload tool is installed, its ids are
  set, every build is there. You see the whole plan and answer once.
- **One failure doesn't stop the rest.** If itch.io fails, Steam still ships. The summary at the end says
  what shipped, what didn't, and what's left for you to do by hand (like setting a Steam build live).
- **Secrets stay off the command line and out of your repo.** API keys live in a per-computer file and
  are handed to each store's tool in its environment, never as command-line arguments.
- **Players get tidy zips.** Builds are zipped into one folder named with the game and version, and
  Linux programs stay executable even when zipped on Windows.
- **Dry runs.** `gship --dry-run` makes everything and shows every command it would run, without
  uploading anything.
- **No dependencies.** Only Python's standard library. Works on Windows, macOS and Linux.

| Store | Upload tool | Status |
|---|---|---|
| Steam | steamcmd, from the Steamworks SDK | Used for real releases |
| itch.io | butler | Used for real releases |
| GOG | Pipeline Builder | Experimental: not yet tested with a real upload |
| Game Jolt | gjpush | Experimental: not yet tested with a real upload |

gship runs each store's own official tool. It doesn't replace them, so you still download those tools
and sign in to them yourself (see each store's section below).

## Install

gship needs Python 3.11 or newer.

```
pipx install gship
```

[pipx](https://pipx.pypa.io) installs command-line tools in their own environment. `pip install gship`
or `uv tool install gship` work too.

## Quick start

**1. Make a config for your game.** In your game's folder:

```
gship init
```

This makes `gship-config.toml`, with every setting explained. Fill in your game's name and its ids on
each store. Delete the table of any store you don't ship to, then commit the file.

**2. Tell gship where the stores' upload tools are on this computer:**

```
gship setup-tools
```

The first run makes `uploadTools.toml`, gship's own file for this computer, shared by all your games.
Fill in where each tool is. Run the command again to see which tools gship finds.

**3. Have your build write a build manifest.** Add this as the last step of your build, after every
platform has built successfully:

```
gship manifest --build windows=export/windows --build linux=export/linux --version 1.2.0
```

**4. Ship:**

```
gship
```

Inside your game's folder, plain `gship` is the same as `gship ship`. Try `gship --dry-run` first.

## The three files

| File | Where | What's in it | Commit it? |
|---|---|---|---|
| `gship-config.toml` | Your game's repo | The game's name, where its manifest is, its ids on each store | Yes |
| `build-manifest.json` | Written by your build | The version, and each platform's build folder | No |
| `uploadTools.toml` | gship's folder on this computer | Where each store's upload tool is, and API keys | Never |

### gship-config.toml

gship looks for it in the current folder, then each folder above, up to the root of your git repo.
You can also pass `--config <file>` or set `GSHIP_CONFIG`. Paths in it are relative to the file.
It's [TOML](https://toml.io): `[table]` headings, `key = value` lines, `#` comments.

```toml
[game]
name = "MyGame"
manifest = "release/build-manifest.json"     # where your build writes the manifest
# work_dir = "release/gship"                 # where gship writes zips etc. (default: "gship" beside the manifest)
executables = { linux = ["mygame"] }         # files in the build that must stay executable

# Optional: what plain `gship` ships when you don't name stores or platforms
# [ship]
# stores = ["steam", "itch"]
# platforms = ["windows", "linux"]

[steam]
app_id = "1234560"
user = "my_steam_account"                    # its password is asked for by steamcmd, never stored
depots = { windows = "1234561", linux = "1234562" }
exclude = ["*.pdb"]                          # optional: files never uploaded

[itch]
project = "myname/mygame"
channels = { windows = "windows", linux = "linux" }
zip = true                                   # optional: false pushes the build folders as they are

[gog]
project_files = { windows = "gog/windows.json", linux = "gog/linux.json" }
# branch = "testing"                         # optional: a private branch to publish to

[gamejolt]
game_id = "123456"
package_id = "654321"
# platforms = ["windows", "linux"]           # optional: only these go to Game Jolt
```

gship ships to every store that has a table. Platform names (`windows`, `linux`, `steamdeck`...) are
yours to choose; use the same ones in the config and the manifest. gship checks the config when it
reads it. A setting of the wrong kind is an error, and a setting it doesn't know (most likely a typo)
gets a warning.

Git-ignore gship's work folder (`work_dir`) and `gship-uploadTools-override.toml` (see below).

### build-manifest.json

Your build writes it every time it succeeds. It's the whole hand-off between your build and gship:

```json
{
  "manifest_version": 1,
  "version": "1.1.0",
  "stage": "Alpha Demo",
  "builds": { "windows": "../export/windows", "linux": "../export/linux" },
  "built_at": "2026-11-02T10:14:00+00:00",
  "commit": "3ca7c646"
}
```

- `version` (required): the game's version.
- `stage` (optional): e.g. `Early Access`. Leave it out for a full release. Players see the version as
  "stage version", e.g. `Alpha Demo 1.1.0`, or just `1.1.0`.
- `builds` (required): each platform's build folder, relative to the manifest.
- `built_at`, `commit` (optional): shown before shipping, so you can tell builds apart.
- `manifest_version`: the layout of this file, so later versions of gship can still read it.

Have your build delete the manifest when it starts and write it only once everything has succeeded.
Then a failed build can never be shipped.

### uploadTools.toml

One per computer, made by `gship setup-tools`, which prints where it is:

| OS | Location |
|---|---|
| Linux | `~/.config/gship/uploadTools.toml` (or under `$XDG_CONFIG_HOME`) |
| macOS | `~/Library/Application Support/gship/uploadTools.toml` |
| Windows | `%APPDATA%\gship\uploadTools.toml` |

Set `GSHIP_UPLOAD_TOOLS` to use a file somewhere else, e.g. on a build server.

```toml
[steam]
sdk = "~/Programs/steamworks-sdk"            # the Steamworks SDK folder

[itch]
butler = "~/Programs/butler/butler"
# api_key = "..."                            # optional, instead of `butler login`

[gog]
pipeline_builder = "~/Programs/GOG/GOGGalaxyPipelineBuilder"

[gamejolt]
gjpush = "~/Programs/gjpush"
# token = "..."                              # optional, instead of GJPUSH_TOKEN or ~/.gj/credentials.json
```

To use different settings for one game, e.g. another itch.io account's API key, put them in
`gship-uploadTools-override.toml` beside that game's `gship-config.toml`, and git-ignore it. Its
settings are laid over `uploadTools.toml`'s.

gship keeps the two kinds of setting apart. A tool path or API key in `gship-config.toml` is an error,
so a secret can't be committed by mistake. A store id in `uploadTools.toml` is an error too.

Each tool is found from, in order:

1. its environment variable: `GSHIP_STEAMCMD`, `GSHIP_BUTLER`, `GSHIP_GOG_PIPELINE_BUILDER` or
   `GSHIP_GJPUSH`
2. the game's `gship-uploadTools-override.toml`
3. `uploadTools.toml`
4. your `PATH` (as `steamcmd`, `butler`, `GOGGalaxyPipelineBuilder` or `gjpush`)

## Commands

### gship ship

Reads the config and manifest, checks every store, shows the plan, asks once, ships each store that's
ready, and sums up.

| Option | |
|---|---|
| `-s`, `--stores steam itch ...` | Ship only to these stores: `steam`, `itch`, `gog`, `gamejolt`. |
| `-p`, `--platforms linux ...` | Ship only these of the manifest's builds. |
| `-y`, `--yes` | Don't ask first, e.g. on a build server. |
| `--dry-run` | Make the zips and Steam build scripts and show the commands, but run no store's tool. |
| `--allow-partial` | Let Steam upload a build missing some platforms (see [Steam](#steam)). |
| `-c`, `--config <file>` | The game's config, if it isn't found from the current folder. |

Without `-s` or `-p`, gship ships what the config's `[ship]` table says, or else everything.

It exits with 0 if every store shipped, and 1 if any store couldn't ship or failed. Ctrl-C while
shipping stops the store being shipped (its tool gets the Ctrl-C too), skips the rest, and still sums up.

### gship manifest

Writes the build manifest, as the last step of your build. `built_at` is filled in, and so is `commit`
if the project is in git (with `-dirty` added if there are uncommitted changes).

| Option | |
|---|---|
| `--build <platform>=<folder>` | A platform's build folder. Repeat it for each platform. |
| `--version <version>` | The version, e.g. `1.2.0`. |
| `--version-file <file>` and `--version-pattern <regex>` | Or read the version from a file in your project, so it's only ever set in one place. The pattern's first group (the part in brackets) is the version. |
| `--stage <stage>` | Optional, e.g. `"Early Access"`. Leave it out for a full release. |
| `--commit <commit>` | Optional. Default: asks git. |
| `--output <file>` | Where to write it. Default: `[game] manifest` in the game's config. |

#### Reading the version from your engine's project

| Engine | `--version-file` | `--version-pattern` |
|---|---|---|
| Godot | `project.godot` | `'config/version="(.*)"'` |
| Unity | `ProjectSettings/ProjectSettings.asset` | `'bundleVersion: (.*)'` |
| Unreal | `Config/DefaultGame.ini` | `'ProjectVersion=(.*)'` |

For example, at the end of a Godot build script:

```
godot --headless --export-release "Windows Desktop" export/windows/MyGame.exe
godot --headless --export-release "Linux" export/linux/mygame
gship manifest --build windows=export/windows --build linux=export/linux \
    --version-file project.godot --version-pattern 'config/version="(.*)"'
```

If you only export from the editor, run `gship manifest` yourself after exporting.

#### From a build written in Python

```python
from pathlib import Path
from gship import GshipError
from gship.manifest import write_manifest

write_manifest(Path("release/build-manifest.json"), "1.2.0",
               {"windows": Path("export/windows"), "linux": Path("export/linux")}, stage="Early Access")
```

### gship init

Makes a `gship-config.toml` to fill in, in the current folder or the one given.

### gship setup-tools

The first time, it makes `uploadTools.toml` for you to fill in and says where it is. After that, it
shows the file (with API keys and tokens hidden) and never changes it. To start over, delete the file
and run `gship setup-tools` again.

Either way, it then lists the upload tool gship finds for each store, so run it again after editing the
file to check. Inside a game's folder, the list includes that game's override.

## What gship makes

In the work folder (by default a `gship` folder beside the manifest):

- **Zips**, for Game Jolt and (by default) itch.io, e.g. `MyGame-Alpha-Demo-1.1.0-Linux.zip`. The files
  are inside one folder, `MyGame Alpha Demo 1.1.0`, so players unzip a folder named with the version
  rather than loose files. Files are zipped as executable or not. A file is executable if it is on disk,
  or if it's listed in `[game] executables`, which is how a Linux build zipped on Windows still runs.
- **Steam build scripts** (`.vdf`), written from the config for every upload. You never edit them.

## Steam

1. Download the Steamworks SDK from <https://partner.steamgames.com/downloads/list> (partner sign-in)
   and unzip it outside your repo. Set `[steam] sdk` in `uploadTools.toml` to its folder.
2. On Linux and macOS, unzipping can drop the "executable" permission. If steamcmd fails with
   "Permission denied", run `chmod -R +x tools/ContentBuilder/builder_linux` (or `builder_osx`) inside
   the SDK folder.
3. The `user` account needs permission to upload builds for the app on Steamworks. The first upload on a
   computer asks for its password and a Steam Guard code. steamcmd remembers the sign-in after that.

- The build is labelled e.g. `MyGame Alpha Demo 1.1.0` on the Steamworks Builds page.
- **It's uploaded but not live.** Set it live on the Builds page after checking it lists every depot.
- **Every platform ships together.** A Steam build holds all its depots, and setting it live switches
  every platform on that branch to it. A build missing a platform would leave that platform's players
  with nothing, so gship refuses one. `--allow-partial` allows it for a test upload you won't set live
  (e.g. to a private branch).
- steamcmd's exit code isn't reliable, so gship reads its build log to decide whether the upload
  worked, and reports the BuildID.

## itch.io

1. Download butler from <https://itchio.itch.io/butler> and unzip it outside your repo. Keep the files
   that come with it in the same folder; on Windows it needs `7z.dll` and `c7zip.dll`.
2. Sign in once with `butler login` (it opens a browser), or set `[itch] api_key` in `uploadTools.toml`.

- Each platform goes to its own channel, labelled with the version. **It goes live as soon as itch.io
  processes it.** `butler status <project>` shows progress.
- A channel named with `windows`, `linux` or `osx` is tagged with that platform by itch.io.
- butler uploads only what changed since the last push, zipped or not.
- **The download's name doesn't include the version.** itch.io names a pushed download after the
  game and channel (e.g. `mygame-linux.zip`), whatever the zip is called. The version shows on the game's
  page and on the folder inside the zip. (Putting the version in the channel name would make every
  release a new upload rather than an update, losing patching for itch app players.)
- **Switching from web uploads:** butler can't take over a file uploaded through the website. The first
  push to each channel makes a new download; then hide or delete the old ones.

## GOG

*Experimental: gship's GOG support hasn't been tested with a real upload yet. Please report how it goes.*

GOG only gives access to its upload tools once it accepts a game.

1. On the GOG Developer Portal, download **Build Creator** and **Pipeline Builder** from GOG GALAXY
   Components. If they aren't listed, the account has no access yet.
2. Unzip Pipeline Builder outside your repo. On Linux, `chmod +x GOGGalaxyPipelineBuilder`. Set
   `[gog] pipeline_builder` in `uploadTools.toml`.
3. In Build Creator, make one project per platform, with that platform's build folder as the game
   folder, and save them where `[gog] project_files` points.
4. The first upload asks for the GOG account's sign-in.

- Project files can hold the product's client secret: **git-ignore them** and copy them between
  computers privately.
- Each build is labelled with the version, overriding the project file's `versionName`.
- **Pipeline Builder can't publish to Master** or any public branch. Publish on the Developer Portal
  (Build & Branches). `[gog] branch` publishes to a private branch for testing.

## Game Jolt

*Experimental: gship's Game Jolt support hasn't been tested with a real upload yet. Please report how
it goes.*

gjpush is Game Jolt's own uploader, but its README calls it experimental, says tokens only go to
testers, and its last release was in 2021. Ask Game Jolt for a token before relying on it.

1. Download gjpush from <https://github.com/gamejolt/cli/releases> and unzip it outside your repo. Set
   `[gamejolt] gjpush` in `uploadTools.toml`.
2. Give it the token: `GJPUSH_TOKEN`, `~/.gj/credentials.json` (`{"token": "..."}`), or
   `[gamejolt] token` in `uploadTools.toml`.
3. Make the game and a package on Game Jolt, and put their ids in `[gamejolt]` (they're in the URL of
   the package's page).

- Every platform's zip goes into one release, numbered with the version. Game Jolt needs plain `x.y.z`
  versions; the stage isn't part of it.
- Game Jolt keeps the zips' names, so players download e.g. `MyGame-Alpha-Demo-1.1.0-Windows.zip`.
- gjpush doesn't say which platform a build is for. Check each build is marked on the package's page,
  and that the release is published.
- Keep a demo and the full game in separate packages: a package's releases are ordered by version, and
  the full game usually starts again at `1.0.0`.

## Contributing

Bug reports and pull requests are welcome at <https://github.com/Bucephalus-Studios/gship/issues>,
especially from anyone who has shipped to GOG or Game Jolt with gship.

To work on gship:

```
git clone https://github.com/Bucephalus-Studios/gship
cd gship
pip install -e . --group test
pytest
```

| | |
|---|---|
| `gship/cli.py` | The `gship` command: check, plan, ask, ship, sum up |
| `gship/config.py` | Finds, reads and checks the config files |
| `gship/manifest.py` | Writes and reads the build manifest |
| `gship/stores/` | One file per store, all with the same `prepare()` / `commands()` / `ship()` interface (`base.py`) |
| `gship/tools.py` | Finds and runs the stores' upload tools |
| `gship/archive.py`, `context.py` | Making zips; one run's state |
| `gship/templates/` | What `gship init` and `gship setup-tools` write |

## Support

gship is free and MIT-licensed. If it saves you time, you can support its development on
[Ko-fi](https://ko-fi.com/bucephalus_studios).

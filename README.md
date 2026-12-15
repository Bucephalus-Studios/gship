# gship

**Upload your games to multiple stores with one CLI command!**

Every store has its own upload tool, its own settings and its own documentation. gship knows them
all. You describe your game once in a config file, have your build write a small manifest file, and then run `gship`:

```
$ gship

Shipping ExampleGame Early Access 0.3.1 (windows, linux)
  config: /home/me/ExampleGame/gship-config.toml
  built 2026-12-14T09:43:44-05:00 from commit 3ca7c646

Steam:
  Build label : ExampleGame Early Access 0.3.1
  Depot 1234561 <- windows
  Depot 1234562 <- linux

itch.io:
  myname/ExampleGame:windows <- windows zip, as "Early Access 0.3.1"
  myname/ExampleGame:linux <- linux zip, as "Early Access 0.3.1"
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
- **No dependencies** on Python 3.11 and newer: only Python's standard library (on 3.10, one small TOML
  reader). Works on Windows, macOS and Linux.

| Store | Upload tool | Status |
|---|---|---|
| Steam | steamcmd, from the Steamworks SDK | Used for real releases |
| itch.io | butler | Used for real releases |
| GOG | Pipeline Builder | Experimental: not yet tested with a real upload |
| Game Jolt | gjpush | Experimental: not yet tested with a real upload |

gship runs each store's own official tool. It doesn't replace them, so you still download those tools
and sign in to them yourself (see each store's section below).

## Install

```
uv tool install gship
```

[uv](https://docs.astral.sh/uv/) installs command-line tools in their own environment, so they can't
clash with anything else on your computer, and it fetches a suitable Python if yours is too old. Update
gship with `uv tool upgrade gship`.

Or, with Python 3.10 or newer: `pipx install gship`, or `pip install gship`.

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

The first run makes `tools.toml`, gship's own file for this computer, shared by all your games.
Fill in where each tool is. Run the command again to see which tools gship finds.

**3. Have your build write a build manifest.** Add this as the last step of your build, after every
platform has built successfully:

```
gship manifest --build windows=export/windows --build linux=export/linux --version 1.2.0
```

There are example build scripts for [Godot, Unity and Unreal](#engine-build-scripts) below (not yet
tested with real engine builds).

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
| `tools.toml` | gship's folder on this computer | Where each store's upload tool is, and API keys | No: it's not in your repo |

### gship-config.toml

gship looks for it in the current folder, then each folder above, up to the root of your git repo.
You can also pass `--config <file>` or set `GSHIP_CONFIG`. Paths in it are relative to the file.
It's [TOML](https://toml.io): `[table]` headings, `key = value` lines, `#` comments.

```toml
[game]
name = "ExampleGame"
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
project = "myname/ExampleGame"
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

Git-ignore gship's work folder (`work_dir`) and `gship-tools-override.toml` (see below).

### build-manifest.json

Your build writes it every time it succeeds. It's the whole hand-off between your build and gship:

```json
{
  "manifest_version": 1,
  "version": "1.1.0",
  "stage": "Early Access",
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

### tools.toml

One per computer, made by `gship setup-tools`, which prints where it is:

| OS | Location |
|---|---|
| Linux | `~/.config/gship/tools.toml` (or under `$XDG_CONFIG_HOME`) |
| macOS | `~/Library/Application Support/gship/tools.toml` |
| Windows | `%APPDATA%\gship\tools.toml` |

Set `GSHIP_TOOLS` to use a file somewhere else, e.g. on a build server.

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
`gship-tools-override.toml` beside that game's `gship-config.toml`, and git-ignore it. Its
settings are laid over `tools.toml`'s.

gship keeps the two kinds of setting apart. A tool path or API key in `gship-config.toml` is an error,
so a secret can't be committed by mistake. A store id in `tools.toml` is an error too.

Each tool is found from, in order:

1. its environment variable: `GSHIP_STEAMCMD`, `GSHIP_BUTLER`, `GSHIP_GOG_PIPELINE_BUILDER` or
   `GSHIP_GJPUSH`
2. the game's `gship-tools-override.toml`
3. `tools.toml`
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

For Godot, Unity and Unreal, see [Engine build scripts](#engine-build-scripts).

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

The first time, it makes `tools.toml` for you to fill in and says where it is. After that, it
shows the file (with API keys and tokens hidden) and never changes it. To start over, delete the file
and run `gship setup-tools` again.

Either way, it then lists the upload tool gship finds for each store, so run it again after editing the
file to check. Inside a game's folder, the list includes that game's override.

## Engine build scripts

*Untested: these scripts haven't yet been run with a real Godot, Unity or Unreal build. Please report how
they go.*

Each script below builds every platform from the command line, then writes the build manifest with the
version read from the engine's own project settings, so the version is only ever set in one place.
Copy the one for your engine into your game's folder, change the names and paths to yours, and run it
from that folder. Then `gship` ships what it built.

Each script follows the same rules:

- **It deletes the manifest first** (change the path if your `[game] manifest` is elsewhere), so if the
  build fails, the last build can't be shipped by mistake: gship finds no manifest and says so.
- **It stops at the first error**, so the manifest is only written when every platform has built.
- **Each platform builds into its own folder**, and those folders are what `--build` points at.

The scripts are for bash, on Linux and macOS, or on Windows in Git Bash. The Unreal one is also given
for PowerShell.

| Engine | `--version-file` | `--version-pattern` | Set the version in |
|---|---|---|---|
| Godot 4 | `project.godot` | `'config/version="(.*)"'` | Project Settings > Application > Config > Version |
| Unity | `ProjectSettings/ProjectSettings.asset` | `'bundleVersion: (.*)'` | Project Settings > Player > Version |
| Unreal | `Config/DefaultGame.ini` | `'ProjectVersion=(\d+\.\d+\.\d+)'` | Project Settings > Project > Description > Version |

Shipping to Game Jolt? It needs a plain `x.y.z` version, e.g. `1.2.0`. Unity's starts as `0.1`.

### Godot

Make an export preset for each platform first (Project > Export), and install Godot's export templates.
The names in quotes are your presets' names.

```bash
#!/usr/bin/env bash
# build.sh: exports every platform, then writes the build manifest for gship
set -euo pipefail
GODOT="${GODOT:-godot}"   # the Godot program, if it isn't on your PATH as "godot"

rm -f release/build-manifest.json
rm -rf export && mkdir -p export/windows export/linux

"$GODOT" --headless --export-release "Windows Desktop" export/windows/ExampleGame.exe
"$GODOT" --headless --export-release "Linux" export/linux/ExampleGame.x86_64

gship manifest --build windows=export/windows --build linux=export/linux \
    --version-file project.godot --version-pattern 'config/version="(.*)"'
```

`--export-release` exports with the preset's settings; use `--export-debug` for a debug build. The
script makes the export folders first, as Godot may not make them itself.

If you only export from the editor, run the `gship manifest` line yourself after exporting.

### Unity

Unity can build the scenes in your Build Settings for each desktop platform from the command line. Close
the project in the editor first: Unity won't open a project that's open elsewhere.

```bash
#!/usr/bin/env bash
# build.sh: builds every platform, then writes the build manifest for gship
set -euo pipefail
# The Unity editor, e.g. on Windows "C:/Program Files/Unity/Hub/Editor/6000.0.32f1/Editor/Unity.exe",
# on macOS /Applications/Unity/Hub/Editor/6000.0.32f1/Unity.app/Contents/MacOS/Unity
UNITY="${UNITY:-$HOME/Unity/Hub/Editor/6000.0.32f1/Editor/Unity}"

rm -f release/build-manifest.json
rm -rf export

"$UNITY" -batchmode -quit -projectPath "$PWD" -logFile - -buildWindows64Player export/windows/ExampleGame.exe
"$UNITY" -batchmode -quit -projectPath "$PWD" -logFile - -buildLinux64Player export/linux/ExampleGame.x86_64

gship manifest --build windows=export/windows --build linux=export/linux \
    --version-file ProjectSettings/ProjectSettings.asset --version-pattern 'bundleVersion: (.*)'
```

Each platform needs its Build Support module, added to the editor in Unity Hub. `-logFile -` shows
Unity's log as it builds. For macOS, add `-buildOSXUniversalPlayer export/macos/ExampleGame.app`.

If your project builds with its own editor script (`-executeMethod`), keep it, and add the `rm` line
before it and the `gship manifest` line after it.

### Unreal

Unreal's BuildCookRun builds, cooks and packages the game for each platform. `-archivedirectory` is where
the packaged game goes. Unreal puts it in a folder named after the platform inside it, e.g.
`export/windows/Windows`, and that's the folder to give `--build`. (Unreal Engine 4 names them
`WindowsNoEditor` and `LinuxNoEditor`.)

On Windows, in PowerShell (`build.ps1`). Building for Linux from Windows needs Unreal's Linux
cross-compile toolchain; leave the Linux lines out if you don't ship for Linux.

```powershell
# build.ps1: packages every platform, then writes the build manifest for gship
$ErrorActionPreference = "Stop"
# The Unreal Engine folder, e.g. C:\Program Files\Epic Games\UE_5.5
$Engine = if ($env:UE_ROOT) { $env:UE_ROOT } else { "C:\Program Files\Epic Games\UE_5.5" }
$RunUAT = "$Engine\Engine\Build\BatchFiles\RunUAT.bat"
$Project = "$PWD\ExampleGame.uproject"

Remove-Item -Force -ErrorAction SilentlyContinue release\build-manifest.json
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue export

foreach ($Build in @(@{ Platform = "Win64"; Folder = "windows" }, @{ Platform = "Linux"; Folder = "linux" })) {
    & $RunUAT BuildCookRun -project="$Project" -noP4 -platform="$($Build.Platform)" -clientconfig=Shipping `
        -build -cook -stage -pak -archive -archivedirectory="$PWD\export\$($Build.Folder)"
    # PowerShell doesn't stop when a program fails, so check each one
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

gship manifest --build windows=export/windows/Windows --build linux=export/linux/Linux `
    --version-file Config/DefaultGame.ini --version-pattern 'ProjectVersion=(\d+\.\d+\.\d+)'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

On Linux or macOS, in bash. Each OS packages its own platform: Linux builds `-platform=Linux`, macOS
builds `-platform=Mac`.

```bash
#!/usr/bin/env bash
# build.sh: packages the game for Linux, then writes the build manifest for gship
set -euo pipefail
ENGINE="${UE_ROOT:-$HOME/UnrealEngine}"   # the Unreal Engine folder

rm -f release/build-manifest.json
rm -rf export

"$ENGINE/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun -project="$PWD/ExampleGame.uproject" -noP4 \
    -platform=Linux -clientconfig=Shipping -build -cook -stage -pak -archive -archivedirectory="$PWD/export/linux"

gship manifest --build linux=export/linux/Linux \
    --version-file Config/DefaultGame.ini --version-pattern 'ProjectVersion=(\d+\.\d+\.\d+)'
```

Unreal versions have four parts, e.g. `1.2.0.0`. The pattern reads the first three, `1.2.0`, which every
store accepts. Unreal only writes `ProjectVersion` to `DefaultGame.ini` once you've set the version in
Project Settings, so set it there first.

## What gship makes

In the work folder (by default a `gship` folder beside the manifest):

- **Zips**, for Game Jolt and (by default) itch.io, e.g. `ExampleGame-Alpha-Demo-1.1.0-Linux.zip`. The files
  are inside one folder, `MyGame Alpha Demo 1.1.0`, so players unzip a folder named with the version
  rather than loose files. Files are zipped as executable or not. A file is executable if it is on disk,
  or if it's listed in `[game] executables`, which is how a Linux build zipped on Windows still runs.
- **Steam build scripts** (`.vdf`), written from the config for every upload. You never edit them.

## Steam

1. Download the Steamworks SDK from <https://partner.steamgames.com/downloads/list> (partner sign-in)
   and unzip it outside your repo. Set `[steam] sdk` in `tools.toml` to its folder.
2. On Linux and macOS, unzipping can drop the "executable" permission. If steamcmd fails with
   "Permission denied", run `chmod -R +x tools/ContentBuilder/builder_linux` (or `builder_osx`) inside
   the SDK folder.
3. The `user` account needs permission to upload builds for the app on Steamworks. The first upload on a
   computer asks for its password and a Steam Guard code. steamcmd remembers the sign-in after that.

- The build is labelled e.g. `ExampleGame Alpha Demo 1.1.0` on the Steamworks Builds page.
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
2. Sign in once with `butler login` (it opens a browser), or set `[itch] api_key` in `tools.toml`.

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
   `[gog] pipeline_builder` in `tools.toml`.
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
   `[gamejolt] gjpush` in `tools.toml`.
2. Give it the token: `GJPUSH_TOKEN`, `~/.gj/credentials.json` (`{"token": "..."}`), or
   `[gamejolt] token` in `tools.toml`.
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

[RELEASING.md](https://github.com/Bucephalus-Studios/gship/blob/main/RELEASING.md) explains how a new
version is released: bump the version, push, and CI publishes it.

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

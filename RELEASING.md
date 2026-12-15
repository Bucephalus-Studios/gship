# Releasing gship

Releases are published by CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)). To release, you
change the version number and push it to `main`. Nothing is built or uploaded by hand, and no PyPI token
is needed.

## How it works

Every push and pull request runs the tests. A push to `main` also checks whether the version in
`pyproject.toml` is on PyPI yet. If it isn't, and every test passed, CI:

1. builds the wheel and source package (`python -m build`, then `twine check`),
2. publishes them to PyPI with
   [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): GitHub proves to PyPI that the
   upload comes from this workflow, in this repo, so no token is stored anywhere,
3. tags the commit `v<version>` and makes a GitHub release, with notes drafted from the commits since
   the last release.

A push that doesn't change the version only runs the tests: PyPI never accepts the same version twice,
so there's nothing new to release.

## Releasing

1. **Make sure `main` is ready.** The tests pass (`pytest`), and the README describes what's being
   released, since it becomes the PyPI page.
2. **Choose the version.** gship uses [semantic versioning](https://semver.org), `MAJOR.MINOR.PATCH`:

   | Change | Bump | Example |
   |---|---|---|
   | Bug fixes only | PATCH | 0.1.1 → 0.1.2 |
   | New features; existing setups keep working | MINOR | 0.1.2 → 0.2.0 |
   | Breaks existing setups, e.g. renames a command or a config setting | MAJOR | 0.2.0 → 1.0.0 |

   While gship is at 0.x, a MINOR release may also break things. Say so in the release notes.
3. **Change `version` in `pyproject.toml`.** It's the only place the version is set: `gship --version`
   reads it from the installed package.
4. **Commit and push to `main`:**
   ```
   git commit -am "Release 0.2.0"
   git push origin main
   ```
5. **Watch the run** in the repo's [Actions tab](https://github.com/Bucephalus-Studios/gship/actions),
   or with `gh run list` and `gh run view <run id>`. It takes a few minutes, mostly waiting for test
   machines. When it's done, the new version is on [PyPI](https://pypi.org/project/gship/) and the
   repo's [Releases page](https://github.com/Bucephalus-Studios/gship/releases).
6. **Edit the release notes** on the Releases page. The drafted notes list commits; rewrite them for
   users: what changed, and anything they need to do. gship's PyPI page links there as its changelog.

## If something goes wrong

A version can never be uploaded to PyPI twice, even after it's deleted, so CI stops rather than guess.
Nothing is lost by a failed run: fix the cause, then re-run it.

- **A test fails:** nothing is released. Fix it and push again. The version is still unreleased, so
  that push releases it once the tests pass.
- **A job fails before it starts** ("The job was not acquired by Runner"): GitHub had no free machine
  for it, and the tests never ran. Re-run the failed jobs: the **Re-run failed jobs** button on the
  run's page, or `gh run rerun <run id> --failed` (with an older `gh`:
  `gh api -X POST repos/Bucephalus-Studios/gship/actions/runs/<run id>/rerun-failed-jobs`).
- **`check-version` fails** with "PyPI answered HTTP …": PyPI couldn't be reached. Re-run the failed
  jobs once it's back.
- **`publish` fails:** usually PyPI refusing the upload. Check that gship's trusted publisher on PyPI
  (Manage project > Settings > Publishing) still says owner `Bucephalus-Studios`, repository `gship`,
  workflow `ci.yml`, environment `pypi`. Renaming the workflow file or the environment breaks it.
  Then re-run the failed jobs.
- **`github-release` fails** after publishing: the version is on PyPI, but has no tag or release.
  Re-run the failed jobs in the same run. A new push won't do it, because the version is already on
  PyPI.
- **A bad release reached PyPI:** release a fixed version. If the bad one is harmful, also *yank* it
  on PyPI (Manage project > Releases > Options > Yank): pip then skips it unless asked for that exact
  version.

## Known issue: macOS / Python 3.10 never gets a machine

Since December 2026, the `test (macos-latest, 3.10)` job keeps failing with "The job was not acquired
by Runner", while the other macOS job gets a machine in seconds. Its tests never run. Because a release
needs every test job to pass, this also blocks releases. Re-running may get past it. If it doesn't,
test macOS on Python 3.11 instead, in `ci.yml`'s matrix: Python 3.10 is still tested on Linux and
Windows.

## Releasing by hand

Only if CI can't publish, e.g. GitHub Actions is down. You'll need a PyPI API token scoped to gship
(Account settings > API tokens).

```
git status                     # nothing uncommitted: the build uses the working folder as it is
rm -rf dist
uv build
uvx twine check dist/*
uv publish                     # username: __token__, password: the token
git tag v0.2.0 && git push origin v0.2.0
gh release create v0.2.0 --title "gship 0.2.0" --generate-notes
```

CI won't publish that version again: its next run finds it already on PyPI.

## One-time setup (already done)

- **PyPI:** gship's trusted publisher (above), under Manage project > Settings > Publishing.
- **GitHub:** the `pypi` environment, under the repo's Settings > Environments. Adding a required
  reviewer there makes every release wait for that person to approve it before it's uploaded.

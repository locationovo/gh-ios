# gh-ios

Unofficial build recipe for [GitHub CLI](https://github.com/cli/cli) on jailbroken iOS.

> **NOT for production use.**

## What this does

Fetches upstream `cli/cli` at build time, applies three patches, cross-compiles for `ios/arm64`, signs with entitlements, and packages a `.deb`.

Patches applied:

- Default `GH_BROWSER=uiopen` if the user has not set it.
- Default `GH_CONFIG_DIR=~/.config/gh` if the user has not set it. Set it per instance for multi-open isolation.
- Filter CSI cursor-control sequences that IGHostVT mis-renders. Colors, `\r`, and spinner animation are preserved.

## Versioning

Tag: `gh-v<upstream>-<build>`, e.g. `gh-v2.63.2-1`.
Deb version: `<upstream>-<recipe-commit>-<build>`, e.g. `2.63.2-a1b2c3d-1`.
The commit hash is the recipe repo, so every build maps to a specific patched source state.

## Build locally

Requires macOS with Go 1.21+, Xcode CLT, `ldid`, `dpkg`.

    ./scripts/build.sh v2.63.2 1

## CI

Push a tag matching `gh-*`, or run the workflow manually with `upstream_tag` and `build_number` inputs. The workflow builds the deb and uploads it to the release along with a patched-source tarball and a unified diff for traceability.

## Install

    dpkg -i gh_<version>_iphoneos-arm64.deb

Installs to `/usr/bin/gh`.

## Notes

- Credential encryption is not implemented. Point `GH_CONFIG_DIR` at an encrypted volume if needed.
- `uiopen` must be on `PATH` (ships with Procursus-based jailbreaks). Otherwise set `GH_BROWSER` explicitly.
- `CGO_ENABLED=0`; produces a static Mach-O. If a future upstream requires cgo, set `CGO_ENABLED=1` and point `CC` at iOS clang.

## License

MIT — see [LICENSE](LICENSE).

GitHub CLI is MIT, Copyright (c) GitHub, Inc. Upstream source is fetched at build time, not redistributed. Patched tarballs are attached to releases solely for traceability and MIT compliance.

Maintained by locationovo.

#!/usr/bin/env bash
set -euo pipefail

UPSTREAM_TAG="${1:-v2.63.2}"
BUILD_NUMBER="${2:-1}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

for tool in go ldid dpkg-deb git curl; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "error: $tool not found" >&2
    exit 1
  fi
done

SHORT="$(git -C "$ROOT" rev-parse --short=7 HEAD 2>/dev/null || echo 0000000)"
UPSTREAM_NOV="${UPSTREAM_TAG#v}"
VERSION="${UPSTREAM_NOV}-${SHORT}-${BUILD_NUMBER}"

rm -rf upstream build dist pkg cacert.pem
git clone --depth 1 --branch "$UPSTREAM_TAG" https://github.com/cli/cli.git upstream

python3 scripts/patch.py --src upstream --version "$VERSION"
curl -fsSL https://curl.se/ca/cacert.pem -o cacert.pem

mkdir -p build
( cd upstream && \
  CGO_ENABLED=1 GOOS=ios GOARCH=arm64 GOARM64=v8.0 \
  CC="$(xcrun --sdk iphoneos --find clang)" \
  CGO_CFLAGS="-isysroot $(xcrun --sdk iphoneos --show-sdk-path) -arch arm64 -miphoneos-version-min=14.0" \
  CGO_LDFLAGS="-isysroot $(xcrun --sdk iphoneos --show-sdk-path) -arch arm64 -miphoneos-version-min=14.0" \
  go build -trimpath -buildvcs=false -ldflags="-s -w" -o ../build/gh ./cmd/gh )

chmod +w build/gh
ldid -Sentitlements.plist build/gh

mkdir -p pkg/DEBIAN pkg/var/jb/usr/bin pkg/var/jb/usr/share/doc/gh pkg/var/jb/usr/share/gh-ios dist
cp build/gh pkg/var/jb/usr/bin/gh
chmod 0755 pkg/var/jb/usr/bin/gh
sed "s/@VERSION@/${VERSION}/" debian/control.in > pkg/DEBIAN/control
chmod 0644 pkg/DEBIAN/control
cp LICENSE pkg/var/jb/usr/share/doc/gh/copyright
cp cacert.pem pkg/var/jb/usr/share/gh-ios/cacert.pem
dpkg-deb --build --root-owner-group pkg \
  "dist/gh_${VERSION}_iphoneos-arm64.deb"

echo
echo "Built: dist/gh_${VERSION}_iphoneos-arm64.deb"

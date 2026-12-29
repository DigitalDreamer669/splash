#!/usr/bin/env bash
# Package the built tree into the release tarball the Homebrew formula
# installs: the official layout (release.json, engine/, server/, install/,
# python/) with a standalone CPython, so Homebrew compiles nothing.
# Run it after a full build (AGENTS.md, step 2), then publish:
#
#   gh release create dev-<sha> splash-dev-<sha>-arm64.tar.gz \
#     --target <commit> --prerelease --title "Dev build <sha>" --notes "Qwen4-video build"
#
set -euo pipefail
cd "$(dirname "$0")"

COMMIT="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
VERSION="${1:-0.0.0-dev+${SHORT}}"
TAG="dev-${SHORT}"
TARBALL="splash-dev-${SHORT}-arm64.tar.gz"
PYTHON_STANDALONE_TAG="20261215"
PYTHON_STANDALONE_VERSION="3.13.18"

for artifact in build/splash build/splash.metallib build/host-step.metallib; do
  [ -f "$artifact" ] || { echo "error: $artifact missing — build first (AGENTS.md, step 2)"; exit 1; }
done

rm -rf package
mkdir -p package/python package/engine
curl -fsSL -o /tmp/cpython.tar.gz \
  "https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_STANDALONE_TAG}/cpython-${PYTHON_STANDALONE_VERSION}+${PYTHON_STANDALONE_TAG}-aarch64-apple-darwin-install_only.tar.gz"
tar -xzf /tmp/cpython.tar.gz -C package/python --strip-components=1
package/python/bin/python3 -m pip install -q -r install/requirements.txt

cp build/splash package/engine/splash
cp build/splash.metallib package/engine/splash.metallib
cp build/host-step.metallib package/engine/host-step.metallib
cp -R server install package/
cp THIRD_PARTY_NOTICES package/
find package -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true

printf '{"version": "%s", "commit": "%s", "clean": true}' "$VERSION" "$COMMIT" > package/release.json
tar -czf "$TARBALL" -C package .
SHA="$(shasum -a 256 "$TARBALL" | cut -d' ' -f1)"

echo "packaged $TARBALL"
echo "sha256: $SHA"
echo
echo "Publish, then point splash-qwen4.rb at it:"
echo "  gh release create $TAG $TARBALL --target $COMMIT --prerelease --title \"Dev build $SHORT\" --notes \"Qwen4-video build\""

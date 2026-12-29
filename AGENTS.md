# Agent workflow

This fork carries Qwen4 video support on top of upstream Splash. This file is
the order an agent works in: sync, build, test, package, and ship the Homebrew
formula. Each step names what to check and what to do when a check fails.

## 0. Where the work lives

- Fork: `DigitalDreamer669/splash`; working branches: `qwen4-video` (the video
  support) and `agent-setup` (this workflow and the packaging).
- Upstream: `incoai/splash`, remote `upstream`.
- The engine always builds from source; nothing is copied from a Homebrew
  installation, and no release binary is ever committed.

## 1. Sync with upstream, and check for conflicts

Never push to or merge into upstream (`incoai/splash`); it is read-only, and
every write goes to the fork. The sync below only reads upstream and merges
into the fork's own branches.

1. `git fetch origin && git fetch upstream`
2. See what upstream gained: `git log --oneline qwen4-video..upstream/main`
3. Try the merge without committing it, in a scratch worktree:
   `git worktree add /tmp/merge-test qwen4-video`
   then `cd /tmp/merge-test && git merge --no-commit --no-ff upstream/main`
4. If the merge reports conflicts: stop, print every conflicted file and the
   conflicting hunks for the user, and do not resolve them silently.
5. If clean: remove the worktree (`git worktree remove /tmp/merge-test`), then
   merge for real — or rebase, at the user's word. Continue only on a clean tree.

## 2. Build on the Mac

Requirements: Apple Silicon, macOS 26.4+, Python 3.12–3.14, and a Metal
toolchain (`metal`, `metallib`). Check with `xcrun -sdk macosx -f metal`.

### 2a. When the Metal toolchain is missing — fetch it temporarily

The toolchain is an Apple mobile asset; the supported download needs Xcode,
which this workflow avoids. Fetch it directly and keep it in /tmp as temporary
working data only — never commit it and never redistribute it (Apple's license):

1. List the builds in the plist at
   `https://devimages-cdn.apple.com/downloads/xcode/simulators/index2.dvtdownloadableindex`;
   entries with `assetType == metalToolchain`. Pick the build matching the
   Mac's macOS (for example `27B5038h` for macOS 27.2).
2. Ask gdmf for the asset: POST `https://gdmf.apple.com/v2/assets` with
   `{"ClientVersion": 2, "AssetType": "com.apple.MobileAsset.MetalToolchain",
   "AssetAudience": "02d8e57e-dd1c-4090-aa50-b4ed2aef0062",
   "RequestedBuild": "<build>"}`. The endpoint serves a self-signed chain; the
   response carries the download URL, the `ArchiveDecryptionKey` and SHA-256.
3. Download the ~800 MB `.aar` into `/tmp/metal/` (curl, resumable with `-C -`).
4. Decrypt it with `ipsw` (a macOS arm64 tarball from the blacktop/ipsw
   releases): `ipsw fw aea /tmp/metal/<build>.aar -b <key> -o /tmp/metal/decrypted`.
5. Extract the AppleArchive (`AA01` magic): the decrypted file holds metadata
   entries around a pbzx stream with the real archive. The `x86sim` project's
   `aar.rs` is a working reference extractor; rustc alone builds it. The payload
   holds `AssetData/Restore/*.dmg`; mount it read-only (`hdiutil attach
   -readonly`) and copy `Metal.xctoolchain` out to `/tmp/metal/Metal.xctoolchain`.
6. Verify: `/tmp/metal/Metal.xctoolchain/usr/bin/metal --version`.

### 2b. Build

```sh
cd splash-fork
make install-environment                       # .venv from Python 3.12–3.14
TC=/tmp/metal/Metal.xctoolchain                # or the workspace's persistent copy
make -j"$(sysctl -n hw.ncpu)" \
  METAL="$TC/usr/bin/metal -fmodules-cache-path=/tmp/metal-cache" \
  METALLIB="$TC/usr/bin/metallib"
```

Why the overrides: the Makefile reaches the kernels through
`xcrun -sdk macosx metal`, which needs full Xcode; the command-line `METAL` and
`METALLIB` variables replace those tools. `-fmodules-cache-path` moves clang's
module cache out of `/var/folders/.../C/clang` for builds inside a restrictive
sandbox that cannot write there; outside such a sandbox the flag is unnecessary.
Run `make clean` first when switching toolchains. A full build takes minutes.

## 3. Tests — all of them, integration included

- Python: `.venv/bin/python dev/tools/python_tests.py --jobs 8 --start dev/tests`.
  The video and document decoder tests spawn `sandbox-exec` workers: run the
  suite where nested sandboxes are allowed, or expect those modules to fail
  inside one.
- Native: `make test-engine-cpu test-engine-metal METAL=... METALLIB=...`.
  The Metal tests need a GPU, so run them outside any GPU-blocking sandbox.
  Shader validation (`MTL_SHADER_VALIDATION=1`) can make some tests run for
  hours; for vision changes the targeted tests below are the fast gate.
- Vision parity — the gate for this fork's changes, against the fp32 reference
  fixture and the installed model's root:
  `build/engine-tests/vision-encoder build/splash.metallib <MODEL_ROOT> dev/tests/fixtures/vision-parity/qwen4-35b-a3b`
  and the same with `qwen4-35b-a3b-video`. Both must print `parity PASS`.
- Environment failures versus real ones: run the same failing module on a clean
  upstream worktree (`git worktree add /tmp/base <upstream-base>`); identical
  failures there mean the environment, not the change.

## 4. Homebrew formula — install the binary, never build from source

The formula installs a packaged release tarball exactly the way the official
`incoai/tap/splash` formula does; Homebrew compiles nothing.

1. Package: `./make-release.sh` assembles the official layout (`release.json`,
   `engine/`, `server/`, `install/`, `python/` with a standalone CPython) from
   the built tree, tars it, and prints the SHA-256. Publish it with
   `gh release create dev-<sha> splash-dev-<sha>-arm64.tar.gz`.
2. `splash-qwen4.rb` (this branch) is the formula: it downloads that tarball,
   installs it under its own keg, and exposes the binary as `splash-qwen4`.
   Fill its `url`, `version` and `sha256` for every published build.
3. Coexistence with the original `splash`:
   - its own formula name, binary name (`splash-qwen4`) and completion names;
   - the launcher wrapper exports `SPLASH_DATA_DIR` pointing at
     `~/Library/Application Support/SplashQwen4`, so models, cache and keys stay
     separate from the original's directory;
   - the runtime lock directory is shared by design (Splash coordinates every
     server through it); pick a distinct `--port` when both run at once.

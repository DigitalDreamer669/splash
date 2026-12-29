class SplashQwen4Requirement < Requirement
  fatal true
  satisfy(build_env: false) { OS.mac? && MacOS.full_version >= "26.4" }

  def message
    "Splash Qwen4 builds require macOS 26.4 or newer."
  end
end

# The DigitalDreamer669/splash fork's build, with Qwen4 video support. It
# installs a packaged binary release the way the official incoai/tap/splash
# formula does — Homebrew compiles nothing — under its own name, so it sits
# beside the original `splash` without conflicting. For every published build
# (see AGENTS.md, step 4), fill in the url, version and sha256.
#
#   brew install --formula splash-qwen4.rb          # from a checkout
#   brew install DigitalDreamer669/splash/splash-qwen4   # as a tap formula
#
class SplashQwen4 < Formula
  desc "Local inference engine for Apple silicon (fork build, Qwen4 video)"
  homepage "https://github.com/DigitalDreamer669/splash"
  url "https://github.com/DigitalDreamer669/splash/releases/download/dev-0db795a9/splash-dev-0db795a9-arm64.tar.gz"
  version "0.0.0-dev.0db795a9"
  sha256 "e008892407985a3782d68b2213477d2080dfb4ebd41ad50a7b7e1b2b8cc04917"
  license "Apache-2.0"

  depends_on arch: :arm64
  depends_on macos: :tahoe
  depends_on SplashQwen4Requirement

  # llguidance's library has no room in its header for a longer name.
  preserve_rpath

  def install
    libexec.install Dir["*"]
    # A separate data directory keeps models, cache and keys apart from the
    # original splash's; Splash shares the runtime lock directory by design.
    (bin/"splash-qwen4").write <<~SH
      #!/bin/sh
      export SPLASH_DATA_DIR="$HOME/Library/Application Support/SplashQwen4"
      exec "#{opt_libexec}/python/bin/python3" -s -u "#{opt_libexec}/install/launcher.py" "$@"
    SH
    chmod 0755, bin/"splash-qwen4"
    zsh_completion.install_symlink(libexec/"install/completions/_splash" => "_splash-qwen4")
    bash_completion.install_symlink(libexec/"install/completions/splash.bash" => "splash-qwen4")
    fish_completion.install_symlink(libexec/"install/completions/splash.fish" => "splash-qwen4.fish")
  end

  def caveats
    <<~CAVEAT
      Serve a model (pick a port; the original splash may hold the default):
        splash-qwen4 serve --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M --port 1235
      Its data lives in ~/Library/Application Support/SplashQwen4.
      To remove it completely, leaving nothing behind:
        brew uninstall splash-qwen4
        rm -rf "$HOME/Library/Application Support/SplashQwen4"
        brew cleanup splash-qwen4
    CAVEAT
  end

  test do
    assert_match "serve", shell_output("#{bin}/splash-qwen4 --help")
  end
end

#!/usr/bin/env python3
"""Apply gh-ios patches to a cli/cli source tree."""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


MAIN_ANCHOR_FROM = "func main() {\n\tcode := ghcmd.Main()"
MAIN_ANCHOR_TO = "func main() {\n\tghiosBootstrap()\n\tcode := ghcmd.Main()"

BOOTSTRAP_FILE = """package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// ghiosBootstrap applies iOS-specific defaults. Each setting is skipped
// if the user has already set the corresponding env var, so multi-instance
// isolation via GH_CONFIG_DIR is preserved.
func ghiosBootstrap() {
	if _, ok := os.LookupEnv("GH_CONFIG_DIR"); !ok {
		home, err := os.UserHomeDir()
		if err == nil && home != "" {
			os.Setenv("GH_CONFIG_DIR", home+"/.config/gh")
		}
	}
	if _, ok := os.LookupEnv("SSL_CERT_FILE"); !ok {
		for _, p := range []string{
			ghiosPath("/usr/share/gh-ios/cacert.pem"),
			ghiosPath("/etc/ssl/cert.pem"),
		} {
			if st, err := os.Stat(p); err == nil && !st.IsDir() {
				os.Setenv("SSL_CERT_FILE", p)
				break
			}
		}
	}
	if gd := os.Getenv("GODEBUG"); !strings.Contains(gd, "tlsmlkem=0") {
		if gd == "" {
			os.Setenv("GODEBUG", "tlsmlkem=0")
		} else {
			os.Setenv("GODEBUG", gd+",tlsmlkem=0")
		}
	}
	if !ghiosPathHasGit() {
		for _, p := range []string{
			ghiosPath("/usr/bin/git"),
			ghiosPath("/usr/local/bin/git"),
		} {
			if st, err := os.Stat(p); err == nil && !st.IsDir() {
				os.Setenv("PATH", filepath.Dir(p)+":"+os.Getenv("PATH"))
				break
			}
		}
	}
	if _, ok := os.LookupEnv("GH_IOS_UIOPEN"); !ok {
		if p, err := exec.LookPath("uiopen"); err == nil {
			os.Setenv("GH_IOS_UIOPEN", p)
		} else {
			for _, p := range []string{
				ghiosPath("/usr/bin/uiopen"),
				ghiosPath("/usr/local/bin/uiopen"),
				"/usr/bin/uiopen",
				"/usr/local/bin/uiopen",
			} {
				if st, err := os.Stat(p); err == nil && !st.IsDir() {
					os.Setenv("GH_IOS_UIOPEN", p)
					break
				}
			}
		}
	}
	if _, ok := os.LookupEnv("GH_PAGER"); !ok {
		if st, err := os.Stat(ghiosPath("/usr/bin/less")); err == nil && !st.IsDir() {
			os.Setenv("GH_PAGER", ghiosPath("/usr/bin/less")+" -R")
		}
	}
}

func ghiosPath(rel string) string {
	base := ghiosJbroot()
	if base == "" {
		return rel
	}
	return base + rel
}

// ghiosJbroot resolves the jailbreak root. Order: jbroot command with no
// arguments, libroot layout (/var/jb), then roothide .jbroot-* dirs under
// the Bundle/Application container.
func ghiosJbroot() string {
	if out, err := exec.Command("jbroot").Output(); err == nil {
		if s := strings.TrimSuffix(strings.TrimSpace(string(out)), "/"); s != "" {
			return s
		}
	}
	for _, d := range []string{"/var/jb", "/private/preboot/jb"} {
		if st, err := os.Stat(d); err == nil && st.IsDir() {
			return d
		}
	}
	for _, base := range []string{
		"/var/containers/Bundle/Application",
		"/private/var/containers/Bundle/Application",
	} {
		entries, err := os.ReadDir(base)
		if err != nil {
			continue
		}
		for _, e := range entries {
			if e.IsDir() && strings.HasPrefix(e.Name(), ".jbroot-") {
				return base + "/" + e.Name()
			}
		}
	}
	return ""
}

func ghiosPathHasGit() bool {
	for _, d := range strings.Split(os.Getenv("PATH"), ":") {
		if st, err := os.Stat(d + "/git"); err == nil && !st.IsDir() {
			return true
		}
	}
	return false
}
"""

BROWSER_OVERRIDE = """package browser

import (
	"io"
	"os"
	"os/exec"
	"runtime"

	ghBrowser "github.com/cli/go-gh/v2/pkg/browser"
)

type Browser interface {
	Browse(string) error
}

func New(launcher string, stdout, stderr io.Writer) Browser {
	if runtime.GOOS == "ios" {
		return &iosBrowser{stdout: stdout, stderr: stderr}
	}
	b := ghBrowser.New(launcher, stdout, stderr)
	return b
}

type iosBrowser struct {
	stdout, stderr io.Writer
}

func (b *iosBrowser) Browse(url string) error {
	launcher := os.Getenv("GH_IOS_UIOPEN")
	if launcher == "" {
		launcher = "uiopen"
	}
	cmd := exec.Command(launcher, "--url", url)
	cmd.Stdout = b.stdout
	cmd.Stderr = b.stderr
	return cmd.Run()
}
"""

IO_PATTERN = re.compile(r'(\t*)io := &IOStreams\{\s*\n\s*In:\s+os\.Stdin,')

SURVEY_ERASE_OLD = 'func (c *Cursor) EraseLine() { fmt.Fprint(c.Out, "\\r") } // GH_IOS_SURVEY_PATCHED'
SURVEY_ERASE_NEW = 'func (c *Cursor) EraseLine() { fmt.Fprint(c.Out, "\\r"); for i := 0; i < 120; i++ { fmt.Fprint(c.Out, " ") }; fmt.Fprint(c.Out, "\\r") } // GH_IOS_SURVEY_PATCHED'


def patch_main(path):
    src = path.read_text()
    if "ghiosBootstrap" in src:
        print(f"  [skip] {path}")
        return
    if MAIN_ANCHOR_FROM not in src:
        sys.exit(f"FATAL: main anchor not found in {path}")
    path.write_text(src.replace(MAIN_ANCHOR_FROM, MAIN_ANCHOR_TO, 1))
    print(f"  [ok]   {path}")


def patch_bootstrap(src):
    p = src / "cmd/gh/ghios_bootstrap.go"
    p.write_text(BOOTSTRAP_FILE)
    print(f"  [ok]   {p}")


def patch_iostreams(path):
    src = path.read_text()
    if "newCursorFilter" in src:
        print(f"  [skip] {path}")
        return
    m = IO_PATTERN.search(src)
    if not m:
        sys.exit(f"FATAL: iostreams anchor not found in {path}")
    indent = m.group(1)
    repl = (f"{indent}stdout = newCursorFilter(stdout)\n"
            f"{indent}stderr = newCursorFilter(stderr)\n" + m.group(0))
    path.write_text(src[:m.start()] + repl + src[m.end():])
    print(f"  [ok]   {path}")


def patch_browser(src):
    p = src / "internal/browser/browser.go"
    if not p.exists():
        sys.exit(f"FATAL: {p} not found")
    if "iosBrowser" in p.read_text():
        print(f"  [skip] {p}")
        return
    p.write_text(BROWSER_OVERRIDE)
    print(f"  [ok]   {p}")


def patch_version_url(src):
    p = src / "pkg/cmd/version/version.go"
    if not p.exists():
        print(f"  [warn] {p} not found, skipping")
        return
    old = 'path := "https://github.com/cli/cli"'
    new = 'path := "https://github.com/locationovo/gh-ios"'
    t = p.read_text()
    if new in t:
        print(f"  [skip] {p}")
        return
    if old not in t:
        print(f"  [warn] anchor not found in {p}, skipping")
        return
    p.write_text(t.replace(old, new, 1))
    print(f"  [ok]   {p}")


def patch_build_version(src, version):
    if not version:
        print("  [skip] build version (no --version)")
        return
    p = src / "internal/build/build.go"
    if not p.exists():
        sys.exit(f"FATAL: {p} not found")
    text = p.read_text()
    new_text, n = re.subn(
        r'(var\s+Version\s*=\s*)"[^"]*"',
        lambda m: m.group(1) + '"' + version + '"',
        text, count=1)
    if n == 0:
        new_text, n = re.subn(
            r'(var\s+Version\s*=\s*)`[^`]*`',
            lambda m: m.group(1) + '"' + version + '"',
            text, count=1)
    if n == 0:
        sys.exit(f"FATAL: Version assignment not found in {p}")
    p.write_text(new_text)
    print(f"  [ok]   build version -> {version}")


def patch_clipboard(src):
    """iOS has no pbcopy/pbpaste. Rewrite literals to "true" so clipboard
    calls become no-ops instead of exec failures."""
    hits = 0
    for f in src.rglob("*.go"):
        if f.name.endswith("_test.go"):
            continue
        try:
            t = f.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        t2 = t.replace('"pbcopy"', '"true"').replace('"pbpaste"', '"true"')
        if t2 != t:
            f.write_text(t2)
            hits += 1
            print(f"  [ok]   clipboard no-op: {f}")
    if hits == 0:
        print("  [warn] no pbcopy/pbpaste references found")


def patch_survey(src):
    mod = "github.com/AlecAivazis/survey/v2"
    subprocess.run(["go", "mod", "download", mod], cwd=src, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = subprocess.check_output(["go", "list", "-m", "-f", "{{.Dir}}", mod],
                                  cwd=src, text=True).strip()
    cursor = Path(out) / "terminal" / "cursor.go"
    if not cursor.exists():
        sys.exit(f"FATAL: {cursor} not found")
    try:
        cursor.chmod(0o644)
    except OSError:
        pass
    text = cursor.read_text()

    # Upgrade the old short EraseLine to the clear-line version.
    if SURVEY_ERASE_OLD in text:
        cursor.write_text(text.replace(SURVEY_ERASE_OLD, SURVEY_ERASE_NEW))
        print(f"  [ok]   survey EraseLine upgraded: {cursor}")
        return

    if "GH_IOS_SURVEY_PATCHED" in text:
        print(f"  [skip] {cursor}")
        return

    text = re.sub(
        r'func \(c \*Cursor\) Hide\(\) \{[^}]*\}',
        lambda m: 'func (c *Cursor) Hide() { /* GH_IOS_SURVEY_PATCHED */ }',
        text, count=1, flags=re.DOTALL)
    text = re.sub(
        r'func \(c \*Cursor\) Show\(\) \{[^}]*\}',
        lambda m: 'func (c *Cursor) Show() { /* GH_IOS_SURVEY_PATCHED */ }',
        text, count=1, flags=re.DOTALL)
    text = re.sub(
        r'func \(c \*Cursor\) EraseLine\(\) \{[^}]*\}',
        lambda m: SURVEY_ERASE_NEW,
        text, count=1, flags=re.DOTALL)
    cursor.write_text(text)
    print(f"  [ok]   survey: {cursor}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="cli/cli source dir")
    ap.add_argument("--version", default="", help="inject as build.Version")
    args = ap.parse_args()
    src = Path(args.src).resolve()
    if not (src / "cmd/gh/main.go").exists():
        sys.exit(f"FATAL: {src} is not cli/cli")

    print(f"Patching {src}")
    patch_main(src / "cmd/gh/main.go")
    patch_bootstrap(src)
    patch_iostreams(src / "pkg/iostreams/iostreams.go")
    patch_browser(src)
    patch_version_url(src)
    patch_build_version(src, args.version)
    patch_clipboard(src)
    here = Path(__file__).resolve().parent
    shutil.copy(here / "filter.go", src / "pkg/iostreams/cursor_filter.go")
    print(f"  [ok]   {src / 'pkg/iostreams/cursor_filter.go'}")
    patch_survey(src)
    print("Done.")


if __name__ == "__main__":
    main()

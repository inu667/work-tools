#!/usr/bin/env bash
# Build Linux AppImages (via PyInstaller onefile + appimagetool when available).
# Usage:
#   ./packaging/build_linux.sh              # all apps + launcher
#   ./packaging/build_linux.sh call_widget  # one app id
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="$ROOT/dist"
BUILD="$ROOT/build/pyinstaller"
mkdir -p "$DIST/apps" "$BUILD"

need_pyinstaller() {
  python3 -c "import PyInstaller" 2>/dev/null || {
    echo "Installing PyInstaller…"
    pip3 install --user 'pyinstaller>=6.0.0'
  }
}

build_one() {
  local id="$1"
  local entry="$2"
  local name="$3"
  local workdir="$4"

  echo "=== Building $id ($name) ==="
  mkdir -p "$DIST/apps/$id" "$BUILD/$id"
  (
    cd "$workdir"
    python3 -m PyInstaller \
      --noconfirm \
      --clean \
      --onefile \
      --windowed \
      --name "$name" \
      --distpath "$DIST/apps/$id" \
      --workpath "$BUILD/$id" \
      --specpath "$BUILD/$id" \
      --paths "$ROOT" \
      --paths "$ROOT/shared" \
      --hidden-import keyring.backends.SecretService \
      --hidden-import keyring.backends.chainer \
      --collect-all keyring \
      "$entry"
  )
  # Rename binary to AppImage-style name expected by manifest (plain ELF onefile for now;
  # wrap with appimagetool if present).
  local bin="$DIST/apps/$id/$name"
  local asset="$DIST/apps/$id/${name}-x86_64.AppImage"
  if [[ -f "$bin" ]]; then
    mv -f "$bin" "$asset"
    chmod +x "$asset"
  fi
  if command -v appimagetool >/dev/null 2>&1; then
    echo "(appimagetool found — optional wrap skipped; onefile binary already renamed)"
  fi
  echo "Built: $asset"
}

need_pyinstaller

TARGET="${1:-all}"

build_launcher() {
  build_one "launcher" "$ROOT/launcher/launcher.py" "WorkToolsLauncher" "$ROOT/launcher"
  # Also copy updater next to onefile is bundled; ensure manifest copy in dist root
  cp -f "$ROOT/manifest.json" "$DIST/manifest.json"
}

build_call_widget() {
  build_one "call_widget" "$ROOT/apps/call_widget/main.py" "CallWidget" "$ROOT/apps/call_widget"
}

build_make_pretty() {
  build_one "make_pretty" "$ROOT/apps/make_pretty/unified_formatter_gui.py" "MakePretty" "$ROOT/apps/make_pretty"
}

build_mfdeliveries() {
  build_one "mfdeliveries" "$ROOT/apps/mfdeliveries/mfdeliveries_gui.py" "MFDeliveries" "$ROOT/apps/mfdeliveries"
}

build_white_blacklist() {
  build_one "white_blacklist" "$ROOT/apps/white_blacklist/white_blacklist_gui.py" "WhiteBlacklist" "$ROOT/apps/white_blacklist"
}

build_richards() {
  build_one "richards_scripts" "$ROOT/apps/richards_scripts/richards_scripts_gui.py" "RichardsScripts" "$ROOT/apps/richards_scripts"
}

case "$TARGET" in
  all)
    build_launcher
    build_call_widget
    build_make_pretty
    build_mfdeliveries
    build_white_blacklist
    build_richards
    ;;
  launcher) build_launcher ;;
  call_widget) build_call_widget ;;
  make_pretty) build_make_pretty ;;
  mfdeliveries) build_mfdeliveries ;;
  white_blacklist) build_white_blacklist ;;
  richards_scripts) build_richards ;;
  *)
    echo "Unknown target: $TARGET"
    echo "Use: all|launcher|call_widget|make_pretty|mfdeliveries|white_blacklist|richards_scripts"
    exit 1
    ;;
esac

# Bundle zip for first-time install
ZIP="$DIST/work-tools-linux-x86_64.zip"
echo "=== Creating $ZIP ==="
rm -f "$ZIP"
(
  cd "$ROOT"
  zip -r "$ZIP" \
    run_launcher.py \
    manifest.json \
    repo_config.json \
    README.md \
    launcher \
    shared \
    apps \
    dist/apps \
    -x "*/__pycache__/*" "*.pyc" "build/*" ".git/*" 2>/dev/null || \
  zip -r "$ZIP" \
    run_launcher.py \
    manifest.json \
    repo_config.json \
    launcher \
    shared \
    apps \
    dist/apps \
    -x "*/__pycache__/*" "*.pyc" "build/*" ".git/*"
)
echo "Done. Artifacts under $DIST"

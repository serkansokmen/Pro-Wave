#!/bin/zsh
# Build Pro Wave for this Mac and install it as /Applications/Pro Wave.app.
# Mirrors the macOS job in .github/workflows/release.yml, native arch only (no lipo).
#   tools/macos-install.sh            build + bundle + install (old app kept as .bak-<date>)
#   tools/macos-install.sh --no-install   build + bundle into dist/ only
set -euo pipefail
cd "${0:A:h}/.."

export MACOSX_DEPLOYMENT_TARGET=11.0
cargo build --release -p prowave-app -p prowave-signalman

APP="dist/Pro Wave.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp dist/macos/prowave.icns "$APP/Contents/Resources/prowave.icns"
cp target/release/prowave "$APP/Contents/MacOS/prowave"
VERSION=$(cargo pkgid -p prowave-app | sed 's/.*[#@]//')
SHA=$(git rev-parse --short HEAD)
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Pro Wave</string>
  <key>CFBundleDisplayName</key><string>Pro Wave</string>
  <key>CFBundleIdentifier</key><string>studio.prowave.app</string>
  <key>CFBundleExecutable</key><string>prowave</string>
  <key>CFBundleIconFile</key><string>prowave</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>${VERSION}</string>
  <key>CFBundleVersion</key><string>${VERSION}+${SHA}</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Pro Wave records audio from your inputs.</string>
</dict>
</plist>
EOF
codesign --force --deep --sign - "$APP"
echo "bundled: $APP ($VERSION+$SHA)"

[[ "${1:-}" == "--no-install" ]] && exit 0

DEST="/Applications/Pro Wave.app"
if [[ -d "$DEST" ]]; then
  BAK="$HOME/Applications/Pro Wave.app.bak-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$HOME/Applications"
  mv "$DEST" "$BAK"
  echo "previous app moved to: $BAK"
fi
ditto "$APP" "$DEST"
mkdir -p "$HOME/.local/bin"
ln -sf "$DEST/Contents/MacOS/prowave" "$HOME/.local/bin/prowave"
ln -sf "$PWD/target/release/signalman" "$HOME/.local/bin/signalman"
echo "installed: $DEST; CLI: ~/.local/bin/prowave, ~/.local/bin/signalman"

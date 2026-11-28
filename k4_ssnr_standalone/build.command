#!/bin/zsh
set -eu
project="${0:A:h}"
root="${project:h}"
destination="${1:?Provide a new output directory}"
python="${DXCALIBER_BUILD_PYTHON:-python3}"
mkdir -p "$destination"
destination="${destination:A}"
app="$destination/K4 SSNR Calibrator.app"
test ! -e "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$project"/{calibration,radio}.py "$root/serial_transport.py" "$app/Contents/Resources/"
"$python" "$root/bundle_runtime.py" "$app/Contents/Resources/Runtime"
/usr/bin/xcrun swift -module-cache-path "$destination/swift-cache" "$project/AppIcon.swift" "$app/Contents/Resources/Calibrator.icns"

for arch in arm64 x86_64; do
  /usr/bin/xcrun swiftc -O -target "$arch-apple-macosx13.0" \
    -module-cache-path "$destination/swift-cache" "$project/Main.swift" -o "$destination/Calibrator-$arch"
done
/usr/bin/lipo -create "$destination"/Calibrator-{arm64,x86_64} -output "$app/Contents/MacOS/Calibrator"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Calibrator</string>
<key>CFBundleIdentifier</key><string>com.dxcaliber.k4ssnr</string>
<key>CFBundleName</key><string>K4 SSNR Calibrator</string>
<key>CFBundleIconFile</key><string>Calibrator.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.1</string>
<key>CFBundleVersion</key><string>4</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSLocalNetworkUsageDescription</key><string>Connect to the Elecraft K4 on your local network for receive-only SSNR calibration.</string>
</dict></plist>
PLIST
/usr/bin/codesign --force --sign - "$app"
/usr/bin/codesign --verify --deep --strict "$app"
printf '%s\n' "$app"

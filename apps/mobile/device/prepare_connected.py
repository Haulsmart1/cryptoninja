"""Generate a connected paper-only Cordova project for iOS or Android device QA."""

from __future__ import annotations

from pathlib import Path
import json
import os
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_origin import AUTH_RETURN_PATHS, approved_qa_origin

ROOT = Path(__file__).resolve().parents[1]
IDENTIFIERS = {
    "android": "app.cryptoninja.android",
    "ios": "app.cryptoninja.ios",
}

PLACEHOLDER_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Crypto Ninja</title>
</head>
<body>
  <main>
    <h1>Crypto Ninja</h1>
    <p>Paper trading only. This connected QA build loads the approved HTTPS origin.</p>
  </main>
</body>
</html>
"""


def _auth_navigation(origin: str) -> str:
    lines = []
    for path in AUTH_RETURN_PATHS:
        lines.append(f'  <allow-navigation href="{origin}{path}" />')
        lines.append(f'  <allow-navigation href="{origin}{path}*" />')
    return "\n".join(lines)


def connected_config(platform: str, origin: str) -> str:
    identifier = IDENTIFIERS[platform]
    android_platform = ""
    ios_attrs = ""
    if platform == "android":
        android_platform = """
  <platform name="android">
    <config-file target="AndroidManifest.xml" parent="/manifest">
      <uses-permission android:name="android.permission.INTERNET" />
    </config-file>
    <edit-config file="app/src/main/AndroidManifest.xml" mode="merge" target="/manifest/application">
      <application android:usesCleartextTraffic="false" />
    </edit-config>
  </platform>
"""
    else:
        ios_attrs = f'\n        ios-CFBundleIdentifier="{identifier}"'

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets"
        xmlns:android="http://schemas.android.com/apk/res/android"
        id="{identifier}"
        version="0.1.0"{ios_attrs}>
  <name>Crypto Ninja</name>
  <description>Connected paper-only QA device build. No real money, exchange keys, or live orders.</description>
  <content src="{origin}/" />
  <access origin="{origin}" />
  <allow-navigation href="{origin}/*" />
{_auth_navigation(origin)}
{android_platform}</widget>
"""


def prepare(platform: str, destination: Path, origin: str | None) -> str:
    if platform not in IDENTIFIERS:
        raise ValueError("Platform must be android or ios.")
    approved = approved_qa_origin(origin)
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(ROOT / "package-lock.json", destination / "package-lock.json")
    package = json.loads((ROOT / "package.json").read_text())
    package["name"] = f"cryptoninja-connected-{platform}-qa"
    package["cordova"] = {"platforms": [platform]}
    if platform == "android":
        package["scripts"] = {
            "bundle": "cordova build android --release -- --packageType=bundle"
        }
    else:
        package["scripts"] = {
            "archive": (
                "cordova prepare ios && xcodebuild -workspace platforms/ios/App.xcworkspace "
                "-scheme App -configuration Release -destination generic/platform=iOS "
                "-archivePath device.xcarchive CODE_SIGNING_ALLOWED=NO archive"
            )
        }
    (destination / "package.json").write_text(json.dumps(package, indent=2) + "\n")
    (destination / "config.xml").write_text(connected_config(platform, approved))
    www = destination / "www"
    www.mkdir()
    (www / "index.html").write_text(PLACEHOLDER_PAGE)
    (destination / "qa-origin.txt").write_text(approved + "\n")
    return approved


def origin_from_args(argv: list[str]) -> tuple[str, Path, str | None]:
    if len(argv) < 3:
        raise ValueError(
            "Usage: prepare_connected.py <android|ios> <destination> [PAPER_QA_ORIGIN]"
        )
    origin = argv[3] if len(argv) > 3 else os.environ.get("PAPER_QA_ORIGIN")
    return argv[1], Path(argv[2]), origin


if __name__ == "__main__":
    try:
        platform, destination, origin = origin_from_args(sys.argv)
        approved = prepare(platform, destination, origin)
    except (ValueError, FileExistsError) as error:
        sys.exit(str(error))
    print(approved)

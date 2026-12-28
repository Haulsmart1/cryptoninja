"""Verify a generated connected paper-only QA project stays on one HTTPS origin."""

from __future__ import annotations

from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_origin import AUTH_RETURN_PATHS, approved_qa_origin

IDENTIFIERS = {
    "android": "app.cryptoninja.android",
    "ios": "app.cryptoninja.ios",
}
FORBIDDEN = (
    "127.0.0.1",
    "localhost",
    "NSAllowsLocalNetworking",
    "review_network",
    "Open Crypto Ninja",
    "crypto-ninja.app",
    "cryptoninja-navy.vercel.app",
    "cryptoninja-o0cg.onrender.com",
    "invalid.example.cryptoninja.review",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def check_project(project: Path, platform: str, origin: str | None = None) -> None:
    approved = approved_qa_origin(origin or (project / "qa-origin.txt").read_text())
    identifier = IDENTIFIERS[platform]
    config_text = _read(project / "config.xml")
    page = _read(project / "www" / "index.html")
    combined = config_text + "\n" + page

    for needle in FORBIDDEN:
        if needle in combined:
            raise AssertionError(f"Connected project contains forbidden value: {needle}")

    widget = ET.parse(project / "config.xml").getroot()
    widget_id = widget.get("id")
    if widget_id != identifier:
        raise AssertionError(f"Expected widget id {identifier}, found {widget_id}")
    if platform == "ios" and widget.get("ios-CFBundleIdentifier") not in {None, identifier}:
        raise AssertionError("iOS bundle identifier must remain app.cryptoninja.ios")

    content = widget.find("{http://www.w3.org/ns/widgets}content")
    if content is None or content.get("src") != f"{approved}/":
        raise AssertionError("Connected project must load the approved HTTPS origin.")

    hrefs = {
        node.get("href")
        for node in widget.findall("{http://www.w3.org/ns/widgets}allow-navigation")
    }
    if f"{approved}/*" not in hrefs:
        raise AssertionError("Connected project must allow navigation on the QA origin.")
    for path in AUTH_RETURN_PATHS:
        if f"{approved}{path}" not in hrefs and f"{approved}{path}*" not in hrefs:
            raise AssertionError(f"Missing auth return path {path}")

    if platform == "android":
        if "android.permission.INTERNET" not in config_text:
            raise AssertionError("Connected Android config must request INTERNET.")
        if "usesCleartextTraffic" not in config_text:
            raise AssertionError("Connected Android config must disable cleartext traffic.")
    if platform == "ios" and "NSAllowsLocalNetworking" in config_text:
        raise AssertionError("Connected iOS config must not allow local networking.")


def check_android_manifest(manifest: Path) -> None:
    manifest = manifest.resolve()
    text = manifest.read_text(encoding="utf-8")
    package_files = [
        manifest.parents[2] / "build.gradle",
        manifest.parents[3] / "cdv-gradle-config.json",
        manifest.parent / "res" / "xml" / "config.xml",
    ]
    package_text = text + "".join(
        path.read_text(encoding="utf-8") for path in package_files if path.exists()
    )
    if "app.cryptoninja.android" not in package_text:
        raise AssertionError("Connected Android package must be app.cryptoninja.android.")
    if "android.permission.INTERNET" not in text:
        raise AssertionError("Connected Android release manifest must include INTERNET.")
    if "usesCleartextTraffic" not in text or 'usesCleartextTraffic="false"' not in text:
        raise AssertionError("Connected Android manifest must disable cleartext traffic.")
    if "127.0.0.1" in text or "review_network" in text:
        raise AssertionError("Connected Android manifest must not include the loopback review network.")


def check_ios_plist(plist: Path) -> None:
    plist = plist.resolve()
    text = plist.read_bytes()
    identity_blobs = [text]
    for candidate in plist.parents[1].rglob("*"):
        if candidate.suffix in {".plist", ".pbxproj", ".xml"} and candidate.is_file():
            identity_blobs.append(candidate.read_bytes())
    if not any(b"app.cryptoninja.ios" in blob for blob in identity_blobs):
        raise AssertionError("Connected iOS bundle identifier must be app.cryptoninja.ios.")
    if b"NSAllowsLocalNetworking" in text:
        raise AssertionError("Connected iOS Info.plist must not allow local networking.")
    if b"127.0.0.1" in text:
        raise AssertionError("Connected iOS Info.plist must not include the loopback review host.")


if __name__ == "__main__":
    project = Path(sys.argv[1])
    platform = sys.argv[2]
    origin = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else None
    check_project(project, platform, origin)
    args = sys.argv[3:]
    if "--manifest" in sys.argv:
        check_android_manifest(Path(sys.argv[sys.argv.index("--manifest") + 1]))
    if "--plist" in sys.argv:
        check_ios_plist(Path(sys.argv[sys.argv.index("--plist") + 1]))
    print("connected paper-only QA project verified")

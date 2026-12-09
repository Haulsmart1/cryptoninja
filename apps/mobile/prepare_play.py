"""Prepare an isolated Android release project from a reviewed paper-only origin."""
from pathlib import Path
from urllib.parse import urlsplit
import json
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PACKAGE = "app.cryptoninja.android"
# Populate only after verifying the deployed paper-only configuration and auth callback.
APPROVED_ORIGIN = None


def prepare(destination, origin):
    if not origin:
        raise ValueError("No verified paper-only HTTPS origin is configured.")
    url = urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.port or url.path or url.query or url.fragment):
        raise ValueError("Expected a reviewed HTTPS origin without a path or credentials.")
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(ROOT / "package-lock.json", destination / "package-lock.json")
    package = json.loads((ROOT / "package.json").read_text())
    package["cordova"] = {"platforms": ["android"]}
    package["scripts"] = {"bundle": "cordova build android --release -- --packageType=bundle"}
    (destination / "package.json").write_text(json.dumps(package, indent=2) + "\n")
    widget = ET.Element("widget", {"xmlns": "http://www.w3.org/ns/widgets",
                                   "id": PACKAGE, "version": "0.1.0"})
    ET.SubElement(widget, "name").text = "Crypto Ninja"
    ET.SubElement(widget, "content", {"src": origin + "/"})
    ET.SubElement(widget, "allow-navigation", {"href": origin + "/*"})
    ET.ElementTree(widget).write(destination / "config.xml", encoding="utf-8", xml_declaration=True)
    (destination / "www").mkdir()
    # Cordova expects a web directory. The configured HTTPS entry supplies the interface.
    (destination / "www" / "index.html").write_text("<!doctype html><title>Crypto Ninja</title>\n")


if __name__ == "__main__":
    try:
        prepare(Path(sys.argv[1]), APPROVED_ORIGIN)
    except ValueError as error:
        sys.exit(str(error))

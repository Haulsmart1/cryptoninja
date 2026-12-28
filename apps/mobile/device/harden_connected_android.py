"""Keep the connected Android release manifest online-only and HTTPS-only."""

from pathlib import Path
import xml.etree.ElementTree as ET

manifest = Path("platforms/android/app/src/main/AndroidManifest.xml")
android = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", android)
tree = ET.parse(manifest)
root = tree.getroot()

permissions = {
    permission.get(f"{{{android}}}name")
    for permission in root.findall("uses-permission")
}
if "android.permission.INTERNET" not in permissions:
    permission = ET.Element("uses-permission")
    permission.set(f"{{{android}}}name", "android.permission.INTERNET")
    root.insert(0, permission)

application = root.find("application")
if application is None:
    raise SystemExit("Connected Android manifest is missing the application element.")
application.set(f"{{{android}}}usesCleartextTraffic", "false")
network = application.get(f"{{{android}}}networkSecurityConfig")
if network and "review_network" in network:
    del application.attrib[f"{{{android}}}networkSecurityConfig"]

tree.write(manifest, encoding="utf-8", xml_declaration=True)

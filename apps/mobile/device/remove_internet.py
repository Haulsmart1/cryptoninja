"""Remove the generated network permission from the isolated offline project."""
from pathlib import Path
import xml.etree.ElementTree as ET

manifest = Path("platforms/android/app/src/main/AndroidManifest.xml")
android = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", android)
tools = "http://schemas.android.com/tools"
ET.register_namespace("tools", tools)
root = ET.parse(manifest)
for permission in root.findall("uses-permission"):
    if permission.get(f"{{{android}}}name") == "android.permission.INTERNET":
        permission.set(f"{{{tools}}}node", "remove")
root.write(manifest, encoding="utf-8", xml_declaration=True)

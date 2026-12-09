"""Check installed signing metadata on a Mac without modifying its keychain or profiles."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import plistlib
import re
import subprocess

TEAM = "8FYZR668B9"
BUNDLE = "app.cryptoninja.ios"
keychain = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"], check=True, capture_output=True).stdout
identities = set(re.findall(rb"\b[0-9A-F]{40}\b", keychain.upper()))
matches = 0
roots = ["Library/Developer/Xcode/UserData/Provisioning Profiles", "Library/MobileDevice/Provisioning Profiles"]
for root in roots:
    for path in (Path.home() / root).glob("*.mobileprovision"):
        result = subprocess.run(["security", "cms", "-D", "-i", str(path)], capture_output=True)
        if result.returncode:
            continue
        profile = plistlib.loads(result.stdout)
        entitlements = profile.get("Entitlements", {})
        prefixes = profile.get("ApplicationIdentifierPrefix", [])
        if TEAM not in profile.get("TeamIdentifier", []) or entitlements.get("application-identifier") not in {p + "." + BUNDLE for p in prefixes}:
            continue
        if profile["ExpirationDate"].replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
            continue
        if not profile.get("ProvisionedDevices") or not entitlements.get("get-task-allow"):
            continue
        hashes = {hashlib.sha1(cert).hexdigest().upper().encode() for cert in profile.get("DeveloperCertificates", [])}
        matches += bool(identities & hashes)
print("Development signing preflight:", "matching installed identity and profile; verify review device membership" if matches else "no matching installed identity/profile pair")

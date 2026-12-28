from pathlib import Path
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as bundle:
    manifest = bundle.read("base/manifest/AndroidManifest.xml")
    assert b"app.cryptoninja.android" in manifest
    assert b"android.permission.INTERNET" not in manifest
    assert bundle.read("base/assets/www/index.html") == Path("../qa-device-build/www/index.html").read_bytes()
    assert not any(n.startswith("META-INF/") and n.endswith((".RSA", ".DSA", ".EC")) for n in bundle.namelist())

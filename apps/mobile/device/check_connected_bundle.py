"""Verify a connected unsigned Android release bundle keeps INTERNET and the store id."""

from pathlib import Path
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as bundle:
    manifest = bundle.read("base/manifest/AndroidManifest.xml")
    page = bundle.read("base/assets/www/index.html")
    assert b"app.cryptoninja.android" in manifest
    assert b"android.permission.INTERNET" in manifest
    assert b"127.0.0.1" not in manifest
    assert b"review_network" not in manifest
    assert b"Open Crypto Ninja" not in page
    assert b"127.0.0.1" not in page
    assert not any(
        name.startswith("META-INF/") and name.endswith((".RSA", ".DSA", ".EC"))
        for name in bundle.namelist()
    )

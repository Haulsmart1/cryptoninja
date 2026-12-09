"""Generate an offline-only Cordova project for internal device QA."""
from pathlib import Path
import json
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "services/trading-engine/app"))
from paper import PaperExecutor

platform = sys.argv[1]
identifier = {"android": "app.cryptoninja.android", "ios": "app.cryptoninja.ios"}[platform]
out = Path(sys.argv[2])
out.mkdir()
www = out / "www"
www.mkdir()
project = json.loads((ROOT / "package.json").read_text())
project["cordova"] = {"platforms": [platform]}
project.pop("scripts")
(out / "package.json").write_text(json.dumps(project, indent=2))
shutil.copyfile(ROOT / "package-lock.json", out / "package-lock.json")
config = ET.Element("widget", {"xmlns": "http://www.w3.org/ns/widgets", "id": identifier, "version": "1.0.0"})
ET.SubElement(config, "name").text = "Crypto Ninja QA"
ET.SubElement(config, "content", {"src": "index.html"})
ET.ElementTree(config).write(out / "config.xml", encoding="utf-8", xml_declaration=True)
fill = PaperExecutor().create_order("BTC-GBP", "buy", 0.00002, 50000)
assert fill.status == "filled_paper"
page = (ROOT / "device/entry.html").read_text().replace("{{symbol}}", fill.symbol).replace("{{quantity}}", f"{fill.quantity:.5f}").replace("{{price}}", f"{fill.price:,.2f}").replace("{{value}}", f"{fill.quantity * fill.price:.2f}")
(www / "index.html").write_text(page)

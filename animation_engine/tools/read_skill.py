"""Print a pinned upstream guide as reference text. No installation or execution."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

lock = Path(__file__).resolve().parents[1] / "references/skills.lock.json"
guides = json.loads(lock.read_text())
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("guide", choices=guides)
source = guides[parser.parse_args().guide]
with urlopen(source["url"], timeout=15) as response:
    body = response.read()
if hashlib.sha256(body).hexdigest() != source["sha256"]:
    raise SystemExit("来源内容变化，请核对锁文件")
print(source["url"], source["license"])
print(body.decode())

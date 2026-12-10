"""Local verification and placement. Python 3; never exports or modifies a Gerber."""
import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

NAME = "HMC634LC4_RevB5_Gerber.zip"
PREFIX = "a460dba5"
OLD = "b48963135756165c856b128be18960e82fa4d4b6f721dd050f80047ddc269cc4"
FORBIDDEN = ("禁止投板", "复核专用", "尚未签核", "do not fabricate", "no_release")

def normalize(name, data):
    if name.endswith(".gbrjob"):
        obj = json.loads(data.decode("utf-8-sig"))
        obj.get("Header", {}).pop("CreationDate", None)
        return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return b"\n".join(line.rstrip() for line in data.splitlines() if not re.search(
        rb"CreationDate|^G04 Created by KiCad.* date |^; DRILL file .* date ", line))

def inspect(src, expected_file):
    expected = json.loads(expected_file.read_text(encoding="utf-8"))
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        if len(names) != 16 or set(names) != set(expected["members"]) or z.testzip() is not None:
            raise ValueError("ZIP members or CRC differ")
        notes = z.read("FAB_NOTES.txt").decode("utf-8-sig")
        if any(word.lower() in notes.lower() for word in FORBIDDEN):
            raise ValueError("The ZIP still contains a review-only / do-not-fabricate notice")
        if not re.search(r"Rev\s*B5", notes, re.I):
            raise ValueError("FAB_NOTES does not identify Rev B5")
        for name, sha in expected["artifacts"].items():
            if hashlib.sha256(normalize(name, z.read(name))).hexdigest() != sha:
                raise ValueError("Manufacturing content differs: " + name + ". Stop and inspect both exports.")
        rows = re.findall(r"^\s*(-?[\d.]+)\s+(-?[\d.]+)\s+([\d.]+)\s+(U1_EP|J1J2_LAUNCH)\s*$", notes, re.M)
        if [list(r) for r in rows] != expected["pofv"]:
            raise ValueError("POFV schedule differs; do not substitute the THRU schedule")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("zip", type=Path)
    p.add_argument("--sha256", required=True, help="64-hex digest from the independent release record")
    a = p.parse_args()
    s = a.sha256.lower()
    t = a.zip.read_bytes()
    actual = hashlib.sha256(t).hexdigest()
    if not re.fullmatch(r"[0-9a-f]{64}", s) or not s.startswith(PREFIX) or actual != s or actual == OLD:
        raise SystemExit("Release ZIP SHA-256 does not match the stated independent release digest.")
    base = Path(__file__).resolve().parent
    inspect(a.zip, base / "主板一致性对照.json")
    target = base.parent / "01_主板Gerber" / NAME
    with target.open("xb") as f:
        f.write(t)
    (target.parent / "主板Gerber_SHA256.txt").write_text(actual + "  " + NAME + "\n", encoding="utf-8")
    print("Validated and copied unchanged:", target.name, actual)
    print("Still require CAM production-file confirmation. No order was placed.")

if __name__ == "__main__":
    main()

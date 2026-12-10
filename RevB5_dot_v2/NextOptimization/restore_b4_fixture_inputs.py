"""Validate two locked RF models from extracted cb654ad; optionally install missing copies."""
import argparse
import hashlib
import sys
from pathlib import Path

FILES = {
    "MainBoard_MATLAB/MainBoard_W18_SinglePort_ToU1.s2p": "a4362578ece989dd78f6b5957729133a3eb136bb7553116883ca8a000cd0ebf5",
    "THRU_SingleEnd_W18/MATLAB/THRU_SingleEnd_W18.s2p": "35e98e1e6725aa95f427627d0109de6a736087d22002c6cd7403d8fd0de85509",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("b4", type=Path, help="B4-cb654ad extracted directory")
    ap.add_argument("root", type=Path, help="root of the target git checkout")
    ap.add_argument("--copy-missing", action="store_true", help="never overwrites")
    a = ap.parse_args()
    root = a.root.resolve(strict=True)
    if not (root / ".git").exists() or not (root / "RevB5_dot_v2").is_dir():
        ap.error("Target is not a 建板 source checkout with RevB5_dot_v2.")
    checked = []
    for name, expected in FILES.items():
        data = (a.b4 / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"B4 SHA mismatch: {name}")
        p = root / name
        if not p.resolve().is_relative_to(root) or p.is_symlink():
            raise ValueError(f"Unsafe target: {name}")
        if p.exists() and p.read_bytes() != data:
            raise ValueError(f"Refuse to overwrite divergent target: {name}")
        checked.append((name, p, data))
    missing = []
    for name, p, data in checked:
        if not p.exists():
            if not a.copy_missing:
                missing.append(name)
                print(f"MISSING {name}")
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("xb") as f:
                f.write(data)
        print(f"OK {name}")
    return bool(missing)

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))

"""Read-only SHA-256 gate for the exact five locked Rev B5 objects in 建板."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

CHECKS = (
    ("RevB5_dot_v2/KiCad", "HMC634LC4_6GHz_RevB5.kicad_pcb",
     "fb6561536e099e49cdebc5f8492dd8cc07d152ebc4500e22c9c82e1adebd58f8"),
    ("RevB5_dot_v2/KiCad", "HMC634LC4_6GHz_RevB5.kicad_sch",
     "b8b99a4b301ffc17d1538ab136c252fd0d3a9b5e7927b32073926c9c613ec64e"),
    ("RevB5_dot_v2_打样目录", "HMC634LC4_RevB5_Gerber.zip",
     "a460dba5c703b42c8a93aeb1e18df6945c3647b5bd9a53c80318834688e7e243"),
    ("RevB5_dot_v2/制造复核_禁止投板", "HMC634LC4_RevB5_Gerber.zip",
     "b48963135756165c856b128be18960e82fa4d4b6f721dd050f80047ddc269cc4"),
    ("RevB5_dot_v2_打样目录", "THRU_RevB_Gerber.zip",
     "b48eb232a25e89f44362de8b403523cf0f38a2e0928982a8228e25035133606d"),
)


def audit(root):
    errors = []
    for directory, basename, expected in CHECKS:
        paths = sorted((root / directory).rglob(basename))
        if len(paths) != 1 or not paths[0].is_file() or paths[0].is_symlink() or not paths[0].resolve().is_relative_to(root):
            errors.append(f"Expected one in-tree regular file: {directory} / {basename}; found {len(paths)}")
            continue
        relative = paths[0].relative_to(root).as_posix()
        with paths[0].open("rb") as f:
            h = sha256()
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() != expected:
            errors.append(f"SHA-256 mismatch: {relative}: {h.hexdigest()}")
            continue
        print(f"OK {relative} {expected}")
    for error in errors:
        print(f"HOLD: {error}", file=sys.stderr)
    return int(bool(errors))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    return audit(ap.parse_args().root.resolve(strict=True))

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        raise SystemExit(str(exc))

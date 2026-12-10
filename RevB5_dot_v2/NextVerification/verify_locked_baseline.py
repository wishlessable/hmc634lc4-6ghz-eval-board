"""Verify that this analysis overlay does not replace the released design files."""
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PINNED = {
    "KiCad/HMC634LC4_6GHz_RevB5.kicad_pcb":
        "fb6561536e099e49cdebc5f8492dd8cc07d152ebc4500e22c9c82e1adebd58f8",
    "KiCad/HMC634LC4_6GHz_RevB5.kicad_sch":
        "b8b99a4b301ffc17d1538ab136c252fd0d3a9b5e7927b32073926c9c613ec64e",
    # This repository keeps the release Gerbers in the sibling folder
    # RevB5_dot_v2_打样目录/ instead of the original author's Fabrication/.
    "../RevB5_dot_v2_打样目录/01_主板Gerber/HMC634LC4_RevB5_Gerber.zip":
        "a460dba5c703b42c8a93aeb1e18df6945c3647b5bd9a53c80318834688e7e243",
    "../RevB5_dot_v2_打样目录/02_THRU_Gerber/THRU_RevB_Gerber.zip":
        "b48eb232a25e89f44362de8b403523cf0f38a2e0928982a8228e25035133606d",
    # The original Backup/RevB5_正式裸板打样投板目录.zip (1e527b95...) is not
    # part of this repository; the review-only main Gerber ZIP is pinned instead.
    "制造复核_禁止投板/HMC634LC4_RevB5_Gerber.zip":
        "b48963135756165c856b128be18960e82fa4d4b6f721dd050f80047ddc269cc4",
}


def main() -> int:
    errors = []
    for name, expected in PINNED.items():
        path = ROOT / name
        try:
            with path.open("rb") as stream:
                digest = sha256()
                for chunk in iter(lambda: stream.read(128 * 1024), b""):
                    digest.update(chunk)
        except OSError as exc:
            errors.append(f"{name}: {exc}")
            continue
        if digest.hexdigest() != expected:
            errors.append(f"{name}: SHA-256 mismatch")
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print(f"PASS: {len(PINNED)} locked baseline files match repository baseline 7a6e6c5")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())

"""SHA256SUMS generator / read-only verifier. Python 3.8+, standard library."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata

POLICY = Path(__file__).with_name("manifest_excludes.txt")
PROJECTS = {
    "KiCad": "HMC634LC4_6GHz_RevB5",
    "Coupons/B5_2X": "B5_2X",
    "Coupons/B5_VERIFY_LINE": "B5_VERIFY_LINE",
}
REQUIRED_RULES = {
    *(folder + "/*.kicad_prl" for folder in PROJECTS),
    *(folder + "/.history/" for folder in PROJECTS),
    *(f"{folder}/~{project}.kicad_{ext}.lck"
      for folder, project in PROJECTS.items() for ext in ("pro", "pcb", "sch")),
    "sim/evidence/raw/",
    "RevB5_波形01_断线棕断与POR.zip",
    "RevB5_波形02_强制芯片供电轨.zip",
}
INDEX = "SHA256SUMS"


def read_rules(path):
    check_kind(path)
    rules = [s for s in path.read_text(encoding="utf-8-sig").splitlines()
             if s.strip() and not s.startswith("#")]
    if set(rules) != REQUIRED_RULES or len(rules) != len(REQUIRED_RULES):
        raise ValueError("unexpected exclusion policy; review explicit paths before changing scope")
    return frozenset(rules)


def check_kind(path):
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        raise ValueError("symlink/junction/reparse point rejected: " + str(path))
    if not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
        raise ValueError("special file rejected: " + str(path))
    return s.st_mode


def safe_name(rel, allowed_git_path=None):
    # The same manifest must represent the same files under Windows and POSIX.
    parts = rel.split("/")
    for i, part in enumerate(parts):
        if (not part or part in {".", ".."} or part.endswith((" ", ".")) or
                any(ord(c) < 32 or c in '<>:"\\|?*' for c in part) or
                (part.casefold() == ".git" and "/".join(parts[:i+1]) != allowed_git_path) or
                re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", part)):
            raise ValueError("unsafe/nonportable relative path: " + repr(rel))


def unique_name(rel, names):
    key = unicodedata.normalize("NFC", rel).casefold()
    if key in names:
        raise ValueError("duplicate or Windows-ambiguous path: " + rel)
    names.add(key)


def excluded_file(rel, rules):
    if rel in rules:
        return True
    if "sim/evidence/raw/" in rules and rel.startswith("sim/evidence/raw/"):
        return True
    folder, _, name = rel.rpartition("/")
    return name.endswith(".kicad_prl") and folder + "/*.kicad_prl" in rules


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def inventory(root, rules):
    rows, names = {}, set()
    def walk(d, history=None):
        for path in d.iterdir():
            rel = path.relative_to(root).as_posix()
            safe_name(rel, history + "/.git" if history else None)
            unique_name(rel, names)
            mode = check_kind(path)
            if stat.S_ISDIR(mode):
                if path.name == ".history":
                    if rel + "/" not in rules:
                        raise ValueError("unexpected local history outside exclusions: " + rel)
                    walk(path, rel)
                    continue
                if rel == INDEX or rel in rules or path.name == "__pycache__":
                    raise ValueError("unexpected directory: " + rel)
                walk(path, history)
                continue
            if history or rel == INDEX or excluded_file(rel, rules):
                continue
            if path.name in (".history", "fp-info-cache") or path.name.endswith((".lck", ".pyc", ".kicad_prl")):
                raise ValueError("unexpected temporary/local file outside exclusions: " + rel)
            rows[rel] = file_hash(path)
    walk(root)
    return rows


def declared(path):
    rows, names = {}, set()
    for line in path.read_text(encoding="utf-8").split("\n"):
        if not line:
            continue
        m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not m:
            raise ValueError("invalid SHA256SUMS record: " + repr(line[:90]))
        digest, rel = m.groups()
        safe_name(rel)
        unique_name(rel, names)
        if rel == INDEX:
            raise ValueError("SHA256SUMS cannot list itself")
        rows[rel] = digest
    return rows


def verify(path, current):
    expected = declared(path)
    problems = []
    for rel in sorted(set(current) | set(expected)):
        if rel not in expected:
            problems.append("unlisted: " + rel)
        elif rel not in current:
            problems.append("listed but missing or outside scope: " + rel)
        elif current[rel] != expected[rel]:
            problems.append("changed: " + rel)
    if problems:
        raise ValueError("SHA256SUMS mismatch:\n" + "\n".join(problems))


def write_index(dest, rows):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, prefix=".SHA256SUMS.",
                                         delete=False, encoding="utf-8", newline="\n") as f:
            tmp = Path(f.name)
            for p in sorted(rows):
                f.write(rows[p] + "  " + p + "\n")
        if dest.exists():
            os.chmod(tmp, stat.S_IMODE(dest.stat().st_mode))
        os.replace(tmp, dest)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--verify", action="store_true", help="only check; never rewrite SHA256SUMS")
    a = p.parse_args(argv)
    root = a.root.absolute()
    try:
        if not stat.S_ISDIR(check_kind(root)):
            raise ValueError("supply the engineering package directory, not a file")
        rows = inventory(root, read_rules(POLICY))
        if a.verify:
            verify(root / INDEX, rows)
        else:
            write_index(root / INDEX, rows)
        print("SHA256SUMS: %d files %s" % (len(rows), "verified" if a.verify else "indexed"))
        return 0
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

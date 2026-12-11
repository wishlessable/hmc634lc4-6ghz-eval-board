"""Run: python -B release/test_manifest_scope.py (no source or network needed)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

RELEASE = Path(__file__).resolve().parent
ZIPS = ("RevB5_波形01_断线棕断与POR.zip", "RevB5_波形02_强制芯片供电轨.zip")


class ScopeCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "工 程 Ω" / "RevB5_dot_v2"
        (self.root / "release").mkdir(parents=True)
        self.script = self.root / "release/manifest.py"
        self.index = self.root / "SHA256SUMS"
        for name in ("manifest.py", "manifest_excludes.txt"):
            shutil.copyfile(RELEASE / name, self.root / "release" / name)
        self.put("KiCad/主板.kicad_pcb")
        self.put("校准片/独立线.zip")
        self.put("sim/evidence/略图.csv")
        for f in ("KiCad/主板.kicad_prl", "sim/evidence/raw/sub/长波形.raw", *ZIPS):
            self.put(f)

    def put(self, rel, value=b"fixture"):
        f = self.root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(value)
        return f

    def run_cmd(self, *args, good=True):
        result = subprocess.run([sys.executable, "-B", str(self.script), str(self.root), *args],
                                capture_output=True)
        if good:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def test_exact_scope_and_repeatability(self):
        self.run_cmd()
        orig = self.index.read_bytes()
        entries = {l[66:] for l in orig.decode().splitlines()}
        self.assertEqual(entries, {"release/manifest.py", "release/manifest_excludes.txt",
                                  "KiCad/主板.kicad_pcb", "校准片/独立线.zip", "sim/evidence/略图.csv"})
        for f in ("KiCad/主板.kicad_prl", "sim/evidence/raw/sub/长波形.raw", *ZIPS):
            self.put(f, b"changed excluded content")
        self.run_cmd("--verify")
        self.run_cmd()
        self.assertEqual(orig, self.index.read_bytes())
        self.assertNotIn(b"\r", orig)

    def test_unlisted_and_similarly_named_are_not_ignored(self):
        self.run_cmd()
        for n in ("extra.txt", "nested/"+ZIPS[0], "新波形.zip", "sim/evidence/raw2/wave",
                  "复核版主板Gerber.zip"):
            with self.subTest(name=n):
                p = self.put(n)
                self.assertIn(b"unlisted:", self.run_cmd("--verify", good=False).stderr)
                p.unlink()

    def test_renamed_prl_is_not_ignored_outside_kicad(self):
        self.run_cmd()
        self.put("KiCad/sub/project.kicad_prl")
        self.run_cmd("--verify", good=False)

    def test_coupon_local_files(self):
        self.run_cmd()
        before = self.index.read_bytes()
        for name in ("B5_2X", "B5_VERIFY_LINE"):
            self.put(f"Coupons/{name}/{name}.kicad_prl")
            self.put(f"Coupons/{name}/.history/.git/HEAD")
            self.put(f"Coupons/{name}/~{name}.kicad_pcb.lck")
        self.run_cmd("--verify")
        self.run_cmd()
        self.assertEqual(self.index.read_bytes(), before)

    def test_local_file_moved_outside_project(self):
        self.run_cmd()
        local = self.put("Coupons/B5_2X/B5_2X.kicad_prl")
        self.run_cmd("--verify")
        for other in ("Other", "Coupons/B5_2X/nested", "Coupons/B5_2X-copy"):
            misplaced = self.put(other + "/" + local.name)
            for args in ((), ("--verify",)):
                error = self.run_cmd(*args, good=False).stderr
                self.assertIn(b"outside exclusions: " + other.encode() + b"/", error)
            misplaced.unlink()
        for folder in ("Other/.history", "KiCad/sub/.history", "Coupons/B5_2X/nested/.history"):
            local_history = self.put(folder + "/README.txt")
            self.assertIn(b"outside exclusions", self.run_cmd(good=False).stderr)
            local_history.unlink()
            local_history.parent.rmdir()

    def test_coupon_copper_change_with_local_files(self):
        pcb = self.put("Coupons/B5_VERIFY_LINE/B5_VERIFY_LINE.kicad_pcb")
        self.run_cmd()
        self.put("Coupons/B5_VERIFY_LINE/B5_VERIFY_LINE.kicad_prl")
        pcb.write_bytes(b"changed copper")
        result = self.run_cmd("--verify", good=False)
        self.assertIn(b"changed: Coupons/B5_VERIFY_LINE/B5_VERIFY_LINE.kicad_pcb", result.stderr)

    def test_corrupt_delete(self):
        self.run_cmd()
        orig = self.index.read_bytes()
        f = self.put("KiCad/主板.kicad_pcb", b"wrong")
        self.assertIn(b"changed:", self.run_cmd("--verify", good=False).stderr)
        f.unlink()
        self.assertIn(b"missing", self.run_cmd("--verify", good=False).stderr)
        self.assertEqual(orig, self.index.read_bytes())

    def test_crlf_record_order(self):
        self.run_cmd()
        lines = self.index.read_bytes().splitlines()
        self.index.write_bytes(b"\r\n".join(reversed(lines))+b"\r\n")
        self.run_cmd("--verify")

    def test_unsafe_duplicates_or_malformed_inventory(self):
        self.run_cmd()
        old = self.index.read_bytes()
        first = old.splitlines(keepends=True)[0]
        for row in (first, b"BAD  x\n", b"a"*64+b"  .."+b"/secret\n", b"a"*64+b"  C:\\tmp\\x\n"):
            self.index.write_bytes(old + row)
            self.run_cmd("--verify", good=False)

    def test_reject_broad_exclude(self):
        self.run_cmd()
        policy = self.root / "release/manifest_excludes.txt"
        with policy.open("a", encoding="utf-8") as f:
            f.write("KiCad/\n")
        self.run_cmd("--verify", good=False)
        self.run_cmd(good=False)

    def test_symlinks_including_excluded_tree_and_inventory(self):
        self.run_cmd()
        other = Path(self.tmp.name) / "not_in_package"
        other.write_bytes(b"outside")
        link = self.root / "sim/evidence/raw/link"
        try:
            link.symlink_to(other)
        except OSError as ex:
            if getattr(ex, "winerror", None) != 1314:
                raise
            # NTFS junctions exercise both reparse-point checks without SeCreateSymbolicLinkPrivilege.
            import _winapi
            directory = other.with_suffix(".dir")
            directory.mkdir()
            _winapi.CreateJunction(str(directory), str(link))
            self.run_cmd("--verify", good=False)
            link.rmdir()
            self.index.unlink()
            _winapi.CreateJunction(str(directory), str(self.index))
            self.run_cmd(good=False)
            self.index.rmdir()
            return
        self.run_cmd("--verify", good=False)
        link.unlink()
        self.index.unlink()
        self.index.symlink_to(other)
        self.run_cmd(good=False)
        self.assertEqual(other.read_bytes(), b"outside")

    def test_declared_excluded_file_is_not_silently_accepted(self):
        self.run_cmd()
        with self.index.open("a",encoding="utf-8") as f:
            f.write("a"*64 + "  " + ZIPS[0] + "\n")
        self.assertIn(b"outside scope", self.run_cmd("--verify", good=False).stderr)

    def test_stale_lock_rejects_write_without_replacing_inventory(self):
        self.run_cmd()
        before = self.index.read_bytes()
        self.put("KiCad/board.lck")
        self.run_cmd(good=False)
        self.assertEqual(self.index.read_bytes(),before)

    def test_digest_uses_binary_bytes(self):
        self.put("校准片/独立线.zip", bytes(range(256))*5111)
        self.run_cmd()
        self.run_cmd("--verify")
        if shutil.which("sha256sum"):
            run = subprocess.run(["sha256sum","-c","SHA256SUMS"],cwd=self.root,capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)

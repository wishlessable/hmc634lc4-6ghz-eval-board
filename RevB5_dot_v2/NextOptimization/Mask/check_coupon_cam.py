"""按上轮交接 SHA-256 和临时 KiCad 重导出的 14 个制造成员，核对两块券。"""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BOARD = Path(__file__).resolve().parents[2]
COUPONS = BOARD / "Coupons"
sys.path.insert(0, str(COUPONS))
from check_and_package import LAYERS, canon

# rev 24812db 的 PCB 和完整 ZIP；先锁定交接实物再同导出结果比较。
BASELINE = {
    "B5_2X": (
        "45e67b4002786abdeb498e074be129e9031aea93faeaa2a88f7b889ac9c3eb94",
        "58caf3ba3b00d10a039a5fb8ceb16e0e85f619f799b3ef17482515d74aeae5e5",
    ),
    "B5_VERIFY_LINE": (
        "3f1bd1dc9cfa56802de6dd6a1ebaf8cdeb5626becc696b41bd2bc2f9d32da907",
        "7b93b00cf85e2dbdbf5e864f098f6b602014818101488225b1093d335f81bba8",
    ),
}


def check(cli):
    version = subprocess.check_output([cli, "version"], text=True).strip()
    if version != "10.0.8":
        raise RuntimeError(f"需要 KiCad 10.0.8，当前 {version}")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, expected in BASELINE.items():
            pcb = COUPONS / name / (name + ".kicad_pcb")
            archive = COUPONS / "CAM_ENGINEERING_HOLD" / name / (name + "_ENGINEERING_HOLD.zip")
            actual = tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in (pcb, archive))
            if actual != expected:
                raise ValueError(f"{name} PCB 或 ZIP 与上轮基线不一致")
            stage = root / "Coupons" / name
            shutil.copytree(pcb.parent, stage)
            source = str(stage / pcb.name)
            output = root / "export" / name
            output.mkdir(parents=True)
            subprocess.run([cli, "pcb", "export", "gerbers", "--layers", LAYERS,
                            "--board-plot-params", "--check-zones", "-o", str(output), source],
                           check=True, stdout=subprocess.PIPE)
            subprocess.run([cli, "pcb", "export", "drill", "--format", "excellon", "--drill-origin",
                            "absolute", "--excellon-units", "mm", "--excellon-separate-th",
                            "-o", str(output), source], check=True, stdout=subprocess.PIPE)
            with zipfile.ZipFile(archive) as z:
                members = {n for n in z.namelist() if n.endswith((".gbr", ".gbrjob", ".drl"))}
                if len(members) != 14 or members != {p.name for p in output.iterdir()}:
                    raise ValueError(f"{name} 制造成员集合改变")
                previous = root / "archive" / name
                previous.mkdir(parents=True)
                for member in sorted(members):
                    ref = previous / member
                    ref.write_bytes(z.read(member))
                    if canon(ref) != canon(output / member):
                        raise ValueError(f"{name}/{member} 规范化后有差异")
            print(f"{name}: PCB + ZIP SHA-256 OK; 14/14 normalized CAM members identical")


if __name__ == "__main__":
    check(sys.argv[1] if len(sys.argv) > 1 else "kicad-cli")

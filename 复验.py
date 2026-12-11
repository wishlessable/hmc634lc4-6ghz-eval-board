"""在临时副本复验本次交付的 Rev B5 工程。从任意工作目录运行均可。"""
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
INDEX = "工程文件_SHA256SUMS.txt"
BOARD = Path("RevB5_dot_v2")
MECHANICAL = BOARD / "NextOptimization/Mechanical"
MASK = BOARD / "NextOptimization/Mask"
PROJECTS = (
    (BOARD / "KiCad", "HMC634LC4_6GHz_RevB5"),
    (BOARD / "Coupons/B5_2X", "B5_2X"),
    (BOARD / "Coupons/B5_VERIFY_LINE", "B5_VERIFY_LINE"),
)


def copy_verified_files(destination):
    entries = (ROOT / INDEX).read_text(encoding="utf-8").splitlines()
    for entry in entries:
        digest, name = entry.split("  ", 1)
        rel = PurePosixPath(name)
        src = ROOT / rel
        target = destination / rel
        if (rel.is_absolute() or ".." in rel.parts or "\\" in name or ":" in name
                or not src.resolve().is_relative_to(ROOT)
                or not target.resolve().is_relative_to(destination.resolve())):
            raise ValueError(f"工程清单路径越界：{name}")
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"文件与交付版本不一致：{name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    print(f"已核对 {len(entries)} 个文件的 SHA-256。", flush=True)


def find_cli(bin_dir):
    name = "kicad-cli.exe" if os.name == "nt" else "kicad-cli"
    if bin_dir is not None:
        return (bin_dir / name).resolve(strict=True)
    found = shutil.which(name)
    if found:
        return Path(found).resolve()
    if os.name == "nt":
        for base in (Path(os.environ.get("ProgramFiles", "C:/Program Files")), Path("C:/")):
            guess = base / "KiCad/10.0/bin" / name
            if guess.is_file():
                return guess
    raise ValueError("找不到 kicad-cli，请用 --kicad-bin 指定 KiCad 10.0.8 的 bin 目录。")


def verify(args, temp):
    project = temp / "project"
    copy_verified_files(project)
    cli = find_cli(args.kicad_bin)
    version = subprocess.check_output([str(cli), "version"], text=True).strip()
    if version != "10.0.8":
        raise ValueError(f"本版 CAM 复验需要 KiCad 10.0.8，当前为 {version}")
    embedded = cli.with_name("python.exe")
    kpython = args.kicad_python or (embedded if embedded.is_file() else sys.executable)
    resources = cli.parent.parent / "share/kicad"
    config = temp / "kicad-config"
    tables = config / "10.0"
    tables.mkdir(parents=True)
    for name in ("sym-lib-table", "fp-lib-table"):
        shutil.copyfile(resources / "template" / name, tables / name)
    env = dict(os.environ, PYTHONUTF8="1", KICAD_CONFIG_HOME=str(config),
               KICAD10_SYMBOL_DIR=str(resources / "symbols"),
               KICAD10_FOOTPRINT_DIR=str(resources / "footprints"))

    def run(*command):
        words = [str(x) for x in command]
        print("\n" + subprocess.list2cmdline(words), flush=True)
        subprocess.run(words, cwd=project, env=env, check=True)

    def python(*arguments):
        run(sys.executable, "-B", *arguments)

    manifest = BOARD / "release/manifest.py"
    for folder in (BOARD, Path("RevB5_dot_v2_打样目录")):
        python(manifest, folder, "--verify")
    python(BOARD / "NextOptimization/check_target_locks.py", ".")
    python(BOARD / "NextVerification/verify.py")
    python(BOARD / "release/test_manifest_scope.py")
    python("RevC_study/test_study.py", "-v")
    python("RevC_study/study.py", "--check")
    python(MASK / "test_mask_sensitivity.py", "-v")
    python(MECHANICAL / "test_round3_thermal.py", "-v")
    python(MECHANICAL / "round3_thermal.py", "--check")
    python("-m", "unittest", "discover", "-s", BOARD / "bench", "-v")

    for folder, stem in PROJECTS:
        run(cli, "pcb", "drc", "--schematic-parity", "--exit-code-violations",
            "--format", "json", "-o", temp / (stem + "-drc.json"), folder / (stem + ".kicad_pcb"))
        run(cli, "sch", "erc", "--exit-code-violations", "--format", "json",
            "-o", temp / (stem + "-erc.json"), folder / (stem + ".kicad_sch"))
    python(manifest, BOARD, "--verify")
    run(kpython, "-B", MECHANICAL / "verify.py", "--pcb",
        BOARD / "KiCad/HMC634LC4_6GHz_RevB5.kicad_pcb")
    run(kpython, "-B", MASK / "check_coupon_cam.py", cli)
    print("\n第三轮工程复验通过。校准片仍暂停投板。", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kicad-bin", type=Path, help="KiCad 10.0.8 的 bin 目录")
    parser.add_argument("--kicad-python", type=Path, help="能导入 pcbnew、PIL 的 Python 解释器路径")
    args = parser.parse_args()
    if args.kicad_python:
        args.kicad_python = args.kicad_python.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="revb5-verify-") as tmp:
        verify(args, Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"复验中止：{exc}")


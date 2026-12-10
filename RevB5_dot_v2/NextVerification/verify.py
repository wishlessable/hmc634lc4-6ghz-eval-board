"""Run the four analysis test suites and confirm the five locked hashes."""
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main() -> int:
    subprocess.run([sys.executable, "-B", str(HERE / "verify_locked_baseline.py")],
                   cwd=HERE, check=True)
    for branch in ("thermal", "deembedding", "wideband", "tradeoffs"):
        print(f"=== {branch} ===", flush=True)
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-v"],
                       cwd=HERE / branch, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

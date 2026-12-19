"""Replay the authored hierarchical fixture and attach observed branch evidence."""

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True)
    smoke = ROOT / "examples" / "smoke"
    fixture = ROOT / "examples" / "trace"

    subprocess.run(
        ["iverilog", "-g2012", "-s", "trace_demo", "-o", "trace.vvp",
         str(fixture / "test.sv"), str(smoke / "reference.sv"), str(fixture / "faulty.sv")],
        cwd=output, check=True, timeout=10,
    )
    with (output / "simulation.log").open("w", encoding="utf-8") as log:
        subprocess.run(["vvp", "-n", "trace.vvp"], cwd=output, stdout=log,
                       check=True, timeout=10)
    subprocess.run(
        [sys.executable, "-m", "codev_verify", str(smoke / "contract.json"),
         str(smoke / "reference.sv"), str(fixture / "faulty.sv"), str(output / "verification"),
         "--specification", str(smoke / "specification.txt"),
         "--trace-vcd", str(output / "trace.vcd"), "--trace-instance", "trace_demo.dut"],
        cwd=ROOT, check=True, timeout=25,
    )


if __name__ == "__main__":
    main()

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from codev_verify.diagnose import Observation, describe, feedback, repair_prompt
from codev_verify.formal import compute_score_wrapper, solve

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "smoke"
TOOLS = all(shutil.which(tool) for tool in ("yosys", "iverilog", "vvp"))


class DiagnosticsTest(unittest.TestCase):
    def test_evidence_and_location(self):
        source = (FIXTURE / "faulty.sv").read_text()
        report = describe("Candidate", source, "FUNCTIONAL_MISMATCH",
                          [Observation({"a": 8}, "magnitude", 8, 15, "Independent replay")])
        finding, = report["findings"]
        self.assertEqual(finding["regions"][0]["line"], 3)
        self.assertEqual(finding["root_cause"], "unconfirmed")
        self.assertIn("mask 0x7", feedback(report))
        self.assertIn(feedback(report), repair_prompt("Unsigned magnitude", source, report))

    def test_unresolved_has_no_diagnostic(self):
        report = describe("Candidate", "", "TIMEOUT")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["verifier_verdict"], "TIMEOUT")

    def test_native_mismatch_is_preserved(self):
        native = {"status": "FUNCTIONAL_MISMATCH", "score": 0.0}
        result = compute_score_wrapper("codev", "", None, baseline=lambda *_: native,
                                       contract=None, rtl=None, tops=None, out=None)
        self.assertIs(result, native)


@unittest.skipUnless(TOOLS, "Yosys and Icarus are required")
class VerificationTest(unittest.TestCase):
    def test_cli_and_waveform(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "run"
            call = subprocess.run(
                [sys.executable, "-m", "codev_verify", str(FIXTURE / "contract.json"),
                 str(FIXTURE / "reference.sv"), str(FIXTURE / "faulty.sv"), str(out),
                 "--specification", str(FIXTURE / "specification.txt")],
                cwd=ROOT, check=True, capture_output=True, text=True,
            )
            self.assertEqual(call.stdout.strip(), "FUNCTIONAL_MISMATCH")
            report = json.loads((out / "report.json").read_text())
            finding, = report["findings"]
            self.assertEqual((finding["inputs"], finding["expected"], finding["observed"]),
                             ({"a": 8}, 8, 15))
            self.assertTrue((out / "sat" / "replay" / "replay.vcd").is_file())
            self.assertIn("0xf", (out / "report.html").read_text())

    def test_clean_pair_and_domain(self):
        reference = (FIXTURE / "reference.sv").read_text()
        contract = {"code": reference, "input_port_width": [["a", 4]],
                    "output_port_width": [["magnitude", 4]], "clock_port_polarity": [],
                    "reset_port_polarity_sync": []}
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            equal = solve(contract, reference.replace("Reference", "Candidate"),
                          ("Reference", "Candidate"), out / "equal")
            self.assertEqual(equal["status"], "NO_MODEL")
            contract["legal_domain"] = [["max", "a", 7]]
            restricted = solve(contract, (FIXTURE / "faulty.sv").read_text(),
                               ("Reference", "Candidate"), out / "restricted")
            self.assertEqual(restricted["status"], "NO_MODEL")

    def test_unsupported_sequential_cell(self):
        reference = "module Reference(input a, output y); assign y = a; endmodule"
        candidate = ("module Candidate(input a, output reg y); "
                     "always @(posedge a) y <= a; endmodule")
        contract = {"code": reference, "input_port_width": [["a", 1]],
                    "output_port_width": [["y", 1]], "clock_port_polarity": [],
                    "reset_port_polarity_sync": []}
        with tempfile.TemporaryDirectory() as folder:
            result = solve(contract, candidate, ("Reference", "Candidate"), Path(folder))
            self.assertEqual(result["status"], "UNSUPPORTED_CELL_OR_PORT")


if __name__ == "__main__":
    unittest.main()

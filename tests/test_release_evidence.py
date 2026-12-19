import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from codev_verify.__main__ import load_contract
from codev_verify.report_view import html
from codev_verify.trace_evidence import branch_evidence

ROOT = Path(__file__).resolve().parents[1]
TOOLS = all(shutil.which(tool) for tool in ("yosys", "iverilog", "vvp"))


class ReleaseEvidenceTest(unittest.TestCase):
    def test_invalid_config_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "ports.json"
            config.write_text(json.dumps({
                "reference_top": "Reference", "candidate_top": "Candidate",
                "inputs": {"a": 0}, "outputs": {"y": 1},
            }))
            with self.assertRaisesRegex(ValueError, "invalid inputs"):
                load_contract(config)

    def test_report_escapes_recorded_source(self):
        report = {
            "verifier_verdict": "NO_MODEL", "scope": "<script>scope</script>",
            "summary": "No model", "findings": [],
        }
        rendered = html(report)
        self.assertIn("&lt;script&gt;scope&lt;/script&gt;", rendered)
        self.assertNotIn("<script>", rendered)

    def test_projected_benchmark_counts(self):
        with (ROOT / "benchmarks/outcomes.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        faults = [r for r in rows if r["label"] == "FAULT"]
        controls = [r for r in rows if r["label"] == "CONTROL"]
        self.assertEqual(len({r["family_id"] for r in rows}), 81)
        self.assertEqual(len({r["case_id"] for r in rows}), 1753)
        self.assertEqual((len(faults), len(controls)), (1591, 162))
        self.assertEqual(sum(r["pinned"] == "FUNCTIONAL_MISMATCH" for r in faults), 1554)
        self.assertTrue(all(r["corrected_sat"] == "FUNCTIONAL_MISMATCH" for r in faults))
        self.assertEqual(sum(r["pinned"] == "PASS" for r in controls), 147)
        self.assertEqual(sum(r["corrected_sat"] == "PASS" for r in controls), 129)

    @unittest.skipUnless(TOOLS, "Yosys and Icarus are required")
    def test_hierarchical_replay_and_trusted_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            subprocess.run(
                [sys.executable, "examples/trace/run.py", str(out)], cwd=ROOT,
                capture_output=True, text=True, check=True, timeout=30,
            )
            run = out / "verification"
            finding, = json.loads((run / "report.json").read_text())["findings"]
            self.assertEqual(finding["regions"][0]["line"], 10)
            self.assertEqual(finding["trace"]["selector"], "minimum")
            self.assertEqual(finding["trace"]["value"], 1)
            self.assertEqual(finding["trace"]["root_cause"], "unconfirmed")
            self.assertIn("nominal holds the required value 0x8", (run / "report.html").read_text())
            self.assertIn(finding["trace"]["description"], (run / "repair-prompt.txt").read_text())
            self.assertIsNone(branch_evidence(
                out / "trace.vcd", "trace_demo.dut", dict(finding, observed=0),
            ))

    @unittest.skipUnless(TOOLS, "Yosys and Icarus are required")
    def test_small_benchmark_preparation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            mirror, staging, out = (folder / name for name in ("mirror", "staging", "out"))
            sources = mirror / "lgsynth91/blif"
            sources.mkdir(parents=True)
            out.mkdir()
            (sources / "release_and.blif").write_text(
                ".model release_and\n.inputs a b\n.outputs y\n.names a b y\n11 1\n.end\n",
            )
            for name, args in (
                ("census", [mirror, out]),
                ("prepare", [mirror, staging, out / "source-census.json"]),
                ("seal", [staging, out]),
            ):
                subprocess.run([sys.executable, f"benchmarks/{name}.py", *map(str, args)],
                               cwd=ROOT, capture_output=True, text=True, check=True, timeout=30)
            plan = json.loads((out / "scoring-plan.json").read_text())
            self.assertEqual({r["label"] for r in plan["rows"]}, {"FAULT", "CONTROL"})
            self.assertEqual(plan["shards"], 48)

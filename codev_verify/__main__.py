"""Verify a trusted combinational RTL pair and report a replayed mismatch."""

import argparse
import json
from pathlib import Path
import shutil

from .diagnose import Observation, describe, feedback, repair_prompt
from .formal import IDENT, solve
from .report_view import html
from .spec_stage import domain
from .trace_evidence import branch_evidence


def load_contract(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    tops = (data["reference_top"], data["candidate_top"])
    if len(set(tops)) != 2 or "tb" in tops:
        raise ValueError("reference and candidate need distinct top names other than tb")
    interface = {}
    for key, limit in (("inputs", 256), ("outputs", 128)):
        ports = data[key]
        if not isinstance(ports, dict) or not ports:
            raise ValueError(f"{key} must be a nonempty name-to-width object")
        if any(not IDENT.fullmatch(name) or type(width) is not int or width < 1
               for name, width in ports.items()) or sum(ports.values()) > limit:
            raise ValueError(f"invalid {key} names or widths")
        interface[key] = ports
    if set(interface["inputs"]) & set(interface["outputs"]):
        raise ValueError("input and output names must be distinct")
    if any(not isinstance(top, str) or not IDENT.fullmatch(top) for top in tops):
        raise ValueError("top names must be simple Verilog identifiers")
    contract = {
        "input_port_width": list(interface["inputs"].items()),
        "output_port_width": list(interface["outputs"].items()),
        "clock_port_polarity": [],
        "reset_port_polarity_sync": [],
        "legal_domain": data.get("legal_domain", []),
    }
    domain(contract)
    return contract, tops


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("contract", "reference", "candidate", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--specification", type=Path, help="Also write a repair prompt")
    parser.add_argument("--trace-vcd", type=Path, help="Trusted replay trace for diagnostic context")
    parser.add_argument("--trace-instance", help="Candidate instance in the replay trace")
    args = parser.parse_args()
    if bool(args.trace_vcd) != bool(args.trace_instance):
        parser.error("--trace-vcd and --trace-instance must be supplied together")
    try:
        contract, tops = load_contract(args.contract)
        reference = args.reference.read_text(encoding="utf-8")
        candidate = args.candidate.read_text(encoding="utf-8")
        specification = (args.specification.read_text(encoding="utf-8")
                         if args.specification else None)
        for tool in ("yosys", "iverilog", "vvp"):
            if shutil.which(tool) is None:
                raise ValueError(f"{tool} is required on PATH")
        if args.trace_vcd and not args.trace_vcd.is_file():
            raise ValueError("trace VCD must be a readable file")
        args.output.mkdir(parents=True)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))

    contract["code"] = reference
    evidence = solve(contract, candidate, tops, args.output / "sat")
    (args.output / "verification.json").write_text(json.dumps(evidence, indent=2) + "\n")
    observations = []
    if evidence["status"] == "FUNCTIONAL_MISMATCH":
        first = evidence["replay"]["first"]
        observations.append(Observation(
            evidence["inputs"], first["output"], int(first["expected"], 2),
            int(first["observed"], 2), "SAT witness independently replayed with Icarus Verilog",
        ))
    report = describe(tops[1], candidate, evidence["status"], observations,
                      filename=args.candidate.name, scope="Defined combinational input domain")
    if args.trace_vcd:
        for finding in report["findings"]:
            context = branch_evidence(args.trace_vcd, args.trace_instance, finding)
            if context is not None:
                finding["trace"] = context
                finding["description"] += " " + context["description"]
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "report.html").write_text(html(report))
    (args.output / "feedback.txt").write_text(feedback(report))
    if specification is not None:
        (args.output / "repair-prompt.txt").write_text(repair_prompt(specification, candidate, report))
    print(evidence["status"])


if __name__ == "__main__":
    main()

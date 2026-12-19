"""Engineering view of recorded diagnostic observations."""
from html import escape
import re


def format_value(value, port=None):
    if port is None:
        return f"{value:#x}"
    width, signed = port["width"], port["signed"]
    if not 0 <= value < 1 << width:
        raise ValueError("Recorded value does not fit declared width")
    decimal = value - (1 << width) if signed and value >> (width - 1) else value
    return f"0x{value:0{(width+3)//4}x} ({decimal:,} decimal, {width}-bit {'signed' if signed else 'unsigned'})"


def rows(report, pins=None):
    pins = pins or {}
    verdict = report["verifier_verdict"]
    intro = [("Verification status", verdict.replace("_", " ")),
             ("Verification scope", report["scope"]), ("Summary", report["summary"])]
    findings = []
    for finding in report["findings"]:
        output = finding["output"]
        expected, actual = finding["expected"], finding["observed"]
        trace = finding.get("trace", {}).get("description", "")
        original = finding["description"]
        behavior = original.removesuffix(" " + trace) if trace else original
        # Rephrase only the known deterministic template. Retain any other prose verbatim.
        if re.fullmatch(r"At .+, the specification requires .+ to be 0x[0-9a-f]+, but the implementation drives 0x[0-9a-f]+: .+\.", behavior):
            flags = []
            high, low = actual & ~expected, expected & ~actual
            if high:
                flags.append(f"The output incorrectly sets the bits in mask {high:#x}.")
            if low:
                flags.append(f"The output incorrectly clears the bits in mask {low:#x}.")
            behavior = "At the recorded input, the implementation produces the wrong output. " + " ".join(flags)
        source = []
        guidance = []
        for region in finding["regions"]:
            source.extend([(f'{report["source_file"]}, line {region["line"]} ({region["category"]})',
                            region["source"])])
            guidance.append(region["guidance"])
        fields = [
            ("Module and affected signal", f'{report["module"]}.{output}'),
            ("Triggering input", "\n".join(f"{n} = {format_value(v, pins.get(n))}" for n, v in finding["inputs"].items())),
            ("Expected output", format_value(expected, pins.get(output))),
            ("Actual output", format_value(actual, pins.get(output))),
            ("Relevant source-code location", "\n".join(f"{label}\n{code}" for label, code in source) or "Unavailable"),
            ("Error description", behavior),
            ("Observed operation", trace or "No trace-based operation explanation is recorded."),
            ("Suggested debugging investigation", "\n".join(guidance) or "Follow the affected output in the recorded simulation."),
            ("Diagnostic uncertainty", finding["uncertainty"]),
            ("Verification evidence", finding["provenance"]),
        ]
        findings.append(fields)
    return intro, findings


def html(report, pins=None):
    intro, findings = rows(report, pins)

    def table(entries):
        return "<table>" + "".join(
            f'<tr><th scope="row">{escape(key)}</th><td class="{ "code" if key == "Relevant source-code location" else "status" if key == "Verification status" and data == "FUNCTIONAL MISMATCH" else ""}">{escape(data)}</td></tr>'
            for key, data in entries) + "</table>"

    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Functional verification report</title>
<style>
body {background:#fff;color:#222;font:15px/1.4 Arial,sans-serif;max-width:1050px;margin:22px auto;padding:0 18px}
h1 {font-size:22px;margin:0 0 10px} h2 {font-size:17px;margin:15px 0 6px}
table {border-collapse:collapse;width:100%;table-layout:fixed}
th,td {border:1px solid #b9b9b9;padding:6px 9px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th {width:225px;font-weight:bold} td {white-space:pre-wrap}
.code {font-family:Consolas,monospace} .status {color:#821919;font-weight:bold}
</style></head><body><h1>Functional verification report</h1>
""" + table(intro) + "".join(f"<h2>Finding {i}</h2>" + table(fields)
                               for i, fields in enumerate(findings, 1)) + "</body></html>\n"


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ports", type=Path, help="Optional port metadata JSON keyed by signal")
    args = parser.parse_args()
    pins = json.loads(args.ports.read_text()) if args.ports else None
    args.output.write_text(html(json.loads(args.report.read_text()), pins))


if __name__ == "__main__":
    main()

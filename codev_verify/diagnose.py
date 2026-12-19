"""Read-only explanations for trusted, defined combinational observations."""
from dataclasses import dataclass
from html import escape
from pathlib import Path
import argparse
import json
import re

from .prompt import generic_prompt
IDENT = r"[A-Za-z_][\w$]*"
MODULE = re.compile(rf"\bmodule\s+({IDENT})\b(.*?)\bendmodule\b", re.S)
DRIVER = re.compile(rf"\b(?:assign|wire)\s+(?:signed\s+)?(?:\[[^;\]]+\]\s*)?({IDENT})\s*=\s*([^;]+);")
TOKEN = re.compile(rf"(?:\d+)?'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|\d+|{IDENT}|[<>!=&|]=?|[^\s]")


@dataclass(frozen=True)
class Observation:
    inputs: dict
    output: str
    expected: int
    observed: int
    provenance: str

    def __post_init__(self):
        if (not self.inputs or any(not re.fullmatch(IDENT, n) or type(v) is not int or v < 0
                                   for n, v in self.inputs.items())
                or not re.fullmatch(IDENT, self.output) or not self.provenance
                or any(type(v) is not int or v < 0 for v in (self.expected, self.observed))
                or self.expected == self.observed):
            raise ValueError("a defined, unequal, trusted observation is required")


def source_index(source, module):
    """Index simple continuous drivers while preserving original source offsets."""
    clean = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"',
                   lambda m: re.sub(r"[^\n]", " ", m[0]), source, flags=re.S)
    blocks = [m for m in MODULE.finditer(clean) if m[1] == module]
    if len(blocks) != 1 or re.search(r"`|\\|\b(generate|if|for|case|function|task)\b", blocks[0][2]):
        return {}
    block = blocks[0]
    groups = {}
    for match in DRIVER.finditer(block[2]):
        start, end = (block.start(2) + offset for offset in match.span())
        signal, expr = match.groups()
        groups.setdefault(signal, []).append({
            "signal": signal, "tokens": TOKEN.findall(expr),
            "line": source.count("\n", 0, start) + 1,
            "end_line": source.count("\n", 0, end) + 1, "source": source[start:end],
        })
    return {signal: entries[0] for signal, entries in groups.items() if len(entries) == 1}


def operation(driver):
    tokens = driver["tokens"]
    if len(tokens) == 1 and (tokens[0][0].isdigit() or tokens[0].startswith("'")):
        return "constant driver", "This assignment drives a fixed value."
    if "?" in tokens:
        return "conditional selection", "Check the selector and the value of the branch selected at the failing input."
    if set(tokens) & {"+", "-", "*", "/", "%"}:
        return "arithmetic expression", "Check the arithmetic operands, widths and signedness at the failing input."
    if set(tokens) & {"<", ">", "<=", ">=", "=", "!="}:
        return "comparison expression", "Check the comparison operands and boundary behavior at the failing input."
    if set(tokens) & {"&", "|", "^", "~", "!"}:
        return "logical expression", "Check the operands and Boolean operation at the failing input."
    if "[" in tokens or "{" in tokens:
        return "bit selection or assembly", "Check the bit positions and ordering that feed the failing output."
    return "signal assignment", "Trace the value feeding this assignment at the failing input."


def localize(drivers, output, baseline):
    frontier = [output]
    seen = set()
    cone = []
    while frontier:
        signal = frontier.pop(0)
        if signal in seen or signal not in drivers:
            continue
        seen.add(signal)
        driver = drivers[signal]
        cone.append(driver)
        frontier.extend(t for t in driver["tokens"] if t in drivers)
    changed = [d for d in cone if d["signal"] in baseline
               and d["tokens"] != baseline[d["signal"]]["tokens"]]
    sites = changed[:4] if changed else cone[:1]
    status = "suspected" if len(changed) == 1 else "relevant_region" if sites else "unknown"
    return status, sites, len(changed)


def describe(module, source, verdict, observations=(), reference=None, filename="candidate.sv",
             scope="archived combinational verification"):
    drivers = source_index(source, module)
    baseline = source_index(reference, module) if reference else {}
    report = {"module": module, "source_file": filename, "verifier_verdict": verdict,
              "scope": scope, "findings": []}
    if verdict != "FUNCTIONAL_MISMATCH" or not observations:
        report["summary"] = ("The verifier recorded agreement within its evaluated scope."
                             if verdict in {"PASS", "BOUNDED_AGREEMENT"} else
                             "No supported, defined functional mismatch is available for explanation.")
        return report
    for obs in observations:
        status, sites, differences = localize(drivers, obs.output, baseline)
        high = obs.observed & ~obs.expected
        low = obs.expected & ~obs.observed
        changes = []
        if high:
            changes.append(f"bits selected by mask {high:#x} are asserted when they should be clear")
        if low:
            changes.append(f"bits selected by mask {low:#x} are clear when they should be asserted")
        vector = ", ".join(f"{k}={v:#x}" for k, v in obs.inputs.items())
        detail = (f"At {vector}, the specification requires {module}.{obs.output} to be "
                  f"{obs.expected:#x}, but the implementation drives {obs.observed:#x}: "
                  + " and ".join(changes) + ".")
        regions = []
        for site in sites:
            category, guidance = operation(site)
            if category == "constant driver" and site["signal"] == obs.output and site["tokens"][0] in {"0", "1", "1'b0", "1'b1"} and obs.observed == int(site["tokens"][0][-1]):
                guidance += " This fixed assignment supplies the wrong value at the recorded input."
            regions.append({**{k: site[k] for k in ("line", "end_line", "signal", "source")},
                            "category": category, "guidance": guidance})
        uncertainty = {
            "suspected": "One driver in the traced dependency cone differs from the reference source. The witness does not establish a unique root cause.",
            "relevant_region": "The listed code is a debugging region. The witness does not establish which operation is faulty.",
            "unknown": "Source localization is unavailable for this output. Trace its driver and the active hierarchy in a simulator.",
        }[status]
        if differences > 1:
            uncertainty += f" {differences} differing drivers were found; at most four are shown."
        report["findings"].append({
            "inputs": obs.inputs, "output": obs.output, "expected": obs.expected,
            "observed": obs.observed, "provenance": obs.provenance, "description": detail,
            "location_status": status, "regions": regions, "uncertainty": uncertainty,
            "root_cause": "unconfirmed",
        })
    report["summary"] = "Confirmed functional discrepancy on the recorded input evidence."
    return report


def feedback(report):
    paragraphs = []
    for finding in report["findings"]:
        lines = [finding["description"], finding["uncertainty"]]
        for site in finding["regions"]:
            lines.append(f"Draft line {site['line']}, {site['signal']}: {site['source']} {site['guidance']}")
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs)


def repair_prompt(specification, candidate, report):
    base = generic_prompt(specification, candidate)
    packet = feedback(report)
    return base + ("\nExplanatory diagnostics:\n" + packet if packet else "")


def html(report):
    esc = escape
    sections = []
    for finding in report["findings"]:
        sites = "".join(f'<p><strong>{esc(report["source_file"])} · line {site["line"]} · '
                        f'{esc(site["category"])}</strong></p><pre>{esc(site["source"])}</pre>'
                        f'<p>{esc(site["guidance"])}</p>' for site in finding["regions"])
        sections.append(f'<section><h2>{esc(finding["output"])} · {esc(finding["location_status"].replace("_", " "))}</h2>'
                        f'<p>{esc(finding["description"])}</p>{sites}<p>{esc(finding["uncertainty"])}</p>'
                        f'<small>{esc(finding["provenance"])}</small></section>')
    return ('<!doctype html><meta charset="utf-8"><title>Functional diagnostics</title>'
            '<style>body{font:19px system-ui;background:#eef2f7;color:#172b49;margin:40px auto;max-width:1050px;padding:0 24px}'
            'section{background:white;border-left:5px solid #087e8b;margin:20px 0;padding:20px}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#e8f0fa;padding:12px}small{overflow-wrap:anywhere}</style>'
            f'<h1>{esc(report["module"])} · Functional diagnostics</h1><p>{esc(report["verifier_verdict"])} · '
            f'{esc(report["scope"])}</p><p>{esc(report["summary"])}</p>' + "".join(sections))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="Trusted normalized observation JSON")
    parser.add_argument("rtl", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    record = json.loads(args.record.read_text())
    source = args.rtl.read_text()
    report = describe(record["module"], source, record["verifier_verdict"],
                      [Observation(**o) for o in record.get("observations", [])],
                      args.reference.read_text() if args.reference else None,
                      scope=record.get("scope", "archived combinational verification"))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "report.html").write_text(html(report))
    (args.output / "feedback.txt").write_text(feedback(report))
    if args.spec:
        (args.output / "repair-prompt.txt").write_text(repair_prompt(args.spec.read_text(), source, report))


if __name__ == "__main__":
    main()

"""Read scalar/vector Icarus VCD and explain a directly observed conditional branch."""
import re


def read_vcd(path):
    scopes, signals, changes = [], {}, {}
    now = 0
    definitions = True
    timescale = ""
    for line in path.read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        tag = fields[0]
        if tag == "$timescale":
            timescale = "".join(fields[1:-1])
        elif definitions and re.fullmatch(r"\d+(?:ms|us|ns|ps|fs|s)", tag):
            timescale = tag
        elif tag == "$scope":
            scopes.append(fields[2])
        elif tag == "$upscope":
            scopes.pop()
        elif tag == "$var":
            signals[".".join([*scopes, fields[4]])] = (fields[3], int(fields[2]))
        elif tag == "$enddefinitions":
            definitions = False
        elif not definitions and tag.startswith("#"):
            now = int(tag[1:])
        elif not definitions and not tag.startswith("$"):
            if tag[0] in "bB" and len(fields) == 2:
                code, bits = fields[1], tag[1:]
            elif tag[0] in "01xXzZ":
                code, bits = tag[1:], tag[0]
            else:
                continue
            changes.setdefault(code, []).append((now, bits))
    return signals, changes, now, timescale


def branch_evidence(path, instance, finding):
    """Infer only the selected branch and recorded values at the final matching sample."""
    signals, changes, now, timescale = read_vcd(path)

    def value(name):
        code, _ = signals.get(instance + "." + name, (None, 0))
        series = changes.get(code, ())
        return int(series[-1][1], 2) if series and re.fullmatch("[01]+", series[-1][1]) else None

    if value(finding["output"]) != finding["observed"] or any(
            value(n) != v for n, v in finding["inputs"].items()):
        return None
    for site in finding["regions"]:
        if site["signal"] != finding["output"]:
            continue
        match = re.fullmatch(r"\s*assign\s+\w+\s*=\s*\(?\s*(\w+)\s*\)?\s*\?\s*([^?:]+):\s*([^?:]+);",
                             site["source"], re.S)
        if match is None:
            continue
        selector, first, second = match.groups()
        seen = value(selector)
        if seen not in (0, 1):
            continue
        active, inactive = (first, second) if seen else (second, first)
        alternate = inactive.strip()
        seen_alt = value(alternate) if re.fullmatch(r"\w+", alternate) else None
        detail = (f"The recorded simulation has {instance}.{selector}={seen}, so line {site['line']} "
                  f"selects `{active.strip()}` while the output is {finding['observed']:#x}.")
        if seen_alt == finding["expected"]:
            detail += f" The unselected signal {alternate} holds the required value {seen_alt:#x} at this sample."
        return {"description": detail, "instance": instance, "time": now,
                "timescale": timescale, "selector": selector, "value": seen,
                "root_cause": "unconfirmed"}
    return None

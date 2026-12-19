"""Bounded, contract-aware CodeV binary scorer extension."""
import itertools
import json
import random
import re
import subprocess
import time
from pathlib import Path

from .bmc import search, replay as clock_replay
from .combined import known_difference

SAMPLES = 64
POOL = 256
IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")


def domain(contract):
    """Conjunction of unsigned signal bounds and strictly ordered port pairs."""
    widths = dict(contract["input_port_width"])
    rules = contract.get("legal_domain", [])
    if not isinstance(rules, list):
        raise ValueError("invalid domain")
    controls = {r[0] for field in ("clock_port_polarity", "reset_port_polarity_sync")
                for r in contract[field]}
    for kind, left, right in rules:
        if left not in widths or left in controls or not IDENT.fullmatch(left):
            raise ValueError("domain references an unsupported input")
        if kind == "lt":
            if right not in widths or right in controls or not IDENT.fullmatch(right):
                raise ValueError("invalid relational operand")
        elif kind not in ("min", "max") or type(right) is not int or not 0 <= right < 2**widths[left]:
            raise ValueError("invalid domain bound")
    return rules


def legal(row, rules):
    for kind, name, rhs in rules:
        value = row[name]
        if not {"min": lambda: value >= rhs, "max": lambda: value <= rhs,
                "lt": lambda: value < row[rhs]}[kind]():
            return False
    return True


def stimulus(ports, rules, seed, *, randomized=False):
    """Greedily cover previously unvisited ordered transitions of low/high/interior bins."""
    rng = random.Random(seed)
    widths = dict(ports)
    pool = []
    if len(ports) <= 6:
        edges = [[0, 1] if w == 1 else [0, 1, (1 << w) - 2, (1 << w) - 1]
                 for _, w in ports]
        pool.extend(dict(zip(widths, row)) for row in itertools.islice(itertools.product(*edges), POOL))
    pool.extend({n: rng.getrandbits(w) for n, w in ports} for _ in range(POOL))
    pool = [r for r in pool if legal(r, rules)]
    if not pool:
        return [], 0

    def bins(row):
        return tuple(0 if row[n] == 0 else 2 if row[n] == (1 << w)-1 else 1 for n, w in ports)

    def features(before, after):
        return {(i, j, a, b) for i, a in enumerate(before) for j, b in enumerate(after)}

    rows, seen = [], set()
    before = None
    for _ in range(SAMPLES):
        if randomized or before is None:
            row = rng.choice(pool)
        else:
            row = max(pool, key=lambda r: len(features(before, bins(r)) - seen))
        after = bins(row)
        if before is not None:
            seen.update(features(before, after))
        before = after
        rows.append(row)
    return rows, len(seen)


def receipt(status, **fields):
    return dict(status=status, comparable=status in ("PASS", "FUNCTIONAL_MISMATCH"),
                score={"PASS": 1., "FUNCTIONAL_MISMATCH": 0.}.get(status), **fields)


def compare(contract, rtl, tops, rows, out):
    """Icarus comparison for combinational and explicitly reset synchronous contracts."""
    inputs = dict(contract["input_port_width"])
    outputs = dict(contract["output_port_width"])
    clocks = contract["clock_port_polarity"]
    clock, polarity = clocks[0] if clocks else (None, None)
    out.mkdir(exist_ok=True)
    lines = ['`timescale 1ns/1ps', 'module tb;']
    lines.extend(f'reg [{w-1}:0] i_{n}' + (f'={1-polarity};' if n == clock else ';') for n, w in inputs.items())
    for tag, top in zip(("g", "d"), tops):
        lines.extend(f'wire [{w-1}:0] {tag}_{n};' for n, w in outputs.items())
        pins = [f'.{n}(i_{n})' for n in inputs] + [f'.{n}({tag}_{n})' for n in outputs]
        lines.append(f'{top} dut_{tag}({",".join(pins)});')
    for tag in ("g", "d"):
        for n, w in [*inputs.items(), *outputs.items()]:
            lines.append(f'initial if ($bits(dut_{tag}.{n}) != {w}) $fatal(1,"Port width");')
    lines.append('initial begin $dumpfile("replay.vcd"); $dumpvars(1,tb);')
    for index, row in enumerate(rows):
        lines.extend(f"i_{n}={w}'d{row[n]};" for n, w in inputs.items() if n != clock)
        lines.append('#1;')
        if clock:
            lines.append(f'i_{clock}={polarity}; #1;')
        lines.extend(f'$display("PAIR {index} {n} %b %b",g_{n},d_{n});' for n in outputs)
        if clock:
            lines.append(f'i_{clock}={1-polarity}; #1;')
    lines.append('$finish; end endmodule')
    (out/"test.sv").write_text("\n".join(lines))
    (out/"gold.sv").write_text(contract["code"])
    (out/"gate.sv").write_text(rtl)
    with (out/"replay.log").open("w") as log:
        for argv in (["iverilog", "-g2012", "-s", "tb", "-o", "run.vvp", "test.sv", "gold.sv", "gate.sv"],
                     ["vvp", "-n", "run.vvp"]):
            if subprocess.run(argv, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=5).returncode:
                return dict(status="TOOL_FAILURE", observations=0)
    values = re.findall(r"^PAIR (\d+) (\w+) ([01xz]+) ([01xz]+)$", (out/"replay.log").read_text(), re.M)
    if [(int(i), n) for i, n, _, _ in values] != [(i, n) for i in range(len(rows)) for n in outputs]:
        return dict(status="INCONCLUSIVE", observations=0)
    first = next((dict(sample=int(i), output=n, expected=a, observed=b)
                  for i, n, a, b in values if known_difference(dict(expected=a, observed=b))), None)
    return dict(status="FUNCTIONAL_MISMATCH" if first else "NO_KNOWN_MISMATCH",
                observations=len(values), known=sum(set(a+b) <= set("01") for _, _, a, b in values), first=first)


def run(contract, rtl, tops, out, seed, *, randomized=False):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        rules = domain(contract)
        clocks = [tuple(r) for r in contract["clock_port_polarity"]]
        resets = [tuple(r) for r in contract["reset_port_polarity_sync"]]
        if (len(clocks) > 1 or len(resets) > 1 or (resets and not clocks) or
                any(p not in (0, 1) for _, p in clocks) or any(p not in (0, 1) or sync != 1 for _, p, sync in resets)):
            return receipt("UNSUPPORTED_RTL", reason="CLOCK_RESET_CONTRACT")
        controls = {item[0] for item in clocks+resets}
        ports = [(n, w) for n, w in contract["input_port_width"] if n not in controls]
        names = [n for n, _ in contract["input_port_width"]+contract["output_port_width"]]
        if len(ports) > 12 or any(not IDENT.fullmatch(n) for n in [*names, *tops]):
            return receipt("UNSUPPORTED_RTL", reason="INTERFACE")
        rows, coverage = stimulus(ports, rules, seed, randomized=randomized)
        if not rows:
            return receipt("INCONCLUSIVE", reason="NO_LEGAL_STIMULUS")
        if resets:
            reset, polarity, _ = resets[0]
            rows = [dict(row, **{reset:polarity if i == 0 else 1-polarity}) for i, row in enumerate(rows)]
        (out/"schedule.json").write_text(json.dumps(rows, indent=2)+"\n")
        result = compare(contract, rtl, tops, rows, out/"concrete")
        if result["status"] == "FUNCTIONAL_MISMATCH" and (not clocks or result["first"]["sample"] > 0):
            return receipt("FUNCTIONAL_MISMATCH", witness=result["first"], concrete=result, coverage=coverage)
        formal = None
        if clocks == [("clk", 1)] and resets == [("reset", 1, 1)] and not randomized and not rules:
            formal = search(contract, rtl, tops, out/"solver")
            if formal.get("rows"):
                formal["replay"] = clock_replay(contract, rtl, tops, formal["rows"], out/"formal-replay")
                first = formal["replay"].get("first")
                if known_difference(first) and first["sample"] > 0:
                    return receipt("FUNCTIONAL_MISMATCH", witness=first, formal=formal,
                                   concrete=result, coverage=coverage)
        return receipt("INCONCLUSIVE", concrete=result, formal=formal, coverage=coverage)
    except subprocess.TimeoutExpired:
        return receipt("TIMEOUT")
    except (ValueError, KeyError, TypeError):
        return receipt("UNSUPPORTED_RTL", reason="INVALID_EXPLICIT_CONTRACT")
    except OSError:
        return receipt("INFRASTRUCTURE_FAILURE")


def compute_score_wrapper(data_source, completion, ground_truth, *, original, combined,
                          trusted_contract, rtl, tops, out, seed, native_legal=None,
                          randomized=False):
    """Same scorer signature; caller binds trusted metadata and admitted RTL."""
    started = time.monotonic()
    if data_source != "codev":
        return receipt("UNSUPPORTED_RTL")
    native = original(data_source, completion, ground_truth)
    existing = combined(data_source, completion, ground_truth)
    try:
        rules = domain(trusted_contract)
    except (ValueError, KeyError, TypeError):
        return receipt("UNSUPPORTED_RTL", reason="INVALID_EXPLICIT_CONTRACT")
    if rules:
        # Uninstrumented branches sample outside the declared contract.
        baseline = native_legal() if native_legal is not None else receipt("INCONCLUSIVE")
    else:
        baseline = native if native.get("status") == "FUNCTIONAL_MISMATCH" and known_difference(native.get("witness")) else existing
    if baseline.get("status") == "FUNCTIONAL_MISMATCH" and known_difference(baseline.get("witness")):
        return dict(baseline, source="baseline", extension_seconds=0.)
    stage = run(trusted_contract, rtl, tops, out, seed, randomized=randomized)
    if stage["status"] == "FUNCTIONAL_MISMATCH":
        return dict(stage, source="extension", extension_seconds=time.monotonic()-started)
    if not rules and existing.get("status") == "PASS" and stage.get("concrete", {}).get("status") == "NO_KNOWN_MISMATCH" and stage["concrete"]["known"] == stage["concrete"]["observations"] and stage.get("formal") is None:
        return dict(existing, extension=stage, extension_seconds=time.monotonic()-started)
    return dict(stage, baseline=baseline, extension_seconds=time.monotonic()-started)

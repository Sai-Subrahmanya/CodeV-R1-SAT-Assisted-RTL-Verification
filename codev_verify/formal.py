"""Opt-in CodeV combinational SAT extension with independent Icarus replay."""
from functools import lru_cache
import json
from pathlib import Path
import random
import re
import subprocess
import time

from .spec_stage import compare, domain, legal, receipt

IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")
SAT_LIMIT = 4
# Flattened RTLIL cells whose behavior is purely combinational.
CELLS = frozenset("$add $sub $mul $div $mod $divfloor $modfloor $pow $pos $neg $lt $le $ge $gt $eq $ne $eqx $nex $and $or $xor $xnor $not $logic_not $logic_and $logic_or $shl $shr $sshl $sshr $shift $shiftx $mux $pmux $bmux $demux $reduce_and $reduce_or $reduce_xor $reduce_xnor $reduce_bool $concat $slice $lut".split())


@lru_cache(maxsize=1)


def flatten_command():
    """Do not generate hierarchy-debug cells in either functional netlist."""
    help_text = subprocess.run(
        ["yosys", "-Q", "-T", "-p", "help flatten"],
        check=True, capture_output=True, text=True, timeout=6,
    ).stdout
    return "flatten -noscopeinfo" if "-noscopeinfo" in help_text else "flatten"


def solve(contract, rtl, tops, out):
    """Search the complete defined input domain of an admitted combinational pair."""
    start = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    inputs = dict(contract["input_port_width"])
    outputs = dict(contract["output_port_width"])
    rules = domain(contract)
    if (contract["clock_port_polarity"] or contract["reset_port_polarity_sync"] or
            not inputs or not outputs or len(tops) != 2 or
            any(not IDENT.fullmatch(n) for n in [*inputs, *outputs, *tops]) or
            sum(inputs.values()) > 256 or sum(outputs.values()) > 128):
        return {"status":"UNSUPPORTED_INTERFACE"}
    for tag, source in (("gold", contract["code"]), ("gate", rtl)):
        (out/f"{tag}.sv").write_text(source)
    flatten = flatten_command()
    (out/"flatten-command.txt").write_text(flatten+"\n")
    setup = []
    for tag, top in zip(("gold", "gate"), tops):
        setup += [f"read_verilog -sv {tag}.sv", f"hierarchy -check -top {top}",
                  f"proc; {flatten}; opt; check -assert", f"rename {top} {tag}", f"design -stash {tag}"]
    setup += ["design -copy-from gold gold", "design -copy-from gate gate", "write_json pair.json"]
    def execute(name, lines):
        (out/(name+".ys")).write_text("\n".join(lines)+"\n")
        with (out/(name+".log")).open("w") as log:
            return subprocess.run(["yosys", "-T", "-s", name+".ys"], cwd=out, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=SAT_LIMIT+2).returncode
    try:
        if execute("setup", setup):
            return dict(status="UNSUPPORTED_NETLIST", seconds=time.monotonic()-start)
        modules = json.loads((out/"pair.json").read_text())["modules"]
        expected = {n:("input", w) for n, w in inputs.items()} | {n:("output", w) for n, w in outputs.items()}
        for tag in ("gold", "gate"):
            m = modules[tag]
            if (m.get("memories") or {c["type"] for c in m["cells"].values()}-CELLS or
                {n:(p["direction"], len(p["bits"])) for n, p in m["ports"].items()} != expected):
                return dict(status="UNSUPPORTED_CELL_OR_PORT", seconds=time.monotonic()-start)
        pins = [f"input [{w-1}:0] i_{n}" for n, w in inputs.items()]
        lines = ["module compare_formal("+", ".join(pins+["output bad"])+");"]
        rules_sv = []
        for kind, name, rhs in rules:
            value = f"i_{rhs}" if kind == "lt" else f"{inputs[name]}'d{rhs}"
            op = {"min":">=", "max":"<=", "lt":"<"}[kind]
            rules_sv.append(f"(i_{name} {op} {value})")
        for tag in ("gold", "gate"):
            lines += [f"wire [{w-1}:0] {tag}_{n};" for n, w in outputs.items()]
            args = [f".{n}(i_{n})" for n in inputs]+[f".{n}({tag}_{n})" for n in outputs]
            lines.append(f"{tag} dut_{tag}("+",".join(args)+");")
        bad = " || ".join(f"(gold_{n} != gate_{n})" for n in outputs)
        lines += ["assign bad = ("+" && ".join(rules_sv or ["1'b1"])+") && ("+bad+");", "endmodule"]
        (out/"miter.sv").write_text("\n".join(lines)+"\n")
        rc = execute("search", ["read_json pair.json", "read_verilog -sv miter.sv",
               "hierarchy -check -top compare_formal", f"{flatten}; opt_clean; check -assert",
               f"sat -timeout {SAT_LIMIT} -enable_undef -set-def-inputs -set bad 1 -show-inputs compare_formal"])
        log = (out/"search.log").read_text()
        seconds = time.monotonic()-start
        if rc or "SAT solving finished - model found:" not in log:
            status = "NO_MODEL" if not rc and "SAT solving finished - no model found" in log else "INCONCLUSIVE_SOLVER"
            return dict(status=status, seconds=seconds)
        values = {n:int(x, 2) for n, x in re.findall(r"^\s*\\i_(\w+)\s+\S+\s+\S+\s+([01]+)\s*$", log, re.M)}
        if set(values) != set(inputs) or not legal(values, rules):
            return dict(status="INCOMPLETE_WITNESS", seconds=seconds)
        replay = compare(contract, rtl, tops, [values], out/"replay")
        return dict(status=replay["status"], seconds=seconds, inputs=values, replay=replay)
    except subprocess.TimeoutExpired:
        return dict(status="TIMEOUT", seconds=time.monotonic()-start)
    except (KeyError, ValueError, OSError):
        return dict(status="INCONCLUSIVE_TOOL", seconds=time.monotonic()-start)


def compute_score_wrapper(data_source, completion, ground_truth, *, baseline, contract, rtl, tops, out):
    """Preserve an independently verified native mismatch, then add SAT evidence."""
    prior = baseline(data_source, completion, ground_truth)
    if prior["status"] == "FUNCTIONAL_MISMATCH" or data_source != "codev":
        return prior
    evidence = solve(contract, rtl, tops, Path(out))
    if evidence["status"] == "FUNCTIONAL_MISMATCH":
        return receipt("FUNCTIONAL_MISMATCH", witness=evidence["replay"]["first"], source="formal", formal=evidence)
    return dict(prior, formal=evidence)


def random_control(contract, rtl, tops, out, seed):
    """Budgeted seeded simulation with known-value comparison and replay."""
    start = time.monotonic()
    inputs = dict(contract["input_port_width"])
    outputs = dict(contract["output_port_width"])
    if contract["clock_port_polarity"] or contract["reset_port_polarity_sync"]:
        return dict(status="UNSUPPORTED_INTERFACE")
    if not inputs or not outputs or any(not IDENT.fullmatch(n) for n in [*inputs, *outputs, *tops]):
        return dict(status="UNSUPPORTED_INTERFACE")
    rules = domain(contract)
    widths = sum(inputs.values())
    if widths > 256:
        return dict(status="UNSUPPORTED_INTERFACE")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    rows = []
    count = 100100
    for _ in range(count):
        row = {n:rng.getrandbits(w) for n, w in inputs.items()}
        if legal(row, rules):
            rows.append(row)
    if not rows:
        return dict(status="INCONCLUSIVE", observations=0)
    with (out/"vectors.hex").open("w") as f:
        for row in rows:
            packed = 0
            for n, w in inputs.items():
                packed = (packed << w) | row[n]
            f.write(f"{packed:x}\n")
    text = ['`timescale 1ns/1ps', 'module tb;']
    text += [f"reg [{w-1}:0] i_{n};" for n, w in inputs.items()]
    outs = []
    for tag, top in zip(("g", "d"), tops):
        text += [f"wire [{w-1}:0] {tag}_{n};" for n, w in outputs.items()]
        args = [f".{n}(i_{n})" for n in inputs]+[f".{n}({tag}_{n})" for n in outputs]
        text.append(f"{top} dut_{tag}("+",".join(args)+");")
    for n in outputs:
        g, d = f"g_{n}", f"d_{n}"
        outs.append(f"if ((^{g} !== 1'bx) && (^{d} !== 1'bx) && {g} != {d}) begin "
                    f'$display("MISMATCH %0d {n}",idx); $finish; end')
    text += [f"reg [{widths-1}:0] vectors [0:{len(rows)-1}];", "integer idx;",
             'initial begin $readmemh("vectors.hex",vectors);',
             f"for (idx=0; idx<{len(rows)}; idx=idx+1) begin",
             "{"+",".join(f"i_{n}" for n in inputs)+"}=vectors[idx]; #1;",
             *outs, 'end $display("COMPLETE %0d",idx); $finish; end endmodule']
    (out/"test.sv").write_text("\n".join(text)+"\n")
    (out/"gold.sv").write_text(contract["code"])
    (out/"gate.sv").write_text(rtl)
    phase = "compile"
    try:
        with (out/"run.log").open("w") as f:
            for cmd in (["iverilog", "-g2012", "-s", "tb", "-o", "sim.vvp", "test.sv", "gold.sv", "gate.sv"],
                        ["vvp", "-n", "sim.vvp"]):
                phase = "simulation" if cmd[0] == "vvp" else "compile"
                if subprocess.run(cmd, cwd=out, stdout=f, stderr=subprocess.STDOUT, timeout=6).returncode:
                    return dict(status="INCONCLUSIVE_TOOL", seconds=time.monotonic()-start)
        log = (out/"run.log").read_text()
        complete = re.findall(r"^COMPLETE (\d+)$", log, re.M)
        hits = re.findall(r"^MISMATCH (\d+) (\w+)$", log, re.M)
        if len(hits) == 1 and not complete:
            index, name = hits[0]
            if name not in outputs or int(index) >= len(rows):
                return dict(status="INCONCLUSIVE_TOOL")
            vector = rows[int(index)]
            phase = "replay"
            check = compare(contract, rtl, tops, [vector], out/"replay")
            evidence = dict(status=check["status"] if check["status"] == "FUNCTIONAL_MISMATCH" else "INCONCLUSIVE",
                          replay=check, inputs=vector, vectors_exercised=int(index)+1)
        elif not hits and complete == [str(len(rows))]:
            evidence = dict(status="NO_KNOWN_MISMATCH", observations=len(rows)*len(outputs),
                          vectors_exercised=len(rows))
        else:
            return dict(status="INCONCLUSIVE_TOOL")
        return dict(evidence, seconds=time.monotonic()-start)
    except subprocess.TimeoutExpired:
        return dict(status="TIMEOUT", phase=phase, seconds=time.monotonic()-start)
    except (ValueError, OSError, IndexError):
        return dict(status="INCONCLUSIVE_TOOL", seconds=time.monotonic()-start)

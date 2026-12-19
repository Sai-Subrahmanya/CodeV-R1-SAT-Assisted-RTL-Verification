"""Bounded single-clock, active-high synchronous-reset counterexample search."""
import json
import re
import subprocess
import time
from pathlib import Path

DEPTH = 20
TIMEOUT = 8
ID = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")

def search(g, code, tops, out, *, later_resets=False):
    """Return a candidate input trace. No solver outcome alone is a verdict."""
    out = Path(out)
    out.mkdir(exist_ok=True)
    inputs = dict(g["input_port_width"])
    outputs = dict(g["output_port_width"])
    if (list(g["clock_port_polarity"]) not in ([["clk", 1]], [("clk", 1)]) or
        list(g["reset_port_polarity_sync"]) not in ([["reset", 1, 1]], [("reset", 1, 1)]) or
        any(not ID.fullmatch(n) for n in [*inputs, *outputs, *tops])):
        return {"status":"UNSUPPORTED_CONTRACT"}
    input_limit = 96 if later_resets else 32
    if max(sum(inputs.values()), sum(outputs.values())) > input_limit:
        return {"status":"UNSUPPORTED_WIDTH"}
    for name, text in (("gold", g["code"]), ("gate", code)):
        (out/(name+".sv")).write_text(text)
    prefix = []
    for tag, top in zip(("gold", "gate"), tops):
        prefix += [f"read_verilog -sv {tag}.sv", f"hierarchy -check -top {top}", "proc; flatten; opt",
                   "check -assert", "select -assert-none t:$adff t:$adlatch t:$dlatch t:$dffsr t:$mem*",
                   f"rename {top} {tag}", f"design -stash {tag}"]
    prefix += ["design -copy-from gold gold", "design -copy-from gate gate",
               "miter -equiv -flatten gold gate miter", "hierarchy -top miter",
               "check -assert"]
    # Every state element must be a posedge flop on the declared clock.
    prefix += ["write_json netlist.json"]
    (out/"setup.ys").write_text("\n".join(prefix)+"\n")
    def run(file):
        with (out/(file+".log")).open("w") as log:
            return subprocess.run(["yosys", "-T", "-s", file], cwd=out, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=TIMEOUT).returncode
    started = time.monotonic()
    try:
        if run("setup.ys"):
            return {"status":"UNSUPPORTED_NETLIST"}
        m = json.loads((out/"netlist.json").read_text())["modules"]["miter"]
        clock = m["ports"]["in_clk"]["bits"]
        flops = [c for c in m["cells"].values() if "dff" in c["type"].lower()]
        if not flops or any(c["type"] not in ("$dff", "$sdff", "$sdffe", "$dffe") or
                   c["connections"].get("CLK") != clock or int(c["parameters"]["CLK_POLARITY"], 2) != 1
                   for c in flops):
            return {"status":"UNSUPPORTED_CLOCK"}
        if any("latch" in c["type"].lower() or "mem" in c["type"].lower()
               for c in m["cells"].values()):
            return {"status":"UNSUPPORTED_STATE"}
        show = " ".join("-show in_"+n for n in inputs if n != "clk")
        reset_schedule = "" if later_resets else "-set in_reset 0"
        script = f"read_json netlist.json\nsat -seq {DEPTH} -timeout 5 -set-def-inputs -set-init-undef -enable_undef {reset_schedule} -set-at 1 in_reset 1 -prove-skip 1 -prove-x trigger 0 {show} miter\n"
        (out/"search.ys").write_text(script)
        rc = run("search.ys")
        log = (out/"search.ys.log").read_text()
        if rc or not re.search(r"SAT proof finished - model found: FAIL!", log):
            return {"status":"NO_REPLAYABLE_WITNESS", "seconds":time.monotonic()-started}
        rows = [{} for _ in range(DEPTH)]
        for step, name, bits in re.findall(r"^\s*(\d+)\s+\\in_(\w+)\s+\S+\s+\S+\s+([01]+)\s*$", log, re.M):
            if name in inputs and name != "clk":
                rows[int(step)-1][name] = int(bits, 2)
        if any(set(r) != set(inputs)-{"clk"} for r in rows):
            return {"status":"INCOMPLETE_WITNESS"}
        return {"status":"TRACE", "rows":rows, "seconds":time.monotonic()-started}
    except subprocess.TimeoutExpired:
        return {"status":"TIMEOUT", "seconds":time.monotonic()-started}

def replay(g, code, tops, rows, out):
    """Compare real Icarus q values only after simultaneous initialized edges."""
    out = Path(out)
    out.mkdir(exist_ok=True)
    data = [(n, w) for n, w in g["input_port_width"] if n != "clk"]
    widths = dict(g["output_port_width"])
    lines = ["`timescale 1ns/1ps", "module tb; reg clk=0;"]
    for n, w in data:
        lines.append(f"reg [{w-1}:0] i_{n};")
    for tag in ("g", "d"):
        for n, w in widths.items():
            lines.append(f"wire [{w-1}:0] {tag}_{n};")
    args = [".clk(clk)", *(f".{n}(i_{n})" for n, _ in data)]
    lines += [f"{top} {tag}_dut({','.join(args+[f'.{n}({tag}_{n})' for n in widths])});"
              for tag, top in zip(("g", "d"), tops)]
    lines += ['initial begin $dumpfile("replay.vcd"); $dumpvars(1,tb);']
    for i, row in enumerate(rows):
        lines += [f"i_{n}={w}'d{row[n]};" for n, w in data]
        lines += ["#1; clk=1; #1;"]
        lines += [f'$display("PAIR {i} {n} %b %b",g_{n},d_{n});' for n in widths]
        lines += ["clk=0; #1;"]
    lines += ["$finish; end endmodule"]
    (out/"test.sv").write_text("\n".join(lines)+"\n")
    for name, value in (("gold.sv", g["code"]), ("gate.sv", code)):
        (out/name).write_text(value)
    try:
        with (out/"replay.log").open("w") as log:
            for argv in (["iverilog", "-g2012", "-s", "tb", "-o", "run.vvp", "test.sv", "gold.sv", "gate.sv"], ["vvp", "-n", "run.vvp"]):
                if subprocess.run(argv, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=5).returncode:
                    return {"status":"TOOL_FAILURE", "observations":0}
    except subprocess.TimeoutExpired:
        return {"status":"TIMEOUT", "observations":0}
    compared = re.findall(r"^PAIR (\d+) (\w+) ([01xz]+) ([01xz]+)$", (out/"replay.log").read_text(), re.M)
    if [(int(i), n) for i, n, _, _ in compared] != [(i, n) for i in range(len(rows)) for n in widths]:
        return {"status":"INCONCLUSIVE", "observations":len(compared)}
    first = next((dict(sample=int(i), output=n, expected=a, observed=b) for i, n, a, b in compared
                if a != b and all(c in "01" for c in a+b)), None)
    return {"status":"FUNCTIONAL_MISMATCH" if first else "NO_KNOWN_MISMATCH",
            "observations":len(compared), "first":first}

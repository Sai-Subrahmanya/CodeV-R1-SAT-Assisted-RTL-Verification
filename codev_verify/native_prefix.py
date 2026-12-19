"""Certify a completed native failure using the first known mismatch in its exact prefix."""
import json
import re
import subprocess
from pathlib import Path

def receipt(directory, outputs, *, same_rtl):
    d = Path(directory).resolve()
    fail = {"status":"INCONCLUSIVE", "comparable":False, "score":None}
    if not same_rtl:
        return fail
    pattern = r"Number of (?:all tests|errors):\s*(\d+)"
    try:
        base = json.loads((d/"original-simulator.json").read_text())
        score = json.loads((d/"original-score.json").read_text())["score"]
        counts = re.findall(pattern, base["stdout"])
        if (base["exit_code"] != 0 or len(counts) != 2 or
            not 0 <= int(counts[1]) <= int(counts[0]) or int(counts[0]) == 0 or
            score != float(int(counts[1]) == 0)):
            return fail
        if score == 1:
            return {"status":"PASS", "comparable":True, "score":1.0}
        tb = (d/"original-tb.v").read_text()
        if tb.count("num_all = num_all + 1;") != 1:
            return fail
        display = []
        for name in outputs:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                return fail
            g, m = f"{name}_gold", f"{name}_gate"
            display.append(f'if ((^{g}!==1\'bx) && (^{m}!==1\'bx) && {g}!={m}) '
                           f'begin $display("CODEV_KNOWN %0d {name} %b %b",num_all,{g},{m}); $finish; end')
        text = tb.replace("num_all = num_all + 1;", "\n".join(display)+"\nnum_all = num_all + 1;")
        bench = d/"native-observer.sv"
        bench.write_text(text)
        binary = d/"native-observer.vvp"
        subprocess.run(["iverilog", "-g2012", "-s", "testbench", "-o", str(binary), str(bench), str(d/"original-gate.v")],
                       cwd=d, capture_output=True, check=True, timeout=8)
        args = re.findall(r"\+(?:seed|outerLoopNum|innerLoopNum)=-?\d+", base["command"])
        if len(args) != 3:
            return fail
        p = subprocess.run(["vvp", "-n", str(binary), *args], cwd=d, capture_output=True,
                         check=True, text=True, timeout=12)
        hits = re.findall(r"^CODEV_KNOWN (\d+) (\w+) ([01]+) ([01]+)$", p.stdout, re.M)
        if len(hits) != 1 or re.findall(pattern, p.stdout):
            return fail
        i, n, x, y = hits[0]
        if int(i) >= int(counts[0]) or n not in outputs or len(x) != len(y) or x == y:
            return fail
        return dict(status="FUNCTIONAL_MISMATCH", score=0.0, comparable=True,
                    witness=dict(observation=int(i), signal=n, expected=x, observed=y))
    except subprocess.TimeoutExpired:
        return dict(fail, status="TIMEOUT")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        return fail

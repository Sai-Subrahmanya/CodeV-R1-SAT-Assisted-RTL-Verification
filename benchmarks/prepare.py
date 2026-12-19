"""Build independent labeled mutations from admitted public combinational circuits."""
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from blif import parse, evaluate

mirror, stage, census = map(Path, sys.argv[1:])
stage.mkdir(exist_ok=True)
select = [r for r in json.loads(census.read_text()) if r["status"] == "SELECTED"]
SEEDS = (9261123, 9261141, 9261167, 9261193, 9261229)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def text(path, s):
    path.write_text(s)
    return digest(s.encode())

def prep(item):
    task = item["name"]
    d = stage/"sealed"/task
    d.mkdir(parents=True)
    src = mirror/item["source"]
    raw = src.read_text(errors="replace")
    (d/"upstream.blif").write_bytes(src.read_bytes())
    c = parse(raw)
    inputs = [f"i{i}" for i in range(len(c.inputs))]
    outputs = [f"o{i}" for i in range(len(c.outputs))]
    ids = dict(zip(c.inputs, inputs))
    ids.update({node.name:f"n{i}" for i, node in enumerate(c.nodes)})
    lut_hdr = ",".join([*(f"input {n}" for n in inputs), *(f"output {n}" for n in outputs)])
    out_bundle = "{"+",".join(outputs)+"}"
    in_bundle = "{"+",".join(inputs)+"}"
    size = len(inputs)
    width = len(outputs)
    def rtl(top, mutation=None):
        parts = [f"module {top}({lut_hdr});"]
        parts.append("wire "+",".join(f"n{i}" for i in range(len(c.nodes)))+";")
        for node in c.nodes:
            invert = False
            if mutation and node.name == mutation[0].name:
                node, invert = mutation
            cubes = []
            for pattern in node.cubes:
                cubes.append(
                    "(" + (
                        " & ".join(
                            (ids[p] if b == "1" else "~" + ids[p])
                            for p, b in zip(node.pins, pattern)
                            if b != "-"
                        ) or "1'b1"
                    ) + ")"
                )
            val = "(" + (" | ".join(cubes) or "1'b0") + ")"
            if (not node.value)^invert:
                val = "~"+val
            parts.append(f"assign {ids[node.name]} = {val};")
        parts.extend(f"assign {out} = {ids[net]};" for out, net in zip(outputs, c.outputs))
        return "\n".join(parts+["endmodule", ""])
    def wrap(expr):
        base = rtl("InnerCircuit")
        wires = [f"w{i}" for i in range(width)]
        ports = ",".join([*(f".{n}({n})" for n in inputs), *(f".{n}({v})" for n, v in zip(outputs, wires))])
        return (base+f"module TopModule({lut_hdr});\nwire {','.join(wires)};\nInnerCircuit u({ports});\n"
               +f"assign {out_bundle} = {expr.replace('@', '{'+','.join(wires)+'}')};\nendmodule\n")
    cohort = int(item["digest"][:8], 16)%len(SEEDS)
    seed = SEEDS[cohort]+int(item["digest"][8:16], 16)
    rng = random.Random(seed)
    bound = (1<<size)-1
    vec = list(range(1<<size)) if size <= 10 else list(dict.fromkeys(
        [0, 1, bound, bound-1]+[1<<i for i in range(size)]+[bound^(1<<i) for i in range(size)]+
        [rng.getrandbits(size) for _ in range(512)]))
    planted = {n:rng.getrandbits(size) for n in ["prefix", "exact"]}
    vec = list(dict.fromkeys([*planted.values(), *vec]))
    expected = evaluate(c, vec)
    def get(bits, i):
        word = 0
        for column in bits:
            word = (word<<1) | ((column>>i)&1)
        return word
    fixed = [get(expected, i) for i in range(len(vec))]
    all_ones = (1<<len(vec))-1
    ref = rtl("RefModule")
    reference_kind = "BLIF_CONVERSION"
    origin_status = "NOT_AVAILABLE"
    cand_ref = None
    if "verilog" in item:
        vpath = mirror/item["verilog"]
        origin = vpath.read_text(errors="replace")
        (d/"upstream.v").write_bytes(vpath.read_bytes())
        # Bind via names in the original file, with no inferred port reordering.
        body = re.sub(r"//[^\n]*|/\*[\s\S]*?\*/", "", origin)
        module = re.findall(r"\bmodule\s+(\\\S+|\w+)", body)
        names = dict(zip(c.inputs, inputs))
        if len(module) == 1 and not set(c.inputs)&set(c.outputs):
            names.update(zip(c.outputs, outputs))
            pattern = re.compile(r"\\[^\s]+|[A-Za-z_$][\w$]*")
            top = module[0].removeprefix("\\")
            translate = lambda m:("RefModule" if m[0].removeprefix("\\") == top else names.get(m[0].removeprefix("\\"), m[0]))
            cand_ref = pattern.sub(translate, body)
    testname = "test_upstream"
    port_expr = lambda tag:",".join([*(f".{n}({n})" for n in inputs), *(f".{o}({tag}{i})" for i, o in enumerate(outputs))])
    ref_bundle = "{"+",".join(f"gold{i}" for i in range(width))+"}"
    dut_bundle = "{"+",".join(f"dut{i}" for i in range(width))+"}"
    def bench_file(path, indices, *, only_reference=False):
        lines = [f"module {testname};", "reg "+",".join(inputs)+";",
               "wire "+",".join([*(f"gold{i}" for i in range(width)), *(f"dut{i}" for i in range(width))])+";",
               f"RefModule oracle_gold({port_expr('gold')});"]
        if not only_reference:
            lines.append(f"TopModule target({port_expr('dut')});")
        lines.extend(["integer errors=0; integer invalid=0; initial begin"])
        for ix in indices:
            x = vec[ix]
            e = fixed[ix]
            lines.append(f"{in_bundle}={size}'h{x:x}; #1;")
            lines.append(f"if ({ref_bundle} !== {width}'h{e:x}) invalid=invalid+1;")
            if not only_reference:
                lines.extend([f"if (^{dut_bundle} === 1'bx) invalid=invalid+1;",
                              f'else if ({dut_bundle} !== {width}\'h{e:x}) begin if(errors==0) $display("WITNESS {x:x} {e:x} %h",{dut_bundle}); errors=errors+1; end'])
        lines.extend(['$display("INDEPENDENT %0d %0d",errors,invalid); $finish; end endmodule'])
        path.write_text("\n".join(lines)+"\n")
    def sim(bench, rtl_path, reference, where):
        where.mkdir(parents=True, exist_ok=True)
        command = ["iverilog", "-g2012", "-s", testname, "-o", "test.vvp", str(bench), str(reference)]
        if rtl_path:
            command.append(str(rtl_path))
        try:
            build = subprocess.run(command, cwd=where, capture_output=True, text=True, timeout=10)
            (where/"compile.log").write_text(build.stdout+build.stderr)
            if build.returncode:
                return "INVALID_RTL", None
            run = subprocess.run(["vvp", "-n", "test.vvp"], cwd=where, capture_output=True, text=True, timeout=10)
            (where/"run.log").write_text(run.stdout+run.stderr)
            match = re.findall(r"^INDEPENDENT (\d+) (\d+)$", run.stdout, re.M)
            if run.returncode or len(match) != 1:
                return "INCONCLUSIVE", None
            mismatches, unknown = map(int, match[0])
            if unknown:
                return "ORACLE_OR_UNDEFINED", None
            if mismatches:
                values = re.findall(r"^WITNESS ([0-9a-f]+) ([0-9a-f]+) ([0-9a-f]+)$", run.stdout, re.M)
                return ("FAULT", values[0]) if len(values) == 1 else ("INCONCLUSIVE", None)
            return "AGREEMENT", None
        except subprocess.TimeoutExpired:
            return "TIMEOUT", None
        finally:(where/"test.vvp").unlink(missing_ok=True)
    validation = d/"golden"
    validation.mkdir()
    all_ix = list(range(len(vec)))
    bench_file(validation/"test.sv", all_ix, only_reference=True)
    if cand_ref:
        (validation/"normalized.sv").write_text(cand_ref)
        origin_status, _ = sim(validation/"test.sv", None, validation/"normalized.sv", validation/"published")
        if origin_status == "AGREEMENT":
            reference_kind = "PUBLISHED_VERILOG"
            ref = cand_ref
    ref_path = d/"ref.sv"
    hash_ref = text(ref_path, ref)
    if reference_kind == "BLIF_CONVERSION":
        status, _ = sim(validation/"test.sv", None, ref_path, validation/"synthesized")
        if status != "AGREEMENT":
            return dict(item, selection="GOLDEN_PREFLIGHT_FAILED", origin_status=origin_status), []
    g = dict(item, selection="READY", origin_status=origin_status, reference_kind=reference_kind, reference_sha256=hash_ref)
    (d/"source.json").write_text(json.dumps(g, indent=2)+"\n")
    (d/"specification.txt").write_text("Public BLIF defines the complete combinational truth functions for binary inputs. Port mapping is given by ordered .inputs and .outputs in upstream.blif.\n")
    # Fault labels come from the independent oracle.
    bench_file(d/"test.sv", list(range(min(12, len(vec)))))
    bench = (d/"test.sv").read_text().replace("module test_upstream;", "module tb;").replace(
        'INDEPENDENT %0d %0d",errors,invalid', f'Mismatches: %0d in {min(12, len(vec))} samples",errors+invalid')
    (d/"test.sv").write_text(bench)
    cases = []
    seen = set()
    def candidate(case, kind, op, source, witness_indices=None):
        if source is None:
            cases.append(dict(task=task, case=case, label="NO_SITE", operator=op))
            return
        f = d/(case+".sv")
        sha = text(f, source)
        rec = dict(task=task, case=case, kind=kind, operator=op, seed=seed, cohort=cohort, rtl_sha256=sha)
        cases.append(rec)
        if sha in seen:
            rec["label"] = "DUPLICATE"
            return
        seen.add(sha)
        if witness_indices is not None and not witness_indices and kind == "mutation":
            rec["label"] = "EXHAUSTIVE_AGREEMENT" if size <= 10 else "BOUNDED_AGREEMENT"
            return
        local = d/"oracle"/case
        local.mkdir(parents=True)
        indices = all_ix if kind == "identity" else sorted(set([*witness_indices[:3], *range(min(8, len(vec)))]))
        bench_file(local/"test.sv", indices)
        label, point = sim(local/"test.sv", f, ref_path, local)
        rec.update(label=("CONTROL" if label == "AGREEMENT" and kind == "identity" else label), witness=point)
    candidate("identity", "identity", "control", re.sub(r"\bRefModule\b", "TopModule", ref))
    candidate("wrapped_control", "identity", "control", wrap("@"))
    # Choose mutations independently of verifier outcomes.
    for i in range(20):
        op = ["logical_complement", "stuck_at", "structural_input", "boundary_cube", "arithmetic_output"][i//4]
        case = f"m{i+1:02}"
        node = rng.choice(c.nodes)
        if op == "logical_complement":
            mutation = (node, True)
        elif op == "stuck_at":
            mutation = (node._replace(pins=(), cubes=("",) if rng.randrange(2) else (), value=1), False)
        elif op == "structural_input":
            sites = [(j, n) for j, n in enumerate(c.nodes) if n.pins and c.inputs]
            if not sites:
                candidate(case, "mutation", op, None)
                continue
            pos, node = rng.choice(sites)
            pool = [*c.inputs, *(n.name for n in c.nodes[:pos])]
            pins = list(node.pins)
            idx = rng.randrange(len(pins))
            pool = [p for p in pool if p != pins[idx]]
            if not pool:
                candidate(case, "mutation", op, None)
                continue
            pins[idx] = rng.choice(pool)
            mutation = (node._replace(pins=tuple(pins)), False)
        elif op == "boundary_cube":
            sites = [n for n in c.nodes if any("0" in x or "1" in x for x in n.cubes)]
            if not sites:
                candidate(case, "mutation", op, None)
                continue
            node = rng.choice(sites)
            cubes = list(node.cubes)
            k = rng.choice([n for n, x in enumerate(cubes) if any(v != "-" for v in x)])
            cube = list(cubes[k])
            j = rng.choice([ix for ix, v in enumerate(cube) if v != "-"])
            cube[j] = "-" if i%2 else ("1" if cube[j] == "0" else "0")
            cubes[k] = "".join(cube)
            mutation = (node._replace(cubes=tuple(cubes)), False)
        else:
            step = 1<<rng.randrange(width)
            sign = "+" if i%2 else "-"
            candidate(case, "mutation", op, wrap(f"@ {sign} {width}'d{step}"), [0])
            continue
        bits = evaluate(c, vec, mutation)
        mask = 0
        for a, b in zip(expected, bits):
            mask|=a^b
        indices = [i for i in range(len(vec)) if mask>>i&1]
        candidate(case, "mutation", op, rtl("TopModule", mutation), indices)
    for op, target in planted.items():
        low = max(0, size-12) if op == "prefix" else 0
        step = 1<<rng.randrange(width)
        expr = f"@ ^ ((({in_bundle} >> {low}) == {size}'h{target>>low:x}) ? {width}'d{step} : {width}'d0)"
        candidate(op, "mutation", op, wrap(expr), [vec.index(target)])
    reason = "READY" if all(x["label"] == "CONTROL" for x in cases[:2]) else "CONTROL_FAILURE"
    g["selection"] = reason
    return g, cases
with ThreadPoolExecutor(max_workers=8) as pool:
    results = list(pool.map(prep, select))
records = [r for _, block in results for r in block]
families = [g for g, _ in results]
accepted = [r for g, block in results if g["selection"] == "READY" for r in block if r["label"] in {"CONTROL", "FAULT"}]
(stage/"labels.json").write_text(json.dumps(records, indent=2)+"\n")
(stage/"families.json").write_text(json.dumps(families, indent=2)+"\n")
(stage/"admission.json").write_text(json.dumps({"rows":accepted}, indent=2)+"\n")
from collections import Counter
print("families", Counter((x["selection"], x.get("reference_kind")) for x in families), flush=True)
print("labels", Counter(x["label"] for x in records), flush=True)
print("admitted", Counter((x["label"], x["operator"]) for x in accepted), flush=True)

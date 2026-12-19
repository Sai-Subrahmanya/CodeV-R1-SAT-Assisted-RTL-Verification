import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from blif import parse, shape
source, p = map(Path, sys.argv[1:])
groups = {'9symml':'9sym', 'z9sym':'9sym', 'z5xp1':'5xp1', 'c499':'c1355',
        'majority':'majority_mask', 'maj':'majority_mask', 'major':'majority_mask'}


def group(s):
    name = s.lower().split("_")[0]
    if name in groups:
        return groups[name]
    if re.fullmatch(r'c\d+', name):
        return name
    if name.startswith("cm") and re.fullmatch(r"cm\d+[a-z]", name):
        return name[:-1]
    if re.fullmatch(r"(?:alu|apex|bc|br|clm|dc|dk|ex|frg|i|misex|p|sao|sym|t|rd|x|z|b)\d+[a-z]*", name):
        return re.sub(r"\d.*", "", name)
    return name
excluded = set(json.loads(Path(__file__).with_name("prior-families.json").read_text()))
excluded.update({"c17", "c1355", "c1908", "c2670", "c3540", "c432", "c5315", "c6288", "c7552", "c880",
                 "gray", "gray2bin", "hamming", "decod", "count", "mux", "majority_mask", "des", "sqrt"})
paths = [*sorted((source/"lgsynth91/blif").glob("*.blif")),
       *sorted((source/"mcnc/Combinational/blif").glob("*.blif"))]
# Originals with independently supplied Verilog get priority, then seeded order.
rng = random.Random(9261119)
priorities = {str(f):rng.random() for f in paths}


def original(f):
    f = source/"lgsynth91/Verilog/cmlexamples"/f"{f.stem}_orig.v"
    return f if f.is_file() else None
paths.sort(key=lambda f:(not original(f), f.parts[-3] != "lgsynth91", priorities[str(f)]))
rows = []
used = set()
fingerprints = set()
for f in paths:
    name = f.stem.lower()
    family = group(name)
    r = dict(source=str(f.relative_to(source)), family=family, name=name, digest=hashlib.sha256(f.read_bytes()).hexdigest())
    rows.append(r)
    if family in excluded:
        r["status"] = "HISTORICAL_OR_RELATED"
        continue
    try:
        c = parse(f.read_text(errors="replace"))
    except ValueError as e:
        r.update(status="INELIGIBLE_BLIF", reason=str(e))
        continue
    complexity = sum(sum(k != "-" for k in cube) for n in c.nodes for cube in n.cubes)
    r.update(inputs=len(c.inputs), outputs=len(c.outputs), nodes=len(c.nodes), literals=complexity,
             structural_sha256=shape(c))
    if len(c.inputs) > 64 or len(c.outputs) > 48 or len(c.nodes) > 180 or complexity > 1800:
        r["status"] = "PREREGISTERED_COMPUTE_SCREEN"
        continue
    if family in used or r["structural_sha256"] in fingerprints:
        r["status"] = "RELATED_OR_STRUCTURAL_DUPLICATE"
        continue
    if not len(c.nodes):
        r["status"] = "NO_LOGIC"
        continue
    r["status"] = "SELECTED"
    v = original(f)
    if v:
        r["verilog"] = str(v.relative_to(source))
    used.add(family)
    fingerprints.add(r["structural_sha256"])
(p/"source-census.json").write_text(json.dumps(rows, indent=2)+"\n")
print(Counter(r["status"] for r in rows))
print([(r["name"], r.get("nodes"), bool(r.get("verilog"))) for r in rows if r["status"] == "SELECTED"])

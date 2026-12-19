"""Freeze shards without reading any evaluated verifier results."""
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path
data = Path(sys.argv[1])
study = Path(sys.argv[2])
accepted = json.loads((data/"admission.json").read_text())["rows"]
families = json.loads((data/"families.json").read_text())
rank = {r["name"]:i for i, r in enumerate(families)}
by = {r["name"]:r for r in families}
# Treat PLA variants as related even when their truth graphs differ.


def family_class(r):
    t = r["family"]
    if t == "pcLer8".lower():
        return "pcle"
    t = re.sub(r"^new", "", t)
    t = re.sub(r"^xcpla", "cpla", t)
    t = re.sub(r"^([act]pla)\d+$", r"\1", t)
    if t in {"squar5", "sqr"}:
        return "square"
    return t
classes = {}
for r in families:
    if r["selection"] == "READY":
        c = family_class(r)
        if c not in classes:
            classes[c] = r["name"]
        elif classes[c] != r["name"]:
            r["selection"] = "POST_LABEL_RELATED_FAMILY_EXCLUSION"
retained = {r["name"] for r in families if r["selection"] == "READY"}
rows = [r for r in accepted if r["task"] in retained]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
hashkey = lambda r:hashlib.sha256(f"{r['task']}/{r['case']}/9261277".encode()).hexdigest()
ordered = sorted(rows, key=hashkey)
count = 48
for k in range(count):
    shard = data/"shards"/f"batch-{k:02d}"
    dst = shard/"corpus-new"
    dst.mkdir(parents=True)
    block = ordered[k::count]
    # A checkpoint is shard-local, so every task and case appears once.
    for r in block:
        source = data/"sealed"/r["task"]
        dest = dst/r["task"]
        dest.mkdir(exist_ok=True)
        for name in ["ref.sv", "test.sv", r["case"]+".sv"]:
            shutil.copyfile(source/name, dest/name)
    m = dst/"manifest.json"
    m.write_text(json.dumps(block, indent=2)+"\n")
    m.with_suffix(".sha256").write_text(f"{sha(m)}  manifest.json\n")
    (shard/"corpus.sha256").write_text("".join(f"{sha(f)}  {f.relative_to(shard)}\n" for f in sorted(dst.rglob("*")) if f.is_file()))
(study/"families.json").write_text(json.dumps(families, indent=2)+"\n")
(study/"scoring-plan.json").write_text(json.dumps(dict(shards=count, rows=rows), indent=2)+"\n")
print("Freeze", len(retained), "families", Counter((r["label"], r["operator"]) for r in rows))

"""Read the total, acyclic, single-model .names-only BLIF subset."""
from collections import namedtuple
from dataclasses import dataclass
import hashlib
import json

Node = namedtuple("Node", "name pins cubes value")
@dataclass
class Circuit:
    inputs:list
    outputs:list
    nodes:list

def parse(src):
    lines = "\n".join(x.split("#", 1)[0] for x in src.splitlines()).replace("\\\n", " ")
    nodes = []
    inputs = []
    outputs = []
    models = 0
    pending = None
    def flush():
        if pending is not None:
            name, pins, cubes, values = pending
            if len(values) > 1:
                raise ValueError("mixed truth-table polarities")
            nodes.append(Node(name, tuple(pins), tuple(cubes), next(iter(values), 1)))
    for line in lines.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0].startswith("."):
            flush()
            pending = None
            kind, *args = t
            if kind == ".model":
                models+=1
            elif kind == ".inputs":
                inputs.extend(args)
            elif kind == ".outputs":
                outputs.extend(args)
            elif kind == ".names" and args:
                pending = [args[-1], args[:-1], [], set()]
            elif kind == ".end":
                break
            else:raise ValueError("unsupported BLIF directive "+kind)
        else:
            if pending is None:
                raise ValueError("orphan truth row")
            cube, bit = ("", t[0]) if not pending[1] and len(t) == 1 else (t[0], t[1] if len(t) == 2 else "")
            if len(cube) != len(pending[1]) or set(cube)-set("01-") or bit not in ("0", "1"):
                raise ValueError("ambiguous truth row")
            pending[2].append(cube)
            pending[3].add(int(bit))
    if pending is not None:
        flush()
    if models != 1 or not inputs or not outputs or len(set(inputs)) != len(inputs) or len(set(outputs)) != len(outputs):
        raise ValueError("invalid interface")
    known = set(inputs)
    tree = {n.name:n for n in nodes}
    if len(tree) != len(nodes) or known & tree.keys():
        raise ValueError("multiple drivers")
    order = []
    remaining = nodes[:]
    while remaining:
        next_nodes = []
        for n in remaining:
            if set(n.pins) <= known:
                known.add(n.name)
                order.append(n)
            else:next_nodes.append(n)
        if len(next_nodes) == len(remaining):
            raise ValueError("cyclic or undriven")
        remaining = next_nodes
    if not set(outputs) <= known:
        raise ValueError("undriven output")
    return Circuit(inputs, outputs, order)

def shape(c):
    """Fan-in logic fingerprints insensitive to signal names and transparent aliases."""
    h = {n:f"i{ix}" for ix, n in enumerate(c.inputs)}
    for n in c.nodes:
        if n.value == 1 and n.cubes == ("1",) and len(n.pins) == 1:
            h[n.name] = h[n.pins[0]]
        else:
            order = sorted(range(len(n.pins)), key=lambda j:h[n.pins[j]])
            key = (n.value, [h[n.pins[j]] for j in order], sorted("".join(x[j] for j in order) for x in n.cubes))
            h[n.name] = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    return hashlib.sha256(json.dumps([len(c.inputs), [h[n] for n in c.outputs]]).encode()).hexdigest()

def evaluate(c, vectors, replacement=None):
    """Independent bit-parallel truth-table oracle over binary vectors."""
    ones = (1<<len(vectors))-1
    values = {n:sum(((v>>(len(c.inputs)-i-1))&1)<<j for j, v in enumerate(vectors))
            for i, n in enumerate(c.inputs)}
    for node in c.nodes:
        edit = replacement if replacement and replacement[0].name == node.name else None
        n = edit[0] if edit else node
        z = 0
        for cube in n.cubes:
            row = ones
            for pin, bit in zip(n.pins, cube):
                if bit != "-" :
                    row &= values[pin] if bit == "1" else ones^values[pin]
            z|=row
        out = z if n.value else ones^z
        values[n.name] = out^ones if edit and edit[1] else out
    return [values[x] for x in c.outputs]

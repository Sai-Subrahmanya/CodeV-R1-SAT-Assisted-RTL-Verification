"""Opt-in binary CodeV scorer adapter. Calls the unchanged production callback."""
import random
from pathlib import Path
from .bmc import DEPTH, replay, search

def refine(base, contract, rtl, tops, out, seed, mode):
    """Refine only a comparable binary PASS with an Icarus-replayed witness."""
    if (base.get("status"), base.get("score"), base.get("comparable")) != ("PASS", 1.0, True):
        return base
    out = Path(out)
    out.mkdir(exist_ok=True)
    if not contract["clock_port_polarity"] or not contract["reset_port_polarity_sync"]:
        return dict(base, bounded_extension={"status":"UNSUPPORTED_CONTRACT"})
    if mode in ("bmc", "symbolic"):
        evidence = search(contract, rtl, tops, out/"solver")
        rows = evidence.get("rows")
        if rows is None and mode == "symbolic":
            prior = evidence
            evidence = search(contract, rtl, tops, out/"extended", later_resets=True)
            evidence["prior"] = prior
            rows = evidence.get("rows")
        if rows is None:
            return dict(base, bounded_extension=evidence)
    else:
        rng = random.Random(seed)
        rows = [{n:int(i == 0 or rng.getrandbits(1)) if n == "reset" else rng.getrandbits(w)
               for n, w in contract["input_port_width"] if n != "clk"} for i in range(DEPTH)]
        evidence = {"status":"RANDOM_CONTROL", "rows":rows}
    checked = replay(contract, rtl, tops, rows, out/"replay")
    if checked["status"] == "FUNCTIONAL_MISMATCH":
        base = dict(base, status="FUNCTIONAL_MISMATCH", score=0.0, reason="KNOWN_VALUE_REPLAY_MISMATCH")
    return dict(base, bounded_extension=dict(evidence, replay=checked))

def compute_score_wrapper(callback, data_source, completion, ground_truth, *,
                          trusted_contract, rtl, tops, out, seed, mode="bmc"):
    """Control inputs are supplied by the trusted evaluation caller."""
    base = callback(data_source, completion, ground_truth)
    return refine(base, trusted_contract, rtl, tops, out, seed, mode)

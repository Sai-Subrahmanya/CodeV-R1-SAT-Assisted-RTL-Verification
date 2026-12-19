"""Conservative binary CodeV integration with branch-local evidence."""
import math
from .score_extension import refine


def known_difference(witness):
    if not isinstance(witness, dict):
        return False
    x, y = witness.get("expected"), witness.get("observed")
    return (isinstance(x, str) and isinstance(y, str) and len(x) == len(y) > 0
            and set(x+y) <= set("01") and x != y)

def combine(native, typed, replay=None):
    """Combine trusted receipts bound to the same RTL pair.

    A pass needs completed comparable native and typed runs. Any mismatch
    requires a defined witness.
    """
    records = {"native":native, "typed":typed}
    if replay is not None:
        records["bounded_replay"] = replay
    for key, response in records.items():
        if response.get("status") == "FUNCTIONAL_MISMATCH" and known_difference(response.get("witness")):
            return dict(status="FUNCTIONAL_MISMATCH", score=0.0, comparable=True,
                        reason=key, branches=records)
    required = (native, typed)
    if all(x.get("status") == "PASS" and x.get("comparable") is True and
           type(x.get("score")) in (int, float) and math.isfinite(x["score"]) and x["score"] == 1
           for x in required):
        return dict(status="PASS", score=1.0, comparable=True, branches=records)
    return dict(status="INCONCLUSIVE", score=None, comparable=False, branches=records)

def compute_score_wrapper(native_runner, typed_callback, data_source, completion, ground_truth,
                          *, trusted_contract, rtl, tops, out, seed, mode="bmc"):
    """Call native and typed runners for the same admitted RTL pair."""
    native = native_runner(data_source, completion, ground_truth)
    typed = typed_callback(data_source, completion, ground_truth)
    intrinsic = typed.get("intrinsic", {}) or {}
    if intrinsic.get("status") == "FUNCTIONAL_MISMATCH":
        first = intrinsic.get("first_failure") or {}
        witness = dict(first, observed=first.get("actual"))
        if known_difference(witness):
            typed = dict(typed, prior_status=typed.get("status"), status="FUNCTIONAL_MISMATCH",
                       score=0.0, comparable=True, witness=witness)
    base = combine(native, typed)
    if base["status"] == "FUNCTIONAL_MISMATCH":
        return base
    formal_input = typed
    if intrinsic.get("status") == "PASS":
        formal_input = dict(typed, status="PASS", score=1.0, comparable=True)
    branch = refine(formal_input, trusted_contract, rtl, tops, out, seed, mode)
    evidence = branch.get("bounded_extension", {})
    checked = evidence.get("replay", {})
    return combine(native, typed, dict(status=checked.get("status", "INCONCLUSIVE"),
                                     witness=checked.get("first"), evidence=evidence))

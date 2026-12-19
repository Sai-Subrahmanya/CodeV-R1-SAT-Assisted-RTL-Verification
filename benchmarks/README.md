# Benchmark preparation

For the published results, start with the [evaluation tables](../docs/evaluation.md). Each row in [outcomes.csv](outcomes.csv) represents a fault or control. The three status columns record the original, extended simulation and corrected SAT-assisted outcomes. A family identifier links cases derived from the same reference. Neither four-bit example requires this data preparation step.

The external study used [ISPRAS hdl-benchmarks](https://github.com/ispras/hdl-benchmarks/tree/10c3fb51d0810ce862659211862660dcc270a6af) at `10c3fb51d0810ce862659211862660dcc270a6af`. Obtain an authorized checkout of that revision. Keep external data and generated candidates outside the source tree. Python and Icarus are required for preparation.

From the repository root, with `MIRROR`, `STAGING` and `OUT` pointing to the checkout and separate writable directories:

```bash
mkdir -p "$OUT"
python3 benchmarks/census.py "$MIRROR" "$OUT"
python3 benchmarks/prepare.py "$MIRROR" "$STAGING" "$OUT/source-census.json"
python3 benchmarks/seal.py "$STAGING" "$OUT"
```

Census screens source families and records selection. Preparation constructs reference and candidate Verilog and certifies labels against BLIF behavior with an independent replay. Sealing generates the scoring shards. These are corpus preparation commands. Exact historical scoring also requires the original pinned comparator, original callback environment, frozen worker artifacts, sealed contracts and matched tool versions. The large historical campaign is separate from local CPU smoke checks. See the [evaluation](../docs/evaluation.md) for reported results and acceptance context.

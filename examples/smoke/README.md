# Four-bit magnitude replay

The [guided comparison](../../README.md#four-bit-functional-verification) explains the reference and candidate. The minimum signed input is the only failing pattern. The files in this directory are sufficient to reproduce it.

## Run from the repository root

```bash
python3 -m codev_verify examples/smoke/contract.json examples/smoke/reference.sv \
  examples/smoke/faulty.sv out/smoke --specification examples/smoke/specification.txt
```

Use a new output directory. Check for `FUNCTIONAL_MISMATCH` and the line `PAIR 0 magnitude 1000 1111` in `out/smoke/sat/replay/replay.log`. The last two fields are the expected and observed binary outputs.

## Counterexample waveform

View the [saved replay](replay.vcd) without running the solver.

```bash
gtkwave examples/smoke/replay.vcd examples/smoke/replay.gtkw
```

To inspect a fresh run, substitute `out/smoke/sat/replay/replay.vcd` for the first path. The [GTKWave capture](replay-waveform.png) and [decoded values](replay.png) show the same single input. For signals that change over time, continue to the [internal trace](../trace/README.md).

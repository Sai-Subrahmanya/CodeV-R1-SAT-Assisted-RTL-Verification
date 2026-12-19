# Internal-signal diagnostic

The [testbench](test.sv) drives four inputs through the [reference](../smoke/reference.sv) and the [hierarchical candidate](faulty.sv). The [guided walkthrough](../../README.md#descriptive-functional-feedback) explains the signal path.

From the repository root, use a new output directory.

```bash
python3 examples/trace/run.py out/trace
```

## Counterexample detection and independent replay

The script runs two checks. Icarus records a directed simulation in `out/trace/trace.vcd`. The verifier separately searches for a failing input and replays it under `out/trace/verification/sat/replay/`.

Compare the [solver and paired replay](evidence/solver-and-replay.txt) with the [directed sample log](evidence/simulation.txt). Only the last directed input matches the counterexample.

## Internal-signal analysis

Open the saved waveform from the repository root.

```bash
gtkwave examples/trace/evidence/trace.vcd examples/trace/evidence/trace.gtkw
```

For a fresh run, use `out/trace/trace.vcd` as the first path. The last interval begins at 30 ns. The trace ends at 40 ns with the same values. The diagnostic checks the final sample against the failing input and output before attaching [branch evidence](../../docs/workflow.md#attach-an-internal-trace).

## Functional verification report

Open `out/trace/verification/report.html` locally. The [saved HTML](evidence/report.html) and [JSON findings](evidence/report.json) record the assignment, affected bits and signal values. The trace adds debugging context without changing the verdict.

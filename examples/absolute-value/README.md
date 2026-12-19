# Signed 16-bit absolute magnitude

This historical case requires external RTL and testbenches. The [four-bit example](../smoke/README.md) demonstrates the same boundary condition with bundled RTL.

The recorded model-generated candidate was evaluated against a signed-input, unsigned-magnitude contract. At the minimum signed input `−32768` (`0x8000`), the reference magnitude is `0x8000` and the candidate drives `0xfffe`. The changed-bit mask is `0x7ffe`. The VCD records `sign=1`, `is_min_neg=1` and `abs_val=0x8000` during that interval. The active conditional is an evidence-backed debugging location.

For the historical replay, obtain the exact single-witness `candidate.sv` and `test.sv` separately and run in a writable directory:

```bash
iverilog -g2012 -s bench -o replay.vvp test.sv candidate.sv
vvp -n replay.vvp
gtkwave independent.vcd
```

The archived candidate SHA-256 is `692527f8f22475f48dbc0326a65fbac12714cea56245ffc57de8ad31c28260c0`. For the separate eight-vector replay, use the directed `test.sv` and module `waveform_demo`. Its trace is `multi-input.vcd`. The boundary mismatch occurs at 50–60 ns, and seven other vectors agree.

From the repository root, a normalized observation record can be rendered with `python3 -m codev_verify.diagnose RECORD.json CANDIDATE.sv OUTPUT_DIR`. See the [record schema](../../docs/workflow.md#diagnostic-interfaces).

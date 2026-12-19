# Verification and diagnostics

Run commands from the repository root. Python 3.10 or later is required. Use `yosys -V`, `iverilog -V` and `vvp -V` to inspect installed tools. The local CPU verification checks use Yosys 0.33 and Icarus 12.0. The external benchmark used Yosys 0.51 and Icarus 12.0.

## RTL and contract

Provide complete self-contained reference and candidate files with distinct top names. Helper module names must also coexist during replay. The [smoke contract](../examples/smoke/contract.json) shows the required fields. Widths are positive integers. The interface supports up to 256 input bits and 128 output bits. Port names and widths must match both elaborated modules. The optional `legal_domain` is a conjunction of `["min","port",integer]`, `["max","port",integer]` and `["lt","port","other_port"]` rules over unsigned input bit patterns.

Use trusted RTL and simulation records. Yosys and Icarus process the supplied source as executable tool input. Isolate tools at the OS level when evaluating untrusted files.

## Tool stages and outcomes

Yosys checks each top and lowers its design to supported combinational cells. Flattening replaces submodule instances with their logic. The verifier checks whether Yosys can suppress scope metadata cells and uses `flatten -noscopeinfo` when supported. Otherwise it uses `flatten`. The selected command appears in `sat/flatten-command.txt`. The miter drives both designs from the same input vector and enables the mismatch condition only inside the legal domain. The SAT query uses a four-second solver bound with a six-second outer invocation bound. A defined model is independently replayed with Icarus before a mismatch is reported.

| Result | Interpretation |
|---|---|
| `FUNCTIONAL_MISMATCH` | Independent replay found a defined output discrepancy. |
| `NO_MODEL` | The admitted SAT query found no model under its encoded defined-input constraints. |
| `NO_KNOWN_MISMATCH` | Replay produced no known-value discrepancy. |
| `UNSUPPORTED_*`, `TIMEOUT`, `INCONCLUSIVE_*`, `TOOL_FAILURE` | Inspect tool logs before drawing a functional conclusion. |

`verification.json` records the solver/replay result. `sat/setup.log` describes preparation and `sat/search.log` records the query if reached. `sat/replay` exists when a witness reaches independent simulation. Status is reported as evidence in JSON and on stdout. A completed command can report an unresolved verification outcome.

## Diagnostic interfaces

The main CLI writes a report alongside verification evidence. To render an existing trusted observation record, use `python3 -m codev_verify.diagnose RECORD.json CANDIDATE.sv OUTPUT_DIR`. The record contains `module`, `verifier_verdict`, and an optional `observations` list. Each observation needs `inputs`, `output`, `expected`, `observed` and `provenance`. Values are nonnegative integers encoding defined bit patterns. The optional `--reference` provides source context where module and driver names align. `--spec` adds the optional repair prompt.

The renderer derives high and low bit masks from the observed discrepancy. Driver excerpts retain their input source line numbers. Source localization reports uncertainty and can abstain. The trace helper can add directly observed internal-signal context to a trusted record. There is no network or model inference in these commands.

### Attach an internal trace

Supply `--trace-vcd FILE --trace-instance PATH` together to the main command. Use a trusted independent trace of the same candidate, ending at the recorded witness. The diagnostic accepts an observation only when the final traced inputs and output match the report finding and the source contains a supported simple conditional assignment. The trace adds context to the report and optional feedback. It cannot change the verifier verdict or the binary scorer. Run the [internal-signal example](../examples/trace/README.md) to generate both evidence sources.

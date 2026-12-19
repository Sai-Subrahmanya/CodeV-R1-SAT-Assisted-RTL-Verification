# Verification modules

Start with the [four-bit example](../README.md#four-bit-functional-verification). The command enters through `__main__.py`, which reads the contract and writes the verification and diagnostic files. See the [workflow guide](../docs/workflow.md) for port contracts and evidence paths.

- `formal.py` prepares the miter, finds a SAT witness and calls replay.
- `spec_stage.py` implements domain checks and independent Icarus comparison.
- `native_prefix.py` accepts a trusted native-run directory and recovers a known mismatch from its simulation prefix. The caller must establish byte identity of the reference/candidate pair before supplying `same_rtl=True`. Use a writable copy of the receipts because certification writes observer files. The `formal.compute_score_wrapper` callback retains an independently confirmed native mismatch before considering SAT.
- `diagnose.py`, `trace_evidence.py`, `report_view.py` and `prompt.py` provide observations, source and trace context, reports and optional prompt text.
- `combined.py`, `bmc.py` and `score_extension.py` preserve the inherited helper imports. The supported command is combinational.

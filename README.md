# CodeV-R1 — SAT-Assisted RTL Verification

## Project overview

[QiMeng-CodeV-R1](https://github.com/IPRC-DIP/CodeV-R1) is a research framework that generates Verilog register-transfer level (RTL) designs from written specifications. A generated circuit can compile and pass a testbench yet still produce the wrong output for a particular input.

This project extends the verification stage in two ways.

- **SAT-assisted verification** searches for an input that makes the generated circuit disagree with a trusted design.
- **Descriptive diagnostic feedback** explains a confirmed failure using output bits, source lines and, when available, signals inside the circuit.

The examples run locally on a CPU. No language model or training environment is required. To follow along in a terminal, start with [installation and execution](#installation-and-execution).

## How generated RTL is evaluated

A large language model (LLM) can turn a request such as “return the magnitude of a signed input” into a Verilog module. The generated module is the **candidate**. A **reference** module implements the intended behavior.

In the original CodeV-R1 workflow, a simulation testbench applies inputs and compares outputs. A difference exposes an error. Agreement on every tested input can still leave a gap if the testbench misses a boundary value.

CodeV-R1 uses a binary correctness reward in reinforcement learning, a training process that uses scores to favor successful responses. A pass or fail alone gives little guidance about which signal went wrong. The extensions here preserve that reward and provide a separate engineering report.

## Verification workflow

Formal verification expresses a circuit property as a mathematical question. For combinational circuits, the question here is whether **any allowed input makes at least one output bit differ**.

```mermaid
flowchart TD
    A["Reference and candidate RTL"] --> B["Match ports and share input signals"]
    B --> C["Search for unequal outputs"]
    C -->|Input found| D["Simulate both designs independently"]
    D -->|Difference confirmed| E["Report the input, output bits and relevant RTL"]
    C -->|No solution| F["No mismatch in the encoded model"]
    C -->|Timeout or unsupported logic| G["Leave the result unresolved"]
    D -->|Difference unconfirmed| G
```

1. A port contract identifies both top modules, their input and output widths, and any restrictions on legal inputs.
2. The verifier connects both designs to the same inputs and compares their outputs. This comparison circuit is called a **miter**.
3. A Boolean satisfiability (SAT) solver searches for values that make the mismatch condition true. A satisfying input is a potential **counterexample** to equivalence.
4. A separate simulator applies that input to both RTL files. This checks whether the predicted difference also occurs under simulation.
5. For a confirmed mismatch, the diagnostic module identifies the affected bits and looks for the assignment that drives the output.

The diagram follows the standalone command. When integrated with CodeV-R1, the adapter also preserves independently confirmed mismatches already found by the original simulator.

## Understanding the SAT comparison

For a single output bus, the comparison can be pictured as this Verilog expression.

```verilog
assign mismatch = |(reference_magnitude ^ candidate_magnitude);
```

The exclusive OR marks differing bits. The reduction OR sets `mismatch` if any bit differs. This expression illustrates the comparison. The verifier constructs the actual circuit from the port contract.

Consider a four-bit magnitude circuit. A testbench might try zero, a positive value and a negative value. If the only error occurs at the minimum signed input, all three tests could pass. The solver instead asks whether the circuit equations and `mismatch = 1` can hold together. One confirmed example disproves equivalence.

A completed search with no solution applies only to the encoded circuit and input domain. A timeout or unsupported circuit leaves the question open. The [workflow guide](docs/workflow.md) explains each status.

## Tools and technologies

| Tool | Role in the verification flow |
|---|---|
| Python 3.10 or later | Reads the contract, runs the tools and generates reports using the standard library. |
| Verilog and SystemVerilog | Describe the reference, candidate and simulation testbenches. |
| Yosys | Converts the RTL into logic cells and builds the comparison circuit. |
| Yosys SAT solver | Searches the circuit for a legal input that makes the outputs differ. |
| Icarus Verilog | Compiles the replay bench with `iverilog` and executes it with `vvp`. |
| GTKWave | Displays recorded signal values over time. Only needed for interactive waveform viewing. |

## Repository structure

```text
.
├── codev_verify/           Verification and diagnostic modules
├── examples/
│   ├── smoke/              Standalone four-bit comparison
│   ├── trace/              Internal signals, testbench and recorded evidence
│   ├── frg1/               Historical benchmark case
│   └── absolute-value/     Historical 16-bit boundary case
├── benchmarks/             Preparation tools and recorded outcomes
├── tests/                  CPU regression tests
├── docs/
│   ├── workflow.md         Contracts, statuses and diagnostic interfaces
│   ├── evaluation.md       Experimental scope and results
│   ├── c6288-m34-retest.md Historical scale-study qualification
│   └── Project-Report.pdf  Full project report
├── README.md
├── THIRD_PARTY_NOTICES.md
└── LICENSE
```

The [module guide](codev_verify/README.md) maps each verification stage to its Python implementation. Generated runs go under `out/`, outside the tracked examples.

## Four-bit functional verification

### 1. Read the specification and reference

The [specification](examples/smoke/specification.txt) interprets `a` as a signed four-bit two’s complement number from −8 to +7. The output is an **unsigned** four-bit magnitude. The bit pattern `1000` therefore means −8 at the input and +8 at the output.

The [reference RTL](examples/smoke/reference.sv) tests the sign bit. For a negative number, it inverts the bits and adds one.

```verilog
assign magnitude = a[3] ? (~a + 4'd1) : a;
```

### 2. Inspect the candidate

The [candidate RTL](examples/smoke/faulty.sv) includes a deliberate fault. At hexadecimal `0x8`, the final assignment overrides the calculated magnitude with `0xf`, or 15.

```verilog
wire [3:0] absolute = a[3] ? (~a + 4'd1) : a;
assign magnitude = (a == 4'h8) ? 4'hf : absolute;
```

### 3. Prepare the inputs and run the verifier

The supplied [contract](examples/smoke/contract.json) names `Reference` and `Candidate` and declares both `a` and `magnitude` as four-bit ports. All 16 input patterns are legal. No editing is needed.

From the repository root, run the following command with a **new** output directory. The optional `--specification` supplies text for feedback. The reference RTL determines the expected output.

```bash
python3 -m codev_verify examples/smoke/contract.json \
  examples/smoke/reference.sv examples/smoke/faulty.sv out/smoke \
  --specification examples/smoke/specification.txt
```

### 4. Read the counterexample and replay

The expected terminal result is `FUNCTIONAL_MISMATCH`. This is the intended outcome for the faulty example. Inspect `out/smoke/verification.json` for the input and `out/smoke/sat/replay/replay.log` for the independent simulation.

```text
PAIR 0 magnitude 1000 1111
```

In sample 0, the reference produces `1000` and the candidate produces `1111`. The replay confirms the error on the actual RTL.

![Single replay with input 8, expected magnitude 8 and observed magnitude 15](examples/smoke/replay.png)

*The recorded input and reference share the same bit pattern. Only the candidate drives F in hexadecimal.*

### 5. Inspect the waveform

The simulator writes a Value Change Dump (VCD) file. Open it with the supplied GTKWave layout to display the input and both outputs together.

```bash
gtkwave out/smoke/sat/replay/replay.vcd examples/smoke/replay.gtkw
```

![GTKWave showing the three constant buses during the single-input replay](examples/smoke/replay-waveform.png)

*The signals stay constant from 0 to 1 ns because the replay applies only the failing input.*

Open `out/smoke/report.html` in a browser for the diagnosis. The [standalone guide](examples/smoke/README.md) also explains how to view the saved replay without running the tools.

## Descriptive functional feedback

The [second example](examples/trace/README.md) asks a more useful debugging question. Does the circuit compute the wrong magnitude, or does it select the wrong value after computing it?

The [candidate](examples/trace/faulty.sv) contains a smaller module, `MagnitudeCore`, that computes `nominal`. The surrounding module uses a signal named `minimum` to choose what reaches the output. Run the supplied testbench and verifier together.

```bash
python3 examples/trace/run.py out/trace
```

### Find and confirm the input

![Recorded Yosys SAT result for input 1000](examples/trace/evidence/sat-counterexample.png)

*The [solver output](examples/trace/evidence/solver-and-replay.txt) identifies one input, displayed in decimal, hexadecimal and binary.*

![Icarus replay and four directed simulation samples](examples/trace/evidence/simulation-replay.png)

*The first row confirms the solver input. The [four additional samples](examples/trace/evidence/simulation.txt) show agreement at 0, 3 and −3, followed by disagreement at −8.*

### Follow the signal path

```bash
gtkwave out/trace/trace.vcd examples/trace/evidence/trace.gtkw
```

![GTKWave at 30 ns showing minimum high and nominal equal to 8](examples/trace/evidence/internal-signal-waveform.png)

*At 30 ns the final input arrives. The internal result still matches the reference, but the candidate output changes to F.*

![Decoded waveform with expected, observed, minimum and nominal rows](examples/trace/evidence/waveform.png)

*Reading down the final interval shows that the selector changes to 1 while the unselected value is correct.*

The diagnostic points to line 10 of `examples/trace/faulty.sv`.

```verilog
assign magnitude = minimum ? 4'hf : nominal;
```

The expected and observed values differ by `1000 XOR 1111 = 0111`. Bits 2, 1 and 0 are high when they should be low. Bit 3 is correct. Inspect the selector and the value on its true branch before changing the arithmetic inside `MagnitudeCore`.

### Read the diagnostic report

![Generated report showing the affected bits, source assignment and observed branch](examples/trace/evidence/diagnostic-report.png)

*The report connects the replay to a relevant assignment. One observation cannot establish a unique root cause.*

Open `out/trace/verification/report.html` or inspect the [recorded JSON findings](examples/trace/evidence/report.json). The same facts are available as `feedback.txt` in that directory. An optional `repair-prompt.txt` combines the specification, RTL and feedback for an LLM. The workflow does not call a model, change the binary reward or establish an improvement in model training or repair.

## Verification of larger circuits

A circuit with 28 independent input bits has 2²⁸ possible inputs, or 268,435,456 combinations. Exhaustive simulation must exercise each one. SAT can use relationships among logic signals to rule out many assignments together, although difficult cases can still exceed the time limit.

**RTL hierarchy** means that modules contain instances of other modules, as in the `MagnitudeCore` example. **Flattening** replaces those instances with their internal logic so the comparison can operate on a single network. Yosys can retain scope information as metadata cells describing where the logic came from. Those cells carry design context but can block conversion to the solver’s logic representation.

The verifier checks the installed Yosys help and requests `flatten -noscopeinfo` when available to suppress those metadata cells. Older versions use `flatten` alone. The selected command is recorded in `sat/flatten-command.txt` under the verification output directory.

| Historical example | What the replay showed |
|---|---|
| [FRG1 combinational circuit](examples/frg1/README.md) | At input `0x0bbe787c` the expected output was 6 and the observed output was 2. The original simulation missed this case. |
| [16-bit absolute magnitude](examples/absolute-value/README.md) | At −32,768 the expected unsigned magnitude was `0x8000` and the candidate produced `0xfffe`. |

These guides document historical observations. The original external designs and benches require separate access under their source terms. Both four-bit examples above are self-contained.

## Experimental results

### External combinational benchmark

A benchmark family groups implementations derived from a common reference circuit. The evaluation used 81 families from the LGSynth91 and MCNC circuit collections. Independent checks established that 1,591 variants contained functional faults before the verifiers were compared. Each row below counts how many of those same faults a method detected.

| Verification method | Detected | Missed | Detection rate |
|---|---:|---:|---:|
| Original CodeV-R1 at the recorded revision | 1,554 | 37 | 97.67% |
| Original simulation with an extended allowance | 1,560 | 31 | 98.05% |
| Corrected SAT-assisted workflow | 1,591 | 0 | 100.00% |

The SAT-assisted workflow detected **37 additional faults** over the original baseline, with no previously detected faults lost. The result applies to this faulty population. In a separate set of 162 controls that agreed within the tested bounds, the corrected workflow accepted 129, left 19 inconclusive and classified 14 as unsupported.

### Historical scale study

The historical scale study reports **284/284 overall** and **77/77 with `-noscopeinfo`**.

These extended-timeout totals include one detection that was not independently reproduced. The archived standard-budget totals are **283/284** and **76/77**, respectively. The 77 cases are a subset of the 284. See the [evaluation tables](docs/evaluation.md) for the evidence basis and [per-case records](benchmarks/outcomes.csv) for the separate external comparison.

## Installation and execution

Use a Linux terminal with Python 3.10 or later. The following package commands target Ubuntu 24.04. GTKWave requires a graphical session and can be omitted on a headless machine.

```bash
sudo apt update
sudo apt install git python3 yosys iverilog
sudo apt install gtkwave
git clone https://github.com/Sai-Subrahmanya/CodeV-R1-SAT-Assisted-RTL-Verification.git
cd CodeV-R1-SAT-Assisted-RTL-Verification
```

Run all examples and tests from this directory. No additional Python packages are required. Use trusted, self-contained combinational RTL. The standalone command does not verify clocked designs.

| Task | Instructions | Output to inspect |
|---|---|---|
| Compare the four-bit designs | [Run the standalone command](#3-prepare-the-inputs-and-run-the-verifier) | `out/smoke/report.html` |
| View the single replay | [Open the replay waveform](#5-inspect-the-waveform) | `out/smoke/sat/replay/replay.vcd` |
| Trace internal signals | [Run the hierarchical example](#descriptive-functional-feedback) | `out/trace/verification/report.html` |
| Compare four samples | [Open the internal trace](#follow-the-signal-path) | `out/trace/trace.vcd` |

Each command creates its own run directory. For another run, choose a new directory and adjust the viewing paths accordingly. Both examples should print `FUNCTIONAL_MISMATCH`. For another status, consult the [status table](docs/workflow.md#tool-stages-and-outcomes).

Run the CPU regression suite with verbose output.

```bash
python3 -m unittest discover -s tests -v
```

With the tools installed, all 11 tests should pass without skips. The suite uses small local designs and checks the stored benchmark counts. It does not repeat the research campaign.

## Project report

[Read the complete project report (PDF, 47 pages)](docs/Project-Report.pdf) for the design rationale, circuit examples, experimental setup and limitations.

## References and license

- [QiMeng-CodeV-R1](https://github.com/IPRC-DIP/CodeV-R1/tree/277ac46e3b193aa238e7d9af5a150659e482c5e7) provides the original generation and verification framework.
- [ISPRAS HDL benchmarks](https://github.com/ispras/hdl-benchmarks/tree/10c3fb51d0810ce862659211862660dcc270a6af) provides the benchmark mirror described in the [preparation guide](benchmarks/README.md).

The [MIT License](LICENSE) covers project-owned source code. See [third-party notices](THIRD_PARTY_NOTICES.md) for source revisions, attribution and separate terms.

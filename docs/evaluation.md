# External combinational evaluation

The external study screened 335 public circuits in Berkeley Logic Interchange Format (BLIF) and retained 81 reference families after eligibility and related-family screening. Fourteen families used normalized published Verilog and 67 used translations from external BLIF. Independent BLIF behavior and Icarus confirmation established the fault labels. This is a population of independently admitted injected faults, with fixed source and interface limits. It is distinct from the paper's sequential evaluation.

| Configuration | Confirmed faulty implementations detected |
|---|---:|
| Pinned CodeV-R1 | 1,554 / 1,591 |
| Extended-native allowance | 1,560 / 1,591 |
| Corrected SAT-assisted workflow | 1,591 / 1,591 |

Compared with the original verifier, the corrected workflow detected 37 additional faults and missed none of the previously detected faults. The extended-native allowance is a separate comparison. Within the corrected workflow, the SAT stage supplied 159 independently confirmed counterexamples beyond its own conservative simulation stage. This internal count uses a different baseline from the 37 additional detections. A supplementary metadata-only SAT comparison reached the same fault count on the original shared base.

## Correct controls and limitations

The experiment included 162 bounded-correct controls. The pinned baseline accepted 147 and the corrected workflow accepted 129. The other corrected outcomes comprised 19 inconclusive and 14 unsupported cases. These unresolved controls were not established as functional faults. Bounded control agreement does not certify unrestricted equivalence.

The comparison measures fault-detection sensitivity on the admitted combinational population. It provides no estimate of universal RTL verification accuracy. The verification workflow supports deterministic explanation of verified discrepancies. It does not establish unique root-cause localization, successful autonomous repair or improved model learning.

The [benchmark guide](../benchmarks/README.md) lists corpus tools, source revision and full-reproduction dependencies. CPU smoke checks run on a separate example design and are not part of the historical benchmark denominator.

The [per-case outcome projection](../benchmarks/outcomes.csv) contains all 1,753 archived case rows in archive order. It retains labels and the recorded pinned, extended-native and corrected SAT statuses. Opaque family and case IDs permit paired and family-level recounts. The projection omits source names, circuit identifiers, paths, witnesses and raw tool output.

## Historical 284-fault scale study

| Evidence basis | Overall | Cases revisited with `-noscopeinfo` |
|---|---:|---:|
| Archived standard-budget results | 283/284 | 76/77 |
| Reported extended-timeout results | 284/284 | 77/77 |

The additional C6288/m34 detection was not independently reproduced. See the [scale-study result summary](c6288-m34-retest.md) for the evidence basis.

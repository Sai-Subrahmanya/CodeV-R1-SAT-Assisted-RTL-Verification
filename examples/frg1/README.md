# FRG1 SAT witness

FRG1 is a 28-input circuit from the external combinational study. The historical candidate contains a fault triggered by one input pattern. The design and testbench are external to this repository. Independent Icarus replay recorded input `0x0bbe787c`, expected output `6`, observed output `2`, and affected output `o0`. The stock and extended native simulations completed without discovering this discrepancy.

The [pinned benchmark mirror](https://github.com/ispras/hdl-benchmarks/tree/10c3fb51d0810ce862659211862660dcc270a6af) provides original benchmark sources. To replay the historical case, obtain the exact candidate and independent bench separately. Place `candidate.sv` and `test.sv` in a writable working directory. The archived candidate SHA-256 is `a30f1233a6814e5274f470b72ec9c2641928963935ffe730fd8c7205b0ba2477`.

```bash
iverilog -g2012 -s tb -o replay.vvp test.sv candidate.sv
vvp -n replay.vvp
gtkwave witness.vcd
```

The expected log line is `INDEPENDENT vector=bbe787c expected=6 observed=2`. The simulator generates `witness.vcd` in the working directory. To re-run SAT, use the separately obtained reference and candidate plus a contract that declares ordered inputs `i0` through `i27` and outputs `o0` through `o2`, all one bit wide. The tops are `RefModule` and `TopModule`. Constructing a new candidate from the BLIF alone does not reconstruct the exact historical mutation.

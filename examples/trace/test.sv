`timescale 1ns/1ps

module trace_demo;
    reg [3:0] a;
    wire [3:0] expected;
    wire [3:0] observed;

    Reference reference(.a(a), .magnitude(expected));
    Candidate dut(.a(a), .magnitude(observed));

    task sample(input [3:0] stimulus);
        begin
            a = stimulus;
            #10;
            $display("TRACE a=%h expected=%h observed=%h minimum=%b nominal=%h",
                     a, expected, observed, dut.minimum, dut.nominal);
        end
    endtask

    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, trace_demo);
        sample(4'h0);
        sample(4'h3);
        sample(4'hd);
        sample(4'h8);
        if (expected !== 4'h8 || observed !== 4'hf)
            $fatal(1, "Expected boundary mismatch");
        $finish;
    end
endmodule

module MagnitudeCore(input wire [3:0] a, output wire [3:0] magnitude);
    assign magnitude = a[3] ? (~a + 4'd1) : a;
endmodule

module Candidate(input wire [3:0] a, output wire [3:0] magnitude);
    wire minimum = (a == 4'h8);
    wire [3:0] nominal;

    MagnitudeCore core(.a(a), .magnitude(nominal));
    assign magnitude = minimum ? 4'hf : nominal;
endmodule

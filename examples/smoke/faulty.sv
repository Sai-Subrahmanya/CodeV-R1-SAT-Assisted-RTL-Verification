module Candidate(input wire [3:0] a, output wire [3:0] magnitude);
    wire [3:0] absolute = a[3] ? (~a + 4'd1) : a;
    assign magnitude = (a == 4'h8) ? 4'hf : absolute;
endmodule

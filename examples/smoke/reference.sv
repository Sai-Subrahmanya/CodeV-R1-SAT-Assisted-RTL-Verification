module Reference(input wire [3:0] a, output wire [3:0] magnitude);
    assign magnitude = a[3] ? (~a + 4'd1) : a;
endmodule

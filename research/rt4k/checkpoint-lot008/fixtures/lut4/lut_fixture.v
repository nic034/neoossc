// Synthetic truth tables for independent LUT mapping experiments.
// Each output uses x[0] as the least significant truth-table address bit.
// Synthesis may merge or restructure these functions; inspect fitted netlist.
module lut_fixture(input wire [3:0] x, output wire [3:0] y);
  assign y[0] = (16'h6996 >> x) & 1'b1;
  assign y[1] = (16'h8e2d >> x) & 1'b1;
  assign y[2] = (16'h4b17 >> x) & 1'b1;
  assign y[3] = (16'haaaa >> x) & 1'b1;
endmodule

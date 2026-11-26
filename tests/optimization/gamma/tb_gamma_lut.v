`timescale 1ns/1ps
module tb_gamma_lut;
    reg clk=0;
    reg [1:0] mode=0;
    reg [7:0] r=0,g=0,b=0;
    wire [7:0] ro,go,bo;
    wire [7:0] unused_r,unused_g,unused_b;
    integer m,i;
    always #5 clk=~clk;
    neogeo_gamma_lut dut(clk,mode,r,g,b,ro,go,bo);
    // Reference uses the exact gamma_map function of the source RTL.
    neogeo_pixel refpixel(.clk(clk),.reset_n(1'b1),.visible_i(1'b1),
      .config_i({4'b0,mode}),.R_i(r),.G_i(g),.B_i(b),
      .R_o(unused_r),.G_o(unused_g),.B_o(unused_b));
    initial begin
      for (m=0;m<4;m=m+1) begin
        for (i=0;i<256;i=i+1) begin
          @(negedge clk); mode=m; r=i; g=255-i; b=(i*17+9)&255;
          @(posedge clk); #1;
          if (ro !== refpixel.gamma_map(r,mode) ||
              go !== refpixel.gamma_map(g,mode) ||
              bo !== refpixel.gamma_map(b,mode))
            $fatal(1,"mode=%d inputs=%d,%d,%d actual=%d,%d,%d",mode,r,g,b,ro,go,bo);
        end
      end
      $display("PASS 3072 RGB channel checks against original HDL function");
      $finish;
    end
endmodule

`timescale 1ns/1ps
module tb_pixel_rom_candidate;
 reg clk=0, reset_n=0, visible=0;
 reg [5:0] cfg=0;
 reg [7:0] r=0,g=0,b=0;
 wire [7:0] ro,go,bo,rr,rg,rb;
 reg [23:0] expected;
 integer c,i;
 always #5 clk=~clk;
 neogeo_pixel refpixel(clk,reset_n,visible,cfg,r,g,b,rr,rg,rb);
 neogeo_pixel_rom_candidate dut(clk,reset_n,visible,cfg,r,g,b,ro,go,bo);
 always @(posedge clk) expected <= {rr,rg,rb};
 task check;
  input [7:0] ri,gi,bi;
  input [5:0] ci;
  input rn,vis;
  begin
   @(negedge clk);r=ri;g=gi;b=bi;cfg=ci;reset_n=rn;visible=vis;
   @(posedge clk);#1;
   if ({ro,go,bo} !== expected) $fatal(1,"cfg=%d RGB=%h exp=%h got=%h",cfg,{r,g,b},expected,{ro,go,bo});
  end
 endtask
 initial begin
  repeat(3) @(negedge clk);
  for(c=0;c<64;c=c+1) begin
   check(255,0,127,c,1,0);
   for(i=0;i<256;i=i+1) check(i,255-i,(17*i+9)&255,c,1,1);
  end
  for(i=0;i<10000;i=i+1) check($random,$random,$random,(i%13==0)?$random:cfg,(i%103!=0),(i%11!=0));
  $display("PASS RTL registered-output equivalence");$finish;
 end
endmodule

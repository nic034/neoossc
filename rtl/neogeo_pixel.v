// SPDX-License-Identifier: GPL-3.0-or-later
// Authored OSSC artistic processing; no recovered VIDEOREF algorithm.
// Combinational RGB path: no added raster latency. History is local to visible rows.
module neogeo_pixel (
 input clk, reset_n, visible_i,
 input [5:0] config_i,
 input [7:0] R_i,G_i,B_i,
 output [7:0] R_o,G_o,B_o
);
function [7:0] level_map;
 input [7:0] v; input [1:0] mode;
 reg [12:0] tmp;
 begin
  tmp=0;
  case(mode)
   1: level_map=v+((8'd255-v)>>5);
   2: begin
    tmp=(v>8'd8) ? ({5'b0,v}-13'd8)*13'd17 : 13'd0;
    level_map=(tmp>=4080) ? 8'd255 : tmp[11:4];
   end
   3: begin tmp={5'b0,v}*13'd15+13'd8;level_map=tmp[11:4];end
   default: level_map=v;
  endcase
 end
endfunction
function [7:0] knot;
 input [1:0] mode; input [4:0] index;
 begin
  case({mode,index})
   7'd32: knot=8'd0;
   7'd33: knot=8'd24;
   7'd34: knot=8'd44;
   7'd35: knot=8'd62;
   7'd36: knot=8'd79;
   7'd37: knot=8'd95;
   7'd38: knot=8'd111;
   7'd39: knot=8'd127;
   7'd40: knot=8'd142;
   7'd41: knot=8'd157;
   7'd42: knot=8'd172;
   7'd43: knot=8'd186;
   7'd44: knot=8'd200;
   7'd45: knot=8'd214;
   7'd46: knot=8'd228;
   7'd47: knot=8'd242;
   7'd48: knot=8'd255;
   7'd64: knot=8'd0;
   7'd65: knot=8'd11;
   7'd66: knot=8'd23;
   7'd67: knot=8'd37;
   7'd68: knot=8'd52;
   7'd69: knot=8'd67;
   7'd70: knot=8'd83;
   7'd71: knot=8'd99;
   7'd72: knot=8'd115;
   7'd73: knot=8'd132;
   7'd74: knot=8'd149;
   7'd75: knot=8'd166;
   7'd76: knot=8'd184;
   7'd77: knot=8'd202;
   7'd78: knot=8'd220;
   7'd79: knot=8'd238;
   7'd80: knot=8'd255;
   7'd96: knot=8'd0;
   7'd97: knot=8'd6;
   7'd98: knot=8'd15;
   7'd99: knot=8'd27;
   7'd100: knot=8'd39;
   7'd101: knot=8'd53;
   7'd102: knot=8'd68;
   7'd103: knot=8'd84;
   7'd104: knot=8'd101;
   7'd105: knot=8'd118;
   7'd106: knot=8'd136;
   7'd107: knot=8'd155;
   7'd108: knot=8'd174;
   7'd109: knot=8'd194;
   7'd110: knot=8'd214;
   7'd111: knot=8'd235;
   7'd112: knot=8'd255;
   default: knot=8'd255;
  endcase
 end
endfunction
function [7:0] gamma_map;
 input [7:0] v; input [1:0] mode;
 reg [7:0] a,b;reg [12:0] sum;
 begin
  a=knot(mode,{1'b0,v[7:4]});b=knot(mode,{1'b0,v[7:4]}+5'd1);
  sum={5'b0,a}*(13'd16-{9'b0,v[3:0]})+{5'b0,b}*{9'b0,v[3:0]}+13'd8;
  gamma_map=(mode==0 || v==255) ? v : sum[11:4];
 end
endfunction
function [7:0] soften;
 input [7:0] v,p,q;input [1:0] mode,count;
 reg [9:0] sum;
 begin
  sum=0;
  if(count==0 || mode==0)soften=v;
  else if(mode==1)begin sum=3*{2'b0,v}+{2'b0,p}+10'd2;soften=sum[9:2];end
  else if(mode==2 || count==1)begin sum={2'b0,v}+{2'b0,p}+10'd1;soften=sum[8:1];end
  else begin sum={2'b0,v}+2*{2'b0,p}+{2'b0,q}+10'd2;soften=sum[9:2];end
 end
endfunction
wire [7:0] r=gamma_map(level_map(R_i,config_i[3:2]),config_i[1:0]);
wire [7:0] g=gamma_map(level_map(G_i,config_i[3:2]),config_i[1:0]);
wire [7:0] b=gamma_map(level_map(B_i,config_i[3:2]),config_i[1:0]);
reg [7:0] rp,gp,bp,rq,gq,bq;
reg [1:0] count;
reg [5:0] config_prev;
wire [1:0] history=(!reset_n || !visible_i || config_prev!=config_i) ? 2'd0 : count;
assign R_o=soften(r,rp,rq,config_i[5:4],history);
assign G_o=soften(g,gp,gq,config_i[5:4],history);
assign B_o=soften(b,bp,bq,config_i[5:4],history);
always @(posedge clk)begin
 config_prev<=config_i;
 if(!reset_n || !visible_i)begin
  count<=0;rp<=0;gp<=0;bp<=0;rq<=0;gq<=0;bq<=0;
 end else begin
  count<=(history<2) ? history+2'd1 : 2'd2;
  rp<=r;gp<=g;bp<=b;rq<=rp;gq<=gp;bq<=bp;
 end
end
endmodule

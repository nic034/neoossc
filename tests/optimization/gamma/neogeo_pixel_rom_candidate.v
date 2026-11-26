// SPDX-License-Identifier: GPL-3.0-or-later
// Study only: replace source-select registered RGB with this registered-ROM
// output followed by combinational softening. NOT linked in production.
module neogeo_pixel_rom_candidate #(
    parameter INIT_FILE = "gamma.hex"
)(
    input clk, reset_n, visible_i,
    input [5:0] config_i,
    input [7:0] R_i, G_i, B_i,
    output [7:0] R_o, G_o, B_o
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
wire [7:0] r,g,b;
neogeo_gamma_lut #(.INIT_FILE(INIT_FILE)) roms(
 .clk(clk), .mode(config_i[1:0]),
 .r_i(level_map(R_i,config_i[3:2])),
 .g_i(level_map(G_i,config_i[3:2])),
 .b_i(level_map(B_i,config_i[3:2])), .r_o(r), .g_o(g), .b_o(b));
// Metadata follows the ROM read. History advances on the preceding sample.
reg [5:0] config_d, config_prev;
reg reset_d, visible_d;
reg [7:0] rp,gp,bp,rq,gq,bq;
reg [1:0] count;
wire [1:0] history=(!reset_d || !visible_d || config_prev!=config_d) ? 2'd0 : count;
assign R_o=soften(r,rp,rq,config_d[5:4],history);
assign G_o=soften(g,gp,gq,config_d[5:4],history);
assign B_o=soften(b,bp,bq,config_d[5:4],history);
always @(posedge clk) begin
 config_d<=config_i; reset_d<=reset_n; visible_d<=visible_i;
 config_prev<=config_d;
 if(!reset_d || !visible_d) begin
  count<=0; rp<=0;gp<=0;bp<=0;rq<=0;gq<=0;bq<=0;
 end else begin
  count<=(history<2) ? history+2'd1 : 2'd2;
  rp<=r;gp<=g;bp<=b;rq<=rp;gq<=gp;bq<=bp;
 end
end
endmodule

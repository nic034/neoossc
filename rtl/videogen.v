//
// Copyright (C) 2015-2023  Markus Hiienkari <mhiienka@niksula.hut.fi>
//
// This file is part of Open Source Scan Converter project.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

module videogen (
    input pclk,
    input [11:0] xpos,
    input [10:0] ypos,
    output reg [7:0] R_out,
    output reg [7:0] G_out,
    output reg [7:0] B_out
);

//Parameters for 720x480@59.94Hz (858px x 525lines, pclk 27MHz -> 59.94Hz)
parameter   H_SYNCLEN       =   10'd62;
parameter   H_BACKPORCH     =   10'd60;
parameter   H_ACTIVE        =   10'd720;
parameter   H_FRONTPORCH    =   10'd16;
parameter   H_TOTAL         =   10'd858;

parameter   V_SYNCLEN       =   10'd6;
parameter   V_BACKPORCH     =   10'd30;
parameter   V_ACTIVE        =   10'd480;
parameter   V_FRONTPORCH    =   10'd9;
parameter   V_TOTAL         =   10'd525;

parameter   H_OVERSCAN      =   10'd40; //at both sides
parameter   V_OVERSCAN      =   10'd16; //top and bottom
parameter   H_AREA          =   10'd640;
parameter   V_AREA          =   10'd448;
parameter   H_GRADIENT      =   10'd512;
parameter   V_GRADIENT      =   10'd256;
parameter   V_GRAYRAMP      =   10'd84;
parameter   H_BORDER        =   ((H_AREA-H_GRADIENT)>>1);
parameter   V_BORDER        =   ((V_AREA-V_GRADIENT)>>1);

// Reconstructed internal acquisition card; keep one registered RGB stage.
wire active = (xpos < H_ACTIVE) && (ypos < V_ACTIVE);
wire [2:0] bar = xpos < 12'd90 ? 3'b111 :
                 xpos < 12'd180 ? 3'b110 :
                 xpos < 12'd270 ? 3'b011 :
                 xpos < 12'd360 ? 3'b010 :
                 xpos < 12'd450 ? 3'b101 :
                 xpos < 12'd540 ? 3'b100 :
                 xpos < 12'd630 ? 3'b001 : 3'b000;
wire [11:0] grey_x = xpos - 12'd104;
wire [7:0] grey = xpos < 104 ? 8'd0 : xpos >= 614 ? 8'd255 : grey_x[8:1];
always @(posedge pclk)
begin
    if (!active)
        {R_out,G_out,B_out} <= 24'h000000;
    else if (xpos < 4 || xpos >= H_ACTIVE-4 || ypos < 4 || ypos >= V_ACTIVE-4)
        {R_out,G_out,B_out} <= 24'hffffff;
    else if (ypos < 160)
        {R_out,G_out,B_out} <= {{8{bar[2]}},{8{bar[1]}},{8{bar[0]}}};
    else if (ypos < 320)
        {R_out,G_out,B_out} <= {3{grey}};
    else if (xpos == 360 || ypos == 400)
        {R_out,G_out,B_out} <= 24'hffffff;
    else
        {R_out,G_out,B_out} <= {3{(xpos[4] ^ ypos[4]) ? 8'hc0 : 8'h20}};
end

endmodule

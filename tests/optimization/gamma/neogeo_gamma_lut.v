// SPDX-License-Identifier: GPL-3.0-or-later
// Study only. Not added to ossc.qsf. One registered read stage.
module neogeo_gamma_rom #(
    parameter INIT_FILE = "gamma.hex"
) (
    input clk,
    input [1:0] mode,
    input [7:0] sample_i,
    output reg [7:0] sample_o
);
    (* romstyle = "M9K" *) reg [7:0] rom [0:1023];
    initial $readmemh(INIT_FILE, rom);
    always @(posedge clk)
        sample_o <= rom[{mode, sample_i}];
endmodule

module neogeo_gamma_lut #(
    parameter INIT_FILE = "gamma.hex"
) (
    input clk,
    input [1:0] mode,
    input [7:0] r_i, g_i, b_i,
    output [7:0] r_o, g_o, b_o
);
    // Independent RGB addresses, one lookup per component per pixel.
    neogeo_gamma_rom #(.INIT_FILE(INIT_FILE)) r(clk, mode, r_i, r_o);
    neogeo_gamma_rom #(.INIT_FILE(INIT_FILE)) g(clk, mode, g_i, g_o);
    neogeo_gamma_rom #(.INIT_FILE(INIT_FILE)) b(clk, mode, b_i, b_o);
endmodule

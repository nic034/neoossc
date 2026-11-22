// SPDX-License-Identifier: GPL-3.0-or-later
// Behavioral counterparts of the stock Cyclone IV char_array and char_rom.
module char_array (
    input [3:0] byteena_a,
    input [31:0] data,
    input [9:0] rdaddress,
    input rdclock,
    input [7:0] wraddress,
    input wrclock, wren,
    output reg [7:0] q
);
    reg [7:0] memory [0:1023];
    reg [9:0] address;
    always @(posedge wrclock) begin
        if (wren)
            for (integer i = 0; i < 4; i = i + 1)
                if (byteena_a[i]) memory[{wraddress, 2'b00} + i] <= data[8*i +: 8];
    end
    always @(posedge rdclock) begin
        address <= rdaddress;
        q <= memory[address];
    end
endmodule

module char_rom (
    input clock,
    input [7:0] address,
    output reg [63:0] q
);
    reg [7:0] read_addr;
    reg [63:0] memory [0:255];
    string filename;
    initial begin
        if (!$value$plusargs("neoossc_osd_font=%s", filename)) $fatal(1, "Missing OSSC glyph ROM");
        $readmemh(filename, memory);
    end
    always @(posedge clock) begin
        read_addr <= address;
        q <= memory[read_addr];
    end
endmodule

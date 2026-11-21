// SPDX-License-Identifier: GPL-3.0-or-later
// The boot probe holds the debugger idle. Any attempt to use its FIFO invalidates the run.
module fifo_v2 #(
    parameter int WIDTH = 32,
    parameter int DEPTH = 2
) (
    input logic clk_i, rst_ni, testmode_i, flush_i,
    output logic full_o, empty_o, alm_full_o, alm_empty_o,
    input logic [WIDTH-1:0] data_i,
    input logic push_i,
    output logic [WIDTH-1:0] data_o,
    input logic pop_i
);
    assign full_o = 1'b0;
    assign empty_o = 1'b1;
    assign alm_full_o = 1'b0;
    assign alm_empty_o = 1'b1;
    assign data_o = '0;
    always @(posedge clk_i)
        if (rst_ni && (push_i || pop_i))
            $fatal(1, "Debug FIFO accessed during the OSSC boot probe");
endmodule

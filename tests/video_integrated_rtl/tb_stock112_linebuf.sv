// SPDX-License-Identifier: GPL-3.0-or-later
// Test original OSSC 1.12 linebuf.v against bounded TEST-ONLY altsyncram model.
// Does not qualify Intel's vendor RAM implementation or dual-clock collisions.
`timescale 1ns/1ps
module tb_stock112_linebuf;
    reg wrclock=0,rdclock=0;
    reg [23:0] data=0;
    reg [11:0] wraddress=0, rdaddress=0;
    reg wrclocken=1,rdclocken=1,wren=0;
    wire [23:0] q;
    linebuf dut (
        .data(data), .rdaddress(rdaddress), .rdclock(rdclock),
        .rdclocken(rdclocken), .wraddress(wraddress),
        .wrclock(wrclock), .wrclocken(wrclocken), .wren(wren), .q(q)
    );

    task step;
        begin
            #5;wrclock=1;rdclock=1;
            #1;wrclock=0;rdclock=0;
            #4;
        end
    endtask

    initial begin
        // Write two independent pixels into stock 4096x24 dual port wrapper.
        wraddress=3; data=24'h112233; wren=1; rdaddress=0;step();
        wraddress=4; data=24'haabbcc;step();
        wren=0;
        // Original RAM has a CLOCK1 registered read address and output:
        // two clocks are needed before a newly selected address appears.
        rdaddress=3;step();
        step();
        if (q !== 24'h112233)
            $fatal(1,"Stock linebuf port B failed read address 3: %h",q);
        rdaddress=4;step();step();
        if (q !== 24'haabbcc)
            $fatal(1,"Stock linebuf port B failed read address 4: %h",q);
        // Clock gating must retain data and registered output.
        rdclocken=0; rdaddress=3;step();
        if (q !== 24'haabbcc)
            $fatal(1,"Clock-disabled linebuf changed q: %h",q);
        rdclocken=1;step();step();
        if (q !== 24'h112233)
            $fatal(1,"Linebuf did not resume after clock gate: %h",q);
        // Write disabled must not overwrite previously captured words.
        wren=0; wraddress=3;data=24'hffffff;step();
        rdaddress=3;step();step();
        if (q !== 24'h112233)
            $fatal(1,"Write enable was ignored by linebuf: %h",q);
        $display("STOCK112_LINEBUF_TEST_MODEL_PASS; original wrapper & bounded RAM model; NOT_QUALIFIED");
        $finish;
    end
endmodule

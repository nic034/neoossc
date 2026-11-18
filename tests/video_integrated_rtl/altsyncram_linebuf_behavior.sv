// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY, behaviorally constrained Cyclone-IV altsyncram model.
// This is NOT Intel's vendor simulation library, and is not device sign-off.
// It accepts the *exact* parameters used by stock 1.12 rtl/linebuf.v.
// Registered address B and output B each use CLOCK1. Read/write collisions,
// PLL transfer, metastability and FPGA routing are not qualified.
// Use Intel's original altera_mf simulation library for final validation.

module altsyncram #(
    parameter address_aclr_b="NONE",
    parameter address_reg_b="CLOCK1",
    parameter clock_enable_input_a="NORMAL",
    parameter clock_enable_input_b="NORMAL",
    parameter clock_enable_output_b="NORMAL",
    parameter intended_device_family="Cyclone IV E",
    parameter lpm_type="altsyncram",
    parameter numwords_a=4096, numwords_b=4096,
    parameter operation_mode="DUAL_PORT",
    parameter outdata_aclr_b="NONE",
    parameter outdata_reg_b="CLOCK1",
    parameter power_up_uninitialized="FALSE",
    parameter widthad_a=12, widthad_b=12,
    parameter width_a=24, width_b=24,
    parameter width_byteena_a=1
) (
    input wire [widthad_a-1:0] address_a,
    input wire [widthad_b-1:0] address_b,
    input wire clock0, clock1,
    input wire clocken0, clocken1, clocken2, clocken3,
    input wire [width_a-1:0] data_a,
    input wire [width_b-1:0] data_b,
    input wire wren_a, wren_b,
    input wire aclr0, aclr1,
    input wire addressstall_a, addressstall_b,
    input wire byteena_a, byteena_b,
    input wire rden_a, rden_b,
    output wire [width_a-1:0] q_a,
    output reg [width_b-1:0] q_b,
    output wire [2:0] eccstatus
);
    reg [23:0] words[0:4095];
    reg [11:0] addr_b_reg;
    integer i;

    initial begin
        if (width_a!=24 || width_b!=24 || widthad_a!=12 ||
            widthad_b!=12 || numwords_a!=4096 || numwords_b!=4096 ||
            operation_mode!="DUAL_PORT" ||
            address_reg_b!="CLOCK1" || outdata_reg_b!="CLOCK1" ||
            clock_enable_input_a!="NORMAL" || clock_enable_input_b!="NORMAL" ||
            clock_enable_output_b!="NORMAL" || width_byteena_a!=1 ||
            power_up_uninitialized!="FALSE") begin
            $fatal(1,"Unsupported ALTSYNCRAM mode: only pinned v1.12 4096x24 linebuf");
        end
        for(i=0;i<4096;i=i+1) words[i]=24'd0;
        addr_b_reg=0;
        q_b=24'd0;
    end

    assign q_a=24'd0; // Port A read is not connected by original linebuf.v
    assign eccstatus=3'd0; // ECC unused in original linebuf.v

    always @(posedge clock0) begin
        if (aclr0 || addressstall_a || wren_b || !byteena_a)
            $fatal(1,"Unsupported write-side ALTSYNCRAM control");
        if (clocken0 && wren_a)
            words[address_a]<=data_a;
    end

    always @(posedge clock1) begin
        if (aclr1 || addressstall_b)
            $fatal(1,"Unsupported read-side ALTSYNCRAM control");
        if (clocken1 && rden_b) begin
            addr_b_reg<=address_b;
            q_b<=words[addr_b_reg];
        end
    end
endmodule

// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY, behaviorally constrained Cyclone-IV altsyncram model.
// This is NOT Intel's vendor simulation library, and is not device sign-off.
// Supports the stock line buffer and the 1.22 shadow-mask and palette arrays.
// Read/write collisions,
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
    parameter rdcontrol_reg_b="CLOCK0",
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
    reg [width_a-1:0] words[0:numwords_a-1];
    reg [widthad_b-1:0] addr_b_reg;
    integer i;
    localparam LINEBUF = width_a == 24 && widthad_a == 12 && numwords_a == 4096 &&
                         outdata_reg_b == "CLOCK1" && clock_enable_input_a == "NORMAL" &&
                         clock_enable_input_b == "NORMAL" && clock_enable_output_b == "NORMAL";
    localparam SC_ARRAY = widthad_a == 8 && numwords_a == 256 &&
                          clock_enable_input_a == "BYPASS" && clock_enable_input_b == "BYPASS" &&
                          clock_enable_output_b == "BYPASS" &&
                          ((width_a == 11 && outdata_reg_b == "CLOCK1") ||
                           (width_a == 32 && outdata_reg_b == "UNREGISTERED" &&
                            rdcontrol_reg_b == "CLOCK1"));

    initial begin
        if (!(LINEBUF || SC_ARRAY) || width_b != width_a ||
            widthad_b != widthad_a || numwords_b != numwords_a ||
            operation_mode!="DUAL_PORT" ||
            address_reg_b!="CLOCK1" || width_byteena_a!=1 ||
            power_up_uninitialized!="FALSE") begin
            $fatal(1,"Unsupported ALTSYNCRAM configuration");
        end
        for(i=0;i<numwords_a;i=i+1) words[i]='0;
        addr_b_reg=0;
        q_b='0;
    end

    assign q_a='0; // Port A read is unused in the stock wrappers.
    assign eccstatus=3'd0; // ECC unused in original linebuf.v

    always @(posedge clock0) begin
        if (aclr0 || addressstall_a || wren_b || !byteena_a)
            $fatal(1,"Unsupported write-side ALTSYNCRAM control");
        if ((SC_ARRAY || clocken0) && wren_a)
            words[address_a]<=data_a;
    end

    always @(posedge clock1) begin
        if (aclr1 || addressstall_b)
            $fatal(1,"Unsupported read-side ALTSYNCRAM control");
        if ((SC_ARRAY || clocken1) && rden_b) begin
            addr_b_reg<=address_b;
            q_b<=words[outdata_reg_b == "UNREGISTERED" ? address_b : addr_b_reg];
        end
    end
endmodule

// SPDX-License-Identifier: GPL-3.0-or-later
// Test-only subset used by the two production OSSC multiplier wrappers.
// Intel UG-01063 / 683490, table 8: narrowed products retain MSBs.
module lpm_mult #(
 parameter lpm_widtha=8, lpm_widthb=5, lpm_widthp=9,
 parameter lpm_pipeline=1,
 parameter lpm_representation="UNSIGNED", lpm_type="LPM_MULT", lpm_hint=""
)(input clock, input [lpm_widtha-1:0] dataa,
 input [lpm_widthb-1:0] datab, input aclr, clken, sclr, sum,
 output reg [lpm_widthp-1:0] result);
 wire [lpm_widtha+lpm_widthb-1:0] product = dataa * datab;
 initial begin
  if (lpm_pipeline != 1 || lpm_representation != "UNSIGNED" ||
      lpm_widthp > lpm_widtha+lpm_widthb) $fatal(1,"unsupported LPM model");
 end
 always @(posedge clock) begin
  if (aclr || sclr || !clken || sum) $fatal(1,"unsupported LPM controls");
  result <= product[lpm_widtha+lpm_widthb-1 -: lpm_widthp];
 end
endmodule

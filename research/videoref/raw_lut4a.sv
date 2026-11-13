// SPDX-License-Identifier: GPL-3.0-or-later
// Reconstructed RAW LUT TABLES ONLY. Port polarity and video role unknown.
// Research only: excluded from ossc.qsf. See evidence.json.
module videoref_raw_ce_lut4a(input a,b,c,ta, output y);
 localparam [15:0] MASK = 16'hf5f4;
 assign y = MASK[{ta,c,b,a}];
endmodule
module videoref_raw_pro_lut4a(input a,b,c,ta, output y);
 localparam [15:0] MASK = 16'hff6a;
 assign y = MASK[{ta,c,b,a}];
endmodule

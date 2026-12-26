//
// Copyright (C) 2022-2023 Markus Hiienkari <mhiienka@niksula.hut.fi>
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

module tvp7002_frontend (
    input PCLK_i,
    input CLK_MEAS_i,
    input reset_n,
    input [7:0] R_i,
    input [7:0] G_i,
    input [7:0] B_i,
    input HS_i,
    input VS_i,
    input HSYNC_i,
    input VSYNC_i,
    input DE_i,
    input FID_i,
    input sogref_update_i,
    input vsync_i_type,
    input [31:0] hv_in_config,
    input [31:0] hv_in_config2,
    input [31:0] hv_in_config3,
    input [31:0] misc_config,
    output [7:0] R_o,
    output [7:0] G_o,
    output [7:0] B_o,
    output HSYNC_o,
    output VSYNC_o,
    output DE_o,
    output FID_o,
    output interlace_flag,
    output datavalid_o,
    output [10:0] xpos_o,
    output [10:0] ypos_o,
    output [10:0] vtotal,
    output reg frame_change,
    output reg sof_scaler,
    output [19:0] pcnt_field,
    output [7:0] hsync_width,
    output reg sync_active,
    output [31:0] rgb_meter_o,
    output wide_sync_locked,
    output wide_sync_recovered
);

localparam FID_EVEN = 1'b0;
localparam FID_ODD = 1'b1;

localparam VSYNC_SEPARATED = 1'b0;
localparam VSYNC_RAW = 1'b1;

localparam PP_PL_START      = 1;
localparam PP_DE_POS_START  = PP_PL_START;
localparam PP_DE_POS_LENGTH = 1;
localparam PP_DE_POS_END    = PP_DE_POS_START + PP_DE_POS_LENGTH;
// Preserve the original three capture delay cycles (RGB + timing).
localparam PP_PL_END        = PP_DE_POS_END + 3;

reg [11:0] h_cnt, h_cnt_sogref;
reg [10:0] v_cnt;
reg [10:0] vmax_cnt;
reg HS_i_prev, VS_i_np_prev;
reg HSYNC_i_np_prev, VSYNC_i_np_prev;
reg [1:0] fid_next_ctr;
reg fid_next;
reg [3:0] h_ctr;

reg [7:0] R_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg [7:0] G_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg [7:0] B_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg HSYNC_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg VSYNC_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg FID_pp[PP_PL_START:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg DE_pp[PP_DE_POS_END:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg datavalid_pp[PP_DE_POS_END:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg [10:0] xpos_pp[PP_DE_POS_END:PP_PL_END] /* synthesis ramstyle = "logic" */;
reg [10:0] ypos_pp[PP_DE_POS_END:PP_PL_END] /* synthesis ramstyle = "logic" */;

// Measurement registers
reg [20:0] pcnt_frame_ctr;
reg [17:0] syncpol_det_ctr, hsync_hpol_ctr, vsync_hpol_ctr;
reg [2:0] sync_inactive_ctr;
reg [11:0] pcnt_line, pcnt_line_ctr, meas_h_cnt, meas_h_cnt_sogref;
reg [7:0] hs_ctr;
reg pcnt_line_stored;
reg [10:0] meas_v_cnt;
reg meas_hl_det, meas_fid;
reg hsync_i_pol, vsync_i_pol;
reg meas_interlaced;
reg [10:0] meas_vtotal;
reg [19:0] meas_field_ticks;
reg [7:0] meas_hsync_width;

wire [11:0] H_TOTAL = hv_in_config[11:0];
wire [11:0] H_ACTIVE = hv_in_config[23:12];
wire [7:0] H_SYNCLEN = hv_in_config[31:24];
wire [8:0] H_BACKPORCH = hv_in_config2[8:0];

wire [10:0] V_ACTIVE = hv_in_config2[30:20];
wire [3:0] V_SYNCLEN = hv_in_config3[3:0];
wire [8:0] V_BACKPORCH = hv_in_config3[12:4];

wire [11:0] h_cnt_ref = (vsync_i_type == VSYNC_SEPARATED) ? h_cnt_sogref : h_cnt;
wire [11:0] even_min_thold = (H_TOTAL / 12'd4);
wire [11:0] even_max_thold = (H_TOTAL / 12'd2) + (H_TOTAL / 12'd4);

wire [11:0] meas_h_cnt_ref = (vsync_i_type == VSYNC_SEPARATED) ? meas_h_cnt_sogref : meas_h_cnt;
wire [11:0] meas_even_min_thold = (pcnt_line / 12'd4);
wire [11:0] meas_even_max_thold = (pcnt_line / 12'd2) + (pcnt_line / 12'd4);
wire meas_vblank_region = (pcnt_frame_ctr < 8*pcnt_line) | (pcnt_frame_ctr > (({1'b0, meas_field_ticks}<<meas_interlaced) - 4*pcnt_line)) |
                          (meas_interlaced & (pcnt_frame_ctr < (meas_field_ticks+8*pcnt_line)) & (pcnt_frame_ctr > (meas_field_ticks - 4*pcnt_line)));
wire [11:0] glitch_filt_thold = meas_vblank_region ? (pcnt_line/4) : (pcnt_line/8);

// TODO: calculate H/V polarity independently
wire VS_i_np = (VS_i ^ ~vsync_i_pol);
wire VSYNC_i_np = (VSYNC_i ^ ~vsync_i_pol);
wire HSYNC_i_np = (HSYNC_i ^ ~hsync_i_pol);

// Sample skip for low-res optimized modes
wire [3:0] H_SKIP = hv_in_config3[27:24];
wire [3:0] H_SAMPLE_SEL = hv_in_config3[31:28];

// SOF position for scaler
wire [10:0] V_SOF_LINE = hv_in_config3[23:13];

wire meas_h_edge = HSYNC_i_np_prev && !HSYNC_i_np;
wire meas_v_edge = VSYNC_i_np_prev && !VSYNC_i_np;
wire [19:0] wide_field_ticks;
wire [7:0] wide_hsync_width;
wire wide_sync_enable = misc_config[31];
// Software selects a family. Ordinary PAL must never enable AES recovery
// based on its line count alone. These controls are synchronous to clk27.
wire wide_pal = misc_config[30];
wire slow_lock = misc_config[29];

neogeo_wide_sync wide_sync (
    .clk(CLK_MEAS_i), .reset_n(reset_n), .enable(wide_sync_enable), .pal(wide_pal), .slow(slow_lock),
    .h_edge(meas_h_edge), .h_level(HSYNC_i_np), .v_edge(meas_v_edge), .v_level(VSYNC_i_np),
    .locked(wide_sync_locked), .recovered(wide_sync_recovered),
    .field_ticks(wide_field_ticks), .h_width(wide_hsync_width)
);

// Keep stock mode detection running. Qualify 264p/312p from real H and V cadence
// even if the stock half-line detector miscounts a noisy field.
assign vtotal = wide_sync_locked ? (wide_pal ? 11'd312 : 11'd264) : meas_vtotal;
assign interlace_flag = !wide_sync_locked && meas_interlaced;
assign pcnt_field = wide_sync_locked ? wide_field_ticks : meas_field_ticks;
assign hsync_width = wide_sync_locked ? wide_hsync_width : meas_hsync_width;

(* altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
reg wide_cap_meta, wide_cap_sync;
(* altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
reg pal_cap_meta, pal_cap_sync;
wire [8:0] cap_last_line = pal_cap_sync ? 9'd311 : 9'd263;
reg cap_replaced_h;
reg cap_replace_line;
reg cap_line_late;
reg [8:0] cap_field_lines;
reg cap_aes_last, cap_aes_past, cap_pal_last, cap_pal_past;
reg cap_last_quarter;
reg [1:0] wide_align_ctr;
reg wide_frame_started, wide_frame_due, wide_v_pending;
wire wide_cap = wide_cap_sync && (H_TOTAL >= 12'd256) && (H_TOTAL < 12'd2048);
wire capture_interlaced = !wide_cap && meas_interlaced;
wire wide_separated = wide_cap && (vsync_i_type == VSYNC_SEPARATED);
wire [11:0] cap_early = H_TOTAL - (H_TOTAL >> 4) - 12'd1;
wire cap_h_raw = HS_i_prev && !HS_i;
// Register the late-line qualification before the H/V edge decision. A real
// sync normally arrives near the full line period, well past this 15/16-line
// threshold. The one-pixel conservative delay breaks the long h_cnt-to-FID
// path at the maximum TVP pixel clock.
wire cap_h_real = cap_h_raw && (!wide_cap || cap_line_late);
// One missing H edge can be bridged at the programmed sample period. Give
// a late real H edge four output samples to arrive, and never free-run.
wire cap_h_replace = wide_cap && !cap_replaced_h && !cap_h_real &&
                     cap_replace_line && (h_ctr == H_SKIP);
wire cap_h_edge = cap_h_real || cap_h_replace;
wire cap_v_aes_ready = cap_aes_past || (cap_aes_last && cap_line_late);
wire cap_v_pal_ready = cap_pal_past || (cap_pal_last && cap_line_late);
wire cap_v_edge = VS_i_np_prev && !VS_i_np &&
                  (!wide_cap || (pal_cap_sync ? cap_v_pal_ready : cap_v_aes_ready));
wire cap_frame_begin = wide_separated
                     ? (wide_frame_started ? wide_frame_due && wide_v_pending : wide_align_ctr == 2'h1)
                     : fid_next_ctr == 2'h1;
wire cap_fid = wide_separated ? FID_ODD : fid_next;

always @(posedge PCLK_i or negedge reset_n) begin
    if (!reset_n) begin
        pal_cap_meta <= 1'b0;
        pal_cap_sync <= 1'b0;
        wide_cap_meta <= 1'b0;
        wide_cap_sync <= 1'b0;
        cap_replaced_h <= 1'b0;
        cap_replace_line <= 1'b0;
        cap_line_late <= 1'b0;
        cap_field_lines <= 9'h1ff;
        cap_aes_last <= 1'b0;
        cap_aes_past <= 1'b1;
        cap_pal_last <= 1'b0;
        cap_pal_past <= 1'b1;
        cap_last_quarter <= 1'b0;
        wide_align_ctr <= 0;
    end else begin
        pal_cap_meta <= wide_pal;
        pal_cap_sync <= pal_cap_meta;
        wide_cap_meta <= wide_sync_locked;
        wide_cap_sync <= wide_cap_meta;
        cap_last_quarter <= !cap_h_edge && (h_cnt >= even_max_thold);

        if (!wide_cap || cap_h_edge)
            cap_line_late <= 1'b0;
        else if (h_cnt >= cap_early)
            cap_line_late <= 1'b1;

        if (!wide_cap || cap_h_real)
            cap_replaced_h <= 1'b0;
        else if (cap_h_replace)
            cap_replaced_h <= 1'b1;

        // Classify H_TOTAL+3 while advancing into that sample instead of
        // placing a full-width comparison in the edge-to-counter reset path.
        if (cap_h_edge)
            cap_replace_line <= 1'b0;
        else if (h_ctr == H_SKIP)
            cap_replace_line <= h_cnt == H_TOTAL + 12'd2;

        // Classify both thresholds when H increments the line count. V can
        // then make its same-cycle decision without a wide counter comparator.
        if (cap_v_edge) begin
            cap_field_lines <= 0;
            cap_aes_last <= 1'b0;
            cap_aes_past <= 1'b0;
            cap_pal_last <= 1'b0;
            cap_pal_past <= 1'b0;
        end else if (cap_h_edge) begin
            if (cap_field_lines != 9'h1ff)
                cap_field_lines <= cap_field_lines + 1'b1;
            cap_aes_last <= cap_field_lines == 9'd262;
            cap_aes_past <= cap_aes_past || cap_aes_last;
            cap_pal_last <= cap_field_lines == 9'd310;
            cap_pal_past <= cap_pal_past || cap_pal_last;
        end

        // Keep the first prospective boundary through the lock transition.
        // V in the last quarter line belongs to the upcoming H.
        if (cap_v_edge)
            wide_align_ctr <= (cap_last_quarter && !cap_h_edge) ? 2'h2 : 2'h1;
        else if (cap_h_edge && wide_align_ctr != 0)
            wide_align_ctr <= wide_align_ctr - 1'b1;
    end
end

// A real V mark arms the next frame. Holding that mark until the selected H boundary
// keeps the output phase when V jitters across the input line boundary.
always @(posedge PCLK_i or negedge reset_n) begin
    if (!reset_n) begin
        wide_frame_started <= 1'b0;
        wide_frame_due <= 1'b0;
        wide_v_pending <= 1'b0;
    end else if (!wide_separated) begin
        wide_frame_started <= 1'b0;
        wide_frame_due <= 1'b0;
        wide_v_pending <= 1'b0;
    end else if (cap_h_edge && cap_frame_begin) begin
        wide_frame_started <= 1'b1;
        wide_frame_due <= 1'b0;
        wide_v_pending <= 1'b0;
    end else begin
        if (cap_v_edge)
            wide_v_pending <= 1'b1;
        // v_cnt starts at 1 on each captured frame. Arm the final boundary one H in advance.
        if (cap_h_edge && wide_frame_started && (v_cnt == {2'b0, cap_last_line}))
            wide_frame_due <= 1'b1;
    end
end

// Pipeline stage 1
always @(posedge PCLK_i) begin
    R_pp[1] <= R_i;
    G_pp[1] <= G_i;
    B_pp[1] <= B_i;

    HS_i_prev <= HS_i;
    VS_i_np_prev <= VS_i_np;

    if (cap_h_edge) begin
        h_cnt <= 0;
        h_ctr <= 0;
        HSYNC_pp[1] <= 1'b0;

        if (fid_next_ctr > 0)
            fid_next_ctr <= fid_next_ctr - 1'b1;

        if (cap_frame_begin) begin
            // regenerated output timings start lagging by one scanline due to vsync detection,
            // compensate by starting v_cnt from 1 (effectively reduces V_SYNCLEN by 1)
            v_cnt <= 1;
            if (~(capture_interlaced & (fid_next == FID_EVEN))) begin
                vmax_cnt <= 0;
                //vtotal <= vmax_cnt + 1'b1;
                frame_change <= 1'b1;
            end else begin
                vmax_cnt <= vmax_cnt + 1'b1;
            end
        end else begin
            v_cnt <= v_cnt + 1'b1;
            vmax_cnt <= vmax_cnt + 1'b1;
            frame_change <= 1'b0;
        end

        sof_scaler <= (vmax_cnt == V_SOF_LINE);
    end else begin
        if (h_ctr == H_SKIP) begin
            h_cnt <= h_cnt + 1'b1;
            h_ctr <= 0;
            if (h_cnt == H_SYNCLEN-1)
                HSYNC_pp[1] <= 1'b1;
        end else begin
            h_ctr <= h_ctr + 1'b1;
        end
    end

    // vsync leading edge processing per quadrant
    if (cap_v_edge) begin
        if (wide_separated || cap_h_edge || (h_cnt_ref < even_min_thold)) begin
            fid_next <= FID_ODD;
            fid_next_ctr <= 2'h1;
        end else if ((h_cnt_ref > even_max_thold) | ~capture_interlaced) begin
            fid_next <= FID_ODD;
            fid_next_ctr <= 2'h2;
        end else begin
            fid_next <= FID_EVEN;
            fid_next_ctr <= 2'h2;
        end
    end

    // record starting position of csync leading edge for later FID detection
    if (sogref_update_i) begin
        h_cnt_sogref <= (h_cnt > even_max_thold) ? 0 : h_cnt;
    end

    if (((cap_fid == FID_ODD) & cap_h_edge) | ((cap_fid == FID_EVEN) & (h_cnt == (H_TOTAL/2)-1'b1))) begin
        if (cap_frame_begin) begin
            VSYNC_pp[1] <= 1'b0;
            FID_pp[1] <= cap_fid;
            //interlace_flag <= FID_pp[1] ^ fid_next;
        end else begin
            if (v_cnt == V_SYNCLEN-1)
                VSYNC_pp[1] <= 1'b1;
        end
    end
end

// Pipeline stage 2
always @(posedge PCLK_i) begin
    {R_pp[2], G_pp[2], B_pp[2]} <= {R_pp[1], G_pp[1], B_pp[1]};
    HSYNC_pp[2] <= HSYNC_pp[1];
    VSYNC_pp[2] <= VSYNC_pp[1];
    FID_pp[2] <= FID_pp[1];
    DE_pp[2] <= (h_cnt >= H_SYNCLEN+H_BACKPORCH) & (h_cnt < H_SYNCLEN+H_BACKPORCH+H_ACTIVE) & (v_cnt >= V_SYNCLEN+V_BACKPORCH) & (v_cnt < V_SYNCLEN+V_BACKPORCH+V_ACTIVE);
    datavalid_pp[2] <= (h_ctr == H_SAMPLE_SEL);
    xpos_pp[2] <= (h_cnt-H_SYNCLEN-H_BACKPORCH);
    ypos_pp[2] <= (v_cnt-V_SYNCLEN-V_BACKPORCH);
end

/* The second stage aligns raw ADC samples with active-area/sample-valid flags. */
reg meter_vs_prev;
always @(posedge PCLK_i or negedge reset_n)
    if (!reset_n) meter_vs_prev <= 1'b1;
    else meter_vs_prev <= VSYNC_pp[2];
neogeo_rgb_meter rgb_meter (
    .cap_clk(PCLK_i), .cpu_clk(CLK_MEAS_i), .reset_n(reset_n),
    .sample_valid(DE_pp[2] && datavalid_pp[2]),
    .frame_start(meter_vs_prev && !VSYNC_pp[2]),
    .r(R_pp[2]), .g(G_pp[2]), .b(B_pp[2]),
    .sync_cpu(sync_active), .result(rgb_meter_o)
);

// Fixed capture delay: identical to the former Reverse LPF bypass.
integer pp_idx;
always @(posedge PCLK_i) begin
    for(pp_idx = PP_DE_POS_END+1; pp_idx <= PP_PL_END; pp_idx = pp_idx+1) begin
        R_pp[pp_idx] <= R_pp[pp_idx-1];
        G_pp[pp_idx] <= G_pp[pp_idx-1];
        B_pp[pp_idx] <= B_pp[pp_idx-1];
        HSYNC_pp[pp_idx] <= HSYNC_pp[pp_idx-1];
        VSYNC_pp[pp_idx] <= VSYNC_pp[pp_idx-1];
        FID_pp[pp_idx] <= FID_pp[pp_idx-1];
        DE_pp[pp_idx] <= DE_pp[pp_idx-1];
        datavalid_pp[pp_idx] <= datavalid_pp[pp_idx-1];
        xpos_pp[pp_idx] <= xpos_pp[pp_idx-1];
        ypos_pp[pp_idx] <= ypos_pp[pp_idx-1];
    end

end

// Retain the component interface and address map, not the decoder.

// Output
assign R_o = R_pp[PP_PL_END];
assign G_o = G_pp[PP_PL_END];
assign B_o = B_pp[PP_PL_END];
assign HSYNC_o = HSYNC_pp[PP_PL_END];
assign VSYNC_o = VSYNC_pp[PP_PL_END];
assign FID_o = FID_pp[PP_PL_END];
assign DE_o = DE_pp[PP_PL_END];
assign datavalid_o = datavalid_pp[PP_PL_END];
assign xpos_o = xpos_pp[PP_PL_END];
assign ypos_o = ypos_pp[PP_PL_END];


// Calculate horizontal and vertical counts
always @(posedge CLK_MEAS_i) begin
    if (meas_v_edge & (~meas_interlaced | (meas_fid == FID_EVEN))) begin
        pcnt_frame_ctr <= 1;
        pcnt_line_stored <= 1'b0;
        if (sync_active & (pcnt_frame_ctr != '1))
            meas_field_ticks <= meas_interlaced ? pcnt_frame_ctr[20:1] : pcnt_frame_ctr[19:0];
    end else if (pcnt_frame_ctr < '1) begin
        pcnt_frame_ctr <= pcnt_frame_ctr + 1'b1;
    end else begin
        meas_field_ticks <= 0;
    end

    if (meas_h_edge) begin
        pcnt_line_ctr <= 1;
        hs_ctr <= 1;

        // store count 1ms after vsync
        if (~pcnt_line_stored & (pcnt_frame_ctr > 21'd27000)) begin
            pcnt_line <= pcnt_line_ctr;
            meas_hsync_width <= hs_ctr;
            pcnt_line_stored <= 1'b1;
        end
    end else begin
        pcnt_line_ctr <= pcnt_line_ctr + 1'b1;
        if (~HSYNC_i_np)
            hs_ctr <= hs_ctr + 1'b1;
    end

    HSYNC_i_np_prev <= HSYNC_i_np;
    VSYNC_i_np_prev <= VSYNC_i_np;
end

// Detect sync polarities and activity during ~10ms interval
always @(posedge CLK_MEAS_i) begin
    if (syncpol_det_ctr == 0) begin
        hsync_i_pol <= (hsync_hpol_ctr > 18'h1ffff);
        vsync_i_pol <= (vsync_hpol_ctr > 18'h1ffff);

        hsync_hpol_ctr <= 0;
        vsync_hpol_ctr <= 0;

        if ((vsync_hpol_ctr == '0) | (vsync_hpol_ctr == '1)) begin
            // If vsync has been stale for ~100ms, clear activity flag
            if (sync_inactive_ctr == '1)
                sync_active <= 1'b0;
            else
                sync_inactive_ctr <= sync_inactive_ctr + 1'b1;
        end else begin
            sync_inactive_ctr <= 0;
            sync_active <= 1'b1;
        end
    end else begin
        if (HSYNC_i)
            hsync_hpol_ctr <= hsync_hpol_ctr + 1'b1;
        if (VSYNC_i)
            vsync_hpol_ctr <= vsync_hpol_ctr + 1'b1;
    end

    syncpol_det_ctr <= syncpol_det_ctr + 1'b1;
end

// Detect interlace and line count
always @(posedge CLK_MEAS_i) begin
    if (meas_h_edge & (meas_h_cnt > glitch_filt_thold)) begin
        // detect half-line equalization pulses
        if ((meas_h_cnt > ((pcnt_line/2) - (pcnt_line/4))) && (meas_h_cnt < ((pcnt_line/2) + (pcnt_line/4)))) begin
            /*if (meas_hl_det) begin
                meas_hl_det <= 1'b0;
                meas_h_cnt <= 0;
                meas_v_cnt <= meas_v_cnt + 1'b1;
            end else begin*/
                meas_hl_det <= 1'b1;
                meas_h_cnt <= meas_h_cnt + 1'b1;
            //end
        end else begin
            meas_hl_det <= 1'b0;
            meas_h_cnt <= 0;
            meas_v_cnt <= meas_v_cnt + 1'b1;
        end
        meas_h_cnt_sogref <= meas_h_cnt;
    end else if (meas_vblank_region & (meas_h_cnt >= pcnt_line+4)) begin
        // hsync may be missing or irregular during vblank, force line change detect if pcnt_line is exceeded
        meas_hl_det <= 1'b0;
        meas_h_cnt <= 0;
        meas_v_cnt <= meas_v_cnt + 1'b1;
    end else begin
        meas_h_cnt <= meas_h_cnt + 1'b1;
    end

    if (meas_v_edge) begin
        if ((meas_h_cnt_ref < meas_even_min_thold) | (meas_h_cnt_ref > meas_even_max_thold)) begin
            meas_fid <= FID_ODD;
            meas_interlaced <= (meas_fid == FID_EVEN);

            if (vsync_i_type == VSYNC_RAW) begin
                // vsync leading edge may occur at hsync edge or either side of it
                if (meas_h_edge | (meas_h_cnt >= pcnt_line)) begin
                    meas_v_cnt <= 1;
                    meas_vtotal <= meas_v_cnt;
                end else if (meas_h_cnt < meas_even_min_thold) begin
                    meas_v_cnt <= 1;
                    meas_vtotal <= meas_v_cnt - 1'b1;
                end else begin
                    meas_v_cnt <= 0;
                    meas_vtotal <= meas_v_cnt;
                end
            end else begin
                meas_v_cnt <= 0;
                meas_vtotal <= meas_v_cnt;
            end
        end else begin
            meas_fid <= FID_EVEN;
            meas_interlaced <= (meas_fid == FID_ODD);
            if (meas_fid == FID_EVEN) begin
                meas_v_cnt <= 0;
                meas_vtotal <= meas_v_cnt;
            end
        end
    end
end

endmodule

// Wide tolerance at the fixed 27 MHz measurement clock. The line period
// filter works on qualified real edges and is independent of the ADC pixel
// clock. Vertical lock counts real, qualified periods with recent H.
module neogeo_wide_sync (
    input clk, reset_n, enable, pal, slow, h_edge, h_level, v_edge,
    input v_level,
    output reg locked,
    output recovered,
    output reg [19:0] field_ticks,
    output reg [7:0] h_width
);
    // Neo Geo 384 x 264 range, with allowance for source crystal variation.
    localparam [11:0] MIN_LINE = 12'd1620;
    localparam [11:0] MAX_LINE = 12'd1810;
    localparam [7:0] MIN_V_LOW = 8'd128;

    reg [11:0] h_age;
    reg [14:0] since_good_h;
    reg [7:0] h_low, v_low;
    reg [2:0] h_train;
    reg [19:0] line_q8;
    reg [19:0] v_age;
    reg v_anchor, field_fault;
    reg [2:0] good_periods;
    reg last_pal, last_slow;
    reg [5:0] recovery_frames;

    wire [11:0] line_period = line_q8[19:8];
    wire [11:0] line_window = line_period >> 4;
    wire [11:0] line_early = line_period - line_window;
    wire [11:0] line_late = line_period + line_window;
    wire h_locked = &h_train;
    wire h_train_valid = (h_age >= MIN_LINE) && (h_age <= MAX_LINE);
    wire h_in_window = h_train_valid && (h_age >= line_early) && (h_age <= line_late);
    wire h_skip_window = (h_age >= line_early + line_period) &&
                         (h_age <= line_late + line_period);
    wire h_good = h_edge && (h_locked ? (h_in_window || h_skip_window) : h_train_valid);
    wire h_recent = !(&since_good_h);
    wire signed [20:0] line_error = $signed({1'b0, h_age, 8'b0}) -
                                    $signed({1'b0, line_q8});
    wire signed [20:0] line_correction = line_error >>> 5;

    // 264 = 256 + 8. PAL adds 48 = 32 + 16. Keep fractional precision.
    wire [27:0] pal_delta = {3'b0, line_q8, 5'b0} + {4'b0, line_q8, 4'b0};
    wire [27:0] frame_q8 = {line_q8, 8'b0} + {5'b0, line_q8, 3'b0} +
                           (pal ? pal_delta : 28'd0);
    wire [19:0] frame_expected = frame_q8[27:8];
    wire [19:0] frame_window = {10'b0, line_period[11:2]};
    wire [19:0] frame_latest = frame_expected + frame_window;
    wire v_in_window = (v_age >= frame_expected - frame_window) &&
                       (v_age <= frame_latest);
    wire v_good = !v_level && (v_low == MIN_V_LOW);
    wire v_spurious = v_edge && locked && ((v_age + {12'b0, MIN_V_LOW}) <
                                          frame_expected - frame_window);
    wire in_active_field = v_anchor && (v_age > {5'b0, line_period, 3'b0}) &&
                           (v_age < frame_expected - {6'b0, line_period, 2'b0});

    assign recovered = locked && (recovery_frames != 0);

    always @(posedge clk) begin
        last_pal <= pal;
        last_slow <= slow;
        if (!reset_n || !enable || pal != last_pal || slow != last_slow) begin
            h_age <= '1;
            since_good_h <= '1;
            h_low <= 0;
            v_low <= 0;
            h_train <= 0;
            line_q8 <= 0;
            v_age <= 0;
            v_anchor <= 0;
            good_periods <= 0;
            locked <= 0;
            field_ticks <= 0;
            h_width <= 0;
            field_fault <= 0;
            recovery_frames <= 0;
        end else begin
            if (h_edge)
                h_low <= 1;
            else if (!h_level && !(&h_low))
                h_low <= h_low + 1'b1;

            if (h_good || (!h_locked && h_edge))
                h_age <= 1;
            else if (!(&h_age))
                h_age <= h_age + 1'b1;

            if (h_good) begin
                if (!h_locked)
                    h_train <= h_train + 1'b1;
                if (!h_locked && !locked && (h_train == 0))
                    line_q8 <= {h_age, 8'b0};
                // Near V, a single displaced H can move the selected
                // prediction by more than the vertical acceptance window.
                // After the first V mark, train the period away from V.
                else if ((!h_locked || h_in_window) && (!v_anchor || in_active_field))
                    line_q8 <= line_q8 + line_correction[19:0];

                if (h_locked) begin
                    since_good_h <= 0;
                    if (h_in_window && (h_low >= 8'd8) && !(&h_low))
                        h_width <= h_low;
                end
            end else if ((!h_locked && h_edge) ||
                         (h_locked && (h_age > line_late + line_period))) begin
                h_train <= 0;
            end
            if (!(h_good && h_locked) && h_recent)
                since_good_h <= since_good_h + 1'b1;

            if (v_level)
                v_low <= 0;
            else if (v_low <= MIN_V_LOW)
                v_low <= v_low + 1'b1;

            if (v_anchor && (v_age <= frame_latest))
                v_age <= v_age + 1'b1;

            if ((h_locked && h_edge && !h_in_window && in_active_field) || v_spurious)
                field_fault <= 1;

            if (!h_recent || (v_anchor && (v_age > frame_latest))) begin
                // No fabricated V edge. Release to ordinary mode detection
                // on a change of cadence or after a sustained loss of H.
                locked <= 0;
                v_anchor <= v_good && h_recent;
                good_periods <= 0;
                v_age <= 1;
                field_fault <= 0;
                recovery_frames <= 0;
            end else if (v_good) begin
                if (!v_anchor) begin
                    v_anchor <= 1;
                    v_age <= 1;
                    field_fault <= 0;
                end else if (v_in_window) begin
                    v_age <= 1;
                    // The initial V only anchors the counter. Slow lock waits
                    // for five measured periods and never extends loss hold.
                    if (!locked) begin
                        if (good_periods == (slow ? 3'd4 : 3'd1))
                            locked <= 1;
                        else
                            good_periods <= good_periods + 1'b1;
                    end
                    field_ticks <= v_age;
                    field_fault <= 0;
                    if (field_fault)
                        recovery_frames <= '1;
                    else if (recovery_frames != 0)
                        recovery_frames <= recovery_frames - 1'b1;
                end else if (!locked) begin
                    // Ambiguous vertical marks cannot establish a new lock.
                    v_age <= 1;
                    good_periods <= 0;
                end
            end
        end
    end
endmodule

/* Capture-domain min/max of the raw selected ADC sample, before reverse LPF
 * or postprocessing. One completed frame per mailbox transfer. The multibit word
 * is held until acknowledgment; only the request/acknowledgment toggles
 * cross through single-bit synchronizers. No pixel pipeline backpressure. */
module neogeo_rgb_meter (
    input cap_clk, cpu_clk, reset_n,
    input sample_valid, frame_start,
    input [7:0] r, g, b,
    input sync_cpu,
    output [31:0] result
);
    reg [7:0] min_r, min_g, min_b, max_r, max_g, max_b;
    reg seen, frame_seen, request;
    reg [26:0] hold_data;
    reg ack;
    (* altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
    reg ack_meta, ack_sync, cap_lock_meta, cap_lock;
    (* altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS" *)
    reg req_meta, req_sync;
    reg settle, valid_cpu;
    reg [26:0] cpu_data;

    always @(posedge cap_clk or negedge reset_n) begin
        if (!reset_n) begin
            ack_meta <= 0; ack_sync <= 0;
            cap_lock_meta <= 0; cap_lock <= 0;
        end else begin
            ack_meta <= ack; ack_sync <= ack_meta;
            cap_lock_meta <= sync_cpu; cap_lock <= cap_lock_meta;
        end
    end

    always @(posedge cap_clk or negedge reset_n) begin
        if (!reset_n) begin
            min_r <= 8'hff; min_g <= 8'hff; min_b <= 8'hff;
            max_r <= 0; max_g <= 0; max_b <= 0;
            seen <= 0; frame_seen <= 0; request <= 0; hold_data <= 0;
        end else if (!cap_lock || frame_start) begin
            if (cap_lock && frame_start && frame_seen && seen &&
                request == ack_sync) begin
                hold_data <= {(min_r == 0 || max_r == 8'hff),
                              (min_g == 0 || max_g == 8'hff),
                              (min_b == 0 || max_b == 8'hff),
                              (max_r-min_r), (max_g-min_g), (max_b-min_b)};
                request <= ~request;
            end
            min_r <= 8'hff; min_g <= 8'hff; min_b <= 8'hff;
            max_r <= 0; max_g <= 0; max_b <= 0;
            seen <= 0; frame_seen <= cap_lock && frame_start;
        end else if (sample_valid && frame_seen) begin
            if (r < min_r) min_r <= r;
            if (g < min_g) min_g <= g;
            if (b < min_b) min_b <= b;
            if (r > max_r) max_r <= r;
            if (g > max_g) max_g <= g;
            if (b > max_b) max_b <= b;
            seen <= 1;
        end
    end

    always @(posedge cpu_clk or negedge reset_n) begin
        if (!reset_n) begin
            req_meta <= 0; req_sync <= 0; ack <= 0; settle <= 0;
            valid_cpu <= 0; cpu_data <= 0;
        end else begin
            req_meta <= request; req_sync <= req_meta;
            if (!sync_cpu) valid_cpu <= 0;
            if (req_sync != ack) begin
                if (settle) begin
                    cpu_data <= hold_data;
                    valid_cpu <= sync_cpu;
                    ack <= req_sync;
                    settle <= 0;
                end else settle <= 1;
            end else settle <= 0;
        end
    end

    // Flags mark extreme ADC codes, not proven analog clipping.
    assign result = {valid_cpu && sync_cpu, 4'b0, cpu_data};
endmodule

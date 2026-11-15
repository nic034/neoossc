"""No hardware or extra dependencies: numerical video/UI-model safety checks."""
from pathlib import Path
from importlib.machinery import SourceFileLoader
import json,struct,hashlib,zipfile,tempfile
m=SourceFileLoader('neoossc_v7_pipeline',str(Path(__file__).parents[2]/'tools'/'neoossc_nios2_bench.pyw')).load_module()

def run():
    cases=[]
    values=m.MenuController().values
    specs=[('AES NTSC RGBS',59.599),('AES PAL RGBS',50.429),('MVS NTSC RGBS',59.1856)]
    for title,rate in specs:
        frame=m.v7_render_pipeline(title,'RGB bars',values)
        assert frame['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
        assert abs(frame['vertical_hz']-rate)<0.02
        assert frame['total_pixels_per_line']==384
        assert frame['hsync_width_pixels']==28
        assert frame['source_ppm'].startswith(b'P6\n320 224\n255\n')
        assert frame['output_ppm'].startswith(b'P6\n640 448\n255\n')
        assert len(frame['output_ppm'])==len(b'P6\n640 448\n255\n')+640*448*3
        assert frame['qualified'] is False and frame['flash_permission'] is False
        cases.append('timing_'+title)
    unlinked=m.v7_render_pipeline('No input signal','RGB bars',values)
    assert not any(unlinked['source_ppm'].split(b'\n',3)[-1])
    assert not any(unlinked['output_ppm'].split(b'\n',3)[-1])
    cases.append('input_disconnected_goes_black')
    assert m.v7_render_pipeline('AES NTSC jitter','RGB bars',values)['status']=='NO_SYNC'
    assert m.v7_render_pipeline('AES NTSC jitter','RGB bars',dict(values,linelen_tol=30))['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
    cases.append('jitter_tolerance_heuristic')
    digest=m.v7_render_pipeline('AES NTSC RGBS','Checkerboard',values)['pixel_digest_sha256']
    assert digest==m.v7_render_pipeline('AES NTSC RGBS','Checkerboard',values)['pixel_digest_sha256']
    assert digest!=m.v7_render_pipeline('AES NTSC RGBS','Grid / gradient',values)['pixel_digest_sha256']
    cases.append('pixel_digest_repeatable')
    # Source of truth for guest MMIO is a Nios II program, not a GUI assignment.
    bus=m.Nios2Bus();cpu=m.Nios2CPU(bus)
    program=m.v7_guest_sc_program();bus.load(m.N2_RESET,b''.join(struct.pack('<I',x) for x in program))
    cpu.run(len(program))
    assert cpu.halt_reason.startswith('BREAK') and bus.sc_written=={6,7,11,12}
    assert m.v7_guest_video_config(bus)['h_total']==384
    cases.append('guest_sc_config_rtl_struct_alignment')
    try:bus.read(0x22000,4)
    except m.Nios2Fault:pass
    else:raise AssertionError('Guest read fabricated FE status')
    assert bus.sc_status_origin=='UNKNOWN'
    a,b=bus.inject_sc_video_status('AES PAL RGBS',True)
    assert bus.read(0x22000,4)==a and a&0x7ff==312
    assert b==bus.read(0x22004,4)
    cases.append('explicit_guest_fe_status_injection')
    # Existing v6 debug checkpoints must remain loadable with no faked MMIO.
    with tempfile.TemporaryDirectory() as tmp:
        old=m.Nios2DebugSession(cpu);old.save_checkpoint(tmp+'/v7.nbstate')
        new=m.Nios2DebugSession();new.load_checkpoint(tmp+'/v7.nbstate')
        assert new.cpu.bus.sc_written=={6,7,11,12}
        assert new.cpu.bus.sc_status_origin.startswith('INJECTED_HOST')
        with zipfile.ZipFile(tmp+'/v7.nbstate') as z:
            assert len(z.read('sc_config.bin'))==60 and len(z.read('pll_data.bin'))==164
    cases.append('checkpoint_v7_includes_video_mmio')
    # An unknown format should never trigger implicit firmware emulation.
    try:m.v7_render_pipeline('unsupported','RGB bars',values)
    except ValueError:pass
    else:raise AssertionError('Unsupported input silently accepted')
    cases.append('input_bounds')
    return {'status':'PASS','cases':cases,'count':len(cases),'flash_permission':False,
            'firmware_1_12_booted':False,'analog_equivalent':False,'fpga_rtl_equivalent':False,
            'hdmi_tmds_equivalent':False}

if __name__=='__main__':print(json.dumps(run(),indent=2))

"""Execute pinned original frontend RTL; dependency absence is a failure.

RGB oracle follows only the stimulus and five registered pixel stages
(PP_PL_END=5 plus pre-NBA observation), not the DUT's output coordinates.
HS/VS/DE are checked for this declared separated-sync fixture after warmup.
Measurement counters, analog behavior and startup are not certified.
"""
import csv
import json
from pathlib import Path
import runpy
import struct

ROOT=Path(__file__).resolve().parents[2]
n=runpy.run_path(str(ROOT/'tools/neoossc_nios2_bench.pyw'),run_name='rtl_execution_test')

def rgb_oracle(trace,vtotal):
    count=0
    previous=-1
    for row in csv.DictReader(trace.open()):
        cycle=int(row['cycle'])
        assert cycle>previous, 'non-monotonic cycle'
        previous=cycle
        delayed=cycle-5
        r=(delayed%384)&255
        g=((delayed//384)%vtotal)&255
        assert tuple(int(row[k]) for k in ('r','g','b'))==(r,g,r^g), 'RGB pipeline mismatch'
        assert row['de']=='1'
        count+=1
    assert count>0, 'empty trace'
    return count

def main():
    results=[]
    for source in ('AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS'):
        dest=ROOT/'validation/rtl_frontend'/source.replace(' ','_')
        cpu=n['Nios2CPU']()
        words=n['v8_guest_adc_program'](source)
        cpu.bus.load(n['N2_RESET'],b''.join(struct.pack('<I',w) for w in words))
        cpu.run(len(words))
        registers=n['v8_guest_adc_registers'](cpu.bus,source)
        report,_=n['v8_run_frontend_rtl'](ROOT/'reference112',source,3,
                            guest_registers=registers,backend='verilator',artifacts=dest)
        assert report['status']=='RTL_EXECUTED_UNQUALIFIED'
        assert report['frontend_register_source']=='NIOS_II_GUEST_SC_CONFIG'
        count=rgb_oracle(dest/'rtl_output.csv',n['V7_VIDEO_SOURCES'][source].v_total)
        assert count==report['samples_reported']==3*320*224
        assert report['unique_visible_pixels']==320*224
        # This tests visibility only; final lock is logged, not a physical oracle.
        assert report['flash_permission'] is False
        waveform=report['digital_waveform_oracle']
        assert waveform['status']=='PASS'
        assert waveform['cycles_checked']==2*384*n['V7_VIDEO_SOURCES'][source].v_total
        assert waveform['active_cycles']==2*320*224
        timing_lines=(dest/'rtl_timing.csv').read_text().splitlines()
        mutant=dest/'mutated_timing.csv'
        rejected=[]
        try:
            for signal in ('hs','vs','de','valid','missing_cycle','truncated'):
                changed=timing_lines.copy()
                index=384*n['V7_VIDEO_SOURCES'][source].v_total+20
                if signal=='missing_cycle': del changed[index]
                elif signal=='truncated': changed.pop()
                else:
                    fields=changed[index].split(',')
                    column={'hs':1,'vs':2,'de':3,'valid':4}[signal]
                    fields[column]=str(1-int(fields[column]))
                    changed[index]=','.join(fields)
                mutant.write_text('\n'.join(changed)+'\n')
                try:n['v10_validate_timing_trace'](mutant,n['V7_VIDEO_SOURCES'][source].v_total,3)
                except ValueError:rejected.append(signal)
                else:raise AssertionError('Timing oracle accepted corruption: '+signal)
        finally:mutant.unlink(missing_ok=True)
        assert len(rejected)==6
        # Prove the RGB oracle catches corruption instead of blessing any trace.
        data=(dest/'rtl_output.csv').read_text()
        lines=data.splitlines()
        fields=lines[1].split(',');fields[3]=str((int(fields[3])+1)%256)
        corrupt=dest/'corrupt.csv'
        corrupt.write_text('\n'.join([lines[0],','.join(fields),*lines[2:]])+'\n')
        try:
            try: rgb_oracle(corrupt,n['V7_VIDEO_SOURCES'][source].v_total)
            except AssertionError: pass
            else: raise AssertionError('oracle accepted changed pixel')
        finally: corrupt.unlink()
        results.append(dict(source=source,rgb_samples=count,RGB_oracle='PASS',
                            pixel_mutation='REJECTED',sync_active=report['sync_active_final'],
                            observed_vtotal=report['rtl_vtotal_final'],input_lines=n['V7_VIDEO_SOURCES'][source].v_total,
                            waveform=waveform,timing_mutations_rejected=rejected))
    summary=dict(status='PASS',tests=results,backend='verilator',
                 original_rtl=True,initial_state='two-state zero-initialized',
                 timing_oracle_passed=False,digital_waveform_oracle_passed=True,firmware_stock_112_booted=False,flash_permission=False)
    (ROOT/'validation/rtl_frontend/summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()

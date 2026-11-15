"""Integration regressions for Mistral's index-zero fix; requires built binary."""
import pathlib,subprocess,sys,tempfile,json
exe=pathlib.Path(sys.argv[1]).resolve();results=[]
for key,port,expected in [('valid_index_zero','C',0),('invalid_port','OEIN.0',1)]:
 with tempfile.TemporaryDirectory() as td:
  td=pathlib.Path(td);src=td/'in.bt';out=td/'out.rbf'
  src.write_text('m 5CEBA7F23C7\nr TD.042.002.0009 LAB.042.002.4:'+port+'\n')
  r=subprocess.run([str(exe),'comp',str(src),str(out)],capture_output=True,text=True)
  assert r.returncode==expected,(key,r.returncode,r.stderr)
  if expected:assert 'has no associated rnode' in r.stderr
  else:assert out.exists()
  results.append({'case':key,'returncode':r.returncode,'expected_returncode':expected,'passed':True})
print(json.dumps(results,indent=2))

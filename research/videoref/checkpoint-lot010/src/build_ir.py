"""Build a queryable, provenance-preserving physical-configuration IR.
No behavioral primitives or simulated application behavior are supplied.
The inferred alias table is separate; edges retain original endpoints.
"""
import csv,hashlib,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];ROUTE=ROOT/'results/routing';OUT=ROOT/'results/ir'
SCHEMA='''
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE source(id INTEGER PRIMARY KEY,path TEXT UNIQUE,sha256 TEXT,size_bytes INTEGER);
CREATE TABLE node(id INTEGER PRIMARY KEY,name TEXT UNIQUE,kind TEXT CHECK(kind IN ('block_port','routing_node')));
CREATE TABLE edge(id INTEGER PRIMARY KEY,kind TEXT CHECK(kind IN ('mux_selection','frontier','fixed_p2p')),src INTEGER REFERENCES node(id),dst INTEGER REFERENCES node(id),source INTEGER REFERENCES source(id),line INTEGER,comment TEXT NOT NULL);
CREATE TABLE config(id INTEGER PRIMARY KEY,kind TEXT,target TEXT,value TEXT,raw TEXT NOT NULL,source INTEGER REFERENCES source(id),line INTEGER);
CREATE TABLE alias(raw_node INTEGER PRIMARY KEY REFERENCES node(id),proposed_node INTEGER REFERENCES node(id),status TEXT,evidence TEXT);
CREATE VIEW named_edge AS SELECT e.kind,s.name AS source_name,d.name AS destination_name,f.path AS provenance,e.line,e.comment FROM edge e JOIN node s ON s.id=e.src JOIN node d ON d.id=e.dst JOIN source f ON f.id=e.source;
'''
def build(key):
 OUT.mkdir(parents=True,exist_ok=True);db=OUT/(key+'.sqlite');db.unlink(missing_ok=True)
 con=sqlite3.connect(db);con.executescript(SCHEMA);con.execute('PRAGMA foreign_keys=ON');con.execute('PRAGMA synchronous=OFF')
 for k,v in {'schema_version':'1','variant':key,'behavioral_model_complete':False,'aliases_are_inferences':True,'edges_use_original_names':True,'missing_settings':'Implicit Mistral defaults; not expanded. Needs pinned model-dependent defaults.','model_package_verified':False}.items():con.execute('INSERT INTO metadata VALUES (?,?)',(k,json.dumps(v)))
 nodes={}
 def node(name):
  if name not in nodes:
   ident=len(nodes)+1;nodes[name]=ident;con.execute('INSERT INTO node VALUES (?,?,?)',(ident,name,'block_port' if ':' in name else 'routing_node'))
  return nodes[name]
 def source(p):
  return con.execute('INSERT INTO source(path,sha256,size_bytes) VALUES (?,?,?)',(str(p.relative_to(ROOT)),hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_size)).lastrowid
 for filename,default_kind in [(key+'.bt',None),(key+'_frontier.txt','frontier'),(key+'_fixed_p2p.txt','fixed_p2p')]:
  p=ROUTE/filename;sid=source(p)
  with p.open() as f:
   for line,raw in enumerate(f,1):
    raw=raw.rstrip('\n');body,sep,comment=raw.partition(';');parts=body.split()
    if not parts:continue
    if default_kind:
     if len(parts)!=2:raise ValueError((filename,line,raw))
     src,dst=parts;kind=default_kind
    elif parts[0]=='r':
     if len(parts)!=3:raise ValueError((filename,line,raw))
     _,src,dst=parts;kind='mux_selection'
    else:
     if parts[0] not in ('m','o','s','i'):raise ValueError(('unsupported',raw))
     kind=parts[0];target=parts[1];val=' '.join(parts[2:]);con.execute('INSERT INTO config(kind,target,value,raw,source,line) VALUES (?,?,?,?,?,?)',(kind,target,val,raw,sid,line));continue
    con.execute('INSERT INTO edge(kind,src,dst,source,line,comment) VALUES (?,?,?,?,?,?)',(kind,node(src),node(dst),sid,line,comment if sep else ''))
 aliases=json.loads((ROOT/'results/dsp_alias_candidates.json').read_text())[key]['candidates']
 for a in aliases:con.execute('INSERT INTO alias VALUES (?,?,?,?)',(node(a['raw_node']),node(a['proposed_port']),a['status'],json.dumps(a['evidence'])))
 con.commit();con.executescript('CREATE INDEX edge_src ON edge(kind,src); CREATE INDEX edge_dst ON edge(kind,dst); CREATE INDEX config_target ON config(target);');con.commit()
 counts={table:con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ['source','node','edge','config','alias']}
 counts['edge_kinds']=dict(con.execute('SELECT kind,COUNT(*) FROM edge GROUP BY kind'))
 counts['config_kinds']=dict(con.execute('SELECT kind,COUNT(*) FROM config GROUP BY kind'))
 counts['integrity_check']=con.execute('PRAGMA integrity_check').fetchone()[0];counts['foreign_key_violations']=len(con.execute('PRAGMA foreign_key_check').fetchall());con.close();counts['sqlite_bytes']=db.stat().st_size
 return counts
if __name__=='__main__':
 summary={key:build(key) for key in ['ce','pro']};(OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))

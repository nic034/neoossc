"""Add an auditable corrected frontier VIEW, preserving every original IR edge."""
import csv,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def attach():
 proof=[]
 for key in ['ce','pro']:
  con=sqlite3.connect(ROOT/'results/ir'/f'{key}.sqlite');con.execute('PRAGMA foreign_keys=ON')
  con.execute('CREATE TABLE IF NOT EXISTS frontier_correction(edge_id INTEGER PRIMARY KEY REFERENCES edge(id),corrected_src INTEGER REFERENCES node(id),reason TEXT,evidence TEXT)');con.execute('DELETE FROM frontier_correction')
  with (ROOT/'results/routes_polarity'/f'{key}_paths.csv').open() as f:
   for r in csv.DictReader(f):
    if r['source']==r['resolved_source']:continue
    edge=con.execute("SELECT e.id FROM edge e JOIN node s ON e.src=s.id JOIN node d ON e.dst=d.id WHERE e.kind='frontier' AND s.name=? AND d.name=? AND e.line=?",(r['source'],r['destination'],int(r['frontier_line']))).fetchall()
    if len(edge)!=1:raise ValueError('nonunique original edge')
    node=con.execute('SELECT id FROM node WHERE name=?',(r['resolved_source'],)).fetchone()
    if node is None:raise ValueError('corrected node not in original selected graph')
    ev=dict(r,variant=key,reason='Mistral route_frontier_links treats valid index 0 as traversal stop')
    con.execute('INSERT INTO frontier_correction VALUES (?,?,?,?)',(edge[0][0],node[0],ev['reason'],json.dumps(ev)));proof.append(ev)
  con.execute('DROP VIEW IF EXISTS corrected_named_frontier')
  con.execute('''CREATE VIEW corrected_named_frontier AS SELECT e.id,s.name AS source_name,d.name AS destination_name,old.name AS original_source_name,e.line,c.reason FROM edge e JOIN node old ON old.id=e.src LEFT JOIN frontier_correction c ON c.edge_id=e.id JOIN node s ON s.id=COALESCE(c.corrected_src,e.src) JOIN node d ON d.id=e.dst WHERE e.kind='frontier' ''')
  con.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)',('route_audit_extension',json.dumps({'version':1,'corrected_frontier_view':'corrected_named_frontier','original_edges_preserved':True,'hardware_verified':False})));con.commit();con.close()
 (ROOT/'results/routes_polarity/frontier_corrections.json').write_text(json.dumps(proof,indent=2)+'\n')
if __name__=='__main__':attach()

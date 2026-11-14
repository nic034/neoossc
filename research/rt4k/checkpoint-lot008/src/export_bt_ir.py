"""Export the observed Mistral configuration from the typed SQLite IR."""
import argparse,sqlite3
QUERY='''SELECT line,raw FROM config WHERE source=(SELECT id FROM source WHERE path=?)
UNION ALL SELECT e.line,'r '||s.name||' '||d.name||CASE WHEN e.comment!='' THEN ' ;'||e.comment ELSE '' END
FROM edge e JOIN node s ON s.id=e.src JOIN node d ON d.id=e.dst
WHERE e.kind='mux_selection' AND e.source=(SELECT id FROM source WHERE path=?) ORDER BY line'''
def lines(con,key):
 name='results/routing/'+key+'.bt'
 for _,raw in con.execute(QUERY,(name,name)):yield raw+'\n'
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('db');p.add_argument('key',choices=['ce','pro']);p.add_argument('out');a=p.parse_args()
 con=sqlite3.connect('file:'+a.db+'?mode=ro',uri=True)
 with open(a.out,'w') as f:f.writelines(lines(con,a.key))

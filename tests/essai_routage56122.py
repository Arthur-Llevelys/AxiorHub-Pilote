"""5.6.122 (lot CJ1) : essai repris du kit du cahier joint du 2026-12-13 (tests/routage.py), lancé par test_v56122_correctifs. Aucune connexion."""
import sys,json,hashlib,subprocess
from pathlib import Path
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src))
from agent.routage56122 import plan,catalogue,price
def tool(code,*caps):
    return dict(qualified=True,enabled=True,read_only=True,zones=[code],caps=list(caps))
def test(label,expected,law,instruction,providers=[],**kw):
    global total
    x=plan(instruction,cabinet=law,**kw)
    assert x.get('task')==expected and x['providers']==providers and x['network'] is False,(label,x)
    if not expected:assert not x['skills'] and not x['templates']
    total+=1
    print(label,'OK',x.get('code','-'),x.get('task','clarifier'),x['providers'])
    return x
total=0
fr='Rédige une assignation en référé-expertise devant le président du tribunal judiciaire'
live=dict(strict=False,connected=True,tools={'openlegi':tool('FR','law'),'goodlegal':tool('FR','law'),'jurisprudencia':tool('ES','case'),'es_boe':tool('ES','law'),'veriacta':tool('FR','history')})
x=test('01','expertise','FR',fr,['openlegi'],**live)
assert x['skills']==['ax-fr-expertise'] and x['templates']==['pack:FR:expertise'] and x['knowledge']==['FR/expertise']
test('02','expertise','FR',fr+' en anglais. Ne pas utiliser les CGV ni la fiscalité espagnole.')
test('03','received','FR','Analyse l’assignation reçue en référé expertise devant le tribunal judiciaire')
test('04','cgv','FR','Rédige des CGV pour les consommateurs')
test('05',None,'FR','Rédige une assignation en référé expertise devant le tribunal de commerce')
test('06',None,'CA-QC',fr)
test('07',None,'FR',fr+' avec instance au fond en cours')
test('08','review','FR','Relis le contrat',dossier='CA-QC')
test('09',None,'FR','Compare les droits de deux pays pour ce contrat')
test('10',None,'CA','Review contract')
test('11',None,'GB','NDA')
test('12',None,'GB-EAW','Letter before claim in Scotland')
test('13',None,'US','Review contract')
test('14','review','US','Review contract',state='NY')
test('15',None,'CH','Mise en demeure')
test('16','demand','CH','Mise en demeure',canton='GE')
test('17','research','ES','Buscar jurisprudencia española',['jurisprudencia'],**live)
test('18','research','ES','Buscar jurisprudencia española',tools=live['tools'])
test('19','research','ES','Recherche un article',['es_boe'],tools=live['tools'])
test('20','research','FR','Compare les versions du texte',['veriacta'],dates=['2025-08-31','2025-09-01'],reference='CPC 145',**live)
test('21',None,'FR','Compare les versions du texte',dates=['2020-01-01'],**live)
test('22',None,'FR','Compare les versions du texte',dates=['2026-01-01','2022-01-02'],reference='CPC 145')
test('23','expertise','FR',fr,permitted=[],**live)
test('24','expertise','FR',fr,paused=True,**live)
test('25','expertise','FR',fr+' sans recherche',**live)
test('26',None,'FR','Review contract',dossier='DE',mission='FR')
test('27','review','FR','Review contract',dossier='DE',mission='FR',override=True)
test('28',None,'DE','Mise en demeure en droit français')
test('29',None,'BE','Requête non classée')
test('30',None,'FR',fr,allowed=False)
test('31',None,'FR',fr,installed=['ES'])
test('32','nda','DE','Entwirf eine Vertraulichkeitsvereinbarung')
test('33','amendment','ES','Prepara una adenda')
test('34','demand','UK-EAW','Prepare a letter before claim')
test('35','exhibits','FR','Établis un bordereau de pièces')
test('36','price','FR','Contrôle le prix de cession et le BFR',**live)
test('37','review','FR','Analyse cet avenant')
test('38','expertise','FR',fr,strict=True,tools=live['tools'])
assert test('39','expertise','FR',fr,model_policy='chatgpt_only')['model'] is None
test('40','research','CA-ON','Recherche un article',tools={'ca_quebec':tool('CA-QC','law')})
test('41','research','FR','Compare les versions de ce texte',['ax_sources_fr'],dates=['2026-01-02','2026-02-02'],reference='exemple',tools={'ax_sources_fr':tool('FR','history')})
test('42','research','FR','Recherche une disposition',strict=False,connected=True,tools={'openlegi':tool('ES','law')})
test('43',None,'FR','Rédige une assignation en référé expertise',forum='')
test('44','expertise','FR','Rédige une assignation en référé expertise',forum='FR-TJ')
test('45','review','CA-FED','Review agreement')
for c,obj in catalogue().items():
    kw={'state':'NY'} if c=='US' else {'canton':'VD'} if c=='CH' else {}
    for idx,tag in enumerate(['review','nda','amendment','demand','research','exhibits']):
        sample=['review contract','NDA','amendment','demand letter','recherche un article','exhibit index'][idx]
        x=plan(sample,cabinet=c,**kw)
        assert x['task']==tag and x['templates']==['pack:'+c+':'+tag] and not x['providers'],(c,tag,x)
        total+=1
    assert all(not x['enabled'] for x in obj['connectors'])
print(total,'scénarios de routage réussis')
a=(1200000,260000,60000,145000,165000)
x=price(*a,extra_cash=True)
assert x==dict(status='calcul indicatif',net='200000',delta='-20000',expected='980000',other='1040000',gap='60000',double=True)
assert price(*a[:-1],None)['status']=='Prix à compléter'
assert price(*a,mode='gross',extra_cash=True)['gap']=='0'
assert not price(*a,mode='gross',extra_cash=True)['double']
print('Cession • décompte net, cible absente et clause brute OK')
req=[dict(jsonrpc='2.0',id=i,method=m,params=p) for i,(m,p) in enumerate([('initialize',{}),('tools/list',{}),('tools/call',{'name':'source_directory'}),('tools/call',{'name':'law_at_date','arguments':{'id':'CPC 145','date':'2025-09-01'}}),('tools/call',{'name':'other'})])]
body='\n'.join(json.dumps(q) for q in req)+'\n'
r=subprocess.run([sys.executable,'-m','agent.mcp_sources56122','FR'],cwd=src,text=True,input=body,capture_output=True,check=True)
rows=[json.loads(line) for line in r.stdout.splitlines()]
assert len(rows)==5 and len(rows[1]['result']['tools'])==2
assert 'Légifrance' in rows[2]['result']['content'][0]['text'] and 'Fedlex' not in rows[2]['result']['content'][0]['text']
assert rows[3]['result']['isError'] and rows[4]['error']['code']==-32602
from agent.mcp_sources56122 import handle
values=[dict(id='CPC 145',code='FR',text='Fictif',**{'from':'2025-09-01','until':'2025-10-01'})]
assert 'local_copy_to_verify' in str(handle(req[3],'FR',values))
assert 'conflict' in str(handle(req[3],'FR',values*2))
req[3]['params']['arguments']['date']='2025-10-01'
assert 'missing' in str(handle(req[3],'FR',values))
print('MCP stdio local • initialisation, catalogue, territoire, absence, conflit et bornes OK')

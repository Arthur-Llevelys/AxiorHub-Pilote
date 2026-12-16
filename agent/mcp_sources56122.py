"""MCP stdio 2025-06-18. Un processus par droit. Aucune sortie réseau.
python -m agent.mcp_sources56122 FR [CHEMIN_INDEX_JSON]
L'index de textes validés est local au cabinet. Il ne contient aucun dossier.
"""
import json,sys,hashlib
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from .routage56122 import catalogue,canon
def load_index(file,c):
    if file is None:return []
    path=Path(file)
    if path.stat().st_size>8_000_000:raise ValueError('Index trop volumineux')
    data=json.loads(path.read_bytes())
    if not isinstance(data,list) or len(data)>2000:raise ValueError('Index invalide')
    sites={urlparse(s['url']).hostname for s in catalogue()[c]['sources']}
    for r in data:
        if set(r)!={'code','id','from','until','text','url','sha256','reviewed_by'}:raise ValueError('Champs non reconnus')
        u=urlparse(r['url'])
        if r['code']!=c or not r['reviewed_by'].strip() or u.scheme!='https' or u.hostname not in sites:raise ValueError('Périmètre à contrôler')
        if not (date.fromisoformat(r['from'])<date.fromisoformat(r['until'])):raise ValueError('Période invalide')
        if hashlib.sha256(r['text'].encode()).hexdigest()!=r['sha256']:raise ValueError('Empreinte invalide')
    return data
def handle(req,c,rows):
    mid=req.get('id')
    if 'id' not in req:return
    def error(code,msg):return dict(jsonrpc='2.0',id=mid,error=dict(code=code,message=msg))
    method=req.get('method')
    if method=='initialize':
        v=dict(protocolVersion='2025-06-18',capabilities={'tools':{'listChanged':False}},serverInfo={'name':'axiorhub-sources-'+c.lower(),'version':'0.1.0'})
    elif method=='ping':v={}
    elif method=='tools/list':
        v={'tools':[dict(name=tool,description=desc,inputSchema=dict(type='object',additionalProperties=False,properties=props,required=list(props)),annotations={'readOnlyHint':True,'openWorldHint':False}) for tool,desc,props in [
            ('source_directory','Liens de référence du seul pack '+c+'. Aucun accès externe.',{}),
            ('law_at_date','Copie locale bornée dans le temps. Aucune actualisation à distance.',{'id':{'type':'string','maxLength':180},'date':{'type':'string','format':'date'}})]]}
    elif method=='tools/call':
        p=req.get('params',{})
        name,arguments=p.get('name'),p.get('arguments',{})
        if name=='source_directory' and arguments=={}:
            result={'code':c,'status':'orientation_only','links':catalogue()[c]['sources']}
        elif name=='law_at_date' and set(arguments)=={'id','date'} and isinstance(arguments['id'],str) and len(arguments['id'])<=180:
            try:day=date.fromisoformat(arguments['date'])
            except (ValueError,TypeError):return error(-32602,'Date ISO requise')
            hits=[r for r in rows if r['id']==arguments['id'] and date.fromisoformat(r['from'])<=day<date.fromisoformat(r['until'])]
            result={'code':c,'status':'missing' if not hits else 'conflict' if len(hits)>1 else 'local_copy_to_verify'}
            if len(hits)==1:result['record']={k:x for k,x in hits[0].items() if k!='reviewed_by'}
        else:return error(-32602,'Outil ou arguments non admis')
        v={'content':[{'type':'text','text':json.dumps(result,ensure_ascii=False)}],'isError':result['status'] in ('missing','conflict')}
    else:return error(-32601,'Méthode indisponible')
    return dict(jsonrpc='2.0',id=mid,result=v)
if __name__=='__main__':
    c=canon(sys.argv[1])
    if c not in catalogue():raise SystemExit('Droit inconnu')
    records=load_index(sys.argv[2] if len(sys.argv)==3 else None,c)
    for line in sys.stdin.buffer:
        try:
            if len(line)>32768:raise ValueError()
            reply=handle(json.loads(line),c,records)
        except (ValueError,TypeError,AttributeError,RecursionError):
            reply=dict(jsonrpc='2.0',id=None,error=dict(code=-32600,message='Requête non valide'))
        if reply is not None:print(json.dumps(reply,ensure_ascii=True),flush=True)

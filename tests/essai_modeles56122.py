"""5.6.122 (lot CJ1) : essai repris du kit du cahier joint du 2026-12-13 (tests/modeles.py), lancé par test_v56122_correctifs. Aucune connexion."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent.routage56122 import plan
local=dict(id='local-A',enabled=True,healthy=True,allowed=True,provider='local',remote=False,cost=0,context=12000,profiles=[['FR','expertise','fr']],quality=90)
remote=dict(local,id='api-A',provider='openai',remote=True,cost=300,quality=95)
second=dict(remote,id='api-B',cost=280,quality=94)
alt=dict(remote,id='autre',provider='autre',cost=20)
n=0
def check(expected,policy='auto',models=None,strict=False,paused=False,connected=True,extra='',**options):
    global n
    opts=dict(models=[local,remote,second,alt] if models is None else models,minimum=85,budget=400,lang='fr',tokens=8000,external_ok=True)
    opts.update(options)
    x=plan('Rédige une assignation en référé expertise devant le tribunal judiciaire '+extra,cabinet='FR',strict=strict,paused=paused,model_policy=policy,connected=connected,model_options=opts)
    assert x['model_id']==expected and not x['network'],x
    if expected is None: assert x['model'] is None and x['status']=='manuel'
    n+=1
check('local-A')
check('api-B','chatgpt_only')
check('api-A','chatgpt_only',minimum=95)
check(None,'chatgpt_only',budget=200)
check(None,'chatgpt_only',strict=True)
check(None,'chatgpt_only',connected=False)
check(None,'chatgpt_only',extra='sans réseau')
check(None,'chatgpt_only',external_ok=False)
check(None,'chatgpt_only',models=[local,alt])
check(None,'auto',paused=True)
check(None,'auto',lang='es')
check(None,'auto',tokens=12001)
check(None,'local',models=[remote])
check(None,'auto',minimum=96)
check('autre','auto',models=[dict(local,allowed=False),alt])
check(None,'local',models=[dict(local,profiles=[['ES','expertise','fr']])])
check(None,'local',models=[dict(local,profiles=[['FR','nda','fr']])])
check(None,'auto',models=[dict(local,healthy=False)])
check(None,'auto',models=[dict(local,enabled=False)])
check('api-A','chatgpt_only',models=[dict(second,cost=300),remote])
print(n,'tests de choix du modèle réussis. Moteurs, coûts et mesures simulés.')

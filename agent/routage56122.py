"""AxiorHub Pilote – plan explicable, hors réseau. Les états des outils viennent du serveur.
Aucun texte de dossier n'est enregistré par ce module. Une proposition n'autorise aucun effet.
"""
from pathlib import Path
from datetime import date
import hashlib, json, re, sqlite3, unicodedata
from decimal import Decimal
from functools import lru_cache

@lru_cache(maxsize=1)
def catalogue():
    return json.loads((Path(__file__).parent/'data/routage56122.json').read_bytes())

def norm(s):
    return ''.join(x for x in unicodedata.normalize('NFKD',str(s).lower()) if not unicodedata.combining(x))
def canon(c):
    s=str(c or '').upper().strip()
    return {'UK-EAW':'GB-EAW','QC':'CA-QC'}.get(s,s)
# 5.6.122 (lot DM) : droits nommés dans une instruction ; demande « plusieurs droits ».
NOMMES=[(r'droit espagnol|spanish law','ES'),(r'droit francais|french law','FR'),(r'droit anglais|english law','GB-EAW'),(r'droit allemand|german law','DE'),(r'droit quebecois|quebec law','CA-QC'),(r'droit belge|belgian law','BE'),(r'droit suisse|swiss law','CH'),(r'droit americain|us law','US'),(r'droit finlandais|finnish law','FI')]
MULTI=r'droit compare|cross.border|compar(er|e) les droits|plusieurs droits|deux droits'
UE=set('FR ES DE BE IT PT NL LU AT IE FI'.split())
def block(why):
    return dict(status='a_preciser',reason=why,skills=[],templates=[],knowledge=[],providers=[],sources=[],network=False,model=None)
states=set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC FED'.split())
cantons=set('ZH BE LU UR SZ OW NW GL ZG FR SO BS BL SH AR AI SG GR AG TG TI VD VS NE GE JU'.split())
def classify(text):
    t=norm(text)
    if re.search(r'\b(ne pas (rediger|preparer|etablir)|ne redige pas|sans rediger|do not draft|no redactes|nicht erstellen)\b',t) and not re.search(r'analys|examin|review|analyse|relis',t):return ''
    if re.search(r'assignation|refere.{0,8}expertise',t):
        if re.search(r'analys|recu|defense|signifiee|relire|relis|examin|relectur|review',t):return 'received'
        if ('expertise' in t or 'expert judiciaire' in t) and re.search(r'refere|article 145|art\.? 145',t) and re.search(r'redig|prepar|projet|etabli|draft|assignation',t):return 'expertise'
        return ''
    if re.search(r'prix de cession|prix des titres|dette nette|\bbfr\b|equity bridge',t):return 'price'
    if re.search(r'bordereau|exhibit (list|index)|anlagenverzeichnis|indice de documentos|liste des pieces',t):return 'exhibits'
    if re.search(r'jurisprudenc|case law|arrets?\b|sentencias?|rechtsprechung|recherch|versions? (du|de|applic)|texte a la date|comparer? .*(article|texte)|as of|stichtag|dos fechas',t):return 'research'
    if re.search(r'(relire|relis|revoi|revu|review|analys|pruf|revis|examin|compare|relisez|relectur)',t) and re.search(r'contrat|contract|vereinbarung|vertrag|agreement|avenant|\bnda\b|clause|cgv',t):return 'review'
    if re.search(r'mise en demeure|interpellation du debiteur|demand letter|demand for|letter before (claim|action)|\bmahnung\b|requerimiento',t):return 'demand'
    if re.search(r'avenant|amendment|amending agreement|nachtrag|adenda',t):return 'amendment'
    if re.search(r'\bnda\b|accord de confidentialite|non.disclosure|confidentiality agreement|vertraulichkeitsvereinbarung|acuerdo de confidencialidad',t):return 'nda'
    if re.search(r'\bcgv\b|conditions generales de vente',t) and re.search(r'consommateur|b2c',t):return 'cgv'
    return ''

def plan(instruction, *, cabinet='', dossier='', mission='', override=False, forum='', state='', canton='',
         strict=True, paused=False, tools=None, permitted=None, dates=(), reference='', connected=False,
         allowed=True, installed=None, model_policy='local', vetted=None, model_options=None, autres=()):
    """Sélection de ressources, pas un appel IA. En production, la couche hôte fournit tous les arguments d'autorité."""
    if not allowed:return block('Accès au dossier requis')
    if not instruction or len(instruction)>12000:return block('Instruction absente ou trop longue')
    c=canon(mission or dossier or cabinet)
    if c not in catalogue():return block('Sélectionner un système précis, notamment la province canadienne ou le seul droit fédéral')
    if mission and dossier and c!=canon(dossier) and not override:return block('Confirmer la dérogation au droit du dossier pour ce seul travail')
    if installed is not None and c not in installed:return block('Installer le pack et le faire accepter par l’administrateur')
    t=norm(instruction)
    if re.search(r'scotland|ecosse|northern ireland|irlande du nord',t):return block('Ce système britannique exige son propre pack')
    if re.search(MULTI,t) and not autres:return block('Séparer les analyses par système et valider le périmètre de chacune')
    for expr,code in NOMMES:
        if re.search(expr,t) and c!=code and code not in autres:return block('Vérifier le conflit entre l’instruction et le droit retenu')
    if c=='US' and state not in states:return block('Préciser le code de l’État ou FED pour une question fédérale isolée')
    if c=='CH' and canton not in cantons|{'FED'}:return block('Préciser le canton ou FED pour le seul droit fédéral')
    tag=classify(t)
    if tag in ('expertise','received'):
        if c!='FR' or (forum and forum!='FR-TJ') or re.search(r'tribunal (de commerce|administratif)|cour d.appel',t):return block('Préciser la voie et la juridiction procédurale')
        if tag=='expertise' and not (forum=='FR-TJ' or re.search(r'tribunal judiciaire|\btj\b',t)):return block('Confirmer le tribunal judiciaire')
        if tag=='expertise' and re.search(r'fond (est )?deja (saisi|engage)|instance au fond en cours|proces en cours',t):return block('Vérifier la voie procédurale compte tenu du fond déjà engagé')
    if tag=='cgv' and c=='FR':
        return dict(status='bibliotheque',code=c,task=tag,reason='Modèle existant de CGV B2C à confirmer',skills=[],templates=['fr_cgv_consommateurs'],knowledge=[],providers=[],network=False,model=None,sources=[])
    obj=catalogue()[c]
    if not tag or tag not in obj['tasks']:return block('Indiquer la nature de l’acte et le résultat attendu, aucune substitution automatique')
    task=obj['tasks'][tag]
    history=tag=='research' and bool(dates or re.search(r'version|date|as of|stichtag|fechas',t))
    if history:
        try:
            if len(dates)!=2 or not (date.fromisoformat(dates[0])<date.fromisoformat(dates[1])) or not reference.strip():raise ValueError()
        except (ValueError,TypeError):return block('Saisir une référence publique et deux dates ISO distinctes, en ordre croissant')
    cap='history' if history else ('case' if re.search(r'jurisprudenc|case law|arrets?\b|sentencias?|rechtsprechung',t) else 'law')
    research=tag in ('research','expertise') and not re.search(r'aucune recherche|sans recherche|pieces seules|seules les pieces|no research',t)
    providers=[]
    skip={}
    # Une configuration acceptée pour un autre territoire ou une autre capacité est inopérante.
    for p in obj['connectors']:
        k=p['id']
        st=(tools or {}).get(k,{})
        if not research or paused: reason='pause_ou_hors_tache'
        elif permitted is not None and k not in permitted:reason='hors_selection'
        elif cap not in p['capabilities_to_test']:reason='hors_capacite'
        elif p['network'] and (strict or not connected or re.search(r'sans reseau|aucun envoi|sans envoi|hors ligne|offline',t)):reason='reseau_interdit'
        elif st.get('qualified') is not True or st.get('enabled') is not True or st.get('read_only') is not True:reason='non_qualifie'
        elif c not in st.get('zones',[]) or cap not in st.get('caps',[]):reason='couverture_non_confirmee'
        elif c=='US' and state not in st.get('subzones',[]):reason='etat_non_couvert'
        elif c=='CH' and canton not in st.get('subzones',[]):reason='canton_non_couvert'
        elif providers:reason='une_source_a_la_fois'
        else:
            providers.append(k)
            continue
        skip[k]=reason
    chosen=task['template']
    if vetted and all(vetted.get(k)==v for k,v in dict(approved=True,code=c,task=tag,forum=forum,state=state,canton=canton).items()) and vetted.get('id'):
        chosen=vetted['id']
    no_net=bool(strict or not connected or re.search(r'sans reseau|aucun envoi|sans envoi|hors ligne|offline',t))
    policy='local' if no_net else model_policy
    if paused or tag=='price' or model_policy not in ('local','chatgpt_only','auto') or (strict and model_policy=='chatgpt_only'):policy=None
    if no_net and model_policy=='chatgpt_only':policy=None
    decision=None
    if model_options is not None:
        decision=choose_model(policy,c,tag,model_options)
        if not decision:policy=None
    asks=points(c,tag)
    return dict(status='manuel' if policy is None else 'projet_a_relire',code=c,task=tag,version=obj['version'],model_id=decision,
        origin='mission' if mission else 'dossier' if dossier else 'cabinet',skills=[task['id']],templates=[chosen],
        knowledge=[c+'/'+tag],sources=([e for e in obj['sources'] if e['nom']!='EUR-Lex' or re.search(r'droit de l.union|droit europeen|directive|reglement ue',t)] if research else []),
        providers=providers,discarded=skip,capability=cap if research else None,network=False,model=policy,
        reason='Une spécialité et une trame compatibles. Toute action externe reste soumise au contrôle du logiciel.',checks=asks)
def points(code,tag):
    """Points à vérifier par l'avocat pour un droit et une nature d'acte (affichés avec le plan, ou avec la question d'un plan à préciser)."""
    c=canon(code)
    asks=['version et sources à vérifier']
    if tag=='expertise':asks+=['instance au fond et litige plausible','lieu et objet de la mesure','parties, assureurs et pièces','audience et comparution','mission technique et consignation']
    if tag=='review':asks+=['rôle du client','version et annexes','points communicables']
    if c=='BE':asks+=['langue, région, ressort et matière']
    if c=='ES':asks+=['comunidad autónoma y régimen civil']
    if c=='DE':asks+=['Bundesrecht oder Landesrecht']
    return asks
def choose_model(policy,code,task,options):
    """Sélection interne sur un catalogue qualifié par le serveur. Jamais d'appel réseau.
    Les coûts sont les coûts estimés en micro-euros pour la mission complète.
    La qualification est donnée pour le couple droit / tâche, avec langue et taille.
    """
    if policy not in ('local','auto','chatgpt_only') or not isinstance(options,dict):return None
    budget=options.get('budget')
    tokens=options.get('tokens')
    lang=options.get('lang')
    if type(budget)!=int or budget<0 or type(tokens)!=int or tokens<=0 or not lang:return None
    candidates=[]
    for m in options.get('models') or []:
        if not isinstance(m,dict) or not isinstance(m.get('id'),str) or not m['id']:continue
        if not all(m.get(flag) is True for flag in ('enabled','healthy','allowed')):continue
        if type(m.get('remote'))!=bool:continue
        if m['remote'] and (policy=='local' or options.get('external_ok') is not True):continue
        if policy=='chatgpt_only' and (not m['remote'] or m.get('provider')!='openai'):continue
        if type(m.get('cost'))!=int or not 0<=m['cost']<=budget:continue
        if type(m.get('context'))!=int or m['context']<tokens:continue
        if not isinstance(m.get('profiles'),list) or [code,task,lang] not in m['profiles']:continue
        if type(m.get('quality'))!=int or not 0<=m['quality']<=100:continue
        if type(options.get('minimum'))!=int or not 0<=options['minimum']<=m['quality']:continue
        candidates.append((m['cost'],-m['quality'],m['remote'],m['id']))
    return min(candidates)[3] if candidates else None

def skill_cabinet(desk,nom):
    """5.6.122 : méthode personnelle du cabinet (compétence de portée cabinet, active, portant ce nom) qui remplace la méthode générale
    livrée. Elle reste dans la base du cabinet : le logiciel n'en contient aucune copie (cahier 5.6.122, § 42)."""
    if not nom:return ''
    try:
        from . import competences5632 as C
        C.schema(desk)
        for st in desk.db.execute("SELECT id,active_version FROM skill_state5632 WHERE scope='cabinet' AND enabled=1").fetchall():
            r=desk.db.execute('SELECT name,instructions,origin FROM skills5632 WHERE id=? AND version=?',(st[0],st[1])).fetchone()
            if r and r[0]==nom and r[2]!='builtin' and str(r[1] or '').strip():return str(r[1])
    except Exception:return ''
    return ''

def prepare(desk,matter,instruction,*,access,**context):
    """À appeler depuis un contrôleur serveur authentifié. Ne réalise ni recherche ni génération."""
    from . import juridiction56120 as J, packs56121 as P
    if not matter or access(desk,matter) is not True:return block('Accès au dossier requis')
    cabinet=J.droit_cabinet(desk)
    dossier=J.droit_dossier(desk,matter)
    if not dossier:
        # Distinguer une valeur invalide d'un héritage déclaré.
        try:
            row=desk.db.execute('SELECT droit FROM juridiction56120_dossiers WHERE matter=?',(matter,)).fetchone()
            if row and row[0]:return block('Le droit du dossier est illisible')
        except sqlite3.OperationalError as ex:
            # 5.6.122 (lot CJ3) : table jamais créée (aucun droit réglé sur une fiche) : le dossier suit le cabinet
            if 'no such table' not in str(ex):return block('Impossible de vérifier le droit du dossier')
        except Exception:return block('Impossible de vérifier le droit du dossier')
    autres=_autres_droits(desk,matter,instruction,dossier or cabinet)
    installed=P.codes_installes(desk)
    x=plan(instruction,cabinet=cabinet,dossier=dossier,installed=installed,autres=tuple(autres),**context)
    if not x.get('skills'):return x
    x=_verifier(desk,matter,x,access)
    if not x.get('preview') or not autres:return x
    # 5.6.122 (lot DM, DM3) : une analyse par droit (ressources propres), puis une synthèse ; aucun droit n'est choisi à la place de l'avocat.
    analyses=[dict(code=x['code'],task=x['task'],skills=x['skills'],templates=x['templates'],knowledge=x['knowledge'],sources=x['sources'],
                   checks=x['checks'],preview=x['preview'],preview_hash=x['preview_hash'])]
    for o in autres:
        y=plan(instruction,cabinet=cabinet,dossier=o,installed=installed,autres=tuple([x['code']]+[a for a in autres if a!=o]),**context)
        if y.get('skills'):y=_verifier(desk,matter,y,access)
        if not y.get('preview'):
            return block('Droit %s : %s'%(o,y.get('reason') or 'plan à préciser'))
        if y.get('task')!=x['task']:return block('Droit %s : nature du travail différente, préciser la demande'%o)
        analyses.append(dict(code=y['code'],task=y['task'],skills=y['skills'],templates=y['templates'],knowledge=y['knowledge'],sources=y['sources'],
                             checks=y['checks'],preview=y['preview'],preview_hash=y['preview_hash']))
    x['analyses']=analyses
    x['synthese']=synthese([a['code'] for a in analyses])
    if not any(a['sources'] for a in analyses):x['synthese']['sources_communes']=[]   # travail sans recherche : aucune source ajoutée
    if x['synthese']['sources_communes']:
        noms={s.get('nom') for a in analyses for s in a['sources']}
        x['synthese']['sources_communes']=[s for s in x['synthese']['sources_communes'] if s['nom'] not in noms]
    x['checks']=list(x['checks'])+['analyse distincte pour chaque droit (%s)'%', '.join(a['code'] for a in analyses)]+x['synthese']['points']
    x['preview_hash']=hashlib.sha256(json.dumps([a['preview_hash'] for a in analyses]+[x['synthese']],sort_keys=True).encode()).hexdigest()
    return x

def _autres_droits(desk,matter,instruction,premier):
    """Droits à analyser en plus du premier : le second droit d'un dossier mixte, puis un droit pratiqué par le cabinet que l'instruction
    nomme expressément. Un droit nommé hors des droits déclarés reste un conflit à trancher par l'avocat (aucune analyse ajoutée)."""
    from . import juridiction56120 as J
    out=[]
    try:
        second=J.droit_secondaire_dossier(desk,matter)
        pratiques=set(J.droits_secondaires_cabinet(desk))|({second} if second else set())
    except Exception:return out
    if second:out.append(canon(second))
    t=norm(instruction)
    for expr,code in NOMMES:
        if re.search(expr,t) and code!=canon(premier) and code not in out and any(canon(p)==code for p in pratiques):out.append(code)
    return [o for o in out if o!=canon(premier)]

def synthese(codes):
    """Points de la synthèse pour plusieurs droits : ce qui relève de chacun, puis les points de conflit. Sources de l'UE communes quand
    tous les droits sont ceux d'États membres."""
    ue=all(c in UE for c in codes)
    points=['synthèse : distinguer ce qui relève de chaque droit',
            'conflit : loi applicable au contrat ou à l’obligation'+(' (règlement Rome I ou Rome II)' if ue else ' (règles de conflit du for saisi)'),
            'conflit : juridiction compétente'+(' (règlement Bruxelles I bis)' if ue else ' (règles du for saisi)'),
            'conflit : reconnaissance et exécution de la décision'+(' dans l’Union' if ue else ''),
            'langue des actes et traductions']
    communes=[{'nom':'EUR-Lex','url':'https://eur-lex.europa.eu/'}] if ue else []
    return dict(droits=list(codes),ue=ue,points=points,sources_communes=communes)

def _verifier(desk,matter,x,access):
    from . import packs56121 as P
    c=x['code']
    obj=catalogue()[c]
    origin=P.origine(desk,c)
    if not origin.get('valide') or obj['version']!=origin['version']:return block('Ressources et pack de versions différentes')
    if origin['source']=='importe':
        row=desk.db.execute("SELECT empreinte FROM packs56121_imports WHERE id=? AND etat='accepte'",(origin['import'],)).fetchone()
        if not row or row[0]!=obj['archive']:return block('Catalogue du logiciel à resynchroniser')
    else:
        if P.empreinte_piece((P.RACINE/c/'pack.json').read_bytes())!=obj['manifest']:return block('Contrôler la version du pack livré')
    task=obj['tasks'][x['task']]
    template=P.piece(desk,c,task['template_file'])
    if not template:return block('Trame manquante ou écartée')
    if x['templates'][0]!=task['template']:return block('Charger le modèle validé dans la bibliothèque du cabinet avant de reprendre')
    if access(desk,matter) is not True:return block('Recontrôler les droits du dossier')
    x=dict(x)
    x['preview']={'template':template,'skill':skill_cabinet(desk,task.get('skill_cabinet')) or task['skill'],'knowledge':task['knowledge']}
    x['preview_hash']=hashlib.sha256(json.dumps(x['preview'],sort_keys=True).encode()).hexdigest()
    return x

def price(enterprise,debt,cash,actual,target,*,mode='net',extra_cash=False):
    """Exemple contractuel uniquement. Saisies validées en EUR, valeurs décimales sans séparateur de milliers."""
    items=[enterprise,debt,cash,actual,target]
    if any(v is None or v=='' for v in items):return {'status':'Prix à compléter'}
    if mode not in ('gross','net') or any(not re.fullmatch(r'-?\d{1,15}(?:[.,]\d{1,2})?',str(v)) for v in items):raise ValueError('Définition ou valeur à vérifier')
    ev,gross,treasury,bfr,goal=[Decimal(str(v).replace(',','.')) for v in items]
    net=gross-treasury
    delta=bfr-goal
    expected=ev-net+delta
    other=ev-(net if mode=='net' else gross)+delta+(treasury if extra_cash else 0)
    return dict(status='calcul indicatif',net=str(net),delta=str(delta),expected=str(expected),other=str(other),gap=str(other-expected),double=bool(mode=='net' and extra_cash and treasury))

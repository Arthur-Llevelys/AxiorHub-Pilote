"""Suite HV. Projets produits, pièces vérifiées et recalcul des cessions, sans modèle ni envoi."""
from datetime import date
from decimal import Decimal
import json
from pathlib import PurePosixPath
import re
import sqlite3

from .common import Stop, fold

ERREURS = {
    'droits_modifies': 'Le droit applicable a changé. Relancez la relecture sur la version courante.',
    'trace_incomplete': 'Une source a changé, a été retirée ou reste illisible. Refaire la mesure.',
    'convention_incomplete': 'Confirmez les montants en euros, la date, la clause et chaque justificatif.',
    'cession_interne': 'Contrôle interne non satisfait. Vérifiez le mandat et la version du calcul.',
    'cession_courriel': 'Pour cette reprise, seul le texte calculé peut être déposé dans les brouillons.',
    'cession_changee': 'Le projet ou la mesure a changé. Actualisez la reprise avant de recalculer.',
    'cession_a_recalculer': 'Refaites le contrôle de prix avant de préparer une sortie.',
}


def droits(desk, mid):
    from . import juridiction56120 as J
    return J.droits(desk, mid)


def consigne(codes):
    if 'FI' in codes:
        return 'Finlande · cadrage à relire. Finlex hors ligne, aucune synchronisation. Vérifier les sources et les délais avec un praticien.'
    return ''


def selection_droits(desk, mid, selection):
    from . import juridiction56120 as J
    codes = droits(desk, mid)
    selection['droits'] = codes
    selection['avertissement'] = consigne(codes)
    if len(codes) > 1 or codes[0] != 'FR':
        for x in selection.get('contexte', ()):
            if x['cle'] == 'droit':
                x['valeur'] = ' + '.join(J.libelle(k) for k in codes)
                x['source'] = 'fiche du dossier' if J.droit_dossier(desk,mid) or len(codes)>1 else 'réglage du cabinet'
    if 'FI' in codes:
        for x in selection.get('outils', ()):
            if x['cle'] == 'textes':
                x.update(retenu=False, raison=consigne(codes))
    return selection


def appartient(desk, mid, path):
    from . import confronter56122 as C
    return C._appartient(C._racines(desk), mid, path)


def carte_commune(desk, mid, p, prefix):
    from . import reprise56122 as R
    tag = p.get('etag')
    if not tag or not str(tag).strip() or not p.get('disponible') or not R._table(desk, 'rp56122_reprises'):
        return ''
    try:
        rows = desk.db.execute("""SELECT r.id FROM source_versions5689 v LEFT JOIN rp56122_reprises r
            ON r.version_id=v.version_id AND r.sha256=v.sha256 AND r.dossier=v.matter
            AND r.path=v.path AND r.etat IN ('a_mesurer','a_decider')
            WHERE v.matter=? AND v.path=? AND v.etat='courante' AND v.etag=? LIMIT 2""",
            (mid, p['path'], tag)).fetchall()
    except sqlite3.Error:
        return ''
    return R.lien(prefix, rows[0][0]) if len(rows) == 1 and rows[0][0] else ''


def etat_source(desk, r):
    v = desk.db.execute("""SELECT etat, path, sha256, EXISTS(SELECT 1 FROM source_segments5689
        WHERE version_id=v.version_id AND length(trim(texte))>0) lisible FROM source_versions5689 v
        WHERE version_id=? AND matter=?""", (r['version_id'], r['dossier'])).fetchone()
    if not v or v['etat'] == 'retiree':
        return ['Pièce retirée ou absente du registre. Vérifier le dossier.']
    if v['etat'] != 'courante' or v['sha256'] != r['sha256'] or v['path'] != r['path']:
        return ['Version dépassée. Repartir de la pièce courante.']
    return [] if v['lisible'] else ['Pièce illisible. Vérifier le texte ou demander une nouvelle copie.']


def tracer(desk, tid, mid, fichiers, empreintes):
    """Ne pas attribuer à un travail toutes les pièces présentes le jour de sa production."""
    from . import reprise56122 as R
    if not fichiers:
        return
    sources = {}
    registre = R._table(desk, 'source_versions5689')
    for x in empreintes:
        v = None
        if registre and x.get('version_id'):
            v = desk.db.execute('SELECT * FROM source_versions5689 WHERE matter=? AND version_id=?',
                                (mid, x['version_id'])).fetchone()
            if v and any(x.get(k) and x[k] != v[k] for k in ('path', 'sha256')):
                continue
        elif registre and x.get('path') and x.get('sha256'):
            v = desk.db.execute('SELECT * FROM source_versions5689 WHERE matter=? AND path=? AND sha256=?',
                                (mid, x['path'], x['sha256'])).fetchone()
        s = dict(v) if v else x
        if re.fullmatch('[a-f0-9]{64}', str(s.get('sha256',''))) and appartient(desk, mid, s.get('path')):
            sources[(s['path'], s['sha256'])] = {k:s.get(k,'') for k in ('path','source_id','version_id','sha256')}
    with desk.db:
        desk.db.execute("""CREATE TABLE IF NOT EXISTS hv56122_usages(
            dossier TEXT, travail TEXT, chemin TEXT, document TEXT, version TEXT, sources TEXT,
            PRIMARY KEY(dossier,travail,chemin,version))""")
        for doc in fichiers:
            if doc.get('chemin') and doc.get('document_id') and doc.get('verifie', True):
                desk.db.execute("INSERT OR IGNORE INTO hv56122_usages VALUES (?,?,?,?,?,?)",
                    (mid, tid, doc['chemin'], doc['document_id'], doc.get('version_id') or '', json.dumps(list(sources.values()))))


def usage(desk, r, path, sha):
    from . import reprise56122 as R
    if not R._table(desk, 'hv56122_usages'):
        return {}
    row = desk.db.execute("""SELECT * FROM hv56122_usages WHERE dossier=? AND chemin=?
        ORDER BY rowid DESC LIMIT 1""", (r['dossier'], path)).fetchone()
    if not row:
        return {}
    out = {'travail': row['travail'], 'document': row['document'], 'version': row['version'],
           'libelle': 'Source non attestée dans la production initiale.'}
    for x in json.loads(row['sources']):
        if x['path'] == r['path'] or (x['source_id'] and x['source_id'] == r['source_id']):
            if x['sha256'] != r['sha256']:
                out['alerte'] = 'Une source du projet a changé. Vérifier les passages concernés.'
                out['libelle'] = 'Source utilisée dans la version initiale, puis modifiée.'
            else:
                out['libelle'] = 'Version déjà utilisée pour produire ce document.'
    if R._table(desk,'prepared_items5689'):
        initial = desk.db.execute('SELECT sha256 FROM prepared_items5689 WHERE matter_id=? AND version_id=? AND document_id=? AND path=?',
            (r['dossier'],row['version'],row['document'],path)).fetchone()
        if initial and initial[0]!=sha:
            out['libelle'] += ' Le Word a évolué depuis sa production.'
    return out


def ouvrir_word(desk, prefix, travaux, acteur):
    from . import reprise56122 as R, acces5697, livrables5689 as L
    from urllib.parse import urlencode
    if not travaux or not R._table(desk, 'hv56122_usages') or not R._table(desk, 'prepared_items5689'):
        return travaux
    visibles = acces5697.masques(desk,acteur)
    droits = L.droits_requete()[1]
    resultats = []
    from .bureau56121 import LIGNES
    for i, a in enumerate(travaux):
        if i < LIGNES['relire'] and a.get('nature') == 'document' and a.get('cle'):
            try:
                doc = L.charger(desk, a['cle'], visibles, droits=droits)
                if (doc['production_state']=='verified' and doc['lifecycle']=='current'
                        and not doc['required_right'] and doc['path'].lower().endswith('.docx')
                        and appartient(desk,doc['matter_id'],doc['path'])
                        and desk.db.execute('SELECT 1 FROM hv56122_usages WHERE dossier=? AND document=? AND version=? AND chemin=?',
                            (doc['matter_id'],doc['document_id'],doc['version_id'],doc['path'])).fetchone()):
                    a = dict(a,nature='',cle='',href=prefix+'/documents/edit?'+urlencode(
                        dict(vue='scindee',matter=doc['matter_id'],path=doc['path'])))
            except Stop:
                continue
            except sqlite3.Error:
                pass
        resultats.append(a)
    return resultats


def _montant(s):
    if not isinstance(s,str) or not re.fullmatch(r'-?(?:[0-9]{1,14}|[0-9]{1,3}(?:[ \xa0\u202f][0-9]{3}){1,4})(?:[.,][0-9]{1,2})?',s.strip()):
        raise Stop('convention_incomplete')
    return Decimal(re.sub(r'\s','',s).replace(',','.'))


def _libelle(s):
    if not isinstance(s, str) or not 1 <= len(s.strip()) <= 140 or '\n' in s:
        raise Stop('convention_incomplete')
    return s.strip()


def calcul(data):
    """Le plafond est lu une seule fois. La réponse et les écrits ne reprennent aucune consigne libre."""
    from . import controles56122 as C, reprise56122 as R
    if not isinstance(data, dict) or data.get('confirme') is not True or data.get('devise') != 'EUR':
        raise Stop('convention_incomplete')
    try:
        jour = date.fromisoformat(str(data.get('date'))).isoformat()
    except ValueError:
        raise Stop('convention_incomplete') from None
    clause = _libelle(data.get('clause'))
    entrees = {}
    for cle, _ in (*C.POSTES_PRIX, ('nouvelle_dette','')):
        x = data.get(cle)
        if not isinstance(x,dict):
            raise Stop('convention_incomplete')
        montant = _montant(x.get('montant'))
        if montant < 0 and not cle.startswith('bfr_'):
            raise Stop('convention_incomplete')
        entrees[cle] = dict(montant=str(montant), devise='EUR', date=jour, clause=clause, emplacement=_libelle(x.get('emplacement')))
    plafond = _montant(data.get('plafond'))
    avant = C.controler_prix(entrees)['resultats']
    apres = C.controler_prix(dict(entrees, dette_brute=entrees['nouvelle_dette']), ajout_tresorerie=True)['resultats']
    m, n, autre = (Decimal(x) for x in (avant['expected'], apres['expected'], apres['other']))
    if plafond <= 0 or n < 0 or m < 0 or m == n:
        raise Stop('convention_incomplete')
    # À égalité, communiquer le prix révélerait le montant du mandat.
    autorise = n < plafond
    def eur(x):
        return C._euros(x) + ' €'
    public = eur(n)
    return dict(id=R._sha(json.dumps(entrees,sort_keys=True))[:24], base=entrees,
        avant=eur(m), apres=public, variation=eur(n-m), variante=eur(autre), ecart=eur(autre-n),
        autorise=autorise, variante_hors_mandat=autre >= plafond,
        note='Prix initial %s. Prix corrigé %s. Variation %s. Une seconde addition de la trésorerie donnerait %s (écart %s).' %
             (eur(m), public, eur(n-m), eur(autre), eur(autre-n)),
        clause=('Sous réserve de validation des comptes, le prix indicatif des titres ressort à %s.' % public) if autorise else '',
        courriel={'objet':'Simulation du prix de cession',
                  'corps':'Bonjour,\n\nLe calcul provisoire du prix des titres aboutit à %s, sous réserve de validation des comptes de référence. Cette simulation ne vaut ni offre ni acceptation.\n\nBien cordialement,' % public}
                  if autorise else {'objet':'','corps':''})


PRIX = re.compile(r'\bprix\s+(?:de\s+cession|des\s+(?:titres|actions|parts))\b',re.I)
SOMME = re.compile(r'(?<![\d.,-])(?:\d{1,3}(?:[ \xa0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?(?=\s*(?:€|EUR\b|euros?\b))',re.I)


def recalculer(desk, acteur, rid, data, client=None):
    from . import reprise56122 as R, docx_suivi56122 as D
    r = R._acces(desk, acteur, rid)
    R._ouverte(r)
    if r['etat']=='a_mesurer' or etat_source(desk, r):
        raise Stop('trace_incomplete')
    effet = json.loads(r['effet'])
    if data.get('revision') != R._sha(r['effet']):
        raise Stop('cession_changee')
    c = calcul(data)
    plafond = _montant(data['plafond'])
    ancien = _montant(c['avant'][:-2])
    if not c['autorise']:
        c['avertissement'] = 'Mandat atteint ou dépassé. Clause et courriel bloqués.'
    nouveaux, bases = [], [p for p in effet['passages'] if p['code'] != 'calcul_cession']
    nc = R._client(desk,client)
    for doc in effet['documents']:
        path = doc['chemin']
        if not appartient(desk,r['dossier'],path):
            raise Stop('trace_incomplete')
        raw = nc.download(nc.stat(path))
        if R._sha(raw) != doc['sha']:
            raise Stop('cession_changee')
        depart = R.depart(desk,path)
        for b in D.blocs(raw):
            t = b['text']
            if not PRIX.search(t):
                continue
            hits = list(SOMME.finditer(t))
            if len(hits)!=1 or _montant(hits[0].group())!=ancien or re.search(r'plafond|mandat|maximum|confidentiel',t,re.I):
                c['a_relire'] = True
                continue
            m = hits[0]
            if not c['autorise'] or ancien==plafond or len(nouveaux)>=R.PASSAGES_MAX:
                c['a_relire'] = True
                continue
            proposition = t[:m.start()] + c['apres'][:-2] + t[m.end():]
            key = R._sha(json.dumps([rid, c['id'], doc['sha'], path, b['block_id'], t]))[:24]
            nouveaux.append(dict(id=key, chemin=path, nom=doc['nom'], bloc=b['block_id'], code='calcul_cession',
                lien='calcul', raison='Prix de cession recalculé.', detail='Comparer la clause et les justificatifs.',
                extrait=t, phrase=t, depart=R._depart_proche(depart,t), proposition=proposition,
                conflit=True, depart_connu=depart is not None, calcul=c['id']))
    # Les suggestions automatiques de la mesure de départ restent consultables, sans cumul de deux écritures sur le même bloc.
    c['piece_version'] = r['version_id']
    effet.pop('recalcul_requis',None)
    effet['cession'] = c
    effet['passages'] = nouveaux + bases
    for doc in effet['documents']:
        doc['passages'] = sum(p['chemin']==doc['chemin'] for p in effet['passages'])
    with desk.db:
        ok = desk.db.execute("""UPDATE rp56122_reprises SET effet=?,etat='a_decider',updated=?
            WHERE id=? AND effet=? AND etat=?""", (json.dumps(effet,ensure_ascii=False),R._now(desk),rid,r['effet'],r['etat']))
        if ok.rowcount!=1:
            raise Stop('cession_changee')
    desk.audit('reprise56122_cession', {'reprise':rid, 'passages':len(nouveaux)})
    return {'message':c.get('avertissement') or 'Calcul prêt. Validez séparément les passages, la note et le brouillon.'}


def verifier(desk,r,effet):
    if r['etat']=='a_mesurer' or etat_source(desk,r):
        raise Stop('trace_incomplete')
    if effet.get('recalcul_requis'):
        raise Stop('cession_a_recalculer')
    if 'cession' in effet and not effet['cession']['autorise']:
        raise Stop('cession_interne')


# Ne pas attribuer une page à un paragraphe Word. Les coordonnées désignent le segment importé.
def preuve(desk, mid, s):
    from . import citations56117 as C
    if not s.get('hv_version'):
        return True
    if not appartient(desk,mid,s['chemin']):
        return False
    row = desk.db.execute("""SELECT g.texte FROM source_versions5689 v JOIN source_segments5689 g USING(version_id)
        WHERE v.matter=? AND v.version_id=? AND v.path=? AND v.sha256=? AND v.etat='courante'
        AND g.ordre=? AND g.locator_kind=? AND g.locator=?""",
        (mid,s['hv_version'],s['chemin'],s['sha256'],s['ordre'],s['genre'],s['repere'])).fetchone()
    if not row:
        return False
    t = row[0]
    pos = C.ancrer_texte(t,s['extrait'],s['debut'],s['fin'])
    return pos == (s['debut'],s['fin']) and t[pos[0]:pos[1]] == s['extrait']


def justifie(desk, mid, objection):
    if objection.get('droits_hv') and objection['droits_hv'] != droits(desk,mid):
        return False
    return all(preuve(desk,mid,s) for s in objection.get('preuves',()))


DOUTE = re.compile(r'\b(?:ne permet(?:tent)? pas de (?:trancher|conclure|departager)|(?:deux|plusieurs|2) (?:causes|hypotheses)|origine indeterminee|causes? possibles?|sans pouvoir conclure)\b')
THEME = re.compile(r'\b(?:infiltrations?|humidite|desordres?|raccords?|facades?|etancheite|fuites?)\b')
CAUSE = re.compile(r'\b(?:provien(?:t|nent)|resulte(?:nt)?|imputables?|cause certaine|a pour cause|ont pour cause|est causee? par|sont causees? par|est due? a|sont dues? a)\b')
RESERVE = re.compile(r'\b(?:pourrait|pourraient|hypothese|semble|possible|eventuel|peut|peuvent|a verifier|incertain|pas|aucun|aucune|ni|ne)\b')


def rapprocher(desk, mid, acte, projet=''):
    """Lecture bornée des pièces courantes. Une preuve citée par version, quatre au plus par objection."""
    from . import citations56117 as C, confronter56122 as F, relecture_adverse56122 as RA, reprise56122 as R
    if not R._table(desk,'source_segments5689'):
        return []
    racines = F._racines(desk)
    blocs = [b for b in acte.blocs[:300] if len(b['text']) <= 3000]
    utiles, causes = [], {}
    for b in blocs:
        t = fold(b['text']).lower()
        if THEME.search(t) and CAUSE.search(t) and not RESERVE.search(t):
            causes[b['block_id']] = b
        if re.search(r'\d',t):
            utiles.append(dict(b,simple=b.get('simple',False)))
    if not causes and not utiles:
        return []
    groupes, contextes = {}, []
    while utiles and sum(len(b['text']) for b in utiles) > F.MAX_SOURCE:
        utiles.pop()
    # Une seule lecture du dossier. Les lignes sans aucune donnée pertinente ne sont pas comparées.
    lignes = desk.db.execute("""SELECT v.version_id,v.sha256,v.path,s.ordre,s.locator_kind,s.locator,substr(s.texte,1,8000) AS extrait
        FROM source_versions5689 v JOIN source_segments5689 s USING(version_id)
        WHERE v.matter=? AND v.etat='courante' AND v.categorie NOT IN ('projet','note_recherche','saisie','interne')
        AND v.path<>? ORDER BY v.importe_le DESC,v.version_id,s.ordre LIMIT 240""",(mid,projet))
    for row in lignes:
        if not F._appartient(racines,mid,row['path']):
            continue
        t = row['extrait']
        if not t.strip():
            continue

        def extrait(debut,fin):
            x = t[debut:fin]
            if C.ancrer_texte(t,x,debut,fin) != (debut,fin):
                return None
            return dict(libelle='%s · %s %s · v. %s' % (PurePosixPath(row['path']).name,row['locator_kind'],row['locator'],row['version_id'][:10]),
                chemin=row['path'], extrait=x, hv_version=row['version_id'], sha256=row['sha256'], ordre=row['ordre'],
                repere=row['locator'], genre=row['locator_kind'], debut=debut, fin=fin)
        if causes:
            norm = ' '.join(fold(t).lower().split())
            if THEME.search(norm):
                # Citation dans son contexte, sans inventer une localisation dans le PDF.
                d = DOUTE.search(norm)
                indice = re.search(r'(?i)trancher|conclure|départager|hypothèses|causes|indéterminée',t) if d else re.search(r'(?i)raccord|façade|humidit|infiltration|désordre|fuite',t)
                centre = indice.start() if indice else 0
                x = extrait(max(0,centre-150),min(len(t),centre+280))
                if x and d and DOUTE.search(' '.join(fold(x['extrait']).lower().split())):
                    for key in causes:
                        groupes.setdefault((key,'cause'),[]).append(x)
                elif x:
                    contextes.append(x)
        if utiles and re.search(r'\d',t):
            for a in F.analyser(utiles,t)[0]:
                if not a['extrait']:
                    continue
                pos = C.ancrer_texte(t,a['extrait'])
                if pos:
                    x = extrait(*pos)
                    if x:
                        groupes.setdefault((a['bloc'],a['titre']),[]).append(x)
    out = []
    for (bloc,nom), pieces in groupes.items():
        cause = nom == 'cause'
        uniques = {}
        for s in pieces + (contextes if cause else []):
            uniques.setdefault(s['sha256'],s)
        liste = list(uniques.values())[:4]
        if not liste:
            continue
        ancre = dict(bloc=bloc, extrait=acte.blocs[acte.index[bloc]]['text'])
        question = ('Quel constat permet de départager les causes, et a-t-il été discuté contradictoirement ?' if cause
                    else 'S’agit-il de la même obligation, de la même période et de la version acceptée ?')
        impact = ('L’imputation au défendeur pourrait être contestée. Vérifier si la mission demandée couvre les hypothèses concurrentes.' if cause
                  else 'La portée de la demande ou son montant pourrait changer. Vérifier la priorité des documents.')
        o = RA._objection('affirmation_sans_piece',ancre,detail='Texte retrouvé. Portée à vérifier avec le cabinet.',
              preuves=liste,nature='deduction',objection='La cause est-elle établie ?' if cause else nom,
              raisonnement=question,complement=impact)
        o.update(code='pieces_rapprochees',question=question,effet_demande=impact,appui='a_verifier',
                 id=R._sha(json.dumps([o['id'],[s['hv_version'] for s in liste]]))[:16])
        out.append(o)
    return out

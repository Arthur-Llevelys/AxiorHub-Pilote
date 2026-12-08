"""5.6.118 (lot O, cas 2) : « Rédige les CGV de la société KERVILAC » → un acte complet et définitif, prêt à valider.

Parcours ``acte`` des missions complexes (``parcours5614.ACTE``, A01 à A08), exécuteurs de ce module enregistrés à la fin de ``taches5614`` :

- **A01 Analyser le besoin** (sans modèle) : type d'acte demandé (contrat, protocole, accord de confidentialité, conditions générales B2B ou
  B2C, CGU, CGA, politique de confidentialité), société concernée (fiche Corporate nommée dans la demande ou société unique du dossier).
  « Les CGV » sans autre précision : B2B ou B2C reste une question (A03), jamais un choix présumé.
- **A02 Trame et clauses du cabinet** : trame EFFECTIVE de la bibliothèque (``bibliotheque5639.template`` : texte ou Word personnalisé par le
  cabinet s'il existe), état de la trame au registre (``modeles5684``), clauses par défaut, informations requises, modèle Word du cabinet.
  Une trame livrée à l'état de brouillon est prise comme BASE parce que l'avocat a demandé ce type d'acte ; elle est signalée « à relire ».
- **A03 Questions regroupées** (lot H) : toutes les informations manquantes en une seule carte (``resultat56118.question``), indispensables
  d'abord, clauses en facultatif ; réponses relues dans les décisions de la mission et conservées dans ses réponses (``lot_o``).
- **A04 Droit applicable** : tâche ``recherche`` existante (``legal_research``, références vérifiées seulement), FACULTATIVE : sans
  connecteur, la mission continue et le résultat le dit (« Reste à vérifier »).
- **A05 Rédiger l'acte** : moteur UNIQUE de rédaction des documents (``docrequest520.draft``) sur l'instantané immuable de la trame remplie
  (``[trame:…]``, comme « Rédiger par l'IA » de la bibliothèque), style et règles du cabinet, contexte du dossier, sources juridiques
  vérifiées ; chaque appel au modèle est compté au budget de la mission et précédé du contrôle de mandat.
- **A06 Relire et déposer le Word** : couverture structurelle des articles de la trame (``coverage_report``), mentions à compléter,
  relecture indépendante (``controle5614.review``), Word dans le modèle du cabinet, dépôt journalisé (``taches5614._deposit``) et relu.
- **A07 PDF de l'acte** : fonction commune ``questionnaire56117.pdf_rouvert`` (PDF rouvert et contrôlé, nom libre, registre des livrables).
- **A08 Présenter** : carte commune « Résultat à valider » (``resultat56118.carte``), validation de l'ensemble et correction ciblée par les
  routes existantes ; rien n'est envoyé, signé ni publié.

Aiguillage (une seule voie de rédaction) : une MISSION qui nomme un acte de ces types avec un verbe de production (« rédige les CGV… »,
``parcours5614.detect``) suit ce parcours et rend le paquet complet ; la demande de document de la page Documents (``docrequest520.submit``)
reste la voie rapide d'un projet Word, et les deux passent par le même moteur ``docrequest520.draft`` et les mêmes trames.
"""
from datetime import datetime
import hashlib
import json
import re

from .common import Stop, fold, matter_display

# type → (libellé, trame de la bibliothèque, type de document du cabinet, nature du registre des livrables)
TYPES = {
    'cgv-b2b': ('Conditions générales de vente (professionnels)', 'cgv_b2b', 'conditions_generales', 'conditions_generales'),
    'cgv-b2c': ('Conditions générales de vente (consommateurs)', 'fr_cgv_consommateurs', 'conditions_generales', 'conditions_generales'),
    'cgu': ('Conditions générales d’utilisation', 'fr_cgu_service', 'conditions_generales', 'conditions_generales'),
    'cga': ('Conditions générales d’achat', 'fr_cga_achat', 'conditions_generales', 'conditions_generales'),
    'politique-confidentialite': ('Politique de confidentialité', 'fr_politique_confidentialite', 'politique_confidentialite', 'autre_document'),
    'confidentialite': ('Accord de confidentialité', 'accord_confidentialite', 'contrat', 'contrat'),
    'prestation-b2b': ('Contrat de prestation de services', 'contrat_prestation', 'contrat', 'contrat'),
    'protocole': ('Protocole d’accord', 'protocole_conditions', 'contrat', 'contrat'),
    'contrat': ('Contrat', '', 'contrat', 'contrat'),
}
AMBIGUS = {'cgv': ('cgv-b2b', 'cgv-b2c')}
CHOIX_TYPE = {'cgv-b2b': 'Clients professionnels (CGV B2B)', 'cgv-b2c': 'Consommateurs (CGV B2C)'}
# variable de la trame qui reçoit l'identité de la société concernée (actes unilatéraux seulement : pour un contrat, le côté reste une question)
PARTIE = {'cgv-b2b': 'vendeur', 'cgv-b2c': 'vendeur', 'cgu': 'editeur', 'cga': 'acheteur', 'politique-confidentialite': 'responsable'}
SERVICE = 'mission5614'
PREFIXE = 'acte:'
OUI = ('oui', 'true', '1', 'on')


def _T():
    from . import taches5614
    return taches5614


def _now_iso():
    return _T()._now_iso()


def type_demande(texte):
    """Type d'acte lu dans la demande ('cgv' quand B2B ou B2C n'est pas dit) ; '' si aucun type d'acte n'est nommé."""
    f = ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(texte or '')) + ' '
    if re.search(r' politiques? (?:de )?(?:confidentialite|protection des donnees|donnees personnelles) ', f):
        return 'politique-confidentialite'
    if ' cgu ' in f or ' conditions generales d utilisation ' in f:
        return 'cgu'
    if ' cga ' in f or ' conditions generales d achat ' in f:
        return 'cga'
    if ' cgv ' in f or ' conditions generales ' in f:
        if re.search(r' (?:consommateurs?|particuliers?|grand public|b2c|non professionnels?|vente en ligne|boutique en ligne) ', f):
            return 'cgv-b2c'
        if re.search(r' (?:professionnels?|b2b|entreprises clientes|entre professionnels) ', f):
            return 'cgv-b2b'
        return 'cgv'
    if re.search(r' (?:accord|engagement|contrat) de confidentialite | nda ', f):
        return 'confidentialite'
    if ' protocole ' in f:
        return 'protocole'
    if re.search(r' (?:contrat de prestations?|prestations? de services?) ', f):
        return 'prestation-b2b'
    if re.search(r' (?:contrats?|avenants?) ', f):
        return 'contrat'
    return ''


def libelle_type(code):
    return TYPES[code][0] if code in TYPES else 'Conditions générales de vente (type de clientèle à préciser)' if code == 'cgv' else 'Acte'


# ------------------------------------------------------------------------------------------------ outils communs
def reponses(desk, mission):
    """Réponses de l'avocat aux questions regroupées de la mission (décisions tranchées), plus celles déjà conservées (``lot_o``)."""
    out = dict(((mission.get('answers') or {}).get('lot_o') or {}))
    for r in desk.db.execute("SELECT answer FROM decisions5614 WHERE mission=? AND kind='questions_resultat' AND state='repondue' ORDER BY updated",
                             (mission['id'],)):
        try:
            rep = json.loads(r['answer'] or '{}')
        except ValueError:
            continue
        for k, v in (rep.items() if isinstance(rep, dict) else ()):
            if isinstance(k, str) and k.startswith(('acte:', 'formalite:')) and str(v or '').strip():
                out[k] = str(v).strip()[:400]
    return out


def conserver_reponses(desk, mission, rep):
    """Réponses du lot O conservées dans les réponses de la mission (une décision remplacée ne les fait pas perdre)."""
    row = desk.db.execute('SELECT answers FROM missions5614 WHERE id=?', (mission['id'],)).fetchone()
    answers = json.loads(row['answers'] or '{}') if row else {}
    if answers.get('lot_o') != rep:
        answers['lot_o'] = rep
        desk.db.execute('UPDATE missions5614 SET answers=?,updated=? WHERE id=?', (json.dumps(answers, ensure_ascii=False), _now_iso(), mission['id']))
        desk.db.commit()


def contenu(contents, typ):
    return next((c['contenu'] for c in contents if c['type'] == typ), None)


def contenu_tache(desk, mission, task_type):
    """Dernier résultat actif d'une tâche de la mission, par type (pour la présentation)."""
    T = _T()
    for t in T._tasks(desk, mission['id']):
        if t['task_type'] == task_type and t['artifact']:
            a = T.artifact(desk, t['artifact'])
            if a and a['state'] == 'actif':
                return a['content']
    return None


def presenter(desk, mission, task, carte, extra=None):
    """Présentation commune d'une mission du lot O (acte, formalité) : carte rangée dans le résultat de la tâche, validation demandée sur
    l'empreinte d'ensemble (mêmes routes et même ``_valider_ensemble`` que les conclusions) ; rien n'est envoyé."""
    T = _T()
    package = {'resultat': carte, 'plan_revision': mission.get('plan_revision'), 'profile': mission.get('profile') or '',
               'summary': 'Résultat à valider : %d élément(s)%s' % (len(carte['elements']), (' · ' + carte['resume']) if carte.get('resume') else '')}
    package.update(extra or {})
    desk.db.execute("UPDATE missions5614 SET validation='a_decider',updated=? WHERE id=?", (_now_iso(), mission['id']))
    desk.db.commit()
    T._decision(desk, mission['id'], task['id'], 'validation', 'Résultat prêt à relire : valider l’ensemble (%d élément(s), empreinte %s) ou demander une '
                'correction ciblée.' % (len(carte['elements']), carte['empreinte'][:12]),
                {'empreinte': carte['empreinte'], 'elements': len(carte['elements']), 'plan_revision': mission.get('plan_revision'),
                 'reste': carte['reste_a_verifier'][:10]})
    return package, 'accepte', [], {'route': {'purpose': 'aucun'}}


def element(role, libelle, role_libelle, partie, chemin='', sha256='', **kw):
    """Élément du manifeste (``resultat56118.element``) avec un libellé de rôle propre au parcours (le rôle reste celui de la carte commune)."""
    from . import resultat56118 as R
    e = R.element(role, libelle, partie, chemin, sha256, **kw)
    e['role_libelle'] = role_libelle
    return e


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


# ------------------------------------------------------------------------------------------------ société concernée
def societe(desk, mission):
    """Société de la fiche Corporate nommée dans la demande, sinon la seule société rattachée au dossier ; ``None`` sinon (jamais devinée)."""
    try:
        from . import corporate5636 as co
        co.schema(desk)
        rows = [dict(r) for r in desk.db.execute('SELECT * FROM companies5636 WHERE archived=0 ORDER BY created')]
    except Exception:   # noqa: BLE001 — module Corporate indisponible : aucune société présumée
        return None
    f = ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(mission.get('objective') or '')) + ' '
    nommees = [r for r in rows if r['denomination'].strip() and (' %s ' % re.sub(r'[^a-z0-9]+', ' ', fold(r['denomination'])).strip()) in f]
    du_dossier = [r for r in rows if r['matter'] == mission['matter']]
    choix = [r for r in nommees if r['matter'] == mission['matter']] or nommees
    r = choix[0] if len(choix) == 1 else (du_dossier[0] if not choix and len(du_dossier) == 1 else None)
    if not r:
        return None
    morceaux = ['%s %s' % (r['denomination'], r['forme'])]
    if str(r.get('capital') or '').strip() not in ('', '0'):
        morceaux.append('au capital de %s euros' % r['capital'])
    if r.get('siege'):
        morceaux.append('dont le siège est %s' % r['siege'])
    if r.get('siren'):
        morceaux.append('immatriculée au RCS de %s sous le numéro %s' % (r.get('rcs') or '[À COMPLÉTER : greffe]', r['siren']))
    return {'id': r['id'], 'denomination': r['denomination'], 'forme': r['forme'], 'siren': r.get('siren') or '', 'siege': r.get('siege') or '',
            'matter': r['matter'], 'identite': ', '.join(morceaux), 'source': 'Fiche Corporate de la société'}


# ------------------------------------------------------------------------------------------------ A01
def exec_besoin(desk, mission, task):
    rep = reponses(desk, mission)
    demande = type_demande(mission['objective'])
    choisi = rep.get(PREFIXE + 'type', '') if rep.get(PREFIXE + 'type', '') in AMBIGUS.get(demande, ()) else ''
    code = choisi or demande or 'contrat'
    candidats = list(AMBIGUS.get(code, (code,)))
    soc = societe(desk, mission)
    result = {'type_acte': code if code in TYPES else '', 'type_demande': demande, 'type_libelle': libelle_type(code), 'candidats': candidats,
              'type_a_preciser': code in AMBIGUS, 'societe': soc, 'droit': 'FR', 'langue': 'fr',
              'summary': '%s%s' % (libelle_type(code), (' pour %s' % soc['denomination']) if soc else ' (société non identifiée : à préciser)')}
    return result, 'accepte' if code in TYPES and soc else 'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}}


# ------------------------------------------------------------------------------------------------ A02
def _trame(desk, code, objectif, matter):
    from . import bibliotheque5639 as B, droits56108 as D
    ident = TYPES.get(code, ('', ''))[1]
    if not ident:
        try:
            choix = B.selection(desk, objectif, matter=matter)
            ident = (choix.get('modele') or {}).get('id', '')
        except Exception:   # noqa: BLE001 — sélection impossible : rédaction sans trame (signalée)
            ident = ''
    if not ident:
        return None
    t = B.template(desk, ident)
    try:
        from . import modeles5684
        row = modeles5684.etats(desk).get(ident)
    except Exception:   # noqa: BLE001
        row = None
    etat = (row or {}).get('state') if isinstance(row, dict) else (row['state'] if row else 'draft')
    etat = etat or 'draft'
    brouillon = etat == 'draft' and not D.qualification(t)['selection_assistee']
    return {'type': code, 'id': ident, 'titre': t['titre'], 'etat': etat, 'etat_libelle': D.ETATS.get(etat, etat), 'brouillon_origine': brouillon,
            'origine': t.get('origine', 'axiorhub'), 'personnalise': bool(t.get('personnalise')), 'word': bool(t.get('word')), 'version': t.get('version', 1),
            'variables': [[k, lab, d] for k, lab, d in t['variables']], 'clauses': [[k, lab, bool(on)] for k, lab, on, _ in t['clauses']],
            'fixes': sorted(t.get('fixes') or {}), 'sources': list(t.get('sources') or [])[:8], 'langue': t.get('langue', 'fr'), 'droit': t.get('droit', 'FR')}


def exec_trame(desk, mission, task):
    from . import pilote5613
    T = _T()
    refs, contents = T._inputs(desk, mission, task)
    besoin = contenu(contents, 'cadrage') or {}
    trames, manquantes = [], []
    for code in besoin.get('candidats') or ['contrat']:
        tr = _trame(desk, code, mission['objective'], mission['matter'])
        (trames.append(tr) if tr else manquantes.append(code))
    kind = TYPES.get((besoin.get('candidats') or ['contrat'])[0], TYPES['contrat'])[2]
    row, _ = pilote5613.template_for_kind(desk, kind)
    if not row and kind != 'contrat':
        row, _ = pilote5613.template_for_kind(desk, 'contrat')
    result = {'trames': trames, 'sans_trame': manquantes, 'modele_word': {'id': row['id'], 'label': row['label']} if row else {'id': '', 'label': 'Word générique'},
              'summary': ('Trame : ' + ' / '.join('%s (%s)' % (t['titre'], t['etat_libelle'].lower()) for t in trames)) if trames else
                         'Aucune trame de la bibliothèque pour ce type d’acte : rédaction sur le seul style du cabinet (signalé).'}
    return result, 'accepte' if trames and not manquantes else 'reserves', [], {'route': {'purpose': 'bibliotheque'}}


# ------------------------------------------------------------------------------------------------ A03
def connues(desk, besoin, rep):
    """Valeurs déjà connues : fiche de la société (``bibliotheque5639.prefill``), identité de la société pour la partie unilatérale, réponses."""
    from . import bibliotheque5639 as B
    soc = besoin.get('societe') or {}
    vals = {}
    if soc.get('id'):
        try:
            vals.update({k: {'valeur': v, 'source': soc.get('source', 'Fiche Corporate')} for k, v in B.prefill(desk, soc['id']).items()})
        except Exception:   # noqa: BLE001
            pass
        for code in besoin.get('candidats') or ():
            if PARTIE.get(code):
                vals[PARTIE[code]] = {'valeur': soc['identite'], 'source': soc.get('source', 'Fiche Corporate')}
    vals.setdefault('date_acte', {'valeur': datetime.now().strftime('%d/%m/%Y'), 'source': 'Date du jour'})
    for k, v in rep.items():
        if k.startswith(PREFIXE + 'var:'):
            vals[k[len(PREFIXE) + 4:]] = {'valeur': v, 'source': 'Réponse de l’avocat'}
    return vals


def drapeaux(trame, rep):
    out = {}
    for k, _, on in trame.get('clauses') or ():
        v = rep.get(PREFIXE + 'clause:' + k)
        out[k] = (str(v).lower() in OUI) if v else bool(on)
    return out


def requises(desk, trame, flags):
    """Variables réellement employées par la trame avec ces clauses (lignes actives), hors constantes du modèle."""
    from . import bibliotheque5639 as B
    t = B.template(desk, trame['id'])
    actives = B.apply_conditions(t['texte'], flags)
    tags = []
    for line in actives:
        for m in B.TAG.finditer(line):
            if m.group(1) not in tags and m.group(1) not in (t.get('fixes') or {}):
                tags.append(m.group(1))
    return tags


def exec_questions(desk, mission, task):
    from . import resultat56118 as R
    T = _T()
    refs, contents = T._inputs(desk, mission, task)
    besoin = contenu(contents, 'cadrage') or {}
    tr = contenu(contents, 'inventaire') or {}
    rep = reponses(desk, mission)
    trames = tr.get('trames') or []
    choisi = rep.get(PREFIXE + 'type', '')
    ambigu = besoin.get('type_a_preciser') and choisi not in [t['type'] for t in trames]
    retenues = trames if ambigu else ([t for t in trames if t['type'] == choisi] or trames[:1])
    vals = connues(desk, besoin, rep)
    questions = []
    if ambigu:
        questions.append(R.question(PREFIXE + 'type', 'Clientèle visée par ces conditions générales de vente', 'indispensable',
                                    [{'valeur': t['type'], 'libelle': CHOIX_TYPE.get(t['type'], libelle_type(t['type']))} for t in trames],
                                    etape='Analyse du besoin', type_='choix',
                                    aide='Les CGV entre professionnels et les CGV aux consommateurs n’obéissent pas aux mêmes règles : la trame en dépend.'))
    besoins = {}
    for t in retenues:
        flags = drapeaux(t, rep)
        labels = {k: lab for k, lab, _ in t['variables']}
        defauts = {k: d for k, _, d in t['variables']}
        for k in requises(desk, t, flags):
            if k in vals or str(defauts.get(k) or '').strip():
                continue
            besoins.setdefault(k, {'libelle': labels.get(k, k.replace('_', ' ')), 'types': []})['types'].append(t['type'])
    for k, b in besoins.items():
        commun = len(b['types']) == len(retenues)
        questions.append(R.question(PREFIXE + 'var:' + k, b['libelle'], 'indispensable' if commun else 'facultatif', etape='Rédaction de l’acte',
                                    aide='' if commun else 'Seulement pour : ' + ', '.join(libelle_type(x) for x in b['types']) + '.'))
    if not ambigu and retenues:
        for k, lab, on in retenues[0].get('clauses') or ():
            if PREFIXE + 'clause:' + k not in rep:
                questions.append(R.question(PREFIXE + 'clause:' + k, 'Clause : ' + lab, 'facultatif',
                                            [{'valeur': 'oui', 'libelle': 'Oui'}, {'valeur': 'non', 'libelle': 'Non'}], valeur='oui' if on else 'non',
                                            etape='Clauses de l’acte', type_='choix', aide='Par défaut : %s.' % ('retenue' if on else 'non retenue')))
    if any(q['niveau'] == 'indispensable' for q in questions):
        raise T.Decision('questions_resultat', 'Informations à préciser pour rédiger l’acte (%d) : %s' % (
            sum(1 for q in questions if q['niveau'] == 'indispensable'), ' ; '.join(q['libelle'] for q in questions if q['niveau'] == 'indispensable')[:400]),
            {'questions': questions, 'task': task['code']})
    conserver_reponses(desk, mission, rep)
    t = retenues[0] if retenues else None
    restantes = [q['libelle'] for q in questions if q['niveau'] == 'facultatif' and q['id'].startswith(PREFIXE + 'var:')]
    code = t['type'] if t else (besoin.get('type_acte') or 'contrat')
    result = {'type_acte': code, 'type_libelle': libelle_type(code), 'trame': t['id'] if t else '', 'valeurs': {k: v for k, v in vals.items()},
              'clauses': drapeaux(t, rep) if t else {}, 'non_renseignees': restantes,
              'summary': '%s : %d information(s) connue(s)%s' % (libelle_type(code), len(vals), (', %d laissée(s) à compléter' % len(restantes)) if restantes else '')}
    return result, 'accepte' if not restantes else 'reserves', [], {'route': {'purpose': 'decision_avocat'}}


# ------------------------------------------------------------------------------------------------ A05
def _legal(recherche):
    sources = []
    for n, s in enumerate((recherche or {}).get('sources_juridiques') or [], 1):
        sources.append({'id': 'L%d' % n, 'statut': 'verifiee', 'type': str(s.get('kind') or ''), 'titre': str(s.get('title') or s.get('reference') or '')[:300],
                        'reference': str(s.get('reference') or '')[:200], 'juridiction': str(s.get('court') or ''), 'date': str(s.get('date') or ''),
                        'extrait': str(s.get('exact_excerpt') or '')[:1500]})
    return {'sources': sources} if sources else None


def _instantane(desk, mission, t, eff):
    """Instantané immuable de la trame remplie (``bibliotheque5639_trames``), relié à la mission (protégé de la purge)."""
    from . import bibliotheque5639 as B
    B.schema(desk)
    texte = eff['texte']
    if len(texte) > B.LIMIT_TRAME:
        raise Stop('trame_trop_longue')
    jeton = _sha('acte56118|%s|%s' % (mission['id'], _sha(texte)))[:16]
    desk.db.execute('INSERT OR IGNORE INTO bibliotheque5639_trames(jeton, modele, titre, langue, texte, created, droit, source, version, empreinte, '
                    'empreinte_source, sections) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (jeton, t['id'], t['titre'], t['langue'], texte, B._now(), t['droit'], eff['source'], str(eff['version']), _sha(texte),
                     eff['empreinte_source'], json.dumps(eff['sections'], ensure_ascii=False)))
    desk.db.execute('INSERT OR IGNORE INTO bibliotheque5642_liens(jeton, demande, created) VALUES(?,?,?)', (jeton, 'mission5614:' + mission['id'], B._now()))
    desk.db.commit()
    return jeton


def exec_redaction(desk, mission, task):
    from . import bibliotheque5639 as B, docrequest520 as DR
    from .document_projects import _dav
    T = _T()
    refs, contents = T._inputs(desk, mission, task)
    q = contenu(contents, 'reponse') or {}
    recherche = contenu(contents, 'recherche')
    code = q.get('type_acte') or 'contrat'
    libelle, _, kind, _ = TYPES.get(code, TYPES['contrat'])
    matter = T._matter(desk, mission['matter'])
    consignes = ' '.join(str(x)[:400] for x in (mission.get('extra_instructions') or [])[-5:])
    trame = None
    if q.get('trame'):
        t = B.template(desk, q['trame'])
        data = {k: v['valeur'] for k, v in (q.get('valeurs') or {}).items()}
        data.update({'clause_' + k: bool(v) for k, v in (q.get('clauses') or {}).items()})
        eff = B.effective(desk, t, data)
        jeton = _instantane(desk, mission, t, eff)
        trame = {'id': t['id'], 'titre': t['titre'], 'jeton': jeton, 'empreinte': _sha(eff['texte']), 'sections': eff['sections'], 'source': eff['source']}
        demande = ('Rédige « %s » pour %s, en suivant la trame de la bibliothèque AxiorHub [trame:%s] : conserve sa structure (%d section(s) attendue(s)) '
                   'et les clauses retenues, reprends telles quelles les informations données par l’avocat, laisse apparentes les mentions à compléter, '
                   'sans rien inventer. Demande de l’avocat : %s%s') % (libelle, matter_display(matter), jeton, len(eff['sections']), mission['objective'],
                                                                         (' Consignes de l’avocat : ' + consignes) if consignes else '')
    else:
        demande = ('Rédige « %s » complet et définitif pour %s, sur le style du cabinet, sans rien inventer ; mentions manquantes en [À COMPLÉTER : …]. '
                   'Demande de l’avocat : %s%s') % (libelle, matter_display(matter), mission['objective'], (' Consignes de l’avocat : ' + consignes) if consignes else '')
    client = _dav(desk)
    try:
        ctx, _notes = DR.context(desk, matter, demande, dav=client, fonction='document_drafting')
    except Stop:
        ctx = {'dossier': matter_display(matter), 'client': matter.get('client_name', ''), 'fichiers': [], 'extraits': [], 'courriels': [], 'agenda': [],
               'faits': [], 'pieces_jointes': [], 'notes': ['Contexte du dossier illisible : rédaction sur la trame et les réponses de l’avocat seulement.']}
    ctx['reponses_de_l_avocat'] = [{'information': k, 'valeur': v['valeur'], 'source': v['source']} for k, v in (q.get('valeurs') or {}).items()][:40]

    def avant_appel():
        T._mandate_check(desk, mission, task, task.get('generation'))
        T._count_call(desk, mission, task)
    doc = DR.draft(desk, demande, kind, ctx, matter_id=mission['matter'], legal=_legal(recherche), avant_appel=avant_appel)
    T._mandate_check(desk, mission, task, task.get('generation'))
    paras = [p for p in doc.get('paragraphes') or [] if str(p.get('texte', '')).strip()]
    if not paras:
        raise Stop('acte_vide')
    couverture = B.coverage_report(desk, demande, {'paragraphes': paras}) if trame else {'statut': 'sans_objet', 'absentes': [], 'vides': [], 'citees_seulement': []}
    ecarts = couverture.get('absentes', []) + couverture.get('citees_seulement', []) + couverture.get('vides', [])
    result = {'titre': str(doc.get('titre') or libelle)[:200], 'nom_fichier': str(doc.get('nom_fichier') or '')[:120], 'paragraphes': paras,
              'a_completer': list(doc.get('a_completer') or [])[:40], 'faits_a_verifier': list(doc.get('faits_a_verifier') or [])[:30],
              'sources': list(doc.get('sources') or [])[:60], 'text': '\n'.join(str(p['texte']) for p in paras), 'type_acte': code, 'trame': trame,
              'demande': demande, 'couverture': couverture, 'redaction': doc.get('redaction', 'un_seul_tenant'),
              'summary': '%s rédigé : %d paragraphe(s)%s%s' % (libelle, len(paras), (', %d mention(s) à compléter' % len(doc.get('a_completer') or [])) if doc.get('a_completer') else '',
                                                             (', %d article(s) de la trame à reprendre' % len(ecarts)) if ecarts else '')}
    outcome = 'accepte' if not result['a_completer'] and not ecarts else 'reserves'
    return result, outcome, [], {'route': {'purpose': 'document_drafting'}, 'couverture': couverture.get('statut')}


# ------------------------------------------------------------------------------------------------ A06
MENTION = re.compile(r'\[(?:À COMPLÉTER|À VÉRIFIER|A COMPLETER|A VERIFIER)[^\]]*\]')


def exec_relecture(desk, mission, task):
    from . import controle5614, pilote5613
    from .docrequest520 import build_docx
    T = _T()
    refs, contents = T._inputs(desk, mission, task)
    red = contenu(contents, 'section')
    if not red:
        raise Stop('acte_a_rediger')
    code = red.get('type_acte') or 'contrat'
    libelle, _, kind, _ = TYPES.get(code, TYPES['contrat'])
    matter = T._matter(desk, mission['matter'])
    doc = {'titre': red['titre'], 'nom_fichier': red.get('nom_fichier') or red['titre'], 'paragraphes': red['paragraphes'], 'sources': [], 'a_completer': red.get('a_completer', [])}
    row, raw = pilote5613.template_for_kind(desk, kind)
    if not row and kind != 'contrat':
        row, raw = pilote5613.template_for_kind(desk, 'contrat')
    template, data = {'id': '', 'label': 'Word générique'}, b''
    if row:
        try:
            data = pilote5613.build_from_template(desk, raw, doc, {}, mission['objective'], matter, internal_notes=False)
            template = {'id': row['id'], 'label': row['label'], 'sha256': row.get('sha256', '') if isinstance(row, dict) else ''}
        except Stop as ex:
            template = {'id': '', 'label': 'Word générique (modèle « %s » inutilisable : %s)' % (row['label'], ex)}
    if not data:
        data = build_docx(doc, {}, mission['objective'], internal_notes=False)
    text = red['text']
    sources = []
    if (red.get('trame') or {}).get('jeton'):
        r = desk.db.execute('SELECT texte FROM bibliotheque5639_trames WHERE jeton=?', (red['trame']['jeton'],)).fetchone()
        if r:
            sources.append({'id': 'trame', 'path': 'trame de la bibliothèque', 'text': r['texte']})
    report = controle5614.review(desk, text, sources, kind, mission['matter'], pieces=None, profile_kind=kind)
    cov = red.get('couverture') or {}
    for titre in (cov.get('absentes') or []) + (cov.get('citees_seulement') or []) + (cov.get('vides') or []):
        report['reserves'].append('Article de la trame à reprendre : %s' % titre)
    if report['reserves'] and report['outcome'] == 'reussi':
        report['outcome'] = 'reserves'
    soc = (contenu_tache(desk, mission, 'acte_besoin') or {}).get('societe') or {}
    deposit = T._deposit(desk, mission, task, data, '%s - %s' % (libelle, soc.get('denomination') or matter_display(matter))[:80])
    mentions = []
    for m in MENTION.finditer(text):
        if m.group(0) not in mentions:
            mentions.append(m.group(0))
    control_sheet = {'objet': 'Fiche de contrôle AxiorHub (séparée du document)', 'modele': template, 'controle': report['summary'], 'defauts': report['defects'][:60],
                     'reserves': report['reserves'], 'a_completer': (list(red.get('a_completer') or []) + [x for x in mentions if x not in (red.get('a_completer') or [])])[:30],
                     'couverture': cov.get('statut', ''), 'trame': red.get('trame')}
    result = {'path': deposit['path'], 'sha256': deposit['sha256'], 'url': deposit.get('url', ''), 'template': template, 'control': report, 'control_sheet': control_sheet,
              'text': text, 'titre': red['titre'], 'type_acte': code, 'mentions': mentions[:40],
              'summary': 'Word déposé et relu : %s · %s' % (deposit['path'].rsplit('/', 1)[-1], report['summary'])}
    outcome = {'reussi': 'accepte', 'reserves': 'reserves', 'bloque': 'bloque', 'indisponible': 'reserves'}[report['outcome']]
    return result, outcome, [], {'route': {'purpose': 'control'}, 'control_outcome': report['outcome']}


# ------------------------------------------------------------------------------------------------ A07
def exec_pdf(desk, mission, task):
    """PDF de l'acte par la fonction commune ``pdf_rouvert`` ; même Word et même révision : même PDF (journal d'opérations) ; LibreOffice absent :
    non produit, signalé dans « Reste à vérifier »."""
    from .document_projects import _dav
    from .questionnaire56117 import pdf_rouvert
    T = _T()
    refs, contents = T._inputs(desk, mission, task)
    relu = contenu(contents, 'assemblage')
    if not relu:
        raise Stop('acte_a_relire')
    code = relu.get('type_acte') or 'contrat'
    libelle, _, _, nature = TYPES.get(code, TYPES['contrat'])
    key = _sha('pdfacte56118|%s|%s|%s|%d' % (mission['id'], task['id'], relu['sha256'], T._revision_partie(mission, 'acte_pdf')))[:32]
    op = desk.db.execute('SELECT * FROM ops5614 WHERE id=?', (key,)).fetchone()
    client = _dav(desk)
    if op and op['state'] == 'confirme':
        out = json.loads(op['detail'] or '{}')
    else:
        try:
            docx = client.download(client.stat(relu['path']))
        except Stop as ex:
            raise Stop('word_introuvable:' + str(ex)[:60]) from None
        if _sha(docx) != relu['sha256']:
            raise Stop('word_modifie_depuis_la_relecture')
        lignes = [l.strip() for l in str(relu.get('text') or '').splitlines() if 3 <= len(l.strip()) <= 90 and not MENTION.search(l)]
        valeurs = {'ligne_%d' % i: l for i, l in enumerate(lignes[:4])}
        T._mandate_check(desk, mission, task, task.get('generation'))
        matter = T._matter(desk, mission['matter'])
        out = pdf_rouvert(desk, client, docx, relu['path'], valeurs, livrable={
            'service': SERVICE, 'objet': '%s:acte_pdf' % mission['id'], 'matter': mission['matter'], 'kind': nature, 'title': '%s (PDF)' % libelle,
            'owner': str(mission.get('owner') or ''), 'provenance': {'producteur': SERVICE, 'mission': mission['id'], 'docx': relu['path'], 'docx_sha256': relu['sha256']},
            'label': '%s (PDF, %s)' % (libelle, matter_display(matter)[:60])})
        if out.get('pdf_chemin') and out.get('etat_pdf') in ('verifie', 'a_relire'):
            out['apercu'] = T._texte_pdf(client.download(client.stat(out['pdf_chemin'])), 600)
            desk.db.execute('INSERT OR REPLACE INTO ops5614 VALUES(?,?,?,?,?,?,?,?,?,?)', (key, mission['id'], task['id'], 'pdf_acte', 'confirme', out['pdf_sha256'],
                                                                                         out['pdf_chemin'], json.dumps(out, ensure_ascii=False), _now_iso(), _now_iso()))
            desk.db.commit()
    etat = out.get('etat_pdf', 'indisponible')
    result = {'path': out.get('pdf_chemin', ''), 'sha256': out.get('pdf_sha256', ''), 'pages': out.get('pdf_pages', 0), 'etat_pdf': etat, 'controle': out.get('controle_pdf', {}),
              'livrable': out.get('livrable', ''), 'apercu': out.get('apercu', ''), 'word_sha256': relu['sha256'],
              'summary': {'verifie': 'PDF rouvert et contrôlé', 'a_relire': 'PDF rouvert : un passage attendu non retrouvé', 'a_verifier': 'PDF écrit, relecture à vérifier',
                          'indisponible': 'PDF non produit (LibreOffice absent ou conversion impossible)', 'non_conforme': 'PDF illisible : non retenu'}.get(etat, etat)}
    return result, 'accepte' if etat == 'verifie' else 'reserves', [], {'route': {'purpose': 'conversion_locale'}, 'etat_pdf': etat}


# ------------------------------------------------------------------------------------------------ A08
def exec_presentation(desk, mission, task):
    from . import resultat56118 as R
    T = _T()
    relu = contenu_tache(desk, mission, 'acte_relecture')
    if not relu:
        raise Stop('acte_a_relire')
    tasks = T._tasks(desk, mission['id'])
    red = contenu_tache(desk, mission, 'acte_redaction') or {}
    pdf = contenu_tache(desk, mission, 'acte_pdf') or {}
    tr = contenu_tache(desk, mission, 'acte_trame') or {}
    q = contenu_tache(desk, mission, 'acte_questions') or {}
    besoin = contenu_tache(desk, mission, 'acte_besoin') or {}
    code = relu.get('type_acte') or 'contrat'
    libelle = libelle_type(code)
    control = relu.get('control') or {}
    elements = [element('acte_word', '%s (Word)' % libelle, 'Acte (Word)', 'acte_texte', relu['path'], relu['sha256'], apercu=relu.get('text', ''),
                        etat='pret' if control.get('outcome') in ('reussi', 'reserves') else 'a_verifier', motif=control.get('summary', '')[:300],
                        origine='Modèle : ' + str((relu.get('template') or {}).get('label', '')))]
    reste = []
    if pdf.get('path'):
        elements.append(element('acte_pdf', '%s (PDF rouvert)' % libelle, 'Acte (PDF rouvert)', 'acte_pdf', pdf['path'], pdf['sha256'],
                                pages=pdf.get('pages', 0), apercu=pdf.get('apercu', ''), etat='pret' if pdf.get('etat_pdf') == 'verifie' else 'a_verifier',
                                motif=pdf.get('summary', '')))
    else:
        elements.append(element('acte_pdf', '%s (PDF)' % libelle, 'Acte (PDF)', 'acte_pdf', etat='indisponible', motif=pdf.get('summary', 'non produit')))
    if pdf.get('etat_pdf') != 'verifie':
        reste.append('PDF de l’acte : %s.' % (pdf.get('summary') or 'non produit'))
    for t in tr.get('trames') or []:
        if t.get('id') == q.get('trame') and (t.get('brouillon_origine') or t.get('etat') != 'validated'):
            reste.append('Trame « %s » : %s%s ; relisez chaque clause.' % (t['titre'], t['etat_libelle'].lower(),
                                                                         ' (trame livrée avec AxiorHub, jamais relue par le cabinet)' if t.get('brouillon_origine') else ''))
    if tr.get('sans_trame'):
        reste.append('Aucune trame de la bibliothèque pour ce type d’acte : structure à vérifier entièrement.')
    if not besoin.get('societe'):
        reste.append('Société concernée non identifiée dans les fiches Corporate : vérifiez l’identité reprise dans l’acte.')
    for lab in q.get('non_renseignees') or []:
        reste.append('Information non fournie, laissée à compléter : %s.' % lab)
    rech_tache = next((t for t in tasks if t['task_type'] == 'recherche'), None)
    rech = (T.artifact(desk, rech_tache['artifact']) or {}).get('content') if rech_tache and rech_tache['artifact'] else None
    if not (rech or {}).get('verified_count'):
        reste.append('Aucune référence juridique vérifiée par un connecteur (%s) : les textes cités dans l’acte restent à vérifier à sa date.' % (
            (rech or {}).get('summary') or 'connecteurs absents ou mode local strict'))
    for x in (relu.get('control') or {}).get('reserves', [])[:10]:
        reste.append('Contrôle : ' + str(x))
    if control.get('defects'):
        reste.append('Contrôle : %d défaut(s) relevé(s) (détail dans la fiche de contrôle).' % len(control['defects']))
    for x in (relu.get('control_sheet') or {}).get('a_completer', [])[:12]:
        reste.append('À compléter dans l’acte : ' + str(x))
    for x in (red.get('faits_a_verifier') or [])[:5]:
        reste.append('Donnée à vérifier : %s' % (x.get('valeur') if isinstance(x, dict) else x))
    reste.append('L’acte reste un projet : vous le validez, puis vous le signez, le publiez ou le transmettez vous-même.')
    soc = besoin.get('societe') or {}
    from .citations56119 import sources_de_mission   # 5.6.119 (lot C, C1) : références de l'acte contrôlées contre les sources récupérées
    controle = {'texte': relu.get('text', ''), 'sources': sources_de_mission({'recherche': [rech] if rech else []})}
    carte = R.carte(R.TITRE, elements, reste, parties=T._parties(tasks), etat='a_valider', source='mission5614', objet=mission['id'],
                    resume='%s — %s' % (libelle, soc.get('denomination') or matter_display(T._matter(desk, mission['matter']))), controle=controle)
    return presenter(desk, mission, task, carte, {'word': {'path': relu['path'], 'sha256': relu['sha256'], 'url': relu.get('url', '')},
                                                  'control': control.get('summary', ''), 'control_sheet': relu.get('control_sheet')})


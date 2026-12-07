"""5.6.118 (lot O, cas 3) : « Prépare le transfert de siège de ZORVAL » → une formalité complétée, prête à valider.

Parcours ``formalite`` des missions complexes (``parcours5614.FORMALITE``, F01 à F06), exécuteurs enregistrés à la fin de ``taches5614`` :

- **F01 Identifier la formalité** : transfert de siège (seule formalité préremplie dans cette version), société de la fiche Corporate,
  opération « Transfert de siège » EXISTANTE (aucune opération n'est créée par la mission : sans elle, une question le dit), formalité préparée
  sur cette opération par ``formalites56109.preparer`` (aucune connexion, aucun effet), profil du Guichet unique relié au profil de site K1
  (``formalites56109.profil_site``). Une reprise réutilise la même formalité.
- **F02 Pièces requises** : décision signée, statuts à jour, justificatif du siège, attestation de parution, pouvoir (facultatif) retrouvés
  dans le dossier par leur nom ; PDF seulement, joints dans leurs octets exacts (``formalites56109.piece`` : chemin, version, SHA-256). Plusieurs
  fichiers possibles : le plus récent est retenu d'office et signalé ; une pièce absente reste dans « Reste à vérifier », jamais cachée.
- **F03 Données de la formalité** : tableau sourcé de ``formalites56109`` ; une valeur de l'opération retrouvée dans une pièce jointe devient
  « vérifiée » avec sa source (pièce, page) ; une donnée manquante est posée en question regroupée (lot H) ; la réponse de l'avocat est
  enregistrée « vérifiée », source « Réponse de l'avocat dans la mission ».
- **F04 Remplir sur le Guichet unique** : étape du navigateur CONFIÉE à un poste appairé (``delegation56118.demander``) : consigne tirée du
  profil K1 (remplir, téléverser, enregistrer le récapitulatif ; jamais signer, soumettre ni payer). Sans poste : « En attente d'un poste
  connecté » — le reste du paquet est prêt. Même formalité et mêmes données : même étape (clé stable), jamais une seconde.
- **F05 Contrôler le récapitulatif** : le récapitulatif enregistré par la séance du poste (chemin transmis par le reçu, contenu relu par le
  serveur dans le dossier) est comparé aux données vérifiées et aux pièces (``formalites56109.synthese``) ; chaque écart est montré.
- **F06 Présenter** : carte commune « Résultat à valider ». La signature, la soumission et le paiement restent à l'avocat (lots O2 et K1).

Le reçu du poste (``delegation56118.deposer_recu``) relance seulement F04 et ce qui en dépend (``apres_recu``) ; une correction ciblée le fait
aussi. Rien n'est soumis, signé ni payé par le logiciel.
"""
from datetime import datetime
import hashlib
import json
import re

from .common import Stop, fold, matter_display, under

PREFIXE = 'formalite:'
NATURE = 'inpi:modification'
PROFIL = 'inpi_guichet_unique'
SIEGE = re.compile(r'\btransferts? (?:du |de )?siege\b|\bsiege social\b|\bchangement de siege\b|\bdemenagement du siege\b')
# rubrique → (libellé, motif du nom de fichier, obligatoire) — dans l'ordre d'attribution (le plus spécifique d'abord)
REQUIS = (
    ('annonce_legale', 'Attestation de parution de l’annonce légale', r'\b(?:annonce|parution|jal|journal d annonces)\b', True),
    ('justificatif_siege', 'Justificatif de jouissance des nouveaux locaux (bail, attestation de domiciliation)',
     r'\b(?:bail|domiciliation|jouissance|justificatif (?:de |du )?siege|attestation de siege)\b', True),
    ('statuts', 'Statuts mis à jour (certifiés conformes)', r'\bstatuts?\b', True),
    ('pouvoir', 'Pouvoir du déclarant ou du mandataire', r'\b(?:pouvoir|mandat)\b', False),
    ('decision', 'Procès-verbal de la décision de transfert (signé)', r'\b(?:pv|proces verbal|decisions?|assemblee|ag|age|deliberation)\b', True),
)
FACULTATIFS = ('mandat',)
EXCLUS = (' pieces recuperees ', ' axiorhub brouillons ')   # pages du navigateur et projets d'AxiorHub : jamais des pièces de la formalité
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')


def _T():
    from . import taches5614
    return taches5614


def _A():
    from . import actes56118
    return actes56118


def _F():
    from . import formalites56109
    return formalites56109


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def _norm(texte):
    return ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or ''))).strip() + ' '


def _contenu(contents, typ):
    return next((c['contenu'] for c in contents if c['type'] == typ), None)


def _precedent(desk, task):
    """Dernier résultat publié de cette tâche (même remplacé) : une reprise réutilise la formalité déjà préparée."""
    row = desk.db.execute("SELECT content FROM artifacts5614 WHERE task=? AND state IN ('actif','remplace') ORDER BY version DESC LIMIT 1", (task['id'],)).fetchone()
    return json.loads(row['content']) if row else {}


def _refus(ex):
    detail = getattr(ex, 'detail', None) or {}
    return '; '.join('%s : %s' % (k, v) for k, v in detail.items())[:300] if detail else str(ex)


# ------------------------------------------------------------------------------------------------ F01
def _operations(desk, cid):
    try:
        rows = desk.db.execute("SELECT id, kind, data, state, created FROM operations5636 WHERE company=? AND kind='siege' ORDER BY created DESC", (cid,)).fetchall()
    except Exception:   # noqa: BLE001 — table absente : aucune opération
        return []
    out = []
    for r in rows:
        if str(r['state']) in ('abandonnee', 'annulee', 'abandon'):
            continue
        d = json.loads(r['data'] or '{}')
        out.append({'id': r['id'], 'etat': r['state'], 'nouveau_siege': str(d.get('nouveau_siege') or ''), 'date_effet': str(d.get('date_effet') or ''),
                    'cree_le': r['created']})
    return out


def exec_cadrage(desk, mission, task):
    from . import resultat56118 as R
    T, A, F = _T(), _A(), _F()
    if not SIEGE.search(_norm(mission['objective'])):
        raise Stop('formalite_non_couverte_transfert_de_siege_seulement')
    rep = A.reponses(desk, mission)
    acteur = T._acteur_mission(desk, mission)
    soc = A.societe(desk, mission)
    if not soc and rep.get(PREFIXE + 'societe'):
        try:
            row = desk.db.execute('SELECT denomination FROM companies5636 WHERE id=?', (rep[PREFIXE + 'societe'],)).fetchone()
        except Exception:   # noqa: BLE001
            row = None
        soc = A.societe(desk, {**mission, 'objective': row['denomination']}) if row else None
    if not soc:
        try:
            rows = desk.db.execute("SELECT id, denomination, forme FROM companies5636 WHERE archived=0 ORDER BY (matter=?) DESC, denomination LIMIT 8",
                                   (mission['matter'],)).fetchall()
        except Exception:   # noqa: BLE001
            rows = []
        if not rows:
            raise Stop('societe_corporate_absente_creez_la_fiche_de_la_societe')
        raise T.Decision('questions_resultat', 'Société concernée par la formalité à préciser.', {'task': task['code'], 'questions': [R.question(
            PREFIXE + 'societe', 'Société dont le siège est transféré', 'indispensable', [{'valeur': r['id'], 'libelle': '%s %s' % (r['denomination'], r['forme'])} for r in rows],
            etape='Identifier la formalité', type_='choix')]})
    ops = _operations(desk, soc['id'])
    choisie = next((o for o in ops if o['id'] == rep.get(PREFIXE + 'operation')), None) or (ops[0] if len(ops) == 1 else None)
    if not choisie:
        if ops:
            sugg = [{'valeur': o['id'], 'libelle': 'Transfert vers %s (effet le %s)' % (o['nouveau_siege'] or 'adresse à compléter', o['date_effet'] or 'date à compléter')}
                    for o in ops[:6]]
            aide = 'Plusieurs opérations « Transfert de siège » existent pour cette société : choisissez celle de la formalité.'
        else:
            sugg = [{'valeur': 'reprendre', 'libelle': 'Opération créée dans Corporate : reprendre'}]
            aide = ('Aucune opération « Transfert de siège » n’existe pour %s : créez-la dans Corporate (société, Transfert de siège), puis reprenez. '
                    'La mission ne crée jamais l’opération elle-même.' % soc['denomination'])
        raise T.Decision('questions_resultat', 'Opération de transfert de siège à désigner pour %s.' % soc['denomination'], {'task': task['code'], 'questions': [R.question(
            PREFIXE + 'operation', 'Opération Corporate « Transfert de siège » de %s' % soc['denomination'], 'indispensable', sugg, etape='Identifier la formalité',
            type_='choix', aide=aide)]})
    prev = _precedent(desk, task)
    fid = ''
    if prev.get('formalite') and prev.get('operation') == choisie['id']:
        row = desk.db.execute('SELECT id FROM formalites56109 WHERE id=?', (prev['formalite'],)).fetchone() if _table(desk, 'formalites56109') else None
        fid = row['id'] if row else ''
    if not fid:
        T._mandate_check(desk, mission, task, task.get('generation'))
        siren = re.sub(r'\D', '', rep.get(PREFIXE + 'siren', '') or soc.get('siren') or '')
        try:
            fid = F.preparer(desk, acteur, {'nature': NATURE, 'op_kind': 'corporate5636', 'op_id': choisie['id'], 'siren': siren})['formalite']
        except F.Refus as ex:
            if 'siren' in (getattr(ex, 'detail', None) or {}):
                raise T.Decision('questions_resultat', 'SIREN de %s à préciser.' % soc['denomination'], {'task': task['code'], 'questions': [R.question(
                    PREFIXE + 'siren', 'SIREN de %s (neuf chiffres)' % soc['denomination'], 'indispensable', etape='Identifier la formalité',
                    aide=_refus(ex))]}) from None
            raise Stop('formalite_non_preparee:' + _refus(ex)) from None
    A.conserver_reponses(desk, mission, rep)
    k1 = F.profil_site(PROFIL)
    result = {'formalite': fid, 'operation': choisie['id'], 'operation_etat': choisie['etat'], 'societe': soc, 'nature': NATURE,
              'nature_libelle': 'Transfert de siège — modification (Guichet unique)', 'profil': PROFIL, 'portail': F.PROFILS[PROFIL]['label'],
              'profil_site': {k: (k1 or {}).get(k) for k in ('id', 'version', 'marque', 'nom', 'etat', 'etat_lisible', 'origines', 'agent_peut', 'reserve_avocat')} if k1 else None,
              'summary': 'Formalité préparée sur l’opération « Transfert de siège » de %s (aucune connexion, aucun effet)%s' % (
                  soc['denomination'], '' if k1 else ' ; profil du navigateur absent')}
    return result, 'accepte' if k1 else 'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}}


def _table(desk, nom):
    return desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone() is not None


# ------------------------------------------------------------------------------------------------ F02
def _fichiers(client, racine, profondeur=4, maximum=500):
    out, file_ = [], [(racine, 0)]
    while file_ and len(out) < maximum:
        dossier, niveau = file_.pop(0)
        try:
            items = client.list_folder(dossier)
        except Stop:
            continue
        for it in items:
            nom = it['path'].rsplit('/', 1)[-1]
            if it.get('directory'):
                if niveau < profondeur and not any(x in _norm(nom) for x in EXCLUS):
                    file_.append((it['path'], niveau + 1))
            else:
                out.append({'chemin': it['path'], 'nom': nom, 'modifie': str(it.get('modified') or ''), 'taille': int(it.get('size') or 0)})
    return out


def exec_pieces(desk, mission, task):
    from .document_projects import _dav
    T, F = _T(), _F()
    refs, contents = T._inputs(desk, mission, task)
    cad = _contenu(contents, 'cadrage') or {}
    fid = cad.get('formalite')
    if not fid:
        raise Stop('formalite_a_preparer')
    acteur = T._acteur_mission(desk, mission)
    matter = T._matter(desk, mission['matter'])
    client = _dav(desk)
    tous = _fichiers(client, matter['path'])
    deja = {p['chemin']: p for p in F.pieces(desk, fid)}
    utilises, pieces, manquantes, non_pdf, plusieurs = set(), [], [], [], []
    for rub, libelle, motif, obligatoire in REQUIS:
        cands = [f for f in tous if f['chemin'] not in utilises and re.search(motif, _norm(f['nom']))]
        pdfs = sorted([f for f in cands if f['nom'].lower().endswith('.pdf')], key=lambda f: f['modifie'], reverse=True)
        if not pdfs:
            if cands:
                non_pdf.append({'rubrique': rub, 'libelle': libelle, 'chemin': cands[0]['chemin']})
            if obligatoire or cands:
                manquantes.append({'rubrique': rub, 'libelle': libelle, 'obligatoire': obligatoire})
            continue
        f = pdfs[0]
        utilises.add(f['chemin'])
        if len(pdfs) > 1:
            plusieurs.append({'rubrique': rub, 'libelle': libelle, 'retenu': f['nom'], 'autres': [x['nom'] for x in pdfs[1:4]]})
        raw = client.download(client.stat(f['chemin']))
        sha = _sha(raw)
        if f['chemin'] not in deja or deja[f['chemin']]['sha256'] != sha:
            T._mandate_check(desk, mission, task, task.get('generation'))
            fiche = F.fiche(desk, acteur, fid)
            try:
                F.piece(desk, acteur, {'formalite': fid, 'version': fiche['version'], 'chemin': f['chemin'], 'rubrique': rub}, client)
            except F.Refus as ex:
                non_pdf.append({'rubrique': rub, 'libelle': libelle, 'chemin': f['chemin'], 'motif': _refus(ex)})
                manquantes.append({'rubrique': rub, 'libelle': libelle, 'obligatoire': obligatoire})
                continue
        pieces.append({'rubrique': rub, 'libelle': libelle, 'chemin': f['chemin'], 'nom': f['nom'], 'sha256': sha, 'octets': len(raw),
                       'choix': 'plus_recent' if len(pdfs) > 1 else 'unique'})
    obligatoires = [m for m in manquantes if m['obligatoire']]
    result = {'formalite': fid, 'pieces': pieces, 'manquantes': manquantes, 'non_pdf': non_pdf, 'plusieurs': plusieurs,
              'summary': '%d pièce(s) jointe(s) dans leurs octets exacts, %d pièce(s) requise(s) à fournir%s' % (
                  len(pieces), len(obligatoires), (', %d choisie(s) d’office parmi plusieurs fichiers' % len(plusieurs)) if plusieurs else '')}
    return result, 'accepte' if not obligatoires and not plusieurs else 'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}}


# ------------------------------------------------------------------------------------------------ F03
def _pages(raw):
    try:
        import io
        from ._vendor.pypdf import PdfReader
        return [(n, p.extract_text() or '') for n, p in enumerate(PdfReader(io.BytesIO(raw)).pages, 1)]
    except Exception:   # noqa: BLE001 — PDF illisible : aucune page (la donnée reste « à vérifier »)
        return []


def _variantes(valeur):
    """Formes d'une valeur à retrouver dans une pièce : la valeur, et pour une date ISO « 02/11/2026 », « 2 novembre 2026 »."""
    out = [valeur]
    for m in re.finditer(r'(\d{4})-(\d{2})-(\d{2})', valeur):
        a, mo, j = m.group(1), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12:
            for forme in ('%02d/%02d/%s' % (j, mo, a), '%d %s %s' % (j, MOIS[mo - 1], a), '%s %s %s' % ('1er' if j == 1 else str(j), MOIS[mo - 1], a)):
                out.append(valeur.replace(m.group(0), forme))
    return out


def _retrouvee(champ, valeur, pages):
    """(nom, page) de la première pièce où la valeur figure : texte contigu (adresses, noms) ; pour la décision, tous ses mots et sa date."""
    for nom, liste in pages:
        for n, texte in liste:
            t = _norm(texte)
            for v in _variantes(valeur):
                nv = _norm(v).strip()
                if not nv:
                    continue
                if champ == 'decision':
                    mots = [w for w in nv.split() if len(w) >= 3 and w not in ('du', 'des', 'les')]
                    if mots and all((' %s ' % w) in t for w in mots):
                        return nom, n
                elif (' %s ' % nv) in t:
                    return nom, n
    return None


def exec_donnees(desk, mission, task):
    from . import resultat56118 as R
    from .document_projects import _dav
    T, A, F = _T(), _A(), _F()
    refs, contents = T._inputs(desk, mission, task)
    cad = _contenu(contents, 'cadrage') or {}
    pc = _contenu(contents, 'inventaire') or {}
    fid = cad.get('formalite')
    if not fid:
        raise Stop('formalite_a_preparer')
    acteur = T._acteur_mission(desk, mission)
    rep = A.reponses(desk, mission)
    client = _dav(desk)
    pages = []
    ordre = ('decision', 'statuts', 'justificatif_siege', 'annonce_legale', 'pouvoir')   # la décision signée d'abord : source la plus probante
    for p in sorted(pc.get('pieces') or [], key=lambda x: ordre.index(x['rubrique']) if x.get('rubrique') in ordre else len(ordre)):
        try:
            pages.append((p['nom'], _pages(client.download(client.stat(p['chemin'])))))
        except Stop:
            continue
    jour = datetime.now().strftime('%d/%m/%Y')
    tableau = F.fiche(desk, acteur, fid)['donnees']
    for champ, d in list(tableau.items()):
        valeur, statut = str(d.get('valeur') or ''), d.get('statut')
        reponse = rep.get(PREFIXE + 'donnee:' + champ, '')
        maj = None
        if reponse and (statut != 'verifiee' or reponse != valeur):
            maj = (reponse, 'Réponse de l’avocat dans la mission (%s)' % jour)
        elif statut == 'a_verifier' and valeur:
            trouve = _retrouvee(champ, valeur, pages)
            if trouve:
                maj = (valeur, 'Pièce « %s », page %d' % trouve)
        if maj:
            T._mandate_check(desk, mission, task, task.get('generation'))
            fiche = F.fiche(desk, acteur, fid)
            try:
                F.donnees(desk, acteur, {'formalite': fid, 'version': fiche['version'], 'champ': champ, 'statut': 'verifiee', 'valeur': maj[0], 'source': maj[1],
                                         'libelle': d.get('libelle', champ)})
            except F.Refus as ex:
                rep.pop(PREFIXE + 'donnee:' + champ, None)
                tableau[champ] = {**d, 'erreur': _refus(ex)}
    fiche = F.fiche(desk, acteur, fid)
    tableau = fiche['donnees']
    questions = []
    for champ, d in tableau.items():
        if d.get('statut') in ('manquante', 'contradictoire') and not rep.get(PREFIXE + 'donnee:' + champ):
            questions.append(R.question(PREFIXE + 'donnee:' + champ, d.get('libelle', champ), 'facultatif' if champ in FACULTATIFS else 'indispensable',
                                        valeur=d.get('valeur', '') if d.get('statut') == 'contradictoire' else '', etape='Données de la formalité',
                                        aide=('Contradiction relevée : %s' % d.get('source', '')) if d.get('statut') == 'contradictoire' else
                                        'Donnée absente de l’opération et des pièces : elle sera reprise telle quelle dans la formalité.'))
    if any(q['niveau'] == 'indispensable' for q in questions):
        raise T.Decision('questions_resultat', 'Données de la formalité à compléter (%d) : %s' % (
            sum(1 for q in questions if q['niveau'] == 'indispensable'), ' ; '.join(q['libelle'] for q in questions if q['niveau'] == 'indispensable')[:400]),
            {'questions': questions, 'task': task['code']})
    A.conserver_reponses(desk, mission, rep)
    par = {s: [k for k, d in tableau.items() if d.get('statut') == s] for s in ('verifiee', 'a_verifier', 'manquante', 'contradictoire')}
    result = {'formalite': fid, 'version': fiche['version'], 'donnees': tableau, 'verifiees': par['verifiee'], 'a_verifier': par['a_verifier'],
              'manquantes': par['manquante'], 'contradictoires': par['contradictoire'], 'siren': fiche['siren'], 'societe': fiche['societe'],
              'summary': '%d donnée(s) vérifiée(s) avec leur source, %d à vérifier, %d manquante(s)' % (len(par['verifiee']), len(par['a_verifier']),
                                                                                                     len(par['manquante']) + len(par['contradictoire']))}
    return result, 'accepte' if len(par['verifiee']) == len(tableau) else 'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}}


# ------------------------------------------------------------------------------------------------ F04
def consigne(cad, donnees, pieces):
    """Consigne de l'étape du navigateur (2 000 caractères au plus) : profil K1, champs à remplir, pièces à téléverser, interdits. Aucun secret,
    aucun contenu de pièce (seulement leur nom) ; la connexion FranceConnect+ reste à l'avocat."""
    k1 = cad.get('profil_site') or {}
    tete = ('Guichet unique INPI (profil %s) — formalité de modification : transfert du siège de %s. ' % (k1.get('marque') or 'guichet-unique-inpi',
                                                                                                        (cad.get('societe') or {}).get('denomination', '')))
    champs = ' ; '.join('%s : %s' % (d.get('libelle', k), d.get('valeur')) for k, d in donnees.items() if d.get('valeur'))
    fichiers = ' ; '.join('%s (%s)' % (p['libelle'], p['nom']) for p in pieces)
    fin = (' Enregistrer le brouillon, puis enregistrer la page du récapitulatif pour vérification. Ne jamais signer, soumettre ni payer : la '
           'connexion FranceConnect+, la signature, la soumission et le paiement restent à l’avocat.')
    corps = 'Remplir : %s. Téléverser : %s.' % (champs or 'aucune donnée', fichiers or 'aucune pièce')
    place = 2000 - len(tete) - len(fin)
    return tete + (corps if len(corps) <= place else corps[:place - 1].rstrip() + '…') + fin


def exec_navigateur(desk, mission, task):
    from . import delegation56118 as D
    T, F = _T(), _F()
    refs, contents = T._inputs(desk, mission, task)
    cad = _A().contenu_tache(desk, mission, 'formalite_cadrage') or {}
    pc = _contenu(contents, 'inventaire') or {}
    don = _contenu(contents, 'formalite') or {}
    fid = don.get('formalite') or cad.get('formalite')
    if not fid:
        raise Stop('formalite_a_preparer')
    k1 = cad.get('profil_site') or {}
    origine = (k1.get('origines') or [''])[0]
    site = re.sub(r'^https?://', '', origine).split('/')[0].split(':')[0] or F.PROFILS[PROFIL]['origines'][0]
    texte = consigne(cad, don.get('donnees') or {}, pc.get('pieces') or [])
    cle = 'dlg-' + _sha(json.dumps([mission['id'], fid, texte], ensure_ascii=False))[:32]
    T._mandate_check(desk, mission, task, task.get('generation'))
    vue = D.demander(desk, T._acteur_mission(desk, mission), texte, site, mission['matter'], mission['id'], '', cle)
    row = desk.db.execute('SELECT cree_le, recu FROM delegation56118_etapes WHERE id=?', (vue['id'],)).fetchone()
    recu = json.loads(row['recu'] or '{}') if row else {}
    result = {'formalite': fid, 'delegation': vue['id'], 'etat': vue['etat'], 'libelle': vue['libelle'], 'message': vue['message'], 'precision': vue.get('precision', ''),
              'poste': vue.get('poste', ''), 'site': site, 'consigne': texte, 'profil_site': k1.get('marque', ''), 'cree_le': row['cree_le'] if row else '',
              'fichiers': list((recu.get('resume') or {}).get('fichiers') or [])[:10], 'recu': {'etat': recu.get('etat', ''), 'le': recu.get('le', '')},
              'summary': 'Étape du navigateur : %s%s' % (vue['libelle'], (' — ' + vue['message']) if vue['etat'] == 'attente_poste' else '')}
    return result, 'accepte' if vue['etat'] == 'confirme' else 'reserves', [], {'route': {'purpose': 'delegation_poste'}, 'delegation': vue['id']}


# ------------------------------------------------------------------------------------------------ F05
def _texte_fichier(raw, nom):
    if nom.lower().endswith('.pdf'):
        return '\n'.join(t for _, t in _pages(raw))
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('latin-1', 'replace')


def _recapitulatif(client, matter, nav):
    """Récapitulatif enregistré par la séance du poste : chemins transmis par le reçu (dans le dossier), sinon une page « récapitulatif »
    rangée dans « Pièces récupérées » APRÈS la demande de l'étape (import manuel possible). Jamais un fichier hors du dossier."""
    candidats = [c for c in nav.get('fichiers') or [] if under(c, matter['path']) and c.lower().endswith(('.txt', '.pdf'))]
    candidats.sort(key=lambda c: 'capitulatif' not in fold(c.rsplit('/', 1)[-1]))
    if not candidats and nav.get('cree_le'):
        try:
            items = client.list_folder(matter['path'].rstrip('/') + '/Pièces récupérées')
        except Stop:
            items = []
        recents = [it for it in items if not it.get('directory') and 'capitulatif' in fold(it['path'].rsplit('/', 1)[-1])
                   and it['path'].lower().endswith(('.txt', '.pdf')) and str(it.get('modified') or '') >= nav['cree_le'][:19]]
        candidats = [it['path'] for it in sorted(recents, key=lambda it: str(it.get('modified') or ''), reverse=True)]
    for chemin in candidats[:3]:
        try:
            raw = client.download(client.stat(chemin))
        except Stop:
            continue
        texte = _texte_fichier(raw, chemin)
        if len(texte.strip()) >= 10:
            return {'chemin': chemin, 'sha256': _sha(raw), 'octets': len(raw), 'texte': texte}
    return None


def exec_synthese(desk, mission, task):
    from .document_projects import _dav
    T, F = _T(), _F()
    refs, contents = T._inputs(desk, mission, task)
    don = _contenu(contents, 'formalite') or {}
    nav = _contenu(contents, 'etape_navigateur') or {}
    fid = don.get('formalite') or nav.get('formalite')
    if not fid:
        raise Stop('formalite_a_preparer')
    acteur = T._acteur_mission(desk, mission)
    recap = _recapitulatif(_dav(desk), T._matter(desk, mission['matter']), nav)
    if not recap:
        attente = {'attente_poste': 'En attente d’un poste connecté : le récapitulatif sera contrôlé après le passage du poste.',
                   'a_choisir': 'Plusieurs postes sont connectés : choisissez celui qui remplit la formalité.',
                   'confiee': 'Étape confiée au poste « %s » : récapitulatif attendu.' % nav.get('poste', '')}.get(nav.get('etat'),
                                                                                                                 'Récapitulatif non retrouvé dans le dossier : à contrôler.')
        return ({'formalite': fid, 'recapitulatif': None, 'etat_navigateur': nav.get('etat', ''), 'ecarts': [], 'summary': attente},
                'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}})
    T._mandate_check(desk, mission, task, task.get('generation'))
    fiche = F.fiche(desk, acteur, fid)
    brouillon = re.search(r'(?i)brouillon enregistr[ée]+\s*:?\s*([A-Za-z0-9-]{3,40})', recap['texte'])
    out = F.synthese(desk, acteur, {'formalite': fid, 'version': fiche['version'], 'texte': recap['texte'][:200_000],
                                    'brouillon_ref': brouillon.group(1) if brouillon else ''})
    result = {'formalite': fid, 'recapitulatif': {k: recap[k] for k in ('chemin', 'sha256', 'octets')}, 'apercu': recap['texte'][:600], 'etat': out['etat'],
              'ecarts': out['ecarts'], 'brouillon_ref': brouillon.group(1) if brouillon else '', 'etat_navigateur': nav.get('etat', ''),
              'summary': 'Récapitulatif contrôlé : %s' % out['message']}
    return result, 'accepte' if not out['ecarts'] else 'reserves', [], {'route': {'purpose': 'deterministe_sans_modele'}}


# ------------------------------------------------------------------------------------------------ F06
def exec_presentation(desk, mission, task):
    from . import resultat56118 as R
    T, A = _T(), _A()
    cad = A.contenu_tache(desk, mission, 'formalite_cadrage') or {}
    pc = A.contenu_tache(desk, mission, 'formalite_pieces') or {}
    don = A.contenu_tache(desk, mission, 'formalite_donnees') or {}
    nav = A.contenu_tache(desk, mission, 'formalite_navigateur') or {}
    syn = A.contenu_tache(desk, mission, 'formalite_synthese') or {}
    if not cad.get('formalite'):
        raise Stop('formalite_a_preparer')
    tasks = T._tasks(desk, mission['id'])
    soc = cad.get('societe') or {}
    tableau = don.get('donnees') or {}
    apercu = ' · '.join('%s : %s (%s)' % (d.get('libelle', k), d.get('valeur') or 'manquante', {'verifiee': 'vérifiée', 'a_verifier': 'à vérifier',
                                                                                               'manquante': 'manquante', 'contradictoire': 'contradictoire'}.get(d.get('statut'), d.get('statut')))
                        for k, d in tableau.items())
    elements = [A.element('document', 'Formalité : transfert du siège de %s (%s)' % (soc.get('denomination', ''), cad.get('portail', 'Guichet unique')),
                          'Données de la formalité', 'formalite_donnees', '', _sha(json.dumps(tableau, sort_keys=True, ensure_ascii=False)), apercu=apercu,
                          etat='pret' if tableau and len(don.get('verifiees') or []) == len(tableau) else 'a_verifier', origine=cad.get('formalite', ''),
                          motif=don.get('summary', ''))]
    for p in pc.get('pieces') or []:
        elements.append(A.element('document', '%s — %s' % (p['libelle'], p['nom']), 'Pièce jointe à la formalité', 'formalite_pieces', p['chemin'], p['sha256'],
                                  taille=p.get('octets', 0), apercu='PDF joint dans ses octets exacts (%d octets)' % p.get('octets', 0),
                                  etat='a_verifier' if p.get('choix') == 'plus_recent' else 'pret',
                                  motif='Retenu d’office parmi plusieurs fichiers' if p.get('choix') == 'plus_recent' else ''))
    etat_nav = nav.get('etat', '')
    elements.append(A.element('document', 'Guichet unique : remplir et téléverser (%s)' % (nav.get('profil_site') or 'profil du navigateur'),
                              'Étape du navigateur confiée au poste', 'formalite_navigateur', '', _sha(json.dumps([nav.get('delegation'), etat_nav, nav.get('recu')], ensure_ascii=False)),
                              apercu='%s. %s' % (nav.get('libelle', ''), nav.get('message', '') or nav.get('precision', '')),
                              etat='pret' if etat_nav == 'confirme' else ('indisponible' if etat_nav in ('refuse', 'annulee') else 'a_verifier'),
                              origine=nav.get('delegation', ''), motif=nav.get('libelle', '')))
    rec = syn.get('recapitulatif')
    if rec:
        elements.append(A.element('document', 'Récapitulatif enregistré sur le Guichet unique', 'Récapitulatif de la formalité', 'formalite_recapitulatif',
                                  rec['chemin'], rec['sha256'], taille=rec.get('octets', 0), apercu=syn.get('apercu', ''),
                                  etat='pret' if not syn.get('ecarts') else 'a_verifier', motif=syn.get('summary', '')))
    reste = []
    if etat_nav == 'attente_poste':
        reste.append('En attente d’un poste connecté : la formalité, ses données et ses pièces sont prêtes ; dès qu’un poste appairé se connecte, il '
                     'remplit les champs et téléverse les pièces sur le Guichet unique (avec votre accord sur le poste), puis le récapitulatif est contrôlé.')
    elif etat_nav == 'a_choisir':
        reste.append('Plusieurs postes sont connectés : choisissez celui qui remplit la formalité (Missions, étape du navigateur).')
    elif etat_nav == 'confiee':
        reste.append('Étape confiée au poste « %s » : %s.' % (nav.get('poste', ''), nav.get('precision') or 'en cours'))
    elif etat_nav in ('a_rapprocher', 'refuse', 'annulee'):
        reste.append('Étape du navigateur : %s — vérifiez sur le Guichet unique avant de refaire quoi que ce soit (rien n’est rejoué).' % nav.get('libelle', ''))
    if not rec and etat_nav == 'confirme':
        reste.append('Récapitulatif du Guichet unique non retrouvé dans le dossier : enregistrez-le (Pièces récupérées), puis corrigez « Le contrôle du récapitulatif ».')
    for e in syn.get('ecarts') or []:
        reste.append('Récapitulatif — %s : %s%s.' % (e.get('libelle', e.get('champ', '')), e.get('motif', ''), (' (attendu : %s)' % e['attendu']) if e.get('attendu') else ''))
    for m in pc.get('manquantes') or []:
        if m.get('obligatoire'):
            reste.append('Pièce requise à fournir : %s (aucun PDF trouvé dans le dossier).' % m['libelle'])
    for x in pc.get('non_pdf') or []:
        reste.append('%s : fichier trouvé (%s) mais pas en PDF signé%s.' % (x['libelle'], x['chemin'].rsplit('/', 1)[-1], (' — ' + x['motif']) if x.get('motif') else ''))
    for x in pc.get('plusieurs') or []:
        reste.append('%s : « %s » retenu d’office (autres fichiers : %s) ; vérifiez qu’il s’agit de la version signée.' % (x['libelle'], x['retenu'], ', '.join(x['autres'])))
    for k in don.get('a_verifier') or []:
        d = tableau.get(k, {})
        reste.append('Donnée à vérifier : %s — %s (source : %s).' % (d.get('libelle', k), d.get('valeur', ''), d.get('source') or 'saisie de l’opération'))
    for k in (don.get('manquantes') or []) + (don.get('contradictoires') or []):
        reste.append('Donnée manquante ou contradictoire : %s.' % tableau.get(k, {}).get('libelle', k))
    k1 = cad.get('profil_site') or {}
    if k1.get('etat') != 'qualifie':
        reste.append('Profil du Guichet unique (%s) : %s' % (k1.get('marque') or 'absent', k1.get('etat_lisible') or 'à qualifier sur le site réel.'))
    reste.append('La connexion FranceConnect+, la signature, la soumission et le paiement de la formalité restent à faire par vous sur le Guichet unique : '
                 'AxiorHub ne soumet ni ne paie rien.')
    statut = {'attente_poste': 'En attente d’un poste connecté', 'confiee': 'Étape confiée au poste', 'confirme': 'Guichet unique rempli par le poste',
              'a_choisir': 'Poste à choisir'}.get(etat_nav, nav.get('libelle', ''))
    carte = R.carte(R.TITRE, elements, reste, parties=T._parties(tasks), etat='a_valider', source='mission5614', objet=mission['id'],
                    resume='Transfert du siège de %s — %s' % (soc.get('denomination') or matter_display(T._matter(desk, mission['matter'])), statut))
    return A.presenter(desk, mission, task, carte, {'formalite': cad['formalite'], 'delegation': nav.get('delegation', ''), 'etat_navigateur': etat_nav})


# ------------------------------------------------------------------------------------------------ reçu du poste
def apres_recu(desk, etape):
    """Reçu d'un poste pour l'étape ``etape`` : si elle appartient à une formalité en mission non encore validée, seule l'étape du navigateur
    (et ce qui en dépend : contrôle du récapitulatif, présentation) repart ; les autres résultats sont conservés. Une mission validée n'est
    jamais rouverte d'office (l'avocat corrige s'il le souhaite)."""
    T = _T()
    row = desk.db.execute('SELECT mission, utilisateur FROM delegation56118_etapes WHERE id=?', (str(etape or ''),)).fetchone()
    if not row or not re.fullmatch(r'[a-f0-9]{32}', str(row['mission'] or '')):
        return False
    T.ensure_schema(desk)
    m = desk.db.execute('SELECT id, owner, parcours, state, validation FROM missions5614 WHERE id=?', (row['mission'],)).fetchone()
    if not m or m['parcours'] != 'formalite' or m['validation'] == 'validee' or m['state'] in ('annulee', 'validee', 'suspendue', 'suspendue_budget'):
        return False
    codes = [r['code'] for r in desk.db.execute("SELECT code FROM tasks5614 WHERE mission=? AND task_type='formalite_navigateur'", (m['id'],))]
    if not codes:
        return False
    T.control(desk, {'id': m['id'], 'action': 'revise', 'codes': codes}, m['owner'], admin=True)
    desk.audit('formalite56118_recu_poste', {'mission': m['id'], 'etape': str(etape)[:40]})
    return True


"""5.6.128 (P4) : relecture de contrat plus complète — couverture des clauses, risques combinés, niveau de risque calculé par le code.

Branché sur « Relire ce contrat » (``prise_en_charge56121._executer_contrat``) :
- **couverture** : chaque clause découpée par le code (``playbook5689.decouper``) doit être examinée ; le modèle rend un avis par clause
  (``examinees``) ; une clause sans avis ni proposition est relancée UNE fois (seules les clauses manquantes), puis signalée « non examinée » ;
- **risques combinés** : deux clauses (ou plus) qui, ensemble, créent un risque ; le modèle les propose, le code ne garde que celles qui
  désignent au moins deux clauses existantes et distinctes ;
- **niveau de risque** : le modèle QUALIFIE (gravité et probabilité de 1 à 4, clause réputée non écrite ou inapplicable avec son fondement),
  LE CODE COMPTE : gravité × probabilité, majoration de 4 si la clause entre dans un risque combiné, division par deux (arrondie au-dessus)
  si elle est donnée pour réputée non écrite ou inapplicable avec un fondement — à vérifier par l'avocat, la clause n'est jamais ignorée ;
  l'explication du calcul accompagne chaque niveau.
"""
import math
import re

AVIS = {'conforme': 'Conforme à la position souhaitée', 'a_negocier': 'À négocier', 'a_verifier': 'À vérifier'}
NIVEAUX = (('faible', 0), ('moyen', 4), ('eleve', 8), ('bloquant', 12))   # seuil minimal du score pour chaque niveau
LIBELLES = {'faible': 'Faible', 'moyen': 'Moyen', 'eleve': 'Élevé', 'bloquant': 'Bloquant'}
MAJORATION_COMBINE = 4
MAX_COMBINAISONS = 8
CONSIGNE = (' En plus, rends « examinees » : pour CHAQUE clause fournie (y compris celles sans proposition), un objet {clause (identifiant '
            'fourni), avis (« conforme », « a_negocier » ou « a_verifier »), note (au plus vingt-cinq mots), gravite (1 à 4 : conséquence pour '
            'le client si le risque se réalise), probabilite (1 à 4 : chance que le risque se réalise), non_ecrite (vrai si la clause est '
            'réputée non écrite, nulle ou inapplicable au regard du droit applicable), fondement (texte ou règle qui justifie non_ecrite, '
            'vide sinon)}. Rends aussi « combinaisons » : les risques nés de plusieurs clauses lues ENSEMBLE (par exemple durée longue, '
            'résiliation réservée à l’autre partie et indemnité forfaitaire), chacune {clauses (au moins deux identifiants fournis), risque '
            '(au plus quarante mots), gravite, probabilite}. Ne qualifie que ce que le texte dit ; tu ne calcules aucun niveau de risque.')
CONSIGNE_RELANCE = ('Ces clauses n’ont pas été examinées à la première lecture : rends « examinees » pour chacune (et des propositions si '
                    'nécessaire), sans revenir sur les autres.')


def _entier(v, defaut=2):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return defaut
    return min(4, max(1, n))


def _court(texte, n):
    return re.sub(r'\s+', ' ', str(texte or '') if isinstance(texte, str) else '').strip()[:n]


def examen(data, clauses):
    """{clause_id: {avis, note, gravite, probabilite, non_ecrite, fondement}} pour les clauses connues seulement (première réponse retenue)."""
    connues = {c['id'] for c in clauses}
    out = {}
    items = data.get('examinees') if isinstance(data, dict) and isinstance(data.get('examinees'), list) else []
    for it in items:
        if not isinstance(it, dict) or it.get('clause') not in connues or it['clause'] in out:
            continue
        fondement = _court(it.get('fondement'), 300)
        out[it['clause']] = {'avis': it.get('avis') if it.get('avis') in AVIS else 'a_verifier', 'note': _court(it.get('note'), 300),
                             'gravite': _entier(it.get('gravite')), 'probabilite': _entier(it.get('probabilite')),
                             'non_ecrite': it.get('non_ecrite') is True and bool(fondement), 'fondement': fondement}
    return out


def manquantes(clauses, exam, proposees=()):
    """Clauses (hors préambule) sans avis ni proposition."""
    proposees = set(proposees)
    return [c['id'] for c in clauses if c['id'] != 'preambule' and c['id'] not in exam and c['id'] not in proposees]


def combinaisons(data, clauses):
    """Risques combinés validés : au moins deux clauses existantes et distinctes ; doublons (même ensemble de clauses) écartés."""
    titres = {c['id']: c['titre'] for c in clauses}
    out, vus = [], set()
    items = data.get('combinaisons') if isinstance(data, dict) and isinstance(data.get('combinaisons'), list) else []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get('clauses'), list):
            continue
        ids = []
        for x in it['clauses']:
            if isinstance(x, str) and x in titres and x != 'preambule' and x not in ids:
                ids.append(x)
        risque = _court(it.get('risque'), 400)
        if len(ids) < 2 or not risque or frozenset(ids) in vus:
            continue
        vus.add(frozenset(ids))
        g, p = _entier(it.get('gravite')), _entier(it.get('probabilite'))
        score = g * p + MAJORATION_COMBINE
        out.append({'clauses': ids, 'titres': [titres[i] for i in ids], 'risque': risque, 'gravite': g, 'probabilite': p, 'score': score,
                    'niveau': _niveau(score), 'explication': 'gravité %d × probabilité %d = %d, + %d (risque combiné) = %d' % (
                        g, p, g * p, MAJORATION_COMBINE, score)})
        if len(out) >= MAX_COMBINAISONS:
            break
    return out


def _niveau(score):
    niveau = NIVEAUX[0][0]
    for nom, seuil in NIVEAUX:
        if score >= seuil:
            niveau = nom
    return niveau


def niveau(gravite, probabilite, combine=(), non_ecrite=False, fondement=''):
    """Score et niveau calculés par le code, avec l'explication du calcul (``combine`` : titres des autres clauses du risque combiné)."""
    g, p = _entier(gravite), _entier(probabilite)
    score = g * p
    etapes = ['gravité %d × probabilité %d = %d' % (g, p, score)]
    if combine:
        score += MAJORATION_COMBINE
        etapes.append('+ %d (risque combiné avec %s) = %d' % (MAJORATION_COMBINE, ', '.join(combine[:3]), score))
    if non_ecrite and fondement:
        score = int(math.ceil(score / 2))
        etapes.append('÷ 2 (réputée non écrite ou inapplicable selon l’IA : %s — à vérifier) = %d' % (fondement[:120], score))
    nom = _niveau(score)
    return {'score': score, 'niveau': nom, 'libelle': LIBELLES[nom], 'explication': ' ; '.join(etapes) + ' → ' + LIBELLES[nom].lower() + '.'}


def couverture(clauses, exam, proposees=(), combos=(), relancees=()):
    """Une ligne par clause (hors préambule) : examinée ou non, avis, niveau calculé et son explication ; résumé chiffré."""
    proposees, relancees = set(proposees), set(relancees)
    autres = {}
    for co in combos:
        for i in co['clauses']:
            autres.setdefault(i, []).extend(t for j, t in zip(co['clauses'], co['titres']) if j != i)
    lignes = []
    for c in clauses:
        if c['id'] == 'preambule':
            continue
        ex = exam.get(c['id'])
        ligne = {'clause': c['id'], 'titre': c['titre'], 'examinee': bool(ex) or c['id'] in proposees, 'relancee': c['id'] in relancees,
                 'avis': '', 'avis_libelle': '', 'note': '', 'niveau': '', 'libelle': '', 'explication': '', 'non_ecrite': False}
        if ex:
            n = niveau(ex['gravite'], ex['probabilite'], autres.get(c['id'], []), ex['non_ecrite'], ex['fondement'])
            ligne.update(avis=ex['avis'], avis_libelle=AVIS[ex['avis']], note=ex['note'], niveau=n['niveau'], libelle=n['libelle'],
                         explication=n['explication'], non_ecrite=ex['non_ecrite'])
        elif c['id'] in proposees:
            ligne.update(avis='a_negocier', avis_libelle=AVIS['a_negocier'], note='Proposition de modification (voir le tableau des points).')
        lignes.append(ligne)
    non = [l['titre'] for l in lignes if not l['examinee']]
    return {'lignes': lignes, 'examinees': len(lignes) - len(non), 'total': len(lignes), 'non_examinees': non}


def blocs(cov, combos):
    """Blocs du document « Points à négocier » (``trames_defaut56121.document_simple``)."""
    out = [('titre', 'Couverture des clauses'),
           ('p', '%d clause(s) sur %d examinée(s).%s' % (cov['examinees'], cov['total'], (' Non examinée(s) après une relance : %s — à relire.'
                                                                                         % ', '.join(cov['non_examinees'])) if cov['non_examinees'] else '')),
           ('tableau', ['Clause', 'Examinée', 'Avis', 'Risque (calculé)', 'Calcul'],
            [[l['titre'], ('oui (après relance)' if l['relancee'] else 'oui') if l['examinee'] else 'NON — à relire', l['avis_libelle'] or '—',
              l['libelle'] or '—', l['explication'] or (l['note'] or '—')] for l in cov['lignes']])]
    if combos:
        out += [('titre', 'Risques combinés'),
                ('tableau', ['Clauses', 'Risque', 'Niveau (calculé)', 'Calcul'],
                 [[' + '.join(co['titres']), co['risque'], LIBELLES[co['niveau']], co['explication']] for co in combos])]
    out.append(('mention', 'Niveaux de risque calculés par le logiciel à partir de la gravité et de la probabilité qualifiées par l’IA ; une clause '
                           'donnée pour réputée non écrite reste à vérifier.'))
    return out

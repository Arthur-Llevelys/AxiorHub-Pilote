"""5.6.128 (P9) : frise jurisprudentielle — jalons d'une question de droit, rôle de chaque décision, statut vérifié par le code.

Décision de l'avocat (cahier 5.6.128, P9, 20 décembre 2026 ; idée tirée d'arretiste-judiciaire, réécrite) : à partir d'une question de
droit, une frise des décisions marquantes, avec le rôle de chaque décision et le statut de chaque référence, un tableau de vérification,
le repérage des divergences entre chambres et de la résistance des cours d'appel ; jamais de profilage de magistrats (art. L. 111-13 COJ).

Partage du travail :
- le **modèle** (action « Frise jurisprudentielle », ``capacites5689``) écrit une ligne par jalon dans un format fermé
  ``JALON | AAAA-MM-JJ | référence | rôle | apport``, et, s'il en voit, ``DIVERGENCE | référence | référence | objet`` et
  ``RÉSISTANCE | référence de la cour d'appel | référence de la Cour de cassation | objet`` ;
- le **code** relit ces lignes : rôle dans la liste fermée (sinon « à qualifier »), statut de chaque référence repris de la relecture
  datée (``textes_verifies56126``, faite juste avant : vérifiée, introuvable, hors couverture), « discordante » si la date écrite ne
  correspond pas à celle de la référence ; une divergence n'est gardée que si les deux décisions viennent de chambres différentes ; tout
  nom de magistrat, de président ou de rapporteur est retiré ; la frise est rangée par date et rendue en note (« Note de jurisprudence »)
  avec son tableau de vérification. Rien n'est bloqué (règle de la 5.6.126) : un jalon douteux est montré avec son statut.
"""
import re
import unicodedata

ROLES = {'origine': 'Origine', 'precision': 'Précision', 'confirmation': 'Confirmation', 'revirement': 'Revirement', 'exception': 'Exception',
         'inflexion': 'Inflexion', 'evolution_legislative': 'Évolution législative', 'a_qualifier': 'À qualifier'}
STATUTS = {'verifiee': 'vérifiée', 'discordante': 'discordante (date différente de la référence)', 'introuvable': 'introuvable',
           'hors_couverture': 'hors couverture (source non connectée)', 'non_relue': 'non relue'}
INSTRUCTION = ('Établis la frise jurisprudentielle de la question posée, à partir des décisions trouvées par les outils de recherche. Écris UNE '
               'LIGNE par décision marquante, au format exact « JALON | AAAA-MM-JJ | référence complète (juridiction, chambre, date, numéro) | '
               'rôle | apport en une phrase », le rôle étant l’un de : origine, précision, confirmation, revirement, exception, inflexion, '
               'évolution législative. Si deux chambres jugent différemment la même question : « DIVERGENCE | référence | référence | objet ». '
               'Si une cour d’appel résiste à la Cour de cassation : « RÉSISTANCE | référence de la cour d’appel | référence de la Cour de '
               'cassation | objet ». Ne cite jamais le nom d’un magistrat, d’un président ou d’un rapporteur, et n’analyse jamais une personne. '
               'N’invente aucune décision : une décision non trouvée par les outils n’est pas citée.')
_MAGISTRAT = re.compile(r"\b(?:M(?:me|\.)?\s+|Madame\s+|Monsieur\s+)?(?:le\s+|la\s+)?(?:pr[ée]sident(?:e)?|conseill[eè]re?(?:\s+r[ée]f[ée]rendaire)?|"
                        r"rapporteu(?:r|se)|avocat(?:e)?\s+g[ée]n[ée]ral(?:e)?|magistrat(?:e)?|juge)\s+(?:(?:M\.|Mme|Madame|Monsieur)\s+)?"
                        r"(?:[A-ZÉÈÀ][\w’'-]+\s*){1,3}", re.UNICODE)
_CHAMBRE = re.compile(r'\b(civ\.?\s*[123]|civ\.?\s*(?:1re|2e|3e)|com\.?|soc\.?|crim\.?|ass\.?\s*pl[ée]n\.?|ch\.?\s*mixte|'
                      r'chambre\s+(?:civile|commerciale|sociale|criminelle|mixte)(?:\s+\w+)?|premi[èe]re\s+chambre\s+civile|'
                      r'deuxi[èe]me\s+chambre\s+civile|troisi[èe]me\s+chambre\s+civile)\b', re.IGNORECASE)
_MOIS = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
         'novembre': 11, 'decembre': 12}


def _plier(s):
    return ''.join(c for c in unicodedata.normalize('NFD', str(s or '').casefold()) if not unicodedata.combining(c))


def role(brut):
    cle = re.sub(r'[\s-]+', '_', _plier(brut).strip())
    return cle if cle in ROLES else 'a_qualifier'


def sans_magistrat(texte):
    """Retire tout nom de magistrat, de président, de conseiller ou de rapporteur (art. L. 111-13 COJ)."""
    return re.sub(r'\s{2,}', ' ', _MAGISTRAT.sub('[nom retiré] ', str(texte or ''))).strip()


def date_de_reference(reference):
    """Date écrite dans une référence (« 12 mai 2022 », « 1er février 2026 », « 12/05/2022 ») → AAAA-MM-JJ, ou ``''``."""
    s = _plier(reference)
    m = re.search(r'\b(\d{1,2})(?:er)?\s+(' + '|'.join(_MOIS) + r')\s+(\d{4})\b', s)
    if m:
        return '%s-%02d-%02d' % (m.group(3), _MOIS[m.group(2)], int(m.group(1)))
    m = re.search(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b', s)
    return '%s-%02d-%02d' % (m.group(3), int(m.group(2)), int(m.group(1))) if m else ''


def chambre(reference):
    m = _CHAMBRE.search(str(reference or ''))
    if not m:
        return ''
    c = _plier(m.group(1)).replace('.', '').replace(' ', '')
    for cle, mots in (('civ1', ('civ1', '1re', 'premiere')), ('civ2', ('civ2', '2e', 'deuxieme')), ('civ3', ('civ3', '3e', 'troisieme')),
                      ('com', ('com',)), ('soc', ('soc',)), ('crim', ('crim',)), ('plen', ('plen',)), ('mixte', ('mixte',))):
        if any(x in c for x in mots):
            return cle
    return c


def lire(texte):
    """Lignes du modèle → ``{'jalons', 'divergences', 'resistances', 'reste'}`` (``reste`` : le texte hors lignes structurées)."""
    jalons, divergences, resistances, reste = [], [], [], []
    for ligne in str(texte or '').splitlines():
        parts = [p.strip() for p in ligne.strip().strip('-* ').split('|')]
        tete = _plier(parts[0]) if parts else ''
        if tete == 'jalon' and len(parts) >= 5:
            jalons.append({'date': parts[1][:10], 'reference': sans_magistrat(parts[2])[:300], 'role': role(parts[3]),
                           'apport': sans_magistrat(' | '.join(parts[4:]))[:500]})
        elif tete == 'divergence' and len(parts) >= 4:
            divergences.append({'references': [parts[1][:300], parts[2][:300]], 'objet': sans_magistrat(' | '.join(parts[3:]))[:300]})
        elif tete == 'resistance' and len(parts) >= 4:
            resistances.append({'references': [parts[1][:300], parts[2][:300]], 'objet': sans_magistrat(' | '.join(parts[3:]))[:300]})
        elif ligne.strip():
            reste.append(sans_magistrat(ligne))
    return {'jalons': jalons, 'divergences': divergences, 'resistances': resistances, 'reste': reste}


def _statut(reference, date_ecrite, verifiees):
    """Statut d'un jalon d'après la relecture datée (``references_datees``) et la date de la référence."""
    cible = _plier(reference)
    ligne = next((r for r in verifiees if r.get('reference') and (_plier(r['reference']) in cible or cible in _plier(r['reference']))), None)
    if ligne is None:
        return 'non_relue'
    if ligne.get('statut') == 'verifie':
        date_ref = date_de_reference(reference)
        return 'discordante' if date_ref and date_ecrite and date_ref != date_ecrite else 'verifiee'
    if ligne.get('statut') == 'non_retrouve':
        return 'introuvable'
    return 'hors_couverture'


def construire(texte, references_datees=None):
    """Frise vérifiée : jalons rangés par date avec rôle et statut ; divergences gardées seulement entre chambres différentes ; résistances
    gardées seulement entre une cour d'appel et la Cour de cassation."""
    lu = lire(texte)
    verifiees = list((references_datees or {}).get('references') or [])
    jalons = sorted(({**j, 'statut': _statut(j['reference'], j['date'], verifiees)} for j in lu['jalons']), key=lambda j: j['date'] or '9999')
    divergences, ecartees = [], 0
    for d in lu['divergences']:
        a, b = (chambre(x) for x in d['references'])
        if a and b and a != b:
            divergences.append(d)
        else:
            ecartees += 1
    resistances = [r for r in lu['resistances'] if re.search(r"cour\s+d['’]appel|\bCA\b", r['references'][0], re.I)
                   and re.search(r'cass', r['references'][1], re.I)]
    return {'jalons': jalons, 'divergences': divergences, 'resistances': resistances, 'divergences_ecartees': ecartees, 'reste': lu['reste']}


def rendu(frise, question=''):
    """Note de jurisprudence en texte : frise, divergences, résistances, tableau de vérification, reste du texte."""
    l = ['Frise jurisprudentielle' + (' — ' + question.strip() if question.strip() else ''), '']
    for j in frise['jalons']:
        l.append('%s — %s — %s : %s' % (j['date'] or 'date ?', j['reference'], ROLES[j['role']], j['apport']))
    if frise['divergences']:
        l += ['', 'Divergences entre chambres :'] + ['- %s / %s : %s' % (d['references'][0], d['references'][1], d['objet']) for d in frise['divergences']]
    if frise['resistances']:
        l += ['', 'Résistance des cours d’appel :'] + ['- %s face à %s : %s' % (r['references'][0], r['references'][1], r['objet'])
                                                       for r in frise['resistances']]
    l += ['', 'Tableau de vérification :'] + ['- %s : %s' % (j['reference'], STATUTS[j['statut']]) for j in frise['jalons']]
    if frise['reste']:
        l += [''] + frise['reste']
    return '\n'.join(l).strip()


def limites(frise):
    out = []
    douteux = [j for j in frise['jalons'] if j['statut'] != 'verifiee']
    if douteux:
        out.append('Frise : %d jalon(s) sur %d non vérifié(s) — voir le tableau de vérification.' % (len(douteux), len(frise['jalons'])))
    if frise['divergences_ecartees']:
        out.append('Frise : %d « divergence(s) » écartée(s) (même chambre ou chambre non reconnue).' % frise['divergences_ecartees'])
    if not frise['jalons']:
        out.append('Frise : aucun jalon au format attendu ; le texte du modèle est montré tel quel.')
    return out


def appliquer(sortie, question=''):
    """Sortie d'une tâche « Frise jurisprudentielle » (après ``_dater56126``) : texte remplacé par la note, frise jointe, limites ajoutées."""
    sortie = dict(sortie or {})
    frise = construire(sortie.get('texte') or '', sortie.get('references_datees'))
    if frise['jalons']:
        sortie['texte'] = rendu(frise, question)
    sortie['frise'] = {k: frise[k] for k in ('jalons', 'divergences', 'resistances')}
    sortie['limites'] = list(dict.fromkeys(list(sortie.get('limites') or []) + limites(frise)))
    return sortie

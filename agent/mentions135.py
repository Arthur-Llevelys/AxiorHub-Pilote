"""5.6.135 : la liste de contrôle par type d'acte, vérifiée par le programme et non par l'IA (décision de l'avocat, 31 décembre 2026).

Six des neuf erreurs graves du dernier essai étaient des oublis visibles : une mention que la loi impose, le délai pour constituer avocat, l'information de l'enfant. Ici, chaque mention
porte les mots exacts du texte qui l'exige. Le programme :
1. la donne au rédacteur avant l'écriture ;
2. la cherche dans l'acte écrit, et fait corriger une fois ce qui manque ;
3. la cherche encore dans le texte final : une mention obligatoire absente suspend le Word, jusqu'à la décision motivée de l'avocat (``maintien135``).
Un blanc « [À COMPLÉTER : …] » suffit pour un brouillon, jamais pour l'acte : il ne vaut pas la mention, et le contrôle d'envoi (``controle_envoi56122``) refuse un acte qui en garde un.
Une mention ne suspend que si le texte lu aujourd'hui sur ce poste contient toujours les mots qui l'imposent. Présente ne veut pas dire exacte : le contenu et les annexes restent à relire, et ce que le programme ne sait pas vérifier est dit (``a_controler``).
Cette liste n'est pas un contrôle complet de validité de l'acte."""
import json
import re
from pathlib import Path

DONNEES = Path(__file__).resolve().parent / 'data' / 'mentions135.json'


def _charger():
    actes = json.loads(DONNEES.read_text(encoding='utf-8'))['actes']
    for a in actes:
        for cle in ('demande', 'texte', 'sauf', 'sauf_texte'):
            a[cle] = re.compile(a[cle], re.S) if a.get(cle) else None
        for m in a['mentions']:
            m['present'] = [re.compile(x, re.S) for x in m['present']]
            for cle in ('si', 'sauf', 'si_texte', 'sauf_texte', 'bloque_si'):
                m[cle] = re.compile(m[cle], re.S) if m.get(cle) else None
        a['controler'] = [{'texte': x['texte'], 'si_texte': re.compile(x['si_texte'], re.S) if x.get('si_texte') else None} for x in a.get('controler') or ()]
    return actes


ACTES = _charger()


def plat(texte):
    from .travaux135 import _plat
    return re.sub(r'[\u00a0\u202f \t]+', ' ', _plat(str(texte or '')).replace('’', "'"))


_LECTURE = re.compile(r'\b(?:reli[st]|relire|relisez|resume[rz]?|analyse[rz]?|verifie[rz]?|controle[rz]?|explique[rz]?|compare[rz]?|lis|lire|lisez)\b')

_ECRIRE = re.compile(r'\b(?:redig|prepar|ecri[stv]|etabli|dress|projet d)')
_QUESTION = re.compile(r'\A\W*(?:a |au |dans |de |jusqu.a )?(?:quel|quand|comment|pourquoi|combien|est-ce|peut-on|puis-je|qui\b|que\b)')

_MENACE = re.compile(r'\b(?:et |ou )?,? ?(?:a defaut|faute de|sous peine)\b[^.;\n]*')      # « mets en demeure et, à défaut, assignation » : la suite annoncée n'est pas l'acte demandé


def _demandes(question):
    """Les actes de la liste que la demande fait écrire. Une relecture, une synthèse ou une question n'en écrit aucun."""
    from .travaux135 import _VERBE, reconnaitre
    f, q = reconnaitre(question), plat(question)
    if (_LECTURE.search(q) and not _ECRIRE.search(q)) or (not f and not _ECRIRE.search(q) and (_QUESTION.search(q) or not re.search(r'\b' + _VERBE, q))):
        return []
    if re.search(r'\bmises? en demeure\b|\bmet(?:s|tre|tez)?\b[^.;\n]{0,60}\ben demeure\b', q):
        q = _MENACE.sub(lambda m: m[0] if _ECRIRE.search(m[0]) else ' ', q)
    return [a for a in ACTES if (not f or f['id'] in a['travaux']) and a['demande'].search(q) and not (a['sauf'] and a['sauf'].search(q))]


def _dossier(question, pieces):
    return plat('\n'.join([str(question or '')] + ['%s\n%s' % (p.get('titre') or '', p.get('texte') or '') for p in pieces or ()]))


def _concerne(m, dossier):
    return not (m['si'] and not m['si'].search(dossier)) and not (m['sauf'] and m['sauf'].search(dossier))


def pour_rediger(question, pieces):
    """Les mentions de l'acte demandé, avec leur article, données au rédacteur."""
    dossier, lignes = _dossier(question, pieces), []
    for a in _demandes(question):
        for m in a['mentions']:
            if _concerne(m, dossier):
                lignes.append('- %s (%s, %s) : %s' % (m['nom'], m['article'][1], m['article'][0], m['ecrire']))
    return ('\n\nMentions que la loi impose dans cet acte. Écris chacune, avec les données du dossier. Si une donnée manque, écris la mention avec un blanc « [À COMPLÉTER : …] ». N’en omets aucune :\n'
            + '\n'.join(dict.fromkeys(lignes))) if lignes else ''


def references(question, pieces):
    """[(code, numéro)] des textes qui imposent ces mentions : à lire avant d'écrire."""
    dossier = _dossier(question, pieces)
    return list(dict.fromkeys(tuple(x) for a in _demandes(question) for m in a['mentions'] if _concerne(m, dossier) for x in [m['article'], *(m.get('lire') or ())]))


def _ecrit(a, ecrit):
    """L'acte annoncé est-il dans la réponse ? Non pour une lettre qui en parle ou une explication."""
    return bool(a['texte'].search(ecrit)) and not (a['sauf_texte'] and a['sauf_texte'].search(ecrit))


def a_controler(question, texte):
    """[phrase] : ce que le programme ne sait pas vérifier dans l'acte écrit (annexes jointes, réalité d'une concession, régime applicable)."""
    ecrit = plat(texte)
    if len(ecrit) < 400:
        return []
    return [x['texte'] for a in _demandes(question) if _ecrit(a, ecrit) for x in a['controler'] if not x['si_texte'] or x['si_texte'].search(ecrit)]


def manquantes(question, texte, pieces):
    """[mention] que l'acte écrit ne contient pas."""
    ecrit, dossier, out = plat(texte), _dossier(question, pieces), []
    if len(ecrit) < 400:
        return []
    for a in _demandes(question):
        if not _ecrit(a, ecrit):
            continue
        for m in a['mentions']:
            if _concerne(m, dossier) and not (m['si_texte'] and not m['si_texte'].search(ecrit)) and not (m['sauf_texte'] and m['sauf_texte'].search(ecrit)) and not any(x.search(ecrit) for x in m['present']):
                out.append({**m, 'acte': a['nom'], 'bloque': bool(m.get('bloque')) and not (m['bloque_si'] and not m['bloque_si'].search(dossier + '\n' + ecrit))})
    return out


def a_reprendre(liste):
    return ['Mention obligatoire absente de l’acte : %s (%s, %s). À écrire : %s Si la donnée manque, laisse un blanc « [À COMPLÉTER : …] ».' % (m['nom'], m['article'][1], m['article'][0], m['ecrire']) for m in liste]


def _norme(s):
    return re.sub(r'[^a-z0-9]+', ' ', plat(s)).strip()


def en_vigueur(config, m, jour=''):
    """Le texte lu sur ce poste impose-t-il toujours cette mention, avec les mêmes mots ? Sans copie des codes : None, donc jamais de suspension."""
    from . import legi56126 as L
    try:
        if not L.etat(config)['articles']:
            return None
        from .fiabilite135 import _aujourdhui
        a = L.ConnecteurLocal(config).article({'code': m['article'][0], 'num': m['article'][1], 'date': jour or _aujourdhui()})
    except Exception:   # noqa: BLE001 — base illisible : on prévient sans suspendre
        return None
    return bool(a) and _norme(m['extrait']) in _norme(a.get('texte'))


def points(config, question, texte, pieces):
    """Au format des réflexes (``alje135``) : mêmes alertes, même suspension, même décision motivée de l'avocat."""
    from .alje135 import ABSENTE, NON_CONFIRMEE
    out = []
    for m in manquantes(question, texte, pieces):
        sur = en_vigueur(config, m)
        out.append({'id': m['id'], 'etat': 'reuni', 'applique': False, 'demande_contraire': False, 'extrait': '', 'passage': '', 'application': ABSENTE if sur else NON_CONFIRMEE, 'a_confirmer': '', 'correction': '',
                    'reflexe': {'id': m['id'], 'titre': '%s : %s' % (m['acte'], m['nom']), 'niveau': ('critique' if m.get('bloque') else 'majeur') if sur else 'a_verifier', 'regle': m['extrait'], 'articles': [m['article']],
                                'conduite': m['ecrire'], 'doute': m['ecrire'], 'bloque': bool(m.get('bloque') and sur), 'conditions': []}})
    return out

"""5.6.121 (lot SVB, cahier § 11, SV5) : banc de qualité des brouillons — cas réalistes fictifs, faux modèle local, mesures comparées à une
référence enregistrée.

Le banc rejoue, dans une base À PART (jamais celle du cabinet), une suite de travaux « Préparer ma réponse », « Relire ce contrat » et « Faire
le point » sur des dossiers fictifs (DURAND, MARTIN, KERVILAC, ZORVAL ; DOS-001…, adresses example.test). Pour chaque cas :

1. le contexte d'apprentissage est lu par le code réel (``qualite56121.contexte_redaction`` : règles du cabinet et du dossier, style personnel,
   exemples validés) ;
2. le **faux modèle local** (``FauxModele``, déterministe, aucun réseau) rédige le brouillon à partir de la trame du cas et applique ce que
   le contexte lui donne (formules, pièces citées, liste des points, prochaines étapes, formule de clôture des exemples) — comme un modèle qui
   suivrait parfaitement les consignes : le banc mesure donc la boucle d'apprentissage d'AxiorHub (relevé des écarts, préférences, contexte
   transmis), pas la qualité d'un modèle ;
3. le brouillon est déclaré prêt puis utilisé avec la version finale de l'avocat (``brouillon_pret``, ``brouillon_utilise`` : mêmes fonctions
   que les vrais travaux), ce qui nourrit l'apprentissage pour les cas suivants.

**Mesures** (``MESURES``), par travail et au total : distance d'édition moyenne, distance du dernier cas, part des brouillons utilisables sans
correction notable (distance ≤ ``SEUIL_UTILISABLE``), éléments attendus présents (``apprentissage5651._score``), préférences apprises.
**Règle de livraison** (``comparer``) : une mesure qui recule au-delà de la tolérance par rapport à la référence enregistrée
(``scripts/banc-qualite-reference.json``) rend la version **non livrable** ; ``scripts/banc-qualite.py`` sort alors en erreur, et l'essai
``tests/test_v56121_svb.py`` échoue.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import tempfile

SEUIL_UTILISABLE = 0.05
TOLERANCE = 0.01
OWNER = 'avocate@example.test'
# mesure : (sens, libellé) ; sens +1 : plus haut est meilleur ; -1 : plus bas est meilleur
MESURES = {'distance_moyenne': (-1, 'Distance d’édition moyenne'), 'distance_fin': (-1, 'Distance du dernier cas'),
           'utilisables': (1, 'Brouillons utilisables sans correction notable'), 'elements_attendus': (1, 'Éléments attendus présents'),
           'preferences_apprises': (1, 'Préférences apprises')}
GESTES = {'reponse': 'messagerie', 'contrat': 'dossier', 'point': 'valide'}
DOSSIERS = (('DOS-001', 'DURAND Claire'), ('DOS-002', 'MARTIN SARL'), ('DOS-003', 'KERVILAC SAS'), ('DOS-004', 'ZORVAL SA'))

DISPOSITION_AVANT = 'Je reste à votre disposition pour tout renseignement complémentaire.'
DISPOSITION_APRES = 'Je demeure à votre entière disposition pour tout renseignement complémentaire.'
RECOMMANDE_AVANT = 'Nous vous recommandons'
RECOMMANDE_APRES = 'Il est recommandé'


def _reponse(ident, dossier, adverse, faits, pieces, objet):
    """Réponse au client : trame du modèle, pièces que l'avocat cite (phrase → numéro), version finale de l'avocat."""
    corps = ['Bonjour,', '', 'Nous avons bien reçu votre message au sujet de %s.' % objet] + faits + [
        'Nous allons écrire à la société %s pour lui rappeler ses obligations.' % adverse, DISPOSITION_AVANT, '', 'Cordialement,', 'Le cabinet']
    return {'id': ident, 'travail': 'reponse', 'dossier': dossier, 'demande': 'Préparer ma réponse : %s' % objet, 'trame': '\n'.join(corps), 'pieces': pieces}


def _contrat(ident, dossier, points):
    lignes = ['Points à négocier'] + ['Point %d : %s. %s de %s.' % (i, titre, RECOMMANDE_AVANT, conseil) for i, (titre, conseil) in enumerate(points, 1)]
    return {'id': ident, 'travail': 'contrat', 'dossier': dossier, 'demande': 'Relire ce contrat', 'trame': '\n'.join(lignes), 'pieces': {}}


def _point(ident, dossier, faits, pieces, etapes):
    return {'id': ident, 'travail': 'point', 'dossier': dossier, 'demande': 'Faire le point sur ce dossier', 'trame': '\n'.join(['Point sur le dossier'] + faits),
            'pieces': pieces, 'etapes': etapes}


CAS = (
    _reponse('R1', 'DOS-001', 'KERVILAC', ['Le contrat signé le 12 mars prévoit un préavis de trois mois.', 'Votre dernière facture reste impayée à ce jour.'],
             {'Le contrat signé le 12 mars prévoit un préavis de trois mois': 2}, 'votre litige avec la société KERVILAC'),
    _contrat('C1', 'DOS-002', (('clause de non-concurrence', 'limiter sa durée à une année'), ('clause de responsabilité', 'plafonner l’indemnisation due'),
                               ('clause de résiliation', 'prévoir une mise en demeure préalable'))),
    _point('P1', 'DOS-003', ['La société ZORVAL a assigné notre client devant le tribunal de commerce.', 'Nous avons communiqué nos conclusions en réponse.',
                             'L’audience de plaidoirie est fixée au mois de mai.'],
           {'La société ZORVAL a assigné notre client devant le tribunal de commerce': 1}, 'Prochaines étapes : je reviens vers vous après l’audience de plaidoirie.'),
    _reponse('R2', 'DOS-002', 'ZORVAL', ['Le bon de commande mentionne une livraison au plus tard en juin.', 'La marchandise livrée présente des défauts visibles.'],
             {'Le bon de commande mentionne une livraison au plus tard en juin': 3}, 'la livraison de la société ZORVAL'),
    _contrat('C2', 'DOS-003', (('clause de confidentialité', 'réduire sa durée à trois années'), ('clause de prix', 'indexer le prix sur un indice public'),
                               ('clause attributive de juridiction', 'retenir le tribunal de votre siège'))),
    _point('P2', 'DOS-004', ['La société KERVILAC a résilié le contrat de distribution sans préavis.', 'Nous avons sollicité une indemnisation amiable.',
                             'Aucune réponse ne nous est parvenue à ce jour.'],
           {'La société KERVILAC a résilié le contrat de distribution sans préavis': 4}, 'Prochaines étapes : je vous propose une assignation en référé.'),
    _reponse('R3', 'DOS-003', 'MARTIN', ['Le bail commercial a été renouvelé en janvier.', 'Le bailleur réclame une révision du loyer.'],
             {'Le bail commercial a été renouvelé en janvier': 1}, 'la révision du loyer demandée par la société MARTIN'),
    _contrat('C3', 'DOS-004', (('clause de garantie', 'étendre la garantie aux vices cachés'), ('clause de cession', 'soumettre la cession à votre accord'),
                               ('clause de pénalités', 'supprimer les pénalités forfaitaires'))),
    _point('P3', 'DOS-001', ['Madame DURAND a reçu une proposition transactionnelle.', 'Le montant proposé couvre une partie du préjudice.',
                             'Votre décision est attendue pour poursuivre.'],
           {'Madame DURAND a reçu une proposition transactionnelle': 5}, 'Prochaines étapes : je reviens vers vous dès réception de votre accord.'),
    _reponse('R4', 'DOS-004', 'KERVILAC', ['La mise en demeure a été reçue par la société KERVILAC.', 'Elle conteste devoir la somme réclamée.'],
             {'La mise en demeure a été reçue par la société KERVILAC': 6}, 'la contestation de la société KERVILAC'),
    _contrat('C4', 'DOS-001', (('clause de durée', 'prévoir une tacite reconduction annuelle'), ('clause de sous-traitance', 'interdire la sous-traitance'),
                               ('clause de propriété intellectuelle', 'conserver vos droits sur les créations'))),
    _point('P4', 'DOS-002', ['La société MARTIN a obtenu une ordonnance favorable.', 'L’adversaire a interjeté appel de cette ordonnance.',
                             'La cour fixera prochainement un calendrier de procédure.'],
           {'La société MARTIN a obtenu une ordonnance favorable': 2}, 'Prochaines étapes : je vous propose de préparer nos écritures d’appel.'),
)


# ================================================================================================ version de l'avocat et faux modèle
def _citer(texte, pieces):
    for phrase, numero in pieces.items():
        texte = texte.replace(phrase + '.', '%s (pièce n° %d).' % (phrase, numero))
    return texte


def _en_liste(texte):
    return '\n'.join(('- ' + l) if l.startswith('Point ') and ':' in l[:12] else l for l in texte.split('\n'))


def _etapes(texte, etapes):
    return texte + '\n' + etapes if etapes else texte


def version_avocat(cas):
    """Version finale de l'avocat (habitudes constantes du cabinet fictif)."""
    t = cas['trame'].replace(DISPOSITION_AVANT, DISPOSITION_APRES).replace(RECOMMANDE_AVANT, RECOMMANDE_APRES).replace('Cordialement,', 'Bien à vous,')
    t = _citer(t, cas['pieces'])
    if cas['travail'] == 'contrat':
        t = _en_liste(t)
    if cas['travail'] == 'point':
        t = _etapes(t, cas.get('etapes'))
    return t


CLOTURE = re.compile(r'^(?:cordialement|bien à vous|bien cordialement|je vous prie)[^\n]{0,80}$', re.I)


class FauxModele:
    """Modèle local simulé : rédige la trame du cas et suit à la lettre les consignes et exemples reçus. Aucun réseau ; ``appels`` compte les
    rédactions."""

    def __init__(self):
        self.appels = 0

    def rediger(self, cas, contexte):
        self.appels += 1
        t = cas['trame']
        regles = ' \n'.join(contexte.get('regles') or [])
        for apres, avant in re.findall(r'Écrire « (.+?) » plutôt que « (.+?) »', regles):
            if '[' not in avant and '[' not in apres:
                t = t.replace(avant, apres)
        fin = re.search(r'Terminer par « (.+?) »', regles)
        cloture = fin.group(1) if fin else ''
        if not cloture:                                   # d'abord les écrits validés : formule de clôture de l'exemple le plus proche
            for ex in contexte.get('exemples') or []:
                lignes = [l.strip() for l in str(ex.get('texte') or '').split('\n') if l.strip()]
                trouve = next((l for l in reversed(lignes[-4:]) if CLOTURE.match(l)), '')
                if trouve:
                    cloture = trouve
                    break
        if cloture:
            t = '\n'.join(cloture if CLOTURE.match(l.strip()) else l for l in t.split('\n'))
        if 'Citer les pièces par leur numéro' in regles:
            t = _citer(t, cas['pieces'])
        if 'sous forme de liste' in regles:
            t = _en_liste(t)
        if 'prochaines étapes' in regles and cas.get('etapes'):
            t = _etapes(t, cas['etapes'])
        return t


# ================================================================================================ exécution
def config_banc(base):
    """Configuration d'une base à part : dossiers fictifs, aucun modèle ni service (le modèle réel est interdit)."""
    base = Path(base)
    (base / 'state').mkdir(parents=True, exist_ok=True)
    matters = [{'id': i, 'client_name': nom, 'path': '/Dossiers/%s' % i, 'references': [i], 'aliases': [], 'correspondents': []} for i, nom in DOSSIERS]
    fichier = base / 'matters.json'
    fichier.write_text(json.dumps(matters, ensure_ascii=False), encoding='utf-8')
    try:
        import os
        os.chmod(fichier, 0o600)
    except OSError:
        pass
    return {'mode': 'drafts', 'state_dir': str(base / 'state'), 'matters_file': str(fichier), 'mail': {'own_addresses': ['cabinet@example.test']},
            'nextcloud': {'roots': ['/Dossiers']}, 'documents': {}, 'ollama': {'model': 'interdit'}, 'calendar': {'urls': []}}


@contextmanager
def base_temporaire():
    from .desk import Desk
    with tempfile.TemporaryDirectory(prefix='banc-qualite-') as dossier:
        desk = Desk(config_banc(dossier))
        desk.setting('qualite56121:reglages', {'application': 'automatique'})      # 5.6.133 : le banc mesure les préférences une fois acceptées
        try:
            yield desk
        finally:
            desk.db.close()


def executer(desk, cas=CAS, modele=None, owner=OWNER):
    """Rejoue les cas dans ``desk`` (base à part) ; rend ``{'cas': [...], 'mesures': {...}}``."""
    from . import qualite56121 as Q
    from .apprentissage5651 import _score
    from .membres5650 import set_viewer
    modele = modele or FauxModele()
    set_viewer(frozenset())
    lignes = []
    for c in cas:
        contexte = Q.contexte_redaction(desk, owner, c['dossier'], c['travail'], c['demande'], hidden=frozenset())
        brouillon = modele.rediger(c, contexte)
        final = version_avocat(c)
        Q.brouillon_pret(desk, c['travail'], 'banc_qualite56121', c['id'], owner, brouillon, c['dossier'])
        m = Q.brouillon_utilise(desk, 'banc_qualite56121', owner, final, GESTES[c['travail']], ref=c['id']) or {}
        lignes.append({'cas': c['id'], 'travail': c['travail'], 'distance': m.get('distance'), 'elements': round(_score(final, brouillon), 4),
                       'regles_recues': len(contexte['regles']), 'exemples_recus': len(contexte['exemples'])})
    Q.ensure_schema(desk)
    apprises = desk.db.execute("SELECT COUNT(*) FROM qualite56121_preferences WHERE etat='active'").fetchone()[0]
    return {'cas': lignes, 'mesures': _agreger(lignes, apprises), 'appels_modele': modele.appels}


def _agreger(lignes, apprises):
    def bloc(rows):
        d = [r['distance'] if r['distance'] is not None else 1.0 for r in rows]
        return {'distance_moyenne': round(sum(d) / len(d), 4), 'distance_fin': round(d[-1], 4),
                'utilisables': round(sum(1 for x in d if x <= SEUIL_UTILISABLE) / len(d), 4),
                'elements_attendus': round(sum(r['elements'] for r in rows) / len(rows), 4)}
    out = {}
    for t in ('reponse', 'contrat', 'point'):
        rows = [r for r in lignes if r['travail'] == t]
        if rows:
            out[t] = bloc(rows)
    out['total'] = dict(bloc(lignes), preferences_apprises=apprises)
    return out


def lancer():
    """Banc complet dans une base temporaire ; rend le résultat (mesures, détail par cas)."""
    with base_temporaire() as desk:
        return executer(desk)


# ================================================================================================ règle de livraison
def comparer(mesures, reference, tolerance=TOLERANCE):
    """``{'livrable': bool, 'reculs': [...], 'progres': [...]}`` : chaque mesure de la référence est comparée dans son sens ; une mesure absente
    compte comme un recul."""
    reculs, progres = [], []
    for groupe, valeurs in (reference or {}).items():
        actuel = (mesures or {}).get(groupe) or {}
        for cle, ref in valeurs.items():
            sens = MESURES.get(cle, (1, cle))[0]
            v = actuel.get(cle)
            if v is None:
                reculs.append({'groupe': groupe, 'mesure': cle, 'reference': ref, 'actuel': None})
                continue
            ecart = (v - ref) * sens
            if ecart < -tolerance:
                reculs.append({'groupe': groupe, 'mesure': cle, 'reference': ref, 'actuel': v})
            elif ecart > tolerance:
                progres.append({'groupe': groupe, 'mesure': cle, 'reference': ref, 'actuel': v})
    return {'livrable': not reculs, 'reculs': reculs, 'progres': progres}


def lire_reference(chemin):
    return json.loads(Path(chemin).read_text(encoding='utf-8'))['mesures']


def ecrire_reference(chemin, resultat):
    Path(chemin).write_text(json.dumps({'format': 'banc-qualite-1', 'mesures': resultat['mesures']}, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                            encoding='utf-8', newline='\n')

"""5.6.123 : « Proposer une modification » d'un pack de droit (demande de l'avocat, 2026-12-16).

Un cabinet qui a adapté une pièce d'un pack (``packs56121.adapter``) peut la proposer au projet : AxiorHub prépare une PROPOSITION (fichier
JSON, format ``axiorhub-proposition-pack-1`` : pack, version d'origine, pièce, empreintes, différence ligne à ligne, contenu proposé, motif,
sources officielles) et l'adresse d'une demande pré-remplie sur le dépôt public. **AxiorHub n'envoie rien** : l'administrateur télécharge le
fichier, ouvre la demande dans son navigateur, la relit, joint le fichier et la publie lui-même. Le mainteneur l'accepte ou la refuse ; une
proposition acceptée entre dans une nouvelle version signée du pack (catalogue « packs-de-droit »).

Garde-fous : motif et au moins une source officielle (https) obligatoires ; rien de personnel — adresses de courriel hors domaines
d'exemple, numéros de téléphone, IBAN, et les noms des clients et parties du registre des dossiers du cabinet sont refusés (le message dit
quoi retirer, sans répéter la valeur) ; taille bornée ; une proposition ne porte que sur une pièce adaptée et valide.
"""
from datetime import datetime, timezone
import difflib
from html import escape as e
import hashlib
import json
import re
import urllib.parse

from .common import Stop

DEPOT = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote'
FORMAT = 'axiorhub-proposition-pack-1'
MOTIF_MIN = 20
MOTIF_MAX = 2000
SOURCES_MAX = 10
CORPS_URL_MAX = 6000            # au-delà, la demande renvoie au fichier joint (limite pratique des adresses)
MESSAGES = {
    'proposition_motif': 'Expliquez la modification proposée (au moins 20 caractères).',
    'proposition_sources': 'Indiquez au moins une source officielle (adresse https) qui fonde la modification.',
    'proposition_rien_a_proposer': 'Aucune version du cabinet à proposer pour cette pièce : adaptez-la d’abord, puis proposez-la.',
    'proposition_personnelle': 'La proposition contient des données personnelles ou propres au cabinet : retirez-les avant de proposer.',
}
COURRIEL = re.compile(r'[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}')
EXEMPLES = ('example.test', 'example.com', 'example.org', 'example.net', 'exemple.fr')
TELEPHONE = re.compile(r'(?<![\w/.-])(?:\+\d{1,3}[ .-]?)?(?:\(?0\d\)?[ .-]?)(?:\d{2}[ .-]?){4}(?!\w)')
IBAN = re.compile(r'\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b')
URL = re.compile(r'^https://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[^\s<>"\']*)?$')


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .packs56121 import message as m
    return m(code)


def _noms_du_cabinet(desk):
    """Noms des clients, parties et alias du registre (3 lettres au moins) : jamais dans une proposition publique."""
    try:
        from .common import load_matters
        rows = load_matters(desk.c, unfiltered=True)
    except Exception:   # noqa: BLE001 — registre illisible : pas de liste (les autres contrôles restent)
        return set()
    noms = set()
    for m in rows:
        for v in [m.get('client_name')] + list(m.get('aliases') or ()) + [c.get('name') for c in (m.get('correspondents') or ()) if isinstance(c, dict)]:
            v = str(v or '').strip()
            if len(v) >= 3:
                noms.add(v)
    return noms


def controler(desk, textes):
    """Motifs refusés trouvés dans ``textes`` (libellés seulement, jamais la valeur trouvée)."""
    tout = '\n'.join(str(t or '') for t in textes)
    motifs = []
    if any(not m.group(0).lower().endswith(EXEMPLES) for m in COURRIEL.finditer(tout)):
        motifs.append('adresse de courriel')
    if TELEPHONE.search(tout):
        motifs.append('numéro de téléphone')
    if IBAN.search(tout):
        motifs.append('IBAN')
    bas = tout.casefold()
    if any(re.search(r'(?<!\w)' + re.escape(n.casefold()) + r'(?!\w)', bas) for n in _noms_du_cabinet(desk)):
        motifs.append('nom d’un client ou d’une partie du cabinet')
    return motifs


def _sources(brut):
    if isinstance(brut, (list, tuple)):   # la page envoie une liste (une adresse par ligne)
        brut = '\n'.join(str(x) for x in brut)
    lignes =[x.strip() for x in re.split(r'[\s,;]+', str(brut or '')) if x.strip()]
    sources = [x for x in lignes if URL.match(x)][:SOURCES_MAX]
    if not sources:
        raise Stop('proposition_sources')
    return sources


def preparer(desk, acteur, code, nom, motif, sources, signature=''):
    """Proposition prête à télécharger et adresse de la demande pré-remplie ; rien n'est envoyé ni enregistré hors du journal d'audit."""
    from . import packs56121 as P
    from . import __version__ as version_logiciel
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    motif = str(motif or '').strip()
    if not MOTIF_MIN <= len(motif) <= MOTIF_MAX:
        raise Stop('proposition_motif')
    sources = _sources(sources)
    signature = str(signature or '').strip()[:120]
    c = P.dossier_du_code(code)
    st = P.etat(desk, c)
    p = next((x for x in st['pieces'] if x['nom'] == nom), None)
    if not p or not p.get('cabinet') or p.get('etat_origine') != 'valide':
        raise Stop('proposition_rien_a_proposer')
    org = P.origine(desk, c)
    origine = P._texte_origine(org, nom) or ''
    propose = P.piece(desk, c, nom)
    if isinstance(propose, dict):
        propose = json.dumps(propose, ensure_ascii=False, indent=1) + '\n'
    propose = str(propose or '')
    if propose == origine:
        raise Stop('proposition_rien_a_proposer')
    diff = list(difflib.unified_diff(origine.splitlines(), propose.splitlines(), 'origine/%s/%s' % (c, nom), 'proposition/%s/%s' % (c, nom),
                                     lineterm='', n=2))
    motifs = controler(desk, [propose, motif, signature] + sources)
    if motifs:
        from .erreurs5634 import Qualified
        raise Qualified('proposition_personnelle', precision=', '.join(motifs))
    le = datetime.now(timezone.utc).isoformat(timespec='seconds')
    prop = {'format': FORMAT, 'pack': c, 'version_origine': org.get('version'), 'piece': nom,
            'empreinte_origine': 'sha256:' + hashlib.sha256(origine.encode('utf-8')).hexdigest(),
            'empreinte_proposee': 'sha256:' + hashlib.sha256(propose.encode('utf-8')).hexdigest(),
            'motif': motif, 'sources': sources, 'proposee_par': signature, 'le': le, 'logiciel': version_logiciel,
            'difference': diff, 'contenu_propose': propose}
    fichier = 'proposition-pack-%s-%s-%s.json' % (c, re.sub(r'[^A-Za-z0-9._-]+', '-', nom), le[:10])
    titre = 'Proposition pour le pack %s : %s' % (c, nom)
    extrait = '\n'.join(diff)
    corps = ('**Pack** : %s (version d’origine %s)\n**Pièce** : `%s`\n\n**Motif**\n\n%s\n\n**Sources officielles**\n\n%s\n\n'
             '**Différence**\n\n```diff\n%s\n```\n\nFichier de la proposition joint : `%s` (préparé par AxiorHub Pilote %s).%s') % (
        c, org.get('version'), nom, motif, '\n'.join('- ' + s for s in sources), extrait, fichier, version_logiciel,
        ('\n\nProposée par : %s' % signature) if signature else '')
    if len(corps) > CORPS_URL_MAX:
        corps = corps.replace('```diff\n%s\n```' % extrait, '(différence trop longue : voir le fichier joint)')
    url = DEPOT + '/issues/new?' + urllib.parse.urlencode({'title': titre, 'body': corps})
    desk.audit('packs56123_proposition_preparee', {'pack': c, 'piece': nom, 'lignes': len(diff)})
    return {'ok': True, 'fichier': fichier, 'proposition': json.dumps(prop, ensure_ascii=False, indent=1) + '\n', 'demande': url,
            'message': 'Proposition prête : téléchargez le fichier, puis ouvrez la demande sur GitHub, relisez-la, joignez le fichier et '
                       'publiez-la vous-même. AxiorHub n’a rien envoyé.'}


def form_html(nom):
    """Formulaire sous une pièce adaptée (page « Packs de droit »)."""
    return ('<details class="pk123-proposer" data-pk123-proposer><summary>Proposer cette modification au projet</summary>'
            '<p class="ax-muted">Votre version de « %s » peut servir à tous les cabinets. AxiorHub prépare une proposition (fichier et demande '
            'pré-remplie sur GitHub) ; rien n’est envoyé sans vous : vous relisez et publiez la demande vous-même. Aucune donnée personnelle '
            'ni propre au cabinet n’est acceptée.</p>'
            '<form data-pk123-form><label>Motif de la modification<textarea name="motif" rows="4" maxlength="%d" required></textarea></label>'
            '<label>Sources officielles (une adresse https par ligne)<textarea name="sources" rows="3" required></textarea></label>'
            '<label>Nom ou pseudonyme à afficher (facultatif)<input name="signature" maxlength="120"></label>'
            '<p><button type="submit" class="ax-btn">Préparer la proposition</button></p></form>'
            '<p class="pk123-resultat" role="status" aria-live="polite" data-pk123-resultat></p></details>') % (e(nom), MOTIF_MAX)


def nouveau_pack_html():
    """Lien vers une demande pré-remplie pour proposer un pack pour un droit qui n'en a pas (liste des packs)."""
    corps = ('**Droit proposé** (pays, province ou État) :\n\n**Sources officielles** (législation, jours fériés, taxes, registres) :\n\n'
             '**Relecteur** : avocat ou juriste du pays prêt à relire le pack (facultatif)\n\n'
             'Rien de personnel ni de propre à un cabinet.')
    url = DEPOT + '/issues/new?' + urllib.parse.urlencode({'title': 'Proposition d’un nouveau pack de droit', 'body': corps})
    return ('<p class="pk123-nouveau">Un droit manque ? <a href="%s" target="_blank" rel="noopener noreferrer">Proposer un nouveau pack</a> '
            '(demande pré-remplie sur GitHub, à relire et publier vous-même).</p>') % e(url, quote=True)

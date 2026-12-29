"""5.6.134 (lot EQ) : une seule IA, ou une équipe ? AxiorHub en décide d'après le travail demandé, ou le propose.

Des règles fixes, lisibles et sans appel à l'IA : la décision ne coûte rien et se vérifie. Un travail lourd part en équipe ; un travail intermédiaire part avec une seule IA,
et l'équipe est proposée à côté ; un travail simple reste à une seule IA. Une équipe qui emploie une IA externe n'est jamais lancée sans un geste : elle est proposée."""
import json
import re

from . import approfondi133 as A, equipe134 as Q
from .common import Stop
from .navigation133 import tr

CHOIX = {'decide': 'L’IA décide', 'propose': 'L’IA propose, je choisis', 'demande': 'Seulement si je le demande'}
AIDES = {'decide': 'Un travail lourd part en équipe. En cas de doute, l’équipe vous est proposée.', 'propose': 'Rien ne part en équipe sans votre clic.', 'demande': 'Une seule IA travaille, sauf si vous confiez le travail à l’équipe.'}
REGLAGE = 'equipe134:choix:%s'
EQUIPE, PROPOSER = 3, 2                                # points nécessaires pour lancer l'équipe, pour la proposer
BEAUCOUP = 12                                         # pièces lues à partir desquelles le dossier est long à lire
RAISONS = {'demande': 'vous demandez une équipe', 'plusieurs': 'plusieurs documents demandés', 'fond': 'acte ou étude de fond', 'critique': 'regard critique demandé',
           'droit': 'recherche de droit demandée', 'pieces': 'beaucoup de pièces à lire', 'complet': 'travail approfondi demandé'}

_NON = re.compile(r"\b(?:sans\s+(?:l[’']\s*)?[ée]quipe|(?:une\s+)?seule\s+IA|un\s+seul\s+agent)\b", re.I)
_OUI = re.compile(r"(?<!travail )\ben\s+[ée]quipe\b|\bavec\s+(?:(?:ton|votre)\s+[ée]quipe\b|(?:mon\s+|notre\s+|une\s+|l[’'])[ée]quipe\s+d[’']agents?\b)|\bplusieurs\s+(?:agents?\s+)?IA\b", re.I)
_TRAVAUX = tuple(re.compile(x, re.I) for x in (
    r"\bchronologie", r"\bnotes?\s+(?:de|sur|d[’']|juridique|interne)|\banalyse|\b[ée]tude\b|\bsynth[èe]se|\bconsultation", r"\bconclusions\b|\bassignation|\brequ[êe]te|\bm[ée]moire\b|\bd[ée]claration\s+(?:de\s+cr[ée]ance|d[’']appel)",
    r"\bmise\s+en\s+demeure|\bcourriers?\b|\blettres?\b", r"\b(?:r[ée]dig\w+|pr[ée]par\w+|[ée]tabli\w*)\s+(?:un|le)\s+(?:projet\s+de\s+)?contrat|\bprotocole|\bavenant", r"\bbordereau", r"\bd[ée]compte|\bchiffrage|\bcalcule[rz]?\b|\btableau", r"\bplan\s+(?:d[’']|de)|\bstrat[ée]gie"))
_FOND = re.compile(r"\bconclusions\b|\bassignation|\bm[ée]moire\s+(?:en|devant|de|pour)|\brequ[êe]te|\bconsultation\b|\baudit|\bprotocole|\bd[ée]claration\s+(?:de\s+cr[ée]ance|d[’']appel)|\bgarantie\s+d[’']actif|\bdue\s+diligence", re.I)
_CRITIQUE = re.compile(r"\bcontradictoire|\bpoints?\s+faibles?|\bobjections?|\bcritique[rz]?\b|\b(?:second|autre)\s+(?:avis|regard)|\bseconde\s+opinion|\brisques?\b|\barguments?\s+(?:adverses?|contraires?|de\s+l[’']\s*(?:adversaire|autre\s+partie))|"
                       r"\br[ée]pon(?:d[srz]?|dre|dez)\s+(?:aux?|[àa])\s+(?:l[’']\s*)?(?:arguments?|conclusions|moyens|adversaire)", re.I)
_DROIT = re.compile(r"\bjurisprudence|\bfondements?\s+juridiques?|\ben\s+droit\b|\btextes?\s+applicables?|\bd[ée]cisions?\s+(?:de\s+justice|r[ée]centes?)|\bmoyens\s+de\s+droit|\brecherche\s+(?:juridique|de\s+droit)", re.I)


def choix(desk, owner):
    v = desk.settings(REGLAGE % owner, 'decide')
    return v if v in CHOIX else 'decide'


def choisir(desk, owner, valeur):
    if valeur not in CHOIX:
        raise Stop('equipe134_choix')
    desk.setting(REGLAGE % owner, valeur)
    desk.audit('equipe134_choix', {'par': owner, 'choix': valeur})


def juger(question, pieces=0):
    """(« equipe », « proposer » ou « seule » ; raisons, dans l'ordre) pour un travail demandé."""
    q = ' '.join(str(question or '').split())
    if _NON.search(q) or not A.demande(q):
        return 'seule', []
    if _OUI.search(q):
        return 'equipe', ['demande']
    travaux = sum(bool(x.search(q)) for x in _TRAVAUX)
    points = {'plusieurs': min(2, max(0, travaux - 1)), 'fond': bool(_FOND.search(q)), 'critique': bool(_CRITIQUE.search(q)), 'droit': bool(_DROIT.search(q)),
              'pieces': pieces >= BEAUCOUP, 'complet': bool(A._COMPLET.search(q))}      # noqa: SLF001
    total = sum(int(v) for v in points.values())
    return 'equipe' if total >= EQUIPE else 'proposer' if total >= PROPOSER else 'seule', [k for k, v in points.items() if v]


def _phrase(raisons):
    return tr('Ce travail se prête à une équipe : %s.') % ', '.join(tr(RAISONS[r]) for r in raisons)


def avant(desk, args, matter, fil, message_id, question):
    """Dans la discussion, quand rien n'a été confié à l'équipe : texte d'attente si elle est mise au travail ; None sinon, et la réponse suit son cours."""
    from .agents56121 import _role_de
    from .rapide5680 import is_voice
    owner = str(args.get('auteur') or args.get('demandeur') or 'cabinet')
    if not matter or args.get('key') or is_voice(args.get('purpose')) or not A.actif(desk) or not A.demande(question):
        return None
    Q.ensure_schema(desk)
    desk.db.execute("UPDATE equipes134_travaux SET etat='refuse',modifie=? WHERE owner=? AND dossier=? AND etat='propose'", (desk.now(), owner, matter))      # une nouvelle demande remplace l'offre
    desk.db.commit()
    mode, pieces = choix(desk, owner), A._pieces_lues(desk, matter)      # noqa: SLF001
    avis, raisons = juger(question, pieces)
    if avis == 'seule' or (mode == 'demande' and raisons != ['demande']) or not (pieces or args.get('attachment_ids')):
        return None
    try:
        prevu = Q.annonce(desk, owner, _role_de(desk, owner), matter, travail=question)
    except Stop:                                      # équipe impossible pour ce compte : la réponse habituelle suffit
        return None
    if prevu['bloque']:
        return None
    lance = (avis == 'equipe' and mode == 'decide' or raisons == ['demande']) and not prevu['externes']
    ident = Q.inscrire(desk, owner, args, matter, fil, message_id, prevu, 'prevu' if lance else 'propose', phrase=_phrase(raisons), choisie=True)
    desk.audit('equipe134_decision', {'dossier': matter, 'avis': avis, 'raisons': raisons, 'lancee': bool(lance), 'travail': ident})
    if not lance:
        return None
    return _phrase(raisons) + ' ' + Q.attente(desk, prevu, matter, question)


def _offre(desk, owner, ident):
    r = desk.db.execute("SELECT * FROM equipes134_travaux WHERE id=? AND owner=? AND etat='propose'", (str(ident), owner)).fetchone()
    if not r:
        raise Stop('equipe134_offre')
    return r


def _arreter_seule(desk, tache):
    """L'IA seule qui avait commencé ce travail s'arrête : un seul résultat arrive."""
    r = desk.db.execute("SELECT id FROM jobs WHERE kind='travail133' AND json_valid(args) AND json_extract(args,'$.fil133')=? AND json_extract(args,'$.message133')=? AND status IN ('pending','running','suspended') "
                        'ORDER BY id DESC LIMIT 1', (tache['fil133'], tache['message133'])).fetchone()
    if r:
        try:
            desk.cancel_job(r['id'])
        except Stop as ex:
            if str(ex).split(':')[0] not in ('operation_deja_terminee', 'operation_absente'):
                raise


def accepter(desk, owner, ident):
    r = _offre(desk, owner, ident)
    tache = json.loads(r['equipe'])['tache']
    _arreter_seule(desk, tache)
    desk.db.execute("UPDATE equipes134_travaux SET etat='prevu',modifie=? WHERE id=?", (desk.now(), r['id']))
    desk.db.commit()
    try:
        desk.enqueue(Q.TRAVAIL, tache)
    except Stop:
        desk.db.execute("UPDATE equipes134_travaux SET etat='propose' WHERE id=?", (r['id'],))
        desk.db.commit()
        raise
    desk.audit('equipe134_offre_acceptee', {'travail': r['id'], 'par': owner})


def refuser(desk, owner, ident):
    r = _offre(desk, owner, ident)
    desk.db.execute("UPDATE equipes134_travaux SET etat='refuse',modifie=? WHERE id=?", (desk.now(), r['id']))
    desk.db.commit()
    desk.audit('equipe134_offre_refusee', {'travail': r['id'], 'par': owner})


def seule(desk, owner, ident):
    """L'équipe lancée par AxiorHub s'arrête ; une seule IA reprend le même travail."""
    r = Q._a_moi(desk, owner, ident)                  # noqa: SLF001
    eq = json.loads(r['equipe'])
    if not eq.get('choisie'):
        raise Stop('equipe134_travail_absent')
    desk.db.execute("UPDATE equipes134_travaux SET etat='annule',modifie=? WHERE id=?", (desk.now(), r['id']))
    desk.db.commit()
    Q._arreter_tache(desk, r['id'])                   # noqa: SLF001
    Q._clore(desk, r['id'], 'annule', A._dire(desk, r['fil'], tr('L’équipe s’arrête. Une seule IA reprend ce travail ; le résultat arrivera ici.')))      # noqa: SLF001
    desk.enqueue(A.TRAVAIL, {k: v for k, v in eq['tache'].items() if k != 'travail134'})
    desk.audit('equipe134_une_seule_ia', {'travail': r['id'], 'par': owner})


def offres(desk, owner, matter):
    """Équipe proposée pour le dernier travail demandé dans ce dossier, tant que l'avocat n'a pas répondu ; un jour au plus."""
    out = []
    for r in desk.db.execute("SELECT id,equipe FROM equipes134_travaux WHERE owner=? AND dossier=? AND etat='propose' AND julianday(cree)>julianday(?)-1 ORDER BY cree DESC LIMIT 1", (owner, matter, desk.now())):
        eq = json.loads(r['equipe'])
        out.append({'id': r['id'], 'equipe': eq['nom'], 'etat': 'propose', 'texte': eq.get('phrase') or '', 'annonce': eq.get('annonce') or ''})
    return out

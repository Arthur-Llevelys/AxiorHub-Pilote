"""5.6.134 (lot AZ) : file des travaux de la conduite — un travail à la fois par dossier, repris après une coupure, jamais deux fois.

- **Réservation** : un jeton et un bail court, prolongé par un battement tant que le travail tourne (``Battement``, connexion séparée) : une
  rédaction de quarante minutes garde sa place ; un ordinateur éteint la perd en trois minutes.
- **Échec** : motif lisible, erreur d'origine et date de chaque essai conservés (``az134_essai``). Un travail en erreur repasse derrière les
  autres et compte son essai, quelle que soit l'étape qui a échoué : il ne bloque jamais la file.
- **Attente** (IA absente, pause, base du dossier occupée) : n'est pas un échec et ne consomme aucun essai.
- Deux travailleurs peuvent se présenter ensemble : un dossier n'a qu'un travail en cours, l'autre travailleur prend le dossier suivant."""
from datetime import datetime, timezone
import json
import re
import threading
import uuid

from .common import Stop

BAIL = 180                       # secondes ; prolongé toutes les 60 s par le battement
ESSAIS = 3
RESERVES = ('job-', 'signal-', 'evt-', 'dos-')      # préfixes des identifiants fabriqués ici : refusés dans une demande venue de l'écran
ACTIFS = ('attente', 'en_cours')
ETATS = {'attente': 'Programmée', 'en_cours': 'En cours', 'fini': 'Prête', 'echec': 'Échec', 'annule': 'Arrêtée'}


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def operation_libre(valeur):
    """Identifiant d'opération reçu de l'extérieur : jamais un préfixe réservé (sinon il se confondrait avec un travail ou un signal)."""
    v = str(valeur or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', v) or v.lower().startswith(RESERVES):
        raise Stop('operation134_invalide')
    return v


def programmer(b, dossier, etape, producteur, empreinte, args=None, ia=False, maximum=ESSAIS, relancer=False):
    """Met une étape en file. Un travail déjà connu est rendu avec son état RÉEL : annulé ou échoué n'est jamais annoncé « programmé ».
    ``relancer`` : geste de l'avocat, remet en file un travail échoué, arrêté ou fini."""
    ident = 'job-' + empreinte[:40]
    with b.transaction():
        b.verrou('file|' + dossier)
        r = b.un('SELECT id,etat,motif FROM az134_job WHERE cabinet=? AND id=?', b.cabinet, ident)
        actif = b.un("SELECT id,etat,motif FROM az134_job WHERE cabinet=? AND dossier=? AND etape=? AND etat IN ('attente','en_cours')", b.cabinet, dossier, etape)
        if actif:
            return {**actif, 'nouveau': False}
        t, h = maintenant(), b.heure()
        if r:
            if not relancer:
                return {**r, 'nouveau': False}
            b.x("UPDATE az134_job SET etat='attente',maximum=essais+?,jeton='',bail=0,suivant=?,motif='',detail='',modifie=? WHERE cabinet=? AND id=?", maximum, h, t, b.cabinet, ident)
            return {'id': ident, 'etat': 'attente', 'motif': '', 'nouveau': True}
        b.x('INSERT INTO az134_job(cabinet,id,dossier,etape,producteur,ia,empreinte,args,etat,essais,maximum,jeton,bail,suivant,motif,detail,resultat,cree,modifie) '
            "VALUES(?,?,?,?,?,?,?,?,'attente',0,?,'',0,?,'','','',?,?)",
            b.cabinet, ident, dossier, etape, producteur, int(ia), empreinte, json.dumps(args or {}, ensure_ascii=False, sort_keys=True), maximum, h, t, t)
    return {'id': ident, 'etat': 'attente', 'motif': '', 'nouveau': True}


def _clore_perdus(b, h):
    """Travaux dont l'ordinateur s'est arrêté : remis en file, ou en échec quand les essais sont épuisés. Rend les échecs définitifs."""
    perdus = []
    for r in b.tous("SELECT * FROM az134_job WHERE cabinet=? AND etat='en_cours' AND bail<?" + (' FOR UPDATE SKIP LOCKED' if b.pg else ''), b.cabinet, h):
        _clore_essai(b, r, 'interrompu', 'travail134_interrompu', '')
        fini = r['essais'] >= r['maximum']
        b.x('UPDATE az134_job SET etat=?,jeton=?,bail=0,suivant=?,motif=?,modifie=? WHERE cabinet=? AND id=?', 'echec' if fini else 'attente', '', h,
            'travail134_interrompu', maintenant(), b.cabinet, r['id'])
        if fini:
            perdus.append(r)
    return perdus


def reserver(b, ia=False, bail=BAIL, dossier='', sauf=()):
    """(travail réservé ou None, travaux définitivement perdus). Le plus ancien passe d'abord ; un dossier déjà en cours est laissé.
    ``dossier`` : celui-là seulement ; ``sauf`` : dossiers en pause."""
    with b.transaction():
        b.verrou('reserver')
        h = b.heure()
        perdus = _clore_perdus(b, h)
        sauf = sorted(sauf)[:500]
        r = b.un("SELECT * FROM az134_job j WHERE j.cabinet=? AND j.etat='attente' AND j.suivant<=? AND j.ia=?" + (' AND j.dossier=?' if dossier else '')
                 + (' AND j.dossier NOT IN (%s)' % ','.join('?' * len(sauf)) if sauf else '') + " AND NOT EXISTS("
                 "SELECT 1 FROM az134_job k WHERE k.cabinet=j.cabinet AND k.dossier=j.dossier AND k.etat='en_cours') ORDER BY j.suivant,j.cree,j.id LIMIT 1",
                 *((b.cabinet, h, int(ia)) + ((dossier,) if dossier else ()) + tuple(sauf)))
        if not r:
            return None, perdus
        jeton, t = uuid.uuid4().hex, maintenant()
        b.x("UPDATE az134_job SET etat='en_cours',jeton=?,bail=?,essais=essais+1,modifie=? WHERE cabinet=? AND id=?", jeton, h + bail, t, b.cabinet, r['id'])
        numero = int(b.un('SELECT COALESCE(MAX(numero),0) AS n FROM az134_essai WHERE cabinet=? AND job=?', b.cabinet, r['id'])['n']) + 1
        b.x("INSERT INTO az134_essai(cabinet,job,numero,debut,fin,issue,motif,detail) VALUES(?,?,?,?,'','','','')", b.cabinet, r['id'], numero, t)
        return {**r, 'etat': 'en_cours', 'jeton': jeton, 'essais': r['essais'] + 1, 'args': json.loads(r['args'] or '{}')}, perdus


def prolonger(b, ident, jeton, bail=BAIL):
    """Vrai tant que le travail nous appartient."""
    with b.transaction():
        return b.x("UPDATE az134_job SET bail=? WHERE cabinet=? AND id=? AND jeton=? AND etat='en_cours'", b.heure() + bail, b.cabinet, ident, jeton).rowcount == 1


def tenu(b, ident, jeton):
    """À appeler DANS la transaction qui publie : un travail arrêté ou repris ailleurs ne publie rien."""
    r = b.un('SELECT etat,jeton FROM az134_job WHERE cabinet=? AND id=?' + (' FOR UPDATE' if b.pg else ''), b.cabinet, ident)
    if not r or r['etat'] != 'en_cours' or r['jeton'] != jeton:
        raise Stop('travail134_perdu')


def _clore_essai(b, r, issue, motif, detail):
    b.x("UPDATE az134_essai SET fin=?,issue=?,motif=?,detail=? WHERE cabinet=? AND job=? AND fin=''", maintenant(), issue, motif, str(detail or '')[:300], b.cabinet, r['id'])


def terminer(b, r, resultat):
    """Dans la transaction de publication, après ``tenu``."""
    _clore_essai(b, r, 'fini', '', '')
    b.x("UPDATE az134_job SET etat='fini',jeton='',bail=0,motif='',detail='',resultat=?,modifie=? WHERE cabinet=? AND id=?", str(resultat), maintenant(), b.cabinet, r['id'])


def echouer(b, r, motif, detail='', definitif=False):
    """Essai raté : remis en file plus tard, ou échec affiché. Rend l'état ('attente', 'echec', ou '' si le travail ne nous appartient plus)."""
    with b.transaction():
        try:
            tenu(b, r['id'], r['jeton'])
        except Stop:
            return ''
        fini = definitif or r['essais'] >= r['maximum']
        _clore_essai(b, r, 'echec', motif, detail)
        b.x("UPDATE az134_job SET etat=?,jeton='',bail=0,suivant=?,motif=?,detail=?,modifie=? WHERE cabinet=? AND id=?", 'echec' if fini else 'attente',
            b.heure() + 60 * 4 ** min(int(r['essais']) - 1, 3), motif, str(detail or '')[:300], maintenant(), b.cabinet, r['id'])
    return 'echec' if fini else 'attente'


def reporter(b, r, motif, delai=600):
    """IA absente ou en pause : le travail attend, avec son motif, sans consommer d'essai."""
    with b.transaction():
        try:
            tenu(b, r['id'], r['jeton'])
        except Stop:
            return ''
        _clore_essai(b, r, 'attente', motif, '')
        b.x("UPDATE az134_job SET etat='attente',jeton='',bail=0,essais=essais-1,suivant=?,motif=?,modifie=? WHERE cabinet=? AND id=?", b.heure() + delai, motif,
            maintenant(), b.cabinet, r['id'])
    return 'attente'


def annuler(b, dossier, etape='', motif='arret134'):
    """Arrête les travaux d'un dossier (ou d'une étape). Un travail déjà lancé perd sa réservation : son résultat ne sera pas publié. S'emploie
    dans une transaction ouverte."""
    lot = b.tous("SELECT * FROM az134_job WHERE cabinet=? AND dossier=? AND etat IN ('attente','en_cours')" + (' AND etape=?' if etape else ''),
                 *((b.cabinet, dossier, etape) if etape else (b.cabinet, dossier)))
    for r in lot:
        _clore_essai(b, r, 'annule', motif, '')
        b.x("UPDATE az134_job SET etat='annule',jeton='',bail=0,motif=?,modifie=? WHERE cabinet=? AND id=?", motif, maintenant(), b.cabinet, r['id'])
    return len(lot)


def relancer_avec(b, dossier, etape, empreinte, tour):
    """Un élément nouveau arrive pendant une préparation : elle s'arrête et repart avec lui, une seule fois. Dans une transaction ouverte."""
    r = b.un("SELECT * FROM az134_job WHERE cabinet=? AND dossier=? AND etape=? AND etat IN ('attente','en_cours')", b.cabinet, dossier, etape)
    if not r or r['empreinte'] == empreinte:
        return False
    annuler(b, dossier, etape, 'element_nouveau134')
    t = maintenant()
    b.x('INSERT INTO az134_job(cabinet,id,dossier,etape,producteur,ia,empreinte,args,etat,essais,maximum,jeton,bail,suivant,motif,detail,resultat,cree,modifie) '
        "VALUES(?,?,?,?,?,?,?,?,'attente',0,?,'',0,?,'element_nouveau134','','',?,?) ON CONFLICT(cabinet,id) DO NOTHING", b.cabinet, 'job-' + empreinte[:40], dossier, etape,
        r['producteur'], r['ia'], empreinte, json.dumps({**json.loads(r['args'] or '{}'), 'tour': tour}, ensure_ascii=False, sort_keys=True), ESSAIS, b.heure(), t, t)
    return True


def du_dossier(b, dossier):
    """Dernier travail de chaque étape, avec son motif : {étape: ligne}."""
    return tous_les_travaux(b, dossier).get(dossier, {})


def tous_les_travaux(b, dossier=''):
    """{dossier: {étape: dernier travail}} ; un travail actif l'emporte toujours sur un ancien."""
    out = {}
    for r in b.tous('SELECT id,dossier,etape,etat,essais,maximum,motif,detail,suivant,modifie,ia FROM az134_job WHERE cabinet=?' + (' AND dossier=?' if dossier else '') + ' ORDER BY cree,modifie,id',
                    *((b.cabinet, dossier) if dossier else (b.cabinet,))):
        d = out.setdefault(r['dossier'], {})
        if d.get(r['etape'], {}).get('etat') not in ACTIFS:
            d[r['etape']] = r
    return out


def en_attente(b, ia):
    """Dossiers qui ont un travail à prendre maintenant (réservations expirées comprises)."""
    h = b.heure()
    return [r['dossier'] for r in b.tous("SELECT dossier,MIN(suivant) AS premier FROM az134_job WHERE cabinet=? AND ia=? AND ((etat='attente' AND suivant<=?) OR "
                                         "(etat='en_cours' AND bail<?)) GROUP BY dossier ORDER BY MIN(suivant),dossier LIMIT 50", b.cabinet, int(ia), h, h)]


class Battement:
    """Garde la réservation pendant un long travail, par une connexion à soi. ``perdu`` : le travail a été arrêté ou repris ailleurs."""

    def __init__(self, ouvrir, ident, jeton, bail=BAIL, pas=None):
        self.ouvrir, self.ident, self.jeton, self.bail, self.pas = ouvrir, ident, jeton, bail, pas or max(0.05, bail / 3)
        self.perdu, self._fin = threading.Event(), threading.Event()

    def _boucle(self):
        b = None
        while not self._fin.wait(self.pas):
            try:
                b = b or self.ouvrir()
                if not prolonger(b, self.ident, self.jeton, self.bail):
                    self.perdu.set()
                    return
            except Exception:   # noqa: BLE001 — base coupée un instant : nouvelle connexion au prochain battement
                if b:
                    b.fermer()
                b = None
        if b:
            b.fermer()

    def __enter__(self):
        self._fil = threading.Thread(target=self._boucle, daemon=True, name='conduite134')
        self._fil.start()
        return self

    def __exit__(self, *_):
        self._fin.set()
        self._fil.join(timeout=30)

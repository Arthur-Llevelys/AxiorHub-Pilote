"""5.6.118 (lot K2) : parcours P118d du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Page Missions, mission fictive « Récupérer l'extrait de la société ZORVAL » dans DOS-001, dont l'étape du navigateur est demandée sur le
SERVEUR (le banc) :
- sans poste connecté, la carte dit « En attente d'un poste connecté » et « Cette étape nécessite un poste connecté » (rien ne s'exécute) ;
- un poste fictif (seconde identité dans un dossier temporaire, transport direct vers la route ``/compagnon56118/`` du banc) est appairé,
  approuvé, puis se manifeste : la carte dit « Confiée à Poste fictif KERVILAC » et « en attente de votre accord sur le poste » ;
- la personne accepte sur le poste ; le navigateur simulé du poste termine : la carte dit « Reçu : confirmé ».
1920 × 1080 et 390 px : aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
import uuid

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

SERVEUR = 'https://pilote.example.test'
COMPTE = ('cabinet', 'avocat')


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=10.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


class _Navigateur:
    """Navigateur supervisé simulé du poste fictif."""

    def __init__(self):
        self.etats = {}

    def lancer(self, desk, entree, acteur, autorisation):
        sid = 'seance-%d' % len(self.etats)
        self.etats[sid] = 'en_cours'
        return sid

    def etat(self, desk, seance):
        return self.etats.get(seance, 'erreur')


class _Poste:
    """Poste fictif : base et identité propres (dossier temporaire), transport direct vers la route du compagnon du banc."""

    def __init__(self, banc):
        self.banc = banc
        self.tmp = tempfile.TemporaryDirectory()
        db = sqlite3.connect(str(Path(self.tmp.name) / 'poste.sqlite3'))
        db.row_factory = sqlite3.Row
        self.desk = SimpleNamespace(db=db, c={'state_dir': self.tmp.name, 'cabinet_id': 'cabinet'}, audit=lambda *a, **k: None)
        from agent import delegation56118 as D
        D.ensure_schema(self.desk)
        self.nav = _Navigateur()

    def transport(self, url, corps):
        from agent import delegation56118 as D
        env = {'REQUEST_METHOD': 'POST', 'wsgi.url_scheme': 'https', 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/json',
               'wsgi.input': io.BytesIO(corps), 'REMOTE_ADDR': '203.0.113.7'}
        with self.banc.desk() as d:
            out = D.route_compagnon(d, env, urlsplit(url).path, urlsplit(SERVEUR))
        return int(out['status'][:3]), json.loads(out['body'])

    def tirer(self):
        from agent import delegation56118 as D
        return D.tirer(self.desk, transport=self.transport, executeur=self.nav)

    def fermer(self):
        self.desk.db.close()
        self.tmp.cleanup()


def _preparer(banc, dossier):
    from agent import delegation56118 as D, missions567, poste56109
    ident = uuid.uuid4().hex
    with banc.desk() as d:
        missions567.ensure_schema(d)
        poste56109.ensure_schema(d)
        quand = datetime.now(timezone.utc).isoformat()
        d.db.execute('INSERT INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,created,updated) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, 'cabinet', 'p118d-' + ident, 'e', 'Récupérer l’extrait de la société ZORVAL',
                                                           dossier, 'question', 'queued', '{}', '{}', '[]', quand, quand))
        d.db.commit()
        etape = D.demander(d, COMPTE, 'Récupérer l’extrait de la société ZORVAL', 'infogreffe.fr', dossier, ident)   # comme sur le serveur
    verifier(etape['etat'] == 'attente_poste', 'étape non mise en attente : %s' % etape)
    return ident, etape['id']


def _etat(banc, etape):
    with banc.desk() as d:
        row = d.db.execute('SELECT etat, etat_poste FROM delegation56118_etapes WHERE id=?', (etape,)).fetchone()
        return tuple(row) if row else None


def _rouvrir(s, mission):
    """Page Missions rechargée (même adresse et même ancre : un simple ``goto`` ne recharge pas la page)."""
    s.aller('/missions#mission-' + mission)
    s.page.reload(wait_until='load')


def _texte(loc):
    """Texte affiché, espaces insécables (typographie française) ramenées à des espaces simples."""
    return loc.inner_text().replace(' ', ' ').replace(' ', ' ')


def _carte(p, mission, attendu):
    p.wait_for_selector('#mission115-detail .n56118-delegation-carte', timeout=15000)
    carte = p.locator('#mission115-detail .n56118-delegation-carte').first
    _attendre(lambda: attendu in _texte(carte), '« %s » dans la carte : %r' % (attendu, _texte(carte)[:300]), 15.0)
    return carte


def p118d_delegation(banc, s):
    from agent import delegation56118 as D, poste56109 as P
    p = s.page
    sortie = Path(banc.sortie)
    dossier = H._nav().MATTERS[0][0]
    mission, etape = _preparer(banc, dossier)
    s.connecter()
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/missions#mission-' + mission)
    carte = _carte(p, mission, 'En attente d’un poste connecté')
    verifier('Cette étape nécessite un poste connecté' in carte.inner_text(), 'message « poste connecté » absent : %r' % carte.inner_text()[:400])
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    carte.scroll_into_view_if_needed()
    s.capture(sortie / 'P118d-attente-1920.png')
    s.propre('Étape en attente d’un poste connecté (1920 × 1080)')

    poste = _Poste(banc)
    try:
        with banc.desk() as d:
            code = P.appairer(d, COMPTE, 'Poste fictif KERVILAC')
        lie = D.relier(poste.desk, COMPTE, SERVEUR, code['code'], code['empreinte_serveur'], transport=poste.transport)
        with banc.desk() as d:
            P.approuver(d, COMPTE, D.lien(poste.desk)['poste'], lie['empreinte_poste'])
        poste.tirer()                                                          # le poste se manifeste : l'étape lui est confiée
        poste.tirer()                                                          # il signale « en attente de l'accord de la personne »
        verifier(_etat(banc, etape) == ('confiee', 'a_consentir'), 'étape non confiée : %s' % (_etat(banc, etape),))
        _rouvrir(s, mission)
        carte = _carte(p, mission, 'Confiée à Poste fictif KERVILAC')
        verifier('en attente de votre accord sur le poste' in carte.inner_text(), 'état du poste absent : %r' % carte.inner_text()[:400])
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, étape confiée (1920 × 1080)')
        carte.scroll_into_view_if_needed()
        s.capture(sortie / 'P118d-confiee-1920.png')
        s.propre('Étape confiée au poste fictif (1920 × 1080)')

        p.set_viewport_size({'width': 390, 'height': 844})
        _rouvrir(s, mission)
        carte = _carte(p, mission, 'Confiée à Poste fictif KERVILAC')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, étape confiée (390 px)')
        carte.scroll_into_view_if_needed()
        s.capture(sortie / 'P118d-confiee-390.png')
        s.propre('Étape confiée au poste fictif (390 px)')

        [a] = [dict(r) for r in poste.desk.db.execute('SELECT nonce FROM delegation56118_a_executer')]
        D.consentir(poste.desk, COMPTE, a['nonce'], True)                     # la personne accepte sur le poste
        poste.tirer()
        poste.nav.etats['seance-0'] = 'termine'                               # navigateur simulé du poste : séance terminée
        poste.tirer()
        verifier(_etat(banc, etape)[0] == 'confirme', 'reçu non enregistré : %s' % (_etat(banc, etape),))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        _rouvrir(s, mission)
        carte = _carte(p, mission, 'Reçu : confirmé')
        for secret in ('signature', 'nonce', 'cle_serveur', 'sequence'):
            verifier(secret not in carte.inner_text(), 'détail technique affiché : %s' % secret)
        carte.scroll_into_view_if_needed()
        s.capture(sortie / 'P118d-recu-1920.png')
        s.propre('Reçu confirmé du poste fictif (1920 × 1080)')
    finally:
        poste.fermer()


PARCOURS = (('P118d', 'Missions : étape du navigateur demandée sur le serveur, en attente d’un poste puis confiée à un poste appairé (simulé), reçu '
             'confirmé (1920, 390 px)', p118d_delegation),)

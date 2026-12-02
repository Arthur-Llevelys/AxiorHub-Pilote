"""5.6.116 (lot L4) : parcours P116y et P116z du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau,
**faux Open WebUI en mémoire** : le client d'Open WebUI du serveur du banc est remplacé, rien ne sort).

P116y — projets dans une Open WebUI simulée :
- adresse fictive d'Open WebUI (``https://ia.example.test/``), clé d'API fictive de la personne connectée ; un projet « DOS-001 - … »
  existe déjà, créé à la main, avec une instruction personnelle ;
- l'affichage de « Conversations IA » met le balayage en file ; le banc exécute la file : chaque dossier en cours a son projet (aucun
  doublon, le projet existant est repris), ses instructions portent la partie d'AxiorHub délimitée, l'instruction personnelle reste ;
- Paramètres › Open WebUI : carte « Projets Open WebUI » (état du dernier passage, case cochée par défaut) ; décocher puis
  « Enregistrer » coupe les projets (état « coupés par l'administrateur » après rechargement) ; recocher les rétablit ;
- 375 × 812 : aucun défilement horizontal ; aucune erreur JavaScript ni CSP, aucune requête hors du banc ; captures.

P116z — Open WebUI injoignable : le passage échoue sans rien bloquer ; la page Conversations IA dit « Projets Open WebUI — Open WebUI ne
répond pas… » et la carte des Paramètres aussi ; au retour d'Open WebUI, le passage suivant crée les projets et le message disparaît.
"""
from pathlib import Path
import json
import re

OWUI = 'https://ia.example.test/'
CLE = 'cle-fictive-banc-0123456789'
SANS_DEFILEMENT = '() => document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


class FauxOpenWebUI:
    """Dossiers (projets) d'Open WebUI d'un seul compte, formes du code public : liste sans ``data``, lecture avec ``data``, mise à jour
    fusionnant ``data`` clé par clé ; conversations : liste vide."""
    recoit_cle = True

    def __init__(self):
        self.dossiers, self.n, self.panne, self.suppressions = {}, 0, False, 0

    def ajouter(self, nom, data=None):
        self.n += 1
        ident = 'projet-banc-%03d' % self.n
        self.dossiers[ident] = {'id': ident, 'name': nom, 'parent_id': None, 'data': data}
        return ident

    def __call__(self, methode, chemin, corps, cle):
        from agent.openwebui_reglage56112 import ErreurOpenWebUI
        if self.panne:
            raise ErreurOpenWebUI('openwebui_injoignable')
        if cle != CLE:
            return 401, {'detail': 'Not authenticated'}
        chemin = chemin.split('?')[0]
        if chemin == '/api/v1/folders/':
            if methode == 'GET':
                return 200, [{k: v for k, v in d.items() if k != 'data'} for d in self.dossiers.values()]
            if any(d['name'] == corps['name'] for d in self.dossiers.values()):
                return 400, {'detail': 'Folder already exists'}
            return 200, dict(self.dossiers[self.ajouter(corps['name'])])
        m = re.fullmatch(r'/api/v1/folders/([^/]+)(/update)?', chemin)
        if m:
            d = self.dossiers.get(m.group(1))
            if methode == 'DELETE':
                self.suppressions += 1
            if not d:
                return 404, {'detail': 'Not found'}
            if m.group(2):
                if 'name' in corps:
                    d['name'] = corps['name']
                if corps.get('data') is not None:
                    d['data'] = dict(d.get('data') or {}, **corps['data'])
            return 200, json.loads(json.dumps(d))
        if chemin == '/api/v1/chats/':
            return 200, []
        return 404, {'detail': 'Not Found'}

    def noms(self):
        return sorted(d['name'] for d in self.dossiers.values())


def _preparer(banc):
    """Adresse, clé fictive et rôle de la personne connectée (compte du banc ou « cabinet ») ; noms attendus des projets."""
    from agent import conversations56112 as CV, membres5650
    from agent.common import load_matters
    from agent.vault567 import write
    from agent import openwebui_liens56113 as L
    with banc.desk() as d:
        d.setting('workstation:url:openwebui', OWUI)
        d.db.execute(membres5650.SCHEMA)
        for owner in ('cabinet', banc.ident):
            write(CV._chemin_cle(d, owner), CLE, limit=512)
            d.db.execute('INSERT OR REPLACE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,?,?)', (owner, 'BANC', 'administrateur', 'x', 'x'))
        d.db.commit()
        return [L.nom_dossier(m) for m in load_matters(d.c, unfiltered=True)]


def _etats(banc):
    from agent import projets_owui56116 as P
    with banc.desk() as d:
        return {o: P.etat(d, o) for o in ('cabinet', banc.ident)}, [tuple(r) for r in d.db.execute('SELECT args, result FROM jobs')]


def _conversations(s, banc):
    """Affiche Conversations IA (le cadre charge une page fictive servie par le parcours) puis exécute la file comme le travailleur."""
    s.context.route(OWUI + '**', lambda route: route.fulfill(status=200, content_type='text/html', body='<!doctype html><title>Open WebUI fictive</title>'))
    s.aller('/conversations-ia')
    banc.travailler()


def p116y_projets(banc, s):
    from unittest.mock import patch
    from agent import openwebui_reglage56112 as R, projets_owui56116 as P
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    faux = FauxOpenWebUI()
    noms = _preparer(banc)
    verifier(len(noms) >= 2, 'P116y : registre du banc inattendu (%s)' % noms)
    manuel = faux.ajouter(noms[0], {'system_prompt': 'Ton : sobre.', 'files': [{'id': 'connaissance-fictive'}]})
    with patch.object(R.Client, 'TRANSPORT', faux):
        s.connecter()
        _conversations(s, banc)
        s.propre('Conversations IA (projets créés en arrière-plan)')
        verifier(sorted(set(faux.noms())) == faux.noms() and set(noms) <= set(faux.noms()),
                 'P116y : projets attendus %s, trouvés %s ; travaux %s ; état %s' % (noms, faux.noms(), banc.travaux(), _etats(banc)))
        texte = faux.dossiers[manuel]['data']['system_prompt']
        verifier(texte.startswith('Ton : sobre.\n\n' + P.DEBUT) and texte.endswith(P.FIN), 'P116y : instruction personnelle perdue ou partie mal placée')
        verifier(faux.dossiers[manuel]['data']['files'] == [{'id': 'connaissance-fictive'}], 'P116y : connaissances du projet modifiées')
        verifier('utilisez l’outil AxiorHub avec ce dossier' in texte, 'P116y : consigne de l’outil absente')
        verifier(faux.suppressions == 0, 'P116y : un projet a été supprimé')
        n = len(faux.dossiers)
        _conversations(s, banc)                                           # second passage : aucun doublon
        verifier(len(faux.dossiers) == n, 'P116y : doublon de projet')
        s.aller('/parametres?rubrique=openwebui')
        carte = p.locator('#cv116-projets')
        verifier(carte.is_visible(), 'P116y : carte « Projets Open WebUI » absente')
        contenu = carte.inner_text()
        for attendu in ('Projets Open WebUI', 'Dernière mise à jour réussie de vos projets', 'Aucune pièce n’est copiée'):
            verifier(attendu in contenu, 'P116y : « %s » absent de la carte' % attendu)
        case = carte.locator('input[name=actif]')
        verifier(case.is_checked(), 'P116y : projets coupés par défaut')
        s.propre('Paramètres › Open WebUI')
        s.capture(sortie / 'P116y-carte.png')
        case.uncheck()
        with p.expect_response(lambda r: '/conversations/projets' in r.url and r.request.method == 'POST') as rep:
            carte.locator('button[type=submit]').click()
        verifier(rep.value.ok, 'P116y : réglage refusé (HTTP %s)' % rep.value.status)
        s.aller('/parametres?rubrique=openwebui')
        verifier('coupés par l’administrateur' in p.locator('#cv116-projets').inner_text(), 'P116y : état « coupés » absent après rechargement')
        verifier(not p.locator('#cv116-projets input[name=actif]').is_checked(), 'P116y : case recochée seule')
        p.locator('#cv116-projets input[name=actif]').check()
        with p.expect_response(lambda r: '/conversations/projets' in r.url and r.request.method == 'POST') as rep:
            p.locator('#cv116-projets button[type=submit]').click()
        verifier(rep.value.ok, 'P116y : réglage refusé (HTTP %s)' % rep.value.status)
        s.aller('/parametres?rubrique=openwebui')
        verifier(p.locator('#cv116-projets input[name=actif]').is_checked(), 'P116y : projets non rétablis')
        p.set_viewport_size({'width': 375, 'height': 812})
        s.aller('/parametres?rubrique=openwebui')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P116y : défilement horizontal à 375 px')
        p.locator('#cv116-projets').scroll_into_view_if_needed()
        s.capture(sortie / 'P116y-375.png')
        s.propre('Paramètres › Open WebUI à 375 px')


def p116z_injoignable(banc, s):
    from unittest.mock import patch
    from agent import openwebui_reglage56112 as R
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    faux = FauxOpenWebUI()
    noms = _preparer(banc)
    faux.panne = True
    with patch.object(R.Client, 'TRANSPORT', faux):
        s.connecter()
        _conversations(s, banc)
        verifier(not [t for t in banc.travaux('openwebui_liens56113') if t['status'] not in ('done',)], 'P116z : balayage bloqué par la panne')
        s.aller('/conversations-ia')
        alerte = p.locator('[data-cv116-projets-alerte]')
        verifier(alerte.count() == 1 and 'Open WebUI ne répond pas' in alerte.inner_text(), 'P116z : panne non signalée sur Conversations IA')
        s.capture(sortie / 'P116z-alerte.png')
        s.aller('/parametres?rubrique=openwebui')
        verifier('Open WebUI ne répond pas' in p.locator('#cv116-projets').inner_text(), 'P116z : panne non signalée dans la carte')
        s.propre('panne signalée')
        faux.panne = False
        with banc.desk() as d:   # passage suivant (le travailleur le reprend à la période suivante)
            from agent import projets_owui56116 as P
            for owner in ('cabinet', banc.ident):
                P.synchroniser(d, owner)
        verifier(set(noms) <= set(faux.noms()), 'P116z : projets non créés au retour d’Open WebUI (%s)' % faux.noms())
        s.aller('/conversations-ia')
        verifier(p.locator('[data-cv116-projets-alerte]').count() == 0, 'P116z : message de panne resté après le retour')
        s.propre('retour d’Open WebUI')


PARCOURS = (('P116y', 'Projets Open WebUI : un projet par dossier en cours, instructions délimitées, réglage administrateur (faux Open WebUI)', p116y_projets),
            ('P116z', 'Projets Open WebUI : Open WebUI injoignable signalé sans blocage, reprise au retour (faux Open WebUI)', p116z_injoignable))

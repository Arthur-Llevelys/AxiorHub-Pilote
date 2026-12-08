"""5.6.119 (lot A, A2 et A3) : parcours P119a et P119b du banc ``scripts/parcours-navigateur.py`` (vrai navigateur supervisé sans fenêtre,
pages locales FICTIVES ``tests/profils_simule/pages56119.py``, données fictives, aucun service réel).

- **P119a (mode léger)** : un profil de site « léger » (copie des profils livrés, rattachée à la page locale par le banc seulement) ;
  l'agent ouvre une page illustrée : le texte est lu, AUCUNE image, police ni vidéo n'est demandée au site ; puis une page de connexion :
  la main est rendue, le mode léger est suspendu (la page illustrée ouverte par la personne charge ses images) ; « Reprendre » ; fin de
  mission avec la synthèse « Mode léger : N … non chargée(s) » et « Détails techniques » (dernière navigation, mode léger, limite de la
  barrière) ; 1920 et 390 px sans défilement horizontal.
- **P119b (lecture sans navigateur)** : étape « lire une page publique » d'un profil qui le permet : page lue SANS ouvrir le navigateur
  (une seule requête GET, sans cookie) ; puis une page à script : bascule vers le navigateur supervisé, qui la lit ; « Détails
  techniques » disent la voie suivie.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI
from parcours_p118k import ModeleScripte

ROOT = Path(__file__).resolve().parent.parent
PROFIL = 'recherche-web-juridique'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=30.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('P119 : %s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


def _live(p):
    return p.evaluate("() => (document.getElementById('n5673-live') || {}).textContent || ''")


def _technique(p):
    return p.evaluate("() => { const d = document.getElementById('n5673-details'); if (d) d.open = true;"
                      " return (document.querySelector('[data-n5673-technique]') || {}).textContent || ''; }")


def _fin(nv, banc, tache):
    return _attendre(lambda: (lambda x: x if x is not None and x.state in nv.FINALS and tache in x.task else None)(nv.manager(banc.config).session),
                     'fin de la mission « %s »' % tache, 90)


class _Banc:
    """Pages locales, profils d'essai (copie des profils livrés + champs du lot A), origines inscrites, navigateur sans fenêtre."""

    def __init__(self, banc, **champs):
        sys.path.insert(0, str(ROOT / 'tests'))
        from profils_simule.pages56119 import ServeurPages
        from agent import barriere_reseau56118 as BR, navigateur5673 as nv, profils_sites56118 as PS
        self.nv, self.PS, self.banc = nv, PS, banc
        self.srv = ServeurPages()
        self.tmp = Path(tempfile.mkdtemp(prefix='p119-profils-'))
        for chemin in PS.DOSSIER.glob('*.json'):
            d = json.loads(chemin.read_text(encoding='utf-8'))
            if chemin.stem == PROFIL:
                d.update(champs)
            (self.tmp / chemin.name).write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
        self.telechargements = Path(tempfile.mkdtemp(prefix='p119-telechargements-'))     # « Téléchargements » SIMULÉ
        self.cles = (PS.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI', 'AXIORHUB_TELECHARGEMENTS')
        self.anciens = {k: os.environ.get(k) for k in self.cles}
        os.environ[PS.ESSAI_ENV] = json.dumps({PROFIL: self.srv.origine})
        os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
        os.environ['AXIORHUB_TELECHARGEMENTS'] = str(self.telechargements)
        PS.recharger(self.tmp)
        self.disponible, self.demander = nv.available, nv.Manager._ask_model
        nv._MANAGER = None
        nv.available = lambda auth=None: True                                         # le banc joue le poste de l'avocat
        with banc.desk() as d:                                                        # origine du cabinet inscrite par l'administrateur
            d.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(self.srv.origine), 'par': 'banc'}])
            self.origines_avant = None

    def fermer(self):
        nv = self.nv
        nv.Manager._ask_model = self.demander
        try:
            nv.manager(self.banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = self.disponible
        self.srv.arreter()
        self.PS.recharger()
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.telechargements, ignore_errors=True)
        with self.banc.desk() as d:
            from agent import barriere_reseau56118 as BR
            d.setting(BR.CLE_ORIGINES, [])
        for k, v in self.anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _captures(s, p, sortie, nom):
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/navigateur')
    p.wait_for_selector('#n5673-live', state='attached', timeout=15000)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    p.locator('#n5673-mission').scroll_into_view_if_needed()
    s.capture(sortie / ('%s-1920.png' % nom))
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    s.capture(sortie / ('%s-390.png' % nom))
    p.set_viewport_size({'width': 1920, 'height': 1080})


# ======================================================================================================== P119a : mode léger
def p119a_mode_leger(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    s.connecter()
    b = _Banc(banc, leger=True)
    nv = b.nv
    try:
        mgr = nv.manager(banc.config)
        modele = ModeleScripte([('naviguer', b.srv.origine + '/leger'), ('extraire',), ('naviguer', b.srv.origine + '/connexion'),
                                ('terminer', 'Fiche relevée en mode léger.')])
        nv.Manager._ask_model = modele
        debut = time.monotonic()
        mgr.start('cabinet', 'Relever la fiche publique fictive de KERVILAC (page locale de test, mode léger)', '')
        s.aller('/navigateur')
        _attendre(lambda: 'Connectez-vous dans le navigateur' in _live(p), 'main rendue pour la connexion', 90)
        duree_leger = time.monotonic() - debut
        sc = nv.manager(banc.config).session
        verifier(any('transfert du siège' in v for v in modele.vus), 'texte de la page illustrée non lu : %s' % [v[:80] for v in modele.vus])
        verifier(b.srv.medias() == [], 'image, police ou vidéo demandée au site en mode léger : %s' % b.srv.medias())
        verifier('/leger' in b.srv.chemins(), 'page illustrée non ouverte : %s' % b.srv.chemins())
        verifier(sc.hold and sc.pending['kind'] == 'connexion', 'connexion : main non rendue : %s' % sc.pending)
        verifier(not nv.manager(banc.config).politique_courante().leger, 'mode léger actif pendant la connexion')
        onglet = nv.Tab(mgr.browser.cdp)                                              # la personne ouvre la page illustrée elle-même
        onglet.evaluate("(() => { location.href = '/leger'; return true; })()")
        _attendre(lambda: '/media/logo.png' in b.srv.medias(), 'images chargées pendant la main de la personne (mode léger suspendu)')
        p.click('#n5673-live button:has-text("Reprendre")')
        sc = _fin(nv, banc, 'mode léger')
        verifier(sc.state == 'termine', 'mission en mode léger : %s (%s)' % (sc.state, sc.motif or sc.error))
        verifier(sc.legers >= 2 and 'Mode léger : %d image(s)' % sc.legers in sc.summary, 'synthèse sans le mode léger : %r (%d)' % (sc.summary, sc.legers))
        verifier(not any(x['a'] == 'Refusé avant envoi' and 'mode léger' in x['d'] for x in sc.steps), 'mode léger noté comme une alerte')
        _captures(s, p, sortie, 'P119a-mission')
        tech = _technique(p)
        for morceau in ('Dernière navigation', 'étape : page chargée', 'Mode léger :', 'n’isole pas complètement'):
            verifier(morceau in tech, '« %s » absent des détails techniques : %r' % (morceau, tech[:600]))
        print('P119a : connexion atteinte en %.1f s (mode léger)' % duree_leger)
        s.propre('P119a : mode léger (texte lu, images refusées, suspendu à la connexion)')
    finally:
        b.fermer()


# ======================================================================================================== P119b : lecture sans navigateur
def p119b_lecture(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    s.connecter()
    b = _Banc(banc, lecture_http=True)
    nv = b.nv
    try:
        mgr = nv.manager(banc.config)
        verifier(mgr.browser is None, 'navigateur déjà ouvert avant la lecture')
        nv.Manager._ask_model = ModeleScripte([])                                     # jamais appelé : aucune page dans le navigateur
        mgr.start('cabinet', 'Lire la fiche publique fictive de KERVILAC', '', lecture=b.srv.origine + '/article')
        sc = _fin(nv, banc, 'fiche publique')
        verifier(sc.state == 'termine' and sc.lecture_resultat['voie'] == 'lecture_http', 'lecture : %s %s' % (sc.state, sc.lecture_resultat))
        verifier(mgr.browser is None, 'le navigateur a été ouvert pour une page publique lisible')
        verifier(b.srv.requetes == [('GET', '/article', False, False)], 'requêtes reçues : %s' % b.srv.requetes)
        _captures(s, p, sortie, 'P119b-sans-navigateur')
        verifier('Page lue sans navigateur' in _live(p), 'résumé absent de la carte : %r' % _live(p)[:400])
        verifier('Page lue sans navigateur : ' + b.srv.origine + '/article' in _technique(p), 'voie absente des détails techniques')
        s.propre('P119b : page publique lue sans navigateur')

        modele = ModeleScripte([('naviguer', b.srv.origine + '/script'), ('extraire',), ('terminer', 'Page à script lue dans le navigateur.')])
        nv.Manager._ask_model = modele
        mgr.start('cabinet', 'Lire la page fictive à script', '', lecture=b.srv.origine + '/script')
        sc = _fin(nv, banc, 'page fictive à script')
        verifier(sc.state == 'termine', 'bascule : %s (%s)' % (sc.state, sc.motif or sc.error))
        verifier(sc.lecture_resultat['voie'] == 'navigateur' and sc.lecture_resultat['raison'] == 'script_obligatoire',
                 'bascule non notée : %s' % sc.lecture_resultat)
        verifier('Lecture sans navigateur impossible' in modele.vus[0], 'raison non donnée à l’agent : %r' % modele.vus[:1])
        verifier(any('transfert du siège' in v for v in modele.vus), 'texte de la page à script non lu dans le navigateur')
        verifier(mgr.browser is not None, 'navigateur non ouvert après la bascule')
        _captures(s, p, sortie, 'P119b-bascule')
        tech = _technique(p)
        verifier('remplacée par le navigateur' in tech and 'script_obligatoire' in tech, 'bascule absente des détails techniques : %r' % tech[:600])
        s.propre('P119b : bascule vers le navigateur (page à script)')
    finally:
        b.fermer()


PARCOURS = (('P119a', 'Navigateur supervisé en mode léger sur page locale : texte lu, images, polices et vidéos refusées avant envoi, mode léger '
             'suspendu à la connexion, synthèse et détails techniques (1920, 390 px)', p119a_mode_leger),
            ('P119b', 'Étape « lire une page publique » : page lue sans navigateur (une requête GET, sans cookie), puis bascule vers le '
             'navigateur sur une page à script (1920, 390 px)', p119b_lecture))

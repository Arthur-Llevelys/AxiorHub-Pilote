"""5.6.119 (lot D1) : parcours P119i du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Paramètres › Connexions › carte « Accueil téléphonique » (5.6.120, lot FO), en administrateur :
1. réglages : moteur « Fonoster » (bouton), adresse locale du FAUX serveur Fonoster (``tests/faux_fonoster56119.py``), identifiants SIP
   manifestement fictifs saisis dans les champs secrets, domaine SIP ``sip.example.test`` ; « Enregistrer » ; « Générer le jeton de liaison » ; après rechargement, aucun secret n'apparaît dans la page ;
2. carte « Accueil administratif : moteur téléphonique » : texte « Fonoster remplace Twilio… », moteur choisi, jeton enregistré, ligne
   SIP renseignée ; « Vérifier l'état de Fonoster » → joignable (une seule requête GET, sans identifiant) ; faux serveur arrêté →
   non joignable ;
3. « Appel d'essai » : appel SIMULÉ depuis le numéro fictif du banc (masqué), toutes les étapes cochées, aucune tâche créée, aucun
   enregistrement ; le faux serveur n'a reçu aucune donnée d'appel.
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from pathlib import Path
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
SIP_ID = 'identifiant-sip-fictif-p119i'
SIP_MDP = 'motdepasse-sip-fictif-p119i'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _ouvrir_reglages(p):
    """5.6.120 (lot FO) : carte « Accueil téléphonique » de Paramètres › Connexions, dépliée (ainsi que ses parents)."""
    p.wait_for_selector('#telephonie56120', state='attached', timeout=15000)
    p.evaluate("""() => { let n = document.querySelector('#telephonie56120');
                          while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""")


def _champ(p, cle):
    return p.locator('#telephonie56120 [data-t120="%s"]' % cle)


def p119i_fonoster(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_fonoster56119 import FauxFonoster
    from agent import fonoster56119 as F
    p = s.page
    sortie = Path(banc.sortie)
    faux = FauxFonoster()
    voix = F._voix_locale
    F._voix_locale = lambda desk: 'fr-femme'          # voix Piper « installée » pour le banc (aucune synthèse demandée par l'essai)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=connexions')
        _ouvrir_reglages(p)
        carte = p.locator('#telephonie56120')
        verifier(carte.count() == 1, 'carte « Accueil téléphonique » absente')
        verifier(carte.get_attribute('data-moteur') == 'twilio', 'Twilio n’est pas le moteur par défaut')
        verifier(F.TEXTE_ECRAN in carte.inner_text(), 'texte « Fonoster remplace Twilio… » absent : %r' % carte.inner_text()[:400])

        # ------------------------------------------------------------------ 1. réglages saisis puis enregistrés (5.6.120 : carte unique)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/moteur')) as rep:
            carte.locator('[data-t120-moteur="fonoster"]').click()
        verifier(rep.value.ok, 'moteur refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_function("() => document.getElementById('telephonie56120').getAttribute('data-moteur') === 'fonoster'", timeout=15000)
        for cle in ('reception.administrative_scope_approved', 'reception.telephone_enabled'):
            _champ(p, cle).check()
        _champ(p, 'reception.fonoster_adresse').fill(faux.adresse)
        _champ(p, 'reception.sip_domaine').fill('sip.example.test')
        _champ(p, 'reception.sip_identifiant_file').fill(SIP_ID)
        _champ(p, 'reception.sip_mot_de_passe_file').fill(SIP_MDP)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/enregistrer')) as rep:
            carte.locator('[data-t120-enregistrer]').click()
        verifier(rep.value.ok, 'réglages refusés (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_function("() => /Accueil téléphonique enregistré/.test(document.getElementById('t120-statut').textContent)", timeout=15000)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/jeton')) as rep:
            carte.locator('[data-t120-jeton]').click()
        verifier(rep.value.ok, 'jeton refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_function("() => document.getElementById('t120-jeton-etat').getAttribute('data-present') === 'oui'", timeout=15000)
        with banc.desk() as d:
            reception = d.c.get('reception') or {}
        verifier(reception.get('moteur') == 'fonoster' and reception.get('fonoster_adresse') == faux.adresse, 'réglages non relus : %s' %
                 {k: reception.get(k) for k in ('moteur', 'fonoster_adresse')})
        verifier(reception.get('fonoster_jeton_file'), 'jeton de liaison non rangé au coffre')
        for cle in ('fonoster_jeton_file', 'sip_identifiant_file', 'sip_mot_de_passe_file'):
            verifier(SIP_ID not in str(reception.get(cle)) and SIP_MDP not in str(reception.get(cle)), 'secret en clair dans la configuration : %s' % cle)
        s.aller('/parametres?rubrique=connexions')
        _ouvrir_reglages(p)
        html = p.content()
        for secret in (SIP_ID, SIP_MDP):
            verifier(secret not in html, 'secret affiché dans la page')
        carte = p.locator('#telephonie56120')
        texte = carte.inner_text()
        for morceau in ('Fonoster, sur le serveur du cabinet', 'enregistré', 'renseignée', 'non vérifié'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:600]))

        # ------------------------------------------------------------------ 2. état : joignable, puis non joignable
        carte.scroll_into_view_if_needed()
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/etat')) as rep:
            carte.locator('button[data-f119="etat"]').click()
        verifier(rep.value.ok, 'état : HTTP %d' % rep.value.status)
        p.wait_for_selector('#f119-joignable[data-etat="joignable"]', timeout=15000)
        verifier('Fonoster est joignable' in carte.inner_text(), 'message « joignable » absent')
        verifier(faux.requetes == [('GET', '/', None)], 'requêtes reçues par le faux Fonoster : %s' % faux.requetes)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        carte.screenshot(path=str(sortie / 'P119i-joignable-1920.png'))
        faux.arreter()
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/etat')):
            carte.locator('button[data-f119="etat"]').click()
        p.wait_for_selector('#f119-joignable[data-etat="injoignable"]', timeout=15000)
        verifier('pas joignable' in carte.inner_text(), 'message « non joignable » absent : %r' % carte.inner_text()[-400:])

        # ------------------------------------------------------------------ 3. appel d'essai simulé
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/essai')) as rep:
            carte.locator('button[data-f119="essai"]').click()
        verifier(rep.value.ok, 'appel d’essai : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_selector('#f119-resultat .f119-etapes li', timeout=15000)
        texte = carte.inner_text()
        verifier('Appel d’essai simulé réussi' in texte, 'appel d’essai en échec : %r' % texte[-800:])
        etapes = carte.locator('.f119-etapes li')
        verifier(etapes.count() >= 4 and carte.locator('.f119-etapes li[data-ok="0"]').count() == 0, 'étapes : %r' % etapes.all_inner_texts())
        for morceau in ('Touche 1 : demande de rappel prise', 'Aucune consigne d’enregistrement', 'Jeton erroné refusé'):
            verifier(morceau in texte, '« %s » absent : %r' % (morceau, texte[-800:]))
        verifier(F.NUMERO_BANC not in p.content(), 'numéro du banc affiché en clair')
        with banc.desk() as d:
            d.db.executescript(__import__('agent.reception567', fromlist=['SCHEMA']).SCHEMA)
            n = d.db.execute('SELECT COUNT(*) FROM reception_v567').fetchone()[0]
        verifier(n == 0, 'l’appel d’essai a créé %d demande(s)' % n)
        verifier(faux.requetes == [('GET', '/', None)], 'le faux Fonoster a reçu une donnée d’appel : %s' % faux.requetes)
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P119i-essai-1920.png'))
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P119i-essai-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P119i : accueil Fonoster — réglages, état, appel d’essai simulé')
    finally:
        F._voix_locale = voix
        faux.arreter()


PARCOURS = (('P119i', 'Accueil administratif avec Fonoster : moteur, adresse locale, jeton et ligne SIP fictifs (jamais affichés), état joignable '
             'puis non joignable (faux serveur), appel d’essai simulé sans tâche ni enregistrement (1920, 390 px)', p119i_fonoster),)

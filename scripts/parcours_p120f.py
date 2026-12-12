"""5.6.120 (lot FO) : parcours P120f du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Carte « Accueil téléphonique », en administrateur :
1. Paramètres › Connexions : la carte existe ; les anciens champs du téléphone ne sont plus dans la section repliée « Accueil
   administratif », qui renvoie à la carte par un lien direct ; moteur Twilio par défaut : champs de Twilio visibles, ceux de Fonoster
   masqués ;
2. « Fonoster » : champs de Fonoster visibles, ceux de Twilio masqués ; ligne SIP fictive saisie dans des champs masqués, adresse locale du
   FAUX serveur Fonoster (``tests/faux_fonoster56119.py``), « Enregistrer » ; aide « Où trouver ces valeurs chez OVH » ;
3. « Générer le jeton de liaison » : jeton rangé au coffre, jamais présent dans la page ni dans une réponse du serveur ; étape 6
   « Bientôt disponible », sans bouton d'installation ;
4. après rechargement : aucun secret dans la page ; « Vérifier l'état de Fonoster » → joignable ; « Appel d'essai » simulé réussi ;
5. guide d'installation, étape « Accueil téléphonique » : même carte ; Fonoster choisi → champs de Twilio du guide masqués ; retour à
   Twilio → visibles ;
6. /accueil-administratif : section « Réglages » avec la même carte.
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from pathlib import Path
import re
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
SIP_ID = 'identifiant-sip-fictif-p120f'
SIP_MDP = 'motdepasse-sip-fictif-p120f'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _ouvrir(p, selecteur):
    p.wait_for_selector(selecteur, state='attached', timeout=15000)
    p.evaluate("""s => { let n = document.querySelector(s); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""", selecteur)


def _visibles(p, pour):
    return p.evaluate("""m => [...document.querySelectorAll('#telephonie56120 [data-t120-pour="' + m + '"]')].map(n => !!(n.offsetWidth || n.offsetHeight || n.getClientRects().length))""", pour)


def _reglages(banc):
    with banc.desk() as d:
        return dict(d.c.get('reception') or {})


def _jeton(banc):
    from agent import vault567
    chemin = _reglages(banc).get('fonoster_jeton_file') or ''
    return vault567.decrypt(chemin, Path(chemin).read_text(encoding='utf-8')) if chemin else ''


def p120f_telephonie(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_fonoster56119 import FauxFonoster
    from agent import fonoster56119 as F
    p = s.page
    sortie = Path(banc.sortie)
    faux = FauxFonoster()
    voix = F._voix_locale
    F._voix_locale = lambda desk: 'fr-femme'          # voix Piper « installée » pour le banc (aucune synthèse demandée par l'essai)
    corps_recus = []
    p.on('response', lambda r: corps_recus.append(r) if '/api440/m56119/fonoster/' in r.url else None)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. carte unique, plus de champ en double
        s.aller('/parametres?rubrique=connexions')
        _ouvrir(p, '#telephonie56120')
        carte = p.locator('#telephonie56120')
        verifier(carte.count() == 1, 'carte « Accueil téléphonique » absente')
        verifier(p.locator('[data-config567="reception.moteur"], [data-config567="reception.sip_domaine"]').count() == 0,
                 'les anciens champs du téléphone sont encore dans la section repliée')
        renvoi = p.locator('.t120-renvoi a')
        verifier(renvoi.count() == 1 and renvoi.get_attribute('href').endswith('/parametres?rubrique=connexions#telephonie56120'),
                 'lien direct vers la carte absent de la section « Accueil administratif »')
        verifier('ci-dessus' not in carte.inner_text(), 'la carte renvoie encore « ci-dessus »')
        verifier(carte.get_attribute('data-moteur') == 'twilio', 'Twilio n’est pas le moteur par défaut')
        verifier(all(_visibles(p, 'twilio')) and not any(_visibles(p, 'fonoster')), 'Twilio choisi : visibilité des champs incorrecte')
        verifier(F.TEXTE_ECRAN in carte.inner_text(), 'texte « Fonoster remplace Twilio… » absent')

        # ------------------------------------------------------------------ 2. Fonoster : ligne SIP, réglages
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/moteur')) as rep:
            carte.locator('[data-t120-moteur="fonoster"]').click()
        verifier(rep.value.ok, 'choix du moteur refusé : %s' % rep.value.text()[:300])
        p.wait_for_function("() => document.getElementById('telephonie56120').getAttribute('data-moteur') === 'fonoster'", timeout=15000)
        verifier(all(_visibles(p, 'fonoster')) and not any(_visibles(p, 'twilio')), 'Fonoster choisi : visibilité des champs incorrecte')
        verifier(_reglages(banc).get('moteur') == 'fonoster', 'moteur non enregistré')
        for cle in ('reception.administrative_scope_approved', 'reception.telephone_enabled'):
            carte.locator('[data-t120="%s"]' % cle).check()
        for cle in ('reception.sip_identifiant_file', 'reception.sip_mot_de_passe_file'):
            verifier(carte.locator('[data-t120="%s"]' % cle).get_attribute('type') == 'password', 'champ SIP non masqué : %s' % cle)
        carte.locator('[data-t120="reception.sip_domaine"]').fill('sip.example.test')
        carte.locator('[data-t120="reception.sip_identifiant_file"]').fill(SIP_ID)
        carte.locator('[data-t120="reception.sip_mot_de_passe_file"]').fill(SIP_MDP)
        carte.locator('[data-t120="reception.fonoster_adresse"]').fill(faux.adresse)
        carte.locator('.t120-aide summary').first.click()
        aide = carte.locator('.t120-aide').first.inner_text()
        for morceau in ('Web Cloud', 'Informations SIP', 'Domain / Registrar', 'Modifier le mot de passe'):
            verifier(morceau in aide, 'aide OVH : « %s » absent' % morceau)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/enregistrer')) as rep:
            carte.locator('[data-t120-enregistrer]').click()
        verifier(rep.value.ok, 'enregistrement refusé : %s' % rep.value.text()[:300])
        p.wait_for_function("() => /Accueil téléphonique enregistré/.test(document.getElementById('t120-statut').textContent)", timeout=15000)
        reglages = _reglages(banc)
        verifier(reglages.get('sip_domaine') == 'sip.example.test' and reglages.get('fonoster_adresse') == faux.adresse, 'réglages non relus')
        verifier(SIP_MDP not in str(reglages) and SIP_ID not in str(reglages), 'identifiant SIP en clair dans la configuration')
        verifier(carte.locator('[data-t120="reception.sip_mot_de_passe_file"]').input_value() == '', 'mot de passe SIP resté dans le champ')

        # ------------------------------------------------------------------ 3. jeton de liaison
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/jeton')) as rep:
            carte.locator('[data-t120-jeton]').click()
        verifier(rep.value.ok, 'jeton refusé : %s' % rep.value.text()[:300])
        p.wait_for_function("() => document.getElementById('t120-jeton-etat').getAttribute('data-present') === 'oui'", timeout=15000)
        jeton = _jeton(banc)
        verifier(re.fullmatch(r'[0-9a-f]{64}', jeton or ''), 'jeton absent du coffre ou mal formé')
        verifier(jeton not in p.content(), 'jeton affiché dans la page')
        inst = carte.locator('[data-t120-installation]')
        verifier('Bientôt disponible' in inst.inner_text() and carte.locator('[data-t120-installer]').count() == 0,
                 'étape 6 : « Bientôt disponible » attendu, sans bouton')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        carte.screenshot(path=str(sortie / 'P120f-fonoster-1920.png'))

        # ------------------------------------------------------------------ 4. rechargement, état, appel d'essai
        s.aller('/parametres?rubrique=connexions')
        _ouvrir(p, '#telephonie56120')
        carte = p.locator('#telephonie56120')
        html = p.content()
        for secret in (jeton, SIP_ID, SIP_MDP):
            verifier(secret not in html, 'secret affiché après rechargement')
        texte = carte.inner_text()
        for morceau in ('Fonoster, sur le serveur du cabinet', 'Jeton enregistré au coffre.', 'renseignée', 'Générer un nouveau jeton de liaison'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:600]))
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/etat')) as rep:
            carte.locator('button[data-f119="etat"]').click()
        verifier(rep.value.ok, 'état : HTTP %d' % rep.value.status)
        p.wait_for_selector('#f119-joignable[data-etat="joignable"]', timeout=15000)
        verifier(faux.requetes == [('GET', '/', None)], 'requêtes reçues par le faux Fonoster : %s' % faux.requetes)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/essai')) as rep:
            carte.locator('button[data-f119="essai"]').click()
        verifier(rep.value.ok, 'appel d’essai : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_selector('#f119-resultat .f119-etapes li', timeout=15000)
        verifier('Appel d’essai simulé réussi' in carte.inner_text(), 'appel d’essai en échec : %r' % carte.inner_text()[-800:])
        verifier(carte.locator('.f119-etapes li[data-ok="0"]').count() == 0, 'une étape de l’appel d’essai a échoué')
        for r in corps_recus:
            try:
                verifier(jeton not in r.text(), 'jeton présent dans une réponse du serveur (%s)' % r.url)
            except Exception as ex:   # noqa: BLE001 — corps déjà libéré par le navigateur : rien à lire
                if 'jeton présent' in str(ex):
                    raise
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120f-fonoster-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P120f : carte « Accueil téléphonique » dans Paramètres')

        # ------------------------------------------------------------------ 5. guide d'installation, étape « Accueil téléphonique »
        sid = p.evaluate("""async () => {   // session du guide ouverte par l'API du guide, au nom du compte connecté
            const m = n => (document.querySelector('meta[name="' + n + '"]') || {}).content || '';
            const r = await fetch(m('axiorhub-prefix') + '/api440/m5631/guide/start', {method: 'POST', credentials: 'same-origin',
              headers: {'Content-Type': 'application/json', 'X-CSRF-Token': m('axiorhub-csrf')}, body: JSON.stringify({features: ['telephonie'], mode: 'nouveau'})});
            return (await r.json()).id; }""")
        verifier(sid, 'session du guide non créée')
        s.aller('/guide-installation?session=%s&etape=telephonie' % sid)
        try:
            p.wait_for_selector('#telephonie56120[data-contexte="guide"]', state='attached', timeout=15000)
        except Exception:   # noqa: BLE001 — l'échec dit ce que montre la page
            verifier(False, 'guide : carte absente de l’étape « Accueil téléphonique » : %r' % p.locator('main, body').first.inner_text()[:800])
        carte = p.locator('#telephonie56120')
        champ_twilio = p.locator('#g5631-telephonie-callback')
        verifier(champ_twilio.count() == 1, 'champ Twilio du guide absent')
        verifier(not champ_twilio.is_visible(), 'Fonoster choisi : le champ Twilio du guide reste visible')
        verifier(all(_visibles(p, 'fonoster')), 'guide : champs de Fonoster masqués')
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/moteur')):
            carte.locator('[data-t120-moteur="twilio"]').click()
        p.wait_for_function("() => document.getElementById('telephonie56120').getAttribute('data-moteur') === 'twilio'", timeout=15000)
        verifier(champ_twilio.is_visible(), 'Twilio choisi : le champ Twilio du guide reste masqué')
        verifier(not any(_visibles(p, 'fonoster')), 'guide : champs de Fonoster visibles avec Twilio')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (guide, 1920)')
        p.screenshot(path=str(sortie / 'P120f-guide-1920.png'), full_page=True)
        with p.expect_response(lambda r: r.url.endswith('/m56119/fonoster/moteur')):
            carte.locator('[data-t120-moteur="fonoster"]').click()
        p.wait_for_function("() => document.getElementById('telephonie56120').getAttribute('data-moteur') === 'fonoster'", timeout=15000)
        verifier(not champ_twilio.is_visible(), 'Fonoster rechoisi : le champ Twilio du guide reste visible')
        s.propre('P120f : guide d’installation, étape « Accueil téléphonique »')

        # ------------------------------------------------------------------ 6. /accueil-administratif : section « Réglages »
        s.aller('/accueil-administratif?vue=reglages')   # 5.6.120 (lot ST) : rubrique « Réglages » du standard
        verifier(p.locator('#reglages-accueil h2').first.inner_text().strip() == 'Réglages', 'section « Réglages » absente')
        verifier(p.locator('#reglages-accueil #telephonie56120[data-contexte="accueil"]').count() == 1, 'carte absente de /accueil-administratif')
        verifier(jeton not in p.content(), 'jeton affiché sur /accueil-administratif')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (/accueil-administratif, 390 px)')
        p.locator('#reglages-accueil').screenshot(path=str(sortie / 'P120f-accueil-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P120f : /accueil-administratif, section « Réglages »')
    finally:
        F._voix_locale = voix
        faux.arreter()


PARCOURS = (('P120f', 'Accueil téléphonique : carte unique (Paramètres, guide, /accueil-administratif), Twilio ou Fonoster, ligne SIP fictive masquée, '
             'jeton de liaison généré jamais affiché, installation « Bientôt disponible », état et appel d’essai simulé (1920, 390 px)', p120f_telephonie),)

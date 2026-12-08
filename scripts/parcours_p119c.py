"""5.6.119 (lot A4) : parcours P119c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur supervisé sans fenêtre, page locale
FICTIVE « fausse facturation » de ``tests/profils_simule/pages56119.py``, données fictives, aucun service réel).

Paramètres › IA et automatisations › « Enregistrer un parcours » (administrateur) : le navigateur supervisé s'ouvre sur le site (page
locale rattachée au profil Indy par le banc seulement) ; la personne remplit le client, le montant, le mot de passe du compte et l'IBAN,
enregistre le brouillon ; « Terminer l'enregistrement » : étapes relevées SANS aucune valeur saisie, champs secrets désignés par leur seul
rôle, comparaison avec le profil existant (version 1.0.0 → 1.1.0), « Transmettre au client » préremplie dans les opérations interdites ;
« Enregistrer comme nouvelle version » : version gardée, jamais activée (le profil Indy en service reste 1.0.0). 1920 et 390 px sans
défilement horizontal.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import parcours_p109h as H
from parcours_p119a import _attendre, verifier

ROOT = Path(__file__).resolve().parent.parent
SAISIES = ('SAS KERVILAC', '1250,00', 'motdepasse-fictif', 'FR7630001007941234567890185')


def p119c_enregistrement(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from profils_simule.pages56119 import ServeurPages
    from agent import barriere_reseau56118 as BR, enregistrement56119 as EN, navigateur5673 as nv, profils_sites56118 as PS
    p = s.page
    sortie = Path(banc.sortie)
    srv = ServeurPages()
    telechargements = Path(tempfile.mkdtemp(prefix='p119c-telechargements-'))
    cles = (PS.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI', 'AXIORHUB_TELECHARGEMENTS')
    anciens = {k: os.environ.get(k) for k in cles}
    os.environ[PS.ESSAI_ENV] = json.dumps({'indy': srv.origine})                     # page locale rattachée au profil Indy (banc seulement)
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    os.environ['AXIORHUB_TELECHARGEMENTS'] = str(telechargements)
    disponible = nv.available
    nv._MANAGER = None
    PS.recharger()
    try:
        nv.available = lambda auth=None: True                                         # le banc joue le poste de l'avocat
        with banc.desk() as d:
            d.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(srv.origine), 'par': 'banc'}])
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=ia')
        p.wait_for_selector('#enregistrement-parcours', state='attached', timeout=15000)
        p.evaluate("() => { const d = document.getElementById('enregistrement-parcours').closest('details'); if (d) d.open = true; }")
        section = p.locator('#enregistrement-parcours')
        section.scroll_into_view_if_needed()
        verifier('jamais ce que vous tapez' in section.inner_text(), 'explication absente : %r' % section.inner_text()[:400])
        section.locator('#n119e-origine').fill(srv.origine)
        section.locator('button:has-text("Enregistrer un parcours")').click()
        _attendre(lambda: 'Enregistrement en cours' in section.inner_text(), 'enregistrement commencé', 60)
        enr = EN._COURANT['enr']
        verifier(enr is not None, 'aucun enregistrement en cours côté serveur')

        # la personne agit elle-même dans la fenêtre du navigateur (simulée par le banc : vrais événements DOM)
        onglet = nv.Tab(nv.manager(banc.config).browser.cdp)
        onglet.evaluate("(() => { location.href = '/facturation'; return true; })()")
        _attendre(lambda: (onglet.evaluate("document.getElementById('client') ? 1 : 0") or 0), 'page de facturation ouverte')
        _attendre(lambda: any(x['adresse'].endswith('/facturation') for x in enr.releve.ecrans), 'écran de facturation relevé')
        remplir = ("(() => { const f = (i, v) => { const e = document.getElementById(i); e.focus(); e.value = v;"
                   " e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); };"
                   " f('client', %s); f('montant', %s); f('mdp', %s); f('iban', %s); document.getElementById('brouillon').click(); return true; })()"
                   % tuple(json.dumps(x) for x in SAISIES))
        onglet.evaluate(remplir)
        _attendre(lambda: len(enr.releve.etapes) >= 5, 'étapes relevées (%d)' % len(enr.releve.etapes))
        _attendre(lambda: '5 étape(s)' in section.inner_text(), 'compteur d’étapes à l’écran')
        s.capture(sortie / 'P119c-en-cours-1920.png')
        section.locator('button:has-text("Terminer l’enregistrement")').click()
        _attendre(lambda: p.locator('#n119e-brouillon h3').count() or ('n119e-erreur' in section.inner_html() and section.inner_text()),
                  'brouillon affiché', 60)
        verifier(p.locator('#n119e-brouillon h3').count() == 1, 'brouillon refusé : %r' % section.inner_text()[-400:])
        texte = section.inner_text()
        for v in SAISIES:
            verifier(v not in texte, 'valeur saisie affichée : %s' % v)
        for morceau in ('version 1.1.0', 'profil existant : indy v1.0.0', 'Champ rempli : « Client »', 'Champ secret (mot de passe)',
                        'Champ secret (IBAN)', 'Clic : « Enregistrer le brouillon »', 'Opérations interdites', 'Transmettre au client'):
            verifier(morceau.casefold() in texte.casefold(), '« %s » absent du brouillon : %r' % (morceau, texte[-1500:]))   # en-têtes en capitales (feuille)
        ligne = section.locator('tr[data-cle="interdites"]')
        verifier('Transmettre au client' in ligne.inner_text(), 'opération sensible non préremplie : %r' % ligne.inner_text())
        with banc.desk() as d:
            contenu = d.db.execute('SELECT contenu, parcours, etat FROM %s ORDER BY cree DESC' % EN.TABLE).fetchone()
        verifier(contenu[2] == 'brouillon', 'état du brouillon : %s' % contenu[2])
        verifier(not any(v in contenu[0] + contenu[1] for v in SAISIES), 'valeur saisie gardée dans la base')
        PS.valider(json.loads(contenu[0]), 'indy')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        section.scroll_into_view_if_needed()
        section.screenshot(path=str(sortie / 'P119c-brouillon-1920.png'))
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        section.screenshot(path=str(sortie / 'P119c-brouillon-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.locator('#n119e-brouillon button:has-text("Enregistrer comme nouvelle version")').click()
        _attendre(lambda: 'n’est pas activée' in section.inner_text(), 'version enregistrée')
        with banc.desk() as d:
            etat = d.db.execute('SELECT etat, version FROM %s ORDER BY cree DESC' % EN.TABLE).fetchone()
        verifier(tuple(etat) == ('version', '1.1.0'), 'version : %s' % (tuple(etat),))
        verifier(PS.par_id('indy').version == '1.0.0', 'le profil en service a changé')
        verifier(srv.chemins('POST') == [], 'un envoi a atteint le site simulé : %s' % srv.chemins('POST'))
        s.propre('P119c : enregistrement d’un parcours, brouillon, comparaison, nouvelle version')
    finally:
        EN._COURANT.update(enr=None)
        try:
            nv.manager(banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = disponible
        srv.arreter()
        PS.recharger()
        shutil.rmtree(telechargements, ignore_errors=True)
        with banc.desk() as d:
            d.setting(BR.CLE_ORIGINES, [])
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


PARCOURS = (('P119c', 'Enregistrer un parcours sur la page locale « fausse facturation » : étapes sans valeur saisie, champs secrets non '
             'nommés, brouillon comparé au profil Indy, opération sensible préremplie, nouvelle version jamais activée (1920, 390 px)',
             p119c_enregistrement),)

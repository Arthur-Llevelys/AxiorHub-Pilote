"""5.6.121 (lots RG et QL) : parcours P121j et P121q du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- **P121j** : registre RGPD vu depuis le dossier DOS-001 (onglet Gestion → « Ouvrir le registre du dossier » : catégories présentes, fournisseur
  d'IA lu dans le relevé « ce qui part », échéance de conservation, bases proposées puis validées) ; demande d'accès inscrite, réponse préparée,
  validée, envoi noté ; demande d'effacement : proposée, acceptée par l'administrateur, RIEN n'est effacé tant qu'il ne l'exécute pas dans
  « Données d'une personne » ; 1920 × 1080 et 390 px sans défilement horizontal.
- **P121q** : cabinet de droit québécois ; source « vie privée au Canada » désactivée par défaut, activée dans Paramètres › Recherche, copie
  locale relue sur un FAUX serveur local (``tests/faux_vieprivee56121``, branché par ``vieprivee_ca56121.BASE`` dans le processus du banc) ;
  Confidentialité (Loi 25) : liste de contrôle à côté de la gouvernance, chaque point relié à son écran, mention « source : movahedi.ca,
  contenu éducatif », jamais « conforme » ; règle de notification dans le registre des incidents ; recherche dans la copie locale ; une
  demande contenant DOS-001 refusée sans appel ; 390 px.
"""
from pathlib import Path
import sys
import time
import uuid
from unittest.mock import patch

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    try:
        import parcours_delai
        return parcours_delai.facteur()
    except Exception:   # noqa: BLE001
        return 1.0


def _attendre(condition, quoi, delai=20.0):
    fin = time.monotonic() + delai * _facteur()
    while True:
        try:
            valeur = condition()
        except Exception:   # noqa: BLE001 — page en cours de rechargement
            valeur = None
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.25)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), '%s : défilement horizontal' % lieu)


def _ouvrir(p, selecteur):
    p.evaluate("(sel) => { const n = document.querySelector(sel); let d = n && (n.tagName === 'DETAILS' ? n : n.closest('details')); while (d) { d.open = true; "
               "d = d.parentElement && d.parentElement.closest('details'); } }", selecteur)
    p.locator(selecteur).first.scroll_into_view_if_needed()
    return p.locator(selecteur).first


def _jour(desk, n=0):
    from datetime import timedelta
    from agent.registre_rgpd56121 import aujourdhui
    return (aujourdhui(desk) + timedelta(days=n)).isoformat()


def _semer(banc):
    import json
    from agent.releve56121 import ensure_schema
    with banc.desk() as d:
        for i in range(2):
            d.db.execute('INSERT OR REPLACE INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)',
                         ('banc-rg-%d' % i, 'done', 'DOS-001', 'Courrier de Paul DURAND %d' % i, 'paul.durand@example.test', _jour(d, -20), _jour(d, -20)))
        ensure_schema(d)
        d.db.execute("INSERT INTO releves56121(at,nature,compte,dossiers,fournisseur,modele,finalite,texte) VALUES(?,?,?,?,?,?,?,?)",
                     (_jour(d, -5) + 'T10:00:00+00:00', 'envoi', 'banc', json.dumps(['DOS-001']), 'openai', 'modele-fictif', 'redaction', '[PERSONNE_1]'))
        d.db.commit()


def _soumettre(s, formulaire, motif, quoi):
    p = s.page
    H._nav().envoyer(p, motif, lambda: p.locator(formulaire + ' button[type=submit]').first.click(), quoi)


def p121j_registre(banc, s):
    """Registre RGPD du dossier, demande d'accès jusqu'à la réponse validée, effacement proposé jamais exécuté sans l'administrateur."""
    _semer(banc)
    sortie = Path(banc.sortie)
    s.connecter()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    # registre vu depuis le dossier (onglet Gestion)
    s.aller('/dossier?id=DOS-001&vue=gestion')
    bloc = _ouvrir(p, '#rg121-dossier')
    verifier('Registre RGPD du dossier' in bloc.inner_text(), 'bloc « Registre RGPD du dossier » absent de l’onglet Gestion')
    with p.expect_navigation():
        bloc.locator('a.ax-btn').click()
    p.wait_for_load_state('load')
    verifier('/registre-rgpd' in p.url, 'le lien n’ouvre pas le registre : %s' % p.url)
    texte = p.locator('.rg121').inner_text()
    for morceau in ('Catégories de données', 'Base légale', 'Conservation', 'Destinataires', 'Bases proposées, à valider par l’avocat',
                    'art. 6, paragraphe 1, b du RGPD', 'Aucune suppression automatique'):
        verifier(morceau in texte, '« %s » absent du registre : %r' % (morceau, texte[:1500]))
    verifier(p.locator('[data-rg121-cat="courriels"]').count() == 1, 'catégorie « courriels » absente')
    verifier(p.locator('[data-rg121-ia="openai"]').count() == 1, 'fournisseur d’IA du relevé « ce qui part » absent')
    _sans_defilement(p, 'registre du dossier (1920)')
    p.locator('.rg121').screenshot(path=str(sortie / 'P121j-registre-1920.png'))
    s.propre('Registre RGPD du dossier (1920 × 1080)')
    _ouvrir(p, 'form[data-d97-api="m56121/rgpd/bases"]')
    _soumettre(s, 'form[data-d97-api="m56121/rgpd/bases"]', 'm56121/rgpd/bases', 'Valider les bases légales')
    verifier(p.locator('[data-rg121-bases="validee"]').count() == 1, 'bases légales non validées')
    s.propre('Bases légales validées')
    # demande d'accès : réception → réponse préparée → validée → envoi noté
    s.aller('/demandes-personnes?dossier=DOS-001')
    p.select_option('form.rg121-inscrire select[name=type]', 'acces')
    p.fill('form.rg121-inscrire input[name=reference]', 'Demande fictive du banc')
    _soumettre(s, 'form.rg121-inscrire', 'm56121/rgpd/inscrire', 'Inscrire la demande')
    lien = p.locator('.rg121-table a[href*="/demandes-personnes?id="]').first
    verifier(lien.count() == 1, 'demande inscrite absente de la liste')
    numero = lien.inner_text().strip()
    with p.expect_navigation():
        lien.click()
    verifier(p.locator('[data-rg121-etape="recue"]').count() == 1, 'étape « Reçue » absente')
    verifier(p.locator('[data-rg121-prolongation-possible]').count() == 1, 'prolongation possible non signalée')
    _soumettre(s, 'form[data-d97-api="m56121/rgpd/reponse"]', 'm56121/rgpd/reponse', 'Enregistrer la réponse préparée')
    verifier(numero in p.locator('textarea[name=reponse]').input_value(), 'projet de réponse sans le numéro de la demande')
    _soumettre(s, 'form.rg121-valider', 'm56121/rgpd/valider', 'Valider la réponse enregistrée')
    verifier(p.locator('[data-rg121-validee]').count() == 1, 'réponse non validée')
    _soumettre(s, 'form[data-d97-api="m56121/rgpd/envoyee"]', 'm56121/rgpd/envoyee', 'Noter l’envoi')
    verifier(p.locator('[data-rg121-envoyee]').count() == 1, 'envoi non noté')
    _sans_defilement(p, 'demande d’accès (1920)')
    p.locator('.rg121').screenshot(path=str(sortie / 'P121j-demande-1920.png'))
    s.propre('Demande d’accès suivie jusqu’à la réponse validée')
    # demande d'effacement : proposition, décision de l'administrateur, rien d'effacé sans son geste
    s.aller('/demandes-personnes?dossier=DOS-001')
    p.select_option('form.rg121-inscrire select[name=type]', 'effacement')
    p.fill('form.rg121-inscrire input[name=reference]', 'Effacement fictif du banc')
    _soumettre(s, 'form.rg121-inscrire', 'm56121/rgpd/inscrire', 'Inscrire la demande d’effacement')
    with p.expect_navigation():
        p.locator('.rg121-table a[href*="/demandes-personnes?id="]').first.click()
    p.fill('form[data-d97-api="m56121/rgpd/proposer"] textarea[name=motif]', 'La personne demande l’effacement.')
    _soumettre(s, 'form[data-d97-api="m56121/rgpd/proposer"]', 'm56121/rgpd/proposer', 'Proposer l’effacement')
    verifier(p.locator('[data-rg121-mesure="proposee"]').count() == 1, 'effacement non proposé')
    p.select_option('form[data-d97-api="m56121/rgpd/decider"] select[name=decision]', 'acceptee')
    _soumettre(s, 'form[data-d97-api="m56121/rgpd/decider"]', 'm56121/rgpd/decider', 'Accepter l’effacement')
    verifier(p.locator('[data-rg121-mesure="acceptee"]').count() == 1, 'décision non enregistrée')
    verifier(p.locator('a[href$="/donnees-personne"]').count() >= 1, 'renvoi vers « Données d’une personne » absent')
    with banc.desk() as d:
        reste = d.db.execute("SELECT COUNT(*) FROM work_items WHERE subject LIKE '%Paul DURAND%'").fetchone()[0]
    verifier(reste == 2, 'des données ont été effacées sans le geste de l’administrateur (%d ligne(s) restantes)' % reste)
    s.propre('Effacement proposé et accepté, rien d’effacé')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/registre-rgpd?dossier=DOS-001')
    _sans_defilement(p, 'registre du dossier (390 px)')
    p.screenshot(path=str(sortie / 'P121j-registre-390.png'), full_page=True)
    s.aller('/demandes-personnes')
    _sans_defilement(p, 'demandes des personnes (390 px)')
    s.propre('Registre et demandes (390 px)')


def _quebec(banc, code):
    from agent import juridiction56120 as J
    with banc.desk() as d:
        J.ensure_schema(d)
        etat = J._etat(d)
        J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': code, 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})


def p121q_loi25(banc, s):
    """Loi 25 avec la source publique movahedi.ca (faux serveur local) : liste à côté de la gouvernance, jamais « conforme »."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_vieprivee56121 as FV
    from agent import loi25_56120 as Q, vieprivee_ca56121 as V
    faux = FV.FauxViePrivee()
    rustine = patch.object(V, 'BASE', faux.base)
    rustine.start()
    sortie = Path(banc.sortie)
    _quebec(banc, 'CA-QC')
    Q._PRETS.clear()
    with banc.desk() as d:   # 5.6.123 : activée par défaut ; coupée ici pour éprouver « Activer » sans appel préalable
        verifier(V.actif(d), 'source non activée par défaut (5.6.123)')
        d.setting(V.REGLAGE, {'actif': False})
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=recherche')
        carte = _ouvrir(p, '#vpca-reglage')
        verifier(carte.locator('[data-vpca-actif="0"]').count() == 1, 'source coupée non affichée comme désactivée')
        verifier(not faux.requetes, 'appel fait alors que la source est désactivée : %r' % faux.chemins())
        verifier('Source : movahedi.ca, contenu éducatif' in carte.inner_text(), 'mention de la source absente')
        carte.locator('input[name=actif]').check()
        _soumettre(s, 'form[data-d97-api="m56121/vieprivee/reglage"]', 'm56121/vieprivee/reglage', 'Activer la source')
        _ouvrir(p, '#vpca-reglage')
        verifier(p.locator('[data-vpca-actif="1"]').count() == 1, 'source non activée')
        _soumettre(s, 'form[data-d97-api="m56121/vieprivee/actualiser"]', 'm56121/vieprivee/actualiser', 'Relire la copie locale')
        verifier(len(faux.requetes) == 5, 'relecture : %r' % faux.chemins())
        s.propre('Source activée, copie locale relue (faux serveur local)')
        # Confidentialité (Loi 25)
        s.aller('/parametres?rubrique=cabinet')
        bloc = _ouvrir(p, '#vpca-loi25')
        texte = bloc.inner_text()
        verifier('conforme' not in texte.lower(), 'la liste dit « conforme » : %r' % texte[:1500])
        for morceau in ('Source : movahedi.ca, contenu éducatif', FV.CORPUS, 'Responsable et politiques', 'Aucun écran d’AxiorHub : à apprécier par le responsable',
                        'lien officiel à vérifier'):
            verifier(morceau in texte, '« %s » absent de la liste Loi 25 : %r' % (morceau, texte[:1500]))
        position = p.evaluate("() => { const g = document.getElementById('l25-gouvernance'), v = document.getElementById('vpca-loi25'); "
                              "return !!(g && v && (g.compareDocumentPosition(v) & Node.DOCUMENT_POSITION_FOLLOWING)); }")
        verifier(position, 'la liste n’est pas à côté (après) de la gouvernance')
        verifier(bloc.locator('a[href*="#l25-gouvernance"]').count() >= 1, 'point non relié à l’écran de la gouvernance')
        incidents = _ouvrir(p, '#l25-incidents')
        verifier('with diligence (fictional test value)' in incidents.inner_text() and 'reste à l’avocat' in incidents.inner_text(),
                 'règle de notification absente du registre des incidents')
        bloc = _ouvrir(p, '#vpca-loi25')
        bloc.locator('select[name=nature]').select_option('glossaire')
        bloc.locator('input[name=terme]').fill('privacy')
        bloc.locator('form[data-vpca-chercher] button[type=submit]').click()
        _attendre(lambda: bloc.locator('[data-vpca-resultats] li').count() == 1, 'résultat du glossaire (copie locale)')
        avant = len(faux.requetes)
        bloc.locator('select[name=nature]').select_option('temoin')
        bloc.locator('input[name=terme]').fill('DOS-001')
        bloc.locator('form[data-vpca-chercher] button[type=submit]').click()
        _attendre(lambda: 'donnée d’un dossier' in bloc.locator('[data-vpca-statut]').inner_text(), 'refus d’une demande contenant DOS-001')
        verifier(len(faux.requetes) == avant, 'une demande contenant DOS-001 est partie')
        # refus attendu : le serveur répond 422 avec son message ; la console du navigateur le note, ce n'est pas une erreur de la page
        s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]
        _sans_defilement(p, 'Confidentialité (1920)')
        bloc.screenshot(path=str(sortie / 'P121q-loi25-1920.png'))
        s.propre('Liste de contrôle de la Loi 25 à côté de la gouvernance')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=cabinet')
        _ouvrir(p, '#vpca-loi25')
        _sans_defilement(p, 'Confidentialité (390 px)')
        s.propre('Liste de contrôle de la Loi 25 (390 px)')
    finally:
        with banc.desk() as d:   # source désactivée et droit d'origine pour les parcours suivants
            if V.reglage(d)['actif']:
                V.regler(d, 'cabinet', 'administrateur', {'actif': False, 'version': V.reglage(d)['revision']})
        _quebec(banc, 'FR')
        Q._PRETS.clear()
        rustine.stop()
        faux.arreter()


PARCOURS = (('P121j', 'Registre RGPD du dossier (catégories, IA du relevé, échéance, bases validées) ; demande d’accès jusqu’à la réponse validée ; '
                      'effacement proposé et accepté sans rien effacer (1920, 390 px)', p121j_registre),
            ('P121q', 'Loi 25 avec la source movahedi.ca (faux serveur local) : désactivée par défaut, activée, copie relue ; liste à côté de la '
                      'gouvernance sans jamais « conforme » ; règle d’incident ; demande DOS-001 refusée (1920, 390 px)', p121q_loi25))

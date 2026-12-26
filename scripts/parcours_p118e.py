"""5.6.118 (lot E, E1 et E4) : parcours P118e du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Faux moteur compatible OpenAI de bouclage (``tests/faux_moteur56118.FauxMoteur``, saveur Unsloth Studio, clé fictive), dans le processus du banc :
- Paramètres › IA › « Moteur local compatible OpenAI » : « Moteur non installé ou non réglé » au départ ; type Unsloth, adresse du faux
  moteur, clé (jamais réaffichée), modèle, activation, Enregistrer ; « Essayer le moteur » : conversation, sortie JSON et embeddings vérifiés,
  vision restée sur Ollama, navigateur supervisé et embeddings de la recherche « Reste sur Ollama » ;
- moteur par rôle : rôle « Complexe » appliqué au moteur local (une ligne du tableau « Modèles locaux et routage » par fonction) ;
- conversation du dossier DOS-001 : à l'envoi, la notification « Refuser » de 3 secondes s'affiche AVANT que la demande parte ; un clic sur
  « Refuser » envoie la demande avec le refus ; le banc exécute la file : le faux moteur reçoit ``enable_tools: false`` et le choix est gardé
  pour la conversation (deuxième message : aucune notification) ;
- 390 px : nouvelle discussion, notification laissée à son terme (outils acceptés) ;
- captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.

P118n (lot E2, volet 2) : « Installer et configurer » dans Paramètres › IA — récapitulatif (sources, tailles, espace disque, durée), clic sur
« Installer », progression simulée (42 %, bouton « Annuler »), travail exécuté avec un faux serveur de fichiers et un faux llama-server
(``tests/faux_llama_server56118.py``, port 8795 ; aucun téléchargement réel, aucun vrai binaire), état « En marche », clé jamais affichée ;
captures 1920 et 390 px.
"""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

ROOT = Path(__file__).resolve().parent.parent
CLE = 'sk' + '-unsloth-fictif-0123456789'          # clé fictive, assemblée (analyse des secrets du dépôt)
MODELE = 'Qwen3.5-9B-Q4_K_M'
REPONSE = {'answer': 'Réponse fictive du moteur local pour DOS-001.', 'source_ids': [], 'limits': ['Banc fictif'], 'proposed_actions': []}


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=15.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), '%s : défilement horizontal' % lieu)


def _section(p):
    p.evaluate("(() => { const s = document.getElementById('moteur56118'); const d = s && s.closest('details'); if (d) d.open = true; "
               "document.querySelectorAll('#moteur56118 details.m122-autre-moteur').forEach(x => { x.open = true; }); })()")   # 5.6.122 (lot US) : llama-server, « Autre moteur »
    p.locator('#moteur56118').scroll_into_view_if_needed()
    return p.locator('#moteur56118')


def _envoyer(p, motif, clic, quoi):
    H._nav().envoyer(p, motif, clic, quoi)


def _reglage(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    s.aller('/parametres?rubrique=ia')
    sec = _section(p)
    verifier('Moteur non installé ou non réglé' in sec.inner_text(), 'état « non installé » absent : %r' % sec.inner_text()[:300])
    p.select_option('#m118-famille', 'unsloth')
    p.fill('#m118-adresse', banc.moteur118.url)
    p.fill('#m118-cle', CLE)
    p.fill('#m118-modele', MODELE)
    p.check('#moteur56118 input[name="active"]')
    _envoyer(p, '/m56118/moteur/enregistrer', lambda: p.click('#moteur56118 .m118-form[data-api="m56118/moteur/enregistrer"] button[type=submit]'),
             'Enregistrer le moteur local')
    sec = _section(p)
    verifier(p.input_value('#m118-cle') == '' and CLE not in p.content(), 'la clé du moteur est réaffichée dans la page')
    _envoyer(p, '/m56118/moteur/essai', lambda: p.click('#moteur56118 .m118-essai button[type=submit]'), 'Essayer le moteur')
    sec = _section(p)
    texte = sec.inner_text()
    for morceau in ('Actif', 'Unsloth Studio', 'Sur ce moteur', 'Reste sur Ollama', 'Navigateur supervisé', 'Embeddings de la recherche dans les documents',
                    'Profil des modèles installés', 'Q4_K_M', 'Toujours refuser les outils d’Unsloth'):
        verifier(morceau.lower() in texte.lower(), '« %s » absent de la section : %r' % (morceau, texte[700:2600]))
    verifier(any(c[3] for c in banc.moteur118.journal), 'le faux moteur n’a reçu aucune requête avec la clé')
    # moteur par rôle : « Complexe » sur le moteur local
    ligne = sec.locator('form.m118-role:has(input[name="role"][value="complexe"])')
    ligne.locator('select[name="moteur"]').select_option('moteur_local')
    ligne.locator('input[name="modele"]').fill(MODELE)
    _envoyer(p, '/m56118/moteur/role', lambda: ligne.locator('button[type=submit]').click(), 'Appliquer le rôle Complexe')
    sec = _section(p)
    verifier('Moteur local · %s' % MODELE in sec.inner_text(), 'rôle « Complexe » non affiché sur le moteur local : %r' % sec.inner_text()[:600])
    _sans_defilement(p, 'Paramètres › IA (1920 × 1080)')
    sec.screenshot(path=str(sortie / 'P118e-parametres-1920.png'))
    s.propre('Paramètres › IA : moteur local réglé, essayé, rôle Complexe appliqué (1920 × 1080)')


def _jobs_outils(banc):
    with banc.desk() as d:
        rows = d.db.execute("SELECT args FROM jobs WHERE kind='assistant_answer' ORDER BY id").fetchall()
    return [str((json.loads(r[0]).get('page_context') or {}).get('outils118') or '') for r in rows]


def _conversation(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    H._nav().attendre_calme(p)
    p.fill('#c111-saisie', 'Prépare une synthèse fictive du dossier DURAND.')
    avant = len(banc.moteur118.requetes_chat())
    p.click('[data-c111-envoyer]')
    p.wait_for_selector('[data-m118-refuser]', timeout=5000)
    texte = p.inner_text('[data-m118-refuser]')
    verifier('Unsloth peut chercher sur le web et exécuter du code pour cette demande' in texte and 'Refuser' in texte,
             'notification « Refuser » inattendue : %r' % texte)
    verifier(_jobs_outils(banc) == [], 'la demande est partie avant la fin de la notification')
    p.screenshot(path=str(sortie / 'P118e-refuser-1920.png'))
    with p.expect_request(lambda r: '/m56111/conversation/' in r.url and r.url.endswith('/instruction') and r.method == 'POST') as req:
        p.click('[data-m118-refuser] button')
    corps = json.loads(req.value.post_data or '{}')
    verifier(corps.get('outils_unsloth') == 'refuse', 'refus non transmis avec la demande : %r' % corps.get('outils_unsloth'))
    _attendre(lambda: _jobs_outils(banc) == ['refuse'], 'demande en file avec le refus')
    try:      # la file peut prendre d'abord un travail d'entretien, ou reporter la réponse : seul l'appel reçu par le moteur compte
        _attendre(lambda: (banc.travailler(), len(banc.moteur118.requetes_chat()) > avant)[1], 'demande reçue par le moteur', 60.0)
    except H._nav().Echec as ex:
        with banc.desk() as d:
            etats = [tuple(r) for r in d.db.execute('SELECT kind,status,attempts,lock_waits,not_before,substr(result,1,160) FROM jobs ORDER BY id DESC LIMIT 12')]
        raise H._nav().Echec('%s ; travaux : %r' % (ex, etats)) from ex
    reqs = banc.moteur118.requetes_chat()[avant:]
    verifier(reqs and all(r.get('enable_tools') is False for r in reqs), 'le moteur n’a pas reçu « enable_tools: false » : %r' % [r.get('enable_tools') for r in reqs])
    with banc.desk() as d:
        row = d.db.execute('SELECT choix FROM moteur56118_outils_conversation').fetchall()
    verifier([r[0] for r in row] == ['refuse'], 'choix de la conversation non gardé : %r' % [tuple(r) for r in row])
    # deuxième message de la même conversation : aucune notification (le choix vaut pour toute la conversation)
    p.wait_for_function("() => !document.querySelector('[data-m118-refuser]')", timeout=5000)
    p.wait_for_selector('[data-c111-envoyer]:not([disabled])', timeout=15000)
    p.fill('#c111-saisie', 'Et les délais fictifs ?')
    with p.expect_request(lambda r: r.url.endswith('/instruction') and r.method == 'POST') as req2:
        p.click('[data-c111-envoyer]')
    verifier(p.locator('[data-m118-refuser]').count() == 0, 'notification affichée une seconde fois dans la même conversation')
    verifier(json.loads(req2.value.post_data or '{}').get('outils_unsloth') == 'refuse', 'choix de la conversation non repris')
    _sans_defilement(p, 'conversation (1920 × 1080)')
    s.propre('Conversation : « Refuser » de 3 s avant l’envoi, choix gardé pour la conversation (1920 × 1080)')

    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    p.evaluate("(() => { const b = document.querySelector('[data-c111-nouvelle]'); if (b) b.click(); })()")   # nouvelle discussion (bouton du volet replié à 390 px)
    p.wait_for_selector('[data-c111-envoyer]:not([disabled])', timeout=10000)
    p.fill('#c111-saisie', 'Question fictive sur le dossier MARTIN.')
    p.click('[data-c111-envoyer]')
    p.wait_for_selector('[data-m118-refuser]', timeout=5000)
    _sans_defilement(p, 'notification à 390 px')
    p.screenshot(path=str(sortie / 'P118e-refuser-390.png'))
    with p.expect_request(lambda r: r.url.endswith('/instruction') and r.method == 'POST', timeout=10000) as req3:
        pass                                                   # notification laissée à son terme : outils acceptés
    verifier(json.loads(req3.value.post_data or '{}').get('outils_unsloth') == 'accepte', 'acceptation non transmise après les 3 secondes')
    s.propre('Notification laissée à son terme (390 px)')
    s.aller('/parametres?rubrique=ia')
    sec = _section(p)
    _sans_defilement(p, 'Paramètres › IA (390 px)')
    sec.screenshot(path=str(sortie / 'P118e-parametres-390.png'))
    s.propre('Paramètres › IA à 390 px')


def p118e_moteur_local(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_moteur56118 import FauxMoteur
    from agent import moteur56118
    banc.moteur118 = FauxMoteur(famille='unsloth', cle=CLE, modeles=(MODELE,), repondre=lambda corps: REPONSE)
    banc.config['moteur56118_version'] = 'poste'
    from agent.common import private_json
    private_json(banc.config_path, banc.config)
    rustine = patch.object(moteur56118, '_memoire_machine', return_value=('moyenne', 16.0, {}))
    rustine.start()
    try:
        s.connecter()
        s.page.set_viewport_size({'width': 1920, 'height': 1080})
        _reglage(banc, s)
        with banc.desk() as d:   # 5.6.122 (lot US) : outils coupés par défaut sur les dossiers ; ce parcours vérifie la notification, case cochée
            d.setting(moteur56118.CLE_REGLAGES, {'outils_sur_dossiers': True, 'separation_outils': True, 'version': 0})
        _conversation(banc, s)
    finally:
        rustine.stop()
        banc.moteur118.arreter()


# ================================================================================================ P118n : installation du moteur local (E2)
def _attendre_selecteur(p, selecteur, quoi, delai=60.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while time.monotonic() < fin:
        try:
            if p.locator(selecteur).count():
                return
        except Exception:   # noqa: BLE001 — page en cours de rechargement
            pass
        time.sleep(0.3)
    raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))


def p118n_installation(banc, s):
    """Paramètres › IA : récapitulatif (tailles, espace disque, durée), « Installer », progression simulée, travail exécuté avec un FAUX
    serveur de fichiers et un FAUX llama-server (aucun téléchargement réel, aucun vrai binaire, port 8795), état « En marche » ; 1920 et 390 px."""
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_v56118_installation_moteur import ARCHIVE_WINDOWS, FAUX, GGUF_FICTIF, VISION_FICTIVE, Serveur, sha
    from agent import installation_moteur56118 as I, moteur56118, pilote_moteur56118 as P
    from agent.common import private_json
    sortie = Path(banc.sortie)
    banc.config['moteur56118_version'] = 'poste'
    banc.config['moteur56118_plateforme'] = 'windows-x64'
    banc.config['moteur56118_carte'] = 'autre'      # 5.6.127 : carte simulée (sinon Gemma 4 E2B est proposé sur une machine sans carte)
    private_json(banc.config_path, banc.config)
    nom = 'llama-b13023-bin-win-cpu-x64.zip'
    serveur = Serveur({nom: ARCHIVE_WINDOWS, 'Qwen3.5-9B-Q4_K_M.gguf': GGUF_FICTIF, 'mmproj-F16.gguf': VISION_FICTIVE})
    rustines = [patch.object(moteur56118, '_memoire_machine', return_value=('moyenne', 16.0, {})), patch.object(P, 'PORT', 8795),
                patch.object(P, 'lanceur', lambda binaire: [sys.executable, '-u', str(FAUX)]),
                patch.dict(I.ARCHIVES, {'windows-x64': {'archive': nom, 'taille': len(ARCHIVE_WINDOWS), 'sha256': sha(ARCHIVE_WINDOWS), 'libelle': 'Windows x64 (processeur)'}}),
                patch.dict(I.GGUF, {'qwen3.5-9b': dict(I.GGUF['qwen3.5-9b'], fichiers=(('Qwen3.5-9B-Q4_K_M.gguf', len(GGUF_FICTIF), sha(GGUF_FICTIF), 'modèle'),),
                                                       vision=('mmproj-F16.gguf', len(VISION_FICTIVE), sha(VISION_FICTIVE)))}),
                patch('agent.selection_sources5697.local_strict', return_value=False),      # banc : GitHub et Hugging Face simulés, rien ne sort
                patch('agent.passerelle5689.presenter', lambda *a, **k: None), patch('urllib.request.urlopen', serveur)]
    for r in rustines:
        r.start()
    state = banc.config['state_dir']
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        texte = sec.inner_text()
        for morceau in ('Moteur non installé sur ce poste', 'Récapitulatif avant de commencer', 'GitHub · ggml-org/llama.cpp', 'Hugging Face · unsloth/Qwen3.5-9B-GGUF',
                        'Espace disque disponible', 'Espace nécessaire', 'Durée estimée', 'Installer'):
            verifier(morceau in texte, '« %s » absent du récapitulatif : %r' % (morceau, texte[:900]))
        verifier(serveur.appels == [], 'un téléchargement a eu lieu avant le clic sur « Installer »')
        _sans_defilement(p, 'récapitulatif (1920 × 1080)')
        p.locator('#m118-installation').screenshot(path=str(sortie / 'P118n-recapitulatif-1920.png'))
        s.propre('Récapitulatif de l’installation (1920 × 1080)')
        _envoyer(p, '/m56118/moteur/installer', lambda: p.click('#moteur56118 form[data-api="m56118/moteur/installer"] button[type=submit]'), 'Installer')
        _attendre_selecteur(p, '[data-m118-progression]', 'bloc de progression')
        with banc.desk() as d:                                 # progression simulée (42 %) : ce que l'écran montre pendant le téléchargement
            suivi = dict(d.settings(I.CLE_TRAVAIL) or {})
            total = suivi.get('total') or 1
            d.setting(I.CLE_TRAVAIL, dict(suivi, etat='en_cours', etape='telechargement', fichier='Qwen3.5-9B-Q4_K_M.gguf', fait=-(-total * 42 // 100)))
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        _attendre(lambda: '42 %' in (p.text_content('[data-m118-message]') or ''), 'progression simulée affichée')
        verifier(p.locator('[data-m118-progression] progress').get_attribute('value') == '42', 'barre de progression inattendue')
        verifier(p.locator('form[data-api="m56118/moteur/annuler"]').count() == 1, 'bouton « Annuler » absent pendant l’installation')
        _sans_defilement(p, 'progression (1920 × 1080)')
        p.locator('#m118-installation').screenshot(path=str(sortie / 'P118n-progression-1920.png'))
        s.propre('Progression de l’installation (1920 × 1080)')
        with banc.desk() as d:
            d.setting(I.CLE_TRAVAIL, suivi)
        pris = banc.travailler()
        verifier(pris >= 1, 'le travail d’installation n’a pas été exécuté')
        travail = [t for t in banc.travaux(I.JOB)]
        verifier(travail and travail[-1]['status'] == 'done', 'installation non terminée : %r' % travail)
        _attendre_selecteur(p, '[data-m118-processus="en_marche"]', 'état « En marche » après le rechargement automatique', 30)
        sec = _section(p)
        texte = sec.inner_text()
        for morceau in ('Installation terminée', 'En marche', 'llama.cpp b13023', 'Qwen3.5-9B-Q4_K_M', 'Démarrer le moteur', 'Arrêter le moteur', 'Désinstaller',
                        'Journal de l’installation', 'Actif'):
            verifier(morceau in texte, '« %s » absent après l’installation : %r' % (morceau, texte[:1200]))
        from agent.common import read_secret
        with banc.desk() as d:
            secret = moteur56118.fournisseur(d.c)['secret_file']
        cle = read_secret(secret)
        verifier(cle not in p.content(), 'la clé du moteur local apparaît dans la page')
        verifier([a for a in serveur.appels if 'huggingface.co' in a[0]] and [a for a in serveur.appels if 'github.com' in a[0]], 'téléchargements simulés absents')
        _sans_defilement(p, 'moteur en marche (1920 × 1080)')
        p.locator('#m118-installation').screenshot(path=str(sortie / 'P118n-en-marche-1920.png'))
        s.propre('Moteur local installé et en marche (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=ia')
        _section(p)
        _sans_defilement(p, 'moteur en marche (390 px)')
        p.locator('#m118-installation').screenshot(path=str(sortie / 'P118n-en-marche-390.png'))
        s.propre('Moteur local installé et en marche (390 px)')
    finally:
        try:
            P.arreter(state, voulu=None)
        finally:
            for r in reversed(rustines):
                r.stop()


PARCOURS = (('P118e', 'Moteur local compatible OpenAI : réglage dans Paramètres › IA (faux moteur), essai, rôle Complexe, « Refuser » de 3 s avant '
                      'l’envoi dans une conversation (1920, 390 px)', p118e_moteur_local),
            ('P118n', 'Moteur local : « Installer et configurer » (récapitulatif, progression simulée, faux serveur de fichiers et faux llama-server), '
                      'état « En marche » (1920, 390 px)', p118n_installation))

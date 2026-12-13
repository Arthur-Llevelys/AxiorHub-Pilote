"""5.6.121 (lot P12, PL6) : parcours P121ms du banc ``scripts/parcours-navigateur.py`` — poste trop faible, IA du serveur du cabinet.

Le banc devient un POSTE de travail (session locale par jeton de lancement, comme P108s), cabinet neuf, machine fictive de 4 Go
(``FausseSonde``), aucune IA locale (adresse de bouclage fermée). Le serveur du cabinet est simulé DANS le processus du banc
(``moteur_serveur56121.etat_poste`` et ``rediger`` remplacés) : aucune connexion, aucune résolution de nom.

- poste non relié : trois choix, « Utiliser l'IA du serveur du cabinet » en tête, avec le lien « Relier ce poste au serveur du cabinet »
  vers Paramètres › IA (« Accès à ce poste ») et le message qui dit pourquoi ;
- poste relié, moteur du serveur prêt : « Utiliser l'IA du serveur » → « Choix enregistré », l'écran dit que l'IA du serveur rédigera ;
  le dossier fictif est rédigé par le serveur (simulé) et le travail le dit (« Rédigé par l'IA du serveur du cabinet… ») ;
- serveur occupé : refus lisible (« Le serveur du cabinet est occupé… ») et exemple préparé, présenté comme tel.
Capture : P121ms-faible.png, P121ms-serveur.png.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
LETTRE = ('Objet : proposition amiable de MARTIN Immobilier — DURAND c. MARTIN\n\nMonsieur,\n\nLa créance de 48 600 € (pièce n° 1) et le '
          'procès-verbal de réception (pièce n° 2) appellent une contre-proposition [À COMPLÉTER : montant].\n\nMe [Votre nom]')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def p121ms_serveur(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from unittest.mock import patch
    from agent.common import Stop, private_json
    from agent.poste_session import new_launch_token
    from agent import moteur_serveur56121 as MS, premier56121
    from faux_ollama56108 import FausseSonde
    import parcours_p121n as N
    f = N._facteur()
    etat_serveur = {'relie': False, 'disponible': False, 'message': MS.MESSAGES['poste_non_relie']}
    appels = []

    def rediger(desk, messages, finalite, acteur, **k):   # serveur du cabinet simulé dans le processus du banc : aucune sortie réseau
        appels.append(finalite)
        if etat_serveur.get('occupe'):
            raise Stop('serveur_plein')
        return LETTRE
    rustines = [patch.object(premier56121, 'SONDE', FausseSonde(plateforme='windows', ram=4.0, coeurs=2, disque=40.0)),
                patch.object(MS, 'etat_poste', lambda desk, transport=None, frais=False: dict(etat_serveur)),
                patch.object(MS, 'rediger', rediger)]
    for r in rustines:
        r.start()
    try:
        with N._Neuf(banc, 'http://127.0.0.1:%d' % N._port_ferme()):
            banc.auth['poste'] = True
            private_json(banc.auth_path, banc.auth)
            p = s.page
            p.set_viewport_size({'width': 1440, 'height': 1000})
            p.emulate_media(color_scheme='light')
            s.aller('/poste-session?jeton=' + new_launch_token(banc.auth_path) + '&suite=%2Fpremiers-pas')
            if not p.url.split('?')[0].endswith('/premiers-pas'):
                s.aller('/premiers-pas')
            p.wait_for_selector('[data-pl121-faible]', timeout=10000 * f)
            verifier(p.locator('[data-pl121-option]').count() == 3, 'trois choix attendus sur un poste')
            verifier(p.get_attribute('[data-pl121-option]:first-child', 'data-pl121-option') == 'serveur', 'l’IA du serveur n’est pas proposée en tête')
            lien = p.get_attribute('[data-pl121-option="serveur"] a', 'href') or ''
            verifier('/parametres?rubrique=ia#acces-poste' in lien, 'poste non relié : pas de lien vers « Accès à ce poste » : %r' % lien)
            verifier('n’est pas relié au serveur du cabinet' in p.inner_text('[data-pl121-serveur-etat]'), 'poste non relié : motif non dit')
            verifier(not p.locator('[data-pl121-choisir-serveur]').count(), 'choix du serveur proposé sans liaison')
            s.capture(Path(banc.sortie) / 'P121ms-faible.png')
            s.propre('poste non relié')
            # poste relié, moteur du serveur prêt
            etat_serveur.update(relie=True, disponible=True, modele='qwen3:8b',
                                message='Le serveur du cabinet est prêt à rédiger pour ce poste (qwen3:8b).')
            s.aller('/premiers-pas')
            p.wait_for_selector('[data-pl121-choisir-serveur]', timeout=10000 * f)
            p.click('[data-pl121-choisir-serveur]')
            p.wait_for_function("() => /Choix enregistré/.test(document.querySelector('[data-pl121-statut]').textContent)", timeout=5000 * f)
            p.wait_for_selector('.pl121-pret', timeout=5000 * f)
            verifier('IA du serveur du cabinet rédigera vos brouillons' in p.inner_text('.pl121-pret'), 'l’écran ne dit pas qui rédigera')
            p.click('[data-pl121-fictif]')
            N._attendre_fin(p, f)
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-mode') == 'reel' and appels == ['premier_essai_reponse'],
                     'le serveur n’a pas rédigé : %r' % appels)
            verifier('Rédigé par l’IA du serveur du cabinet, par la liaison chiffrée' in p.inner_text('[data-pl121-origine]'),
                     'le travail ne dit pas qui l’a rédigé : %r' % p.inner_text('[data-pl121-origine]'))
            s.capture(Path(banc.sortie) / 'P121ms-serveur.png')
            s.propre('IA du serveur choisie')
            # serveur occupé : refus lisible, exemple préparé
            etat_serveur['occupe'] = True
            s.aller('/premiers-pas')
            p.wait_for_selector('.pl121-pret', timeout=10000 * f)
            p.click('[data-pl121-fictif]')
            N._attendre_fin(p, f)
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-mode') == 'simule', 'serveur occupé : exemple préparé attendu')
            verifier('Le serveur du cabinet est occupé' in p.inner_text('[data-pl121-note]'), 'serveur occupé : refus non dit : %r' % p.inner_text('[data-pl121-note]'))
            s.propre('serveur occupé')
            with banc.desk() as d:
                d.setting(premier56121.CLE_CHOIX, {})
    finally:
        banc.auth.pop('poste', None)
        private_json(banc.auth_path, banc.auth)
        for r in rustines:
            r.stop()


PARCOURS = (('P121ms', 'Poste trop faible : IA du serveur du cabinet (lien pour relier, choix, rédaction par le serveur simulé, serveur occupé)',
             p121ms_serveur),)

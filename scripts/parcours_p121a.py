"""5.6.121 (lot DA) : parcours P121a du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- **P121a** : Paramètres › Connexions › « Questionnaires Docassemble » : texte corrigé et bouton « Régler la connexion Docassemble » qui
  ouvre la fiche (famille « Questionnaires », carte ``#cx52-docassemble`` visible) (DA1) ; serveur installé par paquet SIMULÉ :
  « Docassemble sur ce serveur » informe AVANT tout bouton (ce que Docassemble permet, taille relevée, disque et mémoire, licence MIT,
  formulaire natif suffisant), « Préparer l'installation » (récapitulatif mesuré), « Installer » (case « J'ai pris connaissance… »), « En
  marche », « Relier AxiorHub à cette instance » avec l'activation des questionnaires (fiche renseignée, clé au coffre, test sur un faux
  Docassemble local) (DA2) ; 1920 × 1080 et 390 px sans défilement horizontal. Le lanceur root n'est jamais exécuté en root : un fil du banc
  joue l'unité ``axiorhub-docassemble-demande.path`` sur une machine simulée (``tests/faux_docassemble56121``) ; rien n'est téléchargé.
"""
import json
from pathlib import Path
import sys
import threading
import time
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


def _attendre(condition, quoi, delai=30.0):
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
    p.evaluate("(sel) => { const n = document.querySelector(sel); let d = n && n.closest('details'); while (d) { d.open = true; d = d.parentElement && "
               "d.parentElement.closest('details'); } }", selecteur)
    p.locator(selecteur).scroll_into_view_if_needed()
    return p.locator(selecteur)


class LanceurSimule(threading.Thread):
    """Joue ``axiorhub-docassemble-demande.path`` : chaque demande déposée est traitée par le lanceur root sur la machine simulée."""

    def __init__(self, R, systeme, dossier):
        super().__init__(daemon=True, name='banc-lanceur-docassemble')
        self.R, self.systeme, self.dossier = R, systeme, Path(dossier)
        self.fin, self.traitees = False, []

    def run(self):
        while not self.fin:
            if (self.dossier / 'demande.json').exists():
                try:
                    self.traitees.append(self.R.appliquer_demande(self.dossier, self.systeme, verrou_chemin=str(self.dossier / 'sans-verrou' / 'v')))
                except Exception as ex:   # noqa: BLE001 — rapporté par le parcours
                    self.traitees.append({'etat': 'exception', 'motif': repr(ex)})
            time.sleep(0.2)


def p121a_docassemble(banc, s):
    """Réglage retrouvé, présentation avant tout bouton, installation simulée, « Relier » (1920 × 1080 et 390 px)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_docassemble56121 as FD
    from agent import connexions5652 as CX, docassemble56117 as DA, docassemble_serveur56121 as S
    from agent.common import private_json
    R = S.racine()
    faux = FD.FauxDocassemble()
    machine = FD.FausseMachine(Path(banc.config['state_dir']).parent / 'machine-docassemble', faux=faux)
    banc.config.update(docassemble56121_installation='paquet')
    private_json(banc.config_path, banc.config)
    ancienne_fabrique = CX.HTTP_FACTORY
    CX.HTTP_FACTORY = None                     # « Relier » teste la fiche par une vraie requête HTTP vers le faux Docassemble local
    rustines = [patch.object(R, 'PORT_DEBUT', faux.port), patch.object(R, 'disque_libre', return_value=50 * 1000 ** 3)]
    for r in rustines:
        r.start()
    with banc.desk() as d:
        S.dossier(d).mkdir(parents=True, exist_ok=True)
        dossier = S.dossier(d)
    lanceur = LanceurSimule(R, machine.systeme(), dossier)
    lanceur.start()
    sortie = Path(banc.sortie)
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # DA1 : texte corrigé, bouton direct vers la fiche (famille « Questionnaires », carte visible)
        s.aller('/parametres?rubrique=connexions')
        section = _ouvrir(p, '#docassemble56117')
        texte = section.inner_text()
        verifier('ci-dessus' not in texte, 'renvoi « ci-dessus » encore présent : %r' % texte[:600])
        verifier('famille « Questionnaires »' in texte, 'emplacement de la fiche non dit : %r' % texte[:600])
        bouton = p.locator('#da121-regler-fiche')
        verifier(bouton.count() == 1 and bouton.inner_text().strip() == 'Régler la connexion Docassemble', 'bouton « Régler la connexion Docassemble » absent')
        bouton.click()
        p.wait_for_load_state('load')
        _attendre(lambda: 'famille=questionnaires' in p.url and p.locator('#cx52-docassemble').is_visible(), 'fiche Docassemble ouverte')
        dans_la_vue = p.evaluate("() => { const r = document.getElementById('cx52-docassemble').getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; }")
        verifier(dans_la_vue, 'la fiche Docassemble n’est pas amenée à l’écran')
        verifier(p.locator('#cx52-docassemble input[name=base_url]').count() == 1, 'champ « Adresse de l’instance » absent de la fiche')
        verifier(p.locator('.cx52-card').count() == 1, 'la famille « Questionnaires » montre d’autres fiches')
        p.locator('#cx52-docassemble').screenshot(path=str(sortie / 'P121a-fiche-1920.png'))
        s.propre('Fiche Docassemble retrouvée par le bouton (1920 × 1080)')
        # DA2 : présentation AVANT tout bouton, rien de lancé
        s.aller('/parametres?rubrique=connexions')
        bloc = _ouvrir(p, '#da121-serveur')
        texte = bloc.inner_text()
        avant = texte.split('Préparer l’installation', 1)[0]
        for morceau in ('Facultatif.', 'suffit sans Docassemble', 'questionnaires longs à embranchements', 'entretiens guidés avec le client', 'amd64 : 4,3 Go',
                        'environ 10 Go de disque', 'au moins 4 Go recommandés', 'Licence : MIT', 'Non installé'):
            verifier(morceau in avant, '« %s » absent avant le premier bouton : %r' % (morceau, avant[:1500]))
        verifier(not machine.commandes, 'une commande a été lancée avant tout clic : %r' % machine.commandes[:3])
        bloc.screenshot(path=str(sortie / 'P121a-presentation-1920.png'))
        H._nav().envoyer(p, '/m5632/admin/docassemble_serveur/demander', lambda: p.click('#da121-preparer button[type=submit]'), 'Préparer l’installation')

        def recharger_jusqu_a(selecteur):
            s.aller('/parametres?rubrique=connexions')
            return p.locator(selecteur).count()
        _attendre(lambda: recharger_jusqu_a('#da121-installer'), 'récapitulatif après le traitement du lanceur')
        bloc = _ouvrir(p, '#da121-serveur')
        texte = bloc.inner_text()
        for morceau in ('Récapitulatif', R.VERSION_DOCASSEMBLE, 'sha256:' + R.EMPREINTE_IMAGE, '127.0.0.1:%d' % faux.port, 'boucle locale seulement',
                        'Espace disque libre (mesuré)', '50,0 Go', 'Mémoire du serveur (mesurée)', '8,6 Go', 'MIT'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent du récapitulatif : %r' % (morceau, texte[:2000]))
        verifier(not any(c[:2] == ['docker', 'pull'] for c in machine.commandes), 'image téléchargée avant « Installer »')
        _sans_defilement(p, 'récapitulatif (1920 × 1080)')
        bloc.screenshot(path=str(sortie / 'P121a-recapitulatif-1920.png'))
        s.propre('Récapitulatif de l’installation de Docassemble (1920 × 1080)')
        p.locator('#da121-installer input[name=compris]').check()
        H._nav().envoyer(p, '/m5632/admin/docassemble_serveur/demander', lambda: p.click('#da121-installer button[type=submit]'), 'Installer Docassemble')
        _attendre(lambda: recharger_jusqu_a('#da121-relier'), 'installation terminée')
        verifier(lanceur.traitees and lanceur.traitees[-1].get('etat') == 'reussie', 'installation simulée en échec : %r' % lanceur.traitees[-1:])
        bloc = _ouvrir(p, '#da121-serveur')
        texte = bloc.inner_text()
        for morceau in ('En marche', 'http://127.0.0.1:%d' % faux.port, 'Dernière opération : Installer — réussie', 'Une clé API dédiée à AxiorHub attend',
                        'Désinstaller'):
            verifier(morceau in texte, '« %s » absent après l’installation : %r' % (morceau, texte[:1500]))
        cle = faux.creees[0]['cle'] if faux.creees else ''
        verifier(cle and cle not in p.content(), 'clé API absente ou visible dans la page')
        p.locator('#da121-relier input[name=activer]').check()
        H._nav().envoyer(p, '/m5632/admin/docassemble_serveur/relier', lambda: p.click('#da121-relier button[type=submit]'), 'Relier AxiorHub à cette instance')
        with banc.desk() as d:
            row = DA.connexion(d)
            verifier(row is not None and json.loads(row['params_json']).get('base_url') == 'http://127.0.0.1:%d' % faux.port, 'fiche non renseignée')
            verifier(bool(row['last_test']) and not row['last_error'], 'test de la fiche en échec : %r' % (row['last_error'],))
            verifier(DA.configure(d), 'questionnaires non activés malgré la case cochée')
            verifier(cle not in row['params_json'] + row['secrets_json'], 'clé hors du coffre')
        verifier([q['cle'] for q in faux.requetes if q['chemin'] == '/api/user'] == [cle], 'le test n’a pas atteint l’instance locale avec la clé créée')
        verifier(not (dossier / R.LIVRAISON).exists(), 'fichier de remise de la clé non effacé')
        bloc = _ouvrir(p, '#da121-serveur')
        verifier(cle not in p.content(), 'clé API visible dans la page')
        bloc.screenshot(path=str(sortie / 'P121a-installe-1920.png'))
        s.propre('Docassemble installé et relié (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=connexions')
        bloc = _ouvrir(p, '#da121-serveur')
        _sans_defilement(p, 'Docassemble sur le serveur (390 px)')
        bloc.screenshot(path=str(sortie / 'P121a-serveur-390.png'))
        s.propre('Docassemble sur le serveur (390 px)')
    finally:
        lanceur.fin = True
        lanceur.join(5)
        CX.HTTP_FACTORY = ancienne_fabrique
        with banc.desk() as d:            # l'instance simulée s'arrête avec le parcours : questionnaires désactivés pour les parcours suivants
            row = DA.connexion(d)
            if row and DA.capacite_active(row, 'questionnaire.session'):
                CX.save(d, 'cabinet', 'administrateur', {'provider': DA.PROVIDER, 'id': row['id'], 'version': row['version'], 'cap_questionnaire_session': False})
        for r in reversed(rustines):
            r.stop()
        faux.arreter()


PARCOURS = (('P121a', 'Docassemble : réglage retrouvé (bouton vers la fiche), présentation avant tout bouton, installation simulée, Relier '
                      '(faux lanceur root ; 1920, 390 px)', p121a_docassemble),)

"""5.6.119 (lot F, F5) : parcours P119o et P119p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Serveur installé par paquet SIMULÉ : réglages ``moteur56118_version=serveur`` et ``moteur56118_installation=paquet`` ; machine fictive
(``tests/faux_machine56119`` : deux Radeon RX 7600 XT de 16 Go sans ROCm, Vulkan, port 8888 pris, AppArmor qui bloque bubblewrap, faux Unsloth
et faux Ollama sur 127.0.0.1 à un port libre). Le lanceur root ``configure-moteur-serveur.py`` n'est jamais exécuté en root : un fil du banc
joue l'unité ``axiorhub-moteur-demande.path`` (il traite chaque ``demande.json`` déposée par l'interface avec le système simulé).

- **P119o** : Paramètres › IA › « Unsloth Studio sur ce serveur » : « Préparer l'installation », récapitulatif (moteur Vulkan et sa raison,
  port, outils coupés, espace disque, durée, empreinte SHA-256 du script), « Installer », progression (en file, puis 44 % simulés avec
  « Annuler »), installation faite par le faux lanceur (clé créée et remise), « Réglage proposé » (Qwen4-35B-A3B, contexte, réserve
  d'Ollama), « Télécharger et appliquer », « 100 % sur les cartes », « Essayer le moteur » (vitesse, rôles Rapide et Complexe sur Unsloth) ;
  1920 × 1080 et 390 px, aucun défilement horizontal, aucune erreur JavaScript ni requête hors du banc, clé jamais affichée.
- **P119p** : Unsloth installé et réglé alors qu'Ollama occupait les cartes : avertissement « Une partie du modèle n'a pas trouvé de place
  sur les cartes (Ollama les occupait) » (33 %), « Libérer les cartes et recharger » (confirmation), Ollama décharge son modèle
  (``keep_alive: 0``), rechargement, « 100 % sur les cartes » ; 1920 et 390 px.
"""
import json
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
GO = 10 ** 9


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=30.0):
    fin = time.monotonic() + delai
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


def _section(p):
    p.evaluate("(() => { const s = document.getElementById('moteur56118'); const d = s && s.closest('details'); if (d) d.open = true; })()")
    p.locator('#m118-installation').scroll_into_view_if_needed()
    return p.locator('#m118-installation')


def _envoyer(p, motif, clic, quoi):
    H._nav().envoyer(p, motif, clic, quoi)


class LanceurSimule(threading.Thread):
    """Joue ``axiorhub-moteur-demande.path`` : chaque demande déposée est traitée par le lanceur root avec le système simulé."""

    def __init__(self, banc, R, systeme, dossier):
        super().__init__(daemon=True, name='banc-lanceur-moteur')
        self.banc, self.R, self.systeme, self.dossier = banc, R, systeme, Path(dossier)
        self.pause, self.fin, self.traitees = False, False, []

    def cle(self):
        from agent import moteur56118 as M
        from agent.common import read_secret
        with self.banc.desk() as d:
            f = M.fournisseur(d.c) or {}
        return read_secret(f['secret_file']) if f.get('secret_file') else ''

    def traiter(self):
        r = self.R.appliquer_demande(self.dossier, self.systeme, cle_lue=self.cle(), verrou_chemin=str(self.dossier / 'sans-verrou' / 'v'))
        self.traitees.append(r)
        return r

    def run(self):
        while not self.fin:
            if not self.pause and (self.dossier / 'demande.json').exists():
                try:
                    self.traiter()
                except Exception as ex:   # noqa: BLE001 — rapporté par le parcours
                    self.traitees.append({'etat': 'exception', 'motif': repr(ex)})
            time.sleep(0.2)


def _preparer_banc(banc, ollama_occupe):
    """Machine simulée, réglages « serveur installé par paquet », dossier des demandes, lanceur simulé ; rend (machine, lanceur, rustines)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_machine56119 as F
    from agent import moteur56118, unsloth_serveur56119 as U
    from agent.common import private_json
    machine = F.FausseMachine(Path(banc.config['state_dir']).parent / 'machine-simulee',
                              ollama_charges=[('gemma3:27b', 17 * GO, 17 * GO)] if ollama_occupe else [],
                              ollama_installes=[('gemma3:27b', 17 * GO), ('qwen3.5:4b', 3_400_000_000), ('qwen3-embedding:0.6b', 640_000_000)])

    def placer(_corps):
        if machine.ollama.charges:
            return F.lignes_chargement([3600, 3900], 10986 + 15068, (13, 41))
        return F.lignes_chargement([11300, 11268], 10986, (41, 41))
    machine.unsloth.placement = placer
    banc.config.update(moteur56118_version='serveur', moteur56118_installation='paquet', moteur56119_racine=str(machine.base))
    private_json(banc.config_path, banc.config)
    R = U.racine()
    port = int(machine.unsloth.url.rsplit(':', 1)[1])            # le faux Unsloth écoute sur un port libre : c'est le « premier port libre »
    rustines = [patch.object(R, 'PORT_DEBUT', port), patch.object(moteur56118, '_memoire_machine', return_value=('forte', 94.0, {})),
                patch('agent.selection_sources5697.local_strict', return_value=False)]
    for r in rustines:
        r.start()
    with banc.desk() as d:
        U.dossier(d).mkdir(parents=True, exist_ok=True)
        dossier = U.dossier(d)
    lanceur = LanceurSimule(banc, R, machine.systeme(R, port_unsloth=port), dossier)
    lanceur.start()
    return machine, lanceur, rustines, port


def _arreter(machine, lanceur, rustines):
    lanceur.fin = True
    lanceur.join(5)
    for r in reversed(rustines):
        r.stop()
    machine.arreter()


def _derniere(lanceur):
    return lanceur.traitees[-1] if lanceur.traitees else {}


def p119o_installation(banc, s):
    """Récapitulatif, Installer, progression, Réglage proposé, Appliquer, essai (faux lanceur root ; 1920 et 390 px)."""
    machine, lanceur, rustines, port = _preparer_banc(banc, ollama_occupe=False)
    sortie = Path(banc.sortie)
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        texte = sec.inner_text()
        verifier('Unsloth Studio n’est pas installé' in texte, 'état « non installé » absent : %r' % texte[:400])
        verifier('Installation à la main (secours)' in texte, 'marche de secours absente')
        verifier(not machine.commandes, 'une commande a été lancée avant tout clic : %r' % machine.commandes[:3])
        _envoyer(p, '/m56118/moteur/serveur/demander', lambda: p.click('#m119u-preparer button[type=submit]'), 'Préparer l’installation')
        H._nav().attendre_calme(p)
        _attendre(lambda: p.locator('#m119u-installer').count(), 'récapitulatif après le traitement du lanceur')
        sec = _section(p)
        texte = sec.inner_text()
        etat = json.loads((lanceur.dossier / 'etat.json').read_text(encoding='utf-8'))
        empreinte = etat['recapitulatif']['empreinte']
        for morceau in ('Récapitulatif', 'Unsloth Studio, script officiel', 'Vulkan', 'gfx1102', '127.0.0.1:%d' % port, 'coupés d’office',
                        'Espace disque', 'Durée estimée', empreinte, 'Installer'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent du récapitulatif : %r' % (morceau, texte[:1200]))
        verifier(not any(c[0] == 'useradd' for c in machine.commandes), 'installation commencée avant le clic sur « Installer »')
        _sans_defilement(p, 'récapitulatif (1920 × 1080)')
        sec.screenshot(path=str(sortie / 'P119o-recapitulatif-1920.png'))
        s.propre('Récapitulatif de l’installation d’Unsloth (1920 × 1080)')
        # « Installer » : demande en file, puis progression simulée (44 %) avec « Annuler »
        lanceur.pause = True
        _envoyer(p, '/m56118/moteur/serveur/demander', lambda: p.click('#m119u-installer button[type=submit]'), 'Installer')
        _attendre(lambda: p.locator('[data-m118-progression]').count(), 'bloc de progression')
        verifier('En file' in (p.text_content('[data-m118-message]') or ''), 'demande non montrée « en file »')
        demande = (lanceur.dossier / 'demande.json').read_bytes()
        (lanceur.dossier / 'demande.json').unlink()
        avant = (lanceur.dossier / 'etat.json').read_bytes()
        simule = dict(etat, derniere_action={'action': 'installer', 'etat': 'en_cours', 'etape_n': 4,
                                             'etapes': ['10:00:00 Installation officielle d’Unsloth Studio (moteur de calcul : vulkan, sans PyTorch)']})
        (lanceur.dossier / 'etat.json').write_text(json.dumps(simule, ensure_ascii=False), encoding='utf-8')
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        _attendre(lambda: '44 %' in (p.text_content('[data-m118-message]') or ''), 'progression simulée affichée')
        verifier(p.locator('[data-m118-progression] progress').get_attribute('value') == '44', 'barre de progression inattendue')
        verifier(p.locator('form[data-api="m56118/moteur/serveur/annuler"]').count() == 1, 'bouton « Annuler » absent')
        verifier('Journal de la dernière opération' in sec.inner_text(), 'journal absent pendant l’opération')
        _sans_defilement(p, 'progression (1920 × 1080)')
        sec.screenshot(path=str(sortie / 'P119o-progression-1920.png'))
        s.propre('Progression de l’installation (1920 × 1080)')
        (lanceur.dossier / 'etat.json').write_bytes(avant)
        (lanceur.dossier / 'demande.json').write_bytes(demande)
        lanceur.pause = False
        _attendre(lambda: p.locator('#m119u-proposition').count(), 'installation terminée et page rechargée', 45)
        verifier(_derniere(lanceur).get('etat') == 'reussie', 'installation simulée en échec : %r' % _derniere(lanceur))
        sec = _section(p)
        texte = sec.inner_text()
        for morceau in ('En marche', '127.0.0.1:%d' % port, 'Vulkan', 'Réglage proposé', 'Qwen4-35B-A3B', '65536', 'Réserve laissée à Ollama',
                        'Rapide et Complexe sur Unsloth', 'Télécharger et appliquer', 'Choisir moi-même', 'Démarrer', 'Désinstaller'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent après l’installation : %r' % (morceau, texte[:1500]))
        unite = (machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service').read_text(encoding='utf-8')
        verifier('-H 127.0.0.1 -p %d --disable-tools' % port in unite, 'service inattendu : %r' % unite)
        _sans_defilement(p, 'réglage proposé (1920 × 1080)')
        p.locator('#m119u-proposition').screenshot(path=str(sortie / 'P119o-reglage-propose-1920.png'))
        s.propre('Unsloth installé, réglage proposé (1920 × 1080)')
        # « Télécharger et appliquer » : clé rangée au coffre, réglage traité par le faux lanceur, 100 % sur les cartes
        _envoyer(p, '/m56118/moteur/serveur/appliquer', lambda: p.click('#m119u-appliquer button[type=submit]'), 'Appliquer le réglage proposé')
        _attendre(lambda: p.locator('#m119u-chargement [data-m119u-part]').count(), 'mesure du chargement après le réglage', 45)
        sec = _section(p)
        verifier('100 % sur les cartes' in sec.inner_text(), 'part sur les cartes inattendue : %r' % sec.inner_text()[:800])
        verifier(not (lanceur.dossier / 'remise-cle.json').exists(), 'clé remise non rangée au coffre')
        with banc.desk() as d:
            from agent import moteur56118 as M
            from agent.common import read_secret
            cle = read_secret(M.fournisseur(d.c)['secret_file'])
        verifier(cle and cle not in p.content(), 'la clé d’Unsloth apparaît dans la page')
        # « Essayer le moteur » : vitesse et rôles proposés
        _envoyer(p, '/m56118/moteur/serveur/essai', lambda: p.click('#m119u-essai button[type=submit]'), 'Essayer le moteur')
        sec = _section(p)
        _attendre(lambda: 'mots/s' in p.locator('#m119u-chargement').inner_text(), 'vitesse affichée')
        roles = p.locator('#moteur56118').inner_text()
        verifier('Moteur local · Qwen4-35B-A3B-UD-Q4_K_M' in roles, 'rôles proposés non appliqués : %r' % roles[-2500:])
        _sans_defilement(p, 'moteur réglé et essayé (1920 × 1080)')
        sec.screenshot(path=str(sortie / 'P119o-essai-1920.png'))
        s.propre('Réglage appliqué, essai et rôles (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        _sans_defilement(p, 'Unsloth sur le serveur (390 px)')
        sec.screenshot(path=str(sortie / 'P119o-serveur-390.png'))
        s.propre('Unsloth sur le serveur (390 px)')
    finally:
        _arreter(machine, lanceur, rustines)


def _installer_directement(banc, lanceur):
    """Installation et réglage faits avant l'ouverture du navigateur, par les mêmes fonctions que les boutons (administrateur fictif)."""
    from agent import unsloth_serveur56119 as U
    qui = ('admin@example.test', 'administrateur')
    lanceur.pause = True
    with banc.desk() as d:
        U.demander(d, qui, {'action': 'preparer', 'cle': 'p119p-cle-1'})
    verifier(lanceur.traiter().get('etat') == 'reussie', 'récapitulatif simulé en échec')
    with banc.desk() as d:
        empreinte = U.lire_etat(d)['recapitulatif']['empreinte']
        U.demander(d, qui, {'action': 'installer', 'empreinte': empreinte, 'cle': 'p119p-cle-2'})
    verifier(lanceur.traiter().get('etat') == 'reussie', 'installation simulée en échec')
    with banc.desk() as d:
        U.appliquer(d, qui, {'cle': 'p119p-cle-3'})
    verifier(lanceur.traiter().get('etat') == 'reussie', 'réglage simulé en échec')
    lanceur.pause = False


def p119p_liberer(banc, s):
    """Avertissement « part en mémoire ordinaire » puis « Libérer les cartes et recharger » (1920 et 390 px)."""
    machine, lanceur, rustines, port = _preparer_banc(banc, ollama_occupe=True)
    sortie = Path(banc.sortie)
    try:
        _installer_directement(banc, lanceur)
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        texte = sec.inner_text()
        for morceau in ('33 % sur les cartes', 'Une partie du modèle n’a pas trouvé de place sur les cartes (Ollama les occupait)',
                        'restés en mémoire ordinaire', 'Libérer les cartes et recharger', '13/41'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent : %r' % (morceau, texte[:1500]))
        _sans_defilement(p, 'avertissement (1920 × 1080)')
        p.locator('#m119u-chargement').screenshot(path=str(sortie / 'P119p-avertissement-1920.png'))
        s.propre('Avertissement : part du modèle restée en mémoire ordinaire (1920 × 1080)')
        p.once('dialog', lambda d: (verifier('Ollama va décharger ses modèles' in d.message, 'confirmation inattendue : %s' % d.message), d.accept()))
        _envoyer(p, '/m56118/moteur/serveur/demander', lambda: p.click('#m119u-liberer button[type=submit]'), 'Libérer les cartes et recharger')
        _attendre(lambda: 'data-m119u-part="100"' in p.content(), 'nouvelle mesure après la libération', 45)
        verifier(machine.ollama.dechargements == ['gemma3:27b'], 'Ollama n’a pas déchargé son modèle : %r' % machine.ollama.dechargements)
        sec = _section(p)
        texte = sec.inner_text()
        verifier('100 % sur les cartes' in texte and 'n’a pas trouvé de place' not in texte, 'mesure après libération inattendue : %r' % texte[:900])
        _sans_defilement(p, 'après libération (1920 × 1080)')
        p.locator('#m119u-chargement').screenshot(path=str(sortie / 'P119p-apres-1920.png'))
        s.propre('Cartes libérées, modèle rechargé (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        _sans_defilement(p, 'chargement (390 px)')
        p.locator('#m119u-chargement').screenshot(path=str(sortie / 'P119p-apres-390.png'))
        s.propre('Chargement sur les cartes (390 px)')
    finally:
        _arreter(machine, lanceur, rustines)


PARCOURS = (('P119o', 'Unsloth sur le serveur installé par paquet : récapitulatif, Installer, progression, Réglage proposé, Appliquer, essai '
                      '(faux lanceur root, machine simulée ; 1920, 390 px)', p119o_installation),
            ('P119p', 'Unsloth sur le serveur : part du modèle restée en mémoire ordinaire, « Libérer les cartes et recharger » (1920, 390 px)',
             p119p_liberer))

"""5.6.119 (lot F, F6) : parcours P119q du banc ``scripts/parcours-navigateur.py`` — entraînement simplifié (vrai navigateur, données
fictives, aucun réseau).

Même serveur installé par paquet simulé que P119o (``parcours_p119o`` : machine fictive, faux Unsloth et faux Ollama, faux lanceur root
qui traite chaque demande). Unsloth est installé et réglé avant l'ouverture du navigateur, puis :
« Possible avec réglage de compatibilité » (RX 7600 XT, ``HSA_OVERRIDE_GFX_VERSION`` 11.0.0) et « jusqu'à 14 milliards de paramètres »,
« Activer l'entraînement » (faux PyTorch qui voit deux cartes), « Préparer le jeu de données » (trames du cabinet, pseudonymisées), « Valider
ce jeu de données », « Lancer l'entraînement » tout de suite (case « cette nuit » décochée) : rôles sur Ollama et annonce « réponses par
Ollama jusqu'à 06 h 00 », faux entraînement de quelques lectures, « Constater la fin » (rôles remis), « Comparer au modèle d'origine »
(évaluation simulée), « Adopter ce modèle », « Revenir au modèle précédent » ; 1920 × 1080 et 390 px.
"""
from pathlib import Path
from unittest.mock import patch

import parcours_p109h as H
import parcours_p119o as O

verifier = O.verifier


def p119q_entrainement(banc, s):
    machine, lanceur, rustines, port = O._preparer_banc(banc, ollama_occupe=False)
    from agent import entrainement56119 as E, unsloth_serveur56119 as U
    sortie = Path(banc.sortie)
    qui = ('admin@example.test', 'administrateur')
    with banc.desk() as d:
        jeux = E.dossier_jeux(d)
    evaluer = lambda desk, modele, cas, cote: ({'classification': 0.9, 'extraction': 0.8, 'redaction': 0.86 if 'cabinet' in modele else 0.8,
                                                'mis_de_cote': 0.62 if 'cabinet' in modele else 0.41},
                                               [{'question': 'Question fictive (DOS-001)', 'reponse': 'Réponse fictive de %s.' % modele}])
    autres = [patch.object(U.racine(), 'JEUX_ENTRAINEMENT', jeux), patch.object(E, '_evaluer_par_defaut', evaluer)]
    for r in autres:
        r.start()
    try:
        O._installer_directement(banc, lanceur)
        with banc.desk() as d:
            U.essayer(d, qui)                                   # essai : rôles Rapide et Complexe sur Unsloth
        machine.unsloth.pas = 4
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=ia')
        O._section(p)
        carte = p.locator('#m119e')
        texte = carte.inner_text()
        for morceau in ('Possible avec réglage de compatibilité', 'jusqu’à 14 milliards de paramètres en QLoRA sur une carte de 16 Go',
                        'Activer l’entraînement'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent : %r' % (morceau, texte[:900]))
        _envoyer = O._envoyer
        _envoyer(p, '/serveur/entrainement/activer', lambda: p.click('#m119e-activer button[type=submit]'), 'Activer l’entraînement')
        try:
            O._attendre(lambda: 'Entraînement activé' in (p.locator('#m119e').text_content() or ''), 'entraînement activé', 45)
        except Exception:
            raise H._nav().Echec('entraînement non activé : %r / %r' % (O._derniere(lanceur), p.locator('#m118-installation').inner_text()[:600]))
        O._section(p)
        conf = machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service.d' / 'rocm.conf'
        verifier('HSA_OVERRIDE_GFX_VERSION=11.0.0' in conf.read_text(encoding='utf-8'), 'réglage de compatibilité absent du service')
        verifier('2 carte(s) vue(s) par PyTorch' in p.locator('#m119e').inner_text(), 'cartes vues par PyTorch non affichées')
        O._sans_defilement(p, 'entraînement activé (1920 × 1080)')
        s.propre('Entraînement activé (1920 × 1080)')
        # jeu de données : trames et corrections cochées par défaut, livrables décochés
        O._section(p)
        verifier(p.is_checked('#m119e-preparer input[name="trames"]') and p.is_checked('#m119e-preparer input[name="corrections"]')
                 and not p.is_checked('#m119e-preparer input[name="livrables"]'), 'sources cochées par défaut inattendues')
        _envoyer(p, '/serveur/entrainement/preparer', lambda: p.click('#m119e-preparer button[type=submit]'), 'Préparer le jeu de données')
        O._attendre(lambda: p.locator('#m119e-valider').count(), 'aperçu du jeu de données')
        O._section(p)
        texte = p.locator('#m119e').inner_text()
        for morceau in ('Jeu du', 'mis de côté', 'Modèles d’actes et trames', 'Dix exemples à relire'):
            verifier(morceau in texte, '« %s » absent de l’aperçu : %r' % (morceau, texte[:1200]))
        p.locator('#m119e').screenshot(path=str(sortie / 'P119q-jeu-1920.png'))
        O._section(p)
        _envoyer(p, '/serveur/entrainement/valider', lambda: p.click('#m119e-valider button[type=submit]'), 'Valider ce jeu de données')
        O._attendre(lambda: p.locator('#m119e-lancer').count(), 'bouton « Lancer l’entraînement »')
        O._section(p)
        verifier(p.is_checked('#m119e-lancer input[name="nuit"]'), '« Lancer cette nuit » non coché par défaut')
        O._section(p)
        p.uncheck('#m119e-lancer input[name="nuit"]')
        _envoyer(p, '/serveur/entrainement/lancer', lambda: p.click('#m119e-lancer button[type=submit]'), 'Lancer l’entraînement')
        O._attendre(lambda: 'Entraînement en cours' in (p.locator('#m119e').text_content() or ''), 'entraînement en cours', 45)
        O._section(p)
        texte = p.locator('#m119e').inner_text()
        verifier('Entraînement en cours : réponses par Ollama jusqu’à 06 h 00' in texte, 'annonce absente : %r' % texte[:1200])
        verifier(p.locator('[data-m119e-suivi] progress').count() == 1, 'suivi de l’entraînement absent')
        roles = p.locator('#moteur56118').inner_text()
        verifier('Rapide (tri, pièces jointes, voix)\tOllama' in roles or 'Ollama (selon le mode général)' in roles, 'rôles non basculés sur Ollama')
        O._sans_defilement(p, 'entraînement en cours (1920 × 1080)')
        p.locator('#m119e').screenshot(path=str(sortie / 'P119q-en-cours-1920.png'))
        s.propre('Entraînement en cours (1920 × 1080)')
        # faux entraînement de quelques lectures : la fin est constatée, les rôles reviennent sur Unsloth
        for _tour in range(6):
            if p.locator('#m119e-terminer').count() == 0:
                break
            O._section(p)
            _envoyer(p, '/serveur/entrainement/terminer', lambda: p.click('#m119e-terminer button[type=submit]'), 'Constater la fin')
            H._nav().attendre_calme(p)
        O._attendre(lambda: p.locator('#m119e-comparer').count(), 'fin constatée et bouton « Comparer »', 30)
        O._section(p)
        roles = p.locator('#moteur56118').inner_text()
        verifier('Moteur local · Qwen4-35B-A3B-UD-Q4_K_M' in roles, 'rôles non remis sur Unsloth : %r' % roles[-1500:])
        O._section(p)
        _envoyer(p, '/serveur/entrainement/comparer', lambda: p.click('#m119e-comparer button[type=submit]'), 'Comparer au modèle d’origine')
        O._attendre(lambda: p.locator('#m119e-adopter').count(), 'tableau « Avant / Après »')
        O._section(p)
        texte = p.locator('#m119e').inner_text()
        for morceau in ('Avant', 'Après', 'Rédaction', 'Exemples du cabinet mis de côté', 'stable ou meilleur', 'Réponses côte à côte', 'Adopter ce modèle'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent de la comparaison : %r' % (morceau, texte[-1500:]))
        p.locator('#m119e').screenshot(path=str(sortie / 'P119q-comparaison-1920.png'))
        O._section(p)
        _envoyer(p, '/serveur/entrainement/adopter', lambda: p.click('#m119e-adopter button[type=submit]'), 'Adopter ce modèle')
        O._attendre(lambda: p.locator('#m119e-revenir').count(), 'modèle entraîné en service', 45)
        O._section(p)
        verifier('en service' in p.locator('#m119e').inner_text(), 'modèle adopté non signalé « en service »')
        O._section(p)
        p.once('dialog', lambda dlg: dlg.accept())
        _envoyer(p, '/serveur/entrainement/revenir', lambda: p.click('#m119e-revenir button[type=submit]'), 'Revenir au modèle précédent')
        O._attendre(lambda: p.locator('#m119e-revenir').count() == 0 and p.locator('#m119e').count(), 'retour au modèle précédent', 45)
        with banc.desk() as d:
            em = U.lire_etat(d)
        verifier(em.get('modele_adopte') is None and em['versions_entrainees'][0]['version'] == 1, 'retour au modèle précédent non fait : %r' % em.get('modele_adopte'))
        O._sans_defilement(p, 'après le retour (1920 × 1080)')
        s.propre('Comparaison, adoption et retour au modèle précédent (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=ia')
        O._section(p)
        O._sans_defilement(p, 'entraînement (390 px)')
        p.locator('#m119e').screenshot(path=str(sortie / 'P119q-390.png'))
        s.propre('Entraînement (390 px)')
    finally:
        for r in reversed(autres):
            r.stop()
        O._arreter(machine, lanceur, rustines)


PARCOURS = (('P119q', 'Unsloth sur le serveur : entraînement simplifié — activer, jeu anonymisé validé, lancer, fin constatée, comparer, adopter, '
                      'revenir (faux entraînement ; 1920, 390 px)', p119q_entrainement),)

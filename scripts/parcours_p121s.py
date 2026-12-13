"""5.6.121 (lot SX) : parcours P121s et P121t du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- **P121s** : Paramètres › Recherche juridique et veille › « Métarecherche intégrée » : activation, moteurs (Brave Search avec une clé
  fictive construite à l'exécution, Mojeek sans clé, Wikipédia, Wikidata), voie affichée, « Tester les moteurs » (Mojeek ignoré, message
  clair), « Essayer une recherche » : aperçu exact de ce qui part (rien n'arrive aux faux moteurs), puis envoi après la case cochée
  (résultats dédoublonnés, source et date), panne de Brave Search (les autres répondent, l'écran le dit) ; clé jamais affichée ; 1920 × 1080
  et 390 px sans défilement horizontal. Faux moteurs sur 127.0.0.1 (``tests/faux_moteurs56121``).
- **P121t** : serveur installé par paquet SIMULÉ : « SearXNG sur ce serveur » : « Préparer l'installation » (récapitulatif : version figée,
  empreinte, adresse locale), « Installer », « En marche », « Relier AxiorHub à cette instance » (adresse renseignée, test neutre sur un faux
  SearXNG local) ; le lanceur root n'est jamais exécuté en root : un fil du banc joue l'unité ``axiorhub-searxng-demande.path`` sur une
  machine simulée (``tests/faux_searxng56121``) ; 1920 et 390 px.
"""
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


def _sortie(p, ident, contient, quoi):
    sel = '#%s .f5632-out' % ident
    return _attendre(lambda: (contient in (p.text_content(sel) or '')) and p.text_content(sel), quoi)


def p121s_metarecherche(banc, s):
    """Réglage de la métarecherche intégrée et recherche sur faux moteurs (1920 × 1080 et 390 px)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_moteurs56121 as F
    from agent import metarecherche56121 as mr
    faux = F.FauxMoteurs()
    rustines = [patch.dict(mr.POINTS, faux.points()), patch.object(mr, '_connecteur', return_value=None)]
    for r in rustines:
        r.start()
    sortie = Path(banc.sortie)
    cle = '-'.join(('parcours', 'brave', 'fictive', '1' * 8))
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=recherche')
        bloc = _ouvrir(p, '.sx121-meta')
        texte = bloc.inner_text()
        verifier('Métarecherche intégrée' in texte and 'Voie utilisée' in texte, 'section de la métarecherche absente : %r' % texte[:400])
        verifier(p.get_attribute('[data-sx121-voie]', 'data-sx121-voie') != 'metarecherche', 'métarecherche annoncée avant tout réglage')
        form = p.locator('#sx121-meta-reglages')
        form.locator('input[name=enabled]').check()
        for m in ('brave', 'mojeek', 'wikipedia', 'wikidata'):
            form.locator('input[name=moteurs][value=%s]' % m).check()
        form.locator('input[name=cle_brave]').fill(cle)
        H._nav().envoyer(p, '/m5632/admin/metarecherche', lambda: form.locator('button[type=submit]').click(), 'Enregistrer la métarecherche')
        bloc = _ouvrir(p, '.sx121-meta')
        texte = bloc.inner_text()
        for morceau in ('métarecherche intégrée (Brave Search, Wikipédia, Wikidata)', 'clé enregistrée', 'aucune clé : ignoré tant qu’elle n’est pas saisie'):
            verifier(morceau in texte, '« %s » absent après l’enregistrement : %r' % (morceau, texte[:1500]))
        verifier(cle not in p.content(), 'la clé de Brave Search apparaît dans la page')
        verifier(faux.requetes == [], 'un moteur a été interrogé par le simple enregistrement')
        _sans_defilement(p, 'métarecherche réglée (1920 × 1080)')
        bloc.screenshot(path=str(sortie / 'P121s-reglages-1920.png'))
        s.propre('Métarecherche réglée (1920 × 1080)')
        # « Tester les moteurs » : Brave Search, Wikipédia et Wikidata répondent ; Mojeek ignoré (aucune clé), message clair
        p.click('#sx121-meta-test button[type=submit]')
        out = _sortie(p, 'sx121-meta-test', 'Test de la métarecherche', 'résultat du test')
        for morceau in ('Brave Search : 2 résultat(s)', 'Mojeek : aucune clé enregistrée : moteur ignoré', 'Wikipédia : 1 résultat(s)', 'Wikidata : 1 résultat(s)'):
            verifier(morceau in out, '« %s » absent du test : %r' % (morceau, out))
        verifier(not faux.recues('mojeek'), 'Mojeek interrogé sans clé')
        # « Essayer une recherche » : aperçu exact d'abord (rien n'arrive aux faux moteurs), puis envoi après la case cochée
        avant = len(faux.requetes)
        essai = p.locator('#sx121-meta-essai')
        essai.locator('input[name=requete]').fill('réforme de la prescription')
        essai.locator('button[type=submit]').click()
        out = _sortie(p, 'sx121-meta-essai', 'Aperçu', 'aperçu de ce qui part')
        for morceau in ('rien n’a été envoyé', 'Texte exact : « réforme de la prescription »', 'Brave Search (127.0.0.1)', 'clé envoyée à part, jamais montrée',
                        'Ignoré : Mojeek'):
            verifier(morceau in out, '« %s » absent de l’aperçu : %r' % (morceau, out))
        verifier(len(faux.requetes) == avant, 'l’aperçu a interrogé un moteur')
        _sans_defilement(p, 'aperçu (1920 × 1080)')
        essai.screenshot(path=str(sortie / 'P121s-apercu-1920.png'))
        essai.locator('input[name=confirmer]').check()
        essai.locator('button[type=submit]').click()
        out = _sortie(p, 'sx121-meta-essai', 'résultat(s) via', 'résultats de la recherche')
        for morceau in ('via Brave Search, Wikipédia, Wikidata', 'Réforme fictive de la prescription — Brave Search', 'Prescription en droit français — Wikipédia — modifié le',
                        'https://actualite.example.test/prescription', 'Données publiques non vérifiées'):
            verifier(morceau in out, '« %s » absent des résultats : %r' % (morceau, out))
        verifier(cle not in p.content(), 'la clé de Brave Search apparaît dans la page')
        essai.screenshot(path=str(sortie / 'P121s-resultats-1920.png'))
        s.propre('Recherche sur faux moteurs (1920 × 1080)')
        # panne de Brave Search : les autres moteurs répondent et l'écran le dit
        faux.pannes['brave'] = 500
        essai.locator('button[type=submit]').click()
        out = _sortie(p, 'sx121-meta-essai', 'Brave Search : indisponible', 'panne d’un moteur')
        verifier('Résultats des autres moteurs : Wikipédia, Wikidata.' in out and 'via Wikipédia, Wikidata' in out, 'panne mal dite : %r' % out)
        faux.pannes.clear()
        s.propre('Panne d’un moteur (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=recherche')
        bloc = _ouvrir(p, '.sx121-meta')
        _sans_defilement(p, 'métarecherche (390 px)')
        bloc.screenshot(path=str(sortie / 'P121s-metarecherche-390.png'))
        s.propre('Métarecherche (390 px)')
    finally:
        for r in reversed(rustines):
            r.stop()
        faux.arreter()


class LanceurSimule(threading.Thread):
    """Joue ``axiorhub-searxng-demande.path`` : chaque demande déposée est traitée par le lanceur root sur la machine simulée."""

    def __init__(self, R, systeme, dossier):
        super().__init__(daemon=True, name='banc-lanceur-searxng')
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


def p121t_serveur(banc, s):
    """SearXNG installé en quelques clics sur le serveur simulé (1920 × 1080 et 390 px)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_searxng56121 as FS
    from agent import searxng56106 as sx, searxng_serveur56121 as S
    from agent.common import private_json
    R = S.racine()
    faux_sx = FS.FauxSearxng()
    machine = FS.FausseMachine(Path(banc.config['state_dir']).parent / 'machine-searxng')
    banc.config.update(searxng56121_installation='paquet')
    private_json(banc.config_path, banc.config)
    rustines = [patch.object(R, 'PORT_DEBUT', faux_sx.port), patch.object(R, 'disque_libre', return_value=50 * 1024 ** 3)]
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
        s.aller('/parametres?rubrique=recherche')
        bloc = _ouvrir(p, '.sx121-serveur')
        texte = bloc.inner_text()
        verifier('Non installé' in texte and 'Préparer l’installation' in texte, 'état « non installé » absent : %r' % texte[:600])
        verifier(not machine.commandes, 'une commande a été lancée avant tout clic : %r' % machine.commandes[:3])
        H._nav().envoyer(p, '/m5632/admin/searxng_serveur/demander', lambda: p.click('#sx121-preparer button[type=submit]'), 'Préparer l’installation')

        def recharger_jusqu_a(selecteur):
            s.aller('/parametres?rubrique=recherche')
            return p.locator(selecteur).count()
        _attendre(lambda: recharger_jusqu_a('#sx121-installer'), 'récapitulatif après le traitement du lanceur')
        bloc = _ouvrir(p, '.sx121-serveur')
        texte = bloc.inner_text()
        for morceau in ('Récapitulatif', R.VERSION_SEARXNG, 'sha256:' + R.EMPREINTE_IMAGE, '127.0.0.1:%d' % faux_sx.port, 'boucle locale seulement',
                        'aucun journal des requêtes', 'Wikipédia, Wikidata'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent du récapitulatif : %r' % (morceau, texte[:1500]))
        verifier(not any(c[:2] == ['docker', 'pull'] for c in machine.commandes), 'image téléchargée avant « Installer »')
        _sans_defilement(p, 'récapitulatif (1920 × 1080)')
        bloc.screenshot(path=str(sortie / 'P121t-recapitulatif-1920.png'))
        s.propre('Récapitulatif de l’installation de SearXNG (1920 × 1080)')
        H._nav().envoyer(p, '/m5632/admin/searxng_serveur/demander', lambda: p.click('#sx121-installer button[type=submit]'), 'Installer')
        _attendre(lambda: recharger_jusqu_a('#sx121-relier'), 'installation terminée')
        verifier(lanceur.traitees and lanceur.traitees[-1].get('etat') == 'reussie', 'installation simulée en échec : %r' % lanceur.traitees[-1:])
        bloc = _ouvrir(p, '.sx121-serveur')
        texte = bloc.inner_text()
        for morceau in ('En marche', 'http://127.0.0.1:%d' % faux_sx.port, 'Dernière opération : Installer — réussie', 'Désinstaller', 'Changer les moteurs'):
            verifier(morceau in texte, '« %s » absent après l’installation : %r' % (morceau, texte[:1500]))
        p.locator('#sx121-relier input[name=activer]').check()
        p.click('#sx121-relier button[type=submit]')
        _attendre(lambda: 'SearXNG répond' in (p.text_content('#sx121-relier .f5632-out') or ''), 'test de l’instance reliée')
        with banc.desk() as d:
            reg = sx.reglages(d)
        verifier((reg['url'], reg['enabled']) == ('http://127.0.0.1:%d' % faux_sx.port, True), 'adresse non renseignée : %r' % reg)
        verifier(any(x['chemin'] == '/search' for x in faux_sx.requetes), 'le test neutre n’a pas atteint l’instance locale')
        bloc.screenshot(path=str(sortie / 'P121t-installe-1920.png'))
        s.propre('SearXNG installé et relié (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=recherche')
        bloc = _ouvrir(p, '.sx121-serveur')
        _sans_defilement(p, 'SearXNG sur le serveur (390 px)')
        bloc.screenshot(path=str(sortie / 'P121t-serveur-390.png'))
        s.propre('SearXNG sur le serveur (390 px)')
    finally:
        lanceur.fin = True
        lanceur.join(5)
        with banc.desk() as d:            # l'instance simulée s'arrête avec le parcours : SearXNG désactivé pour les parcours suivants
            reg = sx.reglages(d)
            if reg['enabled']:
                sx.enregistrer(d, {**{k: reg[k] for k in ('url', 'entete', 'langue', 'categories', 'moteurs', 'safesearch', 'plafond_horaire', 'pages_lues',
                                                          'assistant', 'veille')}, 'enabled': False, 'version': reg['version']}, 'banc')
        for r in reversed(rustines):
            r.stop()
        faux_sx.arreter()


PARCOURS = (('P121s', 'Métarecherche intégrée : réglage, test, aperçu de ce qui part, recherche sur faux moteurs, panne d’un moteur (1920, 390 px)',
             p121s_metarecherche),
            ('P121t', 'SearXNG sur le serveur installé par paquet : récapitulatif, Installer, En marche, Relier (faux lanceur root ; 1920, 390 px)',
             p121t_serveur))

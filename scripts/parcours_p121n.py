"""5.6.121 (lot PL) : parcours P121n et P121n2 du banc ``scripts/parcours-navigateur.py`` — premier lancement.

Vrai navigateur, données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, example.test), aucun service réel : faux modèle LOCAL sur
l'adresse de bouclage (``tests/faux_moteur56118.FauxOllama`` avec la liste des modèles), aucun téléchargement.

P121n — premier écran et dossier fictif « en vrai » (mesure § 10.0) :
- cabinet neuf (aucun stockage, aucun dossier) : l'accueil ``/`` mène au premier écran ; « Confiez un travail » et trois cartes, aucun mot
  technique (Ollama, modèle, outil…) ;
- **chronomètre** : premier écran → « Confier ce travail » → étapes visibles → brouillon rédigé par le faux modèle local → document Word
  téléchargé (contenu relu) ; durée affichée et vérifiée < 10 minutes (au banc : quelques secondes) ;
- corriger le brouillon (le Word suit), valider → « Et pour votre cabinet ? » : sept réglages présentés par ce qu'ils apportent (5.6.121, lot QA : « Droit applicable » en tête) ;
- IA injoignable : exemple préparé à l'avance, présenté comme tel ; démonstration simulée annoncée ;
- « Ouvrir un dossier » : dossier de travail local créé d'office, page Dossiers ; 390 px sans défilement horizontal ; mode sombre.
P121n2 — poste trop faible (sonde fictive 4 Go) : message clair, deux choix explicites (IA du cabinet, fournisseur nommé) ; sans choix,
aucune bascule (exemple préparé) ; consentement exigé ; avec le choix, le travail le dit (fournisseur simulé dans le processus du banc).
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P121n-premier.png, P121n-brouillon.png,
P121n-fin.png, P121n-390.png, P121n-sombre.png, P121n2-faible.png.
"""
import io
import json
from pathlib import Path
import socket
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parent.parent
LETTRE = ('Objet : proposition amiable de MARTIN Immobilier — DURAND c. MARTIN\n\nMonsieur,\n\nLa proposition de 40 000 € se compare à la '
          'créance de 48 600 € (pièce n° 1). Le procès-verbal de réception signé (pièce n° 2) répond aux conclusions adverses (pièce n° 4).\n\n'
          'Je vous recommande une contre-proposition [À COMPLÉTER : montant].\n\nMe Claire DURAND\nCabinet DURAND Avocats')
TECHNIQUES = ('ollama', 'unsloth', 'mcp', 'clé api', 'gguf', 'llama')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _port_ferme():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _Neuf:
    """Le banc devient un cabinet neuf le temps du parcours (aucun stockage, aucun dossier, premier écran jamais quitté), puis est rendu."""

    def __init__(self, banc, url_ia):
        self.banc, self.url_ia = banc, url_ia

    def __enter__(self):
        from agent.common import private_json
        b = self.banc
        self.config = json.loads(json.dumps(b.config))
        self.matters = Path(b.config['matters_file']).read_text(encoding='utf-8')
        b.config['nextcloud'] = {'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']}
        b.config['ollama'] = dict(b.config['ollama'], url=self.url_ia, model='qwen3:8b')
        b.config['model_routing'] = {'fast_model': 'qwen3:8b', 'complex_model': 'qwen3:8b', 'control_model': 'qwen3:8b'}
        private_json(b.config_path, b.config)
        private_json(Path(b.config['matters_file']), [])
        self._vu().unlink(missing_ok=True)
        from agent import premier56121
        premier56121._SONDE_IA.clear()
        return self

    def _vu(self):
        return Path(self.banc.config['state_dir']) / 'premier56121' / 'vu.json'

    def ia(self, url):
        from agent.common import private_json
        from agent import premier56121
        self.banc.config['ollama'] = dict(self.banc.config['ollama'], url=url)
        private_json(self.banc.config_path, self.banc.config)
        premier56121._SONDE_IA.clear()

    def __exit__(self, *exc):
        from agent.common import private_json
        cfg = json.loads(Path(self.banc.config_path).read_text(encoding='utf-8'))
        self.banc.config.clear()
        self.banc.config.update(self.config)
        self.banc.config['config_revision567'] = cfg.get('config_revision567', self.config.get('config_revision567', 0))
        private_json(self.banc.config_path, self.banc.config)
        Path(self.banc.config['matters_file']).write_text(self.matters, encoding='utf-8')
        from agent import premier56121
        premier56121._SONDE_IA.clear()


def _docx(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read('word/document.xml').decode('utf-8')


def _attendre_fin(p, f, delai=30000):
    p.wait_for_function("() => ['termine', 'echec'].indexOf(document.querySelector('[data-pl121]').getAttribute('data-pl121-etat')) >= 0",
                        timeout=delai * f)
    verifier(p.get_attribute('[data-pl121]', 'data-pl121-etat') == 'termine', 'le travail fictif a échoué : %s' % p.inner_text('[data-pl121-statut]'))


def _sans_defilement(p, lieu):
    largeur = p.evaluate('() => document.documentElement.scrollWidth - document.documentElement.clientWidth')
    verifier(largeur <= 1, '%s : défilement horizontal de %d px' % (lieu, largeur))


def p121n_premier(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_moteur56118 import FauxOllama

    class Ollama(FauxOllama):
        def get(self, h):
            if h.path == '/api/tags':
                return h._json({'models': [{'name': m, 'size': 1} for m in self.modeles]})
            return super().get(h)
    faux = Ollama(modeles=('qwen3:8b',), repondre=lambda corps: LETTRE)
    f = _facteur()
    try:
        with _Neuf(banc, faux.url) as neuf:
            p = s.page
            p.set_viewport_size({'width': 1440, 'height': 1000})
            p.emulate_media(color_scheme='light')
            s.connecter()
            # ---------------------------------------------------------------- 1. l'accueil d'un cabinet neuf mène au premier écran
            debut = time.monotonic()
            s.aller('/')
            verifier(p.url.split('?')[0].endswith('/premiers-pas'), 'l’accueil d’un cabinet neuf ne mène pas au premier écran : %s' % p.url.replace(banc.origine, ''))
            verifier(p.locator('.pl121-carte').count() == 3, 'trois cartes attendues')
            for titre in ('Essayer sur un dossier fictif', 'Ouvrir un dossier', 'Configurer'):
                verifier(p.locator('.pl121-carte h2', has_text=titre).count() == 1, 'carte « %s » absente' % titre)
            verifier(p.locator('label[for=pl121-consigne]').inner_text().strip() == 'Confiez un travail', 'champ « Confiez un travail » absent')
            p.wait_for_selector('[data-pl121-poste]:not([hidden])', timeout=10000 * f)
            visible = p.inner_text('#pl121').lower()
            for mot in TECHNIQUES:
                verifier(mot not in visible, 'mot technique visible sur le premier écran : %s' % mot)
            verifier('Votre IA est prête sur ce poste' in p.inner_text('[data-pl121-poste]'), 'IA du poste non reconnue : %r' % p.inner_text('[data-pl121-poste]'))
            s.capture(Path(banc.sortie) / 'P121n-premier.png')
            s.propre('premier écran')

            # ---------------------------------------------------------------- 2. travail confié → brouillon → Word (chronométré)
            p.click('[data-pl121-fictif]')
            p.wait_for_selector('[data-pl121-travail]:not([hidden])', timeout=5000 * f)
            p.wait_for_function("() => document.querySelector('[data-pl121-etape=\"courriel\"]').getAttribute('data-etat') !== 'a_faire'", timeout=5000 * f)
            _attendre_fin(p, f)
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-mode') == 'reel', 'le brouillon n’a pas été rédigé par l’IA')
            etats = p.evaluate("() => [...document.querySelectorAll('[data-pl121-etape]')].map(li => li.getAttribute('data-etat'))")
            verifier(etats == ['fait'] * 5, 'étapes : %r' % etats)
            verifier('Rédigé par votre IA, sur ce poste' in p.inner_text('[data-pl121-origine]'), 'origine : %r' % p.inner_text('[data-pl121-origine]'))
            verifier(p.input_value('[data-pl121-texte]').startswith('Objet : proposition amiable'), 'brouillon absent du champ de relecture')
            verifier('pièces citées : n° 1, 2, 4' in p.inner_text('[data-pl121-etape="controle"]'), 'contrôle des pièces citées absent')
            verifier(p.evaluate("() => document.activeElement && document.activeElement.hasAttribute('data-pl121-titre-resultat')"),
                     'le résultat n’est pas mis en avant (focus)')
            demande = json.dumps(faux.requetes_chat()[-1]['messages'], ensure_ascii=False)
            verifier('40 000 €' in demande and 'Procès-verbal de réception' in demande, 'le courriel et les pièces fictifs ne sont pas partis vers l’IA locale')
            with p.expect_download(timeout=15000 * f) as tele:
                p.click('[data-pl121-telecharger]')
            brut = Path(tele.value.path()).read_bytes()
            duree = time.monotonic() - debut
            verifier('40 000 €' in _docx(brut) and 'dossier fictif DOS-001' in _docx(brut), 'le Word téléchargé ne contient pas le brouillon')
            print('P121n : premier écran → dossier fictif → document Word en %.1f s (faux modèle local du banc ; cible < 600 s hors téléchargement)'
                  % duree, flush=True)
            verifier(duree < 600, 'premier document en %.0f s (10 minutes au plus)' % duree)
            s.capture(Path(banc.sortie) / 'P121n-brouillon.png')
            s.propre('brouillon rédigé')

            # ---------------------------------------------------------------- 3. corriger, valider, « Et pour votre cabinet ? »
            p.fill('[data-pl121-texte]', 'Monsieur,\n\nTexte corrigé par Me DURAND pour le dossier fictif.')
            with p.expect_response(lambda r: r.url.endswith('/m56121/premier/corriger')) as rep:
                p.click('[data-pl121-corriger]')
            verifier(rep.value.ok, 'correction refusée')
            with p.expect_download(timeout=15000 * f) as tele:
                p.click('[data-pl121-telecharger]')
            verifier('Texte corrigé par Me DURAND' in _docx(Path(tele.value.path()).read_bytes()), 'le Word ne suit pas la correction')
            p.click('[data-pl121-valider]')
            p.wait_for_function("() => document.querySelector('[data-pl121]').getAttribute('data-pl121-valide') === '1'", timeout=5000 * f)
            verifier(p.is_visible('[data-pl121-fin]'), '« Et pour votre cabinet ? » absent')
            reglages = p.locator('.pl121-reglage')
            verifier(reglages.count() == 7, 'sept réglages attendus (dont « Droit applicable », lot QA), %d' % reglages.count())
            for libelle in ('Votre activité', 'Votre barème d’honoraires', 'Votre agenda', 'Votre messagerie', 'DocuSeal', 'Vos modèles Word'):
                verifier(p.locator('.pl121-reglage', has_text=libelle).count() == 1, 'réglage « %s » absent' % libelle)
            s.capture(Path(banc.sortie) / 'P121n-fin.png')
            s.propre('fin du travail fictif')

            # ---------------------------------------------------------------- 4. IA injoignable : exemple préparé, présenté comme tel
            neuf.ia('http://127.0.0.1:%d' % _port_ferme())
            n_chat = len(faux.requetes_chat())
            s.aller('/premiers-pas')
            p.wait_for_selector('[data-pl121-poste]:not([hidden])', timeout=10000 * f)
            p.fill('#pl121-consigne', 'Ton rassurant')
            p.click('.pl121-confier button[type=submit]')
            _attendre_fin(p, f)
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-mode') == 'simule', 'mode attendu : exemple préparé')
            verifier(p.inner_text('[data-pl121-origine]').strip() == 'Exemple préparé à l’avance : aucune IA n’a rédigé ce texte',
                     'exemple non présenté comme tel : %r' % p.inner_text('[data-pl121-origine]'))
            verifier(p.is_visible('[data-pl121-simule]'), 'explication de la démonstration simulée absente')
            verifier(len(faux.requetes_chat()) == n_chat, 'le faux modèle a été appelé alors qu’il était injoignable')
            s.propre('exemple préparé')

            # ---------------------------------------------------------------- 5. 390 px, sombre
            p.set_viewport_size({'width': 390, 'height': 844})
            p.wait_for_timeout(200)
            _sans_defilement(p, '390 px')
            s.capture(Path(banc.sortie) / 'P121n-390.png')
            p.set_viewport_size({'width': 1440, 'height': 1000})
            p.emulate_media(color_scheme='dark')
            s.aller('/premiers-pas')
            s.capture(Path(banc.sortie) / 'P121n-sombre.png')
            p.emulate_media(color_scheme='light')
            s.propre('390 px et sombre')

            # ---------------------------------------------------------------- 6. ouvrir un dossier : dossier de travail créé d'office
            with p.expect_navigation(timeout=15000 * f):
                p.click('[data-pl121-dossier]')
            attendre = _nav().attendre_calme
            attendre(p)
            verifier('/dossiers' in p.url, '« Ouvrir un dossier » ne mène pas aux dossiers : %s' % p.url.replace(banc.origine, ''))
            cfg = json.loads(Path(banc.config_path).read_text(encoding='utf-8'))
            local = Path(str((cfg.get('nextcloud') or {}).get('local_path') or ''))
            verifier(local.is_dir() and (local / 'Dossiers').is_dir(), 'dossier de travail local non créé : %r' % str(local))
            verifier(str(local).startswith(str(Path(banc.config['state_dir']).parent)), 'dossier créé hors des données du banc')
            s.propre('dossier de travail créé')
            s.aller('/')
            verifier(not p.url.split('?')[0].endswith('/premiers-pas'), 'le premier écran revient alors que le cabinet est configuré')
    finally:
        faux.arreter()


def p121n2_faible(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from unittest.mock import patch
    from faux_ollama56108 import FausseSonde
    from agent import premier56121
    f = _facteur()
    appels = []

    def externe(config, pid, messages, acteur):   # fournisseur simulé dans le processus du banc : aucune sortie réseau
        appels.append(pid)
        return LETTRE
    rustines = [patch.object(premier56121, 'SONDE', FausseSonde(plateforme='windows', ram=4.0, coeurs=2, disque=40.0)),
                patch('agent.redaction56121.fournisseurs_externes', return_value=[('mistral', 'mistral · modèle fictif')]),
                patch.object(premier56121, '_rediger_externe', side_effect=externe)]
    for r in rustines:
        r.start()
    try:
        with _Neuf(banc, 'http://127.0.0.1:%d' % _port_ferme()):
            p = s.page
            p.set_viewport_size({'width': 1440, 'height': 1000})
            p.emulate_media(color_scheme='light')
            s.connecter()
            s.aller('/premiers-pas')
            p.wait_for_selector('[data-pl121-faible]', timeout=10000 * f)
            verifier(p.inner_text('[data-pl121-faible]').strip() == 'Cette machine ne peut pas faire tourner l’IA locale de façon utile.',
                     'message du poste trop faible : %r' % p.inner_text('[data-pl121-faible]'))
            verifier(p.locator('[data-pl121-option]').count() == 2, 'deux choix attendus')
            lien = p.get_attribute('[data-pl121-option="cabinet"] a', 'href') or ''
            verifier('/parametres?rubrique=ia' in lien, 'choix « IA du cabinet » sans lien vers le réglage existant : %r' % lien)
            verifier('pseudonymisés' in p.inner_text('[data-pl121-option="fournisseur"]'), 'pseudonymisation non annoncée')
            verifier(not p.locator('[data-pl121-installer]').count(), 'installation proposée sur un poste trop faible')
            s.capture(Path(banc.sortie) / 'P121n2-faible.png')
            s.propre('poste trop faible')
            # sans choix : aucune bascule, exemple préparé
            p.click('[data-pl121-fictif]')
            _attendre_fin(p, f)
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-mode') == 'simule' and not appels, 'bascule silencieuse vers le fournisseur')
            # consentement exigé
            p.click('[data-pl121-enregistrer-choix]')
            p.wait_for_function("() => document.querySelector('[data-pl121-statut]').classList.contains('pl121-erreur')", timeout=5000 * f)
            verifier('Cochez la case' in p.inner_text('[data-pl121-statut]'), 'consentement non exigé : %r' % p.inner_text('[data-pl121-statut]'))
            s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # refus VOULU (consentement absent, message lisible) : la console le note
            p.check('[data-pl121-consentement]')
            p.click('[data-pl121-enregistrer-choix]')
            p.wait_for_function("() => /Choix enregistré/.test(document.querySelector('[data-pl121-statut]').textContent)", timeout=5000 * f)
            p.wait_for_selector('.pl121-pret', timeout=5000 * f)
            p.click('[data-pl121-fictif]')
            _attendre_fin(p, f)
            verifier(appels == ['mistral'], 'le fournisseur choisi n’a pas rédigé : %r' % appels)
            verifier('Rédigé par le fournisseur que vous avez choisi (mistral), textes pseudonymisés' in p.inner_text('[data-pl121-origine]'),
                     'le travail ne dit pas où il est parti : %r' % p.inner_text('[data-pl121-origine]'))
            s.propre('fournisseur choisi')
    finally:
        for r in rustines:
            r.stop()
        with banc.desk() as d:
            d.db.execute('DELETE FROM settings WHERE key=?', (premier56121.CLE_CHOIX,))
            d.db.commit()


PARCOURS = (('P121n', 'Premier lancement : premier écran (« Confiez un travail », trois cartes, aucun mot technique), dossier fictif « en vrai » '
                      'chronométré jusqu’au Word, corriger, valider, « Et pour votre cabinet ? », exemple préparé si l’IA ne répond pas, dossier de '
                      'travail créé d’office, 390 px, sombre', p121n_premier),
            ('P121n2', 'Premier lancement sur un poste trop faible : message clair, IA du cabinet ou fournisseur nommé (consentement), aucune '
                       'bascule silencieuse', p121n2_faible))

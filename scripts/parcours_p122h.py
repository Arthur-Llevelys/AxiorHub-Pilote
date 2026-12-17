"""5.6.122 (lot « Ma voix ») : parcours P122h du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

P122h — Paramètres › Voix › « Ma voix (voix clonée) » :
- faux serveur Chatterbox dans le processus du banc (``FauxChatterbox`` de ``tests/test_v56122_ma_voix.py``, 127.0.0.1, port libre), réglage
  ``speech568.ma_voix_url`` pointé dessus ; micro simulé dans la page (son continu de l'oscillateur du navigateur à la place de
  ``getUserMedia`` : aucun vrai micro, aucune parole) ;
- 1920 × 1080 : section, accord affiché, « Commencer l'enregistrement » désactivé tant que la case d'accord n'est pas cochée, aucun champ
  de fichier (seule la voix enregistrée ici est acceptée) ;
- enregistrement de 3 s → refusé (« trop court »), « Enregistrer ma voix » caché ; enregistrement de 11 s → réussi, réécoute proposée ;
  « Enregistrer ma voix » → extrait gardé sur le poste ET déposé sur le faux Chatterbox (WAV mono 24 000 Hz) ;
- après rechargement : résumé « Sur le serveur Chatterbox », case « Utiliser ma voix » cochée puis décochée, « Tester ma voix » (synthèse
  demandée au faux serveur avec la voix déposée), « Vérifier le serveur » ;
- « Supprimer ma voix » (confirmation acceptée) : voix effacée du faux serveur, retour à l'état initial ;
- 390 × 844 : sans défilement horizontal ; aucune erreur JavaScript ni CSP, aucune requête hors du banc.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'

# Micro simulé : un son continu d'amplitude moyenne (ni saturé ni trop faible) ; la piste s'arrête comme une vraie.
FAUX_MICRO = """(() => {
  const md = navigator.mediaDevices || (navigator.mediaDevices = {});
  window.__p122hmicro = 0;
  md.getUserMedia = async () => {
    const ctx = new AudioContext(), osc = ctx.createOscillator(), gain = ctx.createGain(), dest = ctx.createMediaStreamDestination();
    osc.frequency.value = 220; gain.gain.value = 0.3; osc.connect(gain); gain.connect(dest); osc.start();
    window.__p122hmicro += 1;
    return dest.stream;
  };
})();"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _delai(ms):
    try:
        from parcours_delai import facteur
        return int(ms * facteur())
    except Exception:   # noqa: BLE001
        return ms


def _ouvrir(p):
    """La rubrique de Paramètres est repliée : on l'ouvre comme l'avocat (clic sur son titre)."""
    pli = p.locator('details:has([data-v122-ma-voix])')
    verifier(pli.count() == 1, 'pli de « Ma voix » absent de Paramètres › Voix')
    if pli.get_attribute('open') is None:
        pli.locator(':scope > summary').click()
    p.wait_for_function("() => document.querySelector('details:has([data-v122-ma-voix])').open", timeout=_delai(5000))


def _enregistrer(p, zone, secondes):
    zone.locator('[data-v122-commencer]').click()
    p.wait_for_function("() => !document.querySelector('[data-v122-arreter]').disabled", timeout=_delai(10000))
    p.wait_for_timeout(int(secondes * 1000))
    zone.locator('[data-v122-arreter]').click()
    p.wait_for_function("() => !document.querySelector('[data-v122-reecouter]').hidden", timeout=_delai(20000))
    return zone.locator('[data-v122-etat]').inner_text()


def p122h_ma_voix(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_v56122_ma_voix import FauxChatterbox
    from agent.common import private_json
    faux = FauxChatterbox()
    try:
        banc.config.setdefault('speech568', {})['ma_voix_url'] = faux.url
        private_json(banc.config_path, banc.config)
        p = s.page
        s.context.add_init_script(FAUX_MICRO)
        p.on('dialog', lambda d: d.accept())   # « Supprimer ma voix ? » : confirmation acceptée par le parcours
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/parametres?rubrique=voix')
        zone = p.locator('[data-v122-ma-voix]')
        _ouvrir(p)
        verifier(zone.count() == 1, 'section « Ma voix » absente de Paramètres › Voix')
        texte = ' '.join(zone.text_content().split())   # texte brut : la mise en forme (majuscules du titre) ne compte pas
        for t in ('Ma voix (voix clonée)', 'Accord', 'Installer Chatterbox sur ce poste', 'Installer autrement'):   # 5.6.123 : installation par boutons
            verifier(t in texte, 'absent de « Ma voix » : %s' % t)
        verifier(zone.locator('input[type=file]').count() == 0, '« Ma voix » ne doit proposer aucun fichier à déposer')
        commencer = zone.locator('[data-v122-commencer]')
        verifier(commencer.is_disabled(), '« Commencer l’enregistrement » actif sans accord')
        zone.locator('[data-v122-accord]').check()
        verifier(commencer.is_enabled(), '« Commencer l’enregistrement » reste inactif après l’accord')
        s.propre('Ma voix : accord')

        # Trop court : refusé, rien à garder
        etat = _enregistrer(p, zone, 3)
        verifier('trop court' in etat, 'enregistrement de 3 s non refusé : %s' % etat)
        verifier(zone.locator('[data-v122-garder]').is_hidden(), '« Enregistrer ma voix » proposé pour un extrait trop court')

        # Assez long : réussi, déposé
        etat = _enregistrer(p, zone, 11)
        verifier('Enregistrement réussi' in etat, 'enregistrement de 11 s refusé : %s' % etat)
        garder = zone.locator('[data-v122-garder]')
        verifier(garder.is_visible() and garder.is_enabled(), '« Enregistrer ma voix » absent après un enregistrement réussi')
        verifier(p.evaluate('window.__p122hmicro') == 2, 'micro demandé %s fois au lieu de 2' % p.evaluate('window.__p122hmicro'))
        with p.expect_navigation(timeout=_delai(30000)):
            garder.click()
        p.wait_for_selector('[data-v122-ma-voix] .v122-resume', state='attached', timeout=_delai(15000))
        _ouvrir(p)
        verifier(len(faux.voix) == 1, 'voix non déposée sur le faux Chatterbox : %s' % list(faux.voix))
        depot = next(iter(faux.voix.values()))
        wav = depot['octets']
        verifier(wav[:4] == b'RIFF' and wav[8:12] == b'WAVE', 'extrait déposé qui n’est pas un WAV')
        verifier(int.from_bytes(wav[22:24], 'little') == 1 and int.from_bytes(wav[24:28], 'little') == 24000,
                 'extrait déposé qui n’est pas mono 24 000 Hz')
        resume = zone.locator('.v122-resume').inner_text()
        verifier('Sur le serveur Chatterbox' in resume, 'résumé sans « Sur le serveur Chatterbox » : %s' % resume)
        s.propre('Ma voix : enregistrée')

        # Utiliser, tester, vérifier
        activer = zone.locator('[data-v122-activer]')
        verifier(activer.is_enabled(), 'case « Utiliser ma voix » inactive alors que la voix est sur le serveur')
        activer.check()
        p.wait_for_function("() => !document.querySelector('[data-v122-activer]').disabled && document.querySelector('[data-v122-statut]').textContent",
                            timeout=_delai(10000))
        verifier(activer.is_checked(), '« Utiliser ma voix » non gardée')
        avant = len([1 for m, c, _, _ in faux.requetes if c == '/v1/audio/speech'])
        zone.locator('[data-v122-tester]').click()
        p.wait_for_function("() => /Voici votre voix|Essai impossible/.test(document.querySelector('[data-v122-statut]').textContent)",
                            timeout=_delai(20000))
        statut = zone.locator('[data-v122-statut]').inner_text()
        apres = len([1 for m, c, _, _ in faux.requetes if c == '/v1/audio/speech'])
        verifier(apres == avant + 1, 'aucune synthèse demandée au faux Chatterbox par « Tester ma voix »')
        verifier('Essai impossible' not in statut, '« Tester ma voix » : %s' % statut)
        activer.uncheck()
        p.wait_for_function("() => !document.querySelector('[data-v122-activer]').disabled", timeout=_delai(10000))
        zone.locator('details.v94-guide summary').click()
        zone.locator('[data-v122-verifier]').click()
        p.wait_for_function("() => /Le serveur Chatterbox r/.test(document.querySelector('[data-v122-statut]').textContent)", timeout=_delai(10000))
        s.propre('Ma voix : essai')

        # Supprimer
        zone.locator('[data-v122-supprimer]').first.click()
        p.wait_for_function("() => /supprim|effac/i.test(document.querySelector('[data-v122-statut]').textContent)", timeout=_delai(15000))
        p.wait_for_selector('[data-v122-ma-voix]:not(:has(.v122-resume))', state='attached', timeout=_delai(15000))
        _ouvrir(p)
        verifier(faux.voix == {}, 'voix restée sur le faux Chatterbox après suppression : %s' % list(faux.voix))
        verifier(p.locator('[data-v122-ma-voix] [data-v122-commencer]').is_disabled(), 'retour à l’état initial : accord non redemandé')
        s.propre('Ma voix : supprimée')

        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=voix')
        p.wait_for_timeout(_delai(300))
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px : Paramètres › Voix avec « Ma voix »')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P122h')
    finally:
        faux.arreter()


PARCOURS = (('P122h', 'Ma voix : accord, faux micro, extrait trop court refusé, extrait gardé et déposé sur un faux Chatterbox local, '
             'utiliser, tester, supprimer (confirmation), 390 px', p122h_ma_voix),)

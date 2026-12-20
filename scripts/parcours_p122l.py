"""5.6.122 (lot US) : parcours P122l du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun script réel).

Paramètres › IA › Moteur local compatible OpenAI :
1. section « Unsloth Studio, moteur local par défaut » : cabinet de banc déjà sur Ollama → Ollama gardé, proposition de passer à Unsloth ;
   llama-server rangé dans « Autre moteur : llama-server (avancé) » ;
2. « Préparer l'installation » : le script (fictif, servi en mémoire) est téléchargé, son empreinte SHA-256 s'affiche avec le modèle,
   l'espace requis et les outils coupés ; « Installer Unsloth Studio » apparaît ; rien n'est lancé ;
3. « Moteur local par défaut » : Unsloth Studio choisi puis enregistré ;
4. 390 px sans défilement horizontal ; thème sombre ; captures.
"""
import hashlib
from pathlib import Path
from unittest.mock import patch

import parcours_delai

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
SCRIPT = b'# script fictif du banc : jamais lance\nexit 0\n'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _delai(ms):
    return int(ms * parcours_delai.facteur())


def _section(p):
    p.evaluate("(() => { const s = document.getElementById('unsloth56122'); const d = s && s.closest('details'); if (d) d.open = true; })()")
    p.wait_for_selector('#unsloth56122', state='visible', timeout=_delai(5000))
    p.locator('#unsloth56122').scroll_into_view_if_needed()
    return p.locator('#unsloth56122')


def p122l_unsloth(banc, s):
    from agent import moteur56118, unsloth_poste56122 as U
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    lances = []
    rustines = [patch.object(U, 'OUVRIR', lambda url: SCRIPT), patch.object(U, 'EXECUTER', lambda *a, **k: lances.append(a) or (1, '')),
                patch.object(U, 'sortie_permise', lambda desk: (True, '')), patch('agent.installation_moteur56118.plateforme', lambda c=None: 'windows-x64'),
                patch.object(moteur56118, '_memoire_machine', return_value=('moyenne', 16.0, {})),
                patch('agent.installation_moteur56118.carte_graphique', lambda c=None: ('autre', 'carte simulée', 8.0))]   # 5.6.127 : indépendant de la machine
    for r in rustines:
        r.start()
    try:
        s.connecter()
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.aller('/parametres?rubrique=ia')
        sec = _section(p)
        texte = sec.inner_text()
        for attendu in ('Unsloth Studio, moteur local par défaut', 'Installer l’IA locale', 'Installation détaillée'):   # 5.6.127 : un bouton
            verifier(attendu in texte, 'section Unsloth : « %s » absent : %r' % (attendu, texte[:600]))
        verifier('Préparer l’installation' not in texte, 'installation détaillée dépliée d’office')
        sec.locator('details.us122-detail > summary').click()            # le détail reste à portée : script, empreinte, choix du moteur
        texte = sec.inner_text()
        for attendu in ('Préparer l’installation', 'Moteur local par défaut'):
            verifier(attendu in texte, 'installation détaillée : « %s » absent : %r' % (attendu, texte[:600]))
        verifier(p.locator('details.m122-autre-moteur').count() == 1, 'llama-server non rangé dans « Autre moteur »')
        s.capture(sortie / 'P122l-section-1440.png')
        s.propre('Unsloth Studio, moteur local par défaut')

        with p.expect_response(lambda r: '/m56122/unsloth/preparer' in r.url, timeout=_delai(15000)) as rep:
            sec.locator('form[data-api="m56122/unsloth/preparer"] button').click()
        verifier(rep.value.ok, 'préparation refusée : %s' % rep.value.text()[:300])
        p.wait_for_selector('#unsloth56122 [data-us122-recap]', state='attached', timeout=_delai(10000))   # la page se recharge
        texte = _section(p).inner_text()
        empreinte = hashlib.sha256(SCRIPT).hexdigest()
        for attendu in (empreinte, 'https://unsloth.ai/install.ps1', 'Qwen', 'coupés (recherche web et exécution de code)', 'Installer Unsloth Studio',
                        'ne peut pas vérifier un à un'):
            verifier(attendu in texte, 'récapitulatif : « %s » absent : %r' % (attendu, texte[:900]))
        verifier(lances == [], 'un script a été lancé avant « Installer »')
        s.capture(sortie / 'P122l-recapitulatif-1440.png')
        s.propre('Récapitulatif : script officiel et empreinte')

        sec = _section(p)
        sec.locator('form.us122-choix select[name="choix"]').select_option('unsloth')
        with p.expect_response(lambda r: '/m56122/unsloth/choisir' in r.url, timeout=_delai(15000)) as rep:
            sec.locator('form.us122-choix button').click()
        verifier(rep.value.ok, 'choix refusé : %s' % rep.value.text()[:300])
        p.wait_for_function("() => (document.querySelector('#unsloth56122') || {}).textContent.includes('Moteur local proposé par défaut sur ce poste')",
                            timeout=_delai(10000))
        with banc.desk() as d:
            verifier(U.moteur_par_defaut(d) == 'unsloth', 'choix « Unsloth Studio » non enregistré')
        s.propre('Choix du moteur par défaut')

        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (section Unsloth)')
        s.capture(sortie / 'P122l-390.png')
        p.emulate_media(color_scheme='dark')
        p.set_viewport_size({'width': 1440, 'height': 950})
        p.wait_for_timeout(200)
        s.capture(sortie / 'P122l-sombre.png')
        p.emulate_media(color_scheme='light')
        s.propre('Unsloth : 390 px et sombre')
    finally:
        for r in reversed(rustines):
            r.stop()


PARCOURS = (('P122l', 'Unsloth Studio, moteur local par défaut : Ollama gardé avec proposition ; « Préparer l’installation » (script et empreinte, '
             'rien de lancé) ; choix du moteur par défaut ; 390 px, sombre', p122l_unsloth),)

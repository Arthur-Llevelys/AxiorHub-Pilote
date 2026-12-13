"""5.6.120 (lot AV) : carte de l'avatar sur la page Aujourd'hui (``avatar_accueil56120``, ``v56120-avatar.js``, raccord de ``v568.js``).

Données fictives (comptes example.test, prénom Claire). Aucun appel réseau, aucun modèle (classe ``Cabinet`` de ``test_v5695_aujourdhui`` : tout appel
au modèle fait échouer). Le comportement dans un vrai navigateur (clic, phrase d'accueil, témoin, « + », 390 px, sombre, contraste) est vérifié par
le parcours P120a de ``scripts/parcours-navigateur.py`` ; la phrase d'accueil (seuils, fuseau, prénom) par ``tests/avatar56120.cjs`` (Node).
"""
import json
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

from test_v5696_accueil import AVOCATE, ROOT, STATIC, Base
from agent import accueil_web5696 as acc, assistant567, avatar_accueil56120 as av, avatars56117


def carte(html):
    m = re.search(r'<section class="f120-avatar".*?</section>', html, re.S)
    return m.group(0) if m else ''


def complet(desk, owner):
    """5.6.121 (lot UI) : présentation complète choisie par la personne (défaut : « Essentiel », où la carte de l'avatar est dans l'en-tête simple,
    ``test_v56121_aujourdhui``) ; les essais de la grille de l'en-tête complet (identité, avatar, météo) s'y placent."""
    from agent import aujourdhui56121
    desk.setting(aujourdhui56121.CLE + owner, 'complet')


class Rendu(Base):
    def test_carte_par_defaut_robot_a_cote_de_la_meteo(self):
        self.regler()
        complet(self.d, AVOCATE)
        html = self.page(AVOCATE, 'avocat')
        c = carte(html)
        self.assertTrue(c, 'carte de l’avatar absente')
        self.assertIn('data-cle="robot_01"', c)                                  # jamais choisi : le robot par défaut (5.6.117)
        self.assertIn('>Alix</span>', c)
        self.assertIn('src="/p/static/avatars117/robot-01-160.webp"', c)         # image visible sans attendre le script
        tete = re.search(r'<header class="c530-top a89-tete f96-tete([^"]*)">', html).group(1)
        self.assertEqual(tete, ' f120-tete')                                     # grille à trois zones (identité, avatar, météo)
        self.assertLess(html.index('data-f120-avatar="carte"'), html.index('id="f96-meteo"'))   # à gauche de la météo, dans l'ordre de lecture
        self.assertLess(html.index('class="f96-bandeau"'), html.index('data-f120-avatar'))
        self.assertEqual(html.count('<script defer src="/p/static/v56120-avatar.js"></script>'), 1)

    def test_temoin_arrete_et_textes_equivalents(self):
        c = carte(self.page(AVOCATE, 'avocat'))
        temoin = re.search(r'<p class="f120-av-temoin"[^>]*>.*?</p>', c, re.S).group(0)
        self.assertIn('data-etat="arrete"', temoin)
        self.assertIn('Micro coupé', temoin)                                     # texte, pas seulement la couleur de la diode
        self.assertIn('class="f120-av-barre"', temoin)                           # micro barré (forme, pas seulement couleur)
        self.assertIn('<span class="f120-av-diode" aria-hidden="true"></span>', temoin)
        for cle, texte in (('temoin_coupe', 'Micro coupé'), ('temoin_ecoute', 'À l’écoute'), ('bonjour', 'Bonjour'), ('bonsoir', 'Bonsoir'),
                           ('question', 'sur quel dossier ou quelle question voulez-vous travailler ?')):
            self.assertIn('<span hidden data-f120-phrase="%s">%s</span>' % (cle, texte), c)   # traduits avec la page, lus par le script
        self.assertIn('Cliquez sur l’avatar pour lui parler.', c)

    def test_accessibilite_bouton_clavier_et_plus(self):
        c = carte(self.page(AVOCATE, 'avocat'))
        bouton = re.search(r'<button type="button" class="f120-av-bouton"[^>]*>', c).group(0)
        self.assertIn('aria-pressed="false"', bouton)                            # bouton natif : Entrée et Espace, focus visible
        self.assertIn('aria-describedby="f120-avatar-etat"', bouton)
        self.assertIn('id="f120-avatar-etat" role="status"', c)
        self.assertIn('<span class="sr-only">Parler à l’assistant (conversation vocale)</span>', c)
        self.assertIn('aria-labelledby="f120-avatar-nom"', c)
        self.assertIn('id="f120-avatar-nom"', c)
        plus = re.search(r'<button type="button" class="f120-av-plus"[^>]*>', c).group(0)
        self.assertIn('aria-label="Ouvrir la conversation vocale en fenêtre"', plus)
        self.assertIn('aria-controls="ws-ai-dock"', plus)
        self.assertIn('alt=""', c)                                                # image décorative : le bouton porte le libellé
        for svg in re.findall(r'<svg[^>]*>', c):
            self.assertIn('aria-hidden="true"', svg)
        self.assertNotIn('style=', c)
        self.assertNotRegex(c, r'\son[a-z]+=')
        self.assertNotIn('<script', c)

    def test_prenom_renomme_et_echappe(self):
        assistant567.save_profile(self.d, {'avatar': 'animation_02', 'avatar_prenom': {'cle': 'animation_02', 'prenom': "Zoé d'Arc"}}, AVOCATE)
        c = carte(self.page(AVOCATE, 'avocat'))
        self.assertIn('data-cle="animation_02"', c)
        self.assertIn('data-prenom="Zoé d&#x27;Arc"', c)
        self.assertIn('>Zoé d&#x27;Arc</span>', c)
        self.assertNotIn("Zoé d'Arc", c)

    def test_portrait_dessine_sans_image_serveur(self):
        assistant567.save_profile(self.d, {'avatar': 'portrait_a'}, AVOCATE)
        c = carte(self.page(AVOCATE, 'avocat'))
        self.assertIn('data-cle="portrait_a"', c)
        self.assertIn('>Inès</span>', c)
        self.assertNotIn('<img', c)                                               # dessiné par v5696-avatar.js

    def test_mon_image_du_compte_seulement(self):
        import base64
        import struct
        import zlib

        def morceau(nom, donnees):
            return struct.pack('>I', len(donnees)) + nom + donnees + struct.pack('>I', zlib.crc32(nom + donnees) & 0xFFFFFFFF)
        cote = 64      # PNG fictif fabriqué ici (dégradé), aucune photographie
        lignes = b''.join(b'\x00' + b''.join(bytes((40 + x, 90 + y, 160)) for x in range(cote)) for y in range(cote))
        png = b'\x89PNG\r\n\x1a\n' + morceau(b'IHDR', struct.pack('>IIBBBBB', cote, cote, 8, 2, 0, 0, 0)) + morceau(b'IDAT', zlib.compress(lignes)) + morceau(b'IEND', b'')
        avatars56117.deposer(self.d, AVOCATE, 0, base64.b64encode(png).decode())
        assistant567.save_profile(self.d, {'avatar': 'mon_image'}, AVOCATE)
        c = carte(self.page(AVOCATE, 'avocat'))
        self.assertIn('data-cle="mon_image"', c)
        self.assertRegex(c, r'data-version="[1-9]\d*"')
        self.assertIn('>Assistant</span>', c)
        self.assertNotIn('<img', c)                                               # l'image du compte n'est servie qu'à lui, par le script
        self.assertIn('data-cle="robot_01"', carte(self.page('camille@example.test', 'avocat')))   # un autre compte : jamais cette image

    def test_aucun_avatar_carte_discrete_choisir(self):
        assistant567.save_profile(self.d, {'avatar': 'aucun'}, AVOCATE)
        complet(self.d, AVOCATE)
        html = self.page(AVOCATE, 'avocat')
        self.assertEqual(carte(html), '')
        off = re.search(r'<div class="f120-avatar f120-avatar-off" data-f120-avatar="choisir">.*?</div>', html, re.S).group(0)
        self.assertIn('href="/p/parametres?rubrique=voix#v94-voix"', off)
        self.assertIn('>Choisir un avatar</a>', off)
        self.assertNotIn('v56120-avatar.js', html)                               # rien à piloter : aucun script
        self.assertIn('f96-tete f120-tete', html)

    def test_sans_meteo_grille_a_deux_zones(self):
        complet(self.d, AVOCATE)
        html = self.page(AVOCATE, 'avocat')                                       # météo non réglée : pas de carte météo pour un avocat
        self.assertNotIn('id="f96-meteo"', html)
        self.assertIn('class="c530-top a89-tete f96-tete f120-tete f120-sans-meteo"', html)

    def test_une_erreur_retire_la_carte_jamais_la_page(self):
        self.regler()
        with patch.object(av, 'carte_html', side_effect=RuntimeError('panne simulée')), self.assertLogs('agent.accueil5689', 'ERROR'):
            html = self.page(AVOCATE, 'avocat')
        self.assertNotIn('data-f120-avatar', html)
        self.assertIn('id="f96-meteo"', html)
        self.assertIn('class="c530-top a89-tete f96-tete">', html)


class Masquage(Base):
    def test_options_d_accueil_case_cochee_par_defaut(self):
        options = acc.options_html(self.d, AVOCATE)
        self.assertIn('<input type="checkbox" name="avatar_visible" checked> Afficher la carte de l’avatar</label>', options)

    def test_masquee_par_la_personne_rien_n_est_rendu(self):
        self.regler()
        out = self.appel('accueil/options', 'POST', {'avatar_visible': False})
        self.assertEqual(out['status'], '200 OK', out['body'])
        self.assertTrue(json.loads(out['body'])['avatar_accueil_masque'])
        self.assertTrue(assistant567.profile(self.d, AVOCATE)['avatar_accueil_masque'])
        html = self.page(AVOCATE, 'avocat')
        self.assertNotIn('data-f120-avatar', html)
        self.assertNotIn('v56120-avatar.js', html)
        self.assertIn('id="f96-meteo"', html)                                     # la météo reste
        self.assertIn('class="c530-top a89-tete f96-tete">', html)                # grille d'avant
        self.assertIn('<input type="checkbox" name="avatar_visible"> Afficher', acc.options_html(self.d, AVOCATE))
        self.assertIn('data-f120-avatar="carte"', self.page())                    # les autres comptes gardent la carte
        retour = self.appel('accueil/options', 'POST', {'avatar_visible': True})
        self.assertFalse(json.loads(retour['body'])['avatar_accueil_masque'])
        self.assertIn('data-f120-avatar="carte"', self.page(AVOCATE, 'avocat'))

    def test_preference_propre_au_compte(self):
        assistant567.save_profile(self.d, {'avatar_accueil_masque': True}, 'cabinet')
        self.assertFalse(assistant567.profile(self.d, AVOCATE)['avatar_accueil_masque'])   # jamais héritée du profil du cabinet
        assistant567.save_profile(self.d, {'tone': 'direct'}, AVOCATE)
        self.assertFalse(assistant567.profile(self.d, AVOCATE)['avatar_accueil_masque'])

    def test_refus_lisibles(self):
        mauvais = self.appel('accueil/options', 'POST', {'avatar_visible': 'non'})
        corps = json.loads(mauvais['body'])
        self.assertEqual((mauvais['status'], corps['error']), ('400 Bad Request', 'valeur_invalide'))
        self.assertTrue(corps['message'] and 'valeur_invalide' not in corps['message'])
        csrf = self.appel('accueil/options', 'POST', {'avatar_visible': False}, csrf='faux')
        self.assertEqual(csrf['status'], '403 Forbidden')
        self.assertFalse(assistant567.profile(self.d, AVOCATE)['avatar_accueil_masque'])
        with self.assertRaises(Exception):
            assistant567.save_profile(self.d, {'avatar_accueil_masque': 'oui'}, AVOCATE)


class Raccords(unittest.TestCase):
    def test_feuille_script_et_paquet(self):
        from agent import shell501, web440
        self.assertEqual(web440.STATIC.get('/static/v56120-avatar.js'), 'text/javascript')
        self.assertEqual(web440.STATIC.get('/static/v56120-avatar.css'), 'text/css')
        self.assertIn('v56120-avatar.css', shell501.BUNDLE)
        self.assertLess(shell501.BUNDLE.index('v56120-avatar.css'), shell501.BUNDLE.index('v56112.css'))   # avant les feuilles de fin, jamais après « Épuré »
        self.assertIn('/* ==== v56120-avatar.css ==== */', (STATIC / 'app520.css').read_text(encoding='utf-8'))

    def test_feuille_sans_couleur_ecrite_hors_replis_et_animations_coupees(self):
        css = re.sub(r'/\*.*?\*/', '', (STATIC / 'v56120-avatar.css').read_text(encoding='utf-8'), flags=re.S)
        declarations = ' '.join(re.findall(r'\{([^{}]*)\}', css))                 # valeurs seulement (pas les sélecteurs comme #c530)
        for couleur in re.findall(r'#[0-9a-fA-F]{3,6}\b', declarations):          # une couleur n'apparaît qu'en repli d'un jeton Carbon
            self.assertRegex(css, r'var\(--[a-z0-9-]+(?:, var\(--[a-z0-9-]+)?, %s\)' % re.escape(couleur))
        self.assertIn('prefers-reduced-motion: reduce', css)
        self.assertIn('@media (max-width: 48rem)', css)

    def test_conversation_vocale_pilotable_sans_fenetre(self):
        js = (STATIC / 'v568.js').read_text(encoding='utf-8')
        for cle in ('demarrer:', 'arreter:', 'ouvrir:', 'disponible:', "'axiorhub:voix-etat'", "mode.value='conversation'"):
            self.assertIn(cle, js)
        carte_js = (STATIC / 'v56120-avatar.js').read_text(encoding='utf-8')
        self.assertNotIn('getUserMedia', carte_js)                                # le micro n'est ouvert que par la conversation existante
        self.assertNotIn('fetch(', carte_js)                                      # aucune requête propre à la carte

    def test_phrase_d_accueil_node(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node absent')
        out = subprocess.run([node, str(ROOT / 'tests' / 'avatar56120.cjs')], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(json.loads(out.stdout), {'seuils': True, 'prenom_facultatif': True, 'fuseau_du_compte': True, 'fuseau_inconnu_sans_erreur': True})


class Catalogue(unittest.TestCase):
    def test_messages_et_reglage(self):
        self.assertTrue(av.REGLAGE.startswith('/parametres?rubrique=voix'))
        for cle in ('repos', 'coupe', 'ecoute', 'choisir', 'parler', 'ouvrir', 'masquer'):
            self.assertTrue(av.MESSAGES[cle].strip(), cle)
        self.assertEqual(set(avatars56117.IMAGES), {k for k in avatars56117.LIVRES if k not in ('portrait_a', 'portrait_b')})


if __name__ == '__main__':
    unittest.main()

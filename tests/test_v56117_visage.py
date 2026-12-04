"""5.6.117 (lot E) : visage animé des images livrées (repères, déformation, variantes déposées et leur contrôle de superposition).

Données fictives, aucun réseau. Les images de test sont fabriquées à partir des portraits livrés (décalage connu, bouche repeinte, autre
visage) ; Pillow sert seulement à les fabriquer dans les essais (il n'est pas une dépendance du serveur : le serveur lit les PNG en Python
pur). Ce que ces essais ne prouvent pas : la qualité visuelle de la déformation et le coût réel dans un navigateur (parcours P117ec sous
Edge, captures relues à l'œil).
"""
import base64
import io
import json
from pathlib import Path
import re
import unittest

from agent import avatars56117, voix5694, voix_web5694
from agent.common import Stop
import test_v5694_voix as socle

try:
    from PIL import Image, ImageChops, ImageDraw
except ImportError:   # pragma: no cover — fabrication des images de test seulement
    Image = None

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
REPERES = json.loads((STATIC / 'avatars117' / 'reperes.json').read_text(encoding='utf-8'))['reperes']


def png(image):
    tampon = io.BytesIO()
    image.save(tampon, 'PNG')
    return tampon.getvalue()


def portrait(nom):
    return Image.open(STATIC / 'avatars117' / (nom + '.webp')).convert('RGB')


class Reperes(unittest.TestCase):
    def test_repere_complet_et_dans_l_image_pour_chaque_portrait(self):
        self.assertEqual(sorted(REPERES), sorted(avatars56117.IMAGES.values()))
        dedans = lambda v: 0.0 < v < 1.0
        for nom, R in REPERES.items():
            if R['type'] == 'robot':
                x0, y0, x1, y1 = R['ecran']
                for boite in R['yeux'] + [R['bouche']]:
                    self.assertTrue(x0 < boite[0] < boite[2] < x1 and y0 < boite[1] < boite[3] < y1, nom)
                self.assertTrue(0 < R['trait'] < 0.05, nom)
                continue
            b = R['bouche']
            for p in (b['g'], b['d'], b['h'], b['b'], R['menton'], R['machoire']['g'], R['machoire']['d']):
                self.assertTrue(all(dedans(v) for v in p), nom)
            self.assertLess(b['g'][0], b['h'][0], nom)
            self.assertLess(b['h'][0], b['d'][0], nom)
            self.assertTrue(b['h'][1] < b['ligne'] < b['b'][1] < R['menton'][1], nom)
            self.assertTrue(R['machoire']['g'][0] < b['g'][0] and b['d'][0] < R['machoire']['d'][0], nom)
            self.assertEqual(len(R['yeux']), 2)
            self.assertEqual(len(R['sourcils']), 2)
            for Y, S in zip(R['yeux'], R['sourcils']):
                x0, y0, x1, y1 = Y['boite']
                self.assertTrue(dedans(x0) and x0 < x1 < 1 and dedans(y0) and y0 < y1 < 1, nom)
                self.assertTrue(y0 <= Y['paupiere'] <= y1, nom)
                self.assertTrue(S[0] < S[2] and S[1] < S[3] <= y0 + 0.002, nom)      # sourcil au-dessus de l'œil
                self.assertLess(y1, b['h'][1], nom)                                   # œil au-dessus de la bouche
            self.assertLess(R['yeux'][0]['boite'][2], R['yeux'][1]['boite'][0], nom)  # œil gauche à gauche de l'œil droit

    def test_reperes_servis_et_module_declare(self):
        from agent.web440 import STATIC as declares
        self.assertEqual(declares.get('/static/avatars117/reperes.json'), 'application/json')
        self.assertEqual(declares.get('/static/v56117-visage.js'), 'text/javascript')
        self.assertNotIn('/static/avatars117/../avatars56117_references.json', declares)


class Module(unittest.TestCase):
    def test_module_sans_bibliotheque_ni_adresse_externe(self):
        texte = (STATIC / 'v56117-visage.js').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'https?://|<img|innerHTML|outerHTML|insertAdjacentHTML|eval\(|new Function|import\(|XMLHttpRequest|WebSocket|getUserMedia', texte), [])
        for attendu in ("matchMedia('(prefers-reduced-motion: reduce)')", "if (reduit && reduit.matches) return null;",   # rien si moins d'animations
                        "canvas.offsetParent !== null && !document.hidden",                                                 # arrêt quand caché
                        "getContext('webgl'", "getContext('2d')", "requestAnimationFrame(pas)", "mesure()"):
            self.assertIn(attendu, texte)
        # seules requêtes : repères et variantes, sur le même serveur
        appels = sorted(re.findall(r'fetch\((.{0,90})', texte))
        self.assertEqual(len(appels), 3)                                  # repères, variantes du produit, variantes déposées
        self.assertTrue(appels[0].startswith("adresse('reperes.json')"), appels)
        self.assertTrue(appels[1].startswith("adresse('variantes.json')"), appels)
        self.assertTrue(appels[2].startswith("prefixe() + '/api440/m5689/voix/avatar/variantes?cle='"), appels)

    def test_avatar_charge_le_visage_seulement_pour_l_animation(self):
        entree = (STATIC / 'v5696-avatar.js').read_text(encoding='utf-8')
        self.assertIn("if (opts.anime && CATALOGUE[cle].image && !(reduit && reduit.matches))", entree)
        self.assertNotIn('fetch(', entree)
        volet = (STATIC / 'v568.js').read_text(encoding='utf-8')
        self.assertIn("portrait?.etat?.(lecture?'parole':processing?'reflexion':running?'ecoute':'repos')", volet)
        self.assertIn('anime:true', volet)


@unittest.skipIf(Image is None, 'Pillow absent : images de test non fabriquées')
class Superposition(unittest.TestCase):
    def ecarts(self, image, cle='portrait_03'):
        w, h, lignes = avatars56117.lire_png(png(image))
        return avatars56117.residu(cle, avatars56117.gris64(w, h, lignes))

    def test_lecteur_png_en_python_pur(self):
        base = portrait('portrait-03')
        for mode in ('RGB', 'RGBA'):
            w, h, lignes = avatars56117.lire_png(png(base.convert(mode)))
            self.assertEqual((w, h, len(lignes), len(lignes[0])), (512, 512, 512, 2048))
            self.assertEqual(tuple(lignes[100][400:404])[:3], base.getpixel((100, 100)))
        for mauvais in (b'', b'GIF89a' + b'\x00' * 20, b'<svg xmlns="http://www.w3.org/2000/svg"/>', png(base.convert('L')), png(base)[:200]):
            with self.assertRaises(Stop):
                avatars56117.lire_png(mauvais)

    def test_acceptee_refusee(self):
        base = portrait('portrait-03')
        bouche = base.copy()
        ImageDraw.Draw(bouche).ellipse([0.44 * 512, 0.43 * 512, 0.56 * 512, 0.49 * 512], fill=(40, 10, 10))   # bouche ouverte repeinte
        yeux = base.copy()
        for x0 in (0.38, 0.54):
            ImageDraw.Draw(yeux).rectangle([x0 * 512, 0.27 * 512, (x0 + 0.075) * 512, 0.30 * 512], fill=(120, 80, 60))   # yeux fermés repeints
        for image in (base, bouche, yeux):
            ecart = avatars56117.superposable('portrait_03', avatars56117.gris64(*avatars56117.lire_png(png(image))))
            self.assertLess(ecart, 3)
        decale = ImageChops.offset(bouche, 10, -6)                                           # décalage connu, non recalé
        e0, meilleur = self.ecarts(decale)
        self.assertGreater(e0 - meilleur, 1.5)
        echelle = bouche.resize((540, 540)).crop((14, 14, 526, 526))                         # échelle 1,055
        for image in (decale, echelle, portrait('portrait-05'), portrait('robot-01')):
            with self.assertRaises(Stop) as ctx:
                avatars56117.superposable('portrait_03', avatars56117.gris64(*avatars56117.lire_png(png(image))))
            self.assertEqual(str(ctx.exception), 'variante_non_superposable')
        recale = ImageChops.offset(decale, -10, 6)                                           # le même, recalé (ce que fait la page)
        self.assertLess(self.ecarts(recale)[0], 4)
        robot = portrait('robot-02')
        ImageDraw.Draw(robot).rectangle([0.45 * 512, 0.44 * 512, 0.55 * 512, 0.48 * 512], fill=(240, 235, 220))   # écran modifié seulement
        self.assertLess(self.ecarts(robot, 'robot_02')[0], 3)


@unittest.skipIf(Image is None, 'Pillow absent : images de test non fabriquées')
class Routes(socle.Bureau):
    AUTH = {'origin': 'https://cabinet.example.test', 'csrf': 'jeton-fictif'}

    def appel(self, route, methode='POST', corps=None, role='administrateur', args=None):
        donnees = json.dumps(corps or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': 'admin@example.test', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': self.AUTH['origin'], 'HTTP_X_CSRF_TOKEN': 'jeton-fictif',
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(donnees)), 'wsgi.input': io.BytesIO(donnees)}
        return voix_web5694.api(env, self.desk, self.AUTH, '/p', 'm5689/' + route, args or {}, methode)

    def test_depot_lecture_retrait_et_droits(self):
        bouche = portrait('portrait-03')
        ImageDraw.Draw(bouche).ellipse([0.44 * 512, 0.43 * 512, 0.56 * 512, 0.49 * 512], fill=(40, 10, 10))
        donnees = base64.b64encode(png(bouche)).decode()
        corps = {'cle': 'cle-variante-01', 'avatar': 'portrait_03', 'nom': 'bouche_ouverte', 'version': 0, 'donnees': donnees,
                 'recalage': {'dx': 0, 'dy': 0, 'echelle': 1, 'residu': 1.2}}
        r = self.appel('voix/avatar/variante', corps=corps, role='avocat')
        self.assertTrue(r['status'].startswith('403'), r['status'])
        r = self.appel('voix/avatar/variante', corps=corps)
        self.assertTrue(r['status'].startswith('200'), r['body'])
        out = json.loads(r['body'])
        self.assertEqual((out['version'], list(out['variantes'])), (1, ['bouche_ouverte']))
        self.assertEqual(self.appel('voix/avatar/variante', corps=corps)['body'], r['body'])   # double clic : même réponse
        liste = json.loads(self.appel('voix/avatar/variantes', 'GET', role='assistant', args={'cle': 'portrait_03'})['body'])['variantes']
        self.assertEqual(list(liste), ['bouche_ouverte'])
        image = self.appel('voix/avatar/variante', 'GET', role='avocat', args={'cle': 'portrait_03', 'nom': 'bouche_ouverte'})
        self.assertEqual((image['kind'], image['body']), ('image/png', png(bouche)))
        self.assertEqual(image['csp'], "default-src 'none'; sandbox")
        autre = dict(corps, cle='cle-variante-02', donnees=base64.b64encode(png(portrait('portrait-05'))).decode(), version=1)
        r = self.appel('voix/avatar/variante', corps=autre)
        self.assertTrue(r['status'].startswith('422'), r['status'])
        self.assertIn('ne se superpose pas au portrait', json.loads(r['body'])['message'])
        for mauvais, code in ((dict(corps, cle='cle-variante-03', nom='clin_d_oeil'), 'variante_inconnue'),
                              (dict(corps, cle='cle-variante-04', avatar='portrait_a'), 'variante_avatar_inconnu'),
                              (dict(corps, cle='cle-variante-05', donnees=base64.b64encode(png(bouche.resize((256, 256)))).decode(), version=1), 'variante_type'),
                              (dict(corps, cle='cle-variante-06', version=0), 'variante_modifiee')):
            self.assertEqual(json.loads(self.appel('voix/avatar/variante', corps=mauvais)['body'])['error'], code)
        r = self.appel('voix/avatar/variante/retirer', corps={'cle': 'cle-retrait-01', 'avatar': 'portrait_03', 'nom': 'bouche_ouverte', 'version': 1})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(avatars56117.variantes_de(self.desk), {})
        self.assertTrue(self.appel('voix/avatar/variante', 'GET', args={'cle': 'portrait_03', 'nom': 'bouche_ouverte'})['status'].startswith('404'))
        audits = [json.loads(x[0]) for x in self.desk.db.execute("SELECT data FROM audit WHERE action='avatar56117_variante' ORDER BY id")]
        self.assertEqual([a['action'] for a in audits], ['deposer', 'retirer'])

    def test_variantes_exclues_de_l_export_et_section_administrateur(self):
        from agent import export5688
        self.assertIn('avatars56117_variantes', export5688.tables_exclues())
        page = voix_web5694.variantes_html(self.desk)
        self.assertEqual(page.count('data-v117-variante-fichier'), 14 * 6)
        self.assertIn('Exactement le même portrait, même cadrage, même fond, même vêtement ; seule la bouche est entrouverte.', page)
        self.assertIn('accept="image/png,image/jpeg,image/webp"', page)


if __name__ == '__main__':
    unittest.main()

"""5.6.117 (lot E) : variantes « du produit » des avatars livrés (bouche entrouverte, bouche ouverte, pensif).

Préparation hors ligne (``scripts/preparer-variantes-avatars.py``) : recalage accepté sur une image décalée et agrandie de façon connue,
refusé pour un autre visage ; fichiers livrés (empreintes, poids, aucune métadonnée, déclarations). Rendu : choix de l'image selon le
niveau de la voix et l'état (fonctions pures du module, exécutées sous Node). Données fictives, aucun réseau. Ce que ces essais ne
prouvent pas : l'absence de « saut » visible à l'œil (captures relues, parcours P117ec sous Edge).
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from agent import avatars56117, voix5694

try:
    from PIL import Image, ImageChops, ImageDraw
    import numpy   # noqa: F401 — préparation seulement
except ImportError:   # pragma: no cover
    Image = None

ROOT = Path(__file__).resolve().parents[1]
AVATARS = ROOT / 'agent' / 'static' / 'avatars117'
DOC = json.loads((AVATARS / 'variantes.json').read_text(encoding='utf-8'))


def script():
    spec = importlib.util.spec_from_file_location('preparer_variantes_avatars', ROOT / 'scripts' / 'preparer-variantes-avatars.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Livraison(unittest.TestCase):
    def test_quatorze_portraits_trois_variantes_empreintes_et_poids(self):
        v = DOC['variantes']
        self.assertEqual(sorted(v), sorted(avatars56117.IMAGES.values()))
        total = 0
        for nom, pieces in v.items():
            self.assertEqual(sorted(pieces), ['entrouverte', 'ouverte', 'pensif'], nom)
            for variante, piece in pieces.items():
                self.assertEqual(piece['fichier'], '%s-%s.webp' % (nom, variante))
                octets = (AVATARS / 'variantes' / piece['fichier']).read_bytes()
                total += len(octets)
                self.assertEqual(hashlib.sha256(octets).hexdigest(), piece['sha256'])
                self.assertEqual((octets[:4], octets[8:12]), (b'RIFF', b'WEBP'))
                for morceau in (b'EXIF', b'ICCP', b'XMP '):
                    self.assertNotIn(morceau, octets)
                x0, y0, x1, y1 = piece['boite']
                self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, piece)
                self.assertLessEqual(piece['ecart'], script().SEUIL)
        self.assertLess(total, 1_500_000)
        self.assertEqual(sorted(p.name for p in (AVATARS / 'variantes').iterdir()),
                         sorted(x['fichier'] for pieces in v.values() for x in pieces.values()))
        self.assertEqual(voix5694.fichiers_presents(), [])
        from agent.web440 import STATIC as declares
        self.assertEqual(declares.get('/static/avatars117/variantes.json'), 'application/json')
        for pieces in v.values():
            for piece in pieces.values():
                self.assertEqual(declares.get('/static/avatars117/variantes/' + piece['fichier']), 'image/webp')
        self.assertIn('générées par IA pour l\'auteur du projet', DOC['_'])

    def test_noms_neutres(self):
        for chemin in (AVATARS / 'variantes').iterdir():
            self.assertRegex(chemin.name, r'^(portrait|animation|robot)-\d\d-(entrouverte|ouverte|pensif)\.webp$')


@unittest.skipIf(Image is None, 'Pillow ou numpy absents : préparation non exercée')
class Preparation(unittest.TestCase):
    def test_recalage_accepte_puis_refuse(self):
        prep = script()
        base = Image.open(AVATARS / 'portrait-03.webp').convert('RGB')
        bouche = base.copy()
        ImageDraw.Draw(bouche).ellipse([0.445 * 512, 0.43 * 512, 0.555 * 512, 0.485 * 512], fill=(52, 18, 20))
        decalee = ImageChops.offset(bouche.resize((522, 522)).crop((5, 5, 517, 517)), 6, -4).resize((1254, 1254), Image.LANCZOS)   # décalage et échelle connus
        with tempfile.TemporaryDirectory() as source:
            dossier = Path(source) / '01_homme_noir'
            dossier.mkdir()
            decalee.save(dossier / 'bouche_entrouverte.png')
            bouche.resize((1254, 1254), Image.LANCZOS).save(dossier / 'bouche_ouverte.png')
            Image.open(AVATARS / 'portrait-05.webp').convert('RGB').resize((1254, 1254)).save(dossier / 'bouche_fermee_pensif.png')   # autre visage
            sortie = Path(source) / 'sortie'
            r = prep.preparer(source, ecrire=False, sortie=sortie)
        rapport = r['rapport']['portrait-03']
        self.assertTrue(rapport['entrouverte']['accepte'], rapport)
        self.assertAlmostEqual(rapport['entrouverte']['echelle'], 1 / 1.0195, delta=0.01)   # 522 / 512
        self.assertAlmostEqual(rapport['entrouverte']['dx'], -6, delta=2)
        self.assertAlmostEqual(rapport['entrouverte']['dy'], 4, delta=2)
        self.assertTrue(rapport['ouverte']['accepte'] and rapport['ouverte']['ecart'] < 2.5, rapport)
        self.assertFalse(rapport['pensif']['accepte'], rapport)
        self.assertTrue(any('portrait-03 : pensif ne se superpose pas' in x for x in r['refus']), r['refus'])
        self.assertFalse(sortie.exists())                                                      # contrôle : rien d'écrit

    def test_pieces_dans_les_zones_qui_changent(self):
        prep = script()
        R = prep.reperes()
        for nom, pieces in DOC['variantes'].items():
            if R[nom]['type'] == 'robot':
                continue
            b = R[nom]['bouche']
            x0, y0, x1, y1 = pieces['ouverte']['boite']
            self.assertTrue(x0 < b['g'][0] and b['d'][0] < x1 and y0 < b['h'][1] and R[nom]['menton'][1] < y1, nom)
            x0, y0, x1, y1 = pieces['pensif']['boite']
            self.assertTrue(y0 < min(s[1] for s in R[nom]['sourcils']) and R[nom]['menton'][1] < y1, nom)


class Rendu(unittest.TestCase):
    def test_choix_de_l_image_selon_le_niveau_et_l_etat(self):
        node = shutil.which('node')
        if not node:
            raise unittest.SkipTest('Node absent')
        programme = r"""
const vm = require('vm'), fs = require('fs');
const window = {matchMedia: () => ({matches: false})}; window.window = window;
const document = {currentScript: {src: 'https://cabinet.example.test/p/static/v56117-visage.js'}, querySelector: () => null};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {window, document, location: {href: 'https://cabinet.example.test/p/'}, URL, Math, JSON, Promise, Set, Map, Object, Array, Number, String, Error, performance: {now: () => 0}});
const V = window.axiorhubVisage117, e = V.etapeBouche, c = V.ciblesImages, tout = {bouche_entrouverte: 1, bouche_ouverte: 1, pensif: 1};
const sortie = {
  montee: [e(0, 0.1, 500), e(0, 0.3, 500), e(0, 0.7, 500), e(1, 0.6, 500), e(2, 0.4, 500), e(2, 0.3, 500), e(1, 0.1, 500), e(1, 0.05, 500)],
  maintien: [e(1, 0.9, 40), e(2, 0.0, 60), e(0, 0.9, 89)],
  parole1: c('parole', 1, tout), parole2: c('parole', 2, tout), parole0: c('parole', 0, tout), reflexion: c('reflexion', 0, tout),
  ecoute: c('ecoute', 2, tout), seule: c('parole', 2, {bouche_entrouverte: 1}), sans: c('reflexion', 0, {bouche_ouverte: 1})
};
console.log(JSON.stringify(sortie));
"""
        out = subprocess.run([node, '-e', programme, str(ROOT / 'agent' / 'static' / 'v56117-visage.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertEqual(r['montee'], [0, 1, 2, 2, 2, 1, 1, 0])                     # seuils avec hystérésis (0,5 pour monter, 0,34 pour redescendre)
        self.assertEqual(r['maintien'], [1, 2, 0])                                    # 90 ms au moins sur chaque image (aucun clignotement)
        self.assertEqual(r['parole1'], {'a1': 1, 'a2': 0, 'ap': 0})
        self.assertEqual(r['parole2'], {'a1': 0, 'a2': 1, 'ap': 0})
        self.assertEqual(r['parole0'], {'a1': 0, 'a2': 0, 'ap': 0})
        self.assertEqual(r['reflexion'], {'a1': 0, 'a2': 0, 'ap': 1})
        self.assertEqual(r['ecoute'], {'a1': 0, 'a2': 0, 'ap': 0})
        self.assertEqual(r['seule'], {'a1': 1, 'a2': 0, 'ap': 0})                    # pas d'image « ouverte » : l'entrouverte la remplace
        self.assertEqual(r['sans'], {'a1': 0, 'a2': 0, 'ap': 0})                     # pas de « pensif » : rien

    def test_variantes_du_produit_chargees_et_deposees_prioritaires(self):
        texte = (AVATARS.parent / 'v56117-visage.js').read_text(encoding='utf-8')
        self.assertIn("fetch(adresse('variantes.json')", texte)
        self.assertIn("!variantes[PRODUIT[k]]", texte)                                # une variante déposée prime
        self.assertIn("if (boucheVariante) peints.ouv = 0;", texte)                   # plus aucune déformation de la bouche


if __name__ == '__main__':
    unittest.main()

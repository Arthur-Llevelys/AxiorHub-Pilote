"""5.6.123 : style d'affichage « Façon Apple » (Paramètres › Interface pour le cabinet, Mon compte pour soi) — couche sur « Épuré ».

Contrôles : choix enregistré et posé sur la page (``data-style="epure" data-apple="1"``), Épuré et Classique inchangés, toutes les règles sous
l'attribut, contrastes des couleurs (4,5:1 textes et boutons, 3:1 bords de champ et focus), accessibilité (moins d'animations, moins de
transparence, plus de contraste), mouvement limité à transform et opacity, feuille dans le paquet. Comptes fictifs.
"""
from pathlib import Path
import re
import unittest

from agent import apparence56109 as A, shell501
from test_v56109_historique import ADMIN, Base, DURAND, MARTIN
from test_v56113_epure import PAGE

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'agent' / 'static' / 'v56123-apple.css').read_text(encoding='utf-8')
SANS_COMMENTAIRES = re.sub(r'/\*.*?\*/', '', CSS, flags=re.S)


def jetons(bloc_debut):
    """Valeurs --ap-* du premier bloc qui commence par ``bloc_debut``."""
    i = SANS_COMMENTAIRES.index(bloc_debut)
    bloc = SANS_COMMENTAIRES[SANS_COMMENTAIRES.index('{', i) + 1:SANS_COMMENTAIRES.index('}', i)]
    return dict(re.findall(r'--(ap-[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})', bloc))


class Feuille(unittest.TestCase):
    def test_toutes_les_regles_sous_l_attribut(self):
        selecteurs = []
        for m in re.finditer(r'([^{}]+)\{', SANS_COMMENTAIRES):
            tete = m.group(1).strip()
            if tete.startswith('@') or tete in ('from', 'to'):
                continue
            profondeur, courant = 0, ''
            for car in tete + ',':                                       # virgules hors parenthèses (même imbriquées)
                if car == ',' and profondeur == 0:
                    if courant.strip():
                        selecteurs.append(courant.strip())
                    courant = ''
                    continue
                profondeur += {'(': 1, ')': -1}.get(car, 0)
                courant += car
        self.assertGreater(len(selecteurs), 25)
        for s in selecteurs:
            self.assertTrue(s.startswith(':root[data-apple][data-style=epure]'), s)
        self.assertNotIn('@import', CSS)
        self.assertNotIn('url(', CSS)

    def test_contrastes_clair_et_sombre(self):
        clair = jetons(':root[data-apple][data-style=epure] body[data-carbon] {')
        sombre = jetons(':root[data-apple][data-style=epure][data-theme=dark] body[data-carbon] {')
        sombre = {**clair, **sombre}
        for nom, j in (('clair', clair), ('sombre', sombre)):
            with self.subTest(mode=nom):
                for avant, fond, seuil in (('ap-texte', 'ap-fond', 4.5), ('ap-texte', 'ap-surface', 4.5), ('ap-texte-2', 'ap-fond', 4.5),
                                           ('ap-texte-2', 'ap-surface', 4.5), ('ap-lien', 'ap-surface', 4.5), ('ap-lien', 'ap-fond', 4.5),
                                           ('ap-sur-accent', 'ap-accent', 4.5), ('ap-sur-accent', 'ap-accent-survol', 4.5),
                                           ('ap-bord-champ', 'ap-surface', 3.0)):
                    self.assertGreaterEqual(A.contraste(j[avant], j[fond]), seuil, (nom, avant, fond, A.contraste(j[avant], j[fond])))
        self.assertGreaterEqual(A.contraste('#2997ff', '#1c1c1e'), 3.0)            # focus en sombre
        self.assertGreaterEqual(A.contraste('#0071e3', '#ffffff'), 3.0)            # focus en clair
        # le mode sombre du système reprend les mêmes jetons que le choix « Sombre »
        auto = SANS_COMMENTAIRES[SANS_COMMENTAIRES.index('@media (prefers-color-scheme: dark)'):]
        self.assertEqual(jetons(':root[data-apple][data-style=epure][data-theme=dark] body[data-carbon] {'),
                         dict(re.findall(r'--(ap-[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})', auto[:auto.index('}')])))

    def test_accessibilite_et_mouvement(self):
        for media in ('prefers-reduced-motion: reduce', 'prefers-reduced-transparency: reduce', 'prefers-contrast: more'):
            self.assertIn('@media (%s)' % media, CSS)
        mouvement = SANS_COMMENTAIRES[SANS_COMMENTAIRES.index('@media (prefers-reduced-motion: reduce)'):]
        self.assertIn('animation: none', mouvement)
        self.assertIn('transform: none', mouvement)
        # seuls transform et opacity sont animés (plus les couleurs et l'anneau de focus, instantanés à l'œil)
        for prop in re.findall(r'transition:\s*([^;]+);', SANS_COMMENTAIRES):
            for partie in prop.split(','):
                self.assertIn(partie.split()[0], ('transform', 'opacity', 'background-color', 'box-shadow', 'border-color'), prop)
        self.assertIn(':active:not(:disabled) { transform: scale(.97); }', SANS_COMMENTAIRES)   # réponse à l'appui
        self.assertIn('backdrop-filter: saturate(180%) blur(20px)', SANS_COMMENTAIRES)
        self.assertNotIn('bounce', SANS_COMMENTAIRES)
        self.assertIn('#ws-sidebar:not(.ax-nav-custom)', SANS_COMMENTAIRES)                     # couleur du menu choisie : prioritaire

    def test_paquet(self):
        self.assertEqual(shell501.BUNDLE[-2:], ('v56113-epure.css', 'v56123-apple.css'))
        self.assertIn('/* ==== v56123-apple.css ==== */', (ROOT / 'agent' / 'static' / 'app520.css').read_text(encoding='utf-8'))


class Choix(Base):
    def setUp(self):
        super().setUp()
        A.oublier_style()
        self.addCleanup(A.oublier_style)
        self.n = 0

    def cle(self):
        self.n += 1
        return 'cle-s123-essai-%04d' % self.n

    def test_choix_personnel_et_du_cabinet(self):
        A.regler_style(self.d, DURAND, 'apple', 0, self.cle())
        self.assertEqual(A.style_effectif(self.d.c, DURAND[0]), 'apple')
        self.assertTrue(A.marquer_style(PAGE, self.d.c, DURAND[0]).startswith('<!doctype html><html lang="fr" data-style="epure" data-apple="1">'))
        self.assertEqual(A.style_effectif(self.d.c, MARTIN[0]), 'epure')            # les autres comptes ne changent pas
        self.assertNotIn('data-apple', A.marquer_style(PAGE, self.d.c, MARTIN[0]))
        A.regler_style_cabinet(self.d, ADMIN, 'apple', 0, self.cle())
        A.oublier_style()
        self.assertEqual(A.style_effectif(self.d.c, MARTIN[0]), 'apple')
        A.regler_style(self.d, DURAND, 'classique', 1, self.cle())
        A.oublier_style()
        self.assertEqual(A.marquer_style(PAGE, self.d.c, DURAND[0]), PAGE)          # Classique : HTML strictement identique
        self.assertEqual(A.marquer_style(PAGE, self.d.c, MARTIN[0], carbon=False), PAGE)

    def test_encadres(self):
        compte = A.section_style_compte(self.d, DURAND[0])
        self.assertIn('value="apple"', compte)
        self.assertIn('Façon Apple', compte)
        self.assertIn('réduites si votre système le demande', compte)
        cabinet = A.section_style_cabinet(self.d, 'administrateur')
        self.assertIn('value="apple"', cabinet)
        A.regler_style_cabinet(self.d, ADMIN, 'apple', 0, self.cle())
        self.assertIn('Façon Apple', A.section_style_cabinet(self.d, 'avocat'))


if __name__ == '__main__':
    unittest.main()

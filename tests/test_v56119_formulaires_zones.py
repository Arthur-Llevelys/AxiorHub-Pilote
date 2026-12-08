"""5.6.119 (lot C, C4) : formulaires PDF sans champs remplissables — zones repérées, validées une fois par millésime, surimpression.

PDF fictif généré dans le test (``faux_formulaire56119`` : cadres, ligne de saisie, cases, grand cadre de section, cadre sous ``cm``) ;
aucun réseau (le « téléchargement » officiel est simulé) ; données fictives (DURAND, DOS-001).
"""
import hashlib
import io
import unittest
from unittest.mock import patch

import faux_formulaire56119 as F
import test_v5636 as t36
from agent import formulaires5683 as forms
from agent._vendor.pypdf import PdfReader
from agent.common import Stop

MID = t36.MID
FID = 'cerfa-12948'          # formulaire « plat » du catalogue


def texte(raw):
    return PdfReader(io.BytesIO(raw)).pages[0].extract_text()


class Detection(unittest.TestCase):
    def test_cadres_lignes_cases_et_libelles(self):
        zs = forms.zones(F.pdf_plat())
        self.assertEqual([(z['type'], z['label']) for z in zs], [('texte', 'Nom du client'), ('texte', 'Adresse du client'), ('texte', 'Juridiction'),
                                                                  ('case', 'Société'), ('case', 'Association'), ('texte', 'Numéro RG')])
        self.assertEqual(zs[0]['rect'], [160.0, 744.0, 460.0, 764.0])
        self.assertEqual(zs[2]['rect'][0], 160.0)                       # cadre décalé par la transformation ``cm``
        self.assertEqual(zs[1]['rect'][1], 700.5)                       # zone posée au-dessus de la ligne de saisie
        self.assertEqual(len({z['id'] for z in zs}), 6)                 # le trait du bas du cadre « Numéro RG » ne fait pas une zone de plus

    def test_grand_cadre_ignore_et_pdf_sans_trace(self):
        self.assertFalse(any(z['rect'][3] - z['rect'][1] > 48 for z in forms.zones(F.pdf_plat())))
        self.assertEqual(forms.zones(F.pdf_plat(texte_seul=True)), [])
        self.assertTrue(forms._est_image(F.pdf_plat(vide=True)))
        self.assertFalse(forms._est_image(F.pdf_plat()))

    def test_donnee_proposee_d_apres_le_libelle(self):
        self.assertEqual([forms.cle_proposee(z['label']) for z in forms.zones(F.pdf_plat())],
                         ['client_nom', 'client_adresse', 'juridiction', '', '', 'numero_rg'])


class Surimpression(unittest.TestCase):
    def test_copie_remplie_vierge_intact(self):
        raw = F.pdf_plat()
        zs = [dict(z, cle=forms.cle_proposee(z['label'])) for z in forms.zones(raw)]
        out, ecrites, vides = forms.remplir_par_zones(raw, zs, {'client_nom': 'Paul DURAND', 'numero_rg': '24/01234', 'z4': 'oui', 'z5': 'non',
                                                                'juridiction': 'Tribunal judiciaire (fictif)'})
        self.assertEqual(ecrites, ['z1', 'z3', 'z4', 'z6'])
        self.assertEqual(vides, ['z2', 'z5'])
        t = texte(out)
        for morceau in ('Paul DURAND', '24/01234', 'Tribunal judiciaire (fictif)', 'X'):
            self.assertIn(morceau, t)
        self.assertEqual(raw, F.pdf_plat())                             # le vierge n'est jamais modifié
        self.assertIn('Nom du client', t)                               # le dessin d'origine reste

    def test_texte_trop_long_coupe_et_caracteres_speciaux(self):
        raw = F.pdf_plat()
        zs = [z for z in forms.zones(raw) if z['id'] == 'z6']
        out, ecrites, _ = forms.remplir_par_zones(raw, zs, {'z6': 'Référence (DOS-001) \\ très longue ' * 5})
        self.assertEqual(ecrites, ['z6'])
        ligne = [l for l in texte(out).splitlines() if l.startswith('Référence')][0]
        self.assertLess(len(ligne), 60)


class Millesime(t36._CorporateBase):
    def poser_vierge(self, raw):
        forms.fetch(self.desk, FID, lambda url, limit=0: raw)
        forms.confirm_version(self.desk, FID, 'avocate')

    def test_proposees_validees_puis_remplissage(self):
        self.poser_vierge(F.pdf_plat())
        z = forms.zones_du_formulaire(self.desk, FID)
        self.assertFalse(z['validees'])
        self.assertEqual(len(z['zones']), 6)
        self.assertEqual(z['pages'], [{'numero': 1, 'largeur': 595.0, 'hauteur': 842.0}])
        ajustees = [dict(x, rect=[x['rect'][0] + 2, x['rect'][1], x['rect'][2], x['rect'][3]]) for x in z['zones'] if x['id'] != 'z5']
        out = forms.valider_zones(self.desk, FID, ajustees, 'avocate')
        self.assertEqual(out['zones'], 5)
        self.assertIn('pour ce millésime', out['message'])
        z = forms.zones_du_formulaire(self.desk, FID)
        self.assertTrue(z['validees'])
        self.assertEqual((z['valide_par'], z['zones'][0]['rect'][0], z['zones'][0]['cle']), ('avocate', 162.0, 'client_nom'))
        res = forms.generate(self.desk, {'formulaire': FID, 'matter': MID}, 'avocate', self.docs)
        self.assertEqual(res['format'], 'zones')
        self.assertTrue(res['path'].endswith('.pdf') and '/FORMULAIRES/' in res['path'])
        self.assertIn('par surimpression', res['message'])

    def test_nouveau_millesime_redemande_les_zones(self):
        self.poser_vierge(F.pdf_plat())
        forms.valider_zones(self.desk, FID, forms.zones_du_formulaire(self.desk, FID)['zones'], 'avocate')
        self.poser_vierge(F.pdf_plat(texte_seul=False) + b'% nouveau millesime\n')
        z = forms.zones_du_formulaire(self.desk, FID)
        self.assertFalse(z['validees'])
        res = forms.generate(self.desk, {'formulaire': FID, 'matter': MID}, 'avocate', self.docs)
        self.assertEqual(res['format'], 'plat')                          # sans zones validées : fiche des données à recopier

    def test_zones_invalides_refusees(self):
        self.poser_vierge(F.pdf_plat())
        for mauvaises in ([{'page': 2, 'type': 'texte', 'rect': [10, 10, 100, 30]}], [{'page': 1, 'type': 'texte', 'rect': [100, 10, 50, 30]}],
                          [{'page': 1, 'type': 'texte', 'rect': [10, 10, 900, 30]}], [{'page': 'x', 'rect': None}]):
            with self.assertRaises(Stop) as ctx:
                forms.valider_zones(self.desk, FID, mauvaises, 'avocate')
            self.assertEqual(str(ctx.exception), 'zones_invalides')
        with self.assertRaises(Stop) as ctx:
            forms.valider_zones(self.desk, FID, [], 'avocate')
        self.assertEqual(str(ctx.exception), 'zones_absentes')
        self.assertTrue(all(code in forms.MESSAGES for code in ('zones_invalides', 'zones_absentes', 'formulaire_a_champs', 'formulaire_image')))

    def test_pdf_image_signale(self):
        self.poser_vierge(F.pdf_plat(vide=True))
        z = forms.zones_du_formulaire(self.desk, FID)
        self.assertTrue(z['image'])
        html = forms.page_html(self.desk, '/p', {'zones': FID})
        self.assertIn('fait d’images', html)

    def test_ecran_des_zones(self):
        self.poser_vierge(F.pdf_plat())
        html = forms.page_html(self.desk, '/p', {'zones': FID})
        for morceau in ('Zones du formulaire', 'Valider ces zones', 'data-f119-zone="z1"', 'value="Nom du client"', 'v56119-formulaires.js',
                        'data-f119-api="m5683/formulaire/zones"', '6 zone(s)'):
            self.assertIn(morceau, html)
        liste = forms.page_html(self.desk, '/p', {})
        self.assertIn('Repérer les zones à remplir', liste)
        forms.valider_zones(self.desk, FID, forms.zones_du_formulaire(self.desk, FID)['zones'], 'avocate')
        self.assertIn('Ajuster les zones', forms.page_html(self.desk, '/p', {}))

    def test_formulaire_a_vrais_champs_refuse(self):
        from test_v5683 import blank_pdf
        with patch.object(forms, 'blank', lambda desk, fid: (forms.form_of('2759-sd'), blank_pdf())):
            with self.assertRaises(Stop) as ctx:
                forms.zones_du_formulaire(self.desk, '2759-sd')
        self.assertEqual(str(ctx.exception), 'formulaire_a_champs')


if __name__ == '__main__':
    unittest.main()

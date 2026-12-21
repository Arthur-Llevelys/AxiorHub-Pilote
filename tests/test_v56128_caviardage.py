"""5.6.128 (P7) : caviardages défaillants dans les PDF faits par d'autres.

PDF fictifs écrits à la main (aucun outil externe) : mal caviardé (rectangle noir posé sur le texte), bien caviardé (texte retiré, rectangle
seul), sans caviardage, étiquette blanche écrite SUR le rectangle (non signalée), annotation de caviardage jamais appliquée, texte invisible
de reconnaissance des caractères sous un rectangle. Données fictives (DURAND, ZORVAL).
"""
import unittest

from agent import caviardage56128 as CV, controle_envoi56122 as CE


def pdf(contenu, annots=''):
    """PDF d'une page (Helvetica) avec le flux ``contenu`` ; ``annots`` : dictionnaires d'annotations (texte PDF)."""
    objets = ['<< /Type /Catalog /Pages 2 0 R >>',
              '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R%s >>' % (
                  ' /Annots [6 0 R]' if annots else ''),
              '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
              '<< /Length %d >>\nstream\n%s\nendstream' % (len(contenu.encode('latin-1')), contenu)]
    if annots:
        objets.append(annots)
    sortie, positions = b'%PDF-1.4\n', []
    for i, o in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += ('%d 0 obj\n%s\nendobj\n' % (i, o)).encode('latin-1')
    xref = len(sortie)
    sortie += ('xref\n0 %d\n0000000000 65535 f \n' % (len(objets) + 1)).encode()
    sortie += b''.join(('%010d 00000 n \n' % p).encode() for p in positions)
    sortie += ('trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objets) + 1, xref)).encode()
    return sortie


TEXTE = 'BT /F1 12 Tf 72 700 Td (Le compte de Mme DURAND est debiteur) Tj ET\n'
VISIBLE = 'BT /F1 12 Tf 72 600 Td (Texte public sans secret) Tj ET\n'
RECT = '0 0 0 rg 70 695 260 20 re f\n'


class Detection(unittest.TestCase):
    def test_P7_mal_caviarde_signale_par_page(self):
        a = CV.analyser(pdf(TEXTE + VISIBLE + RECT))
        self.assertEqual([p['page'] for p in a['pages']], [1])
        self.assertEqual(a['pages'][0]['textes'], 1)
        self.assertEqual(a['pages'][0]['extraits'], ['« Le… » (36 caractères)'])     # extrait masqué : rien de caché n'est rediffusé
        self.assertFalse(a['pages'][0]['non_appliquee'])

    def test_P7_bien_caviarde_et_sans_caviardage_rien(self):
        self.assertEqual(CV.analyser(pdf(VISIBLE + RECT))['pages'], [])               # texte retiré, rectangle seul
        self.assertEqual(CV.analyser(pdf(TEXTE + VISIBLE))['pages'], [])              # aucun rectangle
        self.assertEqual(CV.analyser(pdf(TEXTE + '1 1 1 rg 70 695 260 20 re f\n'))['pages'], [])   # rectangle blanc : pas un caviardage

    def test_P7_etiquette_sur_le_rectangle_non_signalee(self):
        etiquette = RECT + 'BT 1 1 1 rg /F1 10 Tf 80 700 Td ([caviarde]) Tj ET\n'
        self.assertEqual(CV.analyser(pdf(etiquette))['pages'], [])                    # écrite après le rectangle : visible, pas cachée

    def test_P7_texte_invisible_de_l_ocr_et_matrice_courante(self):
        ocr = 'q 2 0 0 2 0 0 cm BT 3 Tr /F1 6 Tf 36 350 Td (ZORVAL doit 12000 euros) Tj ET Q\n'
        self.assertEqual(len(CV.analyser(pdf(ocr + RECT))['pages']), 1)               # mise à l'échelle suivie : même zone de la page

    def test_P7_annotation_de_caviardage_non_appliquee(self):
        redact = '<< /Type /Annot /Subtype /Redact /Rect [70 695 330 715] >>'
        a = CV.analyser(pdf(TEXTE, redact))
        self.assertTrue(a['pages'][0]['non_appliquee'])
        carre = '<< /Type /Annot /Subtype /Square /Rect [70 695 330 715] /IC [0 0 0] >>'
        self.assertEqual(len(CV.analyser(pdf(TEXTE, carre))['pages']), 1)

    def test_P7_pdf_illisible_jamais_dit_sur(self):
        self.assertEqual(CV.analyser(b'pas un pdf')['erreur'], 'pdf_illisible')


class AvantRemise(unittest.TestCase):
    def test_P7_constat_a_confirmer_jamais_bloquant(self):
        constats, _ = CE._pdf('Pièce 4 - relevé ZORVAL.pdf', pdf(TEXTE + VISIBLE + RECT))
        cav = [c for c in constats if c['code'] == 'pdf_caviardage_defaillant']
        self.assertEqual(len(cav), 1)
        self.assertEqual(cav[0]['gravite'], 'a_confirmer')
        self.assertIn('page 1', cav[0]['libelle'])
        self.assertIn('Outils PDF › Caviarder', cav[0]['detail'])
        self.assertNotIn('DURAND', cav[0]['detail'])
        constats, _ = CE._pdf('Pièce 5.pdf', pdf(VISIBLE + RECT))
        self.assertFalse([c for c in constats if c['code'] == 'pdf_caviardage_defaillant'])


if __name__ == '__main__':
    unittest.main()

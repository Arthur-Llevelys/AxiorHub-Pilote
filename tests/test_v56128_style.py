"""5.6.128 (P13, D4) : mise en forme du cabinet tirée d'un document de référence, validée, appliquée aux actes Corporate.

Documents Word fictifs écrits à la main ; base temporaire réelle ; aucun réseau. Données fictives (VALBRUNE).
"""
import io
import json
import unittest
import zipfile

from agent import corporate5636 as CO, style56128 as S
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

W = S.W
STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="%s"><w:docDefaults><w:rPrDefault><w:rPr>'
          '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:before="0" w:after="120" '
          'w:line="360" w:lineRule="auto"/><w:ind w:firstLine="567"/><w:jc w:val="both"/></w:pPr><w:rPr><w:rFonts w:ascii="Garamond" '
          'w:hAnsi="Garamond"/><w:sz w:val="24"/></w:rPr></w:style></w:styles>') % W
DOCUMENT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="%s" xmlns:r="%s"><w:body><w:p><w:r><w:t>Texte '
            'confidentiel du client ZORVAL (jamais lu)</w:t></w:r></w:p><w:sectPr><w:headerReference w:type="default" r:id="rId9"/>'
            '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1701"/></w:sectPr></w:body></w:document>'
            ) % (W, S.R)
ENTETE = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="%s"><w:p><w:r><w:t>Cabinet fictif VALBRUNE</w:t></w:r></w:p></w:hdr>' % W)
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId9" Type="%s/header" Target="header1.xml"/></Relationships>' % S.R)
TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')


def docx(macros=False, entete=ENTETE):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('[Content_Types].xml', TYPES)
        z.writestr('_rels/.rels', '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                  '<Relationship Id="rId1" Type="%s/officeDocument" Target="word/document.xml"/></Relationships>' % S.R)
        z.writestr('word/document.xml', DOCUMENT)
        z.writestr('word/styles.xml', STYLES)
        z.writestr('word/_rels/document.xml.rels', RELS)
        z.writestr('word/header1.xml', entete)
        if macros:
            z.writestr('word/vbaProject.bin', b'\x00macro fictive')
    return out.getvalue()


class Extraction(unittest.TestCase):
    def test_P13_style_tire_du_docx_sans_lire_le_texte(self):
        s = S.extraire(docx())
        self.assertEqual((s['police'], s['taille_pt'], s['interligne'], s['apres_pt'], s['retrait_cm'], s['alignement']),
                         ('Garamond', 12.0, 1.5, 6.0, 1.0, 'both'))                     # style « Normal » prioritaire sur les défauts
        self.assertEqual((s['marge_haut_cm'], s['marge_gauche_cm']), (2.0, 3.0))
        self.assertIn('Cabinet fictif VALBRUNE', s['entete'])
        self.assertNotIn('ZORVAL', json.dumps(s, ensure_ascii=False))                   # jamais le texte du corps
        self.assertIn('Garamond 12 pt, interligne 1.5', S.resume(s))

    def test_P13_document_a_macros_refuse(self):
        with self.assertRaisesRegex(Stop, 'modele_word_actif_refuse'):
            S.extraire(docx(macros=True))

    def test_P13_entete_avec_image_non_repris(self):
        avec_image = ENTETE.replace('<w:r><w:t>', '<w:r><w:drawing/><w:t>')
        s = S.extraire(docx(entete=avec_image))
        self.assertEqual(s['entete'], '')
        self.assertTrue(any('image' in r for r in s['raisons']))

    def test_P13_corrections_bornees(self):
        s = S.extraire(docx())
        c = S.corriger(s, {'police': 'Times New Roman', 'taille_pt': '11,5', 'garder_entete': 'on'})
        self.assertEqual((c['police'], c['taille_pt']), ('Times New Roman', 11.5))
        self.assertTrue(c['entete'])
        self.assertEqual(S.corriger(s, {})['entete'], '')                              # case décochée : en-tête non repris
        with self.assertRaisesRegex(Stop, 'style_valeur_invalide'):
            S.corriger(s, {'taille_pt': '99'})


class Application(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def test_P13_acte_produit_conforme_au_style_valide(self):
        from agent.document_projects import _blank_docx, _docx
        style = S.corriger(S.extraire(docx()), {'garder_entete': 'on'})
        acte = S.appliquer(_docx(_blank_docx(), [('Procès-verbal fictif', True), ('Texte de l’acte.', False)]), style)
        self.assertEqual(S.controler(acte, style), [])
        with zipfile.ZipFile(io.BytesIO(acte)) as z:
            self.assertIn('Cabinet fictif VALBRUNE', z.read('word/header128.xml').decode())
            self.assertIn('headerReference', z.read('word/document.xml').decode())
            self.assertIn('/word/styles.xml', z.read('[Content_Types].xml').decode())
        from agent.verification5689 import paragraphes
        self.assertIn('Texte de l’acte.', paragraphes(acte))                           # le contenu est intact

    def test_P13_corporate_applique_seulement_le_style_valide(self):
        ctx = {}
        brut, note = CO.render(self.d, 'convocation', ctx)
        self.assertNotIn('mise en forme du cabinet', note)
        r = S.proposer(self.d, docx(), 'Référence fictive.docx', 'cabinet')
        self.assertIn('vérifiez-le', r['message'])
        self.assertIsNone(S.cabinet(self.d))                                            # proposé, pas validé : rien n'est appliqué
        brut, note = CO.render(self.d, 'convocation', ctx)
        self.assertNotIn('mise en forme du cabinet', note)
        rev = self.d.settings(S.REGLAGE)['revision']
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            S.valider(self.d, {}, rev + 5, 'cabinet')
        S.valider(self.d, {'garder_entete': 'on'}, rev, 'cabinet')
        brut, note = CO.render(self.d, 'convocation', ctx)
        self.assertIn('mise en forme du cabinet', note)
        self.assertEqual(S.controler(brut, S.cabinet(self.d)), [])
        S.retirer(self.d, 'cabinet')
        self.assertIsNone(S.cabinet(self.d))

    def test_P13_routes_et_ecran(self):
        from agent import web440
        from agent.standalone_auth import allowed
        self.assertTrue(allowed('avocat', 'POST', '/api440/' + S.PREFIXE + 'valider'))
        self.assertFalse(allowed('assistant', 'POST', '/api440/' + S.PREFIXE + 'valider'))
        self.assertEqual(web440.STATIC['/static/v56128-style.js'], 'text/javascript')
        html = S.section_html(self.d, '/p', 'avocat')
        self.assertIn('Mise en forme du cabinet', html)
        self.assertNotIn('<script>', html)                                              # aucun script intégré (politique de sécurité)
        S.proposer(self.d, docx(), 'Référence fictive.docx', 'cabinet')
        html = S.section_html(self.d, '/p', 'avocat')
        self.assertIn('Valider ce style', html)
        self.assertIn('Reprendre l’en-tête du document', html)


if __name__ == '__main__':
    unittest.main()

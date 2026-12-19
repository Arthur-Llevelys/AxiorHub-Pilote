"""5.6.126 : trames d'actes de droit allemand (``agent.actes56126_de``) — structure, déclarations, sources, questionnaires et rendu Word.

Données fictives seulement ; aucun service extérieur n'est appelé.
"""
import io
import re
import unittest
import zipfile

from agent import actes56126_de as DE
from agent import bibliotheque5639 as B
from agent import questionnaires56108 as Q

TAG = re.compile(r'\{\{\s*(\w+)\s*\}\}')
COND = re.compile(r'\[\[si\s+!?(\w+)\]\]')
EXISTANTS = {'de_satzung_gmbh', 'de_satzung_ug', 'de_gesellschaftervereinbarung', 'de_anteilskaufvertrag', 'de_absichtserklaerung',
             'de_dienstleistungsvertrag', 'de_geheimhaltung', 'de_agb_b2b', 'de_gesellschafterdarlehen', 'de_mandatsfragebogen',
             'de_beratungsvermerk', 'de_pflichtenuebersicht'}
ATTENDUS = {'de_zahlungsaufforderung', 'de_klageschrift', 'de_klageerwiderung', 'de_einstweilige_verfuegung', 'de_anlagenverzeichnis',
            'de_prozessvollmacht', 'de_arbeitsvertrag', 'de_gewerbemietvertrag'}


def _fictif(cle, libelle):
    return 'Beispiel %s' % libelle.split('(')[0].strip()


class ActesDE(unittest.TestCase):
    def test_identifiants(self):
        ids = [t['id'] for t in DE.TEMPLATES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), ATTENDUS)
        self.assertTrue(all(B.BUILTIN.get(t['id']) is t for t in DE.TEMPLATES), 'collision avec la bibliothèque livrée')
        self.assertFalse(set(ids) & EXISTANTS)

    def test_droit_langue_et_marques(self):
        for t in DE.TEMPLATES:
            with self.subTest(t['id']):
                self.assertEqual((t['droit'], t['langue'], t['territoire']), ('DE', 'de', 'DE'))
                self.assertTrue(t['id'].startswith('de_'))
                self.assertTrue(t['trame_structure'])
                self.assertEqual((t['version_trame'], t['redaction_le'], t['relecteur']), (1, '2026-12-18', ''))
                self.assertTrue(t['matiere'])
                self.assertIn('Rechtsanwalt', t['portee'])
                self.assertIn('expérimentale', t['portee'])
                self.assertIn(t['categorie'], B.CATEGORIES)
                self.assertTrue(t['nouveau56108'])

    def test_variables_et_clauses_declarees(self):
        for t in DE.TEMPLATES:
            with self.subTest(t['id']):
                texte = '\n'.join(t['texte'])
                declarees = {k for k, _, _ in t['variables']}
                self.assertEqual(set(TAG.findall(texte)) - declarees, set())
                self.assertEqual(declarees - set(TAG.findall(texte)), set(), 'variable déclarée mais absente du texte')
                clauses = {c[0] for c in t['clauses']}
                self.assertEqual(set(COND.findall(texte)) - clauses, set())
                self.assertEqual(clauses - set(COND.findall(texte)), set(), 'clause déclarée mais absente du texte')

    def test_blocs_equilibres(self):
        for t in DE.TEMPLATES:
            with self.subTest(t['id']):
                B.check_structure(t['texte'])   # contrôle officiel (lignes seules et forme en ligne)
                profondeur = 0
                for ligne in t['texte']:
                    s = ligne.strip()
                    if COND.fullmatch(s):
                        profondeur += 1
                    elif s == '[[fin]]':
                        profondeur -= 1
                    elif s == '[[sinon]]':
                        self.assertGreater(profondeur, 0)
                    else:   # forme en ligne : autant d'ouvertures que de fermetures dans la ligne
                        self.assertEqual(len(COND.findall(ligne)), ligne.count('[[fin]]'), ligne[:80])
                    self.assertGreaterEqual(profondeur, 0)
                self.assertEqual(profondeur, 0)

    def test_reperes_et_sources(self):
        for t in DE.TEMPLATES:
            with self.subTest(t['id']):
                self.assertTrue(t['sources'])
                for s in t['sources']:
                    self.assertTrue('vérifié le' in s or 'à vérifier' in s, s)
                texte = '\n'.join(t['texte'])
                self.assertNotIn('[ZU ERGÄNZEN', texte)   # repères en français, explication en allemand
                for m in re.findall(r'\[À (?:COMPLÉTER|VÉRIFIER)[^\]]*\]', texte):
                    self.assertTrue(m.startswith(('[À COMPLÉTER', '[À VÉRIFIER')))

    def test_aucun_taux_de_base_inscrit(self):
        texte = '\n'.join('\n'.join(t['texte']) for t in DE.TEMPLATES)
        self.assertIsNone(re.search(r'Basiszinssatz[^.]{0,40}\d+,\d+\s*(Prozent|%)', texte))

    def test_questions(self):
        ids = {t['id'] for t in DE.TEMPLATES}
        self.assertEqual(set(DE.QUESTIONS), ids)
        groupes = dict(Q.GROUPES)
        par_id = {t['id']: t for t in DE.TEMPLATES}
        for ident, spec in DE.QUESTIONS.items():
            with self.subTest(ident):
                t = par_id[ident]
                variables = {k for k, _, _ in t['variables']}
                clauses = {c[0] for c in t['clauses']}
                self.assertEqual(set(spec['groupes']) - variables, set())
                self.assertTrue(set(spec['groupes'].values()) <= set(groupes))
                self.assertEqual(set(spec['aides']) - variables - clauses, set())
                self.assertEqual(set(spec['roles']) - variables, set())
                self.assertTrue(set(spec['roles'].values()) <= {'client', 'adverse'})
                for a in spec['ajouts']:
                    self.assertEqual(a['groupe'], 'pouvoirs')
                    self.assertTrue(a['bloquant_signature'])
        for ident in ('de_prozessvollmacht', 'de_arbeitsvertrag', 'de_gewerbemietvertrag'):
            self.assertTrue(any(a['id'] == 'signataires' for a in DE.QUESTIONS[ident]['ajouts']), ident)

    def _docx(self, t, tout):
        valeurs = B.values_for(t, {k: _fictif(k, lab) for k, lab, _ in t['variables']})
        drapeaux = {c[0]: tout for c in t['clauses']}
        paras = B.render(t, valeurs, drapeaux)
        brut = B.build_docx(paras, t['langue'], systeme=t['droit'])
        with zipfile.ZipFile(io.BytesIO(brut)) as z:
            return z.read('word/document.xml').decode('utf-8'), paras

    def test_rendu_word(self):
        for t in DE.TEMPLATES:
            for tout in (True, False):
                with self.subTest(t['id'], clauses=tout):
                    xml, paras = self._docx(t, tout)
                    self.assertTrue(paras)
                    self.assertNotIn('{{', xml)
                    self.assertNotIn('[[', xml)
                    self.assertNotIn('ZU ERGÄNZEN', xml)   # toutes les variables reçoivent une valeur fictive
                    self.assertIn('Beispiel', xml)

    def test_rendu_sans_valeur_signale_le_manque(self):
        t = next(x for x in DE.TEMPLATES if x['id'] == 'de_klageschrift')
        paras = B.render(t, B.values_for(t, {}), B.flags_for(t, {}))
        texte = B.plain_text(paras)
        self.assertNotIn('{{', texte)
        self.assertIn('[ZU ERGÄNZEN', texte)


if __name__ == '__main__':
    unittest.main()

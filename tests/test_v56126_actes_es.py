"""5.6.126 : trames de droit espagnol (``agent/actes56126_es.py``) — structure, déclarations, sources vérifiées, questionnaires et rendu Word.

Données fictives seulement (valeurs « Valor ficticio … ») ; aucun service réel n'est contacté ; aucun modèle d'IA n'est appelé."""
import io
import re
import unittest
import zipfile
from unittest import mock

from agent import actes56126_es as ES
from agent import bibliotheque5639 as B
from agent import bibliotheque_droits56108 as D
from agent import bibliotheque_word5640 as W5
from agent import questionnaires56108 as Q

TAG = re.compile(r'\{\{\s*(\w+)\s*\}\}')
BLOCK = re.compile(r'\[\[si\s+(!?)(\w+)\]\]')
DEJA = {'es_estatutos_sl', 'es_estatutos_sa', 'es_pacto_socios', 'es_compraventa_participaciones', 'es_carta_intenciones', 'es_prestacion_servicios',
        'es_confidencialidad', 'es_condiciones_generales', 'es_prestamo_socio', 'es_cuestionario_encargo', 'es_nota_consulta',
        'es_seguimiento_obligaciones'}


def _valeurs(t):
    return {k: 'Valor ficticio %s' % k for k, _, _ in t['variables']}


def _drapeaux(t, valeur):
    return {k: valeur for k, _, _, _ in t['clauses']}


class Structure(unittest.TestCase):
    def test_identifiants_uniques_sans_collision(self):
        ids = [t['id'] for t in ES.TEMPLATES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(B.BUILTIN.get(t['id']) is t for t in ES.TEMPLATES), 'collision avec la bibliothèque existante')
        self.assertFalse(set(ids) & DEJA)
        for i in ids:
            self.assertTrue(i.startswith('es_'), i)

    def test_variables_et_clauses_declarees_blocs_equilibres(self):
        for t in ES.TEMPLATES:
            declarees = {k for k, _, _ in t['variables']}
            clauses = {k for k, _, _, _ in t['clauses']}
            utilisees, conditions = set(), set()
            for ligne in t['texte']:
                utilisees.update(TAG.findall(ligne))
                conditions.update(m.group(2) for m in BLOCK.finditer(ligne))
            self.assertEqual(utilisees - declarees, set(), t['id'])
            self.assertEqual(declarees - utilisees, set(), '%s : variable déclarée mais absente du texte' % t['id'])
            self.assertEqual(conditions - clauses, set(), t['id'])
            self.assertEqual(W5.validate(t['texte']), [], t['id'])
            B.check_structure(t['texte'])
            self.assertEqual(len(clauses), len(t['clauses']), t['id'])

    def test_droit_langue_et_brouillon_experimental(self):
        for t in ES.TEMPLATES:
            self.assertEqual((t['droit'], t['langue'], t['territoire']), ('ES', 'es', 'ES'), t['id'])
            self.assertTrue(t['trame_structure'] and t['nouveau56108'], t['id'])
            self.assertEqual((t['version_trame'], t['redaction_le'], t['relecteur']), (1, '2026-12-18', ''), t['id'])
            self.assertIn('expérimentale', t['portee'])
            self.assertIn('abogado', t['portee'])
            self.assertTrue(t['matiere'])
            self.assertIn(t['categorie'], B.CATEGORIES, t['id'])
            self.assertEqual(set(t['resume']), {'fr', 'en', 'de', 'es'})

    def test_memes_cles_que_les_trames_quebecoises(self):
        reference = set(D.QC56120[0])
        for t in ES.TEMPLATES:
            self.assertEqual(set(t), reference, t['id'])

    def test_categories_procedure_et_contrats(self):
        par_id = {t['id']: t for t in ES.TEMPLATES}
        for ident in ('es_requerimiento_pago', 'es_propuesta_masc', 'es_demanda_ordinario', 'es_contestacion_demanda', 'es_demanda_verbal',
                      'es_medidas_cautelares', 'es_indice_documentos', 'es_nota_monitorio'):
            self.assertEqual(par_id[ident]['categorie'], D.PROCEDURE, ident)
        self.assertEqual(par_id['es_arrendamiento_local']['categorie'], 'contrat')
        self.assertEqual(par_id['es_nota_contrato_trabajo']['categorie'], D.CONSEIL)

    def test_sources_verifiees_ou_a_verifier(self):
        for t in ES.TEMPLATES:
            self.assertTrue(t['sources'], t['id'])
            for s in t['sources']:
                self.assertTrue('vérifié le' in s or 'à vérifier' in s, '%s : %s' % (t['id'], s))

    def test_reperes_en_francais(self):
        for t in ES.TEMPLATES:
            for ligne in t['texte']:
                self.assertNotIn('[A COMPLETAR', ligne, t['id'])
                for m in re.finditer(r'\[À (COMPLÉTER|VÉRIFIER)([^\]]*)\]', ligne):
                    self.assertTrue(m.group(2) == '' or m.group(2).startswith(' : '), ligne)


class DroitEnVigueur(unittest.TestCase):
    """Points de droit vérifiés le 2026-12-18 : ils doivent rester dans les trames."""

    def texte(self, ident):
        return '\n'.join(next(t for t in ES.TEMPLATES if t['id'] == ident)['texte'])

    def test_requisito_de_procedibilidad_dans_les_demandes(self):
        for ident in ('es_demanda_ordinario', 'es_demanda_verbal'):
            x = self.texte(ident)
            self.assertIn('Ley Orgánica 1/2025', x)
            self.assertIn('264.4.º', x)
            self.assertIn('art. 17.4', x)
            self.assertIn('art. 7.3', x)

    def test_seuils_de_la_lec(self):
        self.assertIn('quince mil euros (LEC, art. 249.2)', self.texte('es_demanda_ordinario'))
        self.assertIn('quince mil euros (LEC, art. 250.2)', self.texte('es_demanda_verbal'))
        self.assertIn('2.000 euros', self.texte('es_demanda_verbal'))

    def test_formulaires_officiels_non_reproduits(self):
        self.assertIn('no lo reproduce', self.texte('es_nota_monitorio'))
        self.assertIn('no lo reproduce', self.texte('es_nota_contrato_trabajo'))

    def test_offre_engageante_un_mois(self):
        x = self.texte('es_propuesta_masc')
        self.assertIn('art. 17.1', x)
        self.assertIn('art. 17.4', x)
        self.assertIn('treinta días', x)


class Questionnaires(unittest.TestCase):
    def test_cles_sont_des_trames(self):
        ids = {t['id'] for t in ES.TEMPLATES}
        self.assertEqual(set(ES.QUESTIONS), ids)

    def test_groupes_parties_roles_valides(self):
        for t in ES.TEMPLATES:
            spec = ES.QUESTIONS[t['id']]
            declarees = {k for k, _, _ in t['variables']} | {k for k, _, _, _ in t['clauses']}
            for cle, groupe in spec['groupes'].items():
                self.assertIn(cle, declarees, '%s : %s' % (t['id'], cle))
                self.assertIn(groupe, Q.LIBELLES_GROUPES, '%s : %s' % (t['id'], groupe))
            for cle in spec['aides']:
                self.assertIn(cle, declarees, '%s : aide %s' % (t['id'], cle))
            for cle, role in spec['roles'].items():
                self.assertIn(cle, declarees)
                self.assertIn(role, ('client', 'adverse'))
            for cle in spec['parties']:
                self.assertIn(cle, declarees)

    def test_signataires_pour_les_actes_qui_engagent(self):
        for ident in ('es_propuesta_masc', 'es_arrendamiento_local'):
            ajouts = ES.QUESTIONS[ident]['ajouts']
            self.assertTrue(any(a['id'] == 'signataires' and a['bloquant_signature'] for a in ajouts), ident)

    def test_questionnaire_derive_valide(self):
        with mock.patch.dict(D.QUESTIONS, ES.QUESTIONS):
            for t in ES.TEMPLATES:
                schema = Q.deriver(t)
                ids = {c['id'] for c in schema['champs']}
                self.assertTrue({k for k, _, _ in t['variables']} <= ids, t['id'])
                for partie in ES.QUESTIONS[t['id']]['parties']:
                    champ = next(c for c in schema['champs'] if c['id'] == partie)
                    self.assertEqual(champ['groupe'], 'parties')
                    self.assertTrue(champ['bloquant_signature'])


class Rendu(unittest.TestCase):
    def test_rendu_word_avec_valeurs_fictives(self):
        for t in ES.TEMPLATES:
            for tout in (True, False):
                data = {**_valeurs(t), **{'clause_' + k: v for k, v in _drapeaux(t, tout).items()}}
                values, flags = B.values_for(t, data), B.flags_for(t, data)
                paras = B.render(t, values, flags)
                texte = B.plain_text(paras)
                self.assertNotIn('{{', texte, t['id'])
                self.assertNotIn('[[', texte, t['id'])
                self.assertNotIn('[A COMPLETAR', texte, t['id'])
                docx = B.build_docx(paras, t['langue'], systeme=t['droit'])
                with zipfile.ZipFile(io.BytesIO(docx)) as z:
                    xml = z.read('word/document.xml').decode('utf-8')
                    styles = z.read('word/styles.xml').decode('utf-8')
                self.assertIn('Valor ficticio', xml, t['id'])
                self.assertNotIn('{{', xml)
                self.assertIn('es-ES', styles)

    def test_variantes_exclusives(self):
        t = next(x for x in ES.TEMPLATES if x['id'] == 'es_contestacion_demanda')
        base = _valeurs(t)
        ordinaire = B.plain_text(B.render(t, base, {**_drapeaux(t, False), 'juicio_verbal': False}))
        verbal = B.plain_text(B.render(t, base, {**_drapeaux(t, False), 'juicio_verbal': True}))
        self.assertIn('veinte días', ordinaire)
        self.assertNotIn('diez días', ordinaire)
        self.assertIn('diez días', verbal)
        self.assertNotIn('veinte días', verbal)


if __name__ == '__main__':
    unittest.main()

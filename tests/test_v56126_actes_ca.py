"""5.6.126 : actes juridiques et judiciaires canadiens (Québec, Ontario, fédéral) — trames de structure à l'état de brouillon.

Contrôles purs (aucun réseau, aucune base) : identifiants uniques et distincts de la bibliothèque livrée, variables et clauses déclarées, blocs
équilibrés, droit et langue cohérents, sources datées (« vérifié le ») ou signalées « à vérifier », marquage brouillon, questionnaires rattachés à
une trame et dérivables, et rendu Word de chaque trame avec des valeurs fictives (aucune balise restante).
Données fictives seulement. Les essais vérifient le circuit, jamais la qualité juridique des trames."""
import io
import re
import unittest
from unittest.mock import patch
import zipfile

from agent import actes56126_ca as CA
from agent import bibliotheque5639 as lib, bibliotheque_droits56108 as BD, droits56108 as D
from agent import questionnaires56108 as Q

TAG = re.compile(r'\{\{\s*(\w+)\s*\}\}')
SI = re.compile(r'\[\[si\s+!?(\w+)\]\]')
LANGUE = {'CA-QC': 'fr', 'CA-ON': 'en', 'CA-FED': 'en'}
PREFIXE = {'CA-QC': 'qc_', 'CA-ON': 'on_', 'CA-FED': 'fed_'}
EXISTANTS = ('qc_questionnaire_mandat', 'qc_note_consultation', 'qc_entente_confidentialite', 'qc_contrat_service', 'qc_lettre_intention',
             'qc_suivi_obligations', 'qc_mise_en_demeure', 'qc_convention_honoraires', 'qc_demande_introductive', 'qc_defense',
             'qc_declaration_serment', 'qc_liste_pieces', 'qc_resolution_corporative', 'qc_registre_corporatif', 'qc_convention_actionnaires',
             'on_client_questionnaire', 'on_advice_memo', 'on_nda', 'on_services_agreement', 'on_letter_of_intent', 'on_obligations_tracker')
FORMULAIRES = {'on_statement_of_claim': '14A', 'on_statement_of_defence': '18A', 'on_affidavit': '4D', 'on_notice_of_motion': '37A',
               'fed_statement_of_claim': '171A', 'fed_judicial_review': '301'}


def valeurs(t):
    """Valeurs fictives : chaque variable reçoit un texte neutre (aucun nom, chiffre ou lieu réel)."""
    return {k: 'Valeur fictive %s' % k for k, _, _ in t['variables']}


def drapeaux(t, etat):
    return {'clause_' + k: etat for k, *_ in t['clauses']}


class Trames(unittest.TestCase):
    def test_identifiants_uniques_et_nouveaux(self):
        ids = [t['id'] for t in CA.TEMPLATES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(lib.BUILTIN.get(t['id']) is t for t in CA.TEMPLATES))   # branchées, aucune autre trame du même identifiant
        self.assertFalse(set(ids) & set(EXISTANTS))
        self.assertEqual(len(ids), 14)

    def test_variables_et_clauses_declarees_blocs_equilibres(self):
        for t in CA.TEMPLATES:
            with self.subTest(trame=t['id']):
                texte = '\n'.join(t['texte'])
                declarees = {k for k, _, _ in t['variables']}
                self.assertEqual(set(TAG.findall(texte)), declarees)     # chaque variable utilisée est déclarée, et l'inverse
                clauses = {k for k, *_ in t['clauses']}
                self.assertTrue(set(SI.findall(texte)) <= clauses, set(SI.findall(texte)) - clauses)
                self.assertEqual(len(SI.findall(texte)), texte.count('[[fin]]'))
                lib.check_structure(t['texte'])                           # contrôle de la bibliothèque (blocs et formes en ligne)
                self.assertEqual(len({k for k, _, _ in t['variables']}), len(t['variables']))
                self.assertEqual(len(clauses), len(t['clauses']))

    def test_droit_langue_et_brouillon(self):
        for t in CA.TEMPLATES:
            with self.subTest(trame=t['id']):
                self.assertIn(t['droit'], D.SYSTEMES)
                self.assertEqual(t['langue'], LANGUE[t['droit']])
                self.assertIn(t['langue'], D.SYSTEMES[t['droit']][1])
                self.assertTrue(t['id'].startswith(PREFIXE[t['droit']]))
                self.assertEqual((t['territoire'], t['version_trame'], t['redaction_le'], t['relecteur']), (t['droit'], 1, '2026-12-18', ''))
                self.assertTrue(t['trame_structure'] and t['nouveau56108'])
                self.assertIn('expérimentale', t['portee'])
                self.assertIn(t['categorie'], lib.CATEGORIES)
                q = D.qualification(t)
                self.assertEqual((q['etat_initial'], q['valide_par'], q['selection_assistee']), ('draft', '', False))
                self.assertTrue(t['titre'] and t['resume']['fr'] and t['resume']['en'] and t['mots'])

    def test_sources_datees_ou_a_verifier(self):
        for t in CA.TEMPLATES:
            with self.subTest(trame=t['id']):
                self.assertTrue(t['sources'])
                for s in t['sources']:
                    self.assertTrue('vérifié le 2026-12-18' in s or 'à vérifier' in s.lower(), s)

    def test_formulaires_officiels_nommes_sans_libelle_reproduit(self):
        for ident, numero in FORMULAIRES.items():
            t = next(x for x in CA.TEMPLATES if x['id'] == ident)
            texte = '\n'.join(t['texte'])
            self.assertIn('OFFICIAL FORM: prepare the final document on Form %s' % numero, texte)
            self.assertIn(numero, t['formulaire_officiel'])
        protocole = next(x for x in CA.TEMPLATES if x['id'] == 'qc_protocole_instance')
        self.assertIn('formulaire de la Cour en vigueur', '\n'.join(protocole['texte']))

    def test_mentions_dans_la_langue_de_la_trame(self):
        for t in CA.TEMPLATES:
            texte = '\n'.join(t['texte'])
            with self.subTest(trame=t['id']):
                if t['langue'] == 'en':
                    self.assertNotIn('[À COMPLÉTER', texte)
                    self.assertNotIn('[À VÉRIFIER', texte)
                else:
                    self.assertNotIn('[TO BE', texte)


class Questionnaires(unittest.TestCase):
    def test_cles_sont_des_trames_et_groupes_connus(self):
        ids = {t['id'] for t in CA.TEMPLATES}
        self.assertEqual(set(CA.QUESTIONS), ids)
        for ident, spec in CA.QUESTIONS.items():
            with self.subTest(trame=ident):
                t = next(x for x in CA.TEMPLATES if x['id'] == ident)
                vars_ = {k for k, _, _ in t['variables']}
                clauses = {k for k, *_ in t['clauses']}
                self.assertTrue(set(spec['groupes']) <= vars_, set(spec['groupes']) - vars_)
                self.assertTrue(set(spec['groupes'].values()) <= set(Q.LIBELLES_GROUPES))
                self.assertTrue(set(spec['aides']) <= vars_ | clauses)
                self.assertTrue(set(spec['roles']) <= vars_)
                self.assertTrue(set(spec['roles'].values()) <= set(Q.ROLES_LIBELLES))
                self.assertTrue(set(spec['parties']) <= vars_)

    def test_signataires_pour_les_contrats(self):
        for ident in ('qc_contrat_travail', 'qc_bail_commercial', 'on_employment_agreement', 'on_commercial_lease', 'qc_petites_creances'):
            ajouts = CA.QUESTIONS[ident]['ajouts']
            self.assertTrue(any(a['id'] == 'signataires' and a['bloquant_signature'] for a in ajouts), ident)

    def test_questionnaire_derive_une_fois_branche(self):
        """Simule le branchement (BUILTIN et QUESTIONS) sans modifier les modules : le questionnaire natif se dérive et se valide."""
        builtin = {t['id']: t for t in CA.TEMPLATES}
        with patch.dict(lib.BUILTIN, builtin), patch.dict(BD.QUESTIONS, CA.QUESTIONS):
            for ident in builtin:
                with self.subTest(trame=ident):
                    t = lib._build(ident, None)
                    s = Q.deriver(t, requis=D.qualification(t)['champs_requis'])
                    champs = {c['id']: c for c in s['champs']}
                    self.assertEqual(s['systeme_juridique'], t['droit'])
                    self.assertTrue(set(CA.QUESTIONS[ident]['groupes']) <= set(champs))
                    for k, g in CA.QUESTIONS[ident]['groupes'].items():
                        self.assertEqual(champs[k]['groupe'], g, k)
                    for k in CA.QUESTIONS[ident]['parties']:
                        self.assertTrue(champs[k]['bloquant_signature'], k)


class Rendu(unittest.TestCase):
    def test_chaque_trame_rendue_en_word_sans_balise_restante(self):
        for t in CA.TEMPLATES:
            for etat in (True, False):
                with self.subTest(trame=t['id'], clauses=etat):
                    data = {**valeurs(t), **drapeaux(t, etat)}
                    paras = lib.render(t, lib.values_for(t, data), lib.flags_for(t, data))
                    texte = lib.plain_text(paras)
                    self.assertNotIn('{{', texte)
                    self.assertNotIn('[[', texte)
                    self.assertIn('Valeur fictive', texte)
                    docx = lib.build_docx(paras, t['langue'], systeme=t['droit'])
                    with zipfile.ZipFile(io.BytesIO(docx)) as z:
                        xml = z.read('word/document.xml').decode('utf-8')
                        styles = z.read('word/styles.xml').decode('utf-8')
                    self.assertNotIn('{{', xml)
                    self.assertNotIn('[[', xml)
                    self.assertIn('fr-CA' if t['langue'] == 'fr' else 'en-CA', styles)   # étiquette de langue canadienne
                    self.assertEqual(Q.controler_docx(docx, paras), [])

    def test_variable_vide_signalee_a_completer(self):
        t = next(x for x in CA.TEMPLATES if x['id'] == 'on_statement_of_claim')
        texte = lib.plain_text(lib.render(t, lib.values_for(t, {}), lib.flags_for(t, {})))
        self.assertIn('[TO BE COMPLETED: Plaintiff]', texte)
        self.assertIn('Plaintiff', lib.missing_mentions(t, texte))


if __name__ == '__main__':
    unittest.main()

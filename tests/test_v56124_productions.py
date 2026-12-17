"""5.6.124 — audit de la 5.6.123, lot A2 « fiabilité des productions juridiques » : B123-04 (juridictions à nom composé), B123-05
(question de fond jamais traitée en acte simple), B123-06 (juridiction et RG d'une même instance), B123-07 (champs à compléter),
B123-13 (cession jamais prise pour un acte simple de société). Aucun modèle, aucun réseau ; pièces fictives (ZORVAL, MARTIN, DOS-001)."""
import unittest

from agent import parcours5614 as PA, procedure56123 as PR
from agent.blancs56122 import champs_non_completes


class Juridictions(unittest.TestCase):
    def test_noms_composes_reconnus_en_entier(self):
        cas = {
            'Tribunal judiciaire de Bourg en Bresse\nRG 24/12345': ('tribunal judiciaire de bourg-en-bresse', 'Tribunal judiciaire de Bourg-en-Bresse'),
            'TRIBUNAL JUDICIAIRE DE SAINT ÉTIENNE, 2e chambre\nRG 24/00001': ('tribunal judiciaire de saint-etienne', 'Tribunal judiciaire de Saint-Étienne'),
            "Cour d'appel de Aix en Provence, chambre 1-2\nRG 25/00001": ("cour d'appel d'aix-en-provence", "Cour d'appel d'Aix-en-Provence"),
            'Tribunal de commerce de La Roche sur Yon\nRG 24/00002': ('tribunal de commerce de la roche-sur-yon', 'Tribunal de commerce de La Roche-sur-Yon'),
            "Cour administrative d'appel de Lyon\nRG 24/00003": ("cour administrative d'appel de lyon", "Cour administrative d'appel de Lyon"),
            'Tribunal judiciaire de Lyon statuant en référé\nRG 24/01234': ('tribunal judiciaire de lyon', 'Tribunal judiciaire de Lyon'),
        }
        for texte, (plie, officiel) in cas.items():
            with self.subTest(texte=texte):
                r = PR.reperes([('Assignation.pdf', texte)])
                self.assertEqual((r['juridiction'], r['juridiction_officielle']), (plie, officiel))

    def test_nom_compose_inconnu_a_confirmer_jamais_tronque(self):
        r = PR.reperes([('Assignation.pdf', 'Tribunal judiciaire de Fictiville sur Mer\nRG 24/12345')])
        self.assertNotIn('juridiction', r)
        self.assertEqual(r['instances_a_confirmer'][0]['juridiction_officielle'], 'Tribunal judiciaire de fictiville sur mer')


class Instances(unittest.TestCase):
    def test_tj_sans_rg_et_appel_avec_rg_jamais_melanges(self):
        r = PR.reperes([('Jugement.pdf', 'Tribunal judiciaire de Lyon — jugement du 3 mars 2025 (aucun numéro lisible)'),
                        ('Avis de fixation.pdf', "Cour d'appel de Lyon — avis de fixation — RG 26/00123")])
        self.assertEqual((r['juridiction'], r['rg'], r['source_rg']), ("cour d'appel de lyon", '26/00123', 'Avis de fixation.pdf'))

    def test_deux_instances_completes_a_confirmer(self):
        r = PR.reperes([('Assignation.pdf', 'Tribunal judiciaire de Lyon\nRG 24/01234'),
                        ('Déclaration d’appel.pdf', "Cour d'appel de Lyon\nRG 26/00123")])
        self.assertNotIn('juridiction', r)
        self.assertNotIn('rg', r)
        self.assertEqual({c['rg'] for c in r['instances_a_confirmer']}, {'24/01234', '26/00123'})

    def test_juridiction_et_rg_lus_ensemble(self):
        inst = PR.resoudre_instance(PR.reperes_par_piece([('Assignation.pdf', 'Tribunal judiciaire de Lyon\nRG 24/01234'),
                                                          ('Conclusions.pdf', 'Tribunal judiciaire de Lyon, RG 24/01234')]))
        self.assertEqual((inst['etat'], inst['juridiction'], inst['rg'], inst['sources']),
                         ('identifie', 'tribunal judiciaire de lyon', '24/01234', ['Assignation.pdf', 'Conclusions.pdf']))


class Classification(unittest.TestCase):
    def test_table_de_l_audit(self):
        cas = {
            'Rédige une acceptation de désistement': 'procedure_simple',
            'Prépare un acte de constitution': 'procedure_simple',
            'Rédige un bordereau de pièces': 'procedure_simple',
            'Conteste la responsabilité du client et demande un désistement': '',
            'Prépare des conclusions contestant la validité du protocole': 'conclusions',
            "Rédige un PV d'approbation des comptes standard": 'societe_simple',
            "Rédige une décision d'associés avec contestation de la répartition des bénéfices": '',
            'Rédige des conclusions contestant la responsabilité et demandant un désistement': 'conclusions',
        }
        for texte, attendu in cas.items():
            with self.subTest(texte=texte):
                self.assertEqual(PA.detect(texte), attendu)
                self.assertNotIn(PA.detect(texte), ('procedure_simple', 'societe_simple') if attendu not in ('procedure_simple', 'societe_simple') else ())

    def test_cession_jamais_acte_simple_de_societe(self):
        for texte in ('Rédige un contrat de cession avec un pouvoir de représentation',
                      'Prépare la cession de parts sociales et le procès-verbal d’agrément',
                      'Rédige la garantie d’actif et de passif et la procuration du cédant'):
            with self.subTest(texte=texte):
                self.assertFalse(PR.detecter_societe(texte))
                self.assertNotEqual(PA.detect(texte), 'societe_simple')
        self.assertEqual(PA.detect('Rédige un contrat de cession avec un pouvoir de représentation'), 'acte')


class ChampsACompleter(unittest.TestCase):
    def test_formes_detaillees_reconnues(self):
        texte = ('Devant le tribunal [À COMPLÉTER : numéro RG], créance de [À COMPLÉTER : montant de la créance], signifiée le '
                 '[À VÉRIFIER : date de signification] ; [À CONFIRMER] ; [TBD] ; [XXX] ; [●] ; [...].')
        self.assertEqual(len(champs_non_completes(texte)), 8)
        self.assertEqual(champs_non_completes('Conclusions complètes, article 700 du code de procédure civile.'), [])

    def test_vérifier_avant_remise_bloque_un_livrable_incomplet(self):
        from agent import controle_envoi56122 as HV7
        constats = HV7._mentions('Le tribunal est saisi sous le n° [À COMPLÉTER : numéro RG].', 'dans le message')
        self.assertEqual([(c['code'], c['gravite']) for c in constats][:1], [('champs_a_completer', 'bloquant')])


class Quebec(unittest.TestCase):
    """5.6.124 (demande de l'avocat) : tribunaux et numéros de dossier québécois ; montants en dollars masqués."""

    def test_tribunaux_et_numeros_de_dossier(self):
        cas = {
            'COUR SUPÉRIEURE\n(Chambre civile)\nDISTRICT DE MONTRÉAL\nN° : 500-17-123456-241':
                ('Cour supérieure (chambre civile), district de Montréal', '500-17-123456-241'),
            'Cour du Québec (chambre civile), district de Trois-Rivières — No 400-22-004567-259':
                ('Cour du Québec (chambre civile), district de Trois-Rivières', '400-22-004567-259'),
            "Cour d'appel du Québec — 200-09-010101-251": ("Cour d'appel du Québec", '200-09-010101-251'),
            'TRIBUNAL ADMINISTRATIF DU LOGEMENT, dossier 750-12-000001-241': ('Tribunal administratif du logement', '750-12-000001-241'),
        }
        for texte, (officiel, numero) in cas.items():
            with self.subTest(texte=texte):
                r = PR.reperes([('Pièce.pdf', texte)])
                self.assertEqual((r['juridiction_officielle'], r['rg']), (officiel, numero))

    def test_district_inconnu_a_confirmer(self):
        r = PR.reperes([('Pièce.pdf', 'Cour supérieure, district de Fictiveville\n500-17-123456-241')])
        self.assertNotIn('juridiction', r)
        self.assertTrue(r['instances_a_confirmer'])

    def test_montants_en_dollars_et_numero_qc_masques(self):
        from agent.pseudo540 import Pseudonymizer
        from agent.requete_pseudo56124 import pseudonymiser
        texte = ('Dossier 500-17-123456-241 : loyer de 12 000 $ par an, pénalité de 3 500,50 $ CA, frais de 1 200 CAD, US$ 5,000.00, '
                 '800 dollars canadiens ; article 1619 C.c.Q., RLRQ, TAL.')
        p = Pseudonymizer({}, known=[], montants=True)
        sortie = p.apply(texte)
        for interdit in ('500-17-123456-241', '12 000', '3 500,50', '1 200', '5,000.00', '800 dollars'):
            self.assertNotIn(interdit, sortie)
        self.assertEqual(p.restore(sortie), texte)                              # rétabli dans la réponse
        requete = pseudonymiser({}, texte)['requete']
        self.assertIn('article 1619 C.c.Q., RLRQ, TAL.', requete)
        self.assertNotIn('12 000', requete)


if __name__ == '__main__':
    unittest.main()

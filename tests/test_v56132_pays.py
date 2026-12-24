"""5.6.132 : pays ouverts (BE, CH, DE, ES, FI, GB-EAW, CA-ON, CA-FED).

Chaque date attendue est calculée à la main ; le raisonnement est en commentaire. Le jour de départ n'est jamais compté.
"""
import unittest
import uuid

import test_v56121_facturation as TFA
from dates_relatives import jour
from agent import delais132 as D, facturation5653 as fact, fiscal_pack56121 as FP, juridiction56120 as J, packs56121 as P, web5653

PAYS = ('BE', 'CH', 'DE', 'ES', 'FI', 'GB-EAW', 'CA-ON', 'CA-FED')
TAUX = {'BE': '21', 'CH': '8.1', 'DE': '19', 'ES': '21', 'FI': '25.5', 'GB-EAW': '20', 'CA-ON': '13', 'CA-FED': '5'}


class Dates(unittest.TestCase):
    def verifier(self, cas):
        for cle, depart, region, attendu in cas:
            with self.subTest(regle=cle, depart=depart, region=region):
                r = D.calculer(None, cle, depart, region)
                self.assertEqual(r['date'], attendu, (r['etapes'], r['a_verifier']))
                self.assertTrue(r['etapes'])
                self.assertTrue(r['source'])
                self.assertTrue(r['lue_le'])
                self.assertTrue(any('non relue par un avocat du pays : à vérifier' in x for x in r['a_verifier']), r['a_verifier'])

    def dit(self, r, mot):
        self.assertTrue(any(mot in x for x in r['etapes'] + r['a_verifier']), '%r absent de %r' % (mot, r))

    def test_belgique(self):
        self.verifier([
            # vacances judiciaires (1er juillet - 31 août) : 1/7 + 1 mois = 1/8, né et terminé pendant les vacances -> 15 septembre
            ('BE/appel', '2026-07-01', '', '2026-09-15'),
            # 31/7 + 1 mois = 31/8, encore dans les vacances -> 15 septembre
            ('BE/appel', '2026-07-31', '', '2026-09-15'),
            # 1/8 + 1 mois = 1/9 : terminé après les vacances, aucune prorogation ; mardi
            ('BE/appel', '2026-08-01', '', '2026-09-01'),
            # 30/6 : le départ précède les vacances, 30/7 est un jeudi ; pas de prorogation
            ('BE/appel', '2026-06-30', '', '2026-07-30'),
            # bissextile : 31/1/2028 + 1 mois = 29/2/2028 (mardi)
            ('BE/appel', '2028-01-31', '', '2028-02-29'),
            # report : 1/4 + 1 mois = 1/5 (vendredi, fête du Travail) -> samedi 2, dimanche 3 -> lundi 4
            ('BE/opposition', '2026-04-01', '', '2026-05-04'),
            # 21/4 + 3 mois = 21/7 (fête nationale, mardi) -> mercredi 22 ; la prorogation ne joue pas, le départ est en avril
            ('BE/cassation', '2026-04-21', '', '2026-07-22'),
            # dix ans depuis un 29 février : 28/2/2026
            ('BE/prescription', '2016-02-29', '', '2026-02-28'),
        ])
        self.dit(D.calculer(None, 'BE/appel', '2026-07-01'), '15')
        self.dit(D.calculer(None, 'BE/appel', '2026-06-30'), 'par prudence')

    def test_suisse(self):
        self.verifier([
            # 20/12 : suspension 18/12 - 2/1 ; jour 1 = 3/1/2027, jour 29 = 31/1 (dimanche au jour 29), jour 30 = 1/2 (lundi)
            ('CH/appel', '2026-12-20', 'VD', '2027-02-01'),
            # Pâques 28/3/2027 : suspension 21/3 - 4/4 ; 11/3 à 20/3 = 10 jours, puis 5/4 = jour 11, jour 30 = 24/4 (samedi) -> lundi 26
            ('CH/appel', '2027-03-10', 'VD', '2027-04-26'),
            # 15/7 - 15/8 : 2/7 à 14/7 = 13 jours, 16/8 = jour 14, jour 30 = 1/9
            ('CH/appel', '2026-07-01', 'VD', '2026-09-01'),
            # piège : procédure sommaire, aucune suspension ; 20/12 + 10 = 30/12
            ('CH/appel_sommaire', '2026-12-20', 'VD', '2026-12-30'),
            # bissextile : 10/2/2028 + 30 = 11/3 (29 jours en février), samedi -> lundi 13
            ('CH/tribunal_federal', '2028-02-10', 'VD', '2028-03-13'),
            # 11/7 à 14/7 = 4 jours, 16/8 = jour 5, jour 30 = 10/9 : jeudi du Jeûne genevois -> 11/9 à Genève, 10/9 dans le canton de Vaud
            ('CH/appel', '2026-07-10', 'GE', '2026-09-11'),
            ('CH/appel', '2026-07-10', 'VD', '2026-09-10'),
        ])
        # sans suspension : 10/7 + 30 = 9/8 (dimanche) -> lundi 10
        self.assertEqual(D.calculer(None, 'CH/appel', '2026-07-10', 'VD', {'suspension': False})['date'], '2026-08-10')

    def test_allemagne(self):
        self.verifier([
            # 31/1 + 1 mois = 28/2/2026 (samedi) -> lundi 2/3
            ('DE/appel', '2026-01-31', 'BY', '2026-03-02'),
            # bissextile : 29/2/2028 (mardi)
            ('DE/appel', '2028-01-31', 'BY', '2028-02-29'),
            # 6/12 + 1 mois = 6/1 : Heilige Drei Könige, férié en Bavière -> 7/1 ; ouvrable à Berlin et sans Land connu
            ('DE/appel', '2026-12-06', 'BY', '2027-01-07'),
            ('DE/appel', '2026-12-06', 'BE', '2027-01-06'),
            ('DE/appel', '2026-12-06', '', '2027-01-06'),
            # 11/12 + 2 semaines = 25/12 (Noël, vendredi) -> 26 (samedi, férié), 27 (dimanche) -> lundi 28
            ('DE/opposition', '2026-12-11', 'BY', '2026-12-28'),
            # §§ 195 et 199 BGB : départ à la fin de 2024, trois ans -> 31/12/2027 (vendredi)
            ('DE/prescription', '2024-05-10', 'BY', '2027-12-31'),
        ])
        self.dit(D.calculer(None, 'DE/appel', '2026-12-06'), 'fériés nationaux')
        self.dit(D.calculer(None, 'DE/appel', '2026-12-06', 'inconnu'), 'fériés nationaux')
        self.assertEqual(len(P.regions('DE')), 16)

    def test_espagne(self):
        self.verifier([
            # 24/12 au 6/1 inhábiles ; 7/1 = jour 1 ... 20 jours ouvrables -> 3/2/2027
            ('ES/apelacion', '2026-12-23', 'MD', '2027-02-03'),
            # 30/7 : le 31/7 = jour 1, août inhábil ; 1/9 = jour 2 (mardi) ... jour 20 = vendredi 25/9
            ('ES/apelacion', '2026-07-30', 'MD', '2026-09-25'),
            # 30/4 : 1/5 férié, 2 et 3 fin de semaine ; 4, 5, 6, 7, 8/5 = cinq jours ouvrables
            ('ES/reposicion', '2026-04-30', '', '2026-05-08'),
            # 5/10 : 6, 7, 8, 9 = quatre jours ; lundi 12/10 férié national ; 13 = cinquième
            ('ES/reposicion', '2026-10-05', '', '2026-10-13'),
            # bissextile : 25/2/2028 (vendredi) ; 28, 29/2, 1, 2, 3/3
            ('ES/reposicion', '2028-02-25', '', '2028-03-03'),
            # cinq ans depuis le 29/2/2024 : 28/2/2029
            ('ES/prescription', '2024-02-29', '', '2029-02-28'),
        ])

    def test_finlande(self):
        self.verifier([
            # 31/1 + 7 = 7/2/2028 (lundi)
            ('FI/intention', '2028-01-31', '', '2028-02-07'),
            # 6/11 + 30 = 6/12 : fête de l'Indépendance et dimanche -> lundi 7
            ('FI/appel', '2026-11-06', '', '2026-12-07'),
            # bissextile : 10/2/2028 + 30 = 11/3 (samedi) -> lundi 13
            ('FI/appel', '2028-02-10', '', '2028-03-13'),
            # 27/10 + 60 = 26/12 (samedi, second jour de Noël) -> lundi 28
            ('FI/kko', '2026-10-27', '', '2026-12-28'),
            # piège, loi 150/1930 § 5 : veille de la Saint-Jean. 26/5 + 30 = 25/6/2027 (vendredi, juhannusaatto) -> lundi 28
            ('FI/appel', '2027-05-26', '', '2027-06-28'),
            # 24/4 + 7 = 1/5 (vendredi, vappu) -> lundi 4
            ('FI/intention', '2026-04-24', '', '2026-05-04'),
            ('FI/prescription', '2028-02-29', '', '2031-02-28'),
        ])

    def test_angleterre(self):
        self.verifier([
            # CPR 2.8, exemple de la règle : signifié le 2 octobre, 14 jours -> 16 octobre
            ('GB-EAW/defence', '2026-10-02', '', '2026-10-16'),
            # exemple de la règle : audience du vendredi 20 octobre, trois jours francs -> lundi 16
            ('GB-EAW/avis_audience', '2028-10-20', '', '2028-10-16'),
            # exemple de la règle : audience du lundi 20 octobre, fin de semaine non comptée -> mardi 14
            ('GB-EAW/avis_audience', '2025-10-20', '', '2025-10-14'),
            # 4/12 + 21 = 25/12 (vendredi) ; 26 samedi, 27 dimanche, 28 jour de remplacement du Boxing Day -> mardi 29
            ('GB-EAW/appel', '2026-12-04', '', '2026-12-29'),
            # bissextile : 15/2/2028 + 14 = 29/2 (mardi)
            ('GB-EAW/defence', '2028-02-15', '', '2028-02-29'),
            ('GB-EAW/prescription', '2020-02-29', '', '2026-02-28'),
        ])

    def test_canada_federal(self):
        self.verifier([
            # Cour d'appel fédérale : juillet et août non comptés. 21 au 30/6 = 10 jours, 1/9 = jour 11, jour 30 = 20/9 (lundi en 2027)
            ('CA-FED/appel', '2027-06-20', '', '2027-09-20'),
            # même calcul en 2026 : le 20/9 est un dimanche -> lundi 21
            ('CA-FED/appel', '2026-06-20', '', '2026-09-21'),
            # 2/12 + 30 = 1/1/2027 (férié) -> samedi 2 : le samedi n'est pas férié selon la Loi d'interprétation ; date prudente et avertissement
            ('CA-FED/controle_judiciaire', '2026-12-02', '', '2027-01-02'),
            # bissextile : 31/1/2028 + 30 = 1/3
            ('CA-FED/controle_judiciaire', '2028-01-31', '', '2028-03-01'),
            # 21/6 + 10 = 1/7 (fête du Canada) -> 2/7
            ('CA-FED/appel_interlocutoire', '2026-06-21', '', '2026-07-02'),
            # Cour suprême : juillet non compté, 1/8 = jour 1, jour 60 = 29/9
            ('CA-FED/csc_autorisation', '2026-07-10', '', '2026-09-29'),
            # 2/8 = jour 1, jour 60 = 30/9 (vérité et réconciliation, férié fédéral) -> 1/10
            ('CA-FED/csc_autorisation', '2026-08-01', '', '2026-10-01'),
        ])
        self.dit(D.calculer(None, 'CA-FED/controle_judiciaire', '2026-12-02'), 'samedi')

    def test_ontario(self):
        self.verifier([
            # 1/10 + 20 = 21/10 (mercredi)
            ('CA-ON/defense', '2026-10-01', '', '2026-10-21'),
            # piège, r. 3.01 (1) b) : sept jours ou moins, jours fermés non comptés. 23, 24, (25, 26, 27, 28 fermés), 29, 30, 31, (1, 2, 3/1), 4, 5/1
            ('CA-ON/appel_interlocutoire', '2026-12-22', '', '2027-01-05'),
            # 25/11 + 30 = 25/12 ; 26 samedi, 27 dimanche, 28 lundi de remplacement -> mardi 29
            ('CA-ON/appel', '2026-11-25', '', '2026-12-29'),
            # bissextile : 31/1/2028 + 30 = 1/3
            ('CA-ON/appel', '2028-01-31', '', '2028-03-01'),
            # 26/1 + 20 = 15/2/2027 (jour de la Famille, troisième lundi) -> mardi 16
            ('CA-ON/defense', '2027-01-26', '', '2027-02-16'),
            ('CA-ON/prescription', '2024-02-29', '', '2026-02-28'),
        ])

    def test_modules_sans_calcul_inchanges(self):   # France et Québec : date brute, sans report ni étape nouvelle
        fiches, erreurs = D.catalogue()
        self.assertEqual(erreurs, [])
        vus = 0
        for cle, (m, r, _) in fiches.items():
            if m['code'] in ('FR', 'CA-QC'):
                vus += 1
                self.assertFalse(D.reglage(m, r), cle)
                res = D.calculer(None, cle, '2026-07-10')
                self.assertEqual(res['date'], res['date_brute'], cle)
        self.assertGreater(vus, 0)

    def test_regles_sourcees_et_datees(self):
        fiches, _ = D.catalogue()
        for cle, (m, r, _) in fiches.items():
            if m['code'] in PAYS:
                with self.subTest(regle=cle):
                    self.assertTrue(all(u.startswith('https://') for u in D.sources_regle(m, r)) and D.sources_regle(m, r))
                    self.assertRegex(r.get('lue_le') or m['edition'], r'^\d{4}-\d{2}-\d{2}$')


class Packs(unittest.TestCase):
    def test_pack_valide_ouvert_et_non_relu(self):
        for code in PAYS:
            with self.subTest(pays=code):
                res = P.charger(code)
                self.assertTrue(res['valide'] and P._complet(res), res.get('erreurs'))
                self.assertEqual((res['pack']['niveau'], res['pack']['relecture']['statut']), ('ouvert', 'non relu'))
                m = P.piece(None, code, 'metier.json')
                self.assertEqual(m['taxes']['taux_standard'], TAUX[code])
                self.assertTrue(m['taxes']['source'].startswith('https://'))
                self.assertTrue(m['facture']['mentions'] and m['facture']['reference_controle'].startswith('https://'))
                self.assertEqual(m['delais_procedure']['statut'], 'renvoi')
                self.assertTrue(m['registres'])
                self.assertGreaterEqual(len(res['pack']['trames']), 7)
                self.assertTrue((D.BASE / (code + '.json')).is_file())


class Droit(TFA.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def regler(self, code):
        J.ensure_schema(self.desk)
        J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': code, 'version': J._etat(self.desk)['version'],
                                                                             'cle': uuid.uuid4().hex, 'confirme': True})

    def brouillon(self):
        return fact.prepare(self.desk, *TFA.AVOCAT, 'facture', TFA.MID, {'sous_type': 'libre', 'date_prestation': jour(0).isoformat(), 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1', 'prix_unitaire_ht': '1000'}]}, '')

    def test_cabinet_belge_21_pour_cent_sans_controle_francais_ni_barriere(self):
        self.regler('BE')
        self.assertFalse(J.cadrage_seulement('BE') or J.controles_francais(self.desk))
        d = self.brouillon()
        fis = d['snapshot']['fiscal']
        self.assertEqual((d['snapshot']['totaux']['tva_cents'], fis['taxe_pack']['taux'], fis['bloquants']), (21000, '21', []))
        self.assertIn(FP.VERIFIER_OUVERT, fis['avertissements'])
        self.assertEqual(fact.check(self.desk, *TFA.AVOCAT, d['id'])['bloquants'], [])
        d = fact.approve(self.desk, *TFA.AVOCAT, d['id'], fact.get(self.desk, d['id'])['version'])
        self.assertTrue(fact.issue(self.desk, *TFA.AVOCAT, d['id'], 'emission-' + uuid.uuid4().hex)['number'])
        html = web5653.page(self.desk, {}, '/p', {'HTTP_X_AXIORHUB_USER': TFA.ADMIN[0], 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}, {'vue': 'reglages'})
        self.assertIn('data-fp132-mentions', html)
        self.assertIn('data-fp132-reduits', html)
        self.assertNotIn('SIREN', html)

    def test_profil_de_chaque_pays_ouvert(self):
        for code in PAYS:
            with self.subTest(pays=code):
                interne = 'UK-EAW' if code == 'GB-EAW' else code
                p = J.profil_du_droit(interne)
                self.assertTrue(J.droit_ouvert(interne) and not J.cadrage_seulement(interne))
                self.assertEqual([t['taux'] for t in p['taxes']], [TAUX[code]])
                self.assertIn('à vérifier', J.note_droit(interne))
                self.regler(interne)
                self.assertEqual(self.brouillon()['snapshot']['fiscal']['bloquants'], [])

    def test_france_quebec_etats_unis_et_autres_provinces_inchanges(self):
        for code in ('FR', 'CA-QC'):
            self.assertFalse(J.droit_ouvert(code) or J.cadrage_seulement(code) or J.sans_modules_nationaux(code), code)
        self.assertNotEqual(self.brouillon()['snapshot']['fiscal']['regime'], 'pack')
        self.regler('CA-QC')
        self.assertEqual(self.brouillon()['snapshot']['fiscal']['regime'], 'taxes_ca')
        for code in ('US', 'CA-BC', 'CA-AB'):
            self.assertTrue(J.cadrage_seulement(code) and not J.droit_ouvert(code), code)
        self.regler('US')
        self.assertIn(FP.CONFIRMATION, self.brouillon()['snapshot']['fiscal']['bloquants'])


if __name__ == '__main__':
    unittest.main()

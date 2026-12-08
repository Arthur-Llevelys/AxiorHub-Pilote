"""5.6.119 (C8.3) : impôt latent par enveloppe (``impot_latent56119``) — calcul par le code, estimation indicative.

Cas FICTIFS par enveloppe (compte-titres, PEA, assurance-vie, PER), montants calculés à la main ; ancienneté de part et d'autre de chaque seuil
atteignable en 2026 (cinq ans du PEA, huit ans de l'assurance-vie), seuil de 150 000 €, barème périmé signalé avant tout calcul, cas non
couverts refusés, arrondis au centime (demi-centime au-dessus), exports Word et tableur. Aucun réseau, aucun modèle.
"""
import csv
from datetime import date
from decimal import Decimal
import io
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from agent import impot_latent56119 as I, membres5650
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

DU = '2026-12-15'


def calc(**e):
    base = {'type': 'cto', 'libelle': 'Enveloppe fictive DURAND', 'ouverture': '2020-01-10', 'versements': '10000', 'valeur': '15000', 'option': 'forfaitaire'}
    base.update(e)
    return I.calculer([base], DU)['enveloppes'][0]


def montants(r):
    return {x['libelle']: Decimal(x['montant']) for x in r['lignes']}


def refus(**e):
    try:
        calc(**e)
    except Stop as ex:
        return str(ex)
    raise AssertionError('aucun refus pour %r' % e)


class CompteTitres(unittest.TestCase):
    def test_prelevement_forfaitaire(self):
        r = calc()
        self.assertEqual(r['plus_value'], '5000.00')
        self.assertEqual(montants(r), {'Impôt sur le revenu (prélèvement forfaitaire)': Decimal('640.00'), 'CSG': Decimal('530.00'),
                                       'CRDS': Decimal('25.00'), 'Prélèvement de solidarité': Decimal('375.00')})
        self.assertEqual((r['impot_revenu'], r['prelevements_sociaux'], r['total']), ('640.00', '930.00', '1570.00'))

    def test_bareme_au_taux_marginal_avec_hypothese(self):
        r = calc(option='bareme', tmi='30', ouverture='2019-03-01')
        self.assertEqual(r['impot_revenu'], '1500.00')
        self.assertTrue(any('taux marginal indiqué (30 %)' in h for h in r['hypotheses']))

    def test_bareme_titres_avant_2018_non_couvert(self):
        self.assertEqual(refus(option='bareme', tmi='30', ouverture='2017-12-31'), 'cto_titres_avant_2018_bareme')
        self.assertEqual(calc(ouverture='2017-12-31')['impot_revenu'], '640.00')      # forfaitaire : pas d'abattement, couvert

    def test_moins_value_aucun_impot(self):
        r = calc(valeur='8000')
        self.assertEqual((r['total'], r['lignes']), ('0.00', []))
        self.assertTrue(any('Moins-value' in h for h in r['hypotheses']))


class PEA(unittest.TestCase):
    def test_seuil_de_cinq_ans(self):
        cinq = calc(type='pea', ouverture='2021-12-15', versements='20000', valeur='21000')       # cinq ans révolus le jour même
        quatre = calc(type='pea', ouverture='2021-12-16', versements='20000', valeur='21000')     # un jour de moins
        self.assertEqual((cinq['anciennete_annees'], quatre['anciennete_annees']), (5, 4))
        self.assertEqual(cinq['impot_revenu'], '0.00')
        self.assertTrue(any('exonéré' in x['libelle'] for x in cinq['lignes']))
        self.assertEqual(quatre['impot_revenu'], '128.00')
        for r in (cinq, quatre):
            self.assertEqual(r['prelevements_sociaux'], '186.00')                              # 10,6 + 0,5 + 7,5 = 18,6 %

    def test_pea_avant_2018_non_couvert(self):
        self.assertEqual(refus(type='pea', ouverture='2017-06-01'), 'pea_avant_2018')

    def test_arrondis_au_centime_demi_centime_au_dessus(self):
        r = calc(type='pea', ouverture='2023-01-01', versements='100', valeur='101')      # gain : 1,00 €
        self.assertEqual(montants(r), {'Impôt sur le revenu (clôture avant cinq ans, prélèvement forfaitaire)': Decimal('0.13'),
                                       'CSG': Decimal('0.11'), 'CRDS': Decimal('0.01'), 'Prélèvement de solidarité': Decimal('0.08')})
        r = calc(type='pea', ouverture='2023-01-01', versements='1000', valeur='2000.12')
        self.assertEqual(montants(r)['CSG'], Decimal('106.01'))
        self.assertEqual(montants(r)['Prélèvement de solidarité'], Decimal('75.01'))
        self.assertEqual(r['impot_revenu'], '128.02')


class AssuranceVie(unittest.TestCase):
    AV = {'type': 'assurance_vie', 'versements': '100000', 'valeur': '120000'}

    def av(self, **e):
        return calc(**dict(self.AV, **e))

    def test_moins_de_huit_ans(self):
        r = self.av(ouverture='2018-12-16')
        self.assertEqual(r['anciennete_annees'], 7)
        self.assertEqual(r['impot_revenu'], '2560.00')
        self.assertEqual(montants(r)['CSG'], Decimal('1840.00'))                      # 9,2 % : produits d'assurance-vie
        self.assertEqual(r['prelevements_sociaux'], '3440.00')

    def test_huit_ans_abattement_selon_le_foyer(self):
        self.assertEqual(self.av(ouverture='2018-12-15', situation='seul')['impot_revenu'], '1155.00')     # (20 000 − 4 600) × 7,5 %
        self.assertEqual(self.av(ouverture='2018-12-15', situation='couple')['impot_revenu'], '810.00')    # (20 000 − 9 200) × 7,5 %
        self.assertEqual(refus(**dict(self.AV, ouverture='2018-12-15')), 'situation_requise')

    def test_seuil_de_150000_euros(self):
        r = self.av(ouverture='2018-01-10', versements='300000', valeur='360000', situation='seul')
        self.assertEqual(r['impot_revenu'], '5745.00')                                 # 25 400 × 7,5 % + 30 000 × 12,8 %
        self.assertEqual(r['prelevements_sociaux'], '10320.00')
        sous = self.av(ouverture='2018-01-10', versements='150000', valeur='180000', situation='seul')
        self.assertEqual(sous['impot_revenu'], '1905.00')                              # (30 000 − 4 600) × 7,5 % : tout sous le seuil

    def test_primes_avant_et_apres_le_27_septembre_2017(self):
        e = dict(ouverture='2010-05-01', versements='100000', valeur='130000', versements_avant_2017='60000', produits_avant_2017='25000')
        self.assertEqual(self.av(situation='seul', **e)['impot_revenu'], '1905.00')    # 400 × 7,5 % + 25 000 × 7,5 %
        self.assertEqual(self.av(situation='couple', **e)['impot_revenu'], '1560.00')  # crédit de l'abattement restant (4 200) sur les primes anciennes
        sans = dict(e)
        sans.pop('produits_avant_2017')
        self.assertEqual(refus(**dict(self.AV, situation='seul', **sans)), 'av_repartition_produits_requise')
        self.assertEqual(refus(**dict(self.AV, ouverture='2019-01-01', versements_avant_2017='1000')), 'av_primes_incoherentes')

    def test_bareme(self):
        self.assertEqual(self.av(ouverture='2018-12-15', situation='seul', option='bareme', tmi='30')['impot_revenu'], '4620.00')

    def test_produits_deja_soumis_aux_prelevements_sociaux(self):
        self.assertEqual(self.av(ouverture='2019-01-10', produits_deja_soumis_ps='5000')['prelevements_sociaux'], '2580.00')

    def test_contrat_ancien_non_couvert(self):
        self.assertEqual(refus(**dict(self.AV, ouverture='1997-12-31')), 'av_avant_1998')


class PER(unittest.TestCase):
    PER = {'type': 'per', 'ouverture': '2020-06-01', 'versements': '50000', 'valeur': '70000', 'versements_deduits': 'oui', 'tmi': '30'}

    def test_sortie_en_capital(self):
        r = calc(**self.PER)
        self.assertEqual(r['impot_revenu'], '17560.00')                                # 50 000 × 30 % + 20 000 × 12,8 %
        self.assertEqual(r['prelevements_sociaux'], '3720.00')                         # 18,6 % des seuls produits
        self.assertEqual(calc(**dict(self.PER, option='bareme'))['impot_revenu'], '21000.00')

    def test_cas_non_couverts_et_saisie(self):
        self.assertEqual(refus(**dict(self.PER, versements_deduits='non')), 'per_versements_non_deduits')
        self.assertEqual(refus(**dict(self.PER, valeur='40000')), 'per_moins_value')
        self.assertEqual(refus(**dict(self.PER, tmi='')), 'tmi_requis')
        self.assertEqual(refus(**dict(self.PER, tmi='25')), 'tmi_requis')


class Regles(unittest.TestCase):
    def test_bareme_perime_signale_avant_tout_calcul(self):
        with patch.object(I, 'calculer_enveloppe', side_effect=AssertionError('calcul lancé')):
            for du in ('2027-01-01', '2025-12-31'):
                with self.assertRaises(Stop) as ctx:
                    I.calculer([{'type': 'cto'}], du)
                self.assertEqual(str(ctx.exception), 'bareme_perime')
        self.assertTrue(I.etat_bareme(date(2027, 1, 2))['perime'])
        self.assertFalse(I.etat_bareme(date(2026, 12, 7))['perime'])
        self.assertIn('rien n’a été calculé', I.MESSAGES['bareme_perime'])

    def test_cas_non_couvert_refuse_avec_explication(self):
        with self.assertRaises(I.Refus) as ctx:
            I.calculer([{'type': 'cto', 'ouverture': '2020-01-01', 'versements': '1', 'valeur': '2', 'option': 'forfaitaire'},
                        {'type': 'livret_a', 'libelle': 'Livret fictif'}], DU)
        self.assertEqual(str(ctx.exception), 'type_inconnu')
        self.assertEqual(ctx.exception.detail, {'rang': 2, 'libelle': 'Livret fictif', 'non_couvert': True})
        for code in I.NON_COUVERTS:
            self.assertTrue(I.MESSAGES[code].startswith(('Non couvert', 'Type d’enveloppe non couvert')), code)

    def test_saisie(self):
        self.assertEqual(I.montant('12 500,50'), Decimal('12500.50'))
        self.assertEqual(I.montant(15000), Decimal('15000'))
        for v in ('abc', '-5', '1,234', '', None, '12.345'):
            with self.assertRaises(Stop, msg=v):
                I.montant(v)
        self.assertEqual(I.jour('15/12/2026'), date(2026, 12, 15))
        self.assertEqual(refus(ouverture='31/02/2020'), 'date_invalide')
        self.assertEqual(refus(ouverture='2026-12-16'), 'date_ouverture_future')
        self.assertEqual(refus(option=''), 'option_requise')
        self.assertEqual(I.anciennete(date(2020, 2, 29), date(2025, 2, 28)), 4)
        self.assertEqual(I.anciennete(date(2020, 2, 29), date(2025, 3, 1)), 5)

    def test_chaque_taux_a_sa_source_officielle_datee(self):
        for cle, (taux, sources) in I.TAUX.items():
            self.assertTrue(sources, cle)
            for s in sources:
                self.assertTrue(I.SOURCES[s][1].startswith('https://www.legifrance.gouv.fr/'), s)
        r = I.calculer([{'type': 'pea', 'ouverture': '2022-01-01', 'versements': '1000', 'valeur': '1500', 'option': 'forfaitaire'}], DU)
        for x in r['enveloppes'][0]['lignes']:
            self.assertTrue(x['articles'] and all(s['verifie_le'] == I.CHECKED_AT for s in x['sources']), x['libelle'])
        self.assertTrue(r['estimation_indicative'])
        self.assertIn('pas un conseil fiscal', r['avertissement'])

    def test_total_de_plusieurs_enveloppes(self):
        r = I.calculer([{'type': 'cto', 'ouverture': '2020-01-10', 'versements': '10000', 'valeur': '15000', 'option': 'forfaitaire'},
                        {'type': 'pea', 'ouverture': '2021-12-15', 'versements': '20000', 'valeur': '21000', 'option': 'forfaitaire'}], DU)
        self.assertEqual(r['total'], {'impot_revenu': '640.00', 'prelevements_sociaux': '1116.00', 'total': '1756.00'})


class Exports(unittest.TestCase):
    ENV = [{'type': 'cto', 'libelle': '=HYPERLINK("x")', 'ouverture': '2020-01-10', 'versements': '10000', 'valeur': '15000', 'option': 'forfaitaire'}]

    def test_tableur_neutralise_et_complet(self):
        brut = I.tableur(I.calculer(self.ENV, DU), 'DOS-001')
        self.assertTrue(brut.startswith('﻿'.encode('utf-8')))
        lignes = list(csv.reader(io.StringIO(brut.decode('utf-8-sig')), delimiter=';'))
        self.assertTrue(all(not c.startswith('=') for l in lignes for c in l))
        self.assertIn(["'=HYPERLINK(\"x\")", 'Impôt sur le revenu (prélèvement forfaitaire)', '5000,00', '12,8', '640,00',
                       I.SOURCES['cgi_200a'][0]], lignes)
        self.assertIn(['Total', 'Impôt latent estimé', '', '', '1570,00', ''], lignes)
        self.assertTrue(any('pas un conseil fiscal' in c for l in lignes for c in l))

    def test_word_avec_avertissement_et_sources(self):
        brut = I.word(I.calculer(self.ENV, DU), 'DOS-001')
        texte = zipfile.ZipFile(io.BytesIO(brut)).read('word/document.xml').decode('utf-8')
        for morceau in ('estimation indicative', 'pas un conseil fiscal', '640,00', '12,8 %', 'CGI, art. 200 A', 'legifrance.gouv.fr', 'Hypothèse'):
            self.assertIn(morceau, texte)


class Enregistrement(unittest.TestCase):
    MATTERS = [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DOS-001 - DURAND', 'references': ['DOS-001'], 'aliases': ['DURAND'],
                'correspondents': []},
               {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/DOS-002 - MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'],
                'correspondents': []}]

    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket.socket, 'connect', side_effect=AssertionError('réseau'))
        p.start()
        self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.racine = Path(tmp.name)
        for m in self.MATTERS:
            (self.racine / m['path'].lstrip('/')).mkdir(parents=True)
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.racine)}
        private_json(Path(self.f.c['matters_file']), self.MATTERS)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.addCleanup(membres5650.clear)

    def test_enregistre_dans_le_dossier_et_droits(self):
        r = I.exporter(self.desk, ('durand@example.test', 'avocat'), 'DOS-001', Exports.ENV, DU, 'tableur')
        self.assertEqual(r['chemin'], '/Dossiers/DOS-001 - DURAND/Impôt latent - DOS-001 - 2026-12-15.csv')
        self.assertTrue((self.racine / r['chemin'].lstrip('/')).is_file())
        r2 = I.exporter(self.desk, ('durand@example.test', 'avocat'), 'DOS-001', Exports.ENV, DU, 'word')
        self.assertTrue(r2['nom'].endswith('.docx'))
        membres5650.set_reserve(self.desk.c['state_dir'], 'DOS-002', ['martin@example.test'])
        with self.assertRaises(Stop) as ctx:
            I.exporter(self.desk, ('durand@example.test', 'avocat'), 'DOS-002', Exports.ENV, DU, 'word')
        self.assertEqual(str(ctx.exception), 'introuvable')
        self.assertFalse(list((self.racine / 'Dossiers/DOS-002 - MARTIN').iterdir()))
        with self.assertRaises(Stop):
            I.exporter(self.desk, ('durand@example.test', 'avocat'), 'DOS-001', Exports.ENV, DU, 'pdf')

    def test_routes(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            for m, a in (('GET', 'bareme'), ('POST', 'calculer'), ('POST', 'exporter'), ('GET', 'telecharger')):
                self.assertTrue(I.allowed(role, m, 'm56119/impot/' + a), a)
            self.assertFalse(I.allowed(role, 'GET', 'm56119/impot/calculer'))


if __name__ == '__main__':
    unittest.main()

"""5.6.120 (lot QC, cahier Québec § 5, § 6, § 13.4, § 15.5, § 15.6 et § 15.12) : taxes canadiennes d'une facture (TPS, TVQ ou TVH selon le lieu
de fourniture, taux datés, arrondi documenté), avance ≠ règlement, relevé du fidéicommis (contre-écriture, alerte de solde, chaîne, export CSV),
erreurs de transposition provoquées, non-régression de la facture française.

Données fictives seulement : DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; Québec : NEQ ``1100000000``, ``514 555-0100``,
``H0H 0H0``. Les taux inscrits ici en plus des semences (TVH, changement de TPS) sont FICTIFS, avec une source example.test : ils ne servent
qu'à éprouver la table datée. Aucun service réel : toute connexion et toute résolution de nom hors de 127.0.0.1, localhost et ::1 lèvent une
erreur."""
import csv
import io
import json
import socket
import unittest
import uuid
from unittest.mock import patch

from agent import juridiction56120 as J, profil56120 as P, taxes_ca56120 as TX, fideicommis56120 as FID
from agent import facturation5653 as fact, modeles5653 as models
from agent.common import Stop
import test_v5653 as TF

LOCAUX = ('127.0.0.1', 'localhost', '::1')
ADMIN = ('admin' + '@' + 'example.test', 'administrateur')
SOURCE_FICTIVE = 'https://example.test/taux-fictif'
TPS_N, TVQ_N = '123456789 RT0001', '1234567890 TQ0001'
_getaddrinfo, _connect = socket.getaddrinfo, socket.socket.connect


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise OSError('résolution de nom interdite dans ces essais : %s' % hote)
    return _getaddrinfo(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and str(adresse[0]) in LOCAUX:
        return _connect(self, adresse, *a, **k)
    raise AssertionError('aucun appel réseau réel dans ces essais')


def setUpModule():
    global _pr, _pc
    _pr = patch.object(socket, 'getaddrinfo', _resolution_locale)
    _pc = patch.object(socket.socket, 'connect', _connexion_locale)
    _pr.start()
    _pc.start()


def tearDownModule():
    _pc.stop()
    _pr.stop()


def ctx(**k):
    """Contexte du lieu de fourniture (forme de ``taxes_ca56120.contexte``) ; inscriptions TPS et TVQ fictives par défaut."""
    base = {'nature': 'general', 'client_pays': 'CA', 'client_province': 'QC', 'province_saisie_inconnue': False, 'province_tribunal': '',
            'province_immeuble': '', 'hors_canada': '', 'fondement_detaxe': '', 'petit_fournisseur': False, 'tvp_sans_objet': False,
            'inscriptions': {'tps': TPS_N, 'tvq': TVQ_N, 'tvh': ''}, 'sources': {'client_province': 'fiche du client', 'nature': 'facture'}}
    base.update(k)
    return base


def ligne(montant, nature='honoraires', traitement=None, libelle='Services professionnels'):
    out = {'montant_ht_cents': montant, 'nature': nature, 'libelle': libelle}
    if traitement:
        out['traitement_taxes'] = traitement
    return out


class Base(TF.base.Base):
    ENTITE_QC = {'nom': 'Cabinet ZORVAL', 'barreau': 'Barreau du Québec', 'adresse_ligne1': '1234, rue Fictive', 'code_postal': 'H0H 0H0',
                 'ville': 'Montréal', 'pays': 'CA', 'email': 'cabinet' + '@' + 'example.test', 'delai_paiement_jours': '30',
                 'modalites': 'Virement ou chèque à 30 jours'}
    CLIENT_QC = {'nom': 'Société ZORVAL inc.', 'kind': 'professionnel', 'adresse_ligne1': '1, boulevard Fictif', 'code_postal': 'H0H 0H0',
                 'ville': 'Québec', 'email': 'compta' + '@' + 'example.test', 'province': 'QC', 'country': 'CA'}

    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        for m in (J, P, TX, FID):
            m._PRETS.clear()

    def cabinet_qc(self, inscriptions=True, entite=None):
        J.ensure_schema(self.desk)
        J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': J._etat(self.desk)['version'],
                                                                             'cle': uuid.uuid4().hex, 'confirme': True})
        data = {'version': P.profil_cabinet(self.desk)['version'], 'cle': uuid.uuid4().hex, 'province': 'QC', 'langues': ['fr'],
                'banque_transit': '12345', 'banque_institution': '999', 'banque_compte': '1234567',
                'bureaus': [{'nom': 'Montréal', 'ville': 'Montréal', 'province': 'QC', 'code_postal': 'H0H 0H0', 'fuseau': 'America/Toronto'}],
                'idents': [{'type': 'neq', 'valeur': '1100000000', 'organisme': ''}]}
        if inscriptions:
            data.update(tps=TPS_N, tvq=TVQ_N)
        P.enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur', data)
        fact.save_entity(self.desk, *ADMIN, entite or self.ENTITE_QC)

    def client(self, **k):
        return fact.save_client(self.desk, TF.ACTOR, 'avocat', TF.MID, {**self.CLIENT_QC, **k})

    def facture(self, lignes=None, lieu=None):
        d = fact.prepare(self.desk, TF.ACTOR, 'avocat', 'facture', TF.MID, {'sous_type': 'libre', 'date_prestation': '2026-11-30', 'lignes': lignes or [
            {'nature': 'honoraires', 'libelle': 'Services professionnels — Me DURAND', 'quantite': '1', 'prix_unitaire_ht': '1200'}]}, '')
        if lieu is not None:
            d = fact.update(self.desk, TF.ACTOR, 'avocat', d['id'], {'lieu_fourniture': lieu}, d['version'])
        return d

    def emettre(self, d, cle=None):
        d = fact.approve(self.desk, TF.ACTOR, 'avocat', d['id'], d['version'])
        return fact.issue(self.desk, TF.ACTOR, 'avocat', d['id'], cle or ('cle-emission-' + uuid.uuid4().hex[:12]))

    def inscrire_taux(self, **k):
        data = {'cle': uuid.uuid4().hex, 'source_libelle': 'Source fictive des essais', 'source_url': SOURCE_FICTIVE, 'statut': 'a_reverifier', **k}
        return TX.inscrire_taux(self.desk, ADMIN[0], ADMIN[1], data)


# ================================================================================================ table des taux datés
class TauxDates(Base):
    def test_semences_sourcees_et_aucune_tvh(self):
        rows = {r['id']: r for r in TX.taux(self.desk)}
        self.assertEqual(set(rows), {'TPS-CA-2021-04-12', 'TVQ-QC-2021-04-12'})
        tps, tvq = rows['TPS-CA-2021-04-12'], rows['TVQ-QC-2021-04-12']
        self.assertEqual((tps['taux'], tps['province'], tps['statut'], tps['date_fin']), ('5', 'CA', 'verifie', ''))
        self.assertEqual((tvq['taux'], tvq['province'], tvq['base']), ('9.975', 'QC', 'prix_hors_tps'))
        for r in rows.values():
            self.assertTrue(r['source_url'].startswith('https://www.revenuquebec.ca/'))
        self.assertFalse([r for r in TX.taux(self.desk) if r['code'] == 'TVH'])

    def test_taux_selon_la_date_de_la_facture(self):
        self.assertIsNone(TX.taux_en_vigueur(self.desk, 'TPS', 'CA', '2021-04-11'))     # avant la source : aucun taux, jamais un repli
        self.assertEqual(TX.taux_en_vigueur(self.desk, 'TPS', 'CA', '2026-12-09')['taux'], '5')
        # Changement FICTIF de la TPS au 2027-01-01 : la ligne d'origine est remplacée (fermée au 2026-12-31), jamais réécrite.
        avant = dict(TX.taux_en_vigueur(self.desk, 'TPS', 'CA', '2026-12-09'))
        ferme = self.inscrire_taux(code='TPS', province='CA', taux='5', date_debut='2021-04-12', date_fin='2026-12-31', remplace='TPS-CA-2021-04-12',
                                   statut='verifie')
        self.inscrire_taux(code='TPS', province='CA', taux='7.5', date_debut='2027-01-01')
        ancienne = next(r for r in TX.taux(self.desk) if r['id'] == 'TPS-CA-2021-04-12')
        self.assertEqual(ancienne['remplace_par'], ferme['id'])
        self.assertEqual({k: v for k, v in ancienne.items() if k != 'remplace_par'}, {k: v for k, v in avant.items() if k != 'remplace_par'})
        r1 = TX.calculer(self.desk, [ligne(100000)], ctx(), '2026-12-31')
        r2 = TX.calculer(self.desk, [ligne(100000)], ctx(), '2027-01-02')
        self.assertEqual([(t['code'], t['montant_cents']) for t in r1['taxes']], [('TPS', 5000), ('TVQ', 9975)])
        self.assertEqual([(t['code'], t['montant_cents']) for t in r2['taxes']], [('TPS', 7500), ('TVQ', 9975)])
        self.assertTrue(any('à revérifier' in a for a in r2['avertissements']))

    def test_inscription_controlee(self):
        with self.assertRaisesRegex(Stop, 'taxes56120_role_insuffisant'):
            TX.inscrire_taux(self.desk, TF.ACTOR, 'avocat', {'cle': uuid.uuid4().hex, 'code': 'TVH', 'province': 'ON', 'taux': '13', 'date_debut': '2026-01-01',
                                                             'source_libelle': 'x', 'source_url': SOURCE_FICTIVE, 'statut': 'a_reverifier'})
        with self.assertRaisesRegex(Stop, 'taxes56120_source_requise'):
            self.inscrire_taux(code='TVH', province='ON', taux='13', date_debut='2026-01-01', source_url='http://example.test/sans-tls')
        with self.assertRaisesRegex(Stop, 'taxes56120_province_invalide'):
            self.inscrire_taux(code='TVQ', province='ON', taux='9.975', date_debut='2026-01-01')
        with self.assertRaisesRegex(Stop, 'taxes56120_taux_invalide'):
            self.inscrire_taux(code='TVH', province='ON', taux='douze', date_debut='2026-01-01')
        with self.assertRaisesRegex(Stop, 'taxes56120_chevauchement'):
            self.inscrire_taux(code='TPS', province='CA', taux='6', date_debut='2025-01-01')
        cle = uuid.uuid4().hex
        a = self.inscrire_taux(code='TVH', province='ON', taux='13', date_debut='2026-01-01', cle=cle)
        self.assertEqual(self.inscrire_taux(code='TVH', province='ON', taux='13', date_debut='2026-01-01', cle=cle)['id'], a['id'])   # même clic
        with self.assertRaisesRegex(Stop, 'taxes56120_cle_deja_utilisee'):
            self.inscrire_taux(code='TVH', province='ON', taux='14', date_debut='2026-01-01', cle=cle)
        journal = [json.loads(r['data']) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='taxes56120_taux'")]
        self.assertEqual(len(journal), 1)


# ================================================================================================ lieu de fourniture et motif
class LieuFourniture(unittest.TestCase):
    def test_regle_generale_adresse_du_client_avec_motif(self):
        lieu = TX.lieu_fourniture(ctx())
        self.assertEqual((lieu['province'], lieu['regle'], lieu['bloquants']), ('QC', 'adresse_client', []))
        self.assertIn('Québec', lieu['motif'])
        self.assertIn('province de l’adresse du client (fiche du client)', lieu['motif'])

    def test_lieu_indetermine_question_precise(self):
        self.assertEqual(TX.lieu_fourniture(ctx(nature=''))['bloquants'], [TX.QUESTIONS['nature']])
        lieu = TX.lieu_fourniture(ctx(client_province='', client_pays=''))
        self.assertEqual((lieu['province'], lieu['bloquants']), ('', [TX.QUESTIONS['province_client']]))
        self.assertIn('jamais déduit de l’adresse du cabinet', TX.QUESTIONS['province_client'])
        self.assertEqual(TX.lieu_fourniture(ctx(client_pays='FR', client_province='QC'))['bloquants'], [TX.QUESTIONS['pays_province']])
        self.assertIn(TX.QUESTIONS['province_inconnue'], TX.lieu_fourniture(ctx(province_saisie_inconnue=True))['bloquants'])

    def test_litige_province_du_tribunal_et_immeuble(self):
        lieu = TX.lieu_fourniture(ctx(nature='litige', client_province='QC', province_tribunal='ON',
                                      sources={'province_tribunal': 'profil territorial du dossier'}))
        self.assertEqual((lieu['province'], lieu['regle']), ('ON', 'tribunal'))
        self.assertIn('profil territorial du dossier', lieu['motif'])
        self.assertEqual(TX.lieu_fourniture(ctx(nature='litige'))['bloquants'], [TX.QUESTIONS['province_tribunal']])
        self.assertEqual(TX.lieu_fourniture(ctx(nature='immeuble'))['bloquants'], [TX.QUESTIONS['province_immeuble']])
        self.assertEqual(TX.lieu_fourniture(ctx(nature='immeuble', province_immeuble='NB'))['province'], 'NB')

    def test_client_hors_canada(self):
        self.assertEqual(TX.lieu_fourniture(ctx(client_pays='FR', client_province=''))['bloquants'], [TX.QUESTIONS['hors_canada']])
        self.assertEqual(TX.lieu_fourniture(ctx(client_pays='FR', client_province='', hors_canada='detaxe'))['bloquants'], [TX.QUESTIONS['fondement_detaxe']])
        lieu = TX.lieu_fourniture(ctx(client_pays='FR', client_province='', hors_canada='detaxe', fondement_detaxe='Disposition fictive des essais'))
        self.assertTrue(lieu['detaxe'])
        self.assertIn('Disposition fictive des essais', lieu['motif'])
        lieu = TX.lieu_fourniture(ctx(client_pays='FR', client_province='', hors_canada='taxable', nature='litige', province_tribunal='QC'))
        self.assertEqual(lieu['province'], 'QC')


# ================================================================================================ calcul et arrondis
class Calcul(Base):
    def test_tps_tvq_sur_le_prix_hors_tps(self):
        r = TX.calculer(self.desk, [ligne(120000)], ctx(), '2026-12-09')
        self.assertEqual(r['bloquants'], [])
        self.assertEqual([(t['code'], t['taux'], t['base_cents'], t['montant_cents']) for t in r['taxes']], [('TPS', '5', 120000, 6000), ('TVQ', '9.975', 120000, 11970)])
        self.assertEqual(r['total_cents'], 17970)                                       # TVQ = 9,975 % de 1 200 $, jamais de (1 200 $ + TPS)
        self.assertIn('TVQ calculée sur le prix de vente hors TPS.', r['mentions'])
        self.assertEqual(r['taux_ids'], ['TPS-CA-2021-04-12', 'TVQ-QC-2021-04-12'])
        self.assertEqual(TX.calculer(self.desk, [ligne(120000)], ctx(), '2026-12-09'), r)   # reproductible

    def test_arrondi_documente(self):
        self.assertEqual(TX.arrondi_cents(10, '5'), 1)          # 0,5 cent → 1 cent (moitié vers le haut)
        self.assertEqual(TX.arrondi_cents(10, '9.975'), 1)      # 0,9975 cent → 1 cent
        self.assertEqual(TX.arrondi_cents(333, '5'), 17)        # 16,65 → 17
        self.assertEqual(TX.arrondi_cents(333, '9.975'), 33)    # 33,21675 → 33
        self.assertEqual(TX.arrondi_cents(1, '5'), 0)           # 0,05 → 0
        self.assertEqual(TX.arrondi_cents(30, '9.975'), 3)      # 2,9925 → 3
        r = TX.calculer(self.desk, [ligne(5), ligne(5)], ctx(), '2026-12-09')
        self.assertEqual([t['montant_cents'] for t in r['taxes']], [1, 1])               # base agrégée (10 cents), pas ligne par ligne (0 + 0)
        self.assertIn('moitié vers le haut', r['arrondi'])

    def test_tvh_bloquee_sans_taux_puis_calculee(self):
        r = TX.calculer(self.desk, [ligne(100000)], ctx(client_province='ON'), '2026-12-09')
        self.assertEqual(r['taxes'], [])
        self.assertTrue(any('Aucun taux de TVH inscrit pour Ontario' in b for b in r['bloquants']), r['bloquants'])
        self.inscrire_taux(code='TVH', province='ON', taux='13', date_debut='2026-01-01')   # taux FICTIF des essais (source example.test)
        r = TX.calculer(self.desk, [ligne(100000)], ctx(client_province='ON'), '2026-12-09')
        self.assertEqual([(t['code'], t['montant_cents']) for t in r['taxes']], [('TVH', 13000)])
        self.assertTrue(any('TVH' in a and 'à revérifier' in a for a in r['avertissements']))
        self.assertTrue(any('classement de la province à revérifier' in a for a in r['avertissements']))

    def test_province_tps_seule_et_tvp(self):
        r = TX.calculer(self.desk, [ligne(100000)], ctx(client_province='AB'), '2026-12-09')
        self.assertEqual([t['code'] for t in r['taxes']], ['TPS'])
        r = TX.calculer(self.desk, [ligne(100000)], ctx(client_province='BC'), '2026-12-09')
        self.assertIn(TX.QUESTIONS['tvp'], r['bloquants'])
        r = TX.calculer(self.desk, [ligne(100000)], ctx(client_province='BC', tvp_sans_objet=True), '2026-12-09')
        self.assertEqual(([t['code'] for t in r['taxes']], r['bloquants']), (['TPS'], []))

    def test_debours_qualifies(self):
        r = TX.calculer(self.desk, [ligne(100000), ligne(4000, 'debours', libelle='Frais de signification')], ctx(), '2026-12-09')
        self.assertTrue(any('Débours « Frais de signification »' in b for b in r['bloquants']))
        r = TX.calculer(self.desk, [ligne(100000), ligne(4000, 'debours', 'non_taxable')], ctx(), '2026-12-09')
        self.assertEqual((r['base_taxable_cents'], r['base_non_taxable_cents'], r['taxes'][0]['montant_cents']), (100000, 4000, 5000))
        self.assertIn('Débours engagés au nom et pour le compte du client : non taxables.', r['mentions'])
        r = TX.calculer(self.desk, [ligne(100000), ligne(4000, 'debours', 'taxable')], ctx(), '2026-12-09')
        self.assertEqual(r['base_taxable_cents'], 104000)
        r = TX.calculer(self.desk, [ligne(100000, traitement='non_taxable')], ctx(), '2026-12-09')
        self.assertTrue(any('seule une ligne de débours peut être non taxable' in b for b in r['bloquants']))

    def test_inscriptions_et_petit_fournisseur(self):
        r = TX.calculer(self.desk, [ligne(100000)], ctx(inscriptions={'tps': '', 'tvq': '', 'tvh': ''}), '2026-12-09')
        self.assertIn(TX.QUESTIONS['inscription_tps'], r['bloquants'])
        self.assertIn(TX.QUESTIONS['inscription_tvq'], r['bloquants'])
        r = TX.calculer(self.desk, [ligne(100000)], ctx(inscriptions={'tps': TPS_N, 'tvq': '', 'tvh': ''}), '2026-12-09')
        self.assertEqual(r['bloquants'], [TX.QUESTIONS['inscription_tvq']])
        r = TX.calculer(self.desk, [ligne(100000)], ctx(inscriptions={'tps': '', 'tvq': '', 'tvh': ''}, petit_fournisseur=True), '2026-12-09')
        self.assertEqual((r['taxes'], r['bloquants']), ([], []))
        self.assertTrue(any('petit fournisseur' in m for m in r['mentions']))
        r = TX.calculer(self.desk, [ligne(100000)], ctx(petit_fournisseur=True), '2026-12-09')
        self.assertIn(TX.QUESTIONS['petit_fournisseur_contradiction'], r['bloquants'])

    def test_seuils_des_mentions(self):
        self.assertEqual(TX.exigences(9999), {'numeros': False, 'acheteur': False})
        self.assertEqual(TX.exigences(10000), {'numeros': True, 'acheteur': False})
        self.assertEqual(TX.exigences(50000), {'numeros': True, 'acheteur': True})
        self.assertEqual(TX.exigences(50000, taxes_percues=False)['numeros'], False)


# ================================================================================================ facture d'un cabinet québécois
class FactureQuebec(Base):
    def test_facture_complete_emise_sans_siren_avec_tps_tvq(self):
        """§ 15.12 : une facture canadienne n'est pas bloquée faute de SIREN ; taxes calculées par le code, mentions québécoises, CAD."""
        self.cabinet_qc()
        self.client()
        d = self.facture(lieu={'nature': 'general'})
        t = d['snapshot']['totaux']
        self.assertEqual((t['ht_cents'], t['tva_cents'], t['ttc_cents']), (120000, 17970, 137970))
        self.assertEqual(d['snapshot']['fiscal']['regime'], 'taxes_ca')
        self.assertEqual(d['template_id'], 'qc:12-facture-quebec')
        rapport = fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])
        self.assertEqual(rapport['bloquants'], [])
        self.assertTrue(any('à revérifier' in w for w in rapport['avertissements']))
        texte = fact.preview(self.desk, TF.ACTOR, 'avocat', d['id'])['texte']
        for morceau in (TPS_N, TVQ_N, 'TPS 5 % sur', 'TVQ 9,975 % sur', P.montant(self.desk, 137970), 'Québec — règle générale', fact.ENTETE_LIGNES_CA,
                        'transit 12345, institution 999, compte 1234567', 'NEQ', 'art. 103', 'art. 104'):
            self.assertIn(morceau, texte)
        for interdit in ('SIREN', 'IBAN', 'TVA intracommunautaire', '€', 'L441-10'):
            self.assertNotIn(interdit, texte)
        out = self.emettre(d)
        self.assertTrue(out['number'].startswith('F-'))
        self.assertEqual(out['snapshot']['emis']['ca']['devise'], 'CAD')
        noms = sorted(p.name for p in (self.root / 'Dossiers/DEMO/FACTURATION').iterdir())
        self.assertTrue(any(n.endswith('.docx') for n in noms), noms)
        self.assertFalse([n for n in noms if n.endswith('factur-x.xml') or n.endswith('UBL.xml')], noms)   # Factur-X réservé à la France
        self.assertIn('Sans objet', out['checks']['structure']['facturx'])

    def test_taxe_jamais_deduite_de_l_adresse_du_cabinet(self):
        """§ 15.12 : cabinet à Montréal (QC) ; client sans province → facture bloquée (question) ; client en Alberta → TPS seule, aucune TVQ."""
        self.cabinet_qc()
        self.client(province='', country='')
        d = self.facture(lieu={'nature': 'general'})
        self.assertEqual(d['snapshot']['totaux']['tva_cents'], 0)
        rapport = fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])
        self.assertIn(TX.QUESTIONS['province_client'], rapport['bloquants'])
        with self.assertRaisesRegex(Stop, 'document_a_completer'):
            fact.approve(self.desk, TF.ACTOR, 'avocat', d['id'], d['version'])
        self.client(province='AB', country='CA')
        d = fact.update(self.desk, TF.ACTOR, 'avocat', d['id'], {}, fact.get(self.desk, d['id'])['version'])
        taxes = d['snapshot']['fiscal']['taxes_ca']['taxes']
        self.assertEqual([(x['code'], x['montant_cents']) for x in taxes], [('TPS', 6000)])
        self.assertIn('Alberta', d['snapshot']['fiscal']['taxes_ca']['lieu']['motif'])

    def test_province_du_profil_territorial_et_litige(self):
        self.cabinet_qc()
        self.client(province='', country='')
        P.enregistrer_profil_dossier(self.desk, 'cabinet', 'administrateur', TF.MID, {'cle': uuid.uuid4().hex, 'version': 0, 'client_pays': 'CA',
                                                                                    'client_province': 'QC', 'territoire': 'QC', 'juridiction': 'Cour supérieure'})
        d = self.facture(lieu={'nature': 'litige'})
        lieu = d['snapshot']['fiscal']['taxes_ca']['lieu']
        self.assertEqual((lieu['province'], lieu['regle']), ('QC', 'tribunal'))
        self.assertIn('profil territorial du dossier', lieu['motif'])

    def test_recalcul_exige_si_un_taux_change_apres_le_brouillon(self):
        self.cabinet_qc()
        self.client()
        d = self.facture(lieu={'nature': 'general'})
        self.assertEqual(fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])['bloquants'], [])
        self.inscrire_taux(code='TPS', province='CA', taux='6', date_debut='2021-04-12', remplace='TPS-CA-2021-04-12')   # correction FICTIVE
        rapport = fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])
        self.assertTrue(any('modifiés depuis le calcul' in b for b in rapport['bloquants']), rapport['bloquants'])
        self.assertEqual(fact.get(self.desk, d['id'])['snapshot']['totaux']['tva_cents'], 17970)   # aucun montant réécrit à l'insu de l'avocat
        d = fact.update(self.desk, TF.ACTOR, 'avocat', d['id'], {}, fact.get(self.desk, d['id'])['version'])
        self.assertEqual(d['snapshot']['totaux']['tva_cents'], 7200 + 11970)

    def test_mentions_selon_le_total(self):
        self.cabinet_qc(entite={**self.ENTITE_QC, 'modalites': ''})
        self.client()
        d = self.facture(lieu={'nature': 'general'})
        rapport = fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])
        self.assertTrue(any('modalités de paiement sont obligatoires' in b for b in rapport['bloquants']), rapport['bloquants'])
        petite = self.facture([{'nature': 'honoraires', 'libelle': 'Consultation brève', 'quantite': '1', 'prix_unitaire_ht': '80'}], {'nature': 'general'})
        self.assertFalse([b for b in fact.check(self.desk, TF.ACTOR, 'avocat', petite['id'])['bloquants'] if 'modalités' in b])

    def test_formulaire_lieu_et_debours(self):
        from agent import web5653
        self.cabinet_qc()
        self.client()
        d = self.facture([{'nature': 'honoraires', 'libelle': 'Services professionnels', 'quantite': '1', 'prix_unitaire_ht': '1000'},
                          {'nature': 'debours', 'libelle': 'Frais de signification', 'quantite': '1', 'prix_unitaire_ht': '40'}])
        form = {'ligne_0_libelle': 'Services professionnels', 'ligne_0_id': 'L1', 'ligne_0_prix': '1000', 'ligne_0_taxes': '',
                'ligne_1_libelle': 'Frais de signification', 'ligne_1_id': 'L2', 'ligne_1_prix': '40', 'ligne_1_nature': 'debours', 'ligne_1_taxes': 'non_taxable',
                'lieu_nature': 'general', 'lieu_province_client': '', 'lieu_petit_fournisseur': False}
        d = fact.update(self.desk, TF.ACTOR, 'avocat', d['id'], web5653._changes_from_form(self.desk, d, form), d['version'])
        self.assertEqual(d['snapshot']['lieu_fourniture'], {'nature': 'general'})
        tc = d['snapshot']['fiscal']['taxes_ca']
        self.assertEqual((tc['base_taxable_cents'], tc['base_non_taxable_cents'], d['snapshot']['totaux']['tva_cents']), (100000, 4000, 5000 + 9975))
        html = web5653.document_html(self.desk, '/p', TF.ACTOR, 'avocat', d['id'])
        self.assertIn('Lieu de fourniture et taxes canadiennes', html)
        self.assertIn('Avant taxes', html)
        self.assertIn('name="province"', html)
        self.assertNotIn('TVA de ce document', html)

    def test_note_de_credit_reprend_lieu_et_date(self):
        self.cabinet_qc()
        self.client()
        f = self.emettre(self.facture(lieu={'nature': 'general'}))
        self.client(province='AB')                                                  # le client a déménagé : la note reprend la facture
        av = fact.credit_note(self.desk, TF.ACTOR, 'avocat', f['id'], 'Remise accordée (essai)')
        self.assertEqual(av['template_id'], 'qc:13-note-credit-quebec')
        self.assertEqual(av['snapshot']['totaux']['tva_cents'], 17970)
        self.assertEqual(fact.check(self.desk, TF.ACTOR, 'avocat', av['id'])['bloquants'], [])
        self.assertIn('NOTE DE CRÉDIT', fact.preview(self.desk, TF.ACTOR, 'avocat', av['id'])['texte'])

    def test_facture_rapide_bloquee_pour_un_cabinet_canadien(self):
        from agent import factures56118 as F
        self.cabinet_qc()
        fiche = F.fiche_vide()
        fiche.update(type='facture', date='2026-12-09')
        fiche['client'].update(denomination='Société ZORVAL inc.', adresse='1, boulevard Fictif', code_postal='H0H 0H0', ville='Québec',
                               courriel='compta' + '@' + 'example.test')
        fiche['lignes'] = [{'libelle': 'Services professionnels', 'references': '', 'quantite': 1, 'prix_ht_centimes': 100000, 'tva_pour_mille': 200}]
        codes = [x['code'] for x in F.controles(self.desk, F.valider_fiche(fiche)) if x['niveau'] == 'erreur']
        self.assertEqual(codes, ['taxes_canadiennes'])                              # aucune TVA de 20 % déposée pour un client québécois


class NonRegressionFrancaise(Base):
    def test_facture_francaise_inchangee(self):
        fact.save_entity(self.desk, *ADMIN, TF.ENTITY)
        fact.save_client(self.desk, TF.ACTOR, 'avocat', TF.MID, TF.CLIENT)
        d = fact.prepare(self.desk, TF.ACTOR, 'avocat', 'facture', TF.MID, {'sous_type': 'libre', 'date_prestation': '2026-10-01', 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Consultation', 'quantite': '1', 'prix_unitaire_ht': '1200'}]}, '')
        self.assertEqual((d['snapshot']['totaux']['tva_cents'], d['snapshot']['fiscal']['regime']), (24000, 'normal'))
        self.assertNotIn('taxes_ca', d['snapshot']['fiscal'])
        self.assertEqual(d['template_id'], 'defaut:09-facture-sobre')
        self.assertEqual(models.default_for(self.desk, 'facture')['id'], 'defaut:09-facture-sobre')   # modèle québécois jamais proposé par défaut
        texte = fact.preview(self.desk, TF.ACTOR, 'avocat', d['id'])['texte']
        self.assertIn('SIREN', texte)
        self.assertNotIn('TPS', texte)
        self.assertIn(fact.ENTETE_LIGNES_FR, texte)
        with self.assertRaisesRegex(Stop, 'fidei56120_reserve_quebec'):
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', {'dossier': TF.MID, 'nature': 'avance', 'montant': '10', 'cle': uuid.uuid4().hex})
        from agent import web5653
        self.assertNotIn('q120-taux', web5653.settings_html(self.desk, '/p', 'cabinet', 'administrateur'))
        self.assertNotIn('fideicommis', ''.join(k for k, _ in web5653._views(self.desk)))


# ================================================================================================ avance ≠ règlement, relevé du fidéicommis
class Fideicommis(Base):
    def setUp(self):
        super().setUp()
        self.cabinet_qc()
        self.client()
        self.jour = fact._today(self.desk).isoformat()

    def avance(self, montant='2000', **k):
        data = {'dossier': TF.MID, 'nature': 'avance', 'jour': self.jour, 'montant': montant, 'tiers': 'Société ZORVAL inc.', 'objet': 'Avance d’honoraires',
                'mode': 'virement', 'justificatif': 'Avis de virement fictif n° 1', 'cle': uuid.uuid4().hex, **k}
        return FID.inscrire(self.desk, TF.ACTOR, 'avocat', data)

    def test_avance_n_est_jamais_un_reglement(self):
        """§ 15.12 : une avance reçue n'est pas comptée comme paiement d'une facture tant qu'un transfert justifié n'est pas enregistré."""
        f = self.emettre(self.facture(lieu={'nature': 'general'}))
        avant = fact.matter_balance(self.desk, TF.MID)['solde_cents']
        self.avance('2000')
        f = fact.get(self.desk, f['id'])
        self.assertEqual((f['payment_state'], f['payments']), ('impayee', []))
        self.assertEqual(fact.invoice_balance(self.desk, f['id']), 137970)
        self.assertEqual(fact.matter_balance(self.desk, TF.MID)['solde_cents'], avant)
        self.assertEqual(FID.solde_dossier(self.desk, TF.MID), 200000)
        texte = fact.preview(self.desk, TF.ACTOR, 'avocat', self.facture(lieu={'nature': 'general'})['id'])['texte']
        self.assertIn('ne sont pas déduites de cette facture', texte)
        with self.assertRaisesRegex(Stop, 'fidei56120_justificatif_requis'):
            FID.transferer_vers_facture(self.desk, TF.ACTOR, 'avocat', {'facture': f['id'], 'montant': '1379.70', 'jour': self.jour, 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_transfert_superieur_au_du'):
            FID.transferer_vers_facture(self.desk, TF.ACTOR, 'avocat', {'facture': f['id'], 'montant': '1500', 'jour': self.jour, 'justificatif': 'x',
                                                                       'cle': uuid.uuid4().hex})
        out = FID.transferer_vers_facture(self.desk, TF.ACTOR, 'avocat', {'facture': f['id'], 'montant': '1379,70', 'jour': self.jour,
                                                                         'justificatif': 'Avis de virement fictif n° 2', 'cle': uuid.uuid4().hex})
        self.assertTrue(out['applique'])
        f = fact.get(self.desk, f['id'])
        self.assertEqual(f['payment_state'], 'reglee')
        self.assertEqual([(p['amount_cents'], p['method'], p['reference']) for p in f['payments']], [(137970, 'fidéicommis', 'FIDEI-general-2')])
        self.assertEqual(FID.solde_dossier(self.desk, TF.MID), 200000 - 137970)
        with self.assertRaisesRegex(Stop, 'fidei56120_transfert_applique'):
            FID.contre_ecriture(self.desk, TF.ACTOR, 'avocat', {'ecriture': out['id'], 'motif': 'essai', 'cle': uuid.uuid4().hex})

    def test_transfert_au_dela_du_solde_refuse(self):
        f = self.emettre(self.facture(lieu={'nature': 'general'}))
        self.avance('100')
        with self.assertRaises(Stop) as ctx_:
            FID.transferer_vers_facture(self.desk, TF.ACTOR, 'avocat', {'facture': f['id'], 'montant': '500', 'jour': self.jour, 'justificatif': 'x',
                                                                       'cle': uuid.uuid4().hex})
        self.assertEqual(str(ctx_.exception), 'fidei56120_transfert_superieur_au_solde')
        self.assertIn(P.montant(self.desk, 10000), FID.message(str(ctx_.exception), ctx_.exception.detail))
        self.assertEqual(fact.get(self.desk, f['id'])['payments'], [])

    def test_alerte_retrait_superieur_au_solde(self):
        self.avance('300')
        retrait = {'dossier': TF.MID, 'nature': 'remboursement', 'jour': self.jour, 'montant': '500', 'tiers': 'Société ZORVAL inc.', 'objet': 'Remboursement',
                   'mode': 'cheque', 'numero_cheque': '000101', 'cle': uuid.uuid4().hex}
        with self.assertRaises(Stop) as c:
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', retrait)
        self.assertEqual(str(c.exception), 'fidei56120_retrait_superieur_au_solde')
        from agent.erreurs5634 import explain
        self.assertIn(P.montant(self.desk, 30000), explain(str(c.exception), c.exception.detail))
        self.assertEqual(FID.solde_dossier(self.desk, TF.MID), 30000)                    # rien d'inscrit
        out = FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**retrait, 'confirme_depassement': True})
        self.assertEqual(set(out['alertes']), {'retrait_superieur_au_solde', 'solde_debiteur', 'justificatif_manquant'})
        s = FID.soldes(self.desk)['dossiers'][0]
        self.assertEqual((s['solde_cents'], 'solde_debiteur' in s['alertes']), (-20000, True))

    def test_mentions_obligatoires_et_dates(self):
        base = {'dossier': TF.MID, 'nature': 'avance', 'jour': self.jour, 'montant': '10', 'tiers': 'MARTIN', 'objet': 'Avance', 'mode': 'virement'}
        for manque in ('tiers', 'objet', 'mode'):
            with self.assertRaisesRegex(Stop, 'fidei56120_mentions_requises'):
                FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, manque: '', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_cheque_requis'):
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, 'mode': 'cheque', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_date_invalide'):
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, 'jour': '2999-01-01', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_nature_invalide'):
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, 'nature': 'transfert_honoraires', 'cle': uuid.uuid4().hex})
        especes = FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, 'montant': '7500', 'mode': 'especes', 'cle': uuid.uuid4().hex})
        self.assertIn('especes_7500', especes['alertes'])
        with self.assertRaisesRegex(Stop, 'fidei56120_retrait_especes'):
            FID.inscrire(self.desk, TF.ACTOR, 'avocat', {**base, 'nature': 'remboursement', 'mode': 'especes', 'cle': uuid.uuid4().hex})

    def test_contre_ecriture_sans_modification(self):
        a = self.avance('2000')
        brut = dict(self.desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE id=?', (a['id'],)).fetchone())
        c = FID.contre_ecriture(self.desk, TF.ACTOR, 'avocat', {'ecriture': a['id'], 'motif': 'Montant saisi deux fois', 'cle': uuid.uuid4().hex})
        self.assertEqual((c['sens'], c['nature'], c['montant_cents'], c['corrige']), ('debours', 'contre_ecriture', 200000, a['id']))
        self.assertEqual(dict(self.desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE id=?', (a['id'],)).fetchone()), brut)   # inchangée
        self.assertEqual(FID.solde_dossier(self.desk, TF.MID), 0)
        j = FID.journal(self.desk)['ecritures']
        self.assertEqual([(x['numero'], x['corrigee_par']) for x in j], [(1, 2), (2, None)])
        with self.assertRaisesRegex(Stop, 'fidei56120_deja_corrigee'):
            FID.contre_ecriture(self.desk, TF.ACTOR, 'avocat', {'ecriture': a['id'], 'motif': 'encore', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_contre_ecriture_non_corrigeable'):
            FID.contre_ecriture(self.desk, TF.ACTOR, 'avocat', {'ecriture': c['id'], 'motif': 'encore', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'fidei56120_motif_requis'):
            FID.contre_ecriture(self.desk, TF.ACTOR, 'avocat', {'ecriture': self.avance('5')['id'], 'motif': ' ', 'cle': uuid.uuid4().hex})

    def test_chaine_d_empreintes_et_idempotence(self):
        cle = uuid.uuid4().hex
        a = self.avance('100', cle=cle)
        self.assertEqual(self.avance('100', cle=cle)['id'], a['id'])                     # même clic : une seule écriture
        with self.assertRaisesRegex(Stop, 'fidei56120_cle_deja_utilisee'):
            self.avance('101', cle=cle)
        self.avance('50')
        self.assertEqual(FID.verifier_chaine(self.desk), {'ok': True, 'ecritures': 2, 'rupture': None})
        self.desk.db.execute("UPDATE fideicommis56120_ecritures SET montant_cents=1 WHERE numero=1")   # altération hors d'AxiorHub
        self.desk.db.commit()
        self.assertEqual(FID.verifier_chaine(self.desk)['rupture'], 1)

    def test_export_csv_documente(self):
        self.avance('2000', tiers='=MARTIN')                                              # aucune formule interprétée par un tableur
        self.avance('12.5')
        corps, nom, partiel = FID.export_csv(self.desk, TF.ACTOR, 'avocat')
        self.assertTrue(corps.startswith('﻿'.encode('utf-8')))
        texte = corps.decode('utf-8-sig')
        self.assertIn('\r\n', texte)
        lignes = list(csv.reader(io.StringIO(texte), delimiter=';'))
        self.assertEqual(lignes[0], [c for c, _ in FID.FORMAT_EXPORT['colonnes']])
        r1 = dict(zip(lignes[0], lignes[1]))
        self.assertEqual((r1['recette'], r1['debours'], r1['payeur_ou_beneficiaire'], r1['solde_dossier_apres'], r1['dossier']),
                         ('2000.00', '', "'=MARTIN", '2000.00', TF.MID))
        self.assertEqual(dict(zip(lignes[0], lignes[2]))['solde_compte_apres'], '2012.50')
        self.assertEqual((nom, partiel), ('releve-fideicommis-tous-comptes.csv', False))
        self.assertEqual(len(r1['empreinte']), 64)

    def test_vue_couverture_et_declarations(self):
        from agent import web5653, export5688, personnes56113
        self.avance('2000')
        html = web5653.page(self.desk, None, '/p', {'HTTP_X_AXIORHUB_USER': TF.ACTOR, 'HTTP_X_AXIORHUB_ROLE': 'avocat'}, {'vue': 'fideicommis'})
        for morceau in ('AxiorHub ne fait pas', 'rapprochement bancaire', 'rapport mensuel ou annuel au Barreau', 'Aucun mouvement d’argent',
                        'n’est pas, à lui seul, une comptabilité en fidéicommis conforme', 'Exporter le relevé (CSV)', 'data-q120-chaine="ok"',
                        P.montant(self.desk, 200000)):
            self.assertIn(morceau, html)
        self.assertNotIn('€', html)
        self.assertIn('q120-taux', web5653.settings_html(self.desk, '/p', 'cabinet', 'administrateur'))
        tables = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue({'fideicommis56120_ecritures', 'fideicommis56120_comptes', 'taxes56120_taux'} <= tables)
        mode, motif = personnes56113._mode('effacer', 'autres', {'table': 'fideicommis56120_ecritures', 'dossier': 'matter'}, set(), True)
        self.assertEqual(mode, 'conserve')
        self.assertIn('7 ans', motif)


if __name__ == '__main__':
    unittest.main()

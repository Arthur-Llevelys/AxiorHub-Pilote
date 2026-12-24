"""5.6.121 (lot PF, constats R2, R5, R6, G13, G16, M3, M7 de l'audit « première impression ») : un cabinet d'un autre droit que le droit
français ou québécois.

- Facturation : régime « sans module fiscal vérifié » — aucune TPS, TVQ ou TVH, aucune province, aucun modèle « Facture (Québec) » ; une
  seule taxe, celle du pack de droit (Umsatzsteuer 19 %, IVA 21 %, VAT 20 %), annoncée « taux du pack non relu — vérifiez » et modifiable par
  le cabinet ; aucune taxe proposée pour le droit des États-Unis ; devise et format du profil ; note sur les mentions obligatoires ;
  confirmation de l'avocat avant émission ; aucune plateforme française de facturation électronique.
- « Toutes les fonctions » et l'aide : fonctions françaises absentes, descriptions sans institution française, fiches annotées.
- Barème des diligences et catalogue des prestations : vides et annoncés pour un autre droit (aucun catalogue étranger créé).
- Registre des prestataires : prestataires français regroupés et repliés ; note de la Loi 25 juste selon le droit.
- Droit français et droit québécois : inchangés.

Données fictives seulement (DURAND, MARTIN, DOS-001, example.test) ; aucun service réel : toute résolution de nom hors de la machine locale
est refusée.
"""
import json
import unittest
from unittest.mock import patch
import uuid

import test_v56121_facturation as TFA
from dates_relatives import jour
from agent import aide5631, catalogue56109, fiscal_pack56121 as FP, fonctions5631, gestion_ui5697, i18n5631, juridiction56120 as J
from agent import facturation5653 as fact, facturation56121 as FA, facturation_web56121 as W, loi25_56120, packs56121, sorties56113, web5653
from agent.common import Stop

PACKS = ('DE', 'ES', 'UK-EAW', 'US')
TAXES = {'DE': ('Umsatzsteuer', '19', 14250), 'ES': ('IVA', '21', 15750), 'UK-EAW': ('VAT', '20', 15000), 'US': ('', '', 0)}
INTERDITS = ('TPS', 'TVQ', 'TVH', 'Province', 'province', 'Facture (Québec)', 'Revenu Québec', 'SIREN', 'TVA intracommunautaire', 'SuperPDP', 'B2Brouter',
             'Chorus', 'Factur-X', 'Régime de TVA', 'transit, institution')
ENV = {'HTTP_X_AXIORHUB_USER': TFA.ADMIN[0], 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}


def regler_droit(desk, code):
    J.ensure_schema(desk)
    if J.droit_cabinet(desk) != code:
        J.enregistrer_droit_cabinet(desk, 'cabinet', 'administrateur', {'droit': code, 'version': J._etat(desk)['version'], 'cle': uuid.uuid4().hex,
                                                                        'confirme': True})
    return J.droit_cabinet(desk)


class Base(TFA.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def brouillon(self, ht='750'):
        return fact.prepare(self.desk, *TFA.AVOCAT, 'facture', TFA.MID, {'sous_type': 'libre', 'date_prestation': jour(0).isoformat(), 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1', 'prix_unitaire_ht': ht}]}, '')

    def page(self, args):
        return web5653.page(self.desk, {}, '/p', ENV, args)

    def sans_interdits(self, html, code, ou):
        for mot in INTERDITS:
            self.assertNotIn(mot, html, '%s : « %s » affiché pour le droit %s' % (ou, mot, code))
        if code in ('UK-EAW', 'US'):
            self.assertNotIn('€', html, '%s : euro affiché pour le droit %s' % (ou, code))


# ================================================================================================ R2 : régime fiscal
class Regime(Base):
    def test_trois_regimes_selon_le_droit_du_cabinet(self):
        self.assertEqual(FP.regime(self.desk), 'fr')
        self.assertFalse(fact._regime_ca(self.desk))
        regler_droit(self.desk, 'CA-QC')
        self.assertEqual(FP.regime(self.desk), 'ca')
        self.assertTrue(fact._regime_ca(self.desk))
        for code in PACKS:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                self.assertEqual(FP.regime(self.desk), 'pack')
                self.assertFalse(fact._regime_ca(self.desk))      # jamais les taxes canadiennes
                self.assertTrue(fact._regime_pack(self.desk))

    def test_taxe_du_pack_annoncee_non_relue_et_aucune_taxe_us(self):
        for code in PACKS:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                nom, taux, taxe = TAXES[code]
                d = self.brouillon()
                fis = d['snapshot']['fiscal']
                self.assertEqual(fis['regime'], 'pack')
                self.assertNotIn('taxes_ca', fis)
                self.assertEqual(d['snapshot']['totaux']['tva_cents'], taxe)
                self.assertEqual(d['template_id'], 'pk:14-facture-neutre')
                self.assertIn(FP.note_mentions(code), fis['avertissements'])
                if taux:
                    self.assertEqual(fis['taxe_pack']['libelle'], nom)
                    self.assertTrue(any(FP.note_taux(code) in a for a in fis['avertissements']))
                else:
                    self.assertIn(FP.NOTE_SANS_TAXE, fis['avertissements'])
                if J.droit_ouvert(code):                          # 5.6.132 : droit ouvert, mention visible mais rien n'est bloqué
                    self.assertEqual(fis['bloquants'], [])
                    self.assertIn(FP.VERIFIER_OUVERT, fis['avertissements'])
                    self.assertIn('à vérifier', FP.note_taux(code))
                else:
                    self.assertIn(FP.CONFIRMATION, fis['bloquants'])
                apercu = fact.preview(self.desk, *TFA.AVOCAT, d['id'])['texte']
                for mot in ('TPS', 'TVQ', 'TVH', 'Lieu de fourniture', 'SIREN', 'Code de déontologie', 'HT', 'TVA'):
                    self.assertNotIn(mot, apercu, '%s dans l’aperçu (%s)' % (mot, code))

    def test_devise_et_format_du_profil(self):
        attendus = {'DE': '892,50 €', 'UK-EAW': '£900.00', 'US': '$750.00'}
        for code, montant in attendus.items():
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                d = self.brouillon()
                self.assertEqual(FP.montant(self.desk, d['snapshot']['totaux']['ttc_cents']).replace('\xa0', ' '), montant)

    def test_taxe_modifiable_par_le_cabinet(self):
        regler_droit(self.desk, 'DE')
        ent = fact.entity(self.desk)
        fact.save_entity(self.desk, *TFA.ADMIN, {'taxe_libelle': 'Umsatzsteuer (ermäßigt)', 'taxe_taux': '7', 'version': ent['version']})
        d = self.brouillon()
        self.assertEqual(d['snapshot']['fiscal']['taxe_pack']['origine'], 'cabinet')
        self.assertEqual(d['snapshot']['totaux']['tva_cents'], 5250)
        with self.assertRaises(Stop) as ex:
            fact.save_entity(self.desk, *TFA.ADMIN, {'taxe_libelle': 'X', 'taxe_taux': 'dix', 'version': fact.entity(self.desk)['version']})
        self.assertEqual(str(ex.exception), 'fp121_taux_invalide')
        self.assertTrue(FP.message('fp121_taux_invalide'))
        fact.save_entity(self.desk, *TFA.ADMIN, {'taxe_origine': 'pack', 'version': fact.entity(self.desk)['version']})
        self.assertEqual(FP.taxe_cabinet(self.desk)['origine'], 'pack')

    def test_saisie_libre_pour_un_cabinet_americain(self):
        regler_droit(self.desk, 'US')
        fact.save_entity(self.desk, *TFA.ADMIN, {'taxe_libelle': 'Sales tax', 'taxe_taux': '6,25', 'delai_paiement_jours': '90',
                                                  'version': fact.entity(self.desk)['version']})
        d = self.brouillon('100')
        self.assertEqual(d['snapshot']['totaux']['tva_cents'], 625)
        self.assertEqual(fact.entity(self.desk)['conditions']['delai_paiement_jours'], 90)

    def test_emission_apres_confirmation_pour_un_droit_sans_module(self):
        regler_droit(self.desk, 'US')
        d = self.brouillon()
        self.assertFalse(fact.check(self.desk, *TFA.AVOCAT, d['id'])['conforme'])
        d = fact.update(self.desk, *TFA.AVOCAT, d['id'], {'choix_fiscal': {'confirme': True}}, fact.get(self.desk, d['id'])['version'])
        rapport = fact.check(self.desk, *TFA.AVOCAT, d['id'])
        self.assertNotIn(FP.CONFIRMATION, rapport['bloquants'])
        self.assertIn(FP.NOTE_MENTIONS, rapport['avertissements'])
        self.assertEqual(rapport['bloquants'], [], rapport)
        d = fact.approve(self.desk, *TFA.AVOCAT, d['id'], fact.get(self.desk, d['id'])['version'])
        self.assertTrue(fact.issue(self.desk, *TFA.AVOCAT, d['id'], 'emission-' + self.cle())['number'])

    def test_emission_sans_barriere_pour_un_droit_ouvert_puis_avoir_fige(self):   # 5.6.132 : la relecture n'est plus une condition
        regler_droit(self.desk, 'UK-EAW')
        d = self.brouillon()
        rapport = fact.check(self.desk, *TFA.AVOCAT, d['id'])
        self.assertNotIn(FP.CONFIRMATION, rapport['bloquants'])
        self.assertIn(FP.NOTE_MENTIONS_OUVERT, rapport['avertissements'])
        self.assertEqual(rapport['bloquants'], [], rapport)
        d = fact.approve(self.desk, *TFA.AVOCAT, d['id'], fact.get(self.desk, d['id'])['version'])
        d = fact.issue(self.desk, *TFA.AVOCAT, d['id'], 'emission-' + self.cle())
        self.assertTrue(d['number'])
        self.assertEqual(d['snapshot']['emis']['pack']['devise'], 'GBP')
        self.assertNotIn('ca', d['snapshot']['emis'])
        av = fact.credit_note(self.desk, *TFA.AVOCAT, d['id'], 'Erreur de libellé (fictive)')
        self.assertEqual(av['snapshot']['fiscal']['regime'], 'pack')
        self.assertEqual(av['snapshot']['pack_fige']['taux'], '20')
        self.assertEqual(av['template_id'], 'pk:15-avoir-neutre')

    def test_aucune_plateforme_francaise_ni_plafond_francais(self):
        regler_droit(self.desk, 'DE')
        with self.assertRaises(Stop):
            fact.save_entity(self.desk, *TFA.ADMIN, {'transport': 'chorus_pro', 'version': fact.entity(self.desk)['version']})
        fact.save_entity(self.desk, *TFA.ADMIN, {'delai_paiement_jours': '90', 'version': fact.entity(self.desk)['version']})

    def test_fiche_rapide_refusee_hors_france(self):
        from agent import factures56118 as F18
        regler_droit(self.desk, 'ES')
        fiche = F18.fiche_vide()
        fiche['client']['denomination'] = 'DURAND S.L. (ficticia)'
        codes = [x['code'] for x in F18.controles(self.desk, fiche)]
        self.assertIn('taxes_hors_france', codes)
        self.assertNotIn('taxes_canadiennes', codes)


# ================================================================================================ R2 : écrans
class Ecrans(Base):
    def test_editeur_reglages_et_listes_sans_rien_de_canadien_ni_de_francais(self):
        for code in PACKS:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                d = self.brouillon()
                html = self.page({'document': d['id']})
                self.sans_interdits(html, code, 'éditeur de facture')
                self.assertIn('data-fp121-regime="pack"', html)
                self.assertIn(FP.note_mentions(code), html)
                self.assertIn(FP.VERIFIER_OUVERT if J.droit_ouvert(code) else FP.CONFIRMER, html)
                self.assertEqual(FP.CONFIRMER in html, not J.droit_ouvert(code))
                reglages = self.page({'vue': 'reglages'})
                self.sans_interdits(reglages, code, 'Facturation › Réglages')
                self.assertIn('data-fp121-taxe', reglages)
                self.assertIn('Facture (modèle neutre', reglages)
                self.assertNotIn('Facture — présentation sobre', reglages)
                if TAXES[code][1]:
                    self.assertIn('%s %s %%' % TAXES[code][:2], reglages)
                    self.assertIn(FP.note_taux(code), reglages)
                else:
                    self.assertIn(FP.NOTE_SANS_TAXE, reglages)
                for vue in ('tableau', 'documents', 'dossiers', 'honoraires', 'pilotage'):
                    self.sans_interdits(self.page({'vue': vue}), code, 'Facturation › %s' % vue)
                self.assertNotIn('vue=electronique', self.page({'vue': 'tableau'}))

    def test_fiche_du_dossier_facturation_et_gestion(self):
        for code in ('DE', 'US'):
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                entete = FA.entete(self.desk, TFA.AVOCAT, TFA.MID)
                self.assertNotIn('TPS', entete['tva']['valeur'])
                self.assertNotIn('québécois', entete['tva']['source'])
                html = W.onglet_html(self.desk, {'owner': TFA.AVOCAT[0]}, '/p', {'id': TFA.MID}, {})
                self.sans_interdits(html, code, 'fiche › Facturation')
                self.assertIn(FP.CATALOGUE_A_FOURNIR, html)                 # barème vide annoncé dans la fiche
                g = gestion_ui5697.gestion_html(self.desk, TFA.AVOCAT, '/p', TFA.MID)
                self.assertNotIn(' HT<', g)
                self.assertNotIn(' TTC<', g)
                self.assertIn('avant taxes', g)
                if code == 'US':
                    self.assertIn('$0.00', g)
                bloc = web5653.matter_block_html(self.desk, '/p', TFA.MID)
                self.assertNotIn('(HT)', bloc)

    def test_droit_francais_et_quebecois_inchanges(self):
        d = self.brouillon()
        self.assertNotEqual(d['snapshot']['fiscal']['regime'], 'pack')
        self.assertFalse(d['template_id'].startswith('pk:'))
        reglages = self.page({'vue': 'reglages'})
        for attendu in ('Régime de TVA du cabinet', 'SuperPDP (Factur-X)', 'Délai de paiement (jours, 60 au plus)'):
            self.assertIn(attendu, reglages)
        self.assertNotIn('modèle neutre', reglages)
        self.assertNotIn('data-fp121', self.page({'document': d['id']}))
        g = gestion_ui5697.gestion_html(self.desk, TFA.AVOCAT, '/p', TFA.MID)
        self.assertIn(' HT<', g)
        with self.assertRaises(Stop):
            fact.save_entity(self.desk, *TFA.ADMIN, {'delai_paiement_jours': '90', 'version': fact.entity(self.desk)['version']})
        regler_droit(self.desk, 'CA-QC')
        q = self.brouillon()
        self.assertEqual(q['snapshot']['fiscal']['regime'], 'taxes_ca')
        self.assertEqual(q['template_id'], 'qc:12-facture-quebec')
        self.assertNotIn('data-fp121', self.page({'document': q['id']}))


# ================================================================================================ R6 : barème et catalogue
class Bareme(Base):
    def test_bareme_vide_et_annonce_pour_un_autre_droit(self):
        self.assertEqual(len(FA.bareme(self.desk)['lignes']), len(FA.BAREME_DEFAUT))           # droit français : inchangé
        regler_droit(self.desk, 'ES')
        self.assertEqual(FA.bareme(self.desk)['lignes'], [])
        html = W.section_bareme_html(self.desk, '/p', *TFA.ADMIN)
        self.assertIn(FP.CATALOGUE_A_FOURNIR, html)
        self.assertNotIn('Postulation', html)
        self.assertNotIn('Taux BCE', html)
        FA.enregistrer_bareme(self.desk, TFA.AVOCAT, {'nouvelle_libelle': 'Consulta (ficticia)', 'nouvelle_minutes': '60', 'nouvelle_mode': 'temps'})
        self.assertEqual([l['libelle'] for l in FA.bareme(self.desk)['lignes']], ['Consulta (ficticia)'])

    def test_catalogue_des_prestations_sans_trame_francaise(self):
        regler_droit(self.desk, 'UK-EAW')
        html = catalogue56109.section_html(self.desk, '/p', *TFA.ADMIN)
        self.assertIn(FP.CATALOGUE_A_FOURNIR, html)
        for mot in ('Postulation', 'Partir d’une trame', 'tribunal judiciaire', '€ HT', 'HT (€)'):
            self.assertNotIn(mot, html)
        self.assertIn('Ajouter une prestation', html)
        estimation = self.page({'vue': 'honoraires'})
        self.assertIn('data-fp121-catalogue', estimation)
        self.assertNotIn('Postulation', estimation)


# ================================================================================================ R5 : Toutes les fonctions et aide
class Fonctions(Base):
    def contexte(self, code):
        dossier = packs56121.dossier_du_code(code)
        caches = packs56121.masquees(None, dossier)
        return (patch.object(packs56121, 'droit_contexte', return_value=dossier),
                patch.object(packs56121, 'permise_contexte', side_effect=lambda fid: fid not in caches))

    def test_fonctions_francaises_absentes_hors_droit_francais(self):
        for code in PACKS + ('CA-QC',):
            with self.subTest(droit=code):
                a, b = self.contexte(code)
                with a, b:
                    ids = {r['id'] for r in fonctions5631.entries(None, 'administrateur', 'fr')}
                    for fid in ('formulaires', 'cessions', 'corporate'):
                        self.assertNotIn(fid, ids)
                    html = fonctions5631.panel_html('/p', '/aujourdhui', None, 'administrateur', 'fr')
                for mot in ('RPVA', 'e-Barreau', 'INPI', 'Cerfa', 'Infogreffe', 'BODACC', 'Légifrance', 'Cabinet individuel · France', 'acte d’avocat'):
                    self.assertNotIn(mot, html, '« %s » dans Toutes les fonctions (%s)' % (mot, code))
                for fid in ('lre_fr', 'efacture_fr', 'rpva_ebarreau', 'registres_fr', 'carpa'):
                    self.assertFalse(packs56121.fonction_disponible(None, fid, code=code))
        for fid in ('lre_fr', 'efacture_fr'):
            self.assertTrue(packs56121.fonction_disponible(None, fid, code='FR'))
        self.assertTrue(packs56121.fonction_disponible(None, 'fideicommis', code='CA-QC'))       # le québécois reste

    def test_droit_francais_inchange(self):
        a, b = self.contexte('FR')
        with a, b:
            ids = {r['id'] for r in fonctions5631.entries(None, 'administrateur', 'fr')}
            html = fonctions5631.panel_html('/p', '/aujourdhui', None, 'administrateur', 'fr')
        self.assertTrue({'formulaires', 'cessions', 'corporate', 'signature_electronique'} <= ids)
        self.assertIn('e-Barreau', html)

    def test_aide_suit_et_annonce(self):
        i18n5631.set_lang('fr')
        a, b = self.contexte('DE')
        with a, b:
            rows = {r['id']: r for r in fonctions5631.entries(None, 'administrateur', 'fr')}
            self.assertNotIn('formulaires', rows)
            fiche = aide5631._article_html('/p', rows['propriete_industrielle'], 'fr')
            liste = aide5631._famille_html('/p', 'rechercher', [rows['propriete_industrielle']], 'fr')
        self.assertIn('data-pf121-aide', fiche)
        self.assertIn(aide5631.NOTE_FICHE, fiche)
        self.assertNotIn('INPI', liste)
        a, b = self.contexte('FR')
        with a, b:
            rows = {r['id']: r for r in fonctions5631.entries(None, 'administrateur', 'fr')}
            self.assertNotIn('data-pf121-aide', aide5631._article_html('/p', rows['propriete_industrielle'], 'fr'))


# ================================================================================================ G16, M7, M3
class Registres(Base):
    def test_prestataires_francais_replies_hors_droit_francais(self):
        html = sorties56113.carte_html(self.desk, '/p')
        self.assertNotIn('data-pf121-francais', html)
        regler_droit(self.desk, 'DE')
        html = sorties56113.carte_html(self.desk, '/p')
        self.assertIn('data-pf121-francais', html)
        tableau, repli = html.split('data-pf121-francais', 1)
        for nom in ('AR24', 'Pappers', 'SuperPDP'):
            self.assertNotIn(nom, tableau.split('<h3>')[0].split('<tbody>', 1)[-1])
            self.assertIn(nom, repli)

    def test_note_loi25_selon_le_droit(self):
        regler_droit(self.desk, 'DE')
        html = loi25_56120.section_html(self.desk, '/p', 'administrateur')
        p = html.split('data-l25-profil="DE"', 1)[1].split('</p>', 1)[0]
        self.assertNotIn('Loi 25', p)
        self.assertIn('Droit allemand', p)
        self.assertIn('RGPD', p)


if __name__ == '__main__':
    unittest.main()

"""5.6.121 (lot QC, cahier § 13 : QC1 à QC3) : les nouveautés de la 5.6.121 suivent le droit applicable (droit du dossier, sinon du cabinet).

Règle : ce qui est propre au droit français (acte d'avocat électronique, e-Barreau et RPVA, eIDAS présenté comme le cadre, INPI en premier,
registres français, registre RGPD seul, « € HT », dates JJ/MM/AAAA) ne s'affiche que pour le droit français ; ce qui est propre au Québec
seulement pour le droit québécois et canadien ; tout autre droit reçoit une présentation neutre.

Données fictives seulement (DURAND, MARTIN, DOS-001, KERVILAC, example.test). Aucun service réel : les bases de test reprises bloquent toute
résolution de nom hors de la boucle locale ; les liens guidés (OPIC, REQ, Corporations Canada) ne sont jamais ouverts.
"""
import unittest
from unittest.mock import patch
import uuid

import test_v56121_facturation as TFA
import test_v56121_osint as TOS
import test_v56121_pi as TPI
import test_v56121_rgpd as TRG
import test_v56121_signature as TSG
from dates_relatives import jour
from faux_eacte56121 import FauxPilote
from agent import coffre_preuve56121 as C, eacte56121 as EA, ebarreau56121 as EB, juridiction56120 as J, signature_page56121 as P
from agent.common import Stop


def droit_cabinet(desk, code):
    J.ensure_schema(desk)
    return J.enregistrer_droit_cabinet(desk, 'cabinet', 'administrateur', {'droit': code, 'version': J._etat(desk)['version'], 'cle': uuid.uuid4().hex,
                                                                           'confirme': True})


def droit_dossier(desk, mid, code):
    J.ensure_schema(desk)
    desk.db.execute('INSERT OR REPLACE INTO juridiction56120_dossiers(matter, droit) VALUES(?,?)', (mid, code))
    desk.db.commit()


def autre_droit(code='DE'):
    """Droit « cadrage seulement » (lot à venir) : simulé au seul point de lecture du droit retenu."""
    return patch('agent.vocabulaire_qc56120.droit_retenu', lambda desk, matter_id=None: code)


# ================================================================================================ QC1 : signature électronique
class Signature(TSG.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)
        self.desk.c['docuseal56121_installation'] = 'paquet'
        self.connecter_docuseal()

    def test_cabinet_quebecois_ni_acte_electronique_ni_ebarreau(self):
        droit_cabinet(self.desk, 'CA-QC')
        vs = {v['id']: v for v in P.voies(self.desk, *TSG.AVOCAT)}
        self.assertNotIn('eacte', vs)
        self.assertNotIn('eIDAS', vs['docuseal']['raison'])
        self.assertIn('code à usage unique', vs['docuseal']['raison'])
        for args in ({}, {'dossier': TSG.base.MID}):
            html = P.page_html(self.desk, '/p', args, *TSG.AVOCAT)
            for absent in ('Acte d’avocat électronique', 'Actes d’avocat électroniques', 'e-Barreau', 'RPVA', 'eIDAS', 'liste de confiance de l’Union',
                           'sg121-eacte-saisie'):
                self.assertNotIn(absent, html)
            for present in ('Droit québécois et canadien (fédéral)', 'Loi concernant le cadre juridique des technologies de l’information',
                            'RLRQ, c. C-1.1', 'article 39', 'legisquebec.gouv.qc.ca/fr/document/lc/C-1.1', 'L.C. 2000, ch. 5', 'article 43',
                            'Horodatage (RFC 3161)', 'DocuSeal (serveur du cabinet)', 'Voir ce qui part'):
                self.assertIn(present, html)

    def test_refus_lisibles_cote_serveur(self):
        droit_cabinet(self.desk, 'CA-QC')
        with self.assertRaisesRegex(Stop, 'procedure_francaise_seulement'):
            EA.preparer(self.desk, None, TSG.AVOCAT, {'dossier': TSG.base.MID, 'fichiers': self.fichiers(), 'objet': 'Convention KERVILAC',
                                                      'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'}]})
        with self.assertRaisesRegex(Stop, 'procedure_francaise_seulement'):
            P.apercu(self.desk, None, TSG.AVOCAT, {'voie': 'eacte', 'dossier': TSG.base.MID, 'fichiers': self.fichiers('Convention.pdf')})
        with self.assertRaisesRegex(Stop, 'procedure_francaise_seulement'):
            EB.regler_expediteurs(self.desk, TSG.ADMIN, ['avis@example.test'])
        self.assertEqual(EB.section_html(self.desk, TSG.ADMIN, ''), '')
        for code in ('procedure_francaise_seulement',):
            self.assertIn('droit français', P.message(code))
            self.assertIn('droit français', EA.message(code))
            self.assertIn('droit français', EB.message(code))

    def test_droit_du_dossier_l_emporte_sur_le_cabinet(self):
        droit_dossier(self.desk, TSG.base.MID, 'CA-QC')                     # cabinet français, dossier québécois
        self.assertNotIn('eacte', [v['id'] for v in P.voies(self.desk, *TSG.AVOCAT, dossier=TSG.base.MID)])
        self.assertIn('eacte', [v['id'] for v in P.voies(self.desk, *TSG.AVOCAT)])
        html = P.page_html(self.desk, '/p', {'dossier': TSG.base.MID}, *TSG.AVOCAT)
        self.assertNotIn('Acte d’avocat électronique', html)
        self.assertIn('RLRQ, c. C-1.1', html)
        html = P.page_html(self.desk, '/p', {}, *TSG.AVOCAT)
        self.assertIn('Acte d’avocat électronique', html)                     # sans dossier : droit du cabinet (français)
        self.assertNotIn('RLRQ, c. C-1.1', html)

    def test_acte_prepare_puis_dossier_quebecois_rien_n_est_ouvert(self):
        pilote = FauxPilote()
        with patch.object(EA, 'PILOTE_FABRIQUE', lambda controle: pilote):
            v = EA.preparer(self.desk, None, TSG.AVOCAT, {'dossier': TSG.base.MID, 'fichiers': self.fichiers(), 'objet': 'Convention KERVILAC',
                                                          'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'}]})
            droit_dossier(self.desk, TSG.base.MID, 'CA-QC')
            with self.assertRaisesRegex(Stop, 'procedure_francaise_seulement'):
                EA.etape(self.desk, TSG.AVOCAT, v['acte'])
        self.assertEqual(pilote.actions, [])

    def test_autre_droit_presentation_neutre(self):
        with autre_droit('DE'):
            vs = {v['id']: v for v in P.voies(self.desk, *TSG.AVOCAT)}
            html = P.page_html(self.desk, '/p', {'dossier': TSG.base.MID}, *TSG.AVOCAT)
        self.assertNotIn('eacte', vs)
        self.assertNotIn('eIDAS', vs['docuseal']['raison'])
        for absent in ('Acte d’avocat électronique', 'e-Barreau', 'RLRQ', 'LégisQuébec', 'liste de confiance de l’Union'):
            self.assertNotIn(absent, html)

    def test_france_inchangee(self):
        vs = {v['id']: v for v in P.voies(self.desk, *TSG.AVOCAT)}
        self.assertIn('eacte', vs)
        self.assertIn('eIDAS', vs['docuseal']['raison'])
        html = P.page_html(self.desk, '/p', {'dossier': TSG.base.MID}, *TSG.AVOCAT)
        for present in ('Actes d’avocat électroniques', 'Dépôts e-Barreau (avis du RPVA)', 'Horodatage qualifié (RFC 3161)'):
            self.assertIn(present, html)
        self.assertNotIn('RLRQ', html)

    def test_notice_du_coffre(self):
        self.assertEqual(C.notice('FR'), C.NOTICE)
        for code in ('CA-QC', 'DE'):
            n = C.notice(code).lower()
            self.assertNotIn('eidas', n)
            self.assertNotIn('union européenne', n)
            self.assertIn('sha256sums', n)


# ================================================================================================ QC2 : propriété industrielle (OPIC)
class ProprieteIndustrielle(TPI.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def test_dossier_quebecois_opic_en_premier_sans_appel(self):
        droit_dossier(self.d, 'DOS-001', 'CA-QC')
        pg = TPI.PI.pistes_guidees(self.d, 'DOS-001')
        self.assertEqual(pg['ordre'][0], 'OPIC')
        self.assertEqual([x['type'] for x in pg['opic']['liens']], ['marque', 'brevet', 'dessin', 'droit_auteur'])
        self.assertTrue(all(x['lien'].startswith('https://www.ic.gc.ca/') for x in pg['opic']['liens']))
        html = TPI.PI.page_html(self.d, TPI.PREFIX, {'dossier': 'DOS-001'}, *TPI.AVOCAT)
        self.assertLess(html.index('data-pi121-opic-section'), html.index('data-pi121-form'))
        self.assertIn('Office de la propriété intellectuelle du Canada', html)
        self.assertLess(html.index('value="pi_euipo"'), html.index('value="pi_inpi"'))
        self.assertNotIn('value="pi_inpi" checked', html)                     # rien de français coché d'office
        self.assertEqual(self.faux.requetes if hasattr(self.faux, 'requetes') else [], [])

    def test_france_inpi_en_premier_opic_en_lien(self):
        pg = TPI.PI.pistes_guidees(self.d, 'DOS-001')
        self.assertEqual(pg['ordre'][0], 'INPI')
        html = TPI.PI.page_html(self.d, TPI.PREFIX, {'dossier': 'DOS-001'}, *TPI.AVOCAT)
        self.assertGreater(html.index('data-pi121-opic-section'), html.index('data-pi121-form'))
        self.assertIn('Recherches dans les registres officiels de l’INPI, de l’EUIPO et de l’OEB.', html)
        self.assertLess(html.index('value="pi_inpi"'), html.index('value="pi_euipo"'))

    def test_autre_droit_ordre_neutre(self):
        with autre_droit('DE'):
            pg = TPI.PI.pistes_guidees(self.d, 'DOS-001')
        self.assertNotIn(pg['ordre'][0], ('INPI', 'OPIC'))

    def test_route_etat(self):
        droit_cabinet(self.d, 'CA-QC')
        out = self.api('etat', methode='GET')
        self.assertEqual(out['status'], '200 OK')
        self.assertTrue(out['json']['pistes_guidees']['opic_en_premier'])


# ================================================================================================ QC2 : recherches ouvertes (REQ, Corporations Canada)
class RecherchesOuvertes(TOS.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def entreprise(self):
        return {'nature': 'entreprise', 'terme': 'ZORVAL', 'finalite': 'verification_cocontractant', 'dossier': 'DOS-001'}

    def test_dossier_quebecois_liens_guides_sans_envoi(self):
        droit_dossier(self.d, 'DOS-001', 'CA-QC')
        ap = TOS.RO.apercu(self.d, *TOS.AVOCAT, self.entreprise())
        self.assertEqual([x['registre'] for x in ap['envois']], ['req', 'corporations_canada'])
        self.assertTrue(all(x['lien_guide'] for x in ap['envois']))
        self.assertNotIn('Annuaire des entreprises', str(ap['envois']))
        self.strict(True)                                                     # liens guidés : rien ne part, même en mode local strict
        out = self.chercher(self.entreprise())
        liens = [p['lien'] for p in out['pistes']]
        self.assertTrue(any('quebec.ca' in l for l in liens))
        self.assertTrue(any('ised-isde.canada.ca' in l for l in liens))
        self.assertTrue(all(p['type'] == 'lien' for p in out['pistes']))
        self.assertEqual(self.faux.requetes, [])

    def test_vocabulaire_et_champ(self):
        droit_dossier(self.d, 'DOS-001', 'CA-QC')
        self.assertIn('huissier de justice', TOS.RO.avert_site('CA-QC'))
        self.assertIn('commissaire de justice', TOS.RO.avert_site('FR'))
        self.assertNotIn('commissaire', TOS.RO.avert_site('DE'))
        html = TOS.RO.page_html(self.d, TOS.PREFIX, {'dossier': 'DOS-001'}, *TOS.AVOCAT)
        self.assertIn('Nom ou NEQ', html)
        self.assertNotIn('Nom ou SIREN', html)
        self.assertIn('Nom ou SIREN', TOS.RO.page_html(self.d, TOS.PREFIX, {}, *TOS.AVOCAT))

    def test_autre_droit_aucun_registre_francais(self):
        with autre_droit('DE'), self.assertRaisesRegex(Stop, 'osint_registres_droit'):
            TOS.RO.apercu(self.d, *TOS.AVOCAT, self.entreprise())
        self.assertIn('registre officiel', TOS.RO.message('osint_registres_droit'))


# ================================================================================================ QC3 : registre RGPD → Loi 25
class RegistreLoi25(TRG.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def test_dossier_quebecois_renvoi_loi25(self):
        droit_dossier(self.d, 'DOS-001', 'CA-QC')
        bloc = TRG.R.bloc_dossier(self.d, '/p', {'id': 'DOS-001'}, TRG.AVOCAT)
        self.assertIn('Loi 25', bloc)
        self.assertIn('30 jours', bloc)
        self.assertIn('/parametres?rubrique=cabinet#l25-demandes', bloc)
        self.assertNotIn('Registre RGPD du dossier', bloc)
        with self.assertRaisesRegex(Stop, 'rgpd56121_dossier_loi25'):
            self.inscrire(dossier='DOS-001')
        with self.assertRaisesRegex(Stop, 'rgpd56121_dossier_loi25'):
            TRG.R.registre_dossier(self.d, *TRG.AVOCAT, 'DOS-001')
        html = TRG.R.registre_html(self.d, '/p', *TRG.AVOCAT, {'dossier': 'DOS-001'})
        self.assertIn('Loi 25', html)
        self.assertNotIn('Base légale', html)
        self.assertIn('Loi 25', TRG.R.message('rgpd56121_dossier_loi25'))
        self.assertTrue(self.inscrire()['numero'])                            # sans dossier : registre RGPD du cabinet inchangé

    def test_dossier_francais_inchange(self):
        bloc = TRG.R.bloc_dossier(self.d, '/p', {'id': 'DOS-001'}, TRG.AVOCAT)
        self.assertIn('Registre RGPD du dossier', bloc)
        self.assertTrue(self.inscrire(dossier='DOS-001')['numero'])

    def test_autre_droit_note_neutre(self):
        with autre_droit('DE'):
            html = TRG.R.registre_html(self.d, '/p', *TRG.AVOCAT, {'dossier': 'DOS-001'})
        self.assertIn('data-rg121-autre-droit="DE"', html)


# ================================================================================================ QC3 : facturation (devise, taxes, dates)
class Facturation(TFA.Base):
    def setUp(self):
        super().setUp()
        J._PRETS.clear()
        self.addCleanup(J.effacer)

    def test_bareme_cabinet_quebecois_en_dollars_avant_taxes(self):
        droit_cabinet(self.desk, 'CA-QC')
        html = TFA.W.section_bareme_html(self.desk, '/p', *TFA.ADMIN)
        self.assertNotIn('€', html)
        self.assertNotIn(' HT', html)
        self.assertNotIn('⟦', html)
        self.assertIn('$, avant taxes', html)
        self.assertIn('TPS 5 % et TVQ 9,975 %', html)
        self.assertIn('$', TFA.FA.fmt_cabinet(self.desk, 123456))

    def test_bareme_cabinet_francais_inchange(self):
        html = TFA.W.section_bareme_html(self.desk, '/p', *TFA.ADMIN)
        self.assertIn('Montant par défaut (€ HT, forfait)', html)
        self.assertIn('Taux horaire par défaut (€ HT)', html)
        self.assertNotIn('⟦', html)
        self.assertIn('€', TFA.FA.fmt_cabinet(self.desk, 123456))

    def test_entete_du_dossier_en_dollars(self):
        droit_cabinet(self.desk, 'CA-QC')
        e = TFA.FA.entete(self.desk, TFA.AVOCAT, TFA.MID)
        self.assertTrue(all('$' in t['taux'] and '€' not in t['taux'] for t in e['taux']))
        self.assertTrue(all(isinstance(t['taux_cents'], int) for t in e['taux']))

    def test_relance_quebecoise_dates_du_profil(self):
        due = jour(-20).isoformat()
        with patch.object(J, 'droit', return_value='CA-QC'):
            textes = self.textes_relance(due)
        for s, b, n in textes:
            self.assertIn(due, b)
            self.assertNotIn('/'.join(reversed(due.split('-'))), b)
        textes = self.textes_relance(due)                                     # dossier français : JJ/MM/AAAA, inchangé
        self.assertIn('/'.join(reversed(due.split('-'))), textes[0][1])
        self.assertEqual(TFA.FA.date_relance(due, 'DE'), due)

    def textes_relance(self, due):
        d = self.facture_emise()
        doc = self.desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()
        return [TFA.FA.texte_relance(self.desk, n, doc, '900,00 $', due, 'Le cabinet (fictif)', True) for n in (1, 2, 3)]

    def test_montant_des_relances_dans_la_devise_du_cabinet(self):
        from agent import honoraires5653 as fees
        self.assertIn('€', TFA.rel._montant_cabinet(self.desk, fees, 90000))
        droit_cabinet(self.desk, 'CA-QC')
        m = TFA.rel._montant_cabinet(self.desk, fees, 90000)
        self.assertIn('$', m)
        self.assertNotIn('€', m)


if __name__ == '__main__':
    unittest.main()

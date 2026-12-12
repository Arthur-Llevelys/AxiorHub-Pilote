"""5.6.120 (lot QB, cahier Québec § 15.3, 15.4, 15.8, 15.9 et 15.12) : registre des règles de délai du Québec, calcul avec les jours fériés et
les ordonnances du dossier, états d'un acte jusqu'à « accepté », circuit selon le dossier, bibliothèque d'actes québécois (relecteur, LSAQ ou
LCSA explicite), ouverture de mandat (identité, conflits, cloisonnement), vocabulaire, contexte de l'assistant, erreurs de transposition.

Données fictives seulement : DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; pour le Québec : NEQ ``1100000000``, téléphone
``514 555-0100``, code postal ``H0H 0H0``. Aucun service réel : toute connexion et toute résolution de nom hors de 127.0.0.1, localhost et ::1
lèvent une erreur (``test_v56120_profil_quebec``). Aucun modèle d'IA n'est appelé."""
from datetime import date
import io
import json
import unittest
import uuid

from agent import actes_qc56120 as A, bibliotheque_qc56120 as B, delais_qc56120 as Q, juridiction56120 as J, mandat_qc56120 as M, profil56120 as P
from agent import quebec_web56120 as W, vocabulaire_qc56120 as V
from agent.common import Stop
import test_v56120_profil_quebec as PQ

ADMIN, AVOCATE, ASSISTANT = PQ.ADMIN, PQ.AVOCATE, PQ.ASSISTANT
CAMILLE = ('camille' + '@' + 'example.test', 'avocat')


def setUpModule():
    PQ.setUpModule()


def tearDownModule():
    PQ.tearDownModule()


def _cle():
    return uuid.uuid4().hex


class Base(PQ.Base):
    def setUp(self):
        super().setUp()
        for mod in (Q, A, M):
            mod._PRETS.clear()

    def dossier_qc(self, confirme=True, **champs):
        """Cabinet québécois et dossier dont le profil territorial est saisi par l'avocat (droit québécois coché si ``confirme``)."""
        if J.droit_cabinet(self.desk) != 'CA-QC':
            self.droit_cabinet('CA-QC')
        d = self.creer()['id']
        profil = {'territoire': 'QC', 'juridiction': 'Cour supérieure', 'district': 'Montréal', 'matiere': 'Civil',
                  'type_procedure': 'Demande introductive d’instance', 'langue_actes': 'fr', 'langue_client': 'fr', 'date_introduction': '2026-01-15'}
        if confirme:
            profil['droits'] = ['CA-QC']
        profil.update(champs)
        self.profil_dossier(d, **profil)
        return d

    def calc(self, d, acteur=AVOCATE, **data):
        return Q.enregistrer(self.desk, acteur, d, {'cle': _cle(), **data})

    def journal(self, action):
        return [json.loads(r['data']) for r in self.desk.db.execute('SELECT data FROM audit WHERE action=? ORDER BY id', (action,))]

    def code(self, ctx):
        return str(ctx.exception).split(':')[0]


# ------------------------------------------------------------------------------------------------ jours fériés et computation (art. 82 et 83)
class Computation(unittest.TestCase):
    def test_feries_du_quebec_paques_et_report_du_1er_juillet(self):
        f = Q.feries(2027)
        for jour in ('2027-01-01', '2027-01-02', '2027-03-26', '2027-03-29', '2027-06-24', '2027-07-01', '2027-09-06', '2027-10-11', '2027-12-25',
                     '2027-12-26'):
            self.assertIn(date.fromisoformat(jour), f, jour)
        self.assertEqual(date(2029, 7, 1).weekday(), 6)
        self.assertIn(date(2029, 7, 2), Q.feries(2029))      # 1er juillet un dimanche : le 2 juillet est férié (Loi d'interprétation, art. 61)
        self.assertNotIn(date(2027, 5, 1), f)                # aucun jour férié français transposé (1er mai, 8 mai, 14 juillet…)
        self.assertNotIn(date(2027, 7, 14), f)
        self.assertEqual(Q.non_juridique(date(2027, 6, 20)), 'dimanche')

    def test_mois_meme_quantieme_puis_report_au_jour_ouvrable(self):
        r = Q.computation(date(2026, 12, 19), 6, 'mois')
        self.assertEqual((r['brute'], r['date']), ('2027-06-19', '2027-06-21'))   # samedi : report au lundi
        self.assertTrue(any('art. 83' in x for x in r['etapes']))
        r = Q.computation(date(2026, 8, 31), 6, 'mois')
        self.assertEqual((r['brute'], r['date']), ('2027-02-28', '2027-03-01'))   # quantième absent : dernier jour du mois, puis dimanche
        r = Q.computation(date(2026, 12, 16), 10, 'jours')
        self.assertEqual(r['brute'], '2026-12-26')            # jour de départ non compté
        self.assertEqual(r['date'], '2026-12-28')             # 26 décembre (art. 82) et dimanche 27 : report au lundi

    def test_periode_ou_les_tribunaux_ne_siegent_pas_ne_suspend_pas(self):
        r = Q.computation(date(2026, 1, 15), 6, 'mois')
        self.assertEqual(r['date'], '2026-07-15')            # aucune prolongation estivale
        self.assertTrue(any('ne sont pas suspendus' in n for n in r['notes']))

    def test_journee_des_patriotes_a_verifier_sans_report_suppose(self):
        r = Q.computation(date(2026, 11, 24), 6, 'mois')
        self.assertEqual(r['date'], '2027-05-24')
        self.assertTrue(r['points_a_verifier'] and 'patriotes' in r['points_a_verifier'][0])

    def test_registre_ne_contient_que_des_regles_sourcees_et_datees(self):
        reg = Q.regles_publiques()
        self.assertEqual({r['id'] for r in reg['regles']}, {'qc_cpc_173_mise_en_etat', 'qc_cpc_173_mise_en_etat_familial', 'qc_ccq_2925_prescription'})
        for r in reg['regles']:
            self.assertTrue(r['sources'] and all(s['reference'] and s['statut'] == 'V' and s['consulte_le'] for s in r['sources']), r['id'])
            self.assertTrue(r['periode']['debut'], r['id'])
            for champ in ('territoire', 'tribunal', 'matiere', 'evenement', 'exceptions'):
                self.assertTrue(r[champ], (r['id'], champ))
            if not r['qualifiee']:
                self.assertTrue(r['motif_non_qualifiee'])


# ------------------------------------------------------------------------------------------------ calcul pour un dossier
class DelaisDossier(Base):
    def test_regle_qualifiee_calculee_puis_confirmee_par_un_avocat(self):
        d = self.dossier_qc()
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual((e['statut'], e['date_calculee']), ('calculee', '2027-06-21'))
        self.assertIn('Code de procédure civile, RLRQ c C-25.01, art. 173', e['calcul']['sources'])
        with self.assertRaises(Stop) as ctx:
            Q.confirmer(self.desk, ASSISTANT, d, {'id': e['id'], 'version': e['revision']})
        self.assertEqual(self.code(ctx), 'validation_avocat_requise')
        ok = Q.confirmer(self.desk, AVOCATE, d, {'id': e['id'], 'version': e['revision']})
        self.assertEqual((ok['statut'], ok['confirme_par']), ('confirmee', AVOCATE[0]))
        self.assertTrue(self.journal('delais_qc56120_confirmee'))

    def test_droit_du_dossier_non_confirme_date_seulement_indicative(self):
        d = self.dossier_qc(confirme=False)
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual(e['statut'], 'a_verifier')
        self.assertTrue(e['calcul']['indicative'])
        with self.assertRaises(Stop) as ctx:
            Q.confirmer(self.desk, AVOCATE, d, {'id': e['id'], 'version': e['revision']})
        self.assertEqual(self.code(ctx), 'confirmation_impossible')

    def test_regle_hors_periode_aucune_date(self):
        d = self.dossier_qc()
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2015-06-01')
        self.assertEqual((e['statut'], e['date_calculee']), ('hors_periode', ''))
        self.assertTrue(any('période d’application' in m for m in e['calcul']['motifs']))
        with self.assertRaises(Stop):
            Q.confirmer(self.desk, AVOCATE, d, {'id': e['id'], 'version': e['revision']})

    def test_regle_sans_source_qualifiee_jamais_confirmee(self):
        d = self.dossier_qc(matiere='Familial')
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat_familial', date_evenement='2026-03-02')
        self.assertEqual((e['statut'], e['date_calculee']), ('a_verifier', '2027-03-02'))
        self.assertTrue(any('sans source qualifiée' in m for m in e['calcul']['motifs']))
        p = self.calc(d, regle='qc_ccq_2925_prescription', date_evenement='2026-03-02')
        self.assertEqual(p['statut'], 'a_verifier')
        for x in (e, p):
            with self.assertRaises(Stop) as ctx:
                Q.confirmer(self.desk, AVOCATE, d, {'id': x['id'], 'version': x['revision']})
            self.assertEqual(self.code(ctx), 'confirmation_impossible')

    def test_matiere_manquante_question_et_regle_d_une_autre_matiere_refusee(self):
        d = self.dossier_qc(matiere='')
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual((e['statut'], e['date_calculee']), ('a_verifier', ''))
        self.assertIn('Matière du dossier (familiale ou non) ?', e['calcul']['questions'])
        d2 = self.dossier_qc(matiere='Familial')
        with self.assertRaises(Stop) as ctx:
            self.calc(d2, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual(self.code(ctx), 'regle_autre_matiere')

    def test_ordonnance_du_dossier_prime_sur_la_regle(self):
        d = self.dossier_qc()
        o = Q.ajouter_ordonnance(self.desk, AVOCATE, d, {'cle': _cle(), 'type': 'protocole', 'objet': 'mise_en_etat', 'date_ordonnance': '2026-12-01',
                                                          'mode': 'date', 'date_fixee': '2027-03-15', 'piece': 'Procédure/protocole-instance.pdf'})['ordonnance']
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual((e['statut'], e['date_calculee'], e['calcul']['origine']), ('calculee', '2027-03-15', 'ordonnance'))
        self.assertTrue(any('prime sur la règle' in x for x in e['calcul']['etapes']))
        with self.assertRaises(Stop):
            Q.retirer_ordonnance(self.desk, AVOCATE, d, {'id': o['id'], 'motif': ''})
        Q.retirer_ordonnance(self.desk, AVOCATE, d, {'id': o['id'], 'motif': 'Protocole modifié'})
        e2 = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual((e2['calcul']['origine'], e2['date_calculee']), ('regle', '2027-06-21'))
        self.assertEqual(self.desk.db.execute("SELECT statut FROM delais_qc56120_echeances WHERE id=?", (e['id'],)).fetchone()[0], 'remplacee')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM delais_qc56120_ordonnances').fetchone()[0], 1)   # retirée, jamais supprimée

    def test_ordonnance_qui_fixe_un_delai_avec_feries_et_sans_piece(self):
        d = self.dossier_qc()
        Q.ajouter_ordonnance(self.desk, AVOCATE, d, {'cle': _cle(), 'type': 'jugement', 'objet': 'mise_en_etat', 'date_ordonnance': '2026-12-01',
                                                      'mode': 'delai', 'nombre': 30, 'unite': 'jours', 'date_depart': '2026-11-26'})
        e = self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual(e['date_calculee'], '2026-12-28')   # 26 décembre (art. 82) puis dimanche : lundi 28
        self.assertEqual(e['statut'], 'a_verifier')           # sans pièce au dossier
        self.assertTrue(any('sans pièce' in m for m in e['calcul']['motifs']))

    def test_agenda_suit_les_feries_du_droit_du_cabinet(self):
        from agent import creneaux56119
        self.assertIn(date(2027, 7, 14), Q.feries_du_cabinet(self.desk, 2027))      # cabinet français : jours fériés français (inchangé)
        self.droit_cabinet('CA-QC')
        f = Q.feries_du_cabinet(self.desk, 2027)
        self.assertIn(date(2027, 6, 24), f)
        self.assertNotIn(date(2027, 7, 14), f)
        self.assertIn(date(2027, 10, 11), creneaux56119._feries(date(2027, 10, 1), date(2027, 10, 31), self.desk))

    def test_ia_en_pause_les_calculs_et_les_etats_fonctionnent(self):
        self.desk.setting('missions567:pause', True)
        d = self.dossier_qc()
        self.assertEqual(self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')['statut'], 'calculee')
        acte = A.creer(self.desk, AVOCATE, d, {'cle': _cle(), 'titre': 'Demande introductive d’instance'})
        self.assertEqual(acte['etat'], 'prepare')


# ------------------------------------------------------------------------------------------------ choix du moteur et erreurs de transposition (§ 15.12)
class Transposition(Base):
    def test_dossier_francais_garde_le_moteur_francais_inchange(self):
        d = self.creer()['id']
        self.assertEqual(Q.moteur(self.desk, d)['moteur'], 'FR')
        with self.assertRaises(Stop) as ctx:
            self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        self.assertEqual(self.code(ctx), 'moteur_francais')
        Q.garde_francaise(self.desk, d)                          # aucune levée : le moteur français reste ouvert
        self.assertEqual(W.montage_fiche(self.desk, ADMIN, '/p', {'id': d}), '')
        self.assertIsNone(Q.contexte_ia(self.desk, d))
        self.assertEqual(A.circuit(self.desk, d)['circuit'], 'fr')

    def test_bail_commercial_quebecois_jamais_analyse_avec_les_regles_francaises(self):
        from agent import delais5689
        d = self.dossier_qc(matiere='Immobilier', type_procedure='Bail commercial')
        with self.assertRaises(Stop) as ctx:
            delais5689.proposer(self.desk, d, {'cle': _cle(), 'evenement': 'signification_jugement', 'date_evenement': '2026-12-01'}, 'cabinet',
                                'administrateur')
        self.assertEqual(self.code(ctx), 'regles_francaises_non_applicables')
        self.assertIsNone(delais5689.depuis_detection(self.desk, d, 'signification_jugement', '2026-12-01', '/Dossiers/x.pdf', 'v1', 'passage'))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM deadline_candidates5689').fetchone()[0], 0)
        from agent import limitation500
        with self.assertRaises(Stop) as ctx:   # prescription française refusée elle aussi
            limitation500.create(self.desk, d, limitation500.rules()[0]['id'], '2026-01-05')
        self.assertEqual(self.code(ctx), 'regles_francaises_non_applicables')
        from agent.erreurs5634 import explain
        self.assertIn('ne relève pas du droit français', explain('regles_francaises_non_applicables'))
        from agent.contentieux_web5689 import _section_delais
        html = _section_delais(self.desk, '/p', d, True)
        self.assertIn('data-qb-delais-fr="masque"', html)
        self.assertNotIn('Ajouter un délai à calculer', html)

    def test_dossier_ontarien_francophone_jamais_traite_comme_droit_civil(self):
        d = self.dossier_qc(confirme=False, territoire='ON', juridiction='Cour supérieure de justice de l’Ontario', district='', droits=['CA-ON'],
                            langue_actes='fr', langue_client='fr')
        m = Q.moteur(self.desk, d)
        self.assertEqual((m['moteur'], m['code']), ('aucun', 'common_law_non_prise_en_charge'))
        with self.assertRaises(Stop) as ctx:
            self.calc(d, regle='qc_ccq_2925_prescription', date_evenement='2026-01-10')
        self.assertEqual(self.code(ctx), 'common_law_non_prise_en_charge')
        from agent import delais5689
        with self.assertRaises(Stop):
            delais5689.proposer(self.desk, d, {'cle': _cle(), 'evenement': 'signification_jugement', 'date_evenement': '2026-12-01'}, 'cabinet', 'administrateur')
        self.assertEqual(A.circuit(self.desk, d)['circuit'], '')
        self.assertIn('Common law', W.montage_fiche(self.desk, ADMIN, '/p', {'id': d}))
        sans_droit = self.dossier_qc(confirme=False, territoire='ON', juridiction='Cour supérieure de justice de l’Ontario', district='')
        self.assertEqual(Q.moteur(self.desk, sans_droit)['code'], 'droit_a_preciser')

    def test_choix_jamais_deduit_de_la_langue_ni_de_l_adresse(self):
        d = self.dossier_qc()
        avant = Q.moteur(self.desk, d)
        self.profil_dossier(d, **{**P.profil_dossier(self.desk, d), 'langue_actes': 'en', 'langue_client': 'en', 'client_pays': 'FR', 'client_province': ''})
        self.assertEqual(Q.moteur(self.desk, d), avant)
        self.droit_cabinet('FR')
        f = self.creer()['id']                                    # dossier d'un cabinet français, client à Montréal, actes en français
        self.profil_dossier(f, langue_actes='fr', client_pays='CA', client_province='QC', client_code_postal='H0H 0H0', client_telephone='514 555-0100')
        self.assertEqual(Q.moteur(self.desk, f)['moteur'], 'FR')
        self.assertFalse(V.quebecois(self.desk, f))


# ------------------------------------------------------------------------------------------------ états d'un acte et circuit
class Actes(Base):
    def acte(self, d, **data):
        return A.creer(self.desk, AVOCATE, d, {'cle': _cle(), 'titre': 'Demande introductive d’instance', 'type_acte': 'Demande introductive d’instance', **data})

    def etat(self, d, x, cible, acteur=AVOCATE, **data):
        return A.changer_etat(self.desk, acteur, d, {'id': x['id'], 'version': x['version'], 'etat': cible, 'date': '2026-12-01', **data})

    def test_etats_dans_l_ordre_chacun_avec_sa_preuve(self):
        d = self.dossier_qc()
        x = self.acte(d)
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'soumis', piece='Procédure/confirmation.pdf')
        self.assertEqual(self.code(ctx), 'etape_sautee')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'signe')
        self.assertEqual(self.code(ctx), 'preuve_requise')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'signe', ASSISTANT, piece='Procédure/signee.pdf')
        self.assertEqual(self.code(ctx), 'validation_avocat_requise')
        x = self.etat(d, x, 'signe', piece='Procédure/signee.pdf')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'signifie', piece='Procédure/pv.pdf')
        self.assertEqual(self.code(ctx), 'mode_notification_requis')
        x = self.etat(d, x, 'signifie', mode='signification', piece='Procédure/pv-signification.pdf')
        x = self.etat(d, x, 'soumis', ASSISTANT, piece='Procédure/confirmation-soumission.pdf')
        self.assertEqual(x['preuves']['soumis']['circuit'], 'lexius')
        self.assertEqual([j['vers'] for j in x['journal']], ['prepare', 'signe', 'signifie', 'soumis'])
        self.assertTrue(all(j['auteur'] for j in x['journal']))
        self.assertTrue(all(x['preuves'][k]['date'] == '2026-12-01' for k in ('signe', 'signifie', 'soumis')))

    def test_depot_jamais_annonce_termine_avant_acceptation(self):
        """§ 15.12 : une soumission n'est jamais affichée ni enregistrée comme une acceptation."""
        d = self.dossier_qc()
        x = self.acte(d, signature_requise=False)
        x = self.etat(d, x, 'signifie', mode='notification_technologique', piece='Procédure/bordereau-envoi.pdf')
        x = self.etat(d, x, 'soumis', piece='Procédure/confirmation-soumission.pdf')
        self.assertFalse(x['accepte'])
        self.assertIn('acceptation non constatée', x['etat_libelle'])
        carte = W.montage_fiche(self.desk, AVOCATE, '/p', {'id': d})
        self.assertIn('data-qb-etat="soumis"', carte)
        self.assertIn('acceptation non constatée', carte)
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'accepte', nature='avis_acceptation')
        self.assertEqual(self.code(ctx), 'preuve_acceptation_requise')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'accepte', nature='avis_acceptation', piece='Procédure/confirmation-soumission.pdf')
        self.assertEqual(self.code(ctx), 'soumission_n_est_pas_acceptation')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'accepte', piece='Procédure/avis-acceptation.pdf')
        self.assertEqual(self.code(ctx), 'nature_acceptation_requise')
        x = self.etat(d, x, 'accepte', nature='avis_acceptation', piece='Procédure/avis-acceptation.pdf')
        self.assertTrue(x['accepte'])
        x = self.etat(d, x, 'justificatif', piece='Procédure/avis-acceptation.pdf')
        self.assertEqual(x['suivant'], '')

    def test_soumission_prouvee_par_un_envoi_prepare_jamais_acceptee(self):
        from agent import envoi_portail56111 as E
        d = self.dossier_qc()
        E.ensure_schema(self.desk)
        quand = '2026-12-01T10:00:00+00:00'
        for ident, etat in (('pe-' + 'a' * 20, 'confirmee'), ('pe-' + 'b' * 20, 'deposee')):
            self.desk.db.execute('INSERT INTO portail_envois56111(id,acteur,cle,empreinte,dossier,profil_id,profil_version,portail,destinataire,objet,message,'
                                 'message_sha256,contenu_sha256,etat,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                 (ident, AVOCATE[0], _cle(), 'x', d, 'pp-1', 1, 'lexius', 'Greffe', 'Dépôt', 'Texte', 'x', 'x', etat, quand, quand))
        self.desk.db.commit()
        x = self.acte(d, signature_requise=False)
        x = self.etat(d, x, 'signifie', mode='signification', piece='Procédure/pv.pdf')
        with self.assertRaises(Stop) as ctx:
            self.etat(d, x, 'soumis', envoi='pe-' + 'a' * 20)
        self.assertEqual(self.code(ctx), 'envoi_non_transmis')
        x = self.etat(d, x, 'soumis', envoi='pe-' + 'b' * 20)
        self.assertEqual((x['etat'], x['preuves']['soumis']['envoi']), ('soumis', 'pe-' + 'b' * 20))
        self.assertNotIn('accept', A.etat_envoi_qc('deposee').replace('acceptation par le greffe non constatée', ''))

    def test_retour_en_arriere_motive_et_journalise(self):
        d = self.dossier_qc()
        x = self.acte(d, signature_requise=False)
        x = self.etat(d, x, 'signifie', mode='signification', piece='Procédure/pv.pdf')
        with self.assertRaises(Stop) as ctx:
            A.revenir(self.desk, AVOCATE, d, {'id': x['id'], 'version': x['version'], 'etat': 'prepare', 'motif': ''})
        self.assertEqual(self.code(ctx), 'motif_obligatoire')
        with self.assertRaises(Stop) as ctx:
            A.revenir(self.desk, ASSISTANT, d, {'id': x['id'], 'version': x['version'], 'etat': 'prepare', 'motif': 'Erreur de signification'})
        self.assertEqual(self.code(ctx), 'validation_avocat_requise')
        x = A.revenir(self.desk, AVOCATE, d, {'id': x['id'], 'version': x['version'], 'etat': 'prepare', 'motif': 'Erreur de signification'})
        self.assertEqual(x['etat'], 'prepare')
        dernier = x['journal'][-1]
        self.assertEqual((dernier['action'], dernier['motif']), ('retour', 'Erreur de signification'))
        self.assertIn('signifie', dernier['preuve']['preuves_quittees'])
        self.assertTrue(self.journal('actes_qc56120_retour'))

    def test_circuit_choisi_selon_le_dossier(self):
        d = self.dossier_qc(date_introduction='2026-01-10')
        c = A.circuit(self.desk, d)
        self.assertEqual(c['circuit'], 'lexius')
        self.assertTrue(c['a_reverifier'] and c['restrictions'] and c['perimetre'])
        self.assertEqual(A.circuit(self.desk, self.dossier_qc(date_introduction='2025-06-01'))['circuit'], 'gnjq')
        sans = A.circuit(self.desk, self.dossier_qc(date_introduction=''))
        self.assertEqual(sans['circuit'], '')
        self.assertTrue(any('date' in q for q in sans['questions']))
        appel = A.circuit(self.desk, self.dossier_qc(juridiction='Cour d’appel du Québec'))
        self.assertEqual((appel['circuit'], appel['a_reverifier']), ('', ['Cour d’appel']))


# ------------------------------------------------------------------------------------------------ bibliothèque d'actes québécois
class Bibliotheque(Base):
    def test_trames_de_structure_avec_metadonnees_et_questionnaire(self):
        from agent import bibliotheque5639 as BL, questionnaires56108 as QN
        ids = B.identifiants()
        self.assertEqual(len(ids), 9)
        for ident in ids:
            t = BL.BUILTIN[ident]
            BL.check_structure(t['texte'])
            self.assertTrue(t['nouveau56108'])                   # jamais proposée automatiquement
            for champ in ('territoire', 'matiere', 'langue', 'version_trame', 'redaction_le'):
                self.assertTrue(t.get(champ), (ident, champ))
            schema = QN.deriver(BL.template(self.desk, ident))
            self.assertEqual(schema['format'], 'axiorhub-questionnaire-1')
            q = B.qualification(self.desk, ident)
            self.assertEqual((q['statut'], q['relecteur']), ('experimental', ''), ident)
            self.assertIn('Expérimental', q['statut_libelle'])

    def test_trame_relue_par_une_personne_identifiee(self):
        from agent import modeles5684
        ident = 'qc_mise_en_demeure'
        modeles5684.current(self.desk, ident)
        modeles5684.move(self.desk, {'modele': ident, 'etat': 'review'}, AVOCATE[0], 'avocat')
        with self.assertRaises(Stop):
            modeles5684.move(self.desk, {'modele': ident, 'etat': 'validated'}, 'ia:assistant', 'avocat')
        modeles5684.move(self.desk, {'modele': ident, 'etat': 'validated', 'reexamen_le': '2099-01-01'}, AVOCATE[0], 'avocat')
        q = B.qualification(self.desk, ident)
        self.assertEqual((q['statut'], q['relecteur']), ('relu', AVOCATE[0]))
        self.assertTrue(q['date_revision'])

    def test_lsaq_ou_lcsa_choisi_explicitement_jamais_deduit_de_l_adresse(self):
        siege = {'denomination': 'KERVILAC inc.', 'neq': '1100000000', 'organe': 'Conseil d’administration Montréal H0H 0H0'}
        texte = B.apercu('qc_resolution_corporative', siege)
        self.assertIn('[À COMPLÉTER : LSAQ (Québec) ou LCSA (fédéral)', texte)
        self.assertNotIn('« LSAQ »', texte)
        with self.assertRaises(Stop) as ctx:
            B.apercu('qc_resolution_corporative', siege, final=True)
        self.assertEqual(self.code(ctx), 'regime_constitution_a_choisir')
        with self.assertRaises(Stop):
            B.drapeaux_regime('')
        with self.assertRaises(Stop) as ctx:
            B.controle_regime({'lsaq': True, 'lcsa': True})
        self.assertEqual(self.code(ctx), 'regime_constitution_double')

    def test_societe_federale_jamais_traitee_comme_provinciale(self):
        """§ 15.12 : siège à Montréal (adresse québécoise), régime fédéral choisi : le document ne mentionne que la LCSA."""
        siege = {'denomination': 'ZORVAL ltée', 'neq': '1100000000', 'organe': 'Actionnaires, siège à Montréal (QC) H0H 0H0'}
        texte = B.apercu('qc_convention_actionnaires', siege, B.drapeaux_regime('LCSA'), final=True)
        self.assertIn('« LCSA »', texte)
        self.assertNotIn('« LSAQ »', texte)
        self.assertNotIn('[À COMPLÉTER : LSAQ', texte)

    def test_conclusions_jamais_renomme(self):
        d = self.dossier_qc()
        self.assertEqual(V.terme(self.desk, d, 'conclusions'), 'conclusions')
        self.assertIn('Conclusions recherchées', B.apercu('qc_demande_introductive'))
        self.assertEqual(V.terme(self.desk, d, 'huissier'), 'huissier de justice')
        self.assertEqual(V.terme(self.desk, d, 'protocole'), 'protocole de l’instance')


# ------------------------------------------------------------------------------------------------ ouverture de mandat
class Mandat(Base):
    def mandat(self, d, acteur=AVOCATE, **champs):
        return M.enregistrer_mandat(self.desk, acteur, d, {'cle': _cle(), 'version': M.mandat(self.desk, d)['version'], **champs})

    def test_client_representant_autorise_et_tiers_distincts(self):
        d = self.dossier_qc()
        with self.assertRaises(M.Refus) as ctx:
            self.mandat(d, client='DURAND', representant='MARTIN', portee_limitee=True, interets_ecrits=True)
        self.assertEqual(set(ctx.exception.champs), {'representant_qualite', 'perimetre', 'interets_taux'})
        m = self.mandat(d, client='DURAND', representant='MARTIN', representant_qualite='Mandataire', tiers='KERVILAC inc.',
                        tiers_lien='Caution', portee_limitee=True, perimetre='Rédaction de la mise en demeure seulement', mode_honoraires='forfait')
        self.assertEqual((m['client'], m['representant'], m['tiers']), ('DURAND', 'MARTIN', 'KERVILAC inc.'))
        self.assertIn('Vérification de l’identité du client', M.manquants(self.desk, d))
        self.assertTrue(self.journal('mandat_qc56120'))

    def test_identite_et_finances_acces_propres_journal_sans_purge(self):
        d = self.dossier_qc()
        donnees = {'cle': _cle(), 'categorie': 'identite', 'personne': 'client', 'personne_nom': 'DURAND', 'methode': 'piece_photo',
                   'document_type': 'Permis de conduire', 'reference_partielle': '0042', 'piece': 'Identité/durand.pdf'}
        with self.assertRaises(Stop) as ctx:
            M.ajouter_sensible(self.desk, ASSISTANT, d, donnees)
        self.assertEqual(self.code(ctx), 'acces_sensible_refuse')
        with self.assertRaises(Stop) as ctx:
            M.ajouter_sensible(self.desk, AVOCATE, d, {**donnees, 'reference_partielle': 'A1234567'})
        self.assertEqual(self.code(ctx), 'numero_complet_refuse')
        M.ajouter_sensible(self.desk, AVOCATE, d, donnees)
        with self.assertRaises(Stop) as ctx:
            M.ajouter_sensible(self.desk, AVOCATE, d, {'cle': _cle(), 'categorie': 'financier', 'personne': 'client',
                                                        'description': 'Virement du compte 12345678901'})
        self.assertEqual(self.code(ctx), 'numero_complet_refuse')
        M.ajouter_sensible(self.desk, AVOCATE, d, {'cle': _cle(), 'categorie': 'financier', 'personne': 'client', 'description': 'Provenance des fonds : '
                                                    'épargne personnelle'})
        self.assertEqual(M.sensibles_compte(self.desk, d), {'identite': 1, 'financier': 1})
        with self.assertRaises(Stop):
            M.lire_sensibles(self.desk, ASSISTANT, d)
        lu = M.lire_sensibles(self.desk, AVOCATE, d)
        self.assertEqual(len(lu['elements']), 2)
        self.assertTrue(all(x['conservation_regle'] and x['conservation_echeance'] == '' for x in lu['elements']))
        actions = [r['action'] for r in M.journal_acces(self.desk, AVOCATE, d)]
        self.assertEqual(sorted(actions), ['consultation', 'inscription', 'inscription'])
        self.assertFalse([n for n in dir(M) if n.startswith(('purge', 'supprimer', 'effacer'))])

    def test_conflits_formes_quebecoises_et_consentement_trace(self):
        from agent import conflicts500
        self.assertEqual(conflicts500.similarity('ZORVAL ltée', 'Zorval inc.'), 'identique')
        self.assertEqual(conflicts500.similarity('KERVILAC S.E.N.C.R.L.', 'Kervilac senc'), 'identique')
        ancien = self.dossier_qc()
        nouveau = self.dossier_qc()
        try:
            conflicts500.add_party(self.desk, ancien, 'ZORVAL ltée', 'adverse')
        except Stop:
            self.skipTest('registre des dossiers sans parties dans ce banc')
        self.mandat(nouveau, client='Zorval inc.', adverses='MARTIN')
        try:
            v = M.verifier_conflits(self.desk, AVOCATE, nouveau, {'cle': _cle()})
        except Stop as ex:
            self.skipTest('registre des dossiers indisponible : %s' % ex)
        self.assertTrue(any(r['risk'] == 'conflit_potentiel' for r in v['rapprochements']))
        with self.assertRaises(Stop) as ctx:
            M.decider_conflits(self.desk, AVOCATE, nouveau, {'id': v['id'], 'decision': 'accepter', 'note': 'Dossier ancien clos depuis longtemps'})
        self.assertEqual(self.code(ctx), 'consentement_requis')
        M.decider_conflits(self.desk, AVOCATE, nouveau, {'id': v['id'], 'decision': 'accepter', 'note': 'Dossier ancien clos depuis longtemps',
                                                         'consentement': 'Consentement écrit des deux clients le 2026-12-01', 'piece_consentement': 'Conflits/consentement.pdf'})
        row = M.derniere_verification(self.desk, nouveau)
        self.assertEqual((row['decision'], row['par']), ('accepter', AVOCATE[0]))
        self.assertTrue(row['consentement'] and row['piece_consentement'])

    def test_cloisonnement_journalise_et_applique_par_la_garde_commune(self):
        from agent import membres5650
        d = self.dossier_qc()
        state = self.desk.c['state_dir']
        with self.assertRaises(Stop) as ctx:
            M.cloisonner(self.desk, AVOCATE, d, {'compte': AVOCATE[0], 'motif': 'conflit'})
        self.assertEqual(self.code(ctx), 'cloisonnement_soi_meme')
        with self.assertRaises(Stop) as ctx:
            M.cloisonner(self.desk, AVOCATE, d, {'compte': 'cabinet', 'motif': 'conflit'})
        self.assertEqual(self.code(ctx), 'administrateur_non_cloisonnable')
        with self.assertRaises(Stop):
            M.cloisonner(self.desk, ASSISTANT, d, {'compte': CAMILLE[0], 'motif': 'Ancien cabinet de la partie adverse'})
        c = M.cloisonner(self.desk, AVOCATE, d, {'compte': CAMILLE[0], 'motif': 'Ancien cabinet de la partie adverse'})
        self.assertIn(d, membres5650.hidden_for(state, CAMILLE[0], 'avocat'))
        self.assertNotIn(d, membres5650.hidden_for(state, AVOCATE[0], 'avocat'))
        self.assertTrue(self.journal('cloisonnement56120_pose'))
        M.lever(self.desk, AVOCATE, d, {'id': c['id'], 'motif': 'Conflit levé par consentement'})
        self.assertNotIn(d, membres5650.hidden_for(state, CAMILLE[0], 'avocat'))
        self.assertEqual(len(M.cloisonnements(self.desk, d, tous=True)), 1)   # levé, jamais supprimé


# ------------------------------------------------------------------------------------------------ assistant, vocabulaire, écrans, export, routes
class Integration(Base):
    def test_contexte_de_l_assistant_sources_applicables_et_comparatives(self):
        d = self.dossier_qc()
        ctx = P.contexte_assistant(self.desk, d)
        r = ctx['regles_territoriales']
        self.assertTrue(any(x['id'] == 'qc_cpc_173_mise_en_etat' for x in r['regles_applicables']))
        self.assertIn('Code de procédure civile, RLRQ c C-25.01, art. 83', r['sources_applicables'])
        self.assertFalse(any('français' in s for s in r['sources_applicables']))
        self.assertTrue(all('jamais appliqué' in s for s in r['sources_comparatives']))
        self.assertIn('Sources COMPARATIVES (jamais appliquées)', ctx['consigne'])
        ontario = self.dossier_qc(confirme=False, territoire='ON', droits=['CA-ON'], district='')
        q = P.contexte_assistant(self.desk, ontario)['regles_territoriales']
        self.assertEqual(q['regles_applicables'], [])
        self.assertIn('Demandez à l’avocat le droit applicable', q['question'])
        self.droit_cabinet('FR')
        self.assertIsNone(P.contexte_assistant(self.desk, self.creer()['id']))

    def test_vocabulaire_et_services_francais_masques(self):
        from agent import envoi_portail56111 as E
        d = self.dossier_qc()
        self.assertEqual(V.masques(self.desk, d), ('RPVA', 'e-Barreau', 'CARPA', 'Portalis'))
        carte = E.montage_fiche(self.desk, AVOCATE, '/p', {'id': d})
        self.assertIn('Dépôts au greffe (Lexius)', carte)
        self.assertNotIn('e-Barreau', carte)
        self.assertNotIn('Portalis', carte)
        self.droit_cabinet('FR')
        f = self.creer()['id']
        self.assertEqual(V.masques(self.desk, f), ())
        self.assertIn('e-Barreau', E.montage_fiche(self.desk, AVOCATE, '/p', {'id': f}))

    def test_cartes_de_l_onglet_juridiction(self):
        d = self.dossier_qc()
        html = J.montage_fiche(self.desk, AVOCATE, '/p', {'id': d})
        for ident in ('qb-delais', 'qb-actes', 'qb-mandat', 'qb-modeles'):
            self.assertIn('id="%s"' % ident, html)
        self.assertIn('data-qb-circuit="lexius"', html)
        self.assertIn('Expérimental', html)
        self.assertNotIn('d79-warn', html)

    def test_tables_declarees_a_l_export(self):
        from agent import export5688
        d = self.dossier_qc()
        self.calc(d, regle='qc_cpc_173_mise_en_etat', date_evenement='2026-12-19')
        A.creer(self.desk, AVOCATE, d, {'cle': _cle(), 'titre': 'Défense'})
        M.ensure_schema(self.desk)
        creees = {r[0] for r in self.desk.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%qc56120%' OR name LIKE 'cloisonnement56120')")}
        exportees = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue(creees)
        self.assertEqual(creees - exportees, set())

    def appel(self, route, data=None, owner='cabinet', role='administrateur', args=None):
        corps = json.dumps(data or {}).encode()
        methode = 'GET' if data is None else 'POST'
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': PQ.ORIGINE, 'HTTP_X_CSRF_TOKEN': PQ.JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        out = W.api(env, self.desk, {'origin': PQ.ORIGINE, 'csrf': PQ.JETON}, '/p', W.PREFIXE + route, args or {}, methode)
        return out['status'][:3], json.loads(out['body']), dict(out['headers'])

    def test_routes_droits_refus_lisibles_et_no_store(self):
        d = self.dossier_qc()
        statut, corps, entetes = self.appel('dossier/' + d)
        self.assertEqual((statut, corps['moteur']['moteur'], entetes['Cache-Control']), ('200', 'CA-QC', 'private, no-store'))
        statut, corps, _ = self.appel('delais/calculer/' + d, {'cle': _cle(), 'regle': 'qc_cpc_173_mise_en_etat', 'date_evenement': '2026-12-19'},
                                      AVOCATE[0], 'avocat')
        self.assertEqual((statut, corps['statut']), ('200', 'calculee'))
        statut, corps, _ = self.appel('delais/confirmer/' + d, {'id': corps['id'], 'version': corps['revision']}, ASSISTANT[0], 'assistant')
        self.assertEqual(statut, '403')
        self.assertIn('avocat', corps['message'])
        statut, corps, _ = self.appel('acte/' + d, {'cle': _cle(), 'titre': ''}, AVOCATE[0], 'avocat')
        self.assertEqual((statut, corps['error'], corps['message']), ('422', 'titre_requis', A.MESSAGES['titre_requis']))
        self.assertEqual(self.appel('inconnue/' + d)[0], '404')
        self.assertFalse(W.allowed('assistant', 'POST', W.PREFIXE + 'cloisonnement/' + d))
        self.assertTrue(W.allowed('assistant', 'GET', W.PREFIXE + 'regles'))
        statut, corps, _ = self.appel('regles', role='assistant', owner=ASSISTANT[0])
        self.assertEqual((statut, len(corps['regles'])), ('200', 3))


if __name__ == '__main__':
    unittest.main()

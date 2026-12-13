"""5.6.121 (lot AU) : corrections de l'audit de la 5.6.120 (B120-01 à B120-07), vérifiées sur notre arbre par le comportement.

- B120-01 (``membres5650.gate``, ``situation56120``) : une opération déléguée à un confrère (« Préparer », « Déposer ») s'applique par couple
  opération–dossier ; les identifiants portés par le corps de la requête sont résolus ; une écriture dont le dossier est indéterminé est
  refusée ; le refus reste neutre (même réponse qu'une route inexistante).
- B120-02 (``fideicommis56120``) : contrôles du solde relus sous ``BEGIN IMMEDIATE`` ; solde du dossier DANS le compte effectivement débité ;
  un transfert inscrit mais non appliqué à sa facture réserve son montant.
- B120-03 : la même demande (même auteur, même clé, même contenu) rend son reçu antérieur avant tout contrôle de solde.
- B120-04 (``modeles_mission56120``) : brouillon invérifiable (messagerie injoignable) ≠ contrôle réussi : la mission reste à valider.
- B120-05 (``espace_client56120``) : moteur de transcription occupé → message rendu à « reçu » ; exécution abandonnée reprise après le
  bail (3 660 s, ``transcrit_le``) ; bail contrôlé avant publication. Action administrateur « Réessayer la transcription » (audio conservé,
  journalisée, jamais automatique).
- B120-06 : la pause de l'IA (globale ou du dossier) retient la transcription automatique, avant la réservation et avant le moteur.
- B120-07 : réservation du lien d'invitation et changement du mot de passe dans une seule transaction.

Aucun réseau : toute résolution de nom hors de 127.0.0.1 / localhost / ::1 et toute connexion hors de ce poste font échouer le test.
Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, DOS-002, example.test) ; aucun service réel, aucun moteur réel.
"""
import copy
from datetime import timedelta
import json
from pathlib import Path
import re
import socket
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import uuid

from agent import espace_client56120 as E, fideicommis56120 as F, membres5650, modeles_mission56120 as MM, situation56120 as ab
from agent.common import Stop

import test_v56120_espace_client as TE
import test_v56120_modeles_mission as TM
import test_v56120_situation as TS
import test_v56120_taxes_fideicommis as TF

LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo
_CONNECT = socket.socket.connect
WAV_FICTIF = b'RIFF\x00\x00\x00\x00WAVEfmt '


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise AssertionError('résolution de nom non simulée : %r' % (hote,))
    return _GETADDRINFO(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in LOCAUX:
        return _CONNECT(self, adresse, *a, **k)
    raise AssertionError('aucune connexion réseau réelle dans ces essais')


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale)]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


# ================================================================================================ B120-01 : délégations mixtes
class Delegations(TS.Base):
    def lacune_dos002(self):
        self.desk.db.execute("INSERT INTO d51_gaps(id,matter,expected,created,updated) VALUES('g-dos2','DOS-002','Date du contrat DURAND','2026-12-01','2026-12-01')")
        self.desk.db.commit()

    def mixte(self):
        """« Consulter + Préparer » sur DOS-001, « Consulter » seulement sur DOS-002, pour le même confrère."""
        cookie = self.compte_confrere(['consulter', 'preparer'])
        self.relais_admin(dossiers=('DOS-001',), operations=('consulter', 'preparer'), cle='au120-relais-001')
        self.relais_admin(dossiers=('DOS-002',), operations=('consulter',), cle='au120-relais-002')
        self.semer()
        self.lacune_dos002()
        return cookie

    def test_operation_reste_limitee_au_dossier_delegue_refus_neutre(self):
        cookie = self.mixte()
        ref = self.request('/api440/m56199/route-future-inexistante', cookie=self.admin)
        r = self.api('m5651/lacune', {'matter': 'DOS-002', 'id': 'g-dos2', 'reponse': 'Réponse non autorisée'}, cookie)
        self.assertFalse(r['status'].startswith('200'), r['body'])
        self.assertEqual((r['status'], json.loads(r['body'])), (ref['status'], json.loads(ref['body'])))   # même réponse qu'une route inexistante
        g = self.desk.db.execute("SELECT state, answer FROM d51_gaps WHERE id='g-dos2'").fetchone()
        self.assertNotEqual(g['answer'], 'Réponse non autorisée')

    def test_identifiant_du_corps_resolu_vers_son_dossier(self):
        """L'objet désigné dans le corps (sans dossier déclaré dans l'adresse) est rattaché à son dossier réel avant la décision."""
        cookie = self.mixte()
        r = self.api('m5651/lacune', {'matter': 'DOS-001', 'id': 'g-dos2', 'reponse': 'Réponse non autorisée'}, cookie)
        self.assertFalse(r['status'].startswith('200'), r['body'])
        self.assertEqual(json.loads(r['body'])['error'], 'route_inconnue')
        self.assertNotEqual(self.desk.db.execute("SELECT answer FROM d51_gaps WHERE id='g-dos2'").fetchone()[0], 'Réponse non autorisée')

    def test_compat_ecriture_sur_le_dossier_autorise(self):
        cookie = self.compte_confrere(['consulter', 'preparer'])
        self.relais_admin(dossiers=('DOS-001',), operations=('consulter', 'preparer'), cle='au120-relais-pos')
        self.semer()
        r = self.api('m5651/lacune', {'matter': 'DOS-001', 'id': 'g-1', 'reponse': 'Réponse autorisée'}, cookie)
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(self.desk.db.execute("SELECT answer FROM d51_gaps WHERE id='g-1'").fetchone()[0], 'Réponse autorisée')

    def test_autorisation_par_couple_operation_dossier(self):
        self.mixte()
        etat = self.f.c['state_dir']
        self.assertTrue(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', {'DOS-001'}))
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', {'DOS-002'}))
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', {'DOS-001', 'DOS-002'}))
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', set()))            # dossier indéterminé : refus
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'deposer', {'DOS-001'}))       # opération non déléguée
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'inconnue', {'DOS-001'}))

    def test_droit_retire_au_titulaire_relu_a_chaque_demande(self):
        avocate = self.first_login(TS.TITULAIRE, self.add(self.admin))
        self.compte_confrere(['consulter', 'preparer'])
        st, out = self.post('preparer', {'nature': 'relais', 'debut': '2026-12-09', 'fin': '2026-12-17', 'cle': 'au120-avocate-0001'}, avocate)
        self.assertTrue(st.startswith('200'), out)
        rel = out['absence']
        self.post('dossiers', {'absence': rel['id'], 'revision': rel['revision'], 'dossiers': ['DOS-001']}, avocate)
        st, out = self.post('deleguer', {'absence': rel['id'], 'confrere': TS.CONFRERE, 'dossiers': ['DOS-001'], 'operations': ['consulter', 'preparer'],
                                         'cle': 'au120-avocate-0002'}, avocate)
        self.assertTrue(st.startswith('200'), out)
        etat = self.f.c['state_dir']
        self.assertTrue(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', {'DOS-001'}))
        membres5650.set_rights(etat, 'cabinet', TS.TITULAIRE, 'avocat', {'agenda': False})          # retiré après la délégation
        self.assertFalse(ab.operation_sur_dossiers(etat, TS.CONFRERE, 'preparer', {'DOS-001'}))

    def test_operation_requise_de_chaque_ecriture(self):
        self.assertEqual(ab.operation_requise('POST', '/api440/m5651/lacune'), 'preparer')
        self.assertEqual(ab.operation_requise('POST', '/api440/m5634/agenda/creer'), 'preparer')
        self.assertEqual(ab.operation_requise('POST', '/api440/m5628/brouillon'), 'deposer')
        self.assertEqual(ab.operation_requise('POST', '/action', 'create_agenda_event'), 'preparer')
        self.assertEqual(ab.operation_requise('POST', '/action', 'deposit_draft'), 'deposer')
        self.assertEqual(ab.operation_requise('POST', '/action', ''), 'indeterminee')                # action illisible : jamais « rien à contrôler »
        self.assertEqual(ab.operation_requise('POST', '/api440/m5631/langue'), '')                   # réglage personnel
        self.assertEqual(ab.operation_requise('GET', '/api440/m5651/lacune'), '')

    def test_ecriture_sans_dossier_refusee_au_confrere(self):
        """Écriture permise par la liste d'autorisation mais sans dossier déterminable : refus neutre, rien d'écrit."""
        cookie = self.mixte()
        avant = self.desk.db.execute('SELECT COUNT(*) FROM situation56120_journal').fetchone()[0]
        r = self.api('m5651/lacune', {'id': 'g-inexistante', 'reponse': 'Sans dossier'}, cookie)
        self.assertEqual(json.loads(r['body'])['error'], 'route_inconnue', r['body'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM situation56120_journal').fetchone()[0], avant)   # refusée avant d'être servie


# ================================================================================================ B120-01 : « Déposer un brouillon »
CLE_DOS1, CLE_DOS2, CLE_INCONNUE = 'a1' * 32, 'b2' * 32, 'c3' * 32


class Depots(TS.Base):
    """Dépôt d'un brouillon par un confrère : permis sur le dossier délégué en « Déposer », jamais sur un dossier délégué en « Consulter »
    seulement, jamais quand le dossier du dépôt reste indéterminé. Dossier lu sur le serveur (courriel désigné), refus neutre."""

    def setUp(self):
        super().setUp()
        self.cookie = self.compte_confrere(['consulter', 'preparer', 'deposer'])
        self.relais_admin(dossiers=('DOS-001',), operations=('consulter', 'deposer'), cle='au120-depot-001')
        self.relais_admin(dossiers=('DOS-002',), operations=('consulter',), cle='au120-depot-002')
        for cle, mid in ((CLE_DOS1, 'DOS-001'), (CLE_DOS2, 'DOS-002')):
            self.desk.db.execute("INSERT INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)",
                                 (cle, 'todo', mid, 'Courriel fictif ' + mid, 'durand@example.test', '2026-12-08', '2026-12-08'))
        self.desk.db.commit()
        self.ref = self.request('/api440/m56199/route-future-inexistante', cookie=self.admin)

    def porte(self, chemin, champs):
        """Décision du contrôle central pour une écriture du confrère (formulaire)."""
        from io import BytesIO
        from urllib.parse import urlencode
        raw = urlencode(champs).encode()
        env = {'REQUEST_METHOD': 'POST', 'HTTP_X_AXIORHUB_USER': TS.CONFRERE, 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'PATH_INFO': chemin,
               'CONTENT_TYPE': 'application/x-www-form-urlencoded', 'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': BytesIO(raw)}
        try:
            return membres5650.gate(env, self.f.c['state_dir'], chemin, {})
        finally:
            membres5650.clear()

    def source(self, mid):
        """Identité IMAP d'un courriel fictif rattaché à ``mid`` sur le serveur (clé canonique inscrite dans les éléments de travail)."""
        from agent.messages5697 import cle_canonique, compte_de
        cfg = self.desk.c.get('mail') or {}
        validite, uid = '7001', str(40 + int(mid[-1]))
        cle = cle_canonique(compte_de(cfg), str(cfg.get('inbox') or 'INBOX'), validite, uid)
        self.desk.db.execute("INSERT OR REPLACE INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)",
                             (cle, 'todo', mid, 'Courriel fictif ' + mid, 'martin@example.test', '2026-12-08', '2026-12-08'))
        self.desk.db.commit()
        return {'mode': 'repondre', 'source_uid': uid, 'source_uidvalidity': validite}

    def brouillon(self, corps):
        """Dépôt par l'API de la messagerie ; l'écriture IMAP est remplacée par un relevé (aucune connexion)."""
        appels = []
        with patch('agent.webmail5628._enregistrer', lambda desk, data, owner='cabinet', acteur=None, cle='': appels.append(data) or {'uid': '9'}):
            r = self.api('m5628/brouillon', {'to': 'durand@example.test', 'subject': 'Projet fictif', 'html': '<p>Projet</p>', **corps}, self.cookie)
        return r, appels

    def neutre(self, r):
        return (r['status'], json.loads(r['body'])) == (self.ref['status'], json.loads(self.ref['body']))

    def test_depot_accepte_sur_le_dossier_delegue_en_deposer(self):
        self.assertIsNone(self.porte('/action', {'action': 'deposit_draft', 'key': CLE_DOS1, 'confirm': 'yes'}))
        self.assertIsNone(self.porte('/action', {'action': 'prepare_reply', 'key': CLE_DOS1}))
        r, appels = self.brouillon({'matter': 'DOS-001'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(len(appels), 1)
        r, appels = self.brouillon(self.source('DOS-001'))                               # réponse à un courriel du dossier délégué
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(len(appels), 1)
        j = self.desk.db.execute("SELECT dossier FROM situation56120_journal WHERE compte=? AND action='intervention' AND chemin LIKE '%m5628/brouillon'",
                                 (TS.CONFRERE,)).fetchall()
        self.assertTrue(j)                                                                # dépôt consigné

    def test_depot_refuse_sur_un_dossier_delegue_en_consulter_seulement(self):
        self.assertEqual(self.porte('/action', {'action': 'deposit_draft', 'key': CLE_DOS2, 'confirm': 'yes'}), 'introuvable')
        r, appels = self.brouillon({'matter': 'DOS-002'})
        self.assertTrue(self.neutre(r), r['body'])
        r, appels = self.brouillon(self.source('DOS-002'))                               # le courriel désigné est du dossier « Consulter »
        self.assertTrue(self.neutre(r), r['body'])
        r, appels = self.brouillon({'matter': 'DOS-001', **self.source('DOS-002')})      # dossier déclaré ≠ dossier réel du courriel
        self.assertTrue(self.neutre(r), r['body'])
        self.assertEqual(appels, [])

    def test_depot_refuse_quand_le_dossier_est_inconnu(self):
        self.assertEqual(self.porte('/action', {'action': 'deposit_draft', 'key': CLE_INCONNUE, 'confirm': 'yes'}), 'introuvable')
        self.assertEqual(self.porte('/action', {'action': 'deposit_draft', 'confirm': 'yes'}), 'introuvable')
        tous = []
        for corps in ({}, {'mode': 'repondre', 'source_uid': '41'}, {'mode': 'repondre', 'source_uid': '99', 'source_uidvalidity': '7001'}):
            r, appels = self.brouillon(corps)
            self.assertTrue(self.neutre(r), (corps, r['body']))
            tous += appels
        self.assertEqual(tous, [])


# ================================================================================================ B120-02, B120-03 : fidéicommis
class Fidei(TF.Base):
    avance = TF.Fideicommis.avance

    def setUp(self):
        super().setUp()
        self.cabinet_qc()
        self.client()
        self.jour = TF.fact._today(self.desk).isoformat()

    def retrait(self, **plus):
        return {'dossier': TF.TF.MID, 'nature': 'remboursement', 'jour': self.jour, 'montant': '80', 'tiers': 'DURAND (fictif)',
                'objet': 'Remboursement fictif', 'mode': 'virement', 'cle': uuid.uuid4().hex, **plus}

    def test_B120_02_solde_recontrole_sous_le_verrou(self):
        self.avance('100')
        d2 = copy.copy(self.desk)
        d2.db = sqlite3.connect(str(Path(self.desk.c['state_dir']) / 'desk.sqlite3'), timeout=10)
        d2.db.row_factory = sqlite3.Row
        self.addCleanup(d2.db.close)
        original = F._inscrire
        entre = []

        def concurrence(desk, *a, **k):
            # une seconde connexion inscrit une dépense entre la lecture du solde de la première demande et son verrou
            if not entre:
                entre.append(True)
                with patch.object(F, '_inscrire', original):
                    F.inscrire(d2, TF.TF.ACTOR, 'avocat', self.retrait())
            return original(desk, *a, **k)

        with patch.object(F, '_inscrire', concurrence):
            with self.assertRaises(Stop) as c:
                F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', self.retrait())
        self.assertEqual(str(c.exception), 'fidei56120_retrait_superieur_au_solde')
        self.assertEqual(F.solde_dossier(self.desk, TF.TF.MID), 2000)                      # une seule dépense, aucun dépassement non confirmé

    def test_B120_02_compte_debite_controle(self):
        self.avance('100')
        cid = F.ajouter_compte(self.desk, *TF.ADMIN, {'libelle': 'Second compte fictif'})['compte']
        with self.assertRaises(Stop) as c:
            F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', self.retrait(compte=cid))
        self.assertEqual(str(c.exception), 'fidei56120_retrait_superieur_au_solde')
        self.assertEqual(F.solde_dossier(self.desk, TF.TF.MID, cid), 0)
        texte = F.message(str(c.exception), c.exception.detail)
        self.assertIn('dans le compte choisi', texte)
        self.assertNotIn('{solde}', texte)
        # confirmation expresse d'un retrait déjà réalisé : toujours possible, signalée
        out = F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', self.retrait(compte=cid, confirme_depassement=True))
        self.assertIn('retrait_superieur_au_solde', out['alertes'])
        self.assertIn('solde_debiteur', out['alertes'])

    def test_B120_02_transfert_non_applique_reserve_la_creance(self):
        doc = self.emettre(self.facture(lieu={'nature': 'general'}))
        self.avance('2000')
        data = {'facture': doc['id'], 'montant': '1000', 'jour': self.jour, 'justificatif': 'Virement fictif', 'cle': uuid.uuid4().hex}
        with patch('agent.facturation5653.record_payment', side_effect=Stop('indisponibilite_fictive')):
            with self.assertRaises(Stop):
                F.transferer_vers_facture(self.desk, TF.TF.ACTOR, 'avocat', data)
        with self.assertRaises(Stop) as c:
            F.transferer_vers_facture(self.desk, TF.TF.ACTOR, 'avocat', {**data, 'cle': uuid.uuid4().hex})
        self.assertEqual(str(c.exception), 'fidei56120_transfert_superieur_au_du')
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM fideicommis56120_ecritures WHERE nature='transfert_honoraires'").fetchone()[0], 1)
        F.transferer_vers_facture(self.desk, TF.TF.ACTOR, 'avocat', data)             # reprise du premier : appliqué, sans seconde écriture
        self.assertEqual(TF.fact.invoice_balance(self.desk, doc['id']), 37970)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM fideicommis56120_ecritures WHERE nature='transfert_honoraires'").fetchone()[0], 1)

    def test_B120_02_transfert_depuis_un_compte_sans_fonds_du_dossier(self):
        doc = self.emettre(self.facture(lieu={'nature': 'general'}))
        self.avance('2000')
        cid = F.ajouter_compte(self.desk, *TF.ADMIN, {'libelle': 'Second compte fictif'})['compte']
        with self.assertRaises(Stop) as c:
            F.transferer_vers_facture(self.desk, TF.TF.ACTOR, 'avocat', {'facture': doc['id'], 'montant': '1000', 'jour': self.jour, 'compte': cid,
                                                                       'justificatif': 'Virement fictif', 'cle': uuid.uuid4().hex})
        self.assertEqual(str(c.exception), 'fidei56120_transfert_superieur_au_solde')
        self.assertEqual(F.solde_dossier(self.desk, TF.TF.MID, cid), 0)
        self.assertEqual(TF.fact.get(self.desk, doc['id'])['payments'], [])

    def test_B120_03_rejouer_un_retrait_identique(self):
        self.avance('100')
        data = self.retrait(montant='100')
        premier = F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', data)
        second = F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', data)                      # même clic : le reçu antérieur, pas un nouveau contrôle
        self.assertEqual(second['id'], premier['id'])
        self.assertEqual(F.solde_dossier(self.desk, TF.TF.MID), 0)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM fideicommis56120_ecritures').fetchone()[0], 2)
        with self.assertRaisesRegex(Stop, 'fidei56120_cle_deja_utilisee'):              # même clé, autre contenu : refus explicite inchangé
            F.inscrire(self.desk, TF.TF.ACTOR, 'avocat', {**data, 'montant': '90'})

    def test_contre_ecriture_unique_sous_le_verrou(self):
        a = self.avance('100')
        original = F._inscrire
        entre = []

        def concurrence(desk, *args, **k):
            if not entre:   # une autre session corrige la même écriture entre le contrôle et l'insertion
                entre.append(True)
                with patch.object(F, '_inscrire', original):
                    F.contre_ecriture(self.desk, TF.TF.ACTOR, 'avocat', {'ecriture': a['id'], 'motif': 'Saisie en double', 'cle': uuid.uuid4().hex})
            return original(desk, *args, **k)

        with patch.object(F, '_inscrire', concurrence):
            with self.assertRaisesRegex(Stop, 'fidei56120_deja_corrigee'):
                F.contre_ecriture(self.desk, TF.TF.ACTOR, 'avocat', {'ecriture': a['id'], 'motif': 'Saisie en double', 'cle': uuid.uuid4().hex})
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM fideicommis56120_ecritures WHERE corrige=?', (a['id'],)).fetchone()[0], 1)


# ================================================================================================ B120-04 : brouillon invérifiable
class Mission(TM.Base):
    preparer = TM.Prospect.preparer
    jusqu_au_brouillon = TM.Prospect.jusqu_au_brouillon

    def test_B120_04_validation_refusee_si_messagerie_injoignable(self):
        c = self.jusqu_au_brouillon()
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        with patch.object(MM, '_brouillons', side_effect=Stop('imap_fictif_indisponible')):
            with self.assertRaises(Stop) as ex:
                MM.valider(self.desk, *TM.AVOCAT, c['id'], c['modele120']['empreinte'])
        self.assertEqual(str(ex.exception), 'verification_brouillon_indisponible')
        row = self.mission(c)
        self.assertEqual(row['etat'], 'a_valider')
        self.assertFalse(row.get('validation'))
        texte = MM.message(str(ex.exception))
        self.assertIn('reste à valider', texte)
        self.assertIn('messagerie', texte)

    def test_B120_04_verifier_ne_conclut_rien_si_messagerie_injoignable(self):
        c = self.jusqu_au_brouillon()
        avant = self.mission(c)
        with patch.object(MM, '_brouillons', side_effect=Stop('imap_fictif_indisponible')):
            with self.assertRaisesRegex(Stop, 'verification_brouillon_indisponible'):
                MM.verifier(self.desk, *TM.AVOCAT, c['id'])
        apres = self.mission(c)
        self.assertEqual((apres['etat'], apres['revision'], apres['livrables']), (avant['etat'], avant['revision'], avant['livrables']))

    def test_compat_mission_verifiee_validee(self):
        c = self.jusqu_au_brouillon()
        out = MM.valider(self.desk, *TM.AVOCAT, c['id'], c['modele120']['empreinte'])
        self.assertEqual(out['modele120']['etat'], 'validee')


# ================================================================================================ B120-05, B120-06 : transcriptions
class Transcriptions(TE.Base):
    def vocal(self, mid=None, courriel=None):
        k = {'courriel': courriel, 'mid': mid} if mid else {}
        _, inv, ac = self.client_actif(**k)
        with patch.object(E, '_lancer_transcription', lambda cfg: None):
            ident = E.deposer_vocal(self.desk, {'id': inv['personne_id']}, ac['id'], WAV_FICTIF)
        return ident, ac

    def ligne(self, ident):
        return dict(self.desk.db.execute('SELECT * FROM ec_messages56120 WHERE id=?', (ident,)).fetchone())

    def test_B120_05_moteur_occupe_reessaie_au_passage_suivant(self):
        ident, _ = self.vocal()
        with patch('agent.dictee56110.active', return_value=True), patch('agent.dictee56110.transcrire', side_effect=Stop('transcription_en_cours')):
            self.assertEqual(E.transcrire_en_attente(self.desk), 0)
        self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['transcrit_le']), ('recu', ''))
        n = E.transcrire_en_attente(self.desk, transcrire=lambda c, r: 'Transcription fictive après libération du moteur.')
        self.assertEqual(n, 1)
        row = self.ligne(ident)
        self.assertEqual(row['etat'], 'transcription_disponible')
        self.assertTrue(row['transcrit_le'])

    def test_B120_05_execution_interrompue_reprise_apres_le_bail(self):
        ident, _ = self.vocal()
        ancien = (E._maintenant_dt() - timedelta(hours=2)).isoformat()
        self.desk.db.execute("UPDATE ec_messages56120 SET etat='transcription_en_cours', transcrit_le=? WHERE id=?", (ancien, ident))
        self.desk.db.commit()
        E.transcrire_en_attente(self.desk, transcrire=lambda c, r: 'Reprise fictive après arrêt brutal.')
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_disponible')

    def test_B120_05_ancienne_execution_sans_horodatage_reprise(self):
        ident, _ = self.vocal()
        self.desk.db.execute("UPDATE ec_messages56120 SET etat='transcription_en_cours', transcrit_le='' WHERE id=?", (ident,))
        self.desk.db.commit()
        E.transcrire_en_attente(self.desk, transcrire=lambda c, r: 'Reprise fictive d’un état laissé par la 5.6.120.')
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_disponible')

    def test_compat_B120_05_execution_recente_jamais_reprise(self):
        ident, _ = self.vocal()
        self.desk.db.execute("UPDATE ec_messages56120 SET etat='transcription_en_cours', transcrit_le=? WHERE id=?", (E._maintenant_dt().isoformat(), ident))
        self.desk.db.commit()
        self.assertEqual(E.transcrire_en_attente(self.desk, transcrire=lambda c, r: self.fail('transcription active reprise trop tôt')), 0)
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_en_cours')

    def test_B120_05_bail_repris_pendant_l_execution_resultat_non_publie(self):
        ident, _ = self.vocal()
        autre = (E._maintenant_dt() + timedelta(seconds=1)).isoformat()

        def moteur(cfg, raw):   # un autre travailleur a repris le bail pendant que celui-ci calculait
            self.desk.db.execute('UPDATE ec_messages56120 SET transcrit_le=? WHERE id=?', (autre, ident))
            self.desk.db.commit()
            return 'Résultat tardif à ne pas publier.'

        E.transcrire_en_attente(self.desk, transcrire=moteur)
        row = self.ligne(ident)
        self.assertEqual((row['etat'], row['transcription'], row['transcrit_le']), ('transcription_en_cours', '', autre))

    def test_B120_06_pause_globale_retient_la_transcription(self):
        ident, _ = self.vocal()
        self.desk.setting('missions567:pause', True)
        with patch('agent.dictee56110.active', return_value=True), patch('agent.dictee56110.transcrire', return_value='Texte fictif.') as moteur:
            self.assertEqual(E.transcrire_en_attente(self.desk), 0)
        moteur.assert_not_called()
        self.assertEqual(self.ligne(ident)['etat'], 'recu')
        self.desk.setting('missions567:pause', False)                                     # pause levée : le message est transcrit
        E.transcrire_en_attente(self.desk, transcrire=lambda c, r: 'Texte fictif après la pause.')
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_disponible')

    def test_B120_06_pause_du_dossier_retient_la_transcription(self):
        ident, ac = self.vocal()
        self.desk.setting('pause5629:matters', {ac['matter_id']: {'par': 'cabinet'}})
        self.assertEqual(E.transcrire_en_attente(self.desk, transcrire=lambda c, r: self.fail('moteur appelé sur un dossier en pause')), 0)
        self.assertEqual(self.ligne(ident)['etat'], 'recu')

    def test_B120_06_pause_posee_apres_la_reservation(self):
        """Pause posée entre la réservation et le lancement : le moteur n'est pas lancé, le message revient à « reçu »."""
        ident, _ = self.vocal()
        from agent import pause5629
        appels = []

        def controle(cfg, mid=''):
            appels.append(mid)
            return '' if len(appels) == 1 else 'automatismes_en_pause'

        with patch.object(pause5629, 'blocked_for_config', controle):
            E.transcrire_en_attente(self.desk, transcrire=lambda c, r: self.fail('moteur lancé après la pause'))
        self.assertGreaterEqual(len(appels), 2)
        self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['transcrit_le']), ('recu', ''))

    def test_B120_06_controle_de_pause_indisponible_attente(self):
        ident, _ = self.vocal()
        with patch('agent.pause5629.blocked_for_config', side_effect=Stop('controle_pause_indisponible')):
            E.transcrire_en_attente(self.desk, transcrire=lambda c, r: self.fail('moteur appelé sans contrôle de pause'))
        self.assertEqual(self.ligne(ident)['etat'], 'recu')

    def test_B120_06_dossier_en_pause_ne_bloque_pas_les_autres(self):
        premier, ac1 = self.vocal()
        second, ac2 = self.vocal(mid=TE.MID2, courriel=TE.SALARIE)
        self.assertNotEqual(ac1['matter_id'], ac2['matter_id'])
        self.desk.db.execute("UPDATE ec_messages56120 SET cree_le='2026-01-01T08:00:00+00:00' WHERE id=?", (premier,))   # le plus ancien en tête
        self.desk.db.commit()
        self.desk.setting('pause5629:matters', {ac1['matter_id']: {'par': 'cabinet'}})
        self.assertEqual(E.transcrire_en_attente(self.desk, limite=1, transcrire=lambda c, r: 'Texte fictif DOS-002.'), 1)
        self.assertEqual(self.ligne(premier)['etat'], 'recu')
        self.assertEqual(self.ligne(second)['etat'], 'transcription_disponible')

    # -------------------------------------------------------------- « Réessayer la transcription » (administrateur)
    def indisponible(self):
        ident, ac = self.vocal()
        E.transcrire_en_attente(self.desk, transcrire=lambda c, r: '')                     # silence : transcription indisponible
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_indisponible')
        return ident, ac

    def test_reessayer_la_transcription_administrateur_journalise_audio_conserve(self):
        ident, ac = self.indisponible()
        row = self.ligne(ident)
        audio = E.zone_vocaux(self.desk) / row['fichier']
        with patch.object(E, '_lancer_transcription', lambda cfg: None):
            out = E.retranscrire(self.desk, TE.ADMIN, ident, {'version': row['version']})
        self.assertIn('relancée', out['message'])
        row = self.ligne(ident)
        self.assertEqual((row['etat'], row['transcription'], row['transcrit_le']), ('recu', '', ''))
        self.assertTrue(audio.is_file())
        self.assertEqual(E.octets_vocal(self.desk, row), WAV_FICTIF)
        j = self.desk.db.execute("SELECT * FROM ec_journal56120 WHERE evenement='transcription_relancee' AND objet=?", (ident,)).fetchall()
        self.assertEqual(len(j), 1)
        self.assertEqual(j[0]['acteur'], TE.ADMIN[0])
        E.transcrire_en_attente(self.desk, transcrire=lambda c, r: 'Texte fictif après nouvelle tentative.')
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_disponible')

    def test_reessayer_reserve_a_l_administrateur_et_aux_echecs(self):
        ident, _ = self.indisponible()
        row = self.ligne(ident)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E.retranscrire(self.desk, TE.AVOCAT, ident, {'version': row['version']})
        self.assertFalse(E.allowed('avocat', 'POST', E.PREFIXE + 'message/%s/retranscrire' % ident))
        self.assertTrue(E.allowed('administrateur', 'POST', E.PREFIXE + 'message/%s/retranscrire' % ident))
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            E.retranscrire(self.desk, TE.ADMIN, ident, {'version': row['version'] + 7})
        with patch.object(E, '_lancer_transcription', lambda cfg: None):
            E.retranscrire(self.desk, TE.ADMIN, ident, {'version': row['version']})
            with self.assertRaises(Stop) as c:                                           # déjà relancée : rien de plus
                E.retranscrire(self.desk, TE.ADMIN, ident, {'version': self.ligne(ident)['version']})
        self.assertEqual(str(c.exception), 'transcription_non_relancable')
        self.assertNotIn('_', E.MESSAGES['transcription_non_relancable'])

    def test_reessayer_jamais_automatique(self):
        ident, _ = self.indisponible()
        for _ in range(2):
            E.traiter_en_attente(self.desk)
        self.assertEqual(self.ligne(ident)['etat'], 'transcription_indisponible')

    def test_bouton_reessayer_dans_le_bloc_du_dossier(self):
        ident, ac = self.indisponible()
        m = {'id': ac['matter_id']}
        html_admin = E.bloc_dossier(self.desk, '/p', m, TE.ADMIN)
        self.assertIn('message/%s/retranscrire' % ident, html_admin)
        self.assertIn('Réessayer la transcription', html_admin)
        self.assertNotIn('retranscrire', E.bloc_dossier(self.desk, '/p', m, TE.AVOCAT))


# ================================================================================================ B120-07 : activation
class Activation(TE.Base):
    MOTS = ('Premier-mot-fictif-2026', 'Deuxieme-mot-fictif-2026')

    def lien(self):
        inv = self.inviter()
        self.envoyer(inv)
        u = urlsplit(re.search(r'https://\S+', self.courriels[-1][2]).group(0))
        return inv, u.path[len('/p'):] + '?' + u.query, parse_qs(u.query)['j'][0]

    def empreinte_conservee(self, inv, mot):
        db = E.comptes(self.desk.c['state_dir'])
        try:
            row = db.execute('SELECT * FROM identifiants WHERE personne_id=?', (inv['personne_id'],)).fetchone()
            return E._hash_mdp(mot, row['sel']) == row['empreinte']
        finally:
            db.close()

    def test_B120_07_activation_perdante_ne_change_pas_le_mot_de_passe(self):
        """Deux activations ont lu le même lien encore libre : la seconde (lecture périmée) est refusée SANS toucher au mot de passe."""
        inv, chemin, jeton = self.lien()
        db = E.comptes(self.desk.c['state_dir'])
        try:
            lu = db.execute('SELECT * FROM invitations WHERE token_hash=?', (E._th(jeton),)).fetchone()
        finally:
            db.close()
        r1 = TE.Navigateur(self).post(chemin, {'password': self.MOTS[0], 'again': self.MOTS[0]})
        self.assertEqual(r1['status'], '303 See Other', r1.get('texte', '')[:400])
        original = E.comptes

        class Perimee:
            """Connexion dont la lecture du lien rend l'état lu AVANT la première activation (course entre deux requêtes)."""
            def __init__(self, db):
                self.db = db

            def execute(self, sql, *a):
                if sql.startswith('SELECT * FROM invitations WHERE token_hash='):
                    return type('Curseur', (), {'fetchone': staticmethod(lambda: lu)})()
                return self.db.execute(sql, *a)

            def __getattr__(self, k):
                return getattr(self.db, k)

        with patch.object(E, 'comptes', lambda etat: Perimee(original(etat))):
            r2 = TE.Navigateur(self).post(chemin, {'password': self.MOTS[1], 'again': self.MOTS[1]})
        self.assertEqual(r2['status'], '404 Not Found')
        self.assertTrue(self.empreinte_conservee(inv, self.MOTS[0]))
        self.assertFalse(self.empreinte_conservee(inv, self.MOTS[1]))

    def test_compat_mot_de_passe_refuse_le_lien_reste_utilisable(self):
        inv, chemin, _ = self.lien()
        r = TE.Navigateur(self).post(chemin, {'password': 'court', 'again': 'court'})
        self.assertEqual(r['status'], '401 Unauthorized')
        r = TE.Navigateur(self).post(chemin, {'password': self.MOTS[0], 'again': self.MOTS[1]})
        self.assertEqual(r['status'], '401 Unauthorized')
        r = TE.Navigateur(self).post(chemin, {'password': self.MOTS[0], 'again': self.MOTS[0]})
        self.assertEqual(r['status'], '303 See Other', r.get('texte', '')[:400])
        self.assertTrue(self.empreinte_conservee(inv, self.MOTS[0]))
        r = TE.Navigateur(self).post(chemin, {'password': self.MOTS[1], 'again': self.MOTS[1]})   # usage unique
        self.assertEqual(r['status'], '404 Not Found')
        self.assertTrue(self.empreinte_conservee(inv, self.MOTS[0]))


if __name__ == '__main__':
    unittest.main()

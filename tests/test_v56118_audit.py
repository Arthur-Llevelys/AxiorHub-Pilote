"""5.6.118 (lot A) : correctifs de l'audit de la 5.6.117 (B01 à B14) et « Travaux sans suite » dans Diagnostic.

Nos propres contre-tests, écrits d'après les constats de l'audit. Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001,
example.test ; SIREN fictifs). Aucun service réel : registres, Infogreffe, Docassemble et AxiorHub répondent par de faux serveurs locaux.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch
import uuid

from agent.common import Stop


def _sans_tests_herites(classe, base):
    """Les classes de montage reprises des fichiers 5.6.117 ne rejouent pas leurs propres tests ici."""
    for nom in dir(base):
        if nom.startswith('test_'):
            setattr(classe, nom, None)
    return classe


# ================================================================================================ B01, B02, B03 : Infogreffe
import test_v56117_a as A  # noqa: E402
from agent import connexions5652 as cx, infogreffe56117 as IG  # noqa: E402

REFUS = {'allowed': False, 'denial_reasons': ['mode_local_strict']}


class Infogreffe(A.Infogreffe):
    def test_B01_politique_de_sortie_avant_toute_inscription_ou_appel(self):
        self.regler('production')
        with patch('agent.data_policy5689.evaluer', return_value=REFUS):
            with self.assertRaises(Stop) as ex:
                IG.lire_identite(self.desk, A.SIREN, 'avocate@example.test', 'DOS-001')
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(self.appels(), [])                                       # aucun crédit consommé
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM infogreffe_appels56117').fetchone()[0], 0)

    def test_B01_politique_relue_juste_avant_l_appel_refus_sans_consommation(self):
        self.regler('production')
        vrai = __import__('agent.data_policy5689', fromlist=['evaluer']).evaluer
        n = {'appels': 0}

        def second_refuse(*a, **k):                                                # accordé à l'inscription, retiré avant l'appel
            n['appels'] += 1
            return REFUS if n['appels'] >= 2 else vrai(*a, **k)
        with patch('agent.data_policy5689.evaluer', side_effect=second_refuse):
            out = IG.lire_identite(self.desk, A.SIREN, 'avocate@example.test', 'DOS-001')
        self.assertEqual((out['etat'], out['code']), ('erreur', 'mode_local_strict'))   # jamais « incertain » : rien n'est parti
        self.assertEqual(self.appels(), [])

    def test_B01_connexion_changee_entre_inscription_et_appel(self):
        self.regler('production')
        vraie = IG.connexion
        n = {'appels': 0}

        def puis_autre(desk, *a, **k):
            n['appels'] += 1
            row = vraie(desk, *a, **k)
            return dict(row, generation=row['generation'] + 1) if n['appels'] >= 2 else row
        with patch.object(IG, 'connexion', side_effect=puis_autre):
            out = IG.lire_identite(self.desk, A.SIREN, 'avocate@example.test', 'DOS-001', cle='changee-0001')
        self.assertEqual((out['etat'], out['code']), ('erreur', 'connexion_infogreffe_modifiee'))
        self.assertEqual(self.appels(), [])
        self.assertIn('connexion_infogreffe_modifiee', IG.SANS_CONSOMMATION)      # nouvel essai possible sous la même clé
        again = IG.lire_identite(self.desk, A.SIREN, 'avocate@example.test', 'DOS-001', cle='changee-0001')
        self.assertEqual(again['etat'], 'lu')

    def test_B02_connexion_deconnectee_ou_capacite_absente_ignoree(self):
        self.regler('production')
        row = IG.connexion(self.desk)
        self.assertIsNotNone(row)
        self.desk.db.execute('UPDATE connexions5652 SET disconnected=1 WHERE id=?', (row['id'],))
        self.desk.db.commit()
        self.assertIsNone(IG.connexion(self.desk))
        self.desk.db.execute("UPDATE connexions5652 SET disconnected=0, caps_json='{}' WHERE id=?", (row['id'],))
        self.desk.db.commit()
        self.assertIsNone(IG.connexion(self.desk))                                 # capacité absente : non autorisée
        with self.assertRaises(Stop) as ex:
            IG.lire_identite(self.desk, A.SIREN, 'avocate@example.test')
        self.assertEqual(str(ex.exception), 'connexion_infogreffe_absente')

    def test_B03_siren_jamais_tronque(self):
        self.assertEqual(IG.normaliser({'Siren': '1234567890'})['siren'], '')      # dix chiffres : vide, jamais les neuf premiers
        self.assertEqual(IG.normaliser({'Siren': 'FR 123 456 789'})['siren'], '')
        self.assertEqual(IG.normaliser({'Siren': A.SIREN})['siren'], A.SIREN)
        self.assertEqual(IG.normaliser({'Siren': A.SIREN[:3] + ' ' + A.SIREN[3:6] + ' ' + A.SIREN[6:]})['siren'], A.SIREN)


_sans_tests_herites(Infogreffe, A.Infogreffe)


# ================================================================================================ B04, B06, B12 : « Vérifier les parties »
class Parties(A.AvecDossier):
    def preparer(self):
        d = self.dossier(titre='DURAND c/ ZORVAL', client='DURAND')
        return d, self.partie(d['id'], 'ZORVAL', 'adverse', siren=A.SIREN)['id']

    def lancer(self, d, parties, sources=('entreprises', 'bodacc'), cle=None):
        from agent import parties56117 as P
        return P.lancer(self.desk, A.ADMIN, d['id'], {'parties': list(parties), 'sources': list(sources), 'accord': True,
                                                      'cle': cle or 'cle-' + uuid.uuid4().hex[:16]})

    def test_B04_mise_en_file_en_panne_rien_n_est_enregistre(self):
        from agent import parties56117 as P
        d, zorval = self.preparer()
        with patch.object(self.desk, 'enqueue', side_effect=Stop('file_pleine')):
            with self.assertRaises(Stop):
                self.lancer(d, [zorval], cle='cle-panne-000001')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM controles_parties56117').fetchone()[0], 0)
        out = self.lancer(d, [zorval], cle='cle-panne-000001')                    # la même clé reste utilisable
        row = self.desk.db.execute('SELECT * FROM controles_parties56117 WHERE id=?', (out['controle'],)).fetchone()
        self.assertTrue(row['job_id'])
        job = self.desk.db.execute('SELECT kind, status FROM jobs WHERE id=?', (int(row['job_id']),)).fetchone()
        self.assertEqual(tuple(job), ('parties56117', 'pending'))
        self.assertEqual(json.loads(row['connexion_json']), {})                    # sans Infogreffe : aucun compte retenu
        self.assertIn('connexion_json', {r[1] for r in self.desk.db.execute('PRAGMA table_info(controles_parties56117)')})
        self.assertTrue(P.ETATS)

    def test_B04_ancien_controle_sans_travail_n_est_pas_rendu_comme_lance(self):
        d, zorval = self.preparer()
        out = self.lancer(d, [zorval], cle='cle-orphelin-0001')
        self.desk.db.execute("UPDATE controles_parties56117 SET job_id='' WHERE id=?", (out['controle'],))
        self.desk.db.commit()
        with self.assertRaises(Stop) as ex:
            self.lancer(d, [zorval], cle='cle-orphelin-0001')
        self.assertEqual(str(ex.exception), 'controle_sans_travail_a_reprendre')

    def test_B06_la_pause_est_transmise_a_la_pagination_bodacc(self):
        from agent import parties56117 as P, registres5688 as R
        vus = {}

        def faux(desk, siren, **k):
            vus.update(k)
            return {'annonces': [], 'source': 'BODACC', 'date_lecture': '2026-12-05', 'complet': True, 'motif': ''}
        with patch.object(R, 'annonces_completes', side_effect=faux):
            P._lire_bodacc(self.desk, A.SIREN)
        self.assertTrue(callable(vus.get('controle')))

    def test_B12_compte_infogreffe_change_depuis_l_accord_rien_n_est_lu(self):
        from agent import parties56117 as P
        c = {'id': 'cp-essai', 'auteur': A.ADMIN[0], 'role': A.ADMIN[1], 'dossier': 'DOS-001',
             'connexion_json': json.dumps({'id': 'cx-1', 'generation': 1, 'environment': 'production'})}
        with patch.object(IG, 'connexion', return_value={'id': 'cx-1', 'generation': 2, 'environment': 'production'}), \
                patch.object(IG, 'lire_identite', side_effect=AssertionError('lecture payante sur un autre compte')):
            etat, message, donnees, test = P._lire_infogreffe(self.desk, c, A.SIREN)
        self.assertEqual(etat, 'indisponible')
        self.assertIn('modifiée depuis votre accord', message)
        with patch.object(IG, 'lire_identite', side_effect=AssertionError('lecture sans accord de compte')):
            self.assertEqual(P._lire_infogreffe(self.desk, dict(c, connexion_json='{}'), A.SIREN)[0], 'indisponible')

    def test_partie_modifiee_depuis_l_accord_jamais_lue(self):
        from agent import fiche5698 as F, parties56117 as P
        d, zorval = self.preparer()
        out = self.lancer(d, [zorval], sources=('entreprises',))
        F.modifier_partie(self.desk, A.ADMIN, d['id'], zorval, 1, {'nom': 'ZORVAL SAS', 'role': 'adverse', 'siren': A.SIREN}, uuid.uuid4().hex)
        with patch.object(P, '_lire_entreprises', side_effect=AssertionError('lecture d’une partie modifiée')):
            P.executer(self.desk, {'controle': out['controle'], 'matter': d['id']})
        etats = {r['etat'] for r in self.desk.db.execute('SELECT etat FROM resultats_parties56117 WHERE controle=?', (out['controle'],))}
        self.assertEqual(etats, {'a_confirmer'})


_sans_tests_herites(Parties, A.AvecDossier)


# ================================================================================================ B05 : remplissage de la revue
import test_v56117_revue as TR  # noqa: E402


class Revue(TR.Base):
    def test_B05_mise_en_file_en_panne_aucune_demande_bloquante(self):
        etats = lambda desk, mid, index=None, **k: TR._ETATS(desk, mid, self.index, **k)  # noqa: E731
        with patch.object(TR.RV.ED, 'etats_dossier', etats):
            with patch.object(self.d, 'enqueue', side_effect=Stop('file_pleine')):
                r = self.revue('remplir', {'d': TR.MID, 'cle': self.cle()})
            self.assertNotEqual(r['status'], '200 OK')
            self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM revue56117_demandes').fetchone()[0], 0)
            r = self.revue('remplir', {'d': TR.MID, 'cle': self.cle()})               # rien n'est resté « en file » sans travail
            self.assertEqual(r['status'], '200 OK', r['body'])
        row = self.d.db.execute('SELECT job_id FROM revue56117_demandes').fetchone()
        self.assertGreater(row['job_id'], 0)


_sans_tests_herites(Revue, TR.Base)


# ================================================================================================ « Travaux sans suite » (Diagnostic)
class TravauxSansSuite(TR.Base):
    def demande(self, ident, etat='en_file', job=0):
        self.d.db.execute("INSERT INTO revue56117_demandes(id,matter,acteur,role,jeu,etat,job_id,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?)",
                          (ident, TR.MID, TR.DURAND[0], 'avocat', 'jeu', etat, job, '2026-12-01', '2026-12-01'))
        self.d.db.commit()

    def test_simulation_puis_application_sans_suppression(self):
        from agent import reprise56118 as RP
        TR.RV.ensure_schema(self.d)
        self.demande('orpheline')
        vivant = self.d.enqueue(TR.RV.JOB, {'demande': 'a-rattacher', 'matter': TR.MID}, origin='user')
        self.demande('a-rattacher')
        with self.assertRaises(Stop):
            RP.simuler(self.d, 'avocat')
        sim = RP.simuler(self.d, 'administrateur')
        actions = {p['id']: (p['action'], p['valeur']) for p in sim['propositions']}
        self.assertEqual(actions, {'orpheline': ('signaler_interruption', 'echec'), 'a-rattacher': ('rattacher', vivant)})
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM revue56117_demandes WHERE etat=?', ('en_file',)).fetchone()[0], 2)  # simulation : rien
        with self.assertRaises(Stop) as ex:
            RP.appliquer(self.d, 'administrateur', 'admin@example.test', 'empreinte-perimee')
        self.assertEqual(str(ex.exception), 'plan_modifie')
        out = RP.appliquer(self.d, 'administrateur', 'admin@example.test', sim['empreinte'])
        self.assertEqual(out['corrigees'], 2)
        lignes = {r['id']: (r['etat'], r['job_id']) for r in self.d.db.execute('SELECT id, etat, job_id FROM revue56117_demandes')}
        self.assertEqual(lignes, {'orpheline': ('echec', 0), 'a-rattacher': ('en_file', vivant)})
        self.assertEqual(RP.plan(self.d), [])

    def test_carte_diagnostic_reservee_a_l_administrateur(self):
        from agent import membres5650, web520
        TR.RV.ensure_schema(self.d)
        self.demande('orpheline')
        membres5650.set_viewer_role('avocat')
        self.addCleanup(membres5650.set_viewer_role, '')
        self.assertEqual(web520._travaux_sans_suite_html(self.d, self.auth), '')
        membres5650.set_viewer_role('administrateur')
        html = web520._travaux_sans_suite_html(self.d, self.auth)
        self.assertIn('Travaux sans suite', html)
        self.assertIn('m5636/travaux-sans-suite/appliquer', html)
        from agent import web5636
        self.assertFalse(web5636.allowed('avocat', 'travaux-sans-suite/appliquer'))


_sans_tests_herites(TravauxSansSuite, TR.Base)


# ================================================================================================ B09 : longue conversation
class Conversation(TR.Base):
    def test_B09_fin_de_la_conversation_et_pages_precedentes(self):
        from agent import integration
        fil = uuid.uuid4().hex
        self.d.db.execute("INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES(?,'general','','','Essai','2026-12-05','2026-12-05')", (fil,))
        for i in range(150):
            self.d.db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,job_id,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                              (fil, 'user', 'message %03d' % i, 'done', '[]', 0, '2026-12-05', '2026-12-05'))
        self.d.db.commit()
        with patch('agent.historique56109.exiger_lecture_requete', lambda desk, t: None):
            fin = integration.thread_messages(self.d, fil)
            self.assertEqual(len(fin), 100)
            ids = [m['id'] for m in fin]
            self.assertEqual(ids, sorted(ids))                                      # ordre chronologique
            dernier = self.d.db.execute('SELECT MAX(id) FROM assistant_messages').fetchone()[0]
            self.assertEqual(ids[-1], dernier)                                      # le dernier message est montré
            avant = integration.thread_messages(self.d, fil, before_id=ids[0])
            self.assertEqual(len(avant), 50)
            self.assertLess(avant[-1]['id'], ids[0])


_sans_tests_herites(Conversation, TR.Base)


# ================================================================================================ B10 : navigateur supervisé
class FausseSeance:
    def __init__(self, url='', choix=None):
        self.url, self.sites_seance, self.owner, self.notes, self.questions = url, set(), 'durand@example.test', [], []
        self.choix = choix

    def wait(self, pending):
        self.questions.append(pending)
        return {'choix': self.choix}

    def note(self, *a):
        self.notes.append(a)


class FauxOnglet:
    class refs:
        @staticmethod
        def reset():
            pass


class Navigateur(unittest.TestCase):
    def verifier(self, url, seance):
        from agent import navigateur5673 as NV
        with patch.object(NV, 'sites', return_value=['example.test']), patch.object(NV, 'save_sites') as save:
            out = NV.Manager._page_autorisee(object(), None, seance, FauxOnglet(), url)
        return out, save

    def test_B10_page_vierge_de_depart_jamais_lue(self):
        self.assertEqual(self.verifier('about:blank', FausseSeance())[0], 'vierge')

    def test_B10_site_autorise_lu_sans_question(self):
        s = FausseSeance('https://www.example.test/')
        self.assertEqual(self.verifier('https://docs.example.test/page', s)[0], 'ok')
        self.assertEqual(s.questions, [])

    def test_B10_redirection_hors_liste_soumise_avant_toute_lecture(self):
        s = FausseSeance('https://example.test/', choix='refuser')
        with self.assertRaises(Stop) as ex:
            self.verifier('https://zorval.invalid/piege', s)
        self.assertEqual(str(ex.exception), 'origine_courante_non_autorisee')
        self.assertEqual(s.questions[0]['kind'], 'site')
        s = FausseSeance('https://example.test/', choix='autoriser')
        self.assertEqual(self.verifier('https://kervilac.invalid/', s)[0], 'question')
        self.assertEqual(s.sites_seance, {'kervilac.invalid'})                       # une fois : pour cette mission seulement
        s = FausseSeance('https://example.test/', choix='toujours')
        out, save = self.verifier('https://kervilac.invalid/', s)
        save.assert_called_once()

    def test_B10_adresse_interdite_arret_immediat(self):
        with self.assertRaises(Stop):
            self.verifier('file:///C:/Users/durand/secret.txt', FausseSeance('https://example.test/'))

    def test_B10_boucle_lit_l_origine_avant_le_plan_et_les_telechargements(self):
        import inspect
        from agent import navigateur5673 as NV
        src = inspect.getsource(NV.Manager._loop)
        self.assertLess(src.index('_page_autorisee'), src.index('_collect_downloads'))
        self.assertLess(src.index('etat_page = self._page_autorisee'), src.index("tab.plan() if etat_page == 'ok'"))
        self.assertIn('if apres != url:', src)                                       # page changée pendant la lecture : plan jeté


# ================================================================================================ B11 : Docassemble
@unittest.skipIf(os.name == 'nt', 'verrou « SingletonLock » propre à Chromium sous Linux et macOS')
class VerrouProfil(unittest.TestCase):
    """5.6.118 (lot G) : un « SingletonLock » laissé par un Chromium arrêté ne rend pas le profil occupé pour toujours."""

    def lien(self, d, cible):
        os.symlink(cible, os.path.join(d, 'SingletonLock'))

    def test_verrou_perime_libre_vivant_ou_autre_machine_occupe(self):
        import socket
        import subprocess
        import sys
        import tempfile
        from agent import cdp5673 as C
        fini = subprocess.Popen([sys.executable, '-c', 'pass'])
        fini.wait()
        for cible, occupe in (('%s-%d' % (socket.gethostname(), fini.pid), False),        # processus disparu sur cette machine
                              ('%s-%d' % (socket.gethostname(), os.getpid()), True),      # processus vivant
                              ('autre-machine.example.test-%d' % fini.pid, True),         # autre machine : prudence
                              ('illisible', True)):
            with tempfile.TemporaryDirectory() as d:
                self.lien(d, cible)
                self.assertEqual(C.profil_occupe(d), occupe, cible)
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(C.profil_occupe(d))


import test_v56117_questionnaire as TQ  # noqa: E402


class Docassemble(TQ.C2Docassemble):
    def test_B11_politique_de_sortie_avant_toute_session(self):
        self.regler()
        self.approuver()
        qid = TQ.DA.approuves(self.desk)[0]['id']
        avant = len(self.serveur.requetes)
        with patch('agent.data_policy5689.evaluer', return_value=REFUS):
            with self.assertRaises(Stop) as ex:
                TQ.DA.lancer(self.desk, TQ.AVOCAT, TQ.MID, qid, self.cle())
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(len(self.serveur.requetes), avant)                         # aucune requête vers l'instance
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM docassemble56117_sessions').fetchone()[0], 0)


_sans_tests_herites(Docassemble, TQ.C2Docassemble)


# ================================================================================================ B07 : coller interrompu en cours de lot
import test_v56117_explorateur as TX  # noqa: E402


class CollerInterrompu(TX.Base):
    def test_B07_lot_interrompu_rend_ce_qui_est_fait_et_son_annulation(self):
        vrai = TX.F.transfert
        n = {'appels': 0}

        def second_en_panne(*a, **k):
            n['appels'] += 1
            if n['appels'] == 2:
                raise Stop('nextcloud_indisponible')
            return vrai(*a, **k)
        with patch.object(TX.F, 'transfert', side_effect=second_en_panne):
            out = TX.X.coller(self.desk, {}, TX.DURAND, 'copier', [self.el('/Dossiers/DEMO/Bail.pdf'), self.el('/Dossiers/DEMO/Note.docx')],
                              'nextcloud', '/Dossiers/DEMO/Pièces', self.cle(), self.src())
        self.assertEqual((out['ok'], out['partiel'], out['erreur_code']), (False, True, 'nextcloud_indisponible'))
        self.assertEqual([f['nom'] for f in out['faits']], ['Bail.pdf'])
        self.assertIn('Opération interrompue', out['message'])
        self.assertTrue(out['annulation']['id'])                                    # ce qui a été fait reste annulable
        with patch.object(TX.F, 'transfert', side_effect=Stop('nextcloud_indisponible')):
            with self.assertRaises(Stop):                                            # rien de fait : l'erreur d'origine
                TX.X.coller(self.desk, {}, TX.DURAND, 'copier', [self.el('/Dossiers/DEMO/Assignation.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces',
                            self.cle(), self.src())


_sans_tests_herites(CollerInterrompu, TX.Base)


# ================================================================================================ B08 : classement interrompu en cours de lot
import test_v56117_classement as TC  # noqa: E402


class ClassementInterrompu(TC.Base):
    def test_B08_lot_interrompu_garde_le_journal_et_l_annulation(self):
        from agent import boite56106 as B
        vrai = B._deplacer
        n = {'appels': 0}

        def second_en_panne(*a, **k):
            n['appels'] += 1
            if n['appels'] == 2:
                raise Stop('imap_deconnecte')
            return vrai(*a, **k)
        with patch.object(B, '_deplacer', side_effect=second_en_panne):
            out = self.appliquer([('correspondant', 'DOS-001', ''), ('reference', 'DOS-002', '')], cle='g118-partiel-0001')
        self.assertEqual((out['partiel'], out['erreur_code']), (True, 'imap_deconnecte'))
        self.assertEqual(out['classes'], 1)
        self.assertTrue(out['lot'])
        self.assertIn('lot interrompu', out['message'])
        els = self.desk.db.execute('SELECT COUNT(*) FROM classement56117_elements WHERE lot=?', (out['lot'],)).fetchone()[0]
        self.assertEqual(els, 1)                                                    # le courriel déplacé est journalisé, donc annulable


_sans_tests_herites(ClassementInterrompu, TC.Base)


# ================================================================================================ lot B : journal d'intentions par élément
from agent import intentions56118 as I  # noqa: E402


class JournalColler(TX.Base):
    def coller(self, chemins, cle=None):
        return TX.X.coller(self.desk, {}, TX.DURAND, 'copier', [self.el(c) for c in chemins], 'nextcloud', '/Dossiers/DEMO/Pièces',
                           cle or self.cle(), self.src())

    def etats(self):
        return [r[0] for r in self.desk.db.execute('SELECT etat FROM intentions56118 ORDER BY id')]

    def test_reponse_perdue_apres_l_effet_constatee_jamais_rejouee(self):
        vrai = TX.F.transfert
        appels = []

        def fait_puis_perdu(*a, **k):
            appels.append(a[4])
            vrai(*a, **k)
            if len(appels) == 2:
                raise Stop('nextcloud_indisponible')            # copie faite, réponse perdue
        with patch.object(TX.F, 'transfert', side_effect=fait_puis_perdu):
            out = self.coller(['/Dossiers/DEMO/Bail.pdf', '/Dossiers/DEMO/Note.docx', '/Dossiers/DEMO/Assignation.pdf'])
        self.assertEqual(len(appels), 2)                                             # aucun nouvel appel pour l'élément perdu
        self.assertEqual([f['nom'] for f in out['faits']], ['Bail.pdf', 'Note.docx'])  # constaté : compté comme fait, annulable
        self.assertEqual(self.etats(), ['confirme', 'confirme', 'non_fait'])
        self.assertEqual(I.a_verifier(self.desk, TX.DURAND[0]), [])

    def test_etat_indemontrable_a_verifier_bloque_la_relance_puis_verifie(self):
        with patch.object(TX.F, 'transfert', side_effect=Stop('nextcloud_indisponible')), \
                patch.object(TX.X, '_constat_transfert', side_effect=Stop('stockage_injoignable')):
            with self.assertRaises(Stop):
                self.coller(['/Dossiers/DEMO/Bail.pdf'])
        self.assertEqual(self.etats(), ['incertain'])
        liste = TX.X.lire(self.desk, {}, TX.DURAND, 'x117/a-verifier', {})['elements']
        self.assertEqual((len(liste), liste[0]['avant'], liste[0]['apres']), (1, '/Dossiers/DEMO/Bail.pdf', '/Dossiers/DEMO/Pièces/Bail.pdf'))
        with self.assertRaises(Stop) as ex:                                          # pas de relance non vérifiée
            self.coller(['/Dossiers/DEMO/Bail.pdf'])
        self.assertEqual(str(ex.exception), 'element_a_verifier')
        self.coller(['/Dossiers/DEMO/Note.docx'])                                    # un autre élément reste libre
        with self.assertRaises(Stop):
            TX.X.ecrire(self.desk, {}, TX.ADMIN, 'x117/verifie', {'id': liste[0]['id'], 'cle': self.cle()})   # pas celui d'un autre
        TX.X.ecrire(self.desk, {}, TX.DURAND, 'x117/verifie', {'id': liste[0]['id'], 'cle': self.cle()})
        self.assertEqual(TX.X.lire(self.desk, {}, TX.DURAND, 'x117/a-verifier', {})['elements'], [])
        self.coller(['/Dossiers/DEMO/Bail.pdf'])

    def test_processus_arrete_entre_l_effet_et_le_recu(self):
        I.ensure_schema(self.desk)
        I.ouvrir(self.desk, TX.DURAND[0], 'x117_coller', 'x117:coupure', [('nextcloud:/Dossiers/DEMO/Bail.pdf', {'mode': 'copier',
                                                                          'avant': '/Dossiers/DEMO/Bail.pdf'})])
        I.noter(self.desk, 'x117:coupure', 0, 'commence', apres='/Dossiers/DEMO/Pièces/Bail.pdf')
        self.assertEqual(I.a_verifier(self.desk, TX.DURAND[0]), [])                   # en cours depuis peu : pas encore une coupure
        ancien = (I._maintenant() - I.DELAI_COUPURE * 2).isoformat(timespec='seconds')
        self.desk.db.execute('UPDATE intentions56118 SET maj_le=?', (ancien,))
        self.desk.db.commit()
        self.assertEqual(len(I.a_verifier(self.desk, TX.DURAND[0])), 1)
        with self.assertRaises(Stop) as ex:
            self.coller(['/Dossiers/DEMO/Bail.pdf'])
        self.assertEqual(str(ex.exception), 'element_a_verifier')

    def test_constat_d_un_transfert(self):
        class Faux:
            def __init__(self, contenu):
                self.contenu = contenu
        lire = lambda s, c: s.contenu.get(c)  # noqa: E731
        with patch.object(TX.X, '_etag_actuel', side_effect=lire):
            src, dst = Faux({'/a': {'taille': 10}}), Faux({'/b': {'taille': 10}})
            self.assertEqual(TX.X._constat_transfert('copier', src, '/a', dst, '/b'), 'fait')
            self.assertIsNone(TX.X._constat_transfert('copier', src, '/a', Faux({'/b': {'taille': 3}}), '/b'))   # copie tronquée
            self.assertEqual(TX.X._constat_transfert('copier', src, '/a', Faux({}), '/b'), 'non_fait')
            self.assertEqual(TX.X._constat_transfert('deplacer', Faux({}), '/a', dst, '/b'), 'fait')
            self.assertIsNone(TX.X._constat_transfert('deplacer', src, '/a', dst, '/b'))   # présent aux deux endroits
            self.assertIsNone(TX.X._constat_transfert('deplacer', Faux({}), '/a', Faux({}), '/b'))   # nulle part


_sans_tests_herites(JournalColler, TX.Base)


class JournalClassement(TC.Base):
    def test_deplacement_fait_puis_reponse_perdue_constate(self):
        from agent import boite56106 as B
        vrai = B._deplacer

        def fait_puis_perdu(*a, **k):
            vrai(*a, **k)
            raise Stop('imap_deconnecte')
        with patch.object(B, '_deplacer', side_effect=fait_puis_perdu):
            out = self.appliquer([('correspondant', 'DOS-001', '')], cle='g118-perdu-0001')
        etats = [r[0] for r in self.desk.db.execute('SELECT etat FROM intentions56118')]
        self.assertEqual(etats, ['confirme'])                                         # parti de l'origine ET retrouvé dans le sous-dossier
        self.assertEqual((out['partiel'], out['classes']), (True, 1))                 # compté, journalisé dans le lot, donc annulable
        self.assertTrue(out['lot'])
        self.assertEqual(len(self.commandes('MOVE')), 1)                              # jamais redéplacé

    def test_uidvalidity_changee_rien_n_est_suppose(self):
        from agent import boite56106 as B, classement56117 as G

        def perdu(*a, **k):
            raise Stop('imap_deconnecte')
        with patch.object(B, '_deplacer', side_effect=perdu), patch.object(G, '_constat_deplacement', return_value=None):
            out = self.appliquer([('correspondant', 'DOS-001', '')], cle='g118-indet-0001')   # sous-dossier créé : bilan partiel
        self.assertEqual((out['partiel'], out['classes']), (True, 0))
        out = G.classements(self.desk, TC.ADMIN)
        self.assertEqual(len(out['a_verifier']), 1)
        with self.assertRaises(Stop) as ex:
            self.appliquer([('correspondant', 'DOS-001', '')], cle='g118-indet-0002')
        self.assertEqual(str(ex.exception), 'element_a_verifier')
        I.verifie(self.desk, TC.ADMIN[0], out['a_verifier'][0]['id'])
        self.assertEqual(G.classements(self.desk, TC.ADMIN)['a_verifier'], [])
        self.assertEqual(self.appliquer([('correspondant', 'DOS-001', '')], cle='g118-indet-0003')['classes'], 1)

    def test_constat_jamais_sur_le_seul_message_id(self):
        from agent import classement56117 as G
        import inspect
        src = inspect.getsource(G._constat_deplacement)
        self.assertLess(src.index('validite'), src.index('_trouver'))              # UIDVALIDITY et UID relus avant le Message-ID
        self.assertLess(src.index('_presents'), src.index('_trouver'))


_sans_tests_herites(JournalClassement, TC.Base)


# ================================================================================================ B13, B14 : outil Open WebUI
class _Recepteur(BaseHTTPRequestHandler):
    vus = []
    cible = ''
    statut = 302

    def do_GET(self):
        type(self).vus.append((self.path, self.headers.get('Authorization')))
        if type(self).statut == 302 and self.path.startswith('/api'):
            self.send_response(302)
            self.send_header('Location', type(self).cible + '/vole')
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{}')

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.send_response(500)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"error": "interne"}')

    def log_message(self, *a):
        pass


class OutilOpenWebUI(unittest.TestCase):
    def setUp(self):
        import importlib.util
        import sys
        from pathlib import Path
        if 'pydantic' not in sys.modules:   # recette Linux minimale : pydantic simulé s'il n'est pas installé (comme test_v56114_openwebui)
            try:
                import pydantic  # noqa: F401
            except ImportError:
                import types
                fake = types.ModuleType('pydantic')
                fake.BaseModel = type('BaseModel', (), {})
                fake.Field = lambda default=None, **kw: default
                sys.modules['pydantic'] = fake
        chemin = Path(__file__).resolve().parents[1] / 'integrations' / 'openwebui' / 'axiorhub_tool.py'
        spec = importlib.util.spec_from_file_location('axiorhub_tool_56118', chemin)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        _Recepteur.vus = []
        self.serveurs = []
        for _ in range(2):
            h = ThreadingHTTPServer(('127.0.0.1', 0), _Recepteur)
            threading.Thread(target=h.serve_forever, daemon=True).start()
            self.addCleanup(h.server_close)
            self.addCleanup(h.shutdown)
            self.serveurs.append('http://127.0.0.1:%d' % h.server_address[1])
        _Recepteur.cible = self.serveurs[1]
        self.outil = self.m.Tools()
        self.outil.valves.AXIORHUB_API_URL = self.serveurs[0] + '/api'
        self.outil.valves.AXIORHUB_API_TOKEN = 'jeton-fictif-0001'

    def test_B14_redirection_jamais_suivie_jeton_jamais_transmis_ailleurs(self):
        out = self.outil._call('/jobs/1')
        self.assertEqual(out['status'], 302)
        self.assertIn('n’a pas été suivie', out['error'])
        self.assertEqual([p for p, _ in _Recepteur.vus], ['/api/jobs/1'])          # aucune requête vers la seconde adresse

    def test_B13_erreur_500_d_une_ecriture_jamais_dite_sans_effet(self):
        out = self.outil._call('/drafts', method='POST', payload={'x': 1})
        self.assertIn('n’est pas confirmé', out['error'])
        self.assertNotIn('rien n’a été modifié', out['error'])


if __name__ == '__main__':
    unittest.main()

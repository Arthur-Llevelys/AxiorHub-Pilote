"""5.6.118 (lot K2 — N04) : serveur et ExApp — délégation d'une étape du navigateur supervisé à un poste appairé.

Deux bases distinctes (serveur, poste) dans des dossiers temporaires, chacune avec sa propre identité de liaison ; le transport HTTPS du
poste est remplacé par un appel direct de la route ``/compagnon56118/`` du serveur (aucun réseau). Le navigateur du poste est simulé.
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import uuid

import test_agent as fixtures
import test_v5673 as t73
from agent import delegation56118 as D
from agent import poste56109 as P
from agent.common import Stop
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
OWNER = t73.OWNER
SERVEUR = 'https://pilote.example.test'
SANS_POSTE = {k: v for k, v in os.environ.items() if k != 'AXIORHUB_POSTE_HOME'}


class Navigateur:
    """Navigateur supervisé simulé du poste : une séance par lancement ; l'essai fixe l'état."""

    def __init__(self):
        self.lances, self.etats = [], {}

    def lancer(self, desk, entree, acteur, autorisation):
        sid = 'seance-%d' % len(self.lances)
        self.lances.append({'tache': entree['tache'], 'site': entree['site'], 'acteur': acteur, 'autorisation': autorisation})
        self.etats[sid] = 'en_cours'
        return sid

    def etat(self, desk, seance):
        return self.etats.get(seance, 'erreur')


class Base(t73.base.Base):
    def setUp(self):
        super().setUp()
        p = patch.dict(os.environ, SANS_POSTE, clear=True)      # le serveur n'est jamais un poste
        p.start()
        self.addCleanup(p.stop)
        D.ensure_schema(self.desk)
        D._ECHECS.clear()
        self.acteur = (OWNER, 'avocat')

    # ------------------------------------------------------------------ poste : seconde base, seconde identité
    def poste(self):
        f = fixtures.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        D.ensure_schema(d)
        return d

    def transport(self, url, corps):
        env = {'REQUEST_METHOD': 'POST', 'wsgi.url_scheme': 'https', 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/json',
               'wsgi.input': io.BytesIO(corps), 'REMOTE_ADDR': '203.0.113.7'}
        out = D.route_compagnon(self.desk, env, urlsplit(url).path, urlsplit(SERVEUR))
        return int(out['status'][:3]), json.loads(out['body'])

    def relier(self, libelle='Poste fictif KERVILAC', approuver=True):
        d = self.poste()
        code = P.appairer(self.desk, self.acteur, libelle)
        out = D.relier(d, self.acteur, SERVEUR, code['code'], code['empreinte_serveur'], transport=self.transport)
        self.assertEqual(out['etat'], 'a_approuver')
        if approuver:
            P.approuver(self.desk, self.acteur, D.lien(d)['poste'], out['empreinte_poste'])
        return d

    def tirer(self, d, nav=None):
        return D.tirer(d, transport=self.transport, executeur=nav or Navigateur())

    def etape(self, ident):
        return dict(self.desk.db.execute('SELECT * FROM delegation56118_etapes WHERE id=?', (ident,)).fetchone())

    def locale(self, d):
        return [dict(r) for r in d.db.execute('SELECT * FROM delegation56118_a_executer ORDER BY cree_le')]


# ============================================================================================ canal complet
class Canal(Base):
    def test_appairage_battement_ordre_consentement_execution_recu(self):
        d = self.relier()
        self.assertEqual(P.etat_delegation(self.desk, self.acteur)['etat'], 'poste_hors_ligne')    # associé, jamais vu
        self.assertEqual(self.tirer(d)['etat'], 'associe')                                           # battement signé : vu_le mis à jour
        self.assertEqual(P.etat_delegation(self.desk, self.acteur)['etat'], 'poste_pret')
        out = D.demander(self.desk, self.acteur, 'Récupérer l’extrait de la société ZORVAL', 'infogreffe.fr', 'DOS-001', cle='dlg-essai-0001')
        self.assertEqual((out['etat'], out['libelle']), ('confiee', 'Confiée à Poste fictif KERVILAC'))
        self.assertTrue(D.demander(self.desk, self.acteur, 'Récupérer l’extrait de la société ZORVAL', 'infogreffe.fr', 'DOS-001',
                                   cle='dlg-essai-0001')['rejoue'])                                 # même clé : même étape
        nav = Navigateur()
        self.tirer(d, nav)
        [a] = self.locale(d)
        self.assertEqual((a['etat'], a['site']), ('a_consentir', 'infogreffe.fr'))                  # rien n'est lancé sans l'accord de la personne
        self.assertEqual(nav.lances, [])
        ordre = json.loads(a['ordre'])
        for interdit in ('cookie', 'password', 'mot_de_passe', 'jeton', 'token', 'devtools', 'ws_url', 'pin'):
            self.assertNotIn(interdit, json.dumps(list(ordre.keys()) + list((ordre.get('consigne') or {}).keys())).lower())
        self.tirer(d, nav)
        self.assertEqual(self.etape(out['id'])['etat_poste'], 'a_consentir')                         # le serveur voit l'état réel
        self.assertEqual(D.vue_etape(self.etape(out['id']))['precision'], 'en attente de votre accord sur le poste')
        self.assertEqual(D.consentir(d, (OWNER, 'avocat'), a['nonce'], True)['etat'], 'pret')
        self.tirer(d, nav)
        [lance] = nav.lances
        self.assertEqual((lance['site'], lance['acteur']), ('infogreffe.fr', (OWNER, 'avocat')))
        aut = d.db.execute('SELECT * FROM poste56109_autorisations WHERE id=?', (lance['autorisation'],)).fetchone()
        self.assertEqual((aut['etat'], aut['nature'], json.loads(aut['domaines']), aut['utilisateur']), ('active', 'mission56118', ['infogreffe.fr'], OWNER))
        from agent import accord56118
        self.assertEqual(accord56118.etat_navigateur(d, aut['id'], OWNER, 'avocat')['domaines'], ['infogreffe.fr'])   # bornée à l'ordre
        self.assertEqual(self.locale(d)[0]['etat'], 'en_cours')
        nav.etats['seance-0'] = 'termine'
        self.tirer(d, nav)
        e = self.etape(out['id'])
        self.assertEqual(e['etat'], 'confirme')
        self.assertEqual(D.vue_etape(e)['libelle'], 'Reçu : confirmé')
        self.assertEqual(d.db.execute('SELECT etat FROM poste56109_autorisations WHERE id=?', (lance['autorisation'],)).fetchone()[0], 'revoquee')
        self.assertEqual(self.locale(d)[0]['recu_envoye'], 1)
        for secret in ('signature', 'cle_serveur', 'enveloppe'):
            self.assertNotIn(secret, json.dumps(D.etat_serveur(self.desk, self.acteur)))

    def test_consentement_vaut_pour_la_mission(self):
        d = self.relier()
        self.tirer(d)
        mission = uuid.uuid4().hex
        D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr', mission=mission)
        nav = Navigateur()
        self.tirer(d, nav)
        D.consentir(d, (OWNER, 'avocat'), self.locale(d)[0]['nonce'], True)
        self.tirer(d, nav)
        nav.etats['seance-0'] = 'termine'
        self.tirer(d, nav)
        D.demander(self.desk, self.acteur, 'Consulter la fiche ZORVAL', 'infogreffe.fr', mission=mission)
        self.tirer(d, nav)
        self.assertEqual(self.locale(d)[1]['etat'], 'en_cours')                                     # même mission : pas de nouvelle question
        D.demander(self.desk, self.acteur, 'Autre demande hors mission', 'infogreffe.fr')
        nav.etats['seance-1'] = 'termine'
        self.tirer(d, nav)
        self.assertEqual(self.locale(d)[2]['etat'], 'a_consentir')                                 # autre mission : nouvelle question

    def test_refus_sur_le_poste_recu_refuse(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        nav = Navigateur()
        self.tirer(d, nav)
        D.consentir(d, (OWNER, 'avocat'), self.locale(d)[0]['nonce'], False)
        self.tirer(d, nav)
        self.assertEqual(nav.lances, [])
        e = self.etape(out['id'])
        self.assertEqual((e['etat'], e['motif']), ('refuse', 'refus_de_la_personne'))


# ============================================================================================ attente et reprise
class Attente(Base):
    def test_poste_absent_attente_puis_reprise(self):
        out = D.demander(self.desk, self.acteur, 'Récupérer l’extrait de la société ZORVAL', 'infogreffe.fr')
        self.assertEqual(out['etat'], 'attente_poste')
        self.assertEqual(out['libelle'], 'En attente d’un poste connecté')
        self.assertIn('Cette étape nécessite un poste connecté', out['message'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM poste56109_ordres').fetchone()[0], 0)   # rien n'est exécuté ni émis
        d = self.relier()
        self.assertEqual(self.etape(out['id'])['etat'], 'attente_poste')                         # associé mais pas encore manifesté
        nav = Navigateur()
        self.tirer(d, nav)                                                                       # le poste se manifeste : reprise automatique
        e = self.etape(out['id'])
        self.assertEqual((e['etat'], e['poste_libelle']), ('confiee', 'Poste fictif KERVILAC'))
        self.assertTrue(e['livre_le'])
        self.assertEqual(len(self.locale(d)), 1)
        self.tirer(d, nav)
        self.assertEqual(len(self.locale(d)), 1)                                                 # ordre redonné : jamais inscrit deux fois
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM poste56109_ordres WHERE operation=?", (out['id'],)).fetchone()[0], 1)

    def test_poste_non_approuve_ne_recoit_rien(self):
        d = self.relier(approuver=False)
        D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        out = self.tirer(d)
        self.assertEqual(out['motif'], 'poste_non_approuve')
        self.assertEqual(self.locale(d), [])
        self.assertEqual(D.lien(d)['etat'], 'a_approuver')


# ============================================================================================ deux postes
class DeuxPostes(Base):
    def test_un_seul_execute_l_autre_voit_l_etat(self):
        d1 = self.relier('Poste fictif DURAND')
        d2 = self.relier('Poste fictif MARTIN')
        self.tirer(d1)
        self.tirer(d2)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        self.assertEqual(out['etat'], 'a_choisir')                                             # plusieurs postes prêts : la personne choisit
        p1 = D.lien(d1)['poste']
        out = D.choisir_poste(self.desk, self.acteur, out['id'], p1[:8])
        self.assertEqual(out['libelle'], 'Confiée à Poste fictif DURAND')
        self.tirer(d2)
        self.assertEqual(self.locale(d2), [])                                                   # l'autre poste ne reçoit rien…
        vue = json.loads(D.lien(d2)['vue'])
        self.assertEqual(vue[0]['libelle'], 'Confiée à Poste fictif DURAND')                   # … mais voit l'état
        self.tirer(d1)
        [a] = self.locale(d1)
        recu = P.recu_poste(d2, json.loads(a['ordre']), 'confirme')                              # reçu forgé par l'autre poste : refusé
        statut, rep = D._signe(d2, D.lien(d2), 'recu', {'envoi': recu}, transport=self.transport)
        self.assertEqual((statut, rep['error']), (400, 'recu_invalide'))
        with self.assertRaisesRegex(Stop, 'etape_terminee'):
            D.choisir_poste(self.desk, self.acteur, out['id'], D.lien(d2)['poste'][:8])


# ============================================================================================ révocations
class Revocations(Base):
    def test_poste_revoque_ne_recoit_plus_rien(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        self.tirer(d)                                                                             # ordre remis, en attente du consentement
        P.revoquer_poste(self.desk, self.acteur, D.lien(d)['poste'])
        self.assertEqual(self.etape(out['id'])['etat'], 'a_rapprocher')                          # remis : effet incertain, jamais rejoué
        res = self.tirer(d)
        self.assertEqual(res['etat'], 'revoque')
        self.assertEqual(self.locale(d)[0]['etat'], 'refuse')                                    # rien ne démarre plus sur le poste
        with self.assertRaisesRegex(Stop, 'ordre_introuvable'):
            D.consentir(d, (OWNER, 'avocat'), self.locale(d)[0]['nonce'], True)
        self.assertEqual(D.tirer(d, transport=self.transport, executeur=Navigateur())['etat'], 'revoque')
        autre = D.demander(self.desk, self.acteur, 'Consulter la fiche ZORVAL', 'infogreffe.fr')
        self.assertEqual(autre['etat'], 'attente_poste')

    def test_revocation_avant_remise_remet_en_attente(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        self.assertEqual(out['etat'], 'confiee')
        P.revoquer_poste(self.desk, self.acteur, D.lien(d)['poste'])
        e = self.etape(out['id'])
        self.assertEqual((e['etat'], e['motif']), ('attente_poste', 'poste_revoque'))
        d2 = self.relier('Poste fictif MARTIN')
        self.tirer(d2)
        self.assertEqual(self.etape(out['id'])['poste_libelle'], 'Poste fictif MARTIN')         # réattribuée, sans doublon d'exécution
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM poste56109_ordres WHERE operation=? AND etat='emis'", (out['id'],)).fetchone()[0], 1)

    def test_revocation_de_l_accord_arrete_le_prochain_effet(self):
        d = self.relier()
        self.tirer(d)
        quand = datetime.now(timezone.utc)
        accord = 'acc-' + uuid.uuid4().hex[:12]
        self.desk.db.execute("INSERT INTO poste56109_autorisations(id,mission,utilisateur,role,cabinet,poste,revision,etat,expire,cle,cree_le,maj_le) "
                             "VALUES(?,?,?,?,?,?,1,'active',?,?,?,?)", (accord, 'mission-fictive', OWNER, 'avocat', 'cabinet', 'serveur',
                                                                      (quand + timedelta(hours=2)).isoformat(), 'cle-accord-0001', quand.isoformat(), quand.isoformat()))
        self.desk.db.commit()
        from agent import missions567
        missions567.ensure_schema(self.desk)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr', mission=uuid.uuid4().hex, accord=accord)
        nav = Navigateur()
        self.tirer(d, nav)
        D.consentir(d, (OWNER, 'avocat'), self.locale(d)[0]['nonce'], True)
        self.tirer(d, nav)
        aut = nav.lances[0]['autorisation']
        self.desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1 WHERE id=?", (accord,))
        self.desk.db.commit()
        self.tirer(d, nav)
        self.assertEqual(d.db.execute('SELECT etat FROM poste56109_autorisations WHERE id=?', (aut,)).fetchone()[0], 'revoquee')   # navigateur arrêté au pas suivant
        evenements = [r[0] for r in self.desk.db.execute("SELECT kind FROM mission_events_v567 WHERE detail LIKE ?", ('%' + out['id'] + '%',))]
        self.assertIn('delegation56118_annulee', evenements)                                     # le serveur arrête l'étape (accord révoqué)…
        self.assertEqual(self.locale(d)[0]['etat'], 'a_rapprocher')                              # … effet en cours : à rapprocher, jamais rejoué
        self.assertEqual(self.etape(out['id'])['etat'], 'a_rapprocher')                          # reçu du poste : vérité affichée
        self.assertEqual(len(nav.lances), 1)


# ============================================================================================ reçus et rapprochement
class Recus(Base):
    def executer_jusqu_au_recu(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        nav = Navigateur()
        self.tirer(d, nav)
        D.consentir(d, (OWNER, 'avocat'), self.locale(d)[0]['nonce'], True)
        self.tirer(d, nav)
        nav.etats['seance-0'] = 'termine'
        self.tirer(d, nav)
        return d, out

    def test_recu_rejoue_idempotent_et_enveloppe_rejouee_refusee(self):
        d, out = self.executer_jusqu_au_recu()
        recu = json.loads(self.locale(d)[0]['recu'])
        statut, rep = D._signe(d, D.lien(d), 'recu', {'envoi': recu}, transport=self.transport)
        self.assertEqual((statut, rep.get('rejoue')), (200, True))                               # même reçu : même état, rien de plus
        self.assertEqual(self.etape(out['id'])['etat'], 'confirme')
        env = D._enveloppe(d, D.lien(d), 'battement', {})
        corps = json.dumps(env).encode()
        self.assertEqual(self.transport(SERVEUR + '/compagnon56118/battement', corps)[0], 200)
        statut, rep = self.transport(SERVEUR + '/compagnon56118/battement', corps)            # même enveloppe : rejeu refusé
        self.assertEqual((statut, rep['error']), (409, 'enveloppe_rejouee'))
        altere = dict(env, enveloppe=dict(env['enveloppe'], sequence=env['enveloppe']['sequence'] + 5, corps={'etats': {}}))
        statut, rep = self.transport(SERVEUR + '/compagnon56118/battement', json.dumps(altere).encode())
        self.assertEqual((statut, rep['error']), (403, 'signature_invalide'))

    def test_ordre_sans_recu_a_rapprocher_sans_doublon(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        self.tirer(d)                                                                             # ordre remis ; le poste ne répond plus
        plus_tard = datetime.now(timezone.utc) + timedelta(minutes=D.DUREE_ORDRE_MINUTES + 30)
        d2 = self.relier('Poste fictif MARTIN')
        with patch.object(P, '_maintenant', lambda: plus_tard):
            self.tirer(d2)                                                                        # autre poste : rien ne lui est redonné
        e = self.etape(out['id'])
        self.assertEqual((e['etat'], e['motif']), ('a_rapprocher', 'ordre_sans_recu'))
        self.assertEqual(self.locale(d2), [])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM poste56109_ordres WHERE operation=?', (out['id'],)).fetchone()[0], 1)
        self.assertEqual(D.vue_etape(e)['libelle'], 'Reçu : à rapprocher')

    def test_ordre_non_remis_expire_reattribue_sans_doublon(self):
        d = self.relier()
        self.tirer(d)
        out = D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')   # confié, jamais remis
        plus_tard = datetime.now(timezone.utc) + timedelta(minutes=D.DUREE_ORDRE_MINUTES + 30)
        with patch.object(P, '_maintenant', lambda: plus_tard):
            self.tirer(d)
        e = self.etape(out['id'])
        self.assertEqual(e['etat'], 'confiee')
        self.assertEqual(self.desk.db.execute("SELECT etat FROM poste56109_ordres WHERE operation=? ORDER BY cree_le", (out['id'],)).fetchall()[0][0], 'annule')
        self.assertEqual(len(self.locale(d)), 1)


# ============================================================================================ serveur ≠ poste de l'avocat
class PosteLocal(Base):
    def test_127_0_0_1_du_serveur_n_est_pas_le_poste(self):
        auth = {'origin': SERVEUR, 'prefix': '/agent-courriel', 'username': 'admin'}
        env = {'REMOTE_ADDR': '127.0.0.1', 'HTTP_X_FORWARDED_FOR': '127.0.0.1'}
        self.assertFalse(P._poste_local(auth, self.desk))
        self.assertNotEqual(P.etat_delegation(self.desk, self.acteur, auth)['etat'], 'poste_local')
        self.assertFalse(P._poste_local({'poste': True, 'exapp': 'axiorhub'}, self.desk))          # ExApp : jamais un poste
        self.assertFalse(P._poste_local({'poste': True}, {'exapp': {'app_id': 'axiorhub'}}))
        with patch.dict(os.environ, {'AXIORHUB_POSTE_HOME': str(self.root)}):
            self.assertFalse(P._poste_local(None, {**self.desk.c, 'exapp': {'app_id': 'axiorhub'}}))
            self.assertTrue(P._poste_local(None, self.desk))
        from agent import executeur56118 as X
        self.assertFalse(X.etat_navigateur(self.desk, OWNER).poste)
        from agent import web5673
        html = web5673.page_html(self.desk, '/p', {}, {**env, 'axiorhub.owner': OWNER}, auth)
        self.assertIn('Cette étape nécessite un poste connecté', html)
        self.assertIn('id="n5673-delegation"', html)
        self.assertIn('En attente d’un poste connecté', html)

    def test_lancement_sur_le_serveur_confie_ou_met_en_attente(self):
        from agent import web5673
        from agent.web567 import actor
        auth = {'origin': SERVEUR, 'prefix': '/p', 'csrf': 'x'}
        with patch('agent.web567.actor', lambda env: (OWNER, 'avocat')), \
                patch('agent.web5634._post', lambda env, a, n: {'tache': 'Consulter la fiche KERVILAC', 'site': '', 'dossier': ''}):
            out = web5673.api({'REMOTE_ADDR': '127.0.0.1'}, self.desk, auth, '/p', 'm5673/lancer', {}, 'POST')
            vu = json.loads(out['body'] if isinstance(out, dict) else out[2])
            self.assertEqual(vu['delegation']['etat'], 'attente_poste')
            self.assertIn('Cette étape nécessite un poste connecté', vu['message'])
            etat = web5673.api({}, self.desk, auth, '/p', 'm5673/etat', {}, 'GET')
            vu = json.loads(etat['body'] if isinstance(etat, dict) else etat[2])
            self.assertIsNone(vu['seance'])
            self.assertEqual(vu['delegation']['etapes'][0]['etat'], 'attente_poste')
        self.assertTrue(callable(actor))

    def test_etape_de_mission_sur_le_serveur_confiee_jamais_executee_ici(self):
        from agent import missions567
        missions567.ensure_schema(self.desk)
        mission = uuid.uuid4().hex
        quand = datetime.now(timezone.utc)
        self.desk.db.execute("INSERT INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,created,updated) "
                             "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (mission, OWNER, 'cle-k2', 'e', 'Mission fictive', t73.MID, 'question', 'running',
                                                                   '{}', '[]', '[]', quand.isoformat(), quand.isoformat()))
        ident = 'aut-' + uuid.uuid4().hex[:12]
        self.desk.db.execute("INSERT INTO poste56109_autorisations(id,mission,utilisateur,role,cabinet,poste,revision,etat,expire,sources,domaines,cle,cree_le,maj_le) "
                             "VALUES(?,?,?,?,?,?,1,'active',?,?,?,?,?,?)", (ident, mission, OWNER, 'avocat', P._cabinet(self.desk), P.identite_poste(self.desk),
                                                                          (quand + timedelta(hours=1)).isoformat(), json.dumps([t73.MID]), json.dumps(['infogreffe.fr']),
                                                                          'cle-aut-k2-01', quand.isoformat(), quand.isoformat()))
        self.desk.db.commit()
        out = P.executer(self.desk, self.acteur, ident, P.Action('navigateur', url='https://www.infogreffe.fr/', requete='Extrait ZORVAL'), 'cle-etape-k2-01')
        self.assertEqual((out['etat'], out['code']), ('en_attente_poste', 'attente_poste'))
        carte = missions567.get(self.desk, mission, OWNER)
        self.assertEqual(carte['delegation56118']['etapes'][0]['libelle'], 'En attente d’un poste connecté')
        again = P.executer(self.desk, self.acteur, ident, P.Action('navigateur', url='https://www.infogreffe.fr/', requete='Extrait ZORVAL'), 'cle-etape-k2-01')
        self.assertTrue(again['rejoue'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM delegation56118_etapes WHERE mission=?', (mission,)).fetchone()[0], 1)

    def test_plan_de_l_assistant_confie_au_poste_pret(self):
        from agent import executeur56118 as X
        nav = X.EtatNavigateur(poste=False, sites=('infogreffe.fr',), delegue='Poste fictif KERVILAC')
        c = X.choisir_executeur('extrait_kbis', {}, nav)
        self.assertEqual(c.statut, 'navigateur')
        self.assertIn('Poste fictif KERVILAC', c.message)
        c = X.choisir_executeur('extrait_kbis', {}, X.EtatNavigateur(poste=False, sites=('infogreffe.fr',)))
        self.assertEqual((c.statut, c.motif), ('non_disponible', 'poste_requis'))
        executer = X.executeur_navigateur_delegue(self.desk, self.acteur)
        res = executer({'id': 'e1', 'action': 'extrait_kbis', 'params': {'siren': '123456789'}, 'apres': []}, {})
        self.assertEqual(res['etat'], 'attente_poste')

    def test_route_https_obligatoire_et_json(self):
        env = {'REQUEST_METHOD': 'POST', 'wsgi.url_scheme': 'http', 'CONTENT_LENGTH': '2', 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(b'{}')}
        self.assertEqual(D.route_compagnon(self.desk, env, '/compagnon56118/battement', urlsplit(SERVEUR))['status'][:3], '403')
        env = dict(env, **{'wsgi.url_scheme': 'https', 'wsgi.input': io.BytesIO(b'{}')})
        self.assertEqual(D.route_compagnon(self.desk, env, '/compagnon56118/battement', urlsplit(SERVEUR))['status'][:3], '400')
        self.assertEqual(D.route_compagnon(self.desk, dict(env, REQUEST_METHOD='GET'), '/compagnon56118/battement', urlsplit(SERVEUR))['status'][:3], '404')
        for _ in range(11):
            statut, rep = self.transport(SERVEUR + '/compagnon56118/associer', json.dumps({'code': '0000-0000', 'demande': {}}).encode())
        self.assertEqual((statut, rep['error']), (429, 'trop_de_tentatives'))                    # code d'appairage : essais bornés

    def test_empreinte_du_serveur_differente_rien_n_est_relie(self):
        d = self.poste()
        code = P.appairer(self.desk, self.acteur, 'Poste fictif')
        with self.assertRaisesRegex(Stop, 'empreinte_serveur_differente'):
            D.relier(d, self.acteur, SERVEUR, code['code'], 'AAAA BBBB CCCC', transport=self.transport)
        self.assertIsNone(D.lien(d))
        with self.assertRaisesRegex(Stop, 'adresse_serveur_invalide'):
            D.relier(d, self.acteur, 'http://pilote.example.test', code['code'], transport=self.transport)


# ============================================================================================ interface et traductions
class Interface(Base):
    def test_textes_visibles_traduits(self):
        phrases = {v for v in D.ETATS.values() if '%' not in v} | set(D.MESSAGES.values()) | set(D.ETATS_POSTE.values()) | set(D.ETATS_LOCAUX.values())
        phrases |= {'Confiée à %s', 'Étapes du navigateur confiées à un poste', 'Étapes confiées', 'Confier à un poste', 'Appairer un poste',
                    'Accepter sur ce poste', 'Relier ce poste', 'Délier ce poste', 'Approuver', 'Révoquer', 'Annuler', 'Étapes confiées à : %s',
                    'Étapes confiées par le serveur du cabinet', 'Postes qui exécutent les étapes du navigateur', 'Empreinte du serveur :',
                    'Empreinte de ce poste :', 'Code à saisir sur le poste (valable 10 minutes) :', 'Le serveur demande :',
                    'En attente d’un poste connecté : aucun poste ne s’est manifesté récemment.', 'Aucun poste appairé.', 'Connecté', 'Hors ligne',
                    'Empreinte à approuver', 'Poste approuvé : les étapes du navigateur peuvent lui être confiées.', 'Poste révoqué : il ne reçoit plus rien.',
                    'Poste délié : il ne reçoit plus d’étape du serveur.', 'Poste associé joignable : les étapes du navigateur lui sont confiées.',
                    'Étapes exécutées sur ce poste', 'Étapes du cabinet vues par le serveur', 'Étape confiée au poste « %s ».'}
        for lang in ('en', 'de', 'es'):
            d = json.loads((ROOT / ('agent/locales/ecrans_%s.json' % lang)).read_text(encoding='utf-8'))
            manque = sorted(p for p in phrases if p not in d)
            self.assertEqual(manque, [], lang)

    def test_sections_rendues_sans_secret(self):
        d = self.relier()
        self.tirer(d)
        D.demander(self.desk, self.acteur, 'Consulter la fiche KERVILAC', 'infogreffe.fr')
        self.tirer(d)
        serveur = D.section_html(self.desk, self.acteur, False)
        poste = D.section_html(d, self.acteur, True)
        self.assertIn('Confiée à Poste fictif KERVILAC', serveur)
        self.assertIn('Accepter sur ce poste', poste)
        for html in (serveur, poste):
            for secret in (D.lien(d)['cle_serveur'], 'signature', 'nonce":', 'sequence'):
                self.assertNotIn(secret, html)

    def test_scripts_cables(self):
        js = (ROOT / 'agent/static/v5673.js').read_text(encoding='utf-8')
        self.assertIn('data-dlg56118-api', js)
        self.assertIn('n5673-delegation', js)
        m = (ROOT / 'agent/static/v56118-mission.js').read_text(encoding='utf-8')
        self.assertIn('delegation56118', m)
        self.assertNotIn('innerHTML', m)
        self.assertIn('.n56118-delegation', (ROOT / 'agent/static/v56115-missions.css').read_text(encoding='utf-8'))
        import shutil
        import subprocess
        node = shutil.which('node')
        if node:
            for nom in ('v5673.js', 'v56118-mission.js'):
                r = subprocess.run([node, '--check', str(ROOT / 'agent/static' / nom)], capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_aucun_transport_hors_passerelle(self):
        texte = (ROOT / 'agent/delegation56118.py').read_text(encoding='utf-8')
        self.assertIn("presenter('POST', url, corps)", texte)
        web = (ROOT / 'agent/web.py').read_text(encoding='utf-8')
        self.assertIn("_path.startswith('/compagnon56118/')", web)
        self.assertIn('demarrer_compagnon(config_path, auth_path)', web)


if __name__ == '__main__':
    unittest.main()

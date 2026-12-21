"""5.6.121, lot EC2 : espace client — compléments (version serveur).

Identifiants des scénarios : EC21_xx (accusé de réception horodaté d'un dépôt), EC22_xx (notifications d'avancement : projet, jamais envoyé sans
validation, fréquence et ton), EC23_xx (questionnaire d'accueil : joint à l'invitation, réponses « déclarées par le client », valeurs
acceptées une à une dans la fiche), EC24_xx (poste sans serveur : pas de BitTorrent, alternatives), EC25_xx (routes, rôles, export).

Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, example.test). Faux client : navigateur de banc du lot EC (appel direct des
pages de l'espace). Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée ; l'envoi de courriel est remplacé par un
relevé ; aucun service d'horodatage réel (module simulé injecté) ; aucun modèle d'IA.
"""
import hashlib
import json
import re
import socket
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import dates_relatives
import test_v56120_espace_client as tec
from test_v5697_gestion import ADMIN, ASSISTANT, AVOCAT, CLIENT_MAIL, MID, MID2
from agent import espace_client56120 as E, espace_client56121 as E2, export5688, modeles_mission56120 as MM, remises5697 as rem
from agent.common import Stop

Navigateur = tec.Navigateur
PDF = b'%PDF-1.4 bail commercial fictif DURAND contre ZORVAL'


class Base(tec.Base):
    def depot(self, nav, acces, nom='Bail DURAND.pdf', raw=PDF, ref=''):
        page = nav.get('/espace-client/a/%s/documents' % acces['id'])
        form = {'jeton': nav.jeton(page)}
        if ref:
            form['ref'] = ref
        return nav.post('/espace-client/a/%s/deposer' % acces['id'], form, fichiers={'fichier': (nom, raw)})

    def mission(self, mid=MID, faits=('index',), le=None, modele='acquisition_fonds'):
        """Mission guidée fictive du dossier, étapes « faites » à l'instant ``le`` (par défaut : maintenant)."""
        MM.ensure_schema(self.desk)
        le = le or datetime.now(timezone.utc).isoformat(timespec='seconds')
        ident = MM.PREFIXE_ID + 'essai%04d' % (self.desk.db.execute('SELECT COUNT(*) FROM modeles_mission56120').fetchone()[0] + 1)
        etapes = {x: {'etat': 'fait', 'le': le, 'recus': {}} for x in faits}
        self.desk.db.execute('INSERT INTO modeles_mission56120(id,auteur,cle,modele,dossier,etapes_json,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?)',
                             (ident, AVOCAT[0], 'cle-' + ident, modele, mid, json.dumps(etapes), le, le))
        self.desk.db.commit()
        return ident

    def avancer(self, ident, etape, le=None):
        row = self.desk.db.execute('SELECT etapes_json FROM modeles_mission56120 WHERE id=?', (ident,)).fetchone()
        etapes = json.loads(row['etapes_json'])
        etapes[etape] = {'etat': 'fait', 'le': le or datetime.now(timezone.utc).isoformat(timespec='seconds'), 'recus': {}}
        self.desk.db.execute('UPDATE modeles_mission56120 SET etapes_json=? WHERE id=?', (json.dumps(etapes), ident))
        self.desk.db.commit()

    def messages_cabinet(self):
        return self.desk.db.execute("SELECT COUNT(*) FROM ec_messages56120 WHERE sens='cabinet'").fetchone()[0]


# ============================================================================================== EC21 accusé de réception
class Accuse(Base):
    def test_EC21_00_resolution_de_nom_bloquee_hors_du_banc(self):
        with self.assertRaises(AssertionError):
            socket.getaddrinfo('serveur.example.test', 443)
        self.assertTrue(socket.getaddrinfo('127.0.0.1', 80))

    def test_EC21_01_depot_recu_avec_empreinte_correcte_heure_du_serveur_garde_au_dossier(self):
        nav, inv, acces = self.client_actif()
        envoyes = len(self.courriels)
        avant = datetime.now(timezone.utc) - timedelta(seconds=2)
        r = self.depot(nav, acces)
        self.assertIn('accuse=', r['location'])
        aid = re.search(r'accuse=([A-Za-z0-9_-]+)', r['location']).group(1)
        acc = dict(self.desk.db.execute('SELECT * FROM ec2_accuses56121 WHERE id=?', (aid,)).fetchone())
        q = dict(self.desk.db.execute('SELECT * FROM partages_client_quarantaine56109 WHERE id=?', (acc['quarantaine_id'],)).fetchone())
        self.assertEqual(acc['sha256'], hashlib.sha256(PDF).hexdigest())                # empreinte des octets reçus
        self.assertEqual((acc['taille'], acc['nom'], acc['recu_le']), (len(PDF), 'Bail DURAND.pdf', q['recu_le']))
        recu = datetime.fromisoformat(acc['recu_le'])
        self.assertTrue(avant <= recu <= datetime.now(timezone.utc) + timedelta(seconds=2))   # heure du serveur, au dépôt
        self.assertEqual(acc['empreinte_accuse'], hashlib.sha256(E2._canon(E2.contenu_accuse(acc)).encode()).hexdigest())
        # montré au client, tout de suite et dans « Reçus de vous »
        page = nav.get(r['location'].split('/p', 1)[1].split('#')[0])
        self.assertEqual(page['status'], '200 OK')
        self.assertIn('Accusé de réception', page['texte'])
        self.assertIn(hashlib.sha256(PDF).hexdigest(), page['texte'])
        self.assertIn(acc['numero'], page['texte'])
        self.assertIn('ne vaut pas acceptation', page['texte'].replace('&#x27;', '’'))
        docs = nav.get('/espace-client/a/%s/documents' % acces['id'])['texte']
        self.assertIn('Accusé de réception n° %s' % acc['numero'], docs)
        # téléchargé en texte
        t = nav.get('/espace-client/a/%s/accuse/%s' % (acces['id'], aid))
        self.assertEqual(t['status'], '200 OK')
        texte = t['body'].decode('utf-8')
        for attendu in (acc['numero'], hashlib.sha256(PDF).hexdigest(), '%d octets' % len(PDF), 'Bail DURAND.pdf', acc['empreinte_accuse'], 'heure du serveur'):
            self.assertIn(attendu, texte)
        # gardé au dossier : historique et export ; aucun courriel (non réglé)
        self.assertIn('accuse_reception', [x[0] for x in self.desk.db.execute('SELECT evenement FROM ec_journal56120 WHERE matter_id=?', (MID,))])
        self.assertEqual(acc['courriel'], 'non_regle')
        self.assertEqual(len(self.courriels), envoyes)
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Accusés de réception (1)', bloc)
        self.assertIn(acc['sha256'], bloc)

    def test_EC21_02_meme_fichier_meme_accuse(self):
        nav, inv, acces = self.client_actif()
        q1 = E.deposer(self.desk, {'id': inv['personne_id']}, acces['id'], '', 'bail.pdf', PDF)
        q2 = E.deposer(self.desk, {'id': inv['personne_id']}, acces['id'], '', 'bail-bis.pdf', PDF)
        self.assertEqual(q1, q2)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec2_accuses56121').fetchone()[0], 1)

    def test_EC21_03_courriel_seulement_si_regle_et_sous_la_politique_des_donnees(self):
        from agent import data_policy5689 as dp
        nav, inv, acces = self.client_actif()
        E2.enregistrer_reglages(self.desk, ADMIN, {'accuse_courriel': True})
        envoyes = len(self.courriels)
        self.depot(nav, acces)
        to, sujet, corps = self.courriels[-1]
        self.assertEqual(len(self.courriels), envoyes + 1)
        self.assertEqual(to, CLIENT_MAIL)
        self.assertIn('Accusé de réception', sujet)
        self.assertIn(hashlib.sha256(PDF).hexdigest(), corps)
        self.assertEqual(self.desk.db.execute('SELECT courriel FROM ec2_accuses56121').fetchone()[0], 'envoye')
        # local strict choisi : refus noté, l'accusé reste visible, le dépôt n'échoue pas
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': self.desk.settings(dp.KEY, {}).get('revision', 0)}, AVOCAT[0])
        r = self.depot(nav, acces, 'Avenant.pdf', b'%PDF-1.4 avenant fictif')
        self.assertIn('accuse=', r['location'])
        self.assertEqual(len(self.courriels), envoyes + 1)
        etat = self.desk.db.execute("SELECT courriel FROM ec2_accuses56121 WHERE nom='Avenant.pdf'").fetchone()[0]
        self.assertEqual(etat, 'refuse:mode_local_strict')

    def test_EC21_04_accuse_d_autrui_page_neutre(self):
        nav, inv, acces = self.client_actif()
        r = self.depot(nav, acces)
        aid = re.search(r'accuse=([A-Za-z0-9_-]+)', r['location']).group(1)
        nav2, inv2, acces2 = self.client_actif(tec.DIRIGEANT, MID)
        self.assertEqual(nav2.get('/espace-client/a/%s/accuse/%s' % (acces2['id'], aid))['status'], '404 Not Found')
        self.assertEqual(nav2.get('/espace-client/a/%s/accuse/%s' % (acces['id'], aid))['status'], '404 Not Found')
        neutre = nav2.get('/espace-client/a/%s/accuse/ecar-inexistant' % acces2['id'])
        self.assertEqual(neutre['status'], '404 Not Found')

    def test_EC21_05_horodatage_qualifie_facultatif(self):
        nav, inv, acces = self.client_actif()
        E2.enregistrer_reglages(self.desk, ADMIN, {'horodatage_qualifie': True})
        import agent as paquet
        if hasattr(paquet, 'horodatage56121'):   # un test précédent a chargé le vrai module : « from . import » le reprendrait sans passer par sys.modules
            self.addCleanup(setattr, paquet, 'horodatage56121', paquet.horodatage56121)
            delattr(paquet, 'horodatage56121')
        sys.modules.pop('agent.horodatage56121', None)
        with patch.dict(sys.modules, {'agent.horodatage56121': None}):   # module du lot SG absent : rien n'est demandé, rien ne casse
            self.depot(nav, acces)
            self.assertEqual(self.desk.db.execute('SELECT horodatage FROM ec2_accuses56121').fetchone()[0], '')
            self.assertEqual(E2.horodater_en_attente(self.desk), 0)
        appels = []
        faux = types.ModuleType('agent.horodatage56121')
        # même interface que le module réel du lot SG : horodater(desk, acteur, empreinte en octets, dossier)
        faux.horodater = lambda desk, acteur, empreinte, dossier='': appels.append(bytes(empreinte).hex()) or {
            'jeton': b'0\x03\x02\x01\x00', 'verification': {'date': '2026-01-01T00:00:00Z', 'prestataire': 'Horodateur fictif', 'niveau': 'qualifie'},
            'prestataire': 'Horodateur fictif', 'qualifie_declare': True}
        with patch.dict(sys.modules, {'agent.horodatage56121': faux}):
            r = self.depot(nav, acces, 'Courrier.pdf', b'%PDF-1.4 courrier fictif')
            aid = re.search(r'accuse=([A-Za-z0-9_-]+)', r['location']).group(1)
            self.assertEqual(self.desk.db.execute('SELECT horodatage FROM ec2_accuses56121 WHERE id=?', (aid,)).fetchone()[0], 'attente')
            E.traiter_en_attente(self.desk)
            row = self.desk.db.execute('SELECT * FROM ec2_accuses56121 WHERE id=?', (aid,)).fetchone()
            self.assertEqual(row['horodatage'], 'fait')
            self.assertEqual(appels, [row['empreinte_accuse']])                     # l'empreinte de l'accusé est horodatée
            self.assertIn('Horodateur fictif', E2.texte_accuse(self.desk, dict(row)))
        panne = types.ModuleType('agent.horodatage56121')

        def refuse(*a, **k):
            raise OSError('prestataire indisponible')
        panne.horodater = refuse
        with patch.dict(sys.modules, {'agent.horodatage56121': panne}):
            r = self.depot(nav, acces, 'Relevé.pdf', b'%PDF-1.4 releve fictif')
            aid = re.search(r'accuse=([A-Za-z0-9_-]+)', r['location']).group(1)
            for _ in range(3):
                E2.horodater_en_attente(self.desk)
            self.assertEqual(self.desk.db.execute('SELECT horodatage FROM ec2_accuses56121 WHERE id=?', (aid,)).fetchone()[0], 'indisponible')


# ============================================================================================== EC22 notifications d'avancement
class Avancement(Base):
    def test_EC22_01_etape_franchie_projet_jamais_envoye_seul(self):
        nav, inv, acces = self.client_actif()
        ancienne = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec='seconds')
        self.mission(faits=('index',), le=ancienne)                                 # étape franchie avant l'ouverture de l'accès : non proposée
        ident = self.mission(faits=('audit',))
        envoyes = len(self.courriels)
        out = E.traiter_en_attente(self.desk)
        self.assertEqual(out['notifications'], 1)
        n = [dict(x) for x in self.desk.db.execute('SELECT * FROM ec2_notifications56121')]
        self.assertEqual(len(n), 1)
        self.assertEqual((n[0]['etat'], n[0]['mission_id'], n[0]['acces_id']), ('proposee', ident, acces['id']))
        self.assertIn('Audit', n[0]['texte'])
        self.assertNotIn('Index des documents', n[0]['texte'])
        # rien n'est parti : ni message dans l'espace, ni courriel ; une étape n'est proposée qu'une fois
        self.assertEqual(self.messages_cabinet(), 0)
        self.assertEqual(len(self.courriels), envoyes)
        self.assertNotIn('Audit', nav.get('/espace-client/a/%s/echanges' % acces['id'])['texte'])
        E.traiter_en_attente(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec2_notifications56121').fetchone()[0], 1)
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Valider et envoyer au client', bloc)
        self.assertIn('notification/%s/valider' % n[0]['id'], bloc)

    def test_EC22_02_validation_par_un_avocat_seulement(self):
        nav, inv, acces = self.client_actif()
        self.mission(faits=('audit',))
        E.traiter_en_attente(self.desk)
        n = dict(self.desk.db.execute('SELECT * FROM ec2_notifications56121').fetchone())
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E2.valider_notification(self.desk, ASSISTANT, n['id'], {'version': n['version']})
        with patch.object(self.desk, 'origin_context', 'automatic', create=True):
            with self.assertRaisesRegex(Stop, 'action_reservee_a_une_personne'):
                E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version']})
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version'] + 5})
        self.assertEqual(self.messages_cabinet(), 0)
        r = self.http(E, 'notification/%s/valider' % n['id'], {'version': n['version'], 'objet': n['objet'], 'texte': 'Bonjour DURAND, l’audit est terminé.',
                                                               'cle': self.cle()}, who=ASSISTANT)
        self.assertEqual(r['status'], '403 Forbidden')
        r = self.http(E, 'notification/%s/valider' % n['id'], {'version': n['version'], 'objet': n['objet'], 'texte': 'Bonjour DURAND, l’audit est terminé.',
                                                               'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['json'])
        msg = self.desk.db.execute("SELECT * FROM ec_messages56120 WHERE sens='cabinet'").fetchone()
        self.assertEqual((msg['texte'], msg['brouillon'], msg['envoye_par']), ('Bonjour DURAND, l’audit est terminé.', 0, AVOCAT[0]))
        self.assertIn('l’audit est terminé', nav.get('/espace-client/a/%s/echanges' % acces['id'])['texte'])
        with self.assertRaisesRegex(Stop, 'deja_decide'):
            E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version'] + 2})
        self.assertIn('notification_envoyee', [x[0] for x in self.desk.db.execute('SELECT evenement FROM ec_journal56120')])

    def test_EC22_07_circuit_de_validation_du_cabinet_respecte(self):
        """5.6.121 (lot CO) : avec un circuit actif sur l'espace client, la notification ne part qu'une fois son texte exact validé."""
        from agent import collab56121 as C
        from test_v5697_gestion import ADMIN
        nav, inv, acces = self.client_actif()
        self.mission(faits=('audit',))
        E.traiter_en_attente(self.desk)
        n = dict(self.desk.db.execute('SELECT * FROM ec2_notifications56121').fetchone())
        C.enregistrer_circuit(self.desk, ADMIN, {'type_acte': 'conclusions', 'niveaux': [{'qui': 'associe', 'libelle': 'Associé'}]})
        with self.assertRaisesRegex(Stop, 'collab56121_validation_requise'):
            E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version']})
        self.assertEqual(self.messages_cabinet(), 0)                                    # rien n'est parti
        self.assertEqual(self.desk.db.execute('SELECT etat FROM ec2_notifications56121 WHERE id=?', (n['id'],)).fetchone()[0], 'proposee')

    def test_EC22_03_frequence_et_ton_reglables(self):
        nav, inv, acces = self.client_actif()
        E2.enregistrer_reglages(self.desk, ADMIN, {'notif_frequence': 'regroupee', 'notif_ton': 'formel'})
        ident = self.mission(faits=('index',))
        E.traiter_en_attente(self.desk)
        self.avancer(ident, 'audit')
        E.traiter_en_attente(self.desk)
        rows = [dict(x) for x in self.desk.db.execute('SELECT * FROM ec2_notifications56121')]
        self.assertEqual(len(rows), 1)                                             # regroupé : un seul projet, complété
        self.assertEqual(len(json.loads(rows[0]['etapes'])), 2)
        self.assertTrue(rows[0]['texte'].startswith('Madame, Monsieur,'))
        E2.ecarter_notification(self.desk, AVOCAT, rows[0]['id'], {'version': rows[0]['version']})
        E2.enregistrer_reglages(self.desk, ADMIN, {'notif_frequence': 'aucune'})
        self.avancer(ident, 'ventilation_prix')
        E.traiter_en_attente(self.desk)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM ec2_notifications56121 WHERE etat='proposee'").fetchone()[0], 0)
        with self.assertRaisesRegex(Stop, 'reglage_invalide'):
            E2.enregistrer_reglages(self.desk, ADMIN, {'notif_ton': 'familier'})
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E.enregistrer_reglages(self.desk, AVOCAT, {'notif_ton': 'sobre'})
        E2.enregistrer_reglages(self.desk, ADMIN, {'notif_frequence': 'chaque_etape', 'notif_ton': 'chaleureux'})
        self.avancer(ident, 'actes')
        E.traiter_en_attente(self.desk)
        prop = self.desk.db.execute("SELECT texte FROM ec2_notifications56121 WHERE etat='proposee'").fetchone()[0]
        self.assertIn('Bonne nouvelle', prop)

    def test_EC22_04_courriel_sous_la_politique_et_canal_requis(self):
        from agent import data_policy5689 as dp
        nav, inv, acces = self.client_actif()
        E2.enregistrer_reglages(self.desk, ADMIN, {'notif_courriel': True})
        self.mission(faits=('audit',))
        E.traiter_en_attente(self.desk)
        n = dict(self.desk.db.execute('SELECT * FROM ec2_notifications56121').fetchone())
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': self.desk.settings(dp.KEY, {}).get('revision', 0)}, AVOCAT[0])
        envoyes = len(self.courriels)
        with self.assertRaisesRegex(Stop, 'courriel_refuse:mode_local_strict'):
            E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version']})
        self.assertEqual((len(self.courriels), self.messages_cabinet()), (envoyes, 0))
        self.assertEqual(self.desk.db.execute('SELECT etat FROM ec2_notifications56121').fetchone()[0], 'proposee')
        out = E2.valider_notification(self.desk, AVOCAT, n['id'], {'version': n['version'], 'canal': 'espace'})
        self.assertEqual(out['etat'], 'envoyee')
        self.assertEqual((len(self.courriels), self.messages_cabinet()), (envoyes, 1))
        # sans la rubrique Échanges et sans courriel : refus lisible, rien ne part
        acc = dict(self.desk.db.execute('SELECT * FROM ec_acces56120 WHERE id=?', (acces['id'],)).fetchone())
        E.regler_acces(self.desk, AVOCAT, acces['id'], {'version': acc['version'], 'rubriques': {'accueil': True, 'documents': True}})
        E2.enregistrer_reglages(self.desk, ADMIN, {'notif_courriel': False})
        ident = self.mission(faits=('actes',))
        E.traiter_en_attente(self.desk)
        n2 = dict(self.desk.db.execute('SELECT * FROM ec2_notifications56121 WHERE mission_id=?', (ident,)).fetchone())
        with self.assertRaisesRegex(Stop, 'notification_sans_canal'):
            E2.valider_notification(self.desk, AVOCAT, n2['id'], {'version': n2['version']})
        self.assertEqual(self.messages_cabinet(), 1)

    def test_EC22_06_partie_d_un_dossier_hors_registre_refus_lisible(self):
        nav, inv, acces = self.client_actif()
        E2.repondre_questionnaire(self.desk, {'id': inv['personne_id']}, acces['id'], {'parties': 'ZORVAL SARL — adversaire'})
        p = E2.propositions_fiche(self.desk, acces['id'])[0]
        r = self.http(E, 'fiche/%s/accepter' % p['id'], {'version': p['version'], 'cle': self.cle()})
        self.assertEqual(r['status'], '409 Conflict')
        self.assertIn('Import des dossiers existants', r['json']['message'])
        self.assertEqual(E2.propositions_fiche(self.desk, acces['id'])[0]['etat'], 'proposee')

    def test_EC22_05_tiers_concerne_non_notifie(self):
        tiers = 'zorval.expert@example.test'
        E.designer(self.desk, AVOCAT, MID, {'courriel': tiers, 'qualite': 'tiers', 'nom': 'ZORVAL Expert'}, self.cle())
        nav, inv, acces = self.client_actif(tiers, MID)
        self.mission(faits=('audit',))
        E.traiter_en_attente(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec2_notifications56121').fetchone()[0], 0)
        self.assertIsNone(E2.questionnaire(self.desk, acces['id']))                 # pas de questionnaire d'accueil pour un tiers


# ============================================================================================== EC23 questionnaire d'accueil
class Questionnaire(Base):
    def setUp(self):
        super().setUp()
        from agent import dossiers5697 as D
        D.migrer(self.desk, ADMIN, simulation=False)                               # registre unique des dossiers (onglet Parties)

    def reponses(self):
        futur = dates_relatives.jour(40)
        passe = dates_relatives.jour(-60)
        return {'objet': 'Loyers impayés du local commercial',
                'faits': '%s : signature du bail avec ZORVAL\nRelances restées sans réponse' % passe.strftime('%d/%m/%Y'),
                'parties': 'ZORVAL SARL — bailleur adverse\nKERVILAC Assurances — assureur',
                'dates': '%s — audience de référé' % futur.strftime('%d/%m/%Y'),
                'pieces': 'Bail commercial\nCourriers de relance',
                'questions': 'Puis-je suspendre le paiement des charges ?'}

    def test_EC23_01_joint_a_l_invitation_reponses_declarees_par_le_client(self):
        inv = self.inviter()
        self.assertIn('questionnaire d’accueil', inv['corps'])
        self.assertEqual(inv['corps'].count('{lien}'), 1)
        nav, inv, acces = self.client_actif()
        accueil = nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte']
        self.assertIn('Répondre au questionnaire d’accueil', accueil)
        page = nav.get('/espace-client/a/%s/questionnaire' % acces['id'])
        self.assertEqual(page['status'], '200 OK')
        for _, libelle, _, _ in E2.QUESTIONS:
            self.assertIn(libelle.split(' (')[0].split(' ?')[0][:20], page['texte'].replace('&#x27;', '’'))
        vide = nav.post('/espace-client/a/%s/questionnaire' % acces['id'], {'jeton': nav.jeton(page)})
        self.assertIn('erreur=reponses_requises', vide['location'])
        r = nav.post('/espace-client/a/%s/questionnaire' % acces['id'], {'jeton': nav.jeton(page), **self.reponses()})
        self.assertIn('fait=questionnaire', r['location'])
        q = E2.questionnaire(self.desk, acces['id'])
        self.assertEqual(q['etat'], 'repondu')
        props = E2.propositions_fiche(self.desk, acces['id'])
        genres = [p['genre'] for p in props]
        self.assertEqual(genres.count('partie'), 2)
        self.assertEqual(genres.count('piece'), 2)
        self.assertEqual(genres.count('date'), 1)
        self.assertEqual(genres.count('fait'), 3)
        self.assertTrue(all(p['etat'] == 'proposee' and p['mention'].startswith('Déclaré par le client, le ') for p in props))
        signature = next(p for p in props if 'signature du bail' in p['valeur'])
        self.assertEqual(json.loads(signature['detail'])['date'], dates_relatives.jour(-60).isoformat())
        # rien dans la fiche tant que l'avocat n'a rien accepté
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM dossier_parties5697 WHERE nom LIKE 'ZORVAL%'").fetchone()[0], 0)
        self.assertNotIn('Répondre au questionnaire d’accueil', nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'])
        lu = nav.get('/espace-client/a/%s/questionnaire' % acces['id'])['texte']
        self.assertIn('Réponses envoyées le', lu)
        self.assertIn('Loyers impayés', lu)
        with self.assertRaisesRegex(Stop, 'deja_fait'):
            E2.repondre_questionnaire(self.desk, {'id': inv['personne_id']}, acces['id'], self.reponses())
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Questionnaire d’accueil : 8 valeur(s) à décider', bloc)
        self.assertIn('Puis-je suspendre le paiement des charges', bloc)

    def test_EC23_02_valeurs_acceptees_une_a_une(self):
        from agent import legal_memory
        nav, inv, acces = self.client_actif()
        E2.repondre_questionnaire(self.desk, {'id': inv['personne_id']}, acces['id'], self.reponses())
        props = {p['valeur']: p for p in E2.propositions_fiche(self.desk, acces['id'])}
        zorval = props['ZORVAL SARL']
        self.assertEqual(json.loads(zorval['detail'])['role'], 'adverse')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E2.decider_fiche(self.desk, ASSISTANT, zorval['id'], {'version': zorval['version']}, 'accepter')
        out = E2.decider_fiche(self.desk, AVOCAT, zorval['id'], {'version': zorval['version'], 'role': 'adverse'}, 'accepter')
        self.assertEqual(out['cible'], 'partie')
        partie = self.desk.db.execute("SELECT * FROM dossier_parties5697 WHERE dossier_id=? AND nom='ZORVAL SARL'", (MID,)).fetchone()
        self.assertEqual(partie['role'], 'adverse')
        self.assertIn('Déclaré par le client', partie['note'])
        # une seule valeur acceptée : les autres attendent
        self.assertEqual(sum(1 for p in E2.propositions_fiche(self.desk, acces['id']) if p['etat'] == 'acceptee'), 1)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM dossier_parties5697 WHERE nom LIKE 'KERVILAC Assurances%'").fetchone()[0], 0)
        # fait corrigé par l'avocat avant acceptation : mémoire du dossier, mention d'origine gardée
        fait = next(p for p in props.values() if p['valeur'].startswith('Relances'))
        r = self.http(E, 'fiche/%s/accepter' % fait['id'], {'version': fait['version'], 'valeur': 'Relances écrites restées sans réponse', 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['json'])
        rec = self.desk.db.execute("SELECT * FROM legal_memory_records WHERE matter=? AND title='Relances écrites restées sans réponse'", (MID,)).fetchone()
        self.assertIsNotNone(rec)
        self.assertEqual(rec['status'], 'validated')
        self.assertIn('Déclaré par le client', rec['content'])
        # une date sans date : refus lisible ; avec la date : échéance à venir
        date_ = next(p for p in props.values() if p['genre'] == 'date')
        with self.assertRaisesRegex(Stop, 'date_requise'):
            E2.decider_fiche(self.desk, AVOCAT, date_['id'], {'version': date_['version'], 'date': ''}, 'accepter')
        E2.decider_fiche(self.desk, AVOCAT, date_['id'], {'version': date_['version']}, 'accepter')
        rec = self.desk.db.execute("SELECT * FROM legal_memory_records WHERE matter=? AND record_type='deadline'", (MID,)).fetchone()
        self.assertEqual(rec['event_date'][:10], dates_relatives.jour(40).isoformat())
        # écarter : rien dans la fiche ; décision définitive
        piece = props['Bail commercial']
        E2.decider_fiche(self.desk, AVOCAT, piece['id'], {'version': piece['version']}, 'ecarter')
        self.assertIsNone(self.desk.db.execute("SELECT 1 FROM legal_memory_records WHERE matter=? AND record_type='document'", (MID,)).fetchone())
        with self.assertRaisesRegex(Stop, 'deja_decide'):
            E2.decider_fiche(self.desk, AVOCAT, piece['id'], {'version': piece['version'] + 1}, 'accepter')
        self.assertEqual(legal_memory.RECORD_TYPES & {'document'}, {'document'})

    def test_EC23_03_sans_questionnaire_puis_joint_plus_tard(self):
        inv = self.inviter(questionnaire_accueil=False)
        self.assertNotIn('questionnaire d’accueil', inv['corps'])
        self.assertIsNone(E2.questionnaire(self.desk, inv['acces_id']))
        r = self.http(E, 'acces/%s/questionnaire' % inv['acces_id'], {'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['json'])
        self.assertEqual(E2.questionnaire(self.desk, inv['acces_id'])['etat'], 'envoye')
        r = self.http(E, 'acces/%s/questionnaire' % inv['acces_id'], {'cle': self.cle()})
        self.assertEqual(r['status'], '409 Conflict')
        self.assertIn('déjà joint', r['json']['message'])

    def test_EC23_04_partie_en_double_refus_lisible(self):
        nav, inv, acces = self.client_actif()
        E2.repondre_questionnaire(self.desk, {'id': inv['personne_id']}, acces['id'], {'parties': 'MARTIN — adversaire\nMARTIN — adversaire'})
        a, b = E2.propositions_fiche(self.desk, acces['id'])
        E2.decider_fiche(self.desk, AVOCAT, a['id'], {'version': a['version']}, 'accepter')
        with self.assertRaisesRegex(Stop, 'partie_en_double'):
            E2.decider_fiche(self.desk, AVOCAT, b['id'], {'version': b['version']}, 'accepter')
        self.assertEqual(E2.propositions_fiche(self.desk, acces['id'])[1]['etat'], 'proposee')


# ============================================================================================== EC24 poste sans serveur
class Poste(Base):
    def test_EC24_01_pas_de_bittorrent_alternatives_expliquees(self):
        with patch.object(E2, 'est_poste', return_value=True):
            bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
            reglages = E.reglages_html(self.desk, ADMIN[0], 'administrateur')
        for page in (bloc, reglages):
            self.assertIn('BitTorrent', page)
            self.assertIn('Nextcloud du cabinet', page)
            self.assertIn('paquet serveur', page)
        self.assertNotIn('Inviter le client', bloc)
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertNotIn('BitTorrent', bloc)


# ============================================================================================== EC25 routes, rôles, export
class Routes(Base):
    def test_EC25_01_droits_des_routes(self):
        for route in ('notification/x/valider', 'notification/x/ecarter', 'fiche/x/accepter', 'fiche/x/ecarter', 'dossier/DOS-001/avancement',
                      'acces/x/questionnaire'):
            self.assertTrue(E.allowed('avocat', 'POST', E.PREFIXE + route), route)
            self.assertTrue(E.allowed('administrateur', 'POST', E.PREFIXE + route), route)
            self.assertFalse(E.allowed('assistant', 'POST', E.PREFIXE + route), route)
            self.assertFalse(E.allowed('client', 'POST', E.PREFIXE + route), route)

    def test_EC25_02_recherche_des_etapes_depuis_la_fiche(self):
        nav, inv, acces = self.client_actif()
        self.mission(faits=('audit',))
        r = self.http(E, 'dossier/%s/avancement' % MID, {'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['json'])
        self.assertEqual(r['json']['projets'], 1)
        self.assertEqual(self.messages_cabinet(), 0)

    def test_EC25_03_tables_declarees_pour_l_export(self):
        exportees = {t[2] for t in export5688.tables_exportees()}
        exclues = export5688.tables_exclues()
        for table in E2.TABLES:
            self.assertIn(table, E.TABLES)
            self.assertTrue(table in exportees or export5688.motif_exclusion(table, exclues), table)

    def test_EC25_04_reglages_dans_parametres(self):
        html = E.reglages_html(self.desk, ADMIN[0], 'administrateur')
        for nom in ('questionnaire_defaut', 'accuse_courriel', 'notif_courriel', 'horodatage_qualifie', 'notif_frequence', 'notif_ton'):
            self.assertIn('name="%s"' % nom, html)
        E.enregistrer_reglages(self.desk, ADMIN, {'actif': True, 'accuse_courriel': True, 'notif_frequence': 'regroupee'})
        r = E2.reglages(self.desk)
        self.assertEqual((r['accuse_courriel'], r['notif_frequence'], r['notif_ton']), (True, 'regroupee', 'sobre'))
        self.assertTrue(E.reglages(self.desk)['actif'])


if __name__ == '__main__':
    unittest.main()

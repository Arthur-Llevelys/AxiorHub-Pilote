"""5.6.121 (lot CO, cahier § 9.6) : collaboration interne — verrou de coédition, circuit de validation collaborateur → associé, contrôle commun des
envois au client (refusé avant le dernier niveau, permis après), commentaires sur un passage, charge par personne et réaffectation journalisée,
dossier réservé invisible.

Application réelle (WSGI, comptes de la version serveur, session par cookie) : un administrateur (associé), un collaborateur et une seconde
avocate (rôle avocat), une assistante. Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, example.test) ; dates relatives au jour du
cabinet. Aucun service réel : faux Nextcloud et faux serveur IMAP en mémoire, serveur de documents jamais contacté, toute résolution de nom
hors de 127.0.0.1 / localhost / ::1 lève une erreur.
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
from email.message import EmailMessage
import hashlib
import json
import socket
import unittest
from unittest.mock import patch

import dates_relatives
import test_v5648 as fixtures
from test_v440_office import docx
from agent import collab56121 as C, membres5650, office440
from agent.common import Stop, private_json
from agent.desk import Desk

COLLAB = 'collaborateur.martin@example.test'
AVOCATE = 'avocate.kervilac@example.test'
ASSIST = 'assistante.zorval@example.test'
CHEMIN = '/Dossiers/DURAND c. MARTIN/Conclusions DURAND.docx'
CHEMIN2 = '/Dossiers/ZORVAL c. KERVILAC/Assignation ZORVAL.docx'
_resolution = socket.getaddrinfo


def _local_seulement(hote, *args, **kw):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite dans les essais : %s' % hote)
    return _resolution(hote, *args, **kw)


def affaire(i, client, adverse):
    return {'id': 'DOS-%03d' % i, 'client_name': client, 'path': '/Dossiers/%s c. %s' % (client, adverse), 'references': ['DOS-%03d' % i], 'aliases': [],
            'correspondents': [{'email': client.lower() + '@example.test', 'role': 'client', 'name': client}]}


class Base(fixtures.Base):
    add = fixtures.CabinetAccounts.add
    first_login = fixtures.CabinetAccounts.first_login

    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', _local_seulement)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(membres5650.clear)
        self.addCleanup(self.desk.db.close)
        private_json(self.f.matter_file, [affaire(1, 'DURAND', 'MARTIN'), affaire(2, 'ZORVAL', 'KERVILAC')])
        self.nc.add(CHEMIN, docx('Conclusions pour DURAND. Le bail est résilié.'))
        self.nc.add(CHEMIN2, docx('Assignation ZORVAL.'))
        self.admin = self.admin_cookie()
        self.collab = self.first_login(COLLAB, self.add(self.admin, COLLAB, 'avocat'))
        self.avocate = self.first_login(AVOCATE, self.add(self.admin, AVOCATE, 'avocat'))
        self.assist = self.first_login(ASSIST, self.add(self.admin, ASSIST, 'assistant'))
        membres5650.set_reserve(self.f.c['state_dir'], 'DOS-002', [COLLAB])   # dossier réservé au collaborateur (et aux administrateurs)
        self.n = 0

    def cle(self):
        self.n += 1
        return 'cle-co121-%04d' % self.n

    def post(self, route, corps, cookie):
        r = self.api(C.PREFIXE + route, corps, cookie)
        corps_r = r['body'].decode() if isinstance(r['body'], bytes) else r['body']
        return r['status'], json.loads(corps_r)

    def get(self, route, cookie, query=''):
        r = self.request('/api440/' + C.PREFIXE + route, cookie=cookie, query=query)
        return r['status'], (json.loads(r['body']) if r['body'].startswith('{') else r['body'])

    def ok(self, reponse):
        st, out = reponse
        self.assertTrue(st.startswith('200'), (st, out))
        return out

    def refus(self, reponse, code, statut):
        st, out = reponse
        self.assertTrue(st.startswith(statut), (st, out))
        self.assertEqual(out.get('error'), code, out)
        self.assertTrue(out.get('message') and out['message'] != code, out)   # message lisible, jamais le code brut
        return out

    def reserve(self, reponse):
        """Dossier réservé : refus de la garde commune (403 « dossier réservé ») ou du service (404 neutre), jamais une donnée."""
        st, out = reponse
        self.assertTrue((st.startswith('403') and out.get('error') == 'dossier_reserve') or (st.startswith('404') and out.get('error') == 'collab56121_introuvable'),
                        (st, out))

    def circuit(self, type_acte='conclusions', niveaux=None):
        return self.ok(self.post('circuit', {'type_acte': type_acte, 'libelle': 'Conclusions',
                                             'niveaux': niveaux or [{'qui': 'associe', 'libelle': 'Associé'}]}, self.admin))

    def demande_document(self, cookie=None, chemin=CHEMIN, mid='DOS-001', type_acte='conclusions'):
        return self.ok(self.post('demander', {'dossier': mid, 'type_acte': type_acte, 'titre': 'Conclusions DURAND n°2', 'nature': 'document',
                                              'chemin': chemin, 'cle': self.cle()}, cookie or self.collab))

    def demande_vue(self, did, cookie=None):
        out = self.ok(self.get('demandes', cookie or self.admin, 'dossier=DOS-001'))
        return next(d for d in out['demandes'] if d['id'] == did)

    def frais(self):
        return Desk(self.f.c)


# ============================================================================================== validation et envois
class Validation(Base):
    def test_sans_circuit_aucun_envoi_n_est_controle(self):
        d = self.frais()
        try:
            self.assertEqual(C.exiger_validation(d, 'espace_client', 'DOS-001', ['0' * 64]), {'controle': False})
            msg = EmailMessage()
            msg['To'] = 'durand@example.test'
            msg.set_content('Texte jamais validé.')
            C.controle_message(d, msg)                                       # aucun circuit : rien n'est exigé
            C.controle_depot({'etat5689': self.f.c['state_dir']}, msg)
        finally:
            d.db.close()
        self.refus(self.post('demander', {'dossier': 'DOS-001', 'type_acte': 'conclusions', 'titre': 'x', 'nature': 'texte', 'texte': 'x',
                                          'cle': self.cle()}, self.collab), 'collab56121_circuit_absent', '422')

    def test_circuit_collaborateur_associe_envoi_refuse_puis_permis(self):
        st, _o = self.post('circuit', {'type_acte': 'conclusions', 'niveaux': [{'qui': 'associe'}]}, self.collab)
        self.assertTrue(st.startswith('403'), st)                               # réglage : administrateur seulement (refus de la route)
        self.circuit()
        dem = self.demande_document()
        sha = hashlib.sha256(self.nc.files[CHEMIN]).hexdigest()
        self.assertEqual(dem['sha256'], sha)
        # même version, même dossier : la demande ouverte est rendue, pas de doublon
        self.assertEqual(self.demande_document()['id'], dem['id'])
        d = self.frais()
        try:
            with self.assertRaises(Stop) as ctx:
                C.exiger_validation(d, 'espace_client', 'DOS-001', [sha], COLLAB)
            self.assertEqual(str(ctx.exception), 'collab56121_validation_incomplete')
            with self.assertRaises(Stop) as ctx:
                C.exiger_validation(d, 'signature', 'DOS-001', ['1' * 64], COLLAB)
            self.assertEqual(str(ctx.exception), 'collab56121_validation_requise')
            d.db.commit()
        finally:
            d.db.close()
        vue = self.demande_vue(dem['id'])
        self.assertEqual((vue['etat'], vue['niveau_libelle']), ('en_cours', 'Associé'))
        base = {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha, 'decision': 'valider'}
        self.refus(self.post('decider', base, self.collab), 'collab56121_auto_validation', '403')        # jamais sa propre demande
        st, o = self.post('decider', base, self.assist)                                                  # rôle assistant : refusé par la route
        self.assertTrue(st.startswith('403') and o['error'] == 'role_insuffisant', (st, o))
        self.refus(self.post('decider', base, self.avocate), 'collab56121_pas_votre_niveau', '403')     # avocate non associée
        self.refus(self.post('decider', dict(base, sha256='2' * 64), self.admin), 'collab56121_version_attendue', '409')
        self.refus(self.post('decider', dict(base, revision=vue['revision'] + 5), self.admin), 'collab56121_conflit', '409')
        out = self.ok(self.post('decider', base, self.admin))
        self.assertEqual(out['etat'], 'validee')
        vue = self.demande_vue(dem['id'])
        trace = vue['validations'][0]
        self.assertEqual((trace['compte'], trace['decision'], trace['sha256'], trace['libelle']), ('cabinet', 'valide', sha, 'Associé'))
        self.assertTrue(trace['le'])
        d = self.frais()
        try:
            self.assertTrue(C.exiger_validation(d, 'espace_client', 'DOS-001', [sha], COLLAB)['controle'])
            with self.assertRaises(Stop):                                     # version exacte : validée pour DOS-001 seulement
                C.exiger_validation(d, 'espace_client', 'DOS-002', [sha], COLLAB)
            d.db.commit()
            issues = [r[0] for r in d.db.execute("SELECT issue FROM collab56121_sorties WHERE sha256=? ORDER BY id", (sha,))]
        finally:
            d.db.close()
        self.assertEqual(issues, ['refuse', 'permis', 'refuse'])
        # le document change après la validation : la nouvelle version n'est pas couverte
        self.nc.add(CHEMIN, docx('Conclusions pour DURAND, version modifiée après validation.'))
        d = self.frais()
        try:
            with self.assertRaises(Stop):
                C.exiger_validation(d, 'signature', 'DOS-001', [hashlib.sha256(self.nc.files[CHEMIN]).hexdigest()], COLLAB)
        finally:
            d.db.close()

    def test_deux_niveaux_et_document_modifie_avant_validation(self):
        self.circuit('consultation', [{'qui': 'compte:' + AVOCATE, 'libelle': 'Avocate référente'}, {'qui': 'associe', 'libelle': 'Associé'}])
        dem = self.demande_document(type_acte='consultation')
        sha = dem['sha256']
        vue = self.demande_vue(dem['id'])
        self.refus(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha}, self.admin), 'collab56121_pas_votre_niveau', '403')
        self.assertEqual(self.ok(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha}, self.avocate))['etat'], 'en_cours')
        vue = self.demande_vue(dem['id'])
        self.assertEqual(vue['niveau_libelle'], 'Associé')
        self.nc.add(CHEMIN, docx('Version changée pendant la relecture.'))
        self.refus(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha}, self.admin), 'collab56121_version_modifiee', '409')
        self.assertEqual(self.demande_vue(dem['id'])['etat'], 'en_cours')
        # refus motivé : tracé, la demande se ferme
        self.refus(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha, 'decision': 'refuser'}, self.admin),
                   'collab56121_motif_requis', '422')
        self.assertEqual(self.ok(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': sha, 'decision': 'refuser',
                                                       'motif': 'Reprendre le dispositif'}, self.admin))['etat'], 'refusee')
        traces = [(v['compte'], v['decision']) for v in self.demande_vue(dem['id'])['validations']]
        self.assertEqual(traces, [(AVOCATE, 'valide'), ('cabinet', 'refuse')])

    def test_commentaire_sur_un_passage_et_fil(self):
        self.circuit('courrier_client')
        texte = 'Madame DURAND,\nNous vous adressons le projet de conclusions.\nBien à vous.'
        dem = self.ok(self.post('demander', {'dossier': 'DOS-001', 'type_acte': 'courrier_client', 'titre': 'Courriel à DURAND', 'nature': 'texte',
                                             'texte': texte, 'cle': self.cle()}, self.collab))
        debut = texte.index('le projet')
        fin = debut + len('le projet de conclusions')
        out = self.ok(self.post('ecrire', {'dossier': 'DOS-001', 'demande': dem['id'], 'texte': 'Préciser la date de signification.',
                                           'citation': 'le projet de conclusions', 'debut': debut, 'fin': fin, 'cle': self.cle()}, self.admin))
        self.refus(self.post('ecrire', {'dossier': 'DOS-001', 'demande': dem['id'], 'texte': 'Faux passage', 'citation': 'texte absent de la version',
                                        'debut': 0, 'fin': 5, 'cle': self.cle()}, self.admin), 'collab56121_passage_invalide', '422')
        self.ok(self.post('ecrire', {'dossier': 'DOS-001', 'demande': dem['id'], 'texte': 'Recopié à la main', 'citation': 'Bien à vous.',
                                     'debut': -1, 'fin': -1, 'cle': self.cle()}, self.avocate))
        self.ok(self.post('ecrire', {'dossier': 'DOS-001', 'texte': 'Audience déplacée : je préviens le client.', 'cle': self.cle()}, self.assist))
        fil = self.ok(self.get('fil', self.collab, 'dossier=DOS-001'))['fil']
        self.assertEqual(len(fil), 3)
        premier = next(x for x in fil if x['id'] == out['id'])
        self.assertEqual((premier['citation'], premier['debut'], premier['fin'], premier['version']), ('le projet de conclusions', debut, fin, dem['sha256']))
        recopie = next(x for x in fil if x['texte'] == 'Recopié à la main')
        self.assertEqual(texte[recopie['debut']:recopie['fin']], 'Bien à vous.')
        self.refus(self.post('resoudre', {'message': out['id']}, self.assist), 'collab56121_role', '403')
        self.ok(self.post('resoudre', {'message': out['id']}, self.collab))          # le demandeur marque le commentaire comme traité
        # même clé, autre contenu : refusée ; même clé, même contenu : rejouée sans doublon
        corps = {'dossier': 'DOS-001', 'texte': 'Une seule fois', 'cle': 'cle-co121-fixe-0001'}
        un = self.ok(self.post('ecrire', corps, self.collab))
        self.assertEqual(self.ok(self.post('ecrire', corps, self.collab))['id'], un['id'])
        self.refus(self.post('ecrire', dict(corps, texte='Autre'), self.collab), 'collab56121_cle_reutilisee', '409')

    def test_depot_de_brouillon_refuse_avant_validation_puis_permis(self):
        from agent.mailbox import Mailbox
        self.circuit('courrier_client')
        texte = 'Madame DURAND,\nVeuillez trouver le point sur votre dossier.'
        mail = dict(self.f.c['mail'], etat5689=self.f.c['state_dir'])

        def message(a='durand@example.test', corps=texte + '\n\nMaître Exemple\n', piece=None):
            m = EmailMessage()
            m['From'], m['To'], m['Subject'] = 'cabinet@example.test', a, 'Votre dossier DURAND'
            m.set_content(corps)
            if piece:
                m.add_attachment(piece, maintype='application', subtype='octet-stream', filename='piece.docx')
            return m
        with self.assertRaises(Stop) as ctx:
            Mailbox(mail).append_draft(message())
        self.assertEqual(str(ctx.exception), 'collab56121_validation_requise')
        C.controle_depot(mail, message(a='greffe.valbrune@example.test'))   # périmètre « clients » : un tiers n'est pas contrôlé
        dem = self.ok(self.post('demander', {'dossier': 'DOS-001', 'type_acte': 'courrier_client', 'titre': 'Point au client', 'nature': 'texte',
                                             'texte': texte, 'cle': self.cle()}, self.collab))
        with self.assertRaises(Stop) as ctx:
            C.controle_depot(mail, message())
        self.assertEqual(str(ctx.exception), 'collab56121_validation_incomplete')
        vue = self.demande_vue(dem['id'])
        self.ok(self.post('decider', {'demande': dem['id'], 'revision': vue['revision'], 'sha256': dem['sha256']}, self.admin))
        from fake_imap440 import FakeIMAP
        avant = len(FakeIMAP.folders['Drafts'])
        Mailbox(mail).append_draft(message())                                  # texte validé + signature du cabinet : déposé
        self.assertEqual(len(FakeIMAP.folders['Drafts']), avant + 1)
        with self.assertRaises(Stop):                                           # ajout non validé après le texte
            C.controle_depot(mail, message(corps=texte + '\nPost-scriptum non relu.\n'))
        with self.assertRaises(Stop):                                           # pièce jointe non validée
            C.controle_depot(mail, message(piece=self.nc.files[CHEMIN]))
        self.circuit()
        piece = self.demande_document()
        vue = self.demande_vue(piece['id'])
        self.ok(self.post('decider', {'demande': piece['id'], 'revision': vue['revision'], 'sha256': piece['sha256']}, self.admin))
        C.controle_depot(mail, message(piece=self.nc.files[CHEMIN]))          # pièce validée (version exacte) : permise
        reg = C.reglages(self.desk)
        self.ok(self.post('reglages', {'revision': reg['revision'], 'canal_courriel': True, 'canal_espace_client': True, 'canal_signature': True,
                                       'canal_partage': True, 'perimetre_courriel': 'tous'}, self.admin))
        with self.assertRaises(Stop):
            C.controle_depot(mail, message(a='greffe.valbrune@example.test', corps='Texte au greffe, non validé.'))

    def test_a_decider_et_outil_de_l_ia(self):
        from agent import outils56121
        self.circuit()
        dem = self.demande_document()
        d = self.frais()
        try:
            items = C.queue_items(d, '/p', 'cabinet', 'administrateur')
            self.assertEqual([i['object'] for i in items], ['co56121:' + dem['id']])
            self.assertEqual(C.queue_items(d, '/p', COLLAB, 'avocat'), [])          # le demandeur n'a rien à décider
            o = outils56121.outil('charge_de_travail')
            self.assertEqual(o['niveau'], 'lire')
            ctx = outils56121.Contexte(d, 'cabinet', 'administrateur', 'assistant')
            out = o['fonction'](ctx, {})
            self.assertIn('personnes', out)
            self.assertTrue(any(p['nom'] for p in out['personnes']))
        finally:
            d.db.close()


class Moteur(unittest.TestCase):
    """Brouillon préparé par le moteur pour un client, refusé avant toute écriture faute de validation : « à relire », jamais « incertain »."""

    def test_depot_refuse_par_le_controle_passe_a_relire(self):
        import test_agent
        f = test_agent.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        try:
            def refuser(message):
                raise Stop('collab56121_validation_requise')
            f.box.append_draft = refuser
            key = f.engine.process(test_agent.mail())
            self.assertEqual(f.status(key), 'review')
            self.assertEqual(f.box.appended, [])
        finally:
            f.doCleanups()


# ============================================================================================== envois réels branchés
class Pages(Base):
    def test_onglet_equipe_et_page_repartition(self):
        self.circuit()
        self.demande_document()
        page = self.request('/dossier', cookie=self.collab, query='id=DOS-001&vue=equipe')
        self.assertEqual(page['status'], '200 OK')
        for morceau in ('Coédition et verrous', 'Validation avant envoi au client', 'Fil de discussion du dossier', 'Conclusions DURAND n°2',
                        'v56121-collab.js'):
            self.assertIn(morceau, page['body'])
        self.assertIn(self.request('/dossier', cookie=self.assist, query='id=DOS-002&vue=equipe')['status'][:3], ('403', '404'))   # garde commune des dossiers réservés
        rep = self.request('/repartition', cookie=self.admin)
        self.assertEqual(rep['status'], '200 OK')
        self.assertIn('Réglages de la collaboration', rep['body'])
        rep = self.request('/repartition', cookie=self.collab)
        self.assertEqual(rep['status'], '200 OK')
        self.assertNotIn('Réglages de la collaboration', rep['body'])
        self.assertNotIn('Réaffecter des dossiers', rep['body'])
        for fichier in ('/static/v56121-collab.js', '/static/v56121-collab.css'):
            self.assertEqual(self.request(fichier, cookie=self.collab)['status'], '200 OK')


class EnvoisBranches(unittest.TestCase):
    """Espace client et partage avec le client : essais des lots EC et G2 réutilisés (stockage local temporaire, aucune sortie)."""

    def test_publication_espace_client_et_partage_refuses_puis_permis(self):
        import test_v56120_espace_client as ec
        import test_v56109_partage_client as tp

        class Essai(ec.Base, tp.PartageBase):
            def runTest(self):
                pass
        t = Essai()
        t.setUp()
        try:
            from test_v5697_gestion import ADMIN, AVOCAT, MID
            doc, ver, chemin = t.livrable_fichier()
            C.enregistrer_circuit(t.desk, ADMIN, {'type_acte': 'conclusions', 'niveaux': [{'qui': 'associe', 'libelle': 'Associé'}]})
            _nav, _inv, acces = t.client_actif()
            with self.assertRaises(Stop) as ctx:
                t.publier(acces, doc=(doc, ver))
            self.assertEqual(str(ctx.exception), 'collab56121_validation_requise')
            prep, _d, _v = t.partage(ressources=(doc, ver))
            with self.assertRaises(Stop):
                tp.P.confirmer(t.desk, AVOCAT, prep['id'], {'cle': t.cle(), 'version': prep['version']})
            dem = C.demander(t.desk, AVOCAT, {'dossier': MID, 'type_acte': 'conclusions', 'titre': 'Conclusions DURAND', 'nature': 'document', 'chemin': chemin,
                                              'cle': t.cle()})
            row = t.desk.db.execute('SELECT revision FROM collab56121_demandes WHERE id=?', (dem['id'],)).fetchone()
            self.assertEqual(C.decider(t.desk, ADMIN, {'demande': dem['id'], 'revision': row[0], 'sha256': dem['sha256']})['etat'], 'validee')
            out, _doc = t.publier(acces, doc=(doc, ver))
            self.assertTrue(out['id'])
            self.assertTrue(tp.P.confirmer(t.desk, AVOCAT, prep['id'], {'cle': t.cle(), 'version': prep['version']})['id'])
        finally:
            t.doCleanups()


# ============================================================================================== verrou de coédition
class Verrou(Base):
    def ouvrir(self, compte, mode='edit', chemin=CHEMIN, role='avocat'):
        d = self.frais()
        try:
            return office440.open_document(d, {'origin': self.origin, 'prefix': '/agent-courriel'}, chemin, user_name=compte, mode=mode, client=self.nc,
                                           user_id=compte, role=role)
        finally:
            d.db.close()

    def test_verrou_visible_coedition_exclusif_liberation(self):
        office440.save_settings(self.desk, 'https://office.example.test')
        reg = C.reglages(self.desk)
        self.assertTrue(reg['verrou_exclusif'])                                 # 5.6.123 : verrou exclusif par défaut ; coédition réglée ici
        self.ok(self.post('reglages', {'revision': reg['revision'], 'canal_courriel': True, 'verrou_exclusif': False, 'perimetre_courriel': 'clients'},
                          self.admin))
        a = self.ouvrir(COLLAB)
        self.assertTrue(a['editable'])
        self.assertIn('Vous modifiez ce document depuis', a['verrou']['message'])
        b = self.ouvrir(AVOCATE)                                                # coédition : rejoint, message visible
        self.assertTrue(b['editable'])
        self.assertIn('Coédition', b['verrou']['message'])
        v = self.ok(self.get('verrous', self.admin, 'dossier=DOS-001'))['verrous']
        self.assertEqual(len(v), 1)
        self.assertEqual((v[0]['compte'], v[0]['nom_document'], [p['compte'] for p in v[0]['participants']]), (COLLAB, 'Conclusions DURAND.docx', [AVOCATE]))
        self.assertTrue(v[0]['depuis'])
        reg = C.reglages(self.desk)
        self.ok(self.post('reglages', {'revision': reg['revision'], 'canal_courriel': True, 'verrou_exclusif': True, 'perimetre_courriel': 'clients'}, self.admin))
        c = self.ouvrir(ASSIST, role='assistant')                              # verrou exclusif : lecture seule pour les autres
        self.assertFalse(c['editable'])
        self.assertEqual(c['config']['editorConfig']['mode'], 'view')
        self.assertTrue(c['verrou']['lecture_seule'])
        self.refus(self.post('liberer', {'verrou': v[0]['id']}, self.avocate), 'collab56121_verrou_autre', '403')
        self.ok(self.post('liberer', {'verrou': v[0]['id']}, self.collab))
        self.refus(self.post('liberer', {'verrou': v[0]['id']}, self.collab), 'collab56121_verrou_libre', '409')
        self.assertEqual(self.ok(self.get('verrous', self.admin, 'dossier=DOS-001'))['verrous'], [])
        self.assertTrue(self.ouvrir(ASSIST, role='assistant')['editable'])     # verrou libéré : l'assistante le prend
        v = self.ok(self.get('verrous', self.admin, 'dossier=DOS-001'))['verrous']
        self.ok(self.post('liberer', {'verrou': v[0]['id']}, self.admin))       # l'administrateur libère le verrou d'un autre
        d = self.frais()
        try:
            etats = [r[0] for r in d.db.execute('SELECT etat FROM collab56121_verrous ORDER BY depuis')]
            self.assertEqual(sorted(etats), ['libere', 'libere'])            # rien n'est supprimé
            self.ouvrir(COLLAB)
            self.assertTrue(C.fermer_document(d, CHEMIN))                       # rappel « document fermé » du serveur de documents
            self.assertEqual(C.verrous(d, ('cabinet', 'administrateur'), 'DOS-001'), [])
        finally:
            d.db.close()

    def test_verrou_d_un_dossier_reserve_invisible(self):
        office440.save_settings(self.desk, 'https://office.example.test')
        self.ouvrir(COLLAB, chemin=CHEMIN2)
        self.assertEqual(len(self.ok(self.get('verrous', self.admin))['verrous']), 1)
        self.assertEqual(self.ok(self.get('verrous', self.assist))['verrous'], [])
        self.reserve(self.get('verrous', self.assist, 'dossier=DOS-002'))
        vid = self.ok(self.get('verrous', self.collab))['verrous'][0]['id']
        self.refus(self.post('liberer', {'verrou': vid}, self.avocate), 'collab56121_introuvable', '404')


# ============================================================================================== charge et réaffectation
class Charge(Base):
    def semer(self):
        from agent import echeances450, taches5688, time500
        d = self.frais()
        try:
            echeances450.ensure_schema(d)
            n = dates_relatives.maintenant_cabinet().isoformat()
            ech = 'INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)'
            d.db.execute(ech, ('e-1', 'DOS-001', 'conclusions_intime', 'signification', dates_relatives.jour(-20).isoformat(), dates_relatives.jour(3).isoformat(),
                               'confirmee', 'regles', n, n))
            d.db.execute(ech, ('e-2', 'DOS-002', 'pourvoi', 'signification', dates_relatives.jour(-20).isoformat(), dates_relatives.jour(10).isoformat(),
                               'confirmee', 'regles', n, n))
            d.db.commit()
            t1 = taches5688.create(d, {'title': 'Relire les pièces DURAND', 'matter': 'DOS-001', 'due': dates_relatives.jour(-1).isoformat(),
                                       'responsable': COLLAB}, 'cabinet')['id']
            t2 = taches5688.create(d, {'title': 'Bordereau DURAND', 'matter': 'DOS-001', 'due': dates_relatives.jour(5).isoformat(),
                                       'responsable': COLLAB}, 'cabinet')['id']
            t3 = taches5688.create(d, {'title': 'Assignation ZORVAL', 'matter': 'DOS-002', 'due': dates_relatives.jour(2).isoformat(),
                                       'responsable': COLLAB}, 'cabinet')['id']
            time500.add_manual(d, 'DOS-001', dates_relatives.jour(0).isoformat(), 150, 'Rédaction (fictive)', '200', COLLAB)
        finally:
            d.db.close()
        return t1, t2, t3

    def test_charge_alertes_et_reaffectation_journalisee(self):
        t1, t2, t3 = self.semer()
        # attribution des deux dossiers au collaborateur (dossiers sans responsable, en un geste)
        self.refus(self.post('reaffecter', {'vers': COLLAB, 'dossier:DOS-001': True, 'cle': self.cle()}, self.collab), 'collab56121_role', '403')
        out = self.ok(self.post('reaffecter', {'vers': COLLAB, 'dossier:DOS-001': True, 'dossier:DOS-002': True, 'cle': self.cle()}, self.admin))
        self.assertEqual(sorted(out['dossiers']), ['DOS-001', 'DOS-002'])
        reg = C.reglages(self.desk)
        self.ok(self.post('reglages', {'revision': reg['revision'], 'canal_courriel': True, 'perimetre_courriel': 'clients', 'seuil_dossiers': 1,
                                       'seuil_taches': 2, 'seuil_echeances': 5, 'seuil_heures': 1}, self.admin))
        c = self.ok(self.get('charge', self.admin))
        x = next(p for p in c['personnes'] if p['compte'] == COLLAB)
        self.assertEqual((len(x['dossiers']), x['taches'], x['taches_retard'], x['echeances_7j'], x['echeances_14j'], x['minutes']), (2, 3, 1, 1, 2, 150))
        self.assertEqual(sorted(a['cle'] for a in x['alertes']), ['dossiers', 'heures', 'retard', 'taches'])
        # la seconde avocate ne voit ni le dossier réservé ni les heures des autres (droit « facturation » retiré)
        membres5650.set_rights(self.f.c['state_dir'], 'cabinet', AVOCATE, 'avocat', {'facturation': False})
        vue = self.ok(self.get('charge', self.avocate))
        x2 = next(p for p in vue['personnes'] if p['compte'] == COLLAB)
        self.assertEqual((len(x2['dossiers']), x2['taches'], x2['minutes']), (1, 2, None))
        self.assertNotIn('DOS-002', json.dumps(vue))
        # réaffectation vers une personne sans accès au dossier réservé : tout ou rien
        self.refus(self.post('reaffecter', {'de': COLLAB, 'vers': AVOCATE, 'dossier:DOS-001': True, 'dossier:DOS-002': True, 'cle': self.cle()}, self.admin),
                   'collab56121_destinataire_sans_acces', '409')
        self.assertEqual(C.responsables(self.frais(), {'DOS-001'}), {'DOS-001': COLLAB})
        self.refus(self.post('reaffecter', {'de': COLLAB, 'vers': AVOCATE, 'dossier:DOS-001': True, 'cle': self.cle()}, self.avocate), 'collab56121_role', '403')
        out = self.ok(self.post('reaffecter', {'de': COLLAB, 'vers': AVOCATE, 'dossier:DOS-001': True, 'avec_taches': True, 'cle': self.cle()}, self.admin))
        self.assertEqual((out['dossiers'], sorted(out['taches'])), (['DOS-001'], sorted([t1, t2])))
        self.assertIn('réaffecté', out['message'])
        d = self.frais()
        try:
            from agent import taches5688
            resp = {t['id']: t['responsable'] for t in taches5688.open_tasks(d)}
            self.assertEqual((resp[t1], resp[t2], resp[t3]), (AVOCATE, AVOCATE, COLLAB))   # la tâche du dossier réservé reste à sa place
            journal = [(r['action'], r['objet']) for r in C.journal_reaffectations(d, ('cabinet', 'administrateur'))]
            self.assertIn(('reaffectation_dossier', 'DOS-001'), journal)
            self.assertIn(('reaffectation_tache', t1), journal)
            self.assertEqual(len([j for j in journal if j[1] == 'DOS-001']), 2)       # attribution initiale, puis réaffectation
        finally:
            d.db.close()
        # un associé désigné (rôle avocat) peut réaffecter
        reg = C.reglages(self.desk)
        self.ok(self.post('reglages', {'revision': reg['revision'], 'canal_courriel': True, 'perimetre_courriel': 'clients', 'associe:' + AVOCATE: True},
                          self.admin))
        self.ok(self.post('reaffecter', {'de': AVOCATE, 'vers': COLLAB, 'dossier:DOS-001': True, 'avec_taches': False, 'cle': self.cle()}, self.avocate))

    def test_dossier_reserve_invisible_partout(self):
        self.circuit()
        dem = self.demande_document(chemin=CHEMIN2, mid='DOS-002')
        self.ok(self.post('ecrire', {'dossier': 'DOS-002', 'texte': 'Note interne ZORVAL', 'cle': self.cle()}, self.collab))
        for cookie in (self.assist, self.avocate):
            self.reserve(self.get('fil', cookie, 'dossier=DOS-002'))
            self.reserve(self.get('demandes', cookie, 'dossier=DOS-002'))
            self.assertEqual(self.ok(self.get('demandes', cookie))['demandes'], [])
            self.reserve(self.post('ecrire', {'dossier': 'DOS-002', 'texte': 'x', 'cle': self.cle()}, cookie))
            st, o = self.post('decider', {'demande': dem['id'], 'revision': 1, 'sha256': dem['sha256']}, cookie)
            self.assertIn((st[:3], o['error']), (('404', 'collab56121_introuvable'), ('403', 'role_insuffisant')))   # avocate : neutre ; assistante : rôle
            self.assertNotIn('ZORVAL', json.dumps(self.ok(self.get('charge', cookie))))
        d = self.frais()
        try:
            self.assertEqual(C.queue_items(d, '/p', AVOCATE, 'avocat'), [])
            self.assertEqual(len(C.queue_items(d, '/p', 'cabinet', 'administrateur')), 1)
        finally:
            d.db.close()

    def test_confrere_designe_n_a_pas_acces(self):
        membres5650.set_confrere(self.f.c['state_dir'], AVOCATE, True)
        st, out = self.get('charge', self.avocate)                              # même réponse qu'une route inexistante (aucune existence divulguée)
        self.assertTrue(st.startswith('400') and out.get('error') == 'route_inconnue', (st, out))
        r = self.api(C.PREFIXE + 'ecrire', {'dossier': 'DOS-001', 'texte': 'x', 'cle': self.cle()}, self.avocate)
        self.assertTrue(r['status'].startswith('400'), r['status'])
        self.assertEqual(self.request('/repartition', cookie=self.avocate)['status'][:3], '404')


if __name__ == '__main__':
    unittest.main()

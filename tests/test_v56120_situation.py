"""5.6.120 (lot AB) : « Situation du cabinet » / « Situation du dossier » — quatre rubriques, synthèse sourcée, relais, transmission,
délégation limitée et révocable à un confrère désigné, interventions consignées, compte rendu, export déclaré.

Application réelle (WSGI, comptes de la version serveur, session par cookie), données fictives (DURAND, MARTIN, KERVILAC, ZORVAL,
example.test). Aucun réseau : toute résolution de nom hors de 127.0.0.1 / localhost / ::1 lève une erreur ; aucun modèle appelé (modèle
remplacé par un faux qui échoue s'il est sollicité sans y être invité).
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import socket
import sqlite3
import unittest
from unittest.mock import patch
import zipfile

import test_v5648 as fixtures
from agent import acces5697, membres5650, situation56120 as ab, situation_web56120 as web
from agent.common import Stop, private_json

MAINTENANT = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)   # mercredi 9 décembre 2026, 10 h à Paris
CONFRERE = 'confrere.kervilac@example.test'
TITULAIRE = 'avocate@example.test'
_resolution = socket.getaddrinfo


def _local_seulement(hote, *args, **kw):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite dans les essais : %s' % hote)
    return _resolution(hote, *args, **kw)


def affaire(i, client, adverse):
    return {'id': 'DOS-%03d' % i, 'client_name': client, 'path': '/Dossiers/%s c. %s' % (client, adverse), 'references': ['DOS-%03d' % i], 'aliases': [],
            'correspondents': [{'email': client.lower() + '@example.test', 'role': 'client', 'name': client},
                               {'email': 'confrere.adverse@example.test', 'role': 'confrere_adverse', 'name': 'Me ZORVAL'}]}


class Base(fixtures.Base):
    add = fixtures.CabinetAccounts.add
    first_login = fixtures.CabinetAccounts.first_login

    def setUp(self):
        super().setUp()
        for cible, valeur in (('socket.getaddrinfo', _local_seulement), ('agent.situation56120.maintenant', lambda: MAINTENANT)):
            p = patch(cible, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(membres5650.clear)
        self.addCleanup(self.desk.db.close)
        private_json(self.f.matter_file, [affaire(1, 'DURAND', 'MARTIN'), affaire(2, 'MARTIN', 'KERVILAC'), affaire(3, 'ZORVAL', 'KERVILAC')])
        ab.ensure_schema(self.desk)
        self.admin = self.admin_cookie()

    # -------------------------------------------------------------------------------------------- semis
    def semer(self):
        from agent import echeances450, modele5651, memoire5651, livrables5689, gestion5697, taches5688
        d = self.desk
        echeances450.ensure_schema(d)
        modele5651.ensure_schema(d)
        d.db.executescript(memoire5651.SCHEMA)
        d.db.executescript(livrables5689.SCHEMA)
        gestion5697.schema(d)
        taches5688.schema(d)
        n = '2026-12-01T08:00:00+00:00'
        ech = "INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)"
        d.db.execute(ech, ('e-conf', 'DOS-001', 'conclusions_intime', 'signification', '2026-11-01', '2026-12-12', 'confirmee', 'regles', n, n))
        d.db.execute(ech, ('e-prop', 'DOS-001', 'appel_jugement_contentieux', 'signification', '2026-11-20', '2026-12-14', 'a_confirmer', 'ia', n, n))
        d.db.execute(ech, ('e-loin', 'DOS-002', 'pourvoi_cassation', 'signification', '2026-10-01', '2027-03-01', 'confirmee', 'regles', n, n))
        d.db.execute('INSERT INTO tasks(id,matter,title,due,status,created) VALUES(?,?,?,?,?,?)', ('t-1', 'DOS-001', 'Relire les pièces adverses DURAND', '2026-12-08', 'open', n))
        d.db.execute('INSERT INTO tasks(id,matter,title,due,status,created) VALUES(?,?,?,?,?,?)', ('t-2', 'DOS-003', 'Préparer le bordereau ZORVAL', '2026-12-16', 'open', n))
        try:
            d.db.execute('INSERT INTO commitments_v568 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('c-1', 'ev-1', 'cabinet', 'DOS-002', 'cabinet', 'martin@example.test',
                         'Envoyer le projet d’accord à MARTIN', 'je vous adresse le projet vendredi', '{}', '2026-12-11', '', 'detected', '', n))
        except sqlite3.OperationalError:
            pass
        d.db.execute("INSERT INTO prepared_items5689(id,document_id,version_id,matter_id,kind,title,path,sha256,source_service,source_object_id,source_version,owner,"
                     "production_state,review_state,created,updated) VALUES('li-1','doc-1','v1','DOS-001','conclusions','Conclusions DURAND (projet)','/Dossiers/DURAND c. MARTIN/PROJETS/conclusions.docx',"
                     "'', 'essai','obj-1','1','cabinet','verified','to_review',?,?)", (n, n))
        d.db.execute("INSERT INTO d51_cabinet_decisions(id,matter,kind,subject,text,author,created,updated) VALUES('dc-1','DOS-001','choix','appel','Ne pas former d’appel incident','cabinet',?,?)", (n, n))
        d.db.execute("INSERT INTO d51_parties(id,matter,kind,display_name,core,client,origin,created,updated) VALUES('p-1','DOS-001','personne','DURAND','durand',1,'essai',?,?)", (n, n))
        d.db.execute("INSERT INTO d51_parties(id,matter,kind,display_name,core,client,counsel,origin,created,updated) VALUES('p-2','DOS-001','personne','MARTIN','martin',0,'Me ZORVAL','essai',?,?)", (n, n))
        d.db.execute("INSERT INTO d51_procedures(id,matter,juridiction,rg,stade,origin,review,created,updated) VALUES('pr-1','DOS-001','Tribunal judiciaire de Valbrune','24/01234','mise en état','essai','valide',?,?)", (n, n))
        d.db.execute("INSERT INTO d51_gaps(id,matter,expected,created,updated) VALUES('g-1','DOS-001','Date de signification du jugement',?,?)", (n, n))
        doc = "INSERT INTO d51_documents(matter,path,name,nature,doc_date,updated) VALUES(?,?,?,?,?,?)"
        d.db.execute(doc, ('DOS-001', '/Dossiers/DURAND c. MARTIN/Conclusions n2.pdf', 'Conclusions n2.pdf', 'conclusions', '2026-11-15', n))
        d.db.execute(doc, ('DOS-001', '/Dossiers/DURAND c. MARTIN/Jugement.pdf', 'Jugement.pdf', 'jugement', '2026-10-02', n))
        d.db.execute(doc, ('DOS-001', '/Dossiers/DURAND c. MARTIN/RPVA accuse.pdf', 'RPVA accuse.pdf', 'rpva', '2026-11-16', n))
        d.db.commit()

    def compte_confrere(self, operations=None, role='avocat'):
        cookie = self.first_login(CONFRERE, self.add(self.admin, CONFRERE, role))
        r = self.api('m56120/situation/confrere/designer', {'compte': CONFRERE, 'operations': operations or ['consulter', 'preparer'],
                                                          'ordre_professionnel': 'Barreau du Québec, membre no 123456-7'}, self.admin)
        self.assertTrue(r['status'].startswith('200'), r['body'])
        return cookie

    def get(self, route, cookie, query=''):
        r = self.request('/api440/m56120/situation/' + route, cookie=cookie, query=query)
        return r['status'], (json.loads(r['body']) if r['body'].startswith('{') else r['body'])

    def post(self, route, corps, cookie):
        r = self.api('m56120/situation/' + route, corps, cookie)
        return r['status'], json.loads(r['body'].decode() if isinstance(r['body'], bytes) else r['body'])

    def relais_admin(self, debut='2026-12-09', fin='2026-12-17', dossiers=('DOS-001',), operations=('consulter',), cle='cle-relais-0001'):
        st, out = self.post('preparer', {'nature': 'relais', 'debut': debut, 'fin': fin, 'marge': 3, 'cle': cle}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        rel = out['absence']
        st, out = self.post('dossiers', {'absence': rel['id'], 'revision': rel['revision'], 'dossiers': list(dossiers)}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        st, out = self.post('deleguer', {'absence': rel['id'], 'confrere': CONFRERE, 'dossiers': list(dossiers), 'operations': list(operations),
                                         'cle': cle + '-d'}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        return out['absence']


class Situation(Base):
    def test_quatre_rubriques_sourcees_ia_en_pause_et_a_verifier_jamais_confirme(self):
        self.semer()
        self.desk.setting('missions567:pause', True)                     # IA en pause : tout reste disponible
        with patch('agent.model.Model.complete', side_effect=AssertionError('modèle appelé')):
            s = ab.situation(self.desk, ('cabinet', 'administrateur'))
        rub = {r['cle']: r for r in s['rubriques']}
        self.assertEqual([r['titre'] for r in s['rubriques']], ['Dossiers nécessitant une intervention', 'Prochaines échéances',
                                                                'Engagements envers les clients', 'Travaux prêts'])
        ech = {x['source']['id']: x for x in rub['echeances']['elements']}
        self.assertEqual(ech['e-conf']['statut'], 'confirmee')
        self.assertEqual(ech['e-prop']['statut'], 'a_verifier')           # date proposée : jamais présentée comme confirmée
        self.assertNotIn('e-loin', ech)                                    # hors horizon
        self.assertTrue(all(x['source']['lien'].startswith('/') for x in rub['echeances']['elements']))
        if rub['engagements']['elements']:
            self.assertEqual(rub['engagements']['elements'][0]['statut'], 'a_verifier')
        self.assertEqual([x['source']['id'] for x in rub['travaux']['elements']], ['li-1'])
        dos = {d['id']: d for d in rub['intervention']['elements']}
        self.assertIn('DOS-001', dos)
        self.assertIn('date ou engagement à vérifier', dos['DOS-001']['motifs'])
        self.assertTrue(s['sans_ia'])
        # même chose limitée à l'affaire
        s1 = ab.situation(self.desk, ('cabinet', 'administrateur'), 'DOS-003')
        self.assertTrue(all(x['dossier'] == 'DOS-003' for r in s1['rubriques'] if r['cle'] != 'intervention' for x in r['elements']))
        with self.assertRaises(Stop):
            ab.situation(self.desk, ('cabinet', 'administrateur'), horizon=0)

    def test_affaires_de_la_periode_avec_marge_relances_envois_et_agenda(self):
        from agent import agenda5634, relance56115, envoi56106
        self.semer()
        agenda5634.schema(self.desk)
        self.desk.db.executescript(relance56115.SCHEMA + envoi56106.SCHEMA)
        n = '2026-12-01T08:00:00+00:00'
        ev = "INSERT INTO agenda5634(id,uid,kind,title,starts,ends,matter,created,updated) VALUES(?,?,?,?,?,?,?,?,?)"
        self.desk.db.execute(ev, ('ev-1', 'u1', 'audience', 'Audience de mise en état DURAND', '2026-12-15T09:00:00+00:00', '2026-12-15T10:00:00+00:00', 'DOS-001', n, n))
        self.desk.db.execute(ev, ('ev-2', 'u2', 'rendez_vous', 'Rendez-vous ZORVAL (après la marge)', '2026-12-28T09:00:00+00:00', '2026-12-28T10:00:00+00:00', 'DOS-003', n, n))
        t = datetime(2026, 12, 18, 8, tzinfo=timezone.utc).timestamp()
        self.desk.db.execute("INSERT INTO relance56115(id,owner,dossier,uid,uidvalidity,message_id,objet,echeance,etat,cree,maj) VALUES('r-1','cabinet','DOS-002','1','1','<m@example.test>','Projet MARTIN',?,'programmee',0,0)", (t,))
        self.desk.db.execute("INSERT INTO envoi_file56106(id,owner,uid,validity,fingerprint,matter,genre,prevu,depart,apercu,etat,cree,maj) VALUES('s-1','cabinet','2','1','f','DOS-003','courriel',?,?,?,'en_attente',0,0)",
                             (t, t, json.dumps({'objet': 'Bordereau ZORVAL'})))
        self.desk.db.commit()
        a = ab.affaires(self.desk, ('cabinet', 'administrateur'), '2026-12-10', '2026-12-17', 3)
        types = {(x['type'], x['source']['id']) for x in a['items']}
        self.assertIn(('audience', 'ev-1'), types)
        self.assertIn(('relance', 'r-1'), types)                           # le 18 : dans la marge de 3 jours
        self.assertIn(('envoi_differe', 's-1'), types)
        self.assertNotIn(('rendez_vous', 'ev-2'), types)                   # après la marge
        self.assertTrue(all(v == 'lu' for v in a['sources'].values()), a['sources'])
        with self.assertRaises(Stop) as ex:
            ab.affaires(self.desk, ('cabinet', 'administrateur'), '2026-12-17', '2026-12-aa')
        self.assertEqual(str(ex.exception), 'periode_invalide')

    def test_synthese_construite_par_le_code_chaque_ligne_a_sa_source(self):
        self.semer()
        with patch('agent.model.Model.complete', side_effect=AssertionError('modèle appelé')):
            f = ab.fiche(self.desk, ('cabinet', 'administrateur'), 'DOS-001')
        sections = {s['cle']: s for s in f['sections']}
        for cle in ('situation', 'role', 'decisions', 'prochaine', 'contacts', 'incertains'):
            self.assertIn(cle, sections)
        for s in f['sections']:
            for l in s['lignes']:
                self.assertTrue(l['source']['type'] and l['source']['libelle'], l)
        textes = json.dumps(f, ensure_ascii=False)
        for attendu in ('Le cabinet assiste DURAND', 'Ne pas former d’appel incident', 'Conseil de MARTIN : Me ZORVAL', 'Tribunal judiciaire de Valbrune',
                        'Date de signification du jugement', 'Relire les pièces adverses DURAND'):
            self.assertIn(attendu, textes)
        incertains = [l for l in sections['incertains']['lignes'] if 'appel jugement contentieux' in l['texte']]
        self.assertTrue(incertains and incertains[0]['statut'] == 'a_verifier')
        self.assertIsNone(f['resume_ia'])
        with self.assertRaises(Stop):
            ab.fiche(self.desk, ('cabinet', 'administrateur'), '../DOS-001')

    def test_documents_ordonnes_et_dossier_de_reprise_zip_avec_empreintes(self):
        import hashlib
        self.semer()
        docs = ab.documents(self.desk, ('cabinet', 'administrateur'), 'DOS-001')['documents']
        cats = [d['categorie'] for d in docs]
        self.assertEqual(cats, sorted(cats, key=[c for c, _ in ab.CATEGORIES_DOCUMENTS].index))
        self.assertIn('Version la plus récente du dossier : remise non attestée.', [d['note'] for d in docs])
        contenus = {'/Dossiers/DURAND c. MARTIN/Conclusions n2.pdf': b'%PDF conclusions fictives', '/Dossiers/DURAND c. MARTIN/Jugement.pdf': b'%PDF jugement fictif'}

        def lecteur(chemin, limite):
            if chemin not in contenus:
                raise Stop('http_404')
            return contenus[chemin]
        z = ab.dossier_zip(self.desk, ('cabinet', 'administrateur'), 'DOS-001', lecteur=lecteur)
        archive = zipfile.ZipFile(io.BytesIO(z['octets']))
        noms = archive.namelist()
        for attendu in ('sommaire.txt', 'sommaire.html', 'SHA256SUMS', 'fiche-de-reprise.json'):
            self.assertIn(attendu, noms)
        sommes = archive.read('SHA256SUMS').decode().split('\n')
        for ligne in filter(None, sommes):
            sha, nom = ligne.split('  ', 1)
            self.assertEqual(hashlib.sha256(archive.read(nom)).hexdigest(), sha)
        sommaire = archive.read('sommaire.txt').decode()
        self.assertIn('non inclus', sommaire)                               # un document illisible est dit tel
        self.assertIn('sans IA', sommaire)
        self.assertEqual(z['inclus'], 2)


class Delegation(Base):
    def test_confrere_designe_ne_voit_rien_puis_seulement_le_dossier_delegue(self):
        self.semer()
        cookie = self.compte_confrere()
        self.assertEqual(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'], '404 Not Found')   # désigné, aucune délégation : comme inexistant
        st, out = self.get('etat', cookie)
        self.assertTrue(st.startswith('200'), out)
        self.assertTrue(out['confrere'] and not out['dossiers'])
        self.relais_admin()
        page = self.request('/dossier', query='id=DOS-001', cookie=cookie)
        self.assertTrue(page['status'].startswith('200'), page['status'])
        self.assertIn('Situation du dossier', page['body'])
        self.assertEqual(self.request('/dossier', query='id=DOS-002', cookie=cookie)['status'], '404 Not Found')
        self.assertEqual(self.request('/courriels', cookie=cookie)['status'], '404 Not Found')       # messagerie générale fermée (comme inexistante)
        self.assertEqual(self.request('/parametres', cookie=cookie)['status'], '404 Not Found')
        st, out = self.get('fiche', cookie, 'dossier=DOS-001')
        self.assertTrue(st.startswith('200'), out)
        st, out = self.get('fiche', cookie, 'dossier=DOS-002')
        self.assertEqual((st[:3], out.get('error')), ('400', 'route_inconnue'))   # dossier non délégué : comme une route inexistante
        st, out = self.post('preparer', {'nature': 'relais', 'debut': '2026-12-10', 'fin': '2026-12-11', 'cle': 'cle-confrere-01'}, cookie)
        self.assertEqual((st[:3], out['error']), ('400', 'route_inconnue'))   # un confrère n'organise pas de relais : route absente de sa liste
        accueil = self.request('/aujourdhui', cookie=cookie)
        self.assertIn('Dossiers qui vous sont confiés', accueil['body'])
        self.assertNotIn('DOS-002', accueil['body'])
        # journal : la consultation du dossier est consignée, avec la délégation
        rows = self.desk.db.execute("SELECT action,dossier,delegation FROM situation56120_journal WHERE compte=? AND action='consultation'", (CONFRERE,)).fetchall()
        self.assertTrue(any(r[1] == 'DOS-001' and r[2] for r in rows), rows)
        # un fichier hors des dossiers délégués est refusé
        hors = self.request('/documents/edit', query='path=/Dossiers/ZORVAL c. KERVILAC/secret.docx&matter=DOS-001', cookie=cookie)
        self.assertEqual(hors['status'], '404 Not Found')

    def test_revocation_immediate_et_expiration_a_la_date_prevue(self):
        cookie = self.compte_confrere()
        rel = self.relais_admin()
        self.assertTrue(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'].startswith('200'))
        deleg = rel['delegations'][0]
        st, out = self.post('revoquer', {'delegation': deleg['id']}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        self.assertEqual(out['delegation']['etat'], 'revoquee')
        self.assertEqual(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'], '404 Not Found')   # plus aucun accès
        st, out = self.post('revoquer', {'delegation': deleg['id']}, self.admin)
        self.assertTrue(st.startswith('409'), out)
        # nouvelle délégation, puis la date passe la fin : expirée sans aucune écriture préalable
        rel2 = self.relais_admin(cle='cle-relais-0002')
        self.assertTrue(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'].startswith('200'))
        with patch('agent.situation56120.maintenant', lambda: datetime(2026, 12, 21, 9, tzinfo=timezone.utc)):
            self.assertEqual(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'], '404 Not Found')
            ab.expirer(self.desk)
            etat = self.desk.db.execute('SELECT etat FROM situation56120_delegations WHERE absence=?', (rel2['id'],)).fetchone()[0]
            self.assertEqual(etat, 'expiree')

    def test_droits_jamais_plus_larges_que_le_delegant_ni_que_les_operations(self):
        avocate = self.first_login(TITULAIRE, self.add(self.admin))
        self.compte_confrere(['consulter', 'preparer', 'deposer'])
        membres5650.set_rights(self.f.c['state_dir'], 'cabinet', TITULAIRE, 'avocat', {'deposer': False})
        st, out = self.post('preparer', {'nature': 'relais', 'debut': '2026-12-09', 'fin': '2026-12-17', 'cle': 'cle-avocate-0001'}, avocate)
        self.assertTrue(st.startswith('200'), out)
        rel = out['absence']
        self.post('dossiers', {'absence': rel['id'], 'revision': rel['revision'], 'dossiers': ['DOS-001']}, avocate)
        st, out = self.post('deleguer', {'absence': rel['id'], 'confrere': CONFRERE, 'dossiers': ['DOS-001'], 'operations': ['consulter', 'deposer'],
                                         'cle': 'cle-avocate-0002'}, avocate)
        self.assertTrue(st.startswith('400'), out)
        self.assertEqual(out['error'], 'operation_hors_droits')
        st, out = self.post('deleguer', {'absence': rel['id'], 'confrere': CONFRERE, 'dossiers': ['DOS-001'], 'operations': ['consulter', 'preparer'],
                                         'cle': 'cle-avocate-0003'}, avocate)
        self.assertTrue(st.startswith('200'), out)
        droits = membres5650.effective_rights(self.f.c['state_dir'], CONFRERE, 'avocat')
        self.assertTrue(droits['agenda'])
        for interdit in ('envoyer', 'deposer', 'valider', 'facturation', 'reglages', 'exporter', 'supprimer', 'gerer_comptes', 'voir_honoraires'):
            self.assertFalse(droits[interdit], interdit)
        # le titulaire perd l'accès au dossier (réservation) : le confrère aussi
        membres5650.set_reserve(self.f.c['state_dir'], 'DOS-001', ['autre@example.test'])
        self.assertIn('DOS-001', membres5650.hidden_for(self.f.c['state_dir'], CONFRERE, 'avocat'))
        # dossier hors du relais et confrère non désigné
        st, out = self.post('deleguer', {'absence': rel['id'], 'confrere': 'inconnu@example.test', 'dossiers': ['DOS-002'], 'cle': 'cle-avocate-0004'}, avocate)
        self.assertEqual(out['error'], 'confrere_non_designe')

    def test_ecriture_refusee_sans_preparer_et_consignee_avec(self):
        cookie = self.compte_confrere(['consulter', 'preparer'])
        self.relais_admin(operations=('consulter',))
        self.assertFalse(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'POST', '/api440/m567/mission/create'))
        self.assertTrue(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'GET', '/api440/m56120/situation/fiche'))
        self.assertFalse(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'GET', '/api440/m5651/x'))   # hors liste d'autorisation
        self.assertFalse(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'GET', '/api440/m5625/boite/liste'))
        self.relais_admin(operations=('consulter', 'preparer'), cle='cle-relais-0003')
        self.assertTrue(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'POST', '/api440/m5634/agenda/creer'))
        self.assertFalse(membres5650.allowed(self.f.c['state_dir'], CONFRERE, 'avocat', 'POST', '/api440/send/confirm'))
        avant = self.desk.db.execute("SELECT COUNT(*) FROM situation56120_journal WHERE action='intervention'").fetchone()[0]
        self.api('m5651/lacune', {'matter': 'DOS-001', 'id': 'absent', 'reponse': 'x'}, cookie)
        apres = self.desk.db.execute("SELECT COUNT(*) FROM situation56120_journal WHERE action='intervention'").fetchone()[0]
        self.assertEqual(apres, avant + 1)

    def test_compte_rendu_verification_et_cloture_reprennent_les_droits(self):
        cookie = self.compte_confrere()
        rel = self.relais_admin(operations=('consulter', 'preparer'))
        self.api('m5651/lacune', {'matter': 'DOS-001', 'id': 'absent', 'reponse': 'x'}, cookie)
        st, cr = self.get('compte_rendu', self.admin, 'absence=' + rel['id'])
        self.assertTrue(st.startswith('200'), cr)
        self.assertEqual(len(cr['interventions']), 1)
        self.assertEqual(cr['a_verifier'], 1)
        self.assertEqual([d['id'] for d in cr['dossiers_suivis']], ['DOS-001'])
        self.assertEqual(cr['dossiers_suivis'][0]['interventions'], 1)
        acces = cr['acces_accordes'][0]
        self.assertEqual((acces['confrere'], acces['ordre_professionnel']), (CONFRERE, 'Barreau du Québec, membre no 123456-7'))   # ordre étranger, format libre
        with patch('agent.office440.dav_client', lambda desk: type('L', (), {'read_archive': staticmethod(lambda c, l: b'%PDF fictif')})()):
            z = self.request('/api440/m56120/situation/export', query='dossier=DOS-001&absence=' + rel['id'], cookie=self.admin)
        self.assertTrue(z['status'].startswith('200'), z['status'])
        st, cr = self.get('compte_rendu', self.admin, 'absence=' + rel['id'])
        self.assertEqual(len(cr['documents_transmis']), 1)                   # dossier de reprise exporté : documenté au compte rendu
        relire = self.request('/a-relire', cookie=self.admin)
        self.assertIn('Transmissions à vérifier : 1 intervention(s) du confrère.', relire['body'])
        st, out = self.post('verifier', {'absence': rel['id'], 'ids': [cr['interventions'][0]['id']]}, self.admin)
        self.assertEqual(out['verifies'], 1)
        st, out = self.post('clore', {'absence': rel['id']}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        self.assertEqual(out['absence']['etat'], 'terminee')
        self.assertEqual(out['absence']['delegations'][0]['etat'], 'terminee')
        self.assertEqual(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'], '404 Not Found')
        actions = [x['action'] for x in self.get('journal', self.admin, 'absence=' + rel['id'])[1]['journal']]
        for attendu in ('absence_preparee', 'delegation_creee', 'intervention', 'delegation_terminee', 'absence_close'):
            self.assertIn(attendu, actions)
        st, out = self.post('dossiers', {'absence': rel['id'], 'revision': out['absence']['revision'], 'dossiers': ['DOS-001']}, self.admin)
        self.assertTrue(st.startswith('409'), out)                           # clos : rien ne se rouvre

    def test_transmission_limitee_ou_definitive(self):
        self.compte_confrere()
        corps = {'nature': 'transmission', 'mode': 'limitee', 'dossier': 'DOS-003', 'debut': '2026-12-10', 'fin': '2027-06-30', 'marge': 0, 'cle': 'cle-trans-0001'}
        st, out = self.post('preparer', corps, self.admin)
        self.assertEqual(out['error'], 'periode_invalide')                  # limitée : 92 jours au plus
        st, out = self.post('preparer', dict(corps, mode='definitive', cle='cle-trans-0002'), self.admin)
        self.assertTrue(st.startswith('200'), out)
        self.assertEqual([d['id'] for d in out['absence']['dossiers']], ['DOS-003'])
        self.assertEqual(out['absence']['nature'], 'transmission')
        st, out = self.post('preparer', dict(corps, mode='definitive', cle='cle-trans-0002', fin='2027-06-29'), self.admin)
        self.assertTrue(st.startswith('409'), out)                          # même clé, autre contenu
        st, out = self.post('preparer', dict(corps, mode='autre', cle='cle-trans-0003'), self.admin)
        self.assertEqual(out['error'], 'mode_invalide')

    def test_resume_ia_facultatif_marque_et_refuse_en_pause(self):
        self.semer()
        st, out = self.post('preparer', {'nature': 'relais', 'debut': '2026-12-10', 'fin': '2026-12-17', 'cle': 'cle-resume-0001'}, self.admin)
        rel = out['absence']
        self.assertIn('DOS-001', [d['id'] for d in rel['dossiers']])        # dossier ayant une affaire : proposé coché
        self.desk.setting('missions567:pause', True)
        st, out = self.post('resume', {'absence': rel['id'], 'dossier': 'DOS-001'}, self.admin)
        self.assertTrue(st.startswith('503'), out)
        self.assertEqual(out['error'], 'ia_en_pause')
        self.desk.setting('missions567:pause', False)
        f = ab.resumer(self.desk, ('cabinet', 'administrateur'), {'absence': rel['id'], 'dossier': 'DOS-001'},
                       modele=lambda messages: ('Dossier DURAND : échéance à vérifier.', 'faux-modele-local'))
        self.assertEqual(f['resume_ia']['texte'], 'Dossier DURAND : échéance à vérifier.')
        self.assertIn('IA', f['resume_ia']['mention'])
        sans = ab.fiche(self.desk, ('cabinet', 'administrateur'), 'DOS-001')
        self.assertEqual([s['lignes'] for s in sans['sections'] if s['cle'] != 'periode'],
                         [s['lignes'] for s in f['sections'] if s['cle'] != 'periode'])   # le résumé n'ajoute aucune ligne à la fiche


class Ecrans(Base):
    def test_ecrans_sans_ancien_titre_et_parametres(self):
        self.semer()
        accueil = self.request('/aujourdhui', cookie=self.admin)['body']
        for attendu in ('Situation du cabinet', 'Dossiers en cours, priorités et organisation du suivi', 'Vue détaillée', 'Préparer une synthèse',
                        'Organiser un relais', 'Transmettre un dossier à un confrère', 'Consulter les interventions réalisées', 'v56120-situation.js'):
            self.assertIn(attendu, accueil)
        dossier = self.request('/dossier', query='id=DOS-001', cookie=self.admin)['body']
        self.assertIn('Situation du dossier', dossier)
        self.assertIn('data-dossier="DOS-001"', dossier)
        self.add(self.admin, CONFRERE)
        reglages = self.request('/parametres/droits', cookie=self.admin)['body']
        self.assertIn('Confrères désignés et règles de délégation', reglages)
        for page in (accueil, dossier, reglages):
            self.assertNotIn('Préparer mon absence', page)
            self.assertNotIn('Passer la main', page)
        for statique in ('/static/v56120-situation.js', '/static/v56120-situation.css'):
            r = self.request(statique, cookie=self.admin)
            self.assertEqual(r['status'], '200 OK', statique)
        css = self.request('/static/v56120-situation.css', cookie=self.admin)['body']
        self.assertIn('prefers-color-scheme: dark', css)
        self.assertIn('max-width: 600px', css)

    def test_assistant_lit_mais_n_organise_rien(self):
        cookie = self.first_login('assistant.fictif', self.add(self.admin, 'assistant.fictif', 'assistant'))
        st, out = self.get('etat', cookie)
        self.assertTrue(st.startswith('200'), out)
        self.assertFalse(out['titulaire_possible'])
        st, out = self.post('preparer', {'nature': 'relais', 'debut': '2026-12-10', 'fin': '2026-12-17', 'cle': 'cle-assist-0001'}, cookie)
        self.assertTrue(st.startswith('403'), out)


class Registre(Base):
    def test_restauration_vide_garde_les_confreres_et_message_sans_dossier_masque(self):
        self.compte_confrere()
        etat = self.f.c['state_dir']
        self.assertTrue(membres5650.is_confrere(etat, CONFRERE))
        membres5650.restore(etat, 'vide')
        self.assertTrue(membres5650.is_confrere(etat, CONFRERE))
        caches = membres5650.hidden_for(etat, CONFRERE, 'avocat')
        self.assertIn('', caches)
        self.assertFalse(acces5697.visible(set(), caches))                  # message non classé : invisible pour le confrère
        self.assertTrue(acces5697.visible(set(), frozenset({'DOS-002'})))    # comportement inchangé pour les autres comptes
        st, out = self.post('confrere/retirer', {'compte': CONFRERE}, self.admin)
        self.assertTrue(st.startswith('200'), out)
        self.assertFalse(membres5650.is_confrere(etat, CONFRERE))

    def test_registre_illisible_refuse_tout_au_confrere(self):
        self.compte_confrere()
        self.desk.db.execute("UPDATE situation56120_meta SET valeur=? WHERE cle='registre'", (json.dumps({'matters_file': str(Path(self.f.c['state_dir']) / 'absent.json')}),))
        self.desk.db.commit()
        with self.assertRaises(Stop):
            membres5650.hidden_for(self.f.c['state_dir'], CONFRERE, 'avocat')

    def test_tables_declarees_a_l_export(self):
        from agent import export5688
        tables = {t[2] for t in export5688.tables_exportees()}
        for t in ('situation56120_relais', 'situation56120_dossiers', 'situation56120_delegations', 'situation56120_journal', 'situation56120_confreres'):
            self.assertIn(t, tables)
        self.assertIn(('situation56120_meta',), [(t,) for t, _ in ab.EXPORT_EXCLUES])

    def test_messages_lisibles_et_routes(self):
        for code in ab.STATUTS_HTTP:
            self.assertNotEqual(ab.message(code), code)
        self.assertTrue(web.allowed('assistant', 'GET', 'm56120/situation/etat'))
        self.assertFalse(web.allowed('assistant', 'POST', 'm56120/situation/preparer'))
        self.assertTrue(web.allowed('avocat', 'POST', 'm56120/situation/deleguer'))
        self.assertFalse(web.allowed('avocat', 'POST', 'm56120/situation/inconnue'))

    def test_registre_note_au_demarrage(self):
        from agent.desk import Desk
        self.desk.db.execute("DELETE FROM situation56120_meta WHERE cle='registre'")
        self.desk.db.commit()
        with patch('agent.desk._SCHEMA_READY', set()):
            d = Desk(self.f.c)                                            # préparation du schéma au démarrage du service
        try:
            meta = json.loads(d.db.execute("SELECT valeur FROM situation56120_meta WHERE cle='registre'").fetchone()[0])
        finally:
            d.db.close()
        self.assertEqual(meta['matters_file'], str(self.f.c['matters_file']))


def routes_connues():
    """Routes connues du logiciel : aiguillage de ``web440.api`` (noms comparés, préfixes) et pages de ``web.py`` (chemins comparés), lus
    dans le code : une route ajoutée demain y apparaît sans que ce test change."""
    import re
    racine = Path(__file__).resolve().parents[1] / 'agent'
    s = (racine / 'web440.py').read_text(encoding='utf-8')
    i = s.index('\ndef api(env, desk, auth, prefix, name, args, method):')
    corps = s[i:s.index('\ndef ', i + 10)]
    lit = r"'([A-Za-z0-9_./?=-]+)'"
    api = set()
    for m in re.finditer(r"name\s*(?:==|\.startswith\(|in\s*\()\s*\(?((?:\s*%s\s*,?)+)" % lit, corps):
        api |= {x.split('?', 1)[0] for x in re.findall(lit, m.group(1))}
    w = (racine / 'web.py').read_text(encoding='utf-8')
    pages = set()
    for m in re.finditer(r"\b_?path\s*(?:==|\.startswith\(|in\s*\()\s*\(?((?:\s*'/[A-Za-z0-9_./-]*'\s*,?)+)", w):
        pages |= set(re.findall(r"'(/[A-Za-z0-9_./-]*)'", m.group(1)))
    concret = lambda r: r + 'x' if r.endswith('/') else r
    return sorted({'/api440/' + concret(a) for a in api if a}), sorted({concret(p) for p in pages if p not in ('/api', '/api440')})


class ListeAutorisation(Base):
    def test_toute_route_hors_liste_est_refusee_comme_une_route_inexistante(self):
        cookie = self.compte_confrere(['consulter', 'preparer', 'deposer'])
        self.relais_admin(operations=('consulter', 'preparer', 'deposer'))   # délégation la plus large possible
        etat = self.f.c['state_dir']
        api, pages = routes_connues()
        self.assertGreater(len(api), 150)
        self.assertGreater(len(pages), 80)
        # réponse d'une route INEXISTANTE (administrateur) : la référence du refus neutre
        ref_api = self.request('/api440/m56199/route-future-inexistante', cookie=self.admin)
        ref_page = self.request('/page-future-inexistante', cookie=self.admin)
        self.assertEqual(ref_api['status'], '400 Bad Request')
        self.assertEqual(ref_page['status'], '404 Not Found')
        publiques, permises, refusees = [], [], 0
        for chemin in api + pages:
            for methode in ('GET', 'POST'):
                if ab.route_permise(etat, CONFRERE, methode, chemin):
                    permises.append((methode, chemin))
                    continue
                anonyme = self.request(chemin, methode, {'action': ''})
                if not (anonyme['status'].startswith('401') or anonyme['headers'].get('Location', '').startswith(fixtures.PREFIX + '/connexion')):
                    publiques.append((methode, chemin))                     # servie sans compte (rappel OAuth, poste appairé…) : hors contrôle des comptes
                    continue
                r = self.request(chemin, methode, {'action': ''}, cookie=cookie)
                if chemin == '/' and methode == 'GET':
                    self.assertEqual(r['headers'].get('Location'), fixtures.PREFIX + '/aujourdhui')
                    continue
                if chemin.startswith(('/api', '/live/')) or methode == 'POST':
                    self.assertEqual((r['status'], json.loads(r['body'])), (ref_api['status'], json.loads(ref_api['body'])), (methode, chemin))
                elif chemin.endswith('/action'):              # /action par GET : la réponse d'une adresse inconnue est le refus d'action (400)
                    self.assertEqual(r['status'], '400 Bad Request', (methode, chemin))
                    self.assertIn('Action non effectuée', r['body'], (methode, chemin))
                else:
                    self.assertEqual(r['status'], ref_page['status'], (methode, chemin))
                    self.assertIn('Page introuvable', r['body'], (methode, chemin))
                refusees += 1
        self.assertGreater(refusees, 300)
        # la liste d'autorisation reste celle qui est voulue : toute route permise est l'une des suivantes
        voulues_get = {'/aujourdhui', '/dossier', '/a-relire', '/documents/edit', '/connexion', '/connexion/x', '/deconnexion', '/sw.js',
                       '/api440/m567/profile', '/api440/m56100/relecture', '/api440/m56100/relecture/x'} | {'/api440/m56120/situation/' + r for r in
                                                                                                              ('etat', 'situation', 'fiche', 'documents')}
        inattendues = [(m, c) for m, c in permises if not (c.startswith('/static/') or (m == 'GET' and c in voulues_get) or
                                                            (m == 'POST' and (c in ('/connexion', '/connexion/x', '/deconnexion') or c.startswith(
                                                                ('/api440/m5634/agenda/', '/api440/m5625/agenda/', '/api440/m5689/agenda/', '/api440/m56109/apparence/'))
                                                                or c in ('/api440/m5651/lacune', '/api440/m5651/document/classer', '/api440/m5631/langue', '/api440/m5628/brouillon'))))]
        self.assertEqual(inattendues, [])
        # une route future (inconnue de tous) : refusée au confrère comme à n'importe qui
        for chemin in ('/api440/m56199/nouvelle', '/nouvelle-page-56199'):
            self.assertFalse(ab.route_permise(etat, CONFRERE, 'GET', chemin))
        # les routes voulues restent ouvertes au confrère
        self.assertTrue(self.request('/dossier', query='id=DOS-001', cookie=cookie)['status'].startswith('200'))
        self.assertTrue(self.request('/aujourdhui', cookie=cookie)['status'].startswith('200'))
        print('\n    routes publiques (servies sans compte) : %d ; permises au confrère : %d ; refusées de façon neutre : %d' % (len(publiques), len(permises), refusees))

    def test_dossier_non_delegue_refuse_comme_inexistant(self):
        cookie = self.compte_confrere()
        self.relais_admin()
        absent = self.request('/dossier', query='id=DOS-999', cookie=self.admin)
        r = self.request('/dossier', query='id=DOS-002', cookie=cookie)
        self.assertEqual(r['status'], '404 Not Found')
        self.assertNotIn('réservé', r['body'])
        st, out = self.get('fiche', cookie, 'dossier=DOS-002')
        self.assertTrue(st.startswith('400') or st.startswith('404'), (st, out))
        self.assertNotIn('réservé', json.dumps(out, ensure_ascii=False))
        self.assertIn(absent['status'][:3], ('404', '400', '200'))


if __name__ == '__main__':
    unittest.main()

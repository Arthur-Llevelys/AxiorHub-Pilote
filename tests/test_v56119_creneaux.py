"""5.6.119 (C8.1) : « Placer mes tâches » (``creneaux56119``).

Agenda en ligne simulé par un FAUX SERVEUR CalDAV local (``127.0.0.1``, port libre, réponse ``REPORT`` en multistatus) lu par le vrai
client ``dav.DAV`` ; Agenda personnel et tâches fictifs. Toute connexion hors de ce faux serveur fait échouer le test. Aucun modèle.
Données fictives : DURAND, MARTIN, DOS-001, DOS-002, ZORVAL, KERVILAC, example.test. Dates fixes (semaine du 7 décembre 2026).
"""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import threading
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from agent import agenda5634, agenda5697, creneaux56119 as C, membres5650
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

PARIS = ZoneInfo('Europe/Paris')
MOI = ('durand@example.test', 'avocat')
MERCREDI = datetime(2026, 12, 9, 7, 0, tzinfo=PARIS)
MATTERS = [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DOS-001 - DURAND', 'references': ['DOS-001'], 'aliases': ['DURAND'],
            'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]},
           {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/DOS-002 - MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'],
            'correspondents': [{'email': 'martin@example.test', 'role': 'client'}]}]


def _utc(dt):
    return dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def vevent(uid, debut, fin=None, journee=False, extra=()):
    if journee:
        lignes = ['DTSTART;VALUE=DATE:' + debut.strftime('%Y%m%d'), 'DTEND;VALUE=DATE:' + (fin or debut + timedelta(days=1)).strftime('%Y%m%d')]
    else:
        lignes = ['DTSTART:' + _utc(debut), 'DTEND:' + _utc(fin)]
    return '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Essai//FR', 'BEGIN:VEVENT', 'UID:' + uid, 'DTSTAMP:20261201T000000Z',
                        'SUMMARY:Rendez-vous fictif'] + lignes + list(extra) + ['END:VEVENT', 'END:VCALENDAR', ''])


class FauxCalDAV:
    """Faux serveur CalDAV local : rend en ``REPORT`` les événements donnés ; ``panne`` : erreur 500. Note chaque méthode reçue."""

    def __init__(self):
        self.evenements, self.methodes, self.panne = [], [], False
        faux = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _repondre(self):
                faux.methodes.append(self.command)
                n = int(self.headers.get('Content-Length') or 0)
                self.rfile.read(n)
                if faux.panne or self.command != 'REPORT':
                    self.send_response(500 if faux.panne else 405)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                reponses = ''.join(
                    '<d:response><d:href>/remote.php/dav/calendars/avocat/personal/ev%d.ics</d:href><d:propstat><d:prop><d:getetag>"%d"</d:getetag>'
                    '<cal:calendar-data>%s</cal:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>' % (i, i, escape(ics))
                    for i, ics in enumerate(faux.evenements))
                corps = ('<?xml version="1.0" encoding="utf-8"?><d:multistatus xmlns:d="DAV:" xmlns:cal="urn:ietf:params:xml:ns:caldav">%s</d:multistatus>'
                         % reponses).encode()
                self.send_response(207)
                self.send_header('Content-Type', 'application/xml; charset=utf-8')
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            do_REPORT = do_PUT = do_DELETE = do_PROPFIND = do_GET = do_POST = _repondre

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    @property
    def base(self):
        return 'http://127.0.0.1:%d' % self.port

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.dav = FauxCalDAV()
        self.addCleanup(self.dav.arreter)
        origine = socket.socket.connect
        port = self.dav.port

        def connexion(sock, adresse):          # seul le faux serveur CalDAV local est joignable
            if not (isinstance(adresse, tuple) and adresse[0] == '127.0.0.1' and adresse[1] == port):
                raise AssertionError('connexion réseau non simulée : %r' % (adresse,))
            return origine(sock, adresse)
        p = patch.object(socket.socket, 'connect', connexion)
        p.start()
        self.addCleanup(p.stop)
        secret = Path(self.f.c['state_dir']) / 'nc-essai.secret'
        secret.write_text('mot-de-passe-fictif', encoding='utf-8')
        os.chmod(secret, 0o600)
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'url': self.dav.base, 'username': 'avocat', 'password_file': str(secret)}
        self.f.c['calendar'] = {'urls': [self.dav.base + '/remote.php/dav/calendars/avocat/personal/'], 'timezone': 'Europe/Paris'}
        private_json(Path(self.f.c['matters_file']), MATTERS)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.addCleanup(membres5650.clear)
        agenda5697.schema(self.desk)
        self.n = 0
        # 5.6.120 (lot AU, B119-05) : horloge figée au mercredi fictif ; ces essais restent valables une fois décembre 2026 passé
        horloge = patch.object(C, '_maintenant', return_value=MERCREDI)
        horloge.start()
        self.addCleanup(horloge.stop)

    # ---------------------------------------------------------------- semis
    def tache(self, titre, echeance='', priorite='normale', dossier='DOS-001', duree=None):
        self.n += 1
        tid = 'tache%02d' % self.n + '0' * 24
        self.desk.db.execute("INSERT INTO tasks(id,matter,title,due,status,created) VALUES(?,?,?,?,'open','2026-12-01T00:00:00+00:00')", (tid, dossier, titre, echeance))
        self.desk.db.execute("INSERT INTO taches5697(task_id,priorite,evenement,updated) VALUES(?,?,'','x')", (tid, priorite))
        if duree:
            from agent.workplan import ensure_schema
            ensure_schema(self.desk)
            self.desk.db.execute('INSERT INTO work_tasks_v211 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                 (tid, 'uid-' + tid, 'u', 'h', 'e', dossier, titre, '', '', echeance, duree, 5, 'todo', '', '', '', '', 'local', 'x', 'x', 'x'))
        self.desk.db.commit()
        return tid

    def en_ligne(self, debut, fin=None, journee=False, extra=()):
        self.dav.evenements.append(vevent('ev-%d@example.test' % len(self.dav.evenements), debut, fin, journee, extra))

    def local(self, debut, minutes, kind='rendez_vous'):
        agenda5634.create(self.desk, {'title': 'Rendez-vous MARTIN (fictif)', 'start': debut.strftime('%Y-%m-%dT%H:%M'), 'duration_minutes': minutes,
                                      'kind': kind}, MOI[0])

    def proposer(self, maintenant=MERCREDI, periode='cette_semaine'):
        debut, fin = C.periode(periode, maintenant, PARIS)
        return C.proposer(self.desk, MOI, debut, fin, maintenant=maintenant)

    def compte(self, table):
        return self.desk.db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]


def j(jour, h, m=0):
    return datetime(2026, 12, jour, h, m, tzinfo=PARIS)


def place(r, tid):
    return next((p for p in r['propositions'] if p['tache']['id'] == tid), None)


# ================================================================================================ calcul
class Proposition(Base):
    def test_marges_de_15_minutes_et_chevauchements(self):
        self.en_ligne(j(9, 9), j(9, 10))                    # rendez-vous en ligne : occupé de 8 h 45 à 10 h 15
        self.local(j(9, 10, 30), 30)                         # rendez-vous local qui chevauche la marge : occupé jusqu'à 11 h 15
        a = self.tache('Relire les conclusions DURAND', '2026-12-10')
        b = self.tache('Appeler le greffe', '2026-12-10', 'haute', duree=30)
        r = self.proposer()
        self.assertEqual(r['statut'], 'ok')
        self.assertEqual([p['tache']['id'] for p in r['propositions']], [b, a])       # même échéance : priorité haute d'abord
        self.assertEqual((place(r, b)['debut'], place(r, b)['fin']), (j(9, 8).isoformat(), j(9, 8, 30).isoformat()))
        self.assertEqual((place(r, a)['debut'], place(r, a)['fin']), (j(9, 11, 15).isoformat(), j(9, 12, 15).isoformat()))   # 45 min avant : trop court
        self.assertEqual(place(r, a)['libelle'], 'mercredi 9 décembre, 11 h 15 – 12 h 15')
        self.assertEqual((place(r, b)['duree_minutes'], place(r, a)['duree_minutes']), (30, 60))  # estimation, sinon une heure
        for p in r['propositions']:
            x, y = datetime.fromisoformat(p['debut']), datetime.fromisoformat(p['fin'])
            self.assertFalse(x < j(9, 10, 15) and y > j(9, 8, 45))
            self.assertFalse(x < j(9, 11, 15) and y > j(9, 10, 15))
        self.assertIn('Agenda en ligne (Nextcloud)', r['agendas_lus'])
        self.assertIn('rien n’est réservé', r['message'])

    def test_ordre_par_echeance_puis_priorite(self):
        t1 = self.tache('Tâche basse', '2026-12-11', 'basse')
        t2 = self.tache('Tâche haute', '2026-12-11', 'haute')
        t3 = self.tache('Tâche la plus urgente', '2026-12-10', 'normale')
        t4 = self.tache('Tâche sans échéance', '', 'haute')
        r = self.proposer()
        self.assertEqual([p['tache']['id'] for p in r['propositions']], [t3, t2, t1, t4])
        debuts = [p['debut'] for p in r['propositions']]
        self.assertEqual(debuts, sorted(debuts))

    def test_jour_ferie_et_journee_entiere_bloquee(self):
        mercredi23 = datetime(2026, 12, 23, 18, 0, tzinfo=PARIS)
        self.en_ligne(datetime(2026, 12, 24, tzinfo=PARIS), journee=True)          # congé : jeudi 24 bloqué ; vendredi 25 : Noël
        courte = self.tache('Signer le courrier', '2026-12-24')
        longue = self.tache('Préparer le dossier de plaidoirie', '2026-12-28', duree=90)
        r = self.proposer(mercredi23)
        self.assertEqual((place(r, courte)['debut'], place(r, courte)['fin']), (j(23, 18).isoformat(), j(23, 19).isoformat()))
        self.assertIsNone(place(r, longue))
        self.assertEqual([(s['tache']['id'], s['motif']) for s in r['sans_creneau']], [(longue, 'aucun_creneau')])
        self.assertFalse(any(p['debut'][:10] in ('2026-12-24', '2026-12-25', '2026-12-26', '2026-12-27') for p in r['propositions']))

    def test_jour_ferie_seul(self):
        self.en_ligne(j(23, 7), j(23, 20))                   # mercredi 23 occupé ; jeudi 24 libre ; vendredi 25 férié
        self.en_ligne(j(24, 7), j(24, 20))
        t = self.tache('Relire le bail', '2026-12-31')
        r = self.proposer(datetime(2026, 12, 23, 7, 0, tzinfo=PARIS))
        self.assertEqual(r['statut'], 'aucun')
        self.assertEqual(r['sans_creneau'][0]['tache']['id'], t)

    def test_echeance_depassee_et_creneau_apres_echeance_signales(self):
        self.en_ligne(j(9, 7), j(9, 20))                     # mercredi entièrement pris
        passee = self.tache('Répondre à ZORVAL', '2026-12-01')
        aujourdhui = self.tache('Déposer les conclusions', '2026-12-09')
        r = self.proposer()
        self.assertEqual([a['code'] for a in place(r, passee)['alertes']], ['echeance_depassee'])
        self.assertIn('Échéance dépassée (le 01/12/2026)', place(r, passee)['alertes'][0]['message'])
        self.assertEqual(place(r, aujourdhui)['debut'][:10], '2026-12-10')
        self.assertEqual([a['code'] for a in place(r, aujourdhui)['alertes']], ['apres_echeance'])

    def test_evenement_prive_occupation_seule_et_transparent_ignore(self):
        self.en_ligne(j(9, 7), j(9, 20))
        self.en_ligne(j(10, 7), j(10, 20), extra=('CLASS:PRIVATE', 'SUMMARY:Consultation ZORVAL', 'LOCATION:Bureaux KERVILAC'))
        self.en_ligne(j(11, 7), j(11, 20), extra=('TRANSP:TRANSPARENT',))
        t = self.tache('Relire le contrat')
        r = self.proposer()
        self.assertEqual(place(r, t)['debut'], j(11, 8).isoformat())       # le jeudi privé occupe, le vendredi « disponible » non
        texte = json.dumps(r, ensure_ascii=False)
        for mot in ('ZORVAL', 'KERVILAC', 'Rendez-vous fictif', 'Rendez-vous MARTIN'):
            self.assertNotIn(mot, texte)

    def test_heures_de_travail_des_preferences(self):
        agenda5697.enregistrer_preferences(self.desk, MOI[0], {'heure_debut': 10, 'heure_fin': 12})
        t1 = self.tache('Tâche une', '2026-12-10')
        t2 = self.tache('Tâche deux', '2026-12-10')
        t3 = self.tache('Tâche trois', '2026-12-10')
        r = self.proposer()
        self.assertEqual([place(r, t)['debut'] for t in (t1, t2, t3)], [j(9, 10).isoformat(), j(9, 11).isoformat(), j(10, 10).isoformat()])

    def test_tache_d_un_dossier_reserve_jamais_proposee(self):
        membres5650.set_reserve(self.desk.c['state_dir'], 'DOS-002', ['martin@example.test'])
        visible = self.tache('Relire la note DURAND')
        self.tache('Tâche du dossier réservé MARTIN', dossier='DOS-002')
        r = self.proposer()
        self.assertEqual([p['tache']['id'] for p in r['propositions']], [visible])
        self.assertNotIn('réservé MARTIN', json.dumps(r, ensure_ascii=False))

    def test_agenda_injoignable_aucune_proposition(self):
        self.dav.panne = True
        self.tache('Relire les conclusions')
        r = self.proposer()
        self.assertEqual((r['statut'], r['propositions']), ('injoignable', []))
        self.assertIn('Agenda en ligne injoignable', r['message'])

    def test_agenda_en_ligne_non_relie_signale(self):
        self.desk.c['calendar']['urls'] = []
        self.tache('Relire les conclusions')
        r = self.proposer()
        self.assertEqual(r['statut'], 'ok')
        self.assertIn(C.MESSAGES['agenda_non_relie'], r['avertissements'])
        self.assertEqual(self.dav.methodes, [])

    def test_semaine_prochaine(self):
        self.tache('Relire les conclusions')
        r = self.proposer(periode='semaine_prochaine')
        self.assertEqual(r['propositions'][0]['debut'], j(14, 8).isoformat())

    def test_aucune_ecriture_sans_validation(self):
        self.en_ligne(j(9, 9), j(9, 10))
        self.tache('Relire les conclusions')
        avant = [self.compte(t) for t in ('agenda5634', 'agenda5697', 'agenda_ops5697')]
        for _ in range(3):
            self.proposer()
        self.assertEqual([self.compte(t) for t in ('agenda5634', 'agenda5697', 'agenda_ops5697')], avant)
        self.assertEqual(set(self.dav.methodes), {'REPORT'})                 # lecture seule du calendrier en ligne
        self.assertEqual(self.desk.db.execute("SELECT evenement FROM taches5697").fetchone()[0], '')


# ================================================================================================ réservation
class Reservation(Base):
    CLE = 'cle-placer-taches-0001'

    def choix(self, r):
        return [{'tache': p['tache']['id'], 'debut': p['debut'], 'fin': p['fin']} for p in r['propositions']]

    def test_reserver_les_lignes_cochees_seulement(self):
        a = self.tache('Relire les conclusions DURAND', '2026-12-10')
        b = self.tache('Appeler le greffe', '2026-12-11')
        r = self.proposer()
        coches = [c for c in self.choix(r) if c['tache'] == a]
        with patch('agent.model.Model.complete', side_effect=AssertionError('modèle appelé')):
            out = C.reserver(self.desk, MOI, coches, self.CLE, maintenant=MERCREDI)
        self.assertEqual(len(out['reserves']), 1)
        ev = self.desk.db.execute('SELECT a.kind, a.title, a.starts, a.ends, m.tache_id, m.nature FROM agenda5634 a JOIN agenda5697 m ON m.event_id=a.id').fetchall()
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]['kind'], ev[0]['nature'], ev[0]['tache_id'], ev[0]['title']), ('autre', 'autre', a, 'Tâche : Relire les conclusions DURAND'))
        self.assertEqual(datetime.fromisoformat(ev[0]['starts']), datetime.fromisoformat(coches[0]['debut']))
        self.assertEqual(self.desk.db.execute('SELECT due FROM tasks WHERE id=?', (a,)).fetchone()[0], '2026-12-10')    # échéance inchangée
        restantes = [t['id'] for t in agenda5697.taches_non_programmees(self.desk, MOI)]
        self.assertEqual(restantes, [b])                                     # la tâche non cochée reste à placer
        self.assertEqual(set(self.dav.methodes), {'REPORT'})                # Agenda personnel : rien n'est écrit en ligne

    def test_double_clic_sans_doublon(self):
        self.tache('Relire les conclusions')
        coches = self.choix(self.proposer())
        premier = C.reserver(self.desk, MOI, coches, self.CLE, maintenant=MERCREDI)
        second = C.reserver(self.desk, MOI, coches, self.CLE, maintenant=MERCREDI)
        self.assertEqual(self.compte('agenda5634'), 1)
        self.assertEqual(premier['reserves'][0]['evenement'], second['reserves'][0]['evenement'])
        self.assertTrue(second['reserves'][0]['rejeu'])

    def test_creneau_devenu_occupe_rien_n_est_reserve(self):
        self.tache('Relire les conclusions', '2026-12-10')
        self.tache('Appeler le greffe', '2026-12-10')
        r = self.proposer()
        p = r['propositions'][1]
        self.en_ligne(datetime.fromisoformat(p['debut']), datetime.fromisoformat(p['fin']))   # pris entre-temps dans Nextcloud
        with self.assertRaises(C.Refus) as ctx:
            C.reserver(self.desk, MOI, self.choix(r), self.CLE, maintenant=MERCREDI)
        self.assertEqual(str(ctx.exception), 'creneau_devenu_occupe')
        self.assertIn('Appeler le greffe', ctx.exception.detail['taches'])        # (la marge de 15 minutes touche aussi le créneau voisin)
        self.assertEqual((self.compte('agenda5634'), self.compte('agenda_ops5697')), (0, 0))

    def test_agenda_injoignable_a_la_reservation(self):
        self.tache('Relire les conclusions')
        coches = self.choix(self.proposer())
        self.dav.panne = True
        with self.assertRaises(Stop) as ctx:
            C.reserver(self.desk, MOI, coches, self.CLE, maintenant=MERCREDI)
        self.assertEqual(str(ctx.exception), 'agenda_injoignable')
        self.assertEqual(self.compte('agenda5634'), 0)

    def test_refus_lisibles(self):
        t = self.tache('Relire les conclusions')
        coches = self.choix(self.proposer())
        cas = (([], self.CLE, 'aucun_creneau_choisi'), (coches, 'court', 'cle_requise'),
               ([{'tache': t, 'debut': j(12, 9).isoformat(), 'fin': j(12, 10).isoformat()}], self.CLE, 'hors_heures_de_travail'),   # samedi
               ([{'tache': t, 'debut': j(10, 20).isoformat(), 'fin': j(10, 21).isoformat()}], self.CLE, 'hors_heures_de_travail'),
               ([{'tache': t, 'debut': '2026-12-10T09:00', 'fin': '2026-12-10T10:00'}], self.CLE, 'creneau_invalide'),
               ([dict(coches[0]), dict(coches[0], tache='autre' + t)], self.CLE, 'creneaux_se_chevauchent'))
        for choix, cle, code in cas:
            with self.assertRaises(Stop, msg=code) as ctx:
                C.reserver(self.desk, MOI, choix, cle, maintenant=MERCREDI)
            self.assertEqual(str(ctx.exception), code)
            self.assertTrue(C.message(code) and '_' not in C.message(code), code)
        self.assertEqual(self.compte('agenda5634'), 0)

    def test_tache_deja_placee_refusee(self):
        self.tache('Relire les conclusions')
        r = self.proposer()
        C.reserver(self.desk, MOI, self.choix(r), self.CLE, maintenant=MERCREDI)
        with self.assertRaises(C.Refus) as ctx:
            C.reserver(self.desk, MOI, self.choix(r), 'autre-cle-placer-0002', maintenant=MERCREDI)
        self.assertEqual(str(ctx.exception), 'tache_deja_programmee')
        self.assertEqual(self.compte('agenda5634'), 1)

    def test_tache_d_un_dossier_reserve_refusee_a_la_reservation(self):
        membres5650.set_reserve(self.desk.c['state_dir'], 'DOS-002', ['martin@example.test'])
        t = self.tache('Tâche du dossier réservé', dossier='DOS-002')
        with self.assertRaises(C.Refus):
            C.reserver(self.desk, MOI, [{'tache': t, 'debut': j(10, 9).isoformat(), 'fin': j(10, 10).isoformat()}], self.CLE, maintenant=MERCREDI)
        self.assertEqual(self.compte('agenda5634'), 0)


class Routes(unittest.TestCase):
    def test_droits_des_routes(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(C.allowed(role, 'GET', 'm56119/creneaux/proposer?periode=cette_semaine'))
            self.assertTrue(C.allowed(role, 'POST', 'm56119/creneaux/reserver'))
            self.assertFalse(C.allowed(role, 'GET', 'm56119/creneaux/reserver'))
            self.assertFalse(C.allowed(role, 'POST', 'm56119/creneaux/proposer'))
        self.assertFalse(C.allowed('invite', 'GET', 'm56119/creneaux/proposer'))

    def test_periodes(self):
        a, b = C.periode('cette_semaine', MERCREDI, PARIS)
        self.assertEqual((a, b), (MERCREDI, datetime(2026, 12, 14, tzinfo=PARIS)))
        a, b = C.periode('semaine_prochaine', MERCREDI, PARIS)
        self.assertEqual((a, b), (datetime(2026, 12, 14, tzinfo=PARIS), datetime(2026, 12, 21, tzinfo=PARIS)))
        with self.assertRaises(Stop):
            C.periode('mois', MERCREDI, PARIS)

    def test_ecran_sans_reservation(self):
        html = C.page_html('/p')
        self.assertIn('Placer mes tâches', html)
        self.assertIn('Proposer des créneaux', html)
        self.assertIn('data-v56119-creneaux', html)


if __name__ == '__main__':
    unittest.main()

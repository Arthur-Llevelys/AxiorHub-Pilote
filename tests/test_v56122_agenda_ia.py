"""5.6.122 (lot AGD, cahier 5.6.122 § 00) : « inscris dans mon agenda … » — l'assistant inscrit vraiment l'événement.

Aucun modèle n'est appelé (ni local ni externe) ; application réelle (WSGI) ; toute résolution de nom hors de 127.0.0.1 / localhost / ::1
est refusée et relevée. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test). Le geste dans le panneau (carte, « Inscrire
dans l'agenda », « Annuler l'inscription ») est vérifié dans un vrai navigateur (parcours P122a).
"""
from datetime import date
import json
import re
import socket
import unittest
from unittest.mock import patch

import test_v440_web as tw
from agent import agenda_ia56122 as A
from agent import ui_helpers
from agent.common import Stop
from agent.desk import Desk

LOCAUX = ('127.0.0.1', 'localhost', '::1')
DIMANCHE = date(2026, 12, 13)
DEMANDE = ("inscrire dans mon agenda l'évenement d'envoyer les pièces à Mme DURAND par e mail et voie postale  en LRAR en refacturant "
           "les frais postaux (11 € ) au client (ZORVAL) via invoice ninja. Mme DURAND : 1 rue de l'Exemple 00000 Exempleville ; "
           "durand@example.test")


class Intention(unittest.TestCase):
    def test_demandes_d_inscription_reconnues(self):
        for texte in (DEMANDE, 'Ajoute un rendez-vous avec M. MARTIN demain à 10h30 dans mon agenda',
                      'Programme une réunion avec le client le 18 décembre de 14h à 15h30', 'Note dans mon calendrier : audience le 05/01/2027 à 9h',
                      'Mets dans mon agenda appeler le greffe lundi prochain', 'Peux-tu mettre dans mon agenda le dépôt des conclusions le 20/12 ?',
                      'Fixe un rendez-vous avec DURAND jeudi à 11h', 'Rappelle-moi dans mon agenda de relancer MARTIN',
                      'Add a call with DURAND to my calendar tomorrow at 3pm', 'Trag morgen um 10 Uhr ein Treffen mit MARTIN in meinen Kalender ein',
                      'Anota en mi agenda reunión con MARTIN mañana a las 9:00'):
            self.assertTrue(A.intention(texte), texte)

    def test_questions_et_autres_demandes_ecartees(self):
        for texte in ('Qu’est-ce que j’ai dans mon agenda demain ?', 'Est-ce inscrit dans mon agenda ?', 'Quels sont mes rendez-vous de la semaine ?',
                      'Ajoute la pièce au dossier', 'Résume le dossier', 'Quand est l’audience DURAND ?', 'What is on my calendar tomorrow?',
                      'Rédige une assignation en référé-expertise', '', 'x' * 5000):
            self.assertFalse(A.intention(texte), texte[:60])


class Proposition(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def proposer(self, texte, **extra):
        return A.proposer(self.desk, ('cabinet', 'administrateur'), dict({'texte': texte}, **extra), aujourd_hui=DIMANCHE)

    def test_demande_de_l_avocat_sans_modele_et_sans_date(self):
        with patch('agent.model.Model.complete', side_effect=AssertionError('aucun modèle ne doit être appelé')), patch('agent.model.Model._leaf', side_effect=AssertionError('aucun modèle')):
            v = self.proposer(DEMANDE)
        self.assertTrue(v['agenda'])
        p = v['proposition']
        self.assertEqual(p['titre'], 'Envoyer les pièces à Mme DURAND par e mail et voie postale en LRAR')
        self.assertEqual(p['date'], '2026-12-14')                   # dimanche : le prochain jour ouvré est lundi
        self.assertEqual((p['heure'], p['duree_minutes'], p['journee_entiere']), ('09:00', 30, False))
        self.assertEqual(p['nature'], 'autre')
        self.assertEqual(p['calendrier'], 'local')
        self.assertIn(DEMANDE[:40], p['notes'])
        self.assertFalse(v['date_lue'])
        self.assertTrue(any('prochain jour ouvré' in x for x in v['a_verifier']))
        self.assertEqual([s['type'] for s in v['suites']], ['courriel', 'lettre', 'frais'])
        self.assertIn('11 €', v['suites'][2]['libelle'])
        self.assertEqual(v['calendriers'][-1], {'id': 'local', 'libelle': 'Agenda personnel (local)', 'local': True})

    def test_dates_heures_et_durees(self):
        cas = (('Ajoute un rendez-vous avec M. MARTIN demain à 10h30 dans mon agenda', '2026-12-14', '10:30', 30, 'Rendez-vous avec M. MARTIN', 'rendez_vous'),
               ('Programme une réunion avec le client le 18 décembre de 14h à 15h30', '2026-12-18', '14:00', 90, 'Réunion avec le client', 'rendez_vous'),
               ('Note dans mon calendrier : audience le 05/01/2027 à 9h', '2027-01-05', '09:00', 30, 'Audience', 'autre'),
               ('Inscris dans l’agenda dans 15 jours relancer le confrère pendant 45 min', '2026-12-28', '09:00', 45, 'Relancer le confrère', 'autre'),
               ('Mets dans mon agenda appeler le greffe mercredi pendant 2 h', '2026-12-16', '09:00', 120, 'Appeler le greffe', 'autre'),
               ('Peux-tu mettre dans mon agenda le dépôt des conclusions le 20/12 ?', '2026-12-20', '09:00', 30, 'Dépôt des conclusions', 'autre'),
               ('Inscris dans mon agenda le 2026-03-02 à 8h15 la visite du cabinet', '2026-03-02', '08:15', 30, 'Visite du cabinet', 'autre'),
               ('Add a call with DURAND to my calendar tomorrow at 3pm', '2026-12-14', '15:00', 30, 'Call with DURAND', 'rendez_vous'),
               ('Trag morgen um 10 Uhr ein Treffen mit MARTIN in meinen Kalender ein', '2026-12-14', '10:00', 30, 'Ein Treffen mit MARTIN', 'rendez_vous'),
               ('Anota en mi agenda reunión con MARTIN mañana a las 9:00', '2026-12-14', '09:00', 30, 'Reunión con MARTIN', 'rendez_vous'))
        for texte, jour, heure, duree, titre, nature in cas:
            p = self.proposer(texte)['proposition']
            self.assertEqual((p['date'], p['heure'], p['duree_minutes'], p['titre'], p['nature']), (jour, heure, duree, titre, nature), texte)

    def test_date_passee_signalee_et_date_impossible_ignoree(self):
        v = self.proposer('Inscris dans mon agenda le 2026-03-02 la visite')
        self.assertTrue(any('passée' in x for x in v['a_verifier']))
        v = self.proposer('Inscris dans mon agenda le 31/02 la visite')
        self.assertFalse(v['date_lue'])

    def test_jour_ouvre_saute_les_feries(self):
        self.assertEqual(A.jour_ouvre_suivant(self.desk, date(2026, 12, 24)), date(2026, 12, 28))   # Noël un vendredi, puis le week-end
        self.assertEqual(A.jour_ouvre_suivant(self.desk, date(2026, 12, 31)), date(2027, 1, 4))     # Jour de l'an un vendredi

    def test_dossier_choisi_visible_ou_lu_dans_la_demande(self):
        p = self.proposer('Inscris dans mon agenda relancer le client demain', dossier='DOS-001')['proposition']
        self.assertEqual(p['dossier'], 'DOS-001')
        self.assertTrue(p['dossier_libelle'])
        self.assertEqual(self.proposer('Inscris dans mon agenda relancer demain', dossier='DOS-999')['proposition']['dossier'], '')
        self.assertEqual(self.proposer('Inscris dans mon agenda relancer Client DEMO demain')['proposition']['dossier'], 'DOS-001')

    def test_pas_une_inscription_et_refus(self):
        self.assertEqual(self.proposer('Résume le dossier DOS-001'), {'agenda': False})
        with self.assertRaises(Stop):
            self.proposer('   ')
        with self.assertRaises(Stop):
            self.proposer('x' * 4001)

    def test_journal_sans_texte_de_la_demande(self):
        vus = []
        with patch.object(self.desk, 'audit', side_effect=lambda nom, d=None: vus.append((nom, d))):
            self.proposer(DEMANDE)
        self.assertEqual(vus[0][0], 'agenda_ia56122_propose')
        self.assertNotIn('DURAND', json.dumps(vus, ensure_ascii=False))


class Web(unittest.TestCase):
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        self.resolus = []
        vrai = socket.getaddrinfo

        def garde(host, *a, **k):
            self.resolus.append(host)
            if str(host) not in LOCAUX:
                raise OSError('résolution refusée pendant les essais : %s' % host)
            return vrai(host, *a, **k)
        g = patch('socket.getaddrinfo', garde)
        g.start()
        self.addCleanup(g.stop)

    def test_proposer_puis_inscrire_puis_annuler(self):
        self.assertTrue(A.allowed('assistant', 'POST', 'm56122/agenda-ia/proposer'))
        self.assertFalse(A.allowed('avocat', 'GET', 'm56122/agenda-ia/proposer'))
        self.assertFalse(A.allowed('client', 'POST', 'm56122/agenda-ia/proposer'))
        self.assertFalse(A.allowed('avocat', 'POST', 'm56122/agenda-ia/inscrire'))
        r = self.call('/api440/m56122/agenda-ia/proposer', 'POST', {'texte': DEMANDE}, csrf=False)
        self.assertTrue(r['status'].startswith(('400', '403')), r)
        with patch('agent.model.Model.complete', side_effect=AssertionError('aucun modèle ne doit être appelé')), patch('agent.model.Model._leaf', side_effect=AssertionError('aucun modèle')):
            r = self.call('/api440/m56122/agenda-ia/proposer', 'POST', {'texte': DEMANDE})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertIn('no-store', r['headers'].get('Cache-Control', ''))
        v = json.loads(r['body'])
        self.assertTrue(v['agenda'])
        p = v['proposition']
        corps = {'cle': 'a' * 32, 'objet': 'evenement', 'titre': p['titre'], 'calendrier': p['calendrier'], 'dossier': p['dossier'],
                 'lieu': p['lieu'], 'notes': p['notes'], 'nature': p['nature'], 'visio': 'sans', 'debut': p['date'] + 'T' + p['heure'],
                 'duree_minutes': p['duree_minutes']}
        r = self.call('/api440/m5689/agenda/evenements', 'POST', corps)
        self.assertTrue(r['status'].startswith('201'), r['body'])
        cree = json.loads(r['body'])
        self.assertIn('Agenda personnel', cree['message'])
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        row = d.db.execute('SELECT title,status,starts FROM agenda5634 WHERE id=?', (cree['evenement_id'],)).fetchone()
        self.assertEqual((row['title'], row['status']), (p['titre'], 'actif'))
        r = self.call('/api440/m5689/agenda/evenements', 'POST', corps)          # double clic : la même clé ne crée rien de plus
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(d.db.execute("SELECT COUNT(*) FROM agenda5634 WHERE title=? AND status='actif'", (p['titre'],)).fetchone()[0], 1)
        r = self.call('/api440/m5634/agenda/annuler', 'POST', {'id': cree['evenement_id'], 'portee': 'occurrence'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(d.db.execute('SELECT status FROM agenda5634 WHERE id=?', (cree['evenement_id'],)).fetchone()[0], 'annule')
        r = self.call('/api440/m56122/agenda-ia/proposer', 'POST', {'texte': 'Quels sont mes rendez-vous demain ?'})
        self.assertEqual(json.loads(r['body']), {'agenda': False})
        self.assertFalse([h for h in self.resolus if str(h) not in LOCAUX], self.resolus)

    def test_script_et_feuille_dans_les_pages(self):
        page = self.call('/courriels')['body'].decode()
        self.assertIn('/static/v56122-agenda-ia.js', page)
        self.assertLess(page.index('/static/v567.js'), page.index('/static/v56122-agenda-ia.js'))
        for chemin in ('/static/v56122-agenda-ia.js', '/static/v56122-agenda-ia.css'):
            self.assertTrue(self.call(chemin)['status'].startswith('200'), chemin)
        js = self.call('/static/v56122-agenda-ia.js')['body'].decode()
        self.assertIn("'m5689/agenda/evenements'", js)          # l'inscription passe par la route existante de l'agenda
        self.assertNotIn('innerHTML', js)
        self.assertTrue(re.search(r"addEventListener\('click', intercepter, true\)", js))
        self.assertTrue(ui_helpers)


if __name__ == '__main__':
    unittest.main()

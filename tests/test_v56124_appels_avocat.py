"""5.6.124 (lot 1) : l'assistant appelle l'avocat (mission bloquée, briefing du matin) — ``agent/appels_avocat56124.py``.

Vérifié : réglages par personne (numéro au coffre, jamais réaffiché ; code haché) ; un appel par décision ; contraintes (heures de silence,
présence dans AxiorHub, plafond du jour, délai) ; mode discret (rien avant le code, messagerie = phrase neutre, jamais un nom de client) ;
au téléphone seulement rappel, « dans l'application », plus d'appel aujourd'hui ; transcription sans les chiffres du code. Données
fictives ; aucun appel réel.
"""
from datetime import datetime, timedelta, timezone
import json
import re
import unittest

from agent import appels_avocat56124 as A
from agent.common import Stop
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
NUMERO = '+33100000042'
MIDI = datetime(2026, 12, 16, 11, 0, tzinfo=timezone.utc)      # mercredi, 12 h à Paris


class Base(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        A.ensure_schema(self.d)

    def regler(self, **extra):
        return A.enregistrer(self.d, AVOCATE, {'decision': True, 'briefing': False, 'numero': NUMERO, 'code': '4821', **extra})

    def mission_bloquee(self, ident='a' * 32, titre='Conclusions pour DURAND contre KERVILAC', il_y_a=timedelta(hours=2)):
        from agent import missions567
        missions567.ensure_schema(self.d)
        stamp = (MIDI - il_y_a).isoformat()
        self.d.db.execute('INSERT INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,job_id,ref,created,updated) '
                          "VALUES(?,?,?,?,?,'DOS-001','document','decision','{}','{}','[]',NULL,'',?,?)",
                          (ident, AVOCATE, 'cle-' + ident[:12], 'x', titre, stamp, stamp))
        self.d.db.commit()


class Reglages(Base):
    def test_numero_au_coffre_code_hache_jamais_reaffiches(self):
        with self.assertRaisesRegex(Stop, 'appels124_code_requis'):
            A.enregistrer(self.d, AVOCATE, {'decision': True, 'numero': NUMERO})
        v = self.regler()
        self.assertTrue(v['decision'] and v['code'])
        self.assertNotIn(NUMERO, json.dumps(v))
        brut = json.dumps(self.d.settings(A.CLE + AVOCATE))
        self.assertNotIn(NUMERO, brut)
        self.assertNotIn('4821', re.sub(r'[0-9a-f]{32,}', '', brut))          # hors empreinte et sel, tirés au hasard (5.6.134)
        self.assertEqual(A.numero(self.d, AVOCATE), NUMERO)
        with self.assertRaisesRegex(Stop, 'appels124_numero_invalide'):
            A.enregistrer(self.d, AVOCATE, {'numero': '06 12'})
        with self.assertRaisesRegex(Stop, 'appels124_code_invalide'):
            A.enregistrer(self.d, AVOCATE, {'code': '12'})


class Ordres(Base):
    def test_un_appel_par_decision_et_contraintes(self):
        self.regler()
        self.mission_bloquee()
        self.assertEqual(A.planifier(self.d, MIDI), 1)
        self.assertEqual(A.planifier(self.d, MIDI), 0)               # un seul appel par décision
        nuit = datetime(2026, 12, 16, 21, 30, tzinfo=timezone.utc)   # 22 h 30 à Paris : heures de silence
        self.assertEqual(A.sortants(self.d, nuit), [])
        A.noter_presence(self.d, AVOCATE)                            # la personne est dans AxiorHub
        self.d.setting(A.PRESENCE + AVOCATE, MIDI.isoformat())
        self.assertEqual(A.contraintes(self.d, AVOCATE, MIDI + timedelta(minutes=2)), 'personne active dans AxiorHub')
        self.d.setting(A.PRESENCE + AVOCATE, '')
        out = A.sortants(self.d, MIDI)
        self.assertEqual([o['numero'] for o in out], [NUMERO])
        self.assertEqual(A.sortants(self.d, MIDI + timedelta(minutes=1)), [])   # déjà en cours ; délai entre deux appels

    def test_decision_prise_entre_temps_annule_l_appel(self):
        self.regler()
        self.mission_bloquee()
        A.planifier(self.d, MIDI)
        self.d.db.execute("UPDATE missions_v567 SET state='prepared'")
        self.d.db.commit()
        self.assertEqual(A.sortants(self.d, MIDI), [])
        self.assertEqual(self.d.db.execute('SELECT etat FROM appels124').fetchone()[0], 'annule')

    def test_briefing_a_l_heure_les_jours_choisis(self):
        self.regler(decision=False, briefing=True, heure='11:30', jours=[2])
        self.assertEqual(A.planifier(self.d, MIDI), 1)               # mercredi 12 h ≥ 11 h 30
        self.assertEqual(A.planifier(self.d, MIDI), 0)               # un briefing par jour
        jeudi = MIDI + timedelta(days=1)
        self.assertEqual(A.planifier(self.d, jeudi), 0)              # jeudi non choisi


class Deroule(Base):
    def ordre(self):
        self.regler()
        self.mission_bloquee()
        return A.sortants(self.d, MIDI)[0]['ordre']

    def test_rien_avant_le_code_jamais_un_nom(self):
        o = self.ordre()
        debut = A.derouler(self.d, {'type': 'appel', 'sens': 'sortant', 'ordre': o})
        self.assertEqual(debut[0]['texte'], A.ACCUEIL)
        self.assertEqual(debut[1]['suite'], 'code:1')
        faux = A.derouler(self.d, {'type': 'saisie', 'sens': 'sortant', 'ordre': o, 'suite': 'code:1', 'chiffres': '0000'})
        self.assertIn('incorrect', faux[0]['texte'])
        bon = A.derouler(self.d, {'type': 'saisie', 'sens': 'sortant', 'ordre': o, 'suite': 'code:2', 'chiffres': '4821'})
        dit = ' '.join(x.get('texte', '') for x in bon)
        self.assertIn('attend votre décision', dit)
        for nom in ('DURAND', 'KERVILAC', 'DOS-001'):
            self.assertNotIn(nom, dit)
        fin = A.derouler(self.d, {'type': 'saisie', 'sens': 'sortant', 'ordre': o, 'suite': 'choix', 'chiffres': '1'})
        self.assertEqual(fin[-1]['action'], 'raccrocher')
        self.assertIn('Aucun envoi', fin[0]['texte'])
        row = self.d.db.execute('SELECT etat,issue,transcription FROM appels124 WHERE id=?', (o,)).fetchone()
        self.assertEqual((row['etat'], row['issue']), ('passe', 'rappel_1h'))
        self.assertNotIn('4821', row['transcription'])                # transcription sans les chiffres du code
        self.assertNotIn('0000', row['transcription'])
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM appels124 WHERE etat='a_passer'").fetchone()[0], 1)   # rappel dans une heure

    def test_messagerie_et_code_refuse_phrase_neutre(self):
        o = self.ordre()
        r = A.derouler(self.d, {'type': 'appel', 'sens': 'sortant', 'ordre': o, 'messagerie': True})
        self.assertEqual((r[0]['texte'], r[1]['action']), (A.NEUTRE, 'raccrocher'))
        with self.assertRaisesRegex(Stop, 'appels124_ordre_inconnu'):   # appel terminé : plus aucune consigne
            A.derouler(self.d, {'type': 'appel', 'sens': 'sortant', 'ordre': o})

    def test_plus_d_appel_aujourd_hui(self):
        o = self.ordre()
        A.derouler(self.d, {'type': 'saisie', 'sens': 'sortant', 'ordre': o, 'suite': 'code:1', 'chiffres': '4821'})
        A.derouler(self.d, {'type': 'saisie', 'sens': 'sortant', 'ordre': o, 'suite': 'choix', 'chiffres': '9'})
        self.assertEqual(A.contraintes(self.d, AVOCATE), 'appels suspendus pour aujourd’hui')


class Pont(Base):
    """Le noyau du pont du serveur (``deploy/fonoster/pont/pont_axiorhub.py``) déroule un appel sortant contre AxiorHub (session simulée)."""

    def test_appel_sortant_de_bout_en_bout(self):
        import importlib.util
        from pathlib import Path
        chemin = Path(__file__).resolve().parents[1] / 'deploy' / 'fonoster' / 'pont' / 'pont_axiorhub.py'
        spec = importlib.util.spec_from_file_location('pont124', chemin)
        pont = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pont)
        self.regler()
        self.mission_bloquee()
        d = self.d
        from unittest.mock import patch

        class Client:
            def evenement(self, genre, appel, de, **champs):
                if genre == 'sortants':
                    with patch('agent.appels_avocat56124._maintenant', return_value=MIDI):
                        return {'version': 1, 'appels': A.sortants(d, MIDI), 'enregistrement': False}
                if genre == 'fin':
                    return {'ok': True, 'enregistrement': False}
                actions = A.derouler(d, {'type': genre, **champs})
                return {'version': 1, 'enregistrement': False, 'actions': [dict(x, voix='fonoster') if x['action'] == 'dire' else x for x in actions]}

        class Session:
            def __init__(self):
                self.dit, self.touches = [], ['4821', '2']

            def composer(self, numero):
                self.numero = numero
                return 'humain'

            def dire_texte(self, texte):
                self.dit.append(texte)

            def ecouter(self, source, chiffres, delai, duree_max, invite, fin=''):
                return {'chiffres': self.touches.pop(0)}

            def raccrocher(self):
                self.fini = True
        session = Session()
        ordres = pont.appels_sortants(Client())
        self.assertEqual(len(ordres), 1)
        self.assertEqual(pont.passer(Client(), session, ordres[0]), 'humain')
        self.assertEqual(session.numero, NUMERO)
        self.assertEqual(session.dit[0], A.ACCUEIL)
        self.assertTrue(session.fini)
        self.assertEqual(self.d.db.execute('SELECT issue FROM appels124').fetchone()[0], 'dans_l_application')


class Ecran(Base):
    def test_carte_sans_numero_et_routes(self):
        from agent import assistant_web56124 as W
        self.regler()
        html = W.section_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('M’appeler', html)
        self.assertNotIn(NUMERO, html)
        self.assertIn('Fonoster', html)                              # canal non configuré : dit
        self.assertTrue(W.allowed('assistant', 'POST', 'm56124/appels/enregistrer'))
        self.assertFalse(W.allowed('assistant', 'GET', 'm56124/appels/enregistrer'))
        self.assertFalse(W.allowed('lecteur', 'POST', 'm56124/pilotage/arret'))


if __name__ == '__main__':
    unittest.main()

"""5.6.126 (lots RN et CR) : revue nocturne des dossiers et compte rendu « Cette nuit ».

Recette : dossiers fictifs avec une échéance proche sans acte, une écriture adverse restée sans réponse, un courriel du client sans
réponse, une instance sans diligence depuis 19 mois (droit français) et une instance québécoise équivalente (aucune alerte de
péremption) ; préparations confiées au nom du responsable du dossier, plafond par nuit, un constat jamais préparé deux fois, question
bloquante quand le dossier n'a pas de responsable, réponse en un clic, compte rendu limité aux dossiers lisibles. Aucun modèle, aucun réseau.
"""
from datetime import date, datetime, timezone
import json
import socket
import unittest
from unittest.mock import patch

from agent import revue_nuit56126 as RN
from agent.desk import Desk
from agent.acces5697 import Acteur
import test_agent as fx

AUJ = date(2026, 12, 18)


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


class RevueNuit(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        from agent import dossiers5697, echeances450, delta56100, crm5636, livrables5689, assertions5689, audiences5688
        for m in (dossiers5697, echeances450, delta56100, crm5636, livrables5689, assertions5689, audiences5688):
            for nom in ('ensure_schema', 'schema', 'ensure'):
                f = getattr(m, nom, None)
                if callable(f):
                    try:
                        f(self.d)
                        break
                    except TypeError:
                        continue
        db = self.d.db
        for ident, resp, rg in (('D-ECH', 'avocat1', ''), ('D-ADV', 'avocat1', ''), ('D-CLI', 'avocat1', ''), ('D-PER', 'avocat1', '24/00001'),
                                ('D-QC', 'avocat1', '500-17-000001-241'), ('D-SANS', '', '')):
            db.execute("INSERT INTO dossiers5697(id, cabinet_id, ref, ref_norm, titre, statut, responsable, rg, cree_le, modifie_le) "
                       "VALUES(?,?,?,?,?,'actif',?,?,'2026-01-01','2026-01-01')", (ident, 'cabinet', ident, ident.lower(), 'Dossier ' + ident, resp, rg))
        db.execute("INSERT INTO deadlines450(id, matter, rule_id, start_event, start_date, due, status, origin, act_prepared, created, updated) "
                   "VALUES('e1','D-ECH','conclusions_908','signification','2026-11-01','2026-12-28','confirmee','manuel',0,'x','x')")
        db.execute("INSERT INTO deadlines450(id, matter, rule_id, start_event, start_date, due, status, origin, act_prepared, created, updated) "
                   "VALUES('e2','D-ECH','autre','x','2026-11-01','2026-12-29','confirmee','manuel',1,'x','x')")
        vieux = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
        db.execute("INSERT INTO delta56100_events(cabinet, id, dossier, piece_id, version, baseline_id, etat, created, titre) "
                   "VALUES('cabinet','ev1','D-ADV','p1','v1','b0','a_relire',?, 'Conclusions adverses n° 2')", (vieux,))
        db.execute("INSERT INTO contacts5636(id, kind, category, name, email, created, updated) VALUES('k1','personne','client','Client Fictif','client@exemple.test','x','x')")
        db.execute("INSERT INTO contact_links5636(contact, matter, role, created) VALUES('k1','D-CLI','client','x')")
        db.execute("INSERT INTO work_items(mail_key, state, matter, subject, sender, received) VALUES('m1','needs_action','D-CLI','Où en est mon dossier ?',"
                   "'Client Fictif <client@exemple.test>','2026-12-10T08:00:00+00:00')")
        db.execute("INSERT INTO work_items(mail_key, state, matter, subject, sender, received) VALUES('m2','needs_action','D-CLI','Publicité',"
                   "'autre@exemple.test','2026-12-01T08:00:00+00:00')")
        for mid in ('D-PER', 'D-QC'):
            db.execute("INSERT INTO source_versions5689(version_id, cabinet_id, matter, source_id, sha256, categorie, document_date, importe_le) "
                       "VALUES(?,?,?,?,?,'acte_procedure','2025-05-10','x')", ('sv-' + mid, 'cabinet', mid, 'src-' + mid, 'h-' + mid))
        db.commit()
        self.confies = []

    def droit(self, _desk, dossier):
        return 'CA-QC' if dossier == 'D-QC' else 'FR'

    def confier(self, _desk, owner, role, data):
        self.confies.append((owner, role, data['dossier'], data['texte']))
        return {'mission': 'mi-%d' % len(self.confies)}

    def lancer(self, plafond=10):
        RN.regler(self.d, 'avocat', {'plafond': plafond})
        with patch('agent.trames_defaut56121.droit_de', self.droit), patch('agent.bureau56121.confier', self.confier), \
                patch.object(RN, 'date') as faux:
            faux.today.return_value = AUJ
            faux.fromisoformat = date.fromisoformat
            return RN.job(self.d, {'nuit': AUJ.isoformat()})

    def test_constats_sans_ia(self):
        with patch('agent.trames_defaut56121.droit_de', self.droit):
            constats = {c['cle']: c for c in RN.detecter(self.d, AUJ)}
        self.assertIn('echeance:e1', constats)
        self.assertNotIn('echeance:e2', constats)                        # acte déjà préparé
        self.assertIn('adverse:ev1', constats)
        self.assertIn('client:m1', constats)
        self.assertNotIn('client:m2', constats)                          # pas un courriel du client
        per = [c for c in constats.values() if c['genre'] == 'peremption']
        self.assertEqual([c['dossier'] for c in per], ['D-PER'])         # droit québécois : aucune alerte de péremption
        self.assertIn('2027-05-10', per[0]['constat'])
        self.assertIn('art. 386', per[0]['preuve'])
        self.assertIn('21-19.761', per[0]['preuve'])

    def test_reponse_preparee_efface_le_constat_adverse(self):
        from agent import livrables5689 as LV
        LV.ensure_schema(self.d)
        self.d.db.execute("INSERT INTO prepared_items5689(id, document_id, version_id, matter_id, kind, title, source_service, source_object_id, "
                          "source_version, production_state, created, updated) VALUES('i1','doc','v1','D-ADV','conclusions','Réponse','s','o','1','produced',"
                          "'2026-12-05T00:00:00+00:00','x')")
        self.d.db.commit()
        with patch('agent.trames_defaut56121.droit_de', self.droit):
            self.assertNotIn('adverse:ev1', {c['cle'] for c in RN.detecter(self.d, AUJ)})

    def test_nuit_prepare_au_nom_du_responsable(self):
        with patch.object(self.d, 'enqueue', return_value=77) as enq:
            bilan = self.lancer()
            enq.assert_called_once_with('prepare_draft', {'key': 'm1'}, priority=40, origin='automatic')
        self.assertEqual(bilan['lance'], 3)                              # échéance, écriture adverse, brouillon client
        self.assertEqual(bilan['alerte'], 1)
        self.assertEqual([c[2] for c in self.confies], ['D-ECH', 'D-ADV'])  # échéances d'abord
        self.assertTrue(all(c[0] == 'avocat1' for c in self.confies))
        with patch.object(self.d, 'enqueue', return_value=78):
            again = self.lancer()
        self.assertEqual(again['lance'], 0)                              # jamais préparé deux fois

    def test_plafond(self):
        with patch.object(self.d, 'enqueue', return_value=77):
            bilan = self.lancer(plafond=1)
        self.assertEqual(bilan['lance'], 1)
        self.assertEqual(bilan['non_fait'], 2)
        self.assertEqual(bilan['alerte'], 1)                             # une alerte ne compte pas dans le plafond

    def test_question_sans_responsable_et_reponse(self):
        self.d.db.execute("INSERT INTO deadlines450(id, matter, rule_id, start_event, start_date, due, status, origin, act_prepared, created, updated) "
                          "VALUES('e3','D-SANS','x','x','2026-11-01','2026-12-20','confirmee','manuel',0,'x','x')")
        self.d.db.commit()
        with patch.object(self.d, 'enqueue', return_value=77):
            self.lancer()
        cr = RN.compte_rendu(self.d)
        q = [x for x in cr['questions'] if x['dossier'] == 'D-SANS']
        self.assertEqual(len(q), 1)
        self.assertIn('responsable', json.loads(q[0]['question'])['texte'])
        with patch('agent.acces5697.peut_lire_dossier', return_value=True):
            self.assertEqual(RN.repondre(self.d, 'avocat1', 'avocat', q[0]['id'], 'ecarter'), {'etat': 'ecarte'})
            with self.assertRaises(Exception):
                RN.repondre(self.d, 'avocat1', 'avocat', q[0]['id'], 'ecarter')

    def test_compte_rendu_filtre_et_etat_reel(self):
        with patch.object(self.d, 'enqueue', return_value=None):
            self.lancer()
        with patch('agent.acces5697.peut_lire_dossier', side_effect=lambda _d, _a, dossier: dossier != 'D-PER'):
            cr = RN.compte_rendu(self.d, Acteur('assistant1', 'assistant'))
            html = RN.carte_html(self.d, '/p', 'assistant1', 'assistant')
        self.assertNotIn('D-PER', {x['dossier'] for x in cr['lignes']})
        self.assertIn('Cette nuit', html)
        self.assertIn('Rien n’a été envoyé', html)

    def test_horaire(self):
        RN.regler(self.d, 'avocat', {'heure': 2})
        with patch.object(self.d, 'enqueue', return_value=1) as enq:
            self.assertFalse(RN.schedule(self.d, datetime(2026, 12, 18, 1, 30).timestamp()))
            self.assertTrue(RN.schedule(self.d, datetime(2026, 12, 18, 2, 5).timestamp()))
            self.assertFalse(RN.schedule(self.d, datetime(2026, 12, 18, 3, 0).timestamp()))   # une fois par nuit
            self.assertFalse(RN.schedule(self.d, datetime(2026, 12, 18, 14, 0).timestamp()))
        self.assertEqual(enq.call_count, 1)

    def test_reglages_reserves(self):
        with self.assertRaises(Exception):
            RN.regler(self.d, 'assistant', {'plafond': 3})


if __name__ == '__main__':
    unittest.main()

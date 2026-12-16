"""5.6.122 : Paramètres › Identité du cabinet. La toque, le téléphone, l'adresse, le barreau et la langue de rédaction servent vraiment.

- Une valeur du profil du cabinet qui change est reportée dans le profil de l'avocat (tampon, bordereau de pièces) ; une valeur vide n'efface rien.
- Dans l'autre sens, Démarrer et l'assistant (``pieces510.save_profile``, ``cabinet5631:langue_redaction``) mettent à jour le profil du cabinet
  s'il existe : nouvelle révision, sans boucle, sans erreur quand la table n'existe pas encore.
- La langue de rédaction est donnée aux étapes de rédaction du modèle ; en français, aucune consigne n'est ajoutée.

Données fictives uniquement (DURAND, MARTIN, DOS-001, example.test) ; aucun réseau, aucun modèle appelé.
"""
import json
import unittest
from unittest.mock import patch

from agent import cabinet_profile5689 as cp, guide5631, model, pieces510
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures

ADMIN = 'admin@example.test'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def avocat(self, **valeurs):
        data = {'prenom_avocat': 'Claire', 'nom_avocat': 'DURAND', 'ville_avocat': 'Valbrune', 'numero_toque_avocat': 'A100',
                'adresse_cabinet_avocat': '1 rue Fictive, Valbrune', 'numero_telephone_avocat': 'TEL-FICTIF-1', 'email_avocat': 'durand@example.test'}
        data.update(valeurs)
        return pieces510.save_profile(self.desk, data)

    def regler(self, **valeurs):
        rev = cp.lire(self.desk)['revision']
        return cp.enregistrer(self.desk, ADMIN, 'administrateur', {'revision': rev, **valeurs})

    def profil_cabinet(self):
        row = cp._ligne(self.desk)
        return row['revision'], json.loads(row['data_json'])


class VersAvocat(Base):
    def test_toque_parametres_arrive_sur_le_bordereau(self):
        self.avocat()
        self.regler(toque='B999', telephone='TEL-FICTIF-2', adresse='2 avenue Fictive, Valbrune', barreau='Barreau de Ormont')
        prof = pieces510.profile(self.desk)
        self.assertEqual(prof['numero_toque_avocat'], 'B999')
        self.assertEqual(prof['numero_telephone_avocat'], 'TEL-FICTIF-2')
        self.assertEqual(prof['adresse_cabinet_avocat'], '2 avenue Fictive, Valbrune')
        self.assertEqual(prof['ville_avocat'], 'Ormont')                     # « Barreau de » non doublé sur le tampon
        self.assertEqual((prof['nom_avocat'], prof['email_avocat']), ('DURAND', 'durand@example.test'))   # autres clés gardées
        textes = [t for _, _, t in pieces510.stamp_lines(prof, 3)]
        self.assertIn('Toque n° B999', textes)
        self.assertIn('Avocat au Barreau de Ormont', textes)

    def test_valeur_inchangee_ou_vide_ne_touche_pas_l_avocat(self):
        self.avocat()
        self.regler(toque='B999')
        pieces510.save_profile(self.desk, {**pieces510.profile(self.desk), 'numero_toque_avocat': 'Z1'}, synchroniser=False)
        self.regler(nom_cabinet='Cabinet MARTIN')                            # la toque du cabinet ne change pas : rien n'est reporté
        self.assertEqual(pieces510.profile(self.desk)['numero_toque_avocat'], 'Z1')
        self.regler(telephone='')                                            # vide : n'efface jamais la valeur remplie
        self.assertEqual(pieces510.profile(self.desk)['numero_telephone_avocat'], 'TEL-FICTIF-1')

    def test_langue_parametres_vers_reglage(self):
        self.regler(langue='en')
        self.assertEqual(self.desk.settings(cp.LANGUE_REDACTION, ''), 'en')
        self.regler(langue='fr')
        self.assertEqual(self.desk.settings(cp.LANGUE_REDACTION, ''), 'fr')

    def test_report_impossible_ne_casse_pas_le_profil(self):
        self.avocat()
        with patch.object(pieces510, 'save_profile', side_effect=Stop('essai')):
            out = self.regler(toque='C123')
        self.assertEqual(out['identite']['toque'], 'C123')


class VersCabinet(Base):
    def test_demarrer_met_a_jour_le_profil_existant_sans_boucle(self):
        self.avocat()
        rev, data = self.profil_cabinet()                                     # la reprise crée la révision 1 depuis le profil de l'avocat
        self.assertEqual(data['toque'], 'A100')
        self.avocat(numero_toque_avocat='A200', numero_telephone_avocat='TEL-FICTIF-3')
        rev2, data2 = self.profil_cabinet()
        self.assertEqual(rev2, rev + 1)                                       # une seule révision, pas de rebond
        self.assertEqual((data2['toque'], data2['telephone']), ('A200', 'TEL-FICTIF-3'))
        self.assertEqual(pieces510.profile(self.desk)['numero_toque_avocat'], 'A200')
        self.avocat(numero_toque_avocat='A200', numero_telephone_avocat='TEL-FICTIF-3')   # même valeur : aucune révision
        self.assertEqual(self.profil_cabinet()[0], rev2)

    def test_valeur_vide_n_efface_pas_le_cabinet(self):
        self.avocat()
        self.regler(telephone='TEL-FICTIF-9')
        rev, _ = self.profil_cabinet()
        self.avocat(numero_telephone_avocat='')
        rev2, data = self.profil_cabinet()
        self.assertEqual(data['telephone'], 'TEL-FICTIF-9')
        self.assertEqual(rev2, rev)

    def test_sans_table_aucune_erreur(self):
        self.assertIsNone(self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE name='cabinet_profile5689'").fetchone())
        self.avocat()                                                         # table absente : rien n'est créé, aucune erreur
        self.assertIsNone(self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE name='cabinet_profile5689'").fetchone())
        self.assertEqual(cp.lire(self.desk)['identite']['toque'], 'A100')    # la reprise lit ensuite la valeur
        self.assertFalse(cp.recevoir(self.desk, {'toque': ''}))
        self.assertFalse(cp.recevoir(self.desk, {'langue': 'xx'}))           # langue inconnue : ignorée, sans erreur

    def test_assistant_langue_vers_profil(self):
        rev, data = self.profil_cabinet()
        self.assertEqual(data['langue'], 'fr')
        guide5631._apply_profile(self.desk, ADMIN, {'candidate': {'pref.langue_redaction': 'es'}})
        self.assertEqual(self.desk.settings(cp.LANGUE_REDACTION, ''), 'es')
        rev2, data2 = self.profil_cabinet()
        self.assertEqual((rev2, data2['langue']), (rev + 1, 'es'))
        guide5631._apply_profile(self.desk, ADMIN, {'candidate': {'pref.langue_redaction': 'es'}})   # inchangée : aucune révision
        self.assertEqual(self.profil_cabinet()[0], rev2)


class LangueRedaction(Base):
    def capture(self, stage, cfg):
        m = object.__new__(model.Model)
        m.cfg = cfg
        vus = []

        def complete(messages, *args, **kw):
            vus.append(messages)
            raise Stop('fin_essai')
        m.complete = complete
        with self.assertRaises(Stop):
            m._ask(stage, {'dossier': 'DOS-001'})
        return vus[0][0]['content']

    def test_francais_par_defaut_strictement_inchange(self):
        cfg = {'state_dir': self.f.c['state_dir']}
        self.assertEqual(model.langue_redaction(cfg), 'fr')
        self.assertEqual(model.langue_redaction({}), 'fr')
        for stage in model.REDACTION_DESTINEE:
            self.assertEqual(model.consigne_langue(stage, cfg), '')
        self.assertEqual(self.capture('compose', cfg), model.BASE + model.COMPOSE_PROMPT)
        self.assertEqual(self.capture('act_project', cfg), model.INTERNAL_SAFETY + model.ACT_PROJECT_PROMPT)

    def test_langue_du_profil_dans_la_consigne(self):
        self.regler(langue='en')
        cfg = {'state_dir': self.f.c['state_dir']}
        self.assertEqual(model.langue_redaction(cfg), 'en')
        self.assertEqual(model.langue_redaction({'external_policy_config': cfg}), 'en')   # appel délégué (hybride, secours)
        for stage in ('compose', 'manual_draft', 'act_project', 'document_project'):
            self.assertIn('LANGUE DE RÉDACTION DU CABINET : anglais', self.capture(stage, cfg))
        for stage in ('chat', 'triage', 'verify', 'case_brief'):                       # étapes internes : inchangées
            self.assertNotIn('LANGUE DE RÉDACTION', self.capture(stage, cfg))

    def test_reglage_seul_et_configuration(self):
        self.desk.setting(cp.LANGUE_REDACTION, 'de')                                  # profil du cabinet absent : le réglage suffit
        self.assertEqual(model.langue_redaction({'state_dir': self.f.c['state_dir']}), 'de')
        self.assertEqual(model.langue_redaction({'state_dir': self.f.c['state_dir'], 'langue_redaction': 'es'}), 'es')
        self.assertIn('espagnol', model.consigne_langue('manual_draft', {'langue_redaction': 'es'}))


if __name__ == '__main__':
    unittest.main()

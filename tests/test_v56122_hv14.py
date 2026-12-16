"""5.6.122 (lot HV, HV14) : « Simplicité radicale » — ce qu'AxiorHub a compris, dit d'emblée ; rien à choisir ; un travail interrompu se reprend.

Base locale, aucun réseau, aucun modèle. Données fictives (DOS-001).
- « Prendre en charge » : en tête des choix faits, le travail compris, le droit retenu (dossier, cabinet, deux droits) et, sans IA, ce qui
  reste bloqué (travail conservé) ; aucun choix de modèle, de compétence ni de connecteur sur la page.
- Un travail confié puis interrompu apparaît dans « Travail à reprendre » de son auteur, avec le lien pour le rouvrir.
"""
import unittest

import test_agent as fixtures
from agent import continuite56122 as C, juridiction56120 as J, prise_en_charge56121 as PC
from agent.desk import Desk


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        J.ensure_schema(self.desk)
        PC.ensure_schema(self.desk) if hasattr(PC, 'ensure_schema') else self.desk.db.executescript(PC.SCHEMA)

    def ligne(self, choix, quoi):
        return next((c for c in choix if c['quoi'] == quoi), None)


class Compris(Base):
    def test_travail_compris_et_droit_du_cabinet_en_tete(self):
        r = {'intention': 'reponse', 'cible': '{}', 'dossier': 'DOS-001'}
        choix = PC.choix_hv14(self.desk, r, {}, [{'quoi': 'Style', 'valeur': 'celui du cabinet', 'raison': 'x'}])
        self.assertEqual([c['quoi'] for c in choix], ['Travail compris', 'Droit applicable', 'Style'])
        self.assertEqual(choix[0]['valeur'], 'Préparer ma réponse')
        self.assertEqual(choix[1]['valeur'], J.libelle_affiche(J.droit_cabinet(self.desk)))
        self.assertIn('droit du cabinet', choix[1]['raison'])
        sans = PC.choix_hv14(self.desk, dict(r, dossier=''), {}, [])
        self.assertEqual(self.ligne(sans, 'Droit applicable')['raison'], 'droit du cabinet (aucun dossier)')
        consigne = PC.choix_hv14(self.desk, dict(r, cible='{"consigne": "insister sur les délais"}'), {}, [])
        self.assertEqual(consigne[0]['raison'], 'consigne donnée par vous')

    def test_droit_du_dossier_et_deux_droits(self):
        r = {'intention': 'point', 'cible': '{}', 'dossier': 'DOS-001'}
        autre = next(code for code in J.DROITS_CABINET if code != J.droit_cabinet(self.desk) and J.disponible(self.desk, code))
        self.desk.db.execute('INSERT OR REPLACE INTO juridiction56120_dossiers(matter, droit) VALUES(?, ?)', ('DOS-001', autre))
        self.desk.db.commit()
        d = self.ligne(PC.choix_hv14(self.desk, r, {}, []), 'Droit applicable')
        self.assertEqual((d['valeur'], d['raison']), (J.libelle_affiche(autre), 'droit réglé sur la fiche du dossier'))
        second = J.droit_cabinet(self.desk)
        cols = {c[1] for c in self.desk.db.execute('PRAGMA table_info(juridiction56120_dossiers)')}
        if 'secondaire' not in cols:
            self.skipTest('dossier à deux droits non disponible dans ce schéma')
        self.desk.db.execute('UPDATE juridiction56120_dossiers SET secondaire=? WHERE matter=?', (second, 'DOS-001'))
        self.desk.db.commit()
        d = self.ligne(PC.choix_hv14(self.desk, r, {}, []), 'Droit applicable')
        self.assertIn(' et ', d['valeur'])
        self.assertIn('deux droits', d['raison'])

    def test_sans_ia_ce_qui_reste_bloque(self):
        r = {'intention': 'reponse', 'cible': '{}', 'dossier': 'DOS-001'}
        b = self.ligne(PC.choix_hv14(self.desk, r, {'technique': {'code': 'moteur_ollama_injoignable'}}, []), 'Ce qui reste bloqué')
        self.assertIn('conservé', b['raison'])
        self.assertIsNone(self.ligne(PC.choix_hv14(self.desk, r, {}, []), 'Ce qui reste bloqué'))

    def test_rien_a_choisir_sur_la_page(self):
        h = PC.page_html(self.desk, '/p', {}, 'avocate', 'avocat').lower()
        for technique in ('name="modele"', 'name="model"', 'name="competence"', 'name="skill"', 'name="connecteur"', 'name="mcp"'):
            self.assertNotIn(technique, h)


class Reprise(Base):
    def test_travail_interrompu_dans_travail_a_reprendre(self):
        n = self.desk.now()
        for ident, compte in (('t1', 'avocate'), ('t2', 'autre')):
            self.desk.db.execute("INSERT INTO pec56121_travaux(id,compte,role,intention,dossier,etat,message,cree,maj) VALUES(?,?,?,?,?,?,?,?,?)",
                                 (ident, compte, 'avocat', 'contrat', 'DOS-001', 'interrompu', 'Le travail a été interrompu (redémarrage ou arrêt) : relancez-le.', n, n))
        self.desk.db.commit()
        items, _ = C.elements(self.desk, 'avocate', '/p')
        pec = [x for x in items if x['ref'].startswith('pec:')]
        self.assertEqual(len(pec), 1)
        self.assertEqual(pec[0]['titre'], 'Relire ce contrat')
        self.assertEqual(pec[0]['action']['url'], '/p/prendre-en-charge?travail=t1')
        self.assertEqual([x['ref'] for x in C.elements(self.desk, 'autre', '/p')[0] if x['ref'].startswith('pec:')], ['pec:t2'])


if __name__ == '__main__':
    unittest.main()

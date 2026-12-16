"""5.6.122 (lot HV, HV13) : « Apprentissage du cabinet » — une règle réutilisable a un auteur, un champ, une source et une date de réexamen.

Base locale, aucun réseau, aucun modèle. Données fictives (DOS-001, ZORVAL, KERVILAC).
- Règle retenue depuis « À retenir ? » : fiche posée (auteur, champ, source, réexamen à un an) ; règle ancienne : « à documenter ».
- Fiche complétée par l'avocat (validation des champs, réexamen à venir) ; règle due : « Travail à reprendre ».
- Négociation → proposition de règle du cabinet (formulation expurgée), décidée dans « À retenir ? » ; accord exceptionnel et limite : jamais.
- Correction proposée par la relecture adverse et réécrite par l'avocat : transmise aux corrections répétées.
"""
from datetime import date
import io
import json
import unittest
from unittest.mock import patch

import test_agent as fixtures
from agent import apprentissage56122 as A, continuite56122, learning410, memoire5688, negociation56122 as N
from agent.common import Stop
from agent.desk import Desk

AVOCAT = ('avocate', 'avocat')
ADMIN = ('avocate', 'administrateur')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        memoire5688.ensure_schema(self.desk)
        learning410.ensure_schema(self.desk)

    def regle_retenue(self, fil='corr:abc', texte='Écrire « Maître » plutôt que « Me » en tête de lettre.'):
        ident = memoire5688.proposer_regle(self.desk, 'avocate', 'cabinet', texte, fil, fil)
        memoire5688.decider(self.desk, 'avocate', 'administrateur', ident, 'retenir')
        cible = self.desk.db.execute('SELECT cible FROM memoire5688 WHERE id=?', (ident,)).fetchone()[0]
        return 'r:' + cible.split(':', 1)[1]


class Fiches(Base):
    def test_fiche_posee_a_la_retenue(self):
        ref = self.regle_retenue()
        f = A.fiche(self.desk, ref)
        self.assertEqual(f['auteur'], 'avocate')
        self.assertEqual(f['champ'], 'Rédaction (tous documents)')
        self.assertTrue(f['source'].startswith('Corrections répétées'))
        ecart = (date.fromisoformat(f['reexamen']) - date.fromisoformat(f['cree_le'][:10])).days
        self.assertIn(ecart, (364, 365, 366))                                                 # un an (fuseau du poste près)

    def test_regle_ancienne_a_documenter_puis_documentee(self):
        rid = learning410.save_rule(self.desk, 'cabinet', '', 'all', 'style', 'Dater chaque courrier en toutes lettres.', 'manual', '')['id']
        out = A.completer_retenu(self.desk, {'actives': [{'id': 'r:%d' % rid, 'portee': 'cabinet', 'etat': 'active'}], 'retirees': []})
        x = out['actives'][0]
        self.assertTrue(x['a_documenter'])
        self.assertIn('À documenter', A.fiche_html(x, '/p'))
        with self.assertRaises(Stop) as ex:
            A.documenter(self.desk, AVOCAT, 'r:%d' % rid, 'x', '', '2001-01-01')
        self.assertEqual(sorted(ex.exception.champs), ['champ', 'reexamen', 'source'])
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            A.documenter(self.desk, ('assistante', 'assistant'), 'r:%d' % rid, 'Courriers', 'Usage du cabinet', '2030-01-01')
        with self.assertRaisesRegex(Stop, 'apprentissage_regle_introuvable'):
            A.documenter(self.desk, AVOCAT, 'r:999999', 'Courriers', 'Usage du cabinet', '2030-01-01')
        A.documenter(self.desk, AVOCAT, 'r:%d' % rid, 'Courriers aux clients', 'Usage du cabinet, réunion du 1er décembre 2026', '2030-01-01')
        x = A.completer_retenu(self.desk, {'actives': [{'id': 'r:%d' % rid, 'portee': 'cabinet', 'etat': 'active'}], 'retirees': []})['actives'][0]
        h = A.fiche_html(x, '/p')
        self.assertIn('Retenue par avocate', h)
        self.assertIn('Réexamen le 2030-01-01', h)
        audit = json.dumps([list(r) for r in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertNotIn('toutes lettres', audit)

    def test_reexamen_du_dans_travail_a_reprendre(self):
        ref = self.regle_retenue()
        self.desk.db.execute("UPDATE hv13_fiches SET reexamen='2020-01-01' WHERE ref=?", (ref,))
        self.desk.db.commit()
        items, _ = continuite56122.elements(self.desk, 'avocate', '/p')
        r = [x for x in items if x['genre'] == 'reexamen']
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]['action']['url'], '/p/ce-que-je-retiens')
        x = A.completer_retenu(self.desk, {'actives': [{'id': ref, 'portee': 'cabinet', 'etat': 'active'}], 'retirees': []})['actives'][0]
        self.assertTrue(x['reexamen_du'])
        self.assertIn('À réexaminer', A.fiche_html(x, '/p'))
        learning410.set_rule_status(self.desk, ref[2:], 'archived')                     # règle retirée : plus de rappel
        self.assertEqual([x for x in continuite56122.elements(self.desk, 'avocate', '/p')[0] if x['genre'] == 'reexamen'], [])

    def test_page_des_preferences(self):
        ref = self.regle_retenue()
        from agent import preferences_web56121 as W
        with patch.object(W.pm, '_droits', return_value={'valider': True}):
            h = W.retenu_html(self.desk, '/p', 'avocate', 'administrateur')
        self.assertIn('Retenue par avocate', h)
        self.assertIn('data-d97-api="m56122/apprentissage/documenter"', h)
        self.assertIn('value="%s"' % ref, h)


class Negociation(Base):
    def setUp(self):
        super().setUp()
        self.mid = 'DOS-001'

    def test_promouvoir_un_refus_puis_retenir(self):
        p = N.noter(self.desk, AVOCAT, self.mid, 'refus', 'Pénalités', 'Pas de pénalité supérieure à 5 000 € par mois de retard.')['id']
        with self.assertRaises(Stop) as ex:
            A.promouvoir(self.desk, AVOCAT, self.mid, p, '')
        self.assertIn('champ', ex.exception.champs)
        r = A.promouvoir(self.desk, AVOCAT, self.mid, p, 'contrats de prestation')
        prop = self.desk.db.execute('SELECT texte, portee, etat FROM memoire5688 WHERE id=?', (r['proposition'],)).fetchone()
        self.assertEqual((prop['portee'], prop['etat']), ('cabinet', 'proposee'))           # rien n'est appliqué avant la décision
        self.assertIn('En négociation (contrats de prestation) : refuser', prop['texte'])
        self.assertNotIn('5 000', prop['texte'])                                              # données du dossier retirées
        with self.assertRaisesRegex(Stop, 'apprentissage_deja_propose'):
            A.promouvoir(self.desk, AVOCAT, self.mid, p, 'contrats de prestation')
        memoire5688.decider(self.desk, 'avocate', 'administrateur', r['proposition'], 'retenir')
        cible = self.desk.db.execute('SELECT cible FROM memoire5688 WHERE id=?', (r['proposition'],)).fetchone()[0]
        f = A.fiche(self.desk, 'r:' + cible.split(':', 1)[1])
        self.assertEqual(f['champ'], 'contrats de prestation')
        self.assertTrue(f['source'].startswith('Négociation d’un dossier du cabinet'))
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertNotIn('pénalité', audit.lower())

    def test_accord_et_limite_restent_au_dossier(self):
        for nature in ('accord', 'limite'):
            p = N.noter(self.desk, AVOCAT, self.mid, nature, 'Délai', 'Délai de paiement exceptionnel de 90 jours.')['id']
            with self.assertRaisesRegex(Stop, 'apprentissage_non_promouvable'):
                A.promouvoir(self.desk, AVOCAT, self.mid, p, 'contrats')
        p = N.noter(self.desk, AVOCAT, self.mid, 'refus', 'x', 'Clause de non-concurrence mondiale illimitée.')['id']
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            A.promouvoir(self.desk, ('assistante', 'assistant'), self.mid, p, 'contrats')


class Relecture(Base):
    def test_correction_reecrite_transmise(self):
        with patch('agent.corrections56119.apprendre', return_value={'corrections': 1}) as appris:
            A.correction_relecture(self.desk, 'avocate', 'DOS-001', 'Total : 3 500 €', 'Total : 3 500 € hors taxes', 'ra:1:2')
            A.correction_relecture(self.desk, 'avocate', 'DOS-001', 'Total : 3 500 €', 'Total :  3 500 €', 'ra:1:3')   # même texte : rien
        self.assertEqual(appris.call_count, 1)
        self.assertEqual(appris.call_args[0][3], 'relecture_adverse')
        with patch('agent.corrections56119.apprendre', side_effect=RuntimeError('panne')):
            self.assertIsNone(A.correction_relecture(self.desk, 'avocate', 'DOS-001', 'a b c', 'a b d', 'ra:1:4'))   # jamais bloquant


class Routes(Base):
    def test_routes(self):
        import test_v56106_envoi as T
        rid = learning410.save_rule(self.desk, 'cabinet', '', 'all', 'style', 'Règle fictive de rédaction.', 'manual', '')['id']

        def appel(route, corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = A.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', A.PREFIXE + route, {}, 'POST')
            return out['status'][:3], json.loads(out['body'])
        corps = {'ref': 'r:%d' % rid, 'champ': 'Courriers', 'source': 'Usage du cabinet', 'reexamen': '2030-01-01'}
        self.assertEqual(appel('documenter', corps, role='assistant')[0], '403')
        self.assertEqual(appel('documenter', corps, csrf='faux')[0], '403')
        self.assertEqual(appel('documenter', corps)[0], '200')
        s, r = appel('documenter', dict(corps, reexamen='2000-01-01'))
        self.assertEqual((s, list(r['champs'])), ('422', ['reexamen']))
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('avocat', 'POST', '/api440/m56122/apprentissage/documenter'))
        self.assertFalse(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/apprentissage/documenter'))


if __name__ == '__main__':
    unittest.main()

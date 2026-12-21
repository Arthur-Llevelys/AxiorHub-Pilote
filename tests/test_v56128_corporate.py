"""5.6.128 (P13) : Corporate — aperçu des actes avant production (sans écriture), pièces et formalités, parcours guidé.

Base temporaire réelle ; société fictive (ZORVAL SAS, Valbrune) ; aucun réseau, aucun modèle.
"""
from pathlib import Path
import unittest

from agent import corporate5636 as CO, corporate56128 as C8
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

ROOT = Path(__file__).resolve().parents[1]


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        CO.schema(self.d)
        self.cid = CO.company_save(self.d, {'denomination': 'ZORVAL SAS', 'forme': 'SAS', 'capital': '10000', 'siege': '1 rue Fictive, 69002 Valbrune',
                                            'siren': '123456789', 'rcs': 'Valbrune'})['id']

    def compte(self):
        return {t: self.d.db.execute('SELECT COUNT(*) FROM %s' % t).fetchone()[0] for t in ('operations5636', 'decisions5636', 'officers5636')}


class Apercu(Base):
    def test_P13_apercu_sans_aucune_ecriture(self):
        avant = self.compte()
        a = CO.api_post(self.d, 'corporate/apercu', {'kind': 'siege', 'company': self.cid, 'nouveau_siege': '2 avenue Fictive, 69003 Valbrune',
                                                     'date_effet': '2027-01-15', 'organe': 'assemblee', 'ville': 'Valbrune'}, 'cabinet')
        self.assertEqual([x['acte'] for x in a['actes']], ['decision_siege', 'annonce_siege', 'pouvoir_inpi'])
        texte = '\n'.join(a['actes'][0]['lignes'])
        self.assertIn('ZORVAL SAS', texte)
        self.assertIn('2 avenue Fictive', texte)
        self.assertIn('Rien n’a été enregistré ni produit', a['message'])
        self.assertEqual(self.compte(), avant)                                          # ni opération, ni décision, ni dirigeant
        self.assertEqual(CO.company(self.d, self.cid)['siege'], '1 rue Fictive, 69002 Valbrune')
        self.assertGreaterEqual(a['a_completer'], 1)                                    # les mentions manquantes sont comptées

    def test_P13_nouveau_dirigeant_derive_sans_ecriture(self):
        a = C8.apercu(self.d, {'kind': 'dirigeant', 'company': self.cid, 'fonction': 'Président', 'motif': 'demission', 'entrant_prenom': 'Claire',
                               'entrant_nom': 'Durand', 'date_effet': '2027-02-01', 'organe': 'assemblee'})
        self.assertIn('Claire DURAND', '\n'.join(a['actes'][0]['lignes']))
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM officers5636').fetchone()[0], 0)

    def test_P13_modele_du_cabinet_dit_et_creation_refusee(self):
        self.d.setting(CO.SETTINGS_TEMPLATES, {'decision_siege': 'local:%s.docx' % ('0' * 32)})
        a = C8.apercu(self.d, {'kind': 'siege', 'company': self.cid, 'nouveau_siege': 'x'})
        self.assertTrue(a['actes'][0]['cabinet'])
        self.assertEqual(a['actes'][0]['lignes'], [])
        with self.assertRaisesRegex(Stop, 'apercu_creation_indisponible'):
            C8.apercu(self.d, {'kind': 'creation', 'company': ''})


class Ecran(Base):
    def test_P13_formulaire_pieces_apercu_et_parcours(self):
        html = CO.operation_form(self.d, '/p', CO.company(self.d, self.cid), 'siege', {})
        for attendu in ('Pièces à joindre et formalités', 'Justificatif de jouissance du nouveau local', 'data-co128-apercu', 'v56128-corporate.js',
                        'Enregistrer et préparer les actes'):
            self.assertIn(attendu, html)
        self.assertNotIn('data-co128-apercu', CO.operation_form(self.d, '/p', {'id': '', 'forme': 'SAS', 'siege': ''}, 'creation', {}))
        js = (ROOT / 'agent' / 'static' / 'v56128-corporate.js').read_text(encoding='utf-8')
        for attendu in ('Question ', 'Tout afficher', 'déjà connue (fiche de la société)', "'/api440/m5636/corporate/apercu'", "ev.key !== 'Enter'"):
            self.assertIn(attendu, js)
        from agent import web440, web5636
        self.assertEqual(web440.STATIC['/static/v56128-corporate.js'], 'text/javascript')
        self.assertTrue(web5636.allowed('assistant', 'corporate/apercu'))
        for kind in CO.OPERATIONS:
            self.assertTrue(C8.PIECES.get(kind), kind)                                 # une liste de repères pour chaque opération


if __name__ == '__main__':
    unittest.main()

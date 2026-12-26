"""5.6.134 (lot EQ) : une pièce arrive ou un montant change — seules les phrases touchées sont corrigées. IA simulée, dossier fictif."""
import json
import unittest

from agent import equipe134 as Q, equipe_maj134 as Y
from agent.common import Stop
from agent.index import DocumentIndex
import test_v5648 as t48
import test_v56134_equipe as base
from test_v56134_equipe import IA, MID

LETTRE = '## Mise en demeure\n\nLe congé du 3 mars 2026 prend fin le 3 septembre 2026.\n\nLe loyer est de 1 250 € par mois.\n\nNous vous demandons de payer sous huit jours.'
AVENANT = 'Avenant au bail. À compter du 1er avril 2026, le loyer est porté à 1 300 € par mois. ' + 'Les autres clauses restent inchangées. ' * 5


class MiseAJour(base.Socle):
    confier, fil, tache, faire = (getattr(base.Travailler, n) for n in ('confier', 'fil', 'tache', 'faire'))

    def setUp(self):
        super().setUp()
        IA.gestes['redaction'] = LETTRE
        self.composer('lecteur', 'redacteur')
        self.discussion = self.confier()
        self.assertEqual('done', self.faire()['status'])
        self.ident = self.d.db.execute('SELECT id FROM equipes134_travaux').fetchone()[0]
        IA.appels = []

    def piece(self, nom, texte, version='e9'):
        idx = DocumentIndex(self.f.c['state_dir'])
        chemin = '/Dossiers/DEMO/' + nom
        idx.put_source(MID, chemin, texte, version, '2026-10-02')
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (MID, chemin, version, '2026-10-02', texte, ''))
        idx.db.commit()
        idx.db.close()

    def lancer(self, precision=''):
        return Y.lancer(self.d, 'cabinet', MID, self.ident, precision)

    def contenu(self, ident):
        return json.loads(self.d.db.execute('SELECT contenu FROM equipes134_travaux WHERE id=?', (ident,)).fetchone()[0])

    def test_rien_n_a_change(self):
        self.assertEqual([], Y.a_mettre_a_jour(self.d, 'cabinet', MID))
        with self.assertRaises(Stop) as refus:
            self.lancer()
        self.assertEqual('equipe134_maj_rien', str(refus.exception))
        self.assertEqual([], [x for x in Q.suivi(self.d, 'cabinet', MID)])

    def test_piece_nouvelle_seules_les_phrases_touchees(self):
        self.piece('Avenant.pdf', AVENANT)
        self.assertEqual([1], [x['nouvelles'] for x in Y.a_mettre_a_jour(self.d, 'cabinet', MID)])
        self.assertEqual([], Y.a_mettre_a_jour(self.d, 'avocat1', MID))
        neuf = self.lancer()
        self.assertEqual([], Y.a_mettre_a_jour(self.d, 'cabinet', MID), 'une mise à jour à la fois')
        with self.assertRaises(Stop) as refus:
            self.lancer()
        self.assertEqual('equipe134_maj_en_cours', str(refus.exception))
        self.assertIn('Avenant.pdf', self.fil(self.discussion)[-1])
        IA.gestes['retouches'] = lambda t: json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Le loyer est de 1 250 € par mois.', 'texte': 'Le loyer est de 1 300 € par mois.'}] if 'est arrivée ou a changé' in t else []})
        self.assertEqual('done', self.faire()['status'])
        rendu = self.fil(self.discussion)[-1]
        document = rendu.split('Équipe')[0].split('Projets AxiorHub')[0]
        self.assertIn('Le loyer est de 1 300 € par mois.', document)
        self.assertIn('Le congé du 3 mars 2026 prend fin le 3 septembre 2026.', document)
        self.assertNotIn('Le loyer est de 1 250 €', document)
        self.assertIn('Phrases changées : 1.', rendu)
        self.assertFalse(any(s in ('lecteur', 'redaction') for s, *_ in IA.appels), 'rien n’est relu ni réécrit en entier')
        demande = next(t for s, _, _, t in IA.appels if s == 'retouches')
        self.assertIn('« Avenant.pdf » est arrivée', demande)
        self.assertEqual('P1', self.contenu(neuf)['base']['reperes']['/Dossiers/DEMO/Bail.pdf'], 'une pièce garde son numéro')
        self.assertEqual('P2', self.contenu(neuf)['base']['reperes']['/Dossiers/DEMO/Avenant.pdf'])
        self.assertNotIn('base', self.contenu(self.ident), 'la suite part de la dernière version')
        self.assertEqual([], Y.a_mettre_a_jour(self.d, 'cabinet', MID))
        self.assertNotIn('maj', json.loads(self.d.db.execute('SELECT equipe FROM equipes134_travaux WHERE id=?', (neuf,)).fetchone()[0]))

    def test_montant_corrige_par_l_avocat(self):
        self.lancer('Le loyer est de 1 280 € par mois, le bail contient une erreur.')
        IA.gestes['retouches'] = lambda t: json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Le loyer est de 1 250 € par mois.', 'texte': 'Le loyer est de 1 280 € par mois.'}] if 'L’avocat précise' in t else []})
        self.faire()
        self.assertIn('Le loyer est de 1 280 € par mois.', self.fil(self.discussion)[-1])

    def test_une_somme_inventee_est_ecartee(self):
        self.piece('Avenant.pdf', AVENANT)
        self.lancer()
        IA.gestes['retouches'] = json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Le loyer est de 1 250 € par mois.', 'texte': 'Le loyer est de 1 475 € par mois.'}]})
        self.faire()
        self.assertNotIn('Le loyer est de 1 475 €', self.fil(self.discussion)[-1])
        self.assertIn('Ces changements ne modifient aucune phrase', self.fil(self.discussion)[-1])

    def test_piece_sans_effet_ne_refait_pas_le_document(self):
        self.piece('Plan.pdf', 'Plan des locaux loués, sans aucune somme ni date. ' * 4)
        self.lancer()
        self.faire()
        rendu = self.fil(self.discussion)[-1]
        self.assertTrue(rendu.startswith('Ces changements ne modifient aucune phrase'), rendu[:200])
        self.assertNotIn('Projets AxiorHub/', rendu)

    def test_droits_et_effacement(self):
        for owner, dossier in (('avocat1', MID), ('cabinet', 'DOS-999')):
            with self.assertRaises(Stop):
                Y.lancer(self.d, owner, dossier, self.ident, 'Le loyer est de 1 280 €.')
        cookie = self.admin_cookie()
        r = self.call('/api440/m56134/equipe/actualiser', 'POST', {'id': self.ident, 'dossier': MID}, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})
        self.assertEqual(('422', 'equipe134_maj_rien'), (r['status'][:3], json.loads(r['body'])['error']))
        self.assertNotEqual('200', self.request('/api440/m56134/equipe/actualiser', 'POST', {'id': self.ident, 'dossier': MID}, cookie=cookie)['status'][:3])
        Q.oublier(self.d, self.discussion)
        with self.assertRaises(Stop):
            self.lancer('Le loyer est de 1 280 €.')

    def test_changements_constates_sur_les_textes(self):
        self.assertEqual([('Le loyer est de 10 €.', 'Le loyer est de 12 €.')], Y.changements('Bonjour. Le loyer est de 10 €. Merci.', 'Bonjour. Le loyer est de 12 €. Merci.'))
        self.assertEqual([], Y.changements('Même texte. Fin.', 'Même texte.\n\nFin.'))


del base.Travailler, base.Composer, base.Ecran, base.Phrase      # leurs essais ont leur module


if __name__ == '__main__':
    unittest.main()

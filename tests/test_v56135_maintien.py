"""5.6.135 — décision de l'avocat sur une règle grave : suivre, ou maintenir malgré l'alerte. Dossier fictif, IA simulée."""
import json
import unittest
from unittest.mock import patch

from agent import alje135 as J, approfondi133 as A, maintien135 as D
from agent.common import Stop
from agent.desk import Desk
import test_v56133_approfondi as T

AVOCAT = ('avocate', 'avocat')
MOTIF = 'Accord écrit du confrère sur la compétence.'
ALERTE = {'id': 'PRO-04', 'niveau': 'critique', 'titre': 'Litige né du contrat de travail', 'passage': 'salarié', 'probleme': 'Le débiteur est salarié.', 'regle': 'Le conseil de prud’hommes est seul compétent.',
          'source': 'article L1411-4 du Code du travail', 'conditions': ['Un contrat de travail existe.'], 'suivie': True, 'maintenu': False, 'a_confirmer': '', 'proposition': 'x', 'bloque': True}


class Decision(T.t48.Base):
    def setUp(self):
        super().setUp()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.fil = 'f' * 32
        self.mots = []
        for cible, par in (('agent.fils134.dire', self._dire), ('agent.approfondi133._word', self._word)):
            p = patch(cible, par)
            p.start()
            self.addCleanup(p.stop)

    def _dire(self, desk, fil, texte, sources=(), patience=(), dater=True):
        self.mots.append(texte)
        return 900 + len(self.mots)

    def _word(self, desk, row, question, texte, owner):
        self.words = getattr(self, 'words', []) + [texte]
        return 'Document Word à relire : /x.docx'

    def suspendre(self, *alertes, args=None, reponse=11):
        etat = D.retenir(self.d, {'matter': T.MID, 'auteur': 'avocate', 'fil133': self.fil, 'message133': 10, **(args or {})}, self.fil, 10, reponse, 'Rédige l’assignation', 'Texte du projet.', {'alje135': [dict(a) for a in alertes]})
        r = self.d.db.execute('SELECT id FROM decisions135 WHERE reponse=?', (reponse,)).fetchone()
        return etat, r and r['id']

    def decider(self, ident, choix, compte=AVOCAT, **plus):
        return D.decider(self.d, *compte, {'id': ident, 'dossier': T.MID, 'choix': choix, **plus})

    def refus(self, code, *a, **k):
        with self.assertRaises(Stop) as c:
            self.decider(*a, **k)
        self.assertEqual(str(c.exception), code)

    def travaux(self):
        return [json.loads(x['args']) for x in self.d.db.execute("SELECT args FROM jobs WHERE kind='travail133' ORDER BY id")]

    def test_sans_alerte_rien_n_est_garde(self):
        self.assertEqual(D.retenir(self.d, {}, self.fil, 1, 2, 'q', 't', {'alje135': [{**ALERTE, 'bloque': False}]}), '')
        self.assertFalse(D._existe(self.d))      # noqa: SLF001

    def test_maintenir_demande_un_motif_et_une_lecture(self):
        etat, ident = self.suspendre(ALERTE)
        self.assertEqual(etat, 'attente')
        self.refus('maintien135_motif', ident, 'maintenir', motif='oui', lu=True)
        self.refus('maintien135_lu', ident, 'maintenir', motif=MOTIF)
        self.refus('maintien135_lu', ident, 'maintenir', motif=MOTIF, lu='true')
        self.refus('maintien135_choix', ident, 'forcer')
        self.refus('maintien135_role', ident, 'maintenir', ('avocate', 'assistant'), motif=MOTIF, lu=True)
        self.refus('maintien135_introuvable', ident, 'maintenir', ('autre', 'avocat'), motif=MOTIF, lu=True)
        self.assertEqual((self.travaux(), getattr(self, 'words', [])), ([], []))

    def test_maintien_contre_un_projet_conforme_fait_reecrire(self):
        _, ident = self.suspendre(ALERTE)
        r = self.decider(ident, 'maintenir', motif=MOTIF, lu=True)
        v = r['maintien']
        self.assertEqual((v['etat'], v['motif'], v['par'], v['decider']), ('maintenue', MOTIF, 'avocate', False))
        self.assertEqual((v['alertes'][0]['conditions'], v['alertes'][0]['probleme']), (ALERTE['conditions'], ALERTE['probleme']))      # toujours consultables
        t = self.travaux()
        self.assertEqual((len(t), t[0]['maintien135'], t[0]['message133']), (1, ident, 10))
        self.assertEqual(D.regles_maintenues(self.d, t[0]), {'PRO-04'})
        self.assertEqual(D.regles_maintenues(self.d, {**t[0], 'fil133': 'autre'}), frozenset())
        self.assertFalse(hasattr(self, 'words'))
        self.refus('maintien135_deja', ident, 'maintenir', motif=MOTIF, lu=True)
        self.assertEqual(len(self.travaux()), 1)
        # la réponse réécrite garde l'alerte et la décision, même si l'IA n'a plus rien signalé
        self.assertEqual(D.retenir(self.d, {**t[0], 'auteur': 'avocate'}, self.fil, 10, 12, 'q', 'Texte réécrit.', {})
                         , 'maintenue')
        neuf = self.d.db.execute('SELECT * FROM decisions135 WHERE reponse=12').fetchone()
        self.assertEqual((neuf['motif'], neuf['par']), (MOTIF, 'avocate'))
        # une autre règle grave suspend de nouveau : le maintien ne vaut que pour ce qui a été montré
        self.assertEqual(self.suspendre({**ALERTE, 'id': 'REC-07'}, args={'maintien135': ident}, reponse=13)[0], 'attente')

    def test_maintien_d_un_projet_qui_ecarte_deja_la_regle(self):
        _, ident = self.suspendre({**ALERTE, 'suivie': False})
        self.decider(ident, 'maintenir', motif=MOTIF, lu=True)
        self.assertEqual((self.words, self.travaux()), (['Texte du projet.'], []))      # l'acte ne porte ni alerte ni motif
        self.assertIn('sans validation juridique', self.mots[0])

    def test_suivre_la_regle(self):
        _, ident = self.suspendre(ALERTE)
        self.assertEqual(self.decider(ident, 'suivre')['maintien']['etat'], 'suivie')
        self.assertEqual((self.words, self.travaux()), (['Texte du projet.'], []))
        _, ident = self.suspendre({**ALERTE, 'suivie': False}, reponse=14)
        self.decider(ident, 'suivre')
        self.assertEqual(len(self.travaux()), 1)
        self.assertEqual(D.regles_maintenues(self.d, self.travaux()[0]), frozenset())
        self.assertEqual(len(self.words), 1)

    def test_word_en_echec_la_decision_n_est_pas_prise(self):
        _, ident = self.suspendre(ALERTE)
        with patch('agent.approfondi133._word', lambda *a: A.tr(A.MESSAGES['word_echec'])):
            self.refus('maintien135_word', ident, 'suivre')
        self.assertEqual(self.decider(ident, 'suivre')['maintien']['etat'], 'suivie')

    def test_mise_en_file_en_echec_la_decision_n_est_pas_prise(self):
        _, ident = self.suspendre(ALERTE)
        with patch.object(type(self.d), 'enqueue', side_effect=Stop('ia_en_pause')):
            self.refus('ia_en_pause', ident, 'maintenir', motif=MOTIF, lu=True)
        self.assertEqual(self.d.db.execute('SELECT etat,motif FROM decisions135').fetchone()[:], ('attente', ''))

    def test_les_autres_suspensions_ne_sont_pas_levees(self):
        D.retenir(self.d, {'matter': T.MID, 'auteur': 'avocate', 'fil133': self.fil, 'message133': 10}, self.fil, 10, 11, 'q', 'Texte.', {'alje135': [dict(ALERTE)], 'verrou135': {'word': False, 'autres_ok': False}})
        ident = self.d.db.execute('SELECT id FROM decisions135').fetchone()['id']
        r = self.decider(ident, 'suivre')
        self.assertIn('autres points', r['message'])
        self.assertEqual((getattr(self, 'words', []), self.travaux()), ([], []))

    def test_je_maintiens_ecrit_seul_renvoie_a_la_decision(self):
        self.assertIsNone(D.reponse_breve(self.d, self.fil, 'Je maintiens.'))
        self.suspendre(ALERTE)
        self.assertIn('sous la réponse suspendue', D.reponse_breve(self.d, self.fil, 'Je maintiens.'))
        self.assertIsNone(D.reponse_breve(self.d, self.fil, 'Quel est le délai ?'))
        self.assertIsNone(D.reponse_breve(self.d, 'autre', 'Je maintiens.'))

    def test_sous_la_reponse_lisible_seulement(self):
        self.suspendre(ALERTE)
        items = [{'id': 11, 'role': 'assistant', 'masque': False}, {'id': 10, 'role': 'user', 'masque': False}]
        D.completer(self.d, items, *AVOCAT)
        self.assertTrue(items[0]['maintien']['decider'])
        self.assertNotIn('maintien', items[1])
        cache = [{'id': 11, 'role': 'assistant', 'masque': True}]
        D.completer(self.d, cache, *AVOCAT)
        self.assertNotIn('maintien', cache[0])
        D.completer(self.d, items, 'autre', 'avocat')
        self.assertFalse(items[0]['maintien']['decider'])

    def test_discussion_effacee_la_trace_reste_sans_texte(self):
        _, ident = self.suspendre(ALERTE)
        self.suspendre({**ALERTE, 'id': 'X'}, reponse=15)
        self.decider(ident, 'maintenir', motif=MOTIF, lu=True)
        D.oublier(self.d, self.fil)
        r = self.d.db.execute('SELECT * FROM decisions135').fetchall()
        self.assertEqual((len(r), r[0]['motif'], r[0]['texte'], r[0]['question'], r[0]['travail']), (1, MOTIF, '', '', '{}'))
        self.assertNotIn('salarié', r[0]['alertes'].replace('né du contrat', ''))

    def test_droits_de_la_route(self):
        self.assertTrue(D.allowed('avocat', 'POST', 'm56135/maintien/decider'))
        for role, methode, route in (('assistant', 'POST', 'decider'), ('avocat', 'GET', 'decider'), ('avocat', 'POST', 'autre'), ('client', 'POST', 'decider')):
            self.assertFalse(D.allowed(role, methode, 'm56135/maintien/' + route))


class DeBoutEnBout(T.Discussion):
    """Demande, travail suspendu, maintien motivé, travail réécrit : la règle écartée est connue du second passage, et de lui seul."""

    def test_du_travail_suspendu_au_word(self):
        fil = self.poser('Rédige la mise en demeure à envoyer au locataire')
        vus, ranges = [], []

        def chat(desk, args, *a, **k):
            ecartees = J.MAINTENUES.get()
            vus.append(ecartees)
            bloque = 'PRO-04' not in ecartees
            return {'answer': 'Projet fictif de mise en demeure.', 'sources': [], 'travail133': True, 'alje135': [{**ALERTE, 'bloque': bloque, 'maintenu': not bloque}], 'verrou135': {'word': not bloque, 'autres_ok': True}}

        def executer():
            with patch('agent.workspace.chat', chat), patch('agent.model.Model', T.IA), patch('agent.dav.DAV'), \
                    patch('agent.ordalie56113.ranger_fichier', lambda desk, row, nom, octets, owner, **k: ranges.append(octets) or {'chemin': '/x/' + nom}):
                return A.executer(self.d, self.travail())
        self.assertEqual(executer()['status'], 'done')
        r = self.d.db.execute('SELECT * FROM decisions135').fetchone()
        self.assertEqual((r['etat'], r['pret'], ranges), ('attente', 1, []))
        D.decider(self.d, r['owner'], 'avocat', {'id': r['id'], 'dossier': T.MID, 'choix': 'maintenir', 'motif': MOTIF, 'lu': True})
        self.assertEqual(executer()['status'], 'done')
        self.assertEqual((vus, J.MAINTENUES.get()), ([frozenset(), frozenset({'PRO-04'})], frozenset()))
        self.assertEqual(len(ranges), 1)
        with T.zipfile.ZipFile(T.io.BytesIO(ranges[0])) as z:
            acte = z.read('word/document.xml').decode()
        for interne in (MOTIF, 'Maintien malgré alerte', 'prud’hommes'):
            self.assertNotIn(interne, acte)
        neuf = self.d.db.execute('SELECT * FROM decisions135 ORDER BY reponse DESC').fetchone()
        self.assertEqual((neuf['etat'], neuf['motif'], neuf['fil']), ('maintenue', MOTIF, fil))


if __name__ == '__main__':
    unittest.main()

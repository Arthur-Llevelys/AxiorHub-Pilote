"""5.6.134 (J134-26 à 28) : discussions dans Ctrl+K, export PDF d'une discussion, pays des IA externes."""
import io
import re
import unittest

import test_v56109_historique as t109
from agent import forcages56119 as F, historique56109 as H, membres5650, palette5688, pays_ia134 as P
from agent.common import Stop

DURAND, MARTIN, ADMIN = t109.DURAND, t109.MARTIN, t109.ADMIN


def discussions(desk, q, qui):
    return next((g['resultats'] for g in palette5688.search(desk, q, *qui)['groupes'] if g['id'] == 'discussions'), [])


class CtrlK(t109.Base):
    def test_titre_et_message_de_ses_seules_discussions(self):
        tid = self.demander(DURAND)['thread_id']
        self.reponse(tid, 'La clause PERVENCHE est trop large.')
        for mot in ('ZORVAL', 'pervenche'):
            trouve = discussions(self.d, mot, DURAND)
            self.assertEqual([x['url'] for x in trouve], ['/assistant?vue=historique&thread=' + tid], mot)
        self.assertIn('PERVENCHE', discussions(self.d, 'pervenche', DURAND)[0]['detail'])
        self.assertEqual(discussions(self.d, 'pervenche', MARTIN), [])
        self.assertEqual(discussions(self.d, 'introuvable', DURAND), [])

    def test_discussions_illisibles_le_reste_repond(self):
        from unittest.mock import patch
        with patch.object(H, 'recherche', side_effect=Stop('controle_acces_indisponible')):
            r = palette5688.search(self.d, 'contrat', *DURAND)
        self.assertTrue(r['partiel'])


class Pdf(t109.Base):
    def lire(self, octets):
        from agent._vendor import pypdf      # la copie du logiciel : le module n'est pas installé partout
        r = pypdf.PdfReader(io.BytesIO(octets))
        return r, ' '.join(' '.join(p.extract_text() for p in r.pages).split())

    def test_discussion_complete(self):
        tid = self.demander(DURAND, 'Quel délai pour répondre ? <b>vite</b>')['thread_id']
        self.reponse(tid, '## Délais\n\n- Réponse → **quinze jours**\n\n| Acte | Date |\n|---|---|\n| Conclusions | 11 janvier 2027 |\n\n' + 'Phrase longue répétée. ' * 400, [{'id': 's1', 'matter': 'DOS-001', 'path': '/Dossiers/DEMO/Contrat.pdf'}])
        r = self.api('exporter', DURAND, args={'id': tid, 'format': 'pdf'})
        self.assertEqual((r['status'], r['kind']), ('200 OK', 'application/pdf'))
        self.assertIn('discussion-%s.pdf' % tid[:8], r['entetes']['Content-Disposition'])
        lu, texte = self.lire(r['body'])
        self.assertGreater(len(lu.pages), 1)
        for attendu in ('<b>vite</b>', 'Réponse -> quinze jours', 'Conclusions ; 11 janvier 2027', 'Contrat.pdf', 'page 1 sur %d' % len(lu.pages), 'Pièces jointes : non exportées'):
            self.assertIn(attendu, texte)
        corps = re.sub(r'\S.{0,75}? — page \d+ sur \d+ ?', '', ' '.join(' '.join(x for x in p.extract_text().split('\n') if ' — page ' not in x) for p in lu.pages))
        self.assertEqual(' '.join(corps.split()).count('Phrase longue répétée.'), 400)      # rien n'est coupé
        self.assertNotIn('**', texte)

    def test_memes_droits_que_les_autres_formats(self):
        tid = self.demander(DURAND)['thread_id']
        with self.assertRaises(Stop):
            H.exporter(self.d, MARTIN, tid, 'pdf')
        membres5650.set_rights(self.state, ADMIN[0], DURAND[0], 'avocat', {'exporter': False})
        self.assertEqual(self.api('exporter', DURAND, args={'id': tid, 'format': 'pdf'})['status'], '403 Forbidden')


class Pays(unittest.TestCase):
    def test_siege_ou_a_verifier(self):
        for pid, prov, attendu in (('mistral', {'type': 'mistral'}, 'France'), ('anthropic', {'type': 'anthropic', 'url': 'https://api.anthropic.com/v1'}, 'États-Unis'),
                                   ('chatgpt', {'type': 'chatgpt'}, 'États-Unis'), ('perso', {'type': 'openai', 'url': 'https://api.deepseek.com/v1'}, 'Chine'),
                                   ('perso', {'type': 'openai', 'url': 'https://ia.exemple.test/v1'}, P.INCONNU), ('piege', {'type': 'openai', 'url': 'https://mistral.ai.exemple.test/v1'}, P.INCONNU),
                                   ('ollama', {}, ''), ('local', {'type': 'openai_local', 'url': 'http://127.0.0.1:8888/v1'}, '')):
            self.assertEqual(P.pays(pid, prov), attendu, (pid, prov))

    def test_a_cote_du_nom(self):
        self.assertEqual(F.libelle_connexion('mistral', {'type': 'mistral'}), 'Mistral (France)')
        self.assertEqual(F.libelle_connexion('x', {'type': 'openai', 'label': 'Mon IA', 'url': 'https://ia.exemple.test/v1'}), 'Mon IA (pays à vérifier)')
        self.assertEqual(F.libelle_connexion('ollama', {'type': 'ollama'}), 'Ollama')


if __name__ == '__main__':
    unittest.main()

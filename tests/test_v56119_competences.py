"""5.6.119 (lot C, C5) : compétences du cabinet mieux retrouvées.

Comportement vérifié : index local limité au nom, à la description et aux phrases déclencheuses (le corps n'est pas lu pour l'index),
classement, égalité (écart < 0,06) → l'assistant demande laquelle utiliser (sans modèle) et aucune n'est choisie d'office, demande qui
nomme la compétence, contrôle de qualité non bloquant à l'approbation (description courte, une seule phrase déclencheuse, déclencheurs
identiques), version épinglée (empreinte du contenu) et contenu modifié refusé, index refait après une nouvelle version.

Données fictives (DURAND, MARTIN, KERVILAC, DOS-001, example.test) ; aucun réseau.
"""
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from agent import competences5632 as c32
from agent import competences5643 as c43
from agent import competences56109 as C
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
BAIL = {'nom': 'Bail commercial KERVILAC', 'objectif': 'Analyser un bail commercial et le renouvellement du bail, indexation du loyer comprise.',
        'situations': 'renouvellement du bail commercial\nrévision du loyer commercial\ncongé avec offre de renouvellement', 'etapes': 'Lire le bail'}
CESSION = {'nom': 'Cession de fonds ZORVAL', 'objectif': 'Préparer la cession d’un fonds de commerce, du compromis à l’acte, avec les formalités.',
           'situations': 'cession de fonds de commerce\npromesse de cession\nséquestre du prix de cession', 'etapes': 'Lire le compromis'}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base = Path(t.name)
        (base / 'state').mkdir()
        private_json(base / 'matters.json', [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND', 'references': ['DOS-001'],
                                              'aliases': ['DURAND'], 'correspondents': []}])
        private_json(base / 'config.json', {'mode': 'drafts', 'state_dir': str(base / 'state'), 'matters_file': str(base / 'matters.json'),
                                            'nextcloud': {'roots': ['/Dossiers']}, 'documents': {}, 'ollama': {'model': 'test-local'},
                                            'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'],
                                                     'inbox': 'INBOX', 'sent': 'Sent', 'drafts': 'Drafts', 'from_address': 'cabinet@example.test'}})
        self.desk = Desk(load_config(str(base / 'config.json')))
        self.addCleanup(lambda: self.desk.db.close())
        r = patch.object(socket.socket, 'connect', side_effect=AssertionError('connexion réseau tentée'))
        r.start()
        self.addCleanup(r.stop)

    def creer(self, form, activer=True):
        sid = c32.create(self.desk, AVOCATE, form, scope='cabinet')['id']
        if activer:
            return sid, C.approuver(self.desk, AVOCATE, sid)
        return sid, None


class Index(Base):
    def test_index_sans_le_corps(self):
        sid, _ = self.creer(BAIL)
        requetes = []
        self.desk.db.set_trace_callback(requetes.append)
        try:
            index = C.indexer(self.desk, AVOCATE)
        finally:
            self.desk.db.set_trace_callback(None)
        self.assertEqual([x['id'] for x in index], [sid])
        self.assertIn('renouv bail commer', index[0]['declencheurs'])
        lectures = [q for q in requetes if q.lstrip().upper().startswith('SELECT')]
        self.assertTrue(lectures)
        self.assertFalse(any('instructions' in q for q in lectures), 'le corps de la compétence a été lu pour l’index')

    def test_competence_desactivee_ou_methode_fournie_hors_index(self):
        sid, _ = self.creer(BAIL, activer=False)
        self.assertEqual(C.indexer(self.desk, AVOCATE), [])
        c32.ensure_builtin(self.desk)
        self.assertFalse(any(x['id'].startswith('builtin.') for x in C.indexer(self.desk, AVOCATE)))

    def test_classement_et_choix_net(self):
        bail, _ = self.creer(BAIL)
        cession, _ = self.creer(CESSION)
        tri = C.departager(self.desk, 'Prépare une note sur le renouvellement du bail commercial de DURAND', AVOCATE)
        self.assertFalse(tri['ambigu'])
        self.assertEqual(tri['choix']['id'], bail)
        self.assertGreaterEqual(tri['choix']['score'] - (tri['candidats'][1]['score'] if len(tri['candidats']) > 1 else 0), C.ECART_EGALITE)
        self.assertEqual(C.departager(self.desk, 'Quel temps fait-il demain ?', AVOCATE), {'choix': None, 'ambigu': False, 'candidats': []})

    def test_index_refait_apres_nouvelle_version(self):
        sid, _ = self.creer(BAIL)
        avant = C.indexer(self.desk, AVOCATE)[0]['version']
        c32.edit(self.desk, AVOCATE, sid, 'Nouvelle méthode fictive.')
        C.approuver(self.desk, AVOCATE, sid)
        self.assertNotEqual(C.indexer(self.desk, AVOCATE)[0]['version'], avant)


class Egalite(Base):
    def jumelles(self):
        a, _ = self.creer(BAIL)
        b, _ = self.creer(dict(BAIL, nom='Baux commerciaux MARTIN', objectif='Analyser un bail commercial et le renouvellement du bail, indexation du loyer comprise.'))
        return a, b

    def test_egalite_l_assistant_demande(self):
        a, b = self.jumelles()
        demande = 'Analyse le renouvellement du bail commercial'
        tri = C.departager(self.desk, demande, AVOCATE)
        self.assertTrue(tri['ambigu'])
        self.assertLess(abs(tri['candidats'][0]['score'] - tri['candidats'][1]['score']), C.ECART_EGALITE)
        rep = C.reponse_ambiguite(self.desk, demande, AVOCATE)
        self.assertTrue(rep['conversation'])
        self.assertIn('Deux compétences du cabinet conviennent à cette demande', rep['answer'])
        self.assertIn('« Bail commercial KERVILAC »', rep['answer'])
        self.assertIn('« Baux commerciaux MARTIN »', rep['answer'])
        self.assertEqual({x['id'] for x in rep['competences_a_choisir']}, {a, b})

    def test_egalite_aucune_choisie_d_office(self):
        a, b = self.jumelles()
        choix = c43.select(self.desk, 'Analyse le renouvellement du bail commercial', 'analyse', AVOCATE, kind='assistant_answer')
        self.assertFalse({a, b} & {x['id'] for x in choix})

    def test_demande_qui_nomme_la_competence(self):
        a, b = self.jumelles()
        demande = 'Analyse le renouvellement du bail commercial avec Baux commerciaux MARTIN'
        self.assertIsNone(C.reponse_ambiguite(self.desk, demande, AVOCATE))
        tri = C.departager(self.desk, demande, AVOCATE)
        self.assertEqual((tri['choix']['id'], tri['choix']['score']), (b, 1.0))
        choix = c43.select(self.desk, demande, 'analyse', AVOCATE, kind='assistant_answer')
        self.assertIn(b, [x['id'] for x in choix])
        self.assertNotIn(a, [x['id'] for x in choix])

    def test_pas_d_egalite_pas_de_question(self):
        self.creer(BAIL)
        self.creer(CESSION)
        self.assertIsNone(C.reponse_ambiguite(self.desk, 'Analyse le renouvellement du bail commercial', AVOCATE))


class Qualite(Base):
    def test_avertissements_non_bloquants(self):
        sid, res = self.creer({'nom': 'Note brève', 'objectif': 'Rédiger une note.', 'situations': 'note brève'})
        self.assertTrue(res['enabled'])                     # jamais bloquant
        textes = ' '.join(res['avertissements'])
        self.assertIn('Description trop courte', textes)
        self.assertIn('Une seule phrase déclencheuse', textes)
        self.assertIn('À améliorer', res['message'])
        html = C.qualite_html(self.desk, {'id': sid, 'version': res['version'], 'enabled': True})
        self.assertIn('Version 1.0.0 épinglée', html)
        self.assertIn('Description trop courte', html)

    def test_declencheurs_identiques(self):
        self.creer(BAIL)
        _, res = self.creer(dict(BAIL, nom='Copie du bail', objectif='Autre description assez longue pour le contrôle de qualité du cabinet.'))
        self.assertTrue(any('Déclencheurs identiques à ceux de la compétence « Bail commercial KERVILAC »' in a for a in res['avertissements']))

    def test_competence_correcte_sans_avertissement(self):
        _, res = self.creer(BAIL)
        self.assertEqual(res['avertissements'], [])
        self.assertEqual(res['message'], 'Compétence activée (version 1.0.0 épinglée).')


class Epingle(Base):
    def test_contenu_modifie_refuse(self):
        sid, res = self.creer(BAIL)
        self.assertRegex(res['empreinte'], r'^[0-9a-f]{64}$')
        self.assertIn('Lire le bail', C.contenu_epingle(self.desk, sid, '1.0.0'))
        self.desk.db.execute("UPDATE skills5632 SET instructions=instructions || 'Ajout non relu.' WHERE id=?", (sid,))
        self.desk.db.commit()
        with self.assertRaises(Stop) as ctx:
            C.contenu_epingle(self.desk, sid, '1.0.0')
        self.assertEqual(str(ctx.exception), 'competence_modifiee_depuis_approbation')
        self.assertIn('ne correspond plus à la version approuvée', C.MESSAGES[str(ctx.exception)])
        texte = c32.instructions_for(self.desk, [{'id': sid, 'version': '1.0.0', 'mode': 'manuel', 'reason': 'Choisie par l’avocat'}])
        self.assertIn('non transmise : son contenu ne correspond plus à la version approuvée', texte)
        self.assertNotIn('Ajout non relu', texte)

    def test_competence_anterieure_sans_epingle(self):
        sid, _ = self.creer(BAIL, activer=False)
        c32.set_enabled(self.desk, AVOCATE, sid, True)
        self.assertIn('Lire le bail', C.contenu_epingle(self.desk, sid, None))
        self.assertEqual(C.qualite_html(self.desk, {'id': sid, 'version': '1.0.0', 'enabled': True}), '')


if __name__ == '__main__':
    unittest.main()

"""5.6.133 (lot HV) : travail complet demandé dans la discussion d'un dossier, en travail de fond. IA simulée, dossier fictif."""
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from agent import approfondi133 as A, integration
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex
import test_v5648 as t48

MID = 'DOS-001'

BAIL = 'Article 4. Le loyer est de 1 250 € par mois. Article 9. Le congé est donné six mois à l’avance. ' + 'Clause ordinaire du bail commercial. ' * 40 + 'Le congé a été reçu le 3 mars 2026.'


class Comprendre(unittest.TestCase):
    def test_travaux_reconnus(self):
        for q in ('Rédige la mise en demeure à envoyer au locataire', 'Résume le rapport d’expertise en une page', 'Établis la chronologie du dossier',
                  'Relis ce contrat et signale les clauses à modifier', 'Fais-moi une note sur la prescription', 'Quel est le loyer ? Je veux un travail complet.',
                  'Peut-il lui imposer cette mutation d’après son contrat et l’accord d’entreprise, et la date d’effet annoncée est-elle tenable ? Signale ce qui manque pour conclure.'):
            self.assertTrue(A.demande(q), q)
        # 5.6.135 : un mot de facturation ou d'agenda dans un acte ne le prive plus du travail complet
        for q in ('Rédige la mise en demeure de payer la facture impayée', 'Rédige une assignation en paiement de factures', 'Prépare la requête en injonction de payer pour la facture n° 12',
                  'Rédige un protocole transactionnel sur la facture contestée', 'Rédige une lettre à la société X pour contester sa facture du 3 mars 2026', 'Prépare les conclusions en réponse, avec les factures en pièces',
                  'Rédige le bail et le rappel des obligations du preneur', 'Rédige-moi un projet de contrat de prestation avec facturation mensuelle', 'Rédige une lettre à mon confrère au sujet de la tâche confiée au salarié'):
            self.assertTrue(A.demande(q), q)
        for q in ('Rédige une lettre de relance pour la facture du client', 'Prépare la facture du mois pour ce dossier', 'Prépare un rappel de rendez-vous pour le client', 'Rédige un courriel au client pour lui expliquer la procédure',
                  'Ne rédige pas la mise en demeure pour la facture'):
            self.assertFalse(A.demande(q), q)
        for q in ('Quel est le montant du loyer ?', 'Bonjour', '', 'Résume le bail, réponse rapide', 'Prépare un rendez-vous avec le client mardi', 'Ne rédige rien',
                  'Prépare une relance de la facture impayée du client', 'Rédige un courriel à mon confrère pour le renvoi', 'Réponds à ce courriel en acceptant la date'):
            self.assertFalse(A.demande(q), q)

    def test_piece_entiere_puis_extraits_quand_la_place_manque(self):
        sources = [{'id': 'a', 'kind': 'document', 'path': '/x/Bail.pdf', 'excerpt': 'extrait du bail commercial'}, {'id': 'b', 'kind': 'document', 'path': '/x/Annexe.pdf', 'excerpt': 'extrait de l’annexe du bail'},
                   {'id': 'c', 'kind': 'courriel', 'subject': 'Congé', 'excerpt': 'Je vous confirme le congé.'}, {'id': 'd', 'kind': 'document', 'excerpt': ''}]
        textes = {'/x/Bail.pdf': 'texte entier du bail ' * 20, '/x/Annexe.pdf': 'mot ' * 50000}
        lues = A.pieces(sources, lambda s: textes[s['path']], 20000)
        self.assertEqual([(p['titre'], p['source']) for p in lues], [('Bail.pdf', 'a'), ('Annexe.pdf (extraits)', 'b'), ('Congé', 'c')])
        self.assertTrue(lues[0]['texte'].startswith('texte entier'))
        self.assertLess(sum(len(p['texte']) for p in lues), 20000)

    def test_place_selon_le_modele(self):
        self.assertGreater(A.place({'num_ctx': 32768}), 45000)
        self.assertLess(A.place({'num_ctx': 8192}), 0)


class IA:
    """Modèle local simulé : chaque passe reçoit sa réponse ; ``ask`` est la réponse habituelle."""
    appels = []
    panne = ''

    def __init__(self, cfg):
        self.cfg = dict(cfg)

    def ask(self, genre, charge):
        return {'answer': 'réponse habituelle', 'source_ids': [], 'limits': [], 'proposed_actions': []}

    def complete(self, messages, temperature=None, max_tokens=0, json_schema=None):
        if IA.panne:
            raise Stop(IA.panne)
        IA.appels.append(messages)
        champs = (json_schema or {}).get('properties', {})
        if 'exigences' in champs:
            return json.dumps({'calculs': [{'libelle': 'Fin du préavis', 'sorte': 'date', 'depart': '2026-03-03', 'arrivee': '', 'duree': 6, 'unite': 'mois', 'sens': 'apres', 'operation': ''}],
                               'exigences': [{'point': 'Fin du préavis : 3 septembre 2026', 'appui': 'article 9'}]})
        if 'points' in champs:
            return json.dumps({'points': [{'numero': 1, 'etat': 'present', 'correction': ''}]})
        texte = messages[-1]['content']
        if 'Ne rédige pas encore' in texte:
            return 'Analyse.'
        return '## Mise en demeure\n\nLe congé du 3 mars 2026 prend fin le 3 septembre 2026. Il reste dû 1 300 € par [nom à compléter].'


class Discussion(t48.Base):
    def setUp(self):
        super().setUp()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        IA.appels, IA.panne = [], ''
        idx = DocumentIndex(self.f.c['state_dir'])
        idx.put_source(MID, '/Dossiers/DEMO/Bail.pdf', BAIL, 'e2', '2026-09-02')
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/Bail.pdf', 'e2', '2026-09-02', BAIL, ''))
        idx.db.commit()
        idx.db.close()

    def poser(self, question, **plus):
        r = integration.submit_question(self.d, question, MID)
        ligne = self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job_id'],)).fetchone()
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'):
            integration.answer_question(self.d, {**json.loads(ligne['args']), **plus})
        return r['thread_id']

    def fil(self, fil):
        return [x['content'] for x in self.d.db.execute("SELECT content FROM assistant_messages WHERE thread_id=? AND role='assistant' ORDER BY id", (fil,))]

    def travail(self):
        x = self.d.db.execute("SELECT args FROM jobs WHERE kind='travail133' ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(x['args']) if x else None

    def test_mise_en_demeure_du_dossier_au_word(self):
        fil = self.poser('Rédige la mise en demeure à envoyer au locataire')
        debut = self.fil(fil)[0]
        self.assertTrue(debut.startswith(A.MESSAGES['debut']))
        for attendu in ('Ce que je retiens avant de commencer', 'Client et qualité :', 'Procédure : à préciser', 'Destinataire : au locataire',
                        'Demande : Mise en demeure', 'les plus utiles des pièces lues (1)'):        # DOC-01
            self.assertIn(attendu, debut)
        self.assertEqual(IA.appels, [])
        ranges = []

        def ranger(desk, row, nom, octets, owner, **k):
            ranges.append((row['dossier'], nom, octets, k['sous_dossier']))
            return {'chemin': '/Dossiers/DEMO/Projets AxiorHub/' + nom}
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.ordalie56113.ranger_fichier', ranger):
            out = A.executer(self.d, self.travail())
        self.assertEqual(out['status'], 'done')
        self.assertEqual(len(IA.appels), 11)      # 5.6.135 : le réflexe validé sur le congé d'un bail commercial ajoute sa vérification ; mots de la recherche, analyse, relevé, premier jet, rédaction, contrôle, retouche (1 300 € introuvable), puis second regard et comparaison, puis relecture contradictoire, dont la première lecture ne donne ici aucune critique à trier
        self.assertIn('Le congé a été reçu le 3 mars 2026', IA.appels[1][1]['content'])          # la pièce entière, pas un extrait
        rendu = self.fil(fil)[1]
        for attendu in ('3 septembre 2026', 'Calculs faits par AxiorHub', '+ 6 mois = 3 septembre 2026 (jeudi)', 'Montant « 1 300 € » : introuvable', 'Pièces lues : P1 = Bail.pdf', 'Projets AxiorHub/'):
            self.assertIn(attendu, rendu)
        dossier, nom, octets, sous = ranges[0]
        self.assertEqual((dossier, sous), (MID, A.SOUS_DOSSIER))
        xml = zipfile.ZipFile(io.BytesIO(octets)).read('word/document.xml').decode('utf-8')
        self.assertIn('nom à compléter', xml)
        self.assertNotIn('introuvable', xml)                                                    # les points à vérifier restent dans la discussion

    def test_travail_jamais_perdu_pour_trop_de_reserves(self):
        """5.6.135 : après une heure de travail, treize réserves faisaient refuser tout le résultat."""
        fil = self.poser('Analyse le congé donné par le locataire et ses effets')
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch.object(A, 'points_a_verifier', lambda r: ['Point %d à vérifier.' % n for n in range(1, 31)]):
            out = A.executer(self.d, self.travail())
        self.assertEqual(out['status'], 'done', out)
        self.assertIn('Point 30 à vérifier.', self.fil(fil)[1])
        from agent.model import validate
        validate({'answer': 'x' * 60_000, 'source_ids': ['s%d' % n for n in range(60)], 'limits': [], 'proposed_actions': []}, A.REPONSE)      # un long acte non plus

    def test_controle_societe_jamais_dans_la_lettre(self):
        """5.6.135 : le contrôle d'une société (et les autres sociétés du même nom) partait en tête du document destiné à l'adversaire."""
        from agent import societe5688 as S
        fil, ranges = self.poser('Rédige la mise en demeure à envoyer au locataire'), []

        def ranger(desk, row, nom, octets, owner, **k):
            ranges.append(octets)
            return {'chemin': '/Dossiers/' + nom}
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.ordalie56113.ranger_fichier', ranger), patch.object(S, 'avant', lambda *a, **k: {'societes': [{}], 'canal': 'assistant', 'propositions': []}), \
                patch.object(S, 'pour_modele', lambda c: {}), patch.object(S, 'lignes', lambda *a, **k: ['HOMONYME DEMO (SIREN fictif)']), patch.object(S, 'cartes', lambda c: []):
            A.executer(self.d, self.travail())
        xml = zipfile.ZipFile(io.BytesIO(ranges[0])).read('word/document.xml').decode('utf-8')
        self.assertNotIn('HOMONYME', xml)
        self.assertIn('HOMONYME DEMO', self.fil(fil)[1])

    def test_question_simple_reponse_immediate(self):
        fil = self.poser('Quel est le montant du loyer ?')
        self.assertEqual(self.fil(fil), ['réponse habituelle'])
        self.assertIsNone(self.travail())

    def test_etude_sans_document_pas_de_word(self):
        fil = self.poser('Analyse le congé donné par le locataire et ses effets')
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.ordalie56113.ranger_fichier', side_effect=AssertionError('aucun document demandé')):
            A.executer(self.d, self.travail())
        self.assertEqual(len(self.fil(fil)), 2)

    def test_ia_externe_ou_reglage_eteint_parcours_habituel(self):
        q = 'Rédige la mise en demeure à envoyer au locataire'
        with patch('agent.moteur56118.est_local', return_value=False):
            reponse = self.fil(self.poser(q))
        # 5.6.135 : sans plafond de dépense, le parcours habituel, avec une phrase qui dit comment ouvrir le travail complet
        from agent.externe135 import MESSAGES
        self.assertEqual(reponse, ['réponse habituelle\n\n' + MESSAGES['sans_plafond']])
        self.d.setting(A.ACTIF, False)
        self.assertEqual(self.fil(self.poser(q)), ['réponse habituelle'])
        self.assertIsNone(self.travail())

    def test_ia_muette_dite_dans_la_discussion(self):
        fil = self.poser('Rédige la mise en demeure à envoyer au locataire')
        IA.panne = 'generation_ia_delai_depasse'
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'):
            out = A.executer(self.d, self.travail())
        self.assertEqual((out['status'], self.fil(fil)[1]), ('echec', A.MESSAGES['echec']))

    def test_piece_retiree_pendant_le_travail(self):
        fil = self.poser('Rédige la mise en demeure à envoyer au locataire')
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.recherche5695.pieces_ecartees', side_effect=lambda d, m: {'/Dossiers/DEMO/Bail.pdf'} if len(IA.appels) > 5 else set()):
            A.executer(self.d, self.travail())
        self.assertEqual(self.fil(fil)[1], A.MESSAGES['retiree'])

    def test_discussion_supprimee_rien_n_est_ecrit(self):
        self.poser('Rédige la mise en demeure à envoyer au locataire')
        args = self.travail()
        self.d.db.execute('DELETE FROM assistant_messages')
        self.d.db.commit()
        self.assertEqual(A.executer(self.d, args)['status'], 'abstention')
        self.assertEqual(IA.appels, [])

    def test_masques_transmis_et_retires(self):
        from agent import membres5650
        self.poser('Rédige la mise en demeure à envoyer au locataire', masques=['DOS-SECRET'])
        args, vus = self.travail(), []
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.workspace.chat', side_effect=lambda *a, **k: vus.append(set(membres5650.viewer_hidden())) or {'answer': 'ok', 'limits': [], 'sources': []}):
            A.executer(self.d, args)
        self.assertEqual((vus, set(membres5650.viewer_hidden())), ([{'DOS-SECRET'}], set()))


if __name__ == '__main__':
    unittest.main()

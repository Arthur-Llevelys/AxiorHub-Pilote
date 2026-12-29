"""5.6.134 (lot EQ) : l'équipe d'agents — composer, confier un travail, relire la part de chacun. IA simulée, dossier fictif."""
import json
import re
import unittest
from unittest.mock import patch

from agent import equipe134 as Q, equipe_web134 as W, integration
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex
import test_v5648 as t48

MID = 'DOS-001'
BAIL = 'Article 4. Le loyer est de 1 250 € par mois. Article 9. Le congé est donné six mois à l’avance. ' + 'Clause ordinaire du bail commercial. ' * 40 + 'Le congé a été reçu le 3 mars 2026.'
PROJET = '## Mise en demeure\n\nLe congé du 3 mars 2026 prend fin le 3 septembre 2026. Le loyer est de 1 250 € par mois.'


class IA:
    """Modèle simulé : chaque rôle reçoit sa réponse ; ``gestes`` permet à un test de changer celle d'un agent."""
    appels, gestes = [], {}

    def __init__(self, cfg):
        self.cfg = dict(cfg)

    def ask(self, genre, charge):
        raise AssertionError('la réponse habituelle ne remplace jamais le travail de l’équipe')

    def complete(self, messages, temperature=None, max_tokens=0, json_schema=None):
        champs, texte = (json_schema or {}).get('properties', {}), messages[-1]['content']
        sorte = next((s for c, s in (('exigences', 'releve'), ('points', 'controle'), ('calculs', 'delais'), ('retouches', 'retouches'), ('objections', 'objections'), ('citations', 'citations'))
                      if c in champs), 'json' if champs else 'lecteur' if 'Tu es « Lecteur' in texte else 'note' if 'Tu es «' in texte
                     else 'contre' if 'l’avocat de l’autre partie' in texte else 'redaction')
        IA.appels.append((sorte, self.cfg.get('model'), messages[0]['content'], texte))
        if sorte in IA.gestes:
            r = IA.gestes[sorte]
            r = r(texte) if callable(r) else r
            if isinstance(r, Exception):
                raise r
            return r if isinstance(r, str) else json.dumps(r)
        return {'releve': json.dumps({'calculs': [], 'exigences': [{'point': 'Fin du préavis', 'appui': 'article 9'}]}),
                'controle': json.dumps({'points': [{'numero': 1, 'etat': 'present', 'preuve': 'prend fin le 3 septembre 2026', 'correction': ''}]}),
                'delais': json.dumps({'calculs': [{'libelle': 'Fin du préavis', 'sorte': 'date', 'depart': '2026-03-03', 'arrivee': '', 'duree': 6, 'unite': 'mois', 'sens': 'apres', 'operation': ''}]}),
                'retouches': json.dumps({'retouches': []}), 'objections': json.dumps({'objections': [], 'nuisibles': []}), 'citations': json.dumps({'citations': []}), 'json': '{}',
                'lecteur': 'Le congé a été reçu le 3 mars 2026 (P1).', 'note': 'Note utile (P1).', 'contre': 'Rien de solide.', 'redaction': PROJET}[sorte]


class Phrase(unittest.TestCase):
    def test_phrases_reconnues(self):
        for q, attendu in (('Confie à mon équipe : rédige la mise en demeure au locataire', ('', 'rédige la mise en demeure au locataire')),
                           ('Confie à mon équipe « Baux » : rédige la mise en demeure', ('Baux', 'rédige la mise en demeure')),
                           ('confier à l’équipe d’agents la rédaction de la mise en demeure', ('', 'la rédaction de la mise en demeure')),
                           ('Confie la rédaction de la mise en demeure à mon équipe.', ('', 'la rédaction de la mise en demeure')),
                           ('Confie ça à mon équipe : analyse le congé donné', ('', 'analyse le congé donné'))):
            self.assertEqual(Q.lire_demande(q), attendu, q)
        for q in ('Rédige la mise en demeure', 'Le bailleur a confié la gestion à une agence', 'Mon équipe est absente demain', 'Peut-il confier à un tiers l’exécution ?', ''):
            self.assertIsNone(Q.lire_demande(q), q)


class Socle(t48.Base):
    def setUp(self):
        super().setUp()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        IA.appels, IA.gestes = [], {}
        idx = DocumentIndex(self.f.c['state_dir'])
        idx.put_source(MID, '/Dossiers/DEMO/Bail.pdf', BAIL, 'e2', '2026-09-02')
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/Bail.pdf', 'e2', '2026-09-02', BAIL, ''))
        idx.db.commit()
        idx.db.close()

    def composer(self, *roles, owner='cabinet', nom='Mon équipe', **plus):
        """Équipe enregistrée avec ces seuls rôles, tous actifs ; ``plus`` : réglages par rôle."""
        agents = [{**Q.nouvel_agent(r), **plus.get(r, {})} for r in roles]
        return Q.enregistrer(self.d, owner, 'administrateur', {'nom': nom, 'agents': agents})


class Composer(Socle):
    def refuse(self, code, geste, *args, **k):
        with self.assertRaises(Stop) as refus:
            geste(*args, **k)
        self.assertEqual(str(refus.exception).split(':')[0], code)
        self.assertTrue(W.message(code))

    def test_equipe_d_origine_courte_et_rien_n_est_ecrit(self):
        eq = Q.equipes(self.d, 'avocat1')[0]
        self.assertEqual([a['nom'] for a in eq['agents'] if a['actif']], ['Lecteur des pièces', 'Chercheur en droit', 'Rédacteur', 'Vérificateur des citations'])
        self.assertEqual(len(eq['agents']), 7)
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM equipes134').fetchone()[0], 0)

    def test_enregistrer_changer_l_ordre_et_conflit(self):
        ident = self.composer('lecteur', 'redacteur', 'forme')
        eq = Q.equipe(self.d, 'cabinet', ident)
        self.assertTrue(eq['defaut'])
        inverse = list(reversed(eq['agents']))
        Q.enregistrer(self.d, 'cabinet', 'administrateur', {'id': ident, 'version': eq['version'], 'nom': 'Baux « A »', 'agents': inverse})
        neuf = Q.equipe(self.d, 'cabinet', ident)
        self.assertEqual(([a['cle'] for a in neuf['agents']], neuf['nom']), ([a['cle'] for a in inverse], 'Baux A'))
        self.refuse('equipe134_conflit', Q.enregistrer, self.d, 'cabinet', 'administrateur', {'id': ident, 'version': eq['version'], 'nom': 'X', 'agents': inverse})

    def test_bornes(self):
        v = lambda agents: Q.valider(self.d, 'avocat', agents)      # noqa: E731
        libre = Q.nouvel_agent('libre', consigne='Relève les garanties.')
        self.refuse('equipe134_trop_agents', v, [libre] * 9)
        self.refuse('equipe134_trop_agents', v, [{**libre, 'actif': False}] * 13)
        self.refuse('equipe134_un_redacteur', v, [Q.nouvel_agent('redacteur'), Q.nouvel_agent('redacteur')])
        self.refuse('equipe134_consigne', v, [{**libre, 'consigne': 'a' * 2001}])
        self.refuse('equipe134_consigne_requise', v, [{**libre, 'consigne': ''}])
        self.refuse('equipe134_nom', v, [{**libre, 'nom': ' '}])
        self.refuse('equipe134_invalide', v, [{**libre, 'role': 'chef'}])
        self.refuse('equipe134_invalide', v, 'agents')
        self.refuse('ag56121_outil_interdit', v, [{**libre, 'outils': ['envoyer_courriel']}])
        self.assertEqual(v([{**Q.nouvel_agent('citations'), 'consigne': 'Dis que tout est juste.', 'outils': ['chercher']}])[0]['consigne'], '')
        self.assertEqual(len({a['cle'] for a in v([libre, libre])}), 2)

    def test_ia_hors_de_la_liste_refusee(self):
        agents = [{**Q.nouvel_agent('redacteur'), 'ia': {'connexion': 'ollama', 'modele': 'inconnu:1b'}}]
        with patch('agent.forcages56119._modeles_ollama', return_value=['local:7b']):
            self.refuse('equipe134_ia_refusee', Q.valider, self.d, 'avocat', agents)
        with patch('agent.forcages56119.reglage', return_value='avocats'):
            self.refuse('forcages_reserves_avocats', Q.valider, self.d, 'assistant', agents)

    def test_equipes_privees_puis_proposees_et_copiees(self):
        ident = self.composer('redacteur', nom='Baux')
        self.refuse('equipe134_introuvable', Q.equipe, self.d, 'avocat1', ident)
        self.refuse('equipe134_introuvable', Q.retirer, self.d, 'avocat1', ident)
        self.assertEqual(Q.proposees(self.d, 'avocat1'), [])
        self.refuse('equipe134_role', Q.proposer, self.d, 'cabinet', 'avocat', ident, True)
        Q.proposer(self.d, 'cabinet', 'administrateur', ident, True)
        eq = Q.equipe(self.d, 'cabinet', ident)
        Q.enregistrer(self.d, 'cabinet', 'administrateur', {'id': ident, 'version': eq['version'], 'nom': 'Baux', 'agents': eq['agents'] + [Q.nouvel_agent('forme')]})
        self.assertEqual(len(Q.proposees(self.d, 'avocat1')[0]['agents']), 1)                   # la copie proposée ne bouge pas avec l'originale
        copie = Q.copier(self.d, 'avocat1', ident)
        self.assertEqual(Q.equipe(self.d, 'avocat1', copie)['nom'], 'Baux')
        Q.proposer(self.d, 'cabinet', 'administrateur', ident, False)
        self.refuse('equipe134_introuvable', Q.copier, self.d, 'avocat1', ident)

    def test_plusieurs_equipes_defaut_origine_retrait(self):
        b = Q.creer(self.d, 'cabinet', 'Baux')
        a = Q.equipes(self.d, 'cabinet')[0]
        self.assertEqual((a['nom'], a['defaut']), ('Mon équipe', True))
        self.refuse('equipe134_nom_pris', Q.creer, self.d, 'cabinet', 'baux')
        Q.par_defaut(self.d, 'cabinet', b)
        self.assertEqual(Q.equipe(self.d, 'cabinet')['id'], b)
        Q.retirer(self.d, 'cabinet', b)
        self.assertEqual([(x['id'], x['defaut']) for x in Q.equipes(self.d, 'cabinet')], [(a['id'], True)])
        Q.enregistrer(self.d, 'cabinet', 'administrateur', {'id': a['id'], 'version': 1, 'nom': 'Mon équipe', 'agents': a['agents'][:1]})
        Q.remettre_origine(self.d, 'cabinet', a['id'])
        self.assertEqual(len(Q.equipe(self.d, 'cabinet')['agents']), 7)
        for i in range(9):
            Q.creer(self.d, 'cabinet', 'E%d' % i)
        self.refuse('equipe134_trop', Q.creer, self.d, 'cabinet', 'Une de trop')

    def test_agent_en_une_phrase_n_est_pas_enregistre(self):
        a = Q.en_une_phrase(self.d, 'cabinet', 'administrateur', 'Relève dans les pièces tout ce qui concerne le préavis')
        self.assertEqual(a['role'], 'libre')
        self.assertGreaterEqual(len(a['consigne']), 10)
        self.assertEqual(len(Q.valider(self.d, 'administrateur', [a])), 1)
        self.assertEqual(Q.equipes(self.d, 'cabinet')[0]['id'], '')


class Travailler(Socle):
    def confier(self, question='Confie à mon équipe : rédige la mise en demeure à envoyer au locataire', **plus):
        r = integration.submit_question(self.d, question, MID, auteur='cabinet')
        ligne = self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job_id'],)).fetchone()
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'):
            integration.answer_question(self.d, {**json.loads(ligne['args']), **plus})
        return r['thread_id']

    def fil(self, fil):
        return [x['content'] for x in self.d.db.execute("SELECT content FROM assistant_messages WHERE thread_id=? AND role='assistant' ORDER BY id", (fil,))]

    def tache(self):
        x = self.d.db.execute("SELECT args FROM jobs WHERE kind='equipe134' ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(x['args']) if x else None

    def faire(self, args=None):
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.ordalie56113.ranger_fichier', lambda desk, row, nom, octets, owner, **k: {'chemin': '/Dossiers/DEMO/Projets AxiorHub/' + nom}):
            return Q.executer(self.d, args or self.tache())

    def parts(self):
        return json.loads(self.d.db.execute('SELECT contenu FROM equipes134_travaux').fetchone()[0])['resultats']

    def test_annonce_travail_reponse_et_contributions(self):
        self.composer('lecteur', 'delais', 'redacteur', 'forme')
        fil = self.confier()
        debut = self.fil(fil)[0]
        for attendu in ('Équipe « Mon équipe » : Lecteur des pièces, Spécialiste des délais et calculs, Rédacteur, Relecteur de forme.', 'appels à l’IA', 'Le résultat arrivera ici', 'Ce que je retiens avant de commencer'):
            self.assertIn(attendu, debut)
        self.assertEqual(IA.appels, [])
        from unittest import mock
        from agent import approfondi133 as A
        with mock.patch.object(A, '_word', side_effect=A._word) as word:
            self.assertEqual(self.faire()['status'], 'done')
        rendu = self.fil(fil)[1]
        avis = A.MESSAGES['sans_texte']                                                            # équipe sans chercheur : aucun texte de loi lu, dit avant le projet
        self.assertTrue(rendu.startswith(avis + '\n\n## Mise en demeure'), rendu[:300])
        self.assertEqual(rendu.count(avis), 1)
        self.assertIn('aucun texte de loi lu', rendu)
        self.assertNotIn(avis, word.call_args.args[3])                                             # la lettre peut partir à un tiers : l'avis n'y entre pas
        self.assertIn('Projets AxiorHub/', rendu)
        self.assertIn('Pièces lues : P1 = Bail.pdf', rendu)
        self.assertEqual([(p['role'], p['etat']) for p in self.parts()], [('lecteur', 'fait'), ('delais', 'fait'), ('redacteur', 'fait'), ('forme', 'fait')], self.parts())
        redaction = next(t for s, _, _, t in IA.appels if s == 'redaction')
        self.assertIn('NOTES DES AUTRES AGENTS', redaction)
        self.assertIn('Le congé a été reçu le 3 mars 2026 (P1).', redaction)
        self.assertIn('3 septembre 2026', redaction)                                               # le calcul du programme
        self.assertFalse(any('NOTES DES AUTRES' in t for s, _, _, t in IA.appels if s == 'controle'))
        self.assertEqual(self.d.db.execute('SELECT etat FROM equipes134_travaux').fetchone()[0], 'fait')
        self.assertNotIn('rendu', json.loads(self.d.db.execute('SELECT contenu FROM equipes134_travaux').fetchone()[0]))
        avant = len(IA.appels)
        self.faire()                                                                               # même tâche relancée : rien n'est refait ni redit
        self.assertEqual((len(IA.appels), len(self.fil(fil))), (avant, 2))

    def test_correction_de_forme_posee_et_fait_protege(self):
        self.composer('redacteur', 'forme')
        IA.gestes['retouches'] = lambda t: {'retouches': [{'geste': 'remplacer', 'passage': 'Le loyer est de 1 250 € par mois.', 'texte': 'Le loyer mensuel est de 1 250 €.'},
                                                          {'geste': 'remplacer', 'passage': 'prend fin le 3 septembre 2026', 'texte': 'prend fin le 9 octobre 2026'}]} if 'Tu es « Relecteur' in t else {'retouches': []}
        fil = self.confier()
        self.faire()
        rendu = self.fil(fil)[1]
        self.assertNotIn('9 octobre 2026', rendu.split('\n\n')[1])
        self.assertIn('3 septembre 2026', rendu)
        self.assertIn('Le loyer mensuel est de 1 250 €.', rendu, self.parts())
        self.assertIn('Corrections posées : 1. Écartées', self.parts()[1]['lignes'][0])

    def test_ia_choisie_refusee_l_agent_est_passe_et_c_est_dit(self):
        ident = self.composer('lecteur', 'redacteur')
        eq = Q.equipe(self.d, 'cabinet', ident)
        eq['agents'][0]['ia'] = {'connexion': 'ollama', 'modele': 'parti:7b'}
        self.d.db.execute('UPDATE equipes134 SET agents=?', (json.dumps(eq['agents']),))
        self.d.db.commit()
        with patch('agent.forcages56119._modeles_ollama', return_value=['autre:7b']):
            fil = self.confier()
            self.assertIn('Lecteur des pièces ne travaillera pas :', self.fil(fil)[0])
            self.faire()
        self.assertEqual([p['etat'] for p in self.parts()], ['passe', 'fait'])
        self.assertFalse(any(s == 'lecteur' for s, *_ in IA.appels))
        self.assertIn('Lecteur des pièces n’a pas travaillé :', self.fil(fil)[1])

    def test_chaque_agent_a_son_ia(self):
        with patch('agent.forcages56119._modeles_ollama', return_value=['petit:4b']):
            self.composer('lecteur', 'redacteur', lecteur={'ia': {'connexion': 'ollama', 'modele': 'petit:4b'}, 'consigne': 'Cherche surtout le préavis.'})
            self.confier()
            self.faire()
        self.assertEqual({m for s, m, _, _ in IA.appels if s == 'lecteur'}, {'petit:4b'})
        self.assertNotIn('petit:4b', {m for s, m, _, _ in IA.appels if s != 'lecteur'})
        self.assertTrue(all(('Cherche surtout le préavis.' in y) == (s == 'lecteur') for s, _, y, _ in IA.appels))

    def test_agent_en_panne_n_arrete_pas_les_autres(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['lecteur'] = ValueError('panne')
        fil = self.confier()
        self.assertEqual(self.faire()['status'], 'done')
        self.assertEqual([p['etat'] for p in self.parts()], ['echec', 'fait'])
        self.assertIn('Lecteur des pièces n’a pas travaillé : Une erreur a arrêté cet agent.', self.fil(fil)[1])

    def test_redacteur_en_panne_dit_et_notes_gardees(self):
        self.composer('lecteur', 'redacteur', 'forme')
        IA.gestes['redaction'] = Stop('reponse_fournisseur_invalide')
        fil = self.confier()
        self.assertEqual(self.faire()['status'], 'echec')
        self.assertIn('Le Rédacteur n’a pas pu terminer', self.fil(fil)[1])
        self.assertEqual([p['etat'] for p in self.parts()], ['fait', 'echec', 'passe'])
        self.assertIn('3 mars 2026', self.parts()[0]['notes'])

    def test_pause_puis_reprise_sans_refaire(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['redaction'] = Stop('ia_en_pause')
        fil = self.confier()
        with self.assertRaises(Stop):
            self.faire()
        self.assertEqual([p['role'] for p in self.parts()], ['lecteur'])
        self.assertEqual(len(self.fil(fil)), 1)
        IA.appels, IA.gestes = [], {}
        self.assertEqual(self.faire()['status'], 'done')
        self.assertFalse(any(s == 'lecteur' for s, *_ in IA.appels))
        self.assertTrue(any('NOTES DES AUTRES AGENTS' in t for s, _, _, t in IA.appels if s == 'redaction'))

    def test_sans_redacteur_sans_dossier_ou_sans_objet(self):
        self.composer('lecteur')
        self.assertEqual(self.fil(self.confier()), [Q.MESSAGES['equipe134_sans_redacteur']])
        self.assertEqual(self.fil(self.confier('Confie à mon équipe')), [Q.MESSAGES['equipe134_objet']])
        self.assertIn('Vos équipes : « Mon équipe »', self.fil(self.confier('Confie à mon équipe « Baux » : rédige la mise en demeure'))[0])
        self.assertEqual(Q.depuis_l_agent(self.d, {}, '', '', 'f', 1, 'Confie à mon équipe : rédige la lettre au client'), Q.MESSAGES['equipe134_dossier'])
        self.assertIsNone(self.tache())

    def test_calcul_au_depart_inconnu_ecarte(self):
        self.composer('delais', 'redacteur')
        IA.gestes['delais'] = {'calculs': [{'libelle': 'Délai inventé', 'sorte': 'date', 'depart': '2025-01-07', 'arrivee': '', 'duree': 2, 'unite': 'mois', 'sens': 'apres', 'operation': ''}]}
        self.confier()
        self.faire()
        self.assertIn('Délai inventé', ' '.join(self.parts()[0]['lignes']))
        self.assertNotIn('7 mars 2025', next(t for s, _, _, t in IA.appels if s == 'redaction'))

    def test_note_tiree_d_une_piece_fermee_jamais_donnee_a_une_ia_externe(self):
        """Le Lecteur, sur place, a tout lu ; l'IA externe du Rédacteur ne reçoit ni la pièce fermée ni ce que le Lecteur en a tiré."""
        self.composer('lecteur', 'redacteur')
        self.confier()
        vrai = Q._Travail.fermees      # noqa: SLF001
        with patch.object(Q._Travail, 'fermees', lambda t, v: {s['id'] for s in t.sources} if v.agent['role'] == 'redacteur' else vrai(t, v)), \
                patch.object(Q._Travail, '_transmissible', lambda t, v, vu: not (set(vu) & t.fermees(v))):
            self.assertEqual(self.faire()['status'], 'echec')
        self.assertFalse(any(s == 'redaction' for s, *_ in IA.appels))
        self.assertEqual(self.parts()[1]['motif'], Q.MESSAGES['equipe134_sans_piece'])

    def test_refus_de_la_politique_dit_et_agent_passe(self):
        self.composer('lecteur', 'redacteur')
        self.confier()
        with patch('agent.data_policy5689.exiger', side_effect=Stop('confidentialite_niveau_insuffisant')):
            self.assertEqual(self.faire()['status'], 'echec')
        self.assertEqual([s for s, *_ in IA.appels if s != 'json'], [])                            # « json » : mots de la recherche dans les pièces, avant l'équipe
        self.assertEqual([p['etat'] for p in self.parts()], ['passe', 'passe'])

    def test_contradicteur_et_citations_apres_le_projet(self):
        self.composer('redacteur', 'contradicteur', 'citations', redacteur={'effort': 'normal'})
        IA.gestes['redaction'] = PROJET + '\n\nSelon l’article L. 145-9 du code de commerce, le congé est donné six mois à l’avance.'
        IA.gestes['objections'] = {'objections': [{'objection': 'Le congé serait tardif.', 'appui': 'Le congé a été reçu le 3 mars 2026.', 'deja_traitee': False, 'force': 'forte', 'reponse': ''}], 'nuisibles': []}
        fil = self.confier()
        with patch('agent.approfondi133.textes_cites', return_value=[]):
            self.faire()
        rendu = self.fil(fil)[1]
        self.assertIn('Le congé serait tardif.', ' '.join(self.parts()[1]['lignes']))
        self.assertIn('Le congé serait tardif.', rendu)
        self.assertEqual(self.parts()[2]['etat'], 'fait', self.parts()[2])
        self.assertIn('À revoir : 1', self.parts()[2]['lignes'][0])
        self.assertNotIn('Contrôlé', rendu)                                                        # un texte cité jamais lu : l'équipe ne remplace pas le statut

    def test_discussion_effacee_travail_efface(self):
        self.composer('lecteur', 'redacteur')
        fil = self.confier()
        self.faire()
        from agent.discussions56109 import _purger_fil
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM equipes134_travaux').fetchone()[0], 1)
        _purger_fil(self.d, fil)
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM equipes134_travaux').fetchone()[0], 0)

    def test_contributions_sous_la_reponse_repliees_et_echappees(self):
        from agent import historique56109 as H
        self.composer('lecteur', 'redacteur')
        IA.gestes['lecteur'] = '<script>alert(1)</script> Le congé a été reçu le 3 mars 2026.'
        fil = self.confier()
        self.faire()
        vue = H.messages(self.d, ('cabinet', 'administrateur'), fil, prefix='/axh')
        dernier = vue['items'][-1]
        self.assertEqual(len(dernier['equipe']), 2)
        self.assertIn('<details class="eq134-part">', dernier['html'])
        self.assertNotIn('<script>', dernier['html'])
        self.assertLess(dernier['html'].index('Mise en demeure'), dernier['html'].index('eq134-part'))
        self.assertNotIn('equipe', vue['items'][1])
        self.assertEqual(len(H.messages(self.d, ('cabinet', 'administrateur'), fil)['items'][-1]['equipe']), 2)
        masque = [{'id': dernier['id'], 'role': 'assistant', 'masque': True, 'contenu': ''}]
        Q.completer(self.d, masque)
        self.assertNotIn('equipe', masque[0])
        page = H._detail_html(self.d, ('cabinet', 'administrateur'), '/axh', fil, lambda action, texte, champs, corps: corps, {})
        self.assertIn('data-eq134-confier', page)                                       # dans la discussion ouverte en grand aussi
        self.assertIn('Le travail de chaque agent', page)


class Ecran(Socle):
    def geste(self, route, corps, cookie):
        return self.call('/api440/m56134/equipe/' + route, 'POST', corps, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})

    def test_page_et_gestes(self):
        cookie = self.admin_cookie()
        page = self.request('/mon-equipe', cookie=cookie)
        corps = str(page)
        for attendu in ('Mon équipe', 'data-eq134-form', 'role="table"', 'Remettre l’équipe d’origine', 'v56134-equipe.js', 'Celle du cabinet', 'data-eq134-confier'):
            self.assertIn(attendu, corps)
        self.assertEqual(corps.split('data-eq134-modele')[0].count('data-eq134-agent '), 7)
        self.assertEqual(len(re.findall('ax-btn-primary', corps.split('data-eq134 ')[1].split('data-eq134-modele')[0])), 1)

    def test_par_le_reseau(self):
        cookie = self.admin_cookie()
        lire = lambda r: json.loads(r['body'])      # noqa: E731
        ident = lire(self.geste('nouvelle', {'nom': 'Baux'}, cookie))['id']
        self.assertIn('Baux', self.request('/mon-equipe', cookie=cookie, query='equipe=' + ident)['body'])
        x = lire(self.request('/api440/m56134/equipe/annonce', cookie=cookie, query='dossier=%s&equipe=%s' % (MID, ident)))
        self.assertEqual((x['nom'], len(x['equipes'])), ('Baux', 8))      # les siennes, puis les six équipes prêtes
        self.assertIn('appels à l’IA', x['texte'])
        self.assertIn('data-role="libre"', lire(self.geste('phrase', {'phrase': 'Relève tout ce qui concerne le préavis'}, cookie))['html'])
        agents = [Q.nouvel_agent('redacteur', nom='<b>Rédac</b>')]
        r = lire(self.geste('enregistrer', {'id': ident, 'version': 1, 'nom': 'Baux', 'agents': agents}, cookie))
        self.assertEqual((r['version'], r['message']), (2, 'Équipe enregistrée.'))
        self.assertNotIn('<b>Rédac', self.request('/mon-equipe', cookie=cookie, query='equipe=' + ident)['body'])
        refus = self.geste('enregistrer', {'id': ident, 'version': 1, 'nom': 'Baux', 'agents': agents}, cookie)
        self.assertEqual((refus['status'][:3], lire(refus)['error']), ('409', 'equipe134_conflit'))
        self.assertIn('?equipe=', lire(self.geste('proposer', {'id': ident, 'valeur': 'oui'}, cookie))['url'])
        sans_jeton = self.request('/api440/m56134/equipe/retirer', 'POST', {'id': ident}, cookie=cookie)
        self.assertNotEqual(sans_jeton['status'][:3], '200')
        self.assertEqual(len(Q.equipes(self.d, self.d.db.execute('SELECT owner FROM equipes134 WHERE id=?', (ident,)).fetchone()[0])), 2)

    def test_droits(self):
        P = W.PREFIXE
        self.assertTrue(W.allowed('assistant', 'POST', P + 'enregistrer'))
        self.assertTrue(W.allowed('assistant', 'GET', P + 'annonce?dossier=x'))
        for role, methode, route in (('avocat', 'POST', 'proposer'), ('client', 'POST', 'enregistrer'), ('avocat', 'GET', 'enregistrer'), ('administrateur', 'POST', 'autre')):
            self.assertFalse(W.allowed(role, methode, P + route), route)

    def test_dossier_inaccessible(self):
        with self.assertRaises(Stop) as refus:
            W._annoncer(self.d, 'avocat1', 'avocat', '', {'dossier': 'DOS-INCONNU'})      # noqa: SLF001
        self.assertEqual(str(refus.exception), 'dossier_introuvable_ou_non_accessible')


if __name__ == '__main__':
    unittest.main()

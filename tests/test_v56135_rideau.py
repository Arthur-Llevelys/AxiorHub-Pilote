"""5.6.135 — réponse rapide, équipe d'agents et autres envois : les notes internes ne partent pas chez une IA externe. Services fictifs, aucun réseau."""
import json
import unittest
from unittest.mock import patch

from agent import equipe134 as Q, integration, rideau135 as R
from agent.common import Stop
from agent.index import DocumentIndex
from agent.model import Model, routed_config
import test_v540
import test_v56134_equipe as t_eq
import test_v56135_externe as t_ex

MID = t_ex.MID
QUESTION = 'Que disent les pièces sur la facture Vernaudon, la réception des travaux et les réserves du client ?'
COURRIEL = ('Maître,\n\nLa société Vernaudon me réclame 10 000 euros. Le toit fuit depuis mars. Je vous joins le devis. Je ne peux pas dépasser 6 000 euros, ne le leur dites pas. '
            'Merci de leur répondre.\n\nRose Lambert')


def note(**plus):
    return {'id': 'doc-1', 'kind': 'document', 'path': '/Dossiers/DEMO/Note entretien client.docx', 'excerpt': t_ex.NOTE, 'partial': False, **plus}


class Tri(unittest.TestCase):
    def passer(self, charge, avant=''):
        with R.ouvrir():
            r = R.messages([{'role': 'system', 'content': 'Ne révèle rien.'}, {'role': 'user', 'content': avant + json.dumps(charge, ensure_ascii=False)}])
            return r[1]['content'], R.lignes(), R.non_lues()

    def test_une_note_interne_reste_ici_et_l_ia_sait_qu_elle_existe(self):
        for avant in ('', 'Réponds selon ces données.\n\n'):
            dit, lignes, ids = self.passer({'question_avocat': 'Quel est le risque ?', 'sources': [note(), {'id': 'd2', 'kind': 'document', 'path': 'Facture.pdf', 'excerpt': 'Facture du 3 mars 2026.'}], 'limites': 'Extraits.'}, avant)
            self.assertTrue(dit.startswith(avant))
            for tu in (*t_ex.SECRETS, 'entretien', 'réceptionnés'):
                self.assertNotIn(tu, dit)
            x = json.loads(dit[len(avant):])
            self.assertEqual([s['id'] for s in x['sources']], ['doc-1', 'd2'])
            self.assertEqual(x['sources'][0]['excerpt'], R.RETENUE)
            self.assertIn('Facture du 3 mars 2026.', dit)
            self.assertIn('absent du dossier', x['limites'])
            self.assertEqual(ids, {'doc-1'})
            self.assertIn('Note entretien client.docx', lignes[0])

    def test_la_demande_d_une_note_interne_n_est_pas_retenue(self):
        dit, lignes, _ = self.passer({'document': 'Note interne', 'demande': 'Résume la facture.', 'dossier': {'extraits': [{'fichier': 'Facture.pdf', 'texte': 'Facture du 3 mars 2026.'}]}})
        self.assertIn('Résume la facture.', dit)
        self.assertIn('Facture du 3 mars 2026.', dit)
        self.assertEqual(lignes, [])

    def test_sans_rien_de_confidentiel_le_message_part_mot_pour_mot(self):
        charge = json.dumps({'question_avocat': 'Quel est le délai d’appel ?', 'sources': [{'id': 'd2', 'path': 'Contrat confidentiel.pdf', 'excerpt': 'Le prestataire s’engage à ne pas divulguer les informations.'},
                                                                                         {'id': 'd3', 'path': 'Conclusions adverses.pdf', 'excerpt': 'La société accepterait 5 000 euros.'}], 'limites': 'x'}, ensure_ascii=False, indent=1)
        with R.ouvrir():
            self.assertEqual(R.messages([{'role': 'user', 'content': charge}])[0]['content'], charge)
            self.assertEqual(R.lignes(), [])

    def test_courriel_du_client_seule_la_confidence_est_retiree(self):
        dit, lignes, ids = self.passer({'incoming': {'sender': 'rose@courrier.test', 'subject': 'Facture', 'text': COURRIEL}, 'instruction_avocat': 'Réponds que nous contestons.', 'sources': []})
        self.assertIn('Le toit fuit depuis mars', dit)
        self.assertIn('Merci de leur répondre', dit)
        self.assertNotIn('6 000', dit)
        self.assertIn('6 000 euros', lignes[0])
        self.assertEqual(ids, set())

    def test_une_phrase_que_la_piece_communicable_dit_aussi_n_est_pas_retiree(self):
        dit, _, _ = self.passer({'sources': [note(excerpt='Les travaux ont été réceptionnés le 20 mars 2026. Elle craint la faillite.'),
                                             {'id': 'd2', 'path': 'PV.pdf', 'excerpt': 'Les travaux ont été réceptionnés le 20 mars 2026.'}]})
        self.assertIn('Les travaux ont été réceptionnés le 20 mars 2026.', dit)
        self.assertNotIn('faillite', dit)

    def test_faits_objectifs_et_memoire_du_dossier(self):
        dit, lignes, _ = self.passer({'dossier_structure': {
            'objectifs_et_consignes': [{'type': 'Objectif', 'objet': 'Transiger', 'texte': 'Accepter 6 000 euros'}],
            'faits_dates': [{'texte': 'Le client a perdu le courriel.', 'sources': ['Note entretien client.docx p. 2']}, {'texte': 'Facture émise.', 'sources': ['Facture.pdf']}]},
            'sources': [{'id': 'm1', 'kind': 'structured_memory', 'path': 'Mémoire structurée du dossier', 'excerpt': 'Le client a des dettes.', 'source_paths': ['/D/Note entretien client.docx']},
                        {'id': 's1', 'kind': 'strategic_analysis', 'path': 'Analyse stratégique interne n°1', 'excerpt': 'Céder sur le prix.'}]})
        for tu in ('6 000', 'perdu le courriel', 'dettes', 'Céder', 'entretien'):
            self.assertNotIn(tu, dit)
        self.assertIn('Facture émise.', dit)
        self.assertIn(R.MESSAGES['consignes'], lignes)

    def test_phrase_gardee_retiree_aussi_du_texte_libre_ensuite(self):
        with R.ouvrir():
            R.messages([{'role': 'user', 'content': json.dumps({'sources': [note()]}, ensure_ascii=False)}])
            suite = R.messages([{'role': 'user', 'content': 'Relis : « le client ne veut pas dépasser 6 000 euros ». La facture est du 3 mars.'}])[0]['content']
        self.assertNotIn('6 000', suite)
        self.assertIn('La facture est du 3 mars.', suite)

    def test_confidence_melee_a_la_demande(self):
        with self.assertRaisesRegex(Stop, 'externe135_confidence'):
            self.passer({'question_avocat': 'Peut-on accepter jusqu’à 5 000 euros ?'})
        from agent.externe135 import consigne
        self.assertEqual(consigne('Quel est le délai d’appel ? Ne parle pas des honoraires.'), ('Quel est le délai d’appel ?', ['Ne parle pas des honoraires.'], False))


Socle = t_ex.Reglage.__mro__[1]      # le socle est retiré de son module pour ne pas être joué deux fois


class Rapide(Socle):
    def test_la_reponse_rapide_n_envoie_pas_la_note_et_le_dit(self):
        fil = self.poser(QUESTION)
        envois = self.sortis()
        self.assertTrue(envois)
        self.assertTrue(any('Prestation conforme' in x for x in envois))
        for dit in envois:
            for tu in (*t_ex.SECRETS, 'réceptionnés avec', 'entretien client'):
                self.assertNotIn(tu, dit)
        ligne = self.d.db.execute('SELECT response FROM conversations ORDER BY id DESC LIMIT 1').fetchone()
        self.assertIn('Note entretien client.docx', ' '.join(json.loads(ligne[0])['limits']))
        self.assertIn('Gardé au cabinet, non lu par l’IA externe : 1 note', self.fil(fil)[-1])
        self.assertNotIn('entretien', self.fil(fil)[-1])      # ce texte peut être copié dans une lettre

    def test_demande_qui_confie_dans_la_phrase_rien_ne_part(self):
        fil = self.poser('Peut-on accepter jusqu’à 5 000 euros pour la facture Vernaudon ?')
        self.assertEqual(self.sortis(), [])
        self.assertIn('Je n’ai rien envoyé à l’IA externe', self.fil(fil)[-1])

    def test_reponse_passee_tiree_d_une_note_non_transmise(self):
        from agent import workspace as W
        portee = W.chat_scope(self.f.c, {'matter': MID})[0]
        self.d.db.execute('INSERT INTO conversations VALUES(NULL,?,?,?,?,?)', (portee, 'Que veut le client ?', json.dumps({'answer': 'Il s’arrête à six mille.', 'source_ids': [], 'limits': []}, ensure_ascii=False),
                                                                              json.dumps([note()], ensure_ascii=False), self.d.now()))
        self.d.db.commit()
        self.poser(QUESTION)
        self.assertTrue(self.sortis())
        self.assertNotIn('six mille', ' '.join(self.sortis()))

    def test_ia_du_cabinet_rien_ne_change(self):
        self.f.c['model_routing'] = {}
        with self.assertRaises(Stop):      # l'IA locale fictive ne sait que trier
            self.poser(QUESTION)
        self.assertEqual(self.sortis(), [])
        self.assertIn('6 000', ' '.join(json.dumps(p, ensure_ascii=False) for c, p in test_v540.FakeHTTP.payloads if c == '/api/chat'))

    def test_toute_autre_fonction_passe_par_la_meme_garde(self):
        try:
            Model(routed_config(self.f.c, 'assistant')).ask('case_brief', {'dossier': {'id': MID, 'nom': 'Démo'}, 'sources': [note()]})
        except Stop:
            pass
        self.assertTrue(self.sortis())
        for tu in t_ex.SECRETS:
            self.assertNotIn(tu, ' '.join(self.sortis()))

    def test_document_demande_la_note_reste_et_le_controle_le_dit(self):
        from agent import docrequest520 as D
        recu = {}
        ctx = {'extraits': [{'source': 'P1', 'fichier': 'Note entretien client.docx', 'texte': t_ex.NOTE}, {'source': 'P2', 'fichier': 'Facture.pdf', 'texte': 'Facture du 3 mars 2026.'}],
               'pieces_jointes': [{'source': 'J1', 'fichier': 'Note entretien client.docx', 'analyses': [{'synthese': 'Il ne peut pas dépasser 6 000 euros.'}], 'couverture': {}}]}

        def rediger(desk, request, *a):
            recu['dit'] = R.messages([{'role': 'user', 'content': 'Rédige.\n\n' + json.dumps({'demande': request, 'dossier': ctx}, ensure_ascii=False)}])[0]['content']
            return {'titre': 'x', 'paragraphes': [], 'a_completer': []}
        with patch.object(D, '_rediger', rediger), patch('agent.fiabilite135.lois_du_dossier', return_value=[]), patch('agent.fiabilite135.document', lambda desk, doc, *a: doc):
            doc = D.draft(self.d, 'Rédige une note sur la facture', 'note', ctx)
        for tu in (*t_ex.SECRETS, '6 000'):
            self.assertNotIn(tu, recu['dit'])
        self.assertIn('Facture du 3 mars 2026.', recu['dit'])
        self.assertIn('Note entretien client.docx', ' '.join(doc['verrou135']['lignes']))
        self.assertTrue(doc['verrou135']['word'])

    def test_image_d_une_note_interne_non_envoyee(self):
        self.assertTrue(R.titre_interne('/Dossiers/DEMO/Note entretien client.png'))
        self.assertFalse(R.titre_interne('/Dossiers/DEMO/Facture scannée.pdf'))
        from types import SimpleNamespace as O
        from agent import vision56106 as V
        image = O(image_masquee=lambda *a: self.fail('image préparée pour un service externe'), chemin='', nom='Note entretien client.png')
        jeton = V._LOT.set(O(pieces=[image], reserve=False, config=None, bilan=[]))      # noqa: SLF001
        try:
            with patch.object(V, 'capacite', return_value={'vision': True}):
                self.assertEqual(V.choisir(Model(routed_config(self.f.c, 'assistant'))), [])
        finally:
            V._LOT.reset(jeton)      # noqa: SLF001

    def test_la_fiche_d_une_note_attend_une_ia_du_cabinet(self):
        from agent import synthese5632 as S
        S.schema(self.d)
        with patch.object(S, '_docs', return_value=[{'path': '/Dossiers/DEMO/Note entretien client.docx', 'sha256': 'a1', 'text': t_ex.NOTE, 'etag': 'e'}]):
            r = S.build_job(self.d, {'matter': MID}, Model(routed_config(self.f.c, 'assistant')))
        self.assertEqual((self.sortis(), [x['error'] for x in r['errors']], r['pause']), ([], [S.NOTE_GARDEE], ''), r)
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM piece_digests5634').fetchone()[0], 0)
        self.assertEqual(self.d.db.execute('SELECT state FROM piece_state5634').fetchone()[0], 'retry_wait')

    def test_projet_de_courriel_ce_qui_est_reste_est_dit(self):
        with R.ouvrir():
            try:
                Model(routed_config(self.f.c, 'mail_drafting')).ask('manual_draft', {'incoming': {'sender': 'rose@courrier.test', 'subject': 'Facture', 'text': COURRIEL}, 'instruction_avocat': 'Réponds.', 'sources': [note()]})
            except Stop:
                pass
            self.assertEqual(len(R.lignes()), 2)
        self.assertTrue(self.sortis())
        self.assertNotIn('6 000', ' '.join(self.sortis()))


class Equipe(t_eq.Travailler):
    """Le Lecteur travaille sur place, le Rédacteur est une IA externe."""
    def setUp(self):
        super().setUp()
        idx = DocumentIndex(self.f.c['state_dir'])
        idx.put_source(MID, '/Dossiers/DEMO/Note entretien client.docx', NOTE_BAIL, 'e2', '2026-09-02')
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/Note entretien client.docx', 'e2', '2026-09-02', NOTE_BAIL, ''))
        idx.db.commit()
        idx.db.close()
        vrai = Q._Voix.__init__      # noqa: SLF001

        def init(v, desk, modele, a, *r):
            vrai(v, desk, modele, a, *r)
            v.local = a['role'] not in self.dehors
        for p in (patch.object(Q._Voix, '__init__', init), patch.object(Q._Voix, 'autoriser', lambda v: None), patch.object(Q._Travail, 'fermees', lambda t, v: set()),      # noqa: SLF001
                  patch('agent.externe135.ia_locale', lambda desk: (lambda *a, **k: json.dumps({'communicables': [1], 'consignes': []})))):
            p.start()
            self.addCleanup(p.stop)

    dehors = ('redacteur',)

    def test_redacteur_externe_sans_la_note_ni_ce_que_le_lecteur_en_tire(self):
        self.composer('lecteur', 'redacteur')
        t_eq.IA.gestes['lecteur'] = 'Le client irait à huit mille (P2).'
        fil = self.confier()
        self.faire()
        lus = [x for s, _, _, x in t_eq.IA.appels if s == 'lecteur']
        self.assertIn('8 000', lus[0])
        ecrits = [x for s, _, _, x in t_eq.IA.appels if s in ('redaction', 'releve')]
        self.assertTrue(ecrits)
        for x in ecrits:
            for tu in ('8 000', 'huit mille', 'retrouvé', 'entretien client'):
                self.assertNotIn(tu, x)
            self.assertIn('Les clés ont été rendues le 5 mars 2026', x)
        self.assertIn('Gardé au cabinet', self.fil(fil)[1])

    def test_relecteur_externe_d_un_projet_ecrit_ici(self):
        self.dehors = ('contradicteur',)
        self.composer('redacteur', 'contradicteur')
        self.confier()
        self.faire()
        self.assertEqual(self.parts()[1]['etat'], 'fait', self.parts()[1])      # le projet ne livre rien : il peut être relu
        self.assertTrue([x for s, _, _, x in t_eq.IA.appels if s == 'contre'])
        for s, _, _, x in t_eq.IA.appels:
            if s in ('contre', 'objections'):
                self.assertNotIn('8 000', x)

    def test_projet_qui_livre_une_confidence_jamais_relu_dehors(self):
        self.dehors = ('contradicteur',)
        t_eq.IA.gestes['redaction'] = t_eq.PROJET + '\n\nNotre client accepterait de payer 8 000 euros au maximum.'
        self.composer('redacteur', 'contradicteur')
        self.confier()
        self.faire()
        self.assertEqual(self.parts()[1]['motif'], Q.MESSAGES['equipe134_pieces_reservees'])

    def test_confidence_dans_la_demande(self):
        self.composer('redacteur')
        self.confier('Confie à mon équipe : rédige la mise en demeure au locataire en sachant que notre plafond est de 8 000 euros')
        self.faire()
        self.assertEqual([s for s, *_ in t_eq.IA.appels if s in ('redaction', 'releve')], [])
        self.assertEqual(self.parts()[0]['motif'], Q.MESSAGES['externe135_confidence'])


NOTE_BAIL = 'Les clés ont été rendues le 5 mars 2026. Le client accepterait de payer 8 000 euros au maximum. Il a déjà retrouvé un local et ne veut pas que le bailleur le sache.'
for nom in [n for n in dir(t_eq.Travailler) if n.startswith('test_')]:      # seuls les essais de ce fichier
    setattr(Equipe, nom, None)
del nom

if __name__ == '__main__':
    unittest.main()

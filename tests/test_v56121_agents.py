"""5.6.121 (lot AG) : créer un agent en quelques mots, galerie d'exemples, essai sans effet, activation, passage planifié, pause.

Faux modèle local (``test_v56121_outils.FauxModele``) ; aucune connexion hors de 127.0.0.1 ; données fictives (DOS-001, DURAND, example.test).
"""
import json
import unittest
from unittest.mock import patch

from agent import agents56121 as ag, assistant56121 as asst, outils56121 as ot, routines5652 as rt
from agent.common import Stop
from test_v56121_outils import AVOCAT, ASSISTANT, Base, FauxModele


class Agents(Base):
    def setUp(self):
        super().setUp()
        self.modele = FauxModele()
        p = patch.object(asst, 'FABRIQUE_MODELE', lambda desk, dossier: self.modele)
        p.start()
        self.addCleanup(p.stop)

    def routines(self):
        rt.ensure_schema(self.d)
        return self.d.db.execute("SELECT id, task_type, enabled, permissions_json FROM routines5652 WHERE task_type='agent' AND deleted_at IS NULL").fetchall()

    def test_AG1_galerie_huit_exemples_lire_et_preparer_seulement(self):
        g = ag.galerie()
        self.assertEqual([x['id'] for x in g], ['veille_dossier', 'pieces_manquantes', 'preparation_audience', 'suivi_impayes', 'surveillance_marque',
                                                'synthese_client', 'tri_courriels', 'veille_jurisprudence'])
        for x in g:
            self.assertTrue(x['fait'] and x['lit'] and x['produit'] and x['quand_libelle'])
            self.assertTrue(all(o['niveau'] in ('lire', 'preparer') for o in x['outils']), x['id'])
            f = ag.depuis_galerie(x['id'])
            self.assertEqual(f['outils'], [o['nom'] for o in x['outils']])
            rt.normalize_schedule(f['quand'])
        with self.assertRaises(Stop):
            ag.depuis_galerie('inconnu')

    def test_AG2_une_phrase_donne_une_fiche_dans_le_schema_ferme(self):
        self.modele.reponses.append({'nom': 'Relance prud’homale', 'frequence': 'hebdomadaire', 'jours': '1', 'heure': '08:15',
                                     'sources': 'Dossiers prud’homaux', 'resultat': 'Courriels au client à relire',
                                     'outils': ['lister_dossiers', 'fiche_dossier', 'preparer_brouillon', 'envoyer_courriel'],
                                     'consigne': 'Liste les dossiers prud’homaux sans nouvelle depuis 30 jours et prépare un courriel au client.'})
        f = ag.proposer_fiche(self.d, *AVOCAT, 'Chaque lundi, liste les dossiers prud’homaux sans nouvelle depuis 30 jours et prépare un courriel au client')
        self.assertEqual(f['source'], 'modele')
        self.assertEqual(f['quand'], {'freq': 'hebdomadaire', 'days': '1', 'time': '08:15'})
        self.assertEqual(f['outils'], ['lister_dossiers', 'fiche_dossier', 'preparer_brouillon'])
        self.assertEqual([x['nom'] for x in f['ecartes']], ['envoyer_courriel'])       # outil d'action écarté et signalé
        self.assertIn('À valider', f['validation'])
        enum = self.modele.demandes[0]['schema']['properties']['outils']['items']['enum']
        self.assertIn('lister_dossiers', enum)
        self.assertEqual(self.routines(), [])                                          # le modèle ne crée rien

    def test_AG2_sans_modele_lecture_par_regles(self):
        def indisponible(desk, dossier):
            raise Stop('ot56121_modele_indisponible')
        with patch.object(asst, 'FABRIQUE_MODELE', indisponible):
            f = ag.proposer_fiche(self.d, *AVOCAT, 'Chaque lundi à 9h, relance les impayés et prépare un courriel au client')
        self.assertEqual(f['source'], 'regles')
        self.assertEqual(f['quand'], {'freq': 'hebdomadaire', 'days': '1', 'time': '09:00'})
        self.assertTrue({'factures_a_suivre', 'preparer_relances', 'preparer_brouillon'} <= set(f['outils']))
        with self.assertRaises(Stop) as refus:
            ag.proposer_fiche(self.d, *AVOCAT, 'court')
        self.assertEqual(str(refus.exception), 'ag56121_phrase_requise')

    def test_AG3_essai_sans_effet(self):
        fiche = ag.depuis_galerie('synthese_client')
        self.modele.reponses += [
            {'etapes': [{'outil': 'fiche_dossier', 'arguments': {}}, {'outil': 'preparer_brouillon', 'arguments': {'corps': 'Point d’avancement'}},
                        {'outil': 'inscrire_agenda', 'arguments': {'titre': 'x', 'debut': 'y'}}]},
            {'etapes': [{'outil': 'preparer_brouillon', 'arguments': {'corps': 'Bonjour, voici le point de la semaine.', 'destinataires': 'client@example.test'}}]}]
        out = ag.essayer(self.d, *AVOCAT, fiche, 'DOS-001', prefix='/agent-courriel', auth=self.auth)
        self.assertTrue(out['essai'])
        self.assertEqual([(x['outil'], x['etat']) for x in out['etapes']], [('fiche_dossier', 'fait'), ('preparer_brouillon', 'essai')])
        self.assertIn('rien n’a été créé', out['etapes'][1]['message'])
        enum = self.modele.demandes[0]['schema']['properties']['etapes']['items']['properties']['outil']['enum']
        self.assertEqual(sorted(enum), sorted(fiche['outils']))                     # seulement les outils de l'agent, jamais « agir »
        self.assertEqual(self.routines(), [])
        self.assertEqual(ot.propositions(self.d, *AVOCAT), [])
        self.assertEqual({r[0] for r in self.journal()}, {'essai'})
        self.assertEqual(self.f.box.appended, [])                                     # aucun brouillon déposé

    def test_AG3_activation_passage_planifie_pause_modifier_dupliquer(self):
        fiche = ag.depuis_galerie('veille_dossier')
        fiche['dossiers'] = ['DOS-001']
        with self.assertRaises(Stop):                                                  # assistant : création refusée
            ag.enregistrer(self.d, *ASSISTANT, fiche)
        out = ag.enregistrer(self.d, *AVOCAT, fiche, activer=True, cle='essai-agent-0001')
        self.assertTrue(out['actif'])
        lignes = self.routines()
        self.assertEqual(len(lignes), 1)
        self.assertEqual(json.loads(lignes[0]['permissions_json'])['outils'], sorted(fiche['outils']))
        cartes = ag.cartes(self.d, *AVOCAT)
        self.assertEqual(cartes[0]['nom'], 'Veille d’un dossier')
        self.assertTrue(cartes[0]['prochain'])
        self.modele.reponses.append({'etapes': [{'outil': 'fiche_dossier', 'arguments': {}}, {'outil': 'echeances', 'arguments': {'jours': 7}}]})
        occ = rt.run_now(self.d, *AVOCAT, out['id'], 'clic-essai-0001')
        res = rt.execute(self.d, {'occurrence': occ['id']})
        self.assertEqual(res['state'], 'terminee', res)
        self.assertEqual({(r[0], r[6]) for r in self.journal()}, {('agent', 'ag:' + out['id'])})
        carte = ag.cartes(self.d, *AVOCAT)[0]
        self.assertIn('Terminée', carte['dernier'])
        self.assertEqual(carte['appels'], 2)
        from agent import routines520
        self.assertIn('Fiche du dossier', routines520.latest(self.d, 'r52:' + out['id'])['text'])
        row = rt.get(self.d, out['id'])
        rt.set_enabled(self.d, *AVOCAT, out['id'], False, row['version'])            # pause
        self.assertFalse(ag.cartes(self.d, *AVOCAT)[0]['actif'])
        modif = ag.modifier(self.d, *AVOCAT, out['id'], {**fiche, 'outils': ['fiche_dossier']}, rt.get(self.d, out['id'])['version'])
        self.assertEqual(ag.fiche_de(self.d, *AVOCAT, modif['id'])['outils'], ['fiche_dossier'])
        copie = rt.duplicate(self.d, *AVOCAT, out['id'])
        self.assertEqual(json.loads(copie['permissions_json'])['outils'], ['fiche_dossier'])
        self.assertFalse(copie['enabled'])

    def test_AG1_cartes_dans_mes_routines_et_lien_vers_la_galerie(self):
        from agent import web5652
        out = ag.enregistrer(self.d, *AVOCAT, ag.depuis_galerie('suivi_impayes'), activer=False)
        bloc = web5652.routines_block(self.d, {'owner': AVOCAT[0]}, '/agent-courriel', role=AVOCAT[1])
        self.assertIn('data-ag121-agent="%s"' % out['id'], bloc)
        self.assertIn('data-ag121-galerie-lien', bloc)
        self.assertIn('data-ag121-pause', bloc)
        self.assertEqual(bloc.count('id="r52-%s"' % out['id']), 1)                       # pas de seconde carte générique

    def test_AG4_garde_fous_un_agent_ne_cree_jamais_un_agent(self):
        noms = {o['nom'] for o in ot.outils_agent()}
        self.assertFalse(any(n.startswith(('inscrire', 'emettre', 'envoyer')) for n in noms))
        self.assertFalse(any('agent' in n or 'routine' in n for n in noms))
        fiche = ag.depuis_galerie('veille_dossier')
        with self.assertRaises(Stop) as refus:                                         # schéma fermé : un outil d'action est refusé à l'enregistrement
            ag.enregistrer(self.d, *AVOCAT, {**fiche, 'outils': ['fiche_dossier', 'inscrire_agenda']})
        self.assertEqual(str(refus.exception), 'ag56121_outil_interdit')
        with self.assertRaises(Stop):
            rt.create(self.d, AVOCAT[0], AVOCAT[1], {'title': 'Agent', 'task_type': 'agent', 'instruction': 'Relève les échéances', 'outils': ['envoyer_courriel']})
        self.modele.reponses.append({'etapes': [{'outil': 'creer_agent', 'arguments': {}}, {'outil': 'fiche_dossier', 'arguments': {}}]})
        out = ag.essayer(self.d, *AVOCAT, fiche, 'DOS-001')
        self.assertEqual([x['outil'] for x in out['etapes']], ['fiche_dossier'])
        with self.assertRaises(Stop):                                                  # dossier réservé : pas d'essai
            ag.essayer(self.d, *AVOCAT, fiche, 'DOS-002')
        self.assertEqual(self.routines(), [])


if __name__ == '__main__':
    unittest.main()

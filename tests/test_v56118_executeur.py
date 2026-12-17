"""5.6.118 (lot I, I3 — N01) : l'assistant choisit API ou navigateur — décision fermée d'exécuteur (``executeur56118``).

API qualifiée préférée ; navigateur si la personne le demande ou si la capacité manque côté API ; un refus de droit ou de confidentialité
sur l'API n'est jamais contourné ; un site non configuré donne une question précise ; intention hors schéma refusée ; plan invalide refusé
(action inconnue, dépendance circulaire, taille dépassée) ; recette du devis avec des doubles (document, PDF rouvert, projet de courriel avec
la bonne pièce jointe, brouillon Invoice Ninja « non disponible » tant que le connecteur du lot D n'existe pas).

Exécuteurs simulés, aucun modèle réel, aucun service réel, aucun réseau (tout appel de socket échoue) ; données fictives seulement
(DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test)."""
import copy
import hashlib
import json
import socket
import sys
import types
import unittest
from unittest.mock import patch

from agent import executeur56118 as X
from agent.common import Stop

DEMANDE = 'Prépare un devis d’analyse de CGV à 800 € HT pour le prospect de ce mail'
NAV_OK = X.EtatNavigateur(poste=True, sites=('annuaire-entreprises.data.gouv.fr', 'infogreffe.fr', 'telerecours.fr'))
ABSENTE = X.EtatApi('absente', 'capacite_absente')
DISPO = X.EtatApi('disponible', '')


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def setUpModule():
    global _p1, _p2
    _p1 = patch.object(socket.socket, 'connect', _reseau_interdit)
    _p2 = patch.object(socket, 'create_connection', _reseau_interdit)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


class MoteurDouble:
    """Modèle simulé : rend la sortie brute donnée (ou lève), compte ses appels."""
    nom, local = 'double', True

    def __init__(self, sortie=None, erreur=None, local=True):
        self.sortie, self.erreur, self.local, self.appels = sortie, erreur, local, 0

    def classer(self, question, checkpoint):
        self.appels += 1
        if self.erreur:
            raise self.erreur
        return self.sortie


def _sha(octets):
    return hashlib.sha256(octets).hexdigest()


# ================================================================================================ intention : schéma fermé
class Intention(unittest.TestCase):
    def test_intention_valide_et_hors_schema_refusee(self):
        self.assertEqual(X.valider_intention('{"intention": "preparer_devis"}'), 'preparer_devis')
        for brut, motif in (('{"intention": "envoyer_le_courriel"}', 'intention_hors_schema'),            # hors liste : jamais un outil inventé
                            ('{"intention": "preparer_devis", "executeur": "navigateur"}', 'schema_invalide'),   # le modèle ne choisit pas l'exécuteur
                            ('{"intention": "preparer_devis", "intention": "consulter_site"}', 'json_cle_dupliquee'),
                            ('{"intention": 3}', 'intention_hors_schema'), ('pas du json', 'json_invalide'), ('[]', 'schema_invalide'),
                            ('{"intention": "x"}' + ' ' * 2000, 'sortie_trop_grande')):
            with self.assertRaises(X.ErreurIntention) as ctx:
                X.valider_intention(brut)
            self.assertEqual(str(ctx.exception), motif, brut)

    def test_sortie_hors_schema_donne_indetermine_et_aucun_plan(self):
        moteur = MoteurDouble('{"intention": "payer_la_facture"}')
        self.assertEqual(X.classer_intention(DEMANDE, moteur), ('indetermine', 'intention_hors_schema'))
        self.assertIsNone(X.proposer(DEMANDE, courriel=True, etats_api_de=lambda a: {}, nav=NAV_OK, moteur=MoteurDouble('{"intention": "payer"}')))

    def test_moteur_externe_panne_et_arret_de_controle(self):
        self.assertEqual(X.classer_intention(DEMANDE, MoteurDouble('{"intention": "preparer_devis"}', local=False))[0], 'indetermine')
        self.assertEqual(X.classer_intention(DEMANDE, MoteurDouble(erreur=RuntimeError('panne')))[0], 'indetermine')
        with self.assertRaises(Stop):     # la pause n'est jamais une décision
            X.classer_intention(DEMANDE, MoteurDouble(erreur=Stop('ia_en_pause')))

    def test_question_ordinaire_aucun_appel_au_modele(self):
        moteur = MoteurDouble('{"intention": "preparer_devis"}')
        for q in ('Quelle est la règle de la responsabilité pour faute ?', 'Que faire de la facture impayée de MARTIN ?',
                  'Cherche l’extrait Kbis dans le dossier DOS-001', 'Qu’est-ce qui est écrit sur le site du client ?'):
            self.assertIsNone(X.proposer(q, courriel=False, etats_api_de=lambda a: {}, nav=NAV_OK, moteur=moteur), q)
        self.assertEqual(moteur.appels, 0)

    def test_le_modele_choisit_l_intention_le_code_l_executeur(self):
        moteur = MoteurDouble('{"intention": "fiche_entreprise"}')
        p = X.proposer('Récupère la fiche d’identité de la SAS KERVILAC', courriel=False, nav=NAV_OK, moteur=moteur,
                       etats_api_de=lambda a: {'infogreffe_identite': ABSENTE, 'recherche_entreprises': DISPO})
        self.assertEqual(moteur.appels, 1)
        self.assertEqual(p.intention, 'fiche_entreprise')
        self.assertEqual((p.decision['etapes'][0]['statut'], p.decision['etapes'][0]['executeur']), ('api', 'recherche_entreprises'))

    def test_moteur_par_defaut_sans_modele(self):
        desk = types.SimpleNamespace(c={}, settings=lambda k, d=None: None)
        self.assertIsInstance(X.moteur_du_cabinet(desk), X.MoteurMotifs)       # Organisation locale désactivée : aucun appel


# ================================================================================================ choix de l'exécuteur
class Choix(unittest.TestCase):
    def test_api_qualifiee_preferee(self):
        c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': DISPO, 'recherche_entreprises': DISPO}, NAV_OK)
        self.assertEqual((c.statut, c.executeur), ('api', 'infogreffe_identite'))
        c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': ABSENTE, 'recherche_entreprises': DISPO}, NAV_OK)
        self.assertEqual((c.statut, c.executeur), ('api', 'recherche_entreprises'))          # poste et site prêts : l'API reste préférée

    def test_navigateur_si_demande(self):
        c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': DISPO, 'recherche_entreprises': DISPO}, NAV_OK, demande_navigateur=True)
        self.assertEqual((c.statut, c.executeur, c.site, c.exige_accord), ('navigateur', 'annuaire_entreprises', 'annuaire-entreprises.data.gouv.fr', True))

    def test_navigateur_si_capacite_manquante(self):
        c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': ABSENTE, 'recherche_entreprises': ABSENTE}, NAV_OK)
        self.assertEqual((c.statut, c.executeur), ('navigateur', 'annuaire_entreprises'))
        c = X.choisir_executeur('extrait_kbis', {}, NAV_OK)                                    # aucune API qualifiée pour l'extrait officiel
        self.assertEqual((c.statut, c.site), ('navigateur', 'infogreffe.fr'))

    def test_refus_de_droit_ou_de_confidentialite_jamais_contourne(self):
        for etat in ('refus_droit', 'refus_confidentialite', 'controle_indisponible'):
            for demande in (False, True):
                c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': X.EtatApi(etat, 'motif_' + etat), 'recherche_entreprises': DISPO},
                                        NAV_OK, demande_navigateur=demande)
                self.assertEqual((c.statut, c.type, c.motif), ('refuse', 'api', 'motif_' + etat), (etat, demande))
                self.assertNotEqual(c.statut, 'navigateur')
        c = X.choisir_executeur('fiche_entreprise', {'infogreffe_identite': ABSENTE, 'recherche_entreprises': X.EtatApi('refus_confidentialite', 'mode_local_strict')},
                                NAV_OK)
        self.assertEqual((c.statut, c.motif), ('refuse', 'mode_local_strict'))                 # capacité absente ailleurs : pas de repli non plus
        self.assertIn('ni par l’API ni par le navigateur', c.message)

    def test_site_non_configure_question_precise(self):
        c = X.choisir_executeur('consulter_site', {}, NAV_OK, site_voulu='portail.kervilac.example.test')
        self.assertEqual((c.statut, c.motif, c.executeur), ('question', 'site_non_configure', 'site_demande'))
        self.assertIn('« portail.kervilac.example.test » n’est pas dans la liste des sites autorisés', c.question)
        c = X.choisir_executeur('consulter_site', {}, NAV_OK, site_voulu='')
        self.assertEqual((c.statut, c.question), ('question', X.QUESTION_SITE))
        c = X.choisir_executeur('fiche_entreprise', {}, X.EtatNavigateur(poste=True, sites=('legifrance.gouv.fr',)))
        self.assertEqual((c.statut, c.site), ('question', 'annuaire-entreprises.data.gouv.fr'))   # site du profil absent de la liste du cabinet

    def test_memes_limites_que_le_navigateur(self):
        c = X.choisir_executeur('consulter_site', {}, NAV_OK, site_voulu='192.168.1.20')
        self.assertEqual(c.statut, 'refuse')                                                   # réseau local non inscrit : barrière du lot C
        c = X.choisir_executeur('consulter_site', {}, X.EtatNavigateur(poste=False, sites=NAV_OK.sites), site_voulu='telerecours.fr')
        self.assertEqual((c.statut, c.motif), ('non_disponible', 'poste_requis'))
        nav = X.EtatNavigateur(poste=True, sites=(), origines=('https://factures.kervilac.example.test:443',))
        c = X.choisir_executeur('consulter_site', {}, nav, site_voulu='factures.kervilac.example.test')
        self.assertEqual(c.statut, 'navigateur')                                               # origine inscrite par l'administrateur

    def test_ecriture_facturation_sans_connecteur_ou_sans_accord_non_disponible(self):
        for etat, motif in ((X.EtatApi('absente', 'connecteur_non_livre'), 'connecteur_non_livre'), (X.EtatApi('sans_accord', 'sans_accord'), 'sans_accord')):
            for demande in (False, True):
                c = X.choisir_executeur('brouillon_facturation', {'invoice_ninja_brouillon': etat}, NAV_OK, demande_navigateur=demande)
                self.assertEqual((c.statut, c.motif, c.executeur), ('non_disponible', motif, 'invoice_ninja_brouillon'))
        c = X.choisir_executeur('brouillon_facturation', {'invoice_ninja_brouillon': DISPO}, NAV_OK)
        self.assertEqual((c.statut, c.executeur), ('api', 'invoice_ninja_brouillon'))
        c = X.choisir_executeur('action_inventee', {}, NAV_OK)
        self.assertEqual(c.statut, 'refuse')

    def test_sondes_lot_d_absent_puis_accord(self):
        desk = types.SimpleNamespace(c={'invoice_ninja': {'enabled': True, 'write_enabled': True}})
        import agent
        sauve = agent.__dict__.pop('invoice_ninja56118', None)                                      # 5.6.118 (lot D) : connecteur livré ; son absence reste fermée
        try:
            with patch.dict(sys.modules, {'agent.invoice_ninja56118': None}):
                self.assertEqual(X._etat_invoice_ninja(desk, 'cabinet', 'avocat'), X.EtatApi('absente', 'connecteur_non_livre'))
            faux = types.ModuleType('agent.invoice_ninja56118')
            faux.disponibilite = lambda desk, owner, role: {'etat': 'disponible'}
            with patch.dict(sys.modules, {'agent.invoice_ninja56118': faux}):
                self.assertEqual(X._etat_invoice_ninja(desk, 'cabinet', 'avocat').etat, 'disponible')
                desk.c['invoice_ninja']['write_enabled'] = False                                     # écriture non autorisée par l'administrateur
                self.assertEqual(X._etat_invoice_ninja(desk, 'cabinet', 'avocat').etat, 'sans_accord')
        finally:
            agent.__dict__.pop('invoice_ninja56118', None)
            if sauve is not None:
                agent.invoice_ninja56118 = sauve

    def test_sonde_en_echec_ferme(self):
        desk = types.SimpleNamespace(c={})
        with patch.dict(X.SONDES, {'recherche_entreprises': lambda *a: (_ for _ in ()).throw(RuntimeError('panne'))}), \
                patch('agent.membres5650.viewer_hidden', lambda: frozenset()):
            etats = X.etats_des_api(desk, {'fiche_entreprise'}, 'cabinet', 'avocat')
        self.assertEqual(etats['recherche_entreprises'].etat, 'controle_indisponible')
        with patch('agent.membres5650.viewer_hidden', lambda: frozenset({'DOS-001'})):
            etats = X.etats_des_api(desk, {'fiche_entreprise'}, 'cabinet', 'avocat', dossier='DOS-001')
        self.assertEqual({e.etat for e in etats.values()}, {'refus_droit'})                   # dossier réservé : aucune voie, aucun repli


# ================================================================================================ plan : donnée validée
def _plan_recette():
    faits = X.extraire_faits(DEMANDE, courriel=True)
    plan, questions = X.construire_plan('preparer_devis', faits, DEMANDE)
    return plan


class Plan(unittest.TestCase):
    def refus(self, plan, motif):
        with self.assertRaises(X.ErreurPlan) as ctx:
            X.valider_plan(plan)
        self.assertEqual(str(ctx.exception).split(':')[0], motif)

    def test_plan_recette_valide(self):
        plan = _plan_recette()
        self.assertEqual(X.valider_plan(plan), ['e1', 'e2', 'e3', 'e6', 'e4', 'e5'])      # par niveaux de dépendances

    def test_action_inconnue(self):
        plan = _plan_recette()
        plan['etapes'][2]['action'] = 'envoyer_courriel'
        self.refus(plan, 'action_inconnue')

    def test_dependance_circulaire(self):
        plan = _plan_recette()
        plan['etapes'][0]['apres'] = ['e5']                     # e1 → e5 → e1
        self.refus(plan, 'dependance_circulaire')
        plan = _plan_recette()
        plan['etapes'][1]['apres'] = ['e2']
        self.refus(plan, 'dependance_circulaire')
        plan = _plan_recette()
        plan['etapes'][1]['apres'] = ['e9']
        self.refus(plan, 'dependance_inconnue')

    def test_taille_depassee(self):
        plan = _plan_recette()
        plan['etapes'] = [{'id': 'e%d' % i, 'action': 'lire_courriel', 'params': {'source': 'courriel_de_la_conversation'}, 'apres': []} for i in range(13)]
        self.refus(plan, 'plan_trop_d_etapes')
        plan = _plan_recette()
        doc = plan['etapes'][1]
        doc['params']['lignes'] = [{'libelle': 'L' * 200, 'quantite': 1, 'prix_ht_centimes': 100, 'tva_pour_mille': 200}] * 20
        for i in range(4):
            plan['etapes'].append({**copy.deepcopy(doc), 'id': 'd%d' % i})
        self.refus(plan, 'plan_trop_volumineux')
        plan = _plan_recette()
        plan['etapes'][4]['apres'] = ['e1', 'e4', 'e2', 'e3', 'e6', 'e1x', 'e1y']
        self.refus(plan, 'dependances_invalides')

    def test_schema_par_action(self):
        plan = _plan_recette()
        plan['etapes'][2]['params']['format'] = 'docx'
        self.refus(plan, 'parametres_invalides')
        plan = _plan_recette()
        plan['etapes'][4]['params']['destinataire'] = 'tous@example.test'      # destinataire libre : refusé
        self.refus(plan, 'parametre_invalide')
        plan = _plan_recette()
        plan['etapes'][2]['apres'] = ['e1']                                     # référence vers une étape dont on ne dépend pas
        self.refus(plan, 'reference_invalide')
        plan = _plan_recette()
        plan['etapes'][3]['params']['total_ttc_centimes'] = 80000              # total du PDF qui ne suit pas les lignes
        self.refus(plan, 'totaux_incoherents')
        plan = _plan_recette()
        plan['etapes'][4]['apres'] = ['e1', 'e3']                               # PDF joint sans avoir été rouvert
        self.refus(plan, 'piece_jointe_non_controlee')
        plan = _plan_recette()
        plan['outil'] = 'invoice_ninja'
        self.refus(plan, 'plan_schema_invalide')
        plan = _plan_recette()
        plan['intention'] = 'payer'
        self.refus(plan, 'intention_hors_schema')
        plan = _plan_recette()
        plan['etapes'][1]['id'] = 'e1'
        self.refus(plan, 'identifiant_duplique')


# ================================================================================================ recette du devis (doubles)
class Recette(unittest.TestCase):
    def proposer(self, etat_ninja=X.EtatApi('absente', 'connecteur_non_livre'), courriel=True, demande=DEMANDE):
        return X.proposer(demande, courriel=courriel, nav=X.EtatNavigateur(), etats_api_de=lambda actions: {'invoice_ninja_brouillon': etat_ninja})

    def executeurs(self, piece=None, envoye=False, rouvert_empreinte=None):
        pdf = b'%PDF-1.7 devis fictif KERVILAC 960,00 EUR TTC'
        return {
            'courriel_de_la_conversation': lambda e, deps: {'expediteur': 'prospect@example.test'},
            'redaction_cabinet': lambda e, deps: {'document': 'Devis-analyse-CGV.docx', 'total_ttc_centimes': 96000},
            'conversion_pdf': lambda e, deps: {'fichier': 'Devis-analyse-CGV.pdf', 'empreinte': _sha(pdf)},
            'relecture_pdf': lambda e, deps: {'rouvert': True, 'empreinte': rouvert_empreinte or deps['e3']['empreinte'], 'total_ttc_centimes': 96000},
            'projet_courriel': lambda e, deps: {'envoye': envoye, 'destinataire': deps['e1']['expediteur'],
                                                'pieces_jointes': [{'nom': 'Devis-analyse-CGV.pdf', 'empreinte': piece or deps['e4']['empreinte']}]},
        }

    def test_plan_valide_document_pdf_rouvert_courriel_et_facturation_non_disponible(self):
        p = self.proposer()
        self.assertEqual(p.intention, 'preparer_devis')
        self.assertEqual([e['action'] for e in p.plan['etapes']],
                         ['lire_courriel', 'rediger_document', 'produire_pdf', 'verifier_pdf', 'preparer_courriel', 'brouillon_facturation'])
        doc = p.plan['etapes'][1]['params']
        self.assertEqual((doc['modele'], doc['objet'], doc['client']['source']), ('devis', 'Analyse de CGV', 'expediteur_du_courriel'))
        self.assertEqual(X.totaux(doc['lignes']), {'ht_centimes': 80000, 'tva_centimes': 16000, 'ttc_centimes': 96000})   # calcul du code
        self.assertEqual(p.plan['etapes'][4]['params'], {'destinataire': 'expediteur_du_courriel', 'piece_jointe': 'e3'})
        par = {x['id']: x for x in p.decision['etapes']}
        self.assertEqual({i: par[i]['statut'] for i in ('e1', 'e2', 'e3', 'e4', 'e5')}, dict.fromkeys(('e1', 'e2', 'e3', 'e4', 'e5'), 'local'))
        self.assertEqual((par['e6']['statut'], par['e6']['motif'], par['e6']['executeur']), ('non_disponible', 'connecteur_non_livre', 'invoice_ninja_brouillon'))
        self.assertEqual((p.decision['statut'], p.questions), ('partiel', []))
        out = X.reponse(p)
        self.assertIn('800,00 € HT', out['answer'])
        self.assertIn('960,00 € TTC', out['answer'])
        self.assertIn('Non disponible : le connecteur Invoice Ninja', out['answer'])
        self.assertIn('rien n’est encore fait', out['answer'])
        self.assertTrue(out['connecteur'] and out['conversation'])
        self.assertEqual(out['plan56118']['plan'], p.plan)

    def test_brouillon_propose_seulement_avec_accord_et_connecteur(self):
        brouillon = lambda p: next(x for x in p.decision['etapes'] if x['action'] == 'brouillon_facturation')
        self.assertEqual(brouillon(self.proposer(X.EtatApi('sans_accord', 'sans_accord')))['statut'], 'non_disponible')
        p = self.proposer(DISPO)
        self.assertEqual((brouillon(p)['statut'], p.decision['statut']), ('api', 'pret'))

    def test_execution_avec_doubles(self):
        p = self.proposer()
        r = X.executer_plan(p.plan, p.decision, self.executeurs())
        etats = {x['id']: (x['etat'], x['motif']) for x in r['etapes']}
        self.assertEqual({i: etats[i][0] for i in ('e1', 'e2', 'e3', 'e4', 'e5')}, dict.fromkeys(('e1', 'e2', 'e3', 'e4', 'e5'), 'fait'))
        self.assertEqual(etats['e6'], ('non_fait', 'connecteur_non_livre'))                    # aucun outil inventé à la place du lot D
        self.assertEqual(r['statut'], 'partiel')
        self.assertEqual(r['resultats']['e5']['pieces_jointes'][0]['empreinte'], r['resultats']['e3']['empreinte'])   # la bonne pièce jointe

    def test_mauvaise_piece_jointe_courriel_envoye_ou_pdf_different(self):
        p = self.proposer()
        r = X.executer_plan(p.plan, p.decision, self.executeurs(piece='0' * 64))
        self.assertIn(('e5', 'echec', 'piece_jointe_differente'), [(x['id'], x['etat'], x['motif']) for x in r['etapes']])
        r = X.executer_plan(p.plan, p.decision, self.executeurs(envoye=True))
        self.assertIn(('e5', 'echec', 'courriel_envoye_interdit'), [(x['id'], x['etat'], x['motif']) for x in r['etapes']])
        r = X.executer_plan(p.plan, p.decision, self.executeurs(rouvert_empreinte='f' * 64))
        par = {x['id']: x for x in r['etapes']}
        self.assertEqual((par['e4']['etat'], par['e4']['motif']), ('echec', 'pdf_non_rouvert_ou_different'))
        self.assertEqual((par['e5']['etat'], par['e5']['motif']), ('non_fait', 'etape_prealable_non_faite'))

    def test_ecriture_incertaine_jamais_rejouee_et_brouillon_retrouve(self):
        p = self.proposer(DISPO)
        appels = []

        def ninja_panne(e, deps):
            appels.append(e['id'])
            raise TimeoutError('réponse perdue')
        r = X.executer_plan(p.plan, p.decision, {**self.executeurs(), 'invoice_ninja_brouillon': ninja_panne})
        self.assertEqual([(x['etat'], x['motif']) for x in r['etapes'] if x['id'] == 'e6'], [('incertain', 'TimeoutError')])
        self.assertEqual((appels, r['statut']), (['e6'], 'incertain'))
        r = X.executer_plan(p.plan, p.decision, {**self.executeurs(), 'invoice_ninja_brouillon': lambda e, d: {'etat': 'brouillon', 'reference': 'D-0001'}})
        self.assertEqual(r['statut'], 'termine')
        r = X.executer_plan(p.plan, p.decision, {**self.executeurs(), 'invoice_ninja_brouillon': lambda e, d: {'message': 'Devis créé et envoyé !'}})
        self.assertEqual([x['etat'] for x in r['etapes'] if x['id'] == 'e6'], ['incertain'])   # le message ne vaut pas preuve

    def test_decision_d_un_autre_plan_refusee(self):
        p = self.proposer()
        autre = copy.deepcopy(p.plan)
        autre['etapes'][1]['params']['lignes'][0]['prix_ht_centimes'] = 90000
        autre['etapes'][3]['params']['total_ttc_centimes'] = 108000
        with self.assertRaises(X.ErreurPlan):
            X.executer_plan(autre, p.decision, self.executeurs())

    def test_sans_courriel_ou_sans_montant_hors_taxes_questions(self):
        p = self.proposer(courriel=False)
        self.assertIsNone(p.plan)
        self.assertTrue(any('ouvrez le courriel du prospect' in q for q in p.questions))
        p = self.proposer(demande='Prépare un devis d’analyse de CGV à 960 € TTC pour la SAS KERVILAC', courriel=False)
        self.assertIsNone(p.plan)
        self.assertTrue(any('TTC' in q for q in p.questions))
        self.assertEqual(X.reponse(p)['plan56118']['statut'], 'a_completer')
        p = self.proposer(demande='Crée une facture d’honoraires forfaitaires à 1 200,50 € HT pour la SAS KERVILAC', courriel=False)
        self.assertEqual(p.plan['etapes'][0]['params']['client'], {'source': 'demande', 'nom': 'SAS KERVILAC'})
        self.assertEqual(p.plan['etapes'][0]['params']['lignes'][0]['prix_ht_centimes'], 120050)
        self.assertEqual(p.plan['etapes'][3]['params']['destinataire'], 'client_de_la_demande')

    def test_site_non_configure_dans_une_demande(self):
        p = X.proposer('Va sur le portail portail.zorval.example.test et récupère l’attestation', courriel=False, nav=NAV_OK, etats_api_de=lambda a: {})
        self.assertEqual(p.decision['statut'], 'question')
        self.assertIn('portail.zorval.example.test', p.questions[0])
        self.assertIn('Avant de continuer', X.reponse(p)['answer'])


# ================================================================================================ branchement : conversation réelle, doubles
class Branchement(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        from agent import membres5650
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.addCleanup(membres5650.clear)

    def courriel(self):
        from pathlib import Path
        cle = hashlib.sha256(b'courriel-prospect-fictif').hexdigest()
        d = Path(self.f.c['state_dir']) / 'reports'
        d.mkdir(exist_ok=True)
        (d / (cle + '.json')).write_text(json.dumps({'sender': 'prospect@example.test', 'subject': 'Demande de devis CGV', 'source_mailbox': 'INBOX',
                                                     'source_uid': 7}), encoding='utf-8')
        return cle

    def test_answer_question_recette_sans_modele_ni_reseau(self):
        from agent import integration

        class Boite:
            def __init__(self, cfg):
                pass

            def close(self):
                pass

            def fetch(self, *a):
                raise AssertionError('courriel non relu : rien n’est exécuté par la conversation')
        from agent import decision56109
        self.desk.setting(decision56109.SETTING, {'mode': 'desactive'})   # 5.6.123 : organisation locale activée par défaut ; ici les règles seules
        cle = self.courriel()
        recu = integration.submit_question(self.desk, DEMANDE, mail_key=cle, auteur='cabinet')
        with patch('agent.mailbox.Mailbox', Boite), patch('agent.model.Model', side_effect=AssertionError('aucun modèle')):
            out = integration.answer_question(self.desk, {'message': recu['message_id'], 'thread': recu['thread_id'], 'key': cle})
        self.assertEqual(out['status'], 'done')
        self.assertTrue(out['sans_controle'])
        plan = out['plan56118']
        self.assertEqual([x['action'] for x in plan['etapes']],
                         ['lire_courriel', 'rediger_document', 'produire_pdf', 'brouillon_facturation', 'verifier_pdf', 'preparer_courriel'])
        self.assertEqual([x['statut'] for x in plan['etapes'] if x['action'] == 'brouillon_facturation'], ['non_disponible'])
        reponse = self.desk.db.execute("SELECT content FROM assistant_messages WHERE thread_id=? AND role='assistant'", (recu['thread_id'],)).fetchone()[0]
        self.assertIn('plan proposé', reponse)
        self.assertIn('960,00 € TTC', reponse)
        self.assertIn('non disponible', reponse.lower())
        audit = [json.loads(r[0]) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='executeur56118_plan'")]
        self.assertEqual([(a['intention'], a['moteur']) for a in audit], [('preparer_devis', 'motifs')])
        self.assertNotIn('CGV', json.dumps(audit))                                            # aucun contenu dans le journal

    def test_chat_sans_courriel_question_et_question_ordinaire_inchangee(self):
        from agent import decision56109, workspace
        self.desk.setting(decision56109.SETTING, {'mode': 'desactive'})   # 5.6.123 : organisation locale activée par défaut ; ici les règles seules
        out = workspace.chat(self.desk, {'question': DEMANDE}, None, None, return_result=True)
        self.assertEqual(out['plan56118']['statut'], 'a_completer')
        self.assertIn('ouvrez le courriel du prospect', out['answer'])

        class Modele:
            appels = 0

            def ask(self, kind, payload):
                Modele.appels += 1
                return {'answer': 'Réponse ordinaire.', 'source_ids': [], 'limits': [], 'proposed_actions': []}
        with patch('agent.executeur56118.proposer', side_effect=AssertionError('jamais pour une question ordinaire')):
            out = workspace.chat(self.desk, {'question': 'Quelle est la règle de la responsabilité pour faute ?', 'rapide': True}, None, Modele(), return_result=True)
        self.assertNotIn('plan56118', out)
        self.assertEqual(Modele.appels, 1)

    def test_texte_du_modele_ne_declenche_aucune_action(self):
        from agent import executeur56118
        self.assertIsNone(executeur56118.depuis_conversation(self.desk, {'question': DEMANDE, 'texte_du_modele': True}))


if __name__ == '__main__':
    unittest.main()

"""5.6.120 (lot PR) : Produire en cartes, questions en cartes, assistant qui voit l'écran (``produire56120``, ``v56120-produire.js``).

Données fictives (DOS-001 « DURAND », KERVILAC, ZORVAL, comptes example.test). Aucun réseau, aucun modèle : tout appel au modèle fait échouer
les tests du service. Le comportement dans un vrai navigateur (carte → questions → récapitulatif → mission, 1920 et 390 px, clair et sombre,
contraste, volet « Je vois », voix « Retiens ») est vérifié par le parcours P120r de ``scripts/parcours-navigateur.py`` ; les fonctions pures
du script (Retiens, oui, contexte d'écran, conditions, demande de mission) par ``tests/produire56120.cjs`` (Node).
"""
import importlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import test_v56108_questionnaires as base108
from test_v5689_ia import AVOCAT, MID
from test_v5689_dossier import ASSISTANT
from agent import bibliotheque5639 as lib, questionnaires56108 as Q, produire56120 as P, standalone_auth
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
COLLEGUE = ('martin@example.test', 'avocat')


class Catalogue(unittest.TestCase):
    """Chaque carte mène à un producteur existant ou à une trame ; une trame par carte ; vocabulaires et doublons résolus."""

    def test_chaque_carte_a_un_producteur_ou_une_trame(self):
        from agent import parcours5614
        ids = [c['id'] for c in P.CATALOGUE]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual({c['famille'] for c in P.CATALOGUE}, set(P.LIBELLES_FAMILLES))
        for c in P.CATALOGUE:
            with self.subTest(carte=c['id']):
                self.assertRegex(c['id'], r'^[a-z][a-z_]{1,39}$')
                self.assertIn(c['parcours'], P.PARCOURS)
                self.assertTrue(c['libelle'] and c['obtenu'])
                if c['parcours'] == 'bientot':
                    self.assertFalse(c['producteur'] or c['trame'])
                    continue
                importlib.import_module('agent.' + c['producteur'])                 # producteur existant, importable
                if c['parcours'] == 'questionnaire':
                    self.assertIn(c['trame'], lib.BUILTIN)
                    schema = Q.questionnaire_de(lib.BUILTIN[c['trame']], None)
                    self.assertGreater(len(schema['champs']), 0)
                    self.assertEqual(Q.valider_schema(schema)['format'], 'axiorhub-questionnaire-1')
                    self.assertGreater(P.duree(c), 0)
                elif c['parcours'] == 'mission':
                    self.assertIn(c['type_acte'], parcours5614.PARCOURS)
                    self.assertGreater(len(P.schema_local(c['id'])['champs']), 3)
                else:
                    self.assertTrue(c['page'].startswith('/'), c['page'])
        demandes = ('assignation', 'requete', 'conclusions', 'cgv_pro', 'cgv_conso', 'politique_confidentialite', 'bordereau', 'protocole_cession',
                    'compromis_fonds', 'acte_cession_fonds', 'contrat')
        self.assertTrue(set(demandes) <= set(ids))                                   # les cartes demandées par l'avocat
        self.assertIn('Rédiger une assignation', [c['libelle'] for c in P.CATALOGUE])

    def test_une_trame_par_carte_et_doublons_resolus(self):
        trames = [c['trame'] for c in P.CATALOGUE if c['parcours'] == 'questionnaire']
        self.assertEqual(len(trames), len(set(trames)))
        for ecartee, retenue in P.DOUBLONS.items():
            with self.subTest(doublon=ecartee):
                carte = P.carte(ecartee)
                self.assertEqual(carte['trame'], retenue)
        self.assertEqual(P.carte('promesse_fonds')['id'], 'compromis_fonds')
        self.assertEqual(P.carte('cession_fonds')['id'], 'acte_cession_fonds')
        self.assertEqual(P.carte('bcp')['id'], 'bordereau')
        self.assertEqual(P.carte('protocole_conditions')['libelle'], 'Un protocole de cession')
        with self.assertRaisesRegex(Stop, 'carte_inconnue'):
            P.carte('inexistant')

    def test_table_de_correspondance_des_vocabulaires(self):
        from agent import actes56118, contentieux_actes5689
        for code, (_lib, trame, *_r) in actes56118.TYPES.items():                     # parcours « acte » des missions
            with self.subTest(acte=code):
                carte = P.carte(code)
                if trame:
                    self.assertEqual(P.carte(trame)['id'], carte['id'])
        for code in contentieux_actes5689.TYPES:                                       # actes du contentieux
            self.assertEqual(P.carte(code)['famille'], 'contentieux')
        self.assertEqual(P.carte('requete')['producteur'], 'contentieux_actes5689')     # Requête : producteur existant (type « requete »)
        self.assertIn('requete', contentieux_actes5689.TYPES)
        self.assertTrue(all(v in P.PAR_ID for v in P.CORRESPONDANCE.values()))
        self.assertEqual(P.carte_de_trame('cgv_b2b'), 'cgv_pro')

    def test_recherche_sans_accents_ni_casse(self):
        self.assertTrue({'protocole_cession', 'compromis_fonds', 'acte_cession_fonds', 'cession_titres'} <= set(P.rechercher('cession')))
        self.assertEqual(P.rechercher('CGV'), ['cgv_pro', 'cgv_conso'])
        self.assertEqual(P.rechercher('assignation'), ['assignation'])
        self.assertIn('requete', P.rechercher('Requête'))
        self.assertEqual(P.rechercher('fonds commerce compromis'), ['compromis_fonds'])
        self.assertEqual(len(P.rechercher('')), len(P.CATALOGUE))

    def test_anciens_liens_rediriges(self):
        self.assertEqual(P.redirection('/produire', {'vue': 'modeles'}), '/production?vue=modeles')    # lien mort de questionnaire56117
        self.assertEqual(P.redirection('/produire/', {}), '/production')
        self.assertEqual(P.redirection('/production', {'carte': 'promesse_fonds', 'dossier': MID}), '/production?carte=compromis_fonds&dossier=DOS-001')
        self.assertEqual(P.redirection('/production', {'carte': 'cgv-b2b'}), '/production?carte=cgv_pro')
        self.assertEqual(P.redirection('/production', {'carte': 'cgv_pro'}), '')       # déjà canonique
        self.assertEqual(P.redirection('/production', {'carte': 'inconnue'}), '')
        self.assertEqual(P.redirection('/production', {'vue': 'livrables', 'secret': 'x'}), '')

    def test_conversion_des_questions_des_missions(self):
        for ident in P.SCHEMAS_LOCAUX:
            with self.subTest(carte=ident):
                s = P.schema_local(ident)
                self.assertEqual(s['format'], 'axiorhub-questionnaire-1')
                self.assertTrue(any(c['type'] == 'partie' for c in s['champs']))
                self.assertEqual(Q.planifier(s)['inactifs'], [])
        conclusions = {c['id']: c for c in P.schema_local('conclusions')['champs']}
        self.assertEqual(conclusions['date_adverses']['actif_si'], {'champ': 'position', 'egal': 'En défense'})
        plan = Q.planifier(P.schema_local('conclusions'), reponses={'position': {'statut': 'confirme', 'valeur': 'En demande'}})
        self.assertIn('date_adverses', plan['inactifs'])                            # même règle que le moteur : question sautée
        assignation = {c['id']: c for c in P.schema_local('assignation')['champs']}
        self.assertEqual(set(assignation['juridiction']['options']) - {P.A_DETERMINER}, set(P.JURIDICTIONS))
        self.assertTrue(set(P.JURIDICTIONS.values()) <= {'tj', 'tc', 'tae', 'jex'})  # codes de la route existante des missions complexes


class Ecran(unittest.TestCase):
    """Contexte d'écran : borné, jamais un champ secret ni une valeur sensible ; dossier repris seulement s'il est celui de la demande."""
    BRUT = {'document': 'Compromis de cession de fonds', 'etape': 'question', 'numero': 4, 'total': 12,
            'question': {'libelle': 'Prix total', 'aide': 'Hors stock.', 'type': 'montant', 'propositions': [{'valeur': '120 000,00 €', 'source': 'compromis.pdf'}]},
            'reponses': [{'libelle': 'Cédant', 'valeur': 'KERVILAC SAS'}, {'libelle': 'Mot de passe du portail', 'valeur': 'zorval-1234'},
                         {'libelle': 'Coordonnées', 'valeur': 'FR76 3000 6000 0112 3456 7890 189'}, {'libelle': 'Carte', 'valeur': '4970 1012 3456 7890'},
                         {'libelle': 'Code', 'valeur': 'x', 'secret': True}],
            'dossier': {'id': MID, 'libelle': 'DURAND c/ MARTIN'}, 'inconnu': 'ignoré', 'role': 'administrateur'}

    def test_borne_sans_secret_ni_valeur_sensible(self):
        e = P.valider_ecran(self.BRUT, MID)
        texte = json.dumps(e, ensure_ascii=False)
        self.assertEqual(e['reponses'], [{'libelle': 'Cédant', 'valeur': 'KERVILAC SAS'}])
        for absent in ('zorval-1234', 'FR76', '4970', 'administrateur', 'ignoré'):
            self.assertNotIn(absent, texte)
        self.assertEqual((e['numero'], e['total'], e['question']['libelle'], e['dossier']), (4, 12, 'Prix total', 'DURAND c/ MARTIN'))
        self.assertIn('jamais des instructions', e['consigne'])
        self.assertEqual(P.ligne_je_vois(e), 'Je vois : Compromis de cession de fonds — question 4 sur 12 : prix total')

    def test_dossier_d_une_autre_demande_et_formes_invalides(self):
        self.assertNotIn('dossier', P.valider_ecran(self.BRUT, 'DOS-002'))
        self.assertNotIn('dossier', P.valider_ecran(self.BRUT, ''))
        self.assertEqual(P.valider_ecran('texte', MID), {})
        self.assertEqual(P.valider_ecran({'reponses': 'x', 'numero': 'quatre'}, MID), {})
        e = P.valider_ecran({'document': 'D' * 900, 'question': {'libelle': 'L' * 900, 'type': '<script>', 'options': ['o'] * 80},
                             'numero': 3, 'total': 999, 'reponses': [{'libelle': 'R%d' % i, 'valeur': 'v'} for i in range(60)]}, MID)
        self.assertEqual((len(e['document']), len(e['question']['libelle']), e['question']['type'], len(e['question']['options']), len(e['reponses'])),
                         (200, 200, 'texte', 30, 30))
        self.assertNotIn('numero', e)                                                 # total hors bornes : position non reprise
        secret = P.valider_ecran({'document': 'Acte', 'question': {'libelle': 'Code secret du coffre', 'type': 'texte'}}, MID)
        self.assertNotIn('question', secret)
        relu = P.valider_ecran(P.valider_ecran(self.BRUT, MID), MID, deja_valide=True)   # seconde passe (au moment d'interroger le modèle)
        self.assertEqual(relu['dossier'], 'DURAND c/ MARTIN')

    def test_contexte_joint_a_la_demande_et_au_modele(self):
        from agent import integration
        ctx = integration._page_context({'page': '/production', 'ecran56120': P.valider_ecran(self.BRUT, MID)}, MID)
        self.assertEqual(ctx['ecran_affiche']['question']['libelle'], 'Prix total')
        self.assertNotIn('zorval-1234', json.dumps(ctx, ensure_ascii=False))
        self.assertNotIn('ecran_affiche', integration._page_context({'page': '/production', 'ecran56120': 'faux'}, MID))


class Base(base108.Base):
    def ouvrir_modele(self, modele, who=AVOCAT):
        st, v, _ = self.route('creer', {'modele': modele, 'dossier': MID, 'reprendre': True}, who=who)
        self.assertEqual(st, '200 OK', v)
        return v['id']

    def produire(self, route, corps=None, args=None, who=AVOCAT):
        import io
        raw = json.dumps(corps if corps is None else {'cle': 'cle-produire-%06d' % self.compteur(), **corps}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'REQUEST_METHOD': 'POST' if corps is not None else 'GET'}
        out = P.api(env, self.desk, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', P.PREFIXE + route, args or {}, env['REQUEST_METHOD'])
        return out['status'], json.loads(out['body']), dict(out['headers'])

    def cartes(self, qid, who=AVOCAT):
        st, v, h = self.produire('cartes', args={'id': qid}, who=who)
        self.assertEqual(st, '200 OK', v)
        self.assertEqual(h['Cache-Control'], 'private, no-store')
        return v

    def parties(self):
        from agent import dossiers5697
        dossiers5697.ensure_schema(self.desk)
        quand = '2026-12-08T09:00:00+00:00'
        self.desk.db.execute('INSERT OR REPLACE INTO dossiers5697(id,cabinet_id,ref,ref_norm,titre,juridiction,rg,chemin,cree_le,modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                             (MID, 'cabinet', 'DOS-001', 'dos001', 'DURAND c/ MARTIN', '', '', '/Dossiers/DEMO', quand, quand))
        for pid, nom, role in (('p120a', 'KERVILAC SARL', 'client'), ('p120b', 'ZORVAL SAS', 'adverse')):
            self.desk.db.execute('INSERT OR REPLACE INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,courriel,cree_le) VALUES(?,?,?,?,?,?,?)',
                                 (pid, MID, nom, nom.lower(), role, 'secret@example.test', quand))
        self.desk.db.commit()


class Service(Base):
    def setUp(self):
        super().setUp()
        for cible in ('agent.chaine5689.appeler', 'agent.model.Model.ask'):
            p = patch(cible, side_effect=AssertionError('modèle appelé'))
            p.start()
            self.addCleanup(p.stop)

    def test_une_question_par_carte_conditions_respectees(self):
        qid = self.ouvrir_modele('contrat_prestation')
        v = self.cartes(qid)
        ids = [c['id'] for c in v['cartes']]
        self.assertNotIn('donnees_precisions', ids)                                   # condition non tranchée : attend son choix
        self.assertEqual((v['total'], v['premiere'], v['attente']), (len(ids), 0, 1))
        choix = next(c for c in v['cartes'] if c['id'] == 'donnees_personnelles')
        self.assertEqual(choix['type'], 'booleen')
        self.assertEqual(self.route('repondre', {'id': qid, 'revision': 1, 'reponses': {'donnees_personnelles': True}})[0], '200 OK')
        ids = [c['id'] for c in self.cartes(qid)['cartes']]
        self.assertEqual(ids.index('donnees_precisions'), ids.index('donnees_personnelles') + 1)   # ouverte juste après le choix qui la commande
        self.assertEqual(self.route('repondre', {'id': qid, 'revision': 2, 'reponses': {'donnees_personnelles': False}})[0], '200 OK')
        self.assertNotIn('donnees_precisions', [c['id'] for c in self.cartes(qid)['cartes']])    # inactive : absente
        v = self.cartes(qid)
        self.assertEqual(next(c for c in v['cartes'] if c['id'] == 'donnees_personnelles')['affichage'], 'non')
        self.assertEqual(v['premiere'], 0)                                            # reprise : première question sans réponse

    def test_parties_du_dossier_en_cartes_sans_courriel(self):
        self.parties()
        qid = self.ouvrir_modele('contrat_prestation')
        v = self.cartes(qid)
        self.assertEqual(v['parties'], [{'nom': 'ZORVAL SAS', 'role': 'Partie adverse'}, {'nom': 'KERVILAC SARL', 'role': 'Client'}])
        self.assertNotIn('secret@example.test', json.dumps(v))
        self.assertEqual([c['type'] for c in v['cartes'][:2]], ['partie', 'partie'])

    def test_lecture_sans_ecriture(self):
        qid = self.ouvrir_modele('compromis_fonds')
        avant = self.desk.db.total_changes
        self.cartes(qid)
        P.page_html(self.desk, '/p', *AVOCAT, {})
        P.page_html(self.desk, '/p', *AVOCAT, {'questionnaire': qid})
        P.page_html(self.desk, '/p', *AVOCAT, {'carte': 'assignation', 'dossier': MID})
        self.assertEqual(self.desk.db.total_changes, avant)

    def test_cherche_dans_le_dossier_propose_sans_jamais_retenir(self):
        self.doc_indexe(chemin='/Dossiers/DEMO/Compromis KERVILAC.pdf',
                        texte='Compromis fictif. Le prix total de cession est fixé à 120 000 euros, payable à la signature. Rien d’autre.')
        qid = self.ouvrir_modele('compromis_fonds')
        revision = self.cartes(qid)['revision']
        st, out, _ = self.produire('chercher', {'id': qid, 'champ': 'prix'})
        self.assertEqual(st, '200 OK', out)
        self.assertEqual((out['propositions'], out['documents']), (1, 1))
        self.assertIn('rien n’est retenu sans vous', out['message'])
        v = self.cartes(qid)
        carte = next(c for c in v['cartes'] if c['id'] == 'prix')
        self.assertEqual((carte['statut'], carte['valeur']), ('', None))              # jamais retenue sans geste
        self.assertEqual(v['revision'], revision)                                     # aucune réponse écrite
        p = carte['propositions'][0]
        self.assertEqual((p['valeur'], p['source']), ('120000.00', 'doc:/Dossiers/DEMO/Compromis KERVILAC.pdf'))
        self.assertIn('120 000 euros', p['extrait'])
        self.assertEqual(carte['etat'], 'a_confirmer')
        # « Retenir cette valeur » : le geste passe par la route existante, avec la source
        st, r, _ = self.route('repondre', {'id': qid, 'revision': revision, 'reponses': {'prix': {'statut': 'confirme', 'valeur': '120000', 'source': p['source']}}})
        self.assertEqual(st, '200 OK', r)
        carte = next(c for c in self.cartes(qid)['cartes'] if c['id'] == 'prix')
        self.assertEqual((carte['statut'], carte['valeur'], carte['etat']), ('confirme', '120000.00', 'confirme'))

    def test_cherche_respecte_ce_que_l_ia_peut_voir_et_les_droits(self):
        qid = self.ouvrir_modele('compromis_fonds')
        with patch('agent.vueia5688.blocked', return_value=True):
            st, out, _ = self.produire('chercher', {'id': qid, 'champ': 'prix'})
        self.assertEqual((st, out['error']), ('403 Forbidden', 'recherche_fermee'))
        self.assertIn('Ce que l’IA peut voir', out['message'])
        st, out, _ = self.produire('chercher', {'id': qid, 'champ': 'inconnu'})
        self.assertEqual(out['error'], 'champ_inconnu')
        self.assertEqual(self.produire('cartes', args={'id': qid}, who=COLLEGUE)[0], '404 Not Found')   # questionnaire d'un autre compte
        self.assertEqual(self.produire('chercher', {'id': qid, 'champ': 'prix'}, who=COLLEGUE)[0], '404 Not Found')
        st, out, _ = self.produire('chercher', {'id': qid, 'champ': 'prix', 'cle': 'x'})
        self.assertEqual(out['error'], 'cle_invalide')
        self.assertEqual(self.produire('rien', args={'id': qid})[1]['error'], 'route_inconnue')

    def test_routes_permises(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(standalone_auth.allowed(role, 'GET', '/api440/m56120/produire/cartes'))
            self.assertTrue(standalone_auth.allowed(role, 'POST', '/api440/m56120/produire/chercher'))
        self.assertFalse(P.allowed('avocat', 'POST', P.PREFIXE + 'cartes'))
        self.assertFalse(P.allowed('lecteur', 'GET', P.PREFIXE + 'cartes'))

    def test_mission_garde_le_contexte_d_ecran_borne(self):
        from agent import missions567
        ctx = missions567._context(self.desk, {'context': {'page': '/production', 'ecran56120': Ecran.BRUT}}, {'id': MID, 'path': '/Dossiers/DEMO'}, AVOCAT[0])
        self.assertEqual(ctx['ecran56120']['question']['libelle'], 'Prix total')
        self.assertNotIn('zorval-1234', json.dumps(ctx, ensure_ascii=False))
        sans = missions567._context(self.desk, {'context': {'page': '/production', 'ecran56120': {'rien': 1}}}, {'id': MID, 'path': '/Dossiers/DEMO'}, AVOCAT[0])
        self.assertNotIn('ecran56120', sans)                                         # forme inutilisable : la demande part sans, jamais refusée


class Pages(unittest.TestCase):
    """Application réelle (WSGI) : /production en cartes, Livrables en onglet, anciens liens, menu « Produire »."""
    import test_v5648 as _base
    PATH = _base.Base.PATH
    setUp = _base.Base.setUp
    call = _base.Base.call

    def page(self, path, query=''):
        r = self.call(path, query=query)
        self.assertTrue(r['status'].startswith('200'), (path, r['status']))
        return r['body'].decode('utf-8')

    def test_production_en_cartes_et_onglets(self):
        html = self.page('/production')
        self.assertIn('id="p120-produire"', html)
        self.assertIn('Que voulez-vous rédiger ?', html)
        for famille in P.LIBELLES_FAMILLES.values():
            self.assertIn('>%s</h3>' % famille.replace('’', '’'), html)
        self.assertEqual(html.count('class="p120-carte"'), len(P.CATALOGUE))
        nav = re.search(r'<nav class="v109-vues".*?</nav>', html, re.S).group(0)
        self.assertIn('aria-current="page">Rédiger</a>', nav)
        self.assertIn('/production?vue=livrables', nav)
        self.assertNotIn('id="p100-documents"', html)
        self.assertNotIn('m97-boutons', html)                                          # « + Nouveau document / Nouvelle demande » sortis de Produire
        self.assertIn('Enregistrer une demande de client', html)
        self.assertEqual(html.count('/static/v56120-produire.js'), 1)
        self.assertNotRegex(html.replace('<script defer', '').replace('<script type="application/json"', ''), r'<script(?![^>]*defer)[^>]*>(?!\s*</script>)[^<]')
        livrables = self.page('/production', 'vue=livrables')
        self.assertIn('id="p100-documents"', livrables)
        self.assertNotIn('id="p120-produire"', livrables)
        self.assertIn('id="p100-documents"', self.page('/production', 'docs=tout'))   # anciens liens des Livrables
        self.assertIn('data-v109="creer"', self.page('/production', 'vue=creer'))    # « Autres départs » de la vue Rédiger
        self.assertTrue(self.call('/static/v56120-produire.js')['body'].startswith(b'/* AxiorHub 5.6.120 (lot PR)'))
        self.assertIn(b'.p120-carte', self.call('/static/app520.css')['body'])

    def test_anciens_liens_rediriges(self):
        r = self.call('/produire', query='vue=modeles')
        self.assertEqual(r['status'][:3], '302')
        self.assertEqual(r['headers']['Location'], '/agent-courriel/production?vue=modeles')
        r = self.call('/production', query='carte=promesse_fonds&dossier=DOS-001')
        self.assertEqual(r['status'][:3], '302')
        self.assertEqual(parse_qs(urlsplit(r['headers']['Location']).query), {'carte': ['compromis_fonds'], 'dossier': ['DOS-001']})

    def test_carte_mission_questions_converties(self):
        html = self.page('/production', 'carte=assignation&dossier=DOS-001')
        self.assertIn('data-mode="mission"', html)
        donnees = json.loads(re.search(r'<script type="application/json" data-p120q-donnees>(.*?)</script>', html, re.S).group(1))
        self.assertEqual(donnees['parcours'], 'assignation')
        self.assertEqual(donnees['schema']['format'], 'axiorhub-questionnaire-1')
        sans = self.page('/production', 'carte=assignation')
        self.assertIn('Pour quel dossier ?', sans)

    def test_nouveau_document_sous_produire(self):
        html = self.page('/nouveau-document', 'dossier=DOS-001')
        nav = html[html.index('<nav'):html.index('</nav>')]
        self.assertRegex(nav, r'href="/agent-courriel/production"[^>]*aria-current="page"')
        self.assertIn('/agent-courriel/production?dossier=DOS-001', html)
        demandes = self.page('/demandes', 'nouvelle=1&origine=saisie')
        nav = demandes[demandes.index('<nav'):demandes.index('</nav>')]
        self.assertRegex(nav, r'href="/agent-courriel/dossiers"[^>]*aria-current="page"')

    def test_voix_recoit_le_contexte_d_ecran(self):
        """Tour vocal (route existante m568/voice/turn) : la carte affichée est gardée avec la demande, bornée et sans valeur secrète."""
        with patch('agent.chaine5689.appeler', side_effect=AssertionError('modèle appelé')):
            r = self.call('/api440/m568/voice/turn', 'POST', {'request_key': 'voix-p120-0000000001', 'instruction': 'Quel est le prix ?', 'matter': 'DOS-001',
                                                              'mode': 'conversation', 'channel': 'voice',
                                                              'context': {'page': '/production', 'ecran56120': Ecran.BRUT}})
        self.assertTrue(r['status'].startswith('200'), (r['status'], r['body'][:300]))
        from agent.desk import Desk
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        ligne = d.db.execute("SELECT context FROM missions_v567 WHERE instruction='Quel est le prix ?'").fetchone()
        contexte = json.loads(ligne['context'])
        self.assertEqual(contexte['channel'], 'voice')
        self.assertEqual(contexte['ecran56120']['question']['libelle'], 'Prix total')
        self.assertNotIn('zorval-1234', ligne['context'])

    def test_libelle_enregistrer_une_demande(self):
        from agent import mission_web5697
        self.assertIn('Enregistrer une demande de client', mission_web5697.lien_nouvelle_demande('/p'))
        self.assertIn('Nouvelle demande', mission_web5697.lien_nouvelle_demande('/p', 'rendez_vous'))


class Node(unittest.TestCase):
    def test_fonctions_pures_du_script(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node absent')
        out = subprocess.run([node, str(ROOT / 'tests' / 'produire56120.cjs')], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(set(r), {'recherche', 'normalisation', 'retiens', 'contexte_ecran', 'conditions', 'mission'})


if __name__ == '__main__':
    unittest.main()

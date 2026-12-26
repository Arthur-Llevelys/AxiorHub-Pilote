"""5.6.119 (lot E) : forcer l'IA, les compétences ou les connecteurs depuis la zone d'instruction (``agent/forcages56119.py``).

Comportement vérifié : liste des choix permis selon les droits et les règles du dossier (seulement des choix actifs) ; refus lisible à l'envoi
d'un choix non permis (modèle externe en local strict, sur un dossier confidentiel, sans autorisation de données externes, correspondance entre
avocats ; modèle Ollama non installé ; trois compétences ; compétence désactivée ou modifiée depuis l'approbation ; connecteur réseau en local
strict ; « lecture seule » qui l'emporte) ; réglage de l'administrateur (``tous`` par défaut, ``avocats``, ``aucun``) ; portée « Pour cette
demande » ou « Pour toute la conversation » ; choix enregistrés avec la mission et gardés par la reprise, abandonnés seulement sur demande ;
``routed_config`` rend le modèle forcé, mais ni pour le navigateur supervisé ni pour le modèle de CONTRÔLE (décision 8) ; aucun repli quand
le modèle forcé ne répond pas ; journal des échanges et « Pourquoi cette proposition ? ».

Données fictives (DURAND, MARTIN, KERVILAC, DOS-001, example.test) ; aucun service réel : les seules connexions admises vont au bouclage.
"""
import json
from pathlib import Path
import secrets
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent import competences5632 as c32, competences56109 as C, data_policy5689 as dp, forcages56119 as F, missions567
from agent import selection_sources5697 as S
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
ADMIN = 'admin@example.test'
LOCAL, LOCAL2, EXTERNE = 'qwen3.5:9b', 'gemma3:4b', 'mistral-medium'
CONCLUSIONS = {'nom': 'Conclusions MARTIN', 'objectif': 'Rédiger des conclusions en défense dans un dossier civil, moyens et pièces compris.',
               'situations': 'conclusions en défense\nréponse aux conclusions adverses', 'etapes': 'Lire les conclusions adverses'}
BAIL = {'nom': 'Bail commercial KERVILAC', 'objectif': 'Analyser un bail commercial et son renouvellement, indexation du loyer comprise.',
        'situations': 'renouvellement du bail commercial\nrévision du loyer commercial', 'etapes': 'Lire le bail'}
CESSION = {'nom': 'Cession de fonds ZORVAL', 'objectif': 'Préparer la cession d’un fonds de commerce, du compromis à l’acte, formalités comprises.',
           'situations': 'cession de fonds de commerce\npromesse de cession', 'etapes': 'Lire le compromis'}


def connecteur(pid, outils, local=False, actif=True):
    item = {'id': 'connector-axiorhub-' + pid, 'kind': 'connector', 'provider': pid, 'enabled': actif, 'external_data_allowed': True,
            'last_test': {'status': 'ok', 'tool_specs': [{'name': n} for n in outils]}, 'purposes': ['legal_analysis', 'hearing']}
    if local:
        item['transport'] = 'integre'
    return item


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base = Path(t.name)
        (base / 'state').mkdir()
        private_json(base / 'matters.json', [
            {'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND', 'references': ['DOS-001'], 'aliases': ['DURAND'], 'correspondents': []},
            {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'], 'correspondents': []}])
        private_json(base / 'config.json', {
            'mode': 'drafts', 'state_dir': str(base / 'state'), 'matters_file': str(base / 'matters.json'), 'nextcloud': {'roots': ['/Dossiers']},
            'documents': {}, 'ollama': {'url': 'http://127.0.0.1:11434', 'model': LOCAL},
            'model_routing': {'control_model': LOCAL2},
            'ai_providers': {'mistral': {'type': 'mistral', 'enabled': True, 'external_data_allowed': True, 'url': 'https://api.mistral.example.test/v1',
                                         'model': EXTERNE, 'secret_file': ''},
                             'openrouter': {'type': 'openrouter', 'enabled': False, 'external_data_allowed': True, 'url': 'https://openrouter.example.test/v1',
                                            'model': 'modele-fictif', 'secret_file': ''},
                             'anthropic': {'type': 'anthropic', 'enabled': True, 'external_data_allowed': False, 'url': 'https://anthropic.example.test/v1',
                                           'model': 'modele-fictif-2', 'secret_file': ''}},
            'hybrid_routing': {'mode': 'manual', 'external_client_data_approved': True},
            'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'], 'inbox': 'INBOX',
                     'sent': 'Sent', 'drafts': 'Drafts', 'from_address': 'cabinet@example.test'}})
        self.desk = Desk(load_config(str(base / 'config.json')))
        self.addCleanup(lambda: self.desk.db.close())
        self.desk.c.setdefault('lawve_extensions', {}).update({
            'connector-axiorhub-justicelibre': connecteur('justicelibre', ['search']),
            'connector-axiorhub-de_bund': connecteur('de_bund', ['search_norms'], local=True),
            'connector-axiorhub-goodlegal': connecteur('goodlegal', ['search'], actif=False)})
        self.connexions = []
        vrai = socket.socket.connect
        moi = self

        def connect(sock, adresse):
            moi.connexions.append(adresse)
            if str(adresse[0]) not in ('127.0.0.1', '::1', 'localhost'):
                raise AssertionError('connexion réseau tentée vers %r' % (adresse,))
            return vrai(sock, adresse)
        for p in (patch.object(socket.socket, 'connect', connect),
                  patch('agent.choix_modele56109._installes', return_value=[LOCAL, LOCAL2, 'modele-distant:cloud']),
                  patch('agent.modeles_catalogue56109.connus', side_effect=lambda state_dir, pid: [EXTERNE] if pid == 'mistral' else None)):
            p.start()
            self.addCleanup(p.stop)
        F.oublier()
        self.addCleanup(F.oublier)

    def competence(self, form, approuver=True):
        sid = c32.create(self.desk, AVOCATE, form, scope='cabinet')['id']
        if approuver:
            C.approuver(self.desk, AVOCATE, sid)
        return sid

    def refus(self, code, forcages, matter='DOS-001', role='avocat', contexte=None):
        with self.assertRaises(Stop) as e:
            F.valider(self.desk, AVOCATE, role, forcages, matter, contexte=contexte)
        self.assertEqual(str(e.exception), code)
        self.assertTrue(F.message(code) and F.message(code) == F.MESSAGES[code])   # message lisible, jamais le code brut

    def modeles(self, matter='DOS-001'):
        return {(g['connexion'], m['modele']): g['acces'] for g in F.options(self.desk, AVOCATE, 'avocat', matter)['groupes'] for m in g['modeles']}

    def local_strict(self, bases=True, version=0):
        # 5.6.123 : bases de droit public admises en local strict par défaut ; bases=False : isolement complet choisi par le cabinet
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': version, 'bases_juridiques': bases}, ADMIN)


class Options(Base):
    def test_seulement_des_choix_actifs(self):
        sid = self.competence(CONCLUSIONS)
        eteinte = self.competence(BAIL, approuver=False)
        o = F.options(self.desk, AVOCATE, 'avocat', 'DOS-001')
        self.assertTrue(o['actif'])
        self.assertEqual(self.modeles(), {('ollama', LOCAL): 'local', ('ollama', LOCAL2): 'local', ('mistral', EXTERNE): 'externe'})
        # connexion désactivée, connexion externe sans autorisation d'envoi, modèle Ollama « cloud » : jamais proposés
        libelles = [m['libelle'] for g in o['groupes'] for m in g['modeles']]
        self.assertIn('Ollama | qwen3.5:9b', libelles)
        self.assertIn('Mistral (pays à vérifier) | mistral-medium', libelles)      # adresse d'essai inconnue (5.6.134)
        ids = [c['id'] for c in o['competences']]
        self.assertIn(sid, ids)
        self.assertNotIn(eteinte, ids)
        self.assertEqual({c['id']: c['acces'] for c in o['connecteurs']}, {'justicelibre': 'reseau', 'de_bund': 'local'})   # goodlegal désactivé
        self.assertEqual(o['max_competences'], 2)
        self.assertEqual(o['portee_defaut'], 'demande')
        # aucune connexion hors du bouclage pendant le calcul des listes
        self.assertTrue(all(a[0] in ('127.0.0.1', '::1', 'localhost') for a in self.connexions))

    def test_modele_local_non_qualifie_est_signale_sans_blocage(self):
        o = F.options(self.desk, AVOCATE, 'avocat', '')
        ollama = next(g for g in o['groupes'] if g['connexion'] == 'ollama')
        self.assertTrue(all(m['non_qualifie'] for m in ollama['modeles']))                   # aucune mesure « testé pour la rédaction »
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL}, ''))

    def test_ollama_muet_aucun_modele_local_invente(self):
        with patch('agent.choix_modele56109._installes', return_value=None):
            F.oublier()
            o = F.options(self.desk, AVOCATE, 'avocat', '')
        self.assertNotIn('ollama', [g['connexion'] for g in o['groupes']])
        self.assertTrue(any('Ollama ne répond pas' in n for n in o['notes']))


class ModeleRefuse(Base):
    def test_externe_propose_avec_avertissement_en_local_strict(self):
        # 5.6.124 (principe de l'avocat du 17 décembre 2026) : en mode local strict, l'utilisateur peut CHOISIR une IA externe ; l'avertissement
        # est porté par les options (local_strict) ; pseudonymisation et confirmation au point d'envoi (test_v56124_externe_local_strict)
        self.local_strict()
        self.assertEqual(self.modeles(), {('ollama', LOCAL): 'local', ('ollama', LOCAL2): 'local', ('mistral', EXTERNE): 'externe'})
        self.assertTrue(F.options(self.desk, AVOCATE, 'avocat', 'DOS-001')['local_strict'])
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'mistral|' + EXTERNE}, 'DOS-001'))
        # le modèle fixé par l'administrateur, lui, ne quitte jamais le local en mode local strict
        from agent.choix_modele56109 import verifier_autorise
        with self.assertRaises(Stop) as e:
            verifier_autorise(self.desk.c, 'mistral', self.desk.c['ai_providers']['mistral'], 'assistant')
        self.assertEqual(str(e.exception), 'choix_modele_interdit_local')

    def test_externe_refuse_sur_un_dossier_confidentiel(self):
        self.desk.c['hybrid_routing'] = {**self.desk.c['hybrid_routing'], 'excluded_matters': ['DOS-001']}
        self.assertNotIn(('mistral', EXTERNE), self.modeles('DOS-001'))
        self.refus('forcage_modele_non_permis', {'modele': 'mistral|' + EXTERNE}, 'DOS-001')
        self.assertIn(('mistral', EXTERNE), self.modeles('DOS-002'))                      # un autre dossier n'est pas concerné
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'mistral|' + EXTERNE}, 'DOS-002'))
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL}, 'DOS-001'))   # le local reste permis

    def test_externe_refuse_sans_autorisation_de_donnees_externes(self):
        self.desk.c['ai_providers']['mistral']['external_data_allowed'] = False
        self.assertNotIn(('mistral', EXTERNE), self.modeles())
        self.refus('forcage_modele_non_permis', {'modele': 'mistral|' + EXTERNE})
        self.refus('forcage_modele_non_permis', {'modele': 'anthropic|modele-fictif-2'})

    def test_externe_refuse_pour_une_correspondance_entre_avocats(self):
        self.refus('forcage_modele_non_permis', {'modele': 'mistral|' + EXTERNE}, '',
                   contexte={'instruction': 'Résume la lettre confidentielle entre avocats reçue de Maître MARTIN.'})
        self.refus('forcage_modele_non_permis', {'modele': 'mistral|' + EXTERNE}, '',
                   contexte={'instruction': 'Résume ce courrier.', 'selected_documents': ['/Dossiers/DURAND/Correspondance confidentielle confrère.pdf']})

    def test_modele_ollama_non_installe_ou_distant(self):
        self.refus('forcage_modele_absent', {'modele': 'ollama|absent:1b'})
        self.refus('forcage_modele_non_permis', {'modele': 'ollama|modele-distant:cloud'})
        self.refus('forcage_modele_absent', {'modele': 'mistral|modele-retire'})                 # absent du catalogue de la clé
        self.refus('forcage_modele_absent', {'modele': 'openrouter|modele-fictif'})              # connexion désactivée

    def test_forme_illisible(self):
        for brut in ('texte', {'modele': 'sans-barre'}, {'competences': 'a' * 400}, {'competences': [3]}, {'modele': {'connexion': '../x', 'modele': 'm'}}):
            self.refus('forcages_invalides', brut)
        self.refus('forcage_portee_invalide', {'modele': 'ollama|' + LOCAL, 'portee': 'cabinet'})
        self.assertIsNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': None, 'competences': [], 'connecteurs': []}, 'DOS-001'))


class CompetencesConnecteurs(Base):
    def test_trois_competences_refusees(self):
        ids = [self.competence(x) for x in (CONCLUSIONS, BAIL, CESSION)]
        self.refus('forcage_trop_de_competences', {'competences': ids})
        ok = F.valider(self.desk, AVOCATE, 'avocat', {'competences': ids[:2]}, 'DOS-001')
        self.assertEqual(ok['libelles']['competences'], ['Conclusions MARTIN', 'Bail commercial KERVILAC'])

    def test_competence_desactivee_ou_modifiee_refusee(self):
        eteinte = self.competence(BAIL, approuver=False)
        self.refus('forcage_competence_refusee', {'competences': [eteinte]})
        sid = self.competence(CONCLUSIONS)
        row = c32._row(self.desk, sid)
        self.desk.db.execute('UPDATE skills5632 SET instructions=? WHERE id=? AND version=?', (row['instructions'] + '\nAjout non relu.', sid, row['version']))
        self.desk.db.commit()
        self.refus('forcage_competence_refusee', {'competences': [sid]})                      # contenu différent de la version approuvée
        self.refus('forcage_competence_refusee', {'competences': ['competence-inconnue']})

    def test_connecteur_reseau_refuse_en_local_strict(self):
        self.assertEqual(F.valider(self.desk, AVOCATE, 'avocat', {'connecteurs': ['justicelibre']}, '')['libelles']['connecteurs'], ['JusticeLibre'])
        self.local_strict()                                                                       # 5.6.123 : base de droit public admise
        self.assertEqual([c['id'] for c in F.options(self.desk, AVOCATE, 'avocat', '')['connecteurs']], ['justicelibre', 'de_bund'])
        self.local_strict(bases=False, version=1)                                                 # isolement complet choisi par le cabinet
        self.assertEqual([c['id'] for c in F.options(self.desk, AVOCATE, 'avocat', '')['connecteurs']], ['de_bund'])
        self.refus('forcage_connecteur_refuse', {'connecteurs': ['justicelibre']}, '')
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'connecteurs': ['de_bund']}, ''))
        self.refus('forcage_connecteur_refuse', {'connecteurs': ['goodlegal']}, '')               # désactivé

    def test_lecture_seule_l_emporte_sur_un_choix_force(self):
        self.desk.c['lawve_extensions']['connector-axiorhub-openlegi'] = connecteur('openlegi', ['create_document', 'delete_note'])
        self.assertTrue(S.reglages(self.desk)['lecture_seule'])                                  # activée par défaut
        self.assertNotIn('openlegi', [c['id'] for c in F.options(self.desk, AVOCATE, 'avocat', '')['connecteurs']])
        self.refus('forcage_connecteur_refuse', {'connecteurs': ['openlegi']}, '')
        S.enregistrer_reglages(self.desk, ADMIN, 'administrateur', {'cle': 'cle-essai-lot-e-1', 'version': 0, 'lecture_seule': False})
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'connecteurs': ['openlegi']}, ''))

    def test_connecteurs_imposes_remplacent_la_selection_automatique(self):
        self.assertEqual(S.selectionner(self.desk).ids, ('justicelibre', 'de_bund'))
        with F.des_connecteurs(['de_bund']):
            self.assertEqual(S.selectionner(self.desk).ids, ('de_bund',))
            self.assertEqual(S.autorises(self.desk, None), frozenset({'de_bund'}))
            self.local_strict(bases=False)                                      # isolement complet (5.6.123 : choix du cabinet)
        with F.des_connecteurs(['justicelibre']):                                                   # revérifié à chaque appel : local strict
            sel = S.selectionner(self.desk)
            self.assertEqual(sel.ids, ())
            self.assertEqual(sel.ecartes, {'justicelibre': 'mode_local_strict'})
        self.assertEqual(S.selectionner(self.desk).ids, ('de_bund',))                            # hors du travail : sélection automatique


class Reglage(Base):
    def test_tous_par_defaut_assistant_compris(self):
        self.assertEqual(F.reglage(self.desk.c), 'tous')
        self.assertTrue(F.options(self.desk, 'assistant@example.test', 'assistant', '')['actif'])
        self.assertIsNotNone(F.valider(self.desk, 'assistant@example.test', 'assistant', {'modele': 'ollama|' + LOCAL}, ''))

    def test_aucun_donne_forcages_desactives(self):
        self.desk.c['assistant'] = {'forcages': 'aucun'}
        o = F.options(self.desk, AVOCATE, 'administrateur', '')
        self.assertFalse(o['actif'])
        self.assertEqual((o['motif'], o['groupes'], o['competences'], o['connecteurs']), ('forcages_desactives', [], [], []))
        self.refus('forcages_desactives', {'modele': 'ollama|' + LOCAL}, role='administrateur')

    def test_avocats_seulement(self):
        self.desk.c['assistant'] = {'forcages': 'avocats'}
        self.refus('forcages_reserves_avocats', {'modele': 'ollama|' + LOCAL}, role='assistant')
        self.assertIsNotNone(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL}, ''))

    def test_validation_du_reglage(self):
        self.assertEqual(F.valider_reglage(' Avocats '), 'avocats')
        with self.assertRaisesRegex(Stop, 'forcage_reglage_invalide'):
            F.valider_reglage('certains')
        self.desk.c['assistant'] = {'forcages': 'valeur-inconnue'}
        self.assertEqual(F.reglage(self.desk.c), 'tous')


class Portee(Base):
    def test_deux_portees_demande_par_defaut(self):
        self.assertEqual(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL}, '')['portee'], 'demande')
        self.assertEqual(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL, 'portee': 'conversation'}, '')['portee'], 'conversation')
        self.assertEqual(F.valider(self.desk, AVOCATE, 'avocat', {'modele': 'ollama|' + LOCAL}, '', portee='conversation')['portee'], 'conversation')


class Application(Base):
    def test_routed_config_modele_force_sauf_navigateur_et_controle(self):
        from agent.choix_modele56109 import REPLIS
        from agent.model import routed_config
        sans = routed_config(self.desk.c, 'assistant')
        self.assertNotIn('forcage56119', sans)
        with F.un_modele('ollama', LOCAL2):
            cfg = routed_config(self.desk.c, 'assistant')
            self.assertEqual((cfg['provider_id'], cfg['model']), ('ollama', LOCAL2))
            self.assertEqual(cfg['forcage56119']['origine'], 'choisi par l’utilisateur')
            self.assertFalse([k for k in REPLIS if cfg.get(k)])                                   # aucun mécanisme de repli
            self.assertEqual(routed_config(self.desk.c, 'document_drafting')['model'], LOCAL2)
            controle = routed_config(self.desk.c, 'control')                                       # décision 8 : la relecture garde son modèle
            self.assertNotIn('forcage56119', controle)
            self.assertNotIn('forcage56119', routed_config(self.desk.c, 'mail_triage'))
            try:
                nav = routed_config(self.desk.c, 'browser_navigation')
            except Stop:
                nav = {}
            self.assertNotIn('forcage56119', nav)
        with F.un_modele('mistral', EXTERNE):
            self.assertEqual(routed_config(self.desk.c, 'legal_analysis')['model'], EXTERNE)
            self.assertNotIn('forcage56119', routed_config(self.desk.c, 'control'))
        self.assertNotIn('forcage56119', routed_config(self.desk.c, 'assistant'))                 # hors du travail : choix automatique

    def test_controle_garde_son_modele_meme_si_le_modele_force_est_externe(self):
        from agent.model import routed_config
        avant = routed_config(self.desk.c, 'control')
        with F.un_modele('mistral', EXTERNE):
            pendant = routed_config(self.desk.c, 'control')
        self.assertEqual((avant['provider_id'], avant['model']), (pendant['provider_id'], pendant['model']))
        self.assertNotEqual(pendant['model'], EXTERNE)

    def test_regles_revérifiees_a_l_execution(self):
        from agent.model import modele_local_seul, routed_config
        self.local_strict()
        with F.un_modele('mistral', EXTERNE):   # 5.6.124 : choix de l'utilisateur permis en local strict (confirmation au point d'envoi)
            cfg = routed_config(self.desk.c, 'assistant')
        self.assertEqual((cfg['provider_id'], cfg['model'], cfg['forcage56119']['connexion']), ('mistral', EXTERNE, 'mistral'))
        with F.un_modele('mistral', EXTERNE, 'DOS-001'):
            self.desk.c['hybrid_routing'] = {**self.desk.c['hybrid_routing'], 'excluded_matters': ['DOS-001']}
            with self.assertRaisesRegex(Stop, 'forcage_modele_non_permis'):
                routed_config(self.desk.c, 'assistant')
        with F.un_modele('ollama', LOCAL), modele_local_seul():
            self.assertEqual(routed_config(self.desk.c, 'assistant')['model'], LOCAL)

    def test_aucun_repli_quand_le_modele_force_ne_repond_pas(self):
        from agent.model import Model, routed_config
        appels = []

        class Muet:
            def __init__(self, base, **kw):
                self.base = str(base)

            def json(self, methode, chemin, corps=None):
                appels.append((self.base, chemin, (corps or {}).get('model')))
                raise Stop('connexion_http_indisponible')
        mission = self.mission_forcee({'modele': 'ollama|' + LOCAL2})
        args = {'mission_id': mission, 'matter': 'DOS-001'}
        with patch('agent.model.HTTP', Muet), self.assertRaises(Stop) as e:
            with F.au_travail(self.desk, None, args):
                cfg = routed_config(self.desk.c, 'assistant')
                Model(cfg).complete([{'role': 'user', 'content': 'Question fictive (DURAND).'}], 0, 50)
        self.assertEqual(str(e.exception), 'forcage_modele_sans_reponse')
        self.assertTrue(appels and all(a[2] in (LOCAL2, None) and a[0].startswith('http://127.0.0.1') for a in appels), appels)   # jamais un autre modèle
        self.assertIn('Le modèle forcé ne répond pas', F.message('forcage_modele_sans_reponse'))
        # sans modèle forcé, la même panne n'est pas transformée
        with self.assertRaisesRegex(Stop, 'moteur_ollama_injoignable'):
            with F.au_travail(self.desk, None, {'mission_id': 'mission-sans-choix-0001'}):
                raise Stop('moteur_ollama_injoignable')

    # -------------------------------------------------------------- mission : enregistrement, reprise, abandon
    def mission_forcee(self, forcages, role='avocat'):
        missions567.ensure_schema(self.desk)
        f = F.valider(self.desk, AVOCATE, role, forcages, 'DOS-001')
        ident = secrets.token_hex(16)   # identifiant de mission (32 caractères hexadécimaux, comme missions567)
        stamp = self.desk.now()
        self.desk.db.execute('INSERT INTO missions_v567 VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)',
                             (ident, AVOCATE, 'cle-' + ident, 'empreinte', 'Question fictive', 'DOS-001', 'question', 'error', '{}', '{}', '[]', '', stamp, stamp))
        F.enregistrer(self.desk, ident, AVOCATE, f)
        self.desk.db.commit()
        return ident

    def test_choix_enregistres_et_reprise_identique(self):
        sid = self.competence(CONCLUSIONS)
        mission = self.mission_forcee({'modele': 'ollama|' + LOCAL2, 'competences': [sid], 'connecteurs': ['de_bund'], 'portee': 'conversation'})
        row = self.desk.db.execute('SELECT * FROM missions_forcages56119 WHERE mission=?', (mission,)).fetchone()
        self.assertEqual((row['owner'], row['portee'], row['etat']), (AVOCATE, 'conversation', 'actif'))
        enregistre = json.loads(row['forcages'])
        self.assertEqual(enregistre['modele']['modele'], LOCAL2)
        vus = []
        for _ in range(2):   # premier lancement puis reprise : exactement les mêmes choix
            args = {'mission_id': mission, 'matter': 'DOS-001'}
            with F.au_travail(self.desk, None, args) as f:
                vus.append((args.get('skills'), F.modele_impose()[:2], F.connecteurs_forces(), F.competences_imposees(), f['portee']))
        self.assertEqual(vus[0], vus[1])
        self.assertEqual(vus[0], ([sid], ('ollama', LOCAL2), ('de_bund',), (sid,), 'conversation'))
        self.assertIsNone(F.modele_impose())                                                       # rien ne reste sur le fil après le travail
        self.assertIsNone(F.connecteurs_forces())
        carte = F.carte_mission(self.desk, AVOCATE, False, mission)
        self.assertEqual(carte['lignes'], ['IA forcée : Ollama | gemma3:4b', 'Compétences imposées : Conclusions MARTIN',
                                           'Connecteurs imposés : Droit fédéral allemand'])
        pourquoi = [x['libelle'] for x in F.elements_pourquoi(self.desk, mission)]
        self.assertIn('Compétence imposée par l’utilisateur : Conclusions MARTIN', pourquoi)
        self.assertIn('Source imposée par l’utilisateur : Droit fédéral allemand', pourquoi)
        # une autre personne ne lit pas la mission : même réponse que pour une mission sans choix imposé (rien n'est révélé)
        self.assertEqual(F.carte_mission(self.desk, 'autre@example.test', False, mission), {'mission': '', 'lignes': [], 'attente': False, 'etat': ''})
        # carte d'une autre sorte de mission (identifiant de mission5614) : réponse vide, jamais une erreur
        self.assertEqual(F.carte_mission(self.desk, AVOCATE, False, 'm5614-DOS-001-fictive')['lignes'], [])

    def test_revenir_au_choix_automatique(self):
        mission = self.mission_forcee({'modele': 'ollama|' + LOCAL2})
        with patch.object(missions567, 'control', return_value={'id': mission, 'state': 'creating'}) as control:
            F.revenir_automatique(self.desk, AVOCATE, False, mission)
        control.assert_called_once()
        self.assertEqual(control.call_args[0][1], {'id': mission, 'action': 'resume'})
        self.assertIsNone(F.lire_mission(self.desk, mission))
        args = {'mission_id': mission}
        with F.au_travail(self.desk, None, args) as f:
            self.assertIsNone(f)
            self.assertIsNone(F.modele_impose())
        self.assertEqual(F.carte_mission(self.desk, AVOCATE, False, mission)['lignes'], ['Choix automatique rétabli pour cette mission.'])
        audit = self.desk.db.execute("SELECT data FROM audit WHERE action='forcages56119_abandon'").fetchone()
        self.assertIn(mission, audit['data'])
        with self.assertRaisesRegex(Stop, 'forcage_mission_sans_choix'):
            F.revenir_automatique(self.desk, AVOCATE, False, mission)

    def test_mission_en_attente_quand_le_modele_force_est_muet(self):
        mission = self.mission_forcee({'modele': 'ollama|' + LOCAL2})
        self.desk.db.execute("UPDATE missions_v567 SET exceptions=? WHERE id=?",
                             (json.dumps([{'code': 'forcage_modele_sans_reponse', 'message': F.message('forcage_modele_sans_reponse')}]), mission))
        self.desk.db.commit()
        carte = F.carte_mission(self.desk, AVOCATE, False, mission)
        self.assertTrue(carte['attente'])
        self.assertIn('Le modèle forcé ne répond pas', carte['message'])

    def test_journal_des_echanges_choisi_par_l_utilisateur(self):
        from agent import echanges56118
        echanges56118.schema(self.desk)
        self.desk.db.execute("INSERT INTO echanges56118(id,mission,genre,service,etat,autorise_le) VALUES('e1','m1','modele','local','autorise','2026-12-07')")
        self.desk.db.commit()
        F.noter_echange(self.desk.c['state_dir'], 'e1')
        self.assertEqual(self.desk.db.execute("SELECT motif FROM echanges56118 WHERE id='e1'").fetchone()[0], 'choisi_par_utilisateur')

    def test_confirmation_unsloth_suit_le_modele_force(self):
        with F.modele_de_requete(self.desk, AVOCATE, 'avocat', 'ollama|' + LOCAL2, '') as choix:
            self.assertEqual(F.modele_impose()[:2], ('ollama', LOCAL2))
            self.assertEqual(choix['modele']['modele'], LOCAL2)
        self.desk.c['hybrid_routing'] = {**self.desk.c['hybrid_routing'], 'excluded_matters': ['DOS-001']}
        with F.modele_de_requete(self.desk, AVOCATE, 'avocat', 'mistral|' + EXTERNE, 'DOS-001') as choix:   # dossier confidentiel : rien ne change
            self.assertIsNone(choix)
            self.assertIsNone(F.modele_impose())


class MissionComplete(unittest.TestCase):
    """Bout en bout dans ``missions567.create`` : contrôle avant toute écriture, enregistrement dans la même transaction, refus lisible."""

    def setUp(self):
        import test_agent as fixtures
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.d.c['ollama'] = {**(self.d.c.get('ollama') or {}), 'url': 'http://127.0.0.1:11434', 'model': LOCAL}
        p = patch('agent.choix_modele56109._installes', return_value=[LOCAL, LOCAL2])
        p.start()
        self.addCleanup(p.stop)
        F.oublier()
        self.addCleanup(F.oublier)

    def creer(self, forcages, cle, role='avocat'):
        return missions567.create(self.d, {'instruction': 'Quels sont les délais de procédure dans le dossier DOS-001 ?', 'matter': 'DOS-001',
                                           'intent': 'question', 'request_key': cle, 'forcages': forcages}, AVOCATE, role)

    def test_creation_enregistre_les_choix_et_le_travail_les_retrouve(self):
        m = self.creer({'modele': 'ollama|' + LOCAL2, 'portee': 'conversation'}, 'cle-lot-e-0000000001')
        row = self.d.db.execute('SELECT * FROM missions_forcages56119 WHERE mission=?', (m['id'],)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row['portee'], 'conversation')
        job = self.d.db.execute("SELECT args FROM jobs WHERE kind='assistant_answer' ORDER BY id DESC LIMIT 1").fetchone()
        args = json.loads(job['args'])
        self.assertEqual(args['mission_id'], m['id'])
        with F.au_travail(self.d, None, args):
            self.assertEqual(F.modele_impose()[:2], ('ollama', LOCAL2))

    def test_refus_avant_toute_ecriture(self):
        missions567.ensure_schema(self.d)
        avant = self.d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0]
        with self.assertRaisesRegex(Stop, 'forcage_modele_absent'):
            self.creer({'modele': 'ollama|absent:1b'}, 'cle-lot-e-0000000002')
        self.d.c['assistant'] = {'forcages': 'aucun'}
        with self.assertRaisesRegex(Stop, 'forcages_desactives'):
            self.creer({'modele': 'ollama|' + LOCAL}, 'cle-lot-e-0000000003')
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0], avant)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM missions_forcages56119').fetchone()[0], 0)
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='assistant_answer'").fetchone()[0], 0)

    def test_sans_choix_rien_ne_change(self):
        m = self.creer(None, 'cle-lot-e-0000000004')
        self.assertIsNone(F.lire_mission(self.d, m['id']))

    def test_messages_lisibles_par_le_serveur(self):
        from agent.erreurs5634 import explain
        for code in ('forcage_modele_non_permis', 'forcage_modele_absent', 'forcage_competence_refusee', 'forcage_trop_de_competences',
                     'forcage_connecteur_refuse', 'forcages_desactives', 'forcage_modele_sans_reponse'):
            self.assertEqual(explain(code), F.MESSAGES[code])


if __name__ == '__main__':
    unittest.main()

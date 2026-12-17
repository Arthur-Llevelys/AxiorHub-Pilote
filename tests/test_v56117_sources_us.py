"""5.6.117 (lot D) : sources américaines (CourtListener MCP, Syfert, DingDuff) et Harvey — désactivées par défaut, à qualifier, bloquées en
mode local strict ; résultats américains seulement dans une recherche comparative explicite, marqués « Droit américain ».

Services réels du produit (``sources_us56117``, ``connexions5652`` : registre, coffre, tests ; ``data_policy5689`` ; ``web5634``) ; les
services américains sont un FAUX serveur local (``faux_sources_us56117``, 127.0.0.1 seulement) : aucun appel vers les vrais services, aucun
compte ni jeton réels. Toute autre connexion réseau fait échouer l'essai. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001).
"""
import io
import json
import os
import socket
import unittest
from unittest.mock import patch

from agent import connexions5652 as cx, sources_us56117 as US, web5634
from agent.common import Stop
from agent.desk import Desk
import faux_sources_us56117 as FU
import test_agent as fx

PREFIX = '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
_vrai_connect = socket.socket.connect
_vrai_create = socket.create_connection


def _local_seulement(adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in ('127.0.0.1', 'localhost'):
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))


def _connect(self, adresse):
    _local_seulement(adresse)
    return _vrai_connect(self, adresse)


def _create(adresse, *a, **k):
    _local_seulement(adresse)
    return _vrai_create(adresse, *a, **k)


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom, fn in ((socket.socket, 'connect', _connect), (socket, 'create_connection', _create)):
            p = patch.object(cible, nom, fn)
            p.start()
            self.addCleanup(p.stop)
        self.faux = FU.FauxUS()
        self.addCleanup(self.faux.arreter)
        self.fab = FU.fabrique(self.faux)
        p = patch.object(cx, 'HTTP_FACTORY', self.fab)
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}

    # ------------------------------------------------------------------ outils d'essai
    def connecter(self, provider, champs=None, caps=(), tester=True):
        data = {'provider': provider, 'portee': 'cabinet', **(champs or {})}
        for cap in caps:
            data['cap_' + cap.replace('.', '_')] = True
        vue = cx.save(self.d, *ADMIN, data)
        if tester:
            out = cx.test(self.d, *ADMIN, vue['id'])
            self.assertTrue(out['ok'], out.get('erreur'))
        return cx._row(self.d, vue['id'])

    def strict(self, valeur=True):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)

    def api(self, route, data=None, acteur=ADMIN, methode='POST'):
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
        out = US.api(env, self.d, self.auth, PREFIX, US.PREFIXE + route, {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def page(self):
        return cx.settings_html(self.d, '/p', *ADMIN, {'famille': 'droit_americain'})

    def syfert_pret(self, jeton=True, caps=()):
        self.connecter(US.P_SYFERT, {'api_key': FU.JETON_SYFERT} if jeton else {}, caps)
        US.activer(self.d, *ADMIN, US.P_SYFERT, True)


# ---------------------------------------------------------------------------------------------------- fiches, désactivation, local strict
class Fiches(Base):
    def test_D01_fiches_a_part_desactivees_hors_outils_de_l_agent(self):
        self.assertEqual(len(cx.PROVIDERS), 16)                          # les quinze fiches d'origine (+ INPI) ne changent pas
        self.assertEqual(set(cx.PROVIDERS_US56117), {US.P_SYFERT, US.P_DINGDUFF, US.P_HARVEY, US.P_LEGALMCP})   # 5.6.119 (D2) : LegalMCP
        caps_agent = {c for c, _ in cx.TOOLS.values()}
        for spec in list(cx.PROVIDERS_US56117.values()) + [cx.PROVIDERS_INTERNATIONAUX[US.P_CL]]:
            self.assertFalse(set(spec['caps']) & caps_agent, spec['label'])   # aucun outil de l'agent, aucune source de la recherche avant réponse
        champ = next(f for f in cx.PROVIDERS_INTERNATIONAUX[US.P_CL]['fields'] if f['name'] == 'transport')
        self.assertEqual(champ['choices'][0][0], 'rest')                 # REST par défaut
        self.assertEqual(US.vue(self.d)['actifs'], {US.P_SYFERT: False, US.P_DINGDUFF: False, US.P_HARVEY: False, US.P_LEGALMCP: False})
        page = self.page()
        for attendu in ('Droit américain (désactivé par défaut)', 'Syfert', 'DingDuff', 'Harvey — API officielle', 'Désactivé', 'Activation bloquée',
                        'Ouvrir Harvey', 'Aucun skill DingDuff n’est installé', 'aucune clé Anthropic n’est transmise', 'seule la référence est envoyée'):
            self.assertIn(attendu, page.replace('Aucune clé', 'aucune clé'))
        self.assertIn('rel="noopener noreferrer">Ouvrir Harvey</a>', page)
        self.assertIn('<select name="region">', page)
        self.assertNotRegex(page, r'(?i)harvey[^<]{0,80}(pilotage automatique activé|automatisation du site)')
        page_cl = cx.settings_html(self.d, '/p', *ADMIN, {'q': 'courtlistener'})
        self.assertIn('<select name="transport">', page_cl)
        self.assertIn('Serveur MCP officiel (à qualifier)', page_cl)

    def test_D02_desactive_par_defaut_aucun_appel(self):
        self.connecter(US.P_SYFERT, {'api_key': FU.JETON_SYFERT})
        US.activer(self.d, *ADMIN, US.P_SYFERT, False)        # 5.6.123 : active dès ses conditions réunies ; désactivée par l'administrateur
        self.faux.appels.clear()
        with self.assertRaises(Stop) as ex:
            US.controler_citation(self.d, *ADMIN, 'citation.verifier', '1 U.S. 1')
        self.assertEqual(str(ex.exception), 'source_us_desactivee')
        with self.assertRaises(Stop) as ex:
            US.question_harvey(self.d, *ADMIN, 'question', essai=True)
        self.assertEqual(str(ex.exception), 'source_us_desactivee')
        self.assertEqual(self.faux.appels, [])

    def test_D03_local_strict_bloque_test_activation_appels_et_comparaison(self):
        self.connecter(US.P_SYFERT, {'api_key': FU.JETON_SYFERT})
        cl = self.connecter(US.P_CL, {'api_key': FU.JETON_CL}, ('decisions.rechercher',))
        self.strict()
        self.faux.requetes.clear()
        out = cx.test(self.d, *ADMIN, cx._row(self.d, cx._row(self.d, cl['id'])['id'])['id'])
        self.assertEqual((out['ok'], out['erreur']), (False, 'mode_local_strict'))
        row = US._connexion(self.d, US.P_SYFERT)
        self.assertEqual(cx.test(self.d, *ADMIN, row['id'])['erreur'], 'mode_local_strict')
        with self.assertRaises(Stop) as ex:
            US.activer(self.d, *ADMIN, US.P_SYFERT, True)
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        with self.assertRaises(Stop):
            cx.adapter(self.d, cl).call('decisions.rechercher', {'query': 'contract'})   # garde en profondeur dans l'adaptateur (REST compris)
        bilan = US.comparaison(self.d, 'responsabilité contractuelle')
        self.assertEqual(bilan['statut'], 'bloquee')
        self.assertEqual(self.faux.requetes, [])
        self.assertIn('Bloqué : mode local strict', self.page())
        self.assertIn('Mode local strict', US.case_comparaison_html(self.d))
        self.assertEqual(self.api('activer', {'provider': US.P_SYFERT, 'on': 'oui'})['json']['error'], 'mode_local_strict')

    def test_D04_reglages_reserves_a_l_administrateur_et_api(self):
        self.assertEqual(self.api('activer', {'provider': US.P_HARVEY, 'on': 'oui'}, acteur=AVOCAT)['status'], '403 Forbidden')
        self.assertEqual(self.api('activer', {'provider': US.P_HARVEY, 'on': 'oui'}, acteur=('assist@example.test', 'assistant'))['status'], '403 Forbidden')
        out = self.api('etat', methode='GET', acteur=('assist@example.test', 'assistant'))
        self.assertEqual(out['status'], '200 OK')
        self.assertIn('no-store', dict(out['headers'])['Cache-Control'])
        self.assertEqual(self.api('activer', {'provider': US.P_HARVEY, 'on': 'oui'})['json']['error'], 'connexion_us_non_prete')
        self.assertFalse(US.allowed('avocat', 'DELETE', US.PREFIXE + 'activer'))

    def test_D05_tables_declarees_a_l_export(self):
        from agent import export5688
        self.assertIn('sources_us56117', export5688.MODULES_DECLARANTS)
        self.assertIn('sources_us56117_appels', {t[2] for t in export5688.tables_exportees()})
        self.assertIn('sources_us56117_outils', dict(US.EXPORT_EXCLUES))


# ---------------------------------------------------------------------------------------------------- CourtListener : second transport
class CourtListenerMcp(Base):
    def test_D10_transport_mcp_jeton_token_outils_qualifies_et_normalisation_unique(self):
        rest = self.connecter(US.P_CL, {'api_key': FU.JETON_CL}, ('decisions.rechercher', 'decisions.lire'))
        r_rest = cx.adapter(self.d, rest).call('decisions.rechercher', {'query': 'contract'})['resultats'][0]
        lu_rest = cx.adapter(self.d, rest).call('decisions.lire', {'id': 'cluster:501'})
        mcp = self.connecter(US.P_CL, {'id': rest['id'], 'version': rest['version'], 'transport': 'mcp'})
        self.assertEqual(json.loads(mcp['params_json'])['transport'], 'mcp')
        self.assertGreater(mcp['generation'], rest['generation'])                   # nouveau transport = nouvelle génération, testée
        fiche = US.qualification(self.d, US.P_CL)
        self.assertEqual((fiche['manquants'], fiche['capacites']), ([], {'decisions.rechercher': 'qualifiee', 'decisions.lire': 'qualifiee'}))
        self.assertIn('pray_for_document', fiche['en_plus'])
        cl_mcp = [r for r in self.faux.requetes if r[0] == '/cl/mcp']
        self.assertTrue(cl_mcp and all(r[2].get('Authorization') == 'Token ' + FU.JETON_CL for r in cl_mcp))   # « Token », jamais « Bearer »
        ad = cx.adapter(self.d, cx._row(self.d, mcp['id']))
        r_mcp = ad.call('decisions.rechercher', {'query': 'contract'})['resultats'][0]
        lu_mcp = ad.call('decisions.lire', {'id': 'cluster:501'})
        self.assertEqual((r_mcp['id'], r_mcp['transport'], r_mcp['marque'], r_mcp['droit']), ('cluster:501', 'mcp', 'Droit américain', 'US'))
        self.assertEqual(r_mcp['url'], 'https://www.courtlistener.com/opinion/501/durand-v-martin/')
        self.assertEqual(set(r_rest) - {'recupere_le'}, set(r_mcp) - {'recupere_le'})                      # une seule normalisation
        self.assertEqual({k: v for k, v in r_rest.items() if k not in ('transport', 'recupere_le')}, {k: v for k, v in r_mcp.items() if k not in ('transport', 'recupere_le')})
        self.assertEqual((lu_mcp['id'], lu_mcp['etat'], lu_mcp['type_identifiant']), ('opinion:78', 'lu', 'opinion'))
        self.assertEqual((lu_rest['id'], lu_rest['etat'], lu_rest['transport']), ('opinion:78', 'lu', 'rest'))
        self.assertEqual(set(lu_rest) - {'recupere_le'}, set(lu_mcp) - {'recupere_le'})
        appeles = {a[2] for a in self.faux.appels_outils('cl')}
        self.assertEqual(appeles, {'search', 'read_document'})                                              # liste fermée
        lecture = [a for a in self.faux.appels_outils('cl') if a[2] == 'read_document'][-1]
        self.assertEqual(lecture[3], {'cluster_id': 501, 'chunk_index': 0})

    def test_D11_texte_vide_et_premier_fragment(self):
        self.connecter(US.P_CL, {'api_key': FU.JETON_CL, 'transport': 'mcp'}, ('decisions.lire',))
        ad = cx.adapter(self.d, US._connexion(self.d, US.P_CL))
        self.faux.lecture_cl = {'opinion_id': 78, 'cluster_id': 501, 'type': '020lead', 'text': '', 'total_chunks': 1}
        out = ad.call('decisions.lire', {'id': 'opinion:78'})
        self.assertEqual((out['etat'], out['resultats'], out['message']), ('texte_non_disponible', [], 'Texte non disponible dans ce format.'))
        self.faux.lecture_cl = {'opinion_id': 78, 'cluster_id': 501, 'type': '020lead', 'text': 'Début (fictif).', 'total_chunks': 4}
        out = ad.call('decisions.lire', {'id': 'opinion:78'})
        self.assertEqual(out['etat'], 'lu_partiel')
        with self.assertRaises(Stop):
            ad.call('decisions.lire', {'id': 'cluster:12; DROP'})

    def test_D12_schema_modifie_suspend_la_capacite_jusqu_au_test(self):
        row = self.connecter(US.P_CL, {'api_key': FU.JETON_CL, 'transport': 'mcp'}, ('decisions.rechercher',))
        self.faux.outils['cl'][0] = FU._outil('search', {'q': 'string', 'nouveau': 'string'}, ['q', 'nouveau'])
        n = len(self.faux.appels_outils('cl'))
        with self.assertRaises(Stop) as ex:
            cx.adapter(self.d, row).call('decisions.rechercher', {'query': 'contract'})
        self.assertEqual(str(ex.exception), 'schema_outil_modifie')
        self.assertEqual(len(self.faux.appels_outils('cl')), n)                                  # rien n'est appelé
        self.assertEqual(US.qualification(self.d, US.P_CL)['capacites']['decisions.rechercher'], 'a_requalifier')
        self.assertIn('Schéma modifié : à requalifier', cx.settings_html(self.d, '/p', *ADMIN, {'q': 'courtlistener'}))
        cx.test(self.d, *ADMIN, row['id'])                                                         # nouveau test : requalifiée
        self.assertEqual(US.qualification(self.d, US.P_CL)['capacites']['decisions.rechercher'], 'qualifiee')

    def test_D13_reponse_en_texte_json_et_forme_inattendue(self):
        row = self.connecter(US.P_CL, {'api_key': FU.JETON_CL, 'transport': 'mcp'}, ('decisions.rechercher',))
        self.faux.recherche_cl_texte = True
        self.assertEqual(cx.adapter(self.d, row).call('decisions.rechercher', {'query': 'x'})['resultats'][0]['id'], 'cluster:501')
        self.assertIsNone(US.decision_recherche({'cluster_id': '12 OR 1'}, 'mcp'))
        self.assertEqual(US._url_cl('https://autre.example.test/opinion/1/'), '')
        self.assertEqual(US._url_cl('//autre.example.test/x'), '')

    def test_D14_bearer_refuse_par_le_service(self):
        """Le serveur simulé refuse un jeton en « Bearer » (comme la documentation) : l'adaptateur envoie bien « Token »."""
        from agent.common import HTTP
        h = HTTP('http://127.0.0.1:%d' % self.faux.port, timeout=5)
        with self.assertRaises(Stop) as ex:
            h.request('POST', 'http://127.0.0.1:%d/cl/mcp' % self.faux.port, b'{"jsonrpc":"2.0","id":1,"method":"initialize"}',
                      {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + FU.JETON_CL})
        self.assertTrue(str(ex.exception).startswith('http_401'))


# ---------------------------------------------------------------------------------------------------- Syfert
class SyfertMcp(Base):
    def test_D20_qualification_ecart_affiche_et_reference_seule_envoyee(self):
        self.syfert_pret()
        fiche = US.qualification(self.d, US.P_SYFERT)
        self.assertEqual(fiche['manquants'], [])
        self.assertIn('search_cases', fiche['en_plus'])
        self.assertIn('outil(s) en plus, jamais appelés', self.page())
        out = US.controler_citation(self.d, *ADMIN, 'citation.verifier', '1 U.S. 1', extrait='ne doit pas partir')
        self.assertEqual(out['transmis'], ['citation'])
        appel = self.faux.appels_outils('syfert')[-1]
        self.assertEqual((appel[2], appel[3]), ('check_citation', {'citation': '1 U.S. 1'}))
        out = US.controler_citation(self.d, *ADMIN, 'citation.textuelle', '1 U.S. 1', extrait='Lead opinion text')
        self.assertEqual(self.faux.appels_outils('syfert')[-1][3], {'citation': '1 U.S. 1', 'quote': 'Lead opinion text'})
        US.controler_citation(self.d, *ADMIN, 'precedent.traitement', '1 U.S. 1')
        self.assertEqual({a[2] for a in self.faux.appels_outils('syfert')}, {'check_citation', 'verify_quote', 'get_treatment'})
        lignes = self.d.db.execute("SELECT * FROM sources_us56117_appels WHERE provider='us_syfert'").fetchall()
        self.assertEqual(len(lignes), 3)
        self.assertTrue(all(l['etat'] == 'reussi' and len(l['empreinte']) == 64 for l in lignes))
        self.assertNotIn('1 U.S. 1', json.dumps([dict(l) for l in lignes]))                           # jamais le contenu

    def test_D21_parametre_inconnu_ou_outil_absent_rien_n_est_envoye(self):
        self.faux.outils['syfert'] = [FU._outil('check_citation', {'citation': 'string', 'jurisdiction_code': 'string'}, ['citation', 'jurisdiction_code']),
                                      FU._outil('verify_quote', {'citation': 'string', 'quote': 'string'}, ['citation', 'quote'])]
        self.syfert_pret()
        self.assertIn('get_treatment', US.qualification(self.d, US.P_SYFERT)['manquants'])
        self.assertIn('outils attendus absents : brief_upload, check_brief, get_treatment', self.page())
        with self.assertRaises(Stop) as ex:
            US.controler_citation(self.d, *ADMIN, 'citation.verifier', '1 U.S. 1')
        self.assertEqual(str(ex.exception), 'arguments_a_qualifier')
        with self.assertRaises(Stop) as ex:
            US.controler_citation(self.d, *ADMIN, 'precedent.traitement', '1 U.S. 1')
        self.assertEqual(str(ex.exception), 'outil_absent')
        self.assertEqual(self.faux.appels_outils('syfert'), [])

    def test_D22_memoire_entier_autorisation_distincte_confirmation_et_journal(self):
        self.syfert_pret()
        texte = 'Mémoire fictif DURAND c/ ZORVAL : citations 1 U.S. 1 et 2 U.S. 2. ' * 20
        with self.assertRaises(Stop) as ex:
            US.controler_memoire(self.d, *ADMIN, texte, True)
        self.assertEqual(str(ex.exception), 'envoi_memoire_non_autorise')
        with self.assertRaises(Stop):
            US.autoriser_memoire(self.d, *AVOCAT, True)                                   # administrateur seulement
        self.assertEqual(self.api('syfert/memoire-autorisation', {'autoriser': True})['json']['memoire_autorise'], True)
        row = US._connexion(self.d, US.P_SYFERT)                                           # 5.6.123 : capacité active par défaut ; coupée ici
        cx.save(self.d, *ADMIN, {'provider': US.P_SYFERT, 'id': row['id'], 'version': row['version'], 'cap_memoire_controler': False})
        with self.assertRaises(Stop) as ex:
            US.controler_memoire(self.d, *ADMIN, texte, True)
        self.assertEqual(str(ex.exception), 'capacite_desactivee')                       # capacité « IA externe » désactivée par défaut
        row = US._connexion(self.d, US.P_SYFERT)
        cx.save(self.d, *ADMIN, {'provider': US.P_SYFERT, 'id': row['id'], 'version': row['version'], 'cap_memoire_controler': True})
        with self.assertRaises(Stop) as ex:
            US.controler_memoire(self.d, *ADMIN, texte, False)
        self.assertEqual(str(ex.exception), 'confirmation_requise')
        self.assertEqual(self.faux.appels_outils('syfert'), [])
        out = US.controler_memoire(self.d, *ADMIN, texte, True, dossier='DOS-001')
        self.assertEqual(out['brief'], 'brief-fictif-01')
        noms = [a[2] for a in self.faux.appels_outils('syfert')]
        self.assertEqual(noms, ['brief_upload', 'check_brief'])
        self.assertEqual(self.faux.appels_outils('syfert')[0][3], {'text': texte.strip()})
        ligne = self.d.db.execute("SELECT * FROM sources_us56117_appels WHERE capacite='memoire.controler'").fetchone()
        self.assertEqual((ligne['etat'], ligne['taille'], ligne['dossier']), ('reussi', len(texte.strip()), 'DOS-001'))
        audit = json.dumps([tuple(r) for r in self.d.db.execute("SELECT * FROM audit WHERE action LIKE 'sources_us56117%'")], ensure_ascii=False)
        self.assertIn('sources_us56117_memoire_envoye', audit)
        self.assertIn('sources_us56117_memoire_autorisation', audit)
        self.assertNotIn('ZORVAL', audit)


# ---------------------------------------------------------------------------------------------------- DingDuff
class DingDuffMcp(Base):
    def test_D30_activation_bloquee_sans_declaration_d_eligibilite(self):
        row = self.connecter(US.P_DINGDUFF, {'api_key': FU.JETON_DINGDUFF}, tester=False)
        out = cx.test(self.d, *ADMIN, row['id'])
        self.assertEqual((out['ok'], out['erreur']), (False, 'dingduff_eligibilite_non_declaree'))
        self.assertEqual(self.faux.requetes, [])
        with self.assertRaises(Stop) as ex:
            US.activer(self.d, *ADMIN, US.P_DINGDUFF, True)
        self.assertEqual(str(ex.exception), 'dingduff_eligibilite_non_declaree')
        with self.assertRaises(Stop):
            US.declarer_dingduff(self.d, *AVOCAT, 'habilitation_us', 'Barreau fictif de l’État de New York', True)
        for nature, precision, certifie in (('autre', 'Barreau fictif', True), ('habilitation_us', 'NY', True), ('habilitation_us', 'Barreau fictif', False)):
            with self.assertRaises(Stop) as ex:
                US.declarer_dingduff(self.d, *ADMIN, nature, precision, certifie)
            self.assertEqual(str(ex.exception), 'declaration_incomplete')
        self.assertNotIn('Activer</button>', US.carte_html(self.d, US.P_DINGDUFF))

    def test_D31_declaration_datee_aucune_cle_anthropic_aucun_appel_d_outil(self):
        self.f.c['anthropic_api_key'] = 'sk-ant-fictive-0000'
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'sk-ant-fictive-0000'}):
            out = self.api('dingduff/declarer', {'nature': 'accord_fournisseur', 'precision': 'Accord fictif DingDuff du 1er décembre', 'certifie': True})
            self.assertEqual(out['status'], '200 OK')
            d = US.declaration(self.d)
            self.assertEqual((d['nature'], d['par']), ('accord_fournisseur', 'cabinet'))
            self.assertRegex(d['le'], r'^\d{4}-\d{2}-\d{2}T')
            row = self.connecter(US.P_DINGDUFF, {'api_key': FU.JETON_DINGDUFF})
            self.assertIn('opinion_extract', US.qualification(self.d, US.P_DINGDUFF)['interdits_presents'])
            US.activer(self.d, *ADMIN, US.P_DINGDUFF, True)
            with self.assertRaises(Stop) as ex:
                cx.adapter(self.d, row).call('decisions.rechercher', {'query': 'contract'})
            self.assertEqual(str(ex.exception), 'capacite_a_qualifier')
        brut = json.dumps([(r[0], r[2], r[3].decode('utf-8', 'replace')) for r in self.faux.requetes], ensure_ascii=False)
        self.assertNotIn('sk-ant-', brut)
        self.assertNotIn('anthropic', brut.lower())
        self.assertEqual(self.faux.appels_outils('dingduff'), [])
        self.assertIn('Éligibilité déclarée', US.carte_html(self.d, US.P_DINGDUFF))
        US.retirer_declaration(self.d, *ADMIN)
        self.assertFalse(US.actif(self.d, US.P_DINGDUFF))
        self.assertIsNone(US.declaration(self.d))

    def test_D32_cle_tierce_refusee_avant_envoi(self):
        for entetes, corps in (({'x-api-key': 'k'}, ''), ({'Authorization': 'sk-ant-xyz'}, ''), ({}, '{"anthropic_api_key": "k"}')):
            with self.assertRaises(Stop):
                US._sans_cle_tierce(entetes, corps)
        US._sans_cle_tierce({'Authorization': 'Bearer ' + FU.JETON_DINGDUFF}, '{"query": "contract"}')


# ---------------------------------------------------------------------------------------------------- Harvey
class HarveyApi(Base):
    def harvey(self, caps=(), **champs):
        row = self.connecter(US.P_HARVEY, {'api_token': FU.JETON_HARVEY, **champs}, caps)
        US.activer(self.d, *ADMIN, US.P_HARVEY, True)
        return row

    def test_D40_region_jeton_test_whoami_plafond_mensuel(self):
        self.harvey(region='eu')
        whoami = [r for r in self.faux.requetes if r[0].endswith('/api/whoami')]
        self.assertEqual(whoami[-1][0], '/harvey/eu/api/whoami')
        self.assertEqual(whoami[-1][2]['Authorization'], 'Bearer ' + FU.JETON_HARVEY)
        self.assertIn('eu.api.harvey.ai/api/whoami', ' '.join(self.fab.client.adresses))
        with self.assertRaises(Stop) as ex:
            US.question_harvey(self.d, *ADMIN, '', essai=True)
        self.assertEqual(str(ex.exception), 'plafond_harvey_a_regler')               # 5.6.123 : capacité active par défaut ; plafond à régler
        row = US._connexion(self.d, US.P_HARVEY)
        cx.save(self.d, *ADMIN, {'provider': US.P_HARVEY, 'id': row['id'], 'version': row['version'], 'cap_question_generale': True})
        with self.assertRaises(Stop) as ex:
            US.question_harvey(self.d, *ADMIN, '', essai=True)
        self.assertEqual(str(ex.exception), 'plafond_harvey_a_regler')
        row = US._connexion(self.d, US.P_HARVEY)
        cx.save(self.d, *ADMIN, {'provider': US.P_HARVEY, 'id': row['id'], 'version': row['version'], 'cout_requete': '2', 'plafond_mensuel': '5'})
        cx.test(self.d, *ADMIN, row['id'])                                             # paramètres changés : nouvelle génération, nouveau test
        out = self.api('harvey/essai')
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertIn('Réponse fictive de Harvey', out['json']['message'])
        US.question_harvey(self.d, *ADMIN, 'Question générale fictive', confirmer=True)
        n = len([r for r in self.faux.requetes if 'completion' in r[0]])
        with self.assertRaises(Stop) as ex:
            US.question_harvey(self.d, *ADMIN, 'Troisième question', confirmer=True)
        self.assertEqual(str(ex.exception), 'plafond_harvey_atteint')
        self.assertEqual(len([r for r in self.faux.requetes if 'completion' in r[0]]), n)   # refusée avant l'appel
        self.assertEqual(US.consomme_mois(self.d), 4.0)
        corps = [r for r in self.faux.requetes if 'completion' in r[0]][-1]
        self.assertIn(b'name="prompt"', corps[3])
        self.assertIn(b'assist', corps[3])
        self.assertNotIn(b'filename=', corps[3])                                         # aucun fichier
        self.assertIn('include_citations=true', corps[0])
        self.assertIn('consommé ce mois-ci (estimation) : 4.00', US.carte_html(self.d, US.P_HARVEY))

    def test_D41_refus_du_service_sans_cout_et_ouverture_manuelle(self):
        self.harvey(caps=('question.generale',), cout_requete='1', plafond_mensuel='10', adresse_espace='https://cabinet-fictif.harvey.ai/')
        self.faux.harvey_panne = 'http_401'
        with self.assertRaises(Stop):
            US.question_harvey(self.d, *ADMIN, 'Question fictive', confirmer=True)
        ligne = self.d.db.execute("SELECT * FROM sources_us56117_appels WHERE provider='us_harvey'").fetchone()
        self.assertEqual((ligne['etat'], ligne['cout']), ('erreur', 0.0))
        carte = US.carte_html(self.d, US.P_HARVEY)
        self.assertIn('href="https://cabinet-fictif.harvey.ai/" target="_blank" rel="noopener noreferrer">Ouvrir Harvey', carte)
        self.assertIn('AxiorHub ne pilote pas le site de Harvey', carte)
        with self.assertRaises(Stop) as ex:
            US.question_harvey(self.d, *ADMIN, 'Question fictive', confirmer=False)
        self.assertEqual(str(ex.exception), 'confirmation_requise')

    def test_D42_region_hors_liste_refusee(self):
        with self.assertRaises(Stop) as ex:
            cx.save(self.d, *ADMIN, {'provider': US.P_HARVEY, 'api_token': FU.JETON_HARVEY, 'region': 'cn'})
        self.assertEqual(str(ex.exception), 'parametre_connexion_invalide')


# ---------------------------------------------------------------------------------------------------- recherche juridique : comparaison explicite
class Comparaison(Base):
    def job(self, comparaison, question='Clause pénale et préjudice de DURAND contre ZORVAL'):
        stub = {'leads': [{'title': 'Cass. civ. 3e, fictive', 'identifier': 'fictif-1'}], 'verified_authorities': [], 'reports': [], 'anonymized_query': 'x'}
        with patch('agent.registre5634.search', lambda *a, **k: dict(stub)):
            return web5634.research_job(self.d, {'question': question, 'matter': '', 'providers': [], 'comparaison_us': comparaison})

    def test_D50_jamais_dans_une_recherche_ordinaire(self):
        self.connecter(US.P_CL, {'api_key': FU.JETON_CL}, ('decisions.rechercher',))
        self.faux.requetes.clear()
        out = self.job(False)
        self.assertNotIn('droit_americain', out)
        self.assertEqual(self.faux.requetes, [])
        self.assertFalse(any(t['fournisseur'] == US.P_CL for t in cx.available_tools(self.d, 'cabinet')))
        leads, rapports = cx.legal_leads(self.d, 'clause pénale')
        self.assertFalse(any('courtlistener' in json.dumps(x).lower() for x in leads + rapports))

    def test_D51_case_cochee_resultats_a_part_marques_et_anonymises(self):
        self.connecter(US.P_CL, {'api_key': FU.JETON_CL}, ('decisions.rechercher',))
        out = self.job(True)
        us = out['droit_americain']
        self.assertEqual((us['statut'], us['transport'], us['marque']), ('consultee', 'rest', 'Droit américain'))
        self.assertEqual(us['resultats'][0]['id'], 'cluster:501')
        self.assertTrue(all(r['droit'] == 'US' for r in us['resultats']))
        self.assertEqual(out['leads'][0]['identifier'], 'fictif-1')                       # résultats français inchangés, à part
        recherche = [r for r in self.faux.requetes if r[0].startswith('/clrest/search/')][-1][0]
        self.assertNotIn('ZORVAL', recherche)
        self.assertNotIn('DURAND', recherche)
        self.d.db.execute("INSERT INTO jobs(kind,args,status,result,finished) VALUES('recherche5634',?,?,?,?)",
                          (json.dumps({'question': 'Clause pénale'}), 'done', json.dumps(out), '2026-12-04T10:00:00'))
        self.d.db.commit()
        html = web5634.results_html(self.d, '/p')
        self.assertIn('Droit américain — comparaison', html)
        self.assertIn('Ouvrir sur CourtListener', html)
        self.assertIn('n’entrent dans aucune recherche ordinaire', html)

    def test_D52_sans_source_verifiee_ou_politique_refusee(self):
        out = self.job(True)
        self.assertEqual(out['droit_americain']['statut'], 'aucune_source')
        self.connecter(US.P_CL, {'api_key': FU.JETON_CL}, ('decisions.rechercher',))
        with patch('agent.data_policy5689.exiger', side_effect=Stop('prestataire_non_admis')):
            self.assertEqual(self.job(True)['droit_americain']['statut'], 'refusee')

    def test_D53_case_decochee_par_defaut_et_contrôle_syfert_sur_la_page(self):
        html = US.case_comparaison_html(self.d)
        self.assertIn('name="comparaison_us"', html)
        self.assertNotIn('checked', html)
        self.assertIn('Inclure des sources américaines (comparaison)', html)
        self.assertEqual(US.citation_html(self.d), '')                                    # Syfert désactivé : pas de formulaire
        self.syfert_pret()
        self.assertIn('Contrôler une référence américaine (Syfert)', US.citation_html(self.d))


if __name__ == '__main__':
    unittest.main()

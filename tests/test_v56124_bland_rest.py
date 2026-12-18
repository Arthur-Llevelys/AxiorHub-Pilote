"""5.6.124, lot 7 : Bland par l'API classique (REST) quand l'adresse MCP est bloquée par le pare-feu de Bland.

Services réels du produit (``bland56109``, ``bland_rest56124``, ``connexions5652`` : registre, coffre, opérations à valider ; registre des coûts,
journal d'audit) ; la couche HTTP est FAUSSE (``connexions5652.HTTP_FACTORY`` remplacé par ``FauxHTTP`` : aucune connexion n'est ouverte) et
toute connexion réseau hors 127.0.0.1 fait échouer l'essai (gardes de ``test_v56109_bland.Base``). Données fictives seulement (DURAND,
téléphones au format 01 00 00 00 05, clés d'essai).
"""
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from agent import bland56109 as B, bland_rest56124 as R, connexions5652 as cx
from agent.common import Stop
from agent.erreurs5634 import http_error
import faux_bland56109 as FB
from test_v56109_bland import ADMIN, DURAND, PREFIX, Base

PAGE_PARE_FEU = (b'<!DOCTYPE html><html lang="en-US"><head><title>Attention Required! | Cloudflare</title></head>'
                 b'<body><h1>Sorry, you have been blocked</h1></body></html>')


class FauxHTTP:
    """Couche HTTP simulée : adresse MCP bloquée (page HTML du pare-feu) ou refus JSON ; API classique d'après la documentation publique."""

    def __init__(self, mcp='pare_feu', rest='ok'):
        self.mcp, self.rest = mcp, rest
        self.requetes = []          # (méthode, chemin, requête, corps, en-têtes)

    def fabrique(self):
        return lambda origine: self

    def request(self, methode, url, data=None, headers=None, limit=0):
        p = urlsplit(url)
        if p.scheme != 'https' or p.netloc != 'api.bland.ai':
            raise AssertionError('adresse inattendue : ' + url)
        entetes = dict(headers or {})
        corps = json.loads(data) if data else None
        self.requetes.append((methode, p.path, parse_qs(p.query), corps, entetes))
        if p.path == '/v1/mcp':
            if self.mcp == 'pare_feu':
                raise http_error(403, methode, url, PAGE_PARE_FEU)
            if self.mcp == 'json401':
                raise http_error(401, methode, url, json.dumps({'jsonrpc': '2.0', 'id': 1, 'error': {'code': -32001, 'message': 'invalid'}}).encode())
            if self.mcp == 'json403':
                raise http_error(403, methode, url, json.dumps({'jsonrpc': '2.0', 'id': 1, 'error': {'code': -32001, 'message': 'forbidden'}}).encode())
            raise AssertionError('mode MCP inconnu')
        if self.rest == 'pare_feu':
            raise http_error(403, methode, url, PAGE_PARE_FEU)
        if entetes.get('authorization') != FB.CLE_VALIDE or self.rest == 'refus':
            raise http_error(401, methode, url, b'{"status":"error","message":"Invalid API key"}')
        if (methode, p.path) == ('GET', '/v1/calls'):
            return json.dumps({'total_count': 1, 'count': 1, 'calls': [{'call_id': 'call-fictif-0101', 'to': '01 00 00 00 05',
                                                                        'completed': True, 'call_length': 1.5}]}).encode()
        if (methode, p.path) == ('POST', '/v1/calls'):
            return json.dumps({'status': 'success', 'message': 'Call successfully queued.', 'call_id': 'call-fictif-rest-0001'}).encode()
        if (methode, p.path) == ('POST', '/v1/sms/send'):
            return json.dumps({'data': {'status': 'processing', 'message': 'SMS accepted', 'conversation_id': 'convo-fictive-0001',
                                        'message_id': 'sms-fictif-rest-0001'}, 'errors': None}).encode()
        if (methode, p.path) == ('GET', '/v1/calls/call-fictif-0101'):
            return json.dumps({'call_id': 'call-fictif-0101', 'summary': 'Demande de rendez-vous (fictive)', 'concatenated_transcript': 'Bonjour.',
                               'completed': True, 'call_length': 1.5}).encode()
        if (methode, p.path) == ('POST', '/v1/calls/call-fictif-0101/stop'):
            return json.dumps({'status': 'success', 'message': 'Call ended successfully.'}).encode()
        raise AssertionError('route inattendue : %s %s' % (methode, p.path))

    def chemins(self, sans_sonde=True):
        return [(m, c) for m, c, q, _b, _h in self.requetes if c != '/v1/mcp' and not (sans_sonde and q == {'limit': ['1']})]


class RestBase(Base):
    MCP, REST = 'pare_feu', 'ok'

    def setUp(self):
        super().setUp()
        self.http = FauxHTTP(self.MCP, self.REST)
        p = patch.object(cx, 'HTTP_FACTORY', self.http.fabrique())
        p.start()
        self.addCleanup(p.stop)

    def envois(self):
        return [r for r in self.http.requetes if r[0] == 'POST' and r[1] != '/v1/mcp']

    def brancher_rest(self, activer=True):
        self.assertEqual(self.api('cle', {'api_key': FB.CLE_VALIDE})['status'], '200 OK')
        out = self.api('tester')['json']
        if activer and out.get('ok'):
            self.assertTrue(self.api('activer', {'on': True})['json']['actif'])
        return out


# ================================================================================ 1. adresse MCP bloquée : bascule vers l'API classique
class Bascule(RestBase):
    def test_page_du_pare_feu_bascule_vers_l_api_classique_avec_le_message(self):
        out = self.brancher_rest(activer=False)
        self.assertTrue(out['ok'], out)
        self.assertEqual(out['etat'], 'pret')
        self.assertEqual(out['transport'], 'rest')
        self.assertEqual(out['transport_libelle'], 'API classique (adresse MCP bloquée)')
        self.assertIn('bloquée par son pare-feu depuis ce poste : AxiorHub passe par l’API classique', out['message'])
        # sonde : une LECTURE minimale, clé seule dans « authorization », jamais d'effet
        sondes = [r for r in self.http.requetes if r[1] == '/v1/calls']
        self.assertEqual([(r[0], r[2]) for r in sondes], [('GET', {'limit': ['1']})])
        self.assertEqual(sondes[0][4]['authorization'], FB.CLE_VALIDE)
        self.assertEqual(self.faux.appels, [])                                 # le faux serveur MCP local n'a rien reçu
        v = B.vue(self.d)
        self.assertEqual((v['transport'], v['etat']), ('rest', 'pret'))
        html = cx.settings_html(self.d, PREFIX, *ADMIN)
        self.assertIn('Transport : <strong>API classique (adresse MCP bloquée)</strong>', html)
        self.assertIn('liste fermée', html)
        self.assertNotIn(FB.CLE_VALIDE, html + json.dumps(v))
        self.assertTrue(self.d.db.execute("SELECT 1 FROM audit WHERE action='bland56124_transport'").fetchone())

    def test_detection_seulement_sur_403_sans_erreur_structuree(self):
        url = 'https://api.bland.ai/v1/mcp'
        self.assertTrue(R.adresse_bloquee(http_error(403, 'POST', url, PAGE_PARE_FEU)))
        self.assertFalse(R.adresse_bloquee(http_error(401, 'POST', url, PAGE_PARE_FEU)))
        self.assertFalse(R.adresse_bloquee(http_error(403, 'POST', url, b'{"error": {"code": -32001}}')))
        self.assertFalse(R.adresse_bloquee(Stop('connexion_http_indisponible')))


class RefusJson401(RestBase):
    MCP = 'json401'

    def test_refus_json_401_reste_cle_refusee_sans_bascule(self):
        out = self.brancher_rest(activer=False)
        self.assertFalse(out['ok'])
        self.assertEqual((out['etat'], out['erreur']), ('cle_refusee', 'http_401'))
        self.assertEqual(out['transport'], 'mcp')
        self.assertEqual(self.http.chemins(sans_sonde=False), [])                # aucune requête à l'API classique
        self.assertIn('Clé refusée', self.api('tester')['json']['message'])


class RefusJson403(RestBase):
    MCP = 'json403'

    def test_refus_json_403_reste_cle_refusee(self):
        out = self.brancher_rest(activer=False)
        self.assertEqual((out['ok'], out['etat'], out['transport']), (False, 'cle_refusee', 'mcp'))
        self.assertEqual(self.http.chemins(sans_sonde=False), [])


class PareFeuEtCleRefusee(RestBase):
    REST = 'refus'

    def test_adresse_bloquee_mais_cle_refusee_par_l_api_classique(self):
        out = self.brancher_rest(activer=False)
        self.assertEqual((out['ok'], out['etat']), (False, 'cle_refusee'))
        self.assertEqual(out['transport'], 'mcp')
        self.assertFalse(B.utilisable(self.d))


class PareFeuPartout(RestBase):
    REST = 'pare_feu'

    def test_deux_adresses_bloquees_hors_ligne_message_clair(self):
        out = self.brancher_rest(activer=False)
        self.assertEqual((out['ok'], out['erreur'], out['etat']), (False, 'adresse_bland_bloquee', 'hors_ligne'))
        self.assertIn('pare-feu', self.api('tester')['json']['message'])


# ================================================================================ 2. liste fermée et classement
class ListeFermee(RestBase):
    def test_liste_fermee_classee_lectures_et_envois_engageants(self):
        self.brancher_rest()
        cache = B.dernier_releve(self.d)
        par_nom = {t['name']: t for t in cache['outils']}
        self.assertEqual(set(par_nom), {'create_call', 'send_call', 'send_sms', 'stop_call', 'list_calls', 'get_call_log',
                                        'get_corrected_transcript', 'list_active_calls'})
        for nom in ('create_call', 'send_call', 'send_sms', 'stop_call'):
            self.assertEqual((par_nom[nom]['classe'], par_nom[nom]['engageant']), ('effet', True), nom)
        self.assertEqual(par_nom['send_sms']['motif'], 'sms')
        self.assertEqual(par_nom['create_call']['motif'], 'appel')
        self.assertEqual(par_nom['stop_call']['motif'], 'appel_en_cours')
        for nom in ('list_calls', 'get_call_log', 'get_corrected_transcript', 'list_active_calls'):
            self.assertEqual(par_nom[nom]['classe'], 'lecture', nom)
        self.assertEqual({(t['methode'], t['chemin']) for t in R.OUTILS_REST},
                         {('POST', '/v1/calls'), ('POST', '/v1/sms/send'), ('POST', '/v1/calls/{call_id}/stop'), ('GET', '/v1/calls'),
                          ('GET', '/v1/calls/{call_id}'), ('GET', '/v1/calls/{call_id}/correct'), ('GET', '/v1/calls/active')})
        # aucune découverte : un outil hors de la liste n'existe pas
        with self.assertRaises(Stop) as ctx:
            B.preparer(self.d, *DURAND, 'buy_credits', {'amount': 5}, self.cle())
        self.assertEqual(str(ctx.exception), 'outil_bland_absent_de_la_liste')
        with self.assertRaises(Stop):
            B.preparer(self.d, *DURAND, 'list_calls', {}, self.cle())          # lecture : jamais une demande

    def test_champ_inconnu_refuse_des_la_preparation_rien_ne_part(self):
        self.brancher_rest()
        with self.assertRaises(Stop) as ctx:
            B.preparer(self.d, *DURAND, 'create_call', {'phone_number': '01 00 00 00 05', 'task': 'Rappel fictif.', 'webhook': 'https://x.test/'},
                       self.cle())
        self.assertEqual(str(ctx.exception), 'argument_bland_non_pris_en_charge')
        with self.assertRaises(Stop) as ctx:
            B.preparer(self.d, *DURAND, 'send_sms', {'phone_number': '01 00 00 00 05', 'message': 'Rappel fictif.'}, self.cle())
        self.assertEqual(str(ctx.exception), 'numero_expediteur_sms_requis')      # numéro d'envoi exigé par Bland : dit clairement
        with self.assertRaises(Stop) as ctx:
            B.preparer(self.d, *DURAND, 'send_call', {'phone_number': '01 00 00 00 05'}, self.cle())
        self.assertEqual(str(ctx.exception), 'arguments_bland_incomplets')        # ni consigne, ni parcours, ni agent
        with self.assertRaises(Stop) as ctx:
            R.verifier('send_sms', {'phone_number': '01 00 00 00 05', 'message': 'Rappel fictif.', 'agent_number': ''})
        self.assertEqual(str(ctx.exception), 'numero_expediteur_sms_requis')
        self.assertEqual(self.http.chemins(), [])


# ================================================================================ 3. mêmes gardes que par MCP
class Gardes(RestBase):
    def setUp(self):
        super().setUp()
        self.assertTrue(self.brancher_rest()['ok'])

    def test_appel_par_l_api_classique_exige_la_confirmation_puis_cout_et_journal(self):
        f = self.preparer_appel()
        self.assertEqual(f['etat'], 'a_valider')
        self.assertEqual(f['apercu']['numeros'], ['01 00 00 00 05'])
        self.assertTrue(f['engageant'])
        # sans la route de l'interface : refus, rien ne part
        with self.assertRaises(Stop) as ctx:
            B.confirmer(self.d, *ADMIN, f['operation'], f['version'], f['empreinte'], True)
        self.assertEqual(str(ctx.exception), 'confirmation_humaine_requise')
        op = self.d.db.execute('SELECT * FROM connexion_ops5652 WHERE id=?', (f['operation'],)).fetchone()
        with self.assertRaises(Stop) as ctx:
            cx.validate(self.d, 'cabinet', 'administrateur', op['id'], op['version'], '')
        self.assertEqual(str(ctx.exception), 'confirmation_bland_requise')
        self.assertEqual(self.confirmer(f, relu=False)['json']['error'], 'relecture_requise')
        self.assertEqual(self.http.chemins(), [])
        # confirmation de l'avocat : UN appel, arguments exacts
        out = self.confirmer(f)
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertEqual(out['json']['etat'], 'terminee')
        envois = self.envois()
        self.assertEqual(len(envois), 1)
        self.assertEqual(envois[0][1], '/v1/calls')
        self.assertEqual(envois[0][3], {'phone_number': '01 00 00 00 05', 'task': 'Rappeler le cabinet DURAND au sujet du rendez-vous.'})
        self.assertEqual(envois[0][4]['authorization'], FB.CLE_VALIDE)
        self.assertEqual(self.d.db.execute('SELECT remote_ref FROM connexion_ops5652 WHERE id=?', (f['operation'],)).fetchone()[0], 'call-fictif-rest-0001')
        self.confirmer(f)                                                       # second clic : aucun nouvel envoi
        self.assertEqual(len(self.envois()), 1)
        # coût et journal comme par MCP
        cout = self.d.db.execute('SELECT etat FROM budget_quantites56109 WHERE call_id=?', (f['operation'] + ':minute_bland',)).fetchone()
        self.assertEqual(cout[0], 'inconnue')                                  # Bland ne donne pas la durée à l'envoi : inconnu reste inconnu
        for action in ('bland56109_demande_preparee', 'bland56109_demande_confirmee', 'operation5652_envoyee'):
            self.assertTrue(self.d.db.execute('SELECT 1 FROM audit WHERE action=?', (action,)).fetchone(), action)

    def test_sms_cle_d_idempotence_et_cout(self):
        f = B.preparer(self.d, *DURAND, 'send_sms', {'phone_number': '01 00 00 00 05', 'message': 'Rappel fictif du cabinet DURAND.',
                                                     'agent_number': '01 00 00 00 09'}, self.cle())
        self.assertEqual(f['apercu']['motif'], 'sms')
        self.assertEqual(self.confirmer(f)['json']['etat'], 'terminee')
        envoi = self.envois()[0]
        self.assertEqual(envoi[1], '/v1/sms/send')
        self.assertEqual(envoi[3], {'user_number': '01 00 00 00 05', 'agent_message': 'Rappel fictif du cabinet DURAND.', 'agent_number': '01 00 00 00 09'})
        op = self.d.db.execute('SELECT idem_key, remote_ref FROM connexion_ops5652 WHERE id=?', (f['operation'],)).fetchone()
        self.assertEqual(envoi[4]['idempotency-key'], op['idem_key'])
        self.assertEqual(op['remote_ref'], 'sms-fictif-rest-0001')
        self.assertEqual(self.d.db.execute('SELECT etat, quantite_milli FROM budget_quantites56109 WHERE call_id=?',
                                           (f['operation'] + ':sms_bland',)).fetchone()[:], ('declaree', 1000))

    def test_ia_en_pause_et_local_strict_aucun_envoi_lecture_possible(self):
        f = self.preparer_appel()
        self.d.setting('missions567:pause', True)
        self.assertEqual(self.confirmer(f)['json']['error'], 'automatismes_en_pause')
        self.assertEqual(self.http.chemins(), [])
        lu = self.api('consulter', {'outil': 'list_calls', 'arguments': {}}, acteur=DURAND)
        self.assertEqual(lu['status'], '200 OK', lu['json'])
        self.assertEqual(lu['json']['resultat']['calls'][0]['call_id'], 'call-fictif-0101')
        self.assertEqual(self.http.chemins(), [('GET', '/v1/calls')])
        self.d.setting('missions567:pause', False)
        with patch.object(B, '_local_strict', lambda desk: True):
            self.assertEqual(self.confirmer(f)['json']['error'], 'mode_local_strict')
        self.assertEqual([c for c in self.http.chemins() if c[0] == 'POST'], [])

    def test_mutation_gardes_retirees_l_envoi_part_donc_ce_sont_elles(self):
        f = self.preparer_appel()
        op = self.d.db.execute('SELECT * FROM connexion_ops5652 WHERE id=?', (f['operation'],)).fetchone()
        with patch.object(B, 'exiger_confirmation', lambda op: None), patch.object(B, '_exiger_execution', lambda desk, params: None):
            cx.validate(self.d, 'cabinet', 'administrateur', op['id'], op['version'], '')
        self.assertEqual([c for c in self.http.chemins() if c[0] == 'POST'], [('POST', '/v1/calls')])

    def test_lecture_d_un_appel_et_arret_engageant(self):
        lu = B.consulter(self.d, *DURAND, 'get_call_log', {'call_id': 'call-fictif-0101'})
        self.assertEqual(lu['resultat']['summary'], 'Demande de rendez-vous (fictive)')
        with self.assertRaises(Stop):
            B.consulter(self.d, *DURAND, 'get_call_log', {'call_id': '../keys'})   # identifiant fermé
        f = B.preparer(self.d, *DURAND, 'stop_call', {'call_id': 'call-fictif-0101'}, self.cle())
        self.assertTrue(f['engageant'])
        self.assertEqual(self.http.chemins(), [('GET', '/v1/calls/call-fictif-0101')])
        self.assertEqual(self.confirmer(f)['json']['etat'], 'terminee')
        self.assertIn(('POST', '/v1/calls/call-fictif-0101/stop'), self.http.chemins())

    def test_adresse_mcp_bloquee_en_cours_de_route_rien_ne_part(self):
        R.noter_transport(self.d, 'mcp', 'essai')                              # réglage revenu à MCP alors que l'adresse est bloquée
        ad = B._adaptateur(self.d)
        with self.assertRaises(Stop) as ctx:
            ad.lire('list_calls', {})
        self.assertEqual(str(ctx.exception), 'adresse_mcp_bloquee')
        self.assertEqual(self.http.chemins(), [])


if __name__ == '__main__':
    unittest.main()

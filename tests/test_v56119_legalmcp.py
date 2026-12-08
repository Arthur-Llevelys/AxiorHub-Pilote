"""5.6.119 (lot D, D2) : LegalMCP à côté de CourtListener — logiciel distinct, lancé comme processus local (transport MCP stdio).

Le vrai LegalMCP n'est ni installé ni exécuté : le transport lance un FAUX serveur MCP stdio (``faux_legalmcp56119``, données fictives) et
l'installation reçoit une archive fictive fabriquée ici avec un faux exécuteur (aucun processus pip ni venv lancé). CourtListener est le faux
serveur HTTP local des essais 5.6.117. Toute connexion réseau hors de 127.0.0.1 fait échouer l'essai.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from agent import connexions5652 as cx, legalmcp56119 as LM, sources_us56117 as US
from agent.common import Stop
from agent.desk import Desk
import faux_legalmcp56119 as FL
import faux_sources_us56117 as FU
import test_agent as fx

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
FAUX = str(Path(FL.__file__).resolve())
REVISION = 'a' * 40
_vrai_connect = socket.socket.connect


def _connect(self, adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in ('127.0.0.1', 'localhost'):
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))
    return _vrai_connect(self, adresse)


def archive(membres=None):
    """Archive tar.gz fictive d'un dépôt (pyproject et un module vide)."""
    flux = io.BytesIO()
    with tarfile.open(fileobj=flux, mode='w:gz') as t:
        for nom, contenu in (membres or {'legal-mcp-x/pyproject.toml': b'[project]\nname = "legal-mcp"\n', 'legal-mcp-x/legal_mcp/__init__.py': b''}).items():
            info = tarfile.TarInfo(nom)
            info.size = len(contenu)
            t.addfile(info, io.BytesIO(contenu))
    return flux.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket.socket, 'connect', _connect)
        p.start()
        self.addCleanup(p.stop)
        self.faux = FU.FauxUS()
        self.addCleanup(self.faux.arreter)
        p = patch.object(cx, 'HTTP_FACTORY', FU.fabrique(self.faux))
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.journal = Path(tempfile.mkdtemp()) / 'faux-legalmcp.jsonl'
        self.mode = 'normal'
        p = patch.object(LM, 'LANCEUR', lambda info: [sys.executable, '-I', FAUX, str(self.journal), self.mode])
        p.start()
        self.addCleanup(p.stop)
        self.commandes = []

    def executer(self, cmd, cwd):
        self.commandes.append(list(cmd))
        return 0

    def installer(self, raw=None, empreinte=None, executer=None):
        raw = raw if raw is not None else archive()
        return LM.installer(self.d, *ADMIN, REVISION, empreinte or hashlib.sha256(raw).hexdigest(), telecharger=lambda url, n: raw,
                            executer=executer or self.executer)

    def lignes(self):
        if not self.journal.exists():
            return []
        return [json.loads(x) for x in self.journal.read_text(encoding='utf-8').splitlines() if x.strip()]

    def connecter(self, champs=None, caps=('decisions.rechercher', 'decisions.lire'), tester=True):
        data = {'provider': US.P_LEGALMCP, 'portee': 'cabinet', **(champs or {})}
        for cap in caps:
            data['cap_' + cap.replace('.', '_')] = True
        vue = cx.save(self.d, *ADMIN, data)
        if tester:
            out = cx.test(self.d, *ADMIN, vue['id'])
            self.assertTrue(out['ok'], out.get('erreur'))
        return cx._row(self.d, vue['id'])

    def pret(self, champs=None):
        self.installer()
        row = self.connecter(champs)
        US.activer(self.d, *ADMIN, US.P_LEGALMCP, True)
        return row

    def strict(self, valeur=True):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)


class Fiche(Base):
    def test_L01_fiche_desactivee_par_defaut_et_pacer_annonce_desactive(self):
        self.assertIn(US.P_LEGALMCP, cx.PROVIDERS_US56117)
        caps_agent = {c for c, _ in cx.TOOLS.values()}
        self.assertFalse(set(US.SPECS[US.P_LEGALMCP]['caps']) & caps_agent)          # jamais un outil de l'agent
        self.assertFalse(US.vue(self.d)['actifs'][US.P_LEGALMCP])
        self.assertIsNone(US.vue(self.d)['legalmcp']['installation'])
        page = cx.settings_html(self.d, '/p', *ADMIN, {'famille': 'droit_americain'})
        for attendu in ('LegalMCP — décisions américaines (logiciel local)', 'Non installé.', 'Désactivés jusqu’à un essai réel encadré.',
                        'Installer LegalMCP', 'Lire l’agenda Clio', 'l’adaptateur CourtListener reste la voie par défaut'):
            self.assertIn(attendu, page)
        with self.assertRaises(Stop) as ex:
            US.activer(self.d, *ADMIN, US.P_LEGALMCP, True)
        self.assertEqual(str(ex.exception), 'legalmcp_non_installe')
        self.assertEqual(self.lignes(), [])                                          # rien n'a été lancé


class Installation(Base):
    def test_L02_revision_empreinte_et_role_controles(self):
        for rev, emp, code in (('abc', 'f' * 64, 'revision_invalide'), (REVISION, 'xyz', 'empreinte_invalide')):
            with self.assertRaises(Stop) as ex:
                LM.installer(self.d, *ADMIN, rev, emp, telecharger=lambda u, n: b'', executer=self.executer)
            self.assertEqual(str(ex.exception), code)
        with self.assertRaises(Stop) as ex:
            LM.installer(self.d, *AVOCAT, REVISION, 'f' * 64, telecharger=lambda u, n: b'', executer=self.executer)
        self.assertEqual(str(ex.exception), 'role_insuffisant')

    def test_L03_empreinte_differente_rien_n_est_ecrit(self):
        with self.assertRaises(Stop) as ex:
            self.installer(empreinte='0' * 64)
        self.assertEqual(str(ex.exception), 'empreinte_archive_differente')
        self.assertIsNone(LM.installation(self.d))
        self.assertEqual(self.commandes, [])                                         # ni venv ni pip
        racine = Path(self.f.c['state_dir']) / LM.DOSSIER
        self.assertFalse(racine.exists() and any(racine.iterdir()))

    def test_L04_installation_revision_figee_environnement_propre(self):
        urls = []
        raw = archive()
        info = LM.installer(self.d, *ADMIN, REVISION.upper(), hashlib.sha256(raw).hexdigest(), telecharger=lambda u, n: urls.append(u) or raw,
                            executer=self.executer)
        self.assertEqual(urls, ['https://codeload.github.com/Mahender22/legal-mcp/tar.gz/' + REVISION])
        self.assertEqual(info['revision'], REVISION)
        self.assertEqual(LM.installation(self.d)['empreinte'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.commandes[0][:3], [sys.executable, '-m', 'venv'])
        self.assertIn('pip', self.commandes[1])
        dossier = Path(self.f.c['state_dir']) / LM.DOSSIER / REVISION
        self.assertTrue((dossier / 'src' / 'legal-mcp-x' / 'pyproject.toml').is_file())
        self.assertIn('révision aaaaaaaaaaaa', cx.settings_html(self.d, '/p', *ADMIN, {'famille': 'droit_americain'}))

    def test_L05_archive_dangereuse_ou_echec_garde_l_installation_precedente(self):
        self.installer()
        avant = LM.installation(self.d)
        sortante = archive({'../evasion.py': b'x'})
        with self.assertRaises(Stop) as ex:
            self.installer(raw=sortante)
        self.assertEqual(str(ex.exception), 'archive_chemin_refuse')
        with self.assertRaises(Stop) as ex:
            self.installer(executer=lambda cmd, cwd: 1)
        self.assertEqual(str(ex.exception), 'installation_echouee')
        self.assertEqual(LM.installation(self.d), avant)
        self.assertFalse(list((Path(self.f.c['state_dir']) / LM.DOSSIER).glob('prepa-*')))

    def test_L06_local_strict_aucune_installation(self):
        self.strict()
        appels = []
        with self.assertRaises(Stop) as ex:
            LM.installer(self.d, *ADMIN, REVISION, 'f' * 64, telecharger=lambda u, n: appels.append(u) or b'', executer=self.executer)
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(appels, [])


class Qualification(Base):
    def test_L07_test_lance_le_processus_et_qualifie_les_outils(self):
        self.installer()
        row = self.connecter({'api_key': FL.JETON_CL})
        fiche = US.qualification(self.d, US.P_LEGALMCP)
        self.assertEqual(fiche['capacites'], {'decisions.rechercher': 'qualifiee', 'decisions.lire': 'qualifiee'})
        self.assertEqual(len(fiche['liste']), 18)
        self.assertIn('get_court_filings', fiche['en_plus'])                         # PACER listé, jamais appelé
        self.assertEqual(json.loads(row['identity_json'])['version'], '0.1.0-fictif')
        depart = [x for x in self.lignes() if x['evenement'] == 'demarrage'][0]
        self.assertTrue(depart['jeton_cl'])                                          # jeton CourtListener du coffre transmis
        self.assertFalse(depart['clio'])                                             # aucun outil Clio activé : pas de jeton Clio
        self.assertFalse(depart['pacer'])
        self.assertFalse([x for x in self.lignes() if x['evenement'] == 'appel'])    # le test n'exécute aucun outil

    def test_L08_reponse_bruyante_lue_et_processus_muet_refuse(self):
        self.installer()
        self.mode = 'bavard'
        self.connecter()
        self.mode = 'muet'
        row = US._connexion(self.d, US.P_LEGALMCP)
        out = cx.test(self.d, *ADMIN, row['id'])
        self.assertEqual((out['ok'], out['erreur']), (False, 'legalmcp_injoignable'))
        self.assertIn('LegalMCP n’a pas répondu', US.message('legalmcp_injoignable'))


class Recherche(Base):
    def test_L09_dedoublonnage_avec_courtlistener_voie_par_defaut(self):
        cl = {'cluster_id': 501, 'caseName': 'Durand v. Martin', 'citation': ['1 U.S. 1'], 'absolute_url': '/opinion/501/durand-v-martin/'}
        autre = {'cluster_id': 42, 'caseName': 'Martin v. Zorval', 'citation': ['5 F.4th 6'], 'absolute_url': '/opinion/42/martin-v-zorval/'}
        par_cl = [US.decision_recherche(cl, 'rest'), US.decision_recherche(autre, 'rest')]
        par_lm = [LM.decision(r) for r in FL.DECISIONS]
        fusion = LM.dedoublonner(par_cl, par_lm)
        self.assertEqual([d['id'] for d in fusion], ['cluster:501', 'cluster:42', 'cluster:777'])   # 501 (cluster) et 900 (citation) retirés
        self.assertEqual(fusion[0]['fournisseur'], 'CourtListener')
        self.assertEqual(fusion[1]['aussi_par'], ['LegalMCP (CourtListener)'])
        self.assertEqual(fusion[2]['citation_statut'], 'a_verifier')
        self.assertEqual(LM.citation_normalisee('1  u.s. 1'), LM.citation_normalisee('1 US 1'))
        self.assertTrue(fusion[2]['url'].startswith('https://www.courtlistener.com/opinion/777/'))

    def test_L10_comparaison_courtlistener_puis_legalmcp_dedoublonnee(self):
        self.connecter_cl = cx.save(self.d, *ADMIN, {'provider': US.P_CL, 'portee': 'cabinet', 'api_key': FU.JETON_CL, 'cap_decisions_rechercher': True})
        self.assertTrue(cx.test(self.d, *ADMIN, self.connecter_cl['id'])['ok'])
        self.pret({'api_key': FL.JETON_CL})
        bilan = US.comparaison(self.d, 'Clause pénale de DURAND contre ZORVAL')
        self.assertEqual(bilan['statut'], 'consultee')
        self.assertEqual(bilan['legalmcp']['statut'], 'consultee')
        ids = [r['id'] for r in bilan['resultats']]
        self.assertEqual(len(ids), len(set(ids)))                                   # aucun doublon
        self.assertTrue(all(r['marque'] == 'Droit américain' for r in bilan['resultats']))
        appel = [x for x in self.lignes() if x['evenement'] == 'appel']
        self.assertEqual([a['outil'] for a in appel], ['search_case_law'])
        self.assertNotIn('DURAND', json.dumps(appel))                              # question anonymisée
        self.assertNotIn('ZORVAL', json.dumps(appel))
        journal = self.d.db.execute("SELECT etat FROM sources_us56117_appels WHERE provider=?", (US.P_LEGALMCP,)).fetchall()
        self.assertEqual([r['etat'] for r in journal], ['reussi'])
        html = US.resultat_comparaison_html(bilan)
        self.assertIn('Droit américain — comparaison', html)

    def test_L11_legalmcp_seul_et_reponse_inattendue(self):
        self.pret()
        bilan = US.comparaison(self.d, 'contract formation')
        self.assertEqual(bilan['statut'], 'consultee')
        self.assertIn('Trouvée par LegalMCP — à vérifier', US.resultat_comparaison_html(bilan))
        self.assertIn('par LegalMCP', US.resultat_comparaison_html(bilan))
        self.mode = 'invalide'
        bilan = US.comparaison(self.d, 'contract formation')
        self.assertEqual(bilan['legalmcp']['statut'], 'echec')
        self.assertEqual(bilan['legalmcp']['message'], US.MESSAGES['reponse_mcp_a_qualifier'])
        self.assertEqual(bilan['resultats'], [])

    def test_L12_lecture_d_une_decision(self):
        row = self.pret()
        out = cx.adapter(self.d, row).call('decisions.lire', {'id': 'cluster:501'})
        self.assertEqual((out['etat'], out['citation_statut']), ('lu', 'a_verifier'))
        self.assertEqual([a['arguments'] for a in self.lignes() if a['evenement'] == 'appel'], [{'cluster_id': 501}])


class Outils(Base):
    def test_L13_pacer_refuse_sans_aucun_appel_et_cout_estime(self):
        row = self.pret()
        for nom in LM.OUTILS_PACER:
            with self.assertRaises(Stop) as ex:
                LM.activer_outil(self.d, *ADMIN, nom, True)
            self.assertEqual(str(ex.exception), 'pacer_essai_encadre')
            with self.assertRaises(Stop):
                LM.exiger_outil(self.d, nom)
        self.assertEqual((LM.cout_pacer(7), LM.cout_pacer(200), LM.cout_pacer('x')), (0.7, 3.0, 0.0))
        with self.assertRaises(Stop) as ex:
            LM.exiger_outil(self.d, 'list_available_courts')
        self.assertEqual(str(ex.exception), 'outil_legalmcp_inconnu')
        with self.assertRaises(Stop):
            cx.adapter(self.d, row).call('pacer.rechercher', {})
        self.assertFalse([x for x in self.lignes() if x['evenement'] == 'appel'])

    def test_L14_clio_un_par_un_avec_jeton_du_cabinet(self):
        self.installer()
        with self.assertRaises(Stop) as ex:
            LM.activer_outil(self.d, *ADMIN, 'get_calendar', True)
        self.assertEqual(str(ex.exception), 'jeton_clio_requis')
        self.connecter({'clio_token': 'clio-jeton-fictif-0001'})
        with self.assertRaises(Stop) as ex:
            LM.exiger_outil(self.d, 'get_calendar')
        self.assertEqual(str(ex.exception), 'outil_clio_desactive')
        with self.assertRaises(Stop):
            LM.activer_outil(self.d, *AVOCAT, 'get_calendar', True)
        LM.activer_outil(self.d, *ADMIN, 'get_calendar', True)
        self.assertEqual(LM.exiger_outil(self.d, 'get_calendar'), 'get_calendar')
        self.assertFalse(LM.outil_actif(self.d, 'search_clients'))                  # un par un
        row = US._connexion(self.d, US.P_LEGALMCP)
        self.assertTrue(cx.test(self.d, *ADMIN, row['id'])['ok'])
        self.assertTrue([x for x in self.lignes() if x['evenement'] == 'demarrage'][-1]['clio'])   # jeton Clio transmis une fois un outil activé

    def test_L15_local_strict_aucun_processus_lance(self):
        row = self.pret()
        avant = len(self.lignes())
        self.strict()
        with self.assertRaises(Stop) as ex:
            cx.adapter(self.d, row).call('decisions.rechercher', {'query': 'contract'})
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(US.comparaison(self.d, 'contract')['statut'], 'bloquee')
        self.assertEqual(len(self.lignes()), avant)
        self.assertIn('Bloqué : mode local strict', cx.settings_html(self.d, '/p', *ADMIN, {'famille': 'droit_americain'}))

    def test_L16_routes_reservees_et_refus_lisibles(self):
        import io as _io
        auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf'}

        def api(route, data, acteur=ADMIN):
            raw = json.dumps(data).encode()
            env = {'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
                   'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': _io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
            out = US.api(env, self.d, auth, '/agent-courriel', US.PREFIXE + route, {}, 'POST')
            return out['status'], json.loads(out['body'])
        statut, corps = api('legalmcp/outil', {'outil': 'get_court_filings', 'on': 'oui'})
        self.assertEqual((statut, corps['error']), ('422 Unprocessable Entity', 'pacer_essai_encadre'))
        self.assertIn('essai réel encadré', corps['message'])
        statut, corps = api('legalmcp/installer', {'revision': REVISION, 'empreinte': 'f' * 64}, AVOCAT)
        self.assertEqual(corps['error'], 'role_insuffisant')
        statut, corps = api('legalmcp/installer', {'revision': 'abc', 'empreinte': 'f' * 64})
        self.assertEqual(corps['message'], LM.MESSAGES['revision_invalide'])


if __name__ == '__main__':
    unittest.main()

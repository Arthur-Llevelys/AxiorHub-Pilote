"""5.6.121 (lot PL) : premier lancement — premier écran, dossier fictif « en vrai », rien d'exigé pour commencer, poste trop faible, préparer
ce poste (``agent/premier56121.py``) ; secours externe annoncé (``secours564``) ; dossier local créé d'office au premier document
(``docrequest520``).

Aucun service réel : faux Ollama sur l'adresse de bouclage, résolution de nom et connexions refusées hors de 127.0.0.1 ; aucun
téléchargement ni installation (le travail d'installation est seulement mis en file) ; données fictives (DURAND, MARTIN, ZORVAL, KERVILAC,
DOS-001, example.test).
"""
import io
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch

import test_agent as fixtures
from faux_moteur56118 import FauxOllama
from faux_ollama56108 import FausseSonde
from agent import premier56121 as P
from agent import secours564
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

ORIGINE = 'https://cabinet.example.test'
ADMIN = ('admin@example.test', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo
_CONNECT = socket.socket.connect
LETTRE = ('Objet : proposition amiable de MARTIN Immobilier\n\nMonsieur,\n\nLa proposition de 40 000 € doit être comparée à la créance de '
          '48 600 € (pièce n° 1). Le procès-verbal de réception signé (pièce n° 2) répond aux conclusions adverses (pièce n° 4).\n\n'
          'Je vous propose un rendez-vous [À COMPLÉTER : date].\n\nMe Claire DURAND')


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise AssertionError('résolution de nom non simulée : %r' % (hote,))
    return _GETADDRINFO(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in LOCAUX:
        return _CONNECT(self, adresse, *a, **k)
    raise AssertionError('aucune connexion réseau réelle dans ces essais')


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale),
                 patch.object(P, 'PAUSE_ETAPE', 0)]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


class _Ollama(FauxOllama):
    def get(self, h):
        if h.path == '/api/tags':
            return h._json({'models': [{'name': m, 'size': 1} for m in self.modeles]})
        return super().get(h)


def _port_ferme():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def texte_docx(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read('word/document.xml').decode('utf-8')


def comptes(chemin):
    db = sqlite3.connect(str(chemin))
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'") if not r[0].startswith(('audit', 'sqlite_', 'policy_decisions5689', 'prestataires5689', 'journal_sceau56128'))]   # journaux de la politique des données (garde_modele) et sceaux du journal (5.6.128) : comme l'audit
        return {t: db.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] for t in tables}
    finally:
        db.close()


class Base(unittest.TestCase):
    ollama_actif = True
    matters = True

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.ollama = _Ollama(modeles=('qwen3:8b',), repondre=lambda corps: LETTRE)
        self.addCleanup(self.ollama.arreter)
        c = dict(self.f.c)
        url = self.ollama.url if self.ollama_actif else 'http://127.0.0.1:%d' % _port_ferme()
        c['ollama'] = {'url': url, 'model': 'qwen3:8b', 'context_mode': 'fixe', 'num_ctx': 32768}
        c['model_routing'] = {'fast_model': 'qwen3:8b', 'complex_model': 'qwen3:8b', 'control_model': 'qwen3:8b'}
        c['moteur56118_version'] = 'poste'
        if not self.matters:
            private_json(Path(c['matters_file']), [])
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        self.env = {'axiorhub.config_path': str(self.config)}
        P.TRAVAUX.clear()
        P._SONDE_IA.clear()
        self.addCleanup(P.TRAVAUX.clear)

    def appel(self, route, corps=None, args=None, who=ADMIN, poste=False):
        raw = json.dumps(corps if corps is not None else {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), **self.env}
        auth = {'origin': ORIGINE, 'csrf': 'jeton', **({'poste': True} if poste else {})}
        out = P.api(env, self.desk, auth, '/p', P.PREFIXE + route, args or {}, 'POST' if corps is not None else 'GET')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        self.out = out
        corps_rep = out['body']
        return out['status'], (json.loads(corps_rep) if 'json' in out['kind'] else corps_rep)

    def attendre(self, ident, who=ADMIN, delai=20):
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            statut, d = self.appel('suivre', args={'id': ident}, who=who)
            self.assertEqual(statut, '200 OK', d)
            if d['travail']['etat'] in ('termine', 'echec'):
                return d['travail']
            time.sleep(0.05)
        self.fail('travail fictif non terminé')


# ================================================================================================ droits
class Droits(unittest.TestCase):
    def test_lecture_et_travail_pour_les_trois_roles_reglages_pour_l_administrateur(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            for route in P.ROUTES_GET:
                self.assertTrue(P.allowed(role, 'GET', P.PREFIXE + route), (role, route))
            for route in ('travail', 'corriger', 'valider', 'ouvrir_word', 'vu'):
                self.assertTrue(P.allowed(role, 'POST', P.PREFIXE + route), (role, route))
            for route in P.ROUTES_ADMIN:
                self.assertEqual(P.allowed(role, 'POST', P.PREFIXE + route), role == 'administrateur', (role, route))
        self.assertFalse(P.allowed('client', 'GET', P.PREFIXE + 'etat'))
        self.assertFalse(P.allowed('administrateur', 'GET', P.PREFIXE + 'travail'))
        self.assertFalse(P.allowed('administrateur', 'POST', P.PREFIXE + 'inconnue'))


# ================================================================================================ PL2 : premier écran
class PremierEcran(Base):
    matters = False

    def test_cabinet_neuf_redirige_l_accueil_vers_le_premier_ecran_puis_plus_apres_un_choix(self):
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers']}
        self.assertTrue(P.a_montrer(self.desk.c))
        self.assertEqual(P.redirection(self.desk.c, '/p', '/', {}), '/p/premiers-pas')
        self.assertIsNone(P.redirection(self.desk.c, '/p', '/aujourdhui', {}))
        self.assertIsNone(P.redirection(self.desk.c, '/p', '/', {'view': 'todo'}))
        statut, d = self.appel('vu', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertIsNone(P.redirection(self.desk.c, '/p', '/', {}))

    def test_cabinet_configure_n_est_jamais_redirige(self):
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers'], 'url': 'https://cloud.example.test'}
        self.assertIsNone(P.redirection(self.desk.c, '/p', '/', {}))
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.f.base)}
        self.assertIsNone(P.redirection(self.desk.c, '/p', '/', {}))

    def test_trois_cartes_un_champ_et_aucun_vocabulaire_technique(self):
        html = P.page_html(self.desk, '/p', *ADMIN)
        for attendu in ('Confiez un travail', 'Essayer sur un dossier fictif', 'Ouvrir un dossier', 'Configurer', 'Et pour votre cabinet ?',
                        'data-pl121-carte="fictif"', 'data-pl121-carte="dossier"', 'data-pl121-carte="configurer"', '/p/guide-installation'):
            self.assertIn(attendu, html)
        self.assertEqual(html.count('class="pl121-carte"'), 3)
        visible = html.lower()
        for mot in ('ollama', 'unsloth', 'mcp', 'clé api', 'llama', 'gguf', 'modèle d’ia', 'outil'):
            self.assertNotIn(mot, visible, mot)
        for _c, titre, _a, lien in P.REGLAGES:
            self.assertIn('/p' + lien.replace('&', '&amp;'), html)
        avocat = P.page_html(self.desk, '/p', *AVOCAT)
        self.assertIn('/p/parametres', avocat)
        self.assertNotIn('data-pl121-dossier', avocat)   # créer le dossier de travail : administrateur

    def test_etat_sans_ia_et_sans_stockage(self):
        statut, d = self.appel('etat', args={})
        self.assertEqual(statut, '200 OK', d)
        self.assertTrue(d['ia']['prete'])                # faux Ollama de bouclage
        self.assertEqual(d['ia']['source'], 'locale')
        statut, d = self.appel('etat', who=AVOCAT)
        self.assertNotIn('machine', d)


# ================================================================================================ PL3 : dossier fictif « en vrai »
class DossierFictifReel(Base):
    def test_vrai_document_redige_par_l_ia_locale_espace_separe(self):
        avant = comptes(Path(self.desk.c['state_dir']) / 'desk.sqlite3')
        statut, d = self.appel('travail', {'consigne': 'Ton rassurant.'})
        self.assertEqual(statut, '200 OK', d)
        self.assertTrue(d['ia']['prete'])
        t = self.attendre(d['id'])
        self.assertEqual(t['etat'], 'termine', t)
        self.assertEqual(t['mode'], 'reel')
        self.assertIn('Rédigé par votre IA, sur ce poste', t['origine'])
        self.assertEqual([x['etat'] for x in t['etapes']], ['fait'] * 5)
        self.assertIn('pièces citées : n° 1, 2, 4', t['etapes'][4]['detail'])
        self.assertEqual(t['a_completer'], 1)
        self.assertEqual(len(t['pieces']), 4)
        self.assertLess(t['duree_s'], 600)               # § 10.0 : bien moins de dix minutes au banc
        envoye = self.ollama.requetes_chat()[-1]
        texte_envoye = json.dumps(envoye['messages'], ensure_ascii=False)
        for attendu in ('40 000 €', 'Procès-verbal de réception', 'Conclusions en défense', 'DOS-001', 'Ton rassurant.'):
            self.assertIn(attendu, texte_envoye)
        self.assertIs(envoye['stream'], False)
        statut, raw = self.appel('document', args={'id': d['id']})
        self.assertEqual(statut, '200 OK')
        self.assertIn(('Content-Disposition', 'attachment; filename="%s"' % P.DOCX), self.out['headers'])
        xml = texte_docx(raw)
        self.assertIn('40 000 €', xml)
        self.assertIn('dossier fictif DOS-001', xml)
        self.assertIn('à relire avant tout usage', xml)
        rac = Path(self.desk.c['state_dir']) / 'premier56121' / d['id']
        self.assertTrue((rac / P.DOCX).is_file())
        self.assertEqual(comptes(Path(self.desk.c['state_dir']) / 'desk.sqlite3'), avant)   # base du cabinet : audit seulement
        actions = [r[0] for r in self.desk.db.execute("SELECT action FROM audit WHERE action LIKE 'premier56121%'")]
        self.assertEqual(actions, ['premier56121_travail_fictif'])

    def test_corriger_valider_et_ouvrir_dans_word_sur_le_poste(self):
        statut, d = self.appel('travail', {})
        self.attendre(d['id'])
        statut, r = self.appel('corriger', {'id': d['id'], 'texte': 'Monsieur,\n\nTexte corrigé par Me DURAND.'})
        self.assertEqual(statut, '200 OK', r)
        self.assertTrue(r['travail']['corrige'])
        statut, raw = self.appel('document', args={'id': d['id']})
        self.assertIn('Texte corrigé par Me DURAND.', texte_docx(raw))
        self.assertEqual(self.appel('corriger', {'id': d['id'], 'texte': '  '})[1]['error'], 'texte_vide')
        statut, r = self.appel('valider', {'id': d['id']})
        self.assertTrue(r['travail']['valide'])
        self.assertIn('rien n’a été envoyé', r['message'])
        statut, r = self.appel('ouvrir_word', {'id': d['id']})
        self.assertEqual(r['error'], 'ouverture_poste_seulement')
        with patch.object(P, 'ouvrir_fichier') as ouvrir:
            statut, r = self.appel('ouvrir_word', {'id': d['id']}, poste=True)
        self.assertEqual(statut, '200 OK', r)
        self.assertEqual(Path(ouvrir.call_args[0][0]).name, P.DOCX)

    def test_travail_d_une_autre_personne_introuvable(self):
        statut, d = self.appel('travail', {})
        self.attendre(d['id'])
        statut, r = self.appel('suivre', args={'id': d['id']}, who=AVOCAT)
        self.assertEqual((statut, r['error']), ('404 Not Found', 'travail_introuvable'))
        statut, r = self.appel('document', args={'id': d['id']}, who=AVOCAT)
        self.assertEqual(statut, '404 Not Found')

    def test_point_d_appel_de_la_prise_en_charge(self):
        recu = []

        def prendre(desk, acteur, intention, cible):
            recu.append((acteur, intention, cible['type'], cible['courriel']['objet']))
            return {'texte': 'Monsieur,\n\nBrouillon de la prise en charge commune pour M. DURAND (pièce n° 2).'}
        P.brancher_prise_en_charge(prendre)
        self.addCleanup(P.brancher_prise_en_charge, None)
        statut, d = self.appel('travail', {})
        t = self.attendre(d['id'])
        self.assertEqual(t['mode'], 'reel')
        self.assertIn('prise en charge commune', t['texte'])
        self.assertEqual(recu[0][1:3], ('reponse', 'courriel_fictif'))
        self.assertEqual(self.ollama.requetes_chat(), [])


class DossierFictifSimule(Base):
    ollama_actif = False

    def test_ia_pas_prete_exemple_presente_comme_tel(self):
        statut, d = self.appel('travail', {})
        self.assertFalse(d['ia']['prete'])
        t = self.attendre(d['id'])
        self.assertEqual((t['etat'], t['mode']), ('termine', 'simule'))
        self.assertEqual(t['origine'], 'Exemple préparé à l’avance : aucune IA n’a rédigé ce texte')
        self.assertIn('40 000 €', t['texte'])
        statut, raw = self.appel('document', args={'id': d['id']})
        self.assertIn('aucune IA n’a rédigé ce texte', texte_docx(raw))
        self.assertEqual(self.ollama.requetes_chat(), [])

    def test_aucune_bascule_silencieuse_vers_un_fournisseur_externe(self):
        """Un fournisseur prêt mais non choisi au premier écran n'est jamais utilisé."""
        with patch('agent.redaction56121.fournisseurs_externes', return_value=[('mistral', 'mistral · fictif')]), \
                patch.object(P, '_rediger_externe') as externe:
            statut, d = self.appel('travail', {})
            t = self.attendre(d['id'])
        self.assertEqual(t['mode'], 'simule')
        externe.assert_not_called()


# ================================================================================================ PL4 : poste trop faible
class PosteTropFaible(Base):
    ollama_actif = False

    def setUp(self):
        super().setUp()
        r = patch.object(P, 'SONDE', FausseSonde(plateforme='windows', ram=4.0, coeurs=2, disque=40.0))
        r.start()
        self.addCleanup(r.stop)

    def test_message_clair_et_deux_choix_explicites(self):
        statut, d = self.appel('etat')
        self.assertEqual(statut, '200 OK', d)
        self.assertTrue(d['machine']['trop_faible'])
        self.assertEqual(d['machine']['mode'], 'trop_faible')
        self.assertIsNone(d['machine']['installation'])
        self.assertFalse(d['ia']['prete'])

    def test_choix_du_fournisseur_exige_le_consentement_et_un_fournisseur_pret(self):
        statut, r = self.appel('choix', {'mode': 'fournisseur', 'fournisseur': 'mistral', 'consentement': '1'})
        self.assertEqual(r['error'], 'fournisseur_non_pret')
        with patch('agent.redaction56121.fournisseurs_externes', return_value=[('mistral', 'mistral · fictif')]):
            statut, r = self.appel('choix', {'mode': 'fournisseur', 'fournisseur': 'mistral'})
            self.assertEqual(r['error'], 'consentement_requis')
            statut, r = self.appel('choix', {'mode': 'fournisseur', 'fournisseur': 'mistral', 'consentement': '1'}, who=AVOCAT)
            self.assertEqual(statut, '403 Forbidden')
            statut, r = self.appel('choix', {'mode': 'fournisseur', 'fournisseur': 'mistral', 'consentement': '1'})
            self.assertEqual(statut, '200 OK', r)
            ia = P.ia_prete(self.desk)
            self.assertEqual((ia['prete'], ia['source']), (True, 'externe'))
            with patch('agent.data_policy5689.exiger') as exiger, patch('agent.redaction56121.config_externe', return_value={'provider_type': 'mistral'}), \
                    patch('agent.model.Model.__init__', return_value=None), patch('agent.model.Model.complete', return_value=LETTRE):
                statut, d = self.appel('travail', {})
                t = self.attendre(d['id'])
            self.assertEqual(t['mode'], 'reel')
            self.assertIn('fournisseur que vous avez choisi (mistral)', t['origine'])
            self.assertEqual(exiger.call_args[0][1:3], ('llm', 'mistral'))
            statut, r = self.appel('choix', {'mode': 'aucun'})
            self.assertFalse(P.ia_prete(self.desk)['prete'])
        actions = [r[0] for r in self.desk.db.execute("SELECT action FROM audit WHERE action='premier56121_choix'")]
        self.assertEqual(len(actions), 2)


class Secours(Base):
    def test_desactive_par_defaut(self):
        self.assertFalse(secours564.settings({})['enabled'])
        self.assertFalse(secours564.settings({'secours_routing': {}})['enabled'])
        base = {'provider_type': 'ollama', 'model': 'qwen3:8b'}
        self.assertNotIn('secours', secours564.attach(dict(base), {'ai_providers': {}}, 'assistant'))

    def test_chaque_bascule_est_annoncee_dans_le_travail_concerne(self):
        job = self.desk.enqueue('docrequest520', {'request': 'demande-fictive'})
        self.desk.db.commit()
        cand = {'provider_type': 'mistral', 'provider_id': 'mistral', 'model': 'mistral-fictif'}
        secours564.annonces()   # vide les annonces qu'un test précédent a laissées dans ce fil
        secours564.begin(job, '2026-01-01T00:00:00+00:00')
        try:
            texte = secours564.annoncer(self.desk.c['state_dir'], cand, 'generation_ia_delai_depasse')
        finally:
            secours564.end()
        self.assertIn('Bascule vers un fournisseur externe : Mistral AI', texte)
        self.assertIn('pseudonymisés', texte)
        ligne = self.desk.db.execute("SELECT kind,message FROM live_events_v430 WHERE job_id=? AND kind='secours'", (job,)).fetchone()
        self.assertEqual(tuple(ligne), ('secours', texte))
        self.assertEqual(self.desk.db.execute('SELECT progress FROM jobs WHERE id=?', (job,)).fetchone()[0], texte)
        self.assertEqual(secours564.annonces(), [texte])
        self.assertEqual(secours564.annonces(), [])

    def test_model_annonce_avant_d_appeler_le_fournisseur(self):
        from agent.model import Model
        ordre = []
        cand = {'provider_type': 'mistral', 'provider_id': 'mistral', 'model': 'mistral-fictif'}
        m = Model.__new__(Model)
        m.cfg = {'state_dir': self.desk.c['state_dir'], 'model': 'qwen3:8b', 'secours': {'delay': 60, 'candidates': [cand]}}

        def appel(cfg, method, *args):
            if cfg is cand:
                ordre.append('fournisseur')
                return 'texte du fournisseur'
            raise Stop('generation_ia_delai_depasse')
        with patch.object(secours564, 'annoncer', side_effect=lambda *a: ordre.append('annonce')), \
                patch('agent.data_policy5689.repli_bloque', return_value=False), patch.object(Model, '_call_child', side_effect=appel, autospec=False):
            m._call_child = appel
            self.assertEqual(m._secours('complete', [], 0, 10, None), 'texte du fournisseur')
        self.assertEqual(ordre, ['annonce', 'fournisseur'])


# ================================================================================================ PL1 : préparer ce poste
class PreparerPoste(Base):
    ollama_actif = False

    def setUp(self):
        super().setUp()
        for r in (patch.object(P, 'SONDE', FausseSonde(plateforme='windows', ram=16.0, coeurs=8, disque=200.0)),
                  patch('agent.installation_moteur56118._espace_libre', return_value=200_000_000_000),
                  patch('agent.installation_moteur56118.plateforme', return_value='windows-x64'),
                  patch('agent.moteur56118._memoire_machine', return_value=('legere', 16.0, {}))):
            r.start()
            self.addCleanup(r.stop)

    def test_mesure_mode_recommande_et_recapitulatif(self):
        statut, d = self.appel('etat')
        m = d['machine']
        self.assertFalse(m['trop_faible'])
        self.assertEqual(m['mode_libelle'], 'IA locale légère')
        inst = m['installation']
        self.assertTrue(inst['peut'], inst)
        self.assertTrue(inst['taille'].endswith('Go'))
        self.assertTrue(any('100 Mbit/s' in x for x in inst['durees']))

    def test_installer_en_un_clic_met_en_file_sans_rien_telecharger(self):
        statut, r = self.appel('installer', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        with patch('urllib.request.urlopen', side_effect=AssertionError('aucun téléchargement dans les essais')):
            statut, r = self.appel('installer', {})
        self.assertEqual(statut, '200 OK', r)
        jobs = [tuple(x) for x in self.desk.db.execute("SELECT kind,status FROM jobs WHERE kind='moteur_local56118'")]
        self.assertEqual(jobs, [('moteur_local56118', 'pending')])
        statut, d = self.appel('etat')
        self.assertEqual(d['installation_suivi']['etat'], 'en_file')
        statut, r = self.appel('installer', {})
        self.assertEqual(r['error'], 'moteur_installation_en_cours')
        self.assertTrue(r['message'])

    def test_resultat_de_l_essai_dit_en_clair(self):
        from agent import installation_moteur56118 as I
        self.desk.setting(I.CLE_TRAVAIL, {'etat': 'termine', 'etape': 'termine', 'total': 1, 'fait': 1})
        with patch('agent.moteur56118.fournisseur', return_value={'essai': {'fonctions': {'conversation': True}, 'duree_conversation_ms': 2400}}):
            s = P.suivi_installation(self.desk)
        self.assertEqual(s['essai'], 'Essai réussi : votre IA a répondu en 2,4 secondes. Elle rédigera vos brouillons sur ce poste.')


# ================================================================================================ PL5 : rien d'exigé pour commencer
class DossierLocal(Base):
    matters = False

    def test_cree_d_office_quand_aucun_stockage_puis_ne_touche_plus_a_rien(self):
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers']}
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        cfg['nextcloud'] = {'roots': ['/Dossiers']}
        private_json(self.config, cfg)
        statut, r = self.appel('dossier_local', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, r = self.appel('dossier_local', {})
        self.assertEqual(statut, '200 OK', r)
        self.assertTrue(r['cree'])
        self.assertEqual(r['suite'], '/p/dossiers')
        chemin = Path(r['chemin'])
        self.assertTrue((chemin / 'Dossiers').is_dir())
        self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['nextcloud']['local_path'], str(chemin))
        self.assertTrue(P.stockage_configure(self.desk.c))
        statut, r = self.appel('dossier_local', {})
        self.assertFalse(r['cree'])
        self.assertTrue(P.deja_vu(self.desk.c))

    def test_poste_dans_les_documents_de_la_personne(self):
        with tempfile.TemporaryDirectory() as home, patch.dict('os.environ', {'AXIORHUB_POSTE_HOME': home}):
            (Path(home) / 'Documents').mkdir()
            self.assertEqual(P.dossier_par_defaut(self.desk.c, poste=True), Path(home).absolute() / 'Documents' / 'AxiorHub - Dossiers')

    def test_premier_document_cabinet_configure_inchange(self):
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers'], 'url': 'https://cloud.example.test'}
        avant = self.config.read_text(encoding='utf-8')
        self.assertIsNone(P.stockage_premier_usage(self.desk))
        self.assertEqual(self.config.read_text(encoding='utf-8'), avant)

    def test_premier_document_sans_stockage_dossier_cree_par_la_configuration_retrouvee(self):
        self.desk.c['nextcloud'] = {'roots': ['/Dossiers']}
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        cfg['nextcloud'] = {'roots': ['/Dossiers']}
        private_json(self.config, cfg)
        self.assertEqual(P.trouver_config(self.desk.c), self.config)
        r = P.stockage_premier_usage(self.desk)
        self.assertTrue(r['cree'])
        self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['nextcloud']['local_path'], r['chemin'])
        from agent.dav import DAV
        self.assertEqual(DAV(self.desk.c['nextcloud']).list_folder('/Dossiers'), [])


if __name__ == '__main__':
    unittest.main()

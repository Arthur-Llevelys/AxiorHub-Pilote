"""5.6.118 (lot J2, évolution E10) : « Essayer avec un dossier fictif » dans le guide de démarrage (``agent/essai56118.py``).

Espace de données séparé (base ``essai.sqlite3`` distincte, base du cabinet inchangée), client et dossier fictifs, services simulés ;
cinq étapes (connexion, document, PDF produit et rouvert, projet de courriel avec sa pièce jointe, récupération après fermeture), chacune
Réussi / À configurer / Échec avec un bouton utile et une preuve à ouvrir ; vraie connexion vérifiée à part sans rien envoyer ; accessible IA
en pause ; prérequis détectés et expliqués ; « Quitter l'essai » ; espace jamais supprimé automatiquement, retiré par l'administrateur.
Aucun réseau hors bouclage, aucun modèle, données fictives (DURAND, ZORVAL, DOS-001, example.test).
"""
from email import policy
from email.parser import BytesParser
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

import test_agent as fixtures
from faux_moteur56118 import FauxOllama
from agent import demo56107, essai56118 as T
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
ORIGINE = 'https://cabinet.example.test'
ADMIN = ('admin@example.test', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')
PDF_FICTIF = demo56107.pdf('Essai', ['Courrier fictif DURAND', 'Reference de controle : %s' % T.MARQUE])


class _OllamaTags(FauxOllama):
    def get(self, h):
        if h.path == '/api/tags':
            return h._json({'models': [{'name': m, 'size': 1} for m in self.modeles]})
        return super().get(h)


def comptes(chemin):
    """{table: nombre de lignes} de la base réelle du cabinet, hors journal d'audit (seule trace admise de l'essai) et ses sceaux (5.6.128, P6)."""
    db = sqlite3.connect(str(chemin))
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'") if not r[0].startswith(('audit', 'sqlite_', 'journal_sceau'))]
        return {t: db.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] for t in tables}
    finally:
        db.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.ollama = _OllamaTags()
        self.addCleanup(self.ollama.arreter)
        c = dict(self.f.c)
        c['ollama'] = {'url': self.ollama.url, 'model': 'qwen3:8b', 'context_mode': 'fixe', 'num_ctx': 32768}
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        self.env = {'axiorhub.config_path': str(self.config)}
        self.rac = Path(self.desk.c['state_dir']) / 'essai56118'
        self.rustines = [patch.object(T, 'convertir_pdf', return_value=PDF_FICTIF), patch.object(T, '_libreoffice', return_value=True)]
        for r in self.rustines:
            r.start()
            self.addCleanup(r.stop)

    def appel(self, route, corps=None, args=None, who=ADMIN):
        raw = json.dumps(corps if corps is not None else {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), **self.env}
        out = T.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', T.PREFIXE + route, args or {}, 'POST' if corps is not None else 'GET')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        corps_rep = out['body']
        self.out = out
        return out['status'], (json.loads(corps_rep) if 'json' in out['kind'] and isinstance(corps_rep, str) else corps_rep)


class Etapes(Base):
    def test_cinq_etapes_reussies_avec_preuves(self):
        statut, d = self.appel('lancer', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual({k: v['etat'] for k, v in d['etapes'].items()}, dict.fromkeys(dict(T.ETAPES), 'reussi'), d['etapes'])
        for nom, _lib in T.ETAPES:
            statut, raw = self.appel('preuve', args={'etape': nom})
            out = self.out
            self.assertEqual(statut, '200 OK', nom)
            raw = raw if isinstance(raw, bytes) else raw.encode('utf-8')
            self.assertEqual(hashlib.sha256(raw).hexdigest(), d['etapes'][nom]['sha256'])
            self.assertIn(('X-Content-Type-Options', 'nosniff'), out['headers'])
        preuve1 = json.loads((self.rac / 'preuves' / '1-connexion.json').read_text(encoding='utf-8'))
        self.assertTrue(preuve1['adresse'].startswith('http://127.0.0.1:'))
        self.assertIs(preuve1['envoye_hors_du_poste'], False)
        msg = BytesParser(policy=policy.default).parsebytes((self.rac / 'documents' / T.EML).read_bytes())
        self.assertEqual(msg['X-Unsent'], '1')
        self.assertEqual(msg['To'], 'durand@example.test')
        pj = list(msg.iter_attachments())
        self.assertEqual((len(pj), pj[0].get_filename(), pj[0].get_content()), (1, T.PDF, PDF_FICTIF))

    def test_espace_separe_base_reelle_inchangee(self):
        avant = comptes(Path(self.desk.c['state_dir']) / 'desk.sqlite3')
        self.appel('lancer', {})
        self.appel('etape', {'etape': 'recuperation'})
        self.appel('verifier_connexion', {})
        self.appel('quitter', {})
        apres = comptes(Path(self.desk.c['state_dir']) / 'desk.sqlite3')
        self.assertEqual(avant, apres)
        self.assertFalse([t for t in apres if t.startswith('essai56118')])
        self.assertTrue((self.rac / 'essai.sqlite3').is_file())
        db = sqlite3.connect(str(self.rac / 'essai.sqlite3'))
        try:
            self.assertEqual(db.execute('SELECT nom FROM essai56118_clients').fetchone()[0], 'M. DURAND')
            self.assertEqual(db.execute('SELECT id FROM essai56118_dossiers').fetchone()[0], 'DOS-001')
        finally:
            db.close()
        actions = [r[0] for r in self.desk.db.execute("SELECT action FROM audit WHERE action LIKE 'essai56118%' ORDER BY id")]
        self.assertEqual(actions, ['essai56118_lance', 'essai56118_quitte'])

    def test_libreoffice_absent_a_configurer_avec_bouton_utile(self):
        with patch.object(T, '_libreoffice', return_value=False):
            statut, d = self.appel('lancer', {})
        self.assertEqual(d['etapes']['pdf']['etat'], 'a_configurer')
        self.assertEqual(d['etapes']['pdf']['action'], 'libreoffice')
        self.assertEqual(d['etapes']['courriel']['piece'], T.DOCX)                 # le projet joint alors le document Word
        html = T.ecran_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-e118-etape="pdf" data-e118-etat="a_configurer"', html)
        self.assertIn('/p/parametres?rubrique=documents', html)
        statut, d2 = self.appel('preuve', args={'etape': 'pdf'})
        self.assertEqual(statut, '404 Not Found')

    def test_echec_dit_et_refaire(self):
        with patch.object(T, 'convertir_pdf', return_value=None):
            statut, d = self.appel('etape', {'etape': 'pdf'})
        self.assertEqual(d['resultat']['etat'], 'echec')
        statut, d = self.appel('etape', {'etape': 'pdf'})
        self.assertEqual(d['resultat']['etat'], 'reussi')
        statut, d = self.appel('etape', {'etape': 'inconnue'})
        self.assertEqual(d['error'], 'essai_etape_inconnue')

    def test_recuperation_apres_vraie_fermeture(self):
        statut, d = self.appel('etape', {'etape': 'recuperation'})
        self.assertEqual(d['resultat']['etat'], 'reussi')
        self.assertFalse(d['resultat']['apres_redemarrage'])
        self.assertIn('Vérifier après fermeture', T.ecran_html(self.desk, '/p', 'administrateur'))
        with patch.object(T, 'DEMARRAGE', T.DEMARRAGE + 3600):                     # nouveau processus : le logiciel a été fermé puis rouvert
            statut, d = self.appel('etape', {'etape': 'recuperation'})
        self.assertTrue(d['resultat']['apres_redemarrage'])
        self.assertIn('après une vraie fermeture', (self.rac / 'preuves' / '5-recuperation.txt').read_text(encoding='utf-8'))

    def test_accessible_ia_en_pause_aucun_modele(self):
        self.desk.setting('missions567:pause', True)
        statut, d = self.appel('lancer', {})
        self.assertEqual(statut, '200 OK')
        self.assertEqual(sum(1 for v in d['etapes'].values() if v['etat'] == 'reussi'), 5)
        self.assertIn('L’IA est en pause : l’essai reste disponible', T.ecran_html(self.desk, '/p', 'administrateur'))
        self.assertEqual(self.ollama.journal, [])                                   # aucun modèle appelé

    def test_vraie_connexion_separee_rien_envoye(self):
        secret = self.f.base / 'cle-fictive'
        secret.write_text('cle-fictive-0123456789', encoding='utf-8')
        registre = {'ollama': {'type': 'ollama', 'enabled': True}, 'mistral': {'type': 'mistral', 'enabled': True, 'secret_file': str(secret)}}
        with patch('agent.ai_gateway.provider_registry', return_value=registre):
            statut, d = self.appel('verifier_connexion', {})
        etats = {x['cle']: x['etat'] for x in d['resultats']}
        self.assertEqual(etats, {'ollama': 'reussi', 'mistral': 'configuree'})
        self.assertEqual([(m, p) for m, p, _c, _a in self.ollama.journal], [('GET', '/api/tags')])
        self.assertIn('Rien n’a été envoyé', d['message'])
        self.assertNotIn('etapes', T.lire_etat(self.rac))                          # séparée de l'essai : aucune étape lancée
        sans = dict(self.desk.c)
        sans['ollama'] = {}
        with patch.object(self.desk, 'c', sans), patch('agent.ai_gateway.provider_registry', return_value={}):
            d = T.verifier_connexion(self.desk, 'admin', 'administrateur')
        self.assertEqual(d['resultats'][0]['etat'], 'a_configurer')

    def test_quitter_garde_l_espace_retirer_sur_clic(self):
        self.appel('lancer', {})
        statut, d = self.appel('quitter', {})
        self.assertEqual((d['goto'], T.lire_etat(self.rac)['actif']), ('?', False))
        self.assertTrue((self.rac / 'documents' / T.DOCX).is_file())                # jamais supprimé automatiquement
        statut, d = self.appel('retirer', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        self.assertTrue(self.rac.is_dir())
        statut, d = self.appel('retirer', {})
        self.assertEqual(statut, '200 OK')
        self.assertFalse(self.rac.exists())
        statut, d = self.appel('retirer', {})
        self.assertEqual(d['error'], 'essai_absent')
        source = (ROOT / 'agent' / 'essai56118.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('rmtree('), 1)                               # un seul retrait : celui du clic de l'administrateur

    def test_garde_de_l_espace(self):
        with self.assertRaises(Stop):
            T._garde(Path(self.desk.c['state_dir']), self.desk)
        with self.assertRaises(Stop):
            T._garde(Path(self.desk.c['state_dir']) / 'autre', self.desk)

    def test_prerequis_detectes_et_expliques(self):
        p = {x['cle']: x for x in T.prerequis(self.desk)}
        self.assertEqual(set(p), {'docker', 'openwebui', 'editeurs', 'ia_locale', 'libreoffice', 'pandoc'})
        self.assertTrue(all(x['explication'] and x['etat'] in T.ETATS_PREREQUIS for x in p.values()))
        self.assertEqual(p['ia_locale']['etat'], 'a_verifier')
        self.assertEqual(p['libreoffice']['etat'], 'detecte')

    def test_routes_administrateur(self):
        statut, d = self.appel('etat', who=AVOCAT)
        self.assertEqual(statut, '404 Not Found')
        statut, d = self.appel('lancer', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        from agent import standalone_auth
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56118/essai/lancer'))
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56118/essai/lancer'))


class Guide(Base):
    def shell(self, titre, body, prefix, csrf, actif, head=''):
        return body

    def test_carte_dans_le_guide_et_ecran_de_l_essai(self):
        from agent import guide5631
        env = {'HTTP_X_AXIORHUB_USER': ADMIN[0], 'HTTP_X_AXIORHUB_ROLE': ADMIN[1], **self.env}
        accueil = guide5631.page(self.desk, {'csrf': 'jeton'}, '/p', env, {}, self.shell)
        self.assertIn('Essayer avec un dossier fictif', accueil)
        self.assertIn('/p/guide-installation?essai=1', accueil)
        ecran = guide5631.page(self.desk, {'csrf': 'jeton'}, '/p', env, {'essai': '1'}, self.shell)
        for morceau in ('Mode essai', 'Lancer l’essai', 'Connexion disponible', 'Ouverture d’un document', 'PDF produit et rouvert',
                        'Projet de courriel avec sa pièce jointe', 'Récupération après fermeture', 'Vérifier ma vraie connexion',
                        'Prérequis détectés', 'Quitter l’essai', 'Pas encore lancé'):
            self.assertIn(morceau, ecran)
        self.assertNotIn('Retirer l’espace d’essai', ecran)                         # aucun espace encore
        self.appel('lancer', {})
        ecran = guide5631.page(self.desk, {'csrf': 'jeton'}, '/p', env, {'essai': '1'}, self.shell)
        self.assertEqual(ecran.count('Ouvrir la preuve'), 5)
        self.assertIn('Retirer l’espace d’essai', ecran)
        self.assertIn('data-confirm=', ecran)

    def test_ecran_traduit(self):
        from agent import ecrans5632 as E
        import test_v56107_langues as L
        html = T.carte_html('/p') + T.ecran_html(self.desk, '/p', 'administrateur')
        self.appel('lancer', {})
        with patch.object(T, '_libreoffice', return_value=False):
            self.appel('etape', {'etape': 'pdf'})
        with patch.object(T, 'convertir_pdf', return_value=None):
            r = T.refaire(self.desk, 'admin', 'administrateur', 'courriel')
        self.appel('verifier_connexion', {})
        self.desk.setting('missions567:pause', True)
        html += T.ecran_html(self.desk, '/p', 'administrateur')
        etats = [T._resultat('echec', 'Étape interrompue : %s.' % 'operation_annulee'), T.etape_connexion(self.rac)]
        html += ''.join(T._etape_html('/p', 1, 'connexion', 'Connexion disponible', x) for x in etats)
        for lang in ('en', 'de', 'es'):
            self.assertEqual(L.reste_francais(L.visibles(E.translate_html(html, lang))), [], lang)
        textes = [T.message(c) for c in T.MESSAGES] + [r['message'], T.quitter(self.desk, 'a', 'administrateur')['message'],
                                                       T.lancer(self.desk, 'a', 'administrateur')['message']]
        for t in textes:
            for lang in ('en', 'de', 'es'):
                self.assertIsNotNone(E.phrase(t, E.dictionary(lang)), (t, lang))


class Integration(unittest.TestCase):
    def test_routes_export_et_paquet(self):
        from agent import export5688 as X, shell501
        for t in ('essai56118_clients', 'essai56118_dossiers', 'essai56118_brouillons'):
            self.assertTrue(X.motif_exclusion(t), t)
        self.assertIn('m56118/essai/', (ROOT / 'agent' / 'web440.py').read_text(encoding='utf-8'))
        self.assertIn('m56118/essai/', (ROOT / 'agent' / 'standalone_auth.py').read_text(encoding='utf-8'))
        self.assertIn('essai56118', (ROOT / 'agent' / 'guide5631.py').read_text(encoding='utf-8'))
        self.assertIn('v56118-qualification.css', shell501.BUNDLE)
        self.assertFalse(hasattr(T, 'ensure_schema'))                               # aucune table créée dans la base du cabinet


if __name__ == '__main__':
    unittest.main()

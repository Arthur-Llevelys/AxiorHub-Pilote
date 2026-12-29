"""5.6.121 (lot RR) : « Réponse rapide » dans le panneau de l'assistant.

Faux modèle local en flux sur l'adresse de bouclage (``faux_flux56121``), application réelle (WSGI). Toute résolution de nom hors de
127.0.0.1 / localhost / ::1 est refusée et relevée : aucun réseau réel. Données fictives (DURAND, MARTIN, DOS-001, example.test).
Le geste « Approfondir » et la rangée à 390 px sont vérifiés dans un vrai navigateur (parcours P121z).
"""
import json
import re
import socket
import time
import unittest
from unittest.mock import patch

from faux_flux56121 import FauxFlux
import test_v440_web as tw
from agent import redaction56121 as RD
from agent import reponse_rapide56121 as RR
from agent import ui_helpers
from agent.common import Stop, private_json
from agent.desk import Desk

LOCAUX = ('127.0.0.1', 'localhost', '::1')
ADMIN = ('cabinet', 'administrateur')
QUESTION = 'Quel est le délai d’appel d’un jugement civil (question fictive DURAND) ?'


class Base(unittest.TestCase):
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        self.resolus = []
        vrai = socket.getaddrinfo

        def garde(host, *a, **k):
            self.resolus.append(host)
            if str(host) not in LOCAUX:
                raise OSError('résolution refusée pendant les essais : %s' % host)
            return vrai(host, *a, **k)
        g = patch('socket.getaddrinfo', garde)
        g.start()
        self.addCleanup(g.stop)
        self.faux = FauxFlux(texte='Le point dépend de la date de notification.\n\nÀ vérifier selon la notification, reçue il y a un mois.')
        self.addCleanup(self.faux.arreter)
        self.f.c['ollama'] = {'url': self.faux.url, 'model': 'faux-flux', 'timeout_seconds': 20}
        self.f.c['model_routing'] = {'fast_model': 'faux-rapide', 'complex_model': 'faux-flux'}
        self.enregistrer()
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.addCleanup(self._purger)

    def enregistrer(self):
        private_json(self.config, self.f.c)      # configuration relue par l'application à chaque requête

    def _purger(self):
        for mod in (RR, RD):
            for s in list(mod.SESSIONS.values()):
                s.couper('arrete')
            mod.SESSIONS.clear()
        RD._SHOW.clear()

    def demarrer(self, acteur=ADMIN, **data):
        base = {'question': QUESTION, 'dossier': ''}
        base.update(data)
        return RR.demarrer(Desk(self.f.c), acteur, base)

    def finir(self, sid, owner='cabinet', delai=10.0):
        s = RR.session(sid, owner)
        depuis, fin = 0, time.monotonic() + delai
        while time.monotonic() < fin:
            v = RR.suivre(s, depuis, 0.5)
            depuis = v['longueur']
            if v['fini']:
                return s, v
        self.fail('flux non terminé : %r' % s.vue(0))

    def attendre(self, condition, delai=5.0):
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def audit(self, action):
        return [json.loads(x[0]) for x in self.desk.db.execute('SELECT data FROM audit WHERE action=? ORDER BY id', (action,))]

    def hors_bouclage(self):
        self.assertFalse([h for h in self.resolus if str(h) not in LOCAUX], 'résolution hors bouclage : %r' % self.resolus)


class Flux(Base):
    def test_premier_mot_en_moins_d_une_seconde_texte_complet_contexte_court(self):
        v = self.demarrer(dossier='DOS-001')
        self.assertEqual(v['modele']['source'], 'local')
        self.assertEqual(v['modele']['nom'], 'faux-rapide')          # modèle local léger par défaut : le modèle rapide du cabinet
        self.assertEqual(v['mention'], 'Réponse rapide, à vérifier')
        s, fin = self.finir(v['id'])
        self.assertEqual(fin['etat'], 'termine')
        self.assertEqual(s.texte, self.faux.texte)
        self.assertIsNotNone(s.premier_mot_ms)
        print('\nRR : premier mot en %d ms (faux modèle local du banc)' % s.premier_mot_ms)
        self.assertLess(s.premier_mot_ms, 1000)
        req = self.faux.requetes[-1]
        self.assertTrue(req['stream'])
        self.assertEqual(req['model'], 'faux-rapide')
        for cle in ('tools', 'tool_choice', 'enable_tools', 'images'):
            self.assertNotIn(cle, req)                              # aucun outil, aucune pièce
        charge = json.loads(req['messages'][-1]['content'])
        self.assertEqual(charge['question'], QUESTION)
        self.assertEqual(charge['dossier']['dossier'], 'DOS-001')
        self.assertEqual(charge['dossier']['client'], 'Client DEMO')
        self.assertNotIn('correspondents', json.dumps(charge))       # fiche RÉSUMÉE : ni adresses ni pièces
        self.assertNotIn('client@example.test', json.dumps(charge))
        self.assertLessEqual(set(charge), {'question', 'aujourd_hui', 'dossier'})
        self.assertTrue(any('aucun outil' in str(m.get('content')) for m in req['messages'] if m['role'] == 'system'))
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0, 'une mission a été créée')
        debut = self.audit('reponse_rapide56121_demarree')
        self.assertEqual(debut[-1]['source'], 'local')
        self.assertEqual(debut[-1]['dossier'], 'DOS-001')
        self.assertTrue(self.attendre(lambda: self.audit('reponse_rapide56121_terminee')))
        fin_audit = self.audit('reponse_rapide56121_terminee')[-1]
        self.assertEqual(fin_audit['etat'], 'termine')
        journal = json.dumps(self.audit('reponse_rapide56121_demarree') + self.audit('reponse_rapide56121_terminee'), ensure_ascii=False)
        self.assertNotIn('délai d’appel', journal)                  # ni la question ni la réponse au journal
        self.assertNotIn('un mois', journal)
        self.hors_bouclage()

    def test_question_generale_sans_dossier(self):
        v = self.demarrer(dossier='DOS-001', portee='general')
        self.finir(v['id'])
        charge = json.loads(self.faux.requetes[-1]['messages'][-1]['content'])
        self.assertNotIn('dossier', charge)

    def test_arreter_coupe_la_generation(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.03
        v = self.demarrer()
        s = RR.session(v['id'], 'cabinet')
        self.assertTrue(self.attendre(lambda: len(s.texte) > 20))
        vue = RR.arreter(s, 0)
        self.assertEqual((vue['etat'], vue['code']), ('arrete', 'arrete'))
        self.assertIn('reste affiché', vue['message'])
        longueur = len(s.texte)
        time.sleep(0.4)
        self.assertEqual(len(s.texte), longueur, 'le texte grandit encore après « Arrêter »')
        self.assertLess(longueur, len(self.faux.texte))
        self.assertTrue(self.attendre(lambda: self.faux.coupures, 3.0), 'le modèle n’a pas vu la coupure')
        self.assertFalse(self.faux.fins)

    def test_nouvelle_question_remplace_la_precedente(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.03
        a = self.demarrer()
        sa = RR.session(a['id'], 'cabinet')
        self.assertTrue(self.attendre(lambda: sa.texte))
        self.faux.texte, self.faux.delai = 'Réponse brève.', 0.01
        b = self.demarrer(question='Autre question fictive MARTIN')
        self.assertEqual((sa.etat, sa.code), ('arrete', 'remplacee'))
        sb, _fin = self.finir(b['id'])
        self.assertEqual(sb.texte, 'Réponse brève.')

    def test_page_fermee_coupe_le_flux(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(150))
        self.faux.delai = 0.03
        with patch.object(RR, 'ABANDON', 0.4):
            v = self.demarrer()
            s = RR.session(v['id'], 'cabinet')
            self.assertTrue(self.attendre(lambda: s.termine(), 4.0))
        self.assertEqual((s.etat, s.code), ('arrete', 'page_fermee'))

    def test_modele_local_choisi_parmi_les_installes(self):
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        self.assertIn(('ollama:faux-flux', 'Ollama · faux-flux'), [(v, l.split(' (')[0]) for v, l in RR.modeles_locaux(d)])
        with self.assertRaises(Stop) as ctx:
            RR.enregistrer_reglage(d, 'cabinet', {'source': 'local', 'modele_local': 'ollama:inconnu'})
        self.assertEqual(str(ctx.exception), 'modele_local_choix_invalide')
        RR.enregistrer_reglage(d, 'cabinet', {'source': 'local', 'modele_local': 'ollama:faux-flux'})
        v = self.demarrer()
        self.finir(v['id'])
        self.assertEqual(self.faux.requetes[-1]['model'], 'faux-flux')
        self.assertEqual(RR.reglage(d, 'autre@example.test')['source'], 'defaut')   # réglage propre au compte

    def test_moteur_local_compatible_openai_sans_outil(self):
        s = RD.Session('cabinet', 'administrateur', '', 'rapide')
        cfg = {'provider_type': 'openai_local', 'type': 'openai_local', 'url': self.faux.url, 'model': 'faux-flux', 'enabled': True,
               'state_dir': self.f.c['state_dir'], 'famille': 'unsloth'}
        http, chemin, corps, genre = RD.requete_locale(cfg, [{'role': 'user', 'content': 'x'}], RR.ETAPE, RR.MAX_JETONS, RR.TEMPERATURE)
        self.assertEqual((chemin, genre), ('/v1/chat/completions', 'sse'))
        self.assertIs(corps.get('enable_tools'), False)            # Unsloth : outils explicitement coupés (tâche interne)
        self.assertNotIn('enabled_tools', corps)
        self.assertEqual(corps['max_tokens'], RR.MAX_JETONS)
        RD.lire_flux(s, http, chemin, corps, genre)
        self.assertEqual(s.texte, self.faux.texte)


class Refus(Base):
    def test_aucun_modele_refus_lisible(self):
        self.f.c['ollama'] = {'url': self.faux.url, 'model': ''}
        self.f.c['model_routing'] = {}
        self.enregistrer()
        with self.assertRaises(Stop) as ctx:
            self.demarrer()
        self.assertEqual(str(ctx.exception), 'aucun_modele')
        r = self.call('/api440/m56121/rapide/demarrer', 'POST', {'question': QUESTION})
        self.assertTrue(r['status'].startswith('503'), r)
        corps = json.loads(r['body'])
        self.assertTrue(corps['indisponible'])
        self.assertIn('Aucun modèle n’est disponible', corps['message'])
        self.assertEqual(self.faux.requetes, [])

    def test_modele_injoignable_refus_lisible(self):
        port = self.faux.serveur.server_address[1]
        self.faux.arreter()
        self.f.c['ollama']['url'] = 'http://127.0.0.1:%d' % port
        v = self.demarrer()
        s, fin = self.finir(v['id'])
        self.assertEqual((fin['etat'], fin['code']), ('occupe', 'modele_local_injoignable'))
        self.assertTrue(fin['indisponible'])
        self.assertIn('ne répond pas', fin['message'])
        self.assertIn('Approfondir', fin['message'])

    def test_question_vide_ou_trop_longue(self):
        for question, code in (('   ', 'question_vide'), ('x' * (RR.QUESTION_MAX + 1), 'question_trop_longue')):
            with self.assertRaises(Stop) as ctx:
                self.demarrer(question=question)
            self.assertEqual(str(ctx.exception), code)
            self.assertTrue(RR.message(code))

    def test_dossier_inconnu_refuse(self):
        with self.assertRaises(Stop) as ctx:
            self.demarrer(dossier='DOS-999')
        self.assertEqual(str(ctx.exception), 'dossier_introuvable')
        self.assertEqual(self.faux.requetes, [])

    def test_un_seul_flux_local_avec_la_redaction_en_direct(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.05
        rd = RD.Session('avocate@example.test', 'avocat', 'k', 'rediger')
        rd.modele = {'source': 'local'}
        RD.SESSIONS[rd.id] = rd
        with self.assertRaises(Stop) as ctx:
            self.demarrer()
        self.assertEqual(str(ctx.exception), 'modele_occupe')
        self.assertIn('occupé', RR.message('modele_occupe'))
        rd.couper('arrete')
        self.demarrer()
        self.assertEqual(RD._rapides_locales(), 1)                  # la rédaction en direct voit à son tour la réponse rapide en cours


class ModeleExterne(Base):
    def _externe(self):
        self.f.c['ai_providers'] = {'mistral': {'type': 'mistral', 'url': 'https://api.example.test/v1', 'model': 'modele-fictif', 'enabled': True,
                                                'external_data_allowed': True, 'secret_file': ''}}
        d = Desk(self.f.c)
        RR.enregistrer_reglage(d, 'cabinet', {'source': 'externe', 'fournisseur': 'mistral'})
        d.db.close()

    def test_dossier_interdisant_l_externe_aucun_appel_externe(self):
        self._externe()
        self.f.c['hybrid_routing'] = {'excluded_matters': ['DOS-001']}
        construits = []
        with patch('agent.model.Model', side_effect=lambda cfg: construits.append(cfg)):
            v = self.demarrer(dossier='DOS-001')
            s, fin = self.finir(v['id'])
        self.assertEqual(v['modele']['source'], 'local')
        self.assertIn('Modèle externe non utilisé', v['note'])
        self.assertEqual(fin['etat'], 'termine')
        self.assertEqual(construits, [], 'un modèle externe a été construit')
        self.assertEqual(len(self.faux.requetes), 1)
        self.assertTrue(self.audit('reponse_rapide56121_demarree')[-1]['externe_ecarte'])
        self.hors_bouclage()

    def test_externe_choisi_et_admis_passe_par_le_modele_commun(self):
        self._externe()
        appels = []

        class Faux:
            def __init__(self, cfg):
                appels.append(cfg)

            def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
                appels.append(messages)
                return 'Réponse externe fictive.'
        with patch('agent.model.Model', Faux):
            v = self.demarrer()
            s, fin = self.finir(v['id'])
        self.assertEqual(v['modele']['source'], 'externe')
        self.assertIn('pseudonymisées', v['modele']['libelle'])
        self.assertEqual(s.texte, 'Réponse externe fictive.')
        self.assertEqual(appels[0]['provider_id'], 'mistral')
        self.assertIn('pseudo', appels[0])            # la pseudonymisation de ``Model._feuille`` s'applique (configuration transmise)
        self.assertNotIn('attachment', json.dumps(appels[1], ensure_ascii=False))
        self.assertEqual(self.faux.requetes, [])       # le modèle local n'a pas été appelé
        self.hors_bouclage()

    def test_local_strict_refuse_l_externe(self):
        self.f.c['ai_providers'] = {'mistral': {'type': 'mistral', 'url': 'https://api.example.test/v1', 'model': 'modele-fictif', 'enabled': True,
                                                'external_data_allowed': True, 'secret_file': ''}}
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        with patch.object(RD, '_mode_politique', lambda config: 'local_strict'):
            with self.assertRaises(Stop) as ctx:
                RR.enregistrer_reglage(d, 'cabinet', {'source': 'externe', 'fournisseur': 'mistral'})
            self.assertEqual(str(ctx.exception), 'externe_interdit_local_strict')
            self.assertIn('mode local strict', RR.section_html(d, '/p', 'cabinet', 'avocat'))


class Routes(Base):
    def test_routes_roles_session_du_compte_et_csrf(self):
        self.assertTrue(RR.allowed('assistant', 'POST', 'm56121/rapide/demarrer'))
        self.assertTrue(RR.allowed('avocat', 'GET', 'm56121/rapide/suivre?id=x'))
        self.assertFalse(RR.allowed('avocat', 'GET', 'm56121/rapide/demarrer'))
        self.assertFalse(RR.allowed('client', 'POST', 'm56121/rapide/demarrer'))
        self.assertFalse(RR.allowed('avocat', 'POST', 'm56121/rapide/inconnue'))
        r = self.call('/api440/m56121/rapide/demarrer', 'POST', {'question': QUESTION}, csrf=False)
        self.assertTrue(r['status'].startswith(('400', '403')), r)
        r = self.call('/api440/m56121/rapide/demarrer', 'POST', {'question': QUESTION, 'dossier': 'DOS-001'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertIn('no-store', r['headers'].get('Cache-Control', ''))
        v = json.loads(r['body'])
        depuis, fin = 0, time.monotonic() + 10
        while time.monotonic() < fin:
            g = json.loads(self.call('/api440/m56121/rapide/suivre', query='id=%s&depuis=%d' % (v['id'], depuis))['body'])
            depuis = g['longueur']
            if g['fini']:
                break
        self.assertEqual(g['etat'], 'termine')
        self.assertEqual(g['mention'], 'Réponse rapide, à vérifier')
        autre = RD.Session('quelquun@example.test', 'avocat', '', 'rapide')
        RR.SESSIONS[autre.id] = autre
        r = self.call('/api440/m56121/rapide/suivre', query='id=%s' % autre.id)
        self.assertTrue(r['status'].startswith('404'), r)
        self.assertEqual(json.loads(r['body'])['error'], 'session_introuvable')
        r = self.call('/api440/m56121/rapide/demarrer', 'POST', {'question': QUESTION, 'dossier': 'DOS-999'})
        self.assertTrue(r['status'].startswith('404'), r['body'])
        r = self.call('/api440/m56121/rapide/reglage', 'POST', {'source': 'local', 'modele_local': 'ollama:faux-flux'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertIn('enregistré', json.loads(r['body'])['message'])
        self.hors_bouclage()

    def test_panneau_bouton_juste_avant_envoyer_et_script(self):
        html = ui_helpers.assistant_dock('/p', 'csrf', [], '/dossiers', True)
        rangee = re.search(r'<div class="ws-ai-sendrow[^"]*">(.*)</div>\s*<p class="ws-ai-hint">', html, re.S).group(1)
        bouton = re.search(r'<button[^>]*id="ws-ai-rapide"[^>]*>(.*?)</button>', rangee, re.S)
        self.assertIsNotNone(bouton)
        self.assertIn('aria-label="Réponse rapide (Ctrl+Maj+Entrée)"', bouton.group(0))
        self.assertIn('title="Réponse rapide (Ctrl+Maj+Entrée)"', bouton.group(0))
        self.assertIn('<svg class="v119-ico', bouton.group(1))
        self.assertEqual(re.sub(r'<[^>]+>', '', bouton.group(1)).strip(), '')
        ids = re.findall(r'<(?:button|input)[^>]*\sid="([^"]+)"', rangee)
        self.assertEqual(ids[-2:], ['ws-ai-rapide', 'ws-ai-send'])
        page = self.call('/courriels')['body'].decode()
        self.assertIn('/static/v56121-rapide.js', page)
        self.assertTrue(self.call('/static/v56121-rapide.js')['status'].startswith('200'))

    def test_parametres_section(self):
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        html = RR.section_html(d, '/p', 'cabinet', 'assistant')
        self.assertIn('Modèle de la réponse rapide', html)
        self.assertIn('Modèle local par défaut (faux-rapide)', html)
        self.assertIn('value="ollama:faux-flux"', html)
        self.assertIn('data-api="m56121/rapide/reglage"', html)
        self.assertEqual(RR.section_html(d, '/p', 'x', 'client'), '')
        page = self.call('/parametres', query='rubrique=ia')['body'].decode()
        self.assertIn('id="rapide56121"', page)


if __name__ == '__main__':
    unittest.main()

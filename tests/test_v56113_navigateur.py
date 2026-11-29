"""5.6.113 : refonte de la page « Navigateur supervisé » (maquette validée par le cabinet) et suivi d'une demande à Ordalie depuis la
fenêtre de l'agent.

Page : un seul champ « Que doit faire l'agent ? » en premier, site / dossier / Envoyer dessous, confirmations au-dessus, mission en cours
dessous, missions récentes, « Détails techniques » replié ; sites autorisés, réglages d'Ordalie, modèle du navigateur et accès à ce poste
dans les Paramètres. Fenêtre de l'agent : dossier de la page repris, carte de mission (état en direct, boutons, question, réponse),
jamais « Réponse prête » tant que rien n'est revenu, pastille. Données fictives (DOS-001, DURAND, MARTIN, example.test) ; aucun réseau.
"""
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import test_v5652 as base
import test_v440_web as tw
from agent import missions567, navigateur5673 as nv, ordalie56113 as od, web5673

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'


class Page(base.Base):
    def page(self, role='avocat', args=None):
        env = {'HTTP_X_AXIORHUB_USER': 'avocat@example.test', 'HTTP_X_AXIORHUB_ROLE': role}
        with patch.dict(os.environ, {'AXIORHUB_POSTE_HOME': '/tmp/poste'}), patch('agent.cdp5673.find_browser', return_value='/opt/chromium'):
            return web5673.page_html(self.desk, '/p', args or {}, env)

    def test_champ_unique_en_premier_puis_mission_recentes_et_details_replies(self):
        self.desk.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        html = self.page(args={'dossier': 'DOS-001'})
        ordre = [html.index(x) for x in ('id="n5673-confirmations"', 'id="n5673-tache"', 'id="n5673-site"', 'id="n5673-dossier"', 'type="submit">Envoyer<',
                                         'id="n5673-mission"', 'class="n5673-recentes"', 'id="n5673-details"')]
        self.assertEqual(ordre, sorted(ordre))                                         # confirmations, champ, ligne d'envoi, mission, récentes, détails
        self.assertEqual(html.count('<textarea'), 1)                                   # un seul champ, donc un seul micro et un seul mode de saisie
        self.assertIn('Que doit faire l’agent ?', html)
        self.assertIn('<option value="">Automatique</option><option value="ordalie">Ordalie</option>', html)
        self.assertRegex(html, r'<option value="DOS-001" selected>')                    # dossier d'où l'on vient
        self.assertIn('data-n5673-ordalie hidden', html)                              # pseudonymiser et type de demande : seulement pour Ordalie
        self.assertIn('<label class="n5673-case"><input type="checkbox" name="pseudonymiser" checked><span>Pseudonymiser les noms</span></label>', html)
        self.assertNotRegex(html, r'<details[^>]*\bopen\b')                            # tout le reste est replié
        self.assertIn('<summary>Détails techniques</summary>', html)
        self.assertIn('<summary>Tout l’historique</summary>', html)
        self.assertNotIn('style=', html)
        for absent in ('id="modele-navigateur"', 'id="acces-poste"', 'name="sites"', 'o113-reglages', 'data-o113-preparer', 'id="ordalie"'):
            self.assertNotIn(absent, html)                                             # déplacés dans les Paramètres, ou fondus dans le champ unique
        self.assertNotIn('Ordalie est désactivé', html.split('<script')[0])

    def test_alertes_d_une_ligne_seulement_si_quelque_chose_empeche(self):
        html = self.page()                                                             # Ordalie désactivé par défaut
        self.assertIn('<p class="n5673-alerte" role="status"><span>Ordalie est désactivé par le cabinet.</span>', html)
        self.assertNotIn('value="ordalie"', html)
        self.assertNotIn('data-n5673-ordalie', html)
        self.assertIn('/p/parametres?rubrique=ia#navigateur-supervise', html)

    def test_parametres_rubrique_navigateur_supervise(self):
        env = lambda role: {'HTTP_X_AXIORHUB_USER': 'x@example.test', 'HTTP_X_AXIORHUB_ROLE': role}
        admin = web5673.reglages_html(self.desk, '/p', env('administrateur'))
        for present in ('id="navigateur-supervise"', 'name="sites"', 'data-api="m5673/sites"', 'id="modele-navigateur"', 'id="acces-poste"',
                        'data-api="m56113/ordalie/reglage"', 'name="confirmer"'):
            self.assertIn(present, admin)
        avocat = web5673.reglages_html(self.desk, '/p', env('avocat'))
        self.assertIn('name="sites"', avocat)
        self.assertNotIn('m56113/ordalie/reglage', avocat)                             # réglages d'Ordalie : administrateur
        assistant = web5673.reglages_html(self.desk, '/p', env('assistant'))
        self.assertNotIn('name="sites"', assistant)
        self.assertIn('from .web5673 import reglages_html', (ROOT / 'agent' / 'parametres5621.py').read_text(encoding='utf-8'))

    def test_traductions_de_la_page(self):
        from agent import ecrans5632 as E
        from test_v56107_langues import reste_francais, visibles
        self.desk.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        html = re.sub(r'<(code|textarea|script)([^>]*)>.*?</\1>', r'<\1\2></\1>', self.page(), flags=re.S)
        html = re.sub(r'<option value="(?:DOS|site)[^"]*"[^>]*>[^<]*</option>', '', html)   # références et adresses des sites : telles quelles
        for lang in ('en', 'de', 'es'):
            self.assertEqual(reste_francais(visibles(E.translate_html(html, lang))), [], lang)


class Scripts(unittest.TestCase):
    def test_page_confirmations_au_dessus_et_questions_d_ordalie_deleguees(self):
        js = (STATIC / 'v5673.js').read_text(encoding='utf-8')
        self.assertIn("var CONFIRMATIONS = ['consequence', 'site'];", js)
        self.assertIn("document.querySelector('[data-o113-question]') && window.__ax113agent", js)
        self.assertIn("/\\bordalie\\b/i.test(form.elements.tache.value)", js)        # la phrase choisit Ordalie
        self.assertIn("ordalieApi('preparer'", js)
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('location.reload', (STATIC / 'v56113-ordalie.js').read_text(encoding='utf-8'))

    def test_carte_de_mission_de_la_fenetre_de_l_agent(self):
        js = (STATIC / 'v56113-ordalie-agent.js').read_text(encoding='utf-8')
        for attendu in ("T('seance.reprendre')", "T('seance.arreter')", "seance.main ? T('seance.rendre') : T('seance.prendre')", "post('fenetre_normale', {})",
                        "'o113-pastille'", "T('mission.lire_tout')", "'/aujourdhui?note='", "T('mission.voir_page')", "T('mission.file', { n: file })",
                        "window.axh567Suivre"):
            self.assertIn(attendu, js)
        self.assertNotIn('innerHTML', js)
        self.assertIn('window.axh567Suivre = refreshCurrent;', (STATIC / 'v567.js').read_text(encoding='utf-8'))
        notes = (STATIC / 'v56113-notes.js').read_text(encoding='utf-8')
        self.assertIn("new URLSearchParams(racine.location.search).get('note')", notes)   # « Ouvrir la note du dossier »
        for lang in ('fr', 'en', 'de', 'es'):
            cat = json.loads((ROOT / 'agent' / 'locales' / ('%s.json' % lang)).read_text(encoding='utf-8'))
            for k in ('ord.seance.reprendre', 'ord.mission.lire_tout', 'ord.pastille', 'ord.mission.file', 'ord.seance.connexion'):
                self.assertTrue(cat.get(k), (lang, k))

    def test_dossier_de_la_page_repris_par_la_fenetre_de_l_agent(self):
        from agent import shell501, ui_helpers
        self.assertIn("['/matter', '/fiche', '/chronologie', '/dossier'].includes(cfg.path)", (STATIC / 'v567.js').read_text(encoding='utf-8'))
        class Ctx:
            args = {'id': 'DOS-001'}
            chemin = '/dossier'
        with patch.object(shell501, '_ctx', Ctx):
            self.assertEqual(ui_helpers._contexte_page('/dossier', '')[0], 'DOS-001')
            self.assertEqual(ui_helpers._contexte_page('/dossiers', '')[0], 'DOS-001')   # menu actif « Dossiers », adresse servie /dossier
            Ctx.chemin = '/navigateur'
            self.assertEqual(ui_helpers._contexte_page('/navigateur', '')[0], '')


class Mission(unittest.TestCase):
    def test_jamais_reponse_prete_tant_que_rien_n_est_revenu(self):
        attente = missions567.etat_panneau({'state': 'answered', 'ordalie': {'fini': False, 'texte': '', 'message': 'en file'}})
        self.assertEqual((attente['code'], attente['libelle']), ('en_cours', 'Envoyée à Ordalie'))
        echec = missions567.etat_panneau({'state': 'answered', 'ordalie': {'fini': True, 'texte': '', 'message': 'interrompue'}})
        self.assertEqual(echec['code'], 'interrompue')
        prete = missions567.etat_panneau({'state': 'answered', 'ordalie': {'fini': True, 'texte': 'Cinq ans.', 'message': 'réponse reçue'}})
        self.assertEqual((prete['code'], prete['libelle']), ('reponse_prete', 'Réponse d’Ordalie prête'))
        self.assertEqual(missions567.etat_panneau({'state': 'answered'})['libelle'], 'Réponse prête')   # réponse d'AxiorHub : inchangé


class PourMission(base.Base):
    def test_reponse_sources_et_documents_dans_la_discussion(self):
        od.ensure_schema(self.desk)
        self.assertIsNone(od.pour_mission(self.desk, 'f1', 7))
        question = self.desk.db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,job_id,created,updated) "
                                        "VALUES('f1','user','Demande à Ordalie : délai ?','done','[]',7,'2026-11-29','2026-11-29')").lastrowid
        self.desk.db.execute("INSERT INTO ordalie56113_demandes(owner,role,dossier,genre,question,envoye,remplacements,pieces,pseudonymise,etat,fil,message,"
                             "cree,modifie) VALUES('avocat@example.test','avocat','DOS-001','question','Délai ?','Délai ?','[]','[]',0,'a_lancer','f1',?,"
                             "'2026-11-29T10:00:00','2026-11-29T10:00:00')", (question,))
        self.desk.db.commit()
        self.assertIsNone(od.pour_mission(self.desk, 'f1', 8))                              # autre travail du même fil : pas cette demande
        o = od.pour_mission(self.desk, 'f1', 7)
        self.assertEqual((o['fini'], o['texte']), (False, ''))
        sources = [{'texte': 'Code civil, art. 2224', 'url': 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000019017112', 'etat': ''}]
        docs = [{'chemin': '/Dossiers/DEMO/Pièces récupérées/Ordalie/Note.docx', 'titre': 'Note'}]
        self.desk.db.execute("UPDATE ordalie56113_demandes SET etat='pret', reponse=?, sources=?, documents=? WHERE message=?",
                             ('Le délai est de cinq ans.', json.dumps(sources), json.dumps(docs), question))
        self.desk.db.commit()
        o = od.pour_mission(self.desk, 'f1', '7')
        self.assertTrue(o['fini'])
        self.assertIn('Le délai est de cinq ans.', o['texte'])
        self.assertIn('LEGIARTI000019017112', o['texte'])
        self.assertIn('Pièces récupérées/Ordalie/Note.docx', o['texte'])
        self.assertEqual(o['sources'][0]['url'], sources[0]['url'])
        self.desk.db.execute("UPDATE ordalie56113_demandes SET genre='comparaison' WHERE message=?", (question,))
        self.desk.db.commit()
        self.assertIsNone(od.pour_mission(self.desk, 'f1', 7))                               # comparaison : AxiorHub répond lui-même


class Route(tw.WebWorkshopTests):
    def test_selon_la_phrase_le_type_de_demande_est_lu_dans_la_consigne(self):
        r = self.call('/api440/m56113/ordalie/reglage', 'POST', {'actif': True, 'confirmer': True, 'cle': 'o113-' + 'b' * 32})
        self.assertIn('200', r['status'])
        r = self.call('/api440/m56113/ordalie/preparer', 'POST', {'question': 'Compare avec Ordalie le délai de prescription de l’action en paiement',
                                                                  'genre': '', 'dossier': 'DOS-001', 'cle': 'o113-' + 'c' * 32})
        d = json.loads(r['body'])
        self.assertEqual((d['etat'], d['genre']), ('a_autoriser', 'comparaison'))
        self.assertNotIn('Ordalie', d['envoi']['texte'])                              # formule d'appel retirée de ce qui part
        r = self.call('/api440/m5673/sites', 'POST', {'sites': 'justice.fr'})          # Paramètres : liste des sites réglable hors du poste
        self.assertEqual(json.loads(r['body'])['sites'], ['justice.fr'])


if __name__ == '__main__':
    unittest.main()

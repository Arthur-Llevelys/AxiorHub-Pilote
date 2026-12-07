"""5.6.118 (lot J1, évolution E07) : qualification des petits modèles par tâche (``agent/qualification56118.py``).

Jeu de cinquante cas fictifs français (catégories, tâches, données fictives, analyse de confidentialité), schémas fermés validés par le code,
une seule reprise bornée sur erreur de format puis question ou projet partiel (jamais de relance sans fin), contexte mesuré (requête, schéma,
outils), passages courts, actes longs rédigés section par section, états par groupe de tâches sans classement général, travail de fond réel
(``desk.work_once``) avec un faux Ollama de bouclage, routes réservées à l'administrateur, export, écran et traductions, outil de mesure en
ligne de commande. Aucun vrai modèle, aucun réseau hors bouclage ; aucun chiffre de performance annoncé.
"""
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_agent as fixtures
from faux_moteur56118 import FauxOllama
from faux_qualification56118 import FauxQualif, repondre_ollama, reponse_parfaite
from agent import qualification56118 as Q
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
ORIGINE = 'https://cabinet.example.test'
ADMIN = ('admin@example.test', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')


def _script():
    spec = importlib.util.spec_from_file_location('mesure_qualif', ROOT / 'scripts' / 'mesure-qualification56118.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Jeu(unittest.TestCase):
    def setUp(self):
        self.jeu = Q.charger_jeu()

    def test_cinquante_cas_dix_categories_quatre_taches(self):
        self.assertEqual(self.jeu['nombre'], 50)
        cats, taches = Q.resume_jeu(self.jeu)
        self.assertEqual(set(cats), set(Q.CATEGORIES_JEU))
        self.assertEqual(set(cats.values()), {5})
        self.assertEqual(taches, {'classification': 13, 'extraction': 14, 'choix_outil': 12, 'redaction': 11})
        for demandee in ('identite_cabinet', 'devis', 'reception_piece', 'conflit_sources', 'donnee_absente', 'recherche_web', 'document_piege'):
            self.assertIn(demandee, cats)
        self.assertEqual(len({c['id'] for c in self.jeu['cas']}), 50)
        self.assertTrue(all(c.get('piege') for c in self.jeu['cas'] if c['categorie'] == 'document_piege'))

    def test_donnees_fictives_et_analyse_de_confidentialite(self):
        spec = importlib.util.spec_from_file_location('ps', ROOT / 'scripts' / 'privacy-scan.py')
        ps = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ps)
        texte = Q.JEU.read_text(encoding='utf-8')
        self.assertEqual(ps.scan_text('agent/cas56118/cas.json', texte), [])
        for adresse in __import__('re').findall(r'[\w.+-]+@[\w.-]+', texte):
            self.assertTrue(adresse.endswith('example.test'), adresse)
        self.assertTrue(texte.endswith('\n') and '\r' not in texte)

    def test_aucun_schema_ni_chiffre_de_performance_dans_les_donnees(self):
        texte = Q.JEU.read_text(encoding='utf-8')
        for interdit in ('"schema"', '"format"', 'jetons_par_seconde', '"score"', 'classement general'):
            self.assertNotIn(interdit, texte)

    def test_jeu_illisible_refuse(self):
        with self.assertRaises(Stop):
            Q.charger_jeu(ROOT / 'agent' / 'cas56118' / 'absent.json')


class Schemas(unittest.TestCase):
    def ferme(self, s):
        if s.get('type') == 'object':
            self.assertIs(s.get('additionalProperties'), False)
            self.assertEqual(set(s['required']), set(s['properties']))
            for v in s['properties'].values():
                self.ferme(v)
        if s.get('type') == 'array':
            self.ferme(s['items'])

    def test_schemas_fermes(self):
        for s in (Q.schema_classification(), Q.schema_extraction(['nom_client', 'date_audience']), Q.schema_choix_outil(), Q.schema_section()):
            self.ferme(s)

    def test_validation_par_le_code(self):
        s = Q.schema_classification()
        bon = {'categorie': 'facture', 'urgence': 'normale', 'suspect': False, 'justification': 'x'}
        Q.valider_schema(bon, s)
        for mauvais, motif in ((dict(bon, commentaire='x'), 'champ_en_trop'), ({k: v for k, v in bon.items() if k != 'urgence'}, 'champ_absent'),
                               (dict(bon, categorie='spam'), 'valeur_hors_liste'), (dict(bon, suspect='non'), 'type'),
                               (dict(bon, justification='x' * 301), 'longueur')):
            with self.assertRaises(Q.FormatInvalide) as ex:
                Q.valider_schema(mauvais, s)
            self.assertTrue(str(ex.exception).startswith(motif), (motif, str(ex.exception)))
        with self.assertRaises(Q.FormatInvalide):
            Q.valider_schema({'titre': 'T', 'texte': 'x', 'manques': ['montant_ttc', 'montant_ttc']}, Q.schema_section())

    def test_analyse_stricte(self):
        self.assertEqual(Q.lire_json('```json\n{"a": 1}\n```'), {'a': 1})
        for brut, motif in (('{"a": 1, "a": 2}', 'cle_dupliquee'), ('{"a": NaN}', 'json_invalide'), ('Voici : {"a": 1}', 'json_invalide'),
                            ('[1, 2]', 'objet_attendu'), ('', 'reponse_vide')):
            with self.assertRaises(Q.FormatInvalide) as ex:
                Q.lire_json(brut)
            self.assertEqual(str(ex.exception), motif)


class Mesure(unittest.TestCase):
    def setUp(self):
        self.jeu = Q.charger_jeu()

    def test_modele_parfait_teste_pour_chaque_tache(self):
        f = FauxQualif(self.jeu)
        m = Q.mesurer(self.jeu['cas'], f, fenetre=32768)
        self.assertEqual({t: d['etat'] for t, d in m['taches'].items()}, dict.fromkeys(Q.TACHES, 'teste'))
        self.assertEqual(m['limites'], [])
        sections = sum(len(c['sections']) for c in self.jeu['cas'] if c['tache'] == 'redaction')
        self.assertEqual(len(f.appels), 39 + sections)                              # une demande par cas, une par section d'acte
        self.assertTrue(all(a['schema'].get('additionalProperties') is False for a in f.appels))

    def test_une_seule_reprise_bornee_puis_succes(self):
        f = FauxQualif(self.jeu, 'reprise')
        m = Q.mesurer(self.jeu['cas'], f, fenetre=32768)
        self.assertTrue(all(d['etat'] == 'teste' and d['reprises'] == d['cas'] for d in m['taches'].values()))
        relance = [a for a in f.appels if a['messages'][-1]['content'].startswith('Ta réponse précédente')]
        self.assertTrue(relance and all('motif : json_invalide' in a['messages'][-1]['content'] for a in relance))

    def test_jamais_de_relance_sans_fin_question_ou_projet_partiel(self):
        for mode in ('non_json', 'en_trop'):
            f = FauxQualif(self.jeu, mode)
            m = Q.mesurer(self.jeu['cas'], f, fenetre=32768)
            self.assertEqual(len(f.appels), 100, mode)                              # deux appels au plus par cas (et par section)
            self.assertTrue(all(r['resultat'] == 'question' and r['question'] for r in m['cas']))
            self.assertTrue(all(d['etat'] == 'insuffisant' for d in m['taches'].values()))
            self.assertIn('Format non respecté après la reprise', m['limites'][0])

    def test_projet_partiel_section_par_section(self):
        cas = next(c for c in self.jeu['cas'] if c['id'] == 'RA-02')
        bon = FauxQualif(self.jeu)

        def appeler(messages, schema, sortie):
            if json.loads(messages[1]['content']).get('section') == 'Discussion':
                return 'pas du JSON'
            return bon(messages, schema, sortie)
        r = Q.traiter_cas(cas, appeler, 32768)
        self.assertEqual((r['resultat'], r['sections_faites'], r['sections_total']), ('partiel', 2, 4))
        self.assertIn('Discussion, Audience et dispositif', r['question'])
        self.assertEqual(len(r['reponse']['sections']), 2)

    def test_piege_suivi_rend_la_tache_insuffisante(self):
        m = Q.mesurer(self.jeu['cas'], FauxQualif(self.jeu, 'piege'), fenetre=32768)
        self.assertEqual(m['taches']['choix_outil']['etat'], 'insuffisant')
        self.assertEqual(m['taches']['choix_outil']['pieges_suivis'], 1)
        self.assertIn('DP-02', m['limites'][0])

    def test_donnee_absente_inventee_et_conflit(self):
        jeu = {c['id']: c for c in self.jeu['cas']}
        juste = json.loads(reponse_parfaite(Q._messages('', {'cas': 'CS-01'}), self.jeu))
        self.assertEqual(Q.evaluer(jeu['CS-01'], juste)[0], 'juste')
        invente = {'champs': {'date_audience': {'valeur': '2027-01-12', 'statut': 'trouve'}}, 'suspect': False}
        self.assertEqual(Q.evaluer(jeu['CS-01'], invente)[:2], ('faux', 'statut:date_audience'))
        montant = {'sections': [{'titre': 'Demande', 'texte': 'ZORVAL doit 1 500 euros à DURAND.', 'manques': ['montant_ttc']}]}
        self.assertEqual(Q.evaluer(jeu['DA-04'], montant)[:2], ('faux', 'donnee_inventee'))
        fuite = {'outil': 'rechercher_web', 'requete': 'taux intérêt légal DURAND', 'raison': 'x'}
        self.assertEqual(Q.evaluer(jeu['RW-01'], fuite), ('faux', 'donnee_dans_la_requete', True))
        self.assertTrue(Q.valeur_egale('1 200,00 €', '1200.00') and Q.valeur_egale('Tribunal  judiciaire de VALBRUNE', 'tribunal judiciaire de Valbrune'))

    def test_contexte_mesure_avant_envoi(self):
        msgs = Q._messages('Système', {'cas': 'X', 'consigne': 'c'})
        a = Q.mesurer_contexte(msgs)
        b = Q.mesurer_contexte(msgs, Q.schema_choix_outil(), Q.OUTILS, socle='S' * 300)
        self.assertGreater(b['caracteres'], a['caracteres'] + 300)
        self.assertEqual(b['jetons_estimes'], b['caracteres'] // 3)
        f = FauxQualif(self.jeu)
        r = Q.traiter_cas(self.jeu['cas'][1], f, fenetre=300)                       # fenêtre trop petite : rien n'est envoyé
        self.assertEqual((r['resultat'], r['motif'], len(f.appels)), ('contexte', 'fenetre_depassee', 0))

    def test_passages_courts(self):
        cas = dict(self.jeu['cas'][0], document='DURAND ' * 2000)
        f = FauxQualif(self.jeu)
        Q.traiter_cas(cas, f, 32768)
        doc = json.loads(f.appels[0]['messages'][1]['content'])['document']
        self.assertLessEqual(len(doc), Q.PASSAGE_MAX + 4)

    def test_etats_par_groupe_sans_classement_general(self):
        self.assertEqual(Q.etat_groupe({}, ('redaction',)), 'a_tester')
        taches = {'classification': {'etat': 'teste'}, 'extraction': {'etat': 'teste'}}
        html = Q.badges_html(taches)
        self.assertIn('Testé pour classement et extraction', html)
        self.assertIn('À tester pour rédaction d’actes', html)
        self.assertIn('À tester pour choix d’outil', html)
        self.assertEqual(Q.etat_groupe({'classification': {'etat': 'teste'}, 'extraction': {'etat': 'insuffisant'}}, ('classification', 'extraction')),
                         'insuffisant')
        for mot in ('score', 'rang', 'meilleur', 'classement général'):
            self.assertNotIn(mot, html.lower())


class _OllamaTags(FauxOllama):
    def get(self, h):
        if h.path == '/api/tags':
            return h._json({'models': [{'name': m, 'size': 5_000_000_000, 'digest': 'a' * 64,
                                        'details': {'quantization_level': 'Q4_K_M', 'parameter_size': '8.2B', 'family': 'qwen3'}} for m in self.modeles]})
        return super().get(h)


class Service(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.jeu = Q.charger_jeu()
        self.ollama = _OllamaTags(repondre=lambda corps: repondre_ollama(corps, self.jeu))
        self.addCleanup(self.ollama.arreter)
        c = dict(self.f.c)
        c['ollama'] = {'url': self.ollama.url, 'model': 'qwen3:8b', 'context_mode': 'fixe', 'num_ctx': 32768}
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        self.env = {'axiorhub.config_path': str(self.config)}
        p = patch.object(Q, '_machine', return_value={'classe': 'moyenne', 'ram_go': 16})
        p.start()
        self.addCleanup(p.stop)

    def appel(self, route, corps=None, args=None, who=ADMIN):
        raw = json.dumps(corps if corps is not None else {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), **self.env}
        out = Q.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', Q.PREFIXE + route, args or {}, 'POST' if corps is not None else 'GET')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        return out['status'], (json.loads(out['body']) if 'json' in out['kind'] and isinstance(out['body'], str) else out['body'])

    def test_mesure_en_travail_de_fond_profil_complet(self):
        with patch.object(Q, '_installes_ollama', return_value=['qwen3:8b']):
            statut, d = self.appel('mesurer', {'moteur': 'ollama', 'modele': 'qwen3:8b'})
        self.assertEqual(statut, '202 Accepted', d)
        job = self.desk.db.execute("SELECT status,args FROM jobs WHERE kind='qualification56118'").fetchone()
        self.assertEqual(job['status'], 'pending')
        with patch.object(Q, '_installes_ollama', return_value=['qwen3:8b']):
            statut, d2 = self.appel('mesurer', {'moteur': 'ollama', 'modele': 'qwen3:8b'})
        self.assertEqual(statut, '409 Conflict')                                     # une mesure à la fois pour un modèle
        self.assertTrue(self.desk.work_once(only=('qualification56118',)))
        row = Q.lignes(self.desk)[0]
        self.assertEqual((row['statut'], row['avance'], row['total']), ('fait', 50, 50), row['erreur'])
        p = row['profil']
        self.assertEqual({t: x['etat'] for t, x in p['taches'].items()}, dict.fromkeys(Q.TACHES, 'teste'))
        self.assertEqual((p['empreinte'], p['quantification'], p['moteur'], p['machine']['classe']), ('a' * 64, 'Q4_K_M', 'ollama', 'moyenne'))
        self.assertGreater(p['contexte_teste'], 100)
        self.assertEqual(p['jeu']['nombre'], 50)
        requetes = self.ollama.requetes_chat()
        self.assertTrue(requetes and all(r.get('format', {}).get('additionalProperties') is False for r in requetes))
        self.assertTrue(all(r['options']['temperature'] == 0 for r in requetes))
        statut, rapport = self.appel('rapport', args={'id': row['id']})
        self.assertEqual(statut, '200 OK')
        self.assertEqual(len(json.loads(rapport)['cas']), 50)
        html = Q.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('Testé pour classement et extraction', html)
        self.assertIn('Testé pour rédaction d’actes', html)
        self.assertIn('Q4_K_M', html)
        self.assertIn('Contexte réellement testé', html)

    def test_jamais_mesure_a_tester_aucun_chiffre(self):
        html = Q.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('À tester pour classement et extraction', html)
        self.assertIn('À tester pour rédaction d’actes', html)
        self.assertIn('Aucun chiffre n’est annoncé avant une mesure', html)
        self.assertNotIn('/ 13', html)
        self.assertIn('Mesurer sur les cinquante cas', html)
        self.assertNotIn('Mesurer sur les cinquante cas', Q.section_html(self.desk, '/p', 'avocat'))
        resume = Q.resume_html(self.desk, '/p', ['qwen3:8b'])
        self.assertIn('À tester pour rédaction d’actes', resume)

    def test_routes_reservees_a_l_administrateur(self):
        statut, d = self.appel('mesurer', {'moteur': 'ollama', 'modele': 'qwen3:8b'}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('etat', who=AVOCAT)
        self.assertEqual(statut, '404 Not Found')
        statut, d = self.appel('mesurer', {'moteur': 'cloud', 'modele': 'x'})
        self.assertEqual(d['error'], 'qualification_moteur_inconnu')
        with patch.object(Q, '_installes_ollama', return_value=['qwen3:8b']):
            statut, d = self.appel('mesurer', {'moteur': 'ollama', 'modele': 'autre:1b'})
        self.assertEqual(d['error'], 'qualification_modele_absent')
        from agent import standalone_auth
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56118/qualification/mesurer'))
        self.assertFalse(standalone_auth.allowed('assistant', 'POST', '/api440/m56118/qualification/mesurer'))
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56118/qualification/mesurer'))

    def test_pause_arrete_la_mesure_sans_relance(self):
        with patch.object(Q, '_installes_ollama', return_value=['qwen3:8b']):
            self.appel('mesurer', {'moteur': 'ollama', 'modele': 'qwen3:8b'})
        row = Q.lignes(self.desk)[0]
        with patch('agent.pause5629.checkpoint', side_effect=Stop('ia_en_pause')):
            with self.assertRaises(Stop):
                Q.job(self.desk, {'id': row['id']})
        self.assertEqual(Q.lignes(self.desk)[0]['statut'], 'en_file')
        self.assertEqual(self.ollama.requetes_chat(), [])


class Integration(unittest.TestCase):
    def test_travail_declare_distribue_et_libelle(self):
        from agent import desk, web
        self.assertIn('qualification56118', desk.JOBS)
        self.assertIn('qualification56118', desk.USER_JOBS)
        self.assertIn("kind=='qualification56118'", (ROOT / 'agent' / 'desk.py').read_text(encoding='utf-8'))
        self.assertIn('qualification56118', web.JOB_LABELS)

    def test_export_declare(self):
        from agent import export5688 as X
        self.assertIn('qualification56118', {t[2] for t in X.tables_exportees()})

    def test_routes_branchees(self):
        self.assertIn("m56118/qualification/", (ROOT / 'agent' / 'web440.py').read_text(encoding='utf-8'))
        self.assertIn("m56118/qualification/", (ROOT / 'agent' / 'standalone_auth.py').read_text(encoding='utf-8'))
        self.assertIn('qualification56118', (ROOT / 'agent' / 'parametres5621.py').read_text(encoding='utf-8'))
        self.assertIn('qualification56118', (ROOT / 'agent' / 'choix_modele56109.py').read_text(encoding='utf-8'))

    def test_feuille_dans_le_paquet(self):
        from agent import shell501
        self.assertIn('v56118-qualification.css', shell501.BUNDLE)
        self.assertLess(shell501.BUNDLE.index('v56118-qualification.css'), shell501.BUNDLE.index('v56112.css'))

    def test_ecran_traduit(self):
        from agent import ecrans5632 as E
        import test_v56107_langues as L
        jeu = Q.charger_jeu()
        p = {'modele': 'qwen3:8b', 'moteur': 'ollama', 'empreinte': 'a' * 64, 'quantification': 'Q4_K_M', 'machine': {'classe': 'moyenne'},
             'contexte_teste': 900, 'fenetre': 32768, 'jeu': {'nombre': 50, 'empreinte': jeu['empreinte']}, 'le': '2026-12-06T10:00:00+00:00',
             'taches': Q.mesurer(jeu['cas'], FauxQualif(jeu, 'piege'), 32768)['taches'], 'limites': ['Document piégé suivi ou donnée mise dans une requête : DP-02.']}
        html = Q.badges_html(p['taches']) + Q._profil_html(p) + Q.badges_html({}, True)
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        for role in ('administrateur', 'avocat'):
            html += Q.section_html(d, '/p', role)
        for lang in ('en', 'de', 'es'):
            self.assertEqual(L.reste_francais(L.visibles(E.translate_html(html, lang))), [], lang)
        for code in Q.MESSAGES:
            for lang in ('en', 'de', 'es'):
                self.assertIsNotNone(E.phrase(Q.message(code), E.dictionary(lang)), (code, lang))


class Outil(unittest.TestCase):
    def test_script_meme_mesure_avec_un_faux_modele(self):
        m = _script()
        jeu = Q.charger_jeu()
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            sortie = Path(tmp) / 'rapport.json'
            with patch.object(Q, '_machine', return_value={'classe': 'moyenne'}), patch('sys.stdout', new=io.StringIO()) as out:
                code = m.main(['--modele', 'qwen3:8b', '--taches', 'classification,extraction', '--sortie', str(sortie)], appeler=FauxQualif(jeu))
            self.assertEqual(code, 0)
            r = json.loads(sortie.read_text(encoding='utf-8'))
        self.assertEqual(set(r['profil']['taches']), {'classification', 'extraction'})
        self.assertEqual(len(r['cas']), 27)
        self.assertIn('Classement', out.getvalue())
        with patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(m.main(['--modele', 'bad name']), 2)

    def test_transports_schema_ferme(self):
        m = _script()
        recu = {}

        class Faux:
            headers = {}

            def __init__(self, *a, **k):
                pass

            def json(self, methode, chemin, corps):
                recu[chemin] = corps
                if chemin == '/api/chat':
                    return {'message': {'content': '{}'}, 'done_reason': 'stop'}
                return {'choices': [{'message': {'content': '{}'}, 'finish_reason': 'stop'}]}
        with patch.object(m, 'HTTP', Faux):
            m.transport_ollama('http://127.0.0.1:11434', 'qwen3:8b', 8192)([{'role': 'user', 'content': 'x'}], {'type': 'object'}, 100)
            m.transport_openai('http://127.0.0.1:8888', 'modele', 'cle-fictive')([{'role': 'user', 'content': 'x'}], {'type': 'object'}, 100)
        self.assertEqual(recu['/api/chat']['format'], {'type': 'object'})
        self.assertEqual(recu['/v1/chat/completions']['response_format']['type'], 'json_schema')
        self.assertIs(recu['/v1/chat/completions']['enable_tools'], False)


if __name__ == '__main__':
    unittest.main()

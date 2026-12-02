"""5.6.115, lot L1 « Missions et assistant » : C1 (choix du dossier), C2 (un seul clic), C3 (Missions qui ne bougent plus seules), E1/E2
(libellés et détails techniques des cartes), E3 (page Missions en liste + détail).

Données fictives (DEMO, DURAND, MARTIN, KERVILAC, DOS-001…), aucun modèle appelé, aucun réseau. Les parcours dans un vrai navigateur sont
P115a à P115h de ``scripts/parcours-navigateur.py``."""
import json
from pathlib import Path
import re
import uuid
from unittest.mock import patch

from agent import missions567 as missions, web567
from agent.common import Stop, private_json
from agent.docrequest520 import find_matter, rattachement
from test_v490 import DEMO
import test_v567 as t567

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
DOSSIERS = [
    {'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND - Cession fonds Lyon', 'references': ['DOS-001']},
    {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN - Contrat formation Lyon', 'references': ['DOS-002']},
    {'id': 'DOS-003', 'client_name': 'KERVILAC', 'path': '/Dossiers/KERVILAC - Bail commercial', 'references': ['DOS-003']},
    {'id': 'DOS-004', 'client_name': 'KERVILAC', 'path': '/Dossiers/KERVILAC - Prud hommes', 'references': ['DOS-004']},
]
PROSPECT = 'Un prospect nous écrit au sujet d’une cession à Lyon : que lui répondre ?'


class Base(t567.Base):
    def setUp(self):
        super().setUp()
        private_json(Path(self.f.c['matters_file']), [DEMO] + DOSSIERS)

    def creer(self, instruction, **kw):
        return missions.create(self.desk, {'instruction': instruction, 'matter': '', 'request_key': 'l1-' + uuid.uuid4().hex, **kw})

    def jobs(self):
        return self.desk.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]


# ------------------------------------------------------------------------------------------------------------ C1 : rattachement
class C1Rattachement(Base):
    def test_mots_courants_seulement_rattachement_faible(self):
        out = rattachement(self.desk, PROSPECT)
        self.assertIsNone(out['dossier'])
        self.assertTrue(out['faible'])
        self.assertEqual([m['id'] for m in out['candidats']][:2], ['DOS-001', 'DOS-002'])

    def test_nom_du_client_reference_et_nom_complet_rattachent_d_office(self):
        for texte, attendu in (('Point sur le dossier DURAND, cession à Lyon ?', 'DOS-001'), ('Où en est DOS-002 ?', 'DOS-002'),
                               ('Résume MARTIN - Contrat formation Lyon', 'DOS-002')):
            with self.subTest(texte=texte):
                out = rattachement(self.desk, texte)
                self.assertEqual((out['dossier'] or {}).get('id'), attendu)
                self.assertFalse(out['faible'])
                self.assertEqual(find_matter(self.desk, texte)[0]['id'], attendu)   # ancienne interface inchangée

    def test_deux_dossiers_fortement_nommes_gardent_la_question(self):
        out = rattachement(self.desk, 'Fais le point KERVILAC ?')
        self.assertIsNone(out['dossier'])
        self.assertFalse(out['faible'])
        self.assertEqual({m['id'] for m in out['candidats'][:2]}, {'DOS-003', 'DOS-004'})

    def test_question_faiblement_rattachee_part_sans_dossier_avec_dossier_possible(self):
        out = self.creer(PROSPECT)
        self.assertNotEqual(out['state'], 'decision')
        self.assertEqual(out['matter'], '')
        self.assertFalse([x for x in out['exceptions'] if x.get('code') == 'dossier_ambigu'])
        self.assertEqual(out['context']['possibles'][0], {'id': 'DOS-001', 'label': 'DURAND - Cession fonds Lyon'})
        self.assertEqual(self.jobs(), 1)

    def test_document_faiblement_rattache_garde_le_choix_du_dossier(self):
        out = self.creer('Rédige une note sur la cession à Lyon.', intent='document')
        self.assertEqual(out['state'], 'decision')
        self.assertIn(out['exceptions'][0]['code'], ('dossier_ambigu', 'dossier_requis'))
        self.assertEqual(self.jobs(), 0)

    def test_hesitation_entre_dossiers_nommes_garde_la_question(self):
        out = self.creer('Fais le point KERVILAC ?')
        self.assertEqual((out['state'], out['exceptions'][0]['code']), ('decision', 'dossier_ambigu'))

    def test_apercu_du_volet_ne_dit_plus_ambigu(self):
        from agent.pilote5613 import preview
        p = preview(self.desk, {'instruction': PROSPECT})
        self.assertFalse(p['ambiguous'])
        self.assertEqual(p['possibles'][0]['id'], 'DOS-001')


# ------------------------------------------------------------------------------------------------------------ C1 : sorties de la carte
class C1Sorties(Base):
    def test_sans_dossier_pour_une_question(self):
        out = self.creer('Fais le point KERVILAC ?')
        lance = missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': missions.SANS_DOSSIER})
        self.assertEqual((lance['matter'], lance['instruction']), ('', 'Fais le point KERVILAC ?'))
        self.assertIn(lance['state'], ('queued', 'running'))
        self.assertEqual(self.jobs(), 1)

    def test_sans_dossier_refuse_pour_un_document(self):
        out = self.creer('Rédige une note sur la cession à Lyon.', intent='document')
        with self.assertRaisesRegex(Stop, 'dossier_requis_pour_document'):
            missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': missions.SANS_DOSSIER})
        self.assertEqual(self.jobs(), 0)

    def test_autre_dossier_hors_des_candidats(self):
        out = self.creer('Fais le point KERVILAC ?')
        self.assertNotIn('DOS-002', [c['id'] for x in out['exceptions'] for c in x.get('candidates', [])])
        lance = missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': 'DOS-002'})
        self.assertEqual(lance['matter'], 'DOS-002')
        with self.assertRaisesRegex(Stop, 'dossier_absent'):
            missions.control(self.desk, {'id': self.creer('Fais le point KERVILAC ?')['id'], 'action': 'resolve', 'matter': 'INCONNU'})

    def test_suite_d_une_autre_portee_non_reprise_au_choix_du_dossier(self):
        premiere = self.creer(PROSPECT)                                        # partie sans dossier, discussion « tout le cabinet »
        suite = self.creer('Fais le point KERVILAC ?', context={'mission_id': premiere['id']})
        self.assertEqual((suite['state'], suite['context']['parent_mission']), ('decision', premiere['id']))
        lance = missions.control(self.desk, {'id': suite['id'], 'action': 'resolve', 'matter': 'DOS-003'})
        self.assertIn(lance['state'], ('queued', 'running'))                   # jamais « conversation d'un autre contexte »
        self.assertEqual((lance['context']['parent_mission'], lance['context']['thread_id']), ('', ''))
        meme = self.creer('Fais le point KERVILAC ?', context={'mission_id': premiere['id']})
        lance = missions.control(self.desk, {'id': meme['id'], 'action': 'resolve', 'matter': missions.SANS_DOSSIER})
        self.assertEqual(lance['context']['parent_mission'], premiere['id'])   # même portée (tout le cabinet) : la suite est gardée

    def test_rattacher_relance_la_meme_demande_dans_le_dossier(self):
        out = self.creer(PROSPECT)
        neuve = missions.control(self.desk, {'id': out['id'], 'action': 'rattacher', 'matter': 'DOS-001'})
        self.assertNotEqual(neuve['id'], out['id'])
        self.assertEqual((neuve['instruction'], neuve['matter'], neuve['kind']), (PROSPECT, 'DOS-001', 'question'))
        self.assertEqual(neuve['context']['rattache_de115'], out['id'])
        self.assertNotIn('a_revalider115', neuve['context'])
        ancienne = missions.get(self.desk, out['id'])
        self.assertEqual(ancienne['context']['rattachee115']['mission'], neuve['id'])
        encore = missions.control(self.desk, {'id': out['id'], 'action': 'rattacher', 'matter': 'DOS-001'})   # second clic : même mission
        self.assertEqual(encore['id'], neuve['id'])
        self.assertEqual(self.jobs(), 2)
        with self.assertRaisesRegex(Stop, 'mission_deja_dans_un_dossier'):
            missions.control(self.desk, {'id': neuve['id'], 'action': 'rattacher', 'matter': 'DOS-002'})


# ------------------------------------------------------------------------------------------------------------ C2 : réponse immédiate
class C2Fond(Base):
    def test_choix_du_dossier_repond_avant_le_lancement(self):
        out = self.creer('Fais le point KERVILAC ?')
        fils = []
        with patch.object(missions, '_demarrer', side_effect=fils.append):
            recu = missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': 'DOS-003'}, fond=True)
        self.assertEqual((recu['state'], recu['matter'], self.jobs()), ('creating', 'DOS-003', 0))   # réponse sans attendre le lancement
        self.assertEqual(recu['panneau']['code'], 'recue')
        self.assertEqual(len(fils), 1)
        fils[0]()                                                                                   # le fil de fond lance la même demande
        apres = missions.get(self.desk, out['id'])
        self.assertIn(apres['state'], ('queued', 'running'))
        self.assertEqual(self.jobs(), 1)
        self.assertNotIn('a_revalider115', apres['context'])
        with self.assertRaisesRegex(Stop, 'mission_sans_question'):                                 # second clic : rien de plus
            missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': 'DOS-003'}, fond=True)

    def test_controle_refait_au_lancement_refus_en_phrase(self):
        out = self.creer('Fais le point KERVILAC ?')
        fils = []
        with patch.object(missions, '_demarrer', side_effect=fils.append):
            missions.control(self.desk, {'id': out['id'], 'action': 'resolve', 'matter': 'DOS-003'}, fond=True)
        with patch.object(missions, '_context', side_effect=Stop('source_mission_autre_dossier')):
            fils[0]()
        apres = missions.get(self.desk, out['id'])
        self.assertEqual((apres['state'], apres['panneau']['libelle']), ('error', 'Non terminée'))
        self.assertTrue(apres['panneau']['geste'].startswith('Non terminée — rien n’a été envoyé.'))
        self.assertNotIn('consultez le motif', apres['panneau']['geste'])
        self.assertEqual(self.jobs(), 0)

    def test_route_de_l_interface_passe_en_arriere_plan(self):
        source = (ROOT / 'agent' / 'web567.py').read_text(encoding='utf-8')
        self.assertIn("missions567.control(desk, data, owner, role == 'administrateur', fond=True)", source)


# ------------------------------------------------------------------------------------------------------------ E2 : libellés
class E2Libelles(Base):
    def test_resultat_attendu_et_brouillon_dans_la_messagerie(self):
        from agent.pilote5613 import result_lines, DELIVERABLES
        self.assertEqual(result_lines({'plan': {'deliverable': 'Brouillon dans Drafts'}})['demande'],
                         'Résultat attendu : un brouillon de réponse dans votre messagerie')
        self.assertNotIn('Drafts', DELIVERABLES['mail'])
        source = (ROOT / 'agent' / 'missions567.py').read_text(encoding='utf-8')
        self.assertIn("'location': 'Rangé dans vos brouillons · destinataire à renseigner'", source)
        self.assertNotIn('Brouillons IMAP (%s)', source)

    def test_messages_d_erreur_en_phrases_d_avocat(self):
        from agent.web510 import MESSAGES as m510
        from agent.web520 import EXTRA_REASONS
        self.assertEqual(m510['generation_ia_incomplete'], 'La réponse était trop longue et n’a pas pu être terminée. Relancez, ou demandez un texte plus court.')
        self.assertEqual(EXTRA_REASONS['traitement_deja_en_cours'], 'Une autre préparation était en cours sur ce brouillon. Relancez.')

    def test_interrompue_dite_non_terminee(self):
        self.assertEqual(missions.PANNEAU['interrupted'][1], 'Non terminée')
        p = missions.etat_panneau({'state': 'interrupted', 'exceptions': []})
        self.assertTrue(p['geste'].startswith('Non terminée — rien n’a été envoyé.'))


# ------------------------------------------------------------------------------------------------------------ E3 / C3 : page Missions
class E3Page(Base):
    def env(self):
        return {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}

    def test_liste_compacte_filtres_interrupteur_et_donnees_du_detail(self):
        out = self.creer(PROSPECT)
        with patch('agent.web440.shell', side_effect=lambda titre, corps, *a, **k: corps):
            html = web567.page(self.desk, {'csrf': 'x'}, '/p', self.env())
        self.assertIn('data-mission115-page', html)
        self.assertIn('<li class="mission115-ligne" data-mission-id="%s"' % out['id'], html)
        for libelle in ('À relire', 'En cours', 'Non terminées', 'Toutes', 'Actualisation automatique'):
            self.assertIn(libelle, html)
        self.assertIn('data-mission115-auto checked', html)
        donnees = json.loads(re.search(r'<script type="application/json" id="mission115-donnees">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(donnees[0]['id'], out['id'])
        self.assertEqual(donnees[0]['ligne115']['dossier'], 'Tout le cabinet')
        for technique in ('Données et services', 'Reçu n°', 'mission567-grid'):
            self.assertNotIn(technique, html)

    def test_interrupteur_personnel(self):
        self.assertTrue(web567.auto_actif(self.desk, 'cabinet'))
        web567.regler_auto(self.desk, 'cabinet', False)
        self.assertFalse(web567.auto_actif(self.desk, 'cabinet'))
        self.assertTrue(web567.auto_actif(self.desk, 'avocate@example.test'))
        with patch('agent.web440.shell', side_effect=lambda titre, corps, *a, **k: corps):
            html = web567.page(self.desk, {'csrf': 'x'}, '/p', self.env())
        self.assertIn('data-auto="0"', html)
        self.assertNotIn('data-mission115-auto checked', html)

    def test_ligne_meme_texte_serveur_et_navigateur(self):
        out = self.creer(PROSPECT)
        l = out['ligne115']
        self.assertEqual((l['dossier'], l['code'], l['filtre']), ('Tout le cabinet', out['panneau']['code'], 'en_cours'))
        self.assertLessEqual(len(l['demande']), 110)
        self.assertRegex(l['date'], r'^\d\d/\d\d')
        js = (STATIC / 'v567.js').read_text(encoding='utf-8')
        for fragment in ("el('li', undefined, 'mission115-ligne')", "'mission115-choisir'", "el('span', l.demande || '', 'mission115-demande')",
                         "el('span', l.dossier || '', 'mission115-dossier')", "el('span', l.etat || '', 'mission115-etat')"):
            self.assertIn(fragment, js)


# ------------------------------------------------------------------------------------------------------------ navigateur (sources)
class Scripts(Base):
    def lire(self, nom):
        return (STATIC / nom).read_text(encoding='utf-8')

    def test_C3_plus_de_reconstruction_de_toute_la_liste_ni_de_recentrage(self):
        js, accueil = self.lire('v567.js'), self.lire('v56108-accueil.js')
        self.assertNotIn('list.replaceChildren(...data.missions.map(card))', js)
        self.assertIn('remplacerCarte(', js)
        self.assertIn("details[open]", js)
        self.assertNotIn('MutationObserver(missions)', accueil)
        self.assertNotIn('scrollIntoView', accueil)
        self.assertIn('history.replaceState', accueil)
        for nom in ('v567.js', 'v56108-accueil.js', 'v56101-volet.js'):
            self.assertNotIn('.focus()', self.lire(nom), nom)

    def test_C1_C2_sorties_et_lancement_en_cours(self):
        js = self.lire('v567.js')
        for texte in ('Sans dossier (tout le cabinet)', "'Autre dossier'", "'Créer un dossier'", 'Lancement en cours…', "'__sans_dossier__'",
                      "'/api440/m57/dossiers'", "'Rattacher'", 'Dossier possible : '):
            self.assertIn(texte, js)
        self.assertIn("s.size = ", js)   # liste ouverte : pas de liste déroulante à refermer avant le clic

    def test_E1_details_techniques_marques(self):
        js, ia, accueil = self.lire('v567.js'), self.lire('v5689-ia.js'), self.lire('v56108-accueil.js')
        for resume in ('Appels au modèle et contexte transmis', 'Méthode transmise', 'Choix de l’IA', 'Manifeste des sources', 'Détails'):
            i = js.index("'" + resume + "'")
            self.assertIn('technique(', js[i - 700:i], resume)
        self.assertIn("'Pièces et textes utilisés'", js)
        self.assertIn("'Comment la réponse a été préparée'", js)
        self.assertNotIn("'Plan, sources et limites'", js)
        self.assertIn("'IA locale'", ia)
        self.assertIn("'IA externe (pseudonymisée)'", ia)
        self.assertIn("'ia89-label ax-technique'", ia)
        self.assertIn("'ax108-recu-numero ax-technique'", accueil)
        self.assertIn("'ax108-etapes ax-technique'", accueil)

    def test_feuille_de_la_page_dans_le_paquet(self):
        from agent.shell501 import BUNDLE
        self.assertIn('v56115-missions.css', BUNDLE)
        css = self.lire('v56115-missions.css')
        self.assertIn('position: sticky', css)
        self.assertIn('max-width: 849.98px', css)
        self.assertIn('-webkit-line-clamp: 3', css)

"""5.6.118 (lot O, cas 2) : « Rédige les CGV de la société KERVILAC » → acte complet et définitif à valider.

Parcours ``acte`` (``parcours5614.ACTE``, exécuteurs ``actes56118``) : analyse du besoin, trame et clauses du cabinet (bibliothèque), questions
regroupées (type de clientèle B2B/B2C, informations manquantes, clauses), droit applicable facultatif (sans connecteur : « Reste à vérifier »),
rédaction par le moteur unique ``docrequest520.draft`` sur l'instantané de la trame, relecture et dépôt du Word, PDF rouvert (fonction commune
``questionnaire56117.pdf_rouvert``), carte « Résultat à valider », validation de l'ensemble, corrections ciblées. Aiguillage des intentions et
trame de politique de confidentialité (brouillon, jamais proposée d'office).

Données fictives : dossier DOS-001, société KERVILAC (fiche Corporate fictive), domaine example.test. Stockage : dossier local. Modèles
simulés (rédaction par schéma, contrôleur) ; conversion Word → PDF simulée ; aucun service réel.
"""
import hashlib
import json
import unittest
from unittest.mock import patch

from agent import actes56118 as A, bibliotheque5639 as B, docrequest520 as DR, droits56108 as D, parcours5614, taches5614
from agent.common import private_json
from agent.desk import Desk
import test_agent as fixtures
from test_v56118_conclusions import faux_pdf

MID = 'DOS-001'
DOSSIER = '/Dossiers/DOS-001 - KERVILAC'
AVOCAT = 'avocat' + chr(64) + 'example.test'
DEMANDE = 'Rédige les CGV de la société KERVILAC'


class Redacteur:
    """Faux modèle de rédaction (par schéma) : plan = sections de la trame transmise ; chaque section rédigée avec un texte fictif."""
    def __init__(self):
        self.appels, self.demandes = 0, []

    def complete(self, messages, temperature=0, max_tokens=0, json_schema=None):
        self.appels += 1
        contenu = messages[-1]['content']
        corps = json.loads(contenu.split('\n\n', 1)[1])
        self.demandes.append(corps.get('demande', ''))
        props = (json_schema or {}).get('properties', {})
        trame = corps.get('trame_bibliotheque') or {}
        if 'sections' in props:
            titres = trame.get('sections_attendues') or ['Objet', 'Conditions']
            return json.dumps({'titre': 'Conditions générales', 'nom_fichier': 'CGV KERVILAC', 'sections': [{'titre': t, 'objet': 'Article ' + t} for t in titres]})
        if 'nom_fichier' not in props:
            titre = (corps.get('section_a_rediger') or {}).get('titre', 'Section')
            texte = 'Stipulation fictive de l’article « %s » pour KERVILAC SAS, reprise de la trame du cabinet et des réponses de l’avocat.' % titre
            return json.dumps({'paragraphes': [{'style': 'texte', 'texte': texte}], 'sources': [], 'a_completer': []})
        return json.dumps({'titre': 'Conditions générales', 'nom_fichier': 'CGV', 'paragraphes': [{'style': 'texte', 'texte': 'Texte fictif.'}], 'sources': [],
                           'a_completer': []})


class Controleur:
    def complete(self, messages, temperature=0, max_tokens=0, json_schema=None):
        return json.dumps({'defauts': [], 'affirmations_sans_appui': [], 'couverture_complete': True})


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.base / 'stockage'
        (self.root / DOSSIER.lstrip('/')).mkdir(parents=True)
        private_json(self.f.matter_file, [{'id': MID, 'client_name': 'KERVILAC', 'path': DOSSIER, 'references': [MID], 'aliases': ['KERVILAC'],
                                           'correspondents': [{'email': 'kervilac' + chr(64) + 'example.test', 'role': 'client'}]}])
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.root), 'url': ''}
        self.f.c['mail']['enabled'] = False
        self.f.c.setdefault('model_routing', {})['control'] = {'provider': 'ollama', 'model': 'controle-essai'}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.redacteur = Redacteur()
        for p in (patch('agent.docrequest520._model', return_value=self.redacteur),
                  patch('agent.controle5614._control_model', return_value=Controleur()),
                  patch('agent.control470.quality', return_value={'mentions': None, 'citations': {'items': [], 'counts': {}, 'total': 0, 'needs_check': False,
                                                                                                   'headline': '', 'sources': {}}, 'fact_date': ''}),
                  patch('agent.legal_research.research_enabled_mcp', return_value={'status': 'not_configured', 'verified_authorities': [], 'leads': [], 'connectors': []}),
                  patch('agent.pieces510.docx_to_pdf', side_effect=faux_pdf)):
            p.start()
            self.addCleanup(p.stop)
        self.envois = []
        for cible in ('smtplib.SMTP.sendmail', 'smtplib.SMTP_SSL.sendmail'):
            p = patch(cible, side_effect=lambda *a, **k: self.envois.append(a) or (_ for _ in ()).throw(AssertionError('envoi SMTP tenté')))
            p.start()
            self.addCleanup(p.stop)
        from agent import corporate5636 as co
        co.schema(self.desk)
        now = self.desk.now()
        self.desk.db.execute('INSERT INTO companies5636(id,denomination,forme,capital,nominal,siege,rcs,siren,objet,matter,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                             ('soc-kervilac', 'KERVILAC', 'SAS', '10000', '1', '12 rue Fictive, 35000 Rennes', 'Rennes', '900000001', 'Vente de matériel (fictif)',
                              MID, now, now))
        self.desk.db.commit()

    def mission(self, demande=DEMANDE, cle='acte-essai-0001'):
        return taches5614.create(self.desk, {'instruction': demande, 'matter': MID, 'parcours': 'acte', 'request_key': cle.ljust(20, 'x')}, AVOCAT)

    def tourner(self, ident, tours=16):
        for _ in range(tours):
            taches5614.advance(self.desk, ident)
            if not taches5614.run_pending(self.desk, ident):
                break
        return taches5614.get(self.desk, ident, AVOCAT)

    def carte(self, ident):
        return taches5614.carte_resultat(self.desk, ident, AVOCAT)

    def repondre(self, ident, valeurs):
        carte = self.carte(ident)
        reponses = {}
        for q in carte['questions']:
            if q['id'] in valeurs:
                reponses.setdefault(q['decision'], {})[q['id']] = valeurs[q['id']]
        self.assertTrue(reponses, carte['questions'])
        return taches5614.repondre_resultat(self.desk, ident, reponses, AVOCAT)

    def cgv_a_valider(self):
        m = self.tourner(self.mission()['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'questions', carte.get('prochaine_action'))
        self.repondre(m['id'], {'acte:type': 'cgv-b2b', 'acte:var:produits': 'matériel de cuisine professionnel (fictif)', 'acte:var:tribunal': 'Rennes'})
        self.tourner(m['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'a_valider', carte.get('prochaine_action'))
        return m['id'], carte

    def fichier(self, chemin):
        return (self.root / chemin.lstrip('/')).read_bytes()


class Aiguillage(unittest.TestCase):
    def test_intention_mission_et_parcours(self):
        from agent.pilote5613 import classify_intent
        for texte, attendu in ((DEMANDE, 'acte'), ('Rédige la politique de confidentialité de KERVILAC', 'acte'), ('Prépare un protocole d’accord avec MARTIN', 'acte'),
                               ('Établis les conditions générales d’utilisation du site', 'acte'), ('Prépare le transfert de siège de ZORVAL', 'formalite'),
                               ('Réponds aux dernières conclusions de MARTIN', 'conclusions')):
            self.assertEqual(parcours5614.detect(texte), attendu, texte)
            self.assertEqual(classify_intent(texte)['intent'], 'mission', texte)
        for texte in ('Rédige un courrier au confrère', 'Analyse le contrat de MARTIN', 'Quels sont les risques du contrat ?', 'Quel est le siège de ZORVAL ?'):
            self.assertNotIn(parcours5614.detect(texte), ('acte', 'formalite'), texte)   # la demande de document et les questions gardent leur voie
        self.assertEqual(classify_intent('Rédige un courrier au confrère')['intent'], 'document')
        self.assertIn('acte', parcours5614.PARCOURS)
        self.assertIn('formalite', parcours5614.PARCOURS)
        for nom in ('acte', 'formalite'):
            taches5614.check_graph(parcours5614.template(nom)['tasks'], taches5614.DEFAULT_LIMITS)
            for t in parcours5614.template(nom)['tasks']:
                self.assertIn(t['type'], taches5614.EXECUTORS, t['code'])
                self.assertIn(t['role'], parcours5614.ROLES)
                self.assertIn(t['output'], parcours5614.OUTPUT_TYPES)

    def test_types_d_acte(self):
        for texte, attendu in ((DEMANDE, 'cgv'), ('Rédige les CGV aux consommateurs de la boutique en ligne', 'cgv-b2c'),
                               ('Rédige les conditions générales de vente entre professionnels', 'cgv-b2b'), ('Rédige les CGU du service', 'cgu'),
                               ('Prépare la politique de protection des données', 'politique-confidentialite'), ('Rédige un accord de confidentialité', 'confidentialite'),
                               ('Rédige le contrat de prestation de services', 'prestation-b2b'), ('Prépare un protocole transactionnel', 'protocole'),
                               ('Rédige un avenant au contrat', 'contrat')):
            self.assertEqual(A.type_demande(texte), attendu, texte)
        self.assertEqual(set(A.TYPES) >= {'cgv-b2b', 'cgv-b2c', 'cgu', 'politique-confidentialite', 'contrat', 'protocole'}, True)
        for code, (libelle, trame, kind, nature) in A.TYPES.items():
            self.assertTrue(not trame or trame in B.BUILTIN, code)
            self.assertIn(kind, DR.KINDS, code)
        self.assertIn('politique_confidentialite', DR.KINDS)
        self.assertIn('conditions_generales', DR.KINDS)

    def test_trame_politique_de_confidentialite(self):
        t = dict(B.BUILTIN['fr_politique_confidentialite'], origine='axiorhub', personnalise=False, word='')
        q = D.qualification(t)
        self.assertFalse(q['selection_assistee'])                                   # brouillon : jamais proposée d'office
        self.assertEqual((q['type_acte'], q['etat_initial'], q['systeme']), ('politique-confidentialite', 'draft', 'FR'))
        self.assertTrue(set(t['resume']) >= {'fr', 'en', 'de', 'es'})
        texte = B.plain_text(B.render(t, B.values_for(t, {}), B.flags_for(t, {'clause_' + k: True for k, _, _, _ in t['clauses']})))
        for rubrique in ('Responsable du traitement', 'Finalités et bases légales', 'Destinataires', 'Durées de conservation', 'Transferts hors de l’Union européenne',
                         'Droits des personnes', 'Réclamation', 'Délégué à la protection des données', 'article 6', 'articles 15 à 22'):
            self.assertIn(rubrique, texte)
        for reste in ('[[', ']]', '{{', '}}', '\n## '):
            self.assertNotIn(reste, texte)
        self.assertEqual(DR._plafond_sections({'trame_bibliotheque': {'sections_attendues': [str(i) for i in range(13)]}}), 13)   # trame longue : rien de tronqué
        self.assertEqual(DR._plafond_sections({}), 8)


class Cgv(Base):
    def test_questions_regroupees_puis_acte_complet_a_valider(self):
        m = self.tourner(self.mission()['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'questions')
        ids = {q['id']: q for q in carte['questions']}
        self.assertEqual(ids['acte:type']['niveau'], 'indispensable')
        self.assertEqual([s['valeur'] for s in ids['acte:type']['suggestions']], ['cgv-b2b', 'cgv-b2c'])
        self.assertEqual(ids['acte:var:produits']['niveau'], 'indispensable')       # commun aux deux trames
        self.assertEqual(ids['acte:var:tribunal']['niveau'], 'facultatif')          # propre aux CGV entre professionnels
        self.assertIn('acte:var:mediateur', ids)                                    # propre aux CGV aux consommateurs
        self.assertNotIn('acte:var:vendeur', ids)                                   # identité tirée de la fiche Corporate
        self.assertEqual(len({q['decision'] for q in carte['questions']}), 1)       # une seule carte de questions
        self.assertEqual(self.redacteur.appels, 0)                                  # rien n'est rédigé avant les réponses
        mid = m['id']
        self.repondre(mid, {'acte:type': 'cgv-b2b', 'acte:var:produits': 'matériel de cuisine professionnel (fictif)', 'acte:var:tribunal': 'Rennes'})
        self.tourner(mid)
        carte = self.carte(mid)
        self.assertEqual(carte['etat'], 'a_valider', carte.get('prochaine_action'))
        roles = [e['role'] for e in carte['elements']]
        self.assertEqual(roles, ['acte_word', 'acte_pdf'])
        word, pdf = carte['elements']
        self.assertEqual((word['role_libelle'], pdf['role_libelle']), ('Acte (Word)', 'Acte (PDF rouvert)'))
        for e in carte['elements']:
            self.assertEqual(hashlib.sha256(self.fichier(e['chemin'])).hexdigest(), e['sha256'])
        self.assertTrue(word['chemin'].endswith('.docx') and pdf['chemin'].endswith('.pdf'))
        self.assertIn('KERVILAC', word['apercu'])
        reste = ' '.join(carte['reste_a_verifier'])
        self.assertIn('Aucune référence juridique vérifiée', reste)                # recherche facultative : signalée, jamais cachée
        self.assertIn('Trame « Conditions générales de vente (professionnels) »', reste)
        self.assertIn('vous le signez, le publiez ou le transmettez vous-même', reste)
        self.assertEqual({p['code'] for p in carte['parties']}, {'acte_texte', 'acte_word', 'acte_pdf'})
        self.assertTrue(carte['validable'])
        self.assertFalse(carte['envoye'])
        relu = A.contenu_tache(self.desk, {'id': mid}, 'acte_redaction')
        self.assertIn('[trame:', relu['demande'])                                   # moteur unique, sur l'instantané de la trame
        self.assertEqual(relu['couverture']['statut'], 'complet', relu['couverture'])
        self.assertIn('Rennes', ' '.join(p['texte'] for p in relu['paragraphes']) + json.dumps(relu['trame']) + str(self.desk.db.execute(
            'SELECT texte FROM bibliotheque5639_trames WHERE jeton=?', (relu['trame']['jeton'],)).fetchone()['texte']))
        lien = self.desk.db.execute('SELECT demande FROM bibliotheque5642_liens WHERE jeton=?', (relu['trame']['jeton'],)).fetchone()
        self.assertEqual(lien['demande'], 'mission5614:' + mid)                     # instantané protégé de la purge
        appels = self.desk.db.execute('SELECT calls_used FROM missions5614 WHERE id=?', (mid,)).fetchone()[0]
        self.assertEqual(appels, self.redacteur.appels)                             # chaque appel de rédaction compté au budget
        v = taches5614.valider_resultat(self.desk, mid, carte['empreinte'], '', AVOCAT)
        self.assertEqual(v['etat'], 'validee')
        self.assertEqual(v['validation']['sha256'], carte['empreinte'])
        self.assertFalse(v['envoye'])
        self.assertEqual(self.envois, [])

    def test_correction_ciblee_du_pdf_et_du_texte(self):
        mid, carte = self.cgv_a_valider()
        avant = {r['code']: r['artifact'] for r in self.desk.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mid,))}
        appels = self.redacteur.appels
        taches5614.corriger_resultat(self.desk, mid, 'acte_pdf', 'Refaire le PDF', AVOCAT)
        self.tourner(mid)
        apres = {r['code']: r['artifact'] for r in self.desk.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mid,))}
        for code in ('A01', 'A02', 'A03', 'A05', 'A06'):
            self.assertEqual(apres[code], avant[code], code)
        self.assertNotEqual(apres['A07'], avant['A07'])
        self.assertEqual(self.redacteur.appels, appels)                             # le PDF refait sans aucun appel au modèle
        nouvelle = self.carte(mid)
        self.assertEqual(nouvelle['etat'], 'a_valider')
        self.assertNotEqual(nouvelle['empreinte'], carte['empreinte'])
        self.assertNotEqual(nouvelle['elements'][1]['chemin'], carte['elements'][1]['chemin'])   # nouvelle version, jamais un écrasement
        self.assertTrue((self.root / carte['elements'][1]['chemin'].lstrip('/')).exists())
        taches5614.corriger_resultat(self.desk, mid, 'acte_texte', 'Ajouter une clause de médiation entre professionnels', AVOCAT)
        self.tourner(mid)
        self.assertGreater(self.redacteur.appels, appels)
        self.assertIn('Ajouter une clause de médiation', self.redacteur.demandes[-1])
        self.assertEqual(self.carte(mid)['etat'], 'a_valider')
        with self.assertRaises(Exception):
            taches5614.corriger_resultat(self.desk, mid, 'pieces', 'x', AVOCAT)   # partie d'un autre parcours : inconnue ici

    def test_politique_de_confidentialite_trame_signalee(self):
        m = self.tourner(self.mission('Rédige la politique de confidentialité de KERVILAC', 'acte-essai-0002')['id'])
        carte = self.carte(m['id'])
        ids = {q['id']: q for q in carte['questions']}
        for var in ('service', 'categories_donnees', 'finalites', 'destinataires', 'durees', 'contact_donnees'):
            self.assertEqual(ids['acte:var:' + var]['niveau'], 'indispensable', var)
        self.assertNotIn('acte:var:responsable', ids)                               # identité de KERVILAC (fiche Corporate)
        self.assertNotIn('acte:var:dpo', ids)                                       # clause « délégué » non retenue par défaut
        self.assertEqual(ids['acte:clause:delegue']['niveau'], 'facultatif')
        self.assertEqual(sum(1 for q in carte['questions'] if q['ouverte']), 5)     # lot H : cinq champs d'abord, le reste replié
        self.repondre(m['id'], {'acte:var:service': 'site kervilac.example.test (fictif)', 'acte:var:categories_donnees': 'identité, coordonnées, commandes',
                                'acte:var:finalites': 'gestion des commandes — contrat', 'acte:var:destinataires': 'prestataire logistique fictif',
                                'acte:var:durees': 'trois ans après le dernier contact', 'acte:var:contact_donnees': 'donnees' + chr(64) + 'example.test'})
        self.tourner(m['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'a_valider', carte.get('prochaine_action'))
        reste = ' '.join(carte['reste_a_verifier'])
        self.assertIn('jamais relue par le cabinet', reste)
        self.assertIn('Politique de confidentialité', carte['resume'])

    def test_sans_societe_ni_modele_rien_n_est_invente(self):
        self.desk.db.execute("UPDATE companies5636 SET archived=1")
        self.desk.db.commit()
        m = self.tourner(self.mission('Rédige les CGV aux consommateurs', 'acte-essai-0003')['id'])
        ids = {q['id'] for q in self.carte(m['id'])['questions']}
        self.assertIn('acte:var:vendeur', ids)                                      # identité du vendeur demandée, jamais devinée
        self.assertNotIn('acte:type', ids)                                          # « aux consommateurs » : type déjà connu


if __name__ == '__main__':
    unittest.main()

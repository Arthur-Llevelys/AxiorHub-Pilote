"""5.6.133 (lot NAV) : instruction écrite dans la discussion → Ordalie, Haiku, Hector AI ou un site ; réponse à l'écran ou en Word. Données fictives."""
import io
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
import zipfile

from agent import navigateur5673 as nv, navigation133 as N, ordalie56113 as od
from agent.common import Stop
import test_v56113_ordalie as B

REPONSE = [{'t': 'p', 'n': 0, 'r': [['Voici le projet de contrat demandé.', False, False]]},
           {'t': 'h', 'n': 2, 'r': [['Contrat de prestation de services', False, False]]},
           {'t': 'h', 'n': 3, 'r': [['Article 1. Objet', False, False]]},
           {'t': 'p', 'n': 0, 'r': [['Le prestataire ', False, False], ['s’engage', True, False], [' à entretenir les locaux de [adresse à compléter]. ' + 'La mission est décrite en annexe. ' * 12, False, False]]},
           {'t': 'num', 'n': 0, 'k': 1, 'r': [['Je vous rappelle que cette clause appartient au contrat.', False, False]]},
           {'t': 'table', 'l': [['Poste', 'Prix'], ['Entretien', '1 200 € HT <par mois>']]},
           {'t': 'p', 'n': 0, 'r': [['Souhaitez-vous que j’ajoute une clause pénale ?', False, False]]}]


def xml(raw, nom='word/document.xml'):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read(nom).decode('utf-8')


class Comprendre(unittest.TestCase):
    def test_instructions(self):
        for phrase, genre, envoye in (
                ('Connecte-toi à Ordalie et rédige des conclusions en défense sur la prescription', 'redaction', 'Rédige des conclusions en défense sur la prescription'),
                ('Va sur Ordalie, génère une assignation en paiement', 'redaction', 'Génère une assignation en paiement'),
                ('Rédige des conditions générales de vente en utilisant Ordalie', 'redaction', 'Rédige des conditions générales de vente'),
                ('Utilise le navigateur pour te connecter à Ordalie, fais une recherche sur la clause pénale et dis-moi le résultat', 'question', 'Fais une recherche sur la clause pénale'),
                ('Demande à Ordalie quel est le délai d’appel', 'question', 'Quel est le délai d’appel'),
                ('Cherche sur Ordalie si le bailleur peut résilier le contrat', 'question', None),
                ('Compare ta réponse avec Ordalie', 'comparaison', None)):
            with self.subTest(phrase=phrase):
                lu = od.detecter(phrase)
                self.assertEqual(lu[0], genre)
                if envoye:
                    self.assertEqual(lu[1], envoye)

    def test_refus_rien_ne_part(self):
        for phrase in ('Ne passe pas par Ordalie', 'Je ne veux pas utiliser Ordalie, réponds toi-même', 'Rédige un contrat sans Ordalie', 'Fais-le toi-même au lieu d’utiliser Ordalie',
                       'Réponds plutôt que de demander à Ordalie', 'N’envoie jamais rien à Ordalie'):
            self.assertIsNone(od.detecter(phrase), phrase)
        self.assertIsNotNone(od.detecter('Le locataire n’a pas payé : demande à Ordalie quel est le délai'))

    def test_type_de_document(self):
        for phrase, nom in (('Rédige une assignation', 'Assignation'), ('Mets le résultat dans un document Word', 'Document'), ('Prépare des CGV', 'Conditions générales'),
                            ('Le contrat est-il valable ?', None), ('Explique les conclusions adverses', None)):
            lu = N.type_document(phrase)
            self.assertEqual(lu and lu[0], nom, phrase)

    def test_resume_sans_reperes_techniques(self):
        self.assertEqual(N.sans_reperes('Le jeudi : 13 h 20 - 16 h 05 (référence : cell [ref=e14]).'), 'Le jeudi : 13 h 20 - 16 h 05.')
        self.assertEqual(N.sans_reperes('Prix trouvé : 17 € (référence e18). Voir [ref=e2] (article 12).'), 'Prix trouvé : 17 €. Voir (article 12).')

    def test_adresse_devinee_dite_a_l_ia(self):
        from types import SimpleNamespace
        self.assertIn('404', N.adresse_absente(SimpleNamespace(evaluate=lambda x: 404)))
        lu = N.adresse_absente(SimpleNamespace(evaluate=lambda x: [['Tarifs', 'https://www.exemple.test/tarifs'], 'x'] if x == N.LIENS_JS else 404))
        self.assertIn('- Tarifs : https://www.exemple.test/tarifs', lu)
        self.assertEqual(N.adresse_absente(SimpleNamespace(evaluate=lambda x: 200)), '')
        self.assertEqual(N.adresse_absente(SimpleNamespace()), '')
        from agent.navigateur56109 import DecisionPerimee

        def perimee(x):
            raise DecisionPerimee('main_reprise')
        with self.assertRaises(DecisionPerimee):
            N.adresse_absente(SimpleNamespace(evaluate=perimee))

    def test_geste_annonce_n_est_pas_une_question(self):
        self.assertTrue(N.fausse_question('Je clique sur le lien « horaires d’ouverture » [ref=e7] pour afficher les détails.'))
        for t in ('Je dois me connecter : identifiez-vous.', 'Je clique sur « Envoyer » ?', 'Quel dossier ?', 'Je vais accepter les conditions, confirmez-vous', ''):
            self.assertFalse(N.fausse_question(t), t)

    def test_reponse_encore_en_redaction_attendue(self):
        from types import SimpleNamespace
        lus = ['Question', 'Question\nRédaction en cours…', 'Question\nRédaction en cours…', 'Question\nRédaction en cours…', 'Question\nQuarante-trois jours.'] + ['Question\nQuarante-trois jours.'] * 50
        s = SimpleNamespace(saisie133='Page', stop_flag=False, hold=False)
        tab = SimpleNamespace(text=lambda: lus.pop(0))
        self.assertTrue(N.attendre_reponse(s, tab, calme=0.02, pas=0.01))
        self.assertIn('Quarante-trois', lus[0])
        self.assertLess(len(lus), 51)
        self.assertFalse(N.attendre_reponse(s, tab))                                  # une seule attente par saisie
        bloque = SimpleNamespace(saisie133='', stop_flag=True, hold=False)
        self.assertFalse(N.attendre_reponse(bloque, tab))                             # arrêt immédiat
        sans_fin = SimpleNamespace(saisie133='', stop_flag=False, hold=False)
        self.assertFalse(N.attendre_reponse(sans_fin, SimpleNamespace(text=lambda: 'Chargement en cours'), maxi=0.1, calme=0.01, pas=0.01))

    def test_site_et_services(self):
        self.assertTrue(N.site_demande('Va sur www.exemple.fr et relève les horaires'))
        self.assertTrue(N.site_demande('Utilise le navigateur pour chercher les horaires du greffe'))
        for phrase in ('Comment ouvrir le navigateur ?', 'Le client a reçu un lien vers exemple.fr', 'N’utilise pas le navigateur pour cela', 'Cherche la jurisprudence récente'):
            self.assertFalse(N.site_demande(phrase), phrase)
        self.assertEqual(N.service_demande('Interroge Haiku sur la clause pénale'), 'haiku')
        self.assertEqual(N.service_demande('Connecte-toi à Hector AI et cherche'), 'hector')
        for phrase in ('Écris un courrier à Hector', 'Passe par Hector pour la remise des clés', 'N’utilise pas Haiku', 'Utilise Haiku 4.5'):
            self.assertEqual(N.service_demande(phrase), '', phrase)


class Word(unittest.TestCase):
    def faire(self, blocs, *a):
        with patch('agent.style56128.cabinet', return_value=None):
            return N.word(None, blocs, *a)

    def test_structure_gardee(self):
        raw, crochets = self.faire(N.cadrer(N.nets(REPONSE)), 'Contrat')
        x = xml(raw)
        self.assertEqual(crochets, 1)
        self.assertNotIn('Voici le projet', x)
        self.assertNotIn('Souhaitez-vous', x)
        self.assertIn('Je vous rappelle que cette clause', x)                      # une clause n'est jamais retirée
        self.assertIn('<w:pStyle w:val="Titre"/>', x)
        self.assertIn('<w:rPr><w:b/></w:rPr><w:t xml:space="preserve">s’engage', x)
        self.assertIn('<w:highlight w:val="yellow"/></w:rPr><w:t xml:space="preserve">[adresse à compléter]', x)
        self.assertIn('1 200 € HT &lt;par mois&gt;', x)
        self.assertEqual((x.count('<w:tr>'), x.count('<w:tblHeader/>')), (2, 1))
        import xml.dom.minidom as md
        md.parseString(x)
        for nom in ('word/header1.xml', 'word/footer1.xml'):
            self.assertEqual(''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', xml(raw, nom))), '')      # aucune mention d'outil

    def test_caracteres_interdits_et_vide(self):
        import xml.dom.minidom as md
        raw, _ = self.faire(N.nets([{'t': 'p', 'n': 'x', 'r': [['a\x0bb\ud800 & c', False, False]]}]), 'Note')
        md.parseString(xml(raw))
        with self.assertRaises(Stop):
            self.faire([])

    def test_texte_simple(self):
        b = N.blocs_de_texte('# Note\nArticle 1 — Objet\nTexte **important** ici.\n- un\n2. deux\n| A | B |\n|---|---|\n| 1 | 2 |\nFin.')
        self.assertEqual([x['t'] for x in b], ['h', 'h', 'p', 'puce', 'num', 'table', 'p'])
        self.assertEqual((b[2]['r'][1], b[4]['k'], b[5]['l']), (['important', True, False], 2, [['A', 'B'], ['1', '2']]))

    def test_titres_du_debut_rendus(self):
        page = [{'t': 'p', 'n': 0, 'r': [['Vérification du délai', False, False]]}, {'t': 'p', 'n': 0, 'r': [['Réflexion', False, False]]}] + REPONSE
        lu = N.texte_bloc(REPONSE[3])
        blocs, texte = N.raccorder(page, lu, lambda x: x == 'Réflexion')
        self.assertTrue(texte.startswith('Voici le projet de contrat demandé.\n\nContrat de prestation de services\n\nArticle 1. Objet\n\nLe prestataire'))
        self.assertEqual(N.texte_bloc(blocs[0]), 'Voici le projet de contrat demandé.')      # l'étape n'est jamais reprise
        self.assertEqual(N.raccorder(page, 'Texte sans rapport.'), ([], 'Texte sans rapport.'))

    def test_noms_retablis_meme_coupes(self):
        b = N.restaurer([{'t': 'p', 'n': 0, 'r': [['Le client [PERS', False, False], ['ONNE_1] agit', True, False]]}], lambda x: x.replace('[PERSONNE_1]', 'DEMO'))
        self.assertEqual(N.texte_bloc(b[0]), 'Le client DEMO agit')


class PiloteEcran(B.FauxPilote):
    """Ordalie répond à l'écran, sans fichier."""
    lus = REPONSE

    def lire_reponse(self):
        return {'texte': N.texte_blocs(N.nets(self.lus)), 'documents': [], 'boutons': [], 'liens': [], 'sources': [], 'titre': 'Contrat fictif'}

    def trouver(self, roles, motif):
        return False if 'Télécharger' in motif or 'diteur' in motif else super().trouver(roles, motif)

    def blocs(self):
        return self.lus


class Ordalie(B.Base if hasattr(B, 'Base') else unittest.TestCase):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)

    def jouer(self, phrase, pilote, fil='fil-1'):
        r = od.depuis_l_agent(self.d, B.AVOCATE, '', phrase, 'DOS-001', fil, 3)
        self.assertTrue(od.lancer_en_attente(self.f.c, pilote=pilote))
        nv.manager(self.f.c).thread.join(30)
        return self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()

    def test_reponse_a_l_ecran_devient_un_word_range(self):
        row = self.jouer('Connecte-toi à Ordalie et rédige un contrat de prestation de services', PiloteEcran())
        self.assertEqual((row['genre'], row['etat']), ('redaction', 'pret'))
        docs = json.loads(row['documents'])
        self.assertEqual(len(docs), 1)
        self.assertRegex(docs[0]['chemin'], r'/Pièces récupérées/Ordalie/Contrat \(projet\)\.docx$')
        self.assertIn('Contrat de prestation de services', xml(self.st.files[docs[0]['chemin']]))
        self.assertIn('Souhaitez-vous', row['reponse'])                             # la réponse complète reste lisible

    def test_word_impossible_dit_et_reponse_gardee(self):
        with patch.object(N, 'word', side_effect=Stop('panne')):
            row = self.jouer('Rédige avec Ordalie un contrat de prestation de services', PiloteEcran())
        self.assertEqual((row['etat'], json.loads(row['documents'])), ('pret', []))
        self.assertIn('n’a pas pu être créé', row['reponse'])
        self.assertIn('Contrat de prestation', row['reponse'])

    def test_structure_incomplete_le_texte_fait_foi(self):
        p = PiloteEcran()
        p.blocs = lambda: REPONSE[:2]
        row = self.jouer('Rédige avec Ordalie un contrat de prestation de services', p)
        self.assertIn('1 200 € HT', xml(self.st.files[json.loads(row['documents'])[0]['chemin']]))

    def test_question_sans_document(self):
        row = self.jouer('Demande à Ordalie quel est le délai d’appel', PiloteEcran())
        self.assertEqual((row['etat'], json.loads(row['documents'])), ('pret', []))


class Navigation(B.Base if hasattr(B, 'Base') else unittest.TestCase):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)
        self.mgr = nv.manager(self.f.c)

    def demander(self, phrase):
        self.d.db.execute("INSERT INTO assistant_threads(id,matter,title,created,updated) VALUES('fil-9','DOS-001','x','2026-12-24','2026-12-24')") if not self.d.db.execute(
            "SELECT 1 FROM assistant_threads WHERE id='fil-9'").fetchone() else None
        self.d.db.commit()
        self.d.setting(N.POSTE, 9999999999)
        return N.depuis_l_agent(self.d, B.AVOCATE, 'avocat', phrase, 'DOS-001', 'fil-9')

    def test_demande_en_file_puis_resultat_dans_la_discussion(self):
        self.assertIsNone(N.depuis_l_agent(self.d, B.AVOCATE, 'avocat', 'Quel est le délai d’appel ?', 'DOS-001', 'fil-9'))
        self.assertIn('navigateur', self.demander('Va sur www.exemple.test et mets les horaires dans un document Word'))
        lances = []

        def start(owner, tache, dossier, role=''):
            s = nv.Session(self.mgr, owner, tache, dossier, role)
            lances.append(s)
            self.mgr.session = s
            return {'id': s.id}
        with patch.object(self.mgr, 'start', start):
            self.assertTrue(N.lancer_en_attente(self.f.c))
            self.assertIsNone(N.lancer_en_attente(self.f.c))                         # une séance à la fois
        s = lances[0]
        s.state, s.summary = 'termine', 'Horaires relevés.'
        s.releves133 = [{'url': 'https://www.exemple.test/', 'titre': 'Horaires', 'blocs': N.nets([{'t': 'table', 'l': [['Jour', 'Heures'], ['Lundi', '9 h - 12 h']]}])}]
        N.rapporter(self.f.c, s)
        m = self.d.db.execute("SELECT content,sources FROM assistant_messages WHERE thread_id='fil-9' ORDER BY id DESC LIMIT 1").fetchone()
        self.assertIn('Horaires relevés.', m['content'])
        self.assertIn('Document (projet).docx', m['content'])
        self.assertIn('exemple.test', m['sources'])
        chemin = next(c for c in self.st.files if 'Navigateur/Document' in c)
        self.assertIn('9 h - 12 h', xml(self.st.files[chemin]))

    def test_auteur_garde_depuis_l_historique(self):
        from agent import integration, membres5650
        with patch.object(membres5650, 'current_author', return_value=B.AVOCATE):
            integration.submit_question(self.d, 'Va sur www.exemple.test et relève les horaires', 'DOS-001')
        args = json.loads(self.d.db.execute("SELECT args FROM jobs WHERE kind='assistant_answer' ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual((args.get('demandeur'), 'auteur' in args), (B.AVOCATE, False))

    def test_serveur_sans_poste_dit(self):
        dit = N.depuis_l_agent(self.d, B.AVOCATE, 'avocat', 'Va sur www.exemple.test et relève les horaires', 'DOS-001', 'fil-9')
        self.assertIn('installée sur votre poste', dit)
        self.assertFalse(self.d.db.execute("SELECT 1 FROM sqlite_master WHERE name='navigations133'").fetchone())

    def test_arret_dit_et_redemarrage_jamais_rejoue(self):
        self.demander('Va sur www.exemple.test et relève les horaires')
        self.d.db.execute("UPDATE navigations133 SET etat='en_cours', seance='ancienne'")
        self.d.db.commit()
        self.assertIsNone(N.lancer_en_attente(self.f.c))
        self.assertEqual(self.d.db.execute('SELECT etat FROM navigations133').fetchone()[0], 'interrompue')

    def test_pause_rien_ne_part(self):
        self.demander('Va sur www.exemple.test et relève les horaires')
        self.d.setting('missions567:pause', True)
        self.assertIsNone(N.lancer_en_attente(self.f.c))
        self.assertEqual(self.d.db.execute('SELECT etat FROM navigations133').fetchone()[0], 'a_lancer')


class GestesRepetes(unittest.TestCase):
    """Une petite IA relit la même page, retape la même recherche ou écrit dans un bouton : le programme l'en empêche."""

    def setUp(self):
        from types import SimpleNamespace
        self.s = SimpleNamespace(url='https://site.test/greffe#haut')
        self.tab = SimpleNamespace(evaluate=lambda js: [['Greffe', 'https://site.test/greffe'], ['Horaires', 'https://site.test/horaires']])

    def test_relecture(self):
        from agent import navigation133 as N
        self.assertEqual(N.relecture(self.s, self.tab, 'Texte'), '')
        redite = N.relecture(self.s, self.tab, 'Texte')
        self.assertIn('- Horaires : https://site.test/horaires', redite)
        self.assertNotIn('- Greffe :', redite)                               # déjà lue
        self.assertIn('extraire', self.s.ecartes133)
        N.avance(self.s)                                                     # un vrai geste rend tous les choix
        self.assertFalse(getattr(self.s, 'ecartes133', None))
        self.assertEqual(N.relecture(self.s, self.tab, 'Texte nouveau'), '')  # la page a changé : lecture utile

    def test_saisie(self):
        from agent import navigation133 as N
        self.assertIn('Utilise « cliquer »', N.saisie_inutile(self.s, self.tab, 'button', 'Envoyer', 'bonjour'))
        self.assertEqual(N.saisie_inutile(self.s, self.tab, 'searchbox', 'Rechercher', 'clause pénale'), '')
        self.assertIn('déjà saisi', N.saisie_inutile(self.s, self.tab, 'searchbox', 'Rechercher', ' Clause  pénale'))
        self.assertEqual(N.saisie_inutile(self.s, self.tab, 'searchbox', 'Rechercher', 'bail'), '')
        self.assertIn('cliquer', N.choix_impossible(self.s, 'link', 'Décision'))
        self.assertEqual(N.choix_impossible(self.s, 'combobox', 'Chambre'), '')

    def test_schema_sans_le_geste(self):
        from agent import navigateur5673 as nv, navigateur56109 as NA, navigation133 as N
        noms = lambda x: [b['properties']['action']['const'] for b in x['oneOf']]
        self.assertNotIn('extraire', noms(N.sans_gestes(NA.schema_action(), {'extraire'})))
        self.assertIn('extraire', noms(NA.schema_action()))
        self.assertNotIn('saisir', N.sans_gestes(nv.SCHEMA, {'saisir'})['properties']['action']['enum'])
        self.assertIn('saisir', nv.SCHEMA['properties']['action']['enum'])   # l'original reste entier
        self.assertIs(N.sans_gestes(nv.SCHEMA, ()), nv.SCHEMA)

    def test_l_avocat_n_est_derange_que_pour_une_decision(self):
        from agent import navigation133 as N
        self.assertIn('Horaires', N.suite_evidente(self.s, self.tab, 'La page ne le dit pas. Souhaitez-vous que je consulte une autre page ?'))
        self.assertIn('demander', self.s.ecartes133)
        for t in ('Voulez-vous que je cherche après vous être connecté ?', 'Dois-je envoyer cette question ?', 'Puis-je consulter un autre site ?',
                  'Souhaitez-vous que je consulte puis télécharge la pièce ?', 'Quelle procédure retenez-vous ?'):
            self.assertEqual(N.suite_evidente(self.s, self.tab, t), '', t)
        self.assertTrue(N.fausse_question('La page montre un lien. Il faut cliquer sur le lien des horaires.'))
        self.assertFalse(N.fausse_question('Il faut saisir votre mot de passe.'))


if __name__ == '__main__':
    unittest.main()

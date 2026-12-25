"""5.6.134 : le troisième jeu d'essai fictif, réservé à un jugement unique, est déterministe, complet et honnête (aucune recherche n'est lancée ici)."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import time
import unicodedata
import unittest
from unittest import mock

RACINE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('jeu_essai134', RACINE / 'scripts' / 'jeu_essai134.py')
jeu134 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jeu134)
jeu133, jeu132 = jeu134.jeu133, jeu134.outils

DOSSIERS = ('DOS-N01', 'DOS-N02', 'DOS-N03', 'DOS-N04')
ROLES = {'règle', 'exception', 'avenant', 'preuve', 'contradiction'}
CLES = {'id', 'dossier', 'genre', 'moitie', 'nature_cas', 'langue', 'langue_question', 'formulation', 'question', 'attendus', 'passage', 'page'}


def plat(texte):
    """Minuscules, sans accents, espaces simples : pour comparer sans se laisser tromper par la casse ou un retour à la ligne."""
    texte = unicodedata.normalize('NFD', texte.replace('’', "'").lower())
    return ' '.join(''.join(c for c in texte if not unicodedata.combining(c)).split())


def pages(texte):
    """Pages numérotées ; une pièce sans pagination (courriel, note) est rendue sous la clé ``None``."""
    morceaux = re.split(r'(?m)^\[Page (\d+)\]$', texte)
    return {int(n): corps for n, corps in zip(morceaux[1::2], morceaux[2::2])} or {None: texte}


def racines(texte):
    return {m[:5] for m in re.findall(r'[a-z]{5,}', plat(texte))}


class Corpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        depart = time.perf_counter()
        cls.jeu = jeu134.generer()
        cls.duree = time.perf_counter() - depart
        cls.docs = {d['chemin']: d for d in cls.jeu['documents']}
        cls.pages = {c: pages(d['texte']) for c, d in cls.docs.items()}
        cls.longs = {c for c, p in cls.pages.items() if len(p) >= 30}
        cls.questions = cls.jeu['questions']
        cls.genres = {g: [q for q in cls.questions if q['genre'] == g] for g in ('longue', 'courte', 'plusieurs', 'sans_reponse')}
        cls.simples = cls.genres['longue'] + cls.genres['courte']
        cls.plats = {d: [(c, plat(x['texte'])) for c, x in cls.docs.items() if x['dossier'] == d] for d in DOSSIERS}

    def _verifier_passage(self, repere, chemin, passage, page):
        """Le passage tient sur une ligne de la page annoncée, et n'existe nulle part ailleurs dans la pièce."""
        self.assertIn(chemin, self.docs, repere)
        self.assertGreaterEqual(len(passage), 30, repere)
        self.assertTrue(any(passage in ligne for ligne in self.pages[chemin][page].split('\n')), (repere, 'passage absent ou coupé'))
        self.assertEqual(plat(self.docs[chemin]['texte']).count(plat(passage)), 1, repere)

    def test_deterministe_et_rapide(self):
        self.assertEqual(json.dumps(self.jeu, ensure_ascii=False), json.dumps(jeu134.generer(), ensure_ascii=False))
        self.assertLess(self.duree, 30)

    def test_meme_format_que_le_jeu_precedent(self):
        ancien = jeu133.generer(0.1)
        self.assertEqual(set(self.jeu), set(ancien))
        self.assertEqual(set(self.jeu['decisions']), set(ancien['decisions']))
        self.assertEqual(set(self.jeu['dossiers'][0]), set(ancien['dossiers'][0]))
        for d in self.jeu['documents']:
            self.assertEqual(set(d), set(ancien['documents'][0]))
            self.assertIn(d['nature'], ('document', 'email_received', 'email_sent'))
            self.assertRegex(d['date'], r'^\d{4}-\d\d-\d\d$')
            self.assertTrue(d['chemin'].startswith('/Dossiers/%s/' % d['dossier']))
        self.assertEqual(len(self.docs), len(self.jeu['documents']), 'deux pièces portent le même chemin')
        for q in self.questions:
            self.assertLessEqual(CLES | {'interdits', 'piege', 'memoire_attendue'}, set(q))
            self.assertLessEqual(set(q['interdits']), set(self.docs), q['id'])
            self.assertFalse(set(q['interdits']) & set(q['attendus']), q['id'])
        self.assertEqual(len({q['id'] for q in self.questions}), len(self.questions))
        self.assertEqual(len({plat(q['question']) for q in self.questions}), len(self.questions))
        self.assertLessEqual(set(self.jeu['decisions']['pieces_ecartees']), set(self.docs))

    def test_volumes(self):
        self.assertEqual(Counter(d['dossier'] for d in self.jeu['documents']), dict.fromkeys(DOSSIERS, 100))
        self.assertEqual(len(self.longs), 25)
        self.assertTrue(all(30 <= len(self.pages[c]) <= 120 for c in self.longs))
        self.assertEqual(sum(jeu134.MARQUE_OCR in self.docs[c]['texte'] for c in self.longs), 2)
        self.assertEqual(Counter(d.get('langue', 'fr') for d in jeu134.LONGS), {'fr': 21, 'en': 1, 'de': 1, 'es': 1, 'fi': 1})

    def test_mise_en_page(self):
        for chemin, d in self.docs.items():
            numeros = [n for n in self.pages[chemin] if n]
            self.assertEqual(numeros, list(range(1, len(numeros) + 1)), chemin)
            if jeu134.MARQUE_OCR in d['texte']:
                for corps in self.pages[chemin].values():
                    self.assertTrue(corps.startswith('\n' + jeu134.MARQUE_OCR + '\n'), chemin)
            self.assertNotIn('\x00', d['texte'])
            self.assertNotRegex(d['texte'], r'\{\w+\}|\[[^\[\]]*\|')

    def test_nombre_de_questions(self):
        self.assertEqual({g: len(q) for g, q in self.genres.items()}, {'longue': 45, 'courte': 15, 'plusieurs': 20, 'sans_reponse': 6})
        self.assertEqual(len(self.questions), 86)
        self.assertEqual({q['moitie'] for q in self.questions}, {'jugement'})
        for dossier in DOSSIERS:
            self.assertGreaterEqual(sum(q['dossier'] == dossier for q in self.simples), 14)
            self.assertEqual(sum(q['dossier'] == dossier for q in self.genres['plusieurs']), 5)

    def test_langues(self):
        langues = {jeu134._chemin(d): d.get('langue', 'fr') for d in jeu134.LONGS}
        for q in self.simples + self.genres['plusieurs']:
            self.assertEqual(langues.get(q['attendus'][0], 'fr'), q['langue'], q['id'])
            self.assertIn(q['langue_question'], ('fr', q['langue']), q['id'])
        etrangeres = [q for q in self.simples if q['langue'] != 'fr']
        self.assertTrue(10 <= len(etrangeres) <= 14, len(etrangeres))
        self.assertEqual({q['langue'] for q in etrangeres}, {'en', 'de', 'es', 'fi'})
        self.assertGreaterEqual(len({q['attendus'][0] for q in etrangeres if q['langue_question'] == 'fr'}), 3)

    def test_passage_unique_dans_la_piece_et_a_la_page(self):
        for q in self.simples:
            self.assertEqual(len(q['attendus']), 1, q['id'])
            self.assertEqual(q['attendus'][0] in self.longs, q['genre'] == 'longue', q['id'])
            self.assertEqual(q['page'] is None, None in self.pages[q['attendus'][0]], q['id'])
            self._verifier_passage(q['id'], q['attendus'][0], q['passage'], q['page'])

    def test_passage_nulle_part_ailleurs_dans_le_dossier(self):
        for q in self.simples:
            self.assertEqual([c for c, t in self.plats[q['dossier']] if c not in q['attendus'] and plat(q['passage']) in t], [], q['id'])

    def test_plusieurs_passages_indispensables(self):
        for q in self.genres['plusieurs']:
            lot = q['indispensables']
            self.assertTrue(2 <= len(lot) <= 4, q['id'])
            self.assertEqual((q['attendus'], q['passage'], q['page']), ([lot[0]['document']], lot[0]['passage'], lot[0]['page']), q['id'])
            self.assertEqual(len({(i['document'], i['passage']) for i in lot}), len(lot), q['id'])
            for i in lot:
                self.assertEqual(set(i), {'document', 'passage', 'page', 'role'}, q['id'])
                self.assertIn(i['role'], ROLES, q['id'])
                self.assertTrue(i['document'].startswith('/Dossiers/%s/' % q['dossier']), q['id'])
                self._verifier_passage(q['id'], i['document'], i['passage'], i['page'])
        self.assertEqual({i['role'] for q in self.genres['plusieurs'] for i in q['indispensables']}, ROLES)
        self.assertGreaterEqual(sum(len({i['document'] for i in q['indispensables']}) > 1 for q in self.genres['plusieurs']), 18)

    def test_scan_lisible_autour_d_un_bruit_reel(self):
        with mock.patch.object(jeu132, '_bruiter', lambda lignes, hasard: list(lignes)):
            propre = {d['chemin']: d['texte'] for d in jeu134.generer()['documents']}
        scans = [c for c in self.longs if jeu134.MARQUE_OCR in self.docs[c]['texte']]
        for chemin in scans:
            abimes = Counter(self.docs[chemin]['texte'].split()) - Counter(propre[chemin].split())
            self.assertGreater(sum(abimes.values()), 0.05 * len(propre[chemin].split()), chemin)
        self.assertEqual({q['attendus'][0] for q in self.simples if q['nature_cas'] == 'scan'}, set(scans))

    def test_deux_pieces_en_deux_versions(self):
        """Deux versions ne diffèrent que par la page de garde et trois pages ; chaque question simple dit laquelle elle vise."""
        paires = {}
        for d in jeu134.LONGS:
            if d.get('jumeau'):
                paires.setdefault(d['jumeau'], []).append(jeu134._chemin(d))
        self.assertEqual([len(p) for p in paires.values()], [2, 2])
        autres = {}
        for a, b in paires.values():
            differentes = [n for n in self.pages[a] if self.pages[a][n] != self.pages[b][n]]
            self.assertEqual((differentes[0], len(differentes)), (1, 4), a)
            autres[a], autres[b] = (b, differentes), (a, differentes)
        visees = [q for q in self.simples if q['attendus'][0] in autres]
        self.assertEqual(len(visees), 4)
        for q in visees:
            autre, differentes = autres[q['attendus'][0]]
            self.assertEqual((q['nature_cas'], q['interdits']), ('versions', [autre]), q['id'])
            self.assertIn(q['page'], differentes, q['id'])
            self.assertRegex(plat(q['question']), r'version|premier projet', q['id'])

    def test_deux_tiers_avec_d_autres_mots(self):
        reformulees = [q for q in self.simples if q['formulation'] == 'reformulee']
        self.assertTrue(0.6 <= len(reformulees) / len(self.simples) <= 0.72, len(reformulees))
        for q in self.simples:
            communs = racines(q['question']) & racines(q['passage'])
            if q['formulation'] == 'reformulee':
                self.assertLessEqual(len(communs), 1, (q['id'], communs))
            else:
                self.assertEqual(q['formulation'], 'reprise', q['id'])
                self.assertGreaterEqual(len(communs), 1, q['id'])

    def test_reponses_reparties_dans_les_documents(self):
        tiers = Counter(min(2, 3 * (q['page'] - 1) // len(self.pages[q['attendus'][0]])) for q in self.genres['longue'])
        for rang in range(3):
            self.assertGreaterEqual(tiers[rang], 9, tiers)

    def test_une_reponse_ne_se_repere_pas_a_sa_mise_en_page(self):
        """Dans les longues pièces, les lignes gardées entières sans porter de réponse sont bien plus nombreuses que les réponses."""
        attendus = {(c, q['passage']) for q in self.simples for c in q['attendus']} | {(i['document'], i['passage']) for q in self.genres['plusieurs'] for i in q['indispensables']}
        longues = [(c, ligne) for c in self.longs for ligne in self.docs[c]['texte'].split('\n') if len(ligne) > jeu132.LARGEUR]
        porteuses = sum(any(c == chemin and passage in ligne for chemin, passage in attendus) for c, ligne in longues)
        self.assertGreater(len(longues) - porteuses, 4 * porteuses)

    def test_sans_reponse_vraiment_sans_reponse(self):
        """Contrôle sur les textes bruités et sur les mêmes textes sans bruit de lecture."""
        with mock.patch.object(jeu132, '_bruiter', lambda lignes, hasard: list(lignes)):
            propre = jeu134.generer()
        for q in self.genres['sans_reponse']:
            self.assertEqual((q['attendus'], q['passage'], q['page'], q['interdits']), ([], '', None, []))
            self.assertNotIn('indispensables', q)
            motif = re.compile(r'\b(?:%s)\b' % '|'.join(re.escape(plat(m)) for m in q['mots_absents']))
            for documents in (self.jeu['documents'], propre['documents']):
                self.assertEqual([d['chemin'] for d in documents if d['dossier'] == q['dossier'] and motif.search(plat(d['texte']))], [], q['id'])

    def test_remplissage_varie(self):
        for chemin in self.longs:
            phrases = Counter(p for corps in self.pages[chemin].values() for p in re.split(r'(?<=[.]) ', ' '.join(corps.split())) if len(p.split()) >= 8)
            self.assertLessEqual(max(phrases.values()), 3, (chemin, phrases.most_common(1)))
        self.assertEqual(max(Counter(d['texte'] for d in self.jeu['documents']).values()), 1)

    def test_rien_de_commun_avec_les_jeux_precedents(self):
        nouveau = plat(' '.join(d['texte'] + ' ' + d['chemin'] for d in self.jeu['documents']))
        for ancien in (jeu132.generer(), jeu133.generer()):
            texte = plat(' '.join([d['texte'] + ' ' + d['chemin'] for d in ancien['documents']] + [d['nom'] + ' ' + d['client'] for d in ancien['dossiers']]))
            for nom in jeu134.NOMS_PROPRES:
                self.assertNotIn(plat(nom), texte, nom)
                self.assertIn(plat(nom), nouveau, '%s : nom déclaré mais absent du jeu' % nom)
            self.assertFalse({plat(q['question']) for q in ancien['questions']} & {plat(q['question']) for q in self.questions})
            faits = {plat(i['passage']) for q in self.genres['plusieurs'] for i in q['indispensables']} | {plat(q['passage']) for q in self.simples}
            self.assertEqual([f for f in faits if f in texte], [])

    def test_aucune_donnee_reelle(self):
        for d in self.jeu['documents']:
            for domaine in re.findall(r'@([\w.-]+)', d['texte']):
                self.assertTrue(domaine.endswith('.test'), (d['chemin'], domaine))
            self.assertNotRegex(d['texte'], r'https?://|www\.')
            self.assertNotRegex(d['texte'], r'\b0[1-9](?:[ .]?\d\d){4}\b')                 # numéros de téléphone
            self.assertNotRegex(d['texte'], r'\b[1-9]\d{2} \d{3} \d{3} (?:RCS|\d{5}\b)')   # SIREN ou SIRET plausible
            self.assertNotRegex(plat(d['texte']), r'intelligence artificielle|\bia\b|chatbot|modele de langage')

    def test_echelle(self):
        petit = jeu134.generer(0.2)
        self.assertLess(len(petit['documents']), 200)
        docs = {d['chemin']: d['texte'] for d in petit['documents']}
        for q in petit['questions']:
            for chemin in q['attendus']:
                self.assertIn(q['passage'], pages(docs[chemin])[q['page']], q['id'])
        with self.assertRaises(ValueError):
            jeu134.generer(0)


if __name__ == '__main__':
    unittest.main()

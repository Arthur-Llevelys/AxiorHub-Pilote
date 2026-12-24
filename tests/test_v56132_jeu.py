"""5.6.132 (lot RE) : le jeu d'essai fictif « longs documents » est déterministe, complet et honnête (aucune recherche n'est lancée ici)."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import unicodedata
import unittest

RACINE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('jeu_essai132', RACINE / 'scripts' / 'jeu_essai132.py')
jeu132 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jeu132)

PAR_MOITIE = {'reformulee': 33, 'longue': 15, 'scan': 10, 'exacte': 13, 'sans_reponse': 10}
CLES_CAS = {'id', 'dossier', 'question', 'attendus', 'passage', 'piege', 'interdits', 'memoire_attendue'}


def plat(texte):
    """Minuscules, sans accents, espaces simples : pour comparer sans se laisser tromper par la casse ou un retour à la ligne."""
    texte = unicodedata.normalize('NFD', texte.replace('’', "'").lower())
    return ' '.join(''.join(c for c in texte if not unicodedata.combining(c)).split())


def pages(texte):
    morceaux = re.split(r'(?m)^\[Page (\d+)\]$', texte)
    return {int(n): corps for n, corps in zip(morceaux[1::2], morceaux[2::2])}


def racines(texte):
    return {m[:5] for m in re.findall(r'[a-z]{5,}', plat(texte))}


class Jeu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jeu = jeu132.generer()
        cls.docs = {d['chemin']: d for d in cls.jeu['documents']}
        cls.questions = cls.jeu['questions']
        cls.avec = [q for q in cls.questions if q['genre'] != 'sans_reponse']
        cls.plats = {d: [(c, plat(x['texte'])) for c, x in cls.docs.items() if x['dossier'] == d] for d in ('DOS-L01', 'DOS-L02', 'DOS-L03')}

    def test_deterministe(self):
        self.assertEqual(json.dumps(self.jeu, ensure_ascii=False), json.dumps(jeu132.generer(), ensure_ascii=False))

    def test_format_du_banc(self):
        ancien = json.loads((RACINE / 'tests' / 'data' / 'recherche5695' / 'cas.json').read_text(encoding='utf-8'))
        self.assertLessEqual(set(ancien), set(self.jeu))
        self.assertEqual(set(ancien['decisions']), set(self.jeu['decisions']))
        natures = {d['nature'] for d in ancien['documents']}
        for d in self.jeu['documents']:
            self.assertEqual(set(d), {'dossier', 'chemin', 'nature', 'date', 'texte'})
            self.assertIn(d['nature'], natures)
            self.assertRegex(d['date'], r'^\d{4}-\d\d-\d\d$')
            self.assertTrue(d['chemin'].startswith('/Dossiers/%s/' % d['dossier']))
        self.assertEqual(len(self.docs), len(self.jeu['documents']), 'deux pièces portent le même chemin')
        for q in self.questions:
            self.assertLessEqual(CLES_CAS | {'page', 'genre', 'moitie'}, set(q))
        self.assertEqual(len({q['id'] for q in self.questions}), len(self.questions))
        self.assertEqual(len({plat(q['question']) for q in self.questions}), len(self.questions))

    def test_volumes(self):
        self.assertEqual(Counter(d['dossier'] for d in self.jeu['documents']), {'DOS-L01': 300, 'DOS-L02': 300, 'DOS-L03': 300})
        longs = sorted(n for n in (len(pages(d['texte'])) for d in self.jeu['documents']) if n >= 40)
        self.assertEqual(longs, [40, 44, 48, 54, 62, 75, 86, 90, 120, 150])
        scans = Counter(d['dossier'] for d in self.jeu['documents'] if jeu132.MARQUE_OCR in d['texte'])
        self.assertEqual(scans, {'DOS-L01': 30, 'DOS-L02': 30, 'DOS-L03': 30})

    def test_pages_numerotees_et_scans_marques(self):
        for d in self.jeu['documents']:
            numeros = list(pages(d['texte']))
            self.assertEqual(numeros, list(range(1, len(numeros) + 1)), d['chemin'])
            if numeros:
                self.assertTrue(d['texte'].startswith('[Page 1]\n'), d['chemin'])
            if jeu132.MARQUE_OCR in d['texte']:
                for corps in pages(d['texte']).values():
                    self.assertTrue(corps.startswith('\n' + jeu132.MARQUE_OCR + '\n'), d['chemin'])
            self.assertNotIn('\x00', d['texte'])
            self.assertNotRegex(d['texte'], r'\{\w+\}|\[[^\[\]]*\|')

    def test_comptes_par_genre_et_moitie(self):
        for moitie in ('reglage', 'jugement'):
            lot = [q for q in self.questions if q['moitie'] == moitie]
            self.assertEqual(Counter(q['genre'] for q in lot), PAR_MOITIE)
            self.assertEqual({q['dossier'] for q in lot}, {'DOS-L01', 'DOS-L02', 'DOS-L03'})

    def test_passage_dans_la_piece_et_a_la_page(self):
        for q in self.avec:
            self.assertTrue(q['attendus'] and len(q['passage']) >= 12, q['id'])
            for chemin in q['attendus']:
                texte = self.docs[chemin]['texte']
                self.assertTrue(any(q['passage'] in ligne for ligne in texte.split('\n')), (q['id'], 'passage absent ou coupé'))
                trouvees = [n for n, corps in pages(texte).items() if plat(q['passage']) in plat(corps)]
                self.assertEqual(trouvees, [q['page']] if q['page'] else [], q['id'])
                self.assertEqual(q['page'] is None, not pages(texte), q['id'])

    def test_passage_nulle_part_ailleurs(self):
        for q in self.avec:
            passage = plat(q['passage'])
            ailleurs = [c for c, t in self.plats[q['dossier']] if c not in q['attendus'] and passage in t]
            self.assertEqual(ailleurs, [], q['id'])

    def test_genres_coherents(self):
        for q in self.avec:
            for chemin in q['attendus']:
                texte = self.docs[chemin]['texte']
                self.assertEqual(q['genre'] == 'scan', jeu132.MARQUE_OCR in texte, q['id'])
                self.assertEqual(q['genre'] == 'longue', len(pages(texte)) >= 40, q['id'])
        ecartees = set(self.jeu['decisions']['pieces_ecartees'])
        for q in self.questions:
            self.assertLessEqual(set(q['interdits']), set(self.docs), q['id'])
            self.assertFalse(set(q['attendus']) & (ecartees | set(q['interdits'])), q['id'])
        self.assertLessEqual(ecartees, set(self.docs))

    def test_reformulations_vraiment_reformulees(self):
        for q in self.questions:
            if q['genre'] == 'reformulee':
                self.assertLessEqual(len(racines(q['question']) & racines(q['passage'])), 1, (q['id'], q['question']))

    def test_moities_independantes(self):
        """Hors longs documents, aucune pièce ne sert aux deux moitiés : régler sur l'une n'apprend rien sur l'autre."""
        lots = {m: {c for q in self.avec if q['moitie'] == m and q['genre'] != 'longue' for c in q['attendus']} for m in ('reglage', 'jugement')}
        self.assertFalse(lots['reglage'] & lots['jugement'])

    def test_sans_reponse_vraiment_sans_reponse(self):
        for q in self.questions:
            if q['genre'] == 'sans_reponse':
                self.assertEqual((q['attendus'], q['passage'], q['page']), ([], '', None))
                self.assertTrue(q['mots_absents'], q['id'])
                motif = re.compile(r'\b(?:%s)\b' % '|'.join(re.escape(plat(m)) for m in q['mots_absents']))
                self.assertEqual([(c, motif.search(t).group()) for c, t in self.plats[q['dossier']] if motif.search(t)], [], q['id'])

    def test_remplissage_varie(self):
        """Pas de phrase de remplissage recopiée : dans les longs documents, une phrase d'au moins huit mots ne revient jamais."""
        for d in self.jeu['documents']:
            if len(pages(d['texte'])) >= 40:
                phrases = Counter(p for corps in pages(d['texte']).values() for p in re.split(r'(?<=[.]) ', ' '.join(corps.split())) if len(p.split()) >= 8)
                self.assertLessEqual(max(phrases.values()), 3, (d['chemin'], phrases.most_common(1)))
        textes = Counter(d['texte'] for d in self.jeu['documents'])
        self.assertEqual(max(textes.values()), 1)

    def test_bruit_de_lecture(self):
        """Les scans sont bruités mais lisibles : une part des mots, jamais la majorité, et aucun chiffre changé."""
        for _, chemin, _, _, forme, texte in jeu132.PIECES:
            if forme == 'scan':
                complet = next(c for c in self.docs if c.endswith('/' + chemin))
                lu = self.docs[complet]['texte'].split(jeu132.MARQUE_OCR + '\n', 1)[1]
                propres, lus = Counter(texte.split()), Counter(lu.split())
                gardes = sum((propres & lus).values()) / sum(propres.values())
                self.assertTrue(0.6 <= gardes < 1.0, (chemin, gardes))
                self.assertLessEqual(Counter(m for m in texte.split() if m.isdigit()), lus, chemin)

    def test_aucune_donnee_reelle(self):
        for d in self.jeu['documents']:
            for domaine in re.findall(r'@([\w.-]+)', d['texte']):
                self.assertTrue(domaine.endswith('.test'), (d['chemin'], domaine))
            self.assertNotRegex(d['texte'], r'https?://|www\.')
            self.assertNotRegex(d['texte'], r'\b0[1-9](?:[ .]?\d\d){4}\b')      # numéros de téléphone
            self.assertNotRegex(d['texte'], r'\b[1-9]\d{2} \d{3} \d{3} (?:RCS|\d{5}\b)')   # SIREN ou SIRET plausible

    def test_echelle(self):
        petit = jeu132.generer(0.2)
        self.assertLess(len(petit['documents']), 500)
        docs = {d['chemin']: d['texte'] for d in petit['documents']}
        for q in petit['questions']:
            for chemin in q['attendus']:
                self.assertIn(q['passage'], pages(docs[chemin])[q['page']] if q['page'] else docs[chemin], q['id'])
        with self.assertRaises(ValueError):
            jeu132.generer(0)


if __name__ == '__main__':
    unittest.main()

"""5.6.133 : le second jeu d'essai fictif, réservé au jugement final, est déterministe, complet et honnête (aucune recherche n'est lancée ici)."""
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
_spec = importlib.util.spec_from_file_location('jeu_essai133', RACINE / 'scripts' / 'jeu_essai133.py')
jeu133 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jeu133)
jeu132 = jeu133.outils

DOSSIERS = ('DOS-M01', 'DOS-M02', 'DOS-M03', 'DOS-M04')
NATURES = {'scan', 'annexe', 'tableau', 'conclusions', 'versions', 'expertise', 'contrat'}
CLES_CAS = {'id', 'dossier', 'question', 'attendus', 'passage', 'piege', 'interdits', 'memoire_attendue', 'page', 'genre', 'moitie'}
# Mots du vocabulaire courant écrits en capitales dans les deux jeux (titres, forme sociale) : ce ne sont pas des noms propres.
MOTS_COMMUNS = {'condamner', 'imprimerie', 'manquements', 'recapitulatives', 'saint', 'sarl'}


def plat(texte):
    """Minuscules, sans accents, espaces simples : pour comparer sans se laisser tromper par la casse ou un retour à la ligne."""
    texte = unicodedata.normalize('NFD', texte.replace('’', "'").lower())
    return ' '.join(''.join(c for c in texte if not unicodedata.combining(c)).split())


def pages(texte):
    morceaux = re.split(r'(?m)^\[Page (\d+)\]$', texte)
    return {int(n): corps for n, corps in zip(morceaux[1::2], morceaux[2::2])}


def racines(texte):
    return {m[:5] for m in re.findall(r'[a-z]{5,}', plat(texte))}


def noms_propres(jeu):
    """Mots à majuscule, en cours de phrase ou tout en capitales, que le jeu n'écrit jamais en minuscules (adresses exclues)."""
    texte = '\n'.join([d['texte'] for d in jeu['documents'] if jeu133.MARQUE_OCR not in d['texte']] + [d['nom'] + ' ' + d['client'] for d in jeu['dossiers']])
    texte = re.sub(r'<[^>]*>|\S+@\S+', ' ', texte)
    minuscules = {plat(m) for m in re.findall(r'\b[a-zà-öø-ÿœ]{3,}', texte)}
    candidats = re.findall(r"(?<=[a-zà-ÿ,'’] )[A-ZÀ-Ý][\w]{3,}|(?<=[dl]['’])[A-ZÀ-Ý]\w{3,}|\b[A-ZÀ-Ý]{4,}\b", texte)
    return {plat(m) for m in candidats} - minuscules


class Jeu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        depart = time.perf_counter()
        cls.jeu = jeu133.generer()
        cls.duree = time.perf_counter() - depart
        cls.docs = {d['chemin']: d for d in cls.jeu['documents']}
        cls.pages = {c: pages(d['texte']) for c, d in cls.docs.items()}
        cls.longs = {c for c, p in cls.pages.items() if len(p) >= 30}
        cls.questions = cls.jeu['questions']
        cls.avec = [q for q in cls.questions if q['genre'] == 'longue']
        cls.sans = [q for q in cls.questions if q['genre'] == 'sans_reponse']
        cls.plats = {d: [(c, plat(x['texte'])) for c, x in cls.docs.items() if x['dossier'] == d] for d in DOSSIERS}

    def test_deterministe_et_rapide(self):
        self.assertEqual(json.dumps(self.jeu, ensure_ascii=False), json.dumps(jeu133.generer(), ensure_ascii=False))
        self.assertLess(self.duree, 30)

    def test_meme_format_que_l_ancien_jeu(self):
        ancien = jeu132.generer(0.1)
        self.assertEqual(set(self.jeu), set(ancien))
        self.assertEqual(set(self.jeu['decisions']), set(ancien['decisions']))
        self.assertEqual(set(self.jeu['dossiers'][0]), set(ancien['dossiers'][0]))
        natures = {d['nature'] for d in ancien['documents']}
        for d in self.jeu['documents']:
            self.assertEqual(set(d), set(ancien['documents'][0]))
            self.assertIn(d['nature'], natures)
            self.assertRegex(d['date'], r'^\d{4}-\d\d-\d\d$')
            self.assertTrue(d['chemin'].startswith('/Dossiers/%s/' % d['dossier']))
        self.assertEqual(len(self.docs), len(self.jeu['documents']), 'deux pièces portent le même chemin')
        for q in self.questions:
            self.assertLessEqual(CLES_CAS | {'nature_cas', 'langue', 'langue_question', 'formulation'}, set(q))
        self.assertEqual(len({q['id'] for q in self.questions}), len(self.questions))
        self.assertEqual(len({plat(q['question']) for q in self.questions}), len(self.questions))

    def test_volumes(self):
        self.assertEqual(Counter(d['dossier'] for d in self.jeu['documents']), dict.fromkeys(DOSSIERS, 120))
        self.assertEqual(len(self.longs), 25)
        self.assertTrue(all(30 <= len(self.pages[c]) <= 150 for c in self.longs))
        self.assertEqual(sum(jeu133.MARQUE_OCR in self.docs[c]['texte'] for c in self.longs), 5)
        self.assertEqual(Counter(d.get('langue', 'fr') for d in jeu133.LONGS), {'fr': 20, 'en': 2, 'de': 1, 'es': 1, 'fi': 1})

    def test_pages_numerotees_et_scans_marques(self):
        for chemin, d in self.docs.items():
            numeros = list(self.pages[chemin])
            self.assertEqual(numeros, list(range(1, len(numeros) + 1)), chemin)
            if jeu133.MARQUE_OCR in d['texte']:
                for corps in self.pages[chemin].values():
                    self.assertTrue(corps.startswith('\n' + jeu133.MARQUE_OCR + '\n'), chemin)
            self.assertNotIn('\x00', d['texte'])
            self.assertNotRegex(d['texte'], r'\{\w+\}|\[[^\[\]]*\|')

    def test_comptes_des_questions(self):
        self.assertEqual({q['moitie'] for q in self.questions}, {'jugement'})
        self.assertEqual(len(self.avec) + len(self.sans), len(self.questions))
        self.assertGreaterEqual(len(self.avec), 64)
        self.assertGreaterEqual(len(self.sans), 32)
        self.assertEqual({q['nature_cas'] for q in self.avec}, NATURES)
        self.assertGreaterEqual(min(Counter(q['nature_cas'] for q in self.avec).values()), 5)
        langues = Counter(q['langue'] for q in self.avec)
        self.assertEqual(set(langues), {'fr', 'en', 'de', 'es', 'fi'})
        for langue in ('en', 'de', 'es', 'fi'):       # six questions au moins posées dans la langue de la pièce, plus quelques-unes en français
            self.assertGreaterEqual(sum(q['langue'] == q['langue_question'] == langue for q in self.avec), 6, langue)
        self.assertGreater(langues['fr'], len(self.avec) / 2)
        for dossier in DOSSIERS:
            self.assertGreaterEqual(sum(q['dossier'] == dossier for q in self.avec), 16)
            self.assertGreaterEqual(sum(q['dossier'] == dossier for q in self.sans), 8)

    def test_langue_annoncee(self):
        langues = {jeu133._chemin(d): d.get('langue', 'fr') for d in jeu133.LONGS}
        for q in self.avec:
            self.assertEqual({langues[c] for c in q['attendus']}, {q['langue']}, q['id'])
            self.assertIn(q['langue_question'], ('fr', q['langue']), q['id'])

    def test_passage_dans_la_piece_et_a_la_page(self):
        for q in self.avec:
            self.assertTrue(q['attendus'] and len(q['passage']) >= 12, q['id'])
            for chemin in q['attendus']:
                self.assertIn(chemin, self.longs, q['id'])
                self.assertTrue(any(q['passage'] in ligne for ligne in self.pages[chemin][q['page']].split('\n')), (q['id'], 'passage absent ou coupé'))
                self.assertEqual([n for n, corps in self.pages[chemin].items() if plat(q['passage']) in plat(corps)], [q['page']], q['id'])
                self.assertEqual(plat(self.pages[chemin][q['page']]).count(plat(q['passage'])), 1, q['id'])

    def test_passage_nulle_part_ailleurs(self):
        for q in self.avec:
            passage = plat(q['passage'])
            self.assertEqual([c for c, t in self.plats[q['dossier']] if c not in q['attendus'] and passage in t], [], q['id'])

    def test_natures_coherentes(self):
        ecartees = set(self.jeu['decisions']['pieces_ecartees'])
        self.assertLessEqual(ecartees, set(self.docs))
        for q in self.avec:
            texte = self.docs[q['attendus'][0]]['texte']
            if q['nature_cas'] == 'scan':
                self.assertIn(jeu133.MARQUE_OCR, texte, q['id'])
            if q['nature_cas'] == 'tableau':
                self.assertIn(' | ', q['passage'], q['id'])
            if q['nature_cas'] == 'annexe':
                self.assertRegex(plat(self.pages[q['attendus'][0]][q['page']]), r'\b(?:annexe|anexo|schedule|anlage|liite|endorsement) \w+\. ', q['id'])
            self.assertLessEqual(set(q['interdits']), set(self.docs), q['id'])
            self.assertFalse(set(q['attendus']) & (ecartees | set(q['interdits'])), q['id'])

    def test_versions_successives(self):
        """Deux versions d'une pièce ne diffèrent que par la page de garde et trois pages ; chaque question dit laquelle elle vise."""
        paires = {}
        for d in jeu133.LONGS:
            if d.get('jumeau'):
                paires.setdefault(d['jumeau'], []).append(jeu133._chemin(d))
        self.assertEqual({len(p) for p in paires.values()}, {2})
        self.assertEqual(len(paires), 3)
        changees = {}
        for a, b in paires.values():
            differentes = [n for n in self.pages[a] if self.pages[a][n] != self.pages[b][n]]
            self.assertEqual((differentes[0], len(differentes)), (1, 4), a)
            changees[a], changees[b] = (b, differentes), (a, differentes)
        for q in self.avec:
            if q['attendus'][0] in changees:
                autre, differentes = changees[q['attendus'][0]]
                self.assertEqual(q['nature_cas'], 'versions', q['id'])
                self.assertIn(q['page'], differentes, q['id'])
                self.assertIn(autre, q['interdits'], q['id'])
                self.assertRegex(plat(q['question']), r'version|premier projet', q['id'])

    def test_reponses_reparties_dans_les_documents(self):
        tiers = Counter(min(2, 3 * (q['page'] - 1) // len(self.pages[q['attendus'][0]])) for q in self.avec)
        for rang in range(3):
            self.assertGreaterEqual(tiers[rang], len(self.avec) * 0.2, tiers)

    def test_un_tiers_avec_les_mots_de_la_piece(self):
        reprises = sum(q['formulation'] == 'reprise' for q in self.avec) / len(self.avec)
        self.assertTrue(0.25 <= reprises <= 0.40, reprises)
        for q in self.avec:
            self.assertIn(q['formulation'], ('reprise', 'reformulee'))
            if q['formulation'] == 'reformulee':
                self.assertLessEqual(len(racines(q['question']) & racines(q['passage'])), 1, (q['id'], q['question']))
            else:
                page = racines(self.pages[q['attendus'][0]][q['page']])
                self.assertGreaterEqual(len(racines(q['question']) & page), 1, (q['id'], q['question']))

    def test_sans_reponse_vraiment_sans_reponse(self):
        for q in self.sans:
            self.assertEqual((q['attendus'], q['passage'], q['page'], q['interdits']), ([], '', None, []))
            self.assertTrue(q['mots_absents'], q['id'])
            motif = re.compile(r'\b(?:%s)\b' % '|'.join(re.escape(plat(m)) for m in q['mots_absents']))
            self.assertEqual([(c, motif.search(t).group()) for c, t in self.plats[q['dossier']] if motif.search(t)], [], q['id'])

    def test_sans_reponse_sous_le_bruit_des_scans(self):
        """Un mot « absent » ne doit pas être seulement masqué par le bruit de lecture : même contrôle sur les scans non bruités."""
        with mock.patch.object(jeu132, '_bruiter', lambda lignes, hasard: list(lignes)):
            propre = jeu133.generer()
        for q in self.sans:
            motif = re.compile(r'\b(?:%s)\b' % '|'.join(re.escape(plat(m)) for m in q['mots_absents']))
            self.assertEqual([d['chemin'] for d in propre['documents'] if d['dossier'] == q['dossier'] and motif.search(plat(d['texte']))], [], q['id'])

    def test_remplissage_varie(self):
        """Dans un long document, une phrase d'au moins huit mots ne revient jamais plus de trois fois."""
        for chemin in self.longs:
            phrases = Counter(p for corps in self.pages[chemin].values() for p in re.split(r'(?<=[.]) ', ' '.join(corps.split())) if len(p.split()) >= 8)
            self.assertLessEqual(max(phrases.values()), 3, (chemin, phrases.most_common(1)))
        self.assertEqual(max(Counter(d['texte'] for d in self.jeu['documents']).values()), 1)

    def test_aucun_nom_commun_avec_l_ancien_jeu(self):
        ancien = jeu132.generer()
        texte = plat('\n'.join([d['texte'] + ' ' + d['chemin'] for d in ancien['documents']] + [d['nom'] + ' ' + d['client'] for d in ancien['dossiers']]))
        for nom in jeu133.NOMS_PROPRES:
            for partie in [nom] + [p for p in nom.split('-') if len(p) > 5 and p != 'Quatre']:
                self.assertNotRegex(texte, r'\b%s\b' % re.escape(plat(partie)), nom)
        nouveau = ' '.join(t for lot in self.plats.values() for _, t in lot)
        for nom in jeu133.NOMS_PROPRES:
            self.assertIn(plat(nom), nouveau, '%s : nom déclaré mais absent du jeu' % nom)
        self.assertEqual(sorted((noms_propres(self.jeu) & noms_propres(ancien)) - MOTS_COMMUNS), [])
        self.assertFalse({d['texte'] for d in ancien['documents']} & {d['texte'] for d in self.jeu['documents']})
        self.assertFalse({plat(q['question']) for q in ancien['questions']} & {plat(q['question']) for q in self.questions})

    def test_aucune_donnee_reelle(self):
        for d in self.jeu['documents']:
            for domaine in re.findall(r'@([\w.-]+)', d['texte']):
                self.assertTrue(domaine.endswith('.test'), (d['chemin'], domaine))
            self.assertNotRegex(d['texte'], r'https?://|www\.')
            self.assertNotRegex(d['texte'], r'\b0[1-9](?:[ .]?\d\d){4}\b')                 # numéros de téléphone
            self.assertNotRegex(d['texte'], r'\b[1-9]\d{2} \d{3} \d{3} (?:RCS|\d{5}\b)')   # SIREN ou SIRET plausible
            self.assertNotRegex(plat(d['texte']), r'intelligence artificielle|\bia\b|chatbot|modele de langage')

    def test_echelle(self):
        petit = jeu133.generer(0.2)
        self.assertLess(len(petit['documents']), 200)
        docs = {d['chemin']: d['texte'] for d in petit['documents']}
        for q in petit['questions']:
            for chemin in q['attendus']:
                self.assertIn(q['passage'], pages(docs[chemin])[q['page']], q['id'])
        with self.assertRaises(ValueError):
            jeu133.generer(0)


if __name__ == '__main__':
    unittest.main()

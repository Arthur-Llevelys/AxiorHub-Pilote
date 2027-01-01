"""5.6.135 : les questions de droit posées avant d'écrire, cherchées dans la copie des codes, et suivies dans le document. Textes et dossiers fictifs ; l'IA est simulée."""
import json
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import controles134 as R, droit135 as D, legi56126 as L, questions135 as Q, sens135 as N, travail133 as T, travaux135 as V
from agent.common import Stop

CIVIL, CONSO = 'LEGITEXT000006070721', 'LEGITEXT000006069565'
ARTICLES = ((1, CIVIL, '321', 'Filiation > Actions', 'Les actions relatives à la filiation se prescrivent par dix ans.'),
            (2, CIVIL, '332', 'Filiation > Contestation', 'La paternité peut être contestée en rapportant la preuve que l’auteur de la reconnaissance n’est pas le père.'),
            (3, CIVIL, '333', 'Filiation > Contestation', 'Lorsque la possession d’état est conforme au titre, l’action en contestation se prescrit par cinq ans.'),
            (4, CIVIL, '1641', 'Vente > Garantie', 'Le vendeur est tenu de la garantie à raison des défauts cachés de la chose vendue.'),
            (5, CONSO, 'R312-35', 'Crédit > Litiges', 'Les actions en paiement engagées à l’occasion de la défaillance de l’emprunteur sont formées dans les deux ans à peine de forclusion.'))
PIECES = [{'id': 'P1', 'titre': 'Acte de naissance', 'texte': 'Reconnaissance par M. Orvel le 3 mai 2021.'}]


def bureau(d, articles=ARTICLES):
    config = {'state_dir': d}
    if articles:
        p = L.dossier(config)
        p.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(p / 'legi-essai.sqlite3'))
        db.executescript(L.SCHEMA)
        db.execute(L.MOTS)
        for n, texte, num, plan, dit in articles:
            titre = 'Code civil' if texte == CIVIL else 'Code de la consommation'
            _poser(db, n, texte, titre, num, plan, dit)
        db.commit()
        db.close()
        (p / L.ACTIVE).write_text(json.dumps({'base': 'legi-essai.sqlite3'}), encoding='utf-8')
    journal = []
    return types.SimpleNamespace(c=config, audit=lambda *a: journal.append(a), journal=journal)


def _poser(db, n, texte, titre, num, plan, dit):
    connu = db.execute('SELECT 1 FROM textes WHERE id=?', (texte,)).fetchone()
    if connu is None:
        db.execute('INSERT INTO textes VALUES(?,?,?,?,?,?)', (texte, titre, titre, 'CODE', '', L._norme(titre)))
    db.execute('INSERT INTO articles VALUES(?,?,?,?,?,?,?)', ('LEGIARTI%012d' % n, texte, num, 'VIGUEUR', '2006-07-01', '2999-01-01', dit))
    db.execute('INSERT INTO fiches VALUES(?,?,?,?)', ('LEGIARTI%012d' % n, plan, '', ''))
    db.execute('INSERT INTO mots(rowid, titre, plan, texte) VALUES(?,?,?,?)', (n, titre, plan, dit))


class Poser(unittest.TestCase):
    def test_lignes_lues_et_numeros_retires(self):
        lues = Q.lire('Voici :\n1. Code civil | délai de contestation de la paternité (article 333) | L’action se prescrit par dix ans.\n- **Code de la consommation** | forclusion du crédit L. 312-39, délai\nnom du code | question\nsans barre')
        self.assertEqual(lues, [('Code civil', 'délai de contestation de la paternité', 'L’action se prescrit par dix ans.'), ('Code de la consommation', 'forclusion du crédit , délai', '')])

    def test_dix_questions_au_plus_sans_doublon(self):
        self.assertEqual(len(Q.lire('\n'.join('Code civil | question numéro %s' % ('x' * n) for n in range(1, 15)))), 10)
        self.assertEqual(len(Q.lire('Code civil | délai pour agir\nCode civil | délai pour agir')), 1)

    def test_choix_oublie_ou_aucun(self):
        groupes = [{'tous': [1, 2, 3]}, {'tous': [4]}, {'tous': [5, 6, 7]}]
        self.assertEqual(Q.lire_choix('1 : [2], 1, 99\n2 : aucun', groupes, dict.fromkeys(range(1, 8))), {1: [2, 1], 2: [], 3: [5, 6]})

    def test_chaque_question_garde_son_premier_texte(self):
        qs = [{'articles': [('A', '1'), ('A', '2')]}, {'articles': []}, {'articles': [('B', '3'), ('A', '1')]}]
        self.assertEqual(Q.references(qs), [('A', '1'), ('B', '3'), ('A', '2')])


class Preparer(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.d = d.name

    def test_la_base_seule_fait_entrer_un_article(self):
        appels = []

        def ia(systeme, demande, schema):
            appels.append(demande)
            if 'dresse la liste' in demande:
                return 'Code civil | contestation de la paternité, délai\nCode de la consommation | forclusion de l’action du prêteur, emprunteur'
            n = {x: next(l.split(']')[0][1:] for l in demande.split('\n') if l.startswith('[') and '] %s,' % x in l) for x in ('333', 'R312-35')}
            return '1 : %s, 4242\n2 : %s' % (n['333'], n['R312-35'])
        qs = Q.preparer(bureau(self.d), 'Consultation : contester la paternité', PIECES, ia, jour='2027-01-04')
        self.assertEqual([q['articles'] for q in qs], [[('Code civil', '333')], [('Code de la consommation', 'R312-35')]])
        self.assertEqual(len(appels), 2)
        self.assertNotIn('1641,', appels[1].split('QUESTION 2')[0])

    def test_sans_copie_sans_ia_ou_sans_question(self):
        self.assertEqual(Q.preparer(bureau(self.d, ()), 'x', PIECES, lambda *a: self.fail('aucun appel sans copie')), [])
        b = bureau(self.d)
        self.assertEqual(Q.preparer(b, 'x', PIECES, None), [])
        self.assertEqual(Q.preparer(b, 'x', PIECES, lambda *a: 'Je ne sais pas.'), [])

    def test_une_panne_n_arrete_pas_le_travail_une_pause_oui(self):
        b = bureau(self.d)

        def panne(*a):
            raise ValueError('panne')
        self.assertEqual(V.poser_questions(b, 'x', PIECES, panne), [])
        self.assertEqual(b.journal[0][0], 'questions135_echec')
        from agent.arret5643 import STOP_CODES

        def pause(*a):
            raise Stop(sorted(STOP_CODES)[0])
        with self.assertRaises(Stop):
            V.poser_questions(b, 'x', PIECES, pause)


DROIT = [{'id': 'D1', 'reference': 'Article 333 du Code civil', 'titre': 'Code civil, article 333', 'texte': 'cinq ans'}, {'id': 'D2', 'reference': 'Article 7-1 de la Loi n° 89-462', 'titre': '', 'texte': 'trois ans'}]
QUESTIONS = [{'code': 'Code civil', 'question': 'délai de contestation', 'articles': [('Code civil', '333')]}, {'code': 'Loi n° 89-462', 'question': 'prescription du loyer', 'articles': [('Loi n° 89-462', '7-1')]},
             {'code': 'Code civil', 'question': 'juge compétent', 'articles': []}]


class ParLeSens(unittest.TestCase):
    """Un article dont aucun mot n'est dans la question est trouvé par son empreinte ; sans empreintes, rien ne change."""
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.b = bureau(d.name)
        self.b.pris, self.b.files = {}, []
        self.b.settings, self.b.setting = lambda k, v=None: self.b.pris.get(k, v), self.b.pris.__setitem__
        self.b.enqueue = lambda kind, args, **k: self.b.files.append(kind)
        self.b.occupe = False
        self.b.db = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchone=lambda: (1,) if self.b.occupe else None))

        class Modele:
            model, appels = 'essai', 0

            def embed(self, textes):
                self.appels += 1
                return [[1., 0., .1] if 'forclusion' in t or 'banque' in t else [0., 1., .1] for t in textes]
        self.m = Modele()

    def proches(self, code=CONSO):
        db = L.ouvrir(self.b.c)
        try:
            index = N.Index(self.b.c, db, self.m, '2027-01-04')
            return index.prets and index.proches('la banque a trop attendu', code, 1)
        finally:
            db.close()

    def test_pas_pretes_puis_pretes(self):
        self.assertFalse(self.proches())
        self.assertEqual(N.calculer(self.b, self.m), {'calculees': 5, 'reste': 0, 'modele': 'essai'})
        self.assertEqual([a['num'] for a in self.proches()], ['R312-35'])
        self.assertEqual([a['num'] for a in self.proches(CIVIL)], ['R312-35'])      # code mal désigné : l'article est trouvé quand même
        with patch.dict('sys.modules', {'numpy': None}):
            self.assertEqual([a['num'] for a in self.proches()], ['R312-35'])
        self.assertEqual(N.calculer(self.b, self.m)['calculees'], 0)

    def test_arret_et_reprise(self):
        with patch.object(N, 'LOT', 2):
            self.assertEqual(N.calculer(self.b, self.m, minutes=0)['reste'], 5)

            def stop():
                if self.m.appels:
                    raise Stop('ia_en_pause')
            with self.assertRaises(Stop):
                N.calculer(self.b, self.m, arret=stop)
            self.assertEqual(N.calculer(self.b, self.m)['calculees'], 3)

    def test_les_deux_classements_reunis(self):
        a, b, c = ({'legitext': 'X', 'num': n} for n in '123')
        self.assertEqual([x['num'] for x in N.reunir([a, b], [c, b], 3)], ['2', '1', '3'])
        self.assertEqual(N.reunir([a, b], None, 1), [a])

    def test_la_question_sans_mot_commun_trouve_son_article(self):
        N.calculer(self.b, self.m)
        with patch.object(D.Sens, '_modele', return_value=self.m):
            groupes, articles = Q.candidats(self.b.c, [('Code de la consommation', 'la banque a trop attendu', '')], '2027-01-04')
        self.assertEqual([articles[n]['num'] for n in groupes[0]['tous']][:1], ['R312-35'])

    def test_preparation_en_arriere_plan(self):
        with patch.object(D.Sens, '_modele', return_value=self.m):
            self.b.occupe = True
            self.assertFalse(N.tick(self.b))
            self.b.occupe = False
            self.assertTrue(N.tick(self.b))
            self.assertFalse(N.tick(self.b))
            self.b.pris.clear()
            N.calculer(self.b, self.m)
            self.assertFalse(N.tick(self.b))
        self.assertEqual(self.b.files, ['sens135_codes'])


class Suivre(unittest.TestCase):
    def setUp(self):
        self.qs = Q.lier([dict(q) for q in QUESTIONS], DROIT)

    def test_lier_aux_textes_lus(self):
        self.assertEqual([q['textes'] for q in self.qs], [['D1'], ['D2'], []])
        self.assertIn('juge compétent (aucun texte lu', Q.pour_rediger(self.qs))
        self.assertEqual(Q.pour_rediger([]), '')

    def lire(self, *etats):
        return Q.lire_controle({'questions': [{'numero': n, 'etat': e, 'passage': p, 'textes': t} for n, e, p, t in etats]}, self.qs, lambda x: x in 'l’action se prescrit par cinq ans', {'D1', 'D2'})

    def test_traitee_exige_passage_et_texte(self):
        r = self.lire((1, 'traitee', 'l’action se prescrit par cinq ans', ['D1']), (2, 'traitee', 'phrase inventée', ['D2']), (3, 'traitee', 'cinq ans', ['D9']))
        self.assertEqual([x['etat'] for x in r], ['traitee', 'non_verifiee', 'sans_texte'])

    def test_oubli_repris_et_dit(self):
        r = self.lire((1, 'oubliee', 'Écrire que l’action se prescrit par cinq ans.', ['D1']), (2, 'sans_objet', 'aucun bail', []))
        self.assertEqual([x['etat'] for x in r], ['oubliee', 'sans_objet', 'sans_texte'])
        self.assertIn('D1', Q.a_reprendre(r)[0])
        lignes = Q.lignes(r, {'D1': 'Article 333 du Code civil'})
        self.assertEqual(len(lignes), 2)
        self.assertIn('Article 333 du Code civil', lignes[0])

    def test_reponse_absente(self):
        self.assertEqual([x['etat'] for x in Q.lire_controle({}, self.qs, lambda x: True, {'D1'})], ['non_verifiee', 'non_verifiee', 'sans_texte'])

    def test_le_travail_est_dit_incomplet(self):
        r = {'texte': 'x', 'exigences': [{'point': 'a'}], 'controle': {1: ('present', '')}}
        self.assertNotIn('questions', R.statut({**r, 'questions': [{'etat': 'traitee'}, {'etat': 'sans_objet'}]})['motifs'])
        self.assertIn('questions', R.statut({**r, 'questions': [{'etat': 'oubliee'}]})['motifs'])
        from agent.approfondi133 import MOTIFS
        self.assertIn('questions', MOTIFS)


class Place(unittest.TestCase):
    def test_des_pieces_courtes_laissent_leur_place_aux_textes(self):
        from agent.approfondi133 import place_du_droit
        courtes, longues = [{'texte': 'x' * 5000}], [{'texte': 'x' * 90000}]
        self.assertEqual([round(place_du_droit(60000, p, rapide)) for p, rapide in ((courtes, True), (longues, True), (courtes, False))], [36000, 21000, 21000])


class Reprise(unittest.TestCase):
    def test_l_oubli_est_ecrit_puis_retrouve_par_le_programme(self):
        rendu, demandes = {'texte': 'Vous pouvez agir.\n\nCordialement.', 'calculs': [], 'refaits': [], 'a_verifier': [], 'constats': []}, []
        qs = Q.lier([dict(QUESTIONS[0])], DROIT)

        def ia(systeme, demande, schema):
            demandes.append(demande)
            if schema is Q.SCHEMA:
                fait = 'cinq ans' in demande.split('PROJET À CONTRÔLER')[1].split('>>>')[0]
                return json.dumps({'questions': [{'numero': 1, 'etat': 'traitee' if fait else 'oubliee', 'passage': 'dans les cinq ans' if fait else 'Votre action en paiement contre la société Belle se prescrit par 5 ans.', 'textes': ['D1']}]})
            return json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Vous pouvez agir.', 'texte': ecrit}]})
        ecrit = 'Votre action en paiement contre la société Belle se prescrit par 5 ans, et vous êtes dans ce délai.'
        T._oublis_apres(rendu, qs, False, ia, 'Consultation', PIECES, lambda t: {'texte': t, 'a_verifier': [], 'constats': [], 'refaits': []}, {'D1'})
        self.assertIn('par 5 ans', rendu['texte'])
        self.assertEqual([x['etat'] for x in rendu['questions']], ['traitee'])
        self.assertEqual(len(demandes), 2)

    def test_sans_question_aucun_appel(self):
        rendu = {'texte': 'x'}
        T._oublis_apres(rendu, [], False, lambda *a: self.fail('appel inutile'), '', [], None, set())
        self.assertNotIn('questions', rendu)


    def test_deja_dite_a_quelques_mots_pres_jamais_avec_un_autre_chiffre(self):
        suivi = [{'etat': 'oubliee', 'dit': 'L’ordonnance doit être signifiée à la société débitrice dans les 3 mois de sa date.'}]
        self.assertEqual(Q.deja_dites([dict(suivi[0])], 'Une fois obtenue, l’ordonnance doit être signifiée à la société débitrice dans les 3 mois de sa date.')[0]['etat'], 'traitee')
        self.assertEqual(Q.deja_dites([dict(suivi[0])], 'Une fois obtenue, l’ordonnance doit être signifiée à la société débitrice dans les 6 mois de sa date.')[0]['etat'], 'oubliee')
        self.assertEqual(Q.deja_dites([dict(suivi[0])], 'La société débitrice sera informée de la suite donnée au dossier.')[0]['etat'], 'oubliee')


if __name__ == '__main__':
    unittest.main()

"""5.6.122 (lot HV, HV9) : « Vérification du raisonnement juridique » — jurisprudence authentique citée à contresens.

Faux Nextcloud, index des documents local, aucun réseau, aucun modèle. Décisions FICTIVES (n° 19-23.456 : ZORVAL c/ MARTIN), rédigées
pour l'essai. Trois contrôles distincts : présence du passage, portée (motifs, moyen, décision attaquée, thèse écartée), sources contraires.
"""
import json
import unittest

import test_v56122_hv1 as H1
from agent.common import Stop
from agent.index import DocumentIndex
from agent import raisonnement56122 as R, relecture_adverse56122 as RA

REF = 'Cass. civ. 1re, 12 mai 2021, n° 19-23.456'
TETE = 'Cour de cassation, première chambre civile, 12 mai 2021, pourvoi n° 19-23.456\nExposé du litige\n1. Selon l’arrêt attaqué, la société ZORVAL a confié des travaux à M. MARTIN, qui les a livrés avec retard.\n'
REJET = TETE + ('Examen du moyen\nEnoncé du moyen\n2. La société ZORVAL fait grief à l’arrêt de rejeter sa demande, alors, selon le moyen, que le retard caractérise '
                'la faute de l’entrepreneur.\nRéponse de la Cour\n3. Mais attendu que le seul retard ne suffit pas à caractériser la faute, la cour d’appel, '
                'qui a constaté l’absence de mise en demeure, a légalement justifié sa décision.\n4. Le moyen n’est donc pas fondé.\n'
                'PAR CES MOTIFS, la Cour : REJETTE le pourvoi.')
CASSATION = TETE + ('Examen du moyen\nEnoncé du moyen\n2. La société ZORVAL fait grief à l’arrêt de rejeter sa demande, alors, selon le moyen, que le retard '
                    'caractérise la faute de l’entrepreneur.\nRéponse de la Cour\nVu l’article 1231-1 du code civil :\n3. Pour rejeter la demande, l’arrêt '
                    'retient que le retard ne caractérise pas une faute en l’absence de dommage établi.\n4. En statuant ainsi, alors qu’elle constatait un '
                    'dommage, la cour d’appel a violé le texte susvisé.\nPAR CES MOTIFS, la Cour : CASSE ET ANNULE l’arrêt.')


def ligne(phrase):
    return [phrase if i == 11 else x for i, x in enumerate(H1.LIGNES)]


class Base(H1.Base):
    def deposer(self, texte, chemin='/Dossiers/DEMO/Arrêt 19-23.456.pdf', matter='DOS-001'):
        i = DocumentIndex(self.desk.c['state_dir'])
        i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)', (matter, chemin, 'e1', '', texte, ''))
        i.db.commit()
        i.db.close()

    def acte(self, phrase):
        self.nc.add(H1.CHEMIN, H1.docx(ligne(phrase)))

    def jurisprudence(self, v=None):
        v = v or self.relire()
        out = [o for o in v['objections'] if o.get('hv9')]
        self.assertEqual(len(out), 1, [o['code'] for o in v['objections'] if o['controle'] == 'jurisprudence'])
        return out[0], v


class Portee(Base):
    def test_these_citee_pour_etre_ecartee(self):
        self.deposer(REJET)
        o, v = self.jurisprudence()
        h = o['hv9']
        self.assertEqual((o['code'], o['gravite']), ('contresens_jurisprudence', 'critique'))
        self.assertEqual((h['presence'], h['portee'], h['contraires']), ('retrouvee', 'these_ecartee', 'non_examinees'))
        self.assertIn('rejeté ce moyen', h['explication'])
        self.assertIn('selon le moyen', o['preuves'][0]['extrait'])                  # le passage de la décision, pour le lire
        self.assertEqual(o['preuves'][0]['genre'], 'decision')
        self.assertIn('contresens', [d['cle'] for d in v['strategie']['decisions']])  # HV8 : la décision à prendre remonte

    def test_citation_des_motifs_de_la_cour(self):
        self.deposer(REJET)
        self.acte('La Cour de cassation a jugé que « le seul retard ne suffit pas à caractériser la faute » (%s).' % REF)
        o, _v = self.jurisprudence()
        self.assertEqual((o['hv9']['presence'], o['hv9']['portee']), ('retrouvee', 'motifs'))
        self.assertEqual((o['code'], o['gravite']), ('decision_a_confronter', 'suggestion'))   # restent les sources contraires

    def test_moyen_accueilli_et_motifs_censures(self):
        self.deposer(CASSATION)
        o, _v = self.jurisprudence()
        self.assertEqual((o['code'], o['hv9']['portee']), ('citation_moyen', 'moyen'))
        self.acte('La Cour de cassation a jugé que « le retard ne caractérise pas une faute en l’absence de dommage établi » (%s).' % REF)
        o, _v = self.jurisprudence()
        self.assertEqual((o['code'], o['hv9']['portee']), ('contresens_jurisprudence', 'these_ecartee'))
        self.assertIn('censurés', o['hv9']['explication'])

    def test_passage_introuvable_et_decision_absente(self):
        o, _v = self.jurisprudence()
        self.assertEqual((o['code'], o['hv9']['presence'], o['hv9']['portee']), ('citation_a_relire', 'decision_absente', 'non_verifiee'))
        self.deposer(REJET)
        self.acte('La Cour de cassation a jugé que « tout retard engage la responsabilité de plein droit » (%s).' % REF)
        o, _v = self.jurisprudence()
        self.assertEqual((o['code'], o['hv9']['presence']), ('citation_non_retrouvee', 'non_retrouvee'))

    def test_paraphrase_sans_guillemets(self):
        self.deposer(REJET)
        self.acte('La Cour de cassation juge que le retard caractérise la faute de l’entrepreneur (%s).' % REF)
        o, _v = self.jurisprudence()
        self.assertEqual((o['hv9']['presence'], o['hv9']['portee'], o['code']), ('rapprochee', 'these_ecartee', 'contresens_jurisprudence'))
        self.acte('La Cour de cassation juge que le seul retard ne suffit pas à caractériser la faute (%s).' % REF)
        o, _v = self.jurisprudence()
        self.assertEqual((o['hv9']['presence'], o['hv9']['portee']), ('rapprochee', 'motifs'))

    def test_illisible_et_autre_dossier(self):
        self.deposer(REJET, matter='DOS-002')                                      # la décision d'un autre dossier n'est pas lue
        o, _v = self.jurisprudence()
        self.assertEqual(o['hv9']['presence'], 'decision_absente')
        self.deposer('n° 19-23.456', chemin='/Dossiers/DEMO/scan.pdf')
        o, _v = self.jurisprudence()
        self.assertEqual((o['hv9']['presence'], o['hv9']['portee']), ('illisible', 'non_verifiee'))


class Fonctions(unittest.TestCase):
    def test_repli_garde_la_longueur(self):
        t = 'Écarté… l’œuvre ﬁnale'
        self.assertEqual(len(R._plier(t)), len(t))

    def test_rejet_hors_du_passage(self):
        texte = R._norme('Réponse de la Cour. 5. C’est à tort que la cour d’appel a retenu que le retard caractérise la faute. Rejet.')
        debut = texte.index('le retard caracterise')
        self.assertEqual(R.portee(texte, debut, debut + len('le retard caracterise la faute'))[0], 'these_ecartee')
        texte = R._norme('Réponse de la Cour. 5. Le seul retard ne suffit pas à caractériser la faute. Rejet.')
        debut = texte.index('le seul retard')
        self.assertEqual(R.portee(texte, debut, debut + len('le seul retard ne suffit pas a caracteriser la faute'))[0], 'motifs')

    def test_cle_et_numero(self):
        ref = {'pourvoi': '19-23.456'}
        self.assertEqual(R.cle(ref), '1923456')
        self.assertTrue(R._numero_re(ref).search('pourvoi n° 19-23456'))
        self.assertFalse(R._numero_re(ref).search('n° 119-23.4567'))


class Contraires(Base):
    def test_declaration_note_retrait_et_journal(self):
        self.deposer(REJET)
        o, v = self.jurisprudence()
        R.examiner(self.desk, self.acteur, v['id'], o['hv9']['cle'], 'Recherche Judilibre du 15 décembre 2026 : aucune décision contraire')
        o2 = [x for x in RA.vue(self.desk, v['id'], 'avocate', 'avocat')['objections'] if x.get('hv9')][0]
        self.assertEqual(o2['hv9']['contraires'], 'examinees')
        self.assertIn('Judilibre', o2['hv9']['examen']['note'])
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertIn('raisonnement56122_examen', audit)
        self.assertNotIn('Judilibre', audit)
        R.examiner(self.desk, self.acteur, v['id'], o['hv9']['cle'], annuler=True)
        o3 = [x for x in RA.vue(self.desk, v['id'], 'avocate', 'avocat')['objections'] if x.get('hv9')][0]
        self.assertEqual(o3['hv9']['contraires'], 'non_examinees')

    def test_refus(self):
        self.deposer(REJET)
        o, v = self.jurisprudence()
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            R.examiner(self.desk, ('assistante', 'assistant'), v['id'], o['hv9']['cle'])
        with self.assertRaisesRegex(Stop, 'raisonnement_reference_inconnue'):
            R.examiner(self.desk, self.acteur, v['id'], '999')
        with self.assertRaisesRegex(Stop, 'raisonnement_note_trop_longue'):
            R.examiner(self.desk, self.acteur, v['id'], o['hv9']['cle'], 'x' * 501)
        with self.assertRaisesRegex(Stop, 'relecture_introuvable'):
            R.examiner(self.desk, ('autre', 'avocat'), v['id'], o['hv9']['cle'])

    def test_route_et_raccords(self):
        import io
        import test_v56106_envoi as T
        self.deposer(REJET)
        o, v = self.jurisprudence()

        def appel(corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = R.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', R.PREFIXE + 'examiner', {}, 'POST')
            return out['status'][:3], json.loads(out['body'])
        self.assertEqual(appel({'id': v['id'], 'cle': o['hv9']['cle']})[0], '200')
        self.assertEqual(appel({'id': v['id'], 'cle': o['hv9']['cle']}, role='assistant')[0], '403')
        self.assertEqual(appel({'id': v['id'], 'cle': o['hv9']['cle']}, csrf='faux')[0], '403')
        from pathlib import Path
        racine = Path(__file__).resolve().parents[1] / 'agent'
        js = (racine / 'static' / 'v56122-adverse.js').read_text(encoding='utf-8')
        self.assertIn('/api440/m56122/raisonnement/examiner', js)
        self.assertIn("'raisonnement56122'", (racine / 'export5688.py').read_text(encoding='utf-8'))
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('avocat', 'POST', '/api440/m56122/raisonnement/examiner'))
        self.assertFalse(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/raisonnement/examiner'))


if __name__ == '__main__':
    unittest.main()

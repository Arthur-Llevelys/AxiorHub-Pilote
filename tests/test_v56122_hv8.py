"""5.6.122 (lot HV, HV8) : « Recommandation stratégique » — ce qui ferait changer d'avis, au plus trois décisions.

Faux Nextcloud et fausse messagerie, aucun réseau, aucun modèle. Données fictives (ZORVAL, MARTIN, DURAND, KERVILAC, example.test).
- Décisions : au plus trois, triées par conséquence ; recommandation, objection la plus sérieuse et son passage, ce qui pourrait la faire
  changer, prochaine action ; une question tranchée par l'avocat disparaît et la suivante remonte.
- Cadre du dossier : objectif, limite (avocat et administrateur seulement), instruction qui fait foi ; version attendue ; journal sans
  contenu ; « Vérifier avant remise » bloque un envoi qui contient le montant de la limite.
- Demande de pièce : brouillon écrit par le code avec le contexte, déposé et jamais envoyé ; les objections reçoivent « justificatif ».
"""
import io
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_v56122_hv1 as H1
from test_v56122_hv2 import Boite
from test_v56122_hv7 import docx_avec
from agent import controle_envoi56122 as CE, dossiers5697, relecture_adverse56122 as RA, strategie56122 as S
from agent.common import Stop

AVOCAT = ('avocate', 'avocat')
ASSISTANT = ('assistante', 'assistant')


class Base(H1.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, S, '_boite', S._boite)
        S._boite = Boite
        Boite.deposes = []

    def dossier(self):
        d = dossiers5697.creer(self.desk, ('avocate', 'administrateur'), {'titre': 'ZORVAL c/ MARTIN', 'client': 'ZORVAL', 'nature': 'contentieux'},
                               uuid4().hex)
        return d['id']

    def strategie(self, v=None):
        return (v or self.relire())['strategie']


class Decisions(Base):
    def test_trois_au_plus_triees_par_consequence(self):
        v = self.relire()
        s = self.strategie(v)
        self.assertLessEqual(len(s['decisions']), 3)
        self.assertGreater(s['autres'], 0)                                       # le reste demeure dans la liste des objections
        self.assertEqual([d['cle'] for d in s['decisions']], ['calculs', 'pieces', 'montants'])
        scores = [d['score'] for d in s['decisions']]
        self.assertEqual(scores, sorted(scores, reverse=True))
        d = s['decisions'][0]
        self.assertEqual(d['consequence'], 'critique')
        self.assertIn('concordance', d['recommandation'])
        self.assertIn('3 600', d['objection']['detail'])
        self.assertIn('Total', d['objection']['extrait'])                       # le passage, à l'identique
        self.assertTrue(d['infirmation'])
        self.assertEqual(d['action']['type'], 'modifier')                        # une erreur de calcul se corrige, elle ne se demande pas
        ids = {o['id'] for o in v['objections']}
        self.assertTrue(set(d['objections']) <= ids)
        self.assertEqual(s['decisions'][2]['action']['type'], 'justificatif')

    def test_question_tranchee_disparait_la_suivante_remonte(self):
        v = self.relire()
        premiere = self.strategie(v)['decisions'][0]
        for oid in premiere['objections']:
            RA.decider(self.desk, self.acteur, v['id'], oid, 'conserver', motif='Choix assumé')
        s = RA.vue(self.desk, v['id'], 'avocate', 'avocat')['strategie']
        self.assertNotIn('calculs', [d['cle'] for d in s['decisions']])
        self.assertEqual(len(s['decisions']), 3)

    def test_relecture_sans_dossier_ni_objection(self):
        s = S.decisions(self.desk, {'objections': [], 'dossier': ''})
        self.assertEqual((s['decisions'], s['autres'], s['cadre']), ([], 0, None))


class Cadre(Base):
    def test_enregistrer_version_et_journal_sans_contenu(self):
        mid = self.dossier()
        r = S.enregistrer(self.desk, AVOCAT, mid, {'version': 0, 'objectif': 'Obtenir le paiement intégral', 'limite': 'Pas sous 950 000 €',
                                                   'instruction': 'Courriel du client du 2 décembre 2026'})
        self.assertEqual(r['version'], 1)
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            S.enregistrer(self.desk, AVOCAT, mid, {'version': 0, 'objectif': 'Autre'})
        self.assertEqual(S.enregistrer(self.desk, AVOCAT, mid, {'version': 1, 'objectif': 'Obtenir le paiement intégral'})['message'], 'Aucun changement.')
        c = S.cadre(self.desk, mid, 'avocat')
        self.assertEqual((c['objectif'], c['limite'], c['renseigne']), ('Obtenir le paiement intégral', 'Pas sous 950 000 €', True))
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertIn('strategie56122_cadre', audit)
        for secret in ('950 000', 'paiement intégral', '2 décembre'):
            self.assertNotIn(secret, audit)

    def test_limite_reservee_a_l_avocat(self):
        mid = self.dossier()
        S.enregistrer(self.desk, AVOCAT, mid, {'version': 0, 'limite': 'Pas sous 950 000 €'})
        c = S.cadre(self.desk, mid, 'assistant')
        self.assertEqual((c['limite'], c['limite_renseignee']), ('', True))
        with self.assertRaises(Stop) as ex:
            S.enregistrer(self.desk, ASSISTANT, mid, {'version': 1, 'limite': 'Autre'})
        self.assertIn('limite', ex.exception.champs)
        with self.assertRaises(Stop) as ex:
            S.enregistrer(self.desk, AVOCAT, mid, {'version': 1, 'objectif': 'x' * 1001})
        self.assertIn('objectif', ex.exception.champs)

    def test_dossier_inconnu(self):
        with self.assertRaisesRegex(Stop, 'introuvable'):
            S.enregistrer(self.desk, AVOCAT, 'DOS-INCONNU', {'version': 0, 'objectif': 'x'})

    def test_cadre_affiche_dans_la_relecture(self):
        v = self.relire()
        S.schema(self.desk)
        self.desk.db.execute("INSERT INTO hv8_cadres(matter,objectif,limite,instruction,version) VALUES(?,?,?,?,1)",
                             (v['dossier'], 'Obtenir le paiement', 'Pas sous 3 000 €', 'Courriel du client'))
        self.desk.db.commit()
        c = RA.vue(self.desk, v['id'], 'avocate', 'assistant')['strategie']['cadre']
        self.assertEqual((c['objectif'], c['instruction'], c['limite'], c['limite_renseignee']), ('Obtenir le paiement', 'Courriel du client', '', True))

    def test_verifier_avant_remise_compare_aux_confidences_du_dossier(self):
        from agent.index import DocumentIndex
        mid = self.dossier()
        index = DocumentIndex(self.desk.c['state_dir'])
        for chemin, texte in (('Dossier/Facture.docx', 'Facture de 10 000,00 euros pour la toiture.'), ('Dossier/Note entretien client.docx', 'Le client ne veut pas dépasser 6 000 euros.')):
            index.db.execute('INSERT INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)', (mid, chemin, 'e', '', texte, ''))
        index.db.commit()

        def vus(texte):
            m = CE.manifeste_fichiers([], 'document', texte=texte)
            return [c['detail'] for c in CE.inspecter(self.desk, m, mid)['constats'] if c['code'] == 'confidence_dossier']
        self.assertEqual(vus('Notre client conteste votre facture de 10 000 euros.'), [])
        self.assertIn('trois cinquièmes', vus('Notre client ne peut régler que trois cinquièmes de votre créance.')[0])
        self.assertEqual(len(vus('Notre client peut verser 6 000 euros.')), 1)

    def test_verifier_avant_remise_bloque_le_montant_de_la_limite(self):
        mid = self.dossier()
        S.enregistrer(self.desk, AVOCAT, mid, {'version': 0, 'limite': 'Ne pas descendre sous 980 000 €'})
        r = CE.inspecter(self.desk, CE.manifeste_fichiers([{'nom': 'proposition.docx', 'octets': docx_avec()}], 'document'), mid)
        self.assertEqual([c['code'] for c in r['constats'] if c['gravite'] == 'bloquant'], ['limite_mandat'])
        self.assertNotIn('980', json.dumps(r['constats'], ensure_ascii=False))     # le montant n'est jamais affiché par le contrôle
        S.enregistrer(self.desk, AVOCAT, mid, {'version': 1, 'limite': 'Ne pas descendre sous 900 000 €'})
        r = CE.inspecter(self.desk, CE.manifeste_fichiers([{'nom': 'proposition.docx', 'octets': docx_avec()}], 'document'), mid)
        self.assertEqual(r['constats'], [])

    def test_carte_de_la_synthese(self):
        mid = self.dossier()
        S.enregistrer(self.desk, AVOCAT, mid, {'version': 0, 'objectif': 'Obtenir le paiement', 'limite': 'Pas sous 950 000 €'})
        with patch('agent.membres5650.viewer_role', return_value='avocat'):
            h = S.carte_html(self.desk, {}, '/p', {'id': mid})
        self.assertIn('data-d97-api="m56122/strategie/cadre"', h)
        self.assertIn('Pas sous 950 000 €', h)
        self.assertIn('name="version" value="1"', h)
        with patch('agent.membres5650.viewer_role', return_value='assistant'):
            h = S.carte_html(self.desk, {}, '/p', {'id': mid})
        self.assertNotIn('950 000', h)
        self.assertIn('renseignée', h)


class Demande(Base):
    def test_demande_et_brouillon_jamais_envoye(self):
        v = self.relire()
        d = S.demande(self.desk, self.acteur, v['id'], 'montants')
        self.assertIn('Conclusions fictives ZORVAL.docx', d['corps'])            # le contexte est repris : rien à redire
        self.assertIn('un justificatif des sommes suivantes : 1 000 €', d['corps'])
        self.assertEqual(d['a'], '')
        with self.assertRaisesRegex(Stop, 'strategie_destinataire'):
            S.brouillon(self.desk, self.acteur, v['id'], 'montants', '', d['objet'], d['corps'])
        out = S.brouillon(self.desk, self.acteur, v['id'], 'montants', 'zorval@example.test', d['objet'], d['corps'])
        self.assertIn('Rien n’a été envoyé', out['message'])
        self.assertEqual(len(Boite.deposes), 1)
        self.assertEqual(Boite.deposes[0]['X-AxiorHub-Origine'], 'strategie56122')
        apres = RA.vue(self.desk, v['id'], 'avocate', 'avocat')
        decide = {o['id']: o['decision'] for o in apres['objections']}
        self.assertTrue(all(decide[i]['decision'] == 'justificatif' for i in d['objections']))
        self.assertNotIn('montants', [x['cle'] for x in apres['strategie']['decisions']])
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertIn('strategie56122_demande', audit)
        self.assertNotIn('justificatif des sommes', audit)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM hv8_demandes').fetchone()[0], 1)

    def test_destinataire_client_du_dossier(self):
        v = self.relire()
        self.desk.db.executescript('''CREATE TABLE IF NOT EXISTS dossier_parties5697(id TEXT PRIMARY KEY, dossier_id TEXT NOT NULL, nom TEXT NOT NULL,
            nom_norm TEXT NOT NULL, role TEXT NOT NULL, courriel TEXT NOT NULL DEFAULT '', contact_id TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL,
            UNIQUE(dossier_id, nom_norm, role));''')
        self.desk.db.execute("INSERT OR REPLACE INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,courriel,cree_le) VALUES('p1',?,'ZORVAL','zorval','client','zorval@example.test','x')",
                             (v['dossier'],))
        self.desk.db.commit()
        self.assertEqual(S.demande(self.desk, self.acteur, v['id'], 'montants')['a'], 'zorval@example.test')

    def test_refus(self):
        v = self.relire()
        with self.assertRaisesRegex(Stop, 'strategie_pas_de_demande'):
            S.demande(self.desk, self.acteur, v['id'], 'calculs')
        with self.assertRaisesRegex(Stop, 'strategie_question_introuvable'):
            S.demande(self.desk, self.acteur, v['id'], 'jurisprudence')
        with self.assertRaisesRegex(Stop, 'relecture_introuvable'):
            S.demande(self.desk, ('autre', 'avocat'), v['id'], 'montants')        # une relecture n'est visible que de son auteur


class Routes(Base):
    def appel(self, route, corps, role='avocat', csrf='jeton'):
        import test_v56106_envoi as T
        brut = json.dumps(corps).encode()
        env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
        out = S.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', S.PREFIXE + route, {}, 'POST')
        return out['status'][:3], json.loads(out['body'])

    def test_cadre_demande_csrf_roles(self):
        mid = self.dossier()
        s, r = self.appel('cadre', {'matter': mid, 'version': 0, 'objectif': 'Obtenir le paiement'})
        self.assertEqual(s, '200', r)
        s, r = self.appel('cadre', {'matter': mid, 'version': 1, 'instruction': 'x' * 1200})
        self.assertEqual((s, sorted(r['champs'])), ('422', ['instruction']))
        self.assertEqual(self.appel('cadre', {'matter': mid, 'version': 1}, role='lecteur')[0], '403')
        self.assertEqual(self.appel('cadre', {'matter': mid, 'version': 1}, csrf='faux')[0], '403')
        self.assertEqual(self.appel('inconnue', {})[0], '404')
        v = self.relire()
        s, r = self.appel('demande', {'id': v['id'], 'question': 'montants'})
        self.assertEqual(s, '200', r)
        self.assertTrue(r['corps'])

    def test_raccords(self):
        from pathlib import Path
        racine = Path(__file__).resolve().parents[1] / 'agent'
        self.assertIn('data-ra122-decisions', (racine / 'relecture_adverse56122.py').read_text(encoding='utf-8'))
        js = (racine / 'static' / 'v56122-adverse.js').read_text(encoding='utf-8')
        self.assertIn("'/api440/m56122/strategie/'", js)
        self.assertIn('afficherDecisions(v)', js)
        self.assertIn('_hv8(desk, auth, prefix, m)', (racine / 'dossier5679.py').read_text(encoding='utf-8'))
        self.assertIn("'strategie56122'", (racine / 'export5688.py').read_text(encoding='utf-8'))
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/strategie/cadre'))
        self.assertFalse(standalone_auth.allowed('lecteur', 'POST', '/api440/m56122/strategie/cadre'))
        self.assertFalse(S.allowed('avocat', 'GET', S.PREFIXE + 'cadre'))      # lecture refusée par le module (POST seulement)


if __name__ == '__main__':
    unittest.main()

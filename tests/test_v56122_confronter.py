"""Dossiers et pièces fictifs. Sans serveur de fichiers, modèle ni réseau."""
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from agent import confronter56122 as C, vue_scindee56122 as V, docx_suivi56122 as D
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex
import test_agent as fixtures
import test_v440_office as t440
import test_v56122_scinde as scinde

A = ('avocate', 'avocat')
PROJET = '/Dossiers/DEMO/Projet de travail.docx'
SOURCE = '/Dossiers/DEMO/Correction de dette.pdf'
PHRASE = 'La dette financière brute est de 260 000 €.'
APRES = 'La dette financière brute provisoire est de 290 000 €.'
GARDE = 'Le prix reste soumis à la validation contradictoire des comptes de réalisation.'
EXTRAIT = 'La dette financière brute corrigée atteint 290 000 €.'
TEXTE = '[Page 1]\nUn document interne préparé pour cette seule démonstration.\n[Page 2]\n' + EXTRAIT


class Regles(unittest.TestCase):
    def analyse(self, projet, piece=''):
        return C.analyser([dict(block_id='b0', text=projet, simple=True)], piece)[0]

    def test_expertise(self):
        r = self.analyse('Les infiltrations proviennent de la façade.',
                         'Le constat ne permet pas de trancher entre la façade et le raccord.')
        self.assertIn('Origine', r[0]['titre'])
        self.assertIsNone(r[0]['page'])

    def test_contrat_deux_ecarts(self):
        r = self.analyse('Disponibilité de 99,5 %. Export sous dix jours calendaires.',
                         'Disponibilité de 99,9 %. Export de données sous vingt jours calendaires.')
        self.assertEqual(len(r), 2)
        self.assertIn('accord', r[1]['question'])

    def test_retours_ligne_pdf_et_variation(self):
        source = '[Page 2]\nLe chiffre de dette financière brute omet 30 000 € de principal. La dette\nfinancière brute atteint 290 000 €.'
        r = self.analyse(PHRASE, source)
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0]['extrait'] in source)
        self.assertEqual(r[0]['page'], 2)
        self.assertIn('290 000', r[0]['extrait'])
        self.assertTrue(self.analyse('Export sous dix jours calendaires.', 'Export sans\nfrais sous vingt jours calendaires.'))

    def test_egalite_formats(self):
        for v in ('260000 EUR', '260 000,00 euros', '260\u202f000 €', '260\u00a0000,00 €'):
            self.assertFalse(self.analyse(PHRASE, 'Dette brute de ' + v + '.'))

    def test_pas_de_confusion_de_postes(self):
        for s in ('Dette nette de 290 000 €.', 'Dette brute entre 210 000 € et 290 000 €.',
                  'Dette brute de 210 000 €. Dette brute de 290 000 €.', 'Dette brute de −290 000 €.'):
            self.assertFalse(self.analyse(PHRASE, s))
        self.assertFalse(self.analyse('Export sous dix jours ouvrés.', 'Export sous vingt jours calendaires.'))

    def test_interne_et_double_compte(self):
        r = self.analyse('Plafond interne [À compléter]. Prix = valeur − dette nette + trésorerie disponible.')
        self.assertEqual(len(r), 3)
        self.assertTrue(any('deux fois' in x['titre'] for x in r))

    def test_limites(self):
        with self.assertRaises(Stop):
            self.analyse('x' * (C.MAX_SOURCE+1))
        r, limite = C.analyser([dict(block_id='b'+str(i), text='[date]', simple=False) for i in range(30)], '')
        self.assertTrue(limite)
        self.assertEqual(len(r), C.MAX_ALERTES)
        self.assertFalse(r[0]['modifiable'])


class Comparaison(unittest.TestCase):
    def setUp(self):
        f = fixtures.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.d = Desk(f.c)
        self.addCleanup(self.d.db.close)
        self.nc = t440.FakeNextcloud()
        self.original = scinde.docx(PHRASE, GARDE)
        self.nc.add(PROJET, self.original)
        self.idx = DocumentIndex(self.d.c['state_dir'])
        self.addCleanup(self.idx.db.close)
        self.ajouter(SOURCE, TEXTE)
        self.sid = V.ouvrir(self.d, A, PROJET, self.nc)['id']
        self.key = C.pieces(self.d, self.s(), A)['pieces'][0]['id']

    def s(self):
        return V._session(self.d, self.sid, A[0])

    def ajouter(self, path, texte, matter='DOS-001', etag='tag', erreur=''):
        self.idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)',
                            (matter, path, etag, '2026-12-11', texte, erreur))
        self.idx.db.commit()

    def appel(self, route, data=None, owner=A[0], csrf='secret', role='avocat'):
        raw = json.dumps({'id': self.sid, **(data or {})}).encode()
        env = dict(HTTP_X_AXIORHUB_USER=owner, HTTP_X_AXIORHUB_ROLE=role, HTTP_ORIGIN='https://test.invalid',
                   HTTP_X_CSRF_TOKEN=csrf, CONTENT_TYPE='application/json', CONTENT_LENGTH=str(len(raw)))
        env['wsgi.input'] = io.BytesIO(raw)
        out = V.api(env, self.d, {'origin': env['HTTP_ORIGIN'], 'csrf': 'secret'}, '/cabinet', V.PREFIXE+route,
                    {'id': self.sid}, 'GET' if route in ('pieces','alertes','vue','exporter') else 'POST', self.nc)
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        return out['status'][:3], json.loads(out['body'])

    def correction(self):
        status, r = self.appel('confronter', {'piece': self.key})
        self.assertEqual(status, '200', r)
        a = r['alertes'][0]
        self.assertEqual(a['extrait'], EXTRAIT)
        self.assertEqual(a['page'], 2)
        self.assertEqual(a['projet'], PHRASE)
        self.assertTrue(r['piece']['ouvrir'].startswith('/cabinet/documents/edit?'))
        return {'piece': self.key, 'alerte': a['id'], 'texte': APRES}

    def test_lecture_revision_annulation_export(self):
        with patch.object(self.d, 'enqueue', side_effect=AssertionError('aucun modèle')), patch.object(self.d,'audit') as audit:
            data = self.correction()
            self.assertEqual(bytes(self.s()['docx']), self.original)
            status, r = self.appel('corriger', data)
            self.assertEqual(status, '200', r)
            self.assertEqual(self.appel('corriger', data)[0], '409')
            self.assertNotIn('290 000', str(audit.call_args_list))
        raw, nom, mime = V.exporter(self.d, self.sid, A[0])
        self.assertEqual([x['text'] for x in D.blocs(raw)], [APRES, GARDE])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read('word/document.xml').decode()
            self.assertIn('<w:ins ', xml)
            self.assertIn('<w:del ', xml)
            self.assertNotIn(EXTRAIT, xml)
        out = V.enregistrer(self.d, self.sid, A[0], self.nc)
        self.assertNotEqual(out['chemin'], PROJET)
        self.assertEqual(self.nc.download(self.nc.stat(PROJET)), self.original)
        V.annuler(self.d, self.sid, A[0])
        self.assertEqual(self.s()['docx'], self.original)
        self.assertFalse(self.s()['enregistre'])

    def test_modification_source_meme_etag(self):
        data = self.correction()
        self.ajouter(SOURCE, TEXTE.replace('290 000', '350 000'))
        self.assertEqual(self.appel('corriger', data)[0], '409')
        self.assertEqual(self.s()['version'], 0)

    def test_etag_modifie(self):
        data = self.correction()
        self.ajouter(SOURCE, TEXTE, etag='v2')
        self.assertEqual(self.appel('corriger', data)[0], '409')

    def test_course_copie(self):
        data = self.correction()
        ancienne = self.s()
        self.d.db.execute('UPDATE vs56122_sessions SET version=version+1 WHERE id=?', (self.sid,))
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'revue_modifiee'):
            C.corriger(self.d, ancienne, A, data)
        self.assertFalse(V.vue(self.d,self.sid,A[0])['propositions'])

    def test_dossier_et_utilisateur(self):
        self.ajouter('/Dossiers/AUTRE/tiers.pdf', TEXTE)
        self.ajouter('/Dossiers/DEMO/tiers.pdf', TEXTE, matter='AUTRE')
        self.ajouter(PROJET, TEXTE)
        self.assertEqual(len(self.appel('pieces')[1]['pieces']), 1)
        self.assertEqual(self.appel('pieces', owner='autre')[0], '404')
        self.assertEqual(self.appel('pieces', role='client')[0], '403')
        self.assertEqual(self.appel('confronter', {'piece': SOURCE})[0], '404')
        self.assertFalse(C._appartient([('/Dossiers/DEMO','DOS-001'),('/Dossiers/DEMO/Sous','autre')],
                                        'DOS-001','/Dossiers/DEMO/Sous/a.pdf'))

    def test_acces_revoque(self):
        data = self.correction()
        with patch('agent.membres5650.hidden_for', return_value={'DOS-001'}):
            self.assertEqual(self.appel('pieces')[0], '404')
            self.assertEqual(self.appel('corriger', data)[0], '404')
        self.assertEqual(self.s()['docx'], self.original)

    def test_revision_preexistante_lecture_seule(self):
        raw = D.appliquer(self.original,[dict(action='replace_text',block_id='b0',expected='260',replacement='240')])
        self.d.db.execute('UPDATE vs56122_sessions SET docx=? WHERE id=?',(raw,self.sid))
        self.d.db.commit()
        r = self.appel('confronter', {'piece': self.key})[1]
        a = r['alertes'][0]
        self.assertFalse(a['modifiable'])
        self.assertEqual(self.appel('corriger',dict(piece=self.key, alerte=a['id'], texte=APRES))[0], '400')
        self.assertEqual(self.s()['docx'],raw)

    def test_sans_copie_texte_piece_dans_audit_ou_propositions(self):
        self.ajouter(SOURCE, TEXTE.replace('atteint', 'selon le relevé privé atteint'))
        self.key = self.appel('pieces')[1]['pieces'][0]['id']
        r = self.appel('confronter', {'piece': self.key})[1]
        self.assertIn('relevé privé',r['alertes'][0]['extrait'])
        with patch.object(self.d,'audit') as audit:
            status,_=self.appel('corriger',dict(piece=self.key,alerte=r['alertes'][0]['id'],texte=APRES))
            self.assertEqual(status,'200')
            self.assertNotIn('relevé privé',str(audit.call_args_list))
            self.assertNotIn('relevé privé',str(V.vue(self.d,self.sid,A[0])))

    def test_alerte_non_reutilisable_sur_autre_session_du_meme_compte(self):
        data=self.correction()
        autre=V.ouvrir(self.d,A,PROJET,self.nc)['id']
        self.assertEqual(self.appel('corriger',dict(data,id=autre))[0],'409')
        self.assertEqual(V.vue(self.d,autre,A[0])['version'],0)

    def test_origine_jeton_reglage(self):
        data = self.correction()
        self.assertEqual(self.appel('corriger', data, csrf='faux')[0], '403')
        self.assertEqual(self.appel('corriger', dict(data, texte=PHRASE))[0], '400')
        self.assertEqual(self.appel('corriger', dict(data, alerte='autre'))[0], '409')
        self.assertEqual(self.appel('corriger', dict(data, texte='x\ny'))[0], '400')
        self.assertEqual(self.s()['version'], 0)

    def test_texte_partiel(self):
        self.ajouter(SOURCE, TEXTE + '\n[Page 3]\n')
        self.assertEqual(self.appel('confronter', {'piece': self.key})[0], '404')
        self.key = self.appel('pieces')[1]['pieces'][0]['id']
        self.assertEqual(self.appel('confronter', {'piece': self.key})[1]['error'], 'revue_incomplete')
        self.ajouter(SOURCE, '', erreur='ocr_desactive')
        self.assertFalse(self.appel('pieces')[1]['pieces'][0]['disponible'])

    def test_sans_index(self):
        with patch.object(C, '_index', side_effect=Stop('revue_index')):
            self.assertEqual(self.appel('confronter', {'piece': 'projet'})[0], '200')
            self.assertEqual(self.appel('pieces')[0], '503')

    def ouvrir_suivi(self):
        sortie=V.ouvrir(self.d,A,PROJET,self.nc)
        self.assertTrue(sortie['suivi_pieces'])
        self.sid=sortie['id']

    def test_suivi_du_projet_et_reprise(self):
        self.ouvrir_suivi()
        self.assertFalse(self.appel('alertes')[1]['lignes'])
        self.ajouter(SOURCE,TEXTE,etag='rectifiee')
        self.ajouter(SOURCE,TEXTE,etag='rectifiee')
        self.ouvrir_suivi()
        r=self.appel('alertes')[1]['lignes']
        self.assertEqual(len(r),1)
        e=r[0]
        self.assertEqual(e['type'],'Nouvelle version')
        self.assertIn('session='+self.sid,e['ouvrir'])
        self.assertTrue(e['ouvrir'].endswith('#confronter='+e['piece']))
        self.assertEqual(self.appel('confronter',{'piece':e['piece']})[1]['alertes'][0]['page'],2)
        self.assertEqual(self.appel('vu',{'repere':e['repere']},csrf='faux')[0],'403')
        self.assertEqual(self.appel('vu',{'repere':e['repere']})[0],'200')
        self.assertFalse(self.appel('alertes')[1]['lignes'])
        self.assertEqual(self.s()['docx'],self.original)

    def test_lecture_limitee_a_une_piece_et_une_version(self):
        self.ouvrir_suivi()
        self.ajouter('/Dossiers/DEMO/Annexe.pdf',TEXTE)
        self.ajouter('/Dossiers/DEMO/B.pdf',TEXTE)
        a,b=self.appel('alertes')[1]['lignes']
        self.assertEqual(a['type'],'Nouvelle pièce')
        self.assertEqual(self.appel('vu',{'repere':a['repere']})[0],'200')
        self.assertEqual(self.appel('alertes')[1]['lignes'],[b])
        self.ajouter('/Dossiers/DEMO/B.pdf',TEXTE,etag='v3')
        self.assertEqual(self.appel('vu',{'repere':b['repere']})[0],'409')
        self.assertEqual(len(self.appel('alertes')[1]['lignes']),1)

    def test_suivi_apres_retrait_et_session_privee(self):
        self.ouvrir_suivi()
        self.ajouter('/Dossiers/DEMO/Autre.pdf',TEXTE)
        self.assertFalse(self.appel('alertes', owner='autre')[1]['lignes'])
        self.assertTrue(self.appel('alertes')[1]['lignes'])
        with patch('agent.membres5650.hidden_for', return_value={'DOS-001'}):
            self.assertFalse(self.appel('alertes')[1]['lignes'])
            self.assertEqual(self.appel('vue')[0],'404')
            self.assertEqual(self.appel('exporter')[0],'404')

    def test_suivi_sans_texte_ni_alerte_sur_sa_propre_copie(self):
        self.ouvrir_suivi()
        versions=self.d.db.execute('SELECT versions FROM vs56122_suivi').fetchone()[0]
        self.assertNotIn('dette',versions)
        self.assertNotIn('290 000',versions)
        self.ajouter(PROJET,PHRASE)
        out=V.enregistrer(self.d,self.sid,A[0],self.nc)
        self.ajouter(out['chemin'],PHRASE)
        self.assertFalse(self.appel('alertes')[1]['lignes'])

    def test_suivi_index_indisponible_ne_bloque_pas_word(self):
        with patch.object(C, '_index', side_effect=Stop('revue_index')):
            r=V.ouvrir(self.d,A,PROJET,self.nc)
            self.assertFalse(r['suivi_pieces'])
            self.assertTrue(V.vue(self.d,r['id'],A[0])['apercu'])

    def test_suivi_signalement_lecture_impossible(self):
        self.ajouter('/Dossiers/DEMO/scan.pdf', '', erreur='ocr_desactive')
        lignes=self.appel('alertes')[1]['lignes']
        self.assertEqual(len(lignes),1)
        self.assertFalse(lignes[0]['disponible'])


if __name__ == '__main__':
    unittest.main()

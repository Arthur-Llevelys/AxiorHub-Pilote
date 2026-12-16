"""5.6.122 (lot HV, HV2) : « Reprise après une nouvelle pièce » — rattacher, sélectionner, mesurer l'effet, conserver, valider.

Faux Nextcloud (``test_v440_office.FakeNextcloud``), fausse messagerie, aucun réseau, aucun modèle. Données fictives (KERVILAC, MARTIN,
DURAND, DOS-001, example.test).
"""
import json
import unittest

import test_agent as fixtures
import test_v440_office as t440
from agent import assertions5689 as A, bibliotheque5639 as L, delta56100, docx_suivi56122 as D, file5651, reprise56122 as R, vue_scindee56122 as V
from agent.arret5643 import DETERMINISTIC
from agent.common import Stop
from agent.desk import Desk, JOBS

PIECE = '/Dossiers/DEMO/Pieces/Factures KERVILAC.docx'
ACTE = '/Dossiers/DEMO/Conclusions fictives MARTIN.docx'
PIECE_V1 = ['Relevé des factures de la société KERVILAC', 'Facture du 3 mars 2023 : 1 000 €', 'Facture du 12 avril 2023 : 2 500 €']
PIECE_V2 = ['Relevé des factures de la société KERVILAC', 'Facture du 3 mars 2023 : 1 000 €', 'Facture du 12 avril 2023 : 2 700 €']
ACTE_DEPART = ['CONCLUSIONS POUR MARTIN',
               'Les factures sont produites (pièce n° 2).',
               'Facture n° 1 : 1 000 €',
               'Facture n° 2 : 2 500 €',
               'Total : 3 500 €',
               'La seconde facture, de 2 500 €, reste impayée.']
ACTE_AVOCAT = ACTE_DEPART[:5] + ['La seconde facture, de 2 500 €, demeure impayée malgré la mise en demeure.']


def docx(lignes):
    return L.build_docx([(t, 'normal') for t in lignes], notice=False)


class Boite:
    deposes = []

    def __init__(self, cfg):
        self.cfg = cfg

    def append_draft(self, msg):
        Boite.deposes.append(msg)

    def verify_draft(self, msg):
        return {'uid': '1'}

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.nc = t440.FakeNextcloud()
        self.acteur = ('avocate', 'avocat')
        # projet de départ connu (première version importée), puis phrase réécrite par l'avocat dans le fichier actuel
        A.importer_version(self.desk, 'DOS-001', ACTE, docx(ACTE_DEPART), source_id='acte-1', categorie='projet')
        self.nc.add(ACTE, docx(ACTE_AVOCAT))
        self.brut_v1 = docx(PIECE_V1)
        self.v1 = A.importer_version(self.desk, 'DOS-001', PIECE, self.brut_v1, source_id='piece-2', emetteur='MARTIN',
                                     piece={'numero': '2', 'titre': 'Factures KERVILAC'})

    def nouvelle_version(self):
        v2 = A.importer_version(self.desk, 'DOS-001', PIECE, docx(PIECE_V2), source_id='piece-2')
        rid = R.signaler(self.desk, 'DOS-001', v2, self.acteur)
        R.mesurer(self.desk, rid, self.nc)
        return rid, R.vue(self.desk, self.acteur, rid)

    def par_code(self, v):
        out = {}
        for p in v['effet']['passages']:
            out.setdefault(p['code'], []).append(p)
        return out


class Valeurs(unittest.TestCase):
    def test_dates_et_montants(self):
        cles = dict(R.valeurs('Le 12 avril 2023, 2 500 € ; le 03/04/2023, 1.250,50 euros.'))
        self.assertIn(('date', '2023-04-12'), cles)
        self.assertIn(('date', '2023-04-03'), cles)
        self.assertIn(('montant', 250000), cles)
        self.assertIn(('montant', 125050), cles)

    def test_paires_par_passage_change(self):
        disparues, paires = R.paires(PIECE_V1, PIECE_V2)
        self.assertEqual(disparues, {('montant', 250000)})
        self.assertEqual(paires[('montant', 250000)][1], '2 700 €')

    def test_montant_ecrit_comme_l_avocat(self):
        self.assertEqual(R._format_montant(370000, '3 500 €'), '3 700 €')
        self.assertEqual(R._format_montant(370050, '3.500,00 euros'), '3.700,50 euros')
        self.assertEqual(R._format_montant(120000, '900 €'), '1200 €')


class Rattacher(Base):
    def test_reception_cree_une_seule_reprise_par_contenu(self):
        rid = R.signaler(self.desk, 'DOS-001', self.v1, self.acteur)
        self.assertEqual(R.signaler(self.desk, 'DOS-001', self.v1, self.acteur), rid)
        copie = A.importer_version(self.desk, 'DOS-001', '/Dossiers/DEMO/Copie factures.docx', self.brut_v1, source_id='autre')
        self.assertEqual(R.signaler(self.desk, 'DOS-001', copie, self.acteur), rid)           # même contenu, autre nom : même reprise
        n = self.desk.db.execute('SELECT count(*) FROM rp56122_reprises').fetchone()[0]
        self.assertEqual(n, 1)
        self.assertIn('reprise56122', JOBS)
        self.assertIn('reprise56122', DETERMINISTIC)                                            # utilisable IA en pause

    def test_crochet_de_reception_et_production_du_cabinet_exclue(self):
        delta56100.reception(self.desk, 'DOS-001', self.v1['version_id'], self.acteur)        # dossier non contentieux : la reprise existe quand même
        self.assertEqual(self.desk.db.execute('SELECT count(*) FROM rp56122_reprises').fetchone()[0], 1)
        projet = self.desk.db.execute("SELECT * FROM source_versions5689 WHERE path=?", (ACTE,)).fetchone()
        self.assertIsNone(R.signaler(self.desk, 'DOS-001', projet, self.acteur))

    def test_version_doublon_et_partie(self):
        rid, v = self.nouvelle_version()
        r = v['rattachement']
        self.assertEqual(r['version_de']['nom'], 'Factures KERVILAC.docx')
        self.assertEqual(v['partie'], 'MARTIN')                                                 # émetteur repris de la version précédente
        self.assertIn('MARTIN', r['parties'])
        self.assertEqual(v['numero'], '2')
        R.rattacher(self.desk, self.acteur, rid, 'DURAND')
        self.assertEqual(R.vue(self.desk, self.acteur, rid)['partie'], 'DURAND')
        brut = docx(['Autre contenu fictif'])
        copie = A.importer_version(self.desk, 'DOS-001', '/Dossiers/DEMO/Doublon.docx', brut, source_id='x')
        rid2 = R.signaler(self.desk, 'DOS-001', copie, self.acteur)
        autre = A.importer_version(self.desk, 'DOS-001', '/Dossiers/DEMO/Doublon bis.docx', brut, source_id='y')
        self.assertEqual(R.rattachement(self.desk, 'DOS-001', autre)['doublons'][0]['nom'], 'Doublon.docx')
        R.rattacher(self.desk, self.acteur, rid2, doublon='meme')
        self.assertEqual(R.vue(self.desk, self.acteur, rid2)['etat'], 'ecartee')


class Effet(Base):
    def test_passages_lies_trois_textes_et_conflit(self):
        rid, v = self.nouvelle_version()
        self.assertEqual(v['etat'], 'a_decider')
        c = self.par_code(v)
        ligne = next(p for p in c['valeur_disparue'] if p['extrait'] == 'Facture n° 2 : 2 500 €')
        self.assertEqual(ligne['proposition'], 'Facture n° 2 : 2 700 €')
        self.assertFalse(ligne['conflit'])                                                      # phrase du projet de départ : proposition par défaut
        self.assertEqual(ligne['depart'], 'Facture n° 2 : 2 500 €')
        phrase = next(p for p in c['valeur_disparue'] if 'demeure impayée' in p['extrait'])
        self.assertTrue(phrase['conflit'])                                                      # phrase réécrite par l'avocat : validée
        self.assertEqual(phrase['depart'], ACTE_DEPART[5])
        total = c['total_touche'][0]
        self.assertEqual(total['proposition'], 'Total : 3 700 €')
        self.assertEqual(total['lien'], 'calcul')
        self.assertEqual(c['piece_citee_version'][0]['detail'], 'pièce n° 2')
        self.assertNotIn('valeur_commune', c)                                                   # 1 000 € inchangé : rien à confronter
        sel = {o['cle']: o for o in v['selection']['outils']}
        self.assertTrue(sel['montants']['retenu'])
        self.assertTrue(sel['adverse']['retenu'])
        self.assertIn(sel['ia_note']['raison'], ('La pièce n’est pas une écriture de procédure.',))
        contexte = {x['cle']: x for x in v['selection']['contexte']}
        self.assertEqual(contexte['date']['source'], 'à préciser')

    def test_depart_inconnu_toute_phrase_validee(self):
        self.desk.db.execute('DELETE FROM source_versions5689 WHERE path=?', (ACTE,))
        self.desk.db.commit()
        _rid, v = self.nouvelle_version()
        self.assertEqual(v['effet']['passages'], [])                                            # plus de document du cabinet connu
        blocs = [{'block_id': 'b1', 'text': 'Facture n° 2 : 2 500 €'}]
        p = R.analyser(blocs, PIECE_V2, PIECE_V1, '2', 'Factures', None, 'acte.docx', ACTE)[0]
        self.assertTrue(p['conflit'])
        self.assertFalse(p['depart_connu'])

    def test_document_deja_transmis_averti(self):
        from agent import pieces520
        pieces520.ensure_schema(self.desk)
        from hashlib import sha256
        empreinte = sha256(self.nc.download(self.nc.stat(ACTE))).hexdigest()
        self.desk.db.execute('INSERT INTO pieces520_comms VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                             ('c1', 'DOS-001', 'd', 'b', '2026-12-01', 'Confrère', 1, 'Conclusions', empreinte, ACTE, '2026-12-01'))
        self.desk.db.commit()
        rid, v = self.nouvelle_version()
        doc = v['effet']['documents'][0]
        self.assertEqual(doc['transmis'][0]['nature'], 'communique')
        carte = [x for x in R.queue_items(self.desk, '/p', 'avocate', 'avocat') if x['object'] == 'reprise56122:' + rid][0]
        self.assertEqual(carte['priority'], 'haute')
        self.assertIn('dont 1 avec communication', carte['consequence'])
        self.assertNotIn('déjà été transmis', v['courriel']['corps'])
        self.assertNotIn('mise à jour suivra', v['courriel']['corps'])

    def test_depot_autre_dossier_puis_meme_dossier(self):
        from agent import livrables5689 as L
        rid, v = self.nouvelle_version()
        db = self.desk.db
        db.executescript(L.SCHEMA)
        sha = v['effet']['documents'][0]['sha']
        db.execute("""INSERT INTO prepared_items5689(id,document_id,version_id,matter_id,title,path,sha256,source_service,source_object_id,source_version,production_state,deposit_state,created,updated)
                      VALUES('fg','fg','v','AUTRE','Projet',?,?,'serveur','doc','v1','ready','depose','2026','2026')""", (ACTE,sha))
        ancien = {'documents':[{'chemin':ACTE, 'sha':sha, 'transmis':[{'nature':'depose'}]}]}
        R._relire_sorties(self.desk, 'DOS-001', ancien)
        self.assertFalse(ancien['documents'][0]['transmis'] or ancien['documents'][0]['indices_sortie'])
        db.execute("UPDATE prepared_items5689 SET matter_id='DOS-001' WHERE id='fg'")
        v = R.vue(self.desk, self.acteur, rid)
        self.assertFalse(v['effet']['documents'][0]['transmis'])
        self.assertEqual(v['effet']['documents'][0]['indices_sortie'][0]['nature'], 'depot')
        self.assertNotIn('déjà été transmis', v['courriel']['corps'])
        self.assertNotIn('mise à jour suivra', v['courriel']['corps'])

    def test_meme_chemin_autre_version_et_renommage(self):
        from agent import pieces520
        pieces520.ensure_schema(self.desk)
        self.desk.db.execute('INSERT INTO pieces520_comms VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                             ('c1','DOS-001','d','b','2026-12-01','Confrère',1,'Conclusions','a'*64,ACTE,'2026-12-01'))
        rid, v = self.nouvelle_version()
        d = v['effet']['documents'][0]
        self.assertEqual(d['indices_sortie'][0]['nature'],'version')
        self.assertFalse(d['transmis'])
        self.assertFalse(R.transmissions(self.desk,'AUTRE',ACTE,'a'*64))
        self.assertEqual(R.transmissions(self.desk,'DOS-001','/renomme.docx','a'*64)[0]['nature'],'communique')
        self.assertNotIn('déjà été transmis', v['courriel']['corps'])

    def test_lien_acces_et_declaration_sans_reveler_la_preuve(self):
        rid, v = self.nouvelle_version()
        db = self.desk.db
        from agent import gestion5697 as gestion
        gestion.schema(self.desk)
        fichiers = json.dumps([{'path':ACTE,'sha256':v['effet']['documents'][0]['sha']}])
        traces = {}
        db.execute("""INSERT INTO remises5697(id,matter,cle,destinataire,destinataire_type,canal,fichiers,etat,cree_par,created,updated)
                      VALUES('test-hv','DOS-001','test-hv','client@example.test','client','lien',?,'partage_actif','avocate','2026-12-01','2026-12-01')""", (fichiers,))
        def lire():
            db.execute("UPDATE remises5697 SET preuve=? WHERE id='test-hv'", (json.dumps(traces),))
            return R.vue(self.desk, self.acteur, rid)['effet']['documents'][0]
        d = lire()
        self.assertFalse(d['transmis'] or d['indices_sortie'])
        traces['acces']={'constat':'Secret-test', 'date':'2026-12-02'}
        d = lire()
        self.assertFalse(d['transmis'])
        self.assertEqual(d['indices_sortie'][0]['nature'],'acces')
        traces['transmission']={'preuve':'Secret-test','date':'2026-12-01'}
        d = lire()
        self.assertEqual(d['transmis'][0]['nature'],'transmission')
        self.assertNotIn('Secret-test',json.dumps(d))
        db.execute("UPDATE remises5697 SET preuve='{' WHERE id='test-hv'")
        d = R.vue(self.desk, self.acteur, rid)['effet']['documents'][0]
        self.assertFalse(d['transmis'])
        self.assertEqual(d['indices_sortie'][0]['nature'],'incomplet')


class Valider(Base):
    def test_conflit_a_trancher_puis_vue_scindee(self):
        original = self.nc.download(self.nc.stat(ACTE))  # même archive, sans recréer un ZIP daté après la manipulation
        rid, v = self.nouvelle_version()
        with self.assertRaises(Stop) as ctx:
            R.appliquer(self.desk, self.acteur, rid, self.nc)
        self.assertEqual(str(ctx.exception), 'conflits_a_trancher')
        conflit = next(p for p in v['effet']['passages'] if p['conflit'] and p['proposition'])
        with self.assertRaises(Stop):
            R.decider(self.desk, self.acteur, rid, conflit['id'], 'modifier', conflit['extrait'])  # texte inchangé : refusé
        R.decider(self.desk, self.acteur, rid, conflit['id'], 'garder')
        out = R.appliquer(self.desk, self.acteur, rid, self.nc)
        self.assertEqual(len(out['sessions']), 1)
        sid = out['sessions'][0]['session']
        vs = V.vue(self.desk, sid, 'avocate')
        self.assertEqual(len(vs['propositions']), 2)                                            # ligne et total ; la phrase validée est gardée
        for p in vs['propositions']:
            V.decider(self.desk, sid, 'avocate', p['id'], 'appliquer')
        chemin = V.enregistrer(self.desk, sid, 'avocate', self.nc)['chemin']
        textes = [b['text'] for b in D.blocs(self.nc.download(self.nc.stat(chemin)))]
        self.assertIn('Total : 3 700 €', textes)
        self.assertIn(ACTE_AVOCAT[5], textes)                                                   # phrase validée à l'identique
        self.assertEqual(self.nc.download(self.nc.stat(ACTE)), original)               # original intact
        self.assertEqual(R.vue(self.desk, self.acteur, rid)['sorties'][0]['etat'], 'preparee')

    def test_courriel_brouillon_jamais_envoye(self):
        rid, v = self.nouvelle_version()
        ancien = R._boite
        R._boite = Boite
        self.addCleanup(setattr, R, '_boite', ancien)
        Boite.deposes = []
        with self.assertRaises(Stop):
            R.courriel(self.desk, self.acteur, rid, '', v['courriel']['objet'], v['courriel']['corps'])
        out = R.courriel(self.desk, self.acteur, rid, 'client@example.test', v['courriel']['objet'], v['courriel']['corps'])
        self.assertIn('Rien n’a été envoyé', out['message'])
        self.assertEqual(len(Boite.deposes), 1)
        self.assertEqual(Boite.deposes[0]['X-AxiorHub-Origine'], 'reprise56122')
        self.assertEqual({s['cle']: s['etat'] for s in R.vue(self.desk, self.acteur, rid)['sorties']}['courriel'], 'deposee')

    def test_bordereau_note_et_fin_de_la_carte(self):
        rid, _v = self.nouvelle_version()
        R.bordereau(self.desk, self.acteur, rid, 'adverse', '2')
        row = self.desk.db.execute("SELECT numero, cote FROM contentieux_exhibits5689 WHERE matter='DOS-001'").fetchone()
        self.assertEqual((row['numero'], row['cote']), ('2', 'adverse'))
        out = R.note(self.desk, self.acteur, rid, self.nc)
        self.assertTrue(out['chemin'].endswith('.docx'))
        texte = ' '.join(b['text'] for b in D.blocs(self.nc.download(self.nc.stat(out['chemin']))))
        self.assertIn('Passages à revoir', texte)
        self.assertIn('jamais communiquée', texte)
        self.assertTrue([x for x in R.queue_items(self.desk, '/p', 'avocate', 'avocat') if x['object'] == 'reprise56122:' + rid])
        R.terminer(self.desk, self.acteur, rid)
        self.assertFalse([x for x in R.queue_items(self.desk, '/p', 'avocate', 'avocat') if x['object'] == 'reprise56122:' + rid])
        with self.assertRaises(Stop):
            R.decider(self.desk, self.acteur, rid, 'x', 'rien')


class Acces(Base):
    def test_routes_roles_et_file(self):
        self.assertTrue(R.allowed('assistant', 'GET', 'm56122/reprise/vue'))
        self.assertTrue(R.allowed('avocat', 'POST', 'm56122/reprise/appliquer'))
        self.assertFalse(R.allowed('avocat', 'GET', 'm56122/reprise/appliquer'))
        self.assertFalse(R.allowed('client', 'GET', 'm56122/reprise/vue'))
        self.assertIn('reprise_piece', file5651.FILTERS['decider'])
        self.assertIn('reprise56122', R.__name__)
        from agent import export5688
        self.assertIn('reprise56122', export5688.MODULES_DECLARANTS)

    def test_dossier_reserve_et_traductions(self):
        rid, _v = self.nouvelle_version()
        from agent import membres5650
        ancien = membres5650.hidden_for
        membres5650.hidden_for = lambda *a, **k: frozenset({'DOS-001'})
        self.addCleanup(setattr, membres5650, 'hidden_for', ancien)
        with self.assertRaises(Stop) as ctx:
            R.vue(self.desk, ('stagiaire', 'assistant'), rid)
        self.assertEqual(str(ctx.exception), 'reprise_introuvable')
        import pathlib
        racine = pathlib.Path(R.__file__).parent
        script = (racine / 'static' / 'v56122-reprise.js').read_text(encoding='utf-8')
        for langue in ('en', 'de', 'es'):
            table = json.loads((racine / 'locales' / ('ecrans_%s.json' % langue)).read_text(encoding='utf-8'))
            manquants = [t for t in ('Reprise après une nouvelle pièce', 'Rattacher', 'Sélectionner', 'Mesurer l’effet', 'Valider', 'Projet de départ',
                                     'Votre version', 'Proposition', 'Phrase validée : choix requis', 'Déposer dans les brouillons')
                         + tuple(x[1] for x in R.RAISONS.values()) + tuple(R.DECISIONS.values()) + tuple(R.MESSAGES.values()) if t not in table]
            self.assertEqual(manquants, [], langue)
        self.assertIn('textContent', script)
        self.assertNotIn('innerHTML', script)


if __name__ == '__main__':
    unittest.main()

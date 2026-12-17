"""Cas fictifs et tests de non-régression des quatre chantiers HV."""
import json
import unittest
from unittest.mock import patch

import test_v56122_hv2 as h
from agent import relecture_adverse56122 as RA, suite56122 as S, membres5650
from agent.common import Stop

MID = 'DOS-001'


def chiffres(plafond='995000'):
    x = dict(date='2026-09-30', devise='EUR', confirme=True, clause='Projet 2, § 3', plafond=plafond)
    for k,m in zip(('valeur_entreprise','dette_brute','tresorerie','bfr_constate','bfr_cible','nouvelle_dette'),
                   ('1 200 000','260000','60000','100000','120000','290 000,00')):
        x[k] = {'montant':m,'emplacement':'Annexe 2 · '+k}
    return x


class Formule(unittest.TestCase):
    def test_deux_ecarts(self):
        c = S.calcul(chiffres())
        self.assertEqual([c[k] for k in ('avant','apres','variation','variante','ecart')],
                         ['980 000 €','950 000 €','-30 000 €','1 010 000 €','60 000 €'])
        self.assertTrue(c['autorise'] and c['variante_hors_mandat'])
        self.assertNotIn('995',json.dumps(c))
        self.assertIn('ni offre ni acceptation',c['courriel']['corps'])
        self.assertNotIn('nous proposons',c['courriel']['corps'])

    def test_plafond(self):
        for cap in ('930000','950000'):
            c = S.calcul(chiffres(cap))
            self.assertFalse(c['autorise'] or c['clause'] or c['courriel']['corps'])

    def test_entrees_invalides(self):
        for d in [dict(confirme=False),dict(date='2026-02-31'),dict(devise='USD'),dict(clause=''),
                  dict(plafond='1 00'),dict(plafond=900000.),dict(plafond='NaN'),dict(nouvelle_dette={}),
                  dict(dette_brute={'montant':'0','emplacement':'  '})]:
            with self.assertRaises(Stop):
                S.calcul(dict(chiffres(),**d))


class Suivi(h.Base):
    def test_production_sans_ouverture(self):
        S.tracer(self.desk,'trav-1',MID,[dict(chemin=h.ACTE,document_id='doc',version_id='v')],
                 [dict(path=h.PIECE,sha256=self.v1['sha256']),dict(path=h.ACTE)])
        rid,v=self.nouvelle_version()
        self.assertEqual(v['effet']['documents'][0]['suivi']['travail'],'trav-1')
        self.assertTrue(v['effet']['precautions'])
        self.assertEqual(len(json.loads(self.desk.db.execute('SELECT sources FROM hv56122_usages').fetchone()[0])),1)
        self.assertEqual(len(h.R.queue_items(self.desk)),1)

    def test_fusion_seulement_si_meme_version(self):
        rid,v=self.nouvelle_version()
        self.desk.db.execute("UPDATE source_versions5689 SET etag='tag2' WHERE path=? AND etat='courante'",(h.PIECE,))
        p=dict(etag='tag2',path=h.PIECE,disponible=True)
        self.assertEqual(S.carte_commune(self.desk,MID,p,'/cab'),'/cab/reprise?id='+rid)
        for q in (dict(etag=''),dict(etag='tag3'),dict(disponible=False),dict(path=h.ACTE)):
            self.assertFalse(S.carte_commune(self.desk,MID,dict(p,**q),''))
        self.assertFalse(S.carte_commune(self.desk,'autre',p,''))

    def test_document_illisible_et_piece_retiree(self):
        rid,v=self.nouvelle_version()
        self.desk.db.execute("UPDATE source_versions5689 SET etat='retiree' WHERE path=?", (h.PIECE,))
        h.R.mesurer(self.desk,rid,h.t440.FakeNextcloud())
        v=h.R.vue(self.desk,self.acteur,rid)
        self.assertTrue(v['effet']['erreurs'] and v['effet']['precautions'])
        self.assertEqual(v['etat'],'a_decider')
        with self.assertRaisesRegex(Stop,'trace_incomplete'):
            h.R.courriel(self.desk,self.acteur,rid,'','','message')

    def test_dossier_non_autorise_avant_limite(self):
        rid,_=self.nouvelle_version()
        with patch.object(membres5650,'hidden_for',return_value=frozenset({MID})):
            self.assertFalse(h.R.queue_items(self.desk,'',*self.acteur))
            with self.assertRaises(Stop):
                S.recalculer(self.desk,self.acteur,rid,{},self.nc)


class Cession(h.Base):
    def preparer(self,cap='995000'):
        self.nc.add(h.ACTE,h.docx(['Le prix de cession des titres est fixé à 980 000 € sous réserve de vérification.',
                                    'Autre montant de 980 000 € à vérifier.']))
        rid,v=self.nouvelle_version()
        data=dict(chiffres(cap),revision=v['effet']['revision'])
        S.recalculer(self.desk,self.acteur,rid,data,self.nc)
        return rid,h.R.vue(self.desk,self.acteur,rid),data

    def test_revision_word_et_note(self):
        rid,v,data=self.preparer()
        # 5.6.123 : sans les identifiants aléatoires (hexadécimal), qui peuvent contenir « 995 » par hasard
        self.assertNotIn('995',json.dumps({k:x for k,x in v['effet']['cession'].items() if k not in ('id','piece_version')}))
        self.assertNotIn('995',v['courriel']['corps'])
        self.assertIn('950 000 €',v['courriel']['corps'])
        ps=[p for p in v['effet']['passages'] if p.get('calcul')]
        self.assertEqual(len(ps),1)
        self.assertTrue(ps[0]['conflit'])
        self.assertIn('950 000 € sous réserve',ps[0]['proposition'])
        with self.assertRaisesRegex(Stop,'conflits_a_trancher'):
            h.R.appliquer(self.desk,self.acteur,rid,self.nc)
        with self.assertRaisesRegex(Stop,'cession_interne'):
            h.R.decider(self.desk,self.acteur,rid,ps[0]['id'],'modifier','Mon plafond est de 995 000 €.')
        h.R.decider(self.desk,self.acteur,rid,ps[0]['id'],'proposition')
        sid=h.R.appliquer(self.desk,self.acteur,rid,self.nc)['sessions'][0]['session']
        self.assertEqual(len(h.V.vue(self.desk,sid,self.acteur[0])['propositions']),1)
        note='\n'.join(h.R.note_lignes(self.desk,h.R._reprise(self.desk,rid),v))
        self.assertIn('60 000 €',note)
        self.assertIn('Annexe 2',note)
        with self.assertRaisesRegex(Stop,'cession_changee'):
            S.recalculer(self.desk,self.acteur,rid,data,self.nc)

    def test_garde_courriel(self):
        rid,v,_=self.preparer()
        with patch.object(h.R,'_boite') as boite:
            with self.assertRaisesRegex(Stop,'cession_courriel'):
                h.R.courriel(self.desk,self.acteur,rid,'vendeur@example.invalid',v['courriel']['objet'],'995 000 €')
            boite.assert_not_called()
        h.R.mesurer(self.desk,rid,self.nc)
        with self.assertRaisesRegex(Stop,'cession_a_recalculer'):
            h.R.courriel(self.desk,self.acteur,rid,'x','objet','corps')

    def test_recalcul_apres_remesure(self):
        rid,v,_=self.preparer()
        h.R.mesurer(self.desk,rid,self.nc)
        v=h.R.vue(self.desk,self.acteur,rid)
        S.recalculer(self.desk,self.acteur,rid,dict(chiffres(),revision=v['effet']['revision']),self.nc)
        v=h.R.vue(self.desk,self.acteur,rid)
        self.assertFalse(v['effet'].get('recalcul_requis'))
        self.assertIn('950 000 €', v['courriel']['corps'])

    def test_retrait_registre(self):
        rid,v,_=self.preparer()
        ident=h.R._reprise(self.desk,rid)['version_id']
        h.A.retirer_source(self.desk,MID,ident,*self.acteur)
        v=h.R.vue(self.desk,self.acteur,rid)
        self.assertFalse(v['courriel']['corps'] or v['effet']['passages'])
        self.assertTrue(v['effet']['source_indisponible'])

    def test_prix_bloque(self):
        rid,v,_=self.preparer('940000')
        self.assertFalse(v['courriel']['corps'])
        with self.assertRaisesRegex(Stop,'cession_interne'):
            h.R.appliquer(self.desk,self.acteur,rid,self.nc)

    def test_version_word_changee(self):
        rid,v,_=self.preparer()
        self.nc.add(h.ACTE,h.docx(['Un autre prix de cession des titres.']))
        data=dict(chiffres(),revision=v['effet']['revision'])
        with self.assertRaisesRegex(Stop,'cession_changee'):
            S.recalculer(self.desk,self.acteur,rid,data,self.nc)


class Adverse(h.Base):
    def litige(self,phrase='Les infiltrations proviennent de la façade.'):
        self.nc.add(h.ACTE,h.docx(['Assignation en référé-expertise',phrase]))
        for i,t in enumerate(('Le constat ne permet pas de trancher entre la façade et le raccord.',
                              'Des traces d’humidité apparaissent au raccord de la fenêtre.')):
            h.A.importer_version(self.desk,MID,'/Dossiers/DEMO/Pieces/Note%d.docx'%i,h.docx([t]),source_id='note-%d'%i)
        return RA.relire(self.desk,self.acteur,h.ACTE,'2026-12-11',self.nc)

    def test_deux_pieces_et_acces(self):
        v=self.litige()
        o=next(x for x in v['objections'] if x['code']=='pieces_rapprochees')
        self.assertEqual(len(o['preuves']),2)
        self.assertTrue(o['ancre'] and o['question'] and o['effet_demande'])
        self.assertFalse(o['proposition'])
        self.assertEqual(o['plan']['tache'],'expertise')
        self.assertTrue(S.justifie(self.desk,MID,o))
        with patch.object(membres5650,'hidden_for',return_value=frozenset({MID})):
            with self.assertRaises(Stop):
                RA.vue(self.desk,v['id'],*self.acteur)

    def test_ambiguite_deja_dite(self):
        v=self.litige('Les infiltrations pourraient provenir de la façade ou du raccord.')
        self.assertFalse([x for x in v['objections'] if x['code']=='pieces_rapprochees'])

    def test_source_retiree_apres_choix(self):
        v=self.litige()
        o=next(x for x in v['objections'] if x['code']=='pieces_rapprochees')
        RA.decider(self.desk,self.acteur,v['id'],o['id'],'modifier','La cause reste à établir.')
        self.desk.db.execute("UPDATE source_versions5689 SET etat='retiree' WHERE version_id=?",(o['preuves'][0]['hv_version'],))
        x=next(x for x in RA.vue(self.desk,v['id'],*self.acteur)['objections'] if x['id']==o['id'])
        self.assertTrue(x['obsolete'] and not x['preuves'])
        with self.assertRaisesRegex(Stop,'trace_incomplete'):
            RA.appliquer(self.desk,self.acteur,v['id'],self.nc)


class IndexReel(unittest.TestCase):
    def test_rattachement_exact_et_repli(self):
        import test_v56122_confronter as cote
        f = cote.Comparaison()
        f.setUp()
        self.addCleanup(f.doCleanups)
        piece = "/Dossiers/DEMO/Rectificatif.docx"
        f.ouvrir_suivi()
        f.ajouter(piece, cote.TEXTE, etag='tag-courant')
        version = h.A.importer_version(f.d,MID,piece,h.docx([cote.TEXTE]),
                                       etag='tag-courant',source_id='externe')
        rid=h.R.signaler(f.d,MID,version,cote.A)
        e=f.appel('alertes')[1]['lignes'][0]
        self.assertTrue(e['reprise'].endswith('/reprise?id='+rid))
        f.ajouter(piece,cote.TEXTE,etag='plus-recente')
        self.assertNotIn('reprise',f.appel('alertes')[1]['lignes'][0])


class Finlande(h.Base):
    def configurer(self, premier, second=''):
        from agent import juridiction56120 as J
        J.ensure_schema(self.desk)
        v = J.etat_dossier(self.desk, MID)['version']
        J.enregistrer_droit_dossier(self.desk,*self.acteur,MID,
            dict(droit=premier,secondaire=second,version=v,cle='essai-hv-finlande-'+str(v)))
        self.assertEqual(J.droits(self.desk,MID),[premier]+([second] if second else []))

    def test_finlande_seule_pas_de_fondement_francais(self):
        self.configurer('FI')
        rid,v=self.nouvelle_version()
        self.assertEqual(v['selection']['droits'],['FI'])
        self.assertIn('Finlex',v['selection']['avertissement'])
        self.assertFalse(next(x for x in v['selection']['outils'] if x['cle']=='textes')['retenu'])
        with patch.object(RA,'fondement',side_effect=AssertionError('contrôle français inattendu')), \
                patch.object(RA,'jurisprudence',side_effect=AssertionError('jurisprudence française inattendue')):
            lecture=RA.relire(self.desk,self.acteur,h.ACTE,'2026-12-11',self.nc)
        self.assertEqual(lecture['droits'],['FI'])
        self.assertIn('Finlex',lecture['avertissement'])

    def test_dossier_mixte_apres_la_mesure(self):
        rid,v=self.nouvelle_version()
        self.configurer('FR','FI')
        sel=h.R.vue(self.desk,self.acteur,rid)['selection']
        self.assertEqual(sel['droits'],['FR','FI'])
        self.assertIn(' + ',next(x['valeur'] for x in sel['contexte'] if x['cle']=='droit'))
        self.assertIn('Finlex',sel['avertissement'])
        self.configurer('FI','FR')
        self.assertEqual(h.R.vue(self.desk,self.acteur,rid)['selection']['droits'],['FI','FR'])

    def test_changement_de_droit_annule_l_appui(self):
        h.A.importer_version(self.desk,MID,'/Dossiers/DEMO/Pieces/Note.docx',
            h.docx(['Deux hypothèses subsistent pour les infiltrations entre le raccord et la façade.']),source_id='analyse')
        self.nc.add(h.ACTE,h.docx(['Projet d’assignation en référé-expertise','Les infiltrations proviennent de la façade.']))
        v=RA.relire(self.desk,self.acteur,h.ACTE,'2026-12-11',self.nc)
        o=next(x for x in v['objections'] if x['code']=='pieces_rapprochees')
        RA.decider(self.desk,self.acteur,v['id'],o['id'],'modifier','La cause reste à établir.')
        self.configurer('FI')
        actuel=RA.vue(self.desk,v['id'],*self.acteur)
        self.assertEqual(actuel['a_appliquer'],0)
        self.assertTrue(next(x for x in actuel['objections'] if x['id']==o['id'])['obsolete'])
        with self.assertRaises(Stop):
            RA.appliquer(self.desk,self.acteur,v['id'],self.nc)

    def test_catalogue_et_texte_original(self):
        from agent import ecrans5632 as E
        table=E.dictionary('fi')
        for cle in ('Mesurer mon temps','Cession de titres · contrôler le prix',S.consigne(['FI'])):
            self.assertIn(cle,table)
            self.assertNotEqual(E.phrase(cle,table),cle)
        self.assertEqual(E.phrase('Mesurer mon temps',table),'Mittaa työaikani')

    def test_cache_sur_nouvelle_base(self):
        import sqlite3
        from types import SimpleNamespace
        from agent import juridiction56120 as J
        cle = 'cache-hv-test-commun'
        self.addCleanup(J._PRETS.discard,cle)
        for _ in range(2):
            db = sqlite3.connect(':memory:')
            self.addCleanup(db.close)
            bureau = SimpleNamespace(db=db,_schema_key=cle)
            J.ensure_schema(bureau)
            self.assertIn('secondaire',{row[1] for row in db.execute('PRAGMA table_info(juridiction56120_dossiers)')})

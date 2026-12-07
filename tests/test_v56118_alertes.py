"""5.6.118 (lot H, H2) : alertes regroupées, sans répétition — une carte par dossier et par événement, dans la file commune.

Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, example.test ; SIREN fictifs). Aucun appel réseau : le BODACC répond par un
faux client ; les deux postes du dernier cas échangent sur la boucle locale (harnais de ``test_v56108_sync``). Aucun modèle.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import unittest
from zoneinfo import ZoneInfo

from agent import accueil56100 as a100, accueil_web5696 as acc, alertes56118 as A, crm5688, delta56100 as D, echeances450, file5651
from agent import memoire5651 as mem, registres5688 as reg, tableau5688, veille56117
from agent.common import Stop
from agent.desk import Desk
from dates_relatives import jour as jour_cabinet
import test_agent as fixtures
import test_v5688_crm as t88
import test_v56117_a as t117

MID = 'DOS-001'
AVOCATE = 'avocate@example.test'


def cartes(desk, prefix='', matter=None, actor='cabinet', role='administrateur'):
    return file5651.items(desk, prefix, matter, '', frozenset(), actor=actor, role=role)


# ============================================================================================ BODACC (veille56117)
class Bodacc(t88.Base):
    def setUp(self):
        super().setUp()
        self.matters()
        self.contact(siren=t88.SIREN, matter=MID)       # société partie du dossier DOS-001 (contact relié)
        crm5688.suivre(self.d, AVOCATE, {'siren': t88.SIREN, 'nom': 'ZORVAL', 'evenements': list(crm5688.EVENEMENTS)})
        self.jour = jour_cabinet(-3).isoformat()
        self.initiale = t88.rec(famille='collective', lib='Procédures collectives', dateparution=self.jour, jugement='{"nature": "Jugement d\'ouverture"}')

    def installer(self, faux):
        self.http = faux
        reg.HTTP_FACTORY = faux

    def lire(self, fois=1):
        for _ in range(fois):
            when = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(timespec='seconds')
            self.d.db.execute('UPDATE societes5688 SET dernier_ok=?,dernier_essai=?', (when, when))
            if self.d.db.execute("SELECT 1 FROM sqlite_master WHERE name='registres_cache5688'").fetchone():
                self.d.db.execute('DELETE FROM registres_cache5688')
            self.d.db.commit()
            crm5688.verifier(self.d, attente=lambda s: None)

    def bodacc(self):
        return [i for i in cartes(self.d) if str(i['object']).startswith('bodacc:')]

    def test_dix_lectures_de_la_meme_annonce_une_seule_carte(self):
        self.installer(t117.FauxPages([self.initiale]))
        self.lire(10)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM annonces5688').fetchone()[0], 1)
        c = self.bodacc()
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]['matter'], c[0]['alerte'], c[0]['class']), (MID, 'changement', 'changement'))   # rattachée au dossier par le SIREN
        avant = c[0]['revision']
        self.lire(2)
        self.assertEqual([x['revision'] for x in self.bodacc()], [avant])                # empreinte sans heure de contrôle : rien ne bouge
        self.assertNotIn('Procédures collectives', crm5688.today_html(self.d, '', compact=True))   # pas répétée dans le bloc de la veille
        self.assertIn('vue=file&amp;file=changement', crm5688.today_html(self.d, '', compact=True))

    def test_ecartee_reste_fermee_puis_nouvel_avis_rouvre_avec_raison_et_ancienne_decision(self):
        self.installer(t117.FauxPages([self.initiale]))
        self.lire()
        c = self.bodacc()[0]
        file5651.decide(self.d, AVOCATE, c['key'], 'approuve', c['revision'])
        self.assertEqual(crm5688.alertes(self.d), [])                                     # « vue » pour tout le cabinet, comme sur la page Veille
        self.lire(5)
        self.assertEqual(self.bodacc(), [])                                               # relue telle quelle : reste fermée
        rect = t88.rec('B202602201234', famille='collective', lib='Procédures collectives', dateparution=jour_cabinet(-1).isoformat(), typeavis='rectificatif',
                       typeavis_lib='Avis rectificatif', jugement='{"nature": "Jugement d\'ouverture (date rectifiée)"}',
                       parutionavisprecedent='{"nomPublication": "BODACC B", "numeroParution": "20260210", "dateParution": "%s", "numeroAnnonce": "3408"}' % self.jour)
        self.installer(t117.FauxPages([rect, self.initiale]))
        self.lire()
        c2 = self.bodacc()
        self.assertEqual(len(c2), 1)                                                      # la même alerte, rouverte : aucune seconde carte
        self.assertEqual(c2[0]['key'], c['key'])
        r = c2[0]['reouverte']
        self.assertEqual(r['raison'], 'Alerte rouverte : avis rectificatif publié au BODACC')
        self.assertEqual(r['par'], AVOCATE)
        html = file5651.carte_html(c2[0], '/p')
        self.assertIn('data-q51-reouverte', html)
        self.assertIn('>Décision précédente</a>', html)
        self.assertIn(AVOCATE, html)
        self.assertEqual(veille56117.versions(self.d, 'B202602103408')[0]['vu_par'], AVOCATE)   # l'ancienne décision reste consultable
        actions, _ = a100.classer(self.d, '/p', 'cabinet', 'administrateur', frozenset())
        ligne = next(a for a in actions if a.get('alerte') == 'changement')
        self.assertEqual(ligne['raison'], 'Alerte rouverte : avis rectificatif publié au BODACC')
        self.assertEqual(ligne['categorie'], 'decision')


# ============================================================================================ pièces reçues, dates (delta56100)
class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        D.ensure_schema(self.desk)
        echeances450.ensure_schema(self.desk)
        self.n = 0

    def note(self, titre, dates=(), etat='a_relire', matter=MID):
        self.n += 1
        now = (datetime.now(timezone.utc) + timedelta(seconds=self.n)).isoformat()
        rid = 'dl-%024d' % self.n
        self.desk.db.execute('INSERT INTO delta56100_resultats(id,cabinet,event_id,dossier,piece_id,version_id,sha256,baseline_id,titre,etat,dates,created,updated) '
                             'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                             (rid, 'cab', 'ev-%d' % self.n, matter, 'src-%d' % self.n, 'v-%d' % self.n, hashlib.sha256(titre.encode()).hexdigest(), 'base', titre, etat,
                              json.dumps([{'date': d, 'ancre': 'n1', 'statut': 'a_verifier', 'libelle': 'À vérifier'} for d in dates]), now, now))
        self.desk.db.commit()
        return rid

    def groupe(self, prefixe='delta56100:'):
        return [i for i in cartes(self.desk, '/p') if str(i['object']).startswith(prefixe)]


class PiecesRecues(Base):
    def test_trois_pieces_d_un_meme_dossier_une_seule_carte(self):
        rids = [self.note(t) for t in ('Conclusions ZORVAL n° 2', 'Pièce adverse 14', 'Bordereau KERVILAC')]
        c = self.groupe()
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['title'], 'Nouvelles écritures : 3 pièces reçues')
        self.assertEqual(len(c[0]['elements']), 3)
        self.assertIn('Bordereau KERVILAC', c[0]['consequence'])
        file5651.decide(self.desk, AVOCATE, c[0]['key'], 'approuve', c[0]['revision'])
        self.assertEqual(self.groupe(), [])
        self.desk.db.execute("UPDATE delta56100_resultats SET etat='retenu' WHERE id=?", (rids[0],))   # une note traitée sort du groupe
        self.desk.db.commit()
        self.assertEqual(self.groupe(), [])                                               # aucun élément nouveau : la carte reste fermée
        self.note('Conclusions ZORVAL n° 3')
        c = self.groupe()
        self.assertEqual(len(c), 1)                                                       # pièce nouvelle : rouverte, avec sa raison
        self.assertEqual(c[0]['reouverte']['raison'], 'Alerte rouverte : 1 nouvelle(s) pièce(s) reçue(s) depuis votre décision')
        self.assertEqual((c[0]['reouverte']['etat'], c[0]['reouverte']['par']), ('approuve', AVOCATE))
        lignes, _ok = acc.actions_file(self.desk, '/p', 'cabinet', 'administrateur', frozenset())
        ligne = next(a for a in lignes if a['_alerte'] == 'nouveau_document')
        self.assertEqual(ligne['nature'], 'file')                                         # carte rouverte : raison et décision précédente dans le volet

    def test_une_seule_piece_ouvre_sa_note(self):
        rid = self.note('Conclusions ZORVAL')
        c = self.groupe()
        self.assertEqual(c[0]['title'], 'Nouvelles écritures : Conclusions ZORVAL')
        self.assertTrue(c[0]['href'].endswith('#delta-' + rid))
        lignes, _ok = acc.actions_file(self.desk, '/p', 'cabinet', 'administrateur', frozenset())
        self.assertEqual(next(a for a in lignes if a['_alerte'] == 'nouveau_document')['nature'], 'note_ia')

    def test_date_extraite_a_verifier_distincte_d_une_echeance_confirmee(self):
        self.note('Conclusions ZORVAL', dates=('12/01/2027', '3 février 2027'))
        jour = datetime.now(ZoneInfo('Europe/Paris')).date().isoformat()
        for ident, statut in (('ech-ok', 'confirmee'), ('ech-prop', 'a_confirmer')):
            self.desk.db.execute("INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 (ident, MID, 'regle-fictive', 'signification', jour, jour, statut, 'banc', jour, jour))
        self.desk.db.commit()
        dates = self.groupe('dates56100:')
        self.assertEqual(len(dates), 1)
        self.assertEqual((dates[0]['class'], dates[0]['alerte']), ('date_a_verifier', 'date_a_verifier'))
        self.assertIn('pas des échéances confirmées', dates[0]['consequence'])
        actions, _ = a100.classer(self.desk, '/p', 'cabinet', 'administrateur', frozenset())
        par_cle = {a['cle']: a for a in actions}
        self.assertEqual(par_cle['ech-ok']['categorie'], 'echeance')
        self.assertEqual(par_cle['ech-prop']['categorie'], 'a_verifier')
        ligne = next(a for a in actions if a.get('_classe') == 'date_a_verifier')
        self.assertEqual((ligne['categorie'], ligne['alerte']), ('a_verifier', 'date_a_verifier'))
        self.assertIn('ce ne sont pas des échéances', ligne['raison'])
        self.assertLess(actions.index(par_cle['ech-ok']), actions.index(ligne))        # une échéance confirmée passe avant
        filtree = a100.vue_file_html(self.desk, '/p', 'cabinet', 'administrateur', 'date_a_verifier', 1)
        self.assertNotIn('echeance:ech-ok', filtree)                                      # « Voir la suite » filtrée par type d'alerte
        self.assertIn('echeance:ech-prop', filtree)
        self.assertIn('aria-current="true">Date à vérifier', filtree)
        file5651.decide(self.desk, AVOCATE, dates[0]['key'], 'approuve', dates[0]['revision'])
        self.note('Pièce adverse 15', dates=('12/01/2027',))                              # même date, autre pièce : un élément nouveau
        self.assertEqual(len(self.groupe('dates56100:')), 1)

    def test_aujourdhui_trois_a_cinq_lignes_et_resume_des_alertes(self):
        for i in range(4):
            self.note('Pièce %d' % i, matter=MID)
        tableau5688.enregistrer(self.desk, 'cabinet', {'ordre': list(tableau5688.IDS), 'accent': '', 'lignes': '5'})
        self.assertEqual(acc.premieres(self.desk, 'cabinet'), 5)
        with self.assertRaisesRegex(Stop, 'lignes_hors_bornes'):
            tableau5688.enregistrer(self.desk, 'cabinet', {'ordre': list(tableau5688.IDS), 'accent': '', 'lignes': '9'})
        self.assertIn('<option selected>5</option>', tableau5688.panneau_contenu(tableau5688.charger(self.desk, 'cabinet')))
        actions = [{'alerte': 'changement'}, {'alerte': 'changement'}, {'alerte': 'nouveau_document'}]
        html = A.resume_html('/p', actions, actions[:1])
        self.assertIn('>1 changement constaté</a>', html)
        self.assertIn('>1 nouveau document</a>', html)
        self.assertIn('href="/p/aujourdhui?vue=file&amp;file=changement"', html)


# ============================================================================================ révisions de la file
class Horodatages(Base):
    def test_carte_file5651_non_rouverte_par_un_simple_changement_d_horodatage(self):
        g = mem.open_gap(self.desk, MID, 'Adresse de facturation du client', blocking='engagement')
        lacune = next(i for i in cartes(self.desk, '', MID) if i['class'] == 'lacune')
        file5651.decide(self.desk, AVOCATE, lacune['key'], 'reporte', lacune['revision'], days=7)
        self.assertEqual(mem.open_gap(self.desk, MID, 'adresse de facturation du client'), g)   # nouvelle tentative : updated change
        self.assertNotIn(lacune['key'], [i['key'] for i in cartes(self.desk, '', MID)])
        from agent import docrequest520
        self.desk.db.executescript(docrequest520.SCHEMA)
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        self.desk.db.execute("INSERT INTO docreq520(id,matter,request,kind,status,path,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                             ('req-1', MID, 'Projet de conclusions ZORVAL', 'conclusions', 'cree', '/Dossiers/DEMO/Projet.docx', json.dumps({'text_sha256': 'a' * 64}), now, now))
        self.desk.db.commit()
        doc = next(i for i in cartes(self.desk, '', MID) if i['object'] == 'document:req-1')
        file5651.decide(self.desk, AVOCATE, doc['key'], 'approuve', doc['revision'])
        plus_tard = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(timespec='seconds')
        self.desk.db.execute("UPDATE docreq520 SET updated=? WHERE id='req-1'", (plus_tard,))
        self.desk.db.commit()
        self.assertNotIn(doc['key'], [i['key'] for i in cartes(self.desk, '', MID)])      # horodatage seul : reste fermée
        self.desk.db.execute("UPDATE docreq520 SET result=? WHERE id='req-1'", (json.dumps({'text_sha256': 'b' * 64}),))
        self.desk.db.commit()
        revu = next(i for i in cartes(self.desk, '', MID) if i['key'] == doc['key'])      # contenu modifié : revient, avec sa raison
        self.assertEqual(revu['reouverte']['raison'], 'Rouverte : contenu modifié depuis votre décision')

    def test_decision_d_avant_la_5_6_118_conservee(self):
        from agent import docrequest520
        self.desk.db.executescript(docrequest520.SCHEMA)
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        self.desk.db.execute("INSERT INTO docreq520(id,matter,request,kind,status,path,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                             ('req-2', MID, 'Courrier fictif', 'courrier', 'cree', '/Dossiers/DEMO/Courrier.docx', '{}', now, now))
        self.desk.db.commit()
        doc = next(i for i in cartes(self.desk, '', MID) if i['object'] == 'document:req-2')
        file5651.ensure_schema(self.desk)
        self.desk.db.execute("INSERT INTO d51_queue(key,matter,item_class,state,revision,author,at) VALUES(?,?,?,?,?,?,?)",
                             (doc['key'], MID, 'livrable', 'approuve', now, AVOCATE, now))   # révision horodatée de la 5.6.117
        self.desk.db.commit()
        self.assertNotIn(doc['key'], [i['key'] for i in cartes(self.desk, '', MID)])


# ============================================================================================ autre poste (sync56108)
class AutrePoste(unittest.TestCase):
    def test_operation_rejouee_depuis_un_autre_poste_aucune_nouvelle_carte(self):
        from agent import sync56108 as S, sync56108_fichiers as F
        from test_v56108_sync import Poste, relier
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, a, b)
        lid = a.dossier('Bail ZORVAL', 'ZOR-118')
        S.partager_dossier(a.desk, lid)
        dg = a.objet('dossier', lid)['objet']

        def fichier(nom, data):
            p = a.desk.c['state_dir'] + '/' + nom
            with open(p, 'wb') as f:
                f.write(data)
            return p
        out = F.publier(a.desk, fichier('c.docx', b'conclusions fictives ZORVAL ' * 40), 'Conclusions ZORVAL.docx', dg)
        self.assertEqual([i for i in cartes(a.desk) if str(i['object']).startswith('recus56108:')], [])   # son propre document : pas une alerte
        b.sync()
        recus = lambda: [i for i in cartes(b.desk) if str(i['object']).startswith('recus56108:')]
        c = recus()
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['elements'], ['%s@%s' % (out['objet'], out['version'])])     # identifiants globaux (objet, opération)
        op = json.loads(a.desk.db.execute('SELECT brut FROM sync56108_operations WHERE id=?', (out['version'],)).fetchone()[0])
        self.assertEqual(S.recevoir(b.desk, op, a.ident.id)['etat'], 'deja_recue')
        self.assertEqual([(x['key'], x['revision']) for x in recus()], [(c[0]['key'], c[0]['revision'])])
        file5651.decide(b.desk, 'cabinet', c[0]['key'], 'approuve', c[0]['revision'])
        S.recevoir_lot(b.desk, [op, op], a.ident.id)
        b.sync()
        self.assertEqual(recus(), [])                                                     # rejouée : aucune nouvelle carte, la carte écartée reste fermée
        F.publier(a.desk, fichier('p.pdf', b'piece fictive KERVILAC ' * 40), 'Pièce 15.pdf', dg)
        b.sync()
        c = recus()
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['reouverte']['raison'], 'Alerte rouverte : 1 nouvel(s) élément(s) reçu(s) depuis votre décision')


if __name__ == '__main__':
    unittest.main()

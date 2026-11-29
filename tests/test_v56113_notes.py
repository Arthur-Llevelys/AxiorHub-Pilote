"""5.6.113 (lot 8) : « Notes » depuis l'en-tête d'Aujourd'hui (fenêtre flottante, notes partagées avec le dossier par défaut).

Données fictives (comptes example.test, dossiers DOS-001 et DOS-002, DURAND, MARTIN) ; modèle et stockage simulés ; aucun appel réseau.
Le navigateur (fenêtre, déplacement, dictée, micro) est joué par le parcours P113n (``scripts/parcours_p113n.py``).
"""
import io
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from agent import membres5650 as mb, notes56113 as nt
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures
import test_v440_web as tw
from test_v440_office import FakeNextcloud

ROOT = Path(__file__).resolve().parents[1]
AVOCATE, ASSISTANT, AUTRE = 'avocate@example.test', 'assistant@example.test', 'autre@example.test'
GENS = ((AVOCATE, 'Me DURAND', 'avocat'), (ASSISTANT, 'Paul MARTIN', 'assistant'), (AUTRE, 'Lea BERNARD', 'avocat'), ('cabinet', 'admin', 'administrateur'))
DOS2 = {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'], 'correspondents': []}


class FauxStockage(FakeNextcloud):
    def __init__(self):
        super().__init__()
        self.dossiers = []

    def ensure_folder(self, path, boundary):
        self.dossiers.append((path, boundary))
        return path


class FauxModele:
    def __init__(self, sortie, appels):
        self.sortie, self.appels = sortie, appels

    def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
        self.appels.append((messages, json_schema))
        if isinstance(self.sortie, Exception):
            raise self.sortie
        return json.dumps(self.sortie)


def semer_membres(desk):
    desk.db.execute(mb.SCHEMA)
    for owner, name, role in GENS:
        desk.db.execute("INSERT OR REPLACE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,'2026-11-15','2026-11-15')", (owner, name, role))
    desk.db.commit()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(mb.clear)
        private_json(self.f.matter_file, self.f.matters + [DOS2])
        self.d = Desk(self.f.c)
        semer_membres(self.d)
        self.roles = {o: r for o, _, r in GENS}
        self.appels = []

    def creer(self, qui=AVOCATE, **kw):
        return nt.creer(self.d, qui, self.roles[qui], **kw)

    def reserver(self, matter, owners):
        mb.set_reserve(self.f.c['state_dir'], matter, owners)


# ---------------------------------------------------------------------------------------------------- N01 création, révision, 409
class Revision(Base):
    def test_N01_creation_puis_revision_et_409_sans_ecrasement(self):
        n = self.creer(titre='Rendez-vous DURAND', texte='Premier point', dossier='DOS-001')
        self.assertEqual((n['revision'], n['partage'], n['dossier']), (1, 'dossier', 'DOS-001'))      # partagée avec le dossier par défaut
        a = nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 1, texte='Premier point\nDeuxième point')
        self.assertEqual(a['revision'], 2)
        b = nt.enregistrer(self.d, ASSISTANT, 'assistant', n['id'], 2, texte='Complété par MARTIN')      # même dossier : il la complète
        self.assertEqual(b['revision'], 3)
        with self.assertRaises(nt.Conflit) as c:                                                       # révision lue périmée
            nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 2, texte='Mon texte')
        self.assertEqual((c.exception.donnees['revision'], c.exception.donnees['texte']), (3, 'Complété par MARTIN'))
        self.assertEqual(nt.lire(self.d, AVOCATE, 'avocat', n['id'])['texte'], 'Complété par MARTIN')   # rien d'écrasé
        self.assertTrue(nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 3, texte='Complété par MARTIN')['inchange'])

    def test_N01_dossier_et_partage_reserves_a_l_auteur(self):
        n = self.creer(titre='T', texte='x', dossier='DOS-001')
        with self.assertRaisesRegex(Stop, 'auteur_seul'):
            nt.enregistrer(self.d, ASSISTANT, 'assistant', n['id'], 1, partage='prive')
        with self.assertRaisesRegex(Stop, 'auteur_seul'):
            nt.enregistrer(self.d, ASSISTANT, 'assistant', n['id'], 1, dossier='')
        with self.assertRaisesRegex(Stop, 'auteur_seul'):
            nt.supprimer(self.d, ASSISTANT, 'assistant', n['id'], 1)
        with self.assertRaisesRegex(Stop, 'note_trop_longue'):
            nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 1, texte='x' * (nt.MAX_TEXTE + 1))

    def test_N01_premier_rattachement_partage_par_defaut_sans_dossier_personnelle(self):
        n = self.creer(titre='Sans dossier', texte='x', partage='dossier')
        self.assertEqual((n['dossier'], n['partage']), ('', 'prive'))                                 # sans dossier : personnelle
        with self.assertRaisesRegex(Stop, 'note_absente'):
            nt.lire(self.d, ASSISTANT, 'assistant', n['id'])
        r = nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 1, dossier='DOS-001')
        self.assertEqual(r['partage'], 'dossier')
        self.assertEqual(nt.lire(self.d, ASSISTANT, 'assistant', n['id'])['id'], n['id'])
        with self.assertRaisesRegex(Stop, 'dossier_absent'):
            self.creer(titre='x', dossier='DOS-999')


# ---------------------------------------------------------------------------------------------------- N02 recherche plein texte
class Recherche(Base):
    def test_N02_fts_sans_accents_titre_texte_et_pagination(self):
        self.creer(titre='Réunion d’expertise', texte='Visite du bâtiment avec l’expert ; fissures façade', dossier='DOS-001')
        self.creer(titre='Appel MARTIN', texte='Echéance à vérifier', dossier='DOS-002')
        for q, attendu in (('reunion', 1), ('EXPERTISE', 1), ('facade fissure', 1), ('batiment', 1), ('écheance', 1), ('verifier echeance', 1),
                           ('inexistant', 0), ('"; DROP', 0), ('', 2)):
            r = nt.liste(self.d, AVOCATE, 'avocat', q)
            self.assertEqual(r['total'], attendu, q)
            self.assertEqual(len(r['notes']), attendu, q)
        for i in range(nt.PAR_PAGE + 3):
            self.creer(titre='Note %d' % i, texte='pagination')
        p1, p2 = nt.liste(self.d, AVOCATE, 'avocat', 'pagination', 1), nt.liste(self.d, AVOCATE, 'avocat', 'pagination', 2)
        self.assertEqual((p1['total'], p1['pages'], len(p1['notes']), len(p2['notes'])), (nt.PAR_PAGE + 3, 2, nt.PAR_PAGE, 3))
        self.assertFalse({n['id'] for n in p1['notes']} & {n['id'] for n in p2['notes']})

    def test_N02_requete_fts_neutralise_la_syntaxe(self):
        self.assertEqual(nt.requete_fts('prix NEAR "x" OR *'), '"prix"* "NEAR"* "x"* "OR"*')
        self.assertEqual(nt.requete_fts('***'), '')


# ---------------------------------------------------------------------------------------------------- N03 partage, droits, dossiers réservés
class Partage(Base):
    def test_N03_note_privee_invisible_des_autres_meme_reponse_qu_absente(self):
        n = self.creer(titre='Stratégie', texte='confidentiel DURAND', dossier='DOS-001', partage='prive')
        for qui in (ASSISTANT, AUTRE):
            with self.assertRaisesRegex(Stop, 'note_absente'):
                nt.lire(self.d, qui, self.roles[qui], n['id'])
            with self.assertRaisesRegex(Stop, 'note_absente'):
                nt.lire(self.d, qui, self.roles[qui], 999999)
            self.assertEqual(nt.liste(self.d, qui, self.roles[qui], 'confidentiel')['total'], 0)
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'confidentiel')['total'], 1)
        with self.assertRaisesRegex(Stop, 'note_absente'):
            nt.lire(self.d, 'cabinet', 'administrateur', n['id'])                      # privée : l'administrateur ne la voit pas non plus

    def test_N03_dossier_reserve_absent_et_aucun_compteur_trahi(self):
        self.creer(titre='Commun', texte='expertise commune', dossier='DOS-001')
        r = self.creer(titre='Réservé', texte='expertise reservee DOS-002', dossier='DOS-002')
        self.reserver('DOS-002', [AVOCATE])
        for q in ('expertise', 'reservee', ''):
            vu = nt.liste(self.d, ASSISTANT, 'assistant', q)
            self.assertNotIn(r['id'], [n['id'] for n in vu['notes']], q)
            self.assertEqual(vu['total'], len(vu['notes']), q)                        # le total ne compte que ce qui est visible
        self.assertEqual(nt.liste(self.d, ASSISTANT, 'assistant', 'reservee')['total'], 0)
        self.assertEqual(nt.liste(self.d, ASSISTANT, 'assistant', '', dossier='DOS-002')['total'], 0)
        with self.assertRaisesRegex(Stop, 'note_absente'):
            nt.lire(self.d, ASSISTANT, 'assistant', r['id'])
        with self.assertRaisesRegex(Stop, 'dossier_reserve'):
            self.creer(ASSISTANT, titre='x', dossier='DOS-002')
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'reservee')['total'], 1)
        # l'auteur qui perd l'accès au dossier ne voit plus la note (réservé = absent)
        self.reserver('DOS-002', [AUTRE])
        with self.assertRaisesRegex(Stop, 'note_absente'):
            nt.lire(self.d, AVOCATE, 'avocat', r['id'])

    def test_N03_droits_joints_avant_le_compte_dans_le_sql(self):
        source = Path(nt.__file__).read_text(encoding='utf-8')
        corps = source.split('def liste(')[1].split('\ndef ')[0]
        self.assertIn("total = desk.db.execute('SELECT COUNT(*) %s WHERE %s' % (sql_from, w), params)", corps)
        self.assertIn('clause, params = _visibilite(me, masques(desk, me, role))', corps)


# ---------------------------------------------------------------------------------------------------- N04 versions et retour arrière
class Versions(Base):
    def test_N04_versions_regroupees_puis_retour_arriere(self):
        n = self.creer(titre='V', texte='un', dossier='DOS-001')
        nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 1, texte='deux')                    # même auteur, < 5 min : regroupée
        self.assertEqual([v['revision'] for v in nt.versions(self.d, AVOCATE, 'avocat', n['id'])['versions']], [2])
        nt.enregistrer(self.d, ASSISTANT, 'assistant', n['id'], 2, texte='trois')              # autre auteur : nouvelle version
        self.assertEqual([v['revision'] for v in nt.versions(self.d, AVOCATE, 'avocat', n['id'])['versions']], [3, 2])
        r = nt.restaurer(self.d, AVOCATE, 'avocat', n['id'], 2, 3)
        self.assertEqual((r['revision'], r['texte']), (4, 'deux'))                              # retour arrière = nouvelle révision
        self.assertEqual(nt.version(self.d, AVOCATE, 'avocat', n['id'], 3)['texte'], 'trois')    # rien d'effacé de l'historique
        with self.assertRaises(nt.Conflit):
            nt.restaurer(self.d, AVOCATE, 'avocat', n['id'], 3, 3)
        with self.assertRaisesRegex(Stop, 'version_absente'):
            nt.version(self.d, AVOCATE, 'avocat', n['id'], 99)

    def test_N04_versions_bornees(self):
        n = self.creer(titre='V', texte='0')
        with patch.object(nt, 'REGROUPEMENT', nt.timedelta(0)), patch.object(nt, 'MAX_VERSIONS', 5):
            for i in range(1, 9):
                nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], i, texte=str(i))
            self.assertEqual([v['revision'] for v in nt.versions(self.d, AVOCATE, 'avocat', n['id'])['versions']], [9, 8, 7, 6, 5])


# ---------------------------------------------------------------------------------------------------- N05 commandes « / » (IA en tâche de fond)
class Commandes(Base):
    def test_N05_commande_mise_en_file_puis_reponse_proposee(self):
        n = self.creer(titre='Expertise', texte='Rendez-vous le 3 mars. Expert : M. ZORVAL. Fissures à documenter.', dossier='DOS-001')
        with patch('agent.model.Model', side_effect=AssertionError('modèle appelé dans la requête')):
            r = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:resumer')
        self.assertEqual(r['etat'], 'en_file')
        job = self.d.db.execute('SELECT kind, args FROM jobs WHERE id=?', (r['job'],)).fetchone()
        self.assertEqual((job['kind'], json.loads(job['args'])['matter']), (nt.JOB_IA, 'DOS-001'))
        self.assertEqual(nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:resumer')['lecture'], r['lecture'])   # pas de doublon
        modele = FauxModele({'reponse': 'Visite d’expertise le 3 mars ; fissures à documenter.'}, self.appels)
        out = nt.travail_ia(self.d, {'lecture': r['lecture']}, model=modele)
        self.assertEqual(out['etat'], 'pret')
        consigne = json.loads(self.appels[0][0][1]['content'])
        self.assertEqual(consigne['consigne'], nt.COMMANDES['resumer'])
        self.assertIn('Fissures à documenter', consigne['note'])
        self.assertIn('DONNÉE', self.appels[0][0][0]['content'])                    # la note est une donnée, jamais une consigne
        lu = nt.lectures(self.d, AVOCATE, 'avocat', n['id'])['lectures'][0]
        self.assertEqual((lu['etat'], lu['reponse']), ('pret', 'Visite d’expertise le 3 mars ; fissures à documenter.'))
        self.assertEqual(nt.lire(self.d, AVOCATE, 'avocat', n['id'])['texte'], n['texte'])   # rien inséré sans geste
        self.assertEqual(nt.travail_ia(self.d, {'lecture': r['lecture']}, model=modele)['etat'], 'pret')
        self.assertEqual(len(self.appels), 1)                                         # une seule inférence

    def test_N05_commande_inconnue_note_vide_pause(self):
        n = self.creer(titre='', texte='', dossier='DOS-001')
        with self.assertRaisesRegex(Stop, 'note_vide'):
            nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:resumer')
        n = self.creer(titre='x', texte='y')
        with self.assertRaisesRegex(Stop, 'commande_inconnue'):
            nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:executer')
        self.d.setting('missions567:pause', True)
        r = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:points')
        self.assertEqual((r['etat'], r['motif']), ('refuse', 'ia_en_pause'))
        self.assertFalse(self.d.db.execute('SELECT COUNT(*) FROM jobs WHERE kind=?', (nt.JOB_IA,)).fetchone()[0])

    def test_N05_droits_relus_dans_le_travail(self):
        n = self.creer(ASSISTANT, titre='x', texte='y', dossier='DOS-002')
        r = nt.demander_ia(self.d, ASSISTANT, 'assistant', n['id'], 'commande:actions')
        self.reserver('DOS-002', [AVOCATE])
        out = nt.travail_ia(self.d, {'lecture': r['lecture']}, model=FauxModele({'reponse': 'z'}, self.appels))
        self.assertEqual(out['etat'], 'abandonne')
        self.assertEqual(self.appels, [])


# ---------------------------------------------------------------------------------------------------- N06 ranger (Word, Markdown) sans doublon
class Ranger(Base):
    def test_N06_word_dans_le_dossier_sans_doublon_en_reprise(self):
        n = self.creer(titre='Rendez-vous DURAND', texte='Ligne 1\nLigne 2', dossier='DOS-001')
        r = nt.demander_rangement(self.d, AVOCATE, 'avocat', n['id'], 'word')
        self.assertEqual(r['etat'], 'en_file')
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job'],)).fetchone()[0])
        st = FauxStockage()
        out = nt.ranger(self.d, args, client=st)
        self.assertEqual(out['etat'], 'termine')
        self.assertTrue(out['destination'].startswith('/Dossiers/DEMO/'))
        self.assertTrue(out['destination'].endswith('.docx'))
        self.assertEqual(len(st.puts), 1)
        # accusé perdu après l'écriture : la reprise relit l'empreinte et ne recrée rien
        self.d.db.execute("UPDATE notes56113_rangements SET etape='reserve' WHERE note=?", (n['id'],))
        self.d.db.commit()
        again = nt.ranger(self.d, args, client=st)
        self.assertEqual((again['etat'], again.get('reprise')), ('termine', True))
        self.assertEqual(len(st.puts), 1)
        self.assertTrue(nt.demander_rangement(self.d, AVOCATE, 'avocat', n['id'], 'word')['deja'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM jobs WHERE kind=?', (nt.JOB_RANGER,)).fetchone()[0], 1)

    def test_N06_markdown_lisible_et_sans_dossier_dans_a_traiter(self):
        n = self.creer(titre='Réunion d’expertise', texte='Constat : fissures.\nÀ suivre.', dossier='DOS-001')
        st = FauxStockage()
        out = nt.ranger(self.d, {'note': n['id'], 'revision': 1, 'genre': 'markdown', 'demandeur': AVOCATE, 'role': 'avocat'}, client=st)
        self.assertTrue(out['destination'].endswith('.md'))
        texte = st.files[out['destination']].decode('utf-8')
        self.assertTrue(texte.startswith('# Réunion d’expertise\n'))
        self.assertIn('Constat : fissures.', texte)
        self.assertIn('- Dossier : DEMO', texte)
        perso = self.creer(titre='Perso', texte='sans dossier')
        out = nt.ranger(self.d, {'note': perso['id'], 'revision': 1, 'genre': 'word', 'demandeur': AVOCATE, 'role': 'avocat'}, client=st)
        self.assertTrue(out['destination'].startswith('/Dossiers/A TRAITER/'))


# ---------------------------------------------------------------------------------------------------- N07 note commune du dossier
class NoteCommune(Base):
    def test_N07_ajout_a_la_note_commune_versionne(self):
        from agent import notes5688
        n = self.creer(titre='Expertise', texte='Fissures façade', dossier='DOS-001')
        r = nt.vers_note_commune(self.d, AVOCATE, 'avocat', n['id'])
        self.assertEqual(r['version_commune'], 1)
        commune = notes5688.lire(self.d, 'DOS-001')
        self.assertIn('Fissures façade', commune['texte'])
        self.assertIn('Expertise', commune['texte'])
        nt.vers_note_commune(self.d, AVOCATE, 'avocat', n['id'])
        self.assertEqual(notes5688.lire(self.d, 'DOS-001')['version'], 2)
        perso = self.creer(titre='x', texte='y')
        with self.assertRaisesRegex(Stop, 'dossier_requis'):
            nt.vers_note_commune(self.d, AVOCATE, 'avocat', perso['id'])


# ---------------------------------------------------------------------------------------------------- N08 export et fenêtre
class ExportEtFenetre(Base):
    def test_N08_tables_declarees_a_l_export(self):
        from agent import export5688
        self.creer(titre='x', texte='y', dossier='DOS-001')
        exportees = export5688.tables_exportees()
        noms = {t[2] for t in exportees}
        self.assertTrue({'notes56113', 'notes56113_versions', 'notes56113_pieces'} <= noms)
        bilan = export5688.perimetre(self.d.db, exportees, {})
        self.assertFalse([t for t in bilan['non_couvertes'] if t.startswith('notes56113')], bilan['non_couvertes'])

    def test_N08_position_de_la_fenetre_par_compte_bornee(self):
        self.assertEqual(nt.fenetre(self.d, AVOCATE), {})
        self.assertEqual(nt.regler_fenetre(self.d, AVOCATE, {'x': -5, 'y': 90, 'l': 99999, 'h': 'x'}), {'x': 0, 'y': 90, 'l': 4000, 'h': 560})
        self.assertEqual(nt.fenetre(self.d, AVOCATE)['y'], 90)
        self.assertEqual(nt.fenetre(self.d, ASSISTANT), {})



# ---------------------------------------------------------------------------------------------------- N10 « Lire par l'IA » et « Retenir » (8.2)
class LireParIA(Base):
    PROPS = {'propositions': [{'nature': 'fait', 'portee': 'dossier', 'texte': 'L’expert visitera le bâtiment le 3 mars.'},
                              {'nature': 'preference', 'portee': 'personne', 'texte': 'Je préfère des comptes rendus en liste numérotée.'}]}

    def setUp(self):
        super().setUp()
        self.d.setting('memoire5688:actif', True)

    def lire(self, qui=AVOCATE, dossier='DOS-001'):
        n = self.creer(qui, titre='Réunion d’expertise', texte='Rendez-vous avec l’expert. Il visitera le bâtiment le 3 mars.', dossier=dossier)
        with patch('agent.model.Model', side_effect=AssertionError('modèle appelé dans la requête')):
            r = nt.demander_ia(self.d, qui, self.roles[qui], n['id'], 'memoire')
        self.assertEqual(r['etat'], 'en_file')
        out = nt.travail_ia(self.d, {'lecture': r['lecture']}, model=FauxModele(self.PROPS, self.appels))
        self.assertEqual((out['etat'], out['propositions']), ('pret', 2))
        return n, r

    def test_N10_lecture_en_tache_de_fond_propositions_affichees(self):
        n, r = self.lire()
        messages, schema = self.appels[0]
        from agent import memoire5688
        self.assertEqual(messages[0]['content'], memoire5688.CONSIGNE)                # politique commune de la mémoire
        self.assertEqual(schema, memoire5688.SCHEMA_MODELE)
        donnees = json.loads(messages[1]['content'])
        self.assertIn('visitera le bâtiment', donnees['note_de_la_personne'])
        self.assertNotRegex(messages[1]['content'], r'data:|base64|PNG')              # jamais une image ni un son
        lu = nt.lectures(self.d, AVOCATE, 'avocat', n['id'])['lectures'][0]
        self.assertEqual(lu['etat'], 'pret')
        self.assertEqual(sorted(p['portee'] for p in lu['propositions']), ['dossier', 'personne'])
        self.assertTrue(all(p['etat'] == 'proposee' for p in lu['propositions']))
        rien = self.d.db.execute("SELECT COUNT(*) FROM memoire5688 WHERE etat<>'proposee'").fetchone()[0]
        self.assertEqual(rien, 0)                                                    # rien n'est retenu sans décision
        # une autre personne qui voit le dossier ne voit pas la préférence personnelle de l'auteur
        vu = nt.lectures(self.d, ASSISTANT, 'assistant', n['id'])['lectures'][0]['propositions']
        self.assertEqual([p['portee'] for p in vu], ['dossier'])
        # relecture de la même note : propositions retrouvées, pas recréées
        r2 = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')
        nt.travail_ia(self.d, {'lecture': r2['lecture']}, model=FauxModele(self.PROPS, self.appels))
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM memoire5688').fetchone()[0], 2)
        self.assertEqual(len(nt.lectures(self.d, AVOCATE, 'avocat', n['id'])['lectures'][0]['propositions']), 2)

    def test_N10_retenir_ecrit_une_decision_memoire5688_et_rien_d_autre(self):
        n, r = self.lire()
        props = nt.lectures(self.d, AVOCATE, 'avocat', n['id'])['lectures'][0]['propositions']
        fait = next(p for p in props if p['portee'] == 'dossier')
        pref = next(p for p in props if p['portee'] == 'personne')
        tables = ('notes56113', 'notes56113_versions', 'notes56113_pieces', 'notes56113_lectures', 'notes56113_rangements')
        avant = {t: [tuple(x) for x in self.d.db.execute('SELECT * FROM %s' % t)] for t in tables}
        jobs = self.d.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        with patch('agent.model.Model', side_effect=AssertionError('aucun modèle pour décider')):
            out = nt.retenir(self.d, AVOCATE, 'avocat', n['id'], fait['id'], 'retenir')
        self.assertEqual(out['message'], 'Retenu.')
        row = self.d.db.execute('SELECT etat, decide_par, cible FROM memoire5688 WHERE id=?', (fait['id'],)).fetchone()
        self.assertEqual((row['etat'], row['decide_par']), ('retenue', AVOCATE))
        self.assertTrue(row['cible'].startswith('fait:'))                             # fait validé par le mécanisme existant de la mémoire
        self.assertEqual({t: [tuple(x) for x in self.d.db.execute('SELECT * FROM %s' % t)] for t in tables}, avant)   # la note n'est pas touchée
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], jobs)
        nt.retenir(self.d, AVOCATE, 'avocat', n['id'], pref['id'], 'ecarter')
        self.assertEqual(self.d.db.execute('SELECT etat FROM memoire5688 WHERE id=?', (pref['id'],)).fetchone()[0], 'ecartee')
        with self.assertRaisesRegex(Stop, 'proposition_deja_traitee'):
            nt.retenir(self.d, AVOCATE, 'avocat', n['id'], fait['id'], 'retenir')
        autre = self.creer(titre='x', texte='y')
        with self.assertRaisesRegex(Stop, 'proposition_absente'):                     # une proposition d'une autre note : absente
            nt.retenir(self.d, AVOCATE, 'avocat', autre['id'], fait['id'], 'retenir')

    def test_N10_assistant_sans_droit_de_valider_un_fait(self):
        n, r = self.lire()
        fait = next(p for p in nt.lectures(self.d, ASSISTANT, 'assistant', n['id'])['lectures'][0]['propositions'] if p['portee'] == 'dossier')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            nt.retenir(self.d, ASSISTANT, 'assistant', n['id'], fait['id'], 'retenir')

    def test_N10_plafond_memoire_desactivee_et_arret_avant_ecriture(self):
        from agent import memoire5688
        n = self.creer(titre='T', texte='texte suffisant pour une lecture', dossier='DOS-001')
        self.d.setting('memoire5688:plafond', 1)
        nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')
        nt.enregistrer(self.d, AVOCATE, 'avocat', n['id'], 1, texte='autre texte suffisant')
        with self.assertRaisesRegex(Stop, 'plafond_memoire_atteint'):
            nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')
        self.d.setting('memoire5688:actif', False)
        with self.assertRaisesRegex(Stop, 'memoire_desactivee'):
            nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')

        def arret():
            raise Stop('ia_en_pause')
        with self.assertRaisesRegex(Stop, 'ia_en_pause'):
            memoire5688.extraire_texte(self.d, AVOCATE, 'DOS-001', 'texte', model=FauxModele(self.PROPS, self.appels), avant_effet=arret)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM memoire5688').fetchone()[0], 0)   # arrêt pendant l'appel : aucune proposition

    def test_N10_api_lire_et_retenir(self):
        js = (ROOT / 'agent' / 'static' / 'v56113-notes.js').read_text(encoding='utf-8')
        self.assertIn("api.post('lire'", js)
        self.assertIn("api.post('retenir'", js)
        self.assertIn('axiorhubVoix', js)                                              # « Écouter » : lecture commune
        self.assertTrue(nt.allowed('assistant', 'POST', 'm56113/notes/lire'))
        self.assertTrue(nt.allowed('avocat', 'POST', 'm56113/notes/retenir'))


# ---------------------------------------------------------------------------------------------------- N11 notes vocales (8.3)
WEBM = b'\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm' + b'\x00' * 400
OGG = b'OggS\x00\x02' + b'\x00' * 22 + b'OpusHead' + b'\x00' * 200


def data_url(brut, mime):
    import base64
    return 'data:%s;base64,%s' % (mime, base64.b64encode(brut).decode())


class NotesVocales(Base):
    def vocale(self, n, brut=WEBM, mime='audio/webm', duree=95, qui=AVOCATE):
        return nt.deposer_piece(self.d, qui, self.roles[qui], n['id'], 'Réunion expert.webm', mime, data_url(brut, mime + ';codecs=opus'), duree)

    def test_N11b_participants_informes_facultatif_garde_avec_la_note_vocale(self):
        n = self.creer(titre='Rendez-vous MARTIN', texte='x', dossier='DOS-001')
        sans = self.vocale(n)
        avec = nt.deposer_piece(self.d, AVOCATE, self.roles[AVOCATE], n['id'], 'Rendez-vous.webm', 'audio/webm', data_url(WEBM, 'audio/webm;codecs=opus'), 30,
                                informes=True)
        vues = {x['id']: x for x in nt.pieces(self.d, n['id'])}
        self.assertEqual(vues[sans['piece']]['informes_le'], '')                       # facultatif : rien n'est exigé
        self.assertTrue(vues[avec['piece']]['informes_le'])
        js = (ROOT / 'agent' / 'static' / 'v56113-notes.js').read_text(encoding='utf-8')
        self.assertIn("informes: !!caseInformes.checked", js)

    def test_N11_audio_garde_avec_la_note_hors_base_puis_supprime_avec_elle(self):
        n = self.creer(titre='Expertise', texte='x', dossier='DOS-001')
        r = self.vocale(n)
        self.assertEqual(r['nature'], 'audio')
        p = self.d.db.execute('SELECT * FROM notes56113_pieces WHERE id=?', (r['piece'],)).fetchone()
        self.assertEqual((p['duree'], p['octets'], p['mime']), (95, len(WEBM), 'audio/webm'))
        fichier = Path(self.f.c['state_dir']) / 'notes56113' / str(n['id']) / (r['piece'] + '.webm')
        self.assertEqual(fichier.read_bytes(), WEBM)                                  # hors base, sous l'état du cabinet
        self.assertNotIn('webm', ''.join(str(x) for x in self.d.db.execute('SELECT * FROM notes56113').fetchone()))
        self.vocale(n, OGG, 'audio/ogg', 20)
        servi = nt.servir_piece(self.d, ASSISTANT, 'assistant', n['id'], r['piece'])  # même dossier : écoute possible
        self.assertEqual((servi['kind'], servi['body']), ('audio/webm', WEBM))
        self.assertIn(('Content-Disposition', "inline; filename*=UTF-8''R%C3%A9union%20expert.webm"), servi['headers'])
        nt.supprimer(self.d, AVOCATE, 'avocat', n['id'], nt.lire(self.d, AVOCATE, 'avocat', n['id'])['revision'])
        self.assertFalse(fichier.parent.exists())                                    # audio effacé avec la note
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM notes56113_pieces').fetchone()[0], 0)

    def test_N11_bornes_duree_taille_type_et_contenu(self):
        n = self.creer(titre='T', texte='x')
        with self.assertRaisesRegex(Stop, 'audio_trop_long'):
            self.vocale(n, duree=nt.MAX_AUDIO_SECONDES + 1)
        with patch.dict(nt.TYPES, {'audio/webm': ('audio', '.webm', 100)}):
            with self.assertRaisesRegex(Stop, 'piece_trop_lourde'):
                self.vocale(n)
        with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):
            self.vocale(n, b'\x89PNG\r\n\x1a\n' + b'\x00' * 50)                       # contenu qui ne correspond pas au type
        with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):
            nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'a.webm', 'audio/webm', 'pas du base64 !')
        for mime in ('image/svg+xml', 'text/html', 'application/x-msdownload', 'audio/wav'):
            with self.assertRaisesRegex(Stop, 'type_refuse'):
                nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'x', mime, data_url(b'<svg onload=alert(1)>', mime))
        with patch.object(nt, 'MAX_PIECES', 2):
            self.vocale(n), self.vocale(n)
            with self.assertRaisesRegex(Stop, 'pieces_trop_nombreuses'):
                self.vocale(n)
        dossier = Path(self.f.c['state_dir']) / 'notes56113' / str(n['id'])
        self.assertEqual(len(list(dossier.iterdir())), 2)                            # aucun fichier laissé par un refus

    def test_N11_transcription_cherchable_et_lue_par_l_ia_jamais_le_son(self):
        n = self.creer(titre='Réunion', texte='Notes brèves', dossier='DOS-001')
        r = self.vocale(n)
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'humidite')['total'], 0)
        nt.transcrire(self.d, ASSISTANT, 'assistant', n['id'], r['piece'], 'L’expert constate une humidité importante au sous-sol.')
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'humidite sous-sol')['total'], 1)   # sans accents, transcription comprise
        lec = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:resumer')
        nt.travail_ia(self.d, {'lecture': lec['lecture']}, model=FauxModele({'reponse': 'ok'}, self.appels))
        envoye = self.appels[0][0][1]['content']
        self.assertIn('humidité importante', envoye)
        self.assertNotIn('webm', envoye)
        with self.assertRaisesRegex(Stop, 'transcription_trop_longue'):
            nt.transcrire(self.d, AVOCATE, 'avocat', n['id'], r['piece'], 'x' * (nt.MAX_TRANSCRIPTION + 1))
        with self.assertRaisesRegex(Stop, 'piece_absente'):
            nt.transcrire(self.d, AVOCATE, 'avocat', n['id'], 'f' * 32, 'texte')

    def test_N11_retrait_d_une_piece_par_son_auteur_et_droits(self):
        n = self.creer(titre='T', texte='x', dossier='DOS-001')
        r = self.vocale(n)
        with self.assertRaisesRegex(Stop, 'auteur_seul'):
            nt.supprimer_piece(self.d, AUTRE, 'avocat', n['id'], r['piece'])
        prive = self.creer(titre='P', texte='x', dossier='DOS-001', partage='prive')
        rp = self.vocale(prive)
        with self.assertRaisesRegex(Stop, 'note_absente'):
            nt.servir_piece(self.d, ASSISTANT, 'assistant', prive['id'], rp['piece'])
        out = nt.supprimer_piece(self.d, AVOCATE, 'avocat', n['id'], r['piece'])
        self.assertEqual(out['pieces'], [])
        self.assertFalse((Path(self.f.c['state_dir']) / 'notes56113' / str(n['id']) / (r['piece'] + '.webm')).exists())

    def test_N11_sauvegarde_et_export_couvrent_les_pieces(self):
        import zipfile
        from agent import export5688, sauvegarde5688
        n = self.creer(titre='Expertise', texte='x', dossier='DOS-001')
        r = self.vocale(n)
        cachee = self.creer(titre='Réservée', texte='x', dossier='DOS-002')
        rc = self.vocale(cachee)
        noms = [nom for nom, _ in sauvegarde5688.plan(self.d)[0]]
        self.assertIn('etat/notes56113/%d/%s.webm' % (n['id'], r['piece']), noms)          # sauvegarde chiffrée : tout l'état, pièces comprises
        self.reserver('DOS-002', [AVOCATE])
        chemin = Path(self.f.base) / 'export.zip'
        export5688.construire(self.d, chemin, {})
        with zipfile.ZipFile(chemin) as z:
            contenu = set(z.namelist())
            self.assertIn('notes/pieces/%d/%s.webm' % (n['id'], r['piece']), contenu)
            self.assertEqual(z.read('notes/pieces/%d/%s.webm' % (n['id'], r['piece'])), WEBM)
            self.assertNotIn('notes/pieces/%d/%s.webm' % (cachee['id'], rc['piece']), contenu)    # dossier réservé exclu
            self.assertIn('notes/notes_de_reunion.json', contenu)
            lignes = json.loads(z.read('notes/notes_de_reunion.json'))
            self.assertEqual([x['titre'] for x in lignes], ['Expertise'])


# ---------------------------------------------------------------------------------------------------- N12 documents et images (8.4)
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
JPEG = b'\xff\xd8\xff\xe0' + b'\x00' * 64
WEBP = b'RIFF\x24\x00\x00\x00WEBPVP8 ' + b'\x00' * 32
PDF = b'%PDF-1.4\n%fictif\n'


def docx_fictif(*lignes):
    import io as _io
    import zipfile as _zip
    from xml.sax.saxutils import escape
    w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    corps = ''.join('<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % escape(x) for x in lignes)
    tampon = _io.BytesIO()
    with _zip.ZipFile(tampon, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('word/document.xml', '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (w, corps))
    return tampon.getvalue()


class DocumentsImages(Base):
    def joindre(self, n, nom, mime, brut, qui=AVOCATE):
        return nt.deposer_piece(self.d, qui, self.roles[qui], n['id'], nom, mime, data_url(brut, mime))

    def test_N12_types_admis_contenu_verifie_svg_refuse(self):
        n = self.creer(titre='Pièces', texte='x', dossier='DOS-001')
        for nom, mime, brut, nature in (('photo.png', 'image/png', PNG, 'image'), ('photo.jpg', 'image/jpeg', JPEG, 'image'), ('plan.webp', 'image/webp', WEBP, 'image'),
                                        ('rapport.pdf', 'application/pdf', PDF, 'document'), ('courrier.docx', nt.DOCX, docx_fictif('Courrier MARTIN'), 'document')):
            self.assertEqual(self.joindre(n, nom, mime, brut)['nature'], nature, nom)
        for mime, brut in (('image/png', JPEG), ('image/jpeg', PNG), ('image/webp', b'RIFF\x00\x00\x00\x00AVI ' + b'\x00' * 8), ('application/pdf', b'<html>'),
                           (nt.DOCX, b'PK\x03\x04' + b'\x00' * 30)):
            with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):
                self.joindre(n, 'faux', mime, brut)
        import io as _io
        import zipfile as _zip
        tampon = _io.BytesIO()
        with _zip.ZipFile(tampon, 'w') as z:
            z.writestr('[Content_Types].xml', '<Types/>')
        with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):                     # zip sans document Word
            self.joindre(n, 'vide.docx', nt.DOCX, tampon.getvalue())
        for mime in ('image/svg+xml', 'image/gif', 'text/html', 'application/zip'):
            with self.assertRaisesRegex(Stop, 'type_refuse'):
                self.joindre(n, 'x.svg', mime, b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        with patch.dict(nt.TYPES, {'image/png': ('image', '.png', 50)}):
            with self.assertRaisesRegex(Stop, 'piece_trop_lourde'):
                self.joindre(n, 'gros.png', 'image/png', PNG)
        noms = {p['nom'] for p in nt.lire(self.d, AVOCATE, 'avocat', n['id'])['pieces']}
        self.assertEqual(noms, {'photo.png', 'photo.jpg', 'plan.webp', 'rapport.pdf', 'courrier.docx'})
        p = self.joindre(n, '../../secret<script>.png', 'image/png', PNG)
        self.assertEqual(p['nom'], 'secret script.png')                                # nom nettoyé, extension imposée par le type

    def test_N12_texte_extrait_par_les_outils_existants_sans_modele(self):
        n = self.creer(titre='Pièces', texte='x', dossier='DOS-001')
        r = self.joindre(n, 'courrier.docx', nt.DOCX, docx_fictif('Mise en demeure adressée à la société ZORVAL.'))
        job = self.d.db.execute('SELECT kind, args FROM jobs WHERE kind=?', (nt.JOB_EXTRAIRE,)).fetchone()
        self.assertEqual(json.loads(job['args'])['piece'], r['piece'])
        with patch('agent.model.Model', side_effect=AssertionError('aucun modèle pour extraire')):
            out = nt.extraire_texte_piece(self.d, json.loads(job['args']))
        self.assertEqual(out['etat'], 'fait')
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'demeure zorval')['total'], 1)          # cherchable
        img = self.joindre(n, 'scan.png', 'image/png', PNG)
        with patch('agent.documents.ocr', side_effect=Stop('ocr_indisponible')), patch('agent.model.Model', side_effect=AssertionError('aucune IA')):
            out = nt.extraire_texte_piece(self.d, {'note': n['id'], 'piece': img['piece']})
        self.assertTrue(out['etat'].startswith('echec:'))                               # sans reconnaissance locale : rien d'autre ne lit l'image
        lec = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'commande:points')
        nt.travail_ia(self.d, {'lecture': lec['lecture']}, model=FauxModele({'reponse': 'ok'}, self.appels))
        envoye = json.dumps([m['content'] for m in self.appels[0][0]], ensure_ascii=False)
        self.assertIn('Mise en demeure', envoye)                                         # texte extrait, jamais le fichier
        self.assertNotRegex(envoye, r'data:image|base64|\\\\x89|PNG')
        self.assertNotIn('vision56106', Path(nt.__file__).read_text(encoding='utf-8').split('def travail_ia(')[1].split('\ndef ')[0])

    def test_N12_markdown_avec_ses_pieces_a_cote_sans_doublon_en_reprise(self):
        n = self.creer(titre='Réunion d’expertise', texte='Constat.', dossier='DOS-001')
        self.joindre(n, 'photo façade.png', 'image/png', PNG)
        st = FauxStockage()
        args = {'note': n['id'], 'revision': nt.lire(self.d, AVOCATE, 'avocat', n['id'])['revision'], 'genre': 'markdown', 'demandeur': AVOCATE, 'role': 'avocat'}
        ecrire = st.put_file

        def coupure(chemin, data, mime=''):                                           # panne au moment d'écrire le fichier .md
            if chemin.endswith('.md'):
                raise Stop('http_503')
            return ecrire(chemin, data, mime)
        st.put_file = coupure
        with self.assertRaisesRegex(Stop, 'http_503'):
            nt.ranger(self.d, args, client=st)
        st.put_file = ecrire
        out = nt.ranger(self.d, args, client=st)                                       # reprise
        md = st.files[out['destination']].decode('utf-8')
        copies = [c for c in st.files if c.endswith('.png')]
        self.assertEqual(len(copies), 1)                                               # la pièce déjà copiée n'est pas recopiée
        self.assertEqual(st.files[copies[0]], PNG)
        self.assertEqual(len([c for c in st.files if c.endswith('.md')]), 1)
        self.assertIn(' - pièces/photo façade.png>', md)                               # lien relatif, lisible sans le logiciel


# ---------------------------------------------------------------------------------------------------- N13 schémas (8.5)
def scene(*elements, fichiers=None):
    return json.dumps({'type': 'excalidraw', 'version': 2, 'elements': list(elements), 'appState': {'viewBackgroundColor': '#ffffff'}, 'files': fichiers or {}}).encode()


RECT = {'id': 'r1', 'type': 'rectangle', 'x': 0, 'y': 0, 'width': 10, 'height': 10, 'version': 1, 'versionNonce': 1}
TEXTE = {'id': 't1', 'type': 'text', 'text': 'Chronologie du sinistre', 'x': 0, 'y': 20, 'version': 1, 'versionNonce': 2}


class Schemas(Base):
    def schema(self, n, brut, png=PNG, remplace=''):
        return nt.deposer_schema(self.d, AVOCATE, 'avocat', n['id'], data_url(brut, nt.SCENE), data_url(png, 'image/png'), remplace)

    def test_N13_scene_et_png_pieces_liees_remplacement_et_recherche(self):
        n = self.creer(titre='Expertise', texte='x', dossier='DOS-001')
        r = self.schema(n, scene(RECT, TEXTE))
        liste = {p['id']: p for p in nt.lire(self.d, AVOCATE, 'avocat', n['id'])['pieces']}
        self.assertEqual((liste[r['piece']]['nature'], liste[r['image']]['nature'], liste[r['image']]['lien']), ('schema', 'image', r['piece']))
        self.assertEqual(nt.liste(self.d, AVOCATE, 'avocat', 'chronologie sinistre')['total'], 1)       # textes du schéma cherchables
        self.assertFalse(self.d.db.execute('SELECT COUNT(*) FROM jobs WHERE kind=?', (nt.JOB_EXTRAIRE,)).fetchone()[0])
        r2 = self.schema(n, scene(RECT), remplace=r['piece'])
        ids = {p['id'] for p in nt.lire(self.d, AVOCATE, 'avocat', n['id'])['pieces']}
        self.assertEqual(ids, {r2['piece'], r2['image']})                                   # l'ancienne paire est retirée
        dossier = Path(self.f.c['state_dir']) / 'notes56113' / str(n['id'])
        self.assertEqual(sorted(x.name for x in dossier.iterdir()), sorted([r2['piece'] + '.excalidraw', r2['image'] + '.png']))
        with self.assertRaisesRegex(Stop, 'auteur_seul'):
            nt.deposer_schema(self.d, AUTRE, 'avocat', n['id'], data_url(scene(RECT), nt.SCENE), data_url(PNG, 'image/png'), r2['piece'])

    def test_N13_scene_refusee_contenu_externe_lien_svg_taille(self):
        n = self.creer(titre='T', texte='x')
        refus = (scene({'id': 'e', 'type': 'embeddable', 'link': 'https://example.test/'}),
                 scene({'id': 'i', 'type': 'iframe'}),
                 scene(dict(RECT, link='https://example.test/piege')),
                 scene(dict(RECT, link='javascript:alert(1)')),
                 scene(dict(RECT, link='//example.test')),
                 scene(RECT, fichiers={'f1': {'mimeType': 'image/svg+xml', 'dataURL': 'data:image/svg+xml;base64,PHN2Zy8+'}}),
                 b'{"type": "autre", "elements": []}', b'pas du json')
        for brut in refus:
            with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):
                self.schema(n, brut)
        with self.assertRaisesRegex(Stop, 'contenu_non_conforme'):
            self.schema(n, scene(RECT), png=JPEG)                                          # l'image doit être un vrai PNG
        with patch.object(nt, 'MAX_ELEMENTS_SCHEMA', 2):
            with self.assertRaisesRegex(Stop, 'schema_trop_grand'):
                self.schema(n, scene(RECT, TEXTE, dict(RECT, id='r2')))
        self.assertEqual(nt.lire(self.d, AVOCATE, 'avocat', n['id'])['pieces'], [])       # aucun refus ne laisse de pièce
        self.assertEqual(self.schema(n, scene(dict(RECT, link='/agent-courriel/dossier?id=DOS-001')))['piece'] != '', True)   # lien interne admis


# ---------------------------------------------------------------------------------------------------- N15 relecture : orphelins, quotas, mémoire
class Relecture(Base):
    def test_N15_piece_deposee_pendant_la_suppression_aucun_fichier_orphelin(self):
        import os
        import time
        n = self.creer(titre='T', texte='x', dossier='DOS-001')
        ligne = nt._ligne(self.d, AVOCATE, 'avocat', n['id'])
        self.d.db.execute('DELETE FROM notes56113 WHERE id=?', (n['id'],))           # suppression validée entre le contrôle et l'écriture
        self.d.db.commit()
        dossier = Path(self.f.c['state_dir']) / 'notes56113' / str(n['id'])
        with patch.object(nt, '_ligne', return_value=ligne):
            with self.assertRaisesRegex(Stop, 'note_absente'):
                nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'a.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        self.assertFalse(dossier.exists())                                            # rien recréé sur le disque
        self.assertFalse(self.d.db.execute('SELECT COUNT(*) FROM notes56113_pieces').fetchone()[0])
        # maintenance : dossier d'une note disparue et fichier sans ligne retirés ; une pièce connue et un fichier récent restent
        vivante = self.creer(titre='V', texte='x')
        r = nt.deposer_piece(self.d, AVOCATE, 'avocat', vivante['id'], 'b.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        racine = Path(self.f.c['state_dir']) / 'notes56113'
        (racine / '999999').mkdir()
        (racine / '999999' / ('a' * 32 + '.webm')).write_bytes(b'x')
        perdu = racine / str(vivante['id']) / ('b' * 32 + '.png')
        perdu.write_bytes(b'x')
        recent = racine / str(vivante['id']) / ('c' * 32 + '.png')
        recent.write_bytes(b'x')
        vieux = time.time() - 7200
        for f in (racine / '999999' / ('a' * 32 + '.webm'), racine / '999999', perdu):
            os.utime(f, (vieux, vieux))
        bilan = nt.entretien(self.d, 10 ** 10)
        self.assertFalse((racine / '999999').exists())
        self.assertFalse(perdu.exists())
        self.assertTrue(recent.exists())                                              # écriture peut-être en cours : laissé jusqu'au passage suivant
        self.assertTrue((racine / str(vivante['id']) / (r['piece'] + '.webm')).exists())
        self.assertEqual(bilan['orphelins'], 2)

    def test_N16_quota_par_compte_et_espace_disque(self):
        import collections
        a, b = self.creer(titre='A', texte='x'), self.creer(titre='B', texte='x', dossier='DOS-001')
        self.d.setting(nt.QUOTA_CLE, 1000)                                             # quota du cabinet : 1 000 octets par compte
        nt.deposer_piece(self.d, AVOCATE, 'avocat', a['id'], 'a.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        with self.assertRaisesRegex(Stop, 'quota_notes_atteint'):                      # toutes ses notes comptent, pas une seule
            nt.deposer_piece(self.d, AVOCATE, 'avocat', b['id'], 'b.webm', 'audio/webm', data_url(WEBM + b'\x00' * 300, 'audio/webm'), 3)
        c = self.creer(ASSISTANT, titre='C', texte='x', dossier='DOS-001')
        nt.deposer_piece(self.d, ASSISTANT, 'assistant', c['id'], 'c.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)   # autre compte : son propre quota
        Usage = collections.namedtuple('Usage', 'total used free')
        self.d.setting(nt.QUOTA_CLE, nt.QUOTA_DEFAUT)
        with patch('agent.notes56113.shutil.disk_usage', return_value=Usage(100 * 1024 ** 3, 99 * 1024 ** 3, 512 * 1024 ** 2)):
            with self.assertRaisesRegex(Stop, 'espace_disque_insuffisant'):           # moins de 1 Go libre
                nt.deposer_piece(self.d, AVOCATE, 'avocat', b['id'], 'd.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
            self.assertTrue(self.creer(titre='Petite note', texte='reste possible')['id'])   # le texte d'une note n'est pas bloqué
        with patch('agent.notes56113.shutil.disk_usage', return_value=Usage(400 * 1024 ** 3, 381 * 1024 ** 3, 19 * 1024 ** 3)):
            with self.assertRaisesRegex(Stop, 'espace_disque_insuffisant'):           # moins de 5 % libres
                nt.deposer_piece(self.d, AVOCATE, 'avocat', b['id'], 'd.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        self.assertEqual(nt.regler_quota(self.d, 'cabinet', 'administrateur', {'quota_go': 5})['quota_octets'], 5 * 1024 ** 3)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            nt.regler_quota(self.d, AVOCATE, 'avocat', {'quota_go': 50})
        with self.assertRaisesRegex(Stop, 'quota_invalide'):
            nt.regler_quota(self.d, 'cabinet', 'administrateur', {'quota_go': 0})
        self.assertFalse(nt.allowed('avocat', 'POST', 'm56113/notes/reglage'))
        self.assertTrue(nt.allowed('administrateur', 'POST', 'm56113/notes/reglage'))
        self.assertIn('m56113/notes/reglage', nt.reglage_html(self.d))

    def test_N17_quota_memoire_compte_seulement_les_lectures_mises_en_file(self):
        from agent import memoire5688
        self.d.setting('memoire5688:actif', True)
        cle = memoire5688._appels_du_jour(self.d)
        n = self.creer(titre='T', texte='texte suffisant pour une lecture', dossier='DOS-001')
        self.d.setting('missions567:pause', True)
        self.assertEqual(nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')['etat'], 'refuse')
        self.assertEqual(int(self.d.settings(cle, 0) or 0), 0)                        # refusée (IA en pause) : rien de consommé
        self.d.setting('missions567:pause', False)
        un = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')
        deux = nt.demander_ia(self.d, AVOCATE, 'avocat', n['id'], 'memoire')       # double clic : même lecture
        self.assertEqual(un['lecture'], deux['lecture'])
        self.assertEqual(int(self.d.settings(cle, 0) or 0), 1)

    def test_N18_export_signale_les_pieces_absentes_ou_modifiees(self):
        import zipfile
        from agent import export5688
        n = self.creer(titre='Expertise', texte='x', dossier='DOS-001')
        ok = nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'a.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        absente = nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'b.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        modifiee = nt.deposer_piece(self.d, AVOCATE, 'avocat', n['id'], 'c.webm', 'audio/webm', data_url(WEBM, 'audio/webm'), 3)
        dossier = Path(self.f.c['state_dir']) / 'notes56113' / str(n['id'])
        (dossier / (absente['piece'] + '.webm')).unlink()
        (dossier / (modifiee['piece'] + '.webm')).write_bytes(WEBM + b'altere')
        chemin = Path(self.f.base) / 'export.zip'
        export5688.construire(self.d, chemin, {})
        with zipfile.ZipFile(chemin) as z:
            manifeste = json.loads(z.read('MANIFEST.json'))
            lisezmoi = z.read('LISEZMOI.txt').decode('utf-8')
        signalees = {x['piece']: x['statut'] for x in manifeste['pieces_des_notes_non_incluses']}
        self.assertEqual(signalees, {absente['piece']: 'absente', modifiee['piece']: 'empreinte_differente'})
        self.assertNotIn(ok['piece'], signalees)
        self.assertIn('Pièces de notes non incluses : 2', lisezmoi)


# ---------------------------------------------------------------------------------------------------- N09 application réelle
class Application(tw.WebWorkshopTests):
    def setUp(self):
        super().setUp()
        self.addCleanup(mb.clear)
        semer_membres(Desk(self.f.c))

    def json(self, path, method='GET', body=None, query='', **kw):
        r = self.call('/api440/' + path, method, body, query=query, **kw)
        return r['status'], json.loads(r['body'] or b'{}'), r

    def cle(self, c):
        return 'n113-' + c * 32

    def test_N09_icone_dans_l_en_tete_config_csp(self):
        r = self.call('/aujourdhui')
        page = r['body'].decode()
        for attendu in ('data-n113-ouvrir', 'data-n113-config', '/static/v56113-notes.js', 'n113-icone'):
            self.assertIn(attendu, page)
        commandes = page.split('class="a89-commandes"')[1]
        self.assertLess(commandes.index('a92-pause'), commandes.index('data-n113-ouvrir'))     # à côté de « Pause »
        config = json.loads(re.search(r'<script type="application/json" data-n113-config>(.*?)</script>', page).group(1))
        self.assertEqual(config['api'], '/agent-courriel/api440/m56113/notes/')
        self.assertIn('n113.fenetre.titre', config['messages'])
        for balise in re.findall(r'<script\b[^>]*>', page):
            self.assertTrue(' src=' in balise or 'application/json' in balise, balise)
        csp = r['headers']['Content-Security-Policy']
        self.assertIn("img-src 'self';", csp)                                         # la politique d'Aujourd'hui n'est pas élargie
        self.assertIn("style-src 'self';", csp)
        js = self.call('/static/v56113-notes.js')['body'].decode()
        self.assertTrue(js.startswith('/* AxiorHub 5.6.113 (lot 8)'))
        self.assertNotRegex(js, r'https?://')
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r"setAttribute\('style'|\.style\.cssText|style=")
        self.assertIn(b'.n113-fenetre', self.call('/static/app520.css')['body'])
        css = (ROOT / 'agent' / 'static' / 'v56113-notes.css').read_text(encoding='utf-8')
        self.assertNotRegex(re.sub(r'/\*.*?\*/', '', css, flags=re.S), r'#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(')   # aucune couleur en dur

    def test_N09_api_creation_idempotente_409_404_neutre_csrf_r05(self):
        corps = {'titre': 'Réunion', 'texte': 'Premier point', 'dossier': 'DOS-001', 'cle': self.cle('a')}
        st, un, r = self.json('m56113/notes/creer', 'POST', corps)
        self.assertTrue(st.startswith('200'), un)
        self.assertIn(('Cache-Control', 'private, no-store'), list(r['headers'].items()))
        st, deux, _ = self.json('m56113/notes/creer', 'POST', corps)
        self.assertEqual(deux, un)                                                    # même clé, même reçu
        self.assertEqual(Desk(self.f.c).db.execute('SELECT COUNT(*) FROM notes56113').fetchone()[0], 1)
        st, d, _ = self.json('m56113/notes/creer', 'POST', {**corps, 'titre': 'Autre'})
        self.assertEqual((st, d['error']), ('409 Conflict', 'cle_idempotence_deja_utilisee'))
        st, d, _ = self.json('m56113/notes/enregistrer', 'POST', {'id': un['id'], 'revision': 1, 'texte': 'v2', 'cle': self.cle('b')})
        self.assertEqual(d['revision'], 2)
        st, d, _ = self.json('m56113/notes/enregistrer', 'POST', {'id': un['id'], 'revision': 1, 'texte': 'v2 bis', 'cle': self.cle('c')})
        self.assertEqual((st, d['error'], d['texte']), ('409 Conflict', 'revision_perimee', 'v2'))
        prive = nt.creer(Desk(self.f.c), AVOCATE, 'avocat', 'Privée', 'x', 'DOS-001', 'prive')
        absent = self.json('m56113/notes/note', query='id=999999')
        interdit = self.json('m56113/notes/note', query='id=%d' % prive['id'])
        self.assertEqual((absent[0], absent[1]), (interdit[0], interdit[1]))            # absent et interdit : même 404 neutre
        self.assertEqual(absent[0], '404 Not Found')
        st, d, _ = self.json('m56113/notes/enregistrer', 'POST', {'id': prive['id'], 'revision': 1, 'texte': 'z', 'cle': self.cle('d')})
        self.assertEqual((st, d['error']), ('404 Not Found', 'introuvable'))
        self.assertEqual(self.json('m56113/notes/creer', 'POST', {**corps, 'cle': self.cle('e')}, csrf=False)[0], '403 Forbidden')
        self.assertEqual(self.json('m56113/notes/creer', 'POST', {'titre': 'x'})[1]['error'], 'cle_idempotence_requise')
        self.assertEqual(self.json('m56113/notes/inconnue')[0], '404 Not Found')
        lecteur = Desk(self.f.c)
        avant = lecteur.db.total_changes
        for q in ('liste', 'note?id=%d' % un['id'], 'versions?id=%d' % un['id'], 'lectures?id=%d' % un['id'], 'fenetre'):
            route, _, query = q.partition('?')
            self.assertTrue(self.call('/api440/m56113/notes/' + route, query=query)['status'].startswith('200'), q)
        self.call('/aujourdhui')
        self.assertEqual(lecteur.db.total_changes, avant)                              # R05 : lectures sans écriture
        st, liste, _ = self.json('m56113/notes/liste', query='q=reunion')
        self.assertEqual((liste['total'], liste['notes'][0]['id']), (1, un['id']))

    def test_N09_commande_par_l_api_sans_modele(self):
        st, n, _ = self.json('m56113/notes/creer', 'POST', {'titre': 'Expertise', 'texte': 'Fissures', 'cle': self.cle('f')})
        with patch('agent.model.Model', side_effect=AssertionError('modèle appelé dans la requête web')):
            st, d, _ = self.json('m56113/notes/commande', 'POST', {'id': n['id'], 'commande': 'resumer', 'cle': self.cle('g')})
        self.assertTrue(st.startswith('200'), d)
        self.assertEqual(d['etat'], 'en_file')
        st, d, _ = self.json('m56113/notes/commande', 'POST', {'id': n['id'], 'commande': 'rm -rf', 'cle': self.cle('h')})
        self.assertEqual(d['error'], 'commande_inconnue')

    def test_N09_piece_par_l_api_borne_propre_csrf_et_lecture(self):
        st, n, _ = self.json('m56113/notes/creer', 'POST', {'titre': 'Vocal', 'texte': 'x', 'dossier': 'DOS-001', 'cle': self.cle('p')})
        gros = WEBM + b'\x01' * 300_000
        corps = {'id': n['id'], 'nom': 'memo.webm', 'mime': 'audio/webm', 'donnees': data_url(gros, 'audio/webm'), 'duree': 12, 'cle': self.cle('q')}
        self.assertGreater(len(json.dumps(corps)), 260_000)                         # au-delà de la borne commune : route propre aux pièces
        st, d, _ = self.json('m56113/notes/piece', 'POST', corps)
        self.assertTrue(st.startswith('200'), d)
        self.assertEqual(self.json('m56113/notes/piece', 'POST', {**corps, 'cle': self.cle('r')}, csrf=False)[0], '403 Forbidden')
        self.assertEqual(self.json('m56113/notes/piece', 'POST', {**corps, 'cle': self.cle('s')}, origin=False)[0], '403 Forbidden')
        r = self.call('/api440/m56113/notes/piece', query='id=%d&piece=%s' % (n['id'], d['piece']))
        self.assertEqual((r['status'], r['headers']['Content-Type'], r['body']), ('200 OK', 'audio/webm', gros))
        self.assertIn('sandbox', r['headers']['Content-Security-Policy'])
        st, e, _ = self.json('m56113/notes/piece', 'POST', {**corps, 'mime': 'image/svg+xml', 'cle': self.cle('t')})
        self.assertEqual((st, e['error']), ('415 Unsupported Media Type', 'type_refuse'))
        self.assertEqual(self.json('m56113/notes/enregistrer', 'POST', {**corps, 'cle': self.cle('u')})[0], '413 Payload Too Large')   # borne commune ailleurs

    def test_N09_cadre_du_schema_politique_propre_404_neutre(self):
        st, n, _ = self.json('m56113/notes/creer', 'POST', {'titre': 'Schéma', 'texte': 'x', 'cle': self.cle('v')})
        r = self.call('/notes56113/schema', query='note=%d' % n['id'])
        self.assertEqual(r['status'], '200 OK')
        page = r['body'].decode()
        csp = r['headers']['Content-Security-Policy']
        self.assertIn("img-src 'self' data: blob:", csp)                               # images d'Excalidraw : dans ce cadre seulement
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertIn("style-src 'self';", csp)
        self.assertNotIn('unsafe-inline', csp)
        self.assertNotIn('unsafe-eval', csp.replace('wasm-unsafe-eval', ''))
        self.assertEqual(r['headers']['X-Frame-Options'], 'SAMEORIGIN')
        for attendu in ('data-n113-schema', '/static/v56113-schema.js', '/static/excalidraw56103.css', 'name="axiorhub-csrf"'):
            self.assertIn(attendu, page)
        for balise in re.findall(r'<script\b[^>]*>', page):
            self.assertTrue(' src=' in balise or 'application/json' in balise, balise)
        self.assertIn("img-src 'self';", self.call('/aujourdhui')['headers']['Content-Security-Policy'])   # Aujourd'hui n'est pas élargie
        prive = nt.creer(Desk(self.f.c), AVOCATE, 'avocat', 'Privée', 'x', 'DOS-001', 'prive')
        absent, interdit = self.call('/notes56113/schema', query='note=999999'), self.call('/notes56113/schema', query='note=%d' % prive['id'])
        self.assertEqual((absent['status'], absent['body']), (interdit['status'], interdit['body']))
        self.assertEqual(absent['status'], '404 Not Found')
        self.assertEqual(self.call('/notes56113/schema', query='note=%d&piece=%s' % (n['id'], 'a' * 32))['status'], '404 Not Found')
        js = self.call('/static/v56113-schema.js')['body'].decode()
        self.assertTrue(js.startswith('/* AxiorHub 5.6.113 (lot 8.5)'))
        self.assertNotRegex(js, r'https?://')
        self.assertIn('validateEmbeddable: function () { return false; }', js)
        self.assertIn('racine.location.origin', js)                                   # messages au parent : même origine seulement
        corps = {'id': n['id'], 'scene': data_url(scene(RECT), nt.SCENE), 'png': data_url(PNG, 'image/png'), 'cle': self.cle('w')}
        st, d, _ = self.json('m56113/notes/schema', 'POST', corps)
        self.assertTrue(st.startswith('200'), d)
        self.assertEqual(self.call('/notes56113/schema', query='note=%d&piece=%s' % (n['id'], d['piece']))['status'], '200 OK')

    def test_N14_recus_sans_contenu_effaces_a_la_suppression_et_purges(self):
        """Relecture de sécurité : un reçu d'idempotence ne garde aucun texte de note ni de pièce ; rejoué, il relit la note avec les droits."""
        secret = 'Secret du client DURAND : transaction envisagée'
        st, n, _ = self.json('m56113/notes/creer', 'POST', {'titre': 'Titre confidentiel', 'texte': secret, 'dossier': 'DOS-001', 'cle': self.cle('A')})
        st, e2, _ = self.json('m56113/notes/enregistrer', 'POST', {'id': n['id'], 'revision': 1, 'texte': secret + ' (suite)', 'cle': self.cle('B')})
        st, p, _ = self.json('m56113/notes/piece', 'POST', {'id': n['id'], 'nom': 'memo.webm', 'mime': 'audio/webm', 'donnees': data_url(WEBM, 'audio/webm'),
                                                            'duree': 3, 'cle': self.cle('C')})
        st, t, _ = self.json('m56113/notes/piece/transcription', 'POST', {'id': n['id'], 'piece': p['piece'], 'texte': 'Transcription confidentielle MARTIN',
                                                                          'cle': self.cle('D')})
        desk = Desk(self.f.c)
        recus = ' '.join(r['reponse'] for r in desk.db.execute('SELECT reponse FROM notes56113_recus'))
        for mot in ('Secret', 'confidentiel', 'MARTIN', 'memo.webm'):
            self.assertNotIn(mot, recus)                                                # aucun contenu dans les reçus
        st, rejoue, _ = self.json('m56113/notes/enregistrer', 'POST', {'id': n['id'], 'revision': 1, 'texte': secret + ' (suite)', 'cle': self.cle('B')})
        self.assertEqual((st, rejoue['id'], rejoue['revision'], rejoue['texte']), ('200 OK', n['id'], 2, secret + ' (suite)'))   # relu, droits compris
        st, rejoue, _ = self.json('m56113/notes/piece/transcription', 'POST', {'id': n['id'], 'piece': p['piece'], 'texte': 'Transcription confidentielle MARTIN',
                                                                               'cle': self.cle('D')})
        self.assertEqual(rejoue['pieces'][0]['texte'], 'Transcription confidentielle MARTIN')
        st, d, _ = self.json('m56113/notes/supprimer', 'POST', {'id': n['id'], 'revision': 2, 'cle': self.cle('E')})
        self.assertTrue(st.startswith('200'), d)
        restants = [dict(r) for r in Desk(self.f.c).db.execute('SELECT route, reponse FROM notes56113_recus')]
        self.assertEqual([r['route'] for r in restants], ['supprimer'])                 # reçus de la note effacés avec elle
        self.assertNotIn('Secret', restants[0]['reponse'])
        desk = Desk(self.f.c)
        desk.db.execute("INSERT INTO notes56113_recus(compte,route,cle,empreinte,reponse,created) VALUES('x','creer','n113-ancien','e','{}','2020-01-01T00:00:00+00:00')")
        desk.db.commit()
        nt.entretien(desk, 10 ** 10)                                                    # maintenance : reçus expirés purgés sans attendre une écriture
        self.assertFalse(desk.db.execute("SELECT 1 FROM notes56113_recus WHERE cle='n113-ancien'").fetchone())
        from agent import export5688
        self.assertIn('aucun texte', export5688.motif_exclusion('notes56113_recus'))

if __name__ == '__main__':
    unittest.main()

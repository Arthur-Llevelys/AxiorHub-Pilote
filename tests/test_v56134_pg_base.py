"""5.6.134 (chantier PG) : changement de base des discussions, sauvegarde, export, demandes de personnes et écrans. Mêmes règles que ``test_v56134_pg``."""
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch
import zipfile

from agent import base134 as B, conduite_web134 as W, fils134 as F, historique56109 as H, integration
from agent import migration134 as M, migration_fils134 as MF, personnes56113 as P
from agent.common import Stop
from agent.desk import Desk
import faux_pg134 as FP
import test_v56134_pg as T
import test_v56109_historique as t109

DURAND, MARTIN, ADMIN, faux = T.DURAND, T.MARTIN, T.ADMIN, T.faux


# ------------------------------------------------------------------------------------------------ changement de base
class Changement(T.Base):
    DISCUSSIONS = False

    def peupler(self):
        r = self.demander(DURAND)
        self.answer(r)
        self.demander(MARTIN, 'Remise de 10 % ? « é » \U0001f600', 'DOS-002')
        for j in self.travaux():
            self.d.db.execute("UPDATE jobs SET status='done' WHERE id=?", (j,))
        with self.requete(DURAND):
            H.brouillon_enregistrer(self.d, DURAND, 'fil:nouvelle', 'En cours…')
        self.d.db.commit()
        return r['thread_id']

    def passer(self, remplacer=False):
        return M.basculer(self.d, FP.reglages(self.d), remplacer, ADMIN[0])

    def copies(self):
        return sorted(p.name for p in Path(self.state).glob('discussions134-avant-*.sqlite3'))

    def test_aller_retour_ligne_a_ligne(self):
        tid = self.peupler()
        avant = self.contenu()
        fait = self.passer()
        self.assertEqual(fait['discussions'], {'discussions': 2, 'messages': 3, 'copie': self.copies()[0]})
        self.assertTrue(F.en_postgresql(self.d))
        self.assertEqual(self.contenu(), avant)
        r = self.demander(DURAND, 'Suite', 'DOS-001', tid)                              # le numéro suivant dépasse ceux qui sont arrivés
        self.assertGreater(r['message_id'], 3)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_messages').fetchone()[0], 3)      # ancienne copie gardée…
        with self.assertRaises(sqlite3.DatabaseError):
            self.d.db.execute("INSERT INTO assistant_threads(id) VALUES('perdu')")      # … et protégée d'une écriture égarée
        self.d.db.rollback()
        self.d.db.execute("UPDATE jobs SET status='done'")
        self.d.db.commit()
        apres = self.contenu()
        fait = M.basculer(self.d, {'moteur': 'sqlite'}, True, ADMIN[0])
        self.assertEqual((fait['discussions']['messages'], F.fils(self.d) is self.d.db, self.contenu()), (4, True, apres))
        self.assertTrue(self.demander(DURAND, 'Encore', 'DOS-001', tid)['job_id'])
        self.d.db.execute("UPDATE jobs SET status='done'")
        self.d.db.commit()
        self.assertEqual(self.passer()['discussions'], {'code': 'fils134_pleine'})                                 # PostgreSQL a gardé les siennes : remplacement à confirmer
        self.assertFalse(F.en_postgresql(self.d))
        self.assertIn('restent dans la base intégrée', W._discussions({'discussions': {'code': 'fils134_pleine'}}))   # noqa: SLF001
        self.assertEqual(MF.vers_postgresql(self.d, True)['messages'], 5)

    def test_un_ecart_ne_change_rien(self):
        self.peupler()
        avant = self.contenu()
        vraies = MF.empreintes
        with patch.object(MF, 'empreintes', side_effect=lambda cx: {**vraies(cx), 'x': (0, getattr(cx, 'pg', False))}):
            self.assertEqual(self.passer()['discussions'], {'code': 'base134_copie_differente'})
        self.assertFalse(F.en_postgresql(self.d))
        self.assertEqual(self.contenu(), avant)
        self.assertTrue(self.demander(DURAND)['job_id'])                                # l'ancienne base reprend tout de suite

    @faux
    def test_coupure_pendant_le_changement(self):
        self.peupler()
        avant = self.contenu()
        self.s.couper('INSERT INTO dis134_message', 'avant')
        self.assertEqual(self.passer()['discussions'], {'code': 'fils134_indisponible'})
        self.assertEqual((F.en_postgresql(self.d), self.contenu()), (False, avant))
        self.assertEqual(MF.vers_postgresql(self.d)['messages'], 3)                     # le bouton de l'écran finit le travail
        self.s.couper('SELECT id,thread_id', 'avant', 9)
        self.refus('fils134_indisponible', MF.vers_integree, self.d)
        self.s.coupures.clear()
        F.oublier_panne(self.d)
        self.assertEqual((F.en_postgresql(self.d), self.contenu()), (True, avant))

    def test_personne_n_ecrit_pendant_le_changement(self):
        self.peupler()
        vus = []
        vraie = MF.copier

        def copier(*a):
            d = Desk(self.f.c)                                                          # un autre poste, au milieu de la copie
            try:
                for f in (lambda: F.fils(d), lambda: d.db.execute("UPDATE assistant_threads SET title='x'"), lambda: MF.vers_postgresql(d)):
                    try:
                        f()
                        vus.append('passé')
                    except (Stop, sqlite3.DatabaseError) as ex:
                        vus.append(str(ex))
                        d.db.rollback()
            finally:
                d.db.close()
            return vraie(*a)
        with patch.object(MF, 'copier', side_effect=copier):
            self.passer()
        self.assertEqual(set(vus), {'fils134_migration'})

    def test_travail_en_cours_refuse(self):
        r = self.demander(DURAND)
        self.d.db.execute("UPDATE jobs SET status='running' WHERE id=?", (r['job_id'],))
        self.d.db.commit()
        self.assertEqual(self.passer()['discussions'], {'code': 'fils134_reponse'})
        self.assertFalse(F.en_postgresql(self.d))

    def test_page_ouverte_avant_le_retour(self):
        self.peupler()
        self.passer()
        ancienne = F.fils(self.d)
        ancienne.execute('SELECT 1 FROM assistant_threads')
        M.basculer(self.d, {'moteur': 'sqlite'}, True)
        self.refus('fils134_migration', ancienne.execute, "UPDATE assistant_threads SET title='perdu'")

    def test_installation_neuve_et_existante(self):
        import tempfile
        for neuve, env, attendu in ((True, {'AXIORHUB_CONDUITE_PG_HOTE': 'conduite-db'}, 'postgresql'), (True, {}, 'sqlite'), (False, {'AXIORHUB_CONDUITE_PG_HOTE': 'conduite-db'}, 'sqlite')):
            t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            self.addCleanup(t.cleanup)
            d = Desk({**self.f.c, 'state_dir': t.name})
            self.addCleanup(d.db.close)
            d.db.execute("DELETE FROM settings WHERE key LIKE 'base134:%'")
            d.db.commit()
            B.installer(d, neuve, env)
            self.assertEqual(F.moteur(d), attendu, (neuve, env))

    def test_sauvegarde_puis_reprise(self):
        self.peupler()
        self.assertIsNone(MF.copie_de_sauvegarde(self.d))                               # base intégrée : déjà dans son fichier
        self.passer()
        avant = self.contenu()
        M.copie_de_sauvegarde(self.d)
        self.assertEqual(MF.copie_connue(self.d)[1], 2)
        self.demander(DURAND)
        self.refus('fils134_pleine', MF.reprendre_copie, self.d)
        MF.reprendre_copie(self.d, True)
        self.assertEqual(self.contenu(), avant)

    @faux
    def test_serveur_perdu_continuer_sur_la_base_integree(self):
        self.peupler()
        self.passer()
        M.copie_de_sauvegarde(self.d)
        sauve = self.contenu()
        time.sleep(1.1)
        self.demander(DURAND)
        self.s.panne = True
        self.refus('fils134_indisponible', self.demander, DURAND)
        fait = M.continuer_integree(self.d, ADMIN[0])
        self.assertTrue(fait['perimee'])
        self.assertEqual((fait['discussions']['messages'], self.contenu()), (3, sauve))
        self.assertTrue(self.demander(DURAND)['job_id'])

    @faux
    def test_sauvegarde_dit_ce_qui_manque(self):
        self.peupler()
        self.passer()
        self.s.panne = True
        self.refus('fils134_indisponible', MF.copie_de_sauvegarde, self.d)
        self.assertFalse((Path(self.state) / MF.COPIE).exists())


# ------------------------------------------------------------------------------------------------ export, demandes de personnes, écrans
class Sorties(T.Base):
    def export(self):
        from agent import export5688
        chemin = Path(self.state) / 'essai.zip'
        export5688.construire(self.d, chemin, {})
        self.addCleanup(chemin.unlink, missing_ok=True)
        with zipfile.ZipFile(chemin) as z:
            noms = z.namelist()
            manifeste = json.loads(z.read(next(n for n in noms if n.endswith('MANIFEST.json'))))
            tout = b''.join(z.read(n) for n in noms if n.endswith(('.json', '.txt', '.csv'))).decode('utf-8', 'replace')
        return manifeste, tout

    def test_export_complet_lit_postgresql_et_pas_l_ancienne_copie(self):
        self.answer(self.demander(DURAND, 'Question tenue par PostgreSQL'))
        self.d.db.execute("INSERT INTO assistant_threads(id,matter,title) VALUES('vieux','DOS-001','Ancienne copie à ne pas exporter')")
        self.d.db.commit()
        manifeste, tout = self.export()
        self.assertIn('Question tenue par PostgreSQL', tout)
        self.assertNotIn('Ancienne copie à ne pas exporter', tout)
        self.assertNotIn('discussions_non_incluses', manifeste)
        from agent.export56108 import estimer
        self.assertGreater(estimer(self.d)['domaines']['conversations']['lignes'], 0)

    @faux
    def test_export_postgresql_muet_se_dit_incomplet(self):
        self.demander(DURAND, 'Question tenue par PostgreSQL')
        self.s.panne = True
        manifeste, tout = self.export()
        self.assertEqual(manifeste['discussions_non_incluses'], F.MESSAGES['fils134_indisponible'])
        self.assertFalse(manifeste['perimetre']['complet'])
        self.assertIn('Discussions avec l’IA non incluses', tout)

    def test_demande_d_une_personne(self):
        self.answer(self.demander(DURAND, 'Écris à Jeanne QUERTINMONT au sujet du bail'), 'Bonjour Jeanne QUERTINMONT.')
        MF._declencheurs(self.d.db)                                                     # ancienne copie protégée, comme après un changement   # noqa: SLF001
        self.d.db.commit()
        res = P.rechercher(self.d, P.termes('QUERTINMONT'))
        lignes = [l for m in res['modules'].values() for l in m['lignes'] if l['base'] == P.POSTGRESQL]
        self.assertEqual({l['table'] for l in lignes}, {'assistant_threads', 'assistant_messages'})
        modules = sorted({m for m, v in res['modules'].items() if any(l['base'] == P.POSTGRESQL for l in v['lignes'])})
        vu = P.apercu(self.d, ADMIN, {'termes': 'QUERTINMONT', 'modules': modules, 'action': 'anonymiser'})
        P.executer(self.d, ADMIN, {'termes': 'QUERTINMONT', 'action': 'anonymiser', 'jeton': vu['jeton'], 'confirmation': 'ANONYMISER', 'irreversible': True, 'conservation_lue': True})
        textes = [r[0] for r in self.lignes('SELECT content FROM assistant_messages ORDER BY id')]
        self.assertEqual(len(textes), 2)
        self.assertNotIn('QUERTINMONT', ' '.join(textes))
        self.assertIn(vu['pseudonyme'], textes[0])

    @faux
    def test_ecrans_quand_postgresql_ne_repond_pas(self):
        r = self.demander(DURAND)
        self.s.panne = True
        phrase = F.MESSAGES['fils134_indisponible']

        def form(*a, **k):
            return '<form>%s</form>' % ''.join(str(x) for x in (*a, *k.values()))
        with self.requete(DURAND):
            page = H.vue_assistant(self.d, DURAND, t109.PREFIX, {'vue': 'historique'}, form)
            self.assertIn(phrase, page)
            self.assertIn('data-h109-brouillon', page)                                  # la zone de saisie reste, et le texte avec elle
            self.assertNotIn('Aucune discussion pour ces critères', page)
            page = H.vue_assistant(self.d, DURAND, t109.PREFIX, {'thread': r['thread_id']}, form)
            self.assertIn(phrase, page)
            bord = integration.dashboard(self.d)
            self.assertEqual((bord['conversations'], bord['conversations_message']), ([], phrase))
        out = self.api('fils')
        self.assertEqual((out['status'][:3], out['json']['message']), ('503', phrase))

    def test_ecran_de_la_base(self):
        html = W.base_html(self.d, t109.PREFIX, ADMIN)
        self.assertIn('vos discussions avec l’IA', html)
        self.assertNotIn('Ranger aussi les discussions', html)
        self.d.setting(F.FILS, {'moteur': 'sqlite'})
        html = W.base_html(self.d, t109.PREFIX, ADMIN)
        self.assertIn('Ranger aussi les discussions dans PostgreSQL', html)
        self.refus('role_insuffisant', W.base_html, self.d, t109.PREFIX, DURAND)
        self.assertFalse(W.allowed('avocat', 'POST', W.PREFIXE + 'base-discussions'))
        self.assertTrue(W.allowed('administrateur', 'POST', W.PREFIXE + 'base-discussions'))
        out = W.reglage(self.d, ADMIN, 'base-discussions', {})
        self.assertIn('ont suivi', out['message'])
        self.assertTrue(F.en_postgresql(self.d))

    def test_deuxieme_demarrage(self):
        self.demander(DURAND)
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        self.assertEqual(F.fils(d).execute('SELECT COUNT(*) FROM assistant_messages').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()

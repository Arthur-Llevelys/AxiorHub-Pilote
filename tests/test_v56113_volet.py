"""5.6.113, lot 1 : fenêtre flottante de l'agent — historique complété.

- « Supprimer » depuis le volet : la discussion va dans la corbeille (route existante ``m56109/discussions/supprimer``, révision lue,
  confirmation) ; un lecteur (partage « Lecteur ») et un participant sont refusés ; un travail actif lié refuse (409).
- « Corbeille » : restaurer avant l'expiration ; après : refusé, puis purge définitive (messages, fil, associations, mémoire).
- Mémoire du modèle (table ``conversations``, contexte des tours suivants) : chaque échange est relié à sa discussion
  (``assistant_memoire113``) ; supprimer la discussion efface ses échanges, sans toucher ceux des autres discussions.
- « Continuer ici » : ``context.thread_id`` d'une mission, contrôlé à la création (propriétaire ou participant, même dossier, même
  contexte) ; la discussion d'une autre personne ou d'un autre dossier est refusée.
- Libellés distincts « Effacer l'affichage » (rien n'est supprimé) et « Supprimer » ; textes insérés par textContent.
Services réels (``discussions56109``, ``historique56109``, ``integration``, ``missions567``, ``membres5650``) ; aucun modèle, aucun réseau.
Données fictives (DURAND, MARTIN, BERNARD, ZORVAL, DOS-001, DOS-002, example.test).
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from agent import discussions56109 as D, historique56109 as H, missions567, workspace
from agent.common import Stop, load_matters
from test_v56109_discussions import Commun
from test_v56109_historique import BERNARD, DURAND, MARTIN

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'


class Volet(Commun):
    def supprimer(self, tid, qui=DURAND):
        return self.post('supprimer', {'id': tid, 'revision': self.rev(tid), 'confirmation': D.CONFIRMATION, 'cle': self.cle()}, qui=qui)

    def vieillir(self, tid, jours):
        quand = (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat(timespec='seconds')
        self.d.db.execute('UPDATE assistant_thread_owners109 SET deleted_at=? WHERE thread_id=?', (quand, tid))
        self.d.db.commit()

    def memoire(self, tid, question, lier=True):
        scope = self.d.db.execute('SELECT scope FROM assistant_threads WHERE id=?', (tid,)).fetchone()[0]
        cur = self.d.db.execute('INSERT INTO conversations VALUES(NULL,?,?,?,?,?)', (scope, question, json.dumps({'answer': 'Réponse à relire.'}), '[]', self.d.now()))
        if lier:
            H.lier_memoire(self.d, cur.lastrowid, tid)
        self.d.db.commit()
        return cur.lastrowid

    def conversations(self):
        return {r[0] for r in self.d.db.execute('SELECT id FROM conversations')}

    # ------------------------------------------------------------------ suppression et corbeille
    def test_suppression_depuis_le_volet_va_dans_la_corbeille(self):
        tid = self.fil()
        out = self.supprimer(tid)
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertTrue(out['json']['corbeille'])
        self.assertNotIn(tid, [x['id'] for x in H.fils(self.d, DURAND)['items']])
        items = D.corbeille(self.d, DURAND)['items']
        self.assertEqual([(x['id'], x['restaurable']) for x in items], [(tid, True)])
        sans = self.post('supprimer', {'id': self.fil(question='Autre analyse ZORVAL'), 'revision': 1, 'cle': self.cle()})   # sans confirmation
        self.assertEqual(sans['json']['error'], 'confirmation_requise')
        perime = self.post('supprimer', {'id': self.fil(question='Troisième analyse'), 'revision': 99, 'confirmation': D.CONFIRMATION, 'cle': self.cle()})
        self.assertEqual(perime['status'], '409 Conflict')

    def test_lecteur_et_participant_refuses(self):
        tid = self.fil()
        self.partager(tid, MARTIN, 'viewer')
        self.partager(tid, BERNARD, 'contributor')
        for qui in (MARTIN, BERNARD):
            out = self.supprimer(tid, qui=qui)
            self.assertEqual((out['status'], out['json']['error']), ('403 Forbidden', 'action_interdite'), qui)
        self.assertFalse(D.allowed('lecteur', 'POST', D.PREFIXE + 'supprimer'))
        self.assertIsNone(self.d.db.execute('SELECT deleted_at FROM assistant_thread_owners109 WHERE thread_id=?', (tid,)).fetchone()[0])

    def test_travail_actif_409(self):
        tid = self.demander(DURAND, 'Analyse longue du bail ZORVAL')['thread_id']     # travail en file, pas encore traité
        out = self.supprimer(tid)
        self.assertEqual((out['status'], out['json']['error']), ('409 Conflict', 'travail_en_cours'))
        self.assertEqual(D.corbeille(self.d, DURAND)['items'], [])

    def test_restauration_puis_expiration_et_purge(self):
        garde, expire = self.fil(question='Discussion gardée'), self.fil(question='Discussion expirée')
        self.reponse(expire, 'Réponse à relire sur ZORVAL.')
        vivante = self.fil(question='Discussion vivante')
        for tid in (garde, expire):
            self.supprimer(tid)
        out = self.post('restaurer', {'id': garde, 'revision': self.rev(garde), 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK')
        self.assertIn(garde, [x['id'] for x in H.fils(self.d, DURAND)['items']])
        self.vieillir(expire, D.politique(self.d)['corbeille_jours'] + 1)
        self.assertFalse(D.corbeille(self.d, DURAND)['items'][0]['restaurable'])
        refus = self.post('restaurer', {'id': expire, 'revision': self.rev(expire), 'cle': self.cle()})
        self.assertEqual((refus['status'], refus['json']['error']), ('409 Conflict', 'corbeille_expiree'))
        self.assertEqual(D.purger_corbeille(self.d), 1)
        for table, col in (('assistant_threads', 'id'), ('assistant_messages', 'thread_id'), ('assistant_thread_owners109', 'thread_id')):
            self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM %s WHERE %s=?' % (table, col), (expire,)).fetchone()[0], 0, table)
        for tid in (garde, vivante):
            self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_threads WHERE id=?', (tid,)).fetchone()[0], 1)
        apres = self.post('restaurer', {'id': expire, 'revision': 1, 'cle': self.cle()})
        self.assertEqual(apres['status'], '404 Not Found')                                   # purgée : même réponse qu'absente
        self.assertEqual(D.purger_corbeille(self.d), 0)                                      # rien d'autre
        audit = [json.loads(r[0]) for r in self.d.db.execute("SELECT data FROM audit WHERE action='discussions56113_purge'")]
        self.assertEqual(audit, [{'discussions': 1}])

    def test_purge_planifiee_une_fois_par_heure(self):
        tid = self.fil()
        self.supprimer(tid)
        self.vieillir(tid, 400)
        self.assertEqual(D.maintenance(self.d, stamp=10_000), 1)
        self.assertEqual(D.maintenance(self.d, stamp=10_100), 0)                               # moins d'une heure après
        source = (ROOT / 'agent' / 'activity431.py').read_text(encoding='utf-8')
        self.assertIn('discussions56109.maintenance(desk', source)

    # ------------------------------------------------------------------ mémoire du modèle
    def test_memoire_du_modele_effacee_a_la_suppression(self):
        self.d.setting('historique113:liens_memoire_depuis', '2999-01-01T00:00:00+00:00')   # échanges ci-dessous : antérieurs au lien
        a = self.fil(question='Analyse du bail ZORVAL')
        b = self.fil(question='Analyse du bail ZORVAL')                                       # même portée, même question, autre discussion
        lie_a, lie_b = self.memoire(a, 'Analyse du bail ZORVAL'), self.memoire(b, 'Analyse du bail ZORVAL')
        ancien = self.memoire(a, 'Analyse du bail ZORVAL', lier=False)                         # échange antérieur à la 5.6.113, sans lien
        autre = self.memoire(b, 'Autre question sans rapport', lier=False)
        self.d.db.execute(__import__('agent.memoire5688', fromlist=['SCHEMA']).SCHEMA.split(';')[0])
        self.d.db.execute("INSERT INTO memoire5688(id,portee,owner,matter,nature,texte,fil,message,origine,etat,cree) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          ('m1', 'dossier', DURAND[0], 'DOS-001', 'fait', 'Bail commercial', a, 1, 'motif', 'proposee', self.d.now()))
        self.d.db.execute("INSERT INTO memoire5688(id,portee,owner,matter,nature,texte,fil,message,origine,etat,cree) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          ('m2', 'dossier', DURAND[0], 'DOS-001', 'fait', 'Bail retenu', a, 1, 'motif', 'acceptee', self.d.now()))
        self.d.db.commit()
        out = self.supprimer(a)
        self.assertEqual(out['status'], '200 OK')
        self.assertEqual(out['json']['memoire_effacee'], 2)
        reste = self.conversations()
        self.assertNotIn(lie_a, reste)
        self.assertNotIn(ancien, reste)
        self.assertTrue({lie_b, autre} <= reste)                                               # l'autre discussion garde sa mémoire
        self.assertEqual([r[0] for r in self.d.db.execute('SELECT id FROM memoire5688')], ['m2'])   # une proposition acceptée reste
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_memoire113 WHERE thread_id=?', (a,)).fetchone()[0], 0)
        # la mémoire n'est pas rendue par la restauration (annoncé dans la confirmation)
        self.post('restaurer', {'id': a, 'revision': self.rev(a), 'cle': self.cle()})
        self.assertNotIn(lie_a, self.conversations())

    def test_memoire_d_un_collegue_jamais_effacee(self):
        """Dossier partagé : l'ancienne discussion de MARTIN (antérieure au lien, même portée, même question) garde sa mémoire."""
        self.d.setting('historique113:liens_memoire_depuis', '2999-01-01T00:00:00+00:00')
        q = 'Analyse du bail ZORVAL'
        a = self.fil(DURAND, question=q)
        propre = self.memoire(a, q, lier=False)                       # pendant l'échange de DURAND seulement
        self.reponse(a, 'Réponse à relire.')
        m = self.fil(MARTIN, question=q)
        collegue = self.memoire(m, q, lier=False)                     # pendant l'échange de MARTIN (après la réponse à DURAND)
        self.supprimer(a)
        reste = self.conversations()
        self.assertNotIn(propre, reste)
        self.assertIn(collegue, reste)

    def test_sans_date_du_lien_rien_n_est_devine(self):
        """Échange sans fil113 (Pilote de la messagerie, page /assistant) et date de mise en place du lien inconnue : gardé."""
        self.d.db.execute("DELETE FROM settings WHERE key='historique113:liens_memoire_depuis'")
        self.d.db.commit()
        q = 'Analyse du bail ZORVAL'
        a = self.fil(DURAND, question=q)
        pilote = self.memoire(a, q, lier=False)
        self.assertEqual(self.supprimer(a)['json']['memoire_effacee'], 0)
        self.assertIn(pilote, self.conversations())

    def test_purge_ne_rejoue_pas_la_ressemblance(self):
        self.d.setting('historique113:liens_memoire_depuis', '2999-01-01T00:00:00+00:00')
        q = 'Analyse du bail ZORVAL'
        a = self.fil(DURAND, question=q)
        lie = self.memoire(a, q)
        self.memoire(a, 'Autre question sans rapport', lier=False)       # identifiants distincts (SQLite réutiliserait celui de « lie »)
        self.supprimer(a)
        tardif = self.memoire(a, q, lier=False)                       # même portée, même question, dans la fenêtre : vu seulement à la purge
        self.vieillir(a, D.politique(self.d)['corbeille_jours'] + 1)
        self.assertEqual(D.purger_corbeille(self.d), 1)
        reste = self.conversations()
        self.assertNotIn(lie, reste)
        self.assertIn(tardif, reste)

    def test_echange_posterieur_au_lien_jamais_devine(self):
        from datetime import datetime, timedelta, timezone
        self.d.setting('historique113:liens_memoire_depuis', (datetime.now(timezone.utc) - timedelta(days=1)).isoformat())
        q = 'Analyse du bail ZORVAL'
        a = self.fil(DURAND, question=q)
        sans_lien = self.memoire(a, q, lier=False)                    # depuis le lien, un échange sans lien n'est pas de ce fil
        self.assertEqual(self.supprimer(a)['json']['memoire_effacee'], 0)
        self.assertIn(sans_lien, self.conversations())

    def test_chaque_echange_est_relie_a_sa_discussion(self):
        source = (ROOT / 'agent' / 'workspace.py').read_text(encoding='utf-8')
        inserts = re.findall(r"INSERT INTO conversations VALUES", source)
        self.assertEqual(len(inserts), len(re.findall(r'(?<!def )_lier_memoire113\(desk,', source)), 'chaque échange enregistré doit être relié')
        self.assertIn("'fil113': row['thread_id']", (ROOT / 'agent' / 'integration.py').read_text(encoding='utf-8'))
        tid = self.fil()
        cid = self.memoire(tid, 'Question reliée', lier=False)
        workspace._lier_memoire113(self.d, cid, {'fil113': tid})
        workspace._lier_memoire113(self.d, cid + 1, {'fil113': 'pas-un-identifiant'})         # valeur invalide : ignorée
        workspace._lier_memoire113(self.d, cid + 2, {})
        self.assertEqual([tuple(r) for r in self.d.db.execute('SELECT conversation_id, thread_id FROM assistant_memoire113')], [(cid, tid)])

    # ------------------------------------------------------------------ continuer ici
    def contexte(self, tid, matter='DOS-001', owner=DURAND[0]):
        m = next((x for x in load_matters(self.d.c) if x['id'] == matter), None)
        return missions567._context(self.d, {'context': {'page': '/aujourdhui', 'thread_id': tid}}, m, owner)

    def test_continuer_ici_meme_dossier_et_droits(self):
        tid = self.fil()
        self.assertEqual(self.contexte(tid)['thread_id'], tid)
        with self.assertRaisesRegex(Stop, 'conversation_autre_contexte'):
            self.contexte(tid, matter='DOS-002')                                               # autre dossier
        with self.assertRaisesRegex(Stop, 'conversation_autre_contexte'):
            self.contexte(tid, owner=MARTIN[0])                                                # discussion d'une autre personne
        self.partager(tid, MARTIN, 'viewer')
        with self.assertRaisesRegex(Stop, 'conversation_autre_contexte'):
            self.contexte(tid, owner=MARTIN[0])                                                # lecteur : ne continue pas
        for faux in ('x' * 32, 'zz', 'c' * 32):
            with self.assertRaises(Stop):
                self.contexte(faux)
        self.supprimer(tid)
        with self.assertRaisesRegex(Stop, 'conversation_supprimee|conversation_autre_contexte'):
            self.contexte(tid)
        # le contexte enregistré d'une mission (reprise après choix du dossier) n'est pas revérifié : comportement d'avant
        m = next(x for x in load_matters(self.d.c) if x['id'] == 'DOS-001')
        self.assertEqual(missions567._context(self.d, {'context': {'page': '/', 'parent_mission': '', 'thread_id': tid}}, m)['thread_id'], '')

    def test_continuer_ici_poursuit_la_meme_discussion(self):
        tid = self.fil()
        ctx = self.contexte(tid)
        out = self.demander(DURAND, 'Et la clause de résiliation ?', 'DOS-001', thread=ctx['thread_id'])
        self.assertEqual(out['thread_id'], tid)
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM assistant_messages WHERE thread_id=? AND role='user'", (tid,)).fetchone()[0], 2)


class Interface(unittest.TestCase):
    def test_libelles_distincts_et_textcontent(self):
        from agent import ui_helpers
        html = ui_helpers.assistant_dock('/p', 'jeton', [], '/aujourdhui', False)
        self.assertIn('>Effacer l’affichage</button>', html)
        self.assertNotIn('Effacer la conversation', html)
        js = (STATIC / 'v56109-historique.js').read_text(encoding='utf-8')
        for attendu in ("'Supprimer'", "'Corbeille'", "'Restaurer'", "'Continuer ici'", "poster('supprimer'", "poster('restaurer'", "obtenir('corbeille')",
                        "confirmation: 'supprimer_pour_tous'", 'revision: d.thread.revision', 'dock.dataset.h113Fil'):
            self.assertIn(attendu, js)
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('insertAdjacentHTML', js)
        self.assertNotIn('ws-ai-composeur', js)                                                # le composeur n'est pas déplacé
        v567 = (STATIC / 'v567.js').read_text(encoding='utf-8')
        self.assertIn('thread_id:', v567)
        self.assertIn('Affichage effacé', v567)
        self.assertNotIn('innerHTML', v567)

    def test_suite_de_discussion_retiree_si_le_dossier_change_et_empreinte_avec_le_fil(self):
        v567 = (STATIC / 'v567.js').read_text(encoding='utf-8')
        self.assertRegex(v567, r"matter\.addEventListener\('change', \(\) => \{\s*suiteHorsDossier\(\);")       # choix à la main ou poserDossier
        self.assertIn("if (matter.value !== keep) suiteHorsDossier();", v567)                              # dossier changé par la recherche
        if not shutil.which('node'):
            self.skipTest('node absent')
        empreinte = re.search(r'^  const empreinte = .*?;', v567, re.M).group(0)
        suite = re.search(r'^  function suiteHorsDossier\(\) \{.*?^  \}', v567, re.M | re.S).group(0)
        script = empreinte + chr(10) + suite + '''
const arrets = []; const window = {axh113ArreterSuite: m => { arrets.push(m); delete dock.dataset.h113Fil; }};
const dock = {dataset: {h113Fil: 'a'.repeat(32), h113Dossier: 'DOS-001'}}, matter = {value: 'DOS-001'};
suiteHorsDossier(); const resteMemeDossier = !!dock.dataset.h113Fil;
matter.value = 'DOS-002'; suiteHorsDossier();
const base = {instruction: 'Et la clause ?', matter: 'DOS-001', attachments: [], intent: 'auto', autonomy: '', due: '', channel: 'texte', portee: ''};
console.log(JSON.stringify({resteMemeDossier, arrets, fil: dock.dataset.h113Fil || '',
  distinctes: empreinte({...base, context: {thread_id: 'a'.repeat(32)}}) !== empreinte({...base, context: {thread_id: ''}})}));
'''
        r = subprocess.run(['node', '-e', script], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out['resteMemeDossier'])                                       # même dossier : la suite continue
        self.assertEqual((out['arrets'], out['fil']), (['La prochaine instruction ouvrira une nouvelle discussion.'], ''))
        self.assertTrue(out['distinctes'])                                             # suite ou nouvelle discussion : deux envois distincts


if __name__ == '__main__':
    unittest.main()

"""5.6.113, lot 5 : instructions de l'agent AxiorHub recopiées dans Open WebUI (``agent/openwebui_miroir56113.py``).

Services réels (``integration.submit_question`` et ``answer_question`` — seule la rédaction ``workspace.chat`` est remplacée —, ``Desk.work_once``,
routes ``web440.api``) ; Open WebUI est le faux du lot 4 (conversations et dossiers propres à chaque personne, ``transport``) complété de
l'écriture d'une conversation. Aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, DOS-002, example.test).
"""
import io
import json
import re
from unittest.mock import patch

from agent import conversations56112 as CV, integration, openwebui_miroir56113 as M, openwebui_reglage56112 as R, web440
from agent.vault567 import write
import test_v56113_liens as T
from test_v56113_liens import DURAND, MARTIN, OWUI, setUpModule, tearDownModule   # noqa: F401 — aucun réseau


class FauxAvecEcriture(T.FauxOpenWebUI):
    def __init__(self):
        super().__init__()
        self.ecritures, self.intervention, self.panne = [], None, False
        self.suppression = True   # Open WebUI 0.13.5 ; False : version antérieure (historique remplacé, pas de suppression de message)

    def __call__(self, methode, chemin, corps, cle):
        if self.panne:
            raise R.ErreurOpenWebUI('openwebui_injoignable')
        s = re.fullmatch(r'/api/v1/chats/(conv-[^/?]+)/messages/([^/?]+)', chemin)
        if s and methode == 'DELETE' and self.suppression:   # 0.13.5 : le message et ses réponses directes ; la suite remonte d'un cran
            self.appels.append((methode, chemin, corps, cle))
            c = self.chats.get(s.group(1))
            hist = ((c or {}).get('chat') or {}).get('history') or {}
            msgs = hist.get('messages') or {}
            if not c or T.CLES.get(cle) != c['user'] or s.group(2) not in msgs:
                return 401, {'detail': 'Not authenticated'}
            msg = msgs[s.group(2)]
            parent, enfants = msg.get('parentId'), [x for x in (msg.get('childrenIds') or []) if x in msgs]
            petits = [p for e in enfants for p in (msgs[e].get('childrenIds') or []) if p in msgs]
            if parent in msgs:
                msgs[parent]['childrenIds'] = [x for x in (msgs[parent].get('childrenIds') or []) if x != s.group(2)] + petits
            for p in petits:
                msgs[p]['parentId'] = parent
            for x in [s.group(2)] + enfants:
                msgs.pop(x, None)
            courant, suite = parent, ([k for k, v in msgs.items() if v.get('parentId') is None] if parent is None else msgs.get(parent, {}).get('childrenIds', []))
            while suite:
                courant = suite[-1]
                suite = msgs.get(courant, {}).get('childrenIds', [])
            hist['currentId'] = courant if courant in msgs else None
            c['chat']['messages'] = [x for x in (c['chat'].get('messages') or []) if isinstance(x, dict) and x.get('id') in msgs]
            self.t += 10
            c['updated_at'] = self.t
            self.ecritures.append(s.group(1))
            return 200, json.loads(json.dumps(c))
        m = re.fullmatch(r'/api/v1/chats/(conv-[^/?]+)', chemin)
        if m and m.group(1) in self.chats and T.CLES.get(cle) == self.chats[m.group(1)]['user']:
            c = self.chats[m.group(1)]
            if methode == 'POST':
                self.appels.append((methode, chemin, corps, cle))
                neuf = json.loads(json.dumps(corps['chat']))
                if self.suppression:   # 0.13.5 (essai réel) : l'historique est FUSIONNÉ ; un message absent du corps est gardé
                    avant = (c['chat'].get('history') or {})
                    h = neuf.get('history') or {}
                    fusion = {k: dict(v, childrenIds=[]) for k, v in {**(avant.get('messages') or {}), **(h.get('messages') or {})}.items()}
                    for k, v in fusion.items():
                        if v.get('parentId') in fusion:
                            fusion[v['parentId']]['childrenIds'].append(k)
                    courant = h.get('currentId') if h.get('currentId') in fusion else avant.get('currentId') if avant.get('currentId') in fusion else None
                    neuf['history'] = {'messages': fusion, 'currentId': courant}
                c['chat'] = neuf
                self.t += 10
                c['updated_at'] = self.t
                self.ecritures.append(m.group(1))
                return 200, json.loads(json.dumps(c))
            if self.intervention and self.intervention[0] == m.group(1) and self.intervention[1] > 0:
                self.intervention[1] -= 1
                if self.intervention[1] == 0:   # la personne écrit entre la première lecture et l'écriture
                    hist = c['chat'].setdefault('history', {'messages': {}, 'currentId': None})
                    hist['messages']['perso-1'] = {'id': 'perso-1', 'parentId': hist.get('currentId'), 'childrenIds': [], 'role': 'user',
                                                   'content': 'Question tapée par la personne'}
                    if hist.get('currentId') in hist['messages']:
                        hist['messages'][hist['currentId']].setdefault('childrenIds', []).append('perso-1')
                    hist['currentId'] = 'perso-1'
                    c['chat'].setdefault('messages', []).append(hist['messages']['perso-1'])
                    self.t += 10
                    c['updated_at'] = self.t
        return super().__call__(methode, chemin, corps, cle)

    def messages(self, chat):
        h = self.chats[chat]['chat'].get('history') or {}
        return h.get('messages') or {}


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.o = FauxAvecEcriture()
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        for cible, valeur in (('agent.workspace.chat', lambda *a, **k: {'answer': 'Réponse fictive de l’agent à relire.', 'sources': []}),
                              ('agent.dav.DAV', lambda *a, **k: None)):   # rédaction et Nextcloud remplacés : seul le raccordement est essayé
            p = patch(cible, valeur)
            p.start()
            self.addCleanup(p.stop)

    def demander(self, qui=DURAND, question='Résume les échéances du dossier.', matter='DOS-001'):
        from agent import membres5650
        membres5650.set_author(qui[0])
        membres5650.set_viewer_role(qui[1])
        try:
            out = integration.submit_question(self.d, question, matter)
        finally:
            membres5650.clear()
        self.assertTrue(self.d.work_once(only=['assistant_answer']))
        return out

    def file(self):
        if not self.d.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (M.TABLE,)).fetchone():
            return []
        return [dict(r) for r in self.d.db.execute('SELECT * FROM %s ORDER BY id' % M.TABLE)]

    def copier(self):
        n = 0
        while self.d.work_once(only=[M.TRAVAIL]):
            n += 1
        return n


class MiseEnFile(Base):
    def test_reponse_mise_en_file_sans_aucun_appel_reseau(self):
        CV.ouvrir(self.d, DURAND[0], self.f.matters[0])                         # conversation de travail ouverte avant
        self.o.appels.clear()
        self.demander()
        self.assertEqual(self.o.appels, [])                                       # answer_question n'appelle jamais Open WebUI
        lignes = self.file()
        self.assertEqual([(l['cible'], l['etat'], l['owner'], l['matter']) for l in lignes],
                         [('dediee', 'en_file', DURAND[0], 'DOS-001'), ('travail', 'en_file', DURAND[0], 'DOS-001')])
        job = self.d.db.execute("SELECT args FROM jobs WHERE kind=?", (M.TRAVAIL,)).fetchone()
        self.assertNotIn('échéances', job['args'])                                # aucun texte dans la file
        reponse = self.d.db.execute("SELECT content FROM assistant_messages WHERE role='assistant'").fetchone()
        self.assertEqual(reponse['content'], 'Réponse fictive de l’agent à relire.')

    def test_open_webui_non_configure_rien_en_file_et_reponse_intacte(self):
        self.d.setting('workstation:url:openwebui', '')
        self.demander()
        self.assertEqual(self.file(), [])
        self.assertEqual(self.d.db.execute("SELECT status FROM assistant_messages WHERE role='user'").fetchone()[0], 'done')

    def test_reglage_coupe_rien_en_file(self):
        self.d.setting(M.REGLAGE, {'actif': False})
        self.demander()
        self.assertEqual(self.file(), [])

    def test_file_en_panne_la_reponse_reste_enregistree(self):
        with patch.object(M, 'ensure_schema', side_effect=RuntimeError('panne fictive')):
            self.demander()
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM assistant_messages WHERE role='assistant'").fetchone()[0], 1)


class Ecriture(Base):
    def test_deux_cibles_ecrites_puis_rejeu_sans_doublon(self):
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]   # conversation de travail ouverte avant
        self.demander()
        self.copier()
        lignes = self.file()
        self.assertEqual({l['cible']: l['etat'] for l in lignes}, {'dediee': 'fait', 'travail': 'fait'})
        dediee = next(l['chat_id'] for l in lignes if l['cible'] == 'dediee')
        self.assertEqual(self.o.chats[dediee]['title'], 'Agent AxiorHub — DOS-001 - DEMO')
        dossier = next(d for d in self.o.dossiers.values() if d['name'] == 'DOS-001 - Client DEMO')
        self.assertEqual(self.o.chats[dediee]['folder_id'], dossier['id'])
        for chat in (dediee, travail):
            msgs = self.o.messages(chat)
            contenus = [m['content'] for m in msgs.values()]
            self.assertEqual(len(msgs), 2, chat)
            self.assertTrue(contenus[0].startswith('**Instruction donnée à AxiorHub**'))
            self.assertIn('Résume les échéances', contenus[0])
            self.assertTrue(contenus[1].startswith('**Réponse de l’agent AxiorHub — à relire**'))
            q, a = list(msgs.values())
            self.assertEqual((a['parentId'], self.o.chats[chat]['chat']['history']['currentId']), (q['id'], a['id']))
            self.assertEqual(len(self.o.chats[chat]['chat']['messages']), 2)
        self.assertTrue(all(a[3] != T.ADMIN_CLE for a in self.o.appels))          # clé de l'auteur seulement
        # nouvel essai du même échange (travail rejoué) : aucun doublon
        self.d.db.execute("UPDATE %s SET etat='en_file'" % M.TABLE)
        self.d.db.commit()
        M.job(self.d, {'reponse': lignes[0]['reponse_id']})
        for chat in (dediee, travail):
            self.assertEqual(len(self.o.messages(chat)), 2)
        # deuxième échange : ajouté à la suite, dans la même conversation dédiée
        self.demander(question='Et les pièces manquantes ?')
        self.copier()
        self.assertEqual(len(self.o.messages(dediee)), 4)

    def test_conversation_de_travail_modifiee_entre_lecture_et_ecriture(self):
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        self.o.intervention = [travail, 2]                                        # au deuxième GET : la personne a écrit
        self.demander()
        self.copier()
        msgs = self.o.messages(travail)
        self.assertIn('perso-1', msgs)                                            # rien de ce qu'elle a écrit n'est perdu
        nos = [m for m in msgs.values() if m['id'] != 'perso-1']
        q = next(m for m in nos if m['role'] == 'user')
        self.assertEqual(q['parentId'], 'perso-1')                                # la copie repart de sa version
        self.assertEqual({l['cible']: l['etat'] for l in self.file()}['travail'], 'fait')

    def test_sans_dossier_conversation_dediee_dans_general(self):
        self.demander(question='Question générale sans dossier', matter='')
        self.copier()
        lignes = self.file()
        self.assertEqual([(l['cible'], l['etat']) for l in lignes], [('dediee', 'fait')])
        chat = lignes[0]['chat_id']
        self.assertEqual(self.o.chats[chat]['title'], 'Agent AxiorHub — Général')
        general = next(d for d in self.o.dossiers.values() if d['name'] == 'Général')
        self.assertEqual(self.o.chats[chat]['folder_id'], general['id'])

    def test_conversation_dediee_supprimee_recreee(self):
        self.demander()
        self.copier()
        dediee = next(l['chat_id'] for l in self.file() if l['cible'] == 'dediee')
        del self.o.chats[dediee]
        self.demander(question='Nouvelle question')
        self.copier()
        nouvelle = [l['chat_id'] for l in self.file() if l['cible'] == 'dediee'][-1]
        self.assertNotEqual(nouvelle, dediee)
        self.assertEqual(len(self.o.messages(nouvelle)), 2)

    def test_personne_sans_cle_sans_cle(self):
        CV._chemin_cle(self.d, DURAND[0]).unlink()
        self.demander()
        self.copier()
        self.assertEqual({l['etat'] for l in self.file()}, {'sans_cle'})
        self.assertEqual(self.o.ecritures, [])

    def test_open_webui_injoignable_essais_puis_compteur_et_reessayer(self):
        self.o.panne = True
        self.demander()
        self.copier()
        lignes = self.file()
        self.assertEqual({(l['etat'], l['essais']) for l in lignes}, {('en_file', 1)})
        nouveau = self.d.db.execute("SELECT args, not_before FROM jobs WHERE kind=? AND status='pending'", (M.TRAVAIL,)).fetchone()
        self.assertEqual(json.loads(nouveau['args'])['essai'], 1)
        self.assertTrue(nouveau['not_before'] > self.d.now())                     # nouvel essai dans une minute
        self.assertEqual(M.non_reportes(self.d, DURAND[0]), 1)
        self.assertEqual(M.non_reportes(self.d, MARTIN[0]), 0)
        html = CV.page_html(self.d, self.auth, T.PREFIX, {'HTTP_X_AXIORHUB_USER': DURAND[0], 'HTTP_X_AXIORHUB_ROLE': 'avocat'}, {})
        self.assertIn('1 échange(s) avec l’agent AxiorHub non reporté(s) dans Open WebUI', html)
        self.assertIn('data-api="m56113/openwebui/miroir/reessayer"', html)
        self.d.db.execute("UPDATE %s SET created='2000-01-01T00:00:00+00:00'" % M.TABLE)   # au-delà de 48 heures : abandon
        self.d.db.execute("UPDATE jobs SET not_before=NULL WHERE kind=?", (M.TRAVAIL,))
        self.d.db.commit()
        self.copier()
        self.assertEqual({l['etat'] for l in self.file()}, {'abandonne'})
        self.o.panne = False
        corps = json.dumps({'cle': 'cle-essai-miroir-01'}).encode()
        env = {'HTTP_X_AXIORHUB_USER': DURAND[0], 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': T.JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST'}
        out = web440.api(env, self.d, self.auth, T.PREFIX, 'm56113/openwebui/miroir/reessayer', {}, 'POST')
        self.assertEqual(out['status'][:3], '200', out['body'])
        self.copier()
        self.assertEqual({l['etat'] for l in self.file()}, {'fait'})
        self.assertEqual(M.non_reportes(self.d, DURAND[0]), 0)

    def test_cle_refusee_et_passerelle_refusee(self):
        write(CV._chemin_cle(self.d, DURAND[0]), 'cle-fictive-revoquee-00000', limit=512)
        self.demander()
        self.copier()
        self.assertEqual({l['etat'] for l in self.file()}, {'cle_refusee'})
        write(CV._chemin_cle(self.d, DURAND[0]), 'cle-fictive-durand-0123456789', limit=512)
        from agent import common
        from agent.common import Stop

        def garde(client, methode, url, corps=None):
            raise Stop('destination_non_autorisee')
        self.demander(question='Autre question')
        with patch.object(common, 'EGRESS_GUARD', garde):
            self.copier()
        self.assertEqual({l['etat'] for l in self.file() if l['question_id'] != self.file()[0]['question_id']}, {'refuse_politique'})


class Effacement(Base):
    """Relecture de sécurité 5.6.113 (point 3, D, C) : les copies dans Open WebUI ne survivent pas à la suppression ni à la purge."""

    def supprimer(self, tid, qui=DURAND):
        from agent import discussions56109 as D
        rev = self.d.db.execute('SELECT revision FROM assistant_thread_owners109 WHERE thread_id=?', (tid,)).fetchone()[0]
        return D.supprimer(self.d, qui, tid, rev, D.CONFIRMATION, 'cle-essai-suppr-%s' % tid[:8])

    def test_suppression_retire_les_copies_et_la_restauration_ne_les_remet_pas(self):
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        out = self.demander()
        self.copier()
        dediee = next(l['chat_id'] for l in self.file() if l['cible'] == 'dediee')
        self.assertEqual((len(self.o.messages(dediee)), len(self.o.messages(travail))), (2, 2))
        r = self.supprimer(out['thread_id'])
        self.assertEqual(r['copies_open_webui_a_retirer'], 2)
        self.assertIn('une restauration ne les remettra pas', r['message'])
        self.assertEqual({l['etat'] for l in self.file()}, {'a_retirer'})
        self.copier()
        self.assertEqual((self.o.messages(dediee), self.o.messages(travail)), ({}, {}))
        self.assertEqual(self.o.chats[travail]['chat']['history']['currentId'], None)
        self.assertEqual({l['etat'] for l in self.file()}, {'retire'})
        from agent import discussions56109 as D
        rev = self.d.db.execute('SELECT revision FROM assistant_thread_owners109 WHERE thread_id=?', (out['thread_id'],)).fetchone()[0]
        D.restaurer(self.d, DURAND, out['thread_id'], rev, 'cle-essai-restaurer-1')
        self.copier()
        self.assertEqual(self.o.messages(dediee), {})                              # jamais remises

    def test_messages_de_la_personne_gardes_autour_de_la_copie_retiree(self):
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        out = self.demander()
        self.copier()
        self.o.intervention = [travail, 1]                                         # la personne écrit à la suite de la copie
        M._lire(R.Client(OWUI, 'cle-fictive-durand-0123456789'), travail)
        self.supprimer(out['thread_id'])
        self.copier()
        msgs = self.o.messages(travail)
        self.assertEqual(list(msgs), ['perso-1'])
        self.assertIsNone(msgs['perso-1']['parentId'])                             # rattaché au parent de la copie retirée
        self.assertEqual(self.o.chats[travail]['chat']['history']['currentId'], 'perso-1')

    def test_retrait_par_suppression_de_message_open_webui_0_13_5(self):
        """Essai réel 0.13.5 (28/11/2026) : réécrire la conversation sans les copies ne les retirait pas (historique fusionné) ; elles sont
        retirées message par message, puis la conversation est relue."""
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        out = self.demander()
        self.copier()
        self.supprimer(out['thread_id'])
        self.o.appels.clear()
        self.copier()
        self.assertEqual(self.o.messages(travail), {})
        suppressions = [a[1] for a in self.o.appels if a[0] == 'DELETE']
        self.assertEqual(len(suppressions), 2)                                     # une par conversation : l'instruction, avec sa réponse
        self.assertFalse([a for a in self.o.appels if a[0] == 'POST'])
        self.assertEqual({l['etat'] for l in self.file()}, {'retire'})

    def test_open_webui_anterieur_sans_suppression_de_message(self):
        self.o.suppression = False
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        out = self.demander()
        self.copier()
        self.supprimer(out['thread_id'])
        self.copier()
        self.assertEqual(self.o.messages(travail), {})                            # réécriture complète, comme avant
        self.assertEqual({l['etat'] for l in self.file()}, {'retire'})

    def test_autre_reponse_tiree_de_l_instruction_gardee(self):
        travail = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])['url'].rsplit('/', 1)[1]
        out = self.demander()
        self.copier()
        msgs = self.o.messages(travail)
        qid = next(k for k, v in msgs.items() if v['role'] == 'user')
        msgs['perso-2'] = {'id': 'perso-2', 'parentId': qid, 'childrenIds': [], 'role': 'assistant', 'content': 'Autre réponse obtenue par la personne'}
        msgs[qid]['childrenIds'].append('perso-2')
        self.supprimer(out['thread_id'])
        self.copier()
        self.assertEqual(sorted(self.o.messages(travail)), sorted([qid, 'perso-2']))   # la réponse copiée seule est retirée
        ligne = next(l for l in self.file() if l['cible'] == 'travail')
        self.assertEqual((ligne['etat'], ligne['erreur']), ('a_retirer', 'conversation_modifiee'))
        self.assertEqual(next(l for l in self.file() if l['cible'] == 'dediee')['etat'], 'retire')

    def test_copie_en_file_annulee_et_jamais_ecrite_apres_suppression(self):
        out = self.demander()
        self.supprimer(out['thread_id'])
        self.copier()
        self.assertEqual({l['etat'] for l in self.file()}, {'annule'})
        self.assertEqual(self.o.ecritures, [])

    def test_fil_purge_messages_absents_rien_d_ecrit(self):
        out = self.demander()
        self.d.db.execute("UPDATE %s SET etat='en_file'" % M.TABLE)
        self.d.db.execute('DELETE FROM assistant_messages WHERE thread_id=?', (out['thread_id'],))   # purgé pendant que le travail attendait
        self.d.db.commit()
        self.copier()
        self.assertEqual(self.o.ecritures, [])
        self.assertEqual({l['etat'] for l in self.file()}, {'annule'})

    def test_purge_retire_ce_qui_restait_et_open_webui_injoignable_dit_ce_qui_reste(self):
        out = self.demander()
        self.copier()
        self.o.panne = True
        self.supprimer(out['thread_id'])
        self.copier()
        self.assertEqual(M.a_retirer(self.d, DURAND[0]), 1)
        html = CV.page_html(self.d, self.auth, T.PREFIX, {'HTTP_X_AXIORHUB_USER': DURAND[0], 'HTTP_X_AXIORHUB_ROLE': 'avocat'}, {})
        self.assertIn('copie(s) de discussions supprimées encore présente(s) dans Open WebUI', html)
        from agent import discussions56109 as D
        from datetime import datetime, timedelta, timezone
        self.o.panne = False
        self.assertEqual(D.purger_corbeille(self.d, datetime.now(timezone.utc) + timedelta(days=60)), 1)
        self.d.db.execute("UPDATE jobs SET not_before=NULL WHERE kind=?", (M.TRAVAIL,))
        self.d.db.commit()
        self.copier()
        dediee = next(l['chat_id'] for l in self.file() if l['cible'] == 'dediee')
        self.assertEqual(self.o.messages(dediee), {})
        self.assertEqual(M.a_retirer(self.d, DURAND[0]), 0)

    def test_mise_en_file_dans_la_transaction_sans_validation_anticipee(self):
        self.d.db.execute('DROP TABLE IF EXISTS %s' % M.TABLE)
        self.d.db.commit()
        self.d.db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,job_id,created,updated) "
                          "VALUES('fil-essai-c','assistant','x','done','[]',NULL,'x','x')")
        self.assertTrue(self.d.db.in_transaction)

        def interdit(*a, **k):   # executescript validerait la transaction de la réponse (point de sauvegarde perdu)
            raise AssertionError('executescript dans la transaction de l’appelant')
        with patch.object(type(self.d.db), 'executescript', interdit):
            jid = M.mettre_en_file(self.d, DURAND[0], 'fil-essai-c', 1, 2, '', 'assistant')
            from agent import openwebui_liens56113 as L, openwebui_comptes56113 as OC
            L.ensure_schema(self.d)
            OC.ensure_schema(self.d)
        self.assertIsNotNone(jid)
        self.assertTrue(self.d.db.in_transaction)                                  # rien n'a été validé en route (point de sauvegarde gardé)
        self.d.db.rollback()
        self.assertIsNone(self.d.db.execute("SELECT 1 FROM assistant_messages WHERE thread_id='fil-essai-c'").fetchone())


class Reglage(Base):
    def test_reglage_reserve_a_l_administrateur(self):
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56113/openwebui/miroir/reglage'))
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56113/openwebui/miroir/reglage'))
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56113/openwebui/miroir/reessayer'))
        self.assertTrue(M.actif(self.d))                                          # activé par défaut
        out = M.regler(self.d, ('cabinet', 'administrateur'), {'actif': False, 'cle': 'cle-essai-reglage-1'})
        self.assertFalse(out['actif'])
        self.assertFalse(M.actif(self.d))
        html = CV.carte_admin_html(self.d, T.PREFIX)
        self.assertIn('data-api="m56113/openwebui/miroir/reglage"', html)
        self.assertNotIn(' style=', html)


if __name__ == '__main__':
    import unittest
    unittest.main()

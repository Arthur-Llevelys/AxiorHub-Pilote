"""5.6.117 (lot G) : page Courriels — « Classer automatiquement » (règles dans l'ordre, aperçu sans écriture, application, rattachement),
« Derniers classements » et annulation, suivi de « Répondre par IA », barre et volets (fichiers servis, traductions), export déclaré.

Application réelle (WSGI) et vraie ``Mailbox`` branchée sur le faux serveur IMAP ``faux_imap56106`` (journal de chaque commande, aucun
réseau, données fictives example.test, dossiers DOS-001 à DOS-003). Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from agent import classement56117 as G
from agent.common import Stop
from agent.messages5697 import cle_canonique
from faux_imap56106 import message, mutf7
from test_v56106_liste import Base as Base56106

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('maitre', 'avocat')
MATTERS = [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND', 'references': ['DOS-001'], 'aliases': ['DURAND'],
            'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]},
           {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'],
            'correspondents': [{'email': 'martin@example.test', 'role': 'client'}]},
           {'id': 'DOS-003', 'client_name': 'ZORVAL', 'path': '/Dossiers/ZORVAL', 'references': ['DOS-003'], 'aliases': ['ZORVAL'],
            'correspondents': [{'email': 'zorval@example.test', 'role': 'client'}, {'email': 'martin@example.test', 'role': 'expert'}]}]
NEUTRE = 'Bonjour Maître, message fictif sans référence.'


def _brut(n, objet, expediteur, corps=NEUTRE, refs=''):
    b = message(n, objet=objet, expediteur=expediteur, corps=corps)
    if refs:
        b = b.replace(b'MIME-Version: 1.0', ('In-Reply-To: %s\r\nReferences: %s\r\nMIME-Version: 1.0' % (refs, refs)).encode())
    return b


class Base(Base56106):
    def setUp(self):
        super().setUp()
        from agent.common import private_json
        private_json(self.f.matter_file, MATTERS)
        self.s.boites['INBOX']['uids'].clear()          # boîte de cet essai : courriels choisis un par un
        self.s.boites['INBOX']['suivant'] = 1
        self.u = {}
        for cle, n, objet, exp, corps, refs in (
                ('correspondant', 101, 'Pièces demandées', 'Durand <durand@example.test>', NEUTRE, ''),
                ('reference', 102, 'Calendrier DOS-002 — suite', 'Greffe <greffe@example.test>', NEUTRE, ''),
                ('proposition', 103, 'Question sur le bail', 'Kervilac <kervilac@example.test>', 'Au sujet du dossier DOS-003, une question.', ''),
                ('rien', 104, 'Lettre d’information', 'Orlandec <orlandec@example.test>', NEUTRE, ''),
                ('contradiction', 105, 'Relance DOS-002', 'Durand <durand@example.test>', NEUTRE, ''),
                ('ambigu', 106, 'Expertise', 'Martin <martin@example.test>', NEUTRE, ''),
                ('fil', 107, 'RE: échange', 'Orlandec <orlandec@example.test>', NEUTRE, '<l106-900@example.test>')):
            self.u[cle] = str(self.s.ajouter('INBOX', _brut(n, objet, exp, corps, refs), {'\\Seen'}))

    def apercu(self, cles, acteur=ADMIN, **extra):
        corps = {'dossier': '', 'uidvalidity': self.validite, 'items': [{'uid': self.u[c]} for c in cles]}
        corps.update(extra)
        return {x['uid']: x for x in G.apercu(self.desk, acteur, corps)['lignes']}

    def appliquer(self, lignes, cle='g117-essai-0001', acteur=ADMIN, uidvalidity=None):
        corps = {'dossier': '', 'uidvalidity': self.validite if uidvalidity is None else uidvalidity, 'cle': cle,
                 'lignes': [{'uid': self.u[c], 'matter': m, 'theme': t} for c, m, t in lignes]}
        return G.appliquer(self.desk, acteur, corps, acteur[0])

    def ecritures(self):
        return [c for c in self.s.journal if (c[0] == 'UID' and c[1] in ('MOVE', 'COPY', 'STORE', 'EXPUNGE')) or c[0] in ('CREATE', 'DELETE', 'RENAME')]

    def sous_dossier(self, matter):
        return next(n for n in self.s.boites if n.startswith('Dossiers clients/') and n.endswith(matter))


class Determination(Base):
    def test_G4_regles_dans_l_ordre_et_confiance(self):
        l = self.apercu(['correspondant', 'reference', 'proposition', 'rien', 'contradiction', 'ambigu'])
        x = l[self.u['correspondant']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-001', 'sure', True))
        self.assertIn('correspondant', x['raison'])
        self.assertEqual(x['sous_dossier'], 'Dossiers clients › DURAND - DOS-001')
        self.assertTrue(x['a_creer'])
        x = l[self.u['reference']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-002', 'sure', True))
        self.assertIn('référence', x['raison'])
        x = l[self.u['proposition']]                              # 5.6.127 (lot RC) : numéro du dossier dans le texte : sûr
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-003', 'sure', True))
        self.assertIn('numéro', x['raison'])
        with patch('agent.rattachement56127.regle_numeros', return_value=(set(), '')):   # sans la règle « numéro » : proposition, jamais cochée
            x = self.apercu(['proposition'])[self.u['proposition']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-003', 'probable', False))
        x = l[self.u['rien']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('', 'aucune', False))
        x = l[self.u['contradiction']]                            # correspondant de DOS-001, référence DOS-002 dans l'objet : à confirmer
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-001', 'probable', False))
        self.assertIn('autre dossier', x['raison'])
        x = l[self.u['ambigu']]                                   # correspondant de deux dossiers : la proposition (règle 4) est à confirmer
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-002', 'probable', False))
        self.assertEqual([c['id'] for c in x['candidats']], ['DOS-002', 'DOS-003'])
        with patch('agent.classement56117._proposition', return_value=(set(), '')):   # sans proposition : à choisir parmi les deux
            x = self.apercu(['ambigu'])[self.u['ambigu']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('', 'aucune', False))
        self.assertEqual([c['id'] for c in x['candidats']], ['DOS-002', 'DOS-003'])

    def test_G4_fil_deja_classe_l_emporte(self):
        self.desk.db.execute("INSERT INTO portfolio_mail_links VALUES ('i1','" + 'a' * 64 + "','<l106-900@example.test>','','INBOX','1','DOS-003',100,"
                             "'certain','confirmation_avocat','x@example.test','[]','2026-11-02','confirmed','2026-11-02')")
        self.desk.db.commit()
        x = self.apercu(['fil'])[self.u['fil']]
        self.assertEqual((x['matter'], x['confiance'], x['coche']), ('DOS-003', 'sure', True))
        self.assertIn('fil', x['raison'])

    def test_G4_apercu_n_ecrit_rien_et_respecte_les_dossiers_reserves(self):
        avant = self.desk.db.total_changes
        self.apercu(['correspondant', 'reference'])
        self.assertEqual(self.ecritures(), [])
        self.assertEqual(self.desk.db.total_changes, avant)
        with patch('agent.acces_courriel56100.masques', return_value=frozenset({'DOS-001'})):
            x = self.apercu(['correspondant'])[self.u['correspondant']]
        self.assertEqual(x['matter'], '')                         # dossier réservé : jamais proposé ni nommé
        self.assertNotIn('DOS-001', json.dumps(x))

    def test_G4_uidvalidity_changee_et_absent(self):
        with self.assertRaises(Stop) as ctx:
            self.apercu(['correspondant'], uidvalidity='999')
        self.assertEqual(str(ctx.exception), 'boite_reindexee')
        corps = {'dossier': '', 'uidvalidity': self.validite, 'items': [{'uid': '987'}]}
        self.assertEqual(G.apercu(self.desk, ADMIN, corps)['lignes'][0]['etat'], 'introuvable')
        with self.assertRaises(Stop):
            G.apercu(self.desk, ADMIN, {'items': [{'uid': str(n)} for n in range(1, 52)]})   # 50 au plus

    def test_G4_theme_du_cabinet(self):
        G.regler_themes(self.desk, ADMIN, {'revision': 0, 'themes': [{'nom': 'Procédure', 'mots': ['calendrier', 'audience']},
                                                                     {'nom': 'Correspondances', 'mots': ['pièces']}]})
        l = self.apercu(['reference', 'correspondant'])
        self.assertEqual(l[self.u['reference']]['theme'], 'Procédure')
        self.assertEqual(l[self.u['reference']]['cible_lisible'], 'Dossiers clients › MARTIN - DOS-002 › Procédure')
        self.assertEqual(l[self.u['correspondant']]['theme'], 'Correspondances')


class Application(Base):
    def test_G4_classer_deplace_rattache_et_journalise(self):
        out = self.appliquer([('correspondant', 'DOS-001', ''), ('contradiction', 'DOS-001', ''), ('reference', 'DOS-002', '')])
        self.assertEqual(out['classes'], 3)
        self.assertEqual(out['echecs'], [])
        self.assertIn('3 courriels classés', out['message'])
        sd1, sd2 = self.sous_dossier('DOS-001'), self.sous_dossier('DOS-002')
        self.assertEqual(len(self.s.boites[sd1]['uids']), 2)
        self.assertEqual(len(self.s.boites[sd2]['uids']), 1)
        for c in ('correspondant', 'contradiction', 'reference'):
            self.assertNotIn(int(self.u[c]), self.s.boites['INBOX']['uids'])
        self.assertEqual(len(self.commandes('MOVE')), 2)          # une commande par sous-dossier
        # rattachement au dossier, à la nouvelle place du courriel (nouvelle clé), retrouvé par son Message-ID
        uid = str(min(self.s.boites[sd1]['uids']))
        cle = cle_canonique('cabinet@mail.example.test', sd1, self.s.boites[sd1]['validite'], uid)
        lien = self.desk.db.execute('SELECT matter, status, source FROM portfolio_mail_links WHERE mail_key=?', (cle,)).fetchone()
        self.assertEqual(tuple(lien), ('DOS-001', 'confirmed', 'classement_automatique'))
        from agent.messages5697 import dossiers_par_cle
        self.assertEqual(dossiers_par_cle(self.desk, [cle])[cle], frozenset({'DOS-001'}))
        lot = self.desk.db.execute('SELECT * FROM classement56117_lots WHERE id=?', (out['lot'],)).fetchone()
        self.assertEqual((lot['compte'], lot['classes'], lot['origine'], lot['etat']), ('cabinet', 3, 'INBOX', 'classe'))
        els = self.desk.db.execute('SELECT * FROM classement56117_elements WHERE lot=? ORDER BY rang', (out['lot'],)).fetchall()
        self.assertEqual({e['origine'] for e in els}, {'INBOX'})
        self.assertEqual({e['cible'] for e in els}, {sd1, sd2})
        raisons = {e['message_id']: e['raison'] for e in els}
        self.assertIn('correspondant rattaché à ce dossier', raisons.values())
        self.assertTrue(any(r.startswith('confirmé par l’avocat') for r in raisons.values()), raisons)   # cas « à confirmer » validé par l'avocat
        crees = {r['nom_imap'] for r in self.desk.db.execute('SELECT nom_imap FROM classement56117_dossiers WHERE lot=?', (out['lot'],))}
        self.assertEqual(crees, {sd1, sd2})

    def test_G4_idempotence_et_boite_reindexee(self):
        a = self.appliquer([('correspondant', 'DOS-001', '')], cle='g117-idem-0001')
        b = self.appliquer([('correspondant', 'DOS-001', '')], cle='g117-idem-0001')
        self.assertEqual(a, b)
        self.assertEqual(len(self.commandes('MOVE')), 1)
        with self.assertRaises(Stop) as ctx:
            self.appliquer([('reference', 'DOS-002', '')], cle='g117-idem-0001')
        self.assertEqual(str(ctx.exception), 'cle_idempotence_deja_utilisee')
        with self.assertRaises(Stop) as ctx:
            self.appliquer([('reference', 'DOS-002', '')], cle='g117-idem-0002', uidvalidity='999')
        self.assertEqual(str(ctx.exception), 'boite_reindexee')
        self.assertEqual(len(self.commandes('MOVE')), 1)
        with self.assertRaises(Stop) as ctx:
            self.appliquer([('reference', '', '')], cle='g117-idem-0003')
        self.assertEqual(str(ctx.exception), 'dossier_a_choisir')
        with patch('agent.acces_courriel56100.masques', return_value=frozenset({'DOS-002'})):
            with self.assertRaises(Stop) as ctx:
                self.appliquer([('reference', 'DOS-002', '')], cle='g117-idem-0004')
        self.assertEqual(str(ctx.exception), 'introuvable')

    def test_G4_fonctionne_ia_en_pause_et_theme_cree(self):
        self.desk.setting('missions567:pause', True)
        G.regler_themes(self.desk, ADMIN, {'revision': 0, 'themes': [{'nom': 'Procédure', 'mots': ['calendrier']}]})
        out = self.appliquer([('reference', 'DOS-002', 'Procédure')])
        self.assertEqual(out['classes'], 1)
        cible = self.sous_dossier('DOS-002') + '/' + mutf7('Procédure')   # nom IMAP en UTF-7 modifié
        self.assertIn(cible, self.s.boites)
        self.assertEqual(len(self.s.boites[cible]['uids']), 1)
        with self.assertRaises(Stop) as ctx:
            self.appliquer([('correspondant', 'DOS-001', 'Inconnu')], cle='g117-theme-0002')
        self.assertEqual(str(ctx.exception), 'theme_inconnu')

    def test_G4_registre_des_affaires_rattache_puis_reconnu(self):
        maintenant = datetime.now(timezone.utc).isoformat()
        from agent import dossiers5697
        dossiers5697.ensure_schema(self.desk)
        self.desk.db.execute("INSERT INTO dossiers5697(id,cabinet_id,ref,ref_norm,titre,cree_le,modifie_le) VALUES('DOS-001','cabinet','DOS-001','DOS-001','DURAND',?,?)",
                             (maintenant, maintenant))
        self.desk.db.commit()
        out = self.appliquer([('correspondant', 'DOS-001', '')])
        el = self.desk.db.execute('SELECT * FROM classement56117_elements WHERE lot=?', (out['lot'],)).fetchone()
        self.assertTrue(el['lien_registre'].startswith('mid:'))
        row = self.desk.db.execute('SELECT dossier_id, provenance, boite FROM message_dossier5697 WHERE message_ref=?', (el['lien_registre'],)).fetchone()
        self.assertEqual(tuple(row), ('DOS-001', 'detecte', self.sous_dossier('DOS-001')))
        G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-reg1'}, 'cabinet')
        self.assertIsNone(self.desk.db.execute('SELECT 1 FROM message_dossier5697 WHERE message_ref=?', (el['lien_registre'],)).fetchone())
        journal = [r['action'] for r in self.desk.db.execute('SELECT action FROM dossier_journal5697 WHERE dossier_id=? ORDER BY id', ('DOS-001',))]
        self.assertEqual(journal[-2:], ['courriel_classe', 'courriel_declasse'])


class Annulation(Base):
    def test_G5_annuler_remet_retire_et_supprime_le_sous_dossier_vide(self):
        out = self.appliquer([('correspondant', 'DOS-001', ''), ('reference', 'DOS-002', '')])
        sd1 = self.sous_dossier('DOS-001')
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM portfolio_mail_links WHERE source='classement_automatique'").fetchone()[0], 2)
        res = G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-0001'}, 'cabinet')
        self.assertEqual((res['remis'], res['non_touches'], res['etat']), (2, [], 'annule'))
        self.assertEqual(len(self.s.boites['INBOX']['uids']), 7)
        self.assertNotIn(sd1, self.s.boites)                      # créé par ce lot et resté vide : supprimé
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM portfolio_mail_links WHERE source='classement_automatique'").fetchone()[0], 0)
        self.assertIsNone(self.desk.db.execute("SELECT 1 FROM boite56106_sous_dossiers WHERE matter_id='DOS-001'").fetchone())
        self.assertIn('Dossiers clients', self.s.boites)          # le parent commun n'est jamais supprimé
        self.assertEqual(self.desk.db.execute('SELECT etat FROM classement56117_lots WHERE id=?', (out['lot'],)).fetchone()[0], 'annule')
        self.assertEqual({r[0] for r in self.desk.db.execute('SELECT etat FROM classement56117_elements WHERE lot=?', (out['lot'],))}, {'annule'})
        # rejouer la même demande : même reçu, aucun second effet ; nouvelle demande : « déjà annulé »
        moves = len(self.commandes('MOVE'))
        self.assertEqual(G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-0001'}, 'cabinet'), res)
        self.assertIn('déjà été annulé', G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-0002'}, 'cabinet')['message'])
        self.assertEqual(len(self.commandes('MOVE')), moves)

    def test_G5_courriel_deplace_depuis_ailleurs_non_touche_et_sous_dossier_garde(self):
        out = self.appliquer([('correspondant', 'DOS-001', ''), ('contradiction', 'DOS-001', '')])
        sd1 = self.sous_dossier('DOS-001')
        boite = self.s.boites[sd1]['uids']
        parti = min(boite)
        self.s.ajouter('Archives', boite.pop(parti)[1], {'\\Seen'})   # l'avocat l'a déplacé lui-même ailleurs
        self.s.ajouter(sd1, _brut(130, 'Autre courriel', 'Durand <durand@example.test>'), {'\\Seen'})   # arrivé depuis dans le sous-dossier
        res = G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-0003'}, 'cabinet')
        self.assertEqual(res['remis'], 1)
        self.assertEqual(len(res['non_touches']), 1)
        self.assertIn('non touché', res['non_touches'][0]['motif'])
        self.assertIn('non touché', res['message'])
        self.assertEqual(len(self.s.boites['Archives']['uids']), 1)   # rien n'a bougé là-bas
        self.assertIn(sd1, self.s.boites)                          # non vide : gardé
        self.assertEqual(res['sous_dossiers_gardes'], ['Dossiers clients › DURAND - DOS-001'])
        self.assertEqual(res['etat'], 'annule_en_partie')

    def test_G5_lot_d_une_autre_personne_et_lot_trop_ancien(self):
        out = self.appliquer([('correspondant', 'DOS-001', '')])
        with self.assertRaises(Stop) as ctx:
            G.annuler(self.desk, AVOCAT, {'lot': out['lot'], 'cle': 'g117-annul-0004'}, 'maitre')
        self.assertEqual(str(ctx.exception), 'introuvable')
        self.assertEqual(G.classements(self.desk, AVOCAT)['lots'], [])
        vieux = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat(timespec='seconds')
        self.desk.db.execute('UPDATE classement56117_lots SET cree_le=? WHERE id=?', (vieux, out['lot']))
        self.desk.db.commit()
        with self.assertRaises(Stop) as ctx:
            G.annuler(self.desk, ADMIN, {'lot': out['lot'], 'cle': 'g117-annul-0005'}, 'cabinet')
        self.assertEqual(str(ctx.exception), 'classement_trop_ancien')
        self.assertEqual(G.classements(self.desk, ADMIN)['lots'], [])   # plus proposé…
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM classement56117_elements WHERE lot=?', (out['lot'],)).fetchone()[0], 1)   # …journal gardé

    def test_G5_derniers_classements_d_ou_vers_ou(self):
        out = self.appliquer([('correspondant', 'DOS-001', '')])
        lots = G.classements(self.desk, ADMIN)['lots']
        self.assertEqual([l['id'] for l in lots], [out['lot']])
        el = lots[0]['elements'][0]
        self.assertEqual((el['origine'], el['cible'], el['etat'], el['objet']), ('INBOX', self.sous_dossier('DOS-001'), 'classe', 'Pièces demandées'))
        self.assertTrue(lots[0]['annulable'])
        with patch('agent.acces_courriel56100.masques', return_value=frozenset({'DOS-001'})):
            el = G.classements(self.desk, ADMIN)['lots'][0]['elements'][0]
        self.assertEqual((el['objet'], el['dossier'], el['reserve']), ('', '', True))   # dossier devenu réservé : ni objet ni dossier


class Suivi(Base):
    def test_G3_etat_des_brouillons_demandes(self):
        cle = cle_canonique('cabinet@mail.example.test', 'INBOX', self.validite, self.u['correspondant'])
        ids = []
        for statut, resultat in (('pending', None), ('done', {'projet_prepare': True, 'depot_autorise': True}), ('done', {'projet_prepare': False}),
                                 ('suspended', None), ('error', {'erreur': 'x'})):
            cur = self.desk.db.execute('INSERT INTO jobs(kind,args,status,created,result) VALUES(?,?,?,?,?)',
                                       ('prepare_reply', json.dumps({'key': cle}), statut, '2026-12-04', json.dumps(resultat) if resultat else None))
            ids.append(cur.lastrowid)
        autre = self.desk.db.execute('INSERT INTO jobs(kind,args,status,created) VALUES(?,?,?,?)', ('index', '{}', 'done', '2026-12-04')).lastrowid
        self.desk.db.commit()
        out = G.suivi(self.desk, ADMIN, ','.join(str(i) for i in ids + [autre]))
        self.assertEqual([t['etat'] for t in out['travaux']], ['en_cours', 'pret', 'a_decider', 'attente', 'echec'])
        self.assertIn('À relire', out['travaux'][1]['libelle'])
        with patch('agent.acces_courriel56100.masques', return_value=frozenset({'DOS-001'})), \
                patch('agent.acces_courriel56100.dossiers', side_effect=lambda d, cles: {c: frozenset({'DOS-001'}) for c in cles}):
            self.assertEqual(G.suivi(self.desk, ADMIN, str(ids[0]))['travaux'], [])   # courriel réservé : rien n'est dit


class RoutesEtPage(Base):
    def test_G_routes_roles_csrf_no_store(self):
        from agent.standalone_auth import allowed
        self.assertTrue(allowed('avocat', 'POST', '/api440/m56117/courriels/classer/appliquer'))
        self.assertTrue(allowed('avocat', 'POST', '/api440/m56117/courriels/classements/annuler'))
        self.assertFalse(allowed('assistant', 'POST', '/api440/m56117/courriels/classer/apercu'))
        self.assertFalse(allowed('avocat', 'POST', '/api440/m56117/courriels/inconnue'))
        self.assertFalse(G.allowed('assistant', 'GET', 'm56117/courriels/classements'))
        r = self.call('/api440/m56117/courriels/classer/apercu', 'POST', {'uidvalidity': self.validite, 'items': [{'uid': self.u['reference']}]})
        self.assertEqual(r['status'], '200 OK', r['body'][:300])
        self.assertIn('private, no-store', r['headers'].get('Cache-Control', ''))
        self.assertEqual(r['json']['lignes'][0]['matter'], 'DOS-002')
        r = self.call('/api440/m56117/courriels/classer/appliquer', 'POST', {'uidvalidity': self.validite, 'cle': 'g117-route-0001',
                                                                            'lignes': [{'uid': self.u['reference'], 'matter': 'DOS-002'}]}, csrf=False)
        self.assertTrue(r['status'].startswith('403'), r['status'])
        self.assertEqual(self.commandes('MOVE'), [])
        r = self.call('/api440/m56117/courriels/classer/appliquer', 'POST', {'uidvalidity': '999', 'cle': 'g117-route-0002',
                                                                            'lignes': [{'uid': self.u['reference'], 'matter': 'DOS-002'}]})
        self.assertTrue(r['status'].startswith('409'), r['status'])
        self.assertNotIn('_', r['json']['message'])                # message en clair, jamais le code
        r = self.call('/api440/m56117/courriels/classements')
        self.assertEqual(r['json']['lots'], [])

    def test_G_themes_reserves_a_l_administrateur_et_revision(self):
        with self.assertRaises(Stop) as ctx:
            G.regler_themes(self.desk, AVOCAT, {'revision': 0, 'themes': []})
        self.assertEqual(str(ctx.exception), 'reglage_reserve_administrateur')
        out = G.regler_themes(self.desk, ADMIN, {'revision': 0, 'themes': [{'nom': 'Procédure', 'mots': ['audience']}]})
        self.assertEqual(out['revision'], 1)
        with self.assertRaises(Stop) as ctx:
            G.regler_themes(self.desk, ADMIN, {'revision': 0, 'themes': []})
        self.assertEqual(str(ctx.exception), 'revision_perimee')
        with self.assertRaises(Stop):
            G.regler_themes(self.desk, ADMIN, {'revision': 1, 'themes': [{'nom': 'Sans mot', 'mots': []}]})
        self.assertEqual(G.themes(self.desk)['themes'], [{'nom': 'Procédure', 'mots': ['audience']}])

    def test_G1_page_charge_barre_feuille_et_traductions(self):
        page = self.call('/courriels')['body']
        self.assertIn('/static/v56117-courriels.js', page)
        self.assertIn('/static/v56117-courriels.css', page)
        self.assertLess(page.index('/static/v56116-courriels.js'), page.index('/static/v56117-courriels.js'))
        from agent.web440 import STATIC as SERVIS
        self.assertEqual(SERVIS['/static/v56117-courriels.js'], 'text/javascript')
        self.assertEqual(SERVIS['/static/v56117-courriels.css'], 'text/css')
        from agent.shell501 import BUNDLE
        self.assertNotIn('v56117-courriels.css', BUNDLE)            # feuille chargée par la page (app520.css non régénérée)
        js = (STATIC / 'v56117-courriels.js').read_text(encoding='utf-8')
        for t in ("lib: 'Résumer'", "lib: 'Répondre par IA'", "lib: 'Classer automatiquement'", "'aria-disabled': 'true'", 'm5670/courriels/traiter',
                  "window.axh56106lecteur.resumer()", "'Derniers classements…'", 'classements/annuler'):
            self.assertIn(t, js)
        self.assertNotIn('innerHTML', js)
        from agent import ecrans5632 as E
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            for k in ('Résumer', 'Répondre par IA', 'Classer automatiquement', 'Derniers classements…', 'Classer auto', 'Répondre IA'):
                self.assertIn(k, table, (lang, k))
        css = (STATIC / 'v56117-courriels.css').read_text(encoding='utf-8')
        self.assertIn('.c5670-traiter{display:none!important}', css)
        self.assertIn(':root[data-theme="dark"]', css)
        lect = (STATIC / 'v56106-lecteur.js').read_text(encoding='utf-8')
        for t in ("'Enregistrer en note'", 'm56113/notes/creer', "'Échéances'", "'Dossiers concernés'", "'Points à traiter'"):
            self.assertIn(t, lect)

    def test_G_export_declare(self):
        from agent import export5688
        self.assertIn('classement56117', export5688.MODULES_DECLARANTS)
        tables = {t[2] for t in export5688.tables_exportees()}
        for t in ('classement56117_lots', 'classement56117_elements', 'classement56117_dossiers'):
            self.assertIn(t, tables)
            self.assertTrue(self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone())


if __name__ == '__main__':
    unittest.main()

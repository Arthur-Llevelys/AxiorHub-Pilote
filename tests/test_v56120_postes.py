"""5.6.120 (lot PV2) : plusieurs postes sans serveur Linux — compléments de la synchronisation 5.6.108.

Deux, trois ou quatre postes simulés dans le même processus (un dossier d'état par poste, harnais ``test_v56108_sync``), transport réel de la
liaison sur 127.0.0.1 (ports choisis par le système) ; toute résolution de nom hors de 127.0.0.1, localhost et ::1 est bloquée ; aucun service
réel contacté. Données fictives (DURAND, MARTIN, BERNARD, ZORVAL, KERVILAC, DOS-001, example.test).

Cas couverts : fusion des champs distincts, conflit sur le même champ (et champ sensible, suppression contre modification), droit refusé à la
réception (rôles publiés par l'autorité, jamais pris par un poste lui-même), bascule vers l'autorité de secours (journalisée, refusée sans
désignation, confirmation ni motif, refusée si forgée), remplacement d'un poste perdu, coupure puis reprise (poste éteint, échange coupé en plein
lot), horloges décalées, temps passés et contacts partagés, numérotation des factures refusée en mode plusieurs postes, sauvegarde sur disque
externe ou NAS sans suppression, plage VPN sur décision de l'administrateur, recommandation de chiffrement du disque (non bloquante), seul
détenteur et détenteurs d'une copie, compatibilité avec un poste plus ancien.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent import sync56108 as S, sync56108_objets as O, sync56120_postes as P, sync56120_domaines as DM, dossiers5697 as D
from agent import liaison56103 as L, stockage5688 as ST, sync56108_web as W, crm5636, time500
from agent.common import Stop
from test_v56108_sync import Poste, relier, appairer, ADMIN
from test_v56108_sync_objets import tache

_GETADDRINFO = socket.getaddrinfo
SONDE_REELLE = P._sonder   # la sonde réelle ; les essais la remplacent par défaut (aucun appel au système)
LOCAUX = ('127.0.0.1', 'localhost', '::1')


def _resolution_locale(hote, *args, **kwargs):
    """Toute résolution de nom hors de la boucle locale est refusée (aucun service réel, aucune requête DNS)."""
    nom = hote.decode('ascii', 'replace') if isinstance(hote, bytes) else hote
    if nom not in LOCAUX and nom not in (None, ''):
        raise socket.gaierror('résolution bloquée pendant les essais : %s' % nom)
    return _GETADDRINFO(hote, *args, **kwargs)


class Base(unittest.TestCase):
    def setUp(self):
        garde = patch('socket.getaddrinfo', _resolution_locale)
        garde.start()
        self.addCleanup(garde.stop)
        sonde = patch.object(P, '_sonder', lambda chemin: {'etat': 'chiffre', 'methode': 'BitLocker'})
        sonde.start()
        self.addCleanup(sonde.stop)
        P._CHIFFREMENT.clear()
        self.addCleanup(P._CHIFFREMENT.clear)

    def partager(self, poste, titre='Bail commercial ZORVAL', ref='ZOR-001', **extra):
        lid = poste.dossier(titre, ref, **extra)
        S.partager_dossier(poste.desk, lid)
        return lid, poste.objet('dossier', lid)['objet']

    @staticmethod
    def fiche(poste, lid):
        return D.lire(poste.desk, ADMIN, lid)

    def modifier(self, poste, lid, champs, cle):
        D.modifier(poste.desk, ADMIN, lid, self.fiche(poste, lid)['version'], champs, cle)

    @staticmethod
    def derniere_op(poste, objet):
        r = poste.desk.db.execute('SELECT brut FROM sync56108_operations WHERE objet=? ORDER BY rang DESC LIMIT 1', (objet,)).fetchone()
        return json.loads(r[0])


# ------------------------------------------------------------------------------------------------ étape 2 : fusion et conflits
class PV2Fusion(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, self.a, self.b)

    def test_PV2_fusion_des_champs_distincts_d_un_dossier_puis_cloture_par_la_modification_suivante(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        self.modifier(self.a, lid, {'rg': '26/00001'}, 'cle-fusion-a-0001')
        self.modifier(self.b, lb, {'juridiction': 'Tribunal judiciaire de Valbrune'}, 'cle-fusion-b-0001')
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()                                                     # B envoie sa version à A puis reçoit celle de A
        for p, l in ((self.a, lid), (self.b, lb)):
            f = self.fiche(p, l)
            self.assertEqual((f['rg'], f['juridiction']), ('26/00001', 'Tribunal judiciaire de Valbrune'), p.nom)
            self.assertEqual(len(S.tetes(p.desk, gid)), 2, p.nom)       # deux versions gardées, aucune perdue
            self.assertFalse(p.objet('dossier', l)['conflit'], p.nom)    # aucun conflit à trancher
            r = p.desk.db.execute('SELECT fusionnable, champs FROM sync56120_fusions WHERE objet=?', (gid,)).fetchone()
            self.assertEqual((r[0], sorted(json.loads(r[1]))), (1, ['juridiction', 'rg']), p.nom)
        self.assertEqual(S.journaliser(self.a.desk), 0)                  # la fusion n'émet rien (calculée de la même façon partout)
        self.modifier(self.a, lid, {'titre': 'Bail commercial ZORVAL (renouvellement)'}, 'cle-fusion-a-0002')
        S.journaliser(self.a.desk)
        op = self.derniere_op(self.a, gid)
        self.assertEqual(len(op['parents']), 2)                           # la modification suivante référence les deux têtes
        self.b.sync()
        for p, l in ((self.a, lid), (self.b, lb)):
            self.assertEqual(len(S.tetes(p.desk, gid)), 1, p.nom)
            self.assertEqual(self.fiche(p, l)['titre'], 'Bail commercial ZORVAL (renouvellement)')
            self.assertEqual(self.fiche(p, l)['juridiction'], 'Tribunal judiciaire de Valbrune')

    def test_PV2_fusion_puis_nouvelles_modifications_concurrentes_encore_fusionnees(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        self.modifier(self.a, lid, {'rg': '26/00010'}, 'cle-refusion-a-01')
        self.modifier(self.b, lb, {'juridiction': 'Tribunal de Valbrune'}, 'cle-refusion-b-01')
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()                                                     # première fusion automatique
        self.modifier(self.a, lid, {'resume': 'Renouvellement du bail'}, 'cle-refusion-a-02')
        self.modifier(self.b, lb, {'responsable': 'Me MARTIN'}, 'cle-refusion-b-02')
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()                                                     # les deux référencent les têtes fusionnées : ancêtre = leur fusion
        for p, l in ((self.a, lid), (self.b, lb)):
            f = self.fiche(p, l)
            self.assertEqual((f['rg'], f['juridiction'], f['resume'], f['responsable']),
                             ('26/00010', 'Tribunal de Valbrune', 'Renouvellement du bail', 'Me MARTIN'), p.nom)
            self.assertFalse(p.objet('dossier', l)['conflit'], p.nom)

    def test_PV2_tache_recue_modifiee_sur_l_autre_poste_part_en_modification_et_fusionne(self):
        lid, gid = self.partager(self.a)
        tid = tache(self.a, 'Préparer les conclusions', lid)
        self.b.sync()
        tg = self.a.objet('tache', tid)['objet']
        tb = self.b.local(tg)
        self.a.desk.db.execute("UPDATE taches5688 SET etat='en_cours' WHERE task_id=?", (tid,))
        self.a.desk.db.commit()
        self.b.desk.db.execute("UPDATE tasks SET due='2026-12-15' WHERE id=?", (tb,))
        self.b.desk.db.commit()
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.assertEqual(self.derniere_op(self.b, tg)['type'], 'tache.modification')   # avant la 5.6.120 : partait en suppression
        self.b.sync()
        for p, t in ((self.a, tid), (self.b, tb)):
            self.assertEqual(p.desk.db.execute('SELECT due FROM tasks WHERE id=?', (t,)).fetchone()[0], '2026-12-15', p.nom)
            self.assertEqual(p.desk.db.execute('SELECT etat FROM taches5688 WHERE task_id=?', (t,)).fetchone()[0], 'en_cours', p.nom)
            self.assertFalse(p.objet('tache', t)['conflit'], p.nom)

    def test_PV2_meme_champ_des_deux_cotes_conflit_presente_et_resolution_garde_les_champs_distincts(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        self.modifier(self.a, lid, {'titre': 'Version A', 'rg': '26/00002'}, 'cle-conflit-a-01')
        self.modifier(self.b, lb, {'titre': 'Version B', 'juridiction': 'Cour d’appel de Valbrune'}, 'cle-conflit-b-01')
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()
        for p, l in ((self.a, lid), (self.b, lb)):
            self.assertTrue(p.objet('dossier', l)['conflit'], p.nom)    # jamais écrasé en silence
            info = P.info_conflit(p.desk, gid)
            self.assertEqual(info['conflits'], ['titre'], p.nom)
            self.assertEqual(sorted(info['champs']), ['juridiction', 'rg'], p.nom)
        self.assertEqual(self.fiche(self.a, lid)['titre'], 'Version A')  # aucune version choisie à la place de l'avocat
        self.assertEqual(self.fiche(self.b, lb)['titre'], 'Version B')
        html = W._conflits(self.a.desk)
        self.assertIn('Déjà fusionné automatiquement', html)
        choix = next(v['id'] for v in S.versions(self.a.desk, gid) if v['charge']['titre'] == 'Version B')
        S.resoudre(self.a.desk, gid, choix, 'cabinet')
        self.b.sync()
        for p, l in ((self.a, lid), (self.b, lb)):
            f = self.fiche(p, l)
            self.assertEqual((f['titre'], f['rg'], f['juridiction']), ('Version B', '26/00002', 'Cour d’appel de Valbrune'), p.nom)
            self.assertEqual(len(S.tetes(p.desk, gid)), 1, p.nom)

    def test_PV2_champ_sensible_du_dossier_jamais_fusionne(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        self.modifier(self.a, lid, {'client': 'ZORVAL et associés'}, 'cle-sensible-a-1')
        self.modifier(self.b, lb, {'rg': '26/00003'}, 'cle-sensible-b-1')
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()
        self.assertTrue(self.a.objet('dossier', lid)['conflit'])
        self.assertIn('client', P.info_conflit(self.a.desk, gid)['conflits'])

    def test_PV2_suppression_contre_modification_reste_un_conflit_sans_resurrection(self):
        lid, gid = self.partager(self.a)
        tid = tache(self.a, 'Tâche disputée', lid)
        self.b.sync()
        tg = self.a.objet('tache', tid)['objet']
        tb = self.b.local(tg)
        self.a.desk.db.execute('DELETE FROM tasks WHERE id=?', (tid,))
        self.a.desk.db.commit()
        self.b.desk.db.execute("UPDATE tasks SET title='Tâche modifiée hors ligne' WHERE id=?", (tb,))
        self.b.desk.db.commit()
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()
        self.assertEqual(P.info_conflit(self.a.desk, tg)['conflits'], ['supprime'])
        self.assertFalse(self.a.desk.db.execute('SELECT 1 FROM tasks WHERE id=?', (tid,)).fetchone())   # pas recréée en silence
        self.assertTrue(self.b.desk.db.execute('SELECT 1 FROM tasks WHERE id=?', (tb,)).fetchone())    # pas effacée en silence

    def test_PV2_horloges_decalees_meme_fusion_et_meme_conflit(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        avance = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(timespec='seconds')
        retard = '2001-01-01T00:00:00+00:00'
        self.modifier(self.a, lid, {'rg': '26/00004', 'titre': 'Titre de A'}, 'cle-horloge-a-01')
        self.modifier(self.b, lb, {'resume': 'Résumé de B', 'titre': 'Titre de B'}, 'cle-horloge-b-01')
        with patch.object(S, '_maintenant', lambda: retard):
            S.journaliser(self.a.desk)                                   # horloge de A très en retard
        with patch.object(S, '_maintenant', lambda: avance):
            S.journaliser(self.b.desk)                                   # horloge de B en avance de deux jours
        self.b.sync()
        for p, l in ((self.a, lid), (self.b, lb)):
            info = P.info_conflit(p.desk, gid)
            self.assertEqual(info['conflits'], ['titre'], p.nom)        # l'horloge ne départage jamais un même champ
            self.assertEqual(sorted(info['champs']), ['resume', 'rg'], p.nom)
        self.assertEqual(P.calculer_fusion(self.a.desk, gid)['charge'], P.calculer_fusion(self.b.desk, gid)['charge'])


# ------------------------------------------------------------------------------------------------ étape 5 : rôles revérifiés à la réception
class PV2Roles(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Mme MARTIN')
        relier(self, self.a, self.b)
        self.pb = S.personne_locale(self.b.desk)['gid']

    def test_PV2_role_publie_par_l_autorite_droit_refuse_a_la_reception(self):
        lid, gid = self.partager(self.a)
        P.definir_role(self.a.desk, self.pb, 'assistant', 'cabinet')
        self.b.sync()
        esp = S.espace_cabinet(self.b.desk)['id']
        self.assertEqual(P.role_de(self.b.desk, esp, self.pb), 'assistant')
        lb = self.b.local(gid)
        version = self.fiche(self.b, lb)['version']
        with D._transaction(self.b.desk):                               # clôture locale par l'assistante (droits locaux du poste B)
            D.transition_cloture(self.b.desk, ADMIN, lb, version, 'archive', 'cle-role-clot-01')
        avant = self.b.desk.db.execute('SELECT COUNT(*) FROM sync56108_operations').fetchone()[0]
        self.assertEqual(S.journaliser(self.b.desk), 0)                  # jamais transmise : la modification reste locale
        self.assertEqual(self.b.desk.db.execute('SELECT COUNT(*) FROM sync56108_operations').fetchone()[0], avant)
        self.assertEqual(self.b.objet('dossier', lb)['motif'], 'role_insuffisant_partage')
        etat = json.loads(self.b.objet('dossier', lb)['etat'])
        charge = {k: v for k, v in etat.items() if not k.startswith('_')}
        charge['statut'] = 'archive'
        forgee = S._nouvelle_op(self.b.desk, self.b.ident, esp, 'dossier.cloture', gid, S.tetes(self.b.desk, gid), charge)
        with self.assertRaisesRegex(Stop, 'role_refuse'):                 # contournement du contrôle local : refus à la réception
            S.recevoir(self.a.desk, forgee, self.b.ident.id)
        self.assertEqual(self.fiche(self.a, lid)['statut'], 'actif')
        tid = tache(self.b, 'Relancer le greffe', lb)                     # ce que le rôle permet circule normalement
        self.b.sync()
        self.assertTrue(self.a.local(self.b.objet('tache', tid)['objet']))

    def test_PV2_un_poste_ne_s_eleve_jamais_lui_meme(self):
        P.definir_role(self.a.desk, self.pb, 'assistant', 'cabinet')
        self.b.sync()
        esp = S.espace_cabinet(self.b.desk)
        membres = S._membres_actuels(self.b.desk, esp['id'])
        for m in membres:
            for p in m['personnes']:
                p['role'] = 'administrateur'
        charge = P.charge_membres(self.b.desk, esp, membres, esp['version'] + 1)
        forgee = S._nouvelle_op(self.b.desk, self.b.ident, esp['id'], 'espace.membres', esp['id'], [], charge)
        with self.assertRaisesRegex(Stop, 'autorite_requise'):
            S.recevoir(self.a.desk, forgee, self.b.ident.id)
        with self.assertRaisesRegex(Stop, 'autorite_requise'):
            P.definir_role(self.b.desk, self.pb, 'administrateur', 'cabinet')
        self.assertEqual(P.role_de(self.a.desk, esp['id'], self.pb), 'assistant')

    def test_PV2_poste_ancien_rien_de_nouveau_n_est_emis(self):
        self.a.desk.db.execute('UPDATE sync56108_capacites SET domaines=? WHERE poste=?',
                               (json.dumps(['messages', 'dossiers', 'taches', 'agenda', 'documents', 'missions']), self.b.ident.id))
        self.a.desk.db.commit()
        with self.assertRaisesRegex(Stop, 'postes_a_mettre_a_jour'):
            P.definir_role(self.a.desk, self.pb, 'assistant')
        with self.assertRaisesRegex(Stop, 'postes_a_mettre_a_jour'):
            P.designer_secours(self.a.desk, self.b.ident.id)
        esp = S.espace_cabinet(self.a.desk)
        charge = P.charge_membres(self.a.desk, esp, S._membres_actuels(self.a.desk, esp['id']), esp['version'] + 1)
        self.assertNotIn('secours', charge)                                # forme 5.6.108 exacte : un poste ancien la valide
        self.assertTrue(all(set(p) == {'gid', 'nom'} for m in charge['membres'] for p in m['personnes']))
        lid, gid = self.partager(self.a)
        time500.add_manual(self.a.desk, lid, '2026-12-01', 30, 'Lecture du bail', rate='200', author='Me DURAND')
        S.journaliser(self.a.desk)
        self.assertFalse(self.a.desk.db.execute("SELECT 1 FROM sync56108_operations WHERE type LIKE 'temps.%'").fetchone())
        self.assertTrue(self.a.desk.db.execute("SELECT 1 FROM sync56108_capture WHERE genre='temps'").fetchone())   # gardé pour plus tard


# ------------------------------------------------------------------------------------------------ étape 1 : autorité de secours
class PV2Secours(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN'), Poste(self, 'Poste C', 'Me BERNARD')
        relier(self, self.a, self.b, self.c)
        appairer(self.c, self.b)                                         # chaque poste appairé aussi avec le poste de secours
        for p in (self.b, self.c, self.b):
            p.sync()
        self.esp = S.espace_cabinet(self.a.desk)['id']

    def test_PV2_bascule_vers_le_secours_journalisee_puis_adhesion_d_un_poste_neuf(self):
        P.designer_secours(self.a.desk, self.b.ident.id, 'cabinet')
        self.b.sync()
        self.c.sync()
        for p in (self.b, self.c):
            self.assertEqual(P.secours_de(p.desk, self.esp), self.b.ident.id, p.nom)
        self.a.arreter()                                                  # poste autorité perdu
        P.basculer(self.b.desk, 'cabinet', 'Poste autorité volé', True, True)
        self.c.sync()
        for p in (self.b, self.c):
            e = S.espace_cabinet(p.desk)
            self.assertEqual(e['autorite'], self.b.ident.id, p.nom)
            self.assertFalse(S.membre_actif(p.desk, self.esp, self.a.ident.id), p.nom)   # ancien poste autorité retiré
        jb = self.b.desk.db.execute('SELECT sens, motif, par FROM sync56120_bascules').fetchall()
        jc = self.c.desk.db.execute('SELECT sens FROM sync56120_bascules').fetchall()
        self.assertEqual([tuple(r) for r in jb], [('emise', 'Poste autorité volé', 'cabinet')])
        self.assertEqual([r[0] for r in jc], ['recue'])
        self.assertTrue(self.b.desk.db.execute("SELECT 1 FROM audit WHERE action='sync56120_bascule_autorite'").fetchone())
        self.assertTrue(self.c.desk.db.execute("SELECT 1 FROM audit WHERE action='sync56120_bascule_recue'").fetchone())
        d = Poste(self, 'Poste D', 'Me ZORVAL')                           # le nouvel autorité accepte un poste neuf
        S.ouvrir_rejoindre(d.desk, d.personne, 'cabinet')
        d.demarrer()
        appairer(d, self.b)
        d.sync()
        S.accepter_adhesion(self.b.desk, d.ident.id, 'cabinet')
        d.sync()
        self.assertIsNotNone(S.espace_cabinet(d.desk))
        self.assertEqual(S.espace_cabinet(d.desk)['autorite'], self.b.ident.id)
        ancienne = S.signer(self.a.ident, dict(self.derniere_op(self.a, self.esp), id=S.nouvel_id('op'), seq=999))
        with self.assertRaises(Stop):                                     # l'ancien poste autorité ne décide plus rien
            S.recevoir(self.c.desk, ancienne, self.a.ident.id)

    def test_PV2_bascule_refusee_sans_designation_confirmation_ou_motif(self):
        with self.assertRaisesRegex(Stop, 'secours_non_designe'):
            P.basculer(self.c.desk, 'cabinet', 'Poste autorité en panne', True)
        P.designer_secours(self.a.desk, self.b.ident.id, 'cabinet')
        self.b.sync()
        with self.assertRaisesRegex(Stop, 'confirmation_bascule_requise'):
            P.basculer(self.b.desk, 'cabinet', 'Poste autorité en panne', False)
        with self.assertRaisesRegex(Stop, 'motif_bascule_requis'):
            P.basculer(self.b.desk, 'cabinet', '', True)
        self.assertEqual(S.espace_cabinet(self.b.desk)['autorite'], self.a.ident.id)   # rien ne bascule tout seul
        with self.assertRaisesRegex(Stop, 'secours_invalide'):
            P.designer_secours(self.a.desk, self.a.ident.id)

    def test_PV2_bascule_forgee_par_un_poste_non_designe_refusee(self):
        P.designer_secours(self.a.desk, self.b.ident.id, 'cabinet')
        self.c.sync()
        e = dict(S.espace_cabinet(self.c.desk))
        e['autorite'] = self.c.ident.id
        charge = P.charge_membres(self.c.desk, e, S._membres_actuels(self.c.desk, self.esp), e['version'] + P.SAUT_BASCULE, '')
        forgee = S._nouvelle_op(self.c.desk, self.c.ident, self.esp, 'espace.membres', self.esp, [], charge)
        with self.assertRaisesRegex(Stop, 'autorite_requise'):
            S.recevoir(self.b.desk, forgee, self.c.ident.id)
        self.assertEqual(S.espace_cabinet(self.b.desk)['autorite'], self.a.ident.id)

    def test_PV2_remplacer_un_poste_perdu_en_un_geste(self):
        lid, gid = self.partager(self.a)
        self.c.sync()
        neuf = Poste(self, 'Poste C neuf', 'Me BERNARD')
        S.ouvrir_rejoindre(neuf.desk, neuf.personne, 'cabinet')
        neuf.demarrer()
        appairer(neuf, self.a)
        neuf.sync()
        out = P.remplacer_poste(self.a.desk, self.c.ident.id, neuf.ident.id, 'cabinet')
        self.assertTrue(out['controle'])                                   # liste de contrôle des secrets à changer
        neuf.sync()
        self.assertTrue(S.membre_actif(self.a.desk, self.esp, neuf.ident.id))
        self.assertFalse(S.membre_actif(self.a.desk, self.esp, self.c.ident.id))
        self.assertTrue(neuf.local(gid))                                   # le poste neuf reçoit les dossiers partagés
        self.assertEqual(S.a_envoyer(self.a.desk, self.c.ident.id, {}, self.a.ident.id), [])   # l'ancien ne reçoit plus rien


# ------------------------------------------------------------------------------------------------ coupure puis reprise
class PV2Coupure(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, self.a, self.b)

    def test_PV2_poste_eteint_puis_rallume_rien_n_est_perdu(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        self.b.arreter()                                                  # B éteint
        ta = [tache(self.a, 'Tâche de A %d' % i, lid) for i in range(3)]
        bilan = self.a.demarrer().synchroniser(forcer=True)
        self.assertTrue(any('erreur' in v for v in bilan.values()))     # injoignable : noté, rien de perdu
        tb = [tache(self.b, 'Tâche de B %d' % i, lb) for i in range(2)]
        self.b.sync()                                                     # B rallumé
        titres_a = {r[0] for r in self.a.desk.db.execute('SELECT title FROM tasks WHERE matter=?', (lid,))}
        titres_b = {r[0] for r in self.b.desk.db.execute('SELECT title FROM tasks WHERE matter=?', (lb,))}
        attendus = {'Tâche de A 0', 'Tâche de A 1', 'Tâche de A 2', 'Tâche de B 0', 'Tâche de B 1'}
        self.assertEqual(titres_a, attendus)
        self.assertEqual(titres_b, attendus)
        self.assertEqual(len(ta) + len(tb), 5)

    def test_PV2_echange_coupe_en_plein_lot_reprend_sans_doublon(self):
        lid, gid = self.partager(self.a)
        self.b.sync()
        lb = self.b.local(gid)
        for i in range(S.LOT_OPS + 30):
            tache(self.a, 'Diligence %03d' % i, lid)
        S.journaliser(self.a.desk)
        vrai, appels = S.recevoir_lot, []

        def coupe(desk, ops, relaye_par, moi=None):
            appels.append(len(ops))
            if len(appels) == 2:
                raise OSError('réseau coupé')
            return vrai(desk, ops, relaye_par, moi)
        with patch.object(S, 'recevoir_lot', coupe):
            self.b.sync()
        partiel = self.b.desk.db.execute('SELECT COUNT(*) FROM tasks WHERE matter=?', (lb,)).fetchone()[0]
        self.assertEqual(partiel, S.LOT_OPS)
        self.b.sync()                                                     # reprise depuis les curseurs
        self.assertEqual(self.b.desk.db.execute('SELECT COUNT(*) FROM tasks WHERE matter=?', (lb,)).fetchone()[0], S.LOT_OPS + 30)
        self.assertEqual(self.b.desk.db.execute('SELECT COUNT(DISTINCT title) FROM tasks WHERE matter=?', (lb,)).fetchone()[0], S.LOT_OPS + 30)


# ------------------------------------------------------------------------------------------------ étape 3 : temps et numérotation ; étape 4 : contacts
class PV2Domaines(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, self.a, self.b)

    def test_PV2_temps_partages_avec_le_dossier_et_annulation_gardee(self):
        lid, gid = self.partager(self.a)
        t = time500.add_manual(self.a.desk, lid, '2026-12-01', 90, 'Rédaction des conclusions', rate='200', author='Me DURAND')
        self.b.sync()
        lb = self.b.local(gid)
        rows = self.b.desk.db.execute('SELECT * FROM time500_entries WHERE matter=?', (lb,)).fetchall()
        self.assertEqual([(r['minutes'], r['label'], r['author']) for r in rows], [(90, 'Rédaction des conclusions', 'Me DURAND')])
        time500.cancel_entry(self.a.desk, t['entry_id'], 'Saisie en double par erreur')
        self.b.sync()
        self.assertFalse(self.b.desk.db.execute('SELECT 1 FROM time500_entries WHERE matter=?', (lb,)).fetchone())
        garde = self.b.desk.db.execute('SELECT matter, ligne FROM sync56120_temps_annules').fetchone()
        self.assertEqual(garde[0], lb)                                    # copie gardée, jamais une perte
        self.assertEqual(json.loads(garde[1])['minutes'], 90)

    def test_PV2_contacts_publies_fusion_des_champs_et_dossier_reserve_exclu(self):
        DM.publier_contacts(self.a.desk, True, 'cabinet')
        c = crm5636.save(self.a.desk, {'name': 'KERVILAC', 'category': 'partie_adverse', 'email': 'kervilac@example.test'})
        reserve = self.a.dossier('Affaire réservée', 'ZOR-050', confidentialite='reserve', membres=['cabinet'])
        cache = crm5636.save(self.a.desk, {'name': 'ZORVAL', 'category': 'client', 'email': 'zorval@example.test', 'matter': reserve, 'role': 'client'})
        self.b.sync()
        cg = self.a.objet('contact', c['id'])['objet']
        cb = self.b.local(cg)
        self.assertEqual(self.b.desk.db.execute('SELECT name, email FROM contacts5636 WHERE id=?', (cb,)).fetchone()[:], ('KERVILAC', 'kervilac@example.test'))
        self.assertIsNone(self.a.objet('contact', cache['id']))           # contact d'un dossier réservé : jamais partagé
        self.assertFalse(self.b.desk.db.execute("SELECT 1 FROM contacts5636 WHERE name='ZORVAL'").fetchone())
        telephone = ''.join(('0', '1', ' 23', ' 45', ' 67', ' 89'))        # construit à l'exécution (numéro fictif)
        self.a.desk.db.execute('UPDATE contacts5636 SET phone=? WHERE id=?', (telephone, c['id']))
        self.a.desk.db.commit()
        self.b.desk.db.execute("UPDATE contacts5636 SET notes='Avocat adverse : Me BERNARD' WHERE id=?", (cb,))
        self.b.desk.db.commit()
        S.journaliser(self.a.desk)
        S.journaliser(self.b.desk)
        self.b.sync()
        for p, x in ((self.a, c['id']), (self.b, cb)):
            self.assertEqual(p.desk.db.execute('SELECT phone, notes FROM contacts5636 WHERE id=?', (x,)).fetchone()[:],
                             (telephone, 'Avocat adverse : Me BERNARD'), p.nom)


class PV2Numerotation(unittest.TestCase):
    """Décision de l'avocat : factures numérotées par l'outil en ligne ; aucune numérotation locale concurrente entre postes."""

    def setUp(self):
        import test_v5653
        self.f = test_v5653.Billing(methodName='test_brouillon_sans_numero_puis_emission_unique')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_PV2_emission_locale_refusee_en_mode_plusieurs_postes(self):
        from agent import facturation5653 as fact
        d = self.f.invoice()
        with patch.object(P, 'plusieurs_postes', lambda desk: True):
            rapport = fact.check(self.f.desk, 'avocat@example.test', 'avocat', d['id'], persist=False)
            self.assertIn(fact.MESSAGE_PLUSIEURS_POSTES, rapport['avertissements'])
            with self.assertRaisesRegex(Stop, 'numerotation_unique_plusieurs_postes'):
                self.f.approve_issue(d)
            self.assertFalse(self.f.desk.db.execute('SELECT 1 FROM b53_sequences').fetchone())   # aucun numéro consommé
        out = fact.issue(self.f.desk, 'avocat@example.test', 'avocat', d['id'], 'cle-emission-0002')   # poste seul : inchangé
        self.assertTrue(out['number'].startswith('F-'))
        from agent.erreurs5634 import explain
        self.assertIn('outil de facturation en ligne', str(explain('numerotation_unique_plusieurs_postes')))


# ------------------------------------------------------------------------------------------------ ne rien perdre : détenteurs, sauvegarde externe
class PV2Detention(Base):
    def test_PV2_seul_detenteur_et_qui_detient_une_copie(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, a, b)
        lid, gid = self.partager(a)
        a.dossier('Dossier gardé sur A', 'ZOR-002')
        self.assertEqual(P.seul_detenteur(a.desk)['non_partages'], 1)
        self.assertEqual(P.seul_detenteur(a.desk)['sans_copie'], 1)       # partagé, mais aucun autre poste ne l'a encore
        b.sync()
        a.sync()
        self.assertEqual(P.seul_detenteur(a.desk)['sans_copie'], 0)
        self.assertIn(b.ident.id, [d['poste'] for d in P.detenteurs(a.desk, gid)])
        self.assertIn(a.ident.id, [d['poste'] for d in P.detenteurs(b.desk, gid)])   # journal des réceptions de B
        html = W._ne_rien_perdre(a.desk, True)
        self.assertIn('Ce poste est seul à détenir', html)


class PV2Sauvegarde(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axh-pv2-'))
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.cible = self.tmp / 'disque-externe'
        self.cible.mkdir()
        self.archive = self.tmp / 'axiorhub-2026-12-09.axhbak'
        self.archive.write_bytes(b'archive chiffree fictive ' * 1000)

    def _sha(self, p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def test_PV2_disque_externe_copie_relue_et_jamais_de_suppression(self):
        ancienne = self.cible / 'axiorhub-2025-01-01.axhbak'
        ancienne.write_bytes(b'ancienne archive')
        d = ST.Dossier({'chemin': str(self.cible)})
        d.deposer(self.archive, self.archive.stat().st_size, self._sha(self.archive), self.archive.name)
        self.assertEqual(self._sha(self.cible / self.archive.name), self._sha(self.archive))
        self.assertTrue(ancienne.exists())                                 # aucune rétention : rien n'est supprimé
        self.assertFalse(list(self.cible.glob('*.part')))
        d.deposer(self.archive, self.archive.stat().st_size, self._sha(self.archive), self.archive.name)   # même archive : rien à refaire
        autre = self.tmp / 'autre.axhbak'
        autre.write_bytes(b'autre contenu')
        with self.assertRaisesRegex(Stop, 'dossier_sauvegarde_nom_pris'):
            d.deposer(autre, autre.stat().st_size, self._sha(autre), self.archive.name)
        d.essai()
        self.assertTrue((self.cible / 'axiorhub-essai-sauvegarde.txt').exists())
        with self.assertRaisesRegex(Stop, 'dossier_sauvegarde_absent'):
            ST.Dossier({'chemin': str(self.tmp / 'debranche')}).essai()

    def test_PV2_chemin_du_dossier_controle(self):
        with self.assertRaisesRegex(Stop, 'dossier_sauvegarde_invalide'):
            ST.verifier_dossier('Sauvegardes')
        with self.assertRaisesRegex(Stop, 'dossier_sauvegarde_absent'):
            ST.verifier_dossier(str(self.tmp / 'inexistant'))
        etat = self.tmp / 'etat'
        (etat / 'copies').mkdir(parents=True)
        with self.assertRaisesRegex(Stop, 'dossier_sauvegarde_invalide'):
            ST.verifier_dossier(str(etat / 'copies'), str(etat))
        self.assertEqual(ST.verifier_dossier(str(self.cible), str(etat)), str(self.cible))

    def test_PV2_depot_quotidien_sans_retention_distante(self):
        cfg = {'distant': {'type': 'dossier', 'chemin': str(self.cible), 'autorise_par': 'cabinet'}}

        class Bureau:
            c = {'state_dir': str(self.tmp / 'etat')}
        with patch.object(ST, 'retention', side_effect=AssertionError('aucune rétention sur un disque externe')):
            out = ST.deposer(Bureau(), cfg, self.archive, self.archive.stat().st_size, self._sha(self.archive), self.archive.name)
        self.assertTrue(out.startswith('dossier'))


# ------------------------------------------------------------------------------------------------ réseau : VPN ; disque : recommandation
class PV2ReseauEtDisque(Base):
    def test_PV2_plage_vpn_admise_seulement_sur_decision_de_l_administrateur(self):
        a = Poste(self, 'Poste A', 'Me DURAND')
        self.addCleanup(L._VPN.__setitem__, 'actif', False)
        L.rafraichir_vpn(a.desk)
        vpn = '.'.join(('100', '64', '7', '9'))
        with self.assertRaisesRegex(Stop, 'adresse_non_privee'):
            L.verifier_adresse(vpn)
        a.desk.setting(L.REGLAGE_VPN, True)
        self.assertTrue(L.rafraichir_vpn(a.desk))
        self.assertEqual(L.verifier_adresse(vpn), vpn)
        with self.assertRaisesRegex(Stop, 'adresse_non_privee'):          # adresse publique : jamais
            L.verifier_adresse('.'.join(('203', '0', '113', '5')))
        a.desk.setting(L.REGLAGE_VPN, False)
        L.rafraichir_vpn(a.desk)
        with self.assertRaisesRegex(Stop, 'adresse_non_privee'):
            L.verifier_adresse(vpn)

    def test_PV2_chiffrement_du_disque_recommande_jamais_bloquant(self):
        a = Poste(self, 'Poste A', 'Me DURAND')
        with patch.object(P, '_sonder', lambda chemin: {'etat': 'non_chiffre', 'methode': 'BitLocker'}):
            P._CHIFFREMENT.clear()
            self.assertIn('n’est pas chiffré', P.recommandation_chiffrement(a.desk))
            S.creer_espace(a.desk, 'Cabinet ZORVAL', 'Me DURAND', 'cabinet')       # jamais bloquant
            self.assertIn('BitLocker', W._avec_reco(a.desk, 'Espace créé.'))
        with patch.object(P, '_sonder', lambda chemin: {'etat': 'inconnu', 'methode': 'LUKS'}):
            P._CHIFFREMENT.clear()
            self.assertIn('vérifiez', P.recommandation_chiffrement(a.desk))
        P._CHIFFREMENT.clear()
        self.assertEqual(P.recommandation_chiffrement(a.desk), '')

    def test_PV2_sonde_bitlocker_lue_sans_elevation(self):
        P._CHIFFREMENT.clear()
        with patch.object(P.os, 'name', 'nt'), patch.object(P, '_executer', lambda args, delai=8: '2\r\n'):
            self.assertEqual(SONDE_REELLE('C:\\Etat')['etat'], 'non_chiffre')
        with patch.object(P.os, 'name', 'nt'), patch.object(P, '_executer', lambda args, delai=8: '1'):
            self.assertEqual(SONDE_REELLE('C:\\Etat')['etat'], 'chiffre')
        with patch.object(P.os, 'name', 'nt'), patch.object(P, '_executer', lambda args, delai=8: None):
            self.assertEqual(SONDE_REELLE('C:\\Etat')['etat'], 'inconnu')


# ------------------------------------------------------------------------------------------------ écran et droits des routes
class PV2Ecran(Base):
    def test_PV2_routes_reservees_a_l_administrateur(self):
        for route in ('secours', 'basculer', 'remplacer', 'role', 'vpn', 'contacts'):
            self.assertTrue(W.allowed('administrateur', 'POST', 'm56108/sync/' + route), route)
            self.assertFalse(W.allowed('avocat', 'POST', 'm56108/sync/' + route), route)
            self.assertFalse(W.allowed('assistant', 'POST', 'm56108/sync/' + route), route)
        for code in ('secours_invalide', 'postes_a_mettre_a_jour', 'confirmation_bascule_requise', 'motif_bascule_requis', 'secours_non_designe',
                     'role_invalide', 'role_refuse', 'role_insuffisant_partage'):
            self.assertIn(code, W.MESSAGES)

    def test_PV2_rubrique_autorite_secours_et_bascule(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        relier(self, a, b)
        env = {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur', 'REQUEST_METHOD': 'GET'}
        auth = {'origin': 'http://127.0.0.1:8797', 'csrf': 'c' * 40, 'poste': True}
        html = W.section_html(a.desk, auth, '/p', env)
        for texte in ('Ne rien perdre', 'Autorité de l’espace', 'Enregistrer l’autorité de secours', 'Rôles dans l’espace', 'Télétravail et contacts'):
            self.assertIn(texte, html)
        P.designer_secours(a.desk, b.ident.id, 'cabinet')
        b.sync()
        self.assertIn('Basculer l’autorité vers ce poste', W.section_html(b.desk, auth, '/p', env))



if __name__ == '__main__':
    unittest.main()

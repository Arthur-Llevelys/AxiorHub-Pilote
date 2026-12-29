"""5.6.134 (lot AZ) : plan du dossier, file des travaux et base de la conduite. Les mêmes essais tournent sur la base intégrée, et sur PostgreSQL
quand ``AXIORHUB_PG_ESSAI`` donne un serveur d'essai (« hote:port:base:utilisateur:mot_de_passe ») ; sinon ils sont sautés."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent import az134 as A, base134 as B, file134 as F
from agent.common import Stop


class Faux:
    """Le strict nécessaire d'un ``Desk`` pour la base de la conduite."""

    def __init__(self, dossier, cabinet='cab-essai'):
        self.c, self.r = {'state_dir': str(dossier)}, {'cabinet5689:id': cabinet}

    def settings(self, cle, defaut=None):
        return self.r.get(cle, defaut)

    def setting(self, cle, valeur):
        self.r[cle] = json.loads(json.dumps(valeur))

    def now(self):
        return F.maintenant()


def essai_pg():
    v = os.environ.get('AXIORHUB_PG_ESSAI', '')
    if not v:
        return None
    hote, port, base, utilisateur, mdp = v.split(':', 4)
    return {'hote': hote, 'port': int(port), 'base': base, 'utilisateur': utilisateur}, mdp


class Sqlite(unittest.TestCase):
    MOTEUR = 'sqlite'

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.desk = Faux(Path(t.name), 'cab-' + os.urandom(6).hex())
        self.regler()
        self.b = B.ouvrir(self.desk)
        self.addCleanup(self.b.fermer)

    def regler(self):
        B.installer(self.desk, False)

    def autre(self):
        b = B.ouvreur(self.desk)()
        self.addCleanup(b.fermer)
        return b

    def plan(self, dossier='D1', profil='impaye', mode='preparation'):
        with self.b.transaction():
            A.ouvrir_plan(self.b, dossier, profil, mode, 'axiorhub', 'dos-ouvrir')

    def refus(self, code, f, *a, **k):
        with self.assertRaises(Stop) as r:
            f(*a, **k)
        self.assertEqual(str(r.exception), code)

    def prog(self, etape='pieces', dossier='D1', cle='c1', **k):
        return F.programmer(self.b, dossier, etape, 'inventaire', A.sha(cle, dossier, etape), **k)

    # ---------------------------------------------------------------- file
    def test_un_long_travail_garde_sa_place(self):
        self.prog()
        r, _ = F.reserver(self.b, bail=2)
        with F.Battement(B.ouvreur(self.desk), r['id'], r['jeton'], bail=2, pas=0.3) as c:
            time.sleep(3.2)
            autre, perdus = F.reserver(self.autre(), bail=2)
            self.assertIsNone(autre)
            self.assertEqual(perdus, [])
            self.assertFalse(c.perdu.is_set())
        with self.b.transaction():
            F.tenu(self.b, r['id'], r['jeton'])

    def test_une_coupure_reprend_puis_echoue_avec_motif(self):
        self.prog(maximum=2)
        for n in (1, 2):
            r, _ = F.reserver(self.b, bail=-5)
            self.assertEqual(r['essais'], n)
        r, perdus = F.reserver(self.b)
        self.assertIsNone(r)
        self.assertEqual([x['etape'] for x in perdus], ['pieces'])
        t = F.du_dossier(self.b, 'D1')['pieces']
        self.assertEqual((t['etat'], t['motif']), ('echec', 'travail134_interrompu'))
        self.assertEqual([x['issue'] for x in self.b.tous('SELECT issue FROM az134_essai WHERE cabinet=? ORDER BY numero', self.b.cabinet)], ['interrompu', 'interrompu'])

    def test_un_travail_en_erreur_ne_bloque_pas_la_file(self):
        self.prog(dossier='D1')
        self.prog(dossier='D2')
        r, _ = F.reserver(self.b)
        self.assertEqual(F.echouer(self.b, r, 'erreur134', 'ValueError : essai'), 'attente')
        suivant, _ = F.reserver(self.b)
        self.assertNotEqual(suivant['dossier'], r['dossier'])
        t = F.du_dossier(self.b, r['dossier'])['pieces']
        self.assertEqual((t['etat'], t['motif'], t['detail']), ('attente', 'erreur134', 'ValueError : essai'))

    def test_attendre_l_ia_ne_consomme_pas_d_essai(self):
        self.prog(ia=True, maximum=1)
        for _ in range(4):
            r, _ = F.reserver(self.b, ia=True)
            self.assertEqual(r['essais'], 1)
            F.reporter(self.b, r, 'ia_absente134', 0)
        self.assertEqual(F.du_dossier(self.b, 'D1')['pieces']['etat'], 'attente')
        self.assertIsNone(F.reserver(self.b, ia=False)[0])

    def test_un_travail_arrete_ou_echoue_n_est_pas_annonce_programme(self):
        self.prog()
        with self.b.transaction():
            F.annuler(self.b, 'D1')
        r = self.prog()
        self.assertEqual((r['etat'], r['nouveau'], r['motif']), ('annule', False, 'arret134'))
        self.assertEqual(self.prog(relancer=True)['etat'], 'attente')

    def test_un_travail_arrete_ne_publie_rien(self):
        self.prog()
        r, _ = F.reserver(self.b)
        with self.b.transaction():
            F.annuler(self.b, 'D1')
        self.assertFalse(F.prolonger(self.b, r['id'], r['jeton']))
        with self.b.transaction():
            self.refus('travail134_perdu', F.tenu, self.b, r['id'], r['jeton'])
        self.assertEqual(F.echouer(self.b, r, 'erreur134'), '')

    def test_deux_travailleurs_ensemble(self):
        for d in range(6):
            for e in ('pieces', 'delais'):
                self.prog(e, 'D%d' % d)
        pris, erreurs, verrou = [], [], threading.Lock()

        def travailler():
            b = B.ouvreur(self.desk)()
            try:
                while True:
                    r, _ = F.reserver(b)
                    if not r:
                        break
                    with verrou:
                        pris.append(r['id'])
                    with b.transaction():
                        F.tenu(b, r['id'], r['jeton'])
                        F.terminer(b, r, 'x')
            except Exception as ex:   # noqa: BLE001
                erreurs.append(repr(ex))
            finally:
                b.fermer()
        fils = [threading.Thread(target=travailler) for _ in range(4)]
        [f.start() for f in fils]
        [f.join() for f in fils]
        self.assertEqual(erreurs, [])
        while F.reserver(self.b)[0]:
            self.fail('travail oublié')
        self.assertEqual(len(pris), 12)
        self.assertEqual(len(set(pris)), 12)

    def test_un_seul_travail_par_dossier(self):
        self.prog('pieces')
        self.prog('delais')
        self.assertIsNotNone(F.reserver(self.b)[0])
        self.assertIsNone(F.reserver(self.b)[0])

    def test_prefixes_reserves(self):
        for v in ('job-12345678', 'signal-1234567', 'evt-12345678', 'DOS-ouvrir1', 'court', 'avec espace 123'):
            self.refus('operation134_invalide', F.operation_libre, v)
        self.assertEqual(F.operation_libre('a1b2c3d4e5'), 'a1b2c3d4e5')

    # ---------------------------------------------------------------- base
    def test_deux_cabinets_ne_se_voient_pas(self):
        self.plan()
        self.prog()
        autre = self.autre()
        autre.cabinet = 'cab-voisin'
        self.assertIsNone(A.lire(autre, 'D1'))
        self.assertIsNone(F.reserver(autre)[0])

    def test_transaction_tout_ou_rien(self):
        with self.assertRaises(ValueError):
            with self.b.transaction():
                A.ouvrir_plan(self.b, 'D9', 'impaye', 'observation', 'a', 'dos-ouvrir')
                raise ValueError('coupure')
        self.assertIsNone(A.lire(self.b, 'D9'))

    def test_texte_quelconque(self):
        with self.b.transaction():
            A.ouvrir_plan(self.b, "D'1 100% ?", 'conseil', 'observation', 'a\0b', 'dos-ouvrir')
        self.assertEqual(A.lire(self.b, "D'1 100% ?")['profil'], 'conseil')

    def test_base_plus_recente_refusee(self):
        self.b.x("UPDATE az134_schema SET valeur='99' WHERE cle='version'")
        try:
            self.refus('base134_plus_recente', B.ouvrir, self.desk)
        finally:
            self.b.x("UPDATE az134_schema SET valeur=? WHERE cle='version'", str(B.VERSION))

    # ---------------------------------------------------------------- événements
    def _signal(self, ident, genre='piece', objet='p', version=1, dossier='D1', **k):
        with self.b.transaction():
            return A.signaler(self.b, dossier, ident, genre, 'Pièce nouvelle', '2026-10-01', objet, version, **k)

    def _deposer(self, etape, texte='t'):
        def poser(r):
            A.deposer(r['plan'], etape, {'id': etape, 'version': 1, 'empreinte': A.sha(texte), 'titre': etape, 'voies': False})
        with self.b.transaction():
            A.changer(self.b, 'D1', 'essai-%s-%s' % (etape, os.urandom(4).hex()), 'axiorhub', 'preparer', poser)

    def test_un_evenement_ne_touche_que_ce_qui_le_concerne(self):
        self.plan(profil='contentieux')
        self._deposer('ouverture')
        self._deposer('delais')
        self.assertEqual(self._signal('evt-1', 'audience'), 'pris')
        plan = A.lire(self.b, 'D1')['plan']
        self.assertEqual(A.etape(plan, 'ouverture')['etat'], 'a_decider')
        self.assertEqual(A.etape(plan, 'delais')['etat'], 'a_revoir')
        self.assertIsNotNone(A.etape(plan, 'delais')['projet'])
        alertes = A.alertes(A.signaux(self.b, 'D1'))
        self.assertEqual(alertes, {'delais'})
        A.valider(plan, 'ouverture', A.sha('t'), 'avocat', alertes)           # l'alerte ne retient pas les autres étapes

    def test_evenement_recu_deux_fois_ou_dans_le_desordre(self):
        self.plan()
        self.assertEqual(self._signal('evt-2', version=20), 'pris')
        revision = A.lire(self.b, 'D1')['revision']
        self.assertEqual(self._signal('evt-2', version=20), 'deja')
        self.assertEqual(self._signal('evt-1', version=10), 'ancien')
        self.assertEqual(A.lire(self.b, 'D1')['revision'], revision)

    def test_un_element_nouveau_relance_la_preparation_demandee(self):
        self.plan(mode='observation')
        e = A.etape(A.lire(self.b, 'D1')['plan'], 'pieces')
        F.programmer(self.b, 'D1', 'pieces', 'inventaire', A.cle_travail('D1', e), {'demandeur': ['avocat', 'avocat']})
        r, _ = F.reserver(self.b)
        self._signal('evt-1')
        with self.b.transaction():
            self.refus('travail134_perdu', F.tenu, self.b, r['id'], r['jeton'])
        neuf, _ = F.reserver(self.b)
        self.assertNotEqual(neuf['id'], r['id'])
        self.assertEqual(neuf['args']['demandeur'], ['avocat', 'avocat'])
        self.assertEqual(neuf['empreinte'], A.cle_travail('D1', A.etape(A.lire(self.b, 'D1')['plan'], 'pieces')))

    def test_dossier_clos_jamais_rouvert(self):
        self.plan()
        with self.b.transaction():
            A.changer(self.b, 'D1', 'dos-clore', 'a', 'clore', lambda r: r.update(etat='clos'))
        self.assertEqual(self._signal('evt-1', 'courriel'), 'clos')
        self.assertEqual(A.lire(self.b, 'D1')['etat'], 'clos')
        s = A.signaux(self.b, 'D1')
        self.assertEqual([x['gravite'] for x in s], ['apres_cloture'])
        with self.b.transaction():
            self.refus('plan134_clos', A.changer, self.b, 'D1', 'operation1', 'a', 'x', lambda r: None)

    def test_operation_rejouee_et_revision_depassee(self):
        self.plan()

        def faire(op, revision=None, qui='Me Essai'):
            with self.b.transaction():
                return A.changer(self.b, 'D1', op, 'avocat', 'confier', lambda r: A.confier(r['plan'], 'pieces', qui), revision, {'qui': qui})
        self.assertEqual(faire('operation1', 1)['revision'], 2)
        self.assertTrue(faire('operation1', 1)['deja'])
        self.refus('operation134_differente', faire, 'operation1', 1, 'Autre')
        self.refus('plan134_depasse', faire, 'operation2', 1)

    def test_revenir_au_plan_precedent(self):
        self.plan()

        def geste(op, action, f):
            with self.b.transaction():
                A.changer(self.b, 'D1', op, 'avocat', action, f)
        geste('operation1', 'ajouter', lambda r: A.ajouter(r['plan'], 'Appeler l’expert', 'pieces'))
        geste('operation2', 'ecarter', lambda r: A.ecarter(r['plan'], 'delais', 'déjà fait'))
        for attendu in (('a_preparer', True), ('a_preparer', False)):
            avant = A.precedent(self.b, 'D1')
            geste('retour-%s' % attendu[1], 'revenir', lambda r: A.restaurer(r['plan'], avant))
            plan = A.lire(self.b, 'D1')['plan']
            self.assertEqual(A.etape(plan, 'delais')['etat'], attendu[0])
            self.assertEqual(any(e['id'] == 'ajout-1' for e in plan['etapes']), attendu[1])
        self.assertIsNone(A.precedent(self.b, 'D1'))


@unittest.skipUnless(os.environ.get('AXIORHUB_PG_ESSAI'), 'aucun serveur PostgreSQL d’essai (AXIORHUB_PG_ESSAI)')
class PostgreSQL(Sqlite):
    MOTEUR = 'postgresql'

    def regler(self):
        r, mdp = essai_pg()
        B.regler(self.desk, {**r, 'port': str(r['port']), 'mot_de_passe': mdp})
        self.assertTrue(B.essayer(self.desk, {**r, 'liaison': 'locale', 'secret': ''})['ok'])
        B.noter_choix(self.desk, {'moteur': 'postgresql', 'etat': 'actif', 'liaison': 'locale', 'secret': '', **r})

    def test_mauvais_mot_de_passe(self):
        from agent.vault567 import write
        write(Path(self.desk.c['state_dir']).joinpath(*B.SECRET), 'mauvais-mot-de-passe')
        self.refus('base134_acces_refuse', B.ouvrir, self.desk)

    def test_liaison_coupee_puis_nouvelle_connexion(self):
        b = self.autre()
        pid = b.un('SELECT pg_backend_pid() AS p')['p']
        self.b.x('SELECT pg_terminate_backend(?)', pid)
        with self.assertRaises(Exception) as r:
            b.un('SELECT 1 AS v')
        self.assertEqual(str(B.panne(r.exception)), 'base134_indisponible')
        with B.base(self.desk) as neuf:
            self.assertEqual(neuf.un('SELECT 1 AS v')['v'], 1)


class Plan(unittest.TestCase):
    refus = Sqlite.refus

    def setUp(self):
        self.p = A.plan_type('impaye')

    def projet(self, ident, texte='t', **k):
        A.deposer(self.p, ident, {'id': ident, 'version': 1, 'empreinte': A.sha(texte), 'titre': ident, 'voies': False, **k})

    def test_preparation_dans_l_ordre(self):
        self.assertEqual([e['id'] for e in A.a_programmer(self.p)], ['ouverture'])
        self.projet('ouverture')
        self.assertEqual([e['id'] for e in A.a_programmer(self.p)], ['pieces'])
        self.projet('pieces')
        self.assertEqual({e['id'] for e in A.a_programmer(self.p)}, {'synthese', 'delais', 'analyse'})
        self.projet('synthese')
        self.projet('analyse')
        self.projet('strategie', voies=True)
        self.assertEqual([e['id'] for e in A.a_programmer(self.p)], ['delais'])        # la suite attend le choix de l'avocat

    def test_trois_voies(self):
        self.projet('strategie', voies=True)
        self.refus('voie134_inconnue', A.valider, self.p, 'strategie', A.sha('t'), 'avocat')
        A.valider(self.p, 'strategie', A.sha('t'), 'avocat', voie='justificatif')
        A.choisir(self.p, 'strategie', 'amiable')
        A.choisir(self.p, 'strategie', 'procedure')
        A.choisir(self.p, 'strategie', 'amiable')
        ids = [e['id'] for e in self.p['etapes']]
        self.assertEqual(ids[6:-2], ['demande-justificatif', 'acte-amiable', 'suites-amiable', 'acte-procedure', 'audience-procedure', 'suites-procedure'])
        self.assertEqual(ids[-2:], ['honoraires', 'cloture'])
        self.assertIn('suites-procedure', A.etape(self.p, 'honoraires')['avant'])

    def test_valider_exige_le_texte_affiche(self):
        self.projet('ouverture')
        self.refus('apercu134_depasse', A.valider, self.p, 'ouverture', 'autre', 'avocat')
        self.refus('alerte134_ouverte', A.valider, self.p, 'ouverture', A.sha('t'), 'avocat', {'ouverture'})
        A.valider(self.p, 'ouverture', A.sha('t'), 'avocat')
        self.assertEqual(A.etape(self.p, 'ouverture')['valide']['par'], 'avocat')
        A.perimer(self.p, {'ouverture'}, 'Pièce nouvelle')
        self.assertIsNone(A.etape(self.p, 'ouverture')['valide'])
        self.refus('apercu134_depasse', A.valider, self.p, 'ouverture', A.sha('t'), 'avocat')

    def test_un_choix_n_est_pas_defait_tout_seul(self):
        self.projet('strategie', voies=True)
        A.valider(self.p, 'strategie', A.sha('t'), 'avocat', voie='amiable')
        A.perimer(self.p, {'strategie'}, 'Pièce nouvelle')
        self.assertEqual((A.etape(self.p, 'strategie')['etat'], A.etape(self.p, 'strategie')['motif']), ('terminee', 'Pièce nouvelle'))

    def test_deplacer_sans_casser_l_ordre(self):
        A.deplacer(self.p, 'delais', 'pieces')
        self.assertEqual([e['id'] for e in self.p['etapes']][:4], ['ouverture', 'pieces', 'delais', 'synthese'])
        self.refus('etape134_ordre', A.deplacer, A.plan_type('impaye'), 'strategie', 'ouverture')
        self.refus('etape134_inconnue', A.deplacer, A.plan_type('impaye'), 'inconnue')

    def test_ajouter_confier_attendre(self):
        e = A.ajouter(self.p, ' Appeler  l’expert ', 'pieces', 'expertise', 'Collaborateur', '2026-11-02')
        self.assertEqual((e['id'], e['titre'], e['branche'], e['responsable'], e['echeance_sure']), ('ajout-1', 'Appeler l’expert', 'expertise', 'Collaborateur', True))
        self.assertEqual(A.ajouter(self.p, 'Autre')['id'], 'ajout-2')
        self.refus('etape134_titre', A.ajouter, self.p, '  ')
        self.refus('date134_invalide', A.attendre, self.p, 'ajout-1', 'Expert', '')
        A.attendre(self.p, 'ajout-1', 'Expert', '2026-11-10')
        self.assertEqual(A.etape(self.p, 'ajout-1')['etat'], 'en_attente')
        A.terminer(self.p, 'ajout-1', 'avocat')
        A.remettre(self.p, 'ajout-1')
        self.assertEqual(A.etape(self.p, 'ajout-1')['etat'], 'a_preparer')
        self.refus('motif134_requis', A.ecarter, self.p, 'ajout-1', '')

    def test_refuser_attend_un_geste(self):
        self.projet('ouverture')
        A.refuser(self.p, 'ouverture', A.sha('t'), 'Manque le client')
        self.assertEqual(A.a_programmer(self.p), [])
        A.redemander(self.p, 'ouverture', 'Ajoute le client')
        self.assertEqual([e['id'] for e in A.a_programmer(self.p)], ['ouverture'])

    def test_retour_garde_la_voie_choisie(self):
        from copy import deepcopy
        avant = deepcopy(self.p)
        A.ecarter(self.p, 'delais', 'déjà fait')
        self.projet('strategie', voies=True)
        A.valider(self.p, 'strategie', A.sha('t'), 'avocat', voie='amiable')
        A.restaurer(self.p, avant)
        ids = [e['id'] for e in self.p['etapes']]
        self.assertIn('suites-amiable', ids)
        self.assertLess(ids.index('suites-amiable'), ids.index('honoraires'))
        self.assertEqual(A.etape(self.p, 'strategie')['etat'], 'terminee')
        self.assertEqual(A.etape(self.p, 'delais')['etat'], 'a_preparer')

    def test_compte_de_la_creance(self):
        def noter(sorte, somme, le, source, ref='', ok=True):
            return A.noter_montant(self.p, sorte, A.montant(somme), le, source, ref, ok)
        noter('creance', '12 000,00', '2026-06-01', 'P2 facture', 'F-2026-31')
        noter('paiement', '3 000', '2026-07-10', 'P3 relevé', 'VIR 778')
        x, change = noter('paiement', '3000 €', '2026-07-10', 'Courriel du 11 juillet')
        self.assertFalse(change)
        self.assertEqual(x['sources'], ['P3 relevé', 'Courriel du 11 juillet'])
        self.assertEqual(A.solde(self.p)['solde'], 900000)
        noter('avoir', '500', '2026-08-01', 'Avoir', 'A-9')
        self.assertEqual(A.euros(A.solde(self.p)['solde']), '8\u202f500,00 €')
        noter('paiement', '8 500', '2026-09-01', 'Relevé', ok=False)
        self.assertEqual((A.solde(self.p)['solde'], A.solde(self.p)['a_confirmer'], A.solde_eteint(self.p)), (850000, 0, False))
        noter('paiement', '8 500', '2026-09-01', 'Relevé')
        self.assertTrue(A.solde_eteint(self.p))
        noter('paiement', '3 000', '2026-07-10', 'Autre virement', 'VIR 779')       # autre référence : autre paiement
        self.assertEqual(A.solde(self.p)['solde'], -300000)
        for v in ('', '0', '12,345', 'mille'):
            self.refus('montant134_invalide', A.montant, v)

    def test_fusion_garde_la_main_de_l_avocat(self):
        base = 'Madame, Monsieur,\nVous devez 9 000 €.\nLe bon manque.\nCordialement'
        mien = 'Madame, Monsieur,\nVous restez devoir 9 000 €, sans délai.\nLe bon manque.\nNote : accord du client.\nCordialement'
        neuf = 'Madame, Monsieur,\nVous devez 9 000 €.\nLe bon de livraison est joint.\nCordialement'
        texte, conflits = A.fusionner(base, mien, neuf)
        self.assertIn('Vous restez devoir 9 000 €, sans délai.', texte)
        self.assertIn('Note : accord du client.', texte)
        self.assertIn('Le bon de livraison est joint.', texte)
        self.assertNotIn('Le bon manque.', texte)
        self.assertEqual(conflits, [])
        texte, conflits = A.fusionner('a\nb\nc', 'a\nB2\nc', 'a\nb3\nc')
        self.assertEqual((texte, conflits), ('a\nB2\nb3\nc', ['B2']))
        self.assertEqual(A.fusionner('a\nb', 'a\nb', 'z'), ('z', []))

    def test_une_ligne_par_dossier(self):
        from datetime import date
        self.projet('ouverture')
        r = A.ligne(self.p, aujourdhui=date(2026, 10, 1))
        self.assertEqual((r['etape'], r['qui'], r['poids'], r['total']), ('ouverture', 'Avocat', 2, 8))
        A.dater(self.p, 'delais', '2026-09-01')
        r = A.ligne(self.p, aujourdhui=date(2026, 10, 1))
        self.assertEqual((r['etape'], r['poids'], r['date_limite']), ('delais', 0, '2026-09-01'))
        r = A.ligne(A.plan_type('conseil'), {'ouverture': {'etat': 'echec', 'motif': 'erreur134'}})
        self.assertEqual((r['poids'], r['etat'], r['motif']), (1, 'Non préparée', 'erreur134'))


class Reglages(unittest.TestCase):
    refus = Sqlite.refus

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.desk = Faux(Path(t.name))

    def test_choix_initial(self):
        self.assertEqual(B.choix(self.desk)['moteur'], 'sqlite')                         # jamais PostgreSQL supposé
        B.installer(self.desk, False, {})
        B.installer(self.desk, True, {})
        self.assertEqual(B.choix(self.desk)['moteur'], 'sqlite')                         # écrit une fois pour toutes
        neuf = Faux(self.desk.c['state_dir'])
        B.installer(neuf, True, {})
        self.assertEqual((B.choix(neuf)['moteur'], B.choix(neuf)['etat']), ('postgresql', 'a_regler'))
        self.refus('base134_a_regler', B.ouvrir, neuf)
        self.assertFalse((Path(neuf.c['state_dir']) / B.FICHIER).exists())               # aucun repli silencieux
        self.assertFalse(B.etat(neuf)['ok'])

    def test_liaison_distante_toujours_chiffree(self):
        r = B.regler(self.desk, {'hote': 'base.cabinet.test', 'base': 'conduite', 'utilisateur': 'axiorhub', 'mot_de_passe': 'secret-d-essai'})
        p = B.parametres(self.desk, r)
        self.assertEqual((p['sslmode'], p['sslrootcert'], p['password']), ('verify-full', 'system', 'secret-d-essai'))
        self.assertEqual(B.parametres(self.desk, {**r, 'liaison': 'interne'})['sslmode'], 'verify-full')     # « interne » ne se déclare pas à l'écran
        with patch.dict(os.environ, {'AXIORHUB_CONDUITE_PG_HOTE': 'conduite-db'}):
            self.assertEqual(B.parametres(self.desk, B.decrit_par_installation(self.desk))['sslmode'], 'prefer')
            self.assertEqual(B.parametres(self.desk, r)['sslmode'], 'verify-full')
        self.assertEqual(B.parametres(self.desk, {**r, 'hote': '127.0.0.1'})['sslmode'], 'prefer')
        brut = Path(self.desk.c['state_dir']).joinpath(*B.SECRET).read_text(encoding='utf-8')
        self.assertNotIn('secret-d-essai', brut)

    def test_reglages_refuses(self):
        bon = {'hote': '127.0.0.1', 'port': '5432', 'base': 'conduite', 'utilisateur': 'axiorhub'}
        for k, v in (('hote', ''), ('hote', 'a b'), ('port', '0'), ('port', 'x'), ('base', "x'; drop"), ('utilisateur', '')):
            self.refus('base134_reglage', B.regler, self.desk, {**bon, k: v})
        self.refus('base134_certificat', B.regler, self.desk, {**bon, 'certificat': 'texte'})

    def test_pilote_absent_dit_clairement(self):
        B.noter_choix(self.desk, {'moteur': 'postgresql', 'etat': 'actif', 'hote': '127.0.0.1', 'port': 1, 'base': 'x', 'utilisateur': 'x'})
        with patch.dict('sys.modules', {'psycopg': None}):
            self.refus('base134_pilote_absent', B.ouvrir, self.desk)
            self.assertIn('n’est pas installé', B.etat(self.desk)['message'])

    def test_motif_d_origine_garde(self):
        ex = B.panne(sqlite3.OperationalError('database is locked'))
        self.assertEqual(str(ex), 'base134_occupee')
        self.assertIsNone(B.panne(sqlite3.OperationalError('no such table: x')))


if __name__ == '__main__':
    unittest.main()

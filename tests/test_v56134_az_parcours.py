"""5.6.134 (lot AZ, REC-01) : un impayé commercial fictif, du premier courriel à la clôture, par les vrais registres, la vraie file et la vraie API.
IA simulée, aucun service réel."""
import json
import re
import sqlite3
from pathlib import Path
import unittest
import uuid
from unittest.mock import patch

from agent import az134 as A, base134 as B, conduite_web134 as W, dossiers5697 as D, execution134 as X, file5651, file134 as F, passerelle134 as P, producteurs134
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex
import test_v5648 as t48

ADMIN = ('admin', 'administrateur')
PIECES = {
    'P1 Devis accepté.pdf': 'Devis n° D-2026-12 du 4 mai 2026. ALPHA fournit douze postes de travail à BETA. Bon pour accord, 6 mai 2026.',
    'P2 Facture F-2026-31.pdf': 'FACTURE\nFacture n° F-2026-31 du 1er juin 2026. Client : BETA.\nTotal TTC : 12 000,00 €\nPayable à trente jours.',
    'P3 Relevé bancaire.pdf': 'Relevé de compte de juillet 2026.\n10 juillet 2026 virement reçu de BETA : 3 000,00 €',
    'P4 Contestation.pdf': 'Lettre du 11 juillet 2026. Nous contestons le solde : deux postes manquaient. Nous avons viré un virement reçu de 3 000 € le 10 juillet 2026.',
}


class IA:
    """Rédaction simulée ; ``pendant`` s'exécute pendant la rédaction, comme un événement qui arrive au milieu."""
    analyses = []
    appels, pendant, texte, panne = [], None, 'Madame, Monsieur,\nIl reste dû 9 000,00 €.\nLe bon de livraison n’est pas joint.\nCordialement', ''

    @classmethod
    def rediger(cls, desk, modele, question, sources, index, matter, numeros=None, grille=False):
        if question.startswith('Analyse ce dossier'):      # étape « Analyser le dossier » ; ``appels`` ne compte que les actes
            cls.analyses.append((question, [s['path'].rsplit('/', 1)[-1] for s in sources]))
            if cls.panne:
                raise Stop(cls.panne)
            return {'answer': 'L’essentiel : la livraison est contestée. Option conseillée : la voie amiable.', 'source_ids': [], 'limits': ['Règle à vérifier.'], 'calculs133': None, 'statut134': 'Relu.'}
        cls.appels.append((question, [s['path'].rsplit('/', 1)[-1] for s in sources]))
        if cls.panne:
            raise Stop(cls.panne)
        if cls.pendant:
            f, cls.pendant = cls.pendant, None
            f()
        return {'answer': cls.texte, 'source_ids': [], 'limits': [], 'calculs133': None, 'statut134': ''}


class Parcours(t48.Base):
    def setUp(self):
        super().setUp()
        IA.appels, IA.analyses, IA.pendant, IA.panne = [], [], None, ''
        IA.texte = 'Madame, Monsieur,\nIl reste dû 9 000,00 €.\nLe bon de livraison n’est pas joint.\nCordialement'
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        B.noter_choix(self.d, {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'essai'})
        for p in (patch('agent.approfondi133.rediger', IA.rediger), patch('agent.producteurs134.modele', lambda desk: None)):
            p.start()
            self.addCleanup(p.stop)
        self.cookie = self.admin_cookie()

    # ---------------------------------------------------------------- outils
    def creer(self, titre='ALPHA / BETA — facture impayée', **k):
        r = D.creer(self.d, ADMIN, {'titre': titre, 'client': 'ALPHA', 'nature': 'contentieux', **k}, uuid.uuid4().hex)
        self.d.db.commit()
        return r['id']

    def piece(self, mid, nom, texte, etag='e1', quand='Wed, 15 Jul 2026 08:00:00 GMT'):
        chemin = '/Dossiers/%s/%s' % (mid, nom)
        idx = DocumentIndex(self.f.c['state_dir'])
        idx.put_source(mid, chemin, texte, etag, quand)
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (mid, chemin, etag, quand, texte, ''))
        idx.db.commit()
        idx.db.close()

    def tourner(self, mid=''):
        r = X.executer(self.d)
        if mid:
            X.executer_ia(self.d, {'matter': mid})
        return r

    def ligne(self, mid):
        with B.base(self.d) as b:
            r = A.lire(b, mid)
            r['projets'] = X.projets(b, mid, r['plan'])
            r['signaux'] = A.signaux(b, mid)
            r['travaux'] = F.du_dossier(b, mid)
        return r

    def etape(self, mid, ident):
        return A.etape(self.ligne(mid)['plan'], ident)

    def geste(self, mid, route, etape='', attendu='200', revision=None, **k):
        r = self.ligne(mid)
        corps = {'id': mid, 'etape': etape, 'revision': r['revision'] if revision is None else revision, 'operation': uuid.uuid4().hex, **k}
        if etape and 'apercu' not in k and etape in r['projets']:
            corps['apercu'] = r['projets'][etape]['empreinte']
        x = self.api('m56134/conduite/' + route, corps, self.cookie)
        self.assertTrue(x['status'].startswith(attendu), (route, etape, x['status'], x['body']))
        return x

    def etats(self, mid):
        return {e['id']: e['etat'] for e in self.ligne(mid)['plan']['etapes']}

    # ---------------------------------------------------------------- REC-01
    def test_impaye_du_premier_courriel_a_la_cloture(self):   # noqa: C901
        mid = self.creer()
        message = {'compte': 'cabinet', 'boite': 'INBOX', 'uidvalidity': '1', 'uid': '101', 'message_id': '<101@alpha.test>', 'sujet': 'Facture impayée BETA',
                   'expediteur': 'gerant@alpha.test', 'date': '2026-07-12T08:00:00+00:00'}
        for _ in range(2):                                    # le même message reçu deux fois : un seul rattachement, un seul plan
            try:
                D.rattacher_message(self.d, ADMIN, mid, message, uuid.uuid4().hex)
            except Exception:   # noqa: BLE001 — déjà rattaché
                self.d.db.rollback()
        for nom, texte in PIECES.items():
            self.piece(mid, nom, texte)
        self.tourner(mid)
        r = self.ligne(mid)
        self.assertEqual((r['profil'], r['mode'], r['etat']), ('impaye', 'preparation', 'actif'))
        with B.base(self.d) as b:
            self.assertEqual(b.un('SELECT COUNT(*) AS n FROM az134_plan WHERE cabinet=? AND dossier=?', b.cabinet, mid)['n'], 1)
        # tout ce qui ne demande pas de choix est préparé, rien n'est validé
        self.assertEqual({k: v for k, v in self.etats(mid).items()}, {'ouverture': 'a_decider', 'pieces': 'a_decider', 'synthese': 'a_decider', 'delais': 'a_decider', 'analyse': 'a_decider',
                                                                     'strategie': 'a_decider', 'honoraires': 'a_preparer', 'cloture': 'a_preparer'})
        self.assertFalse(any(e['valide'] for e in r['plan']['etapes']))
        self.assertEqual(IA.appels, [])
        # le virement vu dans deux pièces ne compte qu'une fois ; rien ne compte avant confirmation
        self.assertEqual([(m['sorte'], m['centimes'], len(m['sources'])) for m in r['plan']['compte']], [('creance', 1200000, 1), ('paiement', 300000, 2)])
        self.assertFalse(A.solde(r['plan'])['connu'])
        self.assertIn('Preuve de livraison ou d’exécution : non trouvée', r['projets']['pieces']['texte'])
        for m in r['plan']['compte']:
            self.geste(mid, 'montant', montant=m['id'], garder='1')
        self.assertEqual(A.solde(self.ligne(mid)['plan'])['solde'], 900000)
        self.tourner(mid)                                     # la stratégie reprend le solde confirmé
        self.assertIn('9\u202f000,00', self.ligne(mid)['projets']['strategie']['texte'])
        # la file commune : une carte pour ce dossier
        cartes = [c for c in file5651.items(self.d, '', actor='admin', role='administrateur') if c['object'] == 'conduite134:' + mid]
        self.assertEqual(len(cartes), 1)
        # choix de la voie amiable ; un double clic ne compte qu'une fois ; une révision dépassée est refusée
        self.assertEqual((len(IA.analyses), set(IA.analyses[0][1])), (1, set(PIECES)))      # une seule analyse, sur toutes les pièces
        self.assertIn('Règle à vérifier.', r['projets']['analyse']['donnees']['a_verifier'])
        for ident in ('ouverture', 'pieces', 'synthese', 'delais', 'analyse'):
            self.geste(mid, 'valider', ident)
        vieux = self.ligne(mid)['revision'] - 1
        self.geste(mid, 'valider', 'strategie', '409', revision=vieux, voie='amiable')
        op = uuid.uuid4().hex
        self.geste(mid, 'valider', 'strategie', voie='amiable', operation=op, revision=self.ligne(mid)['revision'])
        n = self.ligne(mid)['revision']
        self.geste(mid, 'valider', 'strategie', voie='amiable', operation=op, revision=n - 1)
        self.assertEqual(self.ligne(mid)['revision'], n)
        # le bon de livraison arrive PENDANT la rédaction : la préparation dépassée ne publie rien, elle repart avec lui
        def arrive():
            self.piece(mid, 'P5 Bon de livraison.pdf', 'Bon de livraison du 20 mai 2026. Douze postes livrés et reçus par BETA.', quand='Mon, 20 Jul 2026 08:00:00 GMT')
            desk = Desk(self.f.c)
            try:
                with B.base(desk) as b:
                    P.avancer(desk, b)
            finally:
                desk.db.close()
        IA.pendant = arrive
        X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(len(IA.appels), 2)
        self.assertNotIn('P5 Bon de livraison.pdf', IA.appels[0][1])
        self.assertIn('9\u202f000,00', IA.appels[1][0])
        r = self.ligne(mid)
        self.assertEqual(len([1 for p in r['projets'].values() if p['nature'] == 'acte']), 1)
        self.assertEqual(r['projets']['acte-amiable']['version'], 1)
        self.assertEqual(r['projets']['acte-amiable']['donnees']['a_verifier'], [])      # solde confirmé retrouvé dans la lettre
        # l'inventaire validé ne vaut plus : ancienne validation refusée, choix de l'avocat gardé
        self.assertEqual((self.etats(mid)['pieces'], self.etats(mid)['strategie']), ('a_revoir', 'terminee'))
        ancien = r['projets']['pieces']['empreinte']
        self.geste(mid, 'valider', 'pieces', '422', apercu=ancien)                     # élément nouveau pas encore lu
        self.tourner(mid)
        self.geste(mid, 'valider', 'pieces', '409', apercu=ancien)
        self.assertIn('P5 Bon de livraison', self.ligne(mid)['projets']['pieces']['texte'])
        for s in self.ligne(mid)['signaux']:
            self.geste(mid, 'vu', signal=s['id'])
        # correction de la main de l'avocat, puis nouvelle préparation : son texte reste
        self.geste(mid, 'corriger', 'acte-amiable', texte='Madame, Monsieur,\nIl reste dû 9 000,00 €, sans délai.\nLe bon de livraison n’est pas joint.\nCordialement')
        IA.texte = 'Madame, Monsieur,\nIl reste dû 9 000,00 €.\nLe bon de livraison du 20 mai 2026 est joint.\nCordialement'
        self.geste(mid, 'preparer', 'acte-amiable', '202', consigne='Vise le bon de livraison')
        X.executer_ia(self.d, {'matter': mid})
        p = self.ligne(mid)['projets']['acte-amiable']
        self.assertIn('sans délai', p['texte'])
        self.assertIn('Le bon de livraison du 20 mai 2026 est joint.', p['texte'])
        self.assertNotIn('n’est pas joint', p['texte'])
        self.assertIn('Vise le bon de livraison', IA.appels[-1][0])
        avant = self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind IN ('send','send_draft','deposit_draft')").fetchone()[0]
        self.geste(mid, 'valider', 'acte-amiable')
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind IN ('send','send_draft','deposit_draft')").fetchone()[0], avant)      # valider n'envoie rien
        # avoir, puis paiement partiel : le solde reste ouvert ; règlement complet : soldé
        self.geste(mid, 'montant-ajouter', sorte='avoir', somme='500', le='2026-08-01', source='Avoir A-9')
        self.assertEqual(A.solde(self.ligne(mid)['plan'])['solde'], 850000)
        self.tourner(mid)
        self.assertEqual(self.etats(mid)['acte-amiable'], 'a_decider')                 # la lettre reprend le nouveau solde : à relire
        self.geste(mid, 'valider', 'acte-amiable')
        self.tourner(mid)
        self.geste(mid, 'montant-ajouter', sorte='paiement', somme='4000', le='2026-09-01', source='Relevé de septembre')
        self.assertFalse(A.solde_eteint(self.ligne(mid)['plan']))
        # seconde voie : l'avocat revient sur sa décision, la première branche reste
        self.tourner(mid)
        self.geste(mid, 'remettre', 'strategie')
        self.tourner(mid)
        self.geste(mid, 'valider', 'strategie', voie='procedure')
        self.assertIn('acte-amiable', self.etats(mid))
        self.tourner(mid)
        self.assertIn('4\u202f500,00', IA.appels[-1][0])
        self.geste(mid, 'valider', 'acte-procedure')
        self.tourner(mid)
        self.assertEqual(self.etats(mid)['audience-procedure'], 'a_decider')
        self.geste(mid, 'montant-ajouter', sorte='paiement', somme='4500', le='2026-10-01', source='Relevé d’octobre')
        self.assertTrue(A.solde_eteint(self.ligne(mid)['plan']))
        page = self.request('/conduite', cookie=self.cookie, query='id=' + mid)
        self.assertIn('Le compte confirmé est soldé', page['body'])
        self.tourner(mid)
        self.assertIn('La créance est réglée.', page['body'])
        self.geste(mid, 'ecarter', 'audience-procedure', motif='La créance est réglée.')
        self.geste(mid, 'terminer', 'acte-procedure', motif='Assignation non délivrée, règlement reçu')
        self.geste(mid, 'terminer', 'suites-procedure', motif='Sans suite')
        self.geste(mid, 'valider', 'acte-amiable')
        self.tourner(mid)
        self.assertIn('soldé', self.ligne(mid)['projets']['suites-amiable']['texte'])
        self.geste(mid, 'valider', 'suites-amiable')
        self.tourner(mid)
        self.geste(mid, 'valider', 'honoraires')
        self.tourner(mid)
        for ident in ('pieces', 'synthese', 'delais'):         # refaites après le bon de livraison : elles attendaient encore l'avocat
            self.geste(mid, 'valider', ident)
        self.geste(mid, 'valider', 'analyse')                  # refaite avec le bon de livraison, elle attendait une nouvelle lecture
        self.geste(mid, 'valider', 'cloture')
        self.assertEqual({k for k, v in self.etats(mid).items() if v != 'terminee'}, {'audience-procedure'})
        self.assertNotEqual(self.d.db.execute('SELECT statut FROM dossiers5697 WHERE id=?', (mid,)).fetchone()[0], 'archive')      # la conduite ne clôt jamais elle-même
        # clôture faite par l'avocat ; un message tardif est signalé, le dossier n'est pas rouvert
        self.d.db.execute("UPDATE dossiers5697 SET statut='archive' WHERE id=?", (mid,))
        self.d.db.commit()
        self.tourner()
        self.assertEqual(self.ligne(mid)['etat'], 'clos')
        self.piece(mid, 'Message tardif.pdf', 'Nouvelle réclamation du 3 novembre 2026.', quand='Tue, 03 Nov 2026 08:00:00 GMT')
        self.tourner()
        r = self.ligne(mid)
        self.assertEqual((r['etat'], [s['gravite'] for s in r['signaux']]), ('clos', ['apres_cloture']))
        self.assertEqual(self.d.db.execute('SELECT statut FROM dossiers5697 WHERE id=?', (mid,)).fetchone()[0], 'archive')

    # ---------------------------------------------------------------- modes
    def test_observation_sur_les_autres_types_et_les_dossiers_deja_ouverts(self):
        autre = self.creer('GAMMA / DELTA — bail commercial')
        self.piece('DOS-001', 'Facture.pdf', PIECES['P2 Facture F-2026-31.pdf'])
        self.tourner()
        for mid in (autre, 'DOS-001'):
            r = self.ligne(mid)
            self.assertEqual((r['mode'], r['projets'], r['travaux']), ('observation', {}, {}), mid)
        self.assertEqual([c for c in W.queue_items(self.d, '', 'admin', 'administrateur')], [])      # rien de préparé : aucune carte
        self.geste(autre, 'preparer', 'ouverture', '202')                      # l'avocat demande une étape : elle seule est préparée
        self.tourner()
        self.assertEqual([k for k, v in self.etats(autre).items() if v == 'a_decider'], ['ouverture'])
        self.geste(autre, 'mode', mode='preparation')
        self.tourner()
        self.assertEqual(self.etats(autre)['pieces'], 'a_decider')

    def test_type_corrige_apres_la_preparation(self):
        """L'avocat corrige le type d'un dossier déjà préparé : les étapes du nouveau type sont vraiment préparées, elles ne passent pas pour déjà faites."""
        mid = self.creer()
        for nom, texte in PIECES.items():
            self.piece(mid, nom, texte)
        self.tourner(mid)
        self.assertEqual(self.etats(mid)['ouverture'], 'a_decider')
        for profil in ('contentieux', 'impaye', 'contentieux'):
            with self.subTest(profil=profil):
                self.geste(mid, 'profil', profil=profil)
                self.tourner(mid)
                r = self.ligne(mid)
                if r['mode'] != 'preparation':
                    self.geste(mid, 'mode', mode='preparation')
                    self.tourner(mid)
                e = self.etats(mid)
                self.assertEqual((self.ligne(mid)['profil'], e['ouverture'], e['pieces'], e['delais']), (profil, 'a_decider', 'a_decider', 'a_decider'))

    def test_impaye_hors_de_france_en_observation(self):
        from agent.juridiction56120 import droit
        with patch('agent.juridiction56120.droit', lambda desk, mid=None: 'BE'):
            mid = self.creer()
            self.tourner()
        self.assertTrue(droit(self.d, mid))
        self.assertEqual((self.ligne(mid)['profil'], self.ligne(mid)['mode']), ('contentieux', 'observation'))

    # ---------------------------------------------------------------- incidents
    def _jusqu_a_l_acte(self):
        mid = self.creer()
        for nom, texte in PIECES.items():
            self.piece(mid, nom, texte)
        self.tourner()
        self.geste(mid, 'valider', 'strategie', voie='amiable')
        return mid

    def test_ia_absente_puis_revenue(self):
        mid = self._jusqu_a_l_acte()
        IA.panne = 'moteur_ollama_injoignable'
        X.executer_ia(self.d, {'matter': mid})
        t = self.ligne(mid)['travaux']['acte-amiable']
        self.assertEqual((t['etat'], t['motif'], t['essais']), ('attente', 'ia_absente134', 0))
        page = self.request('/conduite', cookie=self.cookie, query='id=' + mid)['body']
        self.assertIn('L’IA n’est pas disponible', page)
        self.assertEqual(self.etats(mid)['delais'], 'a_decider')                 # le reste du dossier avance
        IA.panne = ''
        with B.base(self.d) as b:
            b.x("UPDATE az134_job SET suivant=0 WHERE cabinet=? AND etat='attente'", b.cabinet)
        X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(self.etats(mid)['acte-amiable'], 'a_decider')

    def test_analyse_seule_avec_l_ia_du_cabinet(self):
        """IA externe : l'analyse attend le clic de l'avocat ; validée, elle guide l'acte sans être envoyée."""
        mid = self.creer()
        self.piece(mid, 'P2 Facture F-2026-31.pdf', PIECES['P2 Facture F-2026-31.pdf'])
        with patch('agent.producteurs134.ia_locale', lambda desk: False):
            self.tourner(mid)
            self.assertEqual((IA.analyses, self.etats(mid)['analyse'], self.etats(mid)['strategie']), ([], 'a_preparer', 'a_decider'))      # le reste avance
            self.geste(mid, 'preparer', 'analyse', '202')
            X.executer_ia(self.d, {'matter': mid})
        self.assertEqual((len(IA.analyses), self.etats(mid)['analyse']), (1, 'a_decider'))
        self.geste(mid, 'valider', 'analyse')
        self.geste(mid, 'valider', 'strategie', voie='amiable')
        self.tourner(mid)
        self.assertIn('Option conseillée : la voie amiable.', IA.appels[-1][0])
        self.assertIn('ne révèle au destinataire', IA.appels[-1][0])

    def test_pause_puis_reprise(self):
        mid = self._jusqu_a_l_acte()
        IA.panne = 'traitements_en_pause'
        from agent.arret5643 import STOP_CODES
        IA.panne = sorted(STOP_CODES)[0]
        with self.assertRaises(Stop):
            X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(self.ligne(mid)['travaux']['acte-amiable']['etat'], 'attente')
        IA.panne = ''
        X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(self.etats(mid)['acte-amiable'], 'a_decider')

    def test_dossier_en_pause_rien_n_est_prepare(self):
        from agent.pause5629 import PAUSE_KEY
        mid = self._jusqu_a_l_acte()
        self.d.setting(PAUSE_KEY, {mid: {'le': '2026-10-01'}})
        X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(IA.appels, [])
        self.d.setting(PAUSE_KEY, {})
        X.executer_ia(self.d, {'matter': mid})
        self.assertEqual(len(IA.appels), 1)

    def test_redemarrage_au_milieu_d_une_redaction(self):
        mid = self._jusqu_a_l_acte()
        with B.base(self.d) as b:
            perdu, _ = F.reserver(b, True, -5, mid)                               # le travailleur s'est arrêté sans rien dire
        X.executer_ia(self.d, {'matter': mid})
        r = self.ligne(mid)
        self.assertEqual((r['projets']['acte-amiable']['version'], r['travaux']['acte-amiable']['etat']), (1, 'fini'))
        with B.base(self.d) as b, b.transaction():
            with self.assertRaises(Stop):
                F.tenu(b, perdu['id'], perdu['jeton'])                              # l'ancien travailleur ne peut plus publier

    def test_acces_retire_pendant_la_redaction(self):
        mid = self._jusqu_a_l_acte()
        self.geste(mid, 'preparer', 'acte-amiable', '202')
        retire = []
        IA.pendant = lambda: retire.append(1)
        with patch('agent.acces5697.peut_lire_dossier', lambda desk, acteur, m: not retire):
            X.executer_ia(self.d, {'matter': mid})
        r = self.ligne(mid)
        self.assertNotIn('acte-amiable', r['projets'])
        self.assertEqual((r['travaux']['acte-amiable']['etat'], r['travaux']['acte-amiable']['motif']), ('echec', 'acces_retire134'))

    def test_un_producteur_en_panne_n_arrete_pas_les_autres_dossiers(self):
        a, b_ = self.creer('ALPHA / BETA — impayé 1'), self.creer('ALPHA / DELTA — impayé 2')
        vrai = producteurs134.PRODUCTEURS['controle_entree']

        def casse(c):
            if c.mid == a:
                raise ValueError('registre illisible')
            return vrai(c)
        with patch.dict(producteurs134.PRODUCTEURS, {'controle_entree': casse}):
            for _ in range(4):
                self.tourner()
                with B.base(self.d) as b:
                    b.x("UPDATE az134_job SET suivant=0 WHERE cabinet=? AND etat='attente'", b.cabinet)
        t = self.ligne(a)['travaux']['ouverture']
        self.assertEqual((t['etat'], t['motif'], t['detail']), ('echec', 'erreur134', 'ValueError : registre illisible'))
        self.assertEqual(self.etats(b_)['strategie'], 'a_decider')
        carte = next(c for c in W.queue_items(self.d, '', 'admin', 'administrateur') if c['matter'] == a)
        self.assertIn('Relancer', carte['title'])
        self.assertIn('La préparation a échoué', carte['consequence'])

    def test_evenement_illisible_mis_de_cote(self):
        mid = self.creer()
        self.tourner()
        for n in range(2):
            self.d.db.execute("INSERT INTO conduite134_relais(cle,genre,dossier,titre,recu,survenu) VALUES(?,'courriel',?,?,'x','x')", ('c%d' % n, mid, 'Courriel %d' % n))
        self.d.db.commit()
        vrai = A.signaler

        def signaler(b, dossier, ident, genre, titre, *a, **k):
            if titre == 'Courriel 0':
                raise ValueError('illisible')
            return vrai(b, dossier, ident, genre, titre, *a, **k)
        with patch('agent.az134.signaler', signaler):
            for _ in range(P.ESSAIS):
                self.tourner()
        self.assertEqual({r[0]: r[1] for r in self.d.db.execute("SELECT cle,etat FROM conduite134_relais WHERE cle IN ('c0','c1')")}, {'c0': 'erreur', 'c1': 'fait'})

    # ---------------------------------------------------------------- droits et pages
    def test_roles_et_reponse_neutre(self):
        self.assertTrue(W.allowed('assistant', 'POST', W.PREFIXE + 'preparer'))
        self.assertFalse(W.allowed('assistant', 'POST', W.PREFIXE + 'valider'))
        self.assertFalse(W.allowed('avocat', 'POST', W.PREFIXE + 'base-passer'))
        self.assertFalse(W.allowed('administrateur', 'GET', W.PREFIXE + 'valider'))
        self.assertFalse(W.allowed('administrateur', 'POST', W.PREFIXE + 'autre'))
        mid = self.creer()
        self.tourner()
        corps = {'id': mid, 'etape': 'ouverture', 'revision': 1, 'operation': uuid.uuid4().hex}
        with patch('agent.acces5697.masques', lambda desk, acteur: frozenset({mid})):
            cache = self.api('m56134/conduite/preparer', corps, self.cookie)
        absent = self.api('m56134/conduite/preparer', {**corps, 'id': 'inconnu'}, self.cookie)
        self.assertEqual((cache['status'], cache['body']), (absent['status'], absent['body']))
        self.assertTrue(cache['status'].startswith('404'))
        with self.assertRaises(Stop):
            W.geste(self.d, ('agent', 'agent'), 'valider', corps)
        self.assertIn('honoraires', [e['id'] for e in W.vue(self.d, ADMIN, mid)['plan']['etapes']])
        with patch('agent.gestion5697.droit', side_effect=Stop('role_insuffisant')):
            self.assertNotIn('honoraires', [e['id'] for e in W.vue(self.d, ADMIN, mid)['plan']['etapes']])

    def test_pages(self):
        mid = self.creer('ALPHA <b> / BETA — impayé')
        self.piece(mid, 'P2 Facture.pdf', PIECES['P2 Facture F-2026-31.pdf'])
        self.tourner()
        for query, attendus in (('', ('Prochaine action', 'Qui agit', 'Réglages des nouveaux dossiers')), ('id=' + mid, ('Valider', 'Corriger', 'Refuser', 'Compte de la créance', 'Ajouter une étape')),
                                ('vue=base', ('Base intégrée', 'Tout le reste d’AxiorHub', 'Passer à PostgreSQL'))):
            r = self.request('/conduite', cookie=self.cookie, query=query)
            self.assertTrue(r['status'].startswith('200'), r['status'])
            for t in attendus:
                self.assertIn(t, r['body'], query)
            self.assertNotIn('ALPHA <b>', r['body'])
            self.assertNotIn(' IA ', re.sub(r'<[^>]+>', ' ', r['body'].split('class="c134"')[1].split('</main>')[0]) if query.startswith('id') else '')
        r = self.request('/dossier', cookie=self.cookie, query='id=' + mid)
        self.assertIn('Ouvrir le plan', r['body'])
        self.assertTrue(self.request('/conduite', cookie=self.cookie, query='id=inconnu')['status'].startswith('404'))

    def test_word_sur_demande(self):
        mid = self.creer()
        self.tourner()
        faits = []

        def ranger(desk, row, nom, octets, owner, **k):
            faits.append((row['dossier'], nom, k['sous_dossier'], octets[:2]))
            return {'chemin': '/x/' + nom}
        with patch('agent.ordalie56113.ranger_fichier', ranger):
            self.geste(mid, 'word', 'ouverture', '409', apercu='autre')
            self.geste(mid, 'word', 'ouverture')
        self.assertEqual(faits, [(mid, 'Contrôle d’ouverture v1.docx', 'Projets AxiorHub', b'PK')])

    def test_export_du_cabinet(self):
        import zipfile
        from agent import export5688 as E
        mid, secret = self.creer(), self.creer()
        self.tourner()

        def lire():
            z = Path(self.f.c['state_dir']) / 'export134.zip'
            with patch('agent.membres5650.load', lambda *_a, **_k: {'reserves': [secret], 'membres': []}):
                meta, _n = E.construire(self.d, z, {})
            with zipfile.ZipFile(z) as p:
                noms = {n: p.read(n) for n in p.namelist()}
            bon = E.verifier_manifeste(z)
            z.unlink()
            return meta, noms, bon
        meta, noms, bon = lire()
        self.assertTrue(bon['ok'], bon['anomalies'])
        dossiers = {x['dossier'] for x in json.loads(noms['conduite/plans.json'])}
        self.assertTrue(mid in dossiers and secret not in dossiers)                                     # dossier réservé : absent
        self.assertTrue(json.loads(noms['conduite/projets.json']))
        self.assertGreater(meta['perimetre']['domaines']['conduite']['exclu'], 0)
        self.assertNotIn(secret.encode(), b''.join(v for k, v in noms.items() if k.startswith('conduite/')))
        B.noter_choix(self.d, {'moteur': 'postgresql', 'etat': 'actif', 'hote': '127.0.0.1', 'port': 1, 'base': 'x', 'utilisateur': 'x'})
        with patch('agent.base134.ouvrir_postgresql', side_effect=Stop('base134_indisponible')):
            meta, noms, bon = lire()
        self.assertFalse(meta['perimetre']['complet'])                                                   # l'export dit ce qui manque
        self.assertIn('Conduite des dossiers non incluse', noms['LISEZMOI.txt'].decode('utf-8'))

    # ---------------------------------------------------------------- base
    def test_postgresql_choisi_mais_absent(self):
        mid = self.creer()
        self.tourner()
        M_ = {'moteur': 'postgresql', 'etat': 'actif', 'hote': '127.0.0.1', 'port': 1, 'base': 'x', 'utilisateur': 'x'}
        B.noter_choix(self.d, M_)
        with patch.dict('sys.modules', {'psycopg': None}):
            self.assertEqual(self.tourner()['status'], 'attente')
            cartes = W.queue_items(self.d, '', 'admin', 'administrateur')
            self.assertEqual([c['title'] for c in cartes], ['La conduite des dossiers est arrêtée'])
            page = self.request('/conduite', cookie=self.cookie)
            self.assertTrue(page['status'].startswith('200'))
            for t in ('Réessayer', 'Continuer sur la base intégrée', 'ne sont pas touchés'):
                self.assertIn(t, page['body'])
            self.piece(mid, 'Pièce pendant la panne.pdf', 'Texte du 2 octobre 2026.')
            self.tourner()
            self.assertGreater(P.en_attente(self.d), 0)                            # l'événement attend, il n'est pas perdu
            r = self.api('m56134/conduite/base-continuer', {}, self.cookie)
            self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(B.choix(self.d)['moteur'], 'sqlite')
        self.tourner()
        self.assertEqual(P.en_attente(self.d), 0)
        self.assertIn('Pièce pendant la panne', self.ligne(mid)['projets']['pieces']['texte'])

    def test_base_integree_choisie_des_le_premier_jour(self):
        B.noter_choix(self.d, {'moteur': 'postgresql', 'etat': 'a_regler', 'origine': 'neuve'})      # poste neuf : rien à reprendre, aucune date de copie à dire
        r = self.api('m56134/conduite/base-continuer', {}, self.cookie)
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(B.choix(self.d)['moteur'], 'sqlite')

    def test_reglages_de_la_base(self):
        secret = Path(self.f.c['state_dir']).joinpath(*B.SECRET)
        r = {'hote': 'pg.cabinet.test', 'port': '5432', 'base': 'conduite', 'utilisateur': 'axiorhub', 'mot_de_passe': 'premier-secret'}
        essais = []
        with patch('agent.base134.essayer', lambda desk, x: essais.append(B.parametres(desk, x)) or {'ok': True, 'version': '17.2', 'chiffree': True}), \
                patch('agent.base134.ouvrir_postgresql', lambda desk, x: B.ouvrir_sqlite(desk, Path(self.f.c['state_dir']) / 'faux-serveur.sqlite3')):
            x = self.api('m56134/conduite/base-essayer', r, self.cookie)
            self.assertTrue(x['status'].startswith('200'), x['body'])
            self.assertEqual((essais[0]['sslmode'], essais[0]['password']), ('verify-full', 'premier-secret'))
            self.assertNotIn(b'premier-secret', x['body'] if isinstance(x['body'], bytes) else x['body'].encode())
            self.assertEqual((secret.exists(), B.choix(self.d)['moteur']), (False, 'sqlite'))      # un essai ne laisse rien
            self.assertTrue(self.api('m56134/conduite/base-passer', r, self.cookie)['status'].startswith('200'))
            self.assertEqual(B.choix(self.d)['moteur'], 'postgresql')
            self.assertNotIn('premier-secret', json.dumps(B.choix(self.d)))
            self.assertNotIn(b'premier-secret', secret.read_bytes())                                # rangé chiffré
            autre = self.api('m56134/conduite/base-passer', {**r, 'hote': 'autre.cabinet.test'}, self.cookie)
            self.assertIn('Revenez d’abord', json.loads(autre['body'])['message'])
            self.assertTrue(self.api('m56134/conduite/base-passer', {**r, 'mot_de_passe': 'second-secret'}, self.cookie)['status'].startswith('200'))
            self.assertEqual(essais[-1]['password'], 'second-secret')
        with patch('agent.base134.essayer', side_effect=Stop('base134_acces_refuse')):
            self.assertFalse(self.api('m56134/conduite/base-passer', {**r, 'mot_de_passe': 'faux'}, self.cookie)['status'].startswith('200'))
        self.assertEqual(B.parametres(self.d, B.choix(self.d))['password'], 'second-secret')

    def test_postgresql_prepare_pour_moi(self):
        secret = Path(self.f.c['state_dir']).joinpath(*B.SECRET)
        saisie = {'hote': '127.0.0.1', 'port': '5432', 'admin': 'postgres', 'admin_mot_de_passe': 'admin-fictif'}
        rendu = {'hote': '127.0.0.1', 'port': '5432', 'certificat': None, 'base': 'axiorhub_x', 'utilisateur': 'axiorhub_x', 'mot_de_passe': 'tire-au-hasard'}
        with patch('agent.base134_creer.detecter', return_value=5433):
            page = self.request('/conduite', cookie=self.cookie, query='vue=base')['body']
        self.assertIn('PostgreSQL répond sur cet ordinateur (port 5433)', page)
        self.assertIn('Préparer PostgreSQL pour moi', page)
        with patch('agent.base134_creer.creer', return_value=rendu), patch('agent.base134.essayer', side_effect=Stop('base134_indisponible')):
            self.assertFalse(self.api('m56134/conduite/base-creer', saisie, self.cookie)['status'].startswith('200'))
        self.assertEqual((secret.exists(), B.choix(self.d)['moteur']), (False, 'sqlite'))             # échec : rien n'a changé
        with patch('agent.base134_creer.creer', return_value=rendu), patch('agent.base134.essayer', return_value={'ok': True, 'version': '17.2', 'chiffree': False}), \
                patch('agent.base134.ouvrir_postgresql', lambda desk, x: B.ouvrir_sqlite(desk, Path(self.f.c['state_dir']) / 'faux-serveur.sqlite3')):
            r = self.api('m56134/conduite/base-creer', saisie, self.cookie)
            self.assertTrue(r['status'].startswith('200'), r['body'])
            self.assertEqual((B.choix(self.d)['moteur'], B.choix(self.d)['base']), ('postgresql', 'axiorhub_x'))
            traces = json.dumps([tuple(x) for x in self.d.db.execute('SELECT * FROM audit')], ensure_ascii=False, default=str) + json.dumps(B.choix(self.d))
            self.assertIn('axiorhub_x', traces)
            for mot in ('admin-fictif', 'tire-au-hasard'):
                self.assertNotIn(mot, traces)
            self.assertIn('Revenez d’abord', json.loads(self.api('m56134/conduite/base-creer', saisie, self.cookie)['body'])['message'])
        self.assertFalse(W.allowed('avocat', 'POST', W.PREFIXE + 'base-creer'))

    def test_postgresql_prepare_par_le_serveur(self):
        chemin = Path(self.f.c['state_dir']) / 'mot-de-passe'
        chemin.write_text('engendre-par-le-serveur\n', encoding='utf-8')
        chemin.chmod(0o600)
        with patch.dict('os.environ', {'AXIORHUB_CONDUITE_PG_HOTE': 'conduite-db', 'AXIORHUB_CONDUITE_PG_SECRET': str(chemin)}):
            self.assertIn('Utiliser le PostgreSQL de ce serveur', self.request('/conduite', cookie=self.cookie, query='vue=base')['body'])
            p = B.parametres(self.d, B.decrit_par_installation(self.d))
            self.assertEqual((p['host'], p['sslmode'], p['password']), ('conduite-db', 'prefer', 'engendre-par-le-serveur'))
            vus = []
            with patch('agent.base134.essayer', lambda desk, x: vus.append(x) or {'ok': True, 'version': '17.2', 'chiffree': False}), \
                    patch('agent.base134.ouvrir_postgresql', lambda desk, x: B.ouvrir_sqlite(desk, Path(self.f.c['state_dir']) / 'faux-serveur.sqlite3')):
                self.assertTrue(self.api('m56134/conduite/base-passer', {'installation': '1'}, self.cookie)['status'].startswith('200'))
            self.assertEqual((vus[0]['liaison'], B.choix(self.d)['hote']), ('interne', 'conduite-db'))
        self.assertEqual(B.parametres(self.d, B.choix(self.d))['sslmode'], 'verify-full')           # sans l'installation, plus d'exception

    def test_sauvegarde_dit_quand_postgresql_manque(self):
        from agent import sauvegarde5688 as SV
        cible = Path(self.f.c['state_dir']).parent / 'archives134'
        cible.mkdir(exist_ok=True)
        with patch('agent.sauvegarde5688.cle_active', lambda desk: b'k' * 32), patch('agent.sauvegarde5688.dossier', lambda desk, cfg=None: cible), \
                patch('agent.sauvegarde5688.plan', side_effect=lambda desk, cfg=None: ([], [])), patch('agent.sauvegarde5688._espace'), \
                patch('agent.sauvegarde5688.controler'), patch('agent.sauvegarde5688._inscriptible'), \
                patch('agent.sauvegarde5688.ecrire_archive', self._archive):
            self.d.setting(SV.META_CLE, {'n': 2, 'r': 1, 'p': 1, 'sel': 'x'})
            B.noter_choix(self.d, {'moteur': 'postgresql', 'etat': 'actif', 'hote': '127.0.0.1', 'port': 1, 'base': 'x', 'utilisateur': 'x'})
            with patch('agent.base134.ouvrir_postgresql', side_effect=Stop('base134_indisponible')), self.assertRaises(Stop) as r:
                SV.executer(self.d, 'manuel')
            self.assertEqual(str(r.exception), 'copie_base_impossible')
            ligne = self.d.db.execute('SELECT statut,avertissements FROM sauvegardes5688 ORDER BY debut DESC LIMIT 1').fetchone()
            self.assertEqual(ligne[0], 'echec')
            self.assertIn('PostgreSQL ne répond pas', ligne[1])
            B.noter_choix(self.d, {'moteur': 'sqlite', 'etat': 'actif'})
            self.assertEqual(SV.executer(self.d, 'manuel')['statut'], 'reussie')

    @staticmethod
    def _archive(desk, partie, cle, kdf, ident, entrees, avertissements, verifier=None):
        Path(partie).write_bytes(b'x')
        return {'taille': 1, 'sha256': 'x', 'fichiers': 1, 'avertissements': list(avertissements), 'bases_en_echec': []}

    def test_installation_neuve_ou_existante(self):
        neuve = Path(self.f.c['state_dir']) / 'neuve'
        neuve.mkdir()
        d = Desk({**self.f.c, 'state_dir': str(neuve)})
        try:
            self.assertEqual((B.choix(d)['moteur'], B.choix(d)['etat']), ('postgresql', 'a_regler'))
            self.assertEqual(W.queue_items(d), [])                                  # un réglage n'est pas une décision de dossier…
            self.assertIn('Choisir la base de la conduite', W.a_regler_html(d, '', 'administrateur'))   # … il se voit sur Aujourd'hui
            self.assertEqual(W.a_regler_html(d, '', 'avocat'), '')
        finally:
            d.db.close()
        ancienne = Path(self.f.c['state_dir']) / 'ancienne'
        ancienne.mkdir()
        db = sqlite3.connect(ancienne / 'desk.sqlite3')
        db.execute('CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)')
        db.commit()
        db.close()
        d = Desk({**self.f.c, 'state_dir': str(ancienne)})
        try:
            self.assertEqual((B.choix(d)['moteur'], B.choix(d)['etat']), ('sqlite', 'actif'))
        finally:
            d.db.close()

    def test_tick_ne_reveille_que_s_il_y_a_a_faire(self):
        X._etat_tick.clear()
        self.assertTrue(X.tick(self.d, 1000.0))                                    # premier passage : complet
        self.d.db.execute("UPDATE jobs SET status='done'")
        self.d.db.commit()
        self.tourner()
        self.assertFalse(X.tick(self.d, 1060.0))
        self.creer()
        self.assertTrue(X.tick(self.d, 1120.0))
        self.assertEqual(json.loads(self.d.db.execute("SELECT args FROM jobs WHERE kind='conduite134' ORDER BY id DESC LIMIT 1").fetchone()[0]).get('matter'), None)


if __name__ == '__main__':
    unittest.main()

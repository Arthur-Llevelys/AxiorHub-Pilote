"""5.6.121 (lot PC, lot PM2) : « Prendre en charge » — Préparer ma réponse, Relire ce contrat, Faire le point sur ce dossier ; trames et
playbook par défaut.

Faux modèle LOCAL sur l'adresse de bouclage (``faux_flux56121``), fausse messagerie IMAP (``fake_imap440``), stockage local des dossiers,
application réelle (WSGI). Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée et relevée : aucun réseau réel.
Données fictives (DURAND, MARTIN, KERVILAC, DOS-001, example.test) ; dates relatives au jour du cabinet (``dates_relatives``).
"""
import io
import json
import socket
import unittest
from unittest.mock import patch
import zipfile

import dates_relatives
from fake_imap440 import FakeIMAP
from faux_flux56121 import FauxFlux
from faux_pec56121 import CLAUSES, courriel, docx_paragraphes, reponse_modele
import test_v440_web as tw
from agent import prise_en_charge56121 as PC, trames_defaut56121 as TD
from agent.common import Stop, private_json
from agent.desk import Desk

LOCAUX = ('127.0.0.1', 'localhost', '::1')
ADMIN = ('cabinet', 'administrateur')
CONTRAT = '/Dossiers/DEMO/Contrat de prestation MARTIN.docx'


class Base(unittest.TestCase):
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        self.resolus = []
        vrai = socket.getaddrinfo

        def garde(host, *a, **k):
            self.resolus.append(host)
            if str(host) not in LOCAUX:
                raise OSError('résolution refusée pendant les essais : %s' % host)
            return vrai(host, *a, **k)
        g = patch('socket.getaddrinfo', garde)
        g.start()
        self.addCleanup(g.stop)
        self.faux = FauxFlux(delai_premier=0, delai=0)
        self.faux.reponse = reponse_modele
        self.addCleanup(self.faux.arreter)
        self.stockage = self.f.base / 'stockage'
        (self.stockage / 'Dossiers' / 'DEMO').mkdir(parents=True)
        self.f.c['nextcloud'] = {'local_path': str(self.stockage), 'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']}
        self.f.c['ollama'] = {'url': self.faux.url, 'model': 'faux-flux', 'timeout_seconds': 20, 'num_ctx': 65536}
        self.f.c['calendar']['urls'] = []
        private_json(self.config, self.f.c)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.brouillons = len(FakeIMAP.folders['Drafts'])

    def appends(self):
        return [x for x in FakeIMAP.log if 'APPEND' in str(x).upper()]

    def rien_envoye(self):
        self.assertFalse(FakeIMAP.folders.get('Sent'), 'un message a été placé dans « Envoyés »')
        self.assertFalse([h for h in self.resolus if str(h) not in LOCAUX], 'résolution hors bouclage : %r' % self.resolus)

    def travailler(self):
        """Exécute la file comme le travailleur, sources du dossier simulées (un document), sans recherche juridique ni registre externe."""
        class Index:
            def sources(self, *a, **k):
                return ([{'id': 'doc-dossier-1', 'kind': 'document', 'path': '/Dossiers/DEMO/Relance MARTIN.docx', 'title': 'Relance MARTIN',
                          'excerpt': 'Relance adressée à MARTIN le mois dernier, restée sans réponse.', 'partial': False, 'modified': '2026-11-01'}],
                        {'documents': 1})
        d = Desk(self.f.c)
        d.worker_id = 'essai'
        try:
            with patch('agent.intelligence.source_index', return_value=Index()), \
                    patch('agent.juridique5649.is_legal_question', return_value=False), \
                    patch('agent.societe5688.avant', return_value={'societes': [], 'canal': 'courriel', 'propositions': []}):
                n = 0
                while n < 5 and d.work_once():
                    n += 1
        finally:
            d.db.close()
        return n


class PreparerMaReponse(Base):
    def test_brouillon_pieces_utilisees_manque_et_une_question_puis_depot_sur_geste(self):
        uid = FakeIMAP.add('INBOX', courriel())
        p = PC.proposer(self.desk, ADMIN, {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'})
        self.assertEqual([a['intention'] for a in p['actions']], ['reponse'])
        self.assertEqual(p['dossier']['id'], 'DOS-001', p)           # dossier retrouvé
        self.assertIn('Devis MARTIN.txt', p['pieces'])
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {'type': 'courriel', 'uid': uid, 'boite': 'INBOX', 'consigne': 'ton cordial'})
        self.assertEqual(v['etat'], 'en_cours', v)
        job = self.desk.db.execute('SELECT kind, args FROM jobs ORDER BY id DESC LIMIT 1').fetchone()
        self.assertEqual(job['kind'], 'prepare_draft')            # préparation SANS dépôt (et non prepare_reply)
        args = json.loads(job['args'])
        self.assertEqual((args['matter'], args['pieces_jointes'], args['instruction']), ('DOS-001', 'oui', 'ton cordial'))
        self.assertGreaterEqual(self.travailler(), 1)
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertEqual(v['etat'], 'a_completer', v)
        r = v['resultat']
        self.assertIn('devis de la société MARTIN', r['projet'])
        utilisees = [x['libelle'] for x in r['utilisees']]
        self.assertIn('Le courriel reçu', utilisees)
        self.assertIn('Devis MARTIN.txt', utilisees)
        self.assertIn('Relance MARTIN', utilisees)
        self.assertTrue(any('date de livraison convenue avec MARTIN' in x for x in r['manque']), r['manque'])
        self.assertTrue(any('Plan des locaux.pdf' in x for x in r['manque']), r['manque'])
        # UNE question précise, sur l'information manquante ; rien n'est supposé à sa place
        self.assertIn('date de livraison convenue avec MARTIN', v['question']['texte'])
        self.assertIn('[À COMPLÉTER', r['projet'])
        # rien n'est déposé ni envoyé sans geste
        self.assertEqual(len(FakeIMAP.folders['Drafts']), self.brouillons)
        self.assertFalse(self.appends())
        # le projet est référencé dans « À relire »
        self.assertTrue(self.desk.db.execute('SELECT 1 FROM manual_drafts WHERE mail_key=?', (v['cible']['cle'],)).fetchone())
        # réponse à la question : le repère est remplacé (sans IA), le reste est gardé
        appels = len(self.faux.requetes)
        v = PC.repondre_question(self.desk, ADMIN, v['id'], 'le 15 du mois prochain')
        self.assertEqual(len(self.faux.requetes), appels)
        self.assertNotIn('[À COMPLÉTER', v['resultat']['projet'])
        self.assertIn('le 15 du mois prochain', v['resultat']['projet'])
        # une seule question à la fois : la suivante porte sur la pièce jointe illisible (jamais présentée comme lue)
        self.assertEqual(v['etat'], 'a_completer', v)
        self.assertEqual(v['question']['genre'], 'piece')
        self.assertIn('Plan des locaux.pdf', v['question']['texte'])
        self.assertNotIn('Plan des locaux.pdf', [x['libelle'] for x in v['resultat']['utilisees']])
        # le geste : dépôt dans Brouillons, rien d'envoyé
        out = PC.deposer(self.desk, ADMIN, v['id'])
        self.assertIn('Rien n’a été envoyé', out['message'])
        self.assertEqual(len(FakeIMAP.folders['Drafts']), self.brouillons + 1)
        from email import message_from_bytes, policy
        brut = list(FakeIMAP.folders['Drafts'].values())[-1]['raw']
        msg = message_from_bytes(brut, policy=policy.default)
        self.assertIn('le 15 du mois prochain', msg.get_body(('plain', 'html')).get_content())
        self.rien_envoye()

    def test_sans_dossier_retrouve_creation_en_un_clic_puis_preparation(self):
        # 5.6.121 (lot SVA, SV1) : aucun dossier retrouvé n'est plus une question bloquante : la réponse part SANS dossier, et la création du
        # dossier (préremplie) est proposée APRÈS coup ; elle relance la préparation dans le dossier créé
        uid = FakeIMAP.add('INBOX', courriel(objet='Demande de rendez-vous (fictif)', expediteur='Paul ZORVAL <zorval@example.test>', mid='<pc121-2@example.test>',
                                             pieces=False, corps='Bonjour Maître,\nJe souhaite vous consulter sur un litige commercial.\nPaul ZORVAL'))
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'})
        self.assertEqual(v['etat'], 'en_cours', v)
        prop = v['resultat']['dossier_propose']
        self.assertEqual(prop['client_name'], 'Paul ZORVAL')
        self.assertEqual(prop['correspondent'], 'zorval@example.test')
        self.assertEqual(prop['title'], 'Demande de rendez-vous (fictif)')
        args = json.loads(self.desk.db.execute("SELECT args FROM jobs WHERE kind='prepare_draft' ORDER BY id DESC LIMIT 1").fetchone()['args'])
        self.assertEqual((args['matter'], args['sans_dossier']), ('', 'oui'))
        self.assertEqual([c['corriger'] for c in v['choix'] if c['quoi'] == 'Dossier'], ['dossier'])
        with self.assertRaises(Stop) as ctx:                                       # pendant la préparation : attendre le résultat
            PC.choisir_dossier(self.desk, ADMIN, v['id'], {'mode': 'creer'})
        self.assertEqual(str(ctx.exception), 'travail_en_cours')
        self.travailler()
        with patch('agent.workspace.create_matter', side_effect=self._creer):
            v2 = PC.choisir_dossier(self.desk, ADMIN, v['id'], {'mode': 'creer'})
        self.assertEqual(v2['etat'], 'en_cours', v2)
        args = json.loads(self.desk.db.execute("SELECT args FROM jobs WHERE kind='prepare_draft' ORDER BY id DESC LIMIT 1").fetchone()['args'])
        self.assertEqual(args['matter'], v2['dossier']['id'])
        self.assertEqual(self.desk.db.execute('SELECT etat FROM pec56121_travaux WHERE id=?', (v['id'],)).fetchone()[0], 'remplace')
        self.assertFalse(self.appends())

    def _creer(self, desk, args, dav):
        from agent.desk import save_matter
        ident = 'DOS-' + args['reference'][-3:]
        save_matter(desk.c, {'id': ident, 'client_name': args['client_name'], 'path': args['path'], 'references': [args['reference']],
                             'aliases': [args['client_name']], 'correspondents': []})
        return {'dossier': ident}

    def test_preparer_sans_dossier_ne_bloque_jamais(self):
        uid = FakeIMAP.add('INBOX', courriel(objet='Question (fictive)', expediteur='Paul ZORVAL <zorval@example.test>', mid='<pc121-3@example.test>', pieces=False))
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'})
        self.assertEqual(v['etat'], 'en_cours')          # 5.6.121 (lot SVA, SV1) : préparée sans dossier d'office, sans choix préalable
        self.travailler()
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertIn(v['etat'], ('pret', 'a_completer'), v)
        self.assertTrue(any('Aucun dossier rattaché' in x for x in v['resultat']['manque']))
        self.assertFalse(self.appends())

    def test_cible_absente_question_precise_sans_erreur(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {})
        self.assertEqual(v['etat'], 'a_preciser')
        self.assertIn('Quel courriel', v['message'])
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {})
        self.assertEqual(v['etat'], 'a_preciser')
        self.assertIn('Quel dossier', v['message'])
        self.assertEqual([x['id'] for x in v['dossiers']], ['DOS-001'])

    def test_intention_de_texte(self):
        self.assertEqual(PC.intention_de_texte('Prépare ma réponse à ce courriel'), 'reponse')
        self.assertEqual(PC.intention_de_texte('Relis le contrat MARTIN'), 'contrat')
        self.assertEqual(PC.intention_de_texte('Où en est le dossier DURAND ?'), 'point')
        self.assertEqual(PC.intention_de_texte('Bonjour'), '')


def lire(raw, partie='word/document.xml'):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read(partie).decode('utf-8')


class RelireCeContrat(Base):
    def setUp(self):
        super().setUp()
        (self.stockage / CONTRAT.lstrip('/')).write_bytes(docx_paragraphes(CLAUSES))

    def lancer(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        self.assertEqual(v['etat'], 'en_cours')
        PC.executer(self.desk, v['id'])
        return PC.vue(self.desk, ADMIN, v['id'])

    def test_word_modifications_suivies_et_tableau_avec_playbook_par_defaut(self):
        v = self.lancer()
        self.assertIn(v['etat'], ('pret', 'a_completer'), v)
        r = v['resultat']
        self.assertEqual(r['playbook']['source'], 'defaut')
        self.assertIn('à adapter', r['playbook']['mention'])
        self.assertEqual(r['modifications'], 2)
        noms = [f['nom'] for f in r['fichiers']]
        self.assertEqual(len(noms), 2, noms)
        from agent import suite56122
        import json
        liens = self.desk.db.execute('SELECT * FROM hv56122_usages WHERE travail=?',(v['id'],)).fetchall()
        self.assertEqual(len(liens),2)
        for ligne in liens:
            self.assertEqual([x['path'] for x in json.loads(ligne['sources'])],[CONTRAT])
            actions = suite56122.ouvrir_word(self.desk,'/cab',[dict(nature='document',cle=ligne['document'])],ADMIN)
            self.assertIn('/documents/edit?vue=scindee',actions[0]['href'])
        suivi = (self.stockage / r['fichiers'][0]['chemin'].lstrip('/')).read_bytes()
        doc = lire(suivi)
        self.assertIn('<w:ins', doc)
        self.assertIn('<w:del', doc)
        self.assertIn('douze derniers mois', doc)
        self.assertIn('trackRevisions', lire(suivi, 'word/settings.xml'))
        tableau = TD.texte_docx((self.stockage / r['fichiers'][1]['chemin'].lstrip('/')).read_bytes())
        self.assertIn('Points à négocier', tableau)
        self.assertTrue(any('Playbook par défaut' in x for x in tableau))
        self.assertTrue(any('Aucune clause de ce type relevée' in x for x in tableau))     # confidentialité absente du contrat
        self.assertTrue(all(f['verifie'] for f in r['fichiers']))
        self.assertEqual(r['technique']['ecartees'], 1)
        self.assertEqual(v['question']['texte'], 'KERVILAC accepte-t-elle un plafond égal au prix annuel ?')
        for f in r['fichiers']:                                                        # inscrits au registre commun : « À relire »
            self.assertTrue(self.desk.db.execute('SELECT 1 FROM prepared_items5689 WHERE path=?', (f['chemin'],)).fetchone())
        self.assertFalse(self.appends())
        self.rien_envoye()
        # la note interne du modèle n'entre ni dans le Word ni dans le tableau
        self.assertNotIn('repli possible', doc + ' '.join(tableau))

    def test_playbook_publie_du_cabinet_prime(self):
        from agent import playbook5689 as P
        pb = P.creer(self.desk, {'domaine': 'contrats', 'juridiction': 'FR', 'cote': 'client', 'titre': 'Playbook KERVILAC',
                                 'regles': [{'cle': 'responsabilite_plafond', 'clause_type': 'responsabilite', 'position': 'Plafond au double du prix annuel.',
                                             'risque': 'eleve'}]}, 'cabinet', 'avocat')
        P.publier(self.desk, pb['id'] if isinstance(pb, dict) else pb, 'cabinet', 'avocat')
        self.assertEqual(TD.playbook_pour(self.desk)['source'], 'cabinet')
        v = self.lancer()
        self.assertEqual(v['resultat']['playbook']['source'], 'cabinet')
        self.assertEqual(v['resultat']['modifications'], 1)                   # la règle du prix n'existe pas dans ce playbook : écartée

    def test_sans_modele_disponible_le_tableau_est_rendu_quand_meme(self):
        self.faux.code = 503
        v = self.lancer()
        self.assertIn(v['etat'], ('pret', 'a_completer'), v)
        self.assertEqual(v['resultat']['modifications'], 0)
        self.assertEqual(len(v['resultat']['fichiers']), 1)
        self.assertTrue(any('non préparées' in x for x in v['resultat']['remarques']))    # 5.6.121 (lot SVA, SV6) : une remarque, sans bandeau
        self.assertFalse(any('non préparées' in x for x in v['resultat']['a_verifier']))

    def test_document_hors_du_dossier_refuse_neutre(self):
        with self.assertRaises(Stop) as ctx:
            PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': '/Autre/Contrat.docx'}, lancer=False)
        self.assertEqual(str(ctx.exception), 'introuvable')


class FaireLePoint(Base):
    def test_point_word_chronologie_sourcee_actions_echeances_a_confirmer(self):
        from agent import echeances450, modele5651
        modele5651.ensure_schema(self.desk)
        passe = dates_relatives.jour(-20).isoformat()
        modele5651._upsert_assertion(self.desk, 'DOS-001', 'fait', 'Relance adressée à MARTIN, restée sans réponse.', 'document',
                                     [{'path': '/Dossiers/DEMO/Relance MARTIN.pdf', 'page': 1}], date=passe, precision='jour', review_state='enregistre')
        self.desk.db.commit()
        echeances450.ensure_schema(self.desk)
        futur = dates_relatives.jour(30).isoformat()
        self.desk.db.execute("INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,note,created,updated) "
                             "VALUES('e1','DOS-001','delai_fictif','acte',?,?,'a_confirmer','calcul','Délai de réponse (fictif)',?,?)",
                             (passe, futur, passe, passe))
        self.desk.db.commit()
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        PC.executer(self.desk, v['id'])
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertEqual(v['etat'], 'pret', v)
        r = v['resultat']
        self.assertEqual(len(r['fichiers']), 1)
        f = r['fichiers'][0]
        self.assertTrue(f['verifie'])
        self.assertTrue(self.desk.db.execute("SELECT 1 FROM prepared_items5689 WHERE path=? AND production_state='verified'", (f['chemin'],)).fetchone())
        texte = TD.texte_docx((self.stockage / f['chemin'].lstrip('/')).read_bytes())
        self.assertIn('Chronologie sourcée', texte)
        self.assertTrue(any('Relance adressée à MARTIN' in x for x in texte))
        self.assertTrue(any('Relance MARTIN.pdf p. 1' in x for x in texte))          # source citée
        self.assertIn('Échéances à confirmer', texte)
        self.assertTrue(any(x == 'à confirmer' for x in texte), texte)
        self.assertTrue(any('Mettre MARTIN en demeure' in x for x in texte))         # action proposée AVEC source
        self.assertFalse(any('Action sans appui' in x for x in texte))               # action sans source écartée
        self.assertTrue(any('écartée' in x for x in r['remarques']))                 # 5.6.121 (lot SVA, SV6) : remarque, jamais « à vérifier »
        self.assertFalse(self.appends())
        self.rien_envoye()

    def test_ia_indisponible_le_point_est_rendu(self):
        self.faux.code = 503
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        PC.executer(self.desk, v['id'])
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertEqual(v['etat'], 'pret', v)
        self.assertEqual(len(v['resultat']['fichiers']), 1)

    def test_fil_perdu_signale_interrompu(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        self.desk.db.execute("UPDATE pec56121_travaux SET maj='2000-01-01T00:00:00+00:00' WHERE id=?", (v['id'],))
        self.desk.db.commit()
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertEqual(v['etat'], 'interrompu')
        self.assertIn('relancez', v['message'])


class TramesParDefaut(Base):
    def test_trois_parcours_trame_par_defaut_puis_celle_du_cabinet(self):
        prets = {x['cle']: x for x in PC.parcours_prets(self.desk)}
        self.assertEqual(set(prets), {'courriels', 'contrats', 'contentieux_commercial'})
        self.assertTrue(all(x['trame']['source'] == 'defaut' for x in prets.values()))
        self.assertEqual(prets['contrats']['playbook']['source'], 'defaut')
        for t in TD.TRAMES:
            nom, raw = TD.trame(t)
            self.assertIn('par défaut', nom)
            self.assertEqual(raw, TD.trame(t)[1])                               # octets déterministes
            self.assertIn('Trame par défaut', lire(raw, 'word/header1.xml'))
            self.assertNotIn('vbaProject', ' '.join(zipfile.ZipFile(io.BytesIO(raw)).namelist()))
        from agent import modele_docx56109 as M
        nom, raw = TD.trame('contrat')
        m = M.importer(self.desk, 'cabinet', 'avocat', raw, 'Contrat du cabinet', 'contrat', 'FR', '', '', 'cle-pc121-import-1')
        self.assertEqual(TD.trame_pour(self.desk, 'contrat')['source'], 'defaut')    # importé mais pas validé : la trame par défaut sert encore
        M.valider(self.desk, 'cabinet', 'avocat', {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], 'cle-pc121-valid-1')
        self.assertEqual(TD.trame_pour(self.desk, 'contrat')['source'], 'cabinet')   # la sienne prime dès qu'elle est validée

    def test_playbook_par_defaut_marque_a_adapter_et_lisible(self):
        pb = TD.playbook_defaut()
        self.assertTrue(pb['a_adapter'])
        self.assertIn('à adapter', pb['mention'])
        self.assertGreaterEqual(len(pb['regles']), 8)
        self.assertTrue(all(r['a_adapter'] for r in pb['regles']))
        from agent import playbook5689 as P
        self.assertTrue(all(r['risque'] in P.RISQUES for r in pb['regles']))
        types = {k for k, _ in P.TYPES_CLAUSE} | {'autre'}
        self.assertTrue(all(r['clause_type'] in types for r in pb['regles']))


class Registre(Base):
    def test_trois_travaux_declares_au_niveau_preparer(self):
        from agent import outils56121 as ot
        for nom in ('preparer_ma_reponse', 'relire_contrat', 'faire_le_point'):
            o = ot.outil(nom)
            self.assertEqual(o['niveau'], 'preparer')
        ctx = ot.Contexte(self.desk, 'cabinet', 'administrateur', canal='essai', essai=True)
        out = ot.appeler(ctx, 'faire_le_point', {'dossier': 'DOS-001'})
        self.assertTrue(out['essai'])
        self.assertFalse(self.desk.db.execute("SELECT name FROM sqlite_master WHERE name='pec56121_travaux'").fetchone() and
                         self.desk.db.execute('SELECT 1 FROM pec56121_travaux').fetchone())


class Interface(Base):
    def test_page_bouton_et_api(self):
        uid = FakeIMAP.add('INBOX', courriel(mid='<pc121-9@example.test>'))
        r = self.call('/prendre-en-charge', query='uid=%s&boite=INBOX' % uid)
        self.assertTrue(r['status'].startswith('200'), r['status'])
        html = r['body'].decode('utf-8')
        self.assertIn('data-pec121-lancer="reponse"', html)
        self.assertIn('Préparer ma réponse', html)
        self.assertIn('v56121-pec.js', html)
        self.assertNotIn('outil', html.lower().split('<main', 1)[-1].split('</main>', 1)[0] if '<main' in html else '')
        r = self.call('/api440/m56121/pec/proposer', query='dossier=DOS-001')
        self.assertTrue(r['status'].startswith('200'), r['body'][:300])
        d = json.loads(r['body'])
        self.assertEqual(d['actions'][0]['intention'], 'point')
        r = self.call('/api440/m56121/pec/lancer', 'POST', {'intention': 'inconnue', 'cible': {'type': 'dossier', 'dossier': 'DOS-001'}})
        self.assertTrue(r['status'].startswith('422'))
        self.assertIn('Travail inconnu', json.loads(r['body'])['message'])
        r = self.call('/api440/m56121/pec/lancer', 'POST', {'intention': 'point', 'cible': {'type': 'dossier', 'dossier': 'DOS-001'}}, csrf=False)
        self.assertTrue(r['status'].startswith('403'))
        r = self.call('/dossier', query='id=DOS-001')
        self.assertIn('data-pec121-bouton', r['body'].decode('utf-8'))

    def test_bouton_sur_un_document_word_du_dossier(self):
        html = PC.boutons_fichier_html(self.desk, {}, '/agent-courriel', 'nextcloud', CONTRAT, 'avocat', 'Contrat')
        self.assertIn('data-pec121-bouton', html)
        self.assertIn('chemin=', html)
        self.assertIn('dossier=DOS-001', html)
        self.assertEqual(PC.boutons_fichier_html(self.desk, {}, '/agent-courriel', 'nextcloud', '/Dossiers/DEMO/Note.pdf', 'avocat'), '')
        self.assertEqual(PC.boutons_fichier_html(self.desk, {}, '/agent-courriel', 'nextcloud', '/Ailleurs/Contrat.docx', 'avocat'), '')
        p = PC.proposer(self.desk, ADMIN, {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT})
        self.assertEqual([(a['intention'], a['recommandee']) for a in p['actions']], [('contrat', True), ('point', False)])

    def test_ancienne_interface_ne_bloque_plus_sans_dossier(self):
        lien = PC.lien_ancienne_interface('/agent-courriel', 'a' * 64)
        self.assertIn('Préparer ma réponse', lien)
        self.assertIn('/agent-courriel/prendre-en-charge?courriel=' + 'a' * 64, lien)
        self.assertNotIn('disabled', lien)


if __name__ == '__main__':
    unittest.main()

"""5.6.119 (lot B, B1) : règles du cabinet proposées à partir des corrections répétées.

Comportement vérifié : extraction des remplacements courts (phrase par phrase, casse et ponctuation ignorées), seuils (3 occurrences dans
au moins 2 dossiers ; portée « cabinet » seulement si deux personnes ont fait la même correction), exclusions (dossier réservé, dossier
exclu par la politique, mémoire coupée, correspondance entre avocats), écart puis reproposition après 3 nouvelles occurrences, décision dans
la carte « À retenir ? » (« Voir les exemples »), règle appliquée à la rédaction suivante, crochet de validation d'un livrable modifié, paires
pour l'entraînement (lot F), aucune donnée hors du poste (aucun réseau, dossier pseudonymisé, parties expurgées).

Données fictives (DURAND, MARTIN, KERVILAC, DOS-001 à DOS-003, example.test) ; aucun réseau.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent import corrections56119 as C
from agent import memoire5688 as M
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
AVOCAT = 'avocat@example.test'
MATTERS = [{'id': 'DOS-%03d' % i, 'client_name': nom, 'path': '/Dossiers/%s' % nom, 'references': ['DOS-%03d' % i], 'aliases': [nom],
            'correspondents': [{'email': '%s@example.test' % nom.lower(), 'role': 'client'}]}
           for i, nom in ((1, 'DURAND'), (2, 'MARTIN'), (3, 'ZORVAL'))]
PROPOSE = ('Monsieur DURAND a saisi le tribunal le 3 mars 2025. Vu les pièces versées aux débats, la demande est fondée. '
           'Il convient de noter que la société KERVILAC n’a pas répondu.')
VALIDE = ('Monsieur DURAND a saisi le tribunal le 3 mars 2025. Au visa des pièces versées aux débats, la demande est fondée. '
          'Il convient de noter que la société KERVILAC n’a pas répondu.')


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base = Path(t.name)
        (base / 'state').mkdir()
        private_json(base / 'matters.json', MATTERS)
        private_json(base / 'config.json', {'mode': 'drafts', 'state_dir': str(base / 'state'), 'matters_file': str(base / 'matters.json'),
                                            'nextcloud': {'roots': ['/Dossiers']}, 'documents': {}, 'ollama': {'model': 'test-local'},
                                            'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'],
                                                     'inbox': 'INBOX', 'sent': 'Sent', 'drafts': 'Drafts', 'from_address': 'cabinet@example.test'}})
        self.desk = Desk(load_config(str(base / 'config.json')))
        self.addCleanup(lambda: self.desk.db.close())
        # aucun réseau pendant les essais : toute connexion sortante fait échouer
        r = patch.object(socket.socket, 'connect', side_effect=AssertionError('connexion réseau tentée'))
        r.start()
        self.addCleanup(r.stop)

    def corriger(self, auteur, dossier, n=1, propose=PROPOSE, valide=VALIDE, **k):
        out = None
        for i in range(n):
            out = C.apprendre(self.desk, auteur, dossier, 'conclusions', propose, valide, source='%s-%s-%d-%s' % (auteur, dossier, i, len(propose)), **k)
        return out

    def propositions(self, owner=AVOCATE):
        return M.en_attente(self.desk, owner)


class Differences(unittest.TestCase):
    def test_remplacement_court_par_phrase(self):
        self.assertEqual(C.differences(PROPOSE, VALIDE), [('Vu les', 'Au visa des')])

    def test_casse_ponctuation_et_accord_ignores(self):
        self.assertEqual(C.differences('La Demande est fondée.', 'la demande, est fondée !'), [])
        self.assertEqual(C.differences('Le juge a statué sur la demande.', 'La juge a statué sur la demande.'), [])

    def test_ajout_ancre_sur_le_mot_voisin(self):
        out = C.differences('Nous contestons la demande adverse.', 'Nous contestons fermement la demande adverse.')
        self.assertEqual(out, [('contestons', 'contestons fermement')])

    def test_phrase_ajoutee_ou_reecrite_ignoree(self):
        self.assertEqual(C.differences('Première phrase.', 'Première phrase. Une phrase toute nouvelle sur le fond.'), [])
        self.assertEqual(C.differences('Le contrat est nul.', 'Aucune des stipulations invoquées par la défenderesse ne résiste à l’examen.'), [])

    def test_remplacement_trop_long_ignore(self):
        long_ = 'mot ' * 60
        self.assertEqual(C.differences('Début %s fin.' % long_, 'Début %s fin.' % long_.replace('mot', 'terme')), [])

    def test_empreinte_normalisee(self):
        self.assertEqual(C.empreinte('Vu les', 'Au visa des'), C.empreinte('vu  les,', 'AU VISA DES'))
        self.assertNotEqual(C.empreinte('Vu les', 'Au visa des'), C.empreinte('Au visa des', 'Vu les'))


class Seuils(Base):
    def test_trois_occurrences_dans_un_seul_dossier_ne_suffisent_pas(self):
        out = self.corriger(AVOCATE, 'DOS-001', 3)
        self.assertEqual(out['propositions'], [])
        self.assertEqual(self.propositions(), [])

    def test_trois_occurrences_dans_deux_dossiers_proposent_une_regle_personnelle(self):
        self.corriger(AVOCATE, 'DOS-001', 2)
        self.assertEqual(self.propositions(), [])
        out = self.corriger(AVOCATE, 'DOS-002', 1)
        self.assertEqual(len(out['propositions']), 1)
        p = out['propositions'][0]
        self.assertEqual((p['portee'], p['owner'], p['occurrences'], p['dossiers']), ('personne', AVOCATE, 3, 2))
        self.assertEqual(p['texte'], 'Écrire « Au visa des » plutôt que « Vu les ».')
        attente = self.propositions()
        self.assertEqual([(r['nature'], r['portee'], r['texte']) for r in attente], [('regle_redaction', 'personne', p['texte'])])
        self.assertEqual(self.propositions(AVOCAT), [])        # règle personnelle : visible de son seul auteur
        self.assertEqual(self.corriger(AVOCATE, 'DOS-003', 2)['propositions'], [])   # déjà proposée : pas de doublon

    def test_deux_personnes_portee_cabinet(self):
        self.corriger(AVOCATE, 'DOS-001', 2)
        out = self.corriger(AVOCAT, 'DOS-002', 1)
        self.assertEqual(out['propositions'][0]['portee'], 'cabinet')
        self.assertEqual([r['portee'] for r in self.propositions(AVOCAT)], ['cabinet'])
        self.assertEqual([r['portee'] for r in self.propositions(AVOCATE)], ['cabinet'])

    def test_une_occurrence_par_livrable(self):
        for _ in range(3):
            C.apprendre(self.desk, AVOCATE, 'DOS-001', 'conclusions', PROPOSE, VALIDE, source='meme-livrable')
            C.apprendre(self.desk, AVOCATE, 'DOS-002', 'conclusions', PROPOSE, VALIDE, source='autre-livrable')
        self.assertEqual(C.resume(self.desk, C.empreinte('Vu les', 'Au visa des'))['occurrences'], 2)
        self.assertEqual(self.propositions(), [])


class Exclusions(Base):
    def test_dossier_reserve(self):
        with patch.object(C, '_reserves', return_value={'DOS-002'}):
            self.corriger(AVOCATE, 'DOS-001', 2)
            out = self.corriger(AVOCATE, 'DOS-002', 2)
        self.assertEqual(out['exclu'], 'dossier réservé')
        self.assertEqual(self.propositions(), [])

    def test_registre_des_reserves_illisible(self):
        with patch.object(C, '_reserves', return_value=None):
            self.assertEqual(self.corriger(AVOCATE, 'DOS-001')['exclu'], 'dossier réservé')

    def test_dossier_exclu_par_la_politique(self):
        with patch.object(C, '_exclus_politique', return_value={'DOS-002'}):
            self.assertEqual(self.corriger(AVOCATE, 'DOS-002')['exclu'], 'dossier exclu par la politique du cabinet')

    def test_memoire_coupee(self):
        self.desk.setting('memoire5688:actif', False)
        self.assertEqual(self.corriger(AVOCATE, 'DOS-001')['exclu'], 'mémoire coupée par le réglage du cabinet')
        self.assertEqual(C.paires_pour_entrainement(self.desk), [])

    def test_correspondance_entre_avocats(self):
        out = C.apprendre(self.desk, AVOCATE, 'DOS-001', 'courrier', PROPOSE, 'Correspondance confidentielle entre avocats. ' + VALIDE, titre='Lettre au confrère')
        self.assertEqual(out['exclu'], 'correspondance entre avocats ou pièce confidentielle')
        out = C.apprendre(self.desk, AVOCATE, 'DOS-001', 'courrier', PROPOSE, VALIDE, titre='Lettre confidentielle')
        self.assertEqual(out['exclu'], 'correspondance entre avocats ou pièce confidentielle')

    def test_livrable_reserve(self):
        self.assertEqual(self.corriger(AVOCATE, 'DOS-001', reserve=True)['exclu'], 'dossier réservé')


class EcartEtDecision(Base):
    def proposer(self, auteurs=(AVOCATE, AVOCATE)):
        self.corriger(auteurs[0], 'DOS-001', 2)
        return self.corriger(auteurs[1], 'DOS-002', 1)['propositions'][0]

    def test_ecart_puis_reproposition_apres_trois_nouvelles_occurrences(self):
        p = self.proposer()
        out = M.decider(self.desk, AVOCATE, 'avocat', p['proposition'], 'ecarter')
        self.assertIn('ne reviendra pas', out['message'])
        passe = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec='seconds')
        self.desk.db.execute('UPDATE memoire5688 SET decide_le=? WHERE id=?', (passe, p['proposition']))
        plus_tot = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(timespec='seconds')
        self.desk.db.execute('UPDATE corrections56119 SET cree_le=?', (plus_tot,))      # occurrences d'avant l'écart
        self.desk.db.commit()
        self.assertEqual(self.corriger(AVOCATE, 'DOS-003', 2)['propositions'], [])     # 2 nouvelles : pas assez
        self.assertEqual(self.propositions(), [])
        neuve = self.corriger(AVOCATE, 'DOS-001', 1, propose=PROPOSE + ' Fin.', valide=VALIDE + ' Fin.')['propositions']
        self.assertEqual(len(neuve), 1)
        self.assertNotEqual(neuve[0]['proposition'], p['proposition'])
        self.assertEqual(neuve[0]['empreinte'], p['empreinte'])
        self.assertEqual(len(self.propositions()), 1)

    def test_regle_retenue_jamais_reproposee(self):
        p = self.proposer()
        M.decider(self.desk, AVOCATE, 'avocat', p['proposition'], 'retenir')
        self.assertEqual(self.corriger(AVOCATE, 'DOS-003', 4)['propositions'], [])

    def test_regle_personnelle_appliquee_a_la_redaction_suivante(self):
        from agent.apprentissage5651 import rules_for
        p = self.proposer()
        self.assertEqual(rules_for(self.desk, 'DOS-003', AVOCATE), [])              # rien avant la décision
        M.decider(self.desk, AVOCATE, 'avocat', p['proposition'], 'retenir')
        regles = rules_for(self.desk, 'DOS-003', AVOCATE)
        self.assertEqual([r['consigne'] for r in regles], ['Écrire « Au visa des » plutôt que « Vu les ».'])
        self.assertEqual(rules_for(self.desk, 'DOS-003', AVOCAT), [])               # personnelle : pas pour les autres
        with self.assertRaises(Stop):
            M.decider(self.desk, AVOCAT, 'avocat', p['proposition'], 'retenir')       # proposition d'une autre personne

    def test_regle_du_cabinet_appliquee_et_droit_de_valider(self):
        from agent.learning410 import applicable_context
        p = self.proposer((AVOCATE, AVOCAT))
        self.assertEqual(applicable_context(self.desk, 'DOS-003', 'document_drafting', record=False)['rules'], [])
        with patch('agent.membres5650.effective_rights', return_value={'valider': False}):
            with self.assertRaises(Stop) as ctx:
                M.decider(self.desk, 'assistant@example.test', 'assistant', p['proposition'], 'retenir')
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        M.decider(self.desk, AVOCAT, 'administrateur', p['proposition'], 'retenir')
        regles = applicable_context(self.desk, 'DOS-003', 'document_drafting', record=False)['rules']
        self.assertEqual([(r['scope'], r['instruction']) for r in regles], [('cabinet', 'Écrire « Au visa des » plutôt que « Vu les ».')])

    def test_carte_a_retenir_avec_exemples(self):
        self.proposer()
        html = M.panel_html(self.desk, AVOCATE)
        for morceau in ('À retenir ?', 'Règle de rédaction', 'Vous seulement', 'Voir les exemples', 'Corrigé 3 fois dans 2 dossiers, par 1 personne(s).',
                        'Avant :', 'Au visa des', 'Les règles de rédaction viennent des corrections', 'data-api="m5688/memoire/decider"'):
            self.assertIn(morceau, html)
        self.assertEqual(M.panel_html(self.desk, AVOCAT), '')


class Livrable(Base):
    """Crochet de validation : version 1 produite par AxiorHub, version 2 modifiée par l'avocat, validée → corrections inscrites."""

    def livrable(self, dossier, n):
        from agent import livrables5689 as L
        L.ensure_schema(self.desk)
        doc = 'doc-%s-%d' % (dossier, n)
        v1 = L._nouvelle_version(self.desk, {'service': 'docrequest520', 'object': 'req-%s-%d' % (dossier, n), 'version': '1', 'matter': dossier, 'kind': 'conclusions',
                                             'title': 'Conclusions %d' % n, 'path': '/Dossiers/x/conclusions-%d.docx' % n, 'sha256': 'a' * 63 + str(n)}, doc, 'sha256:v1-%d' % n)
        self.desk.db.commit()
        C.garder_version(self.desk, doc, 'sha256:v1-%d' % n, PROPOSE)
        courant = L._item(self.desk, v1)
        v2 = L._nouvelle_version(self.desk, {'service': 'documents5697', 'object': doc, 'version': 'v2-%d' % n, 'matter': dossier, 'kind': 'conclusions',
                                             'title': 'Conclusions %d' % n, 'path': courant['path'], 'sha256': 'b' * 63 + str(n),
                                             'provenance': {'auteur': AVOCATE}}, doc, 'sha256:v2-%d' % n, courant)
        self.desk.db.commit()
        C.garder_version(self.desk, doc, 'sha256:v2-%d' % n, VALIDE)
        return L, L._item(self.desk, v2)

    def test_validation_dun_livrable_modifie(self):
        for dossier, n in (('DOS-001', 1), ('DOS-001', 2), ('DOS-002', 3)):
            L, row = self.livrable(dossier, n)
            L.relire(self.desk, row['document_id'], row['version_id'], 'valide', AVOCAT, 'administrateur')
        self.assertEqual(C.resume(self.desk, C.empreinte('Vu les', 'Au visa des')), {'occurrences': 3, 'dossiers': 2, 'auteurs': 1})
        self.assertEqual([r['texte'] for r in self.propositions(AVOCATE)], ['Écrire « Au visa des » plutôt que « Vu les ».'])

    def test_lecture_personnelle_ou_version_non_modifiee(self):
        L, row = self.livrable('DOS-001', 1)
        self.assertEqual(C.apres_validation(self.desk, row, AVOCAT, 'valide', 'personnel')['corrections'], 0)
        L.ensure_schema(self.desk)
        doc = 'doc-seul'
        seul = L._nouvelle_version(self.desk, {'service': 'docrequest520', 'object': 'req-seul', 'version': '1', 'matter': 'DOS-001', 'kind': 'note',
                                               'title': 'Note', 'path': '/Dossiers/x/note.docx', 'sha256': 'c' * 64}, doc, 'sha256:seul')
        self.assertEqual(C.apres_validation(self.desk, L._item(self.desk, seul), AVOCAT)['exclu'], 'aucune modification')

    def test_texte_indisponible_sans_erreur(self):
        L, row = self.livrable('DOS-001', 1)
        self.desk.db.execute('DELETE FROM corrections56119_textes')
        self.desk.db.commit()

        def lire(desk, r):
            raise Stop('version_plus_disponible')
        self.assertEqual(C.apres_validation(self.desk, row, AVOCAT, lire=lire)['exclu'], 'texte_indisponible')


class TexteGardeAuDepot(Base):
    """Le dépôt d'une version par un producteur d'AxiorHub garde son texte (fichier relu et conforme) ; une version humaine n'est jamais gardée."""

    class Client:
        def __init__(self):
            self.files = {}

        def stat(self, path):
            if path not in self.files:
                raise Stop('fichier_nextcloud_introuvable')
            return {'path': path, 'etag': '"e1"', 'size': len(self.files[path]), 'modified': '', 'fileid': '1001'}

        def download(self, item):
            return self.files[item['path']]

    def deposer(self, service, chemin, texte):
        import hashlib
        from agent import livrables5689 as L
        L.ensure_schema(self.desk)
        brut = texte.encode('utf-8')
        client = self.Client()
        client.files[chemin] = brut
        res = L.reserve(self.desk, service, 'obj-' + service, '1', matter='DOS-001', kind='conclusions', title='Conclusions DURAND',
                        path=chemin, mime='text/plain', sha256=hashlib.sha256(brut).hexdigest())
        row = L.constater(self.desk, res, client, chemin, brut)
        return row

    def textes(self):
        C.ensure_schema(self.desk)
        return [r[0] for r in self.desk.db.execute('SELECT texte FROM corrections56119_textes')]

    def test_version_produite_gardee_au_depot(self):
        row = self.deposer('docrequest520', '/Dossiers/DURAND/conclusions.txt', PROPOSE)
        self.assertEqual(self.textes(), [PROPOSE])
        r = self.desk.db.execute('SELECT document_id, version_id FROM corrections56119_textes').fetchone()
        self.assertEqual((r[0], r[1]), (row['document_id'], row['version_id']))

    def test_version_humaine_jamais_gardee(self):
        self.deposer('documents5697', '/Dossiers/DURAND/conclusions-relues.txt', VALIDE)
        self.assertEqual(self.textes(), [])

    def test_format_non_lu_sans_erreur(self):
        from agent import livrables5689 as L
        L.ensure_schema(self.desk)
        row = self.deposer('docrequest520', '/Dossiers/DURAND/piece.pdf', '%PDF-1.4 fictif')
        self.assertEqual(self.textes(), [])
        self.assertEqual(row['production_state'], 'verified')


class DonneesLocales(Base):
    def test_dossier_pseudonymise_et_parties_expurgees(self):
        propose = 'Le conseil de MARTIN a écrit. Vu les pièces de MARTIN, la demande est fondée.'
        valide = 'Le conseil de MARTIN a écrit. Au visa des pièces de Monsieur MARTIN, la demande est fondée.'
        C.apprendre(self.desk, AVOCATE, 'DOS-002', 'conclusions', propose, valide, source='s1')
        rows = [dict(r) for r in self.desk.db.execute('SELECT * FROM corrections56119')]
        self.assertTrue(rows)
        brut = json.dumps(rows, ensure_ascii=False)
        self.assertNotIn('DOS-002', brut)
        self.assertNotIn('MARTIN', brut)
        self.assertIn('[PARTIE]', brut)
        self.assertRegex(rows[0]['dossier_pseudo'], r'^[0-9a-f]{16}$')
        self.assertEqual(C.dossier_pseudo(self.desk, 'DOS-002'), rows[0]['dossier_pseudo'])   # stable sur l'installation

    def test_paires_pour_entrainement(self):
        from agent import entrainement56119 as E
        self.corriger(AVOCATE, 'DOS-001', 2)
        p = self.corriger(AVOCATE, 'DOS-002', 1)['propositions'][0]
        C.apprendre(self.desk, AVOCATE, 'DOS-003', 'courrier', 'Je vous prie de bien vouloir agréer mes salutations.',
                    'Je vous prie de bien vouloir agréer mes salutations distinguées.', source='autre')
        paires = C.paires_pour_entrainement(self.desk)
        self.assertEqual(sorted((x['avant'], x['apres']) for x in paires),
                         [('Vu les', 'Au visa des'), ('salutations', 'salutations distinguées')])
        for x in paires:
            self.assertEqual(set(x), {'id', 'dossier', 'avant', 'apres', 'type_document'})
            self.assertRegex(x['dossier'], r'^[0-9a-f]{16}$')
        ex = E.collecter_corrections(self.desk)
        self.assertEqual(len(ex), 2)
        self.assertTrue(all(x['type'] == 'corrections' and x['sortie'] and x['instruction'].startswith('Corrige ce passage') for x in ex))
        M.decider(self.desk, AVOCATE, 'avocat', p['proposition'], 'ecarter')        # écartée : l'avocat n'en veut pas
        self.assertEqual([x['avant'] for x in C.paires_pour_entrainement(self.desk)], ['salutations'])
        with patch.object(C, '_reserves', return_value={'DOS-003'}):
            self.assertEqual(C.paires_pour_entrainement(self.desk), [])


if __name__ == '__main__':
    unittest.main()

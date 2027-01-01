"""5.6.135 : routines livrées « Audiences de la semaine prochaine » et « Nouveaux documents du cabinet ». Pièces, agendas et IA fictifs ; dates fixées, jamais celle du jour."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid
from zoneinfo import ZoneInfo

from agent import audiences_semaine135 as S, documents_entrants135 as E, dossiers5697 as D, routines5652 as rt, routines520
from agent.desk import Desk
from agent.index import DocumentIndex
import test_v5648 as t48

ADMIN, PARIS = ('admin', 'administrateur'), ZoneInfo('Europe/Paris')
LUNDI = date(2027, 2, 1)
CONVOCATION = ('TRIBUNAL JUDICIAIRE DE LYON\nRG n° 27/00123\nCONVOCATION\nDans l’affaire opposant ALPHA à BETA, vous êtes convoqué à l’audience de plaidoirie du mardi 16 février 2027 à 14h00, '
               'salle 5.')


class Base(t48.Base):
    def setUp(self):
        super().setUp()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        rt.migrate(self.d)
        self.ranges, self.questions = [], []

        def ranger(desk, row, nom, octets, owner, client=None, sous_dossier='', producteur=''):
            self.ranges.append((row['dossier'], nom, octets, sous_dossier))
            return {'nom': nom}

        def analyser(desk, mid, question, pieces=()):
            self.questions.append((mid, question, list(pieces)))
            return 'L’essentiel : l’audience approche. Confiance : moyen.', ['Un texte reste à lire.'], []
        for p in (patch('agent.ordalie56113.ranger_fichier', ranger), patch.object(S, 'analyser', analyser), patch('agent.calendriers5697.cibles', lambda desk, owner: []),
                  patch('agent.workplan._calendar_urls', lambda desk: []), patch.object(E, 'a_la_racine', lambda desk, passage, client=None: ([], ''))):
            p.start()
            self.addCleanup(p.stop)

    def dossier(self, titre, rg='', **k):
        r = D.creer(self.d, ADMIN, {'titre': titre, 'client': titre.split(' ')[0], 'nature': 'contentieux', 'rg': rg, **k}, uuid.uuid4().hex)
        self.d.db.commit()
        return r['id']

    def piece(self, mid, nom, texte, quand='Mon, 01 Feb 2027 08:00:00 GMT', erreur='', etag='e1'):
        idx = DocumentIndex(self.f.c['state_dir'])
        chemin = '/Dossiers/%s/%s' % (mid, nom)
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (mid, chemin, etag, quand, texte, erreur))
        idx.db.commit()
        idx.db.close()
        return chemin

    def evenement(self, url, titre, quand, uid='', lieu='', notes='', matter=''):
        debut = quand.astimezone(timezone.utc).isoformat()
        self.d.db.execute('INSERT INTO calendar_cache VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (uuid.uuid4().hex, uid or uuid.uuid4().hex, '', url, '', '', titre, notes, lieu, debut, debut, 1, matter, '[]', ''))
        self.d.db.commit()

    def snap(self, ident):
        r = dict(self.d.db.execute('SELECT * FROM routines5652 WHERE id=?', (ident,)).fetchone())
        return {**r, 'instruction': r.get('instruction') or ''}

    def rendre(self, module, ident, jour, oid='', **k):
        result = {'produit': [], 'a_decider': [], 'impossible': [], 'prochaine': ''}
        module.executer(self.d, oid, self.snap(ident), result, jour=jour, **k)
        return result, routines520.latest(self.d, 'r52:' + ident)['text']


class Livraison(Base):
    def test_posees_une_fois_et_jamais_remises(self):
        for ident, quand in ((S.IDENT, 'hebdomadaire'), (E.IDENT, 'jours')):
            r = self.snap(ident)
            self.assertEqual((r['enabled'], r['scope'], json.loads(r['schedule_json'])['freq']), (1, 'cabinet', quand))
            self.assertFalse(json.loads(r['permissions_json'])['effets_externes'])
        rt.delete(self.d, 'admin', 'administrateur', S.IDENT, 1)
        rt.migrate(self.d)
        self.assertFalse([r for r in rt.listing(self.d, 'admin', 'administrateur')['routines'] if r['id'] == S.IDENT and not r.get('deleted')])


class Audiences(Base):
    VENDREDI = date(2027, 2, 12)                           # semaine préparée : du 15 au 21 février

    def setUp(self):
        super().setUp()
        for p in (patch.object(S, 'relire_agendas', lambda desk, comptes, a, b: (self.noms, [])), patch.object(S, 'etat_du_dossier', lambda desk, mid, jour: {
                'lignes': ['3 pièces.'], 'manque': ['Pièces du bordereau non retrouvées : n° 4, Devis.'], 'depuis': '2026-11-03', 'pieces': 3})):
            p.start()
            self.addCleanup(p.stop)
        self.noms = {'agenda5697:g': 'Google', 'agenda5697:n': 'Nextcloud'}

    def test_semaine_suivante(self):
        for jour in (date(2027, 2, 8), self.VENDREDI, date(2027, 2, 14)):
            self.assertEqual(S.semaine(jour), (date(2027, 2, 15), date(2027, 2, 22)))

    def test_aucune_audience(self):
        self.evenement('agenda5697:g', 'Déjeuner avec un confrère', datetime(2027, 2, 16, 12, tzinfo=PARIS))
        self.evenement('agenda5697:g', 'Audience TJ Lyon', datetime(2027, 2, 23, 9, tzinfo=PARIS))
        _, texte = self.rendre(S, S.IDENT, self.VENDREDI)
        self.assertIn('Aucune audience la semaine prochaine.', texte)
        self.assertEqual(self.ranges, [])

    def test_deux_agendas_une_audience_et_ses_ecarts(self):
        mid = self.dossier('ALPHA / BETA', rg='27/00123')
        self.evenement('agenda5697:g', 'Plaidoirie TJ Lyon ALPHA RG 27/00123', datetime(2027, 2, 16, 14, tzinfo=PARIS), notes='Code d’accès : 4821B')
        self.evenement('agenda5697:n', 'Audience ALPHA RG 27/00123', datetime(2027, 2, 16, 9, tzinfo=PARIS))
        self.evenement('agenda5697:n', 'Référé TJ Paris GAMMA', datetime(2027, 2, 17, 10, tzinfo=PARIS))
        result, texte = self.rendre(S, S.IDENT, self.VENDREDI)
        self.assertIn('2 audience(s)', texte)
        self.assertIn('Date ou heure différente : 16/02/2027 09:00 (Nextcloud) ; 16/02/2027 14:00 (Google)', texte)
        self.assertIn('Présente dans un seul agenda : Nextcloud', texte)
        self.assertIn('Dossier à désigner', texte)                 # GAMMA : aucun dossier, jamais deviné
        for interdit in ('ALPHA', 'GAMMA', '4821'):
            self.assertNotIn(interdit, texte)
        self.assertEqual([(m, n) for m, n, *_ in self.ranges], [(mid, 'preparation-audience-2027-02-16.docx')])
        self.assertNotIn('4821', self.questions[0][1])
        self.assertIn('depuis le 03/11/2026', self.questions[0][1])
        self.assertEqual(result['a_decider'][0]['dossier'], mid)

    def test_mise_en_etat_sans_ia(self):
        self.dossier('ALPHA / BETA', rg='27/00123')
        self.evenement('agenda5697:g', 'Mise en état TJ Lyon RG 27/00123', datetime(2027, 2, 18, 9, tzinfo=PARIS))
        _, texte = self.rendre(S, S.IDENT, self.VENDREDI)
        self.assertEqual((self.questions, len(self.ranges)), ([], 1))
        self.assertIn('diligences seulement', texte)

    def test_dossier_reserve_tu(self):
        mid = self.dossier('ALPHA / BETA', rg='27/00123')
        self.evenement('agenda5697:g', 'Plaidoirie RG 27/00123', datetime(2027, 2, 16, 14, tzinfo=PARIS))
        with patch.object(S, '_reserves', lambda *a: frozenset({mid})):
            result, texte = self.rendre(S, S.IDENT, self.VENDREDI)
        self.assertNotIn('27/00123', texte)
        self.assertIn('1 audience(s) dans un dossier réservé', ' '.join(result['impossible']))


class Documents(Base):
    def setUp(self):
        super().setUp()
        self.scanner = 'SCAN'
        fichier = Path(self.f.c['matters_file'])
        fichier.write_text(json.dumps(json.loads(fichier.read_text(encoding='utf-8')) + [{'id': 'SCAN', 'client_name': '09 - Scanner', 'path': '/Dossiers/09 - Scanner', 'references': [], 'aliases': [],
                                                                                          'correspondents': []}]), encoding='utf-8')

    def journal(self):
        return {r['nom']: r['etat'] for r in self.d.db.execute('SELECT nom,etat FROM documents135')}

    def agenda(self):
        return [dict(r) for r in self.d.db.execute("SELECT title,starts,description FROM agenda5634 WHERE status='actif'")]

    def test_convocation_du_dossier_certain(self):
        mid = self.dossier('ALPHA / BETA', rg='27/00123')
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)
        self.piece(self.scanner, '2026-12-03 ancien courrier.pdf', 'Un vieux courrier sans suite.')
        result, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual(self.journal(), {'2027-02-01 convocation.pdf': 'traite', '2026-12-03 ancien courrier.pdf': 'anterieur'})
        self.assertIn('À voir en premier', texte)
        ev, = self.agenda()
        self.assertEqual(ev['starts'], '2027-02-16T13:00:00+00:00')
        self.assertNotIn('ALPHA', ev['title'])
        self.assertIn('RG 27/00123', ev['title'])
        self.assertIn('Créé automatiquement, à vérifier', ev['description'])
        self.assertEqual([(m, n) for m, n, *_ in self.ranges], [(mid, 'piece-recue-2027-02-01.docx'), (mid, 'courriel-a-relire-2027-02-01.docx')])
        (_, question, pieces), = self.questions
        self.assertEqual(pieces[0]['excerpt'], CONVOCATION)
        self.assertEqual(result['a_decider'][0]['dossier'], mid)
        _, texte = self.rendre(E, E.IDENT, date(2027, 2, 2))      # le lendemain : rien de neuf, rien en double
        self.assertIn('Aucun nouveau document', texte)
        self.assertEqual((len(self.agenda()), len(self.ranges)), (1, 2))

    def test_audience_deja_a_l_agenda(self):
        self.dossier('ALPHA / BETA', rg='27/00123')
        self.evenement('local:agenda', 'Plaidoirie RG 27/00123', datetime(2027, 2, 16, 14, 15, tzinfo=PARIS))
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)
        with patch.object(S, 'relire_agendas', lambda *a: ({}, [])):
            _, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertIn('déjà dans l’agenda', texte)
        self.assertEqual(self.agenda(), [])

    def test_dates_douteuses_non_inscrites(self):
        self.dossier('ALPHA / BETA', rg='27/00123')
        for nom, avant, apres in (('a.pdf', 'mardi 16 février', 'jeudi 16 février'), ('b.pdf', ' à 14h00', ''), ('c.pdf', 'mardi 16 février 2027', 'mardi 19 janvier 2027')):
            self.piece(self.scanner, '2027-02-01 ' + nom, CONVOCATION.replace(avant, apres))
        _, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual(self.agenda(), [])
        for motif in ('jour de la semaine', 'heure non écrite'):
            self.assertIn(motif, texte)

    def test_inscription_desactivee(self):
        self.dossier('ALPHA / BETA', rg='27/00123')
        self.d.setting(E.AGENDAS, False)
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)
        _, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual(self.agenda(), [])
        self.assertIn('À inscrire vous-même', texte)

    def test_affaire_sans_dossier(self):
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)
        self.piece(self.scanner, '2027-02-01 lettre.pdf', 'Madame, Monsieur, voici les photographies demandées. Cordialement.')
        avant = self.d.db.execute('SELECT COUNT(*) FROM dossiers5697').fetchone()[0]
        _, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM dossiers5697').fetchone()[0], avant)      # jamais un dossier ouvert d'office
        demande, = self.d.db.execute('SELECT objet,etat FROM demande_mission5697').fetchall()
        self.assertEqual((demande['etat'], 'ALPHA' in demande['objet'], 'RG 27/00123' in demande['objet']), ('nouvelle', False, True))
        self.assertIn('Rattachement à confirmer', texte)
        self.assertEqual((self.ranges, self.agenda(), self.questions), ([], [], []))
        mid = self.dossier('ALPHA / BETA', rg='27/00123')                                             # le RG est écrit ensuite : la pièce est reprise au passage suivant
        self.rendre(E, E.IDENT, date(2027, 2, 2))
        self.assertEqual({m for m, *_ in self.ranges}, {mid})
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM demande_mission5697').fetchone()[0], 1)

    def test_piece_illisible_et_dossier_reserve(self):
        mid = self.dossier('ALPHA / BETA', rg='27/00123')
        self.piece(self.scanner, '2027-02-01 flou.pdf', '', erreur='document_sans_texte_exploitable')
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)
        with patch.object(S, '_reserves', lambda *a: frozenset({mid})):
            _, texte = self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual(sorted(self.journal().values()), ['illisible', 'reserve'])
        self.assertIn('flou.pdf', texte)
        self.assertNotIn('convocation.pdf', texte)

    def test_dossier_choisi_par_l_avocat(self):
        mid = self.dossier('ALPHA / BETA')
        racine = next(m['path'] for m in E.load_matters(self.d.c) if m['id'] == mid)
        fichiers = {racine + '/Recus/2026-05-04 mise en demeure.pdf': 'MISE EN DEMEURE de payer 4 000 euros sous huit jours.', racine + '/Recus/vide.pdf': ''}

        class Stockage:
            def inventory_large(self, chemin, maximum=None):
                return [{'path': p, 'etag': 'z', 'modified': 'Mon, 04 May 2026 08:00:00 GMT', 'size': 9} for p in fichiers if p.startswith(chemin + '/')]

            def stat(self, p):
                return {'path': p, 'etag': 'z', 'size': 9}

            def download(self, f):
                return fichiers[f['path']].encode()
        self.assertEqual(self.api('m5652/routine/dossier135', {'chemin': '/ailleurs/x'}, self.admin_cookie())['status'][:1], '4')
        for anciennes, attendu in ((False, 0), (True, 1)):                # sans la case, les pièces anciennes sont notées ; avec elle, reprises
            E.choisir_dossier(self.d, 'admin', racine + '/Recus', anciennes)
            with patch('agent.documents.extract', lambda raw, nom, cfg: raw.decode()):
                _, texte = self.rendre(E, E.IDENT, LUNDI, client=Stockage())
            self.assertEqual(len([n for _, n, *_ in self.ranges if n.startswith('piece-recue')]), attendu, texte)
        self.assertEqual({m for m, *_ in self.ranges}, {mid})              # rangée dans ce dossier : rattachement certain
        self.assertIn('vide.pdf', texte)
        fichiers = {racine + '/Recus/secret.pdf': 'Texte réservé.'}         # dossier réservé : pièce ni ouverte, ni nommée
        lus = []
        E.choisir_dossier(self.d, 'admin', racine + '/Recus', True)
        with patch('agent.documents.extract', lambda *a: lus.append(a) or ''), patch.object(S, '_reserves', lambda *a: frozenset({mid})):
            _, texte = self.rendre(E, E.IDENT, LUNDI, client=Stockage())
        self.assertEqual((lus, 'secret' in texte), ([], False), texte)
        from agent.common import Stop
        with self.assertRaisesRegex(Stop, 'trop_large'):
            E.choisir_dossier(self.d, 'admin', '/Dossiers', True)
        E.choisir_dossier(self.d, 'admin', '', False)
        self.assertEqual(self.d.settings(E.DOSSIER, None), {})

    def test_contrat_compare_a_la_version_du_dossier(self):
        mid = self.dossier('ALPHA / BETA')
        clauses = 'CONTRAT DE PRESTATION entre ALPHA et BETA.\n' + '\n'.join('Article %d. Le prestataire exécute la tâche numéro %d avec soin et rend compte chaque mois.' % (n, n) for n in range(1, 12))
        self.piece(mid, 'Contrat v1.pdf', clauses + '\nArticle 12. Le prix est de 10 000 euros.')
        self.piece(self.scanner, '2027-02-01 Contrat ALPHA BETA.pdf', clauses + '\nArticle 12. Le prix est de 14 000 euros.')
        nom, ecarts = E.version_precedente(self.d, mid, {'chemin': 'x', 'texte': clauses + '\nArticle 12. Le prix est de 14 000 euros.'})
        self.assertEqual((nom, len(ecarts), '14 000' in ecarts[0]['apres']), ('Contrat v1.pdf', 1, True))

    def test_deux_dossiers_possibles_aucun_choisi(self):
        self.dossier('ALPHA / BETA', rg='26/00999')
        self.piece(self.scanner, '2027-02-01 convocation.pdf', CONVOCATION)      # même client, autre RG : ce n'est pas ce dossier
        self.rendre(E, E.IDENT, LUNDI)
        self.assertEqual((self.ranges, self.agenda()), ([], []))


if __name__ == '__main__':
    unittest.main()

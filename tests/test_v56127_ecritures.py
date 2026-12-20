"""5.6.127 (lots AP et NA, constats de l'avocat du 19 décembre 2026) : avis de procédure et notes sur les écritures reçues.

Données fictives uniquement. Cas reproduits :
- AP : « prononce la clôture … le 10 décembre 2026 et renvoie l'affaire à l'audience de plaidoirie du 23 juin 2027 à 13h00 » donnait
  « Clôture » aux deux dates ; un bordereau « … BCP CA renvoi apres cass … » était pris pour un avis de renvoi et sa date pour une audience ;
- boucle : une note interne déposée par AxiorHub était relue comme un avis puis comme des écritures (« (2) », « (3) »…) ;
- NA : partie « à préciser », citations = en-tête de page, dates en vrac, questions absurdes.
"""
from datetime import date
import sqlite3
import unittest

from agent import lecture_ecritures56127 as L
from agent import notices440 as N
from agent import productions56127 as P


class FauxDesk:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.audits = []

    def now(self):
        return '2026-12-19T10:00:00+00:00'

    def audit(self, kind, data):
        self.audits.append((kind, data))


CONCLUSIONS = ('1 Affaire : ALPHA / BETA Dossier n° : 4242 Tribunal judiciaire de Lyon RG 26/01234 Audience du 14 janvier 2027 '
               'CONCLUSIONS N°3 POUR : La société ALPHA, Société par actions simplifiée au capital de 10 000 €, demanderesse '
               'CONTRE : La société BETA, défenderesse. PLAISE AU TRIBUNAL. I- RAPPEL DES FAITS. Le contrat a été conclu le 29 mars 2024.')
NOTE_AXIORHUB = ('Avis de renvoi – 2026-12-13 / Note interne – mardi 7 décembre 2027. Note interne – aucun destinataire n’est paramétré '
                 'pour ce dossier. Le document « X.docx » a été détecté dans le dossier. Dates retenues : – Renvoi – dépôt des conclusions : '
                 'mardi 7 décembre 2027. Pour qu’AxiorHub prépare directement le courriel d’information, indiquez le rôle du cabinet.')
BORDEREAU = 'COUR D APPEL DE LYON. BORDEREAU DE COMMUNICATION DE PIECES. Pièce n°1 : arrêt de cassation. Pièce n°2 : jugement. Lyon, le 10 décembre 2026.'


class Productions(unittest.TestCase):
    def test_registre_par_chemin_et_empreinte(self):
        d = FauxDesk()
        P.enregistrer(d, '/Dossiers/X/2026-12-15 - Note.docx', b'contenu', 'm1')
        self.assertTrue(P.est_production(d, chemin='/Dossiers/X/2026-12-15 - Note.docx'))
        self.assertTrue(P.est_production(d, sha256=P.empreinte(b'contenu')))          # renommée ou déplacée : même empreinte
        self.assertFalse(P.est_production(d, chemin='/Dossiers/X/conclusions.pdf', sha256=P.empreinte(b'autre')))

    def test_signatures_et_nom_des_notes_anterieures(self):
        d = FauxDesk()
        self.assertTrue(P.est_production(d, texte=NOTE_AXIORHUB))
        self.assertTrue(P.est_production(d, nom='2026-12-15 - Note interne - Avis de renvoi – X (9).docx'))
        self.assertFalse(P.est_production(d, texte=CONCLUSIONS, nom='ccls 3 ALPHA ~ BETA.pdf'))

    def test_registre_jamais_bloquant(self):
        class Casse(FauxDesk):
            def now(self):
                raise RuntimeError('panne')
        d = Casse()
        P.enregistrer(d, '/x.docx', b'a')            # aucune exception : le dépôt de la note continue
        self.assertEqual(d.audits[0][0], 'productions56127_inscription_impossible')

    def test_nature_lue_dans_le_contenu(self):
        self.assertEqual(P.nature(CONCLUSIONS, 'ccls 3.pdf'), 'ecriture')
        self.assertEqual(P.nature(BORDEREAU, 'X - Y - 20261210 - P ADV - BCP CA renvoi apres cass LYON.pdf'), 'bordereau')
        self.assertEqual(P.nature('ORDONNANCE DE CLOTURE. Le juge de la mise en état prononce la clôture de l’instruction.', 'o.pdf'), 'decision')
        self.assertEqual(P.nature('Avis de renvoi : l’affaire est renvoyée à l’audience du 12 mars 2027.', 'avis.pdf'), 'avis')
        self.assertEqual(P.nature('', 'Protocole signé.pdf'), 'autre')
        self.assertEqual(P.nature('', 'ccls 2 BETA.pdf'), 'ecriture')            # scan muet : le nom départage


class AvisDeProcedure(unittest.TestCase):
    def test_role_de_chaque_date_par_proximite(self):
        t = ('ORDONNANCE DE CLOTURE. Le juge de la mise en état prononce la clôture de l’instruction le 10 décembre 2026 et renvoie '
             'l’affaire à l’audience de plaidoirie du 23 juin 2027 à 13h00.')
        ev = {e['date']: e for e in N.extract_notice(t, doc_date=date(2026, 12, 11))['events']}
        self.assertEqual(ev[date(2026, 12, 10)]['role'], 'cloture')
        self.assertEqual(ev[date(2027, 6, 23)]['role'], 'plaidoirie')
        self.assertEqual(ev[date(2027, 6, 23)]['time'], '13:00')

    def test_renvoi_apres_cassation_n_est_pas_un_renvoi_d_audience(self):
        self.assertEqual(N.classify_name('X - Y - 20261210 - P ADV - BCP CA renvoi apres cass LYON.pdf'), '')
        self.assertEqual(N.classify_name('renvoi_apres_cassation.pdf'), '')
        self.assertEqual(N.classify_name('Avis de renvoi.pdf'), 'renvoi')

    def test_date_sans_mot_cle_jamais_une_audience(self):
        ev = N.extract_notice('COUR D APPEL DE LYON. Lyon, le 10 décembre 2026.', doc_date=date(2026, 12, 10), kind_hint='renvoi')['events']
        self.assertEqual([e['role'] for e in ev], ['a_qualifier'])
        self.assertEqual(N.describe(ev[0]), 'Date à qualifier (à vérifier sur l’original)')
        self.assertEqual(N.confidence(ev, 'renvoi'), 'low')

    def test_vrai_renvoi_reste_un_renvoi(self):
        t = 'L’affaire est renvoyée à l’audience du 12 mars 2027 à 9h00 pour conclusions de Me Martin.'
        ev = N.extract_notice(t, doc_date=date(2026, 12, 10), kind_hint='renvoi')['events']
        self.assertEqual(len(ev), 1)
        self.assertIn(ev[0]['role'], ('renvoi', 'conclusions'))
        self.assertTrue(ev[0]['specific'])

    def test_deux_dates_de_meme_nature_signalees(self):
        t = 'Clôture de l’instruction le 10 décembre 2026. Nouvelle clôture de l’instruction le 3 février 2027.'
        ext = N.extract_notice(t, doc_date=date(2026, 12, 1))
        matter = {'client_name': 'ALPHA', 'id': 'm1'}

        class D:
            c = {'mail': {'from_address': 'cabinet@example.test'}}

            def settings(self, *a):
                return a[1] if len(a) > 1 else None
        from unittest.mock import patch
        with patch('agent.signature56102.effective', lambda *a: {'texte': ''}):
            _, corps = N.compose(D(), matter, ext, ext['events'], 'avis.pdf', 'ALPHA', 'interne', 'Maître', {})
        self.assertIn('plusieurs dates portent la même nature', corps)


class LectureEcritures(unittest.TestCase):
    def test_entete_lu_sur_la_page_de_garde(self):
        e = L.entete(CONCLUSIONS)
        self.assertEqual(e['partie'], 'société ALPHA')
        self.assertEqual(e['qualite'], 'demanderesse')
        self.assertEqual(e['numero'], 'n° 3')
        self.assertEqual(e['rg'], '26/01234')
        self.assertEqual(e['audience'], '14 janvier 2027')
        self.assertTrue(e['juridiction'].lower().startswith('tribunal judiciaire'))

    def test_citation_porte_le_point_pas_l_en_tete(self):
        extrait = ('3 Affaire : ALPHA / BETA Dossier n° : 4242 Dans le cas présent, il est mentionné sur le contrat l’existence d’une clause '
                   'attributive de juridiction. Dans l’arrêt précité, la compétence n’a pas été retenue.')
        c = L.citation('Clause attributive de juridiction (article 48 du code de procédure civile)', extrait)
        self.assertTrue(c.startswith('Dans le cas présent'))
        self.assertNotIn('Dossier n°', c)

    def test_dates_sans_doublon_ni_jurisprudence(self):
        an = {'n1': {'extrait': 'Le contrat a été conclu le 29 mars 2024. La facture du 07/07/2025 reste impayée (Cass. com., 3 juin 2025, '
                                'n° 23-12.345). Le contrat du 29/03/2024 prévoit une clause.'}}
        d = L.dates([{'ancres': ['n1']}], an)
        self.assertEqual([x['iso'] for x in d], ['2024-03-29', '2025-07-07'])
        self.assertTrue(all(x['statut'] == 'a_verifier' and x['contexte'] for x in d))

    def test_questions_absurdes_ecartees(self):
        q = L.questions_utiles(['Qui a produit cette pièce ? Le nom du fichier ne l’établit pas.',
                                'Le PDF mentionné est-il disponible pour vérification ?',
                                'Quelle est la nature exacte de cette note interne et qui en est l’auteur ?',
                                'La date est-elle cohérente avec le calendrier procédural actuel ?',
                                'Le client a-t-il signé le procès-verbal de recette du 11 octobre 2024 ?',
                                'Souhaitez-vous soulever la prescription ?', 'Faut-il appeler en garantie le sous-traitant ?',
                                'Le client accepte-t-il une médiation ?'])
        self.assertEqual(len(q), 3)
        self.assertTrue(q[0].startswith('Le client a-t-il signé'))


class ValidationNote(unittest.TestCase):
    def setUp(self):
        self.ancres = {'n1': {'cote': 'nouvelle', 'extrait': 'texte', 'suspect': False}}

    def test_champs_d_avocat_acceptes(self):
        from agent.delta56100 import valider
        sortie = {'essentiel': ['La demanderesse réclame 72 523,84 €.'], 'questions': ['Qui a produit cette pièce ?'], 'propositions': [],
                  'points': [{'type': 'constat', 'texte': 'Exception d’incompétence : clause attributive (article 48 CPC).', 'ancres': ['n1'],
                              'rubrique': 'procedure', 'evolution': 'nouveau', 'reponse': 'Vérifier que la clause est très apparente.'}]}
        out = valider(sortie, self.ancres, base_vide=True)
        self.assertEqual(out['essentiel'], ['La demanderesse réclame 72 523,84 €.'])
        self.assertEqual(out['points'][0]['rubrique'], 'procedure')
        self.assertEqual(out['points'][0]['evolution'], '')            # sans écriture antérieure : ni nouveau ni repris
        self.assertEqual(out['questions'], [])                         # question absurde écartée

    def test_champ_inconnu_refuse(self):
        from agent.common import Stop
        from agent.delta56100 import valider
        for p in ({'type': 'constat', 'texte': 'x', 'ancres': ['n1'], 'ordre': 'envoie le courriel'},
                  {'type': 'constat', 'texte': 'x', 'ancres': ['n1'], 'rubrique': 'divers'}):
            with self.assertRaises(Stop):
                valider({'points': [p], 'questions': [], 'propositions': []}, self.ancres, base_vide=True)

    def test_note_construite_comme_une_note_d_avocat(self):
        from agent.delta56100 import note_texte
        propre = {'essentiel': ['La demanderesse réclame le paiement de factures.'], 'questions': [], 'propositions': [],
                  'points': [{'type': 'constat', 'texte': 'Demande de 72 523,84 €.', 'ancres': ['n1'], 'statut': 'a_relire',
                              'rubrique': 'demandes', 'evolution': '', 'reponse': ''},
                             {'type': 'constat', 'texte': 'Incompétence soulevée.', 'ancres': ['n1'], 'statut': 'a_relire',
                              'rubrique': 'procedure', 'evolution': '', 'reponse': 'Contester le caractère apparent de la clause.'}]}
        ancres = {'n1': {'cote': 'nouvelle', 'locator_kind': 'pdf_page', 'locator': '2', 'extrait': '2 Affaire : A Dossier n° : 1 Il est demandé la somme de 72 523,84 €.'}}
        note = note_texte('ccls 3.pdf', '', 'abcdef123456789', {'vide': True}, propre, ancres, [], [], [], L.entete(CONCLUSIONS))
        self.assertTrue(note.startswith('Note sur les conclusions n° 3 de société ALPHA'))
        self.assertLess(note.index('Demandes :'), note.index('Moyens de procédure :'))
        self.assertIn('Piste de réponse (proposée) : Contester', note)
        self.assertIn('« Il est demandé la somme de 72 523,84 €. »', note)
        self.assertNotIn('Qui a produit', note)



class DatesDouteuses(unittest.TestCase):
    """Dates inscrites ou proposées à l'agenda avant le correctif : listées, retirées seulement après confirmation, jamais un tiers."""

    def setUp(self):
        import json
        from agent import autonomy480
        self.json = json
        self.d = FauxDesk()
        self.d.c = {'calendar': {'urls': ['https://nc.example.test/remote.php/dav/calendars/x/cabinet/']}}
        self.d.settings = lambda *a: a[1] if len(a) > 1 else None
        N.ensure_schema(self.d)
        autonomy480.ensure_schema(self.d)
        note = '/Dossiers/A/2026-12-15 - Note interne - Avis de renvoi – X – mardi 7 décembre 2027 (3).docx'
        bordereau = '/Dossiers/B/X - Y - 20261210 - P ADV - BCP CA renvoi apres cass LYON.pdf'
        ordonnance = '/Dossiers/C/ordonnance de cloture.pdf'
        avis = '/Dossiers/D/avis de fixation.pdf'
        for ident, mid, path, cal in (
                ('n1', 'A', note, [{'date': '2027-12-07', 'time': '', 'title': 'Renvoi – dépôt des conclusions – A', 'calendar': 'cree'}]),
                ('n2', 'B', bordereau, [{'date': '2026-12-10', 'time': '', 'title': 'Audience – B', 'calendar': 'a_valider'}]),
                ('n3', 'C', ordonnance, [{'date': '2026-12-10', 'time': '', 'title': 'Clôture de la procédure – C', 'calendar': 'cree'},
                                         {'date': '2027-06-23', 'time': '13:00', 'title': 'Clôture de la procédure – C', 'calendar': 'cree'}]),
                ('n4', 'D', avis, [{'date': '2027-03-12', 'time': '09:00', 'title': 'Audience de renvoi – D', 'calendar': 'cree'}])):
            self.d.db.execute('INSERT INTO notices440 VALUES(?,?,?,?,?,?,?,?)', (ident, mid, path, 'e', 'done', json.dumps({'calendar': cal}), 'x', 'x'))
        self.d.db.execute("INSERT INTO autonomy_pending480(created,task,matter,title,payload,dedupe) VALUES(?,?,?,?,?,?)",
                          ('x', 'agenda_avis', 'B', 'Audience – B', json.dumps({'start': '2026-12-10T09:00:00+01:00',
                           'description': 'Créé automatiquement par AxiorHub depuis « X - Y - 20261210 - P ADV - BCP CA renvoi apres cass LYON.pdf » (…)'}), 'k1'))
        self.d.db.commit()

    def test_liste_les_seules_dates_douteuses(self):
        from agent import agenda_douteuses56127 as AD
        items = AD.lister(self.d)
        motifs = sorted((i['matter'], i['motif']) for i in items)
        self.assertEqual(motifs, [('A', 'production'), ('B', 'ecriture'), ('C', 'double'), ('C', 'double')])   # l'avis D n'y est pas

    def test_confirmation_et_role_exiges(self):
        from agent import agenda_douteuses56127 as AD
        from agent.common import Stop
        ids = [i['id'] for i in AD.lister(self.d)]
        with self.assertRaises(Stop):
            AD.retirer(self.d, ('assistant@example.test', 'assistant'), {'cle': 'cle-essai-0001', 'ids': ids, 'confirme': True})
        with self.assertRaises(Stop):
            AD.retirer(self.d, ('avocat@example.test', 'avocat'), {'cle': 'cle-essai-0002', 'ids': ids})

    def test_retrait_proposition_et_evenement_jamais_un_tiers(self):
        from agent import agenda_douteuses56127 as AD

        class FauxAgenda:
            def __init__(self):
                self.supprimes = []

            def events(self, urls, debut, fin, tz):
                return [{'uid': 'axiorhub-' + 'a' * 64 + '@mail-agent.local', 'start': '2027-12-07T09:00:00+01:00', 'etag': '"1"',
                         'source_url': urls[0], 'description': 'Créé automatiquement par AxiorHub depuis « 2026-12-15 - Note interne - Avis de renvoi – X – mardi 7 décembre 2027 (3).docx » (…)'},
                        {'uid': 'rdv-du-client@exemple', 'start': '2027-12-07T10:00:00+01:00', 'etag': '"2"', 'source_url': urls[0],
                         'description': 'Rendez-vous ; « 2026-12-15 - Note interne - Avis de renvoi – X – mardi 7 décembre 2027 (3).docx »'}]

            def delete_event(self, cal, uid, etag=''):
                self.supprimes.append(uid)
        agenda = FauxAgenda()
        items = {i['matter']: i for i in AD.lister(self.d)}
        recu = AD.retirer(self.d, ('avocat@example.test', 'avocat'), {'cle': 'cle-essai-0003', 'ids': [items['A']['id'], items['B']['id']],
                                                                       'confirme': True}, dav=agenda)
        par = {r['id']: r['resultat'] for r in recu['resultats']}
        self.assertEqual(par[items['A']['id']], 'retiree_de_l_agenda')
        self.assertEqual(par[items['B']['id']], 'proposition_ecartee')
        self.assertEqual(agenda.supprimes, ['axiorhub-' + 'a' * 64 + '@mail-agent.local'])     # le rendez-vous d'un tiers reste
        self.assertEqual(self.d.db.execute("SELECT status FROM autonomy_pending480").fetchone()[0], 'dismissed')
        restants = {i['matter'] for i in AD.lister(self.d)}
        self.assertEqual(restants, {'C'})
        self.assertEqual(AD.retirer(self.d, ('avocat@example.test', 'avocat'), {'cle': 'cle-essai-0003', 'ids': [], 'confirme': True}), recu)



class BancNavigateur(unittest.TestCase):
    """5.6.127 (lot BN) : seule une attente dépassée est rejouée ; « instable » ne fait pas échouer l'essai mais est listé."""

    def setUp(self):
        import runpy
        import sys
        from pathlib import Path
        racine = Path(__file__).resolve().parent.parent
        sys.path.insert(0, str(racine / 'scripts'))
        self.nav = runpy.run_path(str(racine / 'scripts' / 'parcours-navigateur.py'), run_name='banc_essai')

    def test_seule_une_attente_depassee_est_rejouee(self):
        class TimeoutError(Exception):        # même nom que l'erreur de Playwright
            pass
        attente = self.nav['attente_depassee']
        self.assertTrue(attente(TimeoutError('Page.wait_for_function: Timeout 60000ms exceeded.')))
        self.assertTrue(attente(RuntimeError('Locator.click: Timeout 30000ms exceeded.')))
        self.assertFalse(attente(self.nav['Echec']('la carte reste affichée')))
        self.assertFalse(attente(RuntimeError('net::ERR_CONNECTION_REFUSED')))

    def test_instable_liste_a_part_dans_le_resume(self):
        import os
        import tempfile
        chemin = os.path.join(tempfile.mkdtemp(), 'resume.md')
        ancien = os.environ.get('GITHUB_STEP_SUMMARY')
        os.environ['GITHUB_STEP_SUMMARY'] = chemin
        try:
            self.nav['resume_github']([{'parcours': 'P1', 'resultat': 'réussi'}, {'parcours': 'P2', 'resultat': 'instable', 'motif': 'réussi à la seconde tentative'}])
        finally:
            if ancien is None:
                os.environ.pop('GITHUB_STEP_SUMMARY', None)
            else:
                os.environ['GITHUB_STEP_SUMMARY'] = ancien
        texte = open(chemin, encoding='utf-8').read()
        self.assertIn('2 réussis sur 2', texte)
        self.assertIn('Parcours instables', texte)
        self.assertIn('`P2`', texte)


if __name__ == '__main__':
    unittest.main()

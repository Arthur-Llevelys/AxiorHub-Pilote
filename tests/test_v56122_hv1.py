"""5.6.122 (lot HV, HV1) : « Relire comme le confrère adverse » — objections classées par effet sous quatre contrôles, ancrées à
l'identique dans le document, corrections décidées par l'avocat, écrites en modification suivie par la vue scindée.

Faux Nextcloud (``test_v440_office.FakeNextcloud``), faux modèle, aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001).
"""
import hashlib
import io
import json
import unittest
import zipfile

import test_agent as fixtures
import test_v440_office as t440
from agent import bibliotheque5639 as L, controles56122 as C, docx_suivi56122 as D, relecture_adverse56122 as RA, vue_scindee56122 as V
from agent.common import Stop
from agent.desk import Desk

CHEMIN = '/Dossiers/DEMO/Conclusions fictives ZORVAL.docx'
LIGNES = ['CONCLUSIONS POUR LA SOCIÉTÉ ZORVAL',
          'Le contrat a été signé le 3 mars 2023 (pièce n° 1, p. 2).',
          'Il est incontestable que MARTIN a manqué à ses obligations.',
          'Dès lors, la société ZORVAL a nécessairement subi un préjudice considérable du fait de ces retards.',
          'Selon M. DURAND, les travaux n’ont jamais été terminés malgré les relances adressées au chantier.',
          'La facture impayée est produite (pièce n° 3).',
          'Le décompte s’établit ainsi :',
          'Facture n° 1 : 1 000 €',
          'Facture n° 2 : 2 500 €',
          'Total : 3 600 €',
          'En application de l’article 1231-1 du code civil et de l’article 700, MARTIN doit réparer le préjudice.',
          'La Cour de cassation a jugé que « le retard caractérise la faute » (Cass. civ. 1re, 12 mai 2021, n° 19-23.456).',
          'ZORVAL sollicite en outre la somme de 800 € au titre des frais de relance.',
          'PAR CES MOTIFS',
          'CONDAMNER MARTIN à payer la somme de 3 600 € ;',
          'CONDAMNER MARTIN à payer 5 000 € de dommages et intérêts ;',
          'BORDEREAU DE PIÈCES',
          '1. Contrat du 3 mars 2023',
          '2. Courrier de relance']


def docx(lignes=LIGNES):
    return L.build_docx([(t, 'normal') for t in lignes], notice=False)


class Modele:
    def __init__(self, reponse=None, erreur=None):
        self.reponse, self.erreur, self.appels = reponse, erreur, []

    def complete(self, messages, temperature=None, max_tokens=0):
        self.appels.append(messages)
        if self.erreur:
            raise self.erreur
        return json.dumps(self.reponse, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.nc = t440.FakeNextcloud()
        self.original = docx()
        self.nc.add(CHEMIN, self.original)
        self.acteur = ('avocate', 'avocat')

    def relire(self, date_utile=''):
        return RA.relire(self.desk, self.acteur, CHEMIN, date_utile, self.nc)

    def par_code(self, v):
        out = {}
        for o in v['objections']:
            out.setdefault(o['code'], []).append(o)
        return out


class Controles(Base):
    def test_quatre_controles_et_gravites(self):
        v = self.relire()
        c = self.par_code(v)
        self.assertEqual(c['piece_manquante'][0]['gravite'], 'critique')                       # pièce n° 3 absente du bordereau
        self.assertEqual(c['decompte_total'][0]['gravite'], 'critique')
        self.assertEqual(c['decompte_total'][0]['proposition'], 'Total : 3 500 €')         # 1 000 + 2 500, proposé, jamais appliqué seul
        self.assertEqual(c['affirmation_sans_piece'][0]['ancre']['extrait'], 'Il est incontestable que MARTIN a manqué à ses obligations.')
        self.assertEqual(c['deduction_sans_piece'][0]['nature'], 'deduction')
        self.assertEqual(c['declaration_seule'][0]['nature'], 'declaration')
        self.assertIn('n° 3', c['piece_sans_page'][0]['detail'])
        self.assertNotIn('n° 1', c['piece_sans_page'][0]['detail'])                         # « p. 2 » : page citée
        self.assertIn('article 700', c['article_sans_texte'][0]['detail'])
        self.assertIn('date_utile_absente', c)
        self.assertIn('19-23.456', c['citation_a_relire'][0]['detail'])
        self.assertIn('800', c['motif_sans_dispositif'][0]['detail'])
        self.assertIn('5 000', c['dispositif_sans_motif'][0]['detail'])
        self.assertEqual(c['piece_non_citee'][0]['controle'], 'demandes')
        self.assertNotIn('3 600', ' '.join(o['detail'] for o in c.get('dispositif_sans_motif', [])))   # total des motifs repris au dispositif
        rangs = [RA.RANG[o['gravite']] for o in v['objections']]
        self.assertEqual(rangs, sorted(rangs))                                                  # critiques d'abord
        self.assertEqual(set(o['controle'] for o in v['objections']), {'faits', 'fondement', 'jurisprudence', 'demandes'})
        par_bloc = {b['block_id']: b['text'] for b in D.blocs(self.original)}
        for o in v['objections']:                                                               # chaque extrait existe à l'identique, une seule fois
            if o['ancre']:
                self.assertEqual(par_bloc[o['ancre']['bloc']].count(o['ancre']['extrait']), 1, o['code'])

    def test_texte_compare_a_la_date_utile_question_transitoire_posee(self):
        def resolveur(desk, ref):
            if ref != C.reference('article 1231-1 du code civil'):
                return []
            return [{'identifiant': 'V1', 'source': 'https://textes.example.test/v1', 'base': 'textes.example.test', 'debut': '2016-10-01',
                     'fin': '2025-01-01', 'consulte_le': '2026-12-01', 'passage': 'Ancienne rédaction fictive.'},
                    {'identifiant': 'V2', 'source': 'https://textes.example.test/v2', 'base': 'textes.example.test', 'debut': '2025-01-01',
                     'fin': None, 'consulte_le': '2026-12-01', 'passage': 'Nouvelle rédaction fictive.'}]
        anciens = list(C.RESOLVEURS_TEXTES)
        C.RESOLVEURS_TEXTES[:] = [resolveur]
        self.addCleanup(lambda: C.RESOLVEURS_TEXTES.__setitem__(slice(None), anciens))
        c = self.par_code(self.relire('2023-03-03'))
        o = c['texte_a_date_different'][0]
        self.assertEqual(o['gravite'], 'critique')
        self.assertIn('Question transitoire', o['complement'])
        self.assertIn('rien n’est conclu', o['complement'])
        self.assertEqual(o['raisonnement'], RA.CONSTATS['texte_a_date_different'][3])          # phrase fixe, traduite à l'écran
        self.assertNotIn('date_utile_absente', c)

    def test_version_introuvable_reste_non_verifiee(self):
        anciens = list(C.RESOLVEURS_TEXTES)
        C.RESOLVEURS_TEXTES[:] = []
        self.addCleanup(lambda: C.RESOLVEURS_TEXTES.__setitem__(slice(None), anciens))
        c = self.par_code(self.relire('2023-03-03'))
        self.assertIn('texte_a_date_non_verifie', c)
        self.assertEqual(c['texte_a_date_non_verifie'][0]['gravite'], 'suggestion')
        with self.assertRaises(Stop):
            self.relire('03/03/2023')

    def test_date_utile_du_dossier_reprise(self):
        self.desk.setting('sources470:fact_date:DOS-001', '2023-03-03')
        self.assertEqual(RA.date_utile_du_dossier(self.desk, 'DOS-001'), '2023-03-03')
        self.assertEqual(RA.date_utile_du_dossier(self.desk, ''), '')


class Decisions(Base):
    def test_trois_corrections_et_appliquer_dans_word(self):
        v = self.relire()
        c = self.par_code(v)
        total, affirmation, piece = c['decompte_total'][0], c['affirmation_sans_piece'][0], c['piece_manquante'][0]
        RA.decider(self.desk, self.acteur, v['id'], total['id'], 'modifier', total['proposition'])
        with self.assertRaises(Stop) as ctx:
            RA.decider(self.desk, self.acteur, v['id'], affirmation['id'], 'conserver')
        self.assertEqual(str(ctx.exception), 'motif_interne_requis')
        RA.decider(self.desk, self.acteur, v['id'], affirmation['id'], 'conserver', motif='Point admis en réunion avec MARTIN (note interne fictive).')
        with self.assertRaises(Stop):
            RA.decider(self.desk, self.acteur, v['id'], piece['id'], 'justificatif')
        RA.decider(self.desk, self.acteur, v['id'], piece['id'], 'justificatif', 'Facture impayée originale')
        vue = RA.vue(self.desk, v['id'], 'avocate')
        self.assertEqual(vue['a_appliquer'], 1)
        r = RA.appliquer(self.desk, self.acteur, v['id'], self.nc)
        self.assertEqual(r['propositions'], 1)
        sv = V.vue(self.desk, r['session'], 'avocate')
        self.assertEqual(sv['demandes'][0]['voie'], 'relecture_adverse')
        p = sv['propositions'][0]
        self.assertEqual((p['operations'][0]['avant'], p['operations'][0]['apres']), ('Total : 3 600 €', 'Total : 3 500 €'))
        self.assertEqual(self.nc.download(self.nc.stat(CHEMIN)), self.original)                 # rien d'écrit avant « Appliquer »
        V.decider(self.desk, r['session'], 'avocate', p['id'], 'appliquer')
        xml = zipfile.ZipFile(io.BytesIO(V._session(self.desk, r['session'], 'avocate')['docx'])).read('word/document.xml').decode('utf-8')
        self.assertIn('<w:delText xml:space="preserve">Total : 3 600 €</w:delText>', xml)
        self.assertIn('<w:t xml:space="preserve">Total : 3\u202f500 €</w:t></w:r></w:ins>', xml)
        self.assertNotIn('note interne fictive', xml)                                          # le motif interne n'est jamais écrit
        vue = RA.vue(self.desk, v['id'], 'avocate')
        self.assertEqual(vue['a_appliquer'], 0)
        etats = {o['code']: o['decision']['etat'] for o in vue['objections'] if o['decision']}
        self.assertEqual(etats['decompte_total'], 'transmise')
        with self.assertRaises(Stop) as ctx:
            RA.appliquer(self.desk, self.acteur, v['id'], self.nc)
        self.assertEqual(str(ctx.exception), 'aucune_correction_retenue')

    def test_correction_identique_ou_sans_ancre_refusee(self):
        v = self.relire()
        c = self.par_code(v)
        o = c['affirmation_sans_piece'][0]
        with self.assertRaises(Stop) as ctx:
            RA.decider(self.desk, self.acteur, v['id'], o['id'], 'modifier', o['ancre']['extrait'])
        self.assertEqual(str(ctx.exception), 'correction_vide')
        with self.assertRaises(Stop):
            RA.decider(self.desk, self.acteur, v['id'], o['id'], 'valider')
        # 5.6.133 (DOC-03) : reportée, l'objection reste comptée
        ouvertes = sum(1 for x in v['objections'] if not x.get('obsolete'))
        self.assertEqual(RA.vue(self.desk, v['id'], self.acteur[0])['reste'], {'sans_reponse': ouvertes, 'reportees': 0})
        RA.decider(self.desk, self.acteur, v['id'], o['id'], 'reporter')
        self.assertEqual(RA.vue(self.desk, v['id'], self.acteur[0])['reste'], {'sans_reponse': ouvertes - 1, 'reportees': 1})
        RA.decider(self.desk, self.acteur, v['id'], o['id'], 'modifier', 'MARTIN a manqué à ses obligations (pièce n° 1, p. 4).')
        RA.decider(self.desk, self.acteur, v['id'], o['id'], 'annuler')
        self.assertIsNone(next(x for x in RA.vue(self.desk, v['id'], 'avocate')['objections'] if x['id'] == o['id'])['decision'])

    def test_relecture_propre_a_son_auteur_et_dossier_reserve(self):
        v = self.relire()
        with self.assertRaises(Stop) as ctx:
            RA.vue(self.desk, v['id'], 'collaborateur')
        self.assertEqual(str(ctx.exception), 'relecture_introuvable')
        with self.assertRaises(Stop):
            RA.decider(self.desk, ('collaborateur', 'avocat'), v['id'], v['objections'][0]['id'], 'conserver', motif='x')
        self.nc.add('/Dossiers/DEMO/Note.txt', b'texte')
        with self.assertRaises(Stop) as ctx:
            RA.relire(self.desk, self.acteur, '/Dossiers/DEMO/Note.txt', '', self.nc)
        self.assertEqual(str(ctx.exception), 'document_word_requis')

    def test_journal_sans_texte_ni_objection(self):
        v = self.relire()
        RA.decider(self.desk, self.acteur, v['id'], v['objections'][0]['id'], 'conserver', motif='Motif interne fictif DURAND.')
        rows = [r for r in self.desk.db.execute('SELECT * FROM audit').fetchall() if 'relecture_adverse56122' in str(tuple(r))]
        self.assertTrue(rows)
        texte = ' '.join(str(tuple(r)) for r in rows)
        for interdit in ('MARTIN', 'DURAND', 'incontestable', 'Motif interne'):
            self.assertNotIn(interdit, texte)


class RelectureIA(Base):
    def test_objections_filtrees_extrait_identique_piece_inventee_reference_etrangere(self):
        blocs = D.blocs(self.original)
        b2 = blocs[2]
        reponse = {'resume': 'Trois failles.', 'objections': [
            {'controle': 'faits', 'gravite': 'important', 'bloc': b2['block_id'], 'extrait': 'MARTIN a manqué à ses obligations',
             'objection': 'Le manquement n’est pas caractérisé.', 'raisonnement': 'Aucune mise en demeure ; voir l’article 1344 du code civil.',
             'correction': 'MARTIN a manqué à ses obligations (pièce n° 9).'},
            {'controle': 'faits', 'gravite': 'critique', 'bloc': b2['block_id'], 'extrait': 'texte qui n’existe pas', 'objection': 'x', 'raisonnement': 'x'},
            {'controle': 'inconnu', 'gravite': 'critique', 'bloc': b2['block_id'], 'extrait': 'MARTIN', 'objection': 'x'},
            'pas un objet']}
        gardees, ecartees = RA.objections_ia(reponse, blocs)
        self.assertEqual((len(gardees), ecartees), (1, 3))
        o = gardees[0]
        self.assertEqual((o['source'], o['proposition']), ('ia', ''))                            # pièce n° 9 absente de l'acte : proposition retirée
        self.assertIn('1344', o['a_relire'])                                                    # référence apportée par l'IA, non vérifiée

    def test_travail_de_fond_ajoute_ou_echoue_honnetement(self):
        v = self.relire()
        RA.lancer_ia(self.desk, self.acteur, v['id'], lancer=False)
        with self.assertRaises(Stop):
            RA.lancer_ia(self.desk, self.acteur, v['id'], lancer=False)
        b = D.blocs(self.original)[11]
        modele = Modele({'resume': 'Une faille.', 'objections': [{'controle': 'jurisprudence', 'gravite': 'critique', 'bloc': b['block_id'],
                                                                  'extrait': '« le retard caractérise la faute »', 'objection': 'Phrase tirée du moyen.',
                                                                  'raisonnement': 'C’est l’argument du demandeur au pourvoi.', 'correction': ''}]})
        out = RA.executer(self.desk, {'relecture': v['id'], '_client': self.nc}, model=modele)
        self.assertEqual(out, {'etat': 'pret', 'objections': 1})
        envoye = json.loads(modele.appels[0][1]['content'])
        self.assertIn('blocs', envoye)
        vue = RA.vue(self.desk, v['id'], 'avocate')
        self.assertEqual(vue['ia']['etat'], 'pret')
        ia = [o for o in vue['objections'] if o['source'] == 'ia']
        self.assertEqual([o['gravite'] for o in ia], ['critique'])
        critiques = [o['id'] for o in vue['objections'] if o['gravite'] == 'critique']
        self.assertEqual(vue['objections'][:len(critiques)], [o for o in vue['objections'] if o['gravite'] == 'critique'])   # critiques en tête
        RA.lancer_ia(self.desk, self.acteur, v['id'], lancer=False)
        out = RA.executer(self.desk, {'relecture': v['id'], '_client': self.nc}, model=Modele(erreur=Stop('moteur_aucun_permis')))
        self.assertEqual(out['etat'], 'echec')
        vue2 = RA.vue(self.desk, v['id'], 'avocate')
        self.assertEqual(len(vue2['objections']), len(vue['objections']))                      # rien d'ajouté
        self.assertIn('Relecture par l’IA impossible', vue2['ia']['resume'])


class Acces(unittest.TestCase):
    def test_routes_et_page(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(RA.allowed(role, 'GET', 'm56122/adverse/vue'))
            for r in RA.ROUTES_POST:
                self.assertTrue(RA.allowed(role, 'POST', 'm56122/adverse/' + r))
        self.assertFalse(RA.allowed('client', 'GET', 'm56122/adverse/vue'))
        self.assertFalse(RA.allowed('avocat', 'GET', 'm56122/adverse/relire'))
        self.assertFalse(RA.allowed('avocat', 'POST', 'm56122/adverse/vue'))
        html = RA.page_html('/agent-courriel', CHEMIN, 'DOS-001')
        self.assertIn('data-ra122', html)
        self.assertIn('vue=scindee', html)
        self.assertIn('v56122-adverse.js', html)
        self.assertIn(RA.lien('/agent-courriel', CHEMIN, 'DOS-001').split('?', 1)[1].split('&')[0], 'vue=adverse')

    def test_vue_scindee_reprend_une_session(self):
        html = V.page_html('/agent-courriel', CHEMIN, 'DOS-001', 'abc123"><x')
        self.assertIn('data-session="abc123"', html)

    def test_textes_traduits(self):
        from pathlib import Path
        racine = Path(RA.__file__).resolve().parent
        phrases = {'Relire comme le confrère adverse', 'Appliquer dans Word', 'Voir la preuve', 'Voir le raisonnement adverse', 'Proposer une correction',
                   'Motif interne (jamais écrit dans le document)', 'Tous (#)', 'Faits et preuves (#)', 'Passage de l’acte, paragraphe #'}
        phrases |= {c[2] for c in RA.CONSTATS.values() if c[2]} | {c[3] for c in RA.CONSTATS.values() if c[3]} | set(RA.MESSAGES.values())
        phrases |= {l for _, l in RA.GRAVITES} | {l for _, l in RA.CONTROLES} | set(RA.NATURES.values()) | set(RA.DECISIONS.values())
        for lang in ('en', 'de', 'es'):
            d = json.loads((racine / 'locales' / ('ecrans_%s.json' % lang)).read_text(encoding='utf-8'))
            self.assertEqual(sorted(p for p in phrases if p not in d), [], lang)

    def test_messages_et_export(self):
        for code in ('relecture_introuvable', 'motif_interne_requis', 'aucune_correction_retenue', 'correction_vide', 'document_word_requis'):
            self.assertNotEqual(RA.message(code), code)
        from agent import export5688
        self.assertIn('relecture_adverse56122', export5688.MODULES_DECLARANTS)
        self.assertEqual({t[2] for t in RA.EXPORT}, {'ra56122_relectures', 'ra56122_decisions'})


if __name__ == '__main__':
    unittest.main()

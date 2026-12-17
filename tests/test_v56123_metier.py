"""Exercices synthétiques hors réseau, hors comptes professionnels et sans action sur un poste."""

from datetime import date
import unittest
from unittest.mock import patch
import test_v56122_hv2 as h
import test_v56122_hv9 as hv9
from agent import (
    relecture_adverse56122 as RA,
    suite56122 as S,
    conclusions56123 as C,
    refs470 as R,
    raisonnement56122 as J,
)
from agent import poste56123 as P, vigilance56123 as V, freefall56123 as M
from agent.common import Stop


class Pieces(h.Base):
    def examiner(self, phrase, *sources):
        self.nc.add(h.ACTE, h.docx(['Assignation en référé-expertise', phrase]))
        for i, t in enumerate(sources):
            h.A.importer_version(
                self.desk,
                'DOS-001',
                '/Dossiers/DEMO/Pieces/T%d.docx' % i,
                h.docx([t]),
                source_id='test-%d' % i,
                categorie='piece',
            )
        v = RA.relire(self.desk, self.acteur, h.ACTE, '2026-12-16', self.nc)
        self.assertLessEqual(len(v['strategie']['decisions']), 3)
        return [x for x in v['objections'] if x['code'] == 'pieces_rapprochees']

    def test_autre_lieu(self):
        self.assertFalse(
            self.examiner(
                'La fuite du bâtiment Q provient du toit.',
                'Au bâtiment R, la fuite a deux causes possibles.',
            )
        )

    def test_lieu_bis(self):
        obs = self.examiner(
            'Dans le bloc K, la fuite provient du toit.',
            'Au bloc K, la fuite a deux causes possibles.',
            'Au bloc M la fuite a deux causes possibles.',
        )
        self.assertEqual(len(obs), 1)
        self.assertEqual(len(obs[0]['preuves']), 1)
        self.assertTrue(S.justifie(self.desk, 'DOS-001', obs[0]))

    def test_lieux_ambigus(self):
        self.assertFalse(
            self.examiner(
                'Au bâtiment A, la fuite provient du toit.',
                'Au bâtiment A et B, la fuite a deux causes possibles.',
            )
        )

    def test_taxes_et_references(self):
        o = self.examiner(
            'Le devis n° X-78 s’élève à 650 euros HT.',
            'Le devis n° X-780 s’élève à 300 euros HT.',
            'Le devis n° X-78 s’élève à 780 euros TTC.',
            'Le devis n° X-78 s’élève à 990 euros HT.',
        )
        self.assertEqual([len(x['preuves']) for x in o], [1])
        self.assertIn('990', o[0]['preuves'][0]['extrait'])

    def test_montants_non_univoques(self):
        self.assertFalse(
            self.examiner(
                'La facture n° 223 porte sur 700 euros TTC.',
                'La facture n° 223 porte sur 800 euros TTC ou 900 euros TTC.',
            )
        )

    def test_evenements_distincts(self):
        self.assertFalse(
            self.examiner(
                'La réception du lot 8 est datée du 5 mai 2026.',
                'La réception du lot 8 date du 05/05/2026.',
                'La livraison du lot 8 date du 6 mai 2026.',
                'La réception du lot 80 date du 7 mai 2026.',
            )
        )

    def test_date_invalide(self):
        self.assertFalse(
            self.examiner(
                'La réception du lot 8 est datée du 5 mai 2026.',
                'La réception du lot 8 date du 31/02/2026.',
            )
        )

    def test_ancien_champ(self):
        self.assertTrue(
            self.examiner(
                'La dette brute est de 45 100 euros.',
                'La dette brute est de 40 400 euros.',
            )
        )

    def test_pas_de_droit_fr_en_mixte(self):
        a = RA.Acte(
            [
                {'block_id': 'b' + str(i), 'text': x}
                for i, x in enumerate(
                    (
                        'Référé-expertise',
                        'Par ces motifs',
                        'Dire qui est juridiquement responsable.',
                    )
                )
            ]
        )
        with patch.object(S, 'droits', return_value=['FR', 'FI']):
            self.assertFalse(S.rapprocher(self.desk, 'DOS-001', a))

    def test_trois_versions_dossier(self):
        chemins = [f'/Dossiers/DEMO/reponse-{i}.docx' for i in range(3)]
        for i, x in enumerate(chemins):
            self.nc.add(
                x, h.docx(['Conclusions', str(i), 'Par ces motifs', 'Rejeter.'])
            )
        r = C.instruire(
            self.desk,
            self.acteur,
            self.nc,
            chemins,
            'avant le 17 décembre 2026',
            '2026-12-16',
        )
        self.assertIn('relecture', r)
        self.assertTrue(r['conflits'])
        with self.assertRaises(Stop):
            C.instruire(
                self.desk,
                self.acteur,
                self.nc,
                chemins[:2] + ['/Hors/test.docx'],
                '',
                '',
            )


class Juridique(unittest.TestCase):
    def test_citations_contigues(self):
        r = R.extract(
            'CA Pau, 6 juin 2023, n° 21/02807. CA Basse-Terre, 25 avr. 2022, n° 21/00152. Cass. 2e civ., avis, 11 juill. 2024, n° 24-70.001.'
        )
        self.assertEqual(
            [(x['date'], x['rg'], x['pourvoi']) for x in r],
            [
                ('2023-06-06', '21/02807', ''),
                ('2022-04-25', '21/00152', ''),
                ('2024-07-11', '', '24-70.001'),
            ],
        )

    def test_deux_cours_meme_rg(self):
        ref = R.extract(
            'CA Pau, 6 juin 2023, n° 21/02807. CA Lyon, 6 juin 2023, n° 21/02807.'
        )
        self.assertNotEqual(J.cle(ref[0]), J.cle(ref[1]))
        docs = [
            ('Faux', 'CA Lyon, 6 juin 2023, RG 21/02807', ''),
            ('Bon', 'Cour d’appel de Pau, 6 juin 2023, RG 21/02807', ''),
        ]
        self.assertIsNone(J.trouver_decision(docs[:1], ref[0]))
        self.assertEqual(J.trouver_decision(docs, ref[0])[0], 'Bon')
        self.assertIsNone(
            J.trouver_decision(
                docs + [('X', 'CA Pau, 6 juin 2023, RG 21/02807. Autre contenu.', '')],
                ref[0],
            )
        )

    def test_contre_sens(self):
        h9 = J.analyser_citation(
            [('Arret', hv9.REJET, '')],
            {'pourvoi': '19-23.456'},
            '« le retard caractérise la faute de l’entrepreneur »',
        )
        self.assertEqual(h9['portee'], 'these_ecartee')

    def test_choix_dossier(self):
        v = [('a', '/a/Test.docx'), ('b', '/b/Autre.docx')]
        self.assertEqual(C.retrouver('TEST.docx', v), v[0])
        with self.assertRaises(Stop):
            C.retrouver('Test.docx', v + [('c', '/c/Test.docx')])

    def test_urgence_et_faits(self):
        a = h.docx(['Par ces motifs', 'Rejeter la demande.'])
        b = h.docx(
            [
                'Le devis prouve que les travaux sont réalisés.',
                '[●]',
                'L. 111-1 ne prévoit que cette sanction, seulement une amende.',
                '100 HT plus 200 TTC.',
                'Par ces motifs',
                'Ordonner une expertise.',
            ]
        )
        c = h.docx(['Par ces motifs', 'Accueillir la demande.'])
        r = C.analyser(a, b, c, 'avant le 17 décembre 2026', date(2026, 12, 16))
        self.assertTrue(
            {
                'echeance',
                'conflit',
                'execution',
                'nullite',
                'tva',
                'blanc',
                'dispositif',
            }
            <= {x['code'] for x in r['alertes']}
        )
        self.assertFalse(r['depot_automatique'])

    def test_revisions(self):
        a = h.docx(['Version 1', 'Par ces motifs', 'Rejeter.'])
        b = h.docx(['Version 2', 'Par ces motifs', 'Rejeter.', 'Dépens.'])
        data = C.copie_revisee(
            a, b, C.empreinte(a), C.empreinte(b), validation_humaine=True
        )
        z, t = C.word.lire(data)
        for marque in ['<w:ins ', '<w:del ']:
            self.assertIn(marque, t)
        self.assertIn(b'w:trackRevisions', z.read('word/settings.xml'))
        self.assertIn(b'settings.xml', z.read(C.word.RELATIONS))
        self.assertIn(b'settings.xml', z.read(C.word.TYPES))

    def test_version_changee(self):
        a = h.docx(['Version 1'])
        with self.assertRaises(Stop):
            C.copie_revisee(a, a, 'autre', C.empreinte(a), validation_humaine=True)
        with self.assertRaises(Stop):
            C.copie_revisee(a, a, C.empreinte(a), C.empreinte(a))

    def test_retrait_non_aplati(self):
        a, b = h.docx(['Version 1', 'Demande']), h.docx(['Version 1'])
        with self.assertRaises(Stop):
            C.copie_revisee(
                a, b, C.empreinte(a), C.empreinte(b), validation_humaine=True
            )

    def test_moteur_ne_cree_pas_sa_source(self):
        phrase = 'Le contrat présente une lacune à examiner.'

        class Faux:
            def json(self, regle, lot):
                return dict(
                    indices=[
                        dict(id=k, sens='contre', citation=c)
                        for k, c in [
                            ('p1', phrase),
                            ('p2', phrase),
                            ('p1', 'citation inventée par le modèle, sans preuve'),
                        ]
                    ]
                )

        x = C.contradictoire(Faux(), 'Quels risques ?', [dict(id='p1', texte=phrase)])
        self.assertEqual((len(x['indices']), x['rejetes']), (1, 2))


class Adaptateur:
    def __init__(self):
        self.vue = 'stable'
        self.actions = []

    def observer(self, c):
        return self.vue

    def agir(self, c, g):
        self.actions.append(g)

    def stop(self):
        pass


class Poste(unittest.TestCase):
    def setUp(self):
        self.p = Adaptateur()
        self.c = P.Cible('traitement', 'fenetre', 'zone', 'brouillon')
        self.logs = []
        self.s = P.Session(
            self.p,
            self.c,
            ['lire', 'brouillon', 'envoyer'],
            self.logs.append,
            lambda: True,
            consentement=True,
        )

    def prop(self):
        return self.s.proposer('Écrire Information privée', 'voix', P.CommandeLocale())[
            1
        ]

    def test_inactif(self):
        with self.assertRaises(Stop):
            P.Session(self.p, self.c, [], self.logs.append, lambda: True)

    def test_confirmation_unique(self):
        n = self.prop()
        self.assertFalse(self.p.actions)
        self.s.confirmer(n, True)
        with self.assertRaises(Stop):
            self.s.confirmer(n, True)
        self.assertEqual(len(self.p.actions), 1)
        self.assertNotIn('privée', str(self.logs))

    def test_arret(self):
        n = self.prop()
        self.s.echap()
        self.s.echap()
        with self.assertRaises(Stop):
            self.s.confirmer(n, True)
        self.assertFalse(self.p.actions)

    def test_derive(self):
        n = self.prop()
        self.p.vue = 'nouvelle'
        with self.assertRaises(Stop):
            self.s.confirmer(n, True)
        self.assertFalse(self.p.actions)

    def test_injection(self):
        class Faux:
            def json(self, *a):
                return {'verbe': 'envoyer'}

        with self.assertRaises(Stop):
            self.s.proposer('lire', 'agent', Faux())
        self.assertFalse(self.p.actions)

    def test_mcp_limite(self):
        p = M.FreefallLocal.__new__(M.FreefallLocal)
        with self.assertRaises(Stop):
            p('freefall_run_task', {})
        with self.assertRaises(Stop):
            p('freefall_act', {'lines': ['move 5 1', 'click 1 4']})
        with self.assertRaises(Stop):
            p('freefall_act', {'lines': ['move 5 1\nclick 1 4']})

    def test_mcp_sans_attestation(self):
        with self.assertRaises(Stop):
            P.MacFreefall(None, lambda c: False).observer(self.c)

    def test_pont_local(self):
        appels = []

        def rpc(n, a):
            appels.append((n, a))
            return dict(mode='background', label='Test', tasks=[], vue='empreinte')

        p = P.MacFreefall(rpc, lambda c: True)
        c = P.Cible('Test', 'id', '12,45', 'zone')
        p.agir(c, P.Geste('defiler', '12,45'))
        self.assertEqual(
            appels[-1], ('freefall_act', dict(lines=['scroll 12 45 0 -2']))
        )
        p.stop()
        self.assertEqual(appels[-1][0], 'freefall_stop')


def cas(mission, **donnees):
    extraits = {k: f'Fiche de test, champ {k} = {v}.' for k, v in donnees.items()}
    return V.verifier(
        mission, {k: (v, k, extraits[k]) for k, v in donnees.items()}, extraits
    )


class Exercices(unittest.TestCase):
    def test_titres(self):
        z = cas(
            'titres',
            franchise_type='déductible',
            perte='85000',
            franchise='5000',
            plafond='100000',
            consomme='45000',
            notification='2026-12-16',
            limite='2026-12-15',
        )
        self.assertEqual(z['calculs']['indemnite_hypothetique'], '55000')
        self.assertEqual(z['alertes'][0]['code'], 'avis')

    def test_rupture(self):
        z = cas(
            'rupture',
            notification='2026-10-01',
            fin='2026-12-01',
            volume_initial='90000',
            volume_preavis='10000',
        )
        self.assertEqual(z['calculs']['jours_calendaires_ecoules'], 61)
        self.assertEqual(z['alertes'][0]['code'], 'volume')

    def test_it(self):
        self.assertEqual(
            len(
                cas(
                    'informatique',
                    lieu_annexe='USA',
                    lieu_contrat='France',
                    effacement='30 jours',
                    sauvegardes='180 jours',
                )['alertes']
            ),
            2,
        )

    def test_fonds(self):
        self.assertEqual(
            len(
                cas(
                    'fonds',
                    activite='restaurant',
                    destination='épicerie',
                    accord='inconnu',
                )['alertes']
            ),
            2,
        )

    def test_international(self):
        self.assertEqual(
            len(cas('international', loi='France', juridiction='Finlande')['alertes']),
            2,
        )

    def test_recouvrement(self):
        self.assertEqual(
            len(
                cas('recouvrement', naissance='2026-05-04', ouverture='2026-11-02')[
                    'alertes'
                ]
            ),
            2,
        )

    def test_journee(self):
        jour = [
            dict(
                compte='01',
                dossier='D',
                message_id=str(i),
                empreinte=str(i),
                echeance=i == 6,
                suspicion=i == 30,
            )
            for i in range(55)
        ]
        z = V.journee(jour + jour[:5])
        self.assertEqual(
            (len(z), z[0]['action'], z[1]['action']), (55, 'isoler', 'delai')
        )
        self.assertFalse(any(c['envoi'] for c in z))

    def test_fausse_preuve(self):
        with self.assertRaises(Stop):
            V.verifier(
                'recouvrement',
                {'naissance': ('2026-01-03', 'a', 'La date est le 2026-01-03')},
                {'a': 'inconnu'},
            )


class ComparaisonHTTP(h.Base):
    def setUp(self):
        super().setUp()
        self.chemins = [f'/Dossiers/DEMO/version-{i}.docx' for i in range(3)]
        for i, p in enumerate(self.chemins):
            self.nc.add(
                p, h.docx(['Conclusions', str(i), 'Par ces motifs', 'Rejeter.'])
            )

    def post(self, route, corps, csrf='token', role='avocat'):
        import io, json
        import test_v56106_envoi as T

        brut = json.dumps(corps).encode()
        env = {
            'HTTP_X_AXIORHUB_USER': 'avocate',
            'HTTP_X_AXIORHUB_ROLE': role,
            'HTTP_ORIGIN': T.ORIGINE,
            'HTTP_X_CSRF_TOKEN': csrf,
            'CONTENT_TYPE': 'application/json',
            'CONTENT_LENGTH': str(len(brut)),
            'wsgi.input': io.BytesIO(brut),
        }
        o = RA.api(
            env,
            self.desk,
            {'origin': T.ORIGINE, 'csrf': 'token'},
            '/p',
            RA.PREFIXE + route,
            {},
            'POST',
            self.nc,
        )
        return o['status'][:3], json.loads(o['body'])

    def test_acces(self):
        self.assertEqual(
            self.post('comparer', {'chemins': self.chemins}, csrf='faux')[0], '403'
        )
        self.assertEqual(
            self.post('comparer', {'chemins': self.chemins}, role='assistant')[0], '403'
        )
        self.assertNotEqual(self.post('revision', {'chemins': self.chemins})[0], '200')

    def test_copie_sur_version(self):
        import base64

        code, d = self.post('comparer', dict(chemins=self.chemins))
        self.assertEqual(code, '200')
        req = dict(chemins=self.chemins, empreintes=d['empreintes'], valider=True)
        code, sortie = self.post('revision', req)
        self.assertEqual(code, '200')
        self.assertIn(
            b'w:trackRevisions',
            C.word.lire(base64.b64decode(sortie['word']))[0].read('word/settings.xml'),
        )
        self.nc.add(self.chemins[2], h.docx(['Nouvelle rédaction']))
        self.assertNotEqual(self.post('revision', req)[0], '200')

    def test_options(self):
        with patch(
            'agent.negociation56122.documents_word',
            return_value=[self.chemins[0], '/Dossiers/Autre/Secret.docx'],
        ):
            code, d = self.post('versions', dict(path=self.chemins[1]))
        self.assertEqual((code, d), ('200', dict(versions=[self.chemins[0]])))


class PontVoix(unittest.TestCase):
    def test_micro_local(self):
        from agent import panneau56123 as interface

        with patch.object(
            interface.dictee56110, 'active', return_value=True
        ), patch.object(
            interface.dictee56110, 'transcrire', return_value='Page suivante.'
        ):
            self.assertEqual(interface.dicter({}, b'simule'), 'Page suivante')

    def test_silence_sans_repli(self):
        from agent import panneau56123 as interface

        with patch.object(
            interface.dictee56110, 'active', return_value=False
        ), patch.object(interface.dictee56110, 'transcrire') as t:
            with self.assertRaises(Stop):
                interface.dicter({}, b'simule')
            t.assert_not_called()

    def test_pas_de_sous_montant(self):
        t = 'Le montant indiqué est de 1100 euros.'
        with self.assertRaisesRegex(Stop, 'trace_incomplete'):
            V.verifier(
                'rupture',
                dict(
                    notification=('2026-01-01', 'a', 'La date est 2026-01-01'),
                    fin=('2026-01-02', 'b', 'La date est 2026-01-02'),
                    volume_initial=('100', 'c', t),
                ),
                {'a': 'La date est 2026-01-01', 'b': 'La date est 2026-01-02', 'c': t},
            )

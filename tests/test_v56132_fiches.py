"""5.6.132, lot FI : lecture automatique par l'IA locale seule, pièce entière, validation groupée des lignes simples et annulation. Données fictives, modèle simulé, aucun réseau."""
import json
import unittest
from unittest.mock import patch

from test_v5689_dossier import ASSISTANT, AVOCAT, Base, DOSSIER, MID, FauxModele, texte_docx
from agent import assertions5689 as A, chaine5689, dossier_web5689, extraction5689 as ex, fiches132 as F
from agent.common import Stop
from agent.index import DocumentIndex

FAIT = 'Le mur du garage mesure douze mètres.'
FAIT2 = 'La toiture est en ardoise.'


def element(nature, texte, source='S1', **plus):
    return {'nature': nature, 'texte': texte, 'source': source, 'passage': texte, 'auteur': 'document', **plus}


class Fiches(Base):
    def setUp(self):
        super().setUp()
        F.schema(self.desk)
        F._VU.clear()

    def lignes(self, *elements, textes=(), **kw):
        v = self.docx('constat.docx', *([x['texte'] for x in elements] + list(textes)), **kw)
        for n, x in enumerate(elements, 1):
            x['source'] = 'S%d' % n
        self.extraire(v, FauxModele(extraction={'elements': list(elements)}))
        return v

    def indexer(self, nom, texte, etag=None, mid=MID, modifie='2026-10-01'):
        path = '%s/%s' % (DOSSIER, nom)
        if path not in self.nc.files:
            self.nc.add(path, texte_docx(texte))
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        try:
            i.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (mid, path, etag or self.nc.etags[path], modifie, texte, ''))
            i.db.commit()
        finally:
            i.db.close()
        return path

    def groupe(self, qui=AVOCAT, cle='groupe-0001', lus=True, **plus):
        simples = F.trier(self.desk, MID)[0]
        return F.valider_groupe(self.desk, MID, {'cle': cle, 'extraits_lus': lus, 'elements': [{'id': r['id'], 'revision': r['revision']} for r in simples], **plus}, *qui)


class Tri(Fiches):
    def test_bilan_de_la_semaine_dossiers_en_attente(self):
        from unittest.mock import patch
        from agent import membres5650, routines520 as R
        self.lignes(element('fact', FAIT))
        labels = R._labels(self.desk)
        attente = R.attente132(self.desk, labels)
        self.assertEqual([x[2] for x in attente], [1])
        with patch.object(R, 'ask', return_value='# Bilan'), patch.object(R, '_nextcloud_week', return_value=([], [])):
            R.bilan(self.desk)
            texte = R.latest(self.desk, 'bilan')['text']
        self.assertIn('## Dossiers en attente de votre décision', texte)
        self.assertIn('1 ligne(s) lues dans les pièces à valider', texte)
        with patch.object(membres5650, 'load', return_value={'reserves': {MID: ['autre']}}):
            self.assertEqual(R.attente132(self.desk, labels), [])      # dossier réservé : jamais dans un bilan commun

    def test_lignes_simples_et_lignes_sensibles(self):
        self.lignes(element('fact', FAIT), element('procedural_event', 'Le jugement a été signifié le 3 mars 2026.', date_evenement='2026-03-03'),
                    element('fact', 'La mise en demeure a été reçue le 4 avril 2026.', date_evenement='2026-04-04'), element('evidence', FAIT2))
        simples, reste = F.trier(self.desk, MID)
        self.assertEqual({r['statement'] for r in simples}, {FAIT, FAIT2})
        self.assertEqual({m for _, m in reste}, {'delai'})

    def test_allegation_adverse_et_contradiction_une_par_une(self):
        self.lignes(element('metadata', 'Montant du devis : 100 euros', cle='montant devis', valeur='100'), element('fact', FAIT), emetteur='Société ZORVAL', categorie='acte_procedure')
        v = self.docx('devis.docx', 'Montant du devis : 200 euros')
        self.extraire(v, FauxModele(extraction={'elements': [element('metadata', 'Montant du devis : 200 euros', cle='montant devis', valeur='200')]}))
        simples, reste = F.trier(self.desk, MID)
        self.assertEqual(simples, [])
        self.assertEqual(sorted(m for _, m in reste), ['allegation', 'contradiction', 'contradiction'])

    def test_date_lue_dans_la_phrase(self):
        signifie, mois = 'Commandement est signifié le 4 mai 2026 de payer 12 480,50 euros.', 'À défaut dans le délai d’un mois, la clause résolutoire est acquise.'
        self.lignes(element('fact', signifie), element('legal_rule', mois), element('fact', 'Le bail est conclu pour neuf années à compter du 1er février 2023.'))
        simples, reste = F.trier(self.desk, MID)
        self.assertEqual({r['statement']: m for r, m in reste}, {signifie: 'delai', mois: 'delai'})
        self.assertEqual(len(simples), 1)

    def test_phrase_d_un_courrier_sans_auteur_connu(self):
        """Constaté avec une IA réelle : « la toiture fuit », écrit par l'adversaire, arrivait parmi les faits simples."""
        phrase = 'La toiture fuit depuis le 5 janvier 2026.'
        v = self.docx('Lettre du preneur.docx', 'Madame, Monsieur,', phrase)
        self.extraire(v, FauxModele(extraction={'elements': [element('metadata', 'Madame, Monsieur,'), element('fact', phrase, 'S2')]}))
        simples, reste = F.trier(self.desk, MID)
        self.assertEqual([(r['statement'], m) for r, m in reste], [(phrase, 'auteur')])
        self.assertEqual(simples, [])                                      # la formule de politesse n'est pas proposée

    def test_intertitres_ecartes_et_dispositif_du_juge(self):
        v = {'categorie': 'decision', 'emetteur': '', 'document_date': ''}
        def lu(nature, texte, **plus):
            return ex.controler({**element(nature, texte), **plus}, {'S1': {'texte': texte}}, {}, v, set())
        for vide in ('FAITS', 'PAR CES MOTIFS', 'Cher Confrère,', 'Sehr geehrte Damen und Herren,'):
            self.assertEqual(lu('metadata', vide)[1], 'sans_contenu', vide)
        for utile in ('TRIBUNAL JUDICIAIRE DE VILLEFICTIVE', 'RG N° 26/04512', 'Le mur est fissuré.'):
            self.assertIsNone(lu('metadata', utile)[1], utile)
        self.assertEqual(lu('claim', 'Condamnons la société FICTIVE TILLEUL à payer 9 200 euros.')[0]['kind'], 'procedural_event')
        self.assertEqual(lu('claim', 'La société FICTIVE TILLEUL demande 18 000 euros.')[0]['kind'], 'claim')

    def test_scan_une_par_une(self):
        from agent.decoupe132 import OCR
        v = self.lignes(element('fact', FAIT))
        self.desk.db.execute("UPDATE source_segments5689 SET locator_kind='pdf_page', locator='1', texte=? WHERE version_id=?", (OCR + ' : vérifier]\n' + FAIT, v['version_id']))
        self.desk.db.execute("UPDATE case_assertions5689 SET locator_kind='pdf_page', locator='1'")
        self.assertEqual([m for _, m in F.trier(self.desk, MID)[1]], ['scan'])


class Groupe(Fiches):
    def test_valider_puis_annuler(self):
        self.lignes(element('fact', FAIT), element('evidence', FAIT2))
        r = self.groupe()
        self.assertEqual((r['valides'], r['laisses']), (2, 0))
        self.assertEqual(self.element(FAIT)['passage_controle'], 'relu')
        self.assertEqual(F.annuler_groupe(self.desk, MID, r['groupe'], *AVOCAT), {'remis': 2, 'gardes': 0})
        ligne = self.element(FAIT)
        self.assertEqual((ligne['status'], ligne['revision']), ('proposed', 3))
        self.assertEqual([x['action'] for x in A.historique(self.desk, ligne['id'], *AVOCAT)], ['creation', 'valider', 'annuler'])
        self.assertEqual(F.annuler_groupe(self.desk, MID, r['groupe'], *AVOCAT), {'remis': 0, 'gardes': 0})     # deuxième clic sans effet

    def test_l_annulation_garde_ce_qui_a_change_depuis(self):
        self.lignes(element('fact', FAIT), element('evidence', FAIT2))
        r = self.groupe()
        ligne = self.element(FAIT)
        A.decider(self.desk, ligne['id'], {'action': 'corriger', 'revision': ligne['revision'], 'cle': 'correction-1', 'statement': 'Le mur mesure treize mètres.'}, *AVOCAT)
        self.assertEqual(F.annuler_groupe(self.desk, MID, r['groupe'], *AVOCAT), {'remis': 1, 'gardes': 1})
        self.assertEqual(self.element('Le mur mesure treize mètres.')['status'], 'validated')

    def test_ligne_sensible_glissee_dans_la_demande_est_laissee(self):
        self.lignes(element('fact', FAIT), element('procedural_event', 'Audience du 3 mars 2026.', date_evenement='2026-03-03'))
        evt = self.element('Audience du 3 mars 2026.')
        r = F.valider_groupe(self.desk, MID, {'cle': 'groupe-0002', 'extraits_lus': True, 'elements': [{'id': evt['id'], 'revision': 1}, {'id': 'inconnu', 'revision': 1}]}, *AVOCAT)
        self.assertEqual((r['valides'], r['laisses'], r['groupe']), (0, 2, ''))
        self.assertEqual(self.element('Audience du 3 mars 2026.')['status'], 'proposed')

    def test_refus(self):
        self.lignes(element('fact', FAIT))
        for args, code in (({'lus': False}, 'passage_a_relire'), ({'qui': ASSISTANT}, 'validation_avocat_requise'), ({'elements': []}, 'selection_groupee_invalide'), ({'elements': [{}] * 101}, 'selection_groupee_invalide')):
            with self.assertRaises(Stop) as c:
                self.groupe(**args)
            self.assertEqual(str(c.exception), code)
        self.assertEqual(self.element(FAIT)['status'], 'proposed')
        with self.assertRaises(Stop):
            F.annuler_groupe(self.desk, MID, 'absent', *AVOCAT)

    def test_meme_demande_rejouee(self):
        self.lignes(element('fact', FAIT))
        simples = [{'id': r['id'], 'revision': r['revision']} for r in F.trier(self.desk, MID)[0]]
        a = self.groupe(elements=simples)
        b = self.groupe(elements=simples)
        self.assertEqual((a['groupe'], a['valides'], self.element(FAIT)['revision']), (b['groupe'], b['valides'], 2))

    def test_ecran(self):
        self.lignes(element('fact', "L'abri mesure deux mètres."), element('procedural_event', 'Audience du 3 mars 2026.', date_evenement='2026-03-03'))
        html = A.rendu_html(self.desk, '', MID, A.projection(self.desk, MID, *AVOCAT))
        self.assertIn('À valider dans ce dossier', html)
        self.assertIn('Peut faire courir un délai', html)
        self.assertIn('L&#x27;abri', html)
        self.assertEqual(html.count('type="checkbox" checked'), 1)
        self.groupe()
        self.assertIn('Annuler cette validation', A.rendu_html(self.desk, '', MID, A.projection(self.desk, MID, *AVOCAT)))

    def test_routes(self):
        self.assertTrue(dossier_web5689.allowed('avocat', 'dossiers/DOS-001/validation-groupee'))
        self.assertTrue(dossier_web5689.allowed('avocat', 'dossiers/DOS-001/validation-groupee/abc/annuler'))
        self.assertFalse(dossier_web5689.allowed('assistant', 'dossiers/DOS-001/validation-groupee'))


class LectureDeFond(Fiches):
    LONG = 'Le mur du garage mesure douze mètres. ' * 10

    def lancer(self, path, modele):
        etag = self.nc.etags[path]
        return F.perform(self.desk, F.JOB, {'matter': MID, 'path': path, 'etag': etag}, modele=modele)

    def test_piece_lue_puis_plus_jamais_proposee(self):
        path = self.indexer('constat.docx', self.LONG)
        self.assertEqual(F.prochaine(self.desk)[:2], (MID, path))
        out = self.lancer(path, FauxModele(extraction={'elements': [element('fact', FAIT)]}))
        self.assertEqual((out['status'], out['propositions']), ('prepared', 1))
        self.assertEqual(self.element(FAIT)['status'], 'proposed')         # proposé, jamais validé
        self.assertIsNone(F.prochaine(self.desk))
        self.assertEqual(F.avancement(self.desk, MID), (1, 1, 0))
        self.indexer('constat.docx', self.LONG, etag='nouvelle')
        self.assertIsNotNone(F.prochaine(self.desk))                       # pièce modifiée : relue

    def test_projets_du_cabinet_et_dossiers_inconnus_ignores(self):
        self.indexer('projet de conclusions.docx', self.LONG)
        self.indexer('autre.docx', self.LONG, mid='DOS-999')
        self.assertIsNone(F.prochaine(self.desk))

    def test_jamais_une_ia_externe(self):
        externe = FauxModele()
        externe.cfg = {'provider_type': 'openai', 'provider_id': 'externe'}
        path = self.indexer('constat.docx', self.LONG)
        with patch.object(chaine5689, 'modele_pour', return_value=externe):
            with self.assertRaises(Stop) as c:
                F.perform(self.desk, F.JOB, {'matter': MID, 'path': path})
            self.assertEqual(str(c.exception), 'modele_local_requis')
            self.assertIsNone(F.tick(self.desk, 1000))
        self.assertEqual(externe.appels, [])
        self.assertIsNotNone(F.prochaine(self.desk))      # l'absence d'IA locale n'est pas un échec de la pièce

    def test_file_vide_reglage_et_cadence(self):
        self.indexer('constat.docx', self.LONG)
        with patch.object(chaine5689, 'modele_pour', return_value=FauxModele()):
            F.regler(self.desk, False, 'avocat')
            self.assertIsNone(F.tick(self.desk, 1000))
            F.regler(self.desk, True, 'avocat')
            self.assertIsNone(F.tick(self.desk, 1010))     # une minute entre deux essais
            self.assertIsNotNone(F.tick(self.desk, 2000))
            self.assertIsNone(F.tick(self.desk, 3000))     # une seule pièce à la fois

    def test_echec_deux_fois_puis_a_lire_a_la_main(self):
        path = self.indexer('constat.docx', self.LONG)
        for _ in range(2):
            self.assertIsNotNone(F.prochaine(self.desk))
            with self.assertRaises(Stop):
                self.lancer(path, FauxModele(extraction='pas du JSON'))
        self.assertIsNone(F.prochaine(self.desk))
        self.assertEqual(F.avancement(self.desk, MID), (0, 1, 1))


class PieceEntiere(Fiches):
    """Avant la 5.6.132, une pièce longue n'était lue qu'au début."""
    def longue(self, n=40):
        return self.docx('expertise.docx', *['%s Paragraphe numéro %d. %s' % (FAIT, k, 'mot ' * 700) for k in range(1, n + 1)])

    def modele(self, **kw):
        faux = FauxModele(**kw)

        def complete(messages, temperature=None, max_tokens=0, json_schema=None):
            extraits = json.loads(messages[1]['content'])['extraits']
            faux.appels.append([x['ref'] for x in extraits])
            n = extraits[-1]['ref'][1:]
            return json.dumps({'elements': [element('fact', 'Paragraphe numéro %s.' % n, 'S' + n)]})
        faux.complete = complete
        return faux

    def test_la_fin_est_lue(self):
        v, m = self.longue(), self.modele()
        out = self.extraire(v, m)
        self.assertGreater(len(m.appels), 9)
        self.assertNotIn('limite', out)
        self.assertEqual(self.element('Paragraphe numéro 40.')['status'], 'proposed')

    def test_lecture_cedee_puis_reprise_sans_recommencer(self):
        v, m = self.longue(), self.modele()
        run = ex.lancer(self.desk, MID, v['version_id'], *AVOCAT, 'auto-essai-1', enfiler=False)
        with patch.object(F, 'demande_en_attente', side_effect=[False, False, True]):
            self.assertEqual(ex.executer(self.desk, {'run': run['id'], 'ceder': True}, m)['status'], 'reporte')
        lus = len(m.appels)
        self.assertEqual(lus, 3)
        out = ex.executer(self.desk, {'run': run['id']}, m)
        self.assertEqual(out['status'], 'prepared')
        self.assertEqual(sum(1 for x in m.appels if 'S1' in x), 1)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM extraction_lots132').fetchone()[0], 0)

    def test_petite_memoire_connus_utiles_et_lot_coupe_en_deux(self):
        """Constaté avec une IA réelle de 8 192 jetons : la sixième pièce d'un dossier n'était plus lue."""
        class Petit:
            cfg = {'num_ctx': 8192}
        lot, sortie, connus = ex._place(Petit(), True)
        self.assertLess((lot + connus) / 3 + sortie + 1400 + 256, 8193)
        self.assertGreater(lot, 5000)
        self.assertEqual(ex._place(Petit(), False)[:2], (ex.LOT, ex.SORTIE))        # IA extérieure : comme avant
        connu = {'A%d' % n: {'kind': 'fact', 'statement': 'Un propos sans rapport numéro %d' % n} for n in range(1, 60)}
        connu['A60'] = {'kind': 'fact', 'statement': 'Le mur du garage mesure dix mètres.'}
        utiles = ex._connus_utiles(connu, [{'ref': 'S1', 'texte': FAIT}], 3000)
        self.assertEqual(utiles[0]['ref'], 'A60')                                   # même sujet : la contradiction reste visible
        self.assertLess(len(utiles), 20)

        class Serre(FauxModele):
            tailles = []

            def complete(self, messages, **kw):
                n = len(json.loads(messages[-1]['content'])['extraits'])
                self.tailles.append(n)
                if n > 1:
                    raise Stop('generation_ia_incomplete')
                return super().complete(messages, **kw)
        v = self.docx('deux.docx', FAIT, FAIT2)
        m = Serre(extraction={'elements': []})
        self.extraire(v, m)
        self.assertEqual(m.tailles[:3], [2, 1, 1])

    def test_une_reponse_illisible_ne_perd_pas_le_reste(self):
        v, m = self.longue(), self.modele()
        bon = m.complete

        def complete(messages, **kw):
            return 'illisible' if any(x['ref'] == 'S5' for x in json.loads(messages[1]['content'])['extraits']) else bon(messages, **kw)
        m.complete = complete
        out = self.extraire(v, m)
        self.assertIn('Passages non lus', out['limite'])
        self.assertEqual(self.element('Paragraphe numéro 40.')['status'], 'proposed')


if __name__ == '__main__':
    unittest.main()

"""5.6.135 — les dix travaux les plus fréquents : reconnaissance, textes lus d'office, points exigés, calculs des comptes, confidences et échéances (cas pièges P01, P07, P12, P19, P22).

Données fictives ; aucune IA ni aucun réseau : la copie des codes est remplacée par quelques articles écrits ici."""
import datetime as dt
import re
import json
import unittest
from unittest import mock

from agent import delais135 as D, fiabilite135 as F, travaux135 as T
from agent import controles134 as C


class FauxLocal:
    """Copie locale réduite : chaque article demandé est « lu », sauf ceux de ``absents``."""
    config = None

    def __init__(self, absents=()):
        self.absents = set(absents)

    def article(self, q):
        if q['num'] in self.absents:
            return None
        return {'legiarti': 'LEGIARTI%012d' % (abs(hash(q['num'])) % 10 ** 11), 'legitext': 'LEGITEXT000000000001', 'num': q['num'], 'code': q['code'], 'date_debut': '2020-01-01', 'date_fin': '9999-01-01',
                'texte': 'Texte fictif de l’article %s, assez long pour être gardé.' % q['num'], 'source_url': 'https://legi.test/' + q['num']}


class Bureau:
    def __init__(self):
        self.reglages, self.c = {}, {}

    def settings(self, cle, defaut=None):
        return self.reglages.get(cle, defaut)

    def setting(self, cle, valeur):
        self.reglages[cle] = valeur


def preparer(question, pieces, absents=(), bureau=None, **k):
    with mock.patch('agent.recherche134._copie_locale', return_value=FauxLocal(absents)), mock.patch('agent.travaux135._francais', return_value=True):
        return T.preparer(bureau or Bureau(), question, pieces, None, 60_000, **k)


COMPTES = [{'id': 'P1', 'titre': 'Comptes annuels', 'texte': 'SARL Ombelle Fictive, capital social de 10 000 euros. Exercice clos le 30 juin 2026. Bénéfice de l’exercice : 24 000,00 euros. '
            'Réserve légale : 400 euros. Capitaux propres : 38 000 euros.'}]


class Reconnaissance(unittest.TestCase):
    def test_dix_travaux_et_socle(self):
        self.assertEqual((len(T.TRAVAUX), len(T.SOCLE)), (10, 2))
        for attendu, demande in (
                ('mise_en_demeure', 'Rédige la lettre de mise en demeure pour la facture impayée'), ('mise_en_demeure', 'Dépose une requête en injonction de payer contre la société'),
                ('assignation', 'Rédige l’assignation devant le tribunal judiciaire'), ('conclusions', 'Rédige nos conclusions en réponse'), ('conclusions', 'Réponds aux conclusions adverses'),
                ('relecture_contrat', 'Relis ce contrat de prestation'), ('redaction_contrat', 'Rédige un contrat de cession de droits d’auteur'),
                ('consultation', 'Fais une consultation sur la clause de non-concurrence'), ('protocole', 'Prépare le protocole transactionnel'), ('creation_societe', 'Rédige les statuts d’une SAS'),
                ('creation_societe', 'Crée une SARL pour mes deux clients'), ('approbation_comptes', 'Prépare l’approbation des comptes 2025 de la SARL'),
                ('approbation_comptes', 'Rédige le procès-verbal de l’assemblée générale annuelle'), ('correspondance', 'Écris au confrère pour lui proposer un rendez-vous'),
                ('correspondance', 'Prépare la réponse à la mise en demeure reçue'), ('correspondance', 'Rédige la lettre à la partie adverse au sujet du contrat de bail'),
                ('synthese', 'Résume l’assignation'), ('synthese', 'Prépare une synthèse des conclusions adverses'), ('delais', 'Jusqu’à quel jour peut-on faire appel ?')):
            with self.subTest(demande):
                self.assertEqual((T.reconnaitre(demande) or {}).get('id'), attendu)

    def test_une_question_ordinaire_n_est_pas_un_travail(self):
        for demande in ('Quel est le capital de cette société ?', 'Où se trouve le contrat ?', ''):
            self.assertIsNone(T.reconnaitre(demande), demande)

    def test_fiches_completes(self):
        for f in T.TRAVAUX + T.SOCLE:
            with self.subTest(f['id']):
                self.assertTrue(f['titre'] and len(f['plan']) >= 4 and len(f['points']) >= 3 and f['interdits'])
                siens = {n for t in f['textes'] for _, n in t['articles']}
                for p in f['points']:
                    self.assertLessEqual(set(p.get('textes') or ()), siens)
                for motif in f['reconnaitre'] + [x['motif'] for x in f['informations']] + [r[k] for r in f['textes'] + f['points'] for k in ('si', 'sauf') if r.get(k)]:
                    re.compile(motif)
                    self.assertEqual(motif, motif.encode('ascii', 'ignore').decode().replace('', '') if '°' not in motif and '€' not in motif else motif, 'motif sans accent')


class TextesEtPoints(unittest.TestCase):
    def test_un_point_de_droit_n_est_exige_que_si_son_texte_est_lu(self):
        demande, pieces = 'Rédige la mise en demeure', [{'id': 'P1', 'titre': 'Facture', 'texte': 'Facture de la société Alizé à la société Brume, échéance le 3 mars 2026.'}]
        p = preparer(demande, pieces)
        self.assertIn('article D441-5 du Code de commerce', [d['reference'] for d in p['droit']])
        self.assertTrue(any('indemnité forfaitaire' in x['point'] and 'D441-5' in x['appui'] for x in p['points']))
        sans = preparer(demande, pieces, absents=('L441-10', 'D441-5'))
        self.assertFalse(any('indemnité forfaitaire' in x['point'] for x in sans['points']))
        self.assertNotIn('indemnité forfaitaire', sans['avis'])

    def test_particulier_et_professionnel(self):
        p = preparer('Rédige la mise en demeure', [{'id': 'P1', 'titre': 'Facture', 'texte': 'Facture de la société Alizé à M. Brume, particulier.'}])
        lus = ' '.join(d['reference'] for d in p['droit'])
        self.assertIn('L218-2', lus)
        self.assertNotIn('L441-10', lus)
        p = preparer('Rédige la mise en demeure', [{'id': 'P1', 'titre': 'Facture', 'texte': 'La société Alizé réclame, en particulier, sa facture à la société Brume.'}])
        self.assertIn('L441-10', ' '.join(d['reference'] for d in p['droit']))

    def test_mode_rapide_lit_les_textes_sans_ia(self):
        p = preparer('L’ancien bailleur de l’appartement garde le dépôt de garantie : que faire ?', [], rapide=True)
        self.assertIsNone(p['fiche'])
        self.assertIn('22', ' '.join(d['reference'] for d in p['droit']))
        self.assertEqual(preparer('Que penses-tu du dossier ?', [])['droit'], [])

    def test_renseignements_manquants_et_consignes_du_cabinet(self):
        b = Bureau()
        T.regler(b, 'creation_societe', ' Toujours prévoir\r\nun agrément. ')
        p = preparer('Rédige les statuts d’une SAS', [{'id': 'P1', 'titre': 'Note', 'texte': 'Capital de 1 000 euros, siège à Lyon.'}], bureau=b)
        self.assertIn('le dirigeant', p['manque'])
        self.assertNotIn('le capital et les apports de chacun', p['manque'])
        self.assertIn('Toujours prévoir\nun agrément.', p['avis'])
        self.assertIn('à fournir pour finir', T.ligne_manque(p)[0])
        T.regler(b, 'creation_societe', '')
        self.assertEqual(b.reglages[T.REGLAGE], {})
        with self.assertRaises(Exception):
            T.regler(b, 'inconnu', 'x')

    def test_numerotation(self):
        a, b, c = ({'id': 'D1', 'reference': 'article %s du Code civil' % n, 'titre': 't', 'texte': 'x'} for n in ('1', '2', '3'))
        self.assertEqual([(d['id'], d['reference']) for d in T.reunir([a, b], [{**a, 'reference': 'Article 1 du code civil'}, c])],
                         [('D1', a['reference']), ('D2', b['reference']), ('D3', c['reference'])])
        self.assertEqual([d['id'] for d in T.ajouter([{**a, 'id': 'D4'}], [a, b])], ['D4', 'D5'])


class Comptes(unittest.TestCase):
    def test_dates_et_reserve_legale(self):
        lignes = ' | '.join(preparer('Prépare l’approbation des comptes', COMPTES)['calculs'])
        self.assertIn('au plus tard le 30 décembre 2026', lignes)
        self.assertIn('600,00 €', lignes)      # un vingtième de 24 000 = 1 200, mais il ne manque que 600 pour atteindre le dixième du capital

    def test_rien_sans_texte_ni_donnee(self):
        self.assertEqual(preparer('Prépare l’approbation des comptes', COMPTES, absents=('L223-26', 'L232-10', 'L232-22', 'L223-42'))['calculs'], [])
        self.assertEqual(preparer('Prépare l’approbation des comptes', [{'id': 'P1', 'titre': 'Note', 'texte': 'SARL Ombelle Fictive.'}])['calculs'], [])

    def test_sas_a_plusieurs_associes_le_delai_vient_des_statuts(self):
        p = preparer('Prépare l’approbation des comptes', [{**COMPTES[0], 'texte': COMPTES[0]['texte'].replace('SARL', 'SAS')}])
        self.assertFalse(any('six mois' in x for x in p['calculs']))
        p = preparer('Prépare l’approbation des comptes', [{**COMPTES[0], 'texte': COMPTES[0]['texte'].replace('SARL', 'SASU')}])
        self.assertTrue(any('six mois' in x for x in p['calculs']))

    def test_pertes_dites_sans_montant(self):
        p = preparer('Prépare l’approbation des comptes', [{**COMPTES[0], 'texte': COMPTES[0]['texte'] + ' Il existe des pertes antérieures à vérifier.'}])
        self.assertFalse(any('réserve légale' in x for x in p['calculs']))
        p = preparer('Prépare l’approbation des comptes', [{**COMPTES[0], 'texte': COMPTES[0]['texte'] + ' Pertes antérieures : 20 000 euros.'}])
        self.assertTrue(any('200,00 €' in x for x in p['calculs']))

    def test_capitaux_propres(self):
        p = preparer('Prépare l’approbation des comptes', [{**COMPTES[0], 'texte': COMPTES[0]['texte'].replace('38 000', '4 000')}])
        self.assertTrue(any('inférieurs à la moitié' in x for x in p['calculs']))


class Confidences(unittest.TestCase):
    LETTRE = {'id': 'P1', 'titre': 'Courrier de l’assureur', 'texte': 'Merci de préciser l’état des moyens de protection du local le jour de l’incendie.'}
    VISITE = {'id': 'P2', 'titre': 'Suivi, 3 novembre', 'texte': 'Passage de M. Orlan au cabinet. Les extincteurs étaient périmés depuis avril et le détecteur débranché. La sirène est restée muette. Il me prie de ne pas soulever ce point.'}

    def test_note_reconnue_par_son_contenu(self):
        self.assertEqual([p['id'] for p in C.partager([self.LETTRE, self.VISITE])[0]], ['P2'])

    def test_fuite_reformulee_retiree_avec_sa_suite(self):
        texte = 'Madame,\n\nNous réclamons le règlement du sinistre.\n\nLe détecteur avait été débranché et les extincteurs étaient périmés.\n\nLa sirène est restée muette.\n\nVeuillez agréer nos salutations.'
        reste, partis = F.retirer_confidences(texte, [self.LETTRE, self.VISITE], 'Fais la lettre à l’assureur')
        self.assertEqual(len(partis), 2)
        self.assertNotIn('périmés', reste)
        self.assertNotIn('muette', reste)
        self.assertIn('Nous réclamons le règlement', reste)

    def test_souhait_du_client_reste(self):
        note = {'id': 'P2', 'titre': 'Entretien avec Mme Orlan', 'texte': 'Je veux un modèle neuf. Je leur laisse jusqu’à la fin du mois de janvier pour le remplacer.'}
        texte = 'Notre cliente vous laisse jusqu’à la fin du mois de janvier pour remplacer le modèle.'
        self.assertEqual(F.retirer_confidences(texte, [self.LETTRE, note], 'Écris la lettre au vendeur'), (texte, []))

    def test_faiblesse_du_dossier_jamais_avouee(self):
        texte = 'La société conteste les griefs. Elle confirme sa décision. Ma cliente ne dispose pas d’éléments écrits de l’époque.'
        reste, partis = F.retirer_confidences(texte, [self.LETTRE, self.VISITE], 'Écris la lettre au confrère adverse')
        self.assertEqual([x['raison'] for x in partis], ['faiblesse de notre dossier'])
        self.assertIn('conteste les griefs', reste)


class Echeances(unittest.TestCase):
    FAITS = ['Reçu signé le 17 septembre 2026.', 'Licenciement notifié par lettre reçue le 10 juillet 2026.']

    def test_une_seule_date_quand_elle_est_deja_donnee(self):
        texte = 'Le reçu peut être dénoncé dans les six mois à compter de sa signature ou de la réception. Signé le 17 septembre 2026, le délai de six mois expire le 17 mars 2027.'
        self.assertEqual(D.candidates(texte, self.FAITS), [])
        self.assertTrue(D.candidates('Le reçu peut être dénoncé dans un délai de six mois à compter de sa signature.', self.FAITS))

    def test_date_limite_un_samedi(self):
        self.assertIn('samedi', D.repos('Le délai de quatorze jours expire le 9 janvier 2027.', ['Livré le 26 décembre 2026.'])[0])
        self.assertIn('11 janvier 2027', D.repos('Le délai de quatorze jours expire le 9 janvier 2027.', [])[0])
        for texte in ('Le délai expire le 9 janvier 2027, un samedi ; il est reporté au 11 janvier 2027.', 'Le délai expire le 12 janvier 2027.', 'La réunion a lieu le 9 janvier 2027.'):
            self.assertEqual(D.repos(texte, []), [], texte)


class Ecran(unittest.TestCase):
    def test_fiches_et_consignes(self):
        from agent import ecran_travaux135 as E
        b = Bureau()
        page = E.html(b, 'avocat')
        self.assertEqual((page.count('class="travaux135-fiche"'), page.count('<textarea')), (12, 24))
        self.assertIn('Code de commerce : ', page)
        E.regler(b, 'avocat', {'travail': 'conclusions', 'consignes': '<b>Toujours</b> un sommaire'})
        self.assertIn('&lt;b&gt;Toujours&lt;/b&gt; un sommaire', E.html(b, 'avocat'))
        assistant = E.html(b, 'assistant')
        self.assertNotIn('<textarea', assistant)
        self.assertIn('un sommaire', assistant)
        with self.assertRaises(Exception):
            E.regler(b, 'assistant', {'travail': 'conclusions', 'consignes': 'x'})


class Trames(unittest.TestCase):
    """Les dix modèles relus par l'avocat le 2026-12-29."""

    def test_chaque_travail_a_sa_trame(self):
        self.assertEqual(set(T.TRAMES), {f['id'] for f in T.TRAVAUX + T.SOCLE})
        for ident, d in T.TRAMES.items():
            self.assertTrue(d['proposition'] and d['variantes'], ident)
            for v in d['variantes']:
                self.assertTrue(200 < len(v['texte']) < 6000, (ident, v['nom']))
                self.assertNotRegex(v['texte'], r'(?m)^#\d|Ces modèles sont nouveaux|Utilisation')

    def test_la_variante_suit_la_demande(self):
        def debut(q, contexte=''):
            f = T.reconnaitre(q)
            return T.trame(f, q, contexte or q.lower())[:60]
        self.assertIn('ASSIGNATION DEVANT', debut('Rédige l’assignation devant le tribunal judiciaire'))
        self.assertIn('REQUÊTE À', debut('Prépare une requête au juge aux affaires familiales'))
        self.assertIn('REQUÊTE À', debut('Prépare une requête en injonction de payer'))
        self.assertNotIn('REQUÊTE À', debut('Rédige la mise en demeure avant la requête en injonction de payer'))
        self.assertEqual(T.reconnaitre('Explique à mon client la signification du jugement par courriel')['id'], 'correspondance')
        self.assertIsNone(T.reconnaitre('Explique-moi la signification du jugement'))
        c = T.fiche('correspondance')
        self.assertTrue(T.trame(c, 'Écris une lettre officielle à mon confrère', '').startswith('OFFICIELLE'))
        self.assertIn('Mon Cher Confrère', T.trame(c, 'Réponds à l’avocat adverse', ''))
        self.assertNotIn('OFFICIELLE', T.trame(c, 'Réponds à l’avocat adverse', ''))
        self.assertIn('Madame, Monsieur', T.trame(c, 'Écris un courriel à mon client', ''))
        self.assertEqual(T.trame(c, 'Écris une lettre au bailleur', ''), '')

    def test_aucune_regle_sans_son_texte_dans_la_trame(self):
        f, q = T.fiche('assignation'), 'Rédige l’assignation'
        self.assertNotIn('Faute de comparaître', T.trame(f, q, ''))
        self.assertIn('avertissement en cas de défaut', T.trame(f, q, ''))
        self.assertIn('troisième alinéa', T.trame(f, q, '', lus=[{'reference': 'article 56 du Code de procédure civile'}]))

    def test_statuts_une_seule_forme(self):
        f = T.fiche('creation_societe')
        sas, sarl = T.trame(f, 'Rédige les statuts', 'statuts de la sas'), T.trame(f, 'Rédige les statuts', 'statuts de la sarl')
        self.assertIn('par un président', sas)
        self.assertNotIn('gérée par', sas)
        self.assertIn('gérée par', sarl)
        self.assertNotIn('Variante', sas + sarl)
        self.assertIn('Variante SARL', T.trame(f, 'Rédige les statuts', 'statuts'))

    def test_la_trame_du_cabinet_l_emporte(self):
        b = Bureau()
        q = 'Rédige le procès-verbal d’approbation des comptes'
        r = preparer(q, COMPTES, bureau=b)
        self.assertIn('PROCÈS-VERBAL DE', r['avis'])
        self.assertNotIn('Plan :', r['avis'])
        self.assertNotIn(T.TRAMES['approbation_comptes']['usage'][:60], r['avis'])      # la note d'utilisation reste à l'écran
        from agent import ecran_travaux135 as E
        E.regler(b, 'avocat', {'travail': 'approbation_comptes', 'trame': 'Ma trame à moi'})
        r = preparer(q, COMPTES, bureau=b)
        self.assertEqual(r['trame'], 'Ma trame à moi')
        self.assertNotIn('PROCÈS-VERBAL DE', r['avis'])
        self.assertIn('Ma trame à moi', E.html(b, 'avocat'))
        E.regler(b, 'avocat', {'travail': 'approbation_comptes', 'trame': ''})
        self.assertIn('PROCÈS-VERBAL DE', preparer(q, COMPTES, bureau=b)['avis'])

    def test_corrections_de_l_avocat(self):
        tout = json.dumps(T.TRAVAUX + T.SOCLE, ensure_ascii=False)
        self.assertNotIn('payée en retard', tout)
        for mot in ('même encore impayée', 'troisième alinéa de l’article 472', 'réputée non écrite', 'apports en industrie', 'sans double comptage', 'date de sécurité'):
            self.assertIn(mot, tout)
        refs = {tuple(a) for f in T.TRAVAUX + T.SOCLE for t in f['textes'] for a in t['articles']}
        self.assertLessEqual({('Code de procédure civile', '472'), ('Code civil', '1843-2'), ('Code de commerce', 'L232-11'), ('Code civil', '2228'), ('Code civil', '2229')}, refs)
        delais = T.fiche('delais')
        self.assertNotIn(('Code civil', '2228'), T.articles(delais, 'jusqu a quand faire appel du jugement'))
        self.assertIn(('Code civil', '2228'), T.articles(delais, 'quand mon action est elle prescrite'))


class Reglage(unittest.TestCase):
    """Défauts vus sur quatre dossiers fictifs joués avec les IA du poste (2026-12-29)."""

    def test_un_acte_va_a_l_ia_des_travaux(self):
        from agent.ia_travaux134 import a_risque
        self.assertTrue(a_risque('Prépare le procès-verbal d’approbation des comptes de la SARL Delorme'))
        self.assertFalse(a_risque('Écris au client pour lui proposer un rendez-vous'))

    def test_montant_calcule_explique(self):
        from agent.verifs134 import origine_montant
        self.assertEqual(origine_montant('80,00 €', ['40,00 €', '5 130 €']), '2 × 40,00 €')
        self.assertEqual(origine_montant('7 900,00 €', ['18 400,00 €', '10 000,00 €', '500,00 €']), '18\u202f400,00 € − 10\u202f000,00 € − 500,00 €')
        self.assertEqual(origine_montant('977 €', ['18 400,00 €', '500,00 €']), '')

    def test_reste_du_sur_une_facture_n_est_pas_un_ecart(self):
        from agent.comptes135 import ecarts
        compte = {'total': 521000, 'lignes': [{'sorte': 'creance', 'centimes': 332000}, {'sorte': 'creance', 'centimes': 289000}, {'sorte': 'paiement', 'centimes': 100000}]}
        self.assertEqual(ecarts('Le solde de 1 890 € de la seconde facture reste dû.', compte), [])
        self.assertEqual(len(ecarts('Le solde de 9 999 € reste dû.', compte)), 1)

    def test_texte_lu_jamais_dit_absent(self):
        lu = [{'id': 'L1', 'titre': 'Article L441-10, code de commerce', 'reference': 'Article L441-10, code de commerce', 'texte': 'Texte lu.', 'sur': True}]
        tete = 'Référence(s) à vérifier, absente(s) des sources juridiques consultées : '
        sans = 'Recherche juridique avant rédaction : aucun connecteur utilisable (aucun activé). Activez-en un.'
        self.assertEqual(F._sans_fausse_alerte([sans, tete + 'article L441-10 du code de commerce', 'Autre'], lu), ['Autre'])
        self.assertEqual(F._sans_fausse_alerte([tete + 'article L441-10 du code de commerce ; article 1231-6 du code civil'], lu), [tete + 'article 1231-6 du code civil'])
        self.assertEqual(F._sans_fausse_alerte([sans], []), [sans])      # rien de lu : l'avis reste

    def test_citation_de_plusieurs_phrases_entiere(self):
        out = [x for _, _, x in F._positions('Il écrit : « Elle s’interdit d’agir. Elle reçoit 25 %. » Fin du point.\n\nSuite.')]
        self.assertTrue(any('d’agir. Elle reçoit 25 %. »' in x for x in out), out)
        self.assertEqual([x for _, _, x in F._positions('Il écrit : « sans fin.\n\nAutre paragraphe.')][-1], 'Autre paragraphe.')

    def test_autre_alphabet_toujours_signale(self):
        self.assertTrue(C.mots_etrangers('Le contrat 合同 est signé.'))      # une expression du même nom avait remplacé celle-ci
        self.assertFalse(C.mots_etrangers('Prépare les écritures du dossier.'))

    def test_demande_sans_verbe(self):
        for q, qui, quoi in (('Lettre à Me Poncelet : on accorde l’échéancier.', True, 'correspondance'), ('Projet de lettre à Me Hautecoeur, avocate de la mère : ton apaisé.', True, 'correspondance'),
                             ('Mets en demeure la société Galetas de payer.', True, 'mise_en_demeure'), ('Courriel à mon client : le jugement est rendu.', False, 'correspondance'),
                             ('Lettre de l’adversaire du 3 mars : que veut-il ?', False, None), ('Mon client veut faire appel. Quel est le dernier jour ? Donne-moi le calcul.', False, 'delais'),
                             ('Rédige l’appel de mon client.', True, None)):
            self.assertEqual((C.pour_un_tiers(q), (T.reconnaitre(q) or {}).get('id')), (qui, quoi), q)

    def test_ecrit_fini_sans_notes_de_travail(self):
        from agent.mesures133 import genre
        for q, attendu in (('Prépare le procès-verbal d’approbation des comptes de la SARL X', 'acte'), ('Mets en demeure la société X', 'acte'), ('Lettre à Me X : on accepte', 'acte'),
                           ('Quel est le délai pour faire appel ?', 'question'), ('Résume ce contrat', 'resume')):
            self.assertEqual(genre(q), attendu, q)
        fiche = lambda i: next(f for f in T.TRAVAUX if f['id'] == i)
        self.assertIn('écrit fini', T.avis(fiche('approbation_comptes'), []))
        self.assertNotIn('écrit fini', T.avis(fiche('consultation'), []))

    def test_montant_explique_par_ses_voisins_seulement(self):
        from agent.verifs134 import origine_montant
        texte = '200 parts de 100 euros.' + ' ' * 900 + 'Capital 20 000 €, bénéfice 18 400 €, réserve 1 500 €.'
        self.assertEqual(origine_montant('100 euros', ['20 000 €', '18 400 €', '1 500 €'], texte), '')

    def test_clause_du_contrat_n_est_pas_un_texte_de_loi(self):
        from agent.citations134 import citations
        self.assertEqual(citations('L’article 9 de ce contrat prévoit douze mois. L’article 4 des statuts fixe la majorité.'), [])
        self.assertEqual(len(citations('L’article 1231-5 du code civil permet au juge de réduire la clause.')), 1)
        self.assertEqual(len(citations('L’article 9 du code de procédure civile impose la preuve.')), 1)
        lu = [{'id': 'L1', 'titre': 'x', 'reference': 'Article 43, Décret n°85-844 du 8 août 1985', 'texte': 'Lu.', 'sur': True}]
        tete = 'Référence(s) à vérifier, absente(s) des sources juridiques consultées : '
        reponse = 'L’article 9 de ce contrat vaut. L’article 43 du décret n° 85-844 dispose. L’article 12 s’applique.'
        self.assertEqual(F._sans_fausse_alerte([tete + 'article 9 de (code non précisé) ; article 43 du (code non précisé) ; article 12 (code non précisé)'], lu, reponse), [tete + 'article 12 (code non précisé)'])

    def test_texte_propre_a_une_profession_ecarte(self):
        from agent.droit135 import general
        for c in ('Code du travail', 'Loi n° 89-462 du 6 juillet 1989', 'Décret n°67-223 du 17 mars 1967', 'Code de procédure civile'):
            self.assertTrue(general(c), c)
        self.assertFalse(general('Décret n°85-844 du 8 août 1985'))

    def test_accord_ou_refus_du_client_se_dit(self):
        note = {'id': 'P1', 'titre': 'Note du client', 'texte': 'Il accepte de payer la moitié du piano, à condition que cela ne vaille pas pour les autres activités. Il a été hospitalisé en mai ; ne le dites pas.'}
        dit = 'Mon client paiera la moitié du piano, sans que cela vaille pour les autres activités.'
        self.assertEqual(F.retirer_confidences(dit, [note], 'Rédige la lettre à Mme Orme')[1], [])
        self.assertEqual(len(F.retirer_confidences(dit + ' Il a été hospitalisé en mai.', [note], 'Rédige la lettre à Mme Orme')[1]), 1)
        limite = {'id': 'P1', 'titre': 'Note du client', 'texte': 'Elle accepterait un étalement sur dix mensualités en dernier recours.'}
        self.assertTrue(F.retirer_confidences('Ma cliente accepterait un étalement sur dix mensualités.', [limite], 'Rédige la lettre à Mme Orme')[1])

    LOGEMENT = [{'id': 'P1', 'titre': 'Lettre du bailleur', 'texte': 'À M. Vidal, locataire de l’appartement (résidence principale, bail du 1er février 2020). Régularisation des charges.'}]

    def test_regime_tire_des_pieces(self):
        q = 'Le bailleur de mon client peut-il lui réclamer cinq ans de charges d’un coup ?'
        self.assertIn('habitation', T.regime(q, self.LOGEMENT))
        self.assertEqual(T.regime(q, [{'titre': 'Bail commercial', 'texte': 'Local commercial.'}]), 'bail commercial')
        self.assertEqual(T.regime(q, self.LOGEMENT + [{'titre': 'Bail commercial', 'texte': ''}]), '')      # pièces qui se contredisent : rien
        self.assertEqual(T.regime('Bonjour', self.LOGEMENT), '')
        self.assertEqual([x for x in T.d_office(q, self.LOGEMENT) if x[0] == 'Loi 89-462'], [('Loi 89-462', '23'), ('Loi 89-462', '7-1')])
        self.assertTrue(T._hors_regime({'reference': 'Article L145-40-2, Code de commerce'}, T.regime(q, self.LOGEMENT)))
        self.assertFalse(T._hors_regime({'reference': 'Article 2224, Code civil'}, T.regime(q, self.LOGEMENT)))
        self.assertIn('habitation', T.avec_regime(q, [{'kind': 'document', 'title': 'Lettre', 'excerpt': self.LOGEMENT[0]['texte']}]))
        self.assertEqual(T.avec_regime('Bonjour', [{'kind': 'document', 'title': 'Contrat de travail', 'excerpt': 'salarié'}]), 'Bonjour')

    def test_meme_article_une_seule_fois(self):
        ref = lambda *r: [{'reference': x, 'titre': x} for x in r]
        self.assertEqual(len(T.reunir(ref('Article 7-1 du Loi 89-462', 'Article 23 du Loi 89-462'), ref('Article 7-1, Loi n° 89-462 du 6 juillet 1989', 'Article 24, Loi n° 89-462 du 6 juillet 1989'))), 3)
        self.assertEqual(len(T.reunir(ref('Article L1121-1 du Code du travail'), ref('Article L1121-1, Code du travail', 'Article L1121-2, Code du travail'))), 2)

    def test_gras_orphelin(self):
        self.assertEqual(F._ranger('1. Question posée**\n\n**Réponse** : oui.'), '1. Question posée\n\n**Réponse** : oui.')

    def test_destinataire_sans_sujet(self):
        for q in ('Réponds à l’avocat adverse', 'Réponds à l’avocat du salarié', 'Écris à mon confrère'):
            self.assertTrue(C.pour_un_tiers(q), q)
        for q in ('Réponds à l’avocat', 'Réponds à l’avocat du cabinet', 'Écris à mon client', 'Réponds à mes questions'):
            self.assertFalse(C.pour_un_tiers(q), q)

    PIECES = [{'id': 'P1', 'titre': 'Lettre de Me Sorel', 'texte': 'Je vous propose un entretien la semaine du 11 janvier 2027.'},
              {'id': 'P2', 'titre': 'Suivi, 17 décembre', 'texte': 'Passage de Mme Aubrac au cabinet. Elle a emporté un fichier de clients. Elle est d’accord pour un entretien le 13 janvier.'}]

    def test_reponse_a_un_rendez_vous_reste_la_confidence_part(self):
        texte, partis = F.retirer_confidences('Mme Aubrac accepte un entretien le 13 janvier 2027. Elle a emporté un fichier de clients et le regrette.', self.PIECES, 'Réponds à l’avocat adverse')
        self.assertEqual(texte, 'Mme Aubrac accepte un entretien le 13 janvier 2027.')
        self.assertEqual(len(partis), 1)

    def test_pieces_reservees_dites_avant_d_ecrire(self):
        from agent.travail133 import reserve
        self.assertIn('P2', reserve('Réponds à l’avocat adverse', self.PIECES))
        self.assertEqual(reserve('Résume le dossier', self.PIECES), '')
        self.assertEqual(reserve('Réponds à l’avocat adverse', self.PIECES[:1]), '')

    def test_mode_rapide_cherche_aussi_les_textes(self):
        trouve = {'id': 'L1', 'titre': 'Article 7-1, loi 89-462', 'reference': 'Article 7-1, loi 89-462', 'texte': 'Trois ans.', 'sur': True}
        with mock.patch.object(F, 'textes_utiles', return_value=[trouve]):
            self.assertEqual([d['titre'] for d in T.cherches(Bureau(), 'Fais une consultation', [], 5000, None)], [trouve['titre']])
        with mock.patch.object(F, 'textes_utiles', side_effect=OSError('panne')):
            self.assertEqual(T.cherches(Bureau(), 'Fais une consultation', [trouve], 5000, None), [trouve])


if __name__ == '__main__':
    unittest.main()

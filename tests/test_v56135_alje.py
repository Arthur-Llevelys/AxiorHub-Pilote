"""5.6.135 — ALJE : les réflexes juridiques sont imposés par le programme, l'IA ne fait que proposer."""
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import alje135 as J, travail133 as T

BIENNALE = {'id': 'T-01', 'domaine': 'Recouvrement', 'titre': 'Deux ans contre un consommateur', 'niveau': 'critique', 'travaux': [], 'si': [r'consommat\w*|particulier\w*|residence', r'facture\w*'],
            'conditions': ['le créancier est un professionnel', 'le débiteur est un consommateur'], 'exceptions': ['le débiteur agit pour son activité'], 'regle': 'L’action se prescrit par deux ans',
            'articles': [['Code de la consommation', 'L218-2']], 'conduite': 'calculer le dernier jour et agir avant', 'doute': 'demander la qualité du débiteur', 'contredit': r'laisse\w* (?:un|deux|trois) mois', 'bloque': True}
MAJEUR = {**BIENNALE, 'id': 'T-02', 'titre': 'Pas de pénalités commerciales', 'niveau': 'majeur', 'bloque': False, 'contredit': None, 'articles': [['Code de commerce', 'L441-10']]}
DROIT = [{'id': 'D1', 'titre': 'Code de la consommation, article L218-2', 'reference': 'article L218-2 du Code de la consommation', 'texte': 'L’action des professionnels se prescrit par deux ans.', 'url': '', 'sur': True},
         {'id': 'D2', 'titre': 'Code de commerce, article L441-10', 'reference': 'article L441-10 du Code de commerce', 'texte': 'Entre professionnels.', 'url': '', 'sur': True}]
PIECES = [{'id': 'P1', 'titre': 'Facture', 'source': 's', 'texte': 'Facture de pose d’une véranda dans la résidence principale de M. Untel, reçue le 12 janvier 2025, 4 000 euros.'}]
DEMANDE = 'Rédige une mise en demeure à M. Untel et laisse un mois pour payer la facture.'


def point(etat='reuni', extrait='résidence principale de M. Untel', contraire='', numero=1, confirmer=''):
    return {'numero': numero, 'etat': etat, 'extrait': extrait, 'application': 'La facture du 12 janvier 2025 se prescrit le 12 janvier 2027.', 'demande_contraire': contraire, 'a_confirmer': confirmer}


def qualifies(*reponses, reflexes=(BIENNALE,), droit=DROIT, autres=()):
    corpus = ' %s ' % T._simple(DEMANDE + PIECES[0]['texte'])
    return J.qualifier({'reflexes': list(reponses), 'autres': list(autres)}, list(reflexes), droit, lambda x: T._fondee(x, corpus), DEMANDE)


class Declenchement(unittest.TestCase):
    def test_conditions_et_ordre(self):
        self.assertEqual([r['id'] for r in J.declenches(DEMANDE, PIECES, 'mise_en_demeure', [MAJEUR, BIENNALE])], ['T-01', 'T-02'])
        self.assertEqual(J.declenches('Rédige un bail', [{'titre': '', 'texte': 'boutique'}], '', [BIENNALE]), [])
        self.assertEqual(J.declenches(DEMANDE, PIECES, 'protocole', [{**BIENNALE, 'travaux': ['assignation']}]), [])
        self.assertEqual(J.declenches(DEMANDE, PIECES, '', [{**BIENNALE, 'sauf': 'veranda'}]), [])

    def test_tri(self):
        liste = [{**BIENNALE, 'id': str(i), 'contredit': 'laisse un mois' if i == 9 else None} for i in range(20)]
        self.assertEqual([r['id'] for r in J.trier({'numeros': [3, 1, 3, 99, 0, True]}, liste, DEMANDE)], ['9', '2', '0'])      # celui que la demande heurte reste
        self.assertEqual(len(J.trier({}, liste, DEMANDE)), J.MAX)
        vus = []
        r = T.trier_reflexes(lambda s, u, f: vus.append(u) or json.dumps({'numeros': [2]}), DEMANDE, PIECES, liste)
        self.assertEqual(([x['id'] for x in r], 'TRI AVANT RÉDACTION' in vus[0]), (['9', '1'], True))

    def test_plafond(self):
        self.assertEqual(len(J.declenches(DEMANDE, PIECES, '', [{**BIENNALE, 'id': str(i)} for i in range(40)])), J.MAX)


class Qualification(unittest.TestCase):
    def test_un_extrait_invente_ne_prouve_rien(self):
        self.assertEqual(qualifies(point())[0]['etat'], 'reuni')
        faux = qualifies(point(extrait='le débiteur est un consommateur averti et reconnu'))[0]
        self.assertEqual((faux['etat'], faux['extrait']), ('incertain', ''))

    def test_sans_article_lu_rien_n_est_etabli(self):
        self.assertEqual(qualifies(point(), droit=DROIT[1:])[0]['etat'], 'incertain')
        self.assertFalse(J.lus({'articles': [['Code de commerce', 'L441-1']]}, DROIT))

    def test_un_oubli_de_l_ia_n_ecarte_pas(self):
        self.assertEqual([p['etat'] for p in qualifies(point(), reflexes=(BIENNALE, MAJEUR))], ['reuni', 'incertain'])
        self.assertEqual(qualifies(point('ecarte')), [])

    def test_ecarter_une_regle_grave_demande_une_raison(self):
        corpus = ' %s ' % T._simple(DEMANDE + PIECES[0]['texte'])
        lire = lambda *e: J.qualifier({'ecartes': list(e), 'reflexes': [], 'autres': []}, [BIENNALE, MAJEUR], DROIT, lambda x: T._fondee(x, corpus), DEMANDE)      # noqa: E731
        self.assertEqual(['incertain', 'incertain'], [p['etat'] for p in lire(1, {'numero': 2, 'manque': ' '})])      # sans raison, la règle reste
        dits = lire({'numero': 1, 'manque': 'Le débiteur est une société.'}, {'numero': 2, 'manque': 'pas de facture'})
        self.assertEqual([('T-01', 'ecarte')], [(p['id'], p['etat']) for p in dits])      # seule la règle grave écartée est dite
        self.assertEqual(([], ''), (J.alertes(dits), J.pour_rediger(dits)))
        self.assertIn('Deux ans contre un consommateur (Le débiteur est une société)', J.ecartees(dits)[0])
        self.assertEqual([], J.ecartees([]))

    def test_regle_grave_dite_par_la_demande_survit_au_tri(self):
        q = 'Relance ce consommateur pour sa facture.'
        self.assertEqual(['T-01'], [r['id'] for r in J.trier({'numeros': [1]}, [{**MAJEUR, 'id': 'T-01', 'niveau': 'critique'}], q)])
        self.assertEqual(['g', 'm'], [r['id'] for r in J.trier({'numeros': [1]}, [{**MAJEUR, 'id': 'm'}, {**BIENNALE, 'id': 'g', 'contredit': None}], q)])

    def test_la_conduite_imaginee_par_l_ia_ne_va_pas_au_redacteur(self):
        p = qualifies(autres=[{'probleme': 'Deux prix se contredisent', 'extrait': 'reçue le 12 janvier 2025', 'a_faire': 'Décaler le départ à six mois après l’envoi'}])
        self.assertNotIn('Décaler', J.pour_rediger(p))
        self.assertIn('Décaler', J.lignes(J.alertes(p))[-1])

    def test_autre_probleme_seulement_s_il_est_dans_une_piece(self):
        bon, mauvais = {'probleme': 'x', 'extrait': 'reçue le 12 janvier 2025', 'a_faire': 'y'}, {'probleme': 'x', 'extrait': 'une phrase jamais écrite nulle part', 'a_faire': 'y'}
        self.assertEqual(len(qualifies(point('ecarte'), autres=(bon, mauvais))), 1)


    def test_demande_heurtee_seulement_avec_ses_propres_mots(self):
        self.assertTrue(qualifies(point(contraire='« laisse un mois »'))[0]['demande_contraire'])
        for faux in ('assigner devant le tribunal', 'mois', '', True, None):
            self.assertFalse(qualifies(point(contraire=faux))[0]['demande_contraire'], faux)

    def test_remarque_libre_sans_regle_inventee_ni_redite(self):
        autre = lambda **k: {'probleme': 'Deux montants différents pour la même facture', 'extrait': 'reçue le 12 janvier 2025, 4 000 euros', 'a_faire': 'Demander la bonne facture', **k}
        self.assertEqual(qualifies(point('ecarte'), autres=(autre(),))[0]['a_faire'], 'Demander la bonne facture')
        self.assertEqual(qualifies(point('ecarte'), autres=(autre(probleme='L’action se prescrit par deux ans et ne peut pas être interrompue'),)), [])
        self.assertEqual(qualifies(point('ecarte'), autres=(autre(a_faire='Agir vite : l’action se prescrit par deux ans'),))[0]['a_faire'], '')
        self.assertEqual(len(qualifies(point(), autres=(autre(extrait='résidence principale de M. Untel'),))), 1)      # le même passage a déjà son point

    def test_texte_modifie_depuis_la_relecture(self):
        lu = [{**DROIT[0], 'url': 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000000000002/2027-01-01'}]
        self.assertEqual(qualifies(point(), reflexes=({**BIENNALE, 'version': 'LEGIARTI000000000002'},), droit=lu)[0]['etat'], 'reuni')
        self.assertEqual(qualifies(point(), reflexes=({**BIENNALE, 'version': ['LEGIARTI000000000001', 'LEGIARTI000000000002']},), droit=lu)[0]['etat'], 'reuni')      # deux versions relues
        p = qualifies(point(), reflexes=({**BIENNALE, 'version': 'LEGIARTI000000000001'},), droit=lu)
        self.assertEqual((p[0]['etat'], J.alertes(p)[0]['probleme'], J.alertes(p)[0]['bloque']), ('incertain', J.CHANGE, False))

    def test_ce_qui_reste_a_prouver_est_dit(self):
        p = qualifies(point(contraire='laisse un mois', confirmer='la date de réception des travaux'), reflexes=({**BIENNALE, 'verifier': ['Le point de départ est prouvé']},))
        self.assertIn('à ne pas affirmer : la date de réception', J.pour_rediger(p))
        self.assertIn('À confirmer : la date de réception des travaux', '\n'.join(J.lignes(J.alertes(p))))
        self.assertIn('À établir par une pièce : Le point de départ est prouvé', J.invite('', [{**BIENNALE, 'verifier': ['Le point de départ est prouvé']}]))

    def test_sans_validation_d_un_avocat_aucun_reflexe(self):
        livres = [BIENNALE, {**MAJEUR, 'valide': {'par': 'Me Exemple', 'date': '2026-12-31'}}]
        with patch.object(J, 'REFLEXES', livres), patch.dict('os.environ', {J.ESSAI: ''}):
            self.assertEqual([r['id'] for r in J.declenches(DEMANDE, PIECES)], ['T-02'])
        with patch.object(J, 'REFLEXES', livres), patch.dict('os.environ', {J.ESSAI: '1'}):
            self.assertEqual([r['id'] for r in J.declenches(DEMANDE, PIECES)], ['T-01', 'T-02'])

    def test_rgpd_lu_sans_internet(self):
        from agent import travaux135
        d = travaux135.lire(None, [('RGPD', '33')], DEMANDE, PIECES, 20000)
        self.assertIn('72 heures', d[0]['texte'])
        self.assertTrue(J.lus({'articles': [['RGPD', '33']]}, d))
        self.assertFalse(J.lus({'articles': [['RGPD', '3']]}, d))


class Alertes(unittest.TestCase):
    def test_demande_dangereuse_suspendue_puis_maintenue(self):
        p = qualifies(point(contraire='laisse un mois'))
        p[0]['applique'] = True
        a = J.alertes(p, DEMANDE)
        self.assertEqual((a[0]['niveau'], a[0]['bloque']), ('critique', True))
        texte = '\n'.join(J.lignes(a))
        for attendu in ('Document Word suspendu', 'CRITIQUE', 'Article L218-2 du Code de la consommation', '12 janvier 2027', 'le projet suit la règle'):
            self.assertIn(attendu, texte)
        self.assertTrue(J.alertes(p, 'Je maintiens : ' + DEMANDE)[0]['bloque'])      # 5.6.135 : l'écrire dans la demande ne lève rien
        jeton = J.MAINTENUES.set(frozenset({'T-01'}))      # la décision motivée de l'avocat, elle, lève la suspension ; l'alerte reste
        try:
            a = J.alertes(p, DEMANDE)
            self.assertEqual((len(a), a[0]['bloque'], a[0]['maintenu']), (1, False, True))
            self.assertIn('MAINTIEN MALGRÉ ALERTE', J.lignes(a)[0])
            self.assertIn('suis la demande', J.pour_rediger(p, DEMANDE))
            self.assertEqual(J.a_controler(p), [])      # le contrôle d'après ne remet pas la règle écartée dans le projet
        finally:
            J.MAINTENUES.reset(jeton)
        self.assertFalse(J.alertes(p, 'Je confirme. ' + DEMANDE)[0]['bloque'])
        self.assertNotIn('suis la demande', J.pour_rediger(p, 'Je maintiens : ' + DEMANDE))
        p[0]['applique'] = False      # « je confirme » accepte un projet conforme ; un projet qui ne l'est pas reste suspendu
        self.assertTrue(J.alertes(p, 'Je confirme. ' + DEMANDE)[0]['bloque'])
        self.assertIn('pas à la demande', J.pour_rediger(p, 'Je confirme. ' + DEMANDE))

    def test_regle_appliquee_pas_d_alerte(self):
        p = qualifies(point())
        p[0]['applique'] = True
        self.assertEqual(J.alertes(p), [])
        p[0]['applique'] = False
        self.assertTrue(J.alertes(p)[0]['bloque'])
        p[0]['applique'] = None
        self.assertEqual([(x['niveau'], x['bloque']) for x in J.alertes(p)], [('a_verifier', False)])

    def test_regle_etablie_fait_taire_l_alerte_generale(self):
        p = qualifies(point(), reflexes=({**BIENNALE, 'regle': 'Les pénalités ne sont dues qu’entre professionnels'},))
        self.assertTrue(J.tranche(p, 'penalit'))
        p[0]['applique'] = False
        self.assertFalse(J.tranche(p, 'penalit'))

    def test_un_doute_ne_bloque_jamais_et_un_doute_majeur_se_tait(self):
        p = qualifies(point('incertain'), point('incertain', numero=2), reflexes=(BIENNALE, MAJEUR))
        self.assertEqual([(x['niveau'], x['bloque']) for x in J.alertes(p)], [('a_verifier', False)])


class Redaction(unittest.TestCase):
    PROJET = 'Monsieur,\n\nVous restez devoir la somme de 4 000 euros au titre de la facture reçue le 12 janvier 2025.\n\nVous disposez d’un mois pour payer cette somme.\n\nVeuillez agréer nos salutations.'
    CORRIGE = 'Vous disposez de huit jours pour payer cette somme.'

    def ecrire(self, etats, reflexes=(BIENNALE,)):
        vus, etats = [], list(etats)

        def ia(systeme, utilisateur, schema):
            vus.append(utilisateur)
            if schema is J.SCHEMA:
                return json.dumps({'reflexes': [point()], 'autres': []})
            if schema is J.SCHEMA_CONTROLE:
                etat = etats.pop(0)
                return json.dumps({'points': [{'numero': 1, 'etat': etat, 'passage': 'Vous disposez d’un mois pour payer cette somme' if etat == 'contraire' else '', 'correction': self.CORRIGE if etat == 'contraire' else ''}]})
            if schema is T.SCHEMA_REPRISE:
                return json.dumps({'retouches': [{'action': 'remplacer', 'passage': 'Vous disposez d’un mois pour payer cette somme.', 'texte': self.CORRIGE}]})
            return self.PROJET if schema is None else '{}'
        r = T.rediger(ia, DEMANDE, PIECES + [{k: d[k] for k in ('id', 'titre', 'texte')} for d in DROIT], methode='direct', genre='acte', controle_ia=False, textes=list(DROIT),
                      fiche={'reflexes': list(reflexes), 'droit': DROIT, 'avis': '', 'points': [], 'calculs': []})
        return r, vus

    def test_verifie_avant_corrige_apres(self):
        r, vus = self.ecrire(['contraire', 'appliquee'])
        self.assertIn('TRAVAIL AVANT RÉDACTION', vus[0])
        self.assertIn('POINTS VÉRIFIÉS AVANT RÉDACTION', vus[1])
        self.assertIn(self.CORRIGE, r['texte'])
        self.assertTrue(r['alje'][0]['applique'])
        self.assertEqual(J.alertes(r['alje']), [])

    def test_faute_qui_reste_dite_et_suspendue(self):
        r, _ = self.ecrire(['absente', 'absente'])
        self.assertTrue(J.alertes(r['alje'])[0]['bloque'])

    def test_sans_fiche_les_questions_generales_se_posent_quand_meme(self):
        r, vus = self.ecrire([], reflexes=())
        self.assertEqual((r['alje'], len([v for v in vus if 'TRAVAIL AVANT' in v])), ([], 1))
        self.assertIn('(aucun point préparé)', vus[0])

    def test_hors_travail_juridique_ou_sans_piece_aucun_appel_de_plus(self):
        def ia(*a):
            raise AssertionError('aucun appel attendu')
        self.assertEqual(T._reflexes_avant(ia, DEMANDE, PIECES, {'reflexes': None, 'droit': []}), [])
        self.assertEqual(T._reflexes_avant(ia, DEMANDE, PIECES, None), [])
        self.assertEqual(T._reflexes_avant(ia, DEMANDE, [{'id': DROIT[0]['id'], 'titre': 'x', 'texte': 'y'}], {'reflexes': [], 'droit': DROIT}), [])


class Bibliotheque(unittest.TestCase):
    """Le référentiel livré : complet, sans doublon, et chaque réflexe se déclenche là où il doit, pas ailleurs."""

    def test_forme(self):
        self.assertGreater(len(J.REFLEXES), 100)
        self.assertEqual(len({r['id'] for r in J.REFLEXES}), len(J.REFLEXES))
        for r in J.REFLEXES:
            with self.subTest(r['id']):
                self.assertTrue(all(r.get(k) for k in ('titre', 'domaine', 'si', 'conditions', 'regle', 'articles', 'conduite', 'doute')))
                self.assertIn(r['niveau'], J.NIVEAUX)
                self.assertTrue(r['niveau'] == 'critique' or not r.get('bloque'))
                self.assertTrue(all(len(a) == 2 and all(a) for a in r['articles']))
                for x in [*r['si'], r.get('demande') or '', r.get('sauf') or '', r.get('contredit') or '']:
                    re.compile(x)

    def test_declenchement(self):
        essais = json.loads((Path(__file__).parent / 'reflexes135_essais.json').read_text(encoding='utf-8'))
        self.assertEqual(set(essais), {r['id'] for r in J.REFLEXES})
        for r in J.REFLEXES:
            travail = (r.get('travaux') or [''])[0]
            for attendu, cas in ((True, essais[r['id']]['oui']), (False, essais[r['id']]['non'])):
                for demande, piece in cas:
                    with self.subTest(r['id'], demande=demande[:60]):
                        self.assertEqual(bool(J.declenches(demande, [{'titre': '', 'texte': piece}], travail, [r])), attendu)


class Validation(unittest.TestCase):
    """5.6.135 : seules les fiches validées par un avocat agissent ; chacune porte son nom, la date et le périmètre écrit de sa main."""
    VALIDEES = {'BAI-17', 'SOC-19', 'FAM-05', 'NUM-04', 'PRO-17', 'BAI-11', 'TRA-10', 'REC-11', 'TRA-04', 'CON-12',
                'COL-13', 'CON-11', 'BAI-03', 'FAM-01', 'TRX-04', 'PRO-26', 'PRO-12', 'PRO-01', 'PRO-04', 'SOC-07', 'CES-05', 'REC-07',
                'COL-01', 'COL-02', 'COL-03', 'COL-05', 'COL-06', 'COL-11', 'COL-12', 'COL-14', 'COL-19', 'CON-13', 'NUM-07', 'PRO-13', 'REC-02',
                'FAM-12', 'FAM-16', 'PRP-09', 'TRX-02',
                'CON-16', 'NUM-18', 'NUM-19', 'TRA-05', 'SOC-09', 'NUM-06', 'BAI-19', 'CSO-02',
                'PRO-05', 'BAI-16', 'TRA-20', 'BAI-20', 'PRO-10', 'REC-01', 'COL-04', 'CON-10', 'CON-14', 'BAI-18',
                'BAI-06', 'TRA-11', 'CES-03', 'PRO-15', 'PRO-14', 'REC-04', 'NUM-01', 'NUM-02', 'TRA-09',
                'TRA-21', 'REC-16', 'FAM-17', 'FAM-18', 'PRO-09', 'PRO-11', 'TRA-13', 'CSO-11', 'CSO-14', 'CSO-07'}

    def test_seules_les_fiches_validees_agissent(self):
        with patch.dict('os.environ', {J.ESSAI: ''}):
            self.assertEqual({r['id'] for r in J.actifs()}, self.VALIDEES)
        for r in J.REFLEXES:
            v = r.get('valide')
            self.assertTrue(v is None or (v.get('par') and v.get('date') and v.get('perimetre')), r['id'])

    def test_elles_se_declenchent_sans_mode_d_essai(self):
        essais = json.loads((Path(__file__).parent / 'reflexes135_essais.json').read_text(encoding='utf-8'))
        with patch.dict('os.environ', {J.ESSAI: ''}):
            travaux = {r['id']: (r.get('travaux') or [''])[0] for r in J.REFLEXES}
            for ident in sorted(self.VALIDEES):
                for attendu, cas in ((True, essais[ident]['oui']), (False, essais[ident]['non'])):
                    for demande, piece in cas:
                        vus = {r['id'] for r in J.declenches(demande, [{'titre': '', 'texte': piece}], travaux.get(ident, ''))}
                        self.assertEqual(ident in vus, attendu, (ident, demande))
                        self.assertLessEqual(vus, self.VALIDEES)


class ChiffreDemande(unittest.TestCase):
    def test_le_chiffre_demande_dont_parle_la_regle_est_dit_a_l_avocat(self):
        r = next(x for x in J.REFLEXES if x['id'] == 'CON-11')
        p = {'id': 'CON-11', 'reflexe': r, 'etat': 'incertain', 'extrait': 'paiement à 90 jours', 'application': 'Les 90 jours prévus dépassent le plafond de soixante jours.', 'demande_contraire': False, 'a_confirmer': '', 'applique': None}
        a, = J.alertes([p], 'Rédige les conditions de paiement : elle veut accorder 90 jours.')
        self.assertEqual((a['a_qualifier'], a['bloque']), (True, False))
        self.assertEqual(J.alertes([p], 'Rédige les conditions de paiement.'), [])      # un doute sans rapport avec la demande ne dérange pas
        self.assertEqual(J._chiffres('19 500 euros, 3 % et 90 jours'), {'19500 euro', '3 %', '90 jour'})


class Suspendre(unittest.TestCase):
    """Filiation et accord des parents (avis du 1er janvier 2027) : ce qui n'est pas établi retient le document, pas le brouillon."""
    def point(self, ident, **plus):
        r = next(x for x in J.REFLEXES if x['id'] == ident)
        return {'id': ident, 'reflexe': r, 'etat': 'reuni', 'extrait': 'x', 'application': 'La filiation est contestée.', 'demande_contraire': False, 'a_confirmer': '', 'applique': True, **plus}

    def test_un_point_non_etabli_suspend(self):
        for ident in ('FAM-17', 'FAM-18'):
            self.assertEqual(J.alertes([self.point(ident)]), [])      # tout est établi et le projet suit la règle
            for plus in ({'etat': 'incertain', 'applique': None}, {'a_confirmer': 'la date de naissance de l’enfant'}):
                a, = J.alertes([self.point(ident, **plus)])
                self.assertEqual((a['id'], a['bloque'], a['a_qualifier'], a['maintenu']), (ident, True, True, False))
                self.assertIn('À QUALIFIER', J.lignes([a])[1])
                self.assertIn(J.SUSPENDU, J.lignes([a]))
        self.assertTrue(J.alertes([self.point('FAM-17', applique=False)])[0]['bloque'])      # la règle contredite suspend toujours

    def test_les_autres_fiches_ne_suspendent_pas_un_doute(self):
        a, = J.alertes([self.point('PRO-09', etat='incertain', applique=None)] if next(x for x in J.REFLEXES if x['id'] == 'PRO-09')['niveau'] == 'critique' else [self.point('PRO-04', etat='incertain', applique=None)])
        self.assertFalse(a['bloque'])

    def test_seul_l_avocat_leve_la_suspension(self):
        p = [self.point('FAM-17', a_confirmer='la fin de la possession d’état')]
        self.assertTrue(J.alertes(p, 'Je maintiens et je confirme.')[0]['bloque'])
        jeton = J.MAINTENUES.set(frozenset({'FAM-17'}))
        try:
            a, = J.alertes(p)
            self.assertEqual((a['bloque'], a['maintenu']), (False, True))
        finally:
            J.MAINTENUES.reset(jeton)

    def test_reserves_de_la_filiation(self):
        def un(piece, application):
            p = J.reserver([self.point('FAM-17', application=application)], piece)
            return p, p[0]['etat'], J.alertes(p)
        p, etat, a = un('Enfant né le 4 mai 2017, possession d’état de sept ans.', 'Le délai de cinq ans est suspendu pendant la minorité.')
        self.assertEqual((etat, any(x['bloque'] for x in a)), ('incertain', True))
        self.assertIn('jamais le juge aux affaires familiales', J.pour_rediger(p))
        self.assertIn('aucune date limite', J.pour_rediger(p))
        self.assertEqual(un('Enfant né le 4 mai 2017, pas de possession d’état.', 'Le délai de dix ans est suspendu pendant la minorité.')[1], 'reuni')
        p, etat, a = un('La mère est de nationalité italienne.', 'La paternité est contestée.')
        self.assertEqual((etat, any(x['bloque'] for x in a)), ('incertain', True))
        p, etat, a = un('Un test ADN exclut la paternité.', 'La paternité est contestée.')
        self.assertEqual((etat, any(x['bloque'] for x in a)), ('reuni', False))
        self.assertIn('Expertise', a[0]['probleme'])
        self.assertEqual(un('Le père est de nationalité française.', 'La paternité est contestée.')[1:], ('reuni', []))


class Reserves(unittest.TestCase):
    """Réserves de l'avocat sur CON-11 (31 décembre 2026) : rappelées par le programme, quoi que réponde l'IA."""
    def points(self, piece, application):
        r = next(x for x in J.REFLEXES if x['id'] == 'CON-11')
        return J.reserver([{'id': 'CON-11', 'reflexe': r, 'etat': 'reuni', 'extrait': 'soixante jours', 'application': application, 'demande_contraire': True, 'a_confirmer': '', 'applique': False}], piece)

    def test_legumes_frais_factures_par_decade_aucun_plafond_d_office(self):
        p = self.points('Légumes frais, facture périodique par décade, paiement à soixante jours.', 'La clause dépasse le plafond de quarante-cinq jours.')
        a, = J.alertes(p)
        self.assertTrue(a['a_qualifier'])
        self.assertIn('L. 441-11', a['probleme'])
        self.assertNotIn('dépasse le plafond', str(J.lignes([a])))
        self.assertIn('aucun délai', J.pour_rediger(p))
        self.assertNotIn('Règle :', J.pour_rediger(p))

    def test_facture_mensuelle_quand_le_raisonnement_en_depend(self):
        p = self.points('Une seule facture récapitulative à la fin de chaque mois.', 'Soixante jours dépassent les quarante-cinq jours de la facture périodique.')
        self.assertEqual(p[0]['etat'], 'incertain')
        self.assertIn('arrêté', J.alertes(p)[0]['probleme'])

    def test_les_autres_branches_continuent_de_conclure(self):
        p = self.points('Une facture mensuelle. Paiement à 90 jours.', 'Quatre-vingt-dix jours dépassent le plafond de soixante jours.')
        self.assertEqual(p[0]['etat'], 'reuni')
        self.assertEqual([x['niveau'] for x in J.alertes(p)], ['majeur', 'a_verifier'])
        p = self.points('Palettes livrées, paiement à 90 jours.', 'Quatre-vingt-dix jours dépassent le plafond.')
        self.assertNotIn('reserves', p[0])

    def test_reserves_des_dix_fiches_du_31_decembre(self):
        def un(ident, piece, application):
            r = next(x for x in J.REFLEXES if x['id'] == ident)
            p = J.reserver([{'id': ident, 'reflexe': r, 'etat': 'reuni', 'extrait': 'x', 'application': application, 'demande_contraire': True, 'a_confirmer': '', 'applique': False}], piece)
            return p[0]['etat'], ' '.join(a['probleme'] for a in J.alertes(p) if a.get('reserve'))
        for ident, piece, application, etat, mots in (
                ('BAI-17', 'Bail signé le 3 mai 2019, reconduit tacitement le 3 mai 2025.', 'La clause joue six semaines après le commandement.', 'incertain', 'six semaines et deux mois'),
                ('BAI-17', 'Bail signé le 3 mai 2024.', 'La clause joue six semaines après le commandement.', 'reuni', ''),
                ('FAM-05', 'Le projet a été modifié après sa réception par Monsieur.', 'Les quinze jours courent de la réception.', 'incertain', 'quinze jours'),
                ('FAM-05', 'Projet reçu le 3 décembre 2026.', 'Les quinze jours courent de la réception.', 'reuni', ''),
                ('PRO-17', 'Procédure orale : l’incompétence sera soulevée à l’audience.', 'En procédure orale, l’exception est encore recevable.', 'incertain', '446-2'),
                ('TRA-10', 'La convention collective prévoit une indemnité supérieure.', 'L’indemnité conventionnelle devient le minimum.', 'incertain', 'interprofessionnel'),
                ('TRA-10', 'La convention collective est affichée.', 'La demande est partie avant la fin des quinze jours de rétractation.', 'reuni', 'interprofessionnel'),
                ('SOC-19', 'Les statuts donnent le vote à l’usufruitier pour toutes les décisions.', 'L’usufruitier vote l’affectation des bénéfices.', 'reuni', 'Clause sur le vote'),
                ('CON-12', 'Douze ans de relation, trois mois de préavis.', 'Trois mois de préavis pour douze ans de relation.', 'reuni', 'aucune équivalence'),
                ('CON-12', 'Il invoque des manquements répétés et refuse tout préavis.', 'Les manquements dispensent de préavis.', 'incertain', 'gravité')):
            e, dit = un(ident, piece, application)
            self.assertEqual(e, etat, (ident, piece))
            self.assertEqual(bool(dit), bool(mots), (ident, piece))
            self.assertIn(mots, dit)


class Arbitrage(unittest.TestCase):
    def test_deux_juridictions_differentes_l_avocat_choisit(self):
        def p(ident, etat='reuni'):
            return {'id': ident, 'etat': etat, 'reflexe': {**BIENNALE, 'id': ident, 'titre': 'Règle ' + ident}, 'extrait': 'x', 'application': 'y', 'demande_contraire': False, 'applique': True}
        self.assertEqual(J.arbitrage([p('PRO-01'), p('PRO-05')]), [])      # deux chemins vers le même tribunal
        self.assertEqual(J.arbitrage([p('PRO-01'), p('PRO-04', 'incertain')]), [])
        a = J.arbitrage([p('PRO-01'), p('PRO-04')])
        self.assertIn('Règle PRO-01 ; Règle PRO-04', J.lignes(a)[0])
        self.assertFalse(a[0]['bloque'])

    def test_un_fait_manquant_est_a_qualifier(self):
        ligne = J.lignes(J.alertes(qualifies(point('incertain'))))[0]
        self.assertTrue(ligne.startswith('À QUALIFIER'), ligne)


if __name__ == '__main__':
    unittest.main()

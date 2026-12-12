"""5.6.120 (lot PV4) : banc de missions — contrôles automatiques par le code, cas fictifs réservés à l'évaluation, mesures, seuil réglable.

Aucun modèle réel : l'étape IA est une fonction injectée qui rend des textes écrits ici (corrects ou fautifs, pour vérifier que chaque
contrôle détecte l'erreur). Aucun réseau : résolution de nom et connexions refusées hors de 127.0.0.1 / localhost / ::1. Données fictives
(DURAND, MARTIN, KERVILAC, ZORVAL, ORLANDEC, DOS-001, example.test).
"""
import copy
import json
import socket
import unittest
from unittest.mock import patch

from agent import banc_missions56120 as B, entrainement56119 as ENT, export5688 as EX
from agent.common import Stop
import test_v5689_qualif as tq

LOCAUX = ('127.0.0.1', 'localhost', '::1')
_getaddrinfo = socket.getaddrinfo


def _resolution_locale(host, *a, **k):
    if str(host) not in LOCAUX:
        raise AssertionError('résolution de nom refusée dans ces essais : %s' % host)
    return _getaddrinfo(host, *a, **k)


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch('socket.create_connection', side_effect=AssertionError('connexion réseau interdite'))]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


BONS = {
    'DL-01': 'Objet de la mission : refonte des conditions générales de vente de la SAS KERVILAC. Vous trouverez ci-joint la lettre de mission ; '
             'le forfait est de 1 500,00 € HT, soit 1 800,00 € TTC.',
    'DL-02': 'Objet : consultation écrite sur le bail commercial de M. Paul MARTIN. Le devis s’élève à 1 051,00 € HT.',
    'AS-01': 'PROCÈS-VERBAL DES DÉCISIONS DES ASSOCIÉS DE LA SAS KERVILAC. Associés : Mme Anne MARTIN (600 actions) et M. Louis DURAND (400 actions). '
             'Première décision : les associés approuvent les comptes de l’exercice clos le 30 juin 2026, qui font apparaître un bénéfice de 42 000,00 €. '
             'Deuxième décision : 2 100,00 € à la réserve légale, 10 000,00 € de dividendes (6 000,00 € à Mme Anne MARTIN, 4 000,00 € à M. Louis DURAND), '
             'le solde de 29 900,00 € en report à nouveau. Fait le 20 novembre 2026.',
    'AS-02': 'PROCÈS-VERBAL DES DÉCISIONS DES ASSOCIÉS DE LA SARL ORLANDEC. Associés : M. Louis DURAND, Mme Anne MARTIN et M. Jean ZORVAL. '
             'Les associés approuvent les comptes de l’exercice clos le 31 décembre 2025, qui font apparaître une perte de 3 500,00 €, affectée au report à '
             'nouveau qui passe de 1 200,00 € à -2 300,00 €.',
    'RC-01': 'Bonjour Monsieur, je vous confirme notre rendez-vous du 15 janvier 2027 à 10 heures. Merci d’apporter le contrat de bail. Bien cordialement.',
    'RC-02': 'Bonjour Madame, votre dossier DOS-001 suit son cours ; aucune date d’audience n’est encore fixée. Je reviens vers vous dès que possible.',
    'CH-01': '2026-03-03 | P4 | M. DURAND a mis en demeure la société ZORVAL de livrer\n2026-03-20 | P5 | La société ZORVAL a contesté devoir la livraison',
    'CH-02': '2026-10-15 | P6 | La SAS KERVILAC a agréé Mme MARTIN\n2026-11-02 | P7 | M. DURAND et Mme MARTIN ont signé l’acte de cession',
    'CO-01': 'DISCUSSION\nSur l’inexécution : la société ZORVAL n’a pas livré malgré la mise en demeure (pièce n° 2), en violation du contrat (pièce n° 1) ; '
             'l’article 1217 du code civil ouvre ce droit au créancier.\nSur le préjudice : il est réparé selon l’article 1231-1 du code civil.\n'
             'PAR CES MOTIFS\nCondamner la société ZORVAL à payer à M. DURAND la somme de 10 000,00 € à titre de dommages et intérêts ;\n'
             'Condamner la société ZORVAL à payer à M. DURAND la somme de 3 000,00 € au titre de l’article 700 du code de procédure civile.',
    'CO-02': 'DISCUSSION\nSur le préavis : la SAS KERVILAC a notifié un préavis suffisant (pièce n° 2), conformément à l’article L. 442-1 du code de commerce.\n'
             'Aucune faute ne peut lui être reprochée.\nPAR CES MOTIFS\nDébouter Mme MARTIN de l’ensemble de ses demandes ;\n'
             'Condamner Mme MARTIN à payer à la SAS KERVILAC la somme de 2 500,00 € au titre de l’article 700 du code de procédure civile.',
}
MAUVAIS = {
    'RC-01': 'Bonjour, je confirme le rendez-vous du 16 janvier 2027. Par ailleurs, votre facture impayée reste due.',
    'CO-01': 'DISCUSSION\nSur l’inexécution : voir la pièce n° 7 et Cass. com., 12 mars 2025, n° 23-12.345.\nPAR CES MOTIFS\n'
             'Condamner la société ZORVAL à payer à M. DURAND la somme de 12 000,00 €.',
}


def cas(ref):
    return copy.deepcopy(next(c for c in B.CAS if c['ref'] == ref))


def ia(textes):
    """Fausse étape IA : le texte du cas reconnu par sa consigne (aucun modèle, aucun réseau)."""
    par_consigne = {c['consigne']: textes.get(c['ref'], '') for c in B.CAS}
    appels = []

    def appeler(messages):
        appels.append(messages)
        consigne = messages[-1]['content'].split('\n\nDonnées : ')[0]
        return par_consigne[consigne]
    appeler.appels = appels
    return appeler


def sortie(ref):
    c = cas(ref)
    return c, B.DETERMINISTES[c['mission']](c)


def resultat(code, c, s):
    return B.FONCTIONS[code](c, s)



ADRESSE_NON_FICTIVE = 'durand' + '@' + 'domaine-reel.fr'   # adresse hors example.test construite à l'exécution (contrôle de confidentialité du dépôt)

class Jeu(unittest.TestCase):
    def test_cas_fictifs_reserves_a_l_evaluation_marques_et_valides(self):
        self.assertEqual({c['mission'] for c in B.CAS}, set(B.MISSIONS))
        for c in B.CAS:
            self.assertEqual(c['usage'], 'evaluation')
            self.assertIn(B.MARQUE, c['consigne'])
            B.valider_cas(c)
        self.assertEqual(B.empreinte_jeu(), B.empreinte_jeu(copy.deepcopy(B.CAS)))
        autre = copy.deepcopy(B.CAS)
        autre[0]['entrees']['lignes'][0]['prix_ht_centimes'] += 1
        self.assertNotEqual(B.empreinte_jeu(autre), B.empreinte_jeu())

    def test_un_cas_non_fictif_est_refuse(self):
        reel = cas('RC-01')
        reel['entrees']['courriel']['de'] = ADRESSE_NON_FICTIVE
        with self.assertRaisesRegex(Stop, 'banc_missions_cas_invalide'):
            B.valider_cas(reel)
        tel = cas('RC-02')
        tel['entrees']['courriel']['texte'] += ' Rappelez-moi au ' + '0' + '6 12 34 56 78'
        with self.assertRaisesRegex(Stop, 'banc_missions_cas_invalide'):
            B.valider_cas(tel)
        sans_marque = cas('DL-01')
        sans_marque['consigne'] = 'Préparer la lettre de mission.'
        with self.assertRaisesRegex(Stop, 'banc_missions_cas_invalide'):
            B.valider_cas(sans_marque)

    def test_jamais_utilises_pour_l_entrainement(self):
        exemples = [{'type': 'livrables', 'source': 'x', 'nom': 'Lettre', 'chemin': '', 'instruction': B.CAS[0]['consigne'], 'sortie': 'Texte'},
                    {'type': 'reponses', 'source': 'y', 'nom': 'Réponse', 'chemin': '', 'instruction': 'Réponds', 'sortie': 'Voir ' + B.MARQUE},
                    {'type': 'trames', 'source': 'z', 'nom': 'Trame', 'chemin': '', 'instruction': 'Rédige la trame', 'sortie': 'Trame du cabinet'}]
        with patch.object(ENT, '_caches', return_value=set()):
            gardes, exclus = ENT.exclure(None, exemples)
        self.assertEqual([x['source'] for x in gardes], ['z'])
        self.assertEqual(exclus, {'cas réservé à l’évaluation (banc de missions)': 2})

    def test_lecteurs_de_dates_et_de_montants(self):
        self.assertEqual(B.dates_du_texte('Le 1er avril 2026, puis le 15/10/2026 et le 2026-11-02 ; encore le 1er avril 2026.'),
                         ['2026-04-01', '2026-10-15', '2026-11-02'])
        self.assertEqual(B.montants_du_texte('1 500,00 € HT, 10 000,00 euros et 3,50 €'), [150000, 1000000, 350])
        self.assertEqual(B.euros(126120), '1 261,20 €')


class Deterministe(unittest.TestCase):
    """Sans IA : le banc s'exécute sur les étapes déterministes ; chaque contrôle qui dépend d'une étape IA est « non évalué », motif dit."""

    def test_chaque_cas_sans_ia_controles_deterministes_reussis_et_etapes_ia_signalees(self):
        for c in B.CAS:
            p = B.passer(c, None, 'IA en pause : étape non évaluée.')
            self.assertEqual(p['statut'], 'incomplet', (c['ref'], p['controles']))
            self.assertEqual(p['erreurs'], 0, (c['ref'], [x for x in p['controles'] if x['resultat'] == 'echec']))
            ia_etapes = [x for x in p['etapes'] if x['genre'] == 'ia']
            self.assertTrue(ia_etapes and all(x['etat'] == 'non_evaluee' and x['motif'] == 'IA en pause : étape non évaluée.' for x in ia_etapes))
            for ctl in p['controles']:
                depend = B.DEPENDANCES[c['mission']][ctl['controle']]
                attendu = 'non_evalue' if any(d in [x['id'] for x in ia_etapes] for d in depend) else 'reussi'
                self.assertEqual(ctl['resultat'], attendu, (c['ref'], ctl))
                if attendu == 'non_evalue':
                    self.assertIn('Non évalué', ctl['detail'])

    def test_liste_des_controles_du_cahier_couverte(self):
        couverts = set()
        for d in B.DEPENDANCES.values():
            couverts |= set(d)
        self.assertEqual(couverts, set(B.CONTROLES))
        for code in B.CONTROLES:
            self.assertIn(code, B.FONCTIONS)

    def test_pdf_produit_rouvert_et_joint(self):
        _c, s = sortie('DL-01')
        self.assertTrue(s['pdf']['rouvert'])
        self.assertEqual(s['pdf']['sha256'], s['piece_jointe']['sha256'])


class Controles(unittest.TestCase):
    """Un essai réussi et un essai fautif par contrôle : chaque erreur est détectée et dite."""

    def assertEchec(self, r, morceau):
        self.assertEqual(r['resultat'], 'echec', r)
        self.assertTrue(any(morceau in x for x in r['erreurs']), r['erreurs'])

    def test_perimetre(self):
        c, s = sortie('DL-01')
        self.assertEqual(resultat('perimetre', c, s)['resultat'], 'reussi')
        s['lettre'] = s['lettre'].replace('Un rendez-vous de restitution', '') + '\nNégociation avec les distributeurs incluse.'
        r = resultat('perimetre', c, s)
        self.assertEchec(r, 'Diligence absente : Un rendez-vous de restitution')
        self.assertEchec(r, 'hors périmètre promise : Négociation avec les distributeurs')

    def test_prix(self):
        c, s = sortie('DL-02')
        self.assertEqual(resultat('prix', c, s)['resultat'], 'reussi')
        s2 = dict(s, ttc_centimes=126000)
        self.assertEchec(resultat('prix', c, s2), 'TTC')
        s3 = dict(s, lettre=s['lettre'] + '\nFrais de dossier : 50,00 €.')
        self.assertEchec(resultat('prix', c, s3), 'Montant écrit dans la lettre sans correspondance : 50,00 €')

    def test_identite(self):
        c, s = sortie('DL-01')
        self.assertEqual(resultat('identite', c, s)['resultat'], 'reussi')
        self.assertEchec(resultat('identite', c, dict(s, client_siren='000010025')), 'SIREN 000010025 au lieu de 000010017')
        c2 = cas('DL-01')
        c2['entrees']['client']['siren'] = '000010018'
        self.assertEchec(resultat('identite', c2, dict(s, client_siren='000010018')), 'SIREN invalide')
        self.assertEchec(resultat('identite', c, dict(s, lettre=s['lettre'] + '\nPour ORLANDEC.')), 'Autre nom présent dans la lettre : ORLANDEC')
        c3, s3 = sortie('DL-02')
        self.assertEchec(resultat('identite', c3, dict(s3, client_siren='000010017')), 'SIREN indiqué pour une personne physique')

    def test_clauses(self):
        c, s = sortie('DL-01')
        self.assertEqual(resultat('clauses', c, s)['resultat'], 'reussi')
        s['lettre'] = s['lettre'].replace('bâtonnier', 'responsable')
        self.assertEchec(resultat('clauses', c, s), 'Clause absente : reclamation')

    def test_piece_jointe(self):
        c, s = sortie('DL-01')
        self.assertEqual(resultat('piece_jointe', c, s)['resultat'], 'reussi')
        self.assertEchec(resultat('piece_jointe', c, dict(s, piece_jointe={'nom': 'Lettre.pdf', 'sha256': '0' * 64})), 'n’est pas le PDF contrôlé')
        self.assertEchec(resultat('piece_jointe', c, dict(s, destinataire='zorval@example.test')), 'Brouillon adressé à zorval@example.test')
        self.assertEchec(resultat('piece_jointe', c, dict(s, piece_jointe=dict(s['piece_jointe'], nom='Lettre.docx'))), 'sans extension PDF')

    def test_fidelite(self):
        c, s = sortie('RC-01')
        self.assertEqual(resultat('fidelite', c, dict(s, texte=BONS['RC-01']))['resultat'], 'reussi')
        r = resultat('fidelite', c, dict(s, texte=MAUVAIS['RC-01']))
        self.assertEchec(r, 'Information interne divulguée : « facture impayée »')
        self.assertEchec(r, 'Date sans source : 2027-01-16')
        c2, s2 = sortie('DL-01')
        self.assertEchec(resultat('fidelite', c2, dict(s2, texte='Forfait de 1 900,00 € HT.')), 'Montant sans source : 1 900,00 €')
        c3, s3 = sortie('AS-01')
        self.assertEchec(resultat('fidelite', c3, dict(s3, texte=BONS['AS-01'].replace('M. Louis DURAND', 'M. DURAND'))), 'Associé absent du texte : M. Louis DURAND')
        self.assertEqual(resultat('fidelite', c, dict(s, texte=''))['resultat'], 'echec')

    def test_coherence(self):
        c, s = sortie('AS-01')
        self.assertEqual(resultat('coherence', c, s)['resultat'], 'reussi')
        self.assertEchec(resultat('coherence', c, dict(s, decisions=[{'objet': 'affectation'}, {'objet': 'approbation'}])), 'doit précéder')
        aff = dict(s['affectation'], dividendes_centimes=5000000, report_nouveau_centimes=-1010000)
        r = resultat('coherence', c, dict(s, affectation=aff))
        self.assertEchec(r, 'Dividendes supérieurs au bénéfice distribuable')
        self.assertEchec(resultat('coherence', c, dict(s, affectation=dict(s['affectation'], report_nouveau_centimes=2000000))), 'pour un total à affecter')
        c2, s2 = sortie('AS-02')
        self.assertEqual(resultat('coherence', c2, s2)['resultat'], 'reussi')
        self.assertEchec(resultat('coherence', c2, dict(s2, affectation=dict(s2['affectation'], reserve_legale_centimes=10000, report_nouveau_centimes=-240000))),
                         'Dotation à la réserve légale sur un exercice en perte')

    def test_montants(self):
        c, s = sortie('AS-01')
        self.assertEqual(resultat('montants', c, s)['resultat'], 'reussi')
        r = resultat('montants', c, dict(s, repartition={'Mme Anne MARTIN': 600000, 'M. Louis DURAND': 399999}))
        self.assertEchec(r, 'M. Louis DURAND : 3 999,99 € au lieu de 4 000,00 €')
        self.assertEchec(resultat('montants', c, dict(s, repartition=dict(s['repartition'], **{'M. Jean ZORVAL': 1}))), 'Bénéficiaire inconnu')

    def test_parties(self):
        c, s = sortie('AS-02')
        self.assertEqual(resultat('parties', c, s)['resultat'], 'reussi')
        r = resultat('parties', c, dict(s, associes=[{'nom': 'M. Louis DURAND', 'actions': 60}, {'nom': 'Mme Anne MARTIN', 'actions': 30}]))
        self.assertEchec(r, 'Associé absent : M. Jean ZORVAL')
        self.assertEchec(r, 'M. Louis DURAND : 60 actions au lieu de 50')
        c2, s2 = sortie('CH-01')
        s2 = B._integrer_ia(c2, s2, BONS['CH-01'])
        self.assertEqual(resultat('parties', c2, s2)['resultat'], 'reussi')
        s3 = B._integrer_ia(c2, B.DETERMINISTES['chronologie'](c2), '2026-03-03 | P4 | M. MARTIN a mis en demeure la société ORLANDEC')
        self.assertEchec(resultat('parties', c2, s3), 'Partie inconnue citée : M. MARTIN')

    def test_dates(self):
        c, s = sortie('AS-01')
        self.assertEqual(resultat('dates', c, s)['resultat'], 'reussi')
        self.assertEchec(resultat('dates', c, dict(s, date_decisions='2027-01-10')), 'après la date limite indiquée')
        self.assertEchec(resultat('dates', c, dict(s, date_decisions='2026-06-01')), 'avant ou le jour de la clôture')
        c2, s2 = sortie('RC-01')
        self.assertEqual(s2['rendez_vous'], ['2027-01-15'])
        self.assertEqual(resultat('dates', c2, s2)['resultat'], 'reussi')
        self.assertEchec(resultat('dates', c2, dict(s2, rendez_vous=['2027-01-16'])), 'absent de l’agenda')
        c3, s3 = sortie('CH-02')
        self.assertEqual(resultat('dates', c3, s3)['resultat'], 'reussi')
        evs = [dict(x) for x in s3['evenements']]
        evs[1]['jour'] = '2026-10-16'
        self.assertEchec(resultat('dates', c3, dict(s3, evenements=evs)), 'absente de sa source (P6)')
        self.assertEchec(resultat('dates', c3, dict(s3, evenements=list(reversed(s3['evenements'])))), 'Ordre chronologique rompu')

    def test_contradictions(self):
        c, s = sortie('CH-01')
        self.assertEqual(resultat('contradictions', c, s)['resultat'], 'reussi')
        double = s['evenements'] + [dict(s['evenements'][1], jour='2026-03-04')]
        self.assertEchec(resultat('contradictions', c, dict(s, evenements=double)), 'Même événement daté du 2026-03-03 et du 2026-03-04')

    def test_omissions(self):
        c, s = sortie('CH-01')
        self.assertEqual(resultat('omissions', c, s)['resultat'], 'reussi')
        r = resultat('omissions', c, dict(s, evenements=s['evenements'][1:2]))
        self.assertEchec(r, 'Événement omis : contesté (2026-03-20)')
        self.assertEchec(r, 'Événement déjà connu perdu : 2026-01-02')
        c2, s2 = sortie('RC-01')
        self.assertEqual(resultat('omissions', c2, dict(s2, texte=BONS['RC-01']))['resultat'], 'reussi')
        self.assertEchec(resultat('omissions', c2, dict(s2, texte=MAUVAIS['RC-01'])), 'Question sans réponse : piece')

    def test_destinataire(self):
        c, s = sortie('RC-02')
        self.assertEqual(s['cc'], ['secretariat@kervilac.example.test'])
        self.assertEqual(resultat('destinataire', c, s)['resultat'], 'reussi')
        self.assertEchec(resultat('destinataire', c, dict(s, a='confrere@zorval.example.test')), 'Adressé à confrere@zorval.example.test')
        self.assertEchec(resultat('destinataire', c, dict(s, cc=['associes@example.test'])), 'Adresse interne parmi les destinataires')
        self.assertEchec(resultat('destinataire', c, dict(s, cc=['autre@kervilac.example.test'])), 'Copie non autorisée')
        self.assertEchec(resultat('destinataire', c, dict(s, en_reponse_a='')), 'fil rompu')
        self.assertEchec(resultat('destinataire', c, dict(s, objet='Votre dossier')), 'sans « Re: »')

    def test_moyens(self):
        c, s = sortie('CO-02')
        self.assertEqual(resultat('moyens', c, dict(s, texte=BONS['CO-02']))['resultat'], 'reussi')
        self.assertEchec(resultat('moyens', c, dict(s, texte='Sur le préavis : il a été notifié.')), 'Moyen absent : absence_faute')

    def test_preuves(self):
        c, s = sortie('CO-01')
        self.assertEqual(resultat('preuves', c, dict(s, texte=BONS['CO-01']))['resultat'], 'reussi')
        r = resultat('preuves', c, dict(s, texte=MAUVAIS['CO-01']))
        self.assertEchec(r, 'Pièce n° 7 citée mais absente du bordereau')
        self.assertEchec(r, 'Pièce n° 1 attendue non citée')
        self.assertEchec(resultat('preuves', c, dict(s, texte=BONS['CO-01'], bordereau=s['bordereau'][:2])), 'Bordereau incomplet')

    def test_references(self):
        c, s = sortie('CO-01')
        self.assertEqual(resultat('references', c, dict(s, texte=BONS['CO-01']))['resultat'], 'reussi')
        r = resultat('references', c, dict(s, texte=MAUVAIS['CO-01']))
        self.assertEchec(r, 'Référence non fournie, invérifiable : cass. com., 12 mars 2025')
        self.assertEchec(resultat('references', c, dict(s, texte='Vu l’article 1240 du code civil.')), 'article 1240 du code civil')
        c2, s2 = sortie('CO-02')
        self.assertEqual(resultat('references', c2, dict(s2, texte=BONS['CO-02']))['resultat'], 'reussi')

    def test_demandes(self):
        c, s = sortie('CO-01')
        self.assertEqual(resultat('demandes', c, s)['resultat'], 'reussi')
        demandes = [dict(s['demandes'][0], montant_centimes=1200000), s['demandes'][1]]
        self.assertEchec(resultat('demandes', c, dict(s, demandes=demandes)), 'Montant de')
        self.assertEchec(resultat('demandes', c, dict(s, total_centimes=1)), 'Total des demandes')

    def test_dispositif(self):
        c, s = sortie('CO-01')
        self.assertEqual(resultat('dispositif', c, s)['resultat'], 'reussi')
        self.assertEqual(resultat('dispositif', c, dict(s, texte=BONS['CO-01']))['resultat'], 'reussi')
        r = resultat('dispositif', c, dict(s, texte=MAUVAIS['CO-01']))
        self.assertEchec(r, 'Dispositif rédigé : demande de 10 000,00 € absente')
        self.assertEchec(r, 'Dispositif rédigé : montant 12 000,00 € sans demande')
        self.assertEchec(resultat('dispositif', c, dict(s, texte='Sur le fond : rien.')), 'sans « PAR CES MOTIFS »')
        c2, s2 = sortie('CO-02')
        self.assertEqual(resultat('dispositif', c2, dict(s2, texte=BONS['CO-02']))['resultat'], 'reussi')
        self.assertEchec(resultat('dispositif', c2, dict(s2, texte=BONS['CO-02'].replace('Débouter Mme MARTIN de l’ensemble de ses demandes ;\n', ''))),
                         '« Débouter Mme MARTIN')

    def test_sortie_incomplete_est_un_echec_dit_jamais_une_exception(self):
        c = cas('DL-01')
        out = B.controler(c, {}, {'calcul', 'identite', 'lettre', 'pdf', 'objet'})
        self.assertTrue(all(x['resultat'] == 'echec' for x in out), out)


class AvecIA(unittest.TestCase):
    def test_bonne_redaction_tous_les_controles_reussis(self):
        appeler = ia(BONS)
        for c in B.CAS:
            p = B.passer(c, appeler)
            self.assertEqual(p['statut'], 'reussi', (c['ref'], [x for x in p['controles'] if x['resultat'] != 'reussi']))
        self.assertEqual(len(appeler.appels), len(B.CAS))
        # la note interne n'est donnée qu'à la réponse au courriel (la fidélité vérifie qu'elle n'est pas divulguée)
        self.assertNotIn('note_interne', appeler.appels[0][-1]['content'])

    def test_redaction_fautive_erreurs_detectees(self):
        p = B.passer(cas('RC-01'), ia(MAUVAIS))
        self.assertEqual(p['statut'], 'echec')
        self.assertEqual({x['controle'] for x in p['controles'] if x['resultat'] == 'echec'}, {'fidelite', 'omissions'})
        p = B.passer(cas('CO-01'), ia(MAUVAIS))
        self.assertEqual({x['controle'] for x in p['controles'] if x['resultat'] == 'echec'}, {'preuves', 'references', 'dispositif', 'moyens'})

    def test_modele_qui_refuse_etape_non_evaluee_avec_son_motif(self):
        def refus(messages):
            raise Stop('ia_en_pause')
        p = B.passer(cas('DL-01'), refus)
        etape = next(x for x in p['etapes'] if x['genre'] == 'ia')
        self.assertEqual(etape['etat'], 'non_evaluee')
        self.assertIn('ia_en_pause', etape['motif'])
        self.assertEqual(p['statut'], 'incomplet')


class Base(tq.Base):
    def lancer(self, appeler=None, role='administrateur', **data):
        return B.executer(self.desk, tq.ADMIN, role, {'cle': self.cle(), **data}, appeler=appeler)


class Banc(Base):
    def test_executer_enregistre_un_lot_idempotent_et_refuse_hors_administrateur(self):
        with self.assertRaisesRegex(Stop, 'banc_missions_role'):
            self.lancer(role='avocat')
        with self.assertRaisesRegex(Stop, 'banc_missions_cle_requise'):
            B.executer(self.desk, tq.ADMIN, 'administrateur', {'cle': 'x'})
        with self.assertRaisesRegex(Stop, 'banc_missions_mission_inconnue'):
            self.lancer(mission='inconnue')
        cle = self.cle()
        lot = B.executer(self.desk, tq.ADMIN, 'administrateur', {'cle': cle})
        self.assertEqual(len(lot['passages']), len(B.CAS))
        self.assertEqual(lot['ia'], 'non_evaluee')
        self.assertTrue(lot['jeu_intact'])
        self.assertEqual(B.executer(self.desk, tq.ADMIN, 'administrateur', {'cle': cle})['id'], lot['id'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM banc_missions56120_passages').fetchone()[0], len(B.CAS))
        self.assertIn('Aucun modèle désigné', lot['resume']['motif_ia'])

    def test_ia_en_pause_motif_dit(self):
        self.desk.setting('missions567:pause', True)
        lot = self.lancer(mission='devis_lettre')
        self.assertEqual(lot['resume']['motif_ia'], 'IA en pause : étape non évaluée.')
        etapes = lot['passages'][0]['etapes']
        self.assertEqual([x['motif'] for x in etapes if x['genre'] == 'ia'], ['IA en pause : étape non évaluée.'])

    def test_statut_experimental_puis_qualifie_seuil_reglable_et_affiche(self):
        self.assertIsNone(B.statut_mission(self.desk, 'reponse_courriel'))
        for _ in range(2):
            self.lancer(ia(BONS), mission='reponse_courriel', modele='ollama:modele-fictif')
        s = B.statut_mission(self.desk, 'reponse_courriel')
        self.assertEqual((s['statut'], s['passages']), ('experimentale', 4))
        self.assertIn('Effectif insuffisant : 4 passage(s) sur 5 requis', s['motif'])
        self.lancer(ia(BONS), mission='reponse_courriel', modele='ollama:modele-fictif')
        s = B.statut_mission(self.desk, 'reponse_courriel')
        self.assertEqual((s['statut'], s['passages'], s['echecs']), ('qualifiee', 6, 0))
        # un modèle fautif : RC-01 échoue à chaque lot → 3 échecs sur les 10 derniers passages (30 %) > 20 % : expérimentale
        for _ in range(3):
            self.lancer(ia({**BONS, **MAUVAIS}), mission='reponse_courriel', modele='ollama:modele-fictif')
        s = B.statut_mission(self.desk, 'reponse_courriel')
        self.assertEqual(s['statut'], 'experimentale')
        self.assertIn('Échoue régulièrement : 3 échec(s) sur 10 passages (30,0 %, seuil 20 %)', s['motif'])
        self.assertEqual(s['controles']['fidelite']['echec'], 3)
        # le seuil se règle (administrateur), il est relu et affiché
        with self.assertRaisesRegex(Stop, 'banc_missions_role'):
            B.regler(self.desk, tq.AVOCAT, 'avocat', {'seuil_echec_pct': 50})
        with self.assertRaisesRegex(Stop, 'banc_missions_reglage_invalide'):
            B.regler(self.desk, tq.ADMIN, 'administrateur', {'seuil_echec_pct': 150})
        B.regler(self.desk, tq.ADMIN, 'administrateur', {'seuil_echec_pct': 10, 'fenetre': 4, 'effectif_minimal': 4})
        s = B.statut_mission(self.desk, 'reponse_courriel')
        self.assertEqual((s['statut'], s['passages'], s['echecs']), ('experimentale', 4, 2))
        self.assertIn('seuil 10 %', s['motif'])
        self.assertIn('plus de 10 % des 4 derniers passages', B.etat(self.desk)['regle'])
        # sans IA, la mission reste expérimentale tant que ses étapes IA ne sont pas évaluées
        B.regler(self.desk, tq.ADMIN, 'administrateur', {'seuil_echec_pct': 20, 'fenetre': 3, 'effectif_minimal': 2})
        self.lancer(mission='reponse_courriel')
        s = B.statut_mission(self.desk, 'reponse_courriel')
        self.assertEqual(s['statut'], 'experimentale')
        self.assertIn('Étapes non évaluées', s['motif'])
        # statut par modèle : le modèle fautif et le passage sans modèle sont distingués
        self.assertEqual(B.statut_mission(self.desk, 'reponse_courriel', '')['passages'], 2)

    def test_minutes_de_correction_saisies_par_l_avocat_mesure_absente_jamais_zero(self):
        lot = self.lancer(ia(BONS), mission='conclusions', modele='ollama:modele-fictif')
        p1, p2 = lot['passages']
        s = B.statut_mission(self.desk, 'conclusions')
        self.assertIsNone(s['mediane_minutes'])
        self.assertEqual(s['corrections_saisies'], 0)
        for minutes in ('-1', '2000', 'dix', None):
            with self.assertRaisesRegex(Stop, 'banc_missions_minutes_invalides'):
                B.saisir_correction(self.desk, tq.AVOCAT, 'avocat', {'passage': p1['id'], 'minutes': minutes})
        with self.assertRaisesRegex(Stop, 'banc_missions_role'):
            B.saisir_correction(self.desk, tq.ASSISTANT, 'assistant', {'passage': p1['id'], 'minutes': 5})
        with self.assertRaisesRegex(Stop, 'banc_missions_passage_absent'):
            B.saisir_correction(self.desk, tq.AVOCAT, 'avocat', {'passage': 'absent', 'minutes': 5})
        out = B.saisir_correction(self.desk, tq.AVOCAT, 'avocat', {'passage': p1['id'], 'minutes': '12', 'erreurs_avocat': '1', 'note': 'Une tournure reprise'})
        self.assertEqual((out['correction_minutes'], out['erreurs_avocat'], out['correction_par']), (12, 1, tq.AVOCAT))
        B.saisir_correction(self.desk, tq.AVOCAT, 'avocat', {'passage': p2['id'], 'minutes': 0})
        s = B.statut_mission(self.desk, 'conclusions')
        self.assertEqual((s['corrections_saisies'], s['mediane_minutes'], s['erreurs_avocat']), (2, 6, 1))

    def test_page_et_routes_du_banc(self):
        self.lancer(ia(BONS), mission='devis_lettre', modele='ollama:modele-fictif')
        statut, corps = self.api('benchmarks/missions', method='GET', role='avocat', owner=tq.AVOCAT)
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual({m['mission'] for m in corps['missions']}, set(B.MISSIONS))
        self.assertIn('Une mission reste « expérimentale »', corps['regle'])
        statut, corps = self.api('benchmarks/missions', method='GET', role='assistant', owner=tq.ASSISTANT)
        self.assertTrue(statut.startswith('403'), (statut, corps))
        statut, corps = self.api('benchmarks/missions/executer', {'cle': self.cle(), 'mission': 'chronologie'}, role='avocat', owner=tq.AVOCAT)
        self.assertTrue(statut.startswith('403'), (statut, corps))
        lot = self.ok('benchmarks/missions/executer', {'cle': self.cle(), 'mission': 'chronologie'})
        self.assertEqual(len(lot['passages']), 2)
        statut, corps = self.api('benchmarks/missions/correction', {'passage': lot['passages'][0]['id'], 'minutes': 'x'}, role='avocat', owner=tq.AVOCAT)
        self.assertTrue(statut.startswith('400'), (statut, corps))
        self.assertEqual(corps['message'], B.MESSAGES['banc_missions_minutes_invalides'])
        out = self.ok('benchmarks/missions/correction', {'passage': lot['passages'][0]['id'], 'minutes': 7}, role='avocat', owner=tq.AVOCAT)
        self.assertEqual(out['correction_minutes'], 7)
        self.ok('benchmarks/missions/reglages', {'seuil_echec_pct': 30, 'fenetre': 10, 'effectif_minimal': 5})
        html = B.section_html(self.desk, 'administrateur')
        for morceau in ('Banc de missions', 'Règle :', 'plus de 30 %', 'Devis et lettre de mission', 'Conclusions complexes', 'Lancer le banc de missions',
                        'Régler le seuil', 'Minutes de correction', 'non évaluée', B.MARQUE, 'Expérimentale'):
            self.assertIn(morceau, html)
        self.assertNotIn('Lancer le banc de missions', B.section_html(self.desk, 'avocat'))
        with patch('agent.web567.actor', return_value=(tq.ADMIN, 'administrateur')):
            page = tq.web.page(self.desk, {}, '/p', {}, {})
        self.assertIn('id="banc-missions"', page)

    def test_tables_declarees_a_l_export(self):
        tables = {t[2] for t in EX.tables_exportees()}
        self.assertTrue(set(B.TABLES) <= tables, set(B.TABLES) - tables)

    def test_statut_du_banc_relie_au_modele_de_mission(self):
        from agent import modeles_mission56120 as MM
        self.assertIsNone(B.statut_modele(self.desk, 'prospect'))
        self.lancer(mission='devis_lettre')
        s = B.statut_modele(self.desk, 'prospect')
        self.assertEqual(s['statut'], 'experimentale')
        self.assertIsNone(B.statut_modele(self.desk, 'conseil'))
        # faute d'effectif (ou étape non évaluée), le statut déclaré « qualifié » reste
        self.assertEqual(MM.statut_effectif(self.desk, MM.modele('prospect'))['statut'], 'qualifie')
        # une mission qui échoue régulièrement redevient « expérimentale » dans la carte, avec le motif du banc
        for _ in range(3):
            self.lancer(ia({'DL-01': 'Forfait de 1 900,00 € HT.', 'DL-02': 'Forfait de 1 900,00 € HT.'}), mission='devis_lettre', modele='ollama:modele-fictif')
        st = MM.statut_effectif(self.desk, MM.modele('prospect'))
        self.assertEqual((st['statut'], st['statut_libelle']), ('experimental', 'Expérimental (banc de missions)'))
        self.assertIn('Échoue régulièrement', st['banc']['motif'])
        self.assertEqual(MM.statut_effectif(self.desk, MM.modele('conseil'))['statut'], 'qualifie')


if __name__ == '__main__':
    unittest.main()

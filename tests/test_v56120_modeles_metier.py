"""5.6.120 (lot MM, MM3) : les vingt modèles de mission métier (droit français, expérimentaux) déclarés sur le moteur ``modeles_mission56120``.

Déclarations validées, sélection par instruction type (chaque instruction choisit son modèle et aucun autre ; une instruction ambiguë donne
une question), calculs déterministes à valeurs connues, missions exécutées de bout en bout jusqu'à « Travaux prêts » (les vingt), hypothèse
modifiée → tableau refait, condition modifiée → étape réactivée, IA en pause → les étapes de base continuent. Services réels du moteur ;
stockage simulé (``Stockage`` de ``test_v5689_livrables``) ; aucune messagerie touchée (aucune action de ces modèles ne dépose de brouillon).
Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 et toute connexion réseau sont refusées (``test_v56120_modeles_mission``).
Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
from decimal import Decimal
import json
import re
import unittest
from unittest.mock import patch

import test_v56120_modeles_mission as tmm
from fake_imap440 import FakeIMAP
from agent import modeles_mission56120 as MM, modeles_metier56120 as MT
from agent.common import Stop

AVOCAT = tmm.AVOCAT
MID = tmm.MID
DOSSIER = '/Dossiers/DEMO'
IDS = [m['id'] for m in MT.MODELES_METIER]


def setUpModule():
    tmm.setUpModule()


def tearDownModule():
    tmm.tearDownModule()


def _textes(objet):
    if isinstance(objet, str):
        yield objet
    elif isinstance(objet, dict):
        for v in objet.values():
            yield from _textes(v)
    elif isinstance(objet, (list, tuple)):
        for v in objet:
            yield from _textes(v)


# ================================================================================================ 1. déclarations
class Declarations(unittest.TestCase):
    def test_vingt_modeles_valides_experimentaux_en_droit_francais(self):
        self.assertEqual(len(IDS), 20)
        self.assertEqual(len(set(IDS)), 20)
        self.assertIn('acquisition_fonds', IDS)                       # le modèle d'exemple est remplacé par le n° 14, même identifiant
        for brut in MT.MODELES_METIER:
            with self.subTest(modele=brut['id']):
                m = MM.valider_modele(brut)
                self.assertEqual(m, MM.MODELES[brut['id']])
                self.assertEqual((m['statut'], m['droit'], m['questionnaire']['systeme_juridique']), ('experimental', 'FR', 'FR'))
                self.assertIn(m['famille'], MM.FAMILLES)
                self.assertTrue(m['sources_officielles'] and all(s.endswith('à relire') for s in m['sources_officielles']))
                self.assertEqual(m['prochaine_action']['suivi_jours'], 0)   # aucun délai générique : l'échéance est celle que l'avocat vérifie
                self.assertTrue(all(x['action'] in MM.ACTIONS for x in m['etapes']))
                self.assertTrue(any(l['indispensable'] for l in m['livrables']))
                self.assertEqual(m['etapes'][-1]['action'], 'suivi.echeance')
                self.assertTrue({'envoyer_courriel', 'signer_document', 'deposer_juridiction', 'supprimer'} <= set(m['interdits']))
                # une étape marquée « ia » est facultative et ne produit aucun livrable indispensable : tout aboutit IA en pause
                for x in m['etapes']:
                    if x['ia']:
                        self.assertTrue(x['facultative'])
                        self.assertFalse(any(l['indispensable'] for l in m['livrables'] if l['id'] in x['livrables']))
        statuts = {x['id']: x['statut'] for x in MM.catalogue()}
        self.assertEqual({k: v for k, v in statuts.items() if v == 'qualifie'}, {'prospect': 'qualifie', 'conseil': 'qualifie', 'contentieux': 'qualifie'})
        self.assertEqual(len(statuts), 23)

    def test_aucun_delai_aucune_duree_ecrits_comme_une_valeur(self):
        motif = re.compile(r'\b\d+\s*(?:jours?|mois|ans?|semaines?|heures?)\b', re.I)
        for brut in MT.MODELES_METIER:
            for texte in _textes({k: v for k, v in brut.items() if k != 'declencheurs'}):
                self.assertIsNone(motif.search(texte), (brut['id'], texte))

    def test_format_refuse_un_droit_inconnu_et_garde_fr_par_defaut(self):
        m = json.loads(json.dumps(MT.FONDS))
        m['droit'] = 'XX'
        with self.assertRaises(MM.ModeleInvalide):
            MM.valider_modele(m)
        del m['droit']
        self.assertEqual(MM.valider_modele(m)['droit'], 'FR')

    def test_actions_ajoutees_generiques_et_recalculables(self):
        for nom in ('documents.inventaire', 'tableau.matrice', 'calcul.tableau', 'note.trame', 'suivi.echeance'):
            self.assertIn(nom, MM.ACTIONS)
            self.assertTrue(MM.ACTIONS[nom]['recalculable'], nom)
        self.assertFalse(MM.ACTIONS['lettre.produire']['recalculable'])   # une action qui dépose ou produit sur un modèle n'est jamais rejouée seule


# ================================================================================================ 2. sélection par instruction libre
class Selection(unittest.TestCase):
    def test_chaque_instruction_type_choisit_son_modele_et_aucun_autre(self):
        self.assertEqual(set(MT.INSTRUCTIONS_TYPES), set(IDS))
        for ident, texte in MT.INSTRUCTIONS_TYPES.items():
            self.assertEqual(MM.candidats(texte), [ident], texte)
            self.assertEqual(MM.detecter(texte), ident, texte)

    def test_modeles_proches_departages_par_les_mots_d_exclusion(self):
        for texte, attendu in (('Prépare le renouvellement du bail rural de M. DURAND', 'rural_transmission'),
                               ('Prépare le renouvellement du bail commercial de M. DURAND', 'bail_commercial_loyer'),
                               ('Prépare la saisine des prud’hommes après le licenciement de M. DURAND', 'travail_prudhommes'),
                               ('Prépare la contestation du redressement URSSAF de la société KERVILAC', 'urssaf_redressement'),
                               ('Prépare la réponse à la proposition de rectification de la société KERVILAC', 'fiscal_rectification'),
                               ('Prépare la cession des parts sociales de M. DURAND', 'societes_entree_associe'),
                               ('Prépare la cession du fonds de commerce de M. DURAND', 'acquisition_fonds'),
                               ('Prépare la négociation du contrat SaaS avec l’éditeur', 'contrat_informatique'),
                               ('Fais le point sur la titularité des droits du logiciel', 'droits_logiciel_creation')):
            self.assertEqual(MM.candidats(texte), [attendu], texte)

    def test_instruction_ambigue_aucun_modele_choisi(self):
        for texte, attendus in (('Lance la mission guidée sur le bail de M. DURAND', {'bail_commercial_loyer', 'rural_transmission'}),
                                ('Lance la mission guidée de cession', {'societes_entree_associe', 'acquisition_fonds'})):
            self.assertEqual(set(MM.candidats(texte)), attendus, texte)
            self.assertEqual(MM.detecter(texte), '', texte)

    def test_demandes_ordinaires_jamais_prises(self):
        for texte in ('Prépare un devis pour la société ZORVAL : audit RGPD 1 500 € HT', 'Rédige les CGV aux consommateurs de la boutique en ligne',
                      'Quels sont les moyens de cette requête prud’hommes ?', 'Analyse le renouvellement du bail commercial',
                      'Prépare une note sur le renouvellement du bail commercial de DURAND', 'Prépare un courrier au bailleur sur le loyer du bail commercial',
                      'Prépare la lettre de mission de ce prospect avec le PDF au brouillon', 'Quel est le délai d’appel ?',
                      'Prépare les pièces au soutien de ces conclusions'):
            self.assertFalse(set(MM.candidats(texte)) & set(IDS), texte)
        # les trois parcours de base restent reconnus comme avant
        self.assertEqual(MM.detecter('Voici les nouvelles conclusions adverses : mets à jour notre projet'), 'contentieux')
        self.assertEqual(MM.detecter('Prépare le projet de CGV sur la trame du cabinet'), 'conseil')


# ================================================================================================ 3. calculs (valeurs connues)
class Calculs(unittest.TestCase):
    def test_nombres_et_montants(self):
        for brut, attendu in (('12 500,50 €', Decimal('12500.50')), ('12500.5', Decimal('12500.5')), ('1/4', Decimal('0.25')), ('3,5 %', Decimal('3.5')),
                              ('1.234,56', Decimal('1234.56')), ('12,5 ha', Decimal('12.5')), ('abc', None), ('', None), (True, None)):
            self.assertEqual(MT.nombre(brut), attendu, brut)
        self.assertEqual(MT.eur(Decimal('12500.505')), '12 500,51 €')
        self.assertEqual(MT.lignes('A ; 1\n\nB | 2 ; x\nC', 2), [['A', '1'], ['B', '2'], ['C', '']])
        self.assertEqual(MT.mois_complets(MT._date('2020-01-31'), MT._date('2020-02-29')), 0)
        self.assertEqual(MT.mois_complets(MT._date('2020-01-15'), MT._date('2021-01-15')), 12)
        self.assertIsNone(MT.mois_complets(MT._date('2021-01-15'), MT._date('2020-01-15')))

    def test_dates_relevees_dans_un_texte(self):
        out = MT.dates_du_texte('Réception le 12/03/2026, réserves levées le 1er avril 2026 ; rapport du 2026-05-02 ; date impossible 31/02/2026.')
        self.assertEqual([d.isoformat() for d, _x in out], ['2026-03-12', '2026-04-01', '2026-05-02'])
        self.assertIn('Réception le 12/03/2026', out[0][1])

    def test_capital_souscription(self):
        r = MT.CALCULS['capital']({'operation': 'Augmentation de capital (souscription)', 'capital_avant': '10000.00', 'titres_avant': '1000',
                                   'repartition_avant': 'DURAND ; 600\nZORVAL ; 400', 'nb_titres_operation': '250', 'entrant': 'Mme MARTIN',
                                   'prix_unitaire': '20.00'})
        self.assertEqual(r['resultats']['nominal'], Decimal('10'))
        self.assertEqual(r['resultats']['capital_apres'], Decimal('12500.00'))
        self.assertEqual(r['resultats']['titres_apres'], 1250)
        self.assertEqual(r['resultats']['pourcentages_apres'], {'DURAND': Decimal('48.00'), 'ZORVAL': Decimal('32.00'), 'Mme MARTIN': Decimal('20.00')})
        self.assertEqual(r['resultats']['prime_totale'], Decimal('2500.00'))
        self.assertEqual(r['lignes'][-1], ['Mme MARTIN', '0', '0,00 %', '250', '20,00 %'])
        self.assertFalse(r['a_renseigner'])

    def test_capital_cession_et_controles(self):
        base = {'operation': 'Cession de titres', 'capital_avant': '10000', 'titres_avant': '1000', 'repartition_avant': 'DURAND ; 600\nZORVAL ; 400',
                'nb_titres_operation': '100', 'entrant': 'Mme MARTIN', 'cedant': 'durand', 'prix_unitaire': '15'}
        r = MT.CALCULS['capital'](base)
        self.assertEqual(r['resultats']['capital_apres'], Decimal('10000.00'))
        self.assertEqual(r['resultats']['prix_total'], Decimal('1500.00'))
        self.assertEqual(r['resultats']['pourcentages_apres'], {'DURAND': Decimal('50.00'), 'ZORVAL': Decimal('40.00'), 'Mme MARTIN': Decimal('10.00')})
        r = MT.CALCULS['capital']({**base, 'nb_titres_operation': '700'})
        self.assertTrue(any('ne détient que 600 titres' in a for a in r['alertes']))
        self.assertNotIn('capital_apres', r['resultats'])
        r = MT.CALCULS['capital']({**base, 'repartition_avant': 'DURAND ; 600\nZORVAL ; 300'})
        self.assertTrue(any('totalise 900 titres pour 1000' in a for a in r['alertes']))
        r = MT.CALCULS['capital']({k: v for k, v in base.items() if k != 'prix_unitaire'})
        self.assertIn('Prix par titre (ou prix d’émission)', r['a_renseigner'])
        self.assertNotIn('prix_total', r['resultats'])

    def test_prudhommes_valeurs_connues(self):
        v = {'salaire_reference': '3000.00', 'date_entree': '2015-03-01', 'date_sortie': '2025-09-15', 'preavis_mois': '2',
             'preavis_effectue': 'Préavis non exécuté ni payé', 'taux_conges': '10', 'fraction_1': '1/4', 'seuil_annees': '10', 'fraction_2': '1/3',
             'mois_dommages': '6', 'autres_demandes': 'Rappel d’heures supplémentaires ; 1 250,50'}
        r = MT.CALCULS['prudhommes'](v)
        self.assertEqual(r['resultats']['anciennete_mois'], 126)
        self.assertEqual((r['resultats']['preavis'], r['resultats']['conges_preavis']), (Decimal('6000.00'), Decimal('600.00')))
        self.assertEqual(r['resultats']['indemnite_licenciement'], Decimal('8000.00'))   # 3 000 × (10 × 1/4 + 0,5 × 1/3)
        self.assertEqual(r['resultats']['dommages'], Decimal('18000.00'))
        self.assertEqual(r['resultats']['total'], Decimal('33850.50'))
        # sans fractions ni durée de préavis : rien n'est supposé, les cellules restent à renseigner
        r = MT.CALCULS['prudhommes']({k: v[k] for k in ('salaire_reference', 'date_entree', 'date_sortie', 'preavis_effectue')})
        self.assertEqual(r['resultats']['total'], Decimal('0.00'))
        self.assertTrue(all(x[2] == MT.A_RENSEIGNER for x in r['lignes'] if x[0] in ('Indemnité compensatrice de préavis', 'Indemnité de licenciement',
                                                                                    'Dommages et intérêts')))
        self.assertIn('Durée du préavis (mois)', r['a_renseigner'])

    def test_indexation_du_loyer(self):
        r = MT.CALCULS['indexation_loyer']({'loyer_base': '24000.00', 'indice_base': '120', 'indices_suivants': 'T1 2025 ; 126\nT1 2026 ; 129,6',
                                            'loyer_paye': '24000.00', 'mois_regularisation': '6', 'indice_type': 'ILC'})
        self.assertEqual([x[3] for x in r['lignes']], ['25 200,00 €', '25 920,00 €'])
        self.assertEqual(r['lignes'][1][4], '8,00 %')
        self.assertEqual(r['resultats']['dernier_loyer'], Decimal('25920.00'))
        self.assertEqual(r['resultats']['regularisation'], Decimal('960.00'))   # (25 920 − 24 000) / 12 × 6

    def test_fiscal_reproductible(self):
        r = MT.CALCULS['fiscal']({'chefs': 'TVA ; 10 000 ; 25 ; 10 ; 2 500\nIS ; 4 000 ; 25 ; 0 ; 900', 'taux_interet_mensuel': '0,20', 'mois_interet': '12'})
        self.assertEqual(r['lignes'][0][2:6], ['2 500,00 €', '250,00 €', '60,00 €', '2 810,00 €'])
        self.assertEqual(r['resultats']['droits'], Decimal('3500.00'))
        self.assertEqual(r['resultats']['total'], Decimal('3500.00') + Decimal('250.00') + Decimal('84.00'))
        self.assertTrue(any('« IS »' in a and 'différents des droits notifiés' in a for a in r['alertes']))
        r = MT.CALCULS['fiscal']({'chefs': 'TVA ; 10 000 ; 25 ; 10'})
        self.assertIn(MT.A_RENSEIGNER, r['lignes'][0])

    def test_lignes_chiffrees_difference_et_controle(self):
        p = {'champ': 'postes', 'colonnes': ['Poste', 'Demandé', 'Tiers payeurs', 'Provisions'], 'numeriques': [1, 2, 3],
             'difference': {'libelle': 'Solde', 'de': 1, 'moins': [2, 3]}}
        r = MT.CALCULS['lignes_chiffrees']({'postes': 'Déficit temporaire ; 3 000 ; 0 ; 500\nSouffrances endurées ; 8 000 ; 1 000 ; 0'}, p)
        self.assertEqual([x[-1] for x in r['lignes']], ['2 500,00 €', '7 000,00 €'])
        self.assertEqual(r['resultats']['total_difference'], Decimal('9500.00'))
        self.assertEqual(r['resultats']['total_1'], Decimal('11000.00'))
        p = {'champ': 'ventilation', 'colonnes': ['Élément', 'Prix'], 'numeriques': [1], 'controle': {'champ': 'prix', 'colonne': 1}}
        r = MT.CALCULS['lignes_chiffrees']({'ventilation': 'Incorporels ; 80 000\nMatériel ; 20 000', 'prix': '110000.00'}, p)
        self.assertTrue(any('diffère du montant déclaré' in a for a in r['alertes']))
        r = MT.CALCULS['lignes_chiffrees']({'ventilation': 'Incorporels ; 80 000\nMatériel ; 20 000', 'prix': '100000.00'}, p)
        self.assertIn('Contrôle : total égal au montant déclaré', [t[0] for t in r['totaux']])
        r = MT.CALCULS['lignes_chiffrees']({'surfaces': 'ZA 12 ; 12,5\nZA 13 ; 3,25'}, {'champ': 'surfaces', 'colonnes': ['Parcelle', 'Surface'], 'numeriques': [1],
                                                                                     'unites': {'1': 'ha'}})
        self.assertEqual(r['totaux'][0][1], '15,75 ha')

    def test_dft_rupture_et_budget(self):
        r = MT.CALCULS['dft']({'dft_base': '25.00', 'dft_periodes': 'Hospitalisation ; 10 ; 100\nGêne partielle ; 60 ; 25'})
        self.assertEqual(r['resultats']['total'], Decimal('625.00'))
        self.assertIn('Base journalière retenue', MT.CALCULS['dft']({'dft_periodes': 'A ; 10 ; 100'})['a_renseigner'])
        r = MT.CALCULS['rupture_commerciale']({'ca_annuels': '2024 ; 120 000\n2025 ; 180 000', 'taux_marge': '30', 'preavis_retenu_mois': '6',
                                               'preavis_accorde_mois': '2', 'investissements': '5000'})
        self.assertEqual((r['resultats']['ca_moyen'], r['resultats']['perte'], r['resultats']['total']),
                         (Decimal('150000.00'), Decimal('15000.00'), Decimal('20000.00')))
        r = MT.CALCULS['budget_famille']({'budget': 'Mme DURAND ; 2 800 ; 1 900\nM. MARTIN ; 3 100 ; 2 000\nMme DURAND ; 200 ; 0'})
        self.assertEqual(r['resultats'], {'Mme DURAND': Decimal('1100.00'), 'M. MARTIN': Decimal('1100.00')})
        self.assertEqual(r['totaux'][-1][1], MT.A_RENSEIGNER)   # la contribution n'est jamais calculée


# ================================================================================================ 4. de bout en bout (les vingt)
FICTIF = {
    'repartition_avant': 'DURAND ; 600\nZORVAL ; 400', 'titres_avant': '1000', 'nb_titres_operation': '250', 'entrant': 'Mme MARTIN', 'cedant': 'DURAND',
    'capital_avant': '10000',
    'desordres': 'Infiltration en toiture ; PV de reception ; Couvreur KERVILAC ; Reprise de la toiture ; Déclaration à faire\n'
                 'Fissure du mur ; Photo fissure ; Maçon ZORVAL ; Reprise ; Devis demandé',
    'ca_annuels': '2024 ; 120 000\n2025 ; 180 000', 'budget': 'Mme DURAND ; 2 800 ; 1 900\nM. MARTIN ; 3 100 ; 2 000', 'enfants': 'Léa, 8 ans',
    'infractions': 'Vol simple ; texte à vérifier ; 02/03/2026', 'elements': 'Témoignage ZORVAL ; à charge ; élément matériel ; D1',
    'exigences': 'Attestation d’assurance ; attestation de l’année ; Article 5 du règlement ; à fournir', 'dommages': 'Frais médicaux ; 1 200 ; Facture pharmacie',
    'classes': '9 ; Logiciels téléchargeables\n42 ; Services informatiques',
    'contributions': 'Module de facturation ; M. DURAND ; fondateur ; cession à signer ; aucune ; acte de cession',
    'positions': 'Responsabilité ; plafond annuel du prix ; plafond semestriel ; oui',
    'traitements': 'Paie ; gestion de la paie ; obligation légale ; identité et salaire ; durée légale à vérifier ; expert-comptable',
    'plan': 'Mettre à jour le registre ; Mme DURAND ; 2027-01-15 ; Registre', 'analyse_chefs': 'Chef A ; motif fictif ; PV de reception ; texte à vérifier',
    'postes': 'Souffrances endurées ; 8 000 ; 1 000 ; 500', 'demandes': 'Indemnité de licenciement ; code du travail ; Contrat ; voir calculs ; contestée',
    'parcelles': 'ZA 12 ; Valbrune ; 12,5 ; bail rural ; M. MARTIN', 'indices_suivants': 'T1 2026 ; 126', 'indice_base': '120',
    'date_entree': '2015-03-01', 'date_sortie': '2025-09-15', 'preavis_mois': '2', 'decision': 'Relaxe partielle (fictif)',
    'incident_faits': 'Accès non autorisé fictif le 02/03/2026', 'fondement': 'Vie privée et familiale (fictif)',
}
CHEFS = {'fiscal_rectification': 'TVA ; 10 000 ; 25 ; 10 ; 2 500', 'urssaf_redressement': 'Avantages en nature ; 5 000 ; 3 000'}
PV = 'PROCÈS-VERBAL DE RÉCEPTION\nRéception prononcée le 12/03/2026 avec réserves.\nLevée des réserves prévue le 1er avril 2026.'


class BoutEnBout(tmm.Base):
    def lancer_modele(self, ident, documents=(), **plus):
        for nom, texte in documents:
            self.nc.add(DOSSIER + '/10_Pieces/' + nom, texte.encode('utf-8'))
        return self.lancer(ident, documents=[DOSSIER + '/10_Pieces/' + nom for nom, _t in documents], **plus)

    def valeur(self, q, ident):
        if q['champ'] == 'chefs':
            return CHEFS[ident]
        if q['champ'] in FICTIF and q['type'] != 'choix':
            return FICTIF[q['champ']]
        return {'texte': 'Élément fictif KERVILAC', 'montant': '1000', 'date': '2026-03-02', 'booleen': False}.get(q['type']) if q['type'] != 'choix' else q['options'][0]

    def completer_tout(self, c, ident, forcer=None):
        forcer = dict(forcer or {})
        for _tour in range(8):
            qs = [q for q in c['modele120']['manque']['questions'] if q['indispensable'] or q['champ'] in forcer]
            if not qs:
                break
            c = self.repondre(c, {q['champ']: forcer.pop(q['champ'], self.valeur(q, ident)) for q in qs})
        return c

    def travaux(self, c):
        return {t['id']: t for t in c['modele120']['travaux']}

    def test_les_vingt_modeles_jusqu_aux_travaux_prets(self):
        appends = len([x for x in FakeIMAP.log if x[0] == 'APPEND'])
        for ident in IDS:
            with self.subTest(modele=ident):
                c = self.lancer_modele(ident, [('PV de reception %s.txt' % ident[:12], PV)])
                self.assertEqual(c['modele120']['modele']['statut_libelle'], 'Expérimental')
                c = self.completer_tout(c, ident)
                v = c['modele120']
                self.assertEqual(v['etat'], 'a_valider', (ident, [(x['id'], x['etat'], x['message']) for x in v['etapes']]))
                self.assertEqual(v['prochaine']['code'], 'valider')
                for spec in MM.MODELES[ident]['livrables']:
                    t = self.travaux(c).get(spec['id'])
                    if spec['indispensable'] and t is not None:
                        self.assertEqual(t['etat'], 'pret', (ident, spec['id']))
                m = self.mission(c)
                for lid, l in m['livrables'].items():
                    self.assertEqual(MM._sha(self.nc.files[l['chemin']]), l['sha256'], (ident, lid))
                    self.assertIn('/90_AxiorHub_Brouillons/', l['chemin'])
                self.assertFalse(v['envoye'])
                self.assertTrue(any('Index' in t['libelle'] for t in v['travaux']))
                # validation par l'avocat : empreinte affichée, rien d'envoyé
                ok = MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], v['empreinte'])
                self.assertEqual(ok['modele120']['etat'], 'validee')
        self.assertEqual(len([x for x in FakeIMAP.log if x[0] == 'APPEND']), appends)   # aucune messagerie touchée

    def test_index_cotes_dates_et_preuves_rattachees(self):
        c = self.lancer_modele('immobilier_desordres', [('PV de reception.txt', PV), ('Photo fissure.txt', 'Photo prise le 03/04/2026.')])
        c = self.completer_tout(c, 'immobilier_desordres', {'desordres': FICTIF['desordres'] + '\nHumidité ; Rapport inexistant ; ZORVAL ; ; '})
        m = self.mission(c)
        index = self.nc.files[m['livrables']['index']['chemin']].decode('utf-8')
        self.assertIn('| D1 | PV de reception.txt | Réception et réserves | 3 ligne(s) |', index)
        self.assertIn('| 12 mars 2026 | D1 | l. 2 | Réception prononcée le 12/03/2026 avec réserves. |', index)
        self.assertIn('| 1er avril 2026 | D1 | l. 3 |', index)
        self.assertIn('| 3 avril 2026 | D2 | l. 1 |', index)
        self.assertIn('Attestation d’assurance', index)                      # document attendu absent, signalé
        tableau = self.nc.files[m['livrables']['tableau_desordres']['chemin']].decode('utf-8')
        self.assertIn('PV de reception.txt (D1)', tableau)
        self.assertIn('Photo fissure.txt (D2)', tableau)
        self.assertIn('Rapport inexistant — pièce non retrouvée parmi les documents choisis', tableau)
        reste = c['modele120']['reste_a_verifier']
        self.assertTrue(any('Document attendu non fourni : Attestation d’assurance' in r for r in reste))
        self.assertTrue(any('preuve(s) à rattacher' in r for r in reste))
        self.assertTrue(any('à vérifier' in r for r in reste))

    def test_capital_calcule_puis_hypothese_modifiee_refait_le_tableau(self):
        c = self.lancer_modele('societes_entree_associe')
        c = self.completer_tout(c, 'societes_entree_associe', {'operation': 'Augmentation de capital (souscription)', 'prix_unitaire': '20'})
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        m = self.mission(c)
        avant = m['livrables']['capital']
        md = self.nc.files[avant['chemin']].decode('utf-8')
        self.assertIn('| Capital social après l’opération | 12 500,00 € |', md)
        self.assertIn('| Prime d’émission totale | 2 500,00 € |', md)
        self.assertIn('| Mme MARTIN | 0 | 0,00 % | 250 | 20,00 % |', md)
        tableau = {r['nature']: r['texte'] for r in self.travaux(c)['capital']['tableau']}
        self.assertEqual(tableau['Capital social après l’opération'], '12 500,00 €')
        ok = MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], c['modele120']['empreinte'])
        self.assertEqual(ok['modele120']['etat'], 'validee')
        # l'avocat modifie une hypothèse : le tableau est refait (nouveau fichier, l'ancien reste), la validation est à renouveler
        c = self.repondre(ok, {'prix_unitaire': '30'})
        m2 = self.mission(c)
        apres = m2['livrables']['capital']
        self.assertNotEqual(apres['sha256'], avant['sha256'])
        self.assertNotEqual(apres['chemin'], avant['chemin'])
        self.assertIn(avant['chemin'], self.nc.files)
        self.assertIn('| Prime d’émission totale | 5 000,00 € |', self.nc.files[apres['chemin']].decode('utf-8'))
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        # rejouer sans changement : rien n'est réécrit
        ecritures = len(self.nc.ecritures)
        MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
        self.assertEqual(len(self.nc.ecritures), ecritures)

    def test_prudhommes_cellules_a_renseigner_sans_valeur_supposee(self):
        c = self.lancer_modele('travail_prudhommes')
        c = self.completer_tout(c, 'travail_prudhommes', {'salaire_reference': '3000', 'preavis_effectue': 'Préavis non exécuté ni payé',
                                                                 'preavis_mois': '2'})
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        md = self.nc.files[self.mission(c)['livrables']['calculs']['chemin']].decode('utf-8')
        self.assertIn('| Ancienneté | 126 mois entiers |', md)
        self.assertIn('| Indemnité de licenciement | Salaire × (années × fraction) | à renseigner par l’avocat |', md)
        self.assertIn('| Indemnité compensatrice de préavis | 3 000,00 € × 2,00 mois | 6 000,00 € |', md)
        self.assertTrue(any('à renseigner par l’avocat' in r for r in c['modele120']['reste_a_verifier']))

    def test_ia_en_pause_les_etapes_de_base_aboutissent(self):
        self.desk.setting('missions567:pause', True)
        c = self.lancer_modele('travail_prudhommes')
        c = self.completer_tout(c, 'travail_prudhommes')
        etapes = {x['id']: x['etat'] for x in c['modele120']['etapes']}
        self.assertEqual(etapes['requete'], 'ia_en_pause')
        self.assertEqual(etapes['calculs'], 'fait')
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        self.desk.setting('missions567:pause', False)
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
        self.assertEqual({x['id']: x['etat'] for x in c['modele120']['etapes']}['requete'], 'fait')
        docx = self.nc.files[self.mission(c)['livrables']['requete']['chemin']]
        self.assertIn('rien n’est rédigé d’office', ' '.join(MM._texte_docx(docx)))

    def test_condition_modifiee_reactive_l_etape(self):
        c = self.lancer_modele('marches_publics')
        c = self.completer_tout(c, 'marches_publics', {'phase': 'Candidature et offre'})
        etapes = {x['id']: x['etat'] for x in c['modele120']['etapes']}
        self.assertEqual((etapes['rejet'], etapes['execution']), ('sans_objet', 'sans_objet'))
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        c = self.repondre(c, {'phase': 'Rejet reçu'})
        self.assertEqual({x['id']: x['etat'] for x in c['modele120']['etapes']}['rejet'], 'a_completer')
        self.assertEqual(c['modele120']['etat'], 'a_completer')
        c = self.repondre(c, {'contrat_signe': 'Contrat non encore signé'})
        etapes = {x['id']: x['etat'] for x in c['modele120']['etapes']}
        self.assertEqual(etapes['rejet'], 'fait')
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        note = ' '.join(MM._texte_docx(self.nc.files[self.mission(c)['livrables']['rejet']['chemin']]))
        self.assertIn('recours précontractuel', note)

    def test_echeance_jamais_calculee(self):
        c = self.lancer_modele('etrangers_sejour')
        c = self.completer_tout(c, 'etrangers_sejour', {'decision_type': 'Refus de séjour avec obligation de quitter le territoire'})
        m = self.mission(c)
        self.assertEqual(m['prochaine']['echeance'], '')
        self.assertTrue(any('Aucune échéance inscrite' in r for r in c['modele120']['reste_a_verifier']))
        note = ' '.join(MM._texte_docx(self.nc.files[m['livrables']['urgence']['chemin']]))
        self.assertIn('Aucun délai générique', note)
        self.assertIn('Mesure d’éloignement', note)
        self.assertNotIn('Refus de séjour sans éloignement', note)
        c = self.repondre(c, {'echeance_verifiee': '2027-01-20'})
        self.assertEqual(self.mission(c)['prochaine']['echeance'], '2027-01-20')

    def test_ambiguite_depuis_l_assistant_une_question_aucune_mission(self):
        avant = self.desk.db.execute('SELECT COUNT(*) FROM modeles_mission56120').fetchone()[0]
        out = MM.depuis_assistant(self.desk, {'instruction': 'Lance la mission guidée sur le bail de M. DURAND', 'request_key': self.cle(), 'matter': MID},
                                  AVOCAT[0], AVOCAT[1])
        self.assertEqual(out['kind'], 'question')
        self.assertIn(MM.MESSAGES['modele_ambigu'], out['result']['text'])
        self.assertIn('Baux commerciaux : renouvellement et loyer', out['result']['text'])
        self.assertIn('Rural : transmission d’exploitation et bail rural', out['result']['text'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM modeles_mission56120').fetchone()[0], avant)
        c = MM.depuis_assistant(self.desk, {'instruction': MT.INSTRUCTIONS_TYPES['bail_commercial_loyer'], 'request_key': self.cle(), 'matter': MID},
                                AVOCAT[0], AVOCAT[1])
        self.assertEqual((c['kind'], c['modele120']['modele']['id']), (MM.KIND, 'bail_commercial_loyer'))

    def test_fiche_du_dossier_et_produire_proposent_les_vingt(self):
        html = MM.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT[0], AVOCAT[1])
        for ident in IDS:
            self.assertIn('data-mm120-lancer="%s"' % ident, html)
        self.assertIn('Modèles expérimentaux (20)', html)
        self.assertGreaterEqual(html.count('mm120-badge'), 20)
        produire = MM.section_produire('/p', MID)
        for ident in IDS + ['prospect', 'conseil', 'contentieux']:
            self.assertIn('data-mm120-lancer="%s"' % ident, produire)
        self.assertGreaterEqual(produire.count('Expérimental'), 20)

    def test_document_illisible_signale_jamais_devine(self):
        c = self.lancer_modele('penal_defense', [('Scelle 1.bin', 'octets')])
        idx = self.nc.files[self.mission(c)['livrables']['index']['chemin']].decode('utf-8')
        self.assertIn('| D1 | Scelle 1.bin | Non lu |', idx)
        self.assertTrue(any('Documents non lus' in r for r in c['modele120']['reste_a_verifier']))

    def test_refus_lisible_pour_un_calcul_inconnu(self):
        m = json.loads(json.dumps(MT.FONDS))
        m.update(id='essai_calcul_inconnu', libelle='Essai')
        for x in m['etapes']:
            if x['id'] == 'ventilation_prix':
                x['parametres']['calcul'] = 'inexistant'
        MM.declarer(m)
        self.addCleanup(MM.MODELES.pop, 'essai_calcul_inconnu', None)
        c = self.lancer('essai_calcul_inconnu')
        e = next(x for x in c['modele120']['etapes'] if x['id'] == 'ventilation_prix')
        self.assertEqual((e['etat'], e['message']), ('bloque', MT.MESSAGES['calcul_inconnu']))
        with self.assertRaises(Stop):
            MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], c['modele120']['empreinte'])


if __name__ == '__main__':
    unittest.main()

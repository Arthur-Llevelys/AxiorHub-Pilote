"""5.6.126 (lot AS) : choix automatique des compétences des packs fournis (MikeOSS, licence MIT).

Recette du cahier 5.6.126 : vingt demandes fictives (NDA, DPA, RGPD, AI Act, bail, pacte, crédit…) → la compétence attendue est retenue ;
dossier français → aucune compétence d'un droit étranger ; pack désactivé → rien ; une compétence fournie ne passe jamais devant une
compétence du cabinet sur la même tâche ; demande de rédaction → jamais une compétence de revue (et l'inverse) ; deux compétences de pack à
égalité → aucune choisie d'office. Données fictives, aucun modèle ni réseau.
"""
import json
from pathlib import Path
import unittest

from agent import competences5632 as c32, competences5643 as c43, packs_competences56126 as P
from test_v56117_revue import Base as RevueBase, DURAND

RACINE = Path(__file__).resolve().parents[1] / 'resources' / 'skills'
G, R, A = 'builtin.mike.general.', 'builtin.mike.eu_gdpr.', 'builtin.mike.eu_ai_governance.'
DEMANDES = (
    ('Relis ce NDA reçu du partenaire avant signature', G + 'nda_review'),
    ('Rédige un DPA côté prestataire pour ce client SaaS', G + 'dpa_draft'),
    ('Relis le DPA envoyé par le client et dis-moi ce qui ne va pas', G + 'dpa_review'),
    ('Prépare une AIPD pour la géolocalisation des véhicules des salariés', R + 'gdpr_dpia'),
    ('Le client a subi une violation de données personnelles : prépare la notification à la CNIL', R + 'gdpr_breach_notification'),
    ('Un ancien salarié exerce son droit d’accès au titre du RGPD : prépare la réponse', R + 'gdpr_data_subject_requests'),
    ('Mets à jour le registre des activités de traitement de la société', R + 'gdpr_records_of_processing'),
    ('Ce logiciel de tri des CV est-il un système d’IA à haut risque au sens de l’AI Act ?', A + 'eu_ai_act_triage'),
    ('Notre client, opérateur de santé, est-il concerné par la directive NIS2 ?', A + 'nis2_compliance_triage'),
    ('Relis ce bail commercial avant la signature du preneur', G + 'commercial_lease_review'),
    ('Analyse le pacte d’associés de la SAS et les risques pour le minoritaire', G + 'shareholder_agreement_review'),
    ('Relis le contrat de crédit proposé par la banque', G + 'credit_agreement_review'),
    ('Revois le contrat de travail du directeur commercial', G + 'employment_agreement_review'),
    ('Examine l’acte de cautionnement signé par le dirigeant', G + 'guarantee_agreement_review'),
    ('Relis le contrat d’infogérance avec le prestataire informatique', G + 'bpo_agreement_review'),
    ('Rédige un projet de MSA côté prestataire', G + 'msa_draft'),
    ('Joue l’avocat adverse et attaque notre argumentation', 'builtin.mike.legal_verification.opposing_counsel_attack'),
    ('Dresse un tableau de revue des NDA du dossier', G + 'nda_tabular_review'),
    ('Prépare l’issues list de la négociation après la dernière version', G + 'issues_list_draft'),
    ('Vérifie les conditions préalables du financement et dresse la CP checklist', G + 'cp_checklist_draft'),
)


def manifeste(sid):
    for d in P.dossiers():
        m = json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8'))
        if m['id'] == sid:
            return m
    raise KeyError(sid)


class Table(unittest.TestCase):
    def test_chaque_competence_a_situations_mots_cles_et_action(self):
        for d in P.dossiers():
            m = json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8'))
            self.assertTrue(2 <= len(m['situations']) <= 3, d)
            self.assertTrue(4 <= len(m['auto_select_tags']) <= 10, d)
            self.assertIn(m['mike']['action'], ('revue', 'redaction', 'autre'), d)
            self.assertTrue(all(len(P.declencheurs({'auto_select_tags': [t]})) == 1 for t in m['auto_select_tags']), d)

    def test_aucun_mot_cle_generique(self):
        generiques = {'contrat', 'revue', 'analyse', 'document', 'accord', 'clause', 'juridique', 'avocat', 'rediger', 'relire', 'tableau', 'droit',
                      'loi', 'modele', 'comparer'}
        for d in P.dossiers():
            m = json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8'))
            self.assertFalse(generiques & set(P.declencheurs(m)), d)

    def test_competence_etrangere_toujours_marquee_par_son_droit(self):
        """Une expression française d'une compétence étrangère nomme son pays ou sa loi : un dossier français ne la déclenche pas par erreur
        quand l'avocat change le droit du dossier."""
        for d in P.dossiers():
            m = json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8'))
            if m['jurisdictions']:
                self.assertNotIn('bail commercial', P.declencheurs(m), d)
                self.assertNotIn('contrat de travail', P.declencheurs(m), d)


class Choix(RevueBase):
    def setUp(self):
        super().setUp()
        c32.ensure_builtin(self.d)
        for cle in ('general', 'eu-gdpr', 'eu-ai-governance', 'legal-verification', 'finnish-law'):
            P.activer(self.d, DURAND[0], 'avocat', cle, True)

    def choix(self, texte, droit='FR'):
        return [x['id'] for x in c32.resolve(self.d, texte, DURAND[0], auto=True, droit=droit)]

    def test_vingt_demandes_fictives(self):
        manques = []
        for texte, attendu in DEMANDES:
            obtenu = [i for i in self.choix(texte) if P.est_du_pack(i)]   # les méthodes fournies historiques (RGPD…) peuvent précéder
            if obtenu != [attendu]:
                manques.append((texte, attendu, obtenu))
        self.assertEqual(manques, [])

    def test_raison_dite_avec_le_pack(self):
        sel = c32.resolve(self.d, DEMANDES[0][0], DURAND[0], auto=True, droit='FR')
        self.assertIn('Compétence fournie', sel[0]['reason'])
        self.assertIn('nda', sel[0]['reason'])

    def test_dossier_francais_jamais_une_competence_etrangere(self):
        texte = 'Rédige le bail commercial finlandais (liikehuoneiston vuokrasopimus) du local de Turku'
        self.assertFalse([i for i in self.choix(texte) if '.finnish_law.' in i])
        sous_fi = self.choix(texte, 'FI')
        self.assertEqual(len(sous_fi), 1)
        self.assertIn('.finnish_law.', sous_fi[0])

    def test_pack_desactive_rien(self):
        P.activer(self.d, DURAND[0], 'avocat', 'general', False)
        self.assertEqual(self.choix(DEMANDES[0][0]), [])
        self.assertEqual(self.choix(DEMANDES[3][0]), [R + 'gdpr_dpia'])     # les autres packs restent actifs

    def test_mode_automatique_coupe_rien(self):
        self.assertEqual(c32.resolve(self.d, DEMANDES[0][0], DURAND[0], auto=False, droit='FR'), [])

    def test_redaction_jamais_une_revue(self):
        self.assertNotIn(G + 'nda_review', self.choix('Rédige un NDA unilatéral pour la présentation du projet'))
        self.assertNotIn(G + 'dpa_draft', self.choix('Relis ce DPA'))

    def test_egalite_aucune_choisie(self):
        demande = 'Relis ce NDA et ce DPA'
        self.assertEqual(self.choix(demande), [])

    def test_sans_mot_cle_rien(self):
        self.assertEqual(self.choix('Prépare le courrier de relance des honoraires'), [])
        self.assertEqual(self.choix(''), [])

    def test_competence_du_cabinet_d_abord(self):
        cree = c32.create(self.d, DURAND[0], {'nom': 'Relecture NDA du cabinet', 'objectif': 'Relire un accord de confidentialité selon nos positions',
                                              'situations': 'accord de confidentialité\nNDA', 'etapes': 'Lire.\nCommenter.', 'resultat': 'Tableau',
                                              'controles': 'Positions du cabinet', 'exemples': '', 'limites': ''}, scope='cabinet')
        c32.set_enabled(self.d, DURAND[0], cree['id'], True)
        sel = self.choix(DEMANDES[0][0])
        self.assertEqual(sel[0], cree['id'])                     # le cabinet d'abord
        self.assertEqual(sel[1:], [G + 'nda_review'])             # la compétence fournie ensuite, s'il reste une place
        choisies = [x['id'] for x in c43.select(self.d, DEMANDES[0][0], '', DURAND[0])]
        self.assertIn(cree['id'], choisies)
        self.assertNotIn(G + 'nda_review', choisies)             # une seule spécialisation : celle du cabinet

    def test_jamais_methode_de_phase(self):
        for sid in (G + 'nda_review', R + 'gdpr_dpia'):
            self.assertEqual(c43.skill_phases(manifeste(sid)), [])

    def test_choix_dans_select_sans_competence_du_cabinet(self):
        choisies = [x['id'] for x in c43.select(self.d, DEMANDES[1][0], '', DURAND[0])]
        self.assertIn(G + 'dpa_draft', choisies)


if __name__ == '__main__':
    unittest.main()

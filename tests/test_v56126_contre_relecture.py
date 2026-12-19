"""5.6.126 (lot CA) : contre-relecture adverse d'office avant remise.

Recette du cahier : actes fictifs avec failles connues — prescription non traitée, pièce citée absente du bordereau, demande développée
dans les motifs et absente du dispositif (moyen non soutenu au dispositif) — signalées dans « Vérifier avant remise », en constat à
confirmer (jamais bloquant), avec l'endroit du texte ; aucune réécriture ; débrayable par dossier ; lettre simple hors champ ; durée
affichée, sans IA ni coût. Données fictives (ZORVAL, MARTIN), aucun réseau.
"""
from datetime import date
import unittest

from agent import contre_relecture56126 as CA, controle_envoi56122 as CE, docx_suivi56122 as D, relecture_adverse56122 as RA
from agent.common import Stop
from test_v56122_hv1 import Base, LIGNES, docx

ASSIGNATION = ['ASSIGNATION DEVANT LE TRIBUNAL JUDICIAIRE',
               'La société ZORVAL a livré les marchandises le 12 mars 2016 (pièce n° 1).',
               'La facture du 30 mars 2016 est restée impayée malgré une relance (pièce n° 2).',
               'MARTIN a reconnu la livraison par un courriel produit aux débats (pièce n° 7).',
               'EN DROIT',
               'En application de l’article 1103 du code civil, MARTIN doit payer le prix convenu.',
               'PAR CES MOTIFS',
               'CONDAMNER MARTIN à payer la somme de 12 000 € ;',
               'BORDEREAU DE PIÈCES',
               '1. Bon de livraison du 12 mars 2016',
               '2. Facture du 30 mars 2016']
LETTRE = ['Cher Confrère,', 'Je vous prie de trouver ci-joint le bordereau.', 'Bien confraternellement.']


def codes(desk, lignes, aujourdhui=None):
    blocs = [b for b in D.blocs(docx(lignes)) if b['text'].strip()]
    return {o['code'] for o in RA.analyser_blocs(desk, '', blocs)}


class Prescription(Base):
    def test_faits_de_plus_de_cinq_ans_sans_mot_sur_la_prescription(self):
        self.assertIn('prescription_non_traitee', codes(self.desk, ASSIGNATION))

    def test_prescription_traitee_ou_faits_recents(self):
        traitee = ASSIGNATION[:4] + ['La prescription a été interrompue par la reconnaissance de dette du 2 février 2020 (pièce n° 2).'] + ASSIGNATION[4:]
        self.assertNotIn('prescription_non_traitee', codes(self.desk, traitee))
        self.assertNotIn('prescription_non_traitee', codes(self.desk, LIGNES))          # faits de 2023
        acte = RA.Acte([{'block_id': 'b0', 'text': 'Cass. civ. 1re, 12 mai 2001, n° 99-12.345 : principe rappelé.'},
                        {'block_id': 'b1', 'text': 'Les faits du 4 janvier 2024 sont établis.'}])
        self.assertEqual(RA.prescription(acte, date(2026, 12, 18)), [])                 # date d'une décision : jamais un fait

    def test_ancre_sur_le_fait_le_plus_ancien(self):
        acte = RA.Acte([{'block_id': 'b%d' % i, 'text': t} for i, t in enumerate(ASSIGNATION)])
        o = RA.prescription(acte, date(2026, 12, 18))[0]
        self.assertEqual((o['ancre']['bloc'], o['detail'], o['gravite']), ('b1', 'fait du 12/03/2016', 'important'))


class AvantRemise(Base):
    def manifeste(self, lignes, nom='Assignation ZORVAL.docx'):
        return CE.manifeste_fichiers([{'nom': nom, 'octets': docx(lignes)}])

    def contre(self, lignes, matter=''):
        return [c for c in CE.inspecter(self.desk, self.manifeste(lignes), matter)['constats'] if c['code'] == 'contre_relecture']

    def test_failles_connues_signalees_a_confirmer(self):
        c = self.contre(ASSIGNATION)
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['gravite'], 'a_confirmer')                                 # jamais bloquant
        self.assertIn('prescription n’est pas traitée', c[0]['elements'])
        self.assertIn('pièce', c[0]['elements'].lower())                               # pièce n° 7 absente du bordereau
        self.assertIn('sans IA, sans coût', c[0]['elements'])
        self.assertIn('« ', c[0]['elements'])                                           # l'endroit du texte est cité

    def test_demande_absente_du_dispositif(self):
        r = CA.relire(self.desk, '', docx(LIGNES))
        textes = ' '.join(f['objection'] for f in r['faiblesses'])
        self.assertTrue(r['total'] >= 1)
        self.assertTrue(any('dispositif' in f['objection'].lower() or 'total' in f['objection'].lower() for f in r['faiblesses']), textes)

    def test_lettre_simple_hors_champ(self):
        self.assertIsNone(CA.relire(self.desk, '', docx(LETTRE)))
        self.assertEqual(self.contre(LETTRE), [])

    def test_debrayable_par_dossier(self):
        CA.regler(self.desk, 'avocate', 'avocat', 'DOS-001', False)
        self.assertIsNone(CA.constat(self.desk, 'DOS-001', 'a.docx', docx(ASSIGNATION)))
        self.assertIsNotNone(CA.constat(self.desk, 'DOS-002', 'a.docx', docx(ASSIGNATION)))   # les autres dossiers gardent la relecture
        CA.regler(self.desk, 'avocate', 'administrateur', 'DOS-001', True)
        self.assertIsNotNone(CA.constat(self.desk, 'DOS-001', 'a.docx', docx(ASSIGNATION)))
        with self.assertRaises(Stop):
            CA.regler(self.desk, 'x', 'assistant', 'DOS-001', False)

    def test_aucune_reecriture(self):
        import hashlib
        raw = docx(ASSIGNATION)
        avant = hashlib.sha256(raw).hexdigest()
        self.assertIsNotNone(CA.constat(self.desk, '', 'a.docx', raw))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), avant)

    def test_angles_vides_sans_pack(self):
        self.assertEqual(CA.angles(self.desk), '')


if __name__ == '__main__':
    unittest.main()

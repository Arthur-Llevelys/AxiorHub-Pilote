"""5.6.124 (audit B123-12 ; décision de l'avocat du 17 décembre 2026 : « Pseudonymiser et envoyer », la recherche juridique n'est jamais
empêchée). Une requête vers une base de droit public part PSEUDONYMISÉE : noms connus ou non, montants, IBAN, numéros, dates précises
remplacés par des marqueurs ; les références juridiques (articles, décisions, dates des lois et des arrêts) restent.

Aucun réseau. Données fictives : QUENTRAVEL, BRIVONAX (noms inconnus du cabinet de test), DOS-001."""
import unittest
from unittest.mock import patch

import test_v56123_local_strict_juridique as L
from agent import requete_pseudo56124 as R, selection_sources5697 as S

FAITS = 'M. Quentravel a signé un bail commercial le 3 mars 2024 pour 12 000 € avec la société Brivonax ; déplafonnement ?'


class Pseudonymisation(unittest.TestCase):
    def test_noms_montants_dates_iban_masques(self):
        out = R.pseudonymiser({}, FAITS)
        self.assertEqual(out['requete'], 'M. [PERSONNE] a signé un bail commercial le [DATE] pour [MONTANT] avec la société [PERSONNE] ; déplafonnement ?')
        self.assertEqual(out['masques'], {'PERSONNE': 2, 'DATE': 1, 'MONTANT': 1})
        self.assertEqual(R.mention(out['masques']), 'Masqués avant l’envoi : 2 noms, 1 date, 1 montant.')
        out = R.pseudonymiser({}, 'BRIVONAX contre QUENTRAVEL, CA Lyon, IBAN FR76 3000 6000 0112 3456 7890 189, 3 500,50 euros')
        for interdit in ('BRIVONAX', 'QUENTRAVEL', 'FR76', '3 500'):
            self.assertNotIn(interdit, out['requete'])
        self.assertIn('CA Lyon', out['requete'])
        self.assertIn('IBAN [IBAN]', out['requete'])

    def test_references_juridiques_gardees(self):
        for texte in ("Délai de prescription de l'action en responsabilité contractuelle (article 2224 du code civil)",
                      'Cass. civ. 1re, 12 mai 2021, n° 19-23.456 : clause abusive, loi du 6 juillet 1989, CJUE, RGPD, TVA'):
            with self.subTest(texte=texte):
                out = R.pseudonymiser({}, texte)
                self.assertEqual((out['requete'], out['masques']), (texte, {}))

    def test_jamais_d_exception(self):
        for texte in ('', None, 'x' * 5000, '[PERSONNE_1] et [MONTANT]'):
            R.pseudonymiser({}, texte)


class EnvoiJamaisBloque(L.Base):
    def test_local_strict_la_requete_pseudonymisee_part(self):
        self.politique()
        requete, masques = S.requete_sortante(self.desk, FAITS)
        self.assertNotIn('Quentravel', requete)
        self.assertEqual(S.motif_juridique(self.desk, requete, 'openlegi'), '')      # rien ne bloque la requête pseudonymisée
        self.assertTrue(masques)

    def test_recherche_juridique_preparee_avec_la_requete_pseudonymisee(self):
        from agent import legal_research
        self.politique()
        prepare = legal_research.prepare_research_query(self.desk, {'question': FAITS, 'providers': ['openlegi']})
        for interdit in ('Quentravel', 'Brivonax', '12 000', '3 mars 2024'):
            self.assertNotIn(interdit, prepare['anonymized_query'])
        types = {r['type'] for r in prepare['redaction_report']}
        self.assertTrue({'pseudonymisation_montant', 'pseudonymisation_date', 'pseudonymisation_personne'} <= types, types)

    def test_pistes_avant_reponse_envoient_la_requete_pseudonymisee_et_le_disent(self):
        from agent import connexions5652
        self.politique(mode='hybride')
        envoye = []

        def appeler(desk, owner, role, tool, params):
            envoye.append(params['query'])
            return {'source': 'faux', 'resultat': {'resultats': []}}
        with patch.object(connexions5652, '_connections_for', lambda *a: [object()]), patch.object(connexions5652, 'call_tool', appeler):
            leads, rapports = connexions5652.legal_leads(self.desk, FAITS)
        self.assertEqual(len(envoye), 3)                                            # les trois outils interrogés : rien n'est bloqué
        for q in envoye:
            self.assertNotIn('Quentravel', q)
            self.assertNotIn('12 000', q)
        for r in rapports:
            self.assertIn('Masqués avant l’envoi', r.get('masques', ''))


if __name__ == '__main__':
    unittest.main()

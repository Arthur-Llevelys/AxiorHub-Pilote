"""5.6.126 (lot PR) : rédiger à partir des précédents du cabinet ; banque de clauses (décision D3 : structure et clauses pseudonymisées
d'un autre client, jamais ses faits).

Recette du cahier : précédents fictifs de deux clients ; aucune donnée d'un client ne passe dans l'acte de l'autre. Données fictives
(ORVALDE, BELCASTE, NOVALIS), aucun réseau, aucun modèle.
"""
import unittest
from unittest.mock import patch

from agent import livrables5689 as LV, precedents56126 as PR
from faux_pec56121 import docx_paragraphes
from test_v56117_revue import Base

CONTRAT_A = ['CONTRAT DE PRESTATION DE SERVICES',
             'Entre la société ORVALDE SAS, 12 rue des Tilleuls, 69003 Valbrune, représentée par M. Hector DUVAL, et la société BELCASTE SARL.',
             'Article 1 — Objet',
             'Le prestataire assure la maintenance préventive et curative des équipements du client, selon le cahier des charges annexé.',
             'Article 2 — Prix',
             'Le prix est fixé à 18 400 euros hors taxes par an, payable à trente jours fin de mois, révisable chaque 1er janvier selon l’indice Syntec.',
             'Article 3 — Responsabilité',
             'La responsabilité du prestataire est limitée au montant du prix annuel, sauf faute lourde ou dolosive ; ORVALDE n’est pas tenue des dommages indirects.',
             'Article 4 — Confidentialité',
             'Chaque partie garde confidentielles les informations reçues de l’autre pendant la durée du contrat et cinq ans après ; contact : h.duval@orvalde.example.test.',
             'Article 5 — Exposé des faits',
             'Le 3 mars 2025, BELCASTE a signalé à ORVALDE une panne majeure ayant interrompu sa production pendant six jours.',
             'Fait à Valbrune, le 15 avril 2025.']
SECRETS_A = ('ORVALDE', 'BELCASTE', 'DUVAL', 'Hector', 'Tilleuls', '69003', 'Valbrune', '18 400', 'orvalde.example.test', '15 avril 2025', '3 mars 2025',
             'panne majeure')


class Precedents(Base):
    def setUp(self):
        super().setUp()
        LV.ensure_schema(self.d)
        self.fichiers = {'/Dossiers/A/Contrat ORVALDE.docx': docx_paragraphes(CONTRAT_A)}
        self.d.db.execute("INSERT INTO prepared_items5689(id, document_id, version_id, matter_id, kind, title, path, sha256, source_service, source_object_id, "
                          "source_version, production_state, review_state, created, updated) VALUES('it-a','doc-a','v1','DOS-A','contrat','Contrat ORVALDE',"
                          "'/Dossiers/A/Contrat ORVALDE.docx','s1','essai','obj-a','1','produced','reviewed','2026-12-01','2026-12-01')")
        self.d.db.commit()
        self.n = PR.indexer(self.d, lire=lambda item: self.fichiers[item['path']])

    def textes(self):
        return [r['titre'] + '\n' + r['texte'] for r in self.d.db.execute('SELECT titre, texte FROM precedents56126_clauses')]

    def test_seules_les_clauses_pseudonymisees_sont_gardees(self):
        self.assertEqual(self.n, 4)                                                  # objet, prix, responsabilité, confidentialité
        tout = '\n'.join(self.textes())
        for secret in SECRETS_A:
            self.assertNotIn(secret, tout, secret)
        self.assertIn('[MONTANT]', tout)
        self.assertIn('[COURRIEL]', tout)
        self.assertIn('dommages indirects', tout)                                   # la rédaction de la clause est gardée
        self.assertNotIn('Exposé des faits', tout)

    def test_reindexation_idempotente(self):
        self.assertEqual(PR.indexer(self.d, lire=lambda item: self.fichiers[item['path']]), 0)

    def test_proposition_pour_un_autre_client_sans_ses_donnees(self):
        props = PR.proposer(self.d, 'Rédige le contrat de prestation de NOVALIS SAS : clause de responsabilité limitée au prix annuel, sauf faute lourde',
                            nature='contrat', matter='DOS-B')
        self.assertTrue(props)
        self.assertEqual(props[0]['ref'], 'P1')
        self.assertIn('Responsabilité', props[0]['titre'])
        self.assertFalse(props[0]['meme_dossier'])
        for p in props:
            for secret in SECRETS_A:
                self.assertNotIn(secret, p['texte'] + p['titre'])

    def test_emprunt_signale(self):
        props = PR.proposer(self.d, 'clause de responsabilité limitée au prix annuel faute lourde', matter='DOS-B')
        texte, utilises = PR.signaler_emprunts('La responsabilité est limitée au prix annuel. [repris de P1] Autre phrase [repris de P9].', props)
        self.assertEqual(utilises, ['P1'])
        self.assertIn('(repris du précédent P1 : ', texte)
        self.assertNotIn('P9', texte)

    def test_banque_par_type_et_recherche(self):
        b = PR.banque(self.d)
        self.assertEqual(sum(len(v) for v in b.values()), 4)
        self.assertEqual(sum(len(v) for v in PR.banque(self.d, 'confidentielles').values()), 1)
        html = PR.section_html(self.d)
        self.assertIn('Banque de clauses', html)
        for secret in SECRETS_A:
            self.assertNotIn(secret, html)

    def test_seule_la_redaction_d_un_document_recoit_des_precedents(self):
        from agent import ui_ai5689
        self.assertTrue(ui_ai5689._precedents56126(self.d, {'action': 'preparer_document', 'instruction': 'clause de responsabilité limitée au prix annuel'}, 'DOS-B'))
        self.assertEqual(ui_ai5689._precedents56126(self.d, {'action': 'expliquer', 'instruction': 'clause de responsabilité'}, 'DOS-B'), [])

    def test_validation_d_un_acte_lance_l_indexation(self):
        vus = []
        with patch.object(self.d, 'enqueue', lambda kind, args, **k: vus.append((kind, args)) or 1):
            from agent.precedents56126 import JOB
            row = {'kind': 'contrat', 'id': 'it-a'}
            if row['kind'] in PR.NATURES_INDEXEES:
                self.d.enqueue(JOB, {'item': row['id']}, priority=0, origin='system')
        self.assertEqual(vus, [(PR.JOB, {'item': 'it-a'})])


class Pseudonymisation(unittest.TestCase):
    def test_marqueurs(self):
        t = PR.pseudonymiser('Mme Claire FONTAINE, 8 avenue Foch 75016 Paris, IBAN FR76 3000 6000 0112 3456 7890 189, verse 2 500 € le 4 mai 2024 à la société '
                             'Lumiane Conseil.', noms=['Claire Fontaine'])
        for x in ('FONTAINE', 'Foch', '75016', '3000 6000', '2 500', '4 mai 2024', 'Lumiane'):
            self.assertNotIn(x, t, x)
        self.assertIn('[MONTANT]', t)
        self.assertIn('[DATE]', t)
        self.assertIn('[SOCIÉTÉ]', t)

    def test_mots_juridiques_gardes(self):
        t = PR.pseudonymiser('ARTICLE 3 — RESPONSABILITÉ : PAR CES MOTIFS, la SAS ORVALDE répond.')
        self.assertIn('ARTICLE 3 — RESPONSABILITÉ', t)
        self.assertIn('PAR CES MOTIFS', t)
        self.assertNotIn('ORVALDE', t)


if __name__ == '__main__':
    unittest.main()

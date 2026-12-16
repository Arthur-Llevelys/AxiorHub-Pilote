"""5.6.122 (lot HV, HV7 suite) : « Vérifier avant remise » raccordé aux portails, aux partages au client et aux remises directes.

Stockage local de test, faux Nextcloud OCS, aucun réseau, aucun modèle. Données fictives (DURAND, MARTIN, DOS-001, example.test).
- Portail : la confirmation (code à six chiffres) est refusée tant que le contenu exact n'est pas vérifié ; le code n'est pas consommé ;
  après validation, le même code confirme. Un contenu propre passe sans question.
- Partage au client : paquet produit seulement après vérification d'un Word portant des commentaires ; contenu propre : aucune question.
- Remise directe : refusée avant toute réservation ou copie ; après validation, la remise a lieu ; un autre fichier impose une nouvelle
  vérification.
"""
import unittest

import test_v56109_partage_client as TP
import test_v56111_envoi_portail as TE
import test_v5697_gestion as tg
from test_v56122_hv7 import docx_avec, pdf_avec
from agent import controle_envoi56122 as C, envoi_portail56111 as E, partage_client56109 as P, remises5697 as rem
from agent.common import Stop

AVOCAT = TE.AVOCAT


def valider_tout(desk, acteur, params):
    v = C.vue_inspection(desk, acteur, params)
    m, matter, ref = C._source(desk, acteur, params)
    C.valider(desk, acteur, m, matter, ref, v['empreinte'], [c['cle'] for c in v['constats'] if c['gravite'] != 'info'])
    return v


class Portail(TE.Base):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)          # le socle commun le coupe pour les essais d'avant HV7
        self.doc, self.ver, self.chemin_concl = self.livrable_fichier('Dossiers/DURAND/Conclusions propres DURAND.docx', docx_avec())
        self.chemin_piece = self.fichier_registre('Dossiers/DURAND/PIECES/Piece 1 - Contrat propre.pdf', pdf_avec())

    def test_contenu_propre_sans_question(self):
        out = self.preparer()
        self.assertEqual(E.confirmer(self.desk, AVOCAT, out['id'], out['code'])['etat'], 'confirmee')

    def test_mention_interne_refusee_puis_validee_meme_code(self):
        out = self.preparer(message='Monsieur le Président,\n\nVeuillez trouver nos conclusions. Notre plafond de négociation reste confidentiel.')
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            E.confirmer(self.desk, AVOCAT, out['id'], out['code'])
        self.assertEqual(E._envoi(self.desk, out['id'])['etat'], 'preparee')            # rien de confirmé, code intact
        v = valider_tout(self.desk, AVOCAT, {'portail': out['id']})
        self.assertIn('mention_interne', [c['code'] for c in v['constats']])
        self.assertEqual(v['envoi']['canal'], 'portail')
        self.assertEqual(E.confirmer(self.desk, AVOCAT, out['id'], out['code'])['etat'], 'confirmee')

    def test_word_avec_commentaires_bloquant(self):
        self.doc, self.ver, self.chemin_concl = self.livrable_fichier('Dossiers/DURAND/Conclusions annotées DURAND.docx', docx_avec(commentaires=True))
        out = self.preparer()
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            E.confirmer(self.desk, AVOCAT, out['id'], out['code'])
        v = C.vue_inspection(self.desk, AVOCAT, {'portail': out['id']})
        self.assertEqual([c['code'] for c in v['constats'] if c['gravite'] == 'bloquant'], ['word_commentaires'])


class Partage(TP.PartageBase):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)

    def test_livrable_propre_sans_question(self):
        prep, _doc, _ver = self.partage()
        out, _z, _m = self.confirmer(prep)
        self.assertTrue(out['download'])

    def test_word_annote_verifie_avant_le_paquet(self):
        doc, ver, _path = self.livrable_fichier('Dossiers/DURAND/Conclusions annotées.docx', docx_avec(commentaires=True))
        prep, _d, _v = self.partage(ressources=(doc, ver))
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            P.confirmer(self.desk, AVOCAT, prep['id'], {'cle': self.cle(), 'version': prep['version']})
        self.assertEqual(P._partage(self.desk, P.acteur(AVOCAT), prep['id'])['etat'], 'prepare')    # aucun paquet produit
        v = valider_tout(self.desk, AVOCAT, {'partage': prep['id']})
        self.assertEqual(v['envoi']['canal'], 'partage')
        out, z, _m = self.confirmer(prep)
        self.assertTrue(out['download'])


class Remise(tg.Base):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)
        rem.enregistrer_reglages(self.desk, tg.ADMIN, {'actif': True, 'lien_public': False, 'expiration_jours': 30})

    def donnees(self, path):
        return {'cle': self.cle(), 'canal': 'courriel', 'destinataire': {'type': 'courriel', 'id': tg.CLIENT_MAIL}, 'fichiers': [{'path': path}]}

    def test_remise_refusee_avant_toute_copie_puis_validee(self):
        path = self.fichier('Dossiers/DURAND/Lettre au client.docx', docx_avec(interne=True))
        data = self.donnees(path)
        arbre = lambda: sorted(str(x.relative_to(self.root)) for x in self.root.rglob('*') if x.is_file())
        avant = arbre()
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            rem.remettre(self.desk, AVOCAT, tg.MID, data)
        self.assertEqual(arbre(), avant)                                                 # ni réservation, ni copie
        self.assertIsNone(self.desk.db.execute('SELECT 1 FROM remises5697').fetchone())
        valider_tout(self.desk, AVOCAT, {'remise': dict(data, dossier=tg.MID)})
        out = rem.remettre(self.desk, AVOCAT, tg.MID, dict(data, cle=self.cle()))
        self.assertEqual(out['etat'], 'copie_prete')
        autre = self.fichier('Dossiers/DURAND/Autre lettre.docx', docx_avec(interne=True))
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):                       # autre contenu : nouvelle vérification
            rem.remettre(self.desk, AVOCAT, tg.MID, self.donnees(autre))


class Ecrans(unittest.TestCase):
    def test_raccords(self):
        from pathlib import Path
        racine = Path(__file__).resolve().parents[1] / 'agent' / 'static'
        self.assertIn("{ portail: envoi }", (racine / 'v56111-portail.js').read_text(encoding='utf-8'))
        self.assertIn("{ partage: m[1] }", (racine / 'v56109-relations.js').read_text(encoding='utf-8'))
        self.assertIn("'ax:refus'", (racine / 'v500.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

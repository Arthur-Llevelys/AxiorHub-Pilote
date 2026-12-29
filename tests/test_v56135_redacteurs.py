"""5.6.135 (LOI-4) : les rédacteurs secondaires passent par le même verrou. Données fictives, aucune connexion, aucune IA."""
import json
import types
import unittest
from unittest.mock import patch

from agent import fiabilite135 as F

LOI = {'id': 'V1', 'titre': 'Article 2224, Code civil', 'reference': 'Article 2224, Code civil', 'sur': True, 'url': '', 'version': '',
       'texte': 'Les actions personnelles ou mobilières se prescrivent par cinq ans à compter du jour où le titulaire d’un droit a connu ou aurait dû connaître les faits.'}


def bureau():
    return types.SimpleNamespace(c={'state_dir': '.'}, settings=lambda cle, defaut=None: defaut)


class Modifications(unittest.TestCase):
    """Une modification proposée dans un document : une règle NOUVELLE sans texte lu écarte la proposition, jamais le texte déjà écrit par l'avocat."""

    def proposition(self, avant, apres, lus=(), **k):
        with patch('agent.fiabilite135.lire_manquantes', return_value=list(lus)), patch('agent.fiabilite135.textes_utiles', return_value=[]):
            return F.proposition(bureau(), avant, apres, **k)

    def test_style_et_faits_acceptes(self):
        self.assertEqual(self.proposition('Le client a payé.', 'Notre client a réglé la facture le 3 mars 2026.'), '')

    def test_regle_nouvelle_sans_texte_refusee(self):
        self.assertIn(F.MOTIFS['aucun_texte'], self.proposition('Le client peut agir.', 'Le client peut agir : l’action se prescrit par dix ans.'))

    def test_regle_de_l_avocat_laissee_en_place(self):
        t = 'L’action se prescrit par cinq ans selon l’article 2224 du Code civil.'
        self.assertEqual(self.proposition(t, t + ' La facture date du 3 mars 2026.'), '')

    def test_confidence_du_client_refusee(self):
        pieces = [{'titre': 'Note', 'texte': 'Confidentiel, ne pas transmettre : notre client accepterait 40 000 euros au minimum.'}]
        self.assertTrue(self.proposition('Nous proposons une transaction.', 'Nous proposons une transaction ; notre client accepterait 40 000 euros.', pieces=pieces))


class Recit(unittest.TestCase):
    def test_rappel_des_faits_garde_les_faits_et_retire_la_regle(self):
        paras = [{'texte': 'La société a livré la machine le 4 mai 2026.', 'informations': ['F1']}, {'texte': 'L’action se prescrit par dix ans.', 'informations': ['F1']}]
        with patch('agent.fiabilite135.lire_manquantes', return_value=[]):
            F.structure(bureau(), paras, 'Rappel interne des faits', [{'titre': 'F1', 'texte': 'La société a livré la machine le 4 mai 2026.'}], champs=('texte',), rapporte=True)
        self.assertEqual(paras[0]['texte'], 'La société a livré la machine le 4 mai 2026.')
        self.assertNotIn('dix ans', paras[1]['texte'])


class PremierCourriel(unittest.TestCase):
    """Le courriel proposé après une assignation : au moindre retrait, la trame du cabinet reprend sa place."""

    def ecrire(self, corps):
        from agent import initiatives5636 as I
        modele = types.SimpleNamespace(complete=lambda *a, **k: json.dumps({'objet': 'Votre dossier', 'corps': corps}))
        with patch.object(I, '_model', return_value=modele), patch('agent.fiabilite135.lire_manquantes', return_value=[]):
            return I._mail_text(bureau(), 'client', {'demandeur': 'Société DEMO', 'juridiction': 'tribunal judiciaire', 'date_audience': '2027-02-01', 'client_nom': 'M. EXEMPLE'}, 'Dossier fictif')

    def test_regle_sans_texte_trame(self):
        objet, corps, origine = self.ecrire('Madame, Monsieur,\n\nVous disposez d’un délai de quinze jours pour constituer avocat.\n\nBien cordialement,')
        self.assertEqual(origine, 'trame')
        self.assertNotIn('quinze jours', corps)

    def test_faits_seuls_projet_garde(self):
        self.assertEqual(self.ecrire('Madame, Monsieur,\n\nNous avons reçu l’assignation délivrée par la Société DEMO. Merci de nous transmettre vos échanges.\n\nBien cordialement,')[2], 'ia')


class SansRepliSilencieux(unittest.TestCase):
    """La question de droit traitée faute de mieux par l'IA de la discussion : l'avocat le lit."""

    def dire(self, installee, demande='Quel est le délai pour agir ?', choix='auto'):
        from agent import ia_travaux134 as T
        with patch.object(T, 'choix', return_value=choix), patch.object(T, 'installee', return_value=installee), patch.object(T, 'regle', return_value='travaux'), \
                patch.object(T, '_impose', return_value=False), patch('agent.ia_locale56108._sonde', return_value={'cartes': []}), patch('agent.navigation133.tr', side_effect=lambda x: x):
            return T.manque(bureau(), {'model': 'gemma4:26b', 'url': 'http://127.0.0.1:11434', 'provider_type': 'ollama'}, demande)

    def test_muse_absente_dite(self):
        self.assertIn('Muse', self.dire(False))

    def test_rien_a_dire(self):
        self.assertEqual((self.dire(True), self.dire(False, 'Bonjour, résume ce courriel.'), self.dire(False, choix='meme')), ('', '', ''))


if __name__ == '__main__':
    unittest.main()

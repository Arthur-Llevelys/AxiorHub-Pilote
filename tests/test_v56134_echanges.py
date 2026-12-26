"""5.6.134 : ce que les agents se transmettent, rangé et vérifié par le programme."""
import json
import unittest

from agent import echanges134 as E, equipe134 as Q
from test_v56134_equipe import IA, Travailler

PIECES = [{'id': 'P1', 'titre': 'Congé', 'texte': 'Congé reçu le 3 mars 2026. Le loyer est de 1 250 €.'}, {'id': 'P2', 'titre': 'Bail', 'texte': 'Le préavis est de six mois.'},
          {'id': 'D1', 'titre': 'Code civil, article 1103', 'texte': 'Les contrats légalement formés tiennent lieu de loi à ceux qui les ont faits.'}]
NOTE = """Voici la note demandée :

**Faits établis**
*   **Congé :** reçu le 3 mars 2026 (P1).
*   Loyer de 1 250 € (P2).
*   Le locataire a quitté les lieux.

### Dates et montants
1. Loyer : 1 250 € [P1]

**Affirmations non prouvées**
- Le bailleur dit que le congé est tardif (P2).

**Règles**
- Le contrat oblige les parties (article 1103 du code civil, D1).
- Le bailleur doit délivrer la chose louée (article 1719 du code civil).

**Contradictions :**
- Aucune contradiction relevée

**Pièces manquantes**
- L'état des lieux de sortie."""


class Rangement(unittest.TestCase):
    def test_une_note_est_rangee_et_verifiee(self):
        releve = E.lire(NOTE)
        self.assertEqual({'fait': 4, 'allegue': 1, 'regle': 2, 'question': 1}, {k: len(v) for k, v in releve.items()})
        bon, dits = E.verifier(releve, PIECES)
        self.assertEqual(['Congé : reçu le 3 mars 2026 (P1).', 'Loyer : 1 250 € [P1]'], bon['fait'])
        self.assertEqual(['« 1 250 € » ne figure pas dans P2', 'aucune pièce lue indiquée'], [m for _, m in dits][:2])
        self.assertIn('1719', dits[2][1], 'une règle que personne n’a lue n’est pas transmise comme une règle')
        self.assertEqual((1, 4), (len(bon['regle']), len(bon['question'])), 'rien n’est perdu : les points déclassés sont à établir')
        self.assertEqual(4, len(releve['fait']), 'le relevé de départ n’est pas modifié')
        self.assertEqual(1, len(E.verifier(releve, PIECES, outils=True)[1]) - 1, 'un fait venu d’un outil n’a pas de pièce')

    def test_une_note_libre_reste_libre(self):
        for x in ('Le congé a été reçu le 3 mars 2026 (P1).', '', 'Un.\nDeux.\nTrois.\n**Faits prouvés**\n- Quatre (P1).'):
            self.assertEqual({}, E.lire(x), x)
        self.assertEqual(({}, []), E.verifier({}, PIECES))

    def test_memoire_commune(self):
        a, b = {'fait': ['Congé reçu le 3 mars 2026 (P1).'], 'conseil': ['x' * 300]}, {'fait': ['congé reçu le 3 mars 2026 (P1)'], 'contradiction': ['Le bail dit six mois, le congé trois.']}
        texte, laissees = E.memoire([('Lecteur', a), ('Contradicteur', b)], 5000)
        self.assertEqual((1, 0), (texte.lower().count('congé reçu'), laissees), 'le même fait n’est dit qu’une fois')
        self.assertIn('Contradictions :\n- Le bail dit six mois, le congé trois. [Contradicteur]', texte)
        court, laissees = E.memoire([('Lecteur', a), ('Contradicteur', b)], 480)
        self.assertEqual((1, False, True), (laissees, 'xxx' in court, 'Congé reçu' in court), 'faute de place, le conseil cède avant le fait, entier')


class Equipe(Travailler):
    def test_le_redacteur_ne_recoit_pas_un_fait_mal_prouve_comme_acquis(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['lecteur'] = '**Faits prouvés**\n- Le congé a été reçu le 3 mars 2026 (P1).\n- Une mise en demeure est partie le 9 avril 2026 (P1).'
        self.confier()
        self.faire()
        recu = next(x for s, _, _, x in IA.appels if s == 'redaction')
        prouves, reste = recu.split('Faits prouvés :')[1].split('À établir :')
        self.assertIn('3 mars 2026', prouves)
        self.assertNotIn('9 avril 2026', prouves)
        self.assertIn('9 avril 2026', reste)
        lecteur = self.parts()[0]
        self.assertIn('9 avril 2026', ' '.join(lecteur['lignes']), 'l’avocat le voit sous le travail du Lecteur')
        self.assertIn('Range ta note sous ces titres', next(x for s, _, _, x in IA.appels if s == 'lecteur'))
        self.assertNotIn('**', lecteur['notes'])
        json.dumps(lecteur)


if __name__ == '__main__':
    unittest.main()

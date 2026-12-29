"""5.6.134 (J134-31) : grille « condition à prouver, pièce, manque ». IA simulée, cas fictifs."""
import json
import unittest

from agent import grille134 as G, travail133 as T
from agent.conduite_web134 import _projet_html
from agent.navigation133 import blocs_de_texte

PIECES = [{'id': 'P1', 'titre': 'Bon de livraison.pdf', 'texte': 'Marchandise livrée le 7 mai 2026, signée sans réserve par la société Tamaris.'},
          {'id': 'P2', 'titre': 'Courriel de Mme Aubrac à son avocat', 'texte': 'Je leur ai téléphoné trois fois en juin, ils ont promis de payer. Je peux descendre à 6 400 €.'}]


def ligne(**k):
    return {'demande': 'Paiement', 'condition': 'La livraison', 'etat': 'prouvee', 'piece': 'P1', 'extrait': 'Marchandise livrée le 7 mai 2026', 'manque': '', 'qui': 'personne', **k}


def lire(*x, client=('P2',)):
    return G.lire({'lignes': list(x)}, PIECES, lambda extrait, t: T._fondee(extrait, ' %s ' % T._simple(t)), client)


class Grille(unittest.TestCase):
    def test_prouvee_exige_une_phrase_de_la_piece(self):
        self.assertEqual([(x['etat'], x['piece']) for x in lire(ligne())], [('prouvee', 'P1')])
        for extrait in ('', 'Marchandise livrée le 9 mai 2026 avec réserve'):
            x = lire(ligne(extrait=extrait))[0]
            self.assertEqual((x['etat'], x['extrait']), ('a_verifier', ''))

    def test_piece_corrigee_ou_inconnue(self):
        self.assertEqual(lire(ligne(piece='P2'))[0]['piece'], 'P1')      # la phrase est dans une autre pièce : le numéro juste est mis
        self.assertEqual(lire(ligne(piece='P9', extrait=''))[0]['piece'], '')

    def test_parole_du_client_ne_suffit_pas(self):
        x = lire(ligne(condition='Les relances', piece='P2', extrait='Je leur ai téléphoné trois fois en juin'))[0]
        self.assertEqual(x['etat'], 'partielle')
        self.assertIn('ne vienne pas du seul client', x['manque'])

    def test_manque_doublons_et_reponse_illisible(self):
        m = ligne(condition='La commande', etat='manquante', piece='', extrait='', manque='Le bon de commande signé', qui='client')
        self.assertEqual(len(lire(m, m, {'condition': 'x'}, 'texte', ligne(etat='sûr'))), 1)
        self.assertEqual(G.lire({}, PIECES, None), [])
        self.assertIn('Le bon de commande signé (à demander au client)', G.tableau(lire(m)))

    def test_tableau_a_l_ecran_et_dans_word(self):
        t = G.tableau(lire(ligne(condition='La livraison | <b>complète</b>')))
        blocs = blocs_de_texte('**8. Grille**\n\n' + t)
        self.assertEqual([len(x) for x in blocs[-1]['l']], [4, 4])
        html = _projet_html(t)
        self.assertIn('<table>', html)
        self.assertNotIn('<b>complète', html)
        self.assertIn('Deux < trois', _projet_html('Deux < trois').replace('&lt;', '<'))


class Redaction(unittest.TestCase):
    def test_la_grille_guide_la_redaction_et_revient_a_part(self):
        vus = []

        def ia(systeme, demande, schema):
            champs = (schema or {}).get('properties', {})
            vus.append((next(iter(champs), ''), demande))
            if 'lignes' in champs:
                return json.dumps({'lignes': [ligne(), ligne(condition='La commande', etat='manquante', piece='', extrait='', manque='Le bon de commande', qui='client')]})
            return json.dumps({'exigences': [], 'calculs': []}) if schema else 'La livraison est prouvée.'
        r = T.rediger(ia, 'Analyse ce dossier.', PIECES, methode='directe', grille=True)
        self.assertEqual([x['etat'] for x in r['grille']], ['prouvee', 'manquante'])
        self.assertIn('GRILLE DES PREUVES', next(d for c, d in vus if not c))
        vus.clear()
        self.assertEqual(T.rediger(ia, 'Analyse ce dossier.', PIECES, methode='directe')['grille'], [])
        self.assertNotIn('lignes', [c for c, _ in vus])


if __name__ == '__main__':
    unittest.main()

"""5.6.126 (lot RT) : revue tabulaire à l'échelle — 500 pièces, exports Excel et Word, points saillants, coût annoncé, filtres.

Recette du cahier : 500 pièces fictives générées ; remplissage mesuré (faux modèle local) ; export lisible (classeur et document Word bien
formés, relus ici ; ouverture dans Excel et LibreOffice faite à part) ; aucune cellule « vérifiée » sans extrait retrouvé ; les points
saillants ne reprennent que des cellules vérifiées. Données fictives (KERVILAC, ZORVAL), aucun réseau.
"""
import base64
import io
import json
import re
import time
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

from agent import revue56117 as RV, revue_echelle56126 as RE
from test_v56117_revue import Base, DURAND, FauxModele, MID, PREFIX

DOSSIER = '/Dossiers/DEMO/Lot/'
N = 500


def texte_piece(i):
    duree = 'trois ans' if i % 3 else 'cinq ans'
    return ('Contrat d’approvisionnement n° %d entre la société KERVILAC et la société ZORVAL.\nLe contrat est conclu pour une durée de %s à '
            'compter de sa signature.\nArticle 9 — Prix : =SOMME(A1:A9) euros selon barème.\n' % (i, duree))


def reponse_lot(charge):
    out = []
    i = int(re.search(r'(\d+)', charge['document']).group(1))
    for q in charge['questions']:
        if q['id'] == 'duree':
            duree = 'trois ans' if i % 3 else 'cinq ans'
            out.append({'question': q['id'], 'statut': 'trouve', 'reponse': duree.capitalize() + '.', 'extrait': 'conclu pour une durée de ' + duree})
        elif q['id'] == 'montant':     # extrait inventé : jamais « vérifié »
            out.append({'question': q['id'], 'statut': 'trouve', 'reponse': '999 euros.', 'extrait': 'le prix est de 999 euros'})
        else:
            out.append({'question': q['id'], 'statut': 'absent', 'reponse': ''})
    return {'reponses': out}


class Echelle(Base):
    def setUp(self):
        super().setUp()
        for chemin in list(RV.ED.etats_dossier(self.d, MID, self.index)):
            self.index.remove(MID, chemin)
        self.index.db.execute('DELETE FROM inventory_seen WHERE matter=?', (MID,))   # pièce seulement repérée (non lue) du jeu de base
        for i in range(N):
            chemin = '%sContrat %03d.pdf' % (DOSSIER, i)
            self.piece(chemin, texte_piece(i), '"l%d"' % i)
        self.index.db.commit()

    def test_cinq_cents_pieces_remplies_points_et_exports(self):
        """Un seul remplissage des 500 pièces (le plus long), puis points saillants et exports sur la même revue."""
        self.remplir_500()
        self.points_saillants()
        self.export_excel()
        self.export_word()

    def remplir_500(self):
        g = RV.grille(self.d, DURAND, MID, self.index)
        self.assertEqual((len(g['lignes']), g['tronque']), (N, False))
        r = self.revue('remplir', {'d': MID, 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertEqual(r['json']['documents'], N)
        appels = []
        debut = time.monotonic()
        with patch.object(RV, '_modele', lambda desk, matter: FauxModele(reponse_lot, appels)):
            self.d.perform(RV.JOB, {'demande': r['json']['id'], 'matter': MID})
        duree = time.monotonic() - debut
        self.assertEqual(len([a for a in appels if 'document' in a]), N)                 # une lecture par pièce
        self.assertLessEqual(len([a for a in appels if 'citation' in a]), N * RV.JUGEMENTS_MAX)   # 5.6.128 (P1) : jugements de sens bornés
        self.assertLess(duree, 300, 'remplissage de 500 pièces trop lent (%.0f s)' % duree)
        g = RV.grille(self.d, DURAND, MID, self.index)
        iq = {q['id']: i for i, q in enumerate(g['questions'])}
        etats_duree = {l['cellules'][iq['duree']]['etat'] for l in g['lignes']}
        etats_montant = {l['cellules'][iq['montant']]['etat'] for l in g['lignes']}
        self.assertEqual(etats_duree, {'verifie'})
        self.assertNotIn('verifie', etats_montant)                          # extrait inventé : jamais vérifié
        for l in g['lignes']:                                               # aucune cellule vérifiée sans extrait retrouvé
            for c in l['cellules']:
                if c['etat'] == 'verifie':
                    self.assertTrue(c['source'] and c['source'].get('extrait'))
        self.g = g

    def points_saillants(self):
        g = self.g
        points = {p['question']: p for p in RE.points_saillants(g)}
        duree = next(p for q, p in points.items() if q == 'Durée')
        self.assertEqual(duree['verifiees'], N)
        self.assertEqual([(r['reponse'], len(r['pieces'])) for r in duree['reponses']], [('Trois ans.', 333), ('Cinq ans.', 167)])
        montant = next(p for q, p in points.items() if q == 'Montant')
        self.assertEqual(montant['verifiees'], 0)
        self.assertFalse(any('999' in x for x in RE.texte_points([montant]) if 'vérifiée' in x and '999' in x))
        self.assertIn('aucune réponse vérifiée', RE.texte_points([montant])[0])

    def export_excel(self):
        r = self.revue('export', methode='GET', args={'d': MID, 'format': 'xlsx'})
        self.assertEqual(r['status'], '200 OK', r['body'][:300])
        raw = base64.b64decode(r['json']['download']['base64'])
        self.assertTrue(r['json']['download']['filename'].endswith('.xlsx'))
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for n in z.namelist():
                if n.endswith('.xml') or n.endswith('.rels'):
                    ET.fromstring(z.read(n))
            feuille = z.read('xl/worksheets/sheet1.xml').decode('utf-8')
        self.assertEqual(feuille.count('<row '), N + 1)
        self.assertNotIn('<f>', feuille)                                     # jamais une formule, même si une pièce contient « =SOMME(… »
        self.assertIn('Contrat 000.pdf', feuille)
        self.assertIn('Vérifié dans la source', feuille)

    def export_word(self):
        r = self.revue('export', methode='GET', args={'d': MID, 'format': 'docx'})
        raw = base64.b64decode(r['json']['download']['base64'])
        from agent.trames_defaut56121 import texte_docx
        texte = texte_docx(raw)
        self.assertIn('Points saillants (cellules vérifiées dans la source seulement)', texte)
        self.assertTrue(any(x.startswith('Durée — 500 pièce(s) vérifiée(s)') for x in texte))
        self.assertIn('Tableau de synthèse', texte)

    def test_export_droits_et_format(self):
        r = self.revue('export', methode='GET', args={'d': MID, 'format': 'exe'})
        self.assertEqual(r['status'], '404 Not Found')
        r = self.revue('export', methode='GET', args={'d': 'DOS-INCONNU', 'format': 'xlsx'})
        self.assertEqual(r['status'], '404 Not Found')

    def test_vue_annonce_filtres_et_exports(self):
        html = RV.vue_html(self.d, DURAND, PREFIX, {'id': MID})
        self.assertIn('500 pièce(s) à remplir', html)                       # nombre annoncé avant lancement (modèle non configuré ici)
        self.assertIn('data-r126-export="xlsx"', html)
        self.assertIn('data-r126-filtre="etat"', html)


class Annonce(Base):
    def test_fournisseur_d_api_plafond_de_cout(self):
        class Modele:
            cfg = {'provider_type': 'mistral', 'provider_id': 'mistral', 'model': 'mistral-large-4'}
        with patch('agent.chaine5689.modele_pour', return_value=Modele()), patch('agent.modeles5681.tariff', return_value=(2.0, 6.0)):
            a = RE.annonce(self.d, MID, 500, RV.LIMITE_TEXTE)
        self.assertFalse(a['local'])
        attendu = (500 * (RV.LIMITE_TEXTE // 3 + 600) * 2.0 + 500 * RE.JETONS_SORTIE_PAR_PIECE * 6.0) / 1_000_000
        self.assertAlmostEqual(a['plafond_usd'], round(attendu, 2))
        self.assertIn('fournisseur d’API', a['texte'])
        with patch('agent.chaine5689.modele_pour', return_value=Modele()), patch('agent.modeles5681.tariff', return_value=None):
            self.assertIn('coût non estimé', RE.annonce(self.d, MID, 3, RV.LIMITE_TEXTE)['texte'])
        self.assertIn('Rien à remplir', RE.annonce(self.d, MID, 0, RV.LIMITE_TEXTE)['texte'])


if __name__ == '__main__':
    import unittest
    unittest.main()

"""5.6.119, lot C (C2) : un article de loi à deux dates, côte à côte (``versions_texte56119``).

Versions simulées : une fausse source « lecture d'un article à une date » (même interface que ``controle5632.Checker``) et une fausse page
officielle (``fetcher``) pour le droit français ; un index local fictif du fonds allemand (``mcp_internationaux5697.construire``) pour les
droits étrangers. Aucun appel réseau (sockets refusés), aucun modèle ; textes d'articles FICTIFS. Dates relatives (``dates_relatives``).
Ce que ces essais ne prouvent pas : le format réel des réponses des sources configurées chez le cabinet.
"""
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import mcp_internationaux5697 as M, versions_texte56119 as V
from agent.common import Stop
from agent.desk import Desk
from agent.erreurs5634 import http_error
import dates_relatives as D
import test_agent as fx

LIEN_A = 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000000000001'
LIEN_B = 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000000000002'
TEXTE_A = 'Le débiteur est condamné au paiement de dommages et intérêts en raison de l’inexécution de l’obligation.'
TEXTE_B = 'Le débiteur est condamné, s’il y a lieu, au paiement de dommages et intérêts en raison du retard dans l’exécution.'
DATE_A, DATE_B = '2015-06-01', '2020-06-01'


def _refuse_reseau(*a, **k):
    raise AssertionError('aucun appel réseau réel dans ces essais')


class FausseSource:
    """Lecture d'un article à une date : deux versions fictives (avant et après le 2016-10-01)."""

    def __init__(self, versions=None, lecture=True):
        self.item = {'provider': 'source_fictive'}
        self.appels = []
        self.lecture = lecture
        self.versions = versions or [
            {'texte': TEXTE_A, 'legiarti': 'LEGIARTI000000000001', 'source_url': LIEN_A, 'date_debut': '1804-02-21', 'date_fin': '2016-10-01', 'etat': 'MODIFIE'},
            {'texte': TEXTE_B, 'legiarti': 'LEGIARTI000000000002', 'source_url': LIEN_B, 'date_debut': '2016-10-01', 'date_fin': '2999-01-01', 'etat': 'VIGUEUR'}]

    def available(self, capacite):
        return self.lecture and capacite == 'law'

    def run(self, capacite, args):
        self.appels.append(args)
        return dict(self.versions[0] if args['date'] < '2016-10-01' else self.versions[1])


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse_reseau)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.pages = []
        p = patch('agent.selection_sources5697.local_strict', return_value=False)
        p.start()
        self.addCleanup(p.stop)
        p = patch('agent.data_policy5689.exiger', return_value={'allowed': True})
        self.exiger = p.start()
        self.addCleanup(p.stop)

    def officiel(self, url):
        self.pages.append(url)
        texte = TEXTE_A if url == LIEN_A else TEXTE_B
        return ('<html><body><h1>Article fictif</h1><p>' + texte + '</p><p>Version consolidée, texte officiel fictif pour les essais.</p></body></html>').encode()


class Reference(unittest.TestCase):
    def test_texte_nomme_obligatoire(self):
        self.assertEqual(V.normaliser_reference('article 1231-1 du code civil')['code'], 'Code civil')
        self.assertEqual(V.normaliser_reference({'code': 'c. com.', 'article': 'L. 441-10'})['article'], 'L441-10')
        for mauvais in ('article 1231-1', {'article': '1231-1'}, {'code': 'Code civil'}, ''):
            with self.subTest(mauvais=mauvais), self.assertRaises(Stop) as e:
                V.normaliser_reference(mauvais)
            self.assertEqual(str(e.exception), 'reference_article_invalide')
        with self.assertRaises(Stop) as e:
            V.normaliser_reference({'fonds': 'xx_inconnu', 'identifiant': 'BGB', 'article': '1'})
        self.assertEqual(str(e.exception), 'fonds_inconnu')

    def test_differences_par_mot(self):
        d = V.differences(TEXTE_A, TEXTE_B)
        self.assertIn({'type': 'ajoute', 'texte': ', s’il y a lieu, '}, d['b'])
        self.assertEqual(d['b'][0], {'type': 'egal', 'texte': 'Le débiteur est condamné'})   # la virgule ajoutée ne marque pas le mot
        self.assertTrue(any(s['type'] == 'supprime' and 'l’inexécution' in s['texte'] for s in d['a']))
        self.assertEqual(''.join(s['texte'] for s in d['a']), TEXTE_A)   # chaque colonne restitue son texte entier
        self.assertEqual(''.join(s['texte'] for s in d['b']), TEXTE_B)
        self.assertEqual(V.differences('Même  texte.', 'Même texte.')['supprimes'], 0)   # les blancs ne comptent pas


class Francais(Base):
    def test_deux_versions_prouvees_avec_periode_de_vigueur(self):
        src = FausseSource()
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=src, fetcher=self.officiel)
        a, b = r['versions']
        self.assertEqual((a['statut'], b['statut']), ('prouvee', 'prouvee'))
        self.assertEqual((a['identifiant_officiel'], a['debut'], a['fin'], a['lien']), ('LEGIARTI000000000001', '1804-02-21', '2016-10-01', LIEN_A))
        self.assertEqual((b['debut'], b['fin']), ('2016-10-01', '2999-01-01'))
        self.assertEqual(a['statut_libelle'], 'Version prouvée par l’hôte officiel')
        self.assertFalse(r['identiques'])
        self.assertEqual(r['pistes'], [])
        self.assertEqual([x['date'] for x in src.appels], [DATE_A, DATE_B])
        self.assertEqual(src.appels[0]['code'], 'code civil')
        self.assertEqual(self.pages, [LIEN_A, LIEN_B])
        self.assertEqual(self.exiger.call_count, 2)   # contrôle de sortie avant chaque lecture de la page officielle
        audit = self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='versions_texte56119_comparaison'").fetchone()[0]
        self.assertEqual(audit, 1)

    def test_version_non_prouvee_par_l_hote_officiel(self):
        def page_sans_texte(url):
            return b'<html><body>Page officielle fictive sans le texte attendu, mais assez longue pour etre lue comme un texte officiel.</body></html>'
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(), fetcher=page_sans_texte)
        self.assertEqual([v['statut'] for v in r['versions']], ['piste_a_verifier'] * 2)
        self.assertEqual(r['versions'][0]['raison'], 'texte_non_retrouve_sur_l_hote_officiel')
        self.assertEqual(r['versions'][0]['statut_libelle'], 'Piste à vérifier')
        self.assertEqual(r['pistes'], [DATE_A, DATE_B])
        self.assertTrue(r['versions'][0]['texte'])   # le texte de la source reste montré, marqué piste

    def test_lien_non_officiel_et_identifiant_absent(self):
        versions = [{'texte': TEXTE_A, 'legiarti': 'LEGIARTI000000000001', 'source_url': 'https://miroir.example.test/article', 'date_debut': '1804-02-21', 'date_fin': ''},
                    {'texte': TEXTE_B, 'legiarti': '', 'source_url': LIEN_B, 'date_debut': '2016-10-01', 'date_fin': ''}]
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(versions), fetcher=self.officiel)
        self.assertEqual([v['raison'] for v in r['versions']], ['lien_non_officiel', 'identifiant_officiel_absent'])
        self.assertEqual(self.pages, [])   # aucune page lue hors d'un hôte officiel

    def test_periode_de_vigueur_incoherente(self):
        versions = [dict(FausseSource().versions[0], date_debut='2018-01-01'), FausseSource().versions[1]]
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(versions), fetcher=self.officiel)
        self.assertEqual(r['versions'][0]['raison'], 'periode_de_vigueur_incoherente')
        self.assertEqual(r['versions'][1]['statut'], 'prouvee')

    def test_hote_officiel_404_et_panne(self):
        def absent(url):
            raise http_error(404, 'GET', url)

        def panne(url):
            raise Stop('delai_http_depasse')
        self.assertEqual(V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(), fetcher=absent)['versions'][0]['raison'],
                         'introuvable_sur_l_hote_officiel')
        self.assertEqual(V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(), fetcher=panne)['versions'][0]['raison'],
                         'source_indisponible')

    def test_source_sans_lecture_a_une_date_et_version_introuvable(self):
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=FausseSource(lecture=False), fetcher=self.officiel)
        self.assertEqual(r['versions'][0]['raison'], 'lecture_article_indisponible')
        self.assertEqual(r['differences'], {'a': [], 'b': [], 'supprimes': 0, 'ajoutes': 0})
        vide = FausseSource([{'error': 'absent'}, {'texte': ''}])
        r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=vide, fetcher=self.officiel)
        self.assertEqual([v['raison'] for v in r['versions']], ['version_introuvable'] * 2)
        self.assertEqual([v['texte'] for v in r['versions']], ['', ''])   # aucun texte inventé

    def test_mode_local_strict_aucune_tentative(self):
        src = FausseSource()
        with patch('agent.selection_sources5697.local_strict', return_value=True), \
                patch('agent.selection_sources5697.bases_juridiques_admises', return_value=False):   # 5.6.123 : isolement complet choisi
            r = V.comparer(self.d, 'article 1231-1 du code civil', DATE_A, DATE_B, checker=src, fetcher=self.officiel)
        self.assertEqual([v['raison'] for v in r['versions']], ['mode_local_strict'] * 2)
        self.assertEqual((src.appels, self.pages, self.exiger.call_count), ([], [], 0))

    def test_dates(self):
        for a, b, code in ((DATE_A, DATE_A, 'deux_dates_identiques'), ('2020-02-30', DATE_B, 'date_comparaison_invalide'), ('', DATE_B, 'date_comparaison_invalide')):
            with self.subTest(a=a, b=b), self.assertRaises(Stop) as e:
                V.comparer(self.d, 'article 1231-1 du code civil', a, b, checker=FausseSource(), fetcher=self.officiel)
            self.assertEqual(str(e.exception), code)


class Etranger(Base):
    def setUp(self):
        super().setUp()
        self.racine = Path(self.f.c['state_dir']) / M.RACINE
        lien = 'https://www.gesetze-im-internet.de/bgb/'
        M.construire(self.racine, 'de_bund', [{
            'identifiant': 'bgb', 'abreviation': 'BGB', 'titre': 'Gesetzbuch (fiktiv)', 'langue': 'de', 'zone': 'DE-BUND', 'lien': lien,
            'a_jour_au': D.jour(30).isoformat(),
            'articles': [{'article': '823', 'texte': 'Fiktive Fassung A: Wer einen Schaden verursacht, ersetzt ihn.', 'debut': '2002-01-01', 'lien': lien + '__823.html', 'version': 'A'},
                         {'article': '823', 'texte': 'Fiktive Fassung B: Wer einen Schaden schuldhaft verursacht, ersetzt ihn vollständig.', 'debut': '2021-01-01',
                          'lien': lien + '__823.html', 'version': 'B'}]}], 'essai_fictif')

    def test_index_local_deux_versions_sans_reseau(self):
        r = V.comparer(self.d, {'fonds': 'de_bund', 'identifiant': 'BGB', 'article': '823'}, '2010-05-05', D.jour(0).isoformat())
        a, b = r['versions']
        self.assertEqual((a['statut'], b['statut']), ('prouvee', 'prouvee'))
        self.assertEqual((a['debut'], a['fin'], b['debut']), ('2002-01-01', '2020-12-31', '2021-01-01'))
        self.assertEqual(a['identifiant_officiel'], 'BGB § 823')
        self.assertTrue(any(s['type'] == 'ajoute' and 'schuldhaft' in s['texte'] for s in r['differences']['b']))
        self.assertEqual(self.exiger.call_count, 0)

    def test_version_anterieure_non_prouvee(self):
        r = V.comparer(self.d, {'fonds': 'de_bund', 'identifiant': 'BGB', 'article': '823'}, '1990-01-01', '2010-01-01')
        self.assertEqual(r['versions'][0]['statut'], 'piste_a_verifier')
        self.assertEqual(r['versions'][0]['raison'], 'version_anterieure_non_prouvee')
        self.assertTrue(r['versions'][0]['raison_libelle'].startswith('Aucune version prouvée'))
        self.assertEqual(r['pistes'], ['1990-01-01'])


class Ecran(Base):
    def test_composant_et_droits(self):
        html = V.composant_html({'code': 'Code civil', 'article': '1231-1'}, 'DOS-001', '2021-03-04')
        for morceau in ('data-v56119-versions', 'data-code="Code civil"', 'data-article="1231-1"', 'data-dossier="DOS-001"', 'data-date-faits="2021-03-04"'):
            self.assertIn(morceau, html)
        self.assertIn('Un article à deux dates', V.section_html(self.d))
        self.assertTrue(V.allowed('assistant', 'POST', 'm56119/versions/comparer'))
        self.assertTrue(V.allowed('avocat', 'GET', 'm56119/versions/dates?dossier=DOS-001'))
        self.assertFalse(V.allowed('avocat', 'GET', 'm56119/versions/comparer'))
        self.assertFalse(V.allowed('invite', 'POST', 'm56119/versions/comparer'))
        self.assertEqual(V.dates_proposees(self.d)['jour'], D.aujourdhui_cabinet().isoformat())
        statique = Path(__file__).resolve().parents[1] / 'agent' / 'static'
        js = (statique / 'v56119-versions.js').read_text(encoding='utf-8')
        for morceau in ('Comparer avec une autre date', 'Date des faits du dossier', 'Date du jour', 'Date libre', 'textContent', "'X-CSRF-Token'"):
            self.assertIn(morceau, js)
        self.assertNotIn('innerHTML', js)
        css = (statique / 'v56119-versions.css').read_text(encoding='utf-8')
        self.assertIn('prefers-color-scheme: dark', css)
        self.assertIn('max-width: 700px', css)


if __name__ == '__main__':
    unittest.main()

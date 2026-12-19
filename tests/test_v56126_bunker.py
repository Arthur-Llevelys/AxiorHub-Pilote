"""5.6.126 (lot BK) : mode Bunker et copie locale des codes.

Recette : interrupteur réservé à l'administrateur ; en mode actif, la passerelle refuse tout hôte hors de ce poste, des services du
cabinet et des serveurs inscrits ; la politique des données refuse toute destination non locale, même une IA externe choisie ; les
connecteurs et la résolution de nom sont coupés ; la vérification des textes à la date utile se fait sur une archive LEGI FICTIVE
importée (deux versions d'un article, un article abrogé, un code non choisi ignoré). Aucun réseau réel.
"""
import io
import socket
import tarfile
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent import bunker56126 as BK, legi56126 as LG, textes_verifies56126 as TV
from agent.common import Stop

CIVIL = 'LEGITEXT000006070721'


def article(ident, legitext, num, etat, debut, fin, texte):
    return ('<?xml version="1.0" encoding="UTF-8"?><ARTICLE><META><META_COMMUN><ID>%s</ID></META_COMMUN><META_SPEC><META_ARTICLE><NUM>%s</NUM>'
            '<ETAT>%s</ETAT><DATE_DEBUT>%s</DATE_DEBUT><DATE_FIN>%s</DATE_FIN></META_ARTICLE></META_SPEC></META><CONTEXTE><TEXTE cid="%s"/></CONTEXTE>'
            '<BLOC_TEXTUEL><CONTENU><p>%s</p></CONTENU></BLOC_TEXTUEL></ARTICLE>' % (ident, num, etat, debut, fin, legitext, texte)).encode('utf-8')


def archive():
    out = io.BytesIO()
    fichiers = {
        'legi/global/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/00/00/06/07/07/%s/article/LEGI/ARTI/00/00/00/00/01/LEGIARTI000000000001.xml' % CIVIL:
            article('LEGIARTI000000000001', CIVIL, '9999', 'MODIFIE', '2000-01-01', '2020-01-01', 'Rédaction fictive ancienne.'),
        'legi/global/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/00/00/06/07/07/%s/article/LEGI/ARTI/00/00/00/00/02/LEGIARTI000000000002.xml' % CIVIL:
            article('LEGIARTI000000000002', CIVIL, '9999', 'VIGUEUR', '2020-01-01', '2999-01-01', 'Rédaction fictive actuelle.'),
        'legi/global/code_et_TNC_non_vigueur/LEGI/TEXT/%s/article/LEGI/ARTI/LEGIARTI000000000003.xml' % CIVIL:
            article('LEGIARTI000000000003', CIVIL, '9998', 'ABROGE', '1990-01-01', '2010-01-01', 'Article fictif abrogé.'),
        'legi/global/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/LEGITEXT000099999999/article/LEGI/ARTI/LEGIARTI000000000004.xml':
            article('LEGIARTI000000000004', 'LEGITEXT000099999999', '1', 'VIGUEUR', '2000-01-01', '2999-01-01', 'Code non choisi.'),
    }
    with tarfile.open(fileobj=out, mode='w:gz') as tar:
        for nom, data in fichiers.items():
            info = tarfile.TarInfo(nom)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    out.seek(0)
    return out


class Bunker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = {'state_dir': self.tmp.name, 'nextcloud': {'url': 'https://nuage.cabinet.test'}, 'ollama': {'url': 'http://127.0.0.1:11434'}}
        self.desk = SimpleNamespace(c=self.config, audit=lambda *a, **k: None)

    def activer(self, serveurs=()):
        with patch.object(BK, 'armer'):
            return BK.regler(self.desk, 'admin', 'administrateur', True, list(serveurs))

    def test_reserve_a_l_administrateur(self):
        for role in ('avocat', 'assistant'):
            with self.assertRaises(Stop):
                BK.regler(self.desk, 'x', role, True)
        self.assertFalse(BK.actif(self.tmp.name))

    def test_passerelle(self):
        self.activer(['imap.cabinet.test'])
        self.assertTrue(BK.actif(self.tmp.name))
        for url in ('http://127.0.0.1:11434/api/chat', 'https://nuage.cabinet.test/remote.php/dav', 'imap.cabinet.test:993'):
            BK.refuse_http(self.config, url)
        for url in ('https://api.openai.example/v1/chat', 'https://github.com/x/releases', 'https://www.legifrance.gouv.fr/'):
            with self.assertRaisesRegex(Stop, 'mode_bunker'):
                BK.refuse_http(self.config, url)
        with patch.object(BK, 'armer'):
            BK.regler(self.desk, 'admin', 'administrateur', False)
        BK.refuse_http(self.config, 'https://api.openai.example/v1/chat')

    def test_politique_des_donnees(self):
        from agent import data_policy5689 as DP
        self.activer()
        with patch.object(DP, 'charger', return_value={'revision': 1, 'mode': 'cloud', 'explicite': False, 'confidentiel_local': False,
                                                       'regions_admises': [], 'categories_fermees': [], 'bases_juridiques': True, 'repli_externe': True}), \
                patch.object(DP, '_caches_viewer', return_value=set()), patch.object(DP, '_fiche', return_value=None), patch.object(DP, '_exclus', return_value=set()):
            d = DP.evaluer(self.config, 'llm', 'fournisseur_externe_fictif', choix_externe=True, journal=False)
        self.assertFalse(d['allowed'])
        self.assertIn('mode_bunker', d['denial_reasons'])

    def test_resolution_de_nom_coupee(self):
        self.activer()
        BK.armer(self.config)
        if socket.getaddrinfo.__module__ == BK.__name__:   # garde posée (un autre test peut avoir rétabli la fonction d'origine)
            with self.assertRaises(ConnectionRefusedError):
                socket.getaddrinfo('exemple-externe.test', 443)
        self.assertTrue(BK.admis(self.config, 'localhost'))
        self.assertTrue(BK.admis(self.config, '127.0.0.1'))
        self.assertFalse(BK.admis(self.config, 'exemple-externe.test'))
        with patch.object(BK, 'armer'):
            BK.regler(self.desk, 'admin', 'administrateur', False)

    def test_connecteurs_coupes(self):
        from agent import sources5632
        self.activer()
        BK._ETAT['config'] = self.config
        with self.assertRaisesRegex(Stop, 'mode_bunker'):
            sources5632.call({'provider': 'justicelibre'}, 'law', {})

    def test_copie_locale_et_verification_a_la_date(self):
        self.assertEqual(LG.importer(self.config, archive(), codes=[CIVIL], nom='Freemium_legi_global_20261108-140000.tar.gz'), 3)
        self.assertEqual(LG.etat(self.config)['articles'], 3)
        c = LG.ConnecteurLocal(self.config)
        self.assertEqual(c.article({'code': 'Code civil', 'num': '9999', 'date': '2015-06-01'})['legiarti'], 'LEGIARTI000000000001')
        self.assertEqual(c.article({'code': 'Code civil', 'num': '9999'})['legiarti'], 'LEGIARTI000000000002')
        self.assertIsNone(c.article({'code': 'Code civil', 'num': '1'}))
        self.assertIsNone(c.article({'code': 'Code inconnu', 'num': '9999'}))
        texte = 'Vu l’article 9999 du Code civil et l’article 9998 du Code civil.'
        out = TV.verifier_texte(texte, date(2015, 6, 1), c, aujourdhui=date(2026, 12, 18))
        statuts = {r['reference']: r['statut'] for r in out['references']} if out['references'] and 'reference' in out['references'][0] else \
            [r['statut'] for r in out['references']]
        self.assertIn('version_differente', str(statuts))
        self.assertIn('non_en_vigueur', str(statuts))
        self.assertIsNone(c.decision({'numero': '24-10.000'}))

    def test_connecteur_du_cabinet_en_bunker(self):
        LG.importer(self.config, archive(), codes=[CIVIL])
        self.activer()
        self.assertIsInstance(TV.connecteur_du_cabinet(self.desk), LG.ConnecteurLocal)

    def test_telechargement(self):
        index = b'<a href="Freemium_legi_global_20261101-140000.tar.gz">x</a> <a href="Freemium_legi_global_20261108-140000.tar.gz">y</a>'
        vus = []

        class Rep(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def ouvrir(url):
            vus.append(url)
            return Rep(index) if url == LG.SOURCE else Rep(archive().getvalue())
        out = LG.telecharger(self.desk, ouvrir)
        self.assertEqual(out['archive'], 'Freemium_legi_global_20261108-140000.tar.gz')
        self.assertEqual(vus[-1], LG.SOURCE + 'Freemium_legi_global_20261108-140000.tar.gz')
        self.activer()
        with self.assertRaisesRegex(Stop, 'mode_bunker'):
            LG.telecharger(self.desk, ouvrir)

    def test_fichier_illisible_reste_ferme(self):
        Path(self.tmp.name, BK.FICHIER).write_text('{illisible', encoding='utf-8')
        self.assertTrue(BK.actif(self.tmp.name))


if __name__ == '__main__':
    unittest.main()

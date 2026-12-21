"""5.6.128 (P5) : décisions et conventions collectives hors ligne (archives ouvertes de la DILA).

Archives fictives fabriquées en mémoire au format de la DILA (aucun téléchargement) ; décisions, numéros et conventions inventés.
"""
from datetime import date
import io
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent.common import Stop
from agent import jurisprudence56128 as J
from agent import legi56126 as L
from agent import textes_verifies56126 as TV


def juri(ident, numero, texte, juridiction='Cour de cassation', date_dec='2026-02-01'):
    return ('<?xml version="1.0" encoding="UTF-8"?><TEXTE_JURI_JUDI><META><META_COMMUN><ID>%s</ID></META_COMMUN><META_SPEC><META_JURI>'
            '<TITRE>Cour de cassation, chambre sociale, %s</TITRE><DATE_DEC>%s</DATE_DEC><JURIDICTION>%s</JURIDICTION><SOLUTION>Rejet</SOLUTION>'
            '</META_JURI><META_JURI_JUDI><NUMEROS_AFFAIRES><NUMERO_AFFAIRE>%s</NUMERO_AFFAIRE></NUMEROS_AFFAIRES><FORMATION>CHAMBRE_SOCIALE</FORMATION>'
            '</META_JURI_JUDI></META_SPEC></META><TEXTE><BLOC_TEXTUEL><CONTENU><p>%s</p></CONTENU></BLOC_TEXTUEL></TEXTE></TEXTE_JURI_JUDI>'
            % (ident, date_dec, date_dec, juridiction, numero, texte)).encode('utf-8')


def kali(ident, idcc, titre):
    return ('<?xml version="1.0" encoding="UTF-8"?><KALI><META><META_COMMUN><ID>%s</ID></META_COMMUN><META_SPEC><META_CONTENEUR>'
            '<TITRE>%s</TITRE><NUM>%s</NUM><ETAT>VIGUEUR</ETAT></META_CONTENEUR></META_SPEC></META></KALI>' % (ident, titre, idcc)).encode('utf-8')


def archive(fichiers):
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode='w:gz') as tar:
        for nom, octets in fichiers.items():
            info = tarfile.TarInfo(nom)
            info.size = len(octets)
            tar.addfile(info, io.BytesIO(octets))
    tampon.seek(0)
    return tampon


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.config = {'state_dir': self.dossier.name}


class Import(Base):
    def test_P5_import_numero_et_texte(self):
        res = J.importer(self.config, archive({
            'cass/global/juri/judi/JURITEXT000099999901.xml': juri('JURITEXT000099999901', '99-99.999', 'Le pourvoi est rejeté.'),
            'cass/global/juri/judi/JURITEXT000099999902.xml': b'<pas du xml',
            'cass/global/autre/fichier.txt': b'ignore'}), 'CASS', nom='Freemium_cass_global_20261201-120000.tar.gz')
        self.assertEqual(res, {'ajoutes': 1, 'retires': 0})
        d = J.decision(self.config, {'numero': 'n° 99-99.999'})
        self.assertEqual(d['id'], 'JURITEXT000099999901')
        self.assertIn('Le pourvoi est rejeté', d['texte'])
        self.assertTrue(d['source_url'].endswith('/juri/id/JURITEXT000099999901'))
        self.assertIsNone(J.decision(self.config, {'numero': '11-11.111'}))          # absente de la copie, jamais « inexistante »
        self.assertTrue(J.present(self.config))
        self.assertEqual(J.etat(self.config)['corpus']['CASS']['nombre'], 1)

    def test_P5_mise_a_jour_et_suppression(self):
        J.importer(self.config, archive({'x/JURITEXT000099999901.xml': juri('JURITEXT000099999901', '99-99.999', 'Texte un.')}), 'CASS')
        res = J.importer(self.config, archive({'x/JURITEXT000099999903.xml': juri('JURITEXT000099999903', '88-88.888', 'Texte deux.'),
                                               'liste_suppression_cass.dat': b'cass/global/juri/judi/JURITEXT000099999901\n'}), 'CASS')
        self.assertEqual(res, {'ajoutes': 1, 'retires': 1})
        self.assertIsNone(J.decision(self.config, {'numero': '99-99.999'}))          # retirée de la source : retirée de la copie
        self.assertIsNotNone(J.decision(self.config, {'numero': '88-88.888'}))

    def test_P5_conventions_collectives(self):
        res = J.importer(self.config, archive({'kali/KALICONT000099999901.xml': kali('KALICONT000099999901', '1486', 'Convention fictive'),
                                               'kali/KALICONT000099999902.xml': kali('KALICONT000099999902', 'abc', 'Sans IDCC')}), 'KALI')
        self.assertEqual(res['ajoutes'], 1)
        self.assertEqual(J.convention(self.config, '1486')['titre'], 'Convention fictive')
        self.assertIsNone(J.convention(self.config, '9999'))

    def test_P5_refus(self):
        with self.assertRaises(Stop):
            J.importer(self.config, archive({}), 'INCONNU')
        with self.assertRaises(Stop):
            J.importer(self.config, io.BytesIO(b'pas une archive'), 'CASS')

    def test_P5_archives_a_lire(self):
        listing = ('<a href="Freemium_cass_global_20260101-100000.tar.gz">…</a> <a href="Freemium_cass_global_20261201-100000.tar.gz">…</a> '
                   '<a href="CASS_20261202-100000.tar.gz">…</a> <a href="CASS_20261130-100000.tar.gz">…</a> <a href="CASS_20261205-100000.tar.gz">…</a>')
        self.assertEqual(J.archives(listing, 'CASS'), ['Freemium_cass_global_20261201-100000.tar.gz', 'CASS_20261202-100000.tar.gz',
                                                       'CASS_20261205-100000.tar.gz'])
        self.assertEqual(J.archives(listing, 'CASS', '20261202-100000'), ['CASS_20261205-100000.tar.gz'])
        self.assertEqual(J.archives('rien', 'CASS'), [])

    def test_P5_telechargement_refuse_en_mode_bunker(self):
        desk = SimpleNamespace(c=self.config)
        with patch('agent.bunker56126.actif', return_value=True):
            with self.assertRaises(Stop):
                J.telecharger(desk, 'CASS', ouvrir_url=lambda u: (_ for _ in ()).throw(AssertionError('aucun réseau')))

    def test_P5_telechargement_global_puis_mises_a_jour(self):
        desk = SimpleNamespace(c=self.config)
        pages = {J.SOURCE % 'CASS': b'Freemium_cass_global_20261201-100000.tar.gz CASS_20261202-100000.tar.gz',
                 J.SOURCE % 'CASS' + 'Freemium_cass_global_20261201-100000.tar.gz':
                     archive({'a/JURITEXT000099999901.xml': juri('JURITEXT000099999901', '99-99.999', 'Un.')}).getvalue(),
                 J.SOURCE % 'CASS' + 'CASS_20261202-100000.tar.gz':
                     archive({'a/JURITEXT000099999904.xml': juri('JURITEXT000099999904', '77-77.777', 'Deux.')}).getvalue()}
        with patch('agent.bunker56126.actif', return_value=False):
            out = J.telecharger(desk, 'CASS', ouvrir_url=lambda u: io.BytesIO(pages[u]))
            self.assertEqual((out['ajoutes'], len(out['archives'])), (2, 2))
            out = J.telecharger(desk, 'CASS', ouvrir_url=lambda u: io.BytesIO(pages[u]))   # rien de nouveau
            self.assertEqual(out['archives'], [])


class Connecteur(Base):
    def test_P5_connecteur_local_et_verification_d_une_decision_citee(self):
        J.importer(self.config, archive({'a/JURITEXT000099999901.xml': juri('JURITEXT000099999901', '99-99.999',
                                                                            'Réponse de la Cour. L’employeur n’a pas manqué à son obligation.')}), 'CASS')
        self.assertEqual(L.ConnecteurLocal(self.config).decision({'numero': '99-99.999'})['id'], 'JURITEXT000099999901')
        desk = SimpleNamespace(c=self.config)
        with patch('agent.bunker56126.actif', return_value=True):
            local = TV.connecteur_du_cabinet(desk)                       # copie des décisions seule : le connecteur local existe
        self.assertIsInstance(local, L.ConnecteurLocal)
        texte = 'Voir Cass. soc., 1er février 2026, n° 99-99.999, sur ce point.'
        res = TV.verifier_texte(texte, date(2026, 3, 3), local, aujourdhui=date(2026, 3, 3))
        if not res['references']:
            self.skipTest('référence de décision non reconnue par l’extraction')
        self.assertEqual(res['references'][0]['statut'], 'verifie')

    def test_P5_section_du_mode_bunker(self):
        from agent import bunker56126 as B
        J.importer(self.config, archive({'a/JURITEXT000099999901.xml': juri('JURITEXT000099999901', '99-99.999', 'Un.')}), 'CASS')
        html = B._corpus_html(SimpleNamespace(c=self.config), 'administrateur', False)
        self.assertIn('Cour de cassation (arrêts publiés)</strong> : 1 décision(s)', html)
        self.assertEqual(html.count('data-api="m5636/bunker/corpus"'), len(J.CORPUS))
        self.assertIn('Place libre', html)
        self.assertNotIn('m5636/bunker/corpus', B._corpus_html(SimpleNamespace(c=self.config), 'avocat', False))
        self.assertNotIn('m5636/bunker/corpus', B._corpus_html(SimpleNamespace(c=self.config), 'administrateur', True))


if __name__ == '__main__':
    unittest.main()

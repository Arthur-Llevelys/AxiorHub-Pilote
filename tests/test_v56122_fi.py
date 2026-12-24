"""5.6.122 (lot FI) : pack de droit finlandais (FI1) et source Finlex fermée (FI2).

- FI1 : pack livré « cadrage seulement », non relu ; profil (Europe/Helsinki, euro, finnois et suédois) ; jours fériés avec la nouvelle
  règle ``a_partir_du`` (Saint-Jean et Toussaint finlandaises), veilles qui reportent un délai (loi 150/1930, § 5) ; TVA 25,5 % ;
  choix possible pour le cabinet ou un dossier ; « droit finlandais » reconnu dans une demande ; dossier mixte FR + FI.
- FI2 : fiche Finlex non qualifiée, synchronisation fermée (aucun appel) ; lecture d'un document Akoma Ntoso déjà obtenu.

Aucun réseau ; données fictives (DURAND, MARTIN, DOS-001).
"""
import json
import socket
import unittest
from unittest.mock import patch

from agent import juridiction56120 as J, packs56121 as P
from agent.common import Stop

_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(hote, *args, **kwargs):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('résolution refusée pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *args, **kwargs)


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


AKN = ('<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act name="main"><meta><identification source="#x">'
       '<FRBRWork><FRBRuri value="/akn/fi/act/statute-consolidated/1982/633"/></FRBRWork>'
       '<FRBRExpression><FRBRuri value="/akn/fi/act/statute-consolidated/1982/633/fin@"/><FRBRdate date="2026-01-01" name="dateConsolidated"/>'
       '<FRBRlanguage language="fin"/></FRBRExpression></identification></meta>'
       '<preface><p><docTitle>Korkolaki (kuvitteellinen ote)</docTitle></p></preface><body>'
       '<section eId="sec_4"><num>4 §</num><heading>Viivästyskorko</heading><content><p>Kuvitteellinen säännösteksti viivästyskorosta.</p></content></section>'
       '<section eId="sec_5"><num>5 §</num><content><p>Toinen kuvitteellinen säännös.</p></content></section>'
       '</body></act></akomaNtoso>').encode('utf-8')


class Pack(unittest.TestCase):
    def setUp(self):
        P._CACHE.clear()

    def test_pack_livre_ouvert_non_relu(self):   # 5.6.132 : droit ouvert, toujours annoncé « non relu »
        res = P.charger('FI')
        self.assertTrue(res['valide'] and P._complet(res))
        self.assertEqual((res['pack']['niveau'], res['pack']['relecture']['statut']), ('ouvert', 'non relu'))
        profil = P.piece(None, 'FI', 'profil.json')
        self.assertEqual((profil['fuseau'], profil['devise'], profil['langues']), ('Europe/Helsinki', 'EUR', ['fi', 'sv']))
        metier = P.piece(None, 'FI', 'metier.json')
        self.assertEqual(metier['taxes']['taux_standard'], '25.5')
        self.assertEqual([r['taux'] for r in metier['taxes']['taux_reduits']], ['13.5', '10'])   # 5.6.132 : taux réduits, chacun avec sa source
        self.assertTrue(all(r['source'].startswith('https://www.finlex.fi/') for r in metier['taxes']['taux_reduits']))
        self.assertEqual((metier['delais_procedure']['statut'], metier['delais_procedure']['renvoi']), ('renvoi', 'delais132.calculer'))
        self.assertEqual(metier['delais_procedure']['regles'], [])

    def test_jours_feries_2027_et_regle_a_partir_du(self):
        jours = {x['nom']: x['date'] for x in P.feries('FI', 2027)}
        self.assertEqual(jours['Pitkäperjantai'], '2027-03-26')
        self.assertEqual(jours['Helatorstai'], '2027-05-06')
        self.assertEqual(jours['Juhannusaatto'], '2027-06-25')
        self.assertEqual(jours['Juhannuspäivä'], '2027-06-26')
        self.assertEqual(jours['Pyhäinpäivä'], '2027-11-06')
        self.assertEqual(jours['Itsenäisyyspäivä'], '2027-12-06')
        self.assertEqual({x['nom']: x['date'] for x in P.feries('FI', 2026)}['Pyhäinpäivä'], '2026-10-31')
        erreurs = []
        P._regle_ferie({'nom': 'x', 'type': 'a_partir_du', 'mois': 2, 'jour': 30, 'jour_semaine': 5}, 'r', erreurs)
        self.assertTrue(erreurs)

    def test_droit_choisissable_et_reconnu(self):
        from agent import droits56108 as D, routage56122 as R
        self.assertIn('FI', J.DROITS_CABINET)
        self.assertTrue(J.disponible(None, 'FI'))
        self.assertEqual(J.profil_du_droit('FI')['fuseau'], 'Europe/Helsinki')
        self.assertEqual(D.lire('droit finlandais')['code'], 'FI')
        x = R.plan('Relis le contrat de prestation', cabinet='FI')
        self.assertEqual((x['code'], x['task'], x['templates']), ('FI', 'review', ['pack:FI:review']))
        self.assertEqual(R.plan('Relis le contrat au regard du droit finlandais', cabinet='FR')['status'], 'a_preciser')
        self.assertEqual(R.plan('Relis le contrat au regard du droit finlandais', cabinet='FR', autres=('FI',))['task'], 'review')
        self.assertTrue(R.synthese(['FR', 'FI'])['ue'])


class Finlex(unittest.TestCase):
    def test_fiche_qualifiee_synchronisation_ouverte(self):
        # 5.6.124 (lot 4) : conditions confirmées par le cabinet ; synchronisation écrite (détail : test_v56124_finlex_cendoj)
        from agent import fonds_fi56122 as F, mcp_internationaux5697 as MI, sources5632 as S
        self.assertTrue(S.PROVIDERS['fi_finlex']['qualified'])
        self.assertIs(MI.module('fi_finlex'), F)
        self.assertTrue(F.SYNC_QUALIFIEE)
        self.assertTrue(all(u.startswith('https://opendata.finlex.fi/') for u in F.urls_document('1982/633')))

    def test_lecture_akoma_ntoso(self):
        from agent import fonds_fi56122 as F
        (n,) = F.analyser(AKN, '1982/633')
        self.assertEqual((n['identifiant'], n['langue'], n['zone'], n['nature'], n['a_jour_au']), ('1982/633', 'fi', 'FI', 'consolide', '2026-01-01'))
        self.assertEqual(n['lien'], 'https://www.finlex.fi/fi/lainsaadanto/1982/633')
        self.assertEqual([a['article'] for a in n['articles']], ['4', '5'])
        self.assertEqual(n['articles'][0]['titre'], 'Viivästyskorko')
        self.assertIn('viivästyskorosta', n['articles'][0]['texte'])
        self.assertEqual(F.identifiant_officiel(n, {'cle': '4'}), '1982/633 4 §')
        with self.assertRaises(Stop):
            F.analyser(AKN, '1982/634')
        with self.assertRaises(Stop):
            F.analyser(b'<!DOCTYPE x><akomaNtoso/>')


class Interface(unittest.TestCase):
    """FI3 : cinquième langue d'interface, complète et contrôlée, signalée « à relire » dans le choix de la langue."""

    def test_catalogues_complets_et_marques_a_relire(self):
        from agent import aide5631 as A, ecrans5632 as E, i18n5631 as I
        self.assertIn('fi', I.LANGS)
        self.assertEqual([p for p in I.check() if p[0] == 'fi'], [])
        self.assertEqual([p for p in A.check() if p[0] == 'fi'], [])
        self.assertIn('À RELIRE', json.loads((I.ROOT / 'fi.json').read_text(encoding='utf-8'))['_'])
        menu = I.menu_html('', 'fi')
        self.assertIn('Suomi — käännös tarkistamatta', menu)
        self.assertEqual(I.t('lang.label', 'fi'), 'Käyttöliittymän kieli')
        en, fi = E.dictionary('en'), E.dictionary('fi')
        self.assertEqual({k for k in en if not k.startswith('_')}, {k for k in fi if not k.startswith('_')})

    def test_formats_finnois(self):
        from agent import ecrans5632 as E, i18n5631 as I
        self.assertEqual(I.format_number(1234.5, 'fi'), '1\u00a0234,50')
        fi = E.dictionary('fi')
        self.assertEqual(E.phrase('26/11/2026 09:30', fi), '26.11.2026 klo 9.30')
        self.assertEqual(E.translate_html('<p>Aujourd’hui</p><button>Enregistrer</button>', 'fi'), '<p>Tänään</p><button>Tallenna</button>')


if __name__ == '__main__':
    unittest.main()

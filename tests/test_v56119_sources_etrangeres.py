"""5.6.119 (lot C, C7) : sources étrangères officielles supplémentaires — registres norvégien (Brønnøysund) et tchèque (ARES), droit
fédéral autrichien (RIS) en index local.

Aucun service réel : les registres répondent par un FAUX client (``registres5688.HTTP_FACTORY``) et le RIS par une fausse lecture
(``synchroniser(..., lecture=...)``) ou une archive fictive importée. Données fictives seulement (KERVILAC, ZORVAL, DURAND, numéros
inventés). Toute connexion réseau fait échouer l'essai.
"""
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
import zipfile

from agent import fonds_at56119 as AT, mcp_internationaux5697 as mi, registres5688 as R, registres_etrangers56119 as RE
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
NO, CZ = '912345670', '12345678'
LOI = '10009999'


def _pas_de_reseau(self, adresse):
    raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(adresse))


class FauxClient:
    """Réponses par adresse : octets JSON, ou code HTTP (``404``, ``500``) ; journal des appels (méthode, adresse, corps)."""

    def __init__(self, reponses):
        self.reponses, self.appels = reponses, []

    def __call__(self, origine):
        return self

    def request(self, methode, url, data=None, headers=None, limit=0):
        from agent.erreurs5634 import http_error
        self.appels.append((methode, url, data))
        rep = self.reponses.get((methode, url), self.reponses.get(url))
        if rep is None:
            raise http_error(404, methode, url)
        if isinstance(rep, int):
            raise http_error(rep, methode, url)
        return json.dumps(rep).encode('utf-8')


BRREG_ENTITE = {'organisasjonsnummer': NO, 'navn': 'KERVILAC NORGE AS', 'organisasjonsform': {'kode': 'AS', 'beskrivelse': 'Aksjeselskap'},
                'forretningsadresse': {'adresse': ['Fiktivveien 1'], 'postnummer': '0001', 'poststed': 'OSLO', 'land': 'Norge'},
                'registreringsdatoEnhetsregisteret': '2010-03-04', 'konkurs': False, 'underAvvikling': False}
BRREG_ROLLES = {'rollegrupper': [{'type': {'kode': 'DAGL'}, 'roller': [
    {'type': {'kode': 'DAGL', 'beskrivelse': 'Daglig leder'}, 'person': {'navn': {'fornavn': 'Ola', 'etternavn': 'Zorval'}, 'fodselsdato': '1970-01-01'}, 'fratraadt': False},
    {'type': {'kode': 'LEDE', 'beskrivelse': 'Styrets leder'}, 'person': {'navn': {'fornavn': 'Kari', 'etternavn': 'Durand'}}, 'fratraadt': True}]}]}
ARES_ENTITE = {'ico': CZ, 'obchodniJmeno': 'ZORVAL s.r.o.', 'sidlo': {'textovaAdresa': 'Fiktivní 1, 11000 Praha 1', 'nazevStatu': 'Česká republika'},
               'pravniForma': '112', 'datumVzniku': '2015-06-07', 'datumZaniku': None}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket.socket, 'connect', _pas_de_reseau)
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.client = FauxClient({
            '%s/%s' % (R.BRREG, NO): BRREG_ENTITE, '%s/%s/roller' % (R.BRREG, NO): BRREG_ROLLES,
            '%s/%s' % (R.ARES, CZ): ARES_ENTITE, '%s/%s' % (R.BRREG, '987654321'): 500,
            ('POST', R.ARES + '/vyhledat'): {'pocetCelkem': 1, 'ekonomickeSubjekty': [ARES_ENTITE]},
            R.BRREG + '?navn=KERVILAC&size=5': {'_embedded': {'enheter': [BRREG_ENTITE]}, 'page': {'totalElements': 1}}})
        p = patch.object(R, 'HTTP_FACTORY', self.client)
        p.start()
        self.addCleanup(p.stop)

    def strict(self, valeur=True):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)

    def activer(self, *pays):
        for x in pays:
            R.activer_etranger(self.d, *ADMIN, x, True)


class Registres(Base):
    def test_E01_format_des_numeros(self):
        self.assertEqual(R.numero_etranger('no', '912 345 670'), NO)
        self.assertEqual(R.numero_etranger('CZ', '01234567'), '01234567')
        for pays, numero in (('NO', '12345678'), ('NO', '9123456701'), ('CZ', '123456789'), ('CZ', '0000 0000'), ('NO', 'ABCDEFGHI')):
            with self.assertRaises(Stop) as ex:
                R.numero_etranger(pays, numero)
            self.assertEqual(str(ex.exception), 'numero_etranger_invalide', (pays, numero))
        with self.assertRaises(Stop) as ex:
            R.numero_etranger('SE', '5560000000')
        self.assertEqual(str(ex.exception), 'pays_registre_inconnu')

    def test_E02_desactives_par_defaut_aucun_appel(self):
        self.assertEqual(RE.disponibles(self.d), [])
        for pays, numero in (('NO', NO), ('CZ', CZ)):
            with self.assertRaises(Stop) as ex:
                R.entreprise_etrangere(self.d, pays, numero)
            self.assertEqual(str(ex.exception), 'registre_etranger_desactive')
        self.assertEqual(self.client.appels, [])
        with self.assertRaises(Stop):
            R.activer_etranger(self.d, *AVOCAT, 'NO', True)
        self.assertFalse(R.etranger_actif(self.d, 'NO'))

    def test_E03_normalisation_norvege_avec_dirigeants(self):
        self.activer('NO')
        f = R.entreprise_etrangere(self.d, 'NO', '912 345 670')
        self.assertEqual((f['denomination'], f['forme'], f['etat'], f['date_immatriculation']),
                         ('KERVILAC NORGE AS', 'Aksjeselskap (AS)', 'Active', '2010-03-04'))
        self.assertEqual(f['adresse'], 'Fiktivveien 1, 0001 OSLO, Norge')
        self.assertEqual(f['dirigeants'], [{'nom': 'Ola Zorval', 'qualite': 'Daglig leder', 'type': 'personne physique'}])   # retiré exclu
        self.assertNotIn('1970', json.dumps(f))                                     # jamais la date de naissance
        self.assertIn('NLOD', f['mention'])
        self.assertFalse(f['cache'])
        self.assertTrue(R.entreprise_etrangere(self.d, 'NO', NO)['cache'])          # cache de 24 h
        self.assertEqual(len(self.client.appels), 2)

    def test_E04_normalisation_tcheque_inconnu_et_panne(self):
        self.activer('NO', 'CZ')
        f = R.entreprise_etrangere(self.d, 'CZ', CZ)
        self.assertEqual((f['denomination'], f['adresse'], f['etat'], f['date_immatriculation'], f['forme']),
                         ('ZORVAL s.r.o.', 'Fiktivní 1, 11000 Praha 1, Česká republika', 'Active', '2015-06-07', 'Forme juridique (code 112)'))
        self.assertTrue(f['dirigeants_indisponibles'])                                  # inconnus, pas absents
        self.assertIsNone(R.entreprise_etrangere(self.d, 'CZ', '87654321'))            # 404 : la source ne connaît pas ce numéro
        with self.assertRaises(R.SourceIndisponible):
            R.entreprise_etrangere(self.d, 'NO', '987654321')                          # 500 : panne, jamais « inconnu »
        self.assertEqual(RE.lire(self.d, 'NO', '987654321')['etat'], 'indisponible')

    def test_E05_recherche_par_nom(self):
        self.activer('NO', 'CZ')
        self.assertEqual([r['numero'] for r in R.chercher_etrangere(self.d, 'NO', 'KERVILAC')['resultats']], [NO])
        out = R.chercher_etrangere(self.d, 'CZ', 'ZORVAL')
        self.assertEqual(out['resultats'][0]['denomination'], 'ZORVAL s.r.o.')
        methode, url, corps = self.client.appels[-1]
        self.assertEqual((methode, json.loads(corps)['obchodniJmeno']), ('POST', 'ZORVAL'))
        with self.assertRaises(Stop):
            R.chercher_etrangere(self.d, 'NO', 'ab')

    def test_E06_refus_en_local_strict_cache_compris(self):
        self.activer('NO')
        R.entreprise_etrangere(self.d, 'NO', NO)
        n = len(self.client.appels)
        self.strict()
        for appel in (lambda: R.entreprise_etrangere(self.d, 'NO', NO), lambda: R.chercher_etrangere(self.d, 'NO', 'KERVILAC'),
                      lambda: R.activer_etranger(self.d, *ADMIN, 'CZ', True)):
            with self.assertRaises(Stop) as ex:
                appel()
            self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(len(self.client.appels), n)
        self.assertEqual(RE.disponibles(self.d), [])
        self.assertIn('Bloqué : mode local strict', RE.section_html(self.d))

    def test_E07_fiches_parametres_et_prestataires(self):
        html = RE.section_html(self.d)
        for attendu in ('Registre norvégien', 'Registre tchèque', 'Désactivé', 'NLOD 2.0', '9 chiffres', '8 chiffres', 'Activer'):
            self.assertIn(attendu, html)
        self.activer('CZ')
        self.assertIn('Activé', RE.section_html(self.d))
        from agent.data_policy5689 import _ouvrir
        db = _ouvrir(self.d.c['state_dir'])
        try:
            lignes = {r['id']: r for r in db.execute('SELECT id, admis, hote FROM prestataires5689')}
        finally:
            db.close()
        self.assertEqual((lignes['cz_ares']['hote'], lignes['cz_ares']['admis']), ('ares.gov.cz', 0))
        self.assertEqual(RE.disponibles(self.d)[0]['pays'], 'CZ')


# ---------------------------------------------------------------------------------------------------- droit autrichien (RIS)
def liste(nor_textes, loi=LOI):
    docs = []
    for nor, para, debut, fin in nor_textes:
        brkons = {'Gesetzesnummer': loi, 'ArtikelParagraphAnlage': para, 'Inkrafttretensdatum': debut, 'Dokumenttyp': 'Norm',
                  'GesamteRechtsvorschriftUrl': 'https://ogd.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer=' + loi}
        if fin:
            brkons['Ausserkrafttretensdatum'] = fin
        docs.append({'Data': {'Metadaten': {'Technisch': {'ID': nor, 'Applikation': 'BrKons'},
                                            'Allgemein': {'Geaendert': '2026-10-08', 'DokumentUrl': 'https://ogd.ris.bka.gv.at/eli/fiktiv/' + nor},
                                            'Bundesrecht': {'Kurztitel': 'Fiktives Bundesgesetz', 'BrKons': brkons}},
                              'Dokumentliste': {'ContentReference': {'ContentType': 'MainDocument', 'Urls': {'ContentUrl': [
                                  {'DataType': 'Xml', 'Url': 'https://ogd.ris.bka.gv.at/Dokumente/Bundesnormen/%s/%s.xml' % (nor, nor)}]}}}}})
    return {'OgdSearchResult': {'OgdDocumentResults': {'Hits': {'#text': str(len(docs))}, 'OgdDocumentReference': docs}}}


def risdok(texte, dtd=False):
    entete = '<!DOCTYPE risdok [<!ENTITY x "y">]>' if dtd else ''
    return ('<?xml version="1.0" encoding="utf-8"?>%s<risdok xmlns="http://www.bka.gv.at"><metadaten/><nutzdaten><abschnitt>'
            '<kzinhalt typ="p"><absatz typ="kz">Bundesrecht</absatz></kzinhalt><absatz typ="erltext" ct="artikel_anlage">§ 1</absatz>'
            '<absatz typ="erltext" ct="text">%s</absatz></abschnitt></nutzdaten></risdok>' % (entete, texte)).encode('utf-8')


DOCS = [('NOR90000001', '§ 1', '2000-01-01', '2019-12-31'), ('NOR90000002', '§ 1', '2020-01-01', ''), ('NOR90000003', '§ 2', '2000-01-01', '')]
TEXTES = {'NOR90000001': 'Fiktive alte Fassung des ersten Paragraphen.', 'NOR90000002': 'Fiktive neue Fassung des ersten Paragraphen.',
          'NOR90000003': 'Fiktiver zweiter Paragraph.'}


class Autriche(Base):
    def setUp(self):
        super().setUp()
        p = patch.object(AT, 'PAUSE', 0)
        p.start()
        self.addCleanup(p.stop)
        from agent.sources5632 import _index_racine
        self.racine = _index_racine(self.d)

    def lecture(self, dtd=False, lus=None):
        def lire(url, maximum):
            if lus is not None:
                lus.append(url)
            if url.startswith(AT.API):
                return json.dumps(liste(DOCS)).encode('utf-8')
            nor = url.rsplit('/', 1)[-1][:-4]
            return risdok(TEXTES[nor], dtd=dtd and nor == 'NOR90000003')
        return lire

    def test_E08_desactivee_par_defaut_puis_synchronisation_citable(self):
        self.assertIn('at_ris', mi.FONDS)
        with self.assertRaises(Stop) as ex:
            mi.synchroniser(self.d, 'at_ris', [LOI], lecture=self.lecture())
        self.assertEqual(str(ex.exception), 'synchronisation_desactivee')
        mi.regler_synchronisation(self.d, 'at_ris', True, 'cabinet')
        lus = []
        out = mi.synchroniser(self.d, 'at_ris', [LOI], lecture=self.lecture(lus=lus), owner='cabinet')
        self.assertEqual(out['synchronisation']['resultat'], 'ok', out)
        self.assertEqual(out['index']['articles'], 3)
        self.assertTrue(all(u.startswith(('https://data.bka.gv.at/', 'https://ogd.ris.bka.gv.at/')) for u in lus))
        ancienne = mi.citation(self.racine, 'at_ris', LOI, '§ 1', '2010-05-05')
        self.assertEqual((ancienne['statut'], ancienne['texte']), ('citable', TEXTES['NOR90000001']))
        self.assertEqual(ancienne['fin'], '2019-12-31')
        self.assertEqual(ancienne['identifiant_officiel'], '§ 1 Fiktives Bundesgesetz')
        nouvelle = mi.citation(self.racine, 'at_ris', LOI, '§ 1', '2021-01-01')
        self.assertEqual((nouvelle['statut'], nouvelle['texte']), ('citable', TEXTES['NOR90000002']))
        futur = mi.citation(self.racine, 'at_ris', LOI, '§ 1', '2099-01-01')
        self.assertEqual((futur['statut'], futur['raison']), ('piste_a_verifier', 'index_anterieur_a_la_date_utile'))
        pistes = mi.chercher(self.racine, 'at_ris', 'zweiter Paragraph', quand='2021-01-01')
        self.assertEqual(pistes['results'][0]['article'], '§ 2')
        self.assertTrue(all(r['statut'] == 'piste_a_verifier' for r in pistes['results']))   # une recherche rend des pistes

    def test_E09_echec_conserve_l_index_precedent(self):
        mi.regler_synchronisation(self.d, 'at_ris', True, 'cabinet')
        mi.synchroniser(self.d, 'at_ris', [LOI], lecture=self.lecture(), owner='cabinet')
        avant = mi.etat_index(self.racine, 'at_ris')
        out = mi.synchroniser(self.d, 'at_ris', [LOI], lecture=self.lecture(dtd=True), owner='cabinet')   # DTD : refus avant analyse
        self.assertEqual(out['synchronisation']['resultat'], 'echec')
        self.assertEqual(mi.etat_index(self.racine, 'at_ris')['date'], avant['date'])
        self.assertEqual(mi.citation(self.racine, 'at_ris', LOI, '§ 2', '2021-01-01')['statut'], 'citable')

        def hors_hote(url, maximum):
            return json.dumps(liste(DOCS)).encode('utf-8').replace(b'https://ogd.ris.bka.gv.at/Dokumente', b'https://ris.example.test/Dokumente')
        out = mi.synchroniser(self.d, 'at_ris', [LOI], lecture=hors_hote, owner='cabinet')
        self.assertEqual((out['synchronisation']['resultat'], out['synchronisation']['erreur']), ('echec', 'source_non_officielle'))
        self.assertEqual(mi.etat_index(self.racine, 'at_ris')['date'], avant['date'])

    def test_E10_instantane_importe_reste_piste_a_verifier(self):
        flux = io.BytesIO()
        with zipfile.ZipFile(flux, 'w') as z:
            z.writestr('liste-1.json', json.dumps(liste(DOCS)))
            for nor, texte in TEXTES.items():
                z.writestr('%s.xml' % nor, risdok(texte))
        mi.importer(self.racine, 'at_ris', [(LOI, flux.getvalue())])
        c = mi.citation(self.racine, 'at_ris', LOI, '§ 2', '2021-01-01')
        self.assertEqual((c['statut'], c['raison']), ('piste_a_verifier', 'texte_non_relu_sur_hote_officiel'))
        from agent.versions_texte56119 import RAISONS
        self.assertIn('texte_non_relu_sur_hote_officiel', RAISONS)

    def test_E11_local_strict_aucune_synchronisation(self):
        mi.regler_synchronisation(self.d, 'at_ris', True, 'cabinet')
        self.strict()
        lus = []
        with self.assertRaises(Stop) as ex:
            mi.synchroniser(self.d, 'at_ris', [LOI], lecture=self.lecture(lus=lus), owner='cabinet')
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(lus, [])

    def test_E12_une_disposition_et_identifiants(self):
        mi.regler_synchronisation(self.d, 'at_ris', True, 'cabinet')
        lus = []
        out = mi.synchroniser(self.d, 'at_ris', [LOI + '-2'], lecture=self.lecture(lus=lus), owner='cabinet')
        self.assertEqual(out['index']['articles'], 1)
        self.assertEqual(len([u for u in lus if u.endswith('.xml')]), 1)
        with self.assertRaises(Stop):
            mi.synchroniser(self.d, 'at_ris', ['ABGB'], lecture=self.lecture(), owner='cabinet')

    def test_E13_fiche_parametres_sources(self):
        from agent import web5632
        html = web5632.sources_section(self.d)
        for attendu in ('Droit fédéral autrichien (RIS)', 'Registre norvégien', 'Registre tchèque', 'Service-Public (DILA)', 'CC BY 4.0'):
            self.assertIn(attendu, html)
        guide = web5632.sources_section(self.d, 'guide')
        self.assertNotIn('Registre norvégien', guide)                                 # le guide ne montre que les sources juridiques


from test_v5698_fiche import Fiche as _Fiche  # noqa: E402  (dossiers : faux stockage, aucun réseau)
from test_v5697_dossiers import ADMIN as ADMIN_DOSSIER  # noqa: E402


class Parties(_Fiche):
    def setUp(self):
        super().setUp()
        self.client = FauxClient({'%s/%s' % (R.BRREG, NO): BRREG_ENTITE, '%s/%s/roller' % (R.BRREG, NO): BRREG_ROLLES})
        p = patch.object(R, 'HTTP_FACTORY', self.client)
        p.start()
        self.addCleanup(p.stop)

    def test_E14_verifier_les_parties_pays_choisi_rien_d_ecrit(self):
        import uuid
        from agent import fiche5698 as F, parties56117 as PA
        d = self.dossier(titre='DURAND c/ KERVILAC', client='DURAND')
        partie = F.ajouter_partie(self.desk, ADMIN_DOSSIER, d['id'], {'nom': 'KERVILAC NORGE', 'role': 'adverse', 'type_personne': 'morale',
                                                                      'adresse': 'Fiktivveien 1, Oslo, Norvège'}, uuid.uuid4().hex)
        out = PA.dialogue(self.desk, ADMIN_DOSSIER, d['id'])
        ligne = next(p for p in out['parties'] if p['id'] == partie['id'])
        self.assertEqual(ligne['motif'], 'non_couvert')
        self.assertEqual(out['registres_etrangers'], [])                              # désactivés par défaut : rien proposé
        R.activer_etranger(self.desk, 'cabinet', 'administrateur', 'NO', True)
        self.assertEqual([r['pays'] for r in PA.dialogue(self.desk, ADMIN_DOSSIER, d['id'])['registres_etrangers']], ['NO'])
        lu = PA.registre_etranger(self.desk, ADMIN_DOSSIER, d['id'], partie['id'], 'NO', NO)
        self.assertEqual((lu['etat'], lu['fiche']['denomination']), ('lu', 'KERVILAC NORGE AS'))
        self.assertIn('À reporter vous-même', lu['message'])
        apres = next(p for p in F.parties(self.desk, ADMIN_DOSSIER, d['id'])['parties'] if p['id'] == partie['id'])
        self.assertEqual(apres['version'], partie['version'])                         # la fiche de la partie n'est pas modifiée
        with self.assertRaises(Stop):
            PA.registre_etranger(self.desk, ADMIN_DOSSIER, d['id'], 'partie-inconnue', 'NO', NO)


if __name__ == '__main__':
    unittest.main()

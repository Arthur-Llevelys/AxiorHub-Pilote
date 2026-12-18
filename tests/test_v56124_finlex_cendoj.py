"""5.6.124 (lot 4) : synchronisation Finlex (Finlande, données ouvertes Akoma Ntoso) et adaptateur CENDOJ (Espagne, pages officielles).

Aucun service réel : Finlex répond par une fausse lecture (``synchroniser(..., lecture=...)``), le CENDOJ par une fausse lecture
(``rechercher(..., lecture=...)`` ou ``lecture_officielle`` remplacée). Documents et pages FICTIFS écrits ici (aucun texte de loi ni de
décision réel). Toute connexion réseau fait échouer l'essai.
"""
import socket
from urllib.parse import parse_qs
import unittest
from unittest.mock import patch

from agent import cendoj56124 as C, fonds_fi56122 as F, mcp_internationaux5697 as mi
from agent.common import Stop
from agent.desk import Desk
from agent.erreurs5634 import http_error
import test_agent as fx

LOI = '1999/77'


def _pas_de_reseau(self, adresse):
    raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(adresse))


def akn(langue='fin', nature='statute-consolidated', loi=LOI, texte='Kuvitteellinen säännös.', dtd=False):
    entete = '<!DOCTYPE x [<!ENTITY y "z">]>' if dtd else ''
    return ('%s<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act name="main"><meta><identification source="#x">'
            '<FRBRWork><FRBRuri value="/akn/fi/act/%s/%s"/></FRBRWork>'
            '<FRBRExpression><FRBRuri value="/akn/fi/act/%s/%s/%s@"/>%s'
            '<FRBRdate date="1999-02-01" name="dateIssued"/><FRBRlanguage language="%s"/></FRBRExpression></identification></meta>'
            '<preface><p><docTitle>Kuvitteellinen laki (%s)</docTitle></p></preface><body>'
            '<section eId="sec_1"><num>1 §</num><heading>Otsikko</heading><content><p>%s</p></content></section>'
            '<section eId="sec_2"><num>2 §</num><content><p>Toinen kuvitteellinen säännös.</p></content></section>'
            '</body></act></akomaNtoso>' % (entete, nature, loi, nature, loi, langue,
                                            '<FRBRdate date="2026-06-01" name="dateConsolidated"/>' if nature == 'statute-consolidated' else '',
                                            langue, langue, texte)).encode('utf-8')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, valeur in ((socket.socket, 'connect'),):
            p = patch.object(cible, valeur, _pas_de_reseau)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        for mod in (F, C):
            p = patch.object(mod, 'PAUSE', 0)
            p.start()
            self.addCleanup(p.stop)

    def audits(self, action):
        return [r[0] for r in self.d.db.execute('SELECT data FROM audit WHERE action=?', (action,))]


# ---------------------------------------------------------------------------------------------------- Finlex
class Finlex(Base):
    def setUp(self):
        super().setUp()
        from agent.sources5632 import _index_racine
        self.racine = _index_racine(self.d)

    def lecture(self, reponses, lus):
        def lire(url, maximum):
            lus.append(url)
            rep = reponses.get(url)
            if rep is None:
                raise http_error(404, 'GET', url)
            if isinstance(rep, int):
                raise http_error(rep, 'GET', url)
            return rep
        return lire

    def test_contrat_et_adresses(self):
        self.assertIs(mi.module('fi_finlex'), F)
        self.assertTrue(F.SYNC_QUALIFIEE)
        self.assertEqual(F.PRESTATAIRE[0], 'finlex')
        self.assertEqual(F.urls_document('1982/0633'), [
            'https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated/1982/633/fin%40/main.akn',
            'https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated/1982/633/swe%40/main.akn'])
        self.assertEqual(F.url_document(LOI, 'fin', 'statute'),
                         'https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute/1999/77/fin%40/main.akn')
        self.assertTrue(all(mi.hote_officiel(u, F.HOTES) for u in F.urls_document(LOI)))
        for mauvais in ('1982', '1982/633/1', '../1982/633', 'abcd/1'):
            with self.assertRaises(Stop):
                F.urls_document(mauvais)
        with self.assertRaises(Stop):
            F.url_document(LOI, 'eng')

    def test_analyse_de_la_synchronisation(self):
        fi, sv = F.analyser_synchronisation([akn('fin'), akn('swe'), akn('fin')], LOI)    # doublon de langue ignoré
        self.assertEqual((fi['langue'], sv['langue']), ('fi', 'sv'))
        self.assertEqual((fi['revision'], fi['nature'], fi['a_jour_au']), ('', 'consolide', '2026-06-01'))
        self.assertEqual(fi['lien'], 'https://www.finlex.fi/fi/lainsaadanto/1999/77')
        self.assertEqual(sv['lien'], 'https://www.finlex.fi/sv/lagstiftning/1999/77')
        self.assertEqual([a['article'] for a in fi['articles']], ['1', '2'])
        with self.assertRaisesRegex(Stop, 'format_source_inattendu'):
            F.analyser_synchronisation([], LOI)
        with self.assertRaisesRegex(Stop, 'identifiant_source_invalide'):
            F.analyser_synchronisation([akn(loi='1999/78')], LOI)
        (importe,) = F.analyser(akn(), LOI)                                                  # instantané importé : jamais citable
        self.assertEqual(importe['revision'], 'instantane_importe')

    def test_synchronisation_desactivee_puis_citable(self):
        lus = []
        rep = {F.url_document(LOI, 'fin'): akn('fin'), F.url_document(LOI, 'swe'): akn('swe')}
        with self.assertRaisesRegex(Stop, 'synchronisation_desactivee'):
            mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture(rep, lus))
        self.assertEqual(lus, [])
        mi.regler_synchronisation(self.d, 'fi_finlex', True, 'cabinet')
        out = mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture(rep, lus), owner='cabinet')
        self.assertEqual(out['synchronisation']['resultat'], 'ok', out)
        self.assertEqual(lus, F.urls_document(LOI))
        self.assertEqual(out['index']['articles'], 4)
        c = mi.citation(self.racine, 'fi_finlex', LOI, '1', '2026-06-01')
        self.assertEqual((c['statut'], c['langue'], c['identifiant_officiel']), ('citable', 'fi', '1999/77 1 §'))
        self.assertEqual(mi.citation(self.racine, 'fi_finlex', LOI, '1', '2026-06-01', langue='sv')['lien'],
                         'https://www.finlex.fi/sv/lagstiftning/1999/77#sec_1')
        futur = mi.citation(self.racine, 'fi_finlex', LOI, '1', '2027-01-01')
        self.assertEqual((futur['statut'], futur['raison']), ('piste_a_verifier', 'index_anterieur_a_la_date_utile'))
        from agent.data_policy5689 import _ouvrir
        db = _ouvrir(self.d.c['state_dir'])
        try:
            self.assertIsNotNone(db.execute("SELECT 1 FROM prestataires5689 WHERE id='finlex'").fetchone())   # inscrit, non admis d'office
        finally:
            db.close()
        self.assertTrue(self.audits('sources5697_synchronisation'))

    def test_suedois_absent_et_repli_sur_le_recueil(self):
        mi.regler_synchronisation(self.d, 'fi_finlex', True, 'cabinet')
        lus = []
        rep = {F.url_document(LOI, 'fin', 'statute'): akn('fin', 'statute')}         # ni consolidé ni suédois (404)
        out = mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture(rep, lus), owner='cabinet')
        self.assertEqual(out['synchronisation']['resultat'], 'ok', out)
        self.assertEqual(lus, [F.url_document(LOI, 'fin'), F.url_document(LOI, 'fin', 'statute'), F.url_document(LOI, 'swe')])
        c = mi.citation(self.racine, 'fi_finlex', LOI, '2', '1999-02-01')
        self.assertEqual((c['nature'], c['a_jour_au']), ('original', '1999-02-01'))
        lus.clear()
        out = mi.synchroniser(self.d, 'fi_finlex', ['1999/78'], lecture=self.lecture({}, lus), owner='cabinet')
        self.assertEqual((out['synchronisation']['resultat'], out['synchronisation']['erreur']), ('echec', 'document_source_introuvable'))

    def test_erreurs_rapportees_index_precedent_conserve(self):
        mi.regler_synchronisation(self.d, 'fi_finlex', True, 'cabinet')
        rep = {F.url_document(LOI, 'fin'): akn('fin'), F.url_document(LOI, 'swe'): akn('swe')}
        mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture(rep, []), owner='cabinet')
        avant = mi.etat_index(self.racine, 'fi_finlex')
        for panne, code in ((429, 'http_429'), (503, 'http_503'), (akn('fin', dtd=True), 'xml_dtd_refuse')):
            lus = []
            out = mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture({**rep, F.url_document(LOI, 'fin'): panne}, lus), owner='cabinet')
            self.assertEqual(out['synchronisation']['resultat'], 'echec')
            if code != 'xml_dtd_refuse':
                self.assertEqual(out['synchronisation']['erreur'], code)
                self.assertEqual(lus, [F.url_document(LOI, 'fin')])                     # 429 : arrêt immédiat, aucun repli
            self.assertEqual(mi.etat_index(self.racine, 'fi_finlex')['date'], avant['date'])
        self.assertEqual(mi.citation(self.racine, 'fi_finlex', LOI, '1', '2026-06-01')['statut'], 'citable')

    def test_hote_inconnu_refuse_avant_lecture(self):
        mi.regler_synchronisation(self.d, 'fi_finlex', True, 'cabinet')
        lus = []
        with patch.object(F, 'API', 'https://finlex.example.test/v1'):
            out = mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture({}, lus), owner='cabinet')
        self.assertEqual((out['synchronisation']['resultat'], out['synchronisation']['erreur']), ('echec', 'source_non_officielle'))
        self.assertEqual(lus, [])
        with self.assertRaisesRegex(Stop, 'source_non_officielle'):
            mi.lecture_officielle(F)('https://finlex.example.test/v1/akn/x', 1000)      # client réel : refus avant toute connexion

    def test_local_strict_et_instantane(self):
        mi.regler_synchronisation(self.d, 'fi_finlex', True, 'cabinet')
        lus = []
        with patch('agent.selection_sources5697.local_strict', lambda desk: True):
            with self.assertRaisesRegex(Stop, 'mode_local_strict'):
                mi.synchroniser(self.d, 'fi_finlex', [LOI], lecture=self.lecture({}, lus), owner='cabinet')
        self.assertEqual(lus, [])
        mi.importer(self.racine, 'fi_finlex', [(LOI, akn('fin'))])
        c = mi.citation(self.racine, 'fi_finlex', LOI, '1', '2026-06-01')
        self.assertEqual((c['statut'], c['raison']), ('piste_a_verifier', 'texte_non_relu_sur_hote_officiel'))


# ---------------------------------------------------------------------------------------------------- CENDOJ
PAGE = '''<html><head><title>Buscador</title></head><body><div id="resultados">
<div class="searchresult doc">
  <div class="title"><a href="#" data-link="/search/AN/openDocument/0f0f0f0f0f/20240115" data-roj="STS 9999/2024">STS 9999/2024 - ECLI:ES:TS:2024:9999</a></div>
  <ul class="metadatos"><li><b>Órgano:</b> Tribunal Supremo. Sala de lo Civil</li><li><b>Sede:</b> Madrid</li>
  <li><b>Fecha:</b> 15/01/2024</li><li><b>Tipo Resolución:</b> Sentencia</li><br></ul>
  <div class="summary">Resumen ficticio sobre la responsabilidad contractual.</div>
</div>
<div class="searchresult doc">
  <div class="title"><a href="https://jurisprudencia.example.test/openDocument/x">SAP M 8888/2023</a></div>
  <ul><li>Órgano: Audiencia Provincial. Sección 1</li><li>Fecha: 31/02/2023</li></ul>
</div>
<div class="searchresult doc"><p>Bloque ficticio sin referencia</p></div>
</div><div class="paginacion">Página 1</div></body></html>'''.encode('utf-8')
VIDE = '<html><body><div class="sinresultados">No se han encontrado resultados para la búsqueda.</div></body></html>'.encode('utf-8')
AUTRE = '<html><body><h1>Mantenimiento</h1><p>Servicio no disponible.</p></body></html>'.encode('utf-8')


class Cendoj(Base):
    def setUp(self):
        super().setUp()
        self.assertFalse(C.actif(self.d))                  # 5.6.124 : désactivé par défaut tant qu'il n'est pas éprouvé sur le site réel
        C.regler(self.d, True, 'admin@example.test')

    def lecture(self, reponse, appels):
        def lire(url, corps, maximum):
            appels.append((url, corps))
            if isinstance(reponse, int):
                raise http_error(reponse, 'POST', url)
            return reponse
        return lire

    def test_lecture_stricte_des_resultats(self):
        a, b = C.analyser(PAGE)
        self.assertEqual((a['identifier'], a['ecli'], a['date'], a['type']), ('STS 9999/2024', 'ECLI:ES:TS:2024:9999', '2024-01-15', 'Sentencia'))
        self.assertEqual(a['court'], 'Tribunal Supremo. Sala de lo Civil (Madrid)')
        self.assertEqual(a['official_url'], 'https://www.poderjudicial.es/search/AN/openDocument/0f0f0f0f0f/20240115')
        self.assertIn('STS 9999/2024', a['title'])
        self.assertIn('Resumen ficticio', a['summary'])
        self.assertEqual((b['identifier'], b['ecli'], b['official_url'], b['date']), ('SAP M 8888/2023', '', '', ''))   # lien étranger, date invalide
        self.assertEqual(len(C.analyser(PAGE, limite=1)), 1)
        self.assertEqual(C.analyser(VIDE), [])
        for page in (AUTRE, b'<div class="searchresult"><p>Sin referencia</p></div>', 'é'.encode('utf-8') * (C.MAX_OCTETS + 1)):
            with self.assertRaises(Stop):
                C.analyser(page)

    def test_requete_pseudonymisee_envoyee(self):
        appels = []
        out = C.rechercher(self.d, 'Responsabilidad contractual M. Quentravel 12 000 € le 3 mars 2024 IBAN FR7630006000011234567890189',
                           lecture=self.lecture(PAGE, appels), owner='cabinet')
        self.assertEqual(out['statut'], 'ok', out)
        ((url, corps),) = appels
        self.assertEqual(url, 'https://www.poderjudicial.es/search/search.action')
        champs = parse_qs(corps.decode('ascii'))
        texte = champs['TEXT'][0]
        for secret in ('Quentravel', '12 000', '3 mars', 'FR76', '['):
            self.assertNotIn(secret, texte)
        self.assertIn('Responsabilidad contractual', texte)
        self.assertEqual((champs['databasematch'][0], champs['recordsPerPage'][0]), ('AN', '10'))
        self.assertEqual(out['requete_envoyee'], texte)
        self.assertTrue(out['mention_masques'].startswith('Masqués avant l’envoi'))
        self.assertEqual([r['identifier'] for r in out['resultats']], ['STS 9999/2024', 'SAP M 8888/2023'])
        journal = self.audits('cendoj56124_recherche')
        self.assertTrue(journal and 'Quentravel' not in journal[-1] and 'Responsabilidad' not in journal[-1])   # aucune requête au journal

    def test_erreurs_rapportees_sans_plantage(self):
        for reponse, code in ((429, 'http_429'), (500, 'http_500'), (AUTRE, 'format_source_inattendu')):
            out = C.rechercher(self.d, 'arrendamiento urbano', lecture=self.lecture(reponse, []))
            self.assertEqual((out['statut'], out['erreur'], out['resultats']), ('erreur', code, []))

        def panne(url, corps, maximum):
            raise Stop('delai_http_depasse')
        self.assertEqual(C.rechercher(self.d, 'arrendamiento', lecture=panne)['erreur'], 'delai_http_depasse')
        self.assertEqual(C.rechercher(self.d, '  [PERSONNE] ', lecture=panne)['erreur'], 'requete_vide')
        self.assertEqual(C.rechercher(self.d, 'arrendamiento', base='XX', lecture=panne)['erreur'], 'base_cendoj_invalide')
        with self.assertRaisesRegex(Stop, 'http_429'):                                   # forme attendue par legal_research
            C.lignes(self.d, 'arrendamiento', lecture=self.lecture(429, []))

    def test_hote_inconnu_refuse(self):
        with self.assertRaisesRegex(Stop, 'source_non_officielle'):
            C.lecture_officielle()('https://cendoj.example.test/search/search.action', b'', 1000)   # avant toute connexion
        with self.assertRaisesRegex(Stop, 'source_non_officielle'):
            C.lecture_officielle()('http://www.poderjudicial.es/search/search.action', b'', 1000)    # HTTPS seulement
        with patch.object(C, 'URL_RECHERCHE', 'https://cendoj.example.test/search/search.action'):
            out = C.rechercher(self.d, 'arrendamiento')
        self.assertEqual((out['statut'], out['erreur']), ('erreur', 'source_non_officielle'))

    def test_desactive_local_strict_et_politique(self):
        appels = []
        C.regler(self.d, False, 'cabinet')
        self.assertFalse(C.actif(self.d))
        self.assertEqual(C.rechercher(self.d, 'arrendamiento', lecture=self.lecture(PAGE, appels))['erreur'], 'cendoj_desactive')
        C.regler(self.d, True, 'cabinet')
        with patch('agent.selection_sources5697.motif_juridique', lambda desk, requete='', provider=None: 'nom_de_partie_dans_la_requete'):
            self.assertEqual(C.rechercher(self.d, 'arrendamiento', lecture=self.lecture(PAGE, appels))['erreur'], 'nom_de_partie_dans_la_requete')

        def refus(*a, **k):
            raise Stop('prestataire_non_admis')
        with patch('agent.data_policy5689.exiger', refus):
            self.assertEqual(C.rechercher(self.d, 'arrendamiento', lecture=self.lecture(PAGE, appels))['erreur'], 'prestataire_non_admis')
        self.assertEqual(appels, [])                                                     # aucun envoi dans ces trois cas

    def test_politesse_une_requete_espacee(self):
        attentes = []
        C._DERNIER[0] = __import__('time').monotonic()
        with patch.object(C, 'PAUSE', 3.0), patch('agent.cendoj56124.time.sleep', attentes.append):
            C.rechercher(self.d, 'arrendamiento', lecture=self.lecture(PAGE, []))
        self.assertTrue(attentes and 2.0 < attentes[0] <= 3.0, attentes)

    def test_recherche_juridique_et_catalogue(self):
        from agent import international56109 as I, legal_research as LR
        appels = []
        with patch.object(C, 'lecture_officielle', lambda: self.lecture(PAGE, appels)):
            out = LR.research(self.d, {'question': 'Responsabilidad contractual del arrendador', 'providers': ['cendoj'], 'limit': 5})
        self.assertEqual(len(appels), 1)
        self.assertEqual({x['provider'] for x in out['leads']}, {'cendoj'})
        self.assertEqual(out['leads'][0]['official_url'], 'https://www.poderjudicial.es/search/AN/openDocument/0f0f0f0f0f/20240115')
        self.assertEqual(out['verified_authorities'], [])                                 # pistes : aucune n'est citable sans relecture
        self.assertEqual(out['status'], 'completed')
        with patch.object(C, 'lecture_officielle', lambda: self.lecture(503, [])):
            out = LR.research(self.d, {'question': 'arrendamiento', 'providers': ['cendoj']})
        self.assertEqual(out['errors'], [{'provider': 'cendoj', 'error': 'http_503'}])
        s = I.service('es_cendoj')
        self.assertNotEqual(s['transport'], 'a_qualifier')
        self.assertEqual((s['statut_adaptateur'], s['adaptateur']), ('raccorde', 'cendoj56124'))


if __name__ == '__main__':
    unittest.main()

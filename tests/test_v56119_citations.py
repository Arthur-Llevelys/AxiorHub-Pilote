"""5.6.119, lot C (C1) : citations contrôlées avant restitution.

- trio ``qualite_sources56109.etat_officiel`` sur des réponses simulées de l'hôte officiel (404, recherche exacte vide, texte rendu, délai,
  5xx, réponse illisible, hôte non officiel) : une panne ne produit jamais « Introuvable » ; même trio porté par ``legal_research`` ;
- ``citations56119.controler_reponse`` : référence inventée marquée « À relire » et listée dans « Ce qui n'a pas pu être vérifié » ; article
  rattaché seulement au texte qu'il nomme (pas de rattachement par proximité) ; ECLI et CELEX ; carte « Résultat à valider » et réponse de
  l'assistant ;
- seuil de proximité (0,35 par défaut, réglable par l'administrateur, version et clé d'idempotence) appliqué par ``recherche5695``.

Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test) ; aucun appel réseau (sockets refusés), aucun modèle.
Ce que ces essais ne prouvent pas : la complétude de l'extraction sur des formes de citation inhabituelles.
"""
import socket
import unittest
from unittest.mock import patch

from agent import citations56119 as C, qualite_sources56109 as Q, recherche5695 as R, resultat56118
from agent.common import Stop
from agent.desk import Desk
from agent.erreurs5634 import http_error
from agent.index import DocumentIndex
from agent.legal_research import import_mcp_results, prepare_research_query, verify_official_decision
import test_agent as fx

MID = 'DOS-001'
URL = 'https://www.legifrance.gouv.fr/juri/id/JURITEXT000012345678'
EXTRAIT = 'La réparation intégrale replace la victime dans sa situation antérieure exacte.'
REF = {'identifier': 'JURITEXT000012345678', 'official_url': URL}
TEXTE_DOSSIER = ('Contrat de prestation entre DURAND et la société ZORVAL.\n' + 'Stipulation générale sans portée particulière. ' * 60 +
                 '\nArticle 12 — Préavis : chaque partie peut résilier le contrat moyennant un préavis de trois mois notifié par écrit.\n')
SOURCE_1240 = {'reference': 'Code civil, art. 1240', 'code': 'Code civil', 'article': '1240', 'official_url': 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000032041571',
               'exact_excerpt': 'Tout fait quelconque de l’homme, qui cause à autrui un dommage, oblige celui par la faute duquel il est arrivé à le réparer.'}
INVENTEE = 'Cass. civ. 1re, 12 mars 2020, n° 19-99.999'


def _refuse_reseau(*a, **k):
    raise AssertionError('aucun appel réseau réel dans ces essais')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse_reseau)
            p.start()
            self.addCleanup(p.stop)
        self.f.c['legal_research'] = {'enabled': True, 'official_hosts': [], 'providers': {n: {'enabled': False} for n in ('openlegal', 'openlegi', 'goodlegal', 'pappers')}}
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)


# ================================================================ 1. trio vérifié / introuvable / non vérifié
class Trio(unittest.TestCase):
    def test_404_de_l_hote_officiel_vaut_introuvable(self):
        e = Q.etat_officiel(REF, http_error(404, 'GET', URL))
        self.assertEqual((e['etat'], e['libelle']), ('introuvable', 'Introuvable sur la source officielle'))
        self.assertEqual(Q.etat_officiel(REF, {'statut': 404, 'url': URL})['etat'], 'introuvable')

    def test_recherche_exacte_vide_vaut_introuvable_mais_pas_une_recherche_large(self):
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'recherche_exacte': True, 'resultats': []})['etat'], 'introuvable')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'resultats': []})['etat'], 'non_verifie')

    def test_pannes_jamais_introuvable(self):
        for panne in (Stop('delai_http_depasse'), Stop('connexion_http_indisponible'), http_error(503, 'GET', URL), http_error(500, 'GET', URL),
                      TimeoutError('délai'), OSError('réseau'), {'statut': 502, 'url': URL}, {'statut': 429, 'url': URL}, {'statut': 200, 'url': URL},
                      None, 'texte libre', {'statut': 'illisible', 'url': URL}):
            with self.subTest(panne=repr(panne)[:60]):
                e = Q.etat_officiel(REF, panne)
                self.assertEqual(e['etat'], 'non_verifie')
                self.assertEqual(e['libelle'], 'Non vérifié (source indisponible)')

    def test_404_d_un_hote_non_officiel_n_est_pas_introuvable(self):
        autre = 'https://pistes.example.test/decision/1'
        self.assertEqual(Q.etat_officiel({'identifier': 'X1234', 'official_url': autre}, http_error(404, 'GET', autre))['etat'], 'non_verifie')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 404, 'url': autre})['etat'], 'non_verifie')

    def test_verifie_seulement_si_l_identifiant_figure_dans_la_reponse(self):
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'texte': 'Décision JURITEXT000012345678 du …'})['etat'], 'verifie')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'texte': 'Autre décision JURITEXT000099999999'})['etat'], 'non_verifie')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'resultats': [{'id': 'JURITEXT000012345678'}]})['etat'], 'verifie')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'citable': True})['etat'], 'verifie')
        self.assertEqual(Q.etat_officiel(REF, {'statut': 200, 'url': URL, 'citable': False})['etat'], 'non_verifie')


class TrioDansLaRecherche(Base):
    def officiel(self, url):
        return ('<html><body>Décision JURITEXT000012345678. ' + EXTRAIT + ' Motifs complémentaires suffisamment longs pour un texte officiel.</body></html>').encode()

    def importer(self, fetcher):
        prepared = prepare_research_query(self.d, {'matter': MID, 'question': 'Réparation intégrale du préjudice.', 'providers': ['openlegal']})
        lead = {'title': 'Décision fictive', 'url': 'https://pistes.example.test/1', 'official_url': URL, 'identifier': 'JURITEXT000012345678',
                'exact_excerpt': EXTRAIT, 'court': 'Cour de cassation', 'date': '2026-01-01'}
        return import_mcp_results(self.d, {'query_id': prepared['query_id'], 'provider': 'openlegal', 'anonymized_query': prepared['anonymized_query'],
                                           'results': [lead]}, official_fetcher=fetcher)

    def test_verifie(self):
        r = self.importer(self.officiel)
        self.assertEqual(r['verified_authorities'][0]['etat_officiel'], 'verifie')
        self.assertEqual(r['leads'][0]['etat_officiel_libelle'], 'Vérifié')

    def test_404_officiel_introuvable(self):
        def absent(url):
            raise http_error(404, 'GET', url)
        r = self.importer(absent)
        self.assertEqual(r['errors'][0]['etat_officiel'], 'introuvable')
        self.assertEqual(r['leads'][0]['etat_officiel_libelle'], 'Introuvable sur la source officielle')

    def test_panne_reste_non_verifie(self):
        for erreur in (Stop('delai_http_depasse'), http_error(503, 'GET', URL)):
            def panne(url, erreur=erreur):
                raise erreur
            with self.subTest(erreur=str(erreur)):
                r = self.importer(panne)
                self.assertEqual(r['errors'][0]['etat_officiel'], 'non_verifie')
                self.assertNotEqual(r['leads'][0]['etat_officiel'], 'introuvable')

    def test_verification_officielle_extrait_absent_non_verifie(self):
        r = verify_official_decision(self.d, {'matter': MID, 'official_url': URL, 'identifier': 'JURITEXT000012345678',
                                              'exact_excerpt': 'Cet extrait de plus de trente caractères ne figure pas dans la décision.'}, fetcher=self.officiel)
        self.assertFalse(r['citable'])
        self.assertEqual(r['etat_officiel'], 'non_verifie')


# ================================================================ 2. contrôle avant restitution
class Controle(unittest.TestCase):
    def test_reference_inventee_marquee_et_listee(self):
        texte = ('Selon l’article 1240 du code civil, tout fait oblige à réparer. La Cour l’a rappelé (%s). PAR CES MOTIFS, condamner MARTIN.' % INVENTEE)
        c = C.controler_reponse(texte, [SOURCE_1240])
        self.assertFalse(c['complet'])
        self.assertEqual(c['nombre'], {'detectees': 2, 'rattachees': 1, 'a_relire': 1})
        self.assertIn('n° 19-99.999). [À relire]', c['texte_marque'])
        self.assertNotIn('réparer. [À relire]', c['texte_marque'])
        self.assertEqual(len(c['non_verifie']), 1)
        self.assertIn('19-99.999', c['non_verifie'][0]['libelle'])
        self.assertIn('absente des sources récupérées', c['non_verifie'][0]['libelle'])
        self.assertEqual(c['a_relire'][0]['references'], [c['non_verifie'][0]['reference']])

    def test_reference_presente_dans_une_source_recuperee_rattachee(self):
        source = {'reference': 'Cass. civ. 1re, 12 mars 2020, n° 19-99.999', 'identifier': '19-99.999', 'exact_excerpt': 'Motifs fictifs.'}
        c = C.controler_reponse('La Cour l’a rappelé (%s).' % INVENTEE, [source])
        self.assertTrue(c['complet'])
        self.assertEqual(c['texte_marque'], 'La Cour l’a rappelé (%s).' % INVENTEE)

    def test_article_rattache_seulement_au_texte_nomme(self):
        sources = [SOURCE_1240]
        self.assertTrue(C.controler_reponse('Article 1240 du code civil applicable.', sources)['complet'])
        autre_code = C.controler_reponse('Article 1240 du code de commerce applicable.', sources)
        self.assertEqual(autre_code['non_verifie'][0]['motif'], 'absente_des_sources')
        sans_texte = C.controler_reponse('L’article 1240 est applicable.', sources)
        self.assertEqual(sans_texte['non_verifie'][0]['motif'], 'texte_non_nomme')
        # une source qui ne nomme pas son code ne rattache aucun article cité avec un code (pas de proximité)
        sans_code = C.controler_reponse('Article 1240 du code civil applicable.', [{'title': 'Extrait', 'excerpt': 'aux termes de l’article 1240, …'}])
        self.assertEqual(sans_code['non_verifie'][0]['motif'], 'absente_des_sources')

    def test_ecli_celex_et_pourvoi(self):
        texte = 'Voir ECLI:FR:CCASS:2021:C100123. Le règlement 32016R0679 s’applique. Pourvoi n° 21-12.345 rejeté.'
        c = C.controler_reponse(texte, [])
        self.assertEqual({r['type'] for r in c['references']}, {'ecli', 'celex', 'decision'})
        self.assertEqual(c['nombre']['a_relire'], 3)
        ok = C.controler_reponse(texte, [{'ecli': 'ECLI:FR:CCASS:2021:C100123', 'celex': '32016R0679', 'identifier': '21-12.345'}])
        self.assertTrue(ok['complet'], ok['non_verifie'])

    def test_abreviations_ne_coupent_pas_la_phrase(self):
        c = C.controler_reponse('Il est jugé que la faute est caractérisée (Cass. civ. 2e, 3 févr. 2022, n° 20-11.111). Suite.', [])
        self.assertEqual(c['a_relire'][0]['phrase'], 'Il est jugé que la faute est caractérisée (Cass. civ. 2e, 3 févr. 2022, n° 20-11.111).')

    def test_texte_sans_reference_inchange(self):
        c = C.controler_reponse('Aucune référence ici. Rien à relire.', [])
        self.assertTrue(c['complet'])
        self.assertEqual(c['texte_marque'], 'Aucune référence ici. Rien à relire.')

    def test_sources_de_mission_ecarte_les_pistes_et_les_contenus_de_modele(self):
        par_type = {'recherche': [{'sources_juridiques': [SOURCE_1240], 'items': [{'texte': INVENTEE, 'statut': 'piste_non_verifiee'}]}],
                    'lecture_pieces': [{'items': [{'name': 'Conclusions adverses', 'excerpt': 'au visa de l’article 1231-1 du code civil'}]}],
                    'section': [{'paragraphes': [{'texte': INVENTEE}]}], 'analyse': [{'items': [{'texte': INVENTEE}]}]}
        sources = C.sources_de_mission(par_type)
        c = C.controler_reponse('Articles 1240 et 1231-1 du code civil ; %s.' % INVENTEE, sources)
        self.assertEqual([x['motif'] for x in c['non_verifie']], ['absente_des_sources'])
        self.assertIn('19-99.999', c['non_verifie'][0]['reference'])

    def test_carte_resultat_marque_et_liste(self):
        elements = [resultat56118.element('acte_word', 'Conclusions (Word)', 'acte', '/Dossiers/DOS-001/c.docx', 'a' * 64)]
        texte = 'Discussion : la jurisprudence est constante (%s). PAR CES MOTIFS.' % INVENTEE
        carte = resultat56118.carte('', elements, ['PDF : non produit.'], controle={'texte': texte, 'sources': [SOURCE_1240]})
        self.assertTrue(carte['reste_a_verifier'][0].startswith('À relire : « Discussion : la jurisprudence est constante'))
        self.assertTrue(any(x.startswith('Ce qui n’a pas pu être vérifié : « ') and '19-99.999' in x for x in carte['reste_a_verifier']))
        self.assertIn('PDF : non produit.', carte['reste_a_verifier'])
        self.assertFalse(carte['citations']['complet'])
        self.assertEqual(carte['citations']['titre_non_verifie'], 'Ce qui n’a pas pu être vérifié')
        sans = resultat56118.carte('', elements, ['PDF : non produit.'])
        self.assertNotIn('citations', sans)
        self.assertNotEqual(carte['empreinte'], sans['empreinte'])   # les lignes ajoutées entrent dans l'empreinte validée

    def test_reponse_assistant_annotee(self):
        result = {'answer': 'La responsabilité est engagée (%s).' % INVENTEE, 'source_ids': [], 'limits': ['Limite existante.']}
        c = C.annoter_reponse(result, [{'id': 'S1', 'kind': 'piece', 'excerpt': TEXTE_DOSSIER}])
        self.assertFalse(c['complet'])
        self.assertTrue(result['answer'].endswith('[À relire]'))
        self.assertEqual(result['limits'][0], 'Limite existante.')
        self.assertTrue(result['limits'][1].startswith('Ce qui n’a pas pu être vérifié : « '))
        propre = {'answer': 'Rien à signaler.', 'limits': []}
        C.annoter_reponse(propre, [])
        self.assertEqual(propre, {'answer': 'Rien à signaler.', 'limits': []})

    # 5.6.119 (lot 0, 0.10) : le raccord des producteurs (missions, actes, réponses de l'assistant) est vérifié par son effet dans le
    # parcours P119e (décision inventée → « À relire » dans la carte), pas par la lecture du code source.


# ================================================================ 3. seuil de proximité
class Seuil(Base):
    def setUp(self):
        super().setUp()
        self.index = DocumentIndex(self.f.c['state_dir'])
        self.addCleanup(self.index.db.close)
        self.index.put_source(MID, '/Dossiers/DEMO/Contrat ZORVAL.txt', TEXTE_DOSSIER, '"v1"', '2026-01-10', 'document')
        R._CACHE.clear()

    def test_defaut_0_35(self):
        self.assertEqual(C.SEUIL_DEFAUT, 0.35)
        self.assertEqual(C.seuil(self.d), 0.35)
        self.assertEqual(C.reglage(self.d)['version'], 0)

    def test_proximite(self):
        self.assertEqual(C.proximite('préavis résiliation contrat', 'Chaque partie peut résilier le contrat moyennant un préavis.'), 1.0)
        self.assertEqual(C.proximite('succession testament notaire', 'Chaque partie peut résilier le contrat.'), 0.0)
        self.assertEqual(C.proximite('?', 'texte'), 1.0)

    def test_passage_assez_proche_rendu(self):
        r = C.recherche(self.d, MID, 'préavis de résiliation du contrat', 5, index=self.index, memoire=False)
        self.assertTrue(r['passages'])
        self.assertFalse(r['message'])
        self.assertGreaterEqual(r['passages'][0]['proximite'], 0.35)

    def test_sous_le_seuil_aucun_passage_et_trois_pistes(self):
        r = C.recherche(self.d, MID, 'Quelle est la part successorale du conjoint survivant selon le testament ?', 5, index=self.index, memoire=False,
                        min_relative=0.9)
        self.assertEqual(r['passages'], [])
        self.assertEqual(r['message'], 'Aucun passage du dossier ne répond assez précisément à la question.')
        self.assertTrue(1 <= len(r['pistes']) <= 3)
        self.assertEqual(R.passages(self.d, MID, 'Quelle est la part successorale du conjoint survivant selon le testament ?', 5, index=self.index,
                                    memoire=False, min_relative=0.9), [])

    def test_passages_lit_le_reglage(self):
        q = 'Le préavis de trois mois et la succession du testament ?'
        self.assertTrue(R.passages(self.d, MID, q, 5, index=self.index, memoire=False))
        C.enregistrer_seuil(self.d, 'admin@example.test', 'administrateur', '0,95', 0, 'cle-seuil-0001')
        self.assertEqual(C.seuil(self.d), 0.95)
        R._CACHE.clear()
        self.assertEqual(R.passages(self.d, MID, q, 5, index=self.index, memoire=False), [])
        self.assertTrue(R.passages(self.d, MID, q, 5, index=self.index, memoire=False, min_relative=0))

    def test_reglage_administrateur_version_et_idempotence(self):
        with self.assertRaises(Stop) as e:
            C.enregistrer_seuil(self.d, 'avocat@example.test', 'avocat', 0.5, 0, 'cle-seuil-0002')
        self.assertEqual(str(e.exception), 'role_insuffisant')
        r = C.enregistrer_seuil(self.d, 'admin@example.test', 'administrateur', 0.5, 0, 'cle-seuil-0003')
        self.assertEqual((r['seuil'], r['version']), (0.5, 1))
        self.assertEqual(C.enregistrer_seuil(self.d, 'admin@example.test', 'administrateur', 0.5, 0, 'cle-seuil-0003')['version'], 1)   # rejoué
        with self.assertRaises(Stop) as e:
            C.enregistrer_seuil(self.d, 'admin@example.test', 'administrateur', 0.6, 0, 'cle-seuil-0004')
        self.assertEqual(str(e.exception), 'version_perimee')
        for mauvais in ('0', '1', 'abc', '0.99'):
            with self.subTest(mauvais=mauvais), self.assertRaises(Stop) as e:
                C.enregistrer_seuil(self.d, 'admin@example.test', 'administrateur', mauvais, 1, 'cle-seuil-%s' % mauvais.replace('.', 'x').ljust(8, 'z'))
            self.assertEqual(str(e.exception), 'seuil_invalide')
        audit = self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='citations56119_seuil'").fetchone()[0]
        self.assertEqual(audit, 1)

    def test_section_et_droits(self):
        html = C.section_html(self.d, '', 'administrateur')
        self.assertIn('Recherche dans les documents', html)
        self.assertIn('value="0.35"', html)
        self.assertNotIn('<form', C.section_html(self.d, '', 'avocat'))
        self.assertTrue(C.allowed('administrateur', 'POST', 'm56119/citations/seuil'))
        self.assertFalse(C.allowed('avocat', 'POST', 'm56119/citations/seuil'))
        self.assertTrue(C.allowed('assistant', 'GET', 'm56119/citations/reglage'))
        self.assertFalse(C.allowed('administrateur', 'DELETE', 'm56119/citations/seuil'))
        for code in ('aucun_passage_assez_proche', 'seuil_invalide', 'version_perimee'):
            self.assertIn(code, C.MESSAGES)



class ArticleRepris(unittest.TestCase):
    """5.6.135 : un article nommé avec son code, puis repris seul, n'est pas une référence inconnue."""
    SOURCE = [{'reference': 'Article 700 du Code de procédure civile', 'excerpt': 'Le juge condamne la partie perdante.'}]

    def test_code_nomme_ailleurs_dans_l_ecrit(self):
        from agent.citations56119 import controler_reponse
        r = controler_reponse("Selon l'article 700 du Code de procédure civile, il paie. Une somme est due au titre de l'article 700.", self.SOURCE)
        self.assertEqual(r['non_verifie'], [])

    def test_deux_codes_ou_aucun_le_doute_reste(self):
        from agent.citations56119 import controler_reponse
        for t in ("L'article 700 du Code de procédure civile et l'article 700 du Code civil existent. L'article 700 s'applique.", "Une somme est due au titre de l'article 700."):
            self.assertTrue(controler_reponse(t, self.SOURCE)['non_verifie'], t)

    def test_un_acte_ne_porte_pas_la_marque(self):
        from agent.citations56119 import annoter_reponse
        r = {'answer': "Une somme est due au titre de l'article 700.", 'limits': []}
        annoter_reponse(r, self.SOURCE, marquer=False)
        self.assertNotIn('À relire', r['answer'])
        self.assertEqual(len(r['limits']), 1)


class ListesDArticles(unittest.TestCase):
    """5.6.135 : un seul nom de code vaut pour toute la liste ; un article sans code reste signalé."""
    SOURCES = [{'code': 'Code de la propriété intellectuelle', 'article': a} for a in ('L122-6', 'L714-1', 'L131-3')] + [{'code': 'Code civil', 'article': a} for a in ('1170', '1171')]

    def _manques(self, texte):
        from agent import citations56119
        return [x['reference'] for x in citations56119.controler_reponse(texte, self.SOURCES)['non_verifie']]

    def test_liste_rattachee(self):
        self.assertEqual(self._manques('Textes lus : L122-6, L714-1 et L131-3 du Code de la propriété intellectuelle ; Code civil, articles 1170 et 1171.'), [])

    def test_article_hors_des_sources_ou_sans_code_reste_signale(self):
        self.assertTrue(self._manques('Voir L122-9 et L131-3 du Code de la propriété intellectuelle.'))
        self.assertTrue(self._manques('L’article L. 1471-1 fixe le délai.'))
        self.assertTrue(self._manques('Les articles 1240 et 1241. Le Code civil est clair.'))


if __name__ == '__main__':
    unittest.main()

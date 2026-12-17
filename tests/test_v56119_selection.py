"""5.6.119, lot C (C6) : choix des sources par le code, en deux temps (``selection_sources5697.choisir``).

- famille choisie d'abord (France, Union européenne, registres, étranger par pays, États-Unis) sur la question anonymisée, par mots-clés et,
  si l'index sémantique local est actif, par sa proximité (simulée ici) ; puis l'outil ; le modèle ne choisit pas ;
- marquage ``reseau`` / ``local`` de chaque outil ; mode local strict : seuls les outils locaux, aucun appel tenté ;
- groupes activables par l'administrateur ; « lecture seule » (activée par défaut) prioritaire, même sur un outil demandé nommément.

Connecteurs fictifs (``*.example.test``), aucun appel réseau (transport MCP remplacé, sockets refusés), aucun modèle.
Ce que ces essais ne prouvent pas : la pertinence du choix sur les vraies questions du cabinet (liste de mots à enrichir à l'usage).
"""
import socket
import unittest
from unittest.mock import patch

from agent import selection_sources5697 as S
from agent.common import Stop
from agent.desk import Desk
from agent.sources5632 import item_id
import test_agent as fx


def _refuse_reseau(*a, **k):
    raise AssertionError('aucun appel réseau réel dans ces essais')


def _connecteur(pid, transport=None):
    item = {'id': item_id(pid), 'provider': pid, 'kind': 'connector', 'name': pid, 'enabled': True, 'external_data_allowed': True,
            'purposes': ['legal_analysis'], 'endpoint': 'https://%s.example.test/mcp' % pid,
            'last_test': {'status': 'ok', 'tool_specs': [{'name': 'search', 'inputSchema': {'type': 'object'}}]}}
    if transport:
        item['transport'] = transport
        item.pop('endpoint')
    return item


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
        self.d.c['lawve_extensions'] = {item_id(pid): _connecteur(pid) for pid in ('openlegi', 'eulex', 'pappers_mcp', 'canlii')}
        self.d.c['lawve_extensions'][item_id('de_bund')] = _connecteur('de_bund', 'integre')
        self.appels = []
        p = patch('agent.mcp5614.search', side_effect=lambda *a, **k: self.appels.append(a) or {'status': 'ok', 'rows': []})
        p.start()
        self.addCleanup(p.stop)

    def local_strict(self, bases=False):
        # 5.6.123 : bases=False = isolement complet choisi par le cabinet (sinon les bases de droit public restent admises)
        self.d.setting('politique5689', {'mode': 'local_strict', 'revision': 1, 'bases_juridiques': bases})


class Familles(Base):
    def test_marquage_reseau_local(self):
        cat = S.catalogue_marque()
        self.assertEqual(cat['de_bund']['acces'], 'local')
        self.assertEqual(cat['openlegi']['acces'], 'reseau')
        self.assertEqual(cat['pappers_mcp']['familles'], ['registres'])
        self.assertEqual(cat['de_bund']['familles'], ['etranger'])
        self.assertEqual(cat['de_bund']['pays'], ['DE'])
        self.assertEqual(set(cat['justicelibre']['familles']), {'france', 'ue'})
        self.assertTrue(all(v['acces'] in ('reseau', 'local') for v in cat.values()))

    def test_famille_choisie_d_abord(self):
        cas = {'Quelle est la jurisprudence de la Cour de cassation sur l’article 1240 du code civil ?': ('france', 'FR'),
               'La directive et le règlement (UE) sur les données : que dit la CJUE ?': ('ue', ''),
               'Qui est le dirigeant de la société [DONNEE_IDENTITE_1] et son SIREN ?': ('registres', 'FR'),
               'Responsabilité délictuelle en droit allemand selon le BGB': ('etranger', 'DE'),
               'Délai de prescription au Québec pour une action civile': ('etranger', 'CA'),
               'Precedent of the Supreme Court of the United States, federal court, Delaware': ('americain', 'US')}
        for question, attendu in cas.items():
            with self.subTest(question=question):
                f, p, _, motif = S.choisir_famille(question)
                self.assertEqual((f, p), attendu)
                self.assertEqual(motif, 'proximite_locale')
        self.assertEqual(S.choisir_famille('Bonjour')[0::3], ('france', 'famille_par_defaut'))
        self.assertEqual(S.choisir_famille('Bonjour', zones=['DE-BUND'])[:2], ('etranger', 'DE'))

    def test_semantique_locale_si_active(self):
        def fausse(question, descriptions):
            return [0.9 if 'américain' in d else 0.1 for d in descriptions]
        self.assertEqual(S.choisir_famille('Une question sans mot-clé', semantique=fausse)[0], 'americain')
        self.assertIsNone(S.semantique_locale(self.d))   # index sémantique inactif : mots-clés seuls, sans erreur

    def test_outils_de_la_famille_seulement(self):
        r = S.choisir(self.d, 'Responsabilité selon l’article 1240 du code civil et la Cour de cassation')
        self.assertEqual(r['famille'], 'france')
        self.assertEqual(r['ids'], ('openlegi',))
        self.assertEqual(r['ecartes'].get('eulex'), 'hors_famille')
        self.assertEqual(r['ecartes'].get('de_bund'), 'hors_famille')
        self.assertEqual(r['outils'][0]['acces'], 'reseau')
        self.assertIn('Famille retenue : France', r['explication'])
        r = S.choisir(self.d, 'Responsabilité délictuelle en droit allemand (BGB)')
        self.assertEqual((r['famille'], r['pays'], r['ids']), ('etranger', 'DE', ('de_bund',)))
        self.assertEqual(r['ecartes'].get('canlii'), 'hors_famille')   # étranger, mais autre pays
        r = S.choisir(self.d, 'Comptes annuels et dirigeant de la société')
        self.assertEqual(r['ids'], ('pappers_mcp',))
        self.assertEqual(self.appels, [])   # aucun appel pendant le choix

    def test_source_demandee_nommement_garde_ses_regles(self):
        r = S.choisir(self.d, 'Article 1240 du code civil', demande=['eulex'])
        self.assertEqual(r['ids'], ('eulex',))   # une source nommée n'est pas écartée pour sa famille
        with self.assertRaises(Stop):
            S.choisir(self.d, 'Article 1240 du code civil', demande=['inconnue'])


class LocalStrict(Base):
    def test_seuls_les_outils_locaux_aucun_appel(self):
        self.local_strict()
        r = S.choisir(self.d, 'Responsabilité délictuelle en droit allemand (BGB)')
        self.assertTrue(r['local_strict'])
        self.assertEqual(r['ids'], ('de_bund',))
        self.assertEqual([o['acces'] for o in r['outils']], ['local'])
        r = S.choisir(self.d, 'Article 1240 du code civil et Cour de cassation')
        self.assertEqual(r['ids'], ())
        self.assertEqual(r['ecartes'].get('openlegi'), 'mode_local_strict')
        self.assertIn('Mode local strict', r['explication'])
        self.assertIn('Aucune source utilisable', r['explication'])
        r = S.choisir(self.d, 'Article 1240 du code civil', demande=['openlegi'])
        self.assertEqual((r['ids'], r['ecartes']['openlegi']), ((), 'mode_local_strict'))
        self.local_strict(bases=True)                                   # 5.6.123 : réglage par défaut : la base de droit public est retenue
        r = S.choisir(self.d, 'Article 1240 du code civil', demande=['openlegi'])
        self.assertEqual(r['ids'], ('openlegi',))
        self.assertEqual(self.appels, [])
        self.assertEqual(self.appels, [])


class Reglages(Base):
    def test_defaut_lecture_seule_et_groupes_actifs(self):
        r = S.reglages(self.d)
        self.assertTrue(r['lecture_seule'])
        self.assertTrue(all(r['groupes'].values()))
        self.assertEqual(set(r['groupes']), set(S.FAMILLES))

    def test_groupe_desactive_ecarte_meme_demande(self):
        S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'groupes': ['france', 'ue', 'etranger', 'americain'], 'version': 0, 'cle': 'sel-cle-0001'})
        r = S.choisir(self.d, 'SIREN et dirigeant de la société')
        self.assertEqual(r['ids'], ())
        self.assertEqual(r['ecartes']['pappers_mcp'], 'groupe_desactive')
        r = S.choisir(self.d, 'SIREN et dirigeant de la société', demande=['pappers_mcp'])
        self.assertEqual(r['ecartes']['pappers_mcp'], 'groupe_desactive')

    def test_ecriture_des_reglages(self):
        with self.assertRaises(Stop) as e:
            S.enregistrer_reglages(self.d, 'avocat@example.test', 'avocat', {'groupes': [], 'version': 0, 'cle': 'sel-cle-0002'})
        self.assertEqual(str(e.exception), 'role_insuffisant')
        r = S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'groupes': 'france,ue', 'lecture_seule': 'oui', 'version': 0, 'cle': 'sel-cle-0003'})
        self.assertEqual((r['version'], r['groupes']['registres'], r['lecture_seule']), (1, False, True))
        self.assertEqual(S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'groupes': [], 'version': 0, 'cle': 'sel-cle-0003'})['version'], 1)
        with self.assertRaises(Stop) as e:
            S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'groupes': [], 'version': 0, 'cle': 'sel-cle-0004'})
        self.assertEqual(str(e.exception), 'version_perimee')
        with self.assertRaises(Stop) as e:
            S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'groupes': ['lune'], 'version': 1, 'cle': 'sel-cle-0005'})
        self.assertEqual(str(e.exception), 'groupe_inconnu')
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='selection56119_reglages'").fetchone()[0], 1)


class LectureSeule(Base):
    OUTILS = [{'name': 'search_decisions'}, {'name': 'get_law_article'}, {'name': 'create_contract'}, {'name': 'deposerActe'},
              {'name': 'update_record', 'annotations': {'readOnlyHint': True}}, {'name': 'lire_fiche', 'annotations': {'destructiveHint': True}}]

    def test_detection_des_outils_d_ecriture(self):
        self.assertEqual([S.outil_en_ecriture(t) for t in self.OUTILS], [False, False, True, True, False, True])

    def test_lecture_seule_prioritaire_meme_nommee(self):
        permis = [t['name'] for t in S.outils_permis(self.d, self.OUTILS)]
        self.assertEqual(permis, ['search_decisions', 'get_law_article', 'update_record'])
        with self.assertRaises(Stop) as e:
            S.outils_permis(self.d, self.OUTILS, nomme='create_contract')
        self.assertEqual(str(e.exception), 'outil_lecture_seule')
        with self.assertRaises(Stop):
            S.outils_permis(self.d, self.OUTILS, nomme='envoyer_courrier')   # inconnu mais d'écriture par son nom : refusé
        self.assertEqual(len(S.outils_permis(self.d, self.OUTILS, nomme='search_decisions')), 3)
        S.enregistrer_reglages(self.d, 'admin@example.test', 'administrateur', {'lecture_seule': False, 'version': 0, 'cle': 'sel-cle-0006'})
        self.assertEqual(len(S.outils_permis(self.d, self.OUTILS, nomme='create_contract')), 6)

    def test_ecran_et_droits(self):
        html = S.section_html(self.d)
        for morceau in ('Choix des sources', 'Lecture seule', 'Sur ce serveur (local)', 'Par le réseau', 'name="groupes"'):
            self.assertIn(morceau, html)
        self.assertNotIn('<form', S.section_html(self.d, 'avocat'))
        self.assertTrue(S.allowed('assistant', 'GET', 'm56119/selection/catalogue'))
        self.assertTrue(S.allowed('administrateur', 'POST', 'm56119/selection/reglages'))
        self.assertFalse(S.allowed('avocat', 'POST', 'm56119/selection/reglages'))
        self.assertIn('outil_lecture_seule', S.MESSAGES)


if __name__ == '__main__':
    unittest.main()

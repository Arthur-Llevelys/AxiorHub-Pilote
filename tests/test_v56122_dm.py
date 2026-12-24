"""5.6.122 (lot DM) : deux droits applicables (exemple : cabinet franco-espagnol).

- DM1 : « Droits pratiqués » du cabinet — un droit principal (devise, taxes, facturation, fuseau) et jusqu'à trois droits secondaires.
- DM2 : fiche du dossier — un droit, ou deux (dossier mixte « FR + ES »).
- DM3 : routage — une analyse par droit, puis une synthèse qui distingue ce qui relève de chaque droit et signale les points de conflit.
- DM4 : recherche — une question interroge les sources de chaque droit ; résultats rangés par droit.

Aucun réseau : toute résolution de nom hors de 127.0.0.1, localhost et ::1 est refusée. Données fictives (DURAND, MARTIN, DOS-001).
"""
import json
import socket
import unittest
from unittest.mock import patch

from agent import juridiction56120 as J
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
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


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        J._PRETS.clear()
        self.addCleanup(J._PRETS.clear)
        J.ensure_schema(self.d)
        self.n = 0

    def cle(self):
        self.n += 1
        return 'cle-dm-%04d' % self.n

    def pratiquer(self, *codes, acteur=ADMIN):
        v = J._secondaires_bruts(self.d)['version']
        return J.enregistrer_droits_secondaires(self.d, *acteur, {'codes': list(codes), 'version': v, 'cle': self.cle()})

    def mixte(self, premier, second, acteur=AVOCAT):
        v = J.etat_dossier(self.d, 'DOS-001')['version']
        return J.enregistrer_droit_dossier(self.d, *acteur, 'DOS-001', {'droit': premier, 'secondaire': second, 'version': v, 'cle': self.cle()})


class DroitsPratiques(Base):
    def test_principal_et_secondaires(self):
        self.assertEqual(J.droits_pratiques(self.d), ['FR'])
        out = self.pratiquer('ES')
        self.assertEqual(out['codes'], ['ES'])
        self.assertIn('suivent le droit principal', out['message'])
        self.assertEqual(J.droits_pratiques(self.d), ['FR', 'ES'])
        self.assertEqual(J.droit_cabinet(self.d), 'FR')                        # devise, taxes, facturation, fuseau : inchangés
        self.assertEqual(J.profil(self.d)['devise'], J.profil_du_droit('FR')['devise'])
        self.assertEqual(J.fuseau(self.d), J.fuseau_du_droit('FR'))

    def test_controles(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            self.pratiquer('ES', acteur=AVOCAT)
        with self.assertRaisesRegex(Stop, 'droit_non_pris_en_charge'):
            self.pratiquer('CA-AB')                                                  # pack non installé
        with self.assertRaisesRegex(Stop, 'trop_de_droits'):
            self.pratiquer('ES', 'DE', 'US', 'CA-QC')
        self.pratiquer('FR', 'ES', 'ES')                                          # le principal et les doublons sont ignorés
        self.assertEqual(J.droits_secondaires_cabinet(self.d), ['ES'])
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            J.enregistrer_droits_secondaires(self.d, *ADMIN, {'codes': ['DE'], 'version': 0, 'cle': self.cle()})
        cle = self.cle()
        v = J._secondaires_bruts(self.d)['version']
        J.enregistrer_droits_secondaires(self.d, *ADMIN, {'pratique': {'DE': True, 'ES': False}, 'version': v, 'cle': cle})
        self.assertEqual(J.droits_secondaires_cabinet(self.d), ['DE'])
        rejoue = J.enregistrer_droits_secondaires(self.d, *ADMIN, {'pratique': {'DE': True}, 'version': v, 'cle': cle})   # même clé : idempotent
        self.assertEqual(rejoue['version'], v + 1)

    def test_droit_desactive_n_est_plus_rendu(self):
        self.pratiquer('ES')
        with patch('agent.droit56122.desactives', return_value={'ES'}):
            self.assertEqual(J.droits_pratiques(self.d), ['FR'])
        self.assertEqual(J._secondaires_bruts(self.d)['codes'], ['ES'])           # rien n'est effacé


class DossierMixte(Base):
    def test_un_puis_deux_droits(self):
        self.assertEqual(J.droits(self.d, 'DOS-001'), ['FR'])
        out = self.mixte('', 'ES')
        self.assertEqual((out['effectif'], out['secondaire']), ('FR', 'ES'))
        self.assertIn('Dossier mixte', out['message'])
        self.assertEqual(J.droits(self.d, 'DOS-001'), ['FR', 'ES'])
        self.assertEqual(J.droit(self.d, 'DOS-001'), 'FR')                       # consommateurs d'un seul droit : le premier
        self.mixte('ES', 'FR')
        self.assertEqual(J.droits(self.d, 'DOS-001'), ['ES', 'FR'])
        self.mixte('ES', '')
        self.assertEqual(J.droits(self.d, 'DOS-001'), ['ES'])

    def test_controles(self):
        with self.assertRaisesRegex(Stop, 'second_droit_identique'):
            self.mixte('', 'FR')
        with self.assertRaisesRegex(Stop, 'droit_non_pris_en_charge'):
            self.mixte('', 'CA-AB')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            self.mixte('', 'ES', acteur=ASSISTANT)

    def test_fiche_et_parametres(self):
        self.mixte('', 'ES')
        html = J.montage_fiche(self.d, AVOCAT, '', {'id': 'DOS-001'})
        self.assertIn('name="secondaire"', html)
        self.assertIn('data-j122-second="ES"', html)
        self.assertIn('Dossier mixte', html)
        self.pratiquer('ES')
        page = J.section_html(self.d, '', 'administrateur')
        self.assertIn('Droits pratiqués', page)
        self.assertIn('name="pratique.ES" checked', page)
        self.assertNotIn('name="pratique.FR"', page)
        self.assertNotIn('name="pratique.', J.section_html(self.d, '', 'avocat'))


class Routage(Base):
    """DM3 : au lieu de bloquer, une analyse par droit (sources, trames, points propres), puis une synthèse qui signale les conflits."""

    def setUp(self):
        super().setUp()
        p = patch.object(socket, 'getaddrinfo', _local_seulement)
        p.start()
        self.addCleanup(p.stop)

    def test_dossier_mixte_une_analyse_par_droit_puis_synthese(self):
        from agent import branchement56122 as B
        from test_v56122_routage_branche import journal
        self.mixte('', 'ES')
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', 'Prépare une mise en demeure pour MARTIN, facture impayée de 1 200 euros')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual(r['droits'], ['FR', 'ES'])
        self.assertEqual([a['code'] for a in r['analyses']], ['FR', 'ES'])
        self.assertEqual(len({a['trame_id'] for a in r['analyses']}), 2)
        self.assertEqual(r['sources'], [])                                            # mise en demeure : aucune recherche
        self.assertTrue(any('Rome I' in p for p in r['points']))
        self.assertTrue(any('Bruxelles I bis' in p for p in r['points']))
        m = B.methode(r)
        for attendu in ('PLUSIEURS DROITS APPLICABLES', 'ANALYSE 1', 'ANALYSE 2', 'SYNTHÈSE', 'ne transposez aucune règle'):
            self.assertIn(attendu, m)
        self.assertLess(m.index('ANALYSE 2'), m.index('SYNTHÈSE —'))
        self.assertEqual(journal(self.d)[-1]['code'], 'FR+ES')
        self.assertEqual(B.resume(r)['droits'], ['FR', 'ES'])

    def test_recherche_sources_de_chaque_droit_et_ue_commune(self):
        from agent import branchement56122 as B
        self.mixte('', 'ES')
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', 'Recherche la jurisprudence sur la prescription de l’action en paiement')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual(r['tache'], 'research')
        self.assertIn('Légifrance', ' '.join(r['analyses'][0]['sources']))
        self.assertIn('BOE (Boletín Oficial del Estado)', r['analyses'][1]['sources'])
        self.assertNotIn('BOE (Boletín Oficial del Estado)', r['analyses'][0]['sources'])
        self.assertIn('EUR-Lex', r['sources'])                                       # sources de l'Union : communes, une fois
        self.assertEqual(r['sources'].count('EUR-Lex'), 1)
        self.assertIn('Sources communes (Union européenne) : EUR-Lex', B.methode(r))

    def test_droit_nomme_pratique_par_le_cabinet_n_est_plus_bloque(self):
        from agent import branchement56122 as B
        consigne = 'Relis le contrat de distribution au regard du droit espagnol et du droit français'
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', consigne)
        self.assertEqual(r['statut'], 'a_preciser')                                 # droit espagnol non pratiqué : conflit à trancher
        self.pratiquer('ES')
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', consigne)
        self.assertTrue(B.retenu(r), r)
        self.assertEqual(r['droits'], ['FR', 'ES'])
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', 'Relis le contrat au regard du droit allemand')
        self.assertEqual(r['statut'], 'a_preciser')                                 # droit non déclaré : toujours une question

    def test_tache_absente_d_un_droit_question_posee(self):
        from agent import branchement56122 as B
        self.mixte('', 'ES')
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001',
                           'Rédige une assignation en référé-expertise (article 145) devant le président du tribunal judiciaire')
        self.assertEqual(r['statut'], 'a_preciser')
        self.assertIn('ES', r['raison'])

    def test_un_seul_droit_rien_ne_change(self):
        from agent import branchement56122 as B
        r = B.plan_travail(self.d, AVOCAT, 'redaction', 'DOS-001', 'Prépare une mise en demeure pour MARTIN, facture impayée de 1 200 euros')
        self.assertTrue(B.retenu(r))
        self.assertNotIn('droits', r)
        self.assertNotIn('PLUSIEURS DROITS', B.methode(r))

    def test_cadrage_du_dossier_mixte(self):
        from agent import cadrage56121 as C
        self.mixte('', 'ES')
        c = C.couches(self.d, 'DOS-001')
        self.assertEqual((c['droit'], c['second_droit']), ('FR', 'ES'))
        self.assertIn('Second droit applicable (dossier mixte)', c['texte'])
        self.assertNotIn('Second droit', C.couches(self.d, 'DOS-002')['texte'])


class Recherche(Base):
    """DM4 : une question interroge les sources de chaque droit ; résultats rangés par droit ; l'UE une seule fois."""

    def test_resultats_ranges_par_droit(self):
        from agent import registre5634 as R, web5634 as W
        appels = []

        def faux(desk, question, matter='', providers=None, limit=8, zones=None):
            appels.append(tuple(zones))
            if 'ES-ETAT' in zones:
                return {'leads': [{'title': 'Ley fictiva 1/2026', 'identifier': 'BOE-A-2026-0001', 'provider': 'es_boe'}], 'verified_authorities': [],
                        'reports': [{'provider': 'es_boe', 'status': 'ok'}], 'status': 'completed', 'anonymized_query': 'q'}
            if zones == ('UE',):
                raise Stop('aucune_source_juridique_active')
            return {'leads': [{'title': 'Article fictif L. 1', 'identifier': 'LEGIARTI000000000001', 'provider': 'legifrance'}],
                    'verified_authorities': [], 'reports': [{'provider': 'legifrance', 'status': 'ok'}], 'status': 'completed', 'anonymized_query': 'q'}
        self.mixte('', 'ES')
        with patch.object(R, 'search', side_effect=faux):
            out = W.research_job(self.d, {'question': 'Délai de prescription de l’action en paiement', 'matter': 'DOS-001', 'territoire': 'DOSSIER'})
        self.assertEqual([g['droit'] for g in out['par_droit']], ['FR', 'ES', 'UE'])
        self.assertEqual(appels[0], ('FR', 'CEDH'))
        self.assertEqual(appels[1], ('ES-ETAT', 'ES'))
        self.assertEqual(appels[2], ('UE',))
        self.assertEqual(out['par_droit'][1]['leads'][0]['droit'], 'ES')
        self.assertEqual(out['par_droit'][2]['status'], 'aucune_source')
        self.assertEqual(out['status'], 'partial')
        jid = self.d.enqueue('recherche5634', {'question': 'Délai', 'matter': 'DOS-001', 'territoire': 'DOSSIER'})
        self.d.db.execute("UPDATE jobs SET status='done', result=? WHERE id=?", (json.dumps(out), jid))
        self.d.db.commit()
        html = W.results_html(self.d, '', 'DOS-001')
        self.assertIn('data-m34-droit="ES"', html)
        self.assertLess(html.index('Article fictif L. 1'), html.index('Ley fictiva 1/2026'))

    def test_choix_du_territoire(self):
        from agent import web5634 as W
        self.assertEqual(W._options_droits(self.d, 'DOS-001'), '')
        self.pratiquer('ES')
        self.assertIn('value="PRATIQUES"', W._options_droits(self.d, ''))
        self.mixte('', 'ES')
        self.assertIn('value="DOSSIER" selected', W._options_droits(self.d, 'DOS-001'))


class HotesOfficiels(unittest.TestCase):
    """5.6.122 (lot DM, suite) : vérification officielle d'une citation pour les droits pratiqués ; sources non confirmées exclues."""
    def test_hotes_espagnol_et_quebecois(self):
        from agent.legal_research import _host_allowed
        for hote in ('www.boe.es', 'boe.es', 'www.legisquebec.gouv.qc.ca', 'laws-lois.justice.gc.ca', 'www.legifrance.gouv.fr',
                     'www.poderjudicial.es', 'www.finlex.fi'):                 # 5.6.123 : CENDOJ et Finlex admis (conditions vérifiées par l'avocat)
            self.assertTrue(_host_allowed(hote), hote)
        for hote in ('boe.es.example.test', 'exemple-boe.es', 'finlex.fi.example.test'):
            self.assertFalse(_host_allowed(hote), hote)
        self.assertTrue(_host_allowed('www.poderjudicial.es', ('poderjudicial.es',)))   # ajout explicite du cabinet

if __name__ == '__main__':
    unittest.main()

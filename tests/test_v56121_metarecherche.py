"""5.6.121, lot SX (§ 8.1) : métarecherche intégrée des postes (moteurs par leurs API officielles, en parallèle) et choix automatique de la
voie (SearXNG du cabinet → métarecherche intégrée → Tavily seul → aucune) pour la recherche publique de l'assistant et la veille.

Faux moteurs sur 127.0.0.1 (``faux_moteurs56121`` : Brave Search, Mojeek, Wikipédia, Wikidata, Tavily) atteints par le vrai client HTTP
commun ; toute résolution de nom hors de 127.0.0.1, localhost et ::1 lève une erreur (aucun service réel contacté). Données fictives ; les
clés sont construites à l'exécution et ne figurent jamais dans le code. Chaque garde-fou est prouvé par le comportement : la requête
n'arrive pas aux faux moteurs quand la politique refuse, en mode local strict, sans clé, ou avec une donnée de dossier."""
import json
import socket
import unittest
from unittest.mock import patch

import faux_moteurs56121 as F
import test_v5696_discussion as d
import test_v56106_searxng as ts
from agent import common, data_policy5689 as dp, metarecherche56121 as mr, recherche_publique5696 as public, searxng56106 as sx, veille5632, web5632
from agent.common import Stop

OWNER, ADMIN = d.OWNER, d.ADMIN
_VRAI_GETADDRINFO = socket.getaddrinfo
_VRAIE_REQUETE = common.HTTP.request
_VRAI_HTTP = common.HTTP


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *a, **k)


def cle(nom):
    """Clé fictive construite à l'exécution (aucune clé dans le code)."""
    return '-'.join(('essai', nom, 'fictive', '0' * 8))


class Base(d.Base):
    def setUp(self):
        super().setUp()
        self.faux = F.FauxMoteurs()
        self.addCleanup(self.faux.arreter)
        for p in (patch('agent.common.HTTP.request', _VRAIE_REQUETE), patch.object(public, 'HTTP', _VRAI_HTTP),
                  patch('socket.getaddrinfo', side_effect=_getaddrinfo_local), patch.dict(mr.POINTS, self.faux.points()),
                  patch.object(public, 'TAVILY', self.faux.tavily()), patch.object(mr, '_connecteur', return_value=None)):
            p.start()
            self.addCleanup(p.stop)
        self.desk.c['recherche_publique5696'] = {'enabled': True, 'tavily_monthly_calls': 20, 'plafond_partage': 40}

    def regler(self, moteurs=('brave', 'wikipedia', 'wikidata'), enabled=True, **kw):
        data = {'enabled': enabled, 'moteurs': list(moteurs), 'langue': 'fr', 'plafond_horaire': kw.pop('plafond_horaire', 30),
                'version': mr.reglages(self.desk)['version'], **kw}
        return mr.enregistrer(self.desk, data, ADMIN[0])

    def cloud(self, admis=()):
        dp.enregistrer(self.desk, {'mode': 'cloud', 'regions_admises': [], 'version': (self.desk.settings(dp.KEY, {}) or {}).get('revision', 0)}, OWNER)
        for ident in admis:
            fiche = dp._fiche(self.desk.c['state_dir'], ident)
            data = dict(dp.lisible(fiche)) if fiche is not None else {'id': ident, 'nom': ident}
            data.update(admis=True, public=True, version=fiche['revision'] if fiche is not None else None)
            dp.enregistrer_prestataire(self.desk, data, ADMIN[0])

    def strict(self):
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': (self.desk.settings(dp.KEY, {}) or {}).get('revision', 0)}, OWNER)


# ------------------------------------------------------------------------------------------------ SX1 : réglages, coffre, registre
class Reglages(Base):
    def test_SX1_desactivee_par_defaut_et_rien_ne_part(self):
        self.assertFalse(mr.reglages(self.desk)['enabled'])
        self.assertEqual(mr.reglages(self.desk)['moteurs'], [])
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual((out['ok'], out['motif']), (False, 'metarecherche_desactivee'))
        self.assertEqual(self.faux.requetes, [])

    def test_SX1_cles_au_coffre_jamais_en_clair_version_409_et_registre(self):
        out = self.regler(moteurs=('brave', 'mojeek', 'wikipedia'), cle_brave=cle('brave'))
        self.assertTrue(out['reglages']['cles']['brave'])
        self.assertFalse(out['reglages']['cles']['mojeek'])
        self.assertIn('Mojeek : aucune clé enregistrée : moteur ignoré.', out['message'])
        brut = json.dumps(dict(self.desk.db.execute('SELECT key,value FROM settings').fetchall()), ensure_ascii=False)
        audit = json.dumps([tuple(r) for r in self.desk.db.execute('SELECT * FROM audit').fetchall()], ensure_ascii=False)
        html = mr.section_html(self.desk)
        for texte in (brut, audit, html):
            self.assertNotIn(cle('brave'), texte)
        with self.assertRaisesRegex(Stop, 'version_en_conflit'):
            mr.enregistrer(self.desk, {'enabled': True, 'moteurs': ['brave'], 'version': 0}, ADMIN[0])
        r = web5632._sx121_api(self.desk, 'admin/metarecherche', {'enabled': True, 'moteurs': ['brave'], 'version': 0}, ADMIN[0])
        self.assertEqual(r['status'], '409 Conflict')
        self.assertEqual(json.loads(r['body'])['message'], mr.MESSAGES['version_en_conflit'])
        with self.assertRaisesRegex(Stop, 'reglage_invalide'):
            self.regler(moteurs=('brave', 'google'))
        fiches = mr.fiches_registre(self.desk)
        self.assertEqual((fiches['brave']['hote'], fiches['brave']['admis'], fiches['brave']['public']), ('api.search.brave.com', False, True))
        self.assertEqual(fiches['mojeek']['hote'], 'api.mojeek.com')      # choisi sans clé : inscrit quand même (ignoré à l'envoi)
        self.assertIsNone(fiches['wikidata'])        # moteur non choisi : rien d'inscrit
        self.assertIn('registre : non admis', html)

    def test_SX1_section_dit_la_voie_et_l_essai_montre_ce_qui_part(self):
        self.regler(cle_brave=cle('brave'))
        html = mr.section_html(self.desk)
        self.assertIn('data-sx121-voie="metarecherche"', html)
        self.assertIn('métarecherche intégrée (Brave Search, Wikipédia, Wikidata)', html)
        out = mr.essai(self.desk, ADMIN[0], {'requete': 'réforme de la prescription'})
        self.assertFalse(out['envoye'])
        for morceau in ('Aperçu — rien n’a été envoyé.', 'Texte exact : « réforme de la prescription »', 'Brave Search (127.0.0.1)',
                        'q=réforme de la prescription', 'clé envoyée à part, jamais montrée', 'Wikipédia (127.0.0.1)'):
            self.assertIn(morceau, out['message'])
        self.assertNotIn(cle('brave'), out['message'])
        self.assertEqual(self.faux.requetes, [])
        out = mr.essai(self.desk, ADMIN[0], {'requete': 'réforme de la prescription', 'confirmer': True})
        self.assertTrue(out['envoye'] and out['ok'], out)
        self.assertIn('Brave Search', out['message'])
        self.assertIn('Données publiques non vérifiées', out['message'])


# ------------------------------------------------------------------------------------------------ SX2 : moteurs, fusion, pannes
class Moteurs(Base):
    def test_SX2_parallele_dedoublonnage_source_et_date(self):
        self.regler(moteurs=('brave', 'mojeek', 'wikipedia', 'wikidata'), cle_brave=cle('brave'), cle_mojeek=cle('mojeek'))
        out = mr.rechercher(self.desk, 'réforme de la prescription', acteur=OWNER)
        self.assertTrue(out['ok'], out)
        self.assertEqual(out['interroges'], ['Brave Search', 'Mojeek', 'Wikipédia', 'Wikidata'])
        urls = [r['url'] for r in out['resultats']]
        self.assertEqual(len(urls), len({sx.normaliser_url(u) for u in urls}))                 # aucun doublon
        premier = out['resultats'][0]
        self.assertEqual(premier['source'], 'Brave Search, Mojeek')                            # même page rendue par deux moteurs
        self.assertTrue(premier['published'])
        wiki = next(r for r in out['resultats'] if 'wikipedia.org/wiki/' in r['url'])
        self.assertEqual((wiki['source'], wiki['date_nature']), ('Wikipédia', 'modification'))
        self.assertTrue(wiki['url'].startswith('https://fr.wikipedia.org/wiki/Prescription_en_droit_fran'))
        wd = next(r for r in out['resultats'] if 'wikidata.org' in r['url'])
        self.assertEqual(wd['url'], 'https://www.wikidata.org/wiki/Q4242')
        # requêtes réellement reçues : clé Brave dans l'en-tête seulement, clé Mojeek en paramètre, jamais au journal
        brave = self.faux.recues('brave')[0]
        self.assertEqual(brave['entetes'].get('x-subscription-token'), cle('brave'))
        self.assertNotIn(cle('brave'), json.dumps(brave['params']))
        self.assertEqual(self.faux.recues('mojeek')[0]['params']['api_key'], cle('mojeek'))
        self.assertEqual(self.faux.recues('wikipedia')[0]['chemin'], '/wikipedia/fr/w/api.php')
        journal = json.dumps(public.journal(self.desk), ensure_ascii=False)
        self.assertNotIn('prescription', journal)
        self.assertNotIn(cle('mojeek'), journal)
        self.assertEqual(sorted({x['fournisseur'] for x in public.journal(self.desk)}), ['brave', 'mojeek', 'wikidata', 'wikipedia'])

    def test_SX2_journal_des_echanges_d_une_mission(self):
        from agent import echanges56118
        self.regler(moteurs=('brave', 'wikipedia'), cle_brave=cle('brave'))
        self.faux.pannes['wikipedia'] = 503
        jeton = echanges56118.definir_mission('mission-sx-0001')
        try:
            mr.rechercher(self.desk, 'réforme de la prescription', acteur=OWNER)
        finally:
            echanges56118._MISSION.reset(jeton)
        lignes = {r['service']: dict(r) for r in self.desk.db.execute("SELECT * FROM echanges56118 WHERE mission='mission-sx-0001'")}
        self.assertEqual((lignes['metarecherche_brave']['etat'], lignes['metarecherche_brave']['genre'], lignes['metarecherche_brave']['hote']),
                         ('confirme', 'recherche_web', '127.0.0.1'))
        self.assertEqual((lignes['metarecherche_wikipedia']['etat'], lignes['metarecherche_wikipedia']['motif']), ('confirme', 'http_503'))
        self.assertNotIn(cle('brave'), json.dumps(list(lignes.values()), ensure_ascii=False))
        self.assertNotIn('prescription', json.dumps(list(lignes.values()), ensure_ascii=False))

    def test_SX2_cle_absente_moteur_ignore_avec_message_clair(self):
        self.regler(moteurs=('brave', 'mojeek', 'wikipedia'), cle_brave=cle('brave'))
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertTrue(out['ok'])
        self.assertEqual(out['fournisseurs']['mojeek']['statut'], 'absent')
        self.assertIn('Mojeek : aucune clé enregistrée : moteur ignoré.', out['limites'])
        self.assertEqual(self.faux.recues('mojeek'), [])

    def test_SX2_panne_d_un_moteur_les_autres_repondent_et_la_reponse_le_dit(self):
        self.regler(cle_brave=cle('brave'))
        self.faux.pannes['brave'] = 500
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertTrue(out['ok'])
        self.assertEqual(out['fournisseurs']['brave']['statut'], 'erreur')
        self.assertIn('Brave Search : indisponible.', out['limites'])
        self.assertIn('Résultats des autres moteurs : Wikipédia, Wikidata.', out['limites'])
        self.faux.pannes.update(wikipedia=503, wikidata=503)
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual((out['ok'], out['motif']), (False, 'recherche_web_indisponible'))

    def test_SX2_cle_refusee_et_plafond_horaire(self):
        self.regler(moteurs=('brave', 'wikipedia'), cle_brave=cle('brave'), plafond_horaire=1)
        self.faux.pannes['brave'] = 401
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual(out['fournisseurs']['brave']['motif'], 'cle_refusee')
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual(out['fournisseurs']['wikipedia']['motif'], 'plafond_moteur_atteint')
        self.assertEqual(len(self.faux.recues('wikipedia')), 1)

    def test_SX2_sources_juridiques_dans_le_fil_appelant_apres_la_politique(self):
        self.regler(moteurs=('juridique', 'wikipedia'))
        appels = []

        def appel(requete, n):
            appels.append(requete)
            return [{'titre': 'Décision fictive', 'url': 'https://decisions.example.test/d1', 'date': '2026-11-02', 'snippet': 'Extrait fictif.'}]
        with patch.object(mr, '_connecteur', return_value={'provider': 'justicelibre', 'preferred_tools': ['search']}):
            out = mr.rechercher(self.desk, 'réforme de la prescription', appel_juridique=appel)
        self.assertEqual(appels, ['réforme de la prescription'])
        r = next(x for x in out['resultats'] if x['url'] == 'https://decisions.example.test/d1')
        self.assertEqual((r['source'], r['date_nature']), ('Sources juridiques connectées', 'decision'))


# ------------------------------------------------------------------------------------------------ SX3 : garde-fous (aucun appel)
class GardeFous(Base):
    def test_SX3_politique_qui_refuse_aucun_appel(self):
        self.regler(cle_brave=cle('brave'))
        self.cloud()                                               # politique expresse : moteurs inscrits mais non admis
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual((out['ok'], out['motif']), (False, 'prestataire_non_admis'))
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(mr.usage(self.desk), {})                  # politique AVANT le compteur
        self.cloud(admis=('wikipedia',))
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual(out['interroges'], ['Wikipédia'])
        self.assertEqual({r['moteur'] for r in self.faux.requetes}, {'wikipedia'})

    def test_SX3_mode_local_strict_aucune_tentative(self):
        self.regler(cle_brave=cle('brave'))
        self.strict()
        avant = len(public.journal(self.desk, 500))
        out = mr.rechercher(self.desk, 'réforme de la prescription')
        self.assertEqual((out['ok'], out['motif']), (False, 'mode_local_strict'))
        out = mr.tester(self.desk, ADMIN[0])
        self.assertFalse(out['ok'])
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(mr.usage(self.desk), {})
        self.assertEqual(len(public.journal(self.desk, 500)), avant)
        r = public.outil_web(self.desk, OWNER, 'réforme de la prescription', confirmee=True)
        self.assertEqual((r['statut'], r['motif']), ('refuse', 'mode_local_strict'))
        self.assertEqual(self.faux.requetes, [])

    def test_SX3_donnee_de_dossier_jamais_envoyee(self):
        self.regler(cle_brave=cle('brave'))
        out = mr.rechercher(self.desk, 'jurisprudence DOS-001 prescription')
        self.assertEqual(out['motif'], 'donnee_de_dossier')
        ap = mr.apercu(self.desk, 'jurisprudence DOS-001 prescription')
        self.assertEqual(ap['refus'], 'donnee_de_dossier')
        out = mr.essai(self.desk, ADMIN[0], {'requete': 'jurisprudence DOS-001 prescription', 'confirmer': True})
        self.assertFalse(out['envoye'])
        self.assertEqual(self.faux.requetes, [])


# ------------------------------------------------------------------------------------------------ SX4 : voie choisie automatiquement
class Voie(Base):
    def test_SX4_bascule_searxng_metarecherche_tavily_aucune(self):
        self.assertEqual(mr.voie(self.desk, 'assistant'), 'aucune')
        veille5632.save_tavily_key(self.desk, d.CLE)
        self.assertEqual(mr.voie(self.desk, 'assistant'), 'tavily')
        self.regler(cle_brave=cle('brave'))
        self.assertEqual(mr.voie(self.desk, 'assistant'), 'metarecherche')
        reg = sx.reglages(self.desk)
        sx.enregistrer(self.desk, {'enabled': True, 'url': 'http://recherche.lan:8080', 'version': reg['version'], 'categories': 'general', 'langue': 'fr'}, ADMIN[0])
        self.assertEqual(mr.voie(self.desk, 'assistant'), 'searxng')
        self.assertIn('SearXNG (instance du cabinet)', mr.section_html(self.desk))
        reg = sx.reglages(self.desk)
        sx.enregistrer(self.desk, {'enabled': True, 'url': 'http://recherche.lan:8080', 'version': reg['version'], 'assistant': False}, ADMIN[0])
        self.assertEqual(mr.voie(self.desk, 'assistant'), 'metarecherche')      # SearXNG retiré de l'assistant : retour au module intégré
        self.assertEqual(mr.voie(self.desk, 'veille'), 'searxng')
        reg = sx.reglages(self.desk)
        sx.enregistrer(self.desk, {'enabled': False, 'url': 'http://recherche.lan:8080', 'version': reg['version']}, ADMIN[0])
        self.regler(moteurs=('wikipedia', 'mojeek'))                       # aucun moteur utilisable pour la veille (Wikipédia ; Mojeek sans clé)
        self.assertEqual((mr.voie(self.desk, 'assistant'), mr.voie(self.desk, 'veille')), ('metarecherche', 'tavily'))

    def test_SX4_assistant_confirmation_puis_recherche_par_le_module_integre(self):
        veille5632.save_tavily_key(self.desk, d.CLE)
        self.regler(moteurs=('brave', 'tavily', 'wikipedia'), cle_brave=cle('brave'))
        r = public.outil_web(self.desk, OWNER, 'réforme de la prescription', confirmee=False)
        self.assertEqual(r['statut'], 'a_confirmer')
        self.assertIn('Brave Search, Tavily, Wikipédia (métarecherche intégrée)', r['limites'][0])
        self.assertEqual(self.faux.requetes, [])
        r = public.outil_web(self.desk, OWNER, 'réforme de la prescription', confirmee=True)
        self.assertEqual(r['statut'], 'ok', r)
        self.assertTrue(all(x.get('source') for x in r['liens']))
        self.assertIn('métarecherche intégrée', r['limites'][0])
        self.assertEqual(self.faux.recues('tavily')[0]['corps']['query'], 'réforme de la prescription')
        texte = public._texte_web(r)
        self.assertIn('source : Brave Search', texte)

    def test_SX4_assistant_garde_searxng_quand_il_est_active(self):
        self.regler(cle_brave=cle('brave'))
        reg = sx.reglages(self.desk)
        sx.enregistrer(self.desk, {'enabled': True, 'url': 'http://recherche.lan:8080', 'version': reg['version'], 'categories': 'general', 'langue': 'fr'}, ADMIN[0])
        fake = ts.FakeSearx([ts.sx_row('https://actualite.example.test/sx', 'Résultat SearXNG fictif')])
        with patch.object(sx, '_client', lambda desk, reg_, delai: fake), patch.object(sx, 'enrichir', lambda rows, *a, **k: rows):
            r = public.outil_web(self.desk, OWNER, 'réforme de la prescription', confirmee=True)
        self.assertEqual(r['statut'], 'ok', r)
        self.assertEqual(len(fake.urls), 1)
        self.assertEqual(self.faux.requetes, [])                     # le module intégré n'est pas interrogé

    def test_SX4_veille_par_le_module_integre(self):
        veille5632.save_profile(self.desk, 'cabinet', {'themes': ['Procédure civile : prescription, délais'], 'tavily': True, 'connector': False, 'feeds': []})
        self.regler(moteurs=('brave', 'wikipedia'), cle_brave=cle('brave'))
        self.assertIn('metarecherche', veille5632.sources_utilisables(self.desk, veille5632.profile(self.desk, 'cabinet')))
        out = veille5632.collect(self.desk, {'owner': 'cabinet', 'slot': 'manual-essai-sx'}, http=None, call=None)
        self.assertEqual(out['sources'][0]['status'], 'ok', out)
        self.assertTrue(out['sources'][0]['source'].startswith('Recherche Internet · '))
        self.assertEqual(self.faux.recues('wikipedia'), [])            # Wikipédia : pas une source d'actualité pour la veille
        self.assertIn(self.faux.recues('brave')[0]['params'].get('freshness'), ('pw', 'pm'))   # actualités récentes seulement
        sources = {r['source'] for r in veille5632.items(self.desk, 'cabinet')}
        self.assertEqual(sources, {'Brave Search'})


if __name__ == '__main__':
    unittest.main()

"""5.6.117 (lot A) : veille BODACC fiable, contrôle des parties, Infogreffe, INPI (identité à qualifier), CourtListener.

Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, example.test ; SIREN fictifs valides). Aucun appel réseau : les registres
et les fournisseurs répondent par de faux clients.
"""
from datetime import datetime, timedelta, timezone
import json
import re
import unittest
from urllib.parse import parse_qs, unquote_plus, urlsplit

from agent import crm5688, registres5688 as reg
from dates_relatives import jour as jour_cabinet
import test_v5688_crm as t88

SIREN, AUTRE = t88.SIREN, t88.AUTRE


class FauxPages(t88.Faux):
    """BODACC paginé : ``lignes`` est la liste complète des annonces ; chaque page est découpée d'après ``limit`` et ``offset``.
    ``repeter`` : la source rend toujours la première page (page répétée) ; ``total`` : total annoncé s'il diffère du nombre réel."""

    def __init__(self, lignes=(), total=None, repeter=False, plafond=None):
        super().__init__()
        self.lignes, self.total, self.repeter, self.plafond = list(lignes), total, repeter, plafond

    def request(self, method, url, data=None, headers=None, limit=0):
        if 'bodacc' not in url:
            return super().request(method, url, data, headers, limit)
        self.urls.append(url)
        q = parse_qs(urlsplit(url).query)
        lim, off = int(q.get('limit', ['10'])[0]), int(q.get('offset', ['0'])[0])
        where = unquote_plus(q.get('where', [''])[0])
        lignes = self.lignes
        debut = re.search(r"dateparution>=date'(\d{4}-\d{2}-\d{2})'", where)
        fin = re.search(r"dateparution<=date'(\d{4}-\d{2}-\d{2})'", where)
        if debut:
            lignes = [r for r in lignes if r['dateparution'] >= debut.group(1)]
        if fin:
            lignes = [r for r in lignes if r['dateparution'] <= fin.group(1)]
        if self.plafond is not None and off + lim > self.plafond:
            raise t88.Stop('http_400')
        page = lignes[:lim] if self.repeter else lignes[off:off + lim]
        total = len(lignes) if self.total is None else self.total
        return json.dumps({'total_count': total, 'results': page}).encode('utf-8')


def annonces_fictives(n, famille='radiation', jour=None, debut=0):
    jour = jour or jour_cabinet(-2).isoformat()
    return [t88.rec('B%011d' % (debut + i), famille=famille, dateparution=jour) for i in range(n)]


class Veille(t88.Base):
    def suivre(self, siren=SIREN, nom='ZORVAL', events=None):
        return crm5688.suivre(self.d, 'avocate@example.test', {'siren': siren, 'nom': nom, 'evenements': events or list(crm5688.EVENEMENTS)})

    def passage(self):
        return crm5688.verifier(self.d, attente=lambda s: None)

    def ligne(self):
        return self.d.db.execute('SELECT * FROM societes5688').fetchone()

    def test_lecture_partielle_jamais_comptee_comme_verifiee(self):
        """A1, protection : plus d'annonces que la page et une source qui rend toujours la même page : le repère n'avance pas."""
        self.suivre()
        self.http = FauxPages(annonces_fictives(150), repeter=True)
        reg.HTTP_FACTORY = self.http
        self.passage()
        row = self.ligne()
        self.assertEqual(row['dernier_ok'], '')
        self.assertIn('Lecture BODACC incomplète ou indisponible', crm5688.today_html(self.d, ''))

    def installer(self, faux):
        self.http = faux
        reg.HTTP_FACTORY = faux
        return faux

    def reculer(self, heures=25):
        when = (datetime.now(timezone.utc) - timedelta(hours=heures)).isoformat(timespec='seconds')
        self.d.db.execute("UPDATE societes5688 SET dernier_ok=?,dernier_essai=?", (when, when))
        self.d.db.execute('DELETE FROM registres_cache5688')
        self.d.db.commit()

    def test_lecture_complete_sur_plusieurs_pages(self):
        self.suivre()
        faux = self.installer(FauxPages(annonces_fictives(250)))
        out = self.passage()
        self.assertEqual((out['lues'], out['nouvelles'], out['partielles']), (1, 250, 0))
        offsets = sorted(int(parse_qs(urlsplit(u).query).get('offset', ['0'])[0]) for u in faux.urls)
        self.assertEqual(offsets, [0, 100, 200])
        self.assertIn('order_by=dateparution+desc%2Cid+desc', faux.urls[0])     # tri stable : date puis identifiant
        row = self.ligne()
        self.assertTrue(row['dernier_ok'])
        self.assertEqual((row['echecs'], row['partiel_motif']), (0, ''))

    def test_page_repetee_lecture_partielle_reprise_prevue(self):
        self.suivre()
        self.installer(FauxPages(annonces_fictives(150), repeter=True))
        out = self.passage()
        self.assertEqual((out['lues'], out['partielles']), (0, 1))
        self.assertEqual(out['nouvelles'], 100)                    # les annonces lues sont gardées, sans conclure sur la période
        row = self.ligne()
        self.assertEqual((row['dernier_ok'], row['partiel_motif']), ('', 'page_repetee'))
        self.assertIn('Lecture partielle, reprise prévue', crm5688.page_html(self.d, ''))
        self.assertIn('Prochaine vérification', crm5688.page_html(self.d, ''))

    def test_total_qui_change_relu_une_fois_puis_partiel(self):
        self.suivre()
        faux = self.installer(FauxPages(annonces_fictives(150), total=151))
        self.passage()
        self.assertEqual(self.ligne()['partiel_motif'], 'total_change')
        self.assertEqual(len(faux.urls), 4)                         # deux pages, puis une seconde lecture sans le cache
        self.assertEqual(self.ligne()['dernier_ok'], '')

    def test_plafond_de_pages_et_decoupage_de_la_periode(self):
        from unittest.mock import patch
        self.suivre()
        self.installer(FauxPages(annonces_fictives(250)))
        with patch.object(reg, 'MAX_PAGES', 2):
            self.passage()
        self.assertEqual(self.ligne()['partiel_motif'], 'plafond')
        self.reculer(2)
        faux = self.installer(FauxPages(annonces_fictives(120, jour=jour_cabinet(-10).isoformat()) + annonces_fictives(120, jour=jour_cabinet(-3).isoformat(), debut=500)))
        self.d.db.execute("UPDATE societes5688 SET echecs=0, dernier_ok=''")
        self.d.db.commit()
        with patch.object(reg, 'OFFSET_MAX', 150):
            out = self.passage()
        self.assertEqual(out['lues'], 1)
        self.assertTrue(self.ligne()['dernier_ok'])
        self.assertTrue(any("dateparution<=date'" in unquote_plus(u) for u in faux.urls))   # période coupée en deux

    def test_pause_entre_deux_pages_garde_le_repere(self):
        from unittest.mock import patch
        self.suivre()
        self.suivre(AUTRE, nom='KERVILAC')
        self.installer(FauxPages(annonces_fictives(150)))
        appels = []

        def pause(desk):
            appels.append(1)
            if len(appels) > 1:
                raise t88.Stop('ia_en_pause')
        with patch('agent.pause5629.checkpoint', side_effect=pause):
            out = self.passage()
        self.assertEqual(out['partielles'], 1)
        self.assertEqual(out['lues'], 0)                             # le passage s'arrête : la seconde société attend
        motifs = {r['partiel_motif'] for r in self.d.db.execute('SELECT * FROM societes5688')}
        self.assertEqual(motifs, {'pause', ''})

    def test_annonce_corrigee_meme_identifiant_rouvre_l_alerte_sans_doublon(self):
        self.suivre()
        jour = jour_cabinet(-2).isoformat()
        initiale = t88.rec(famille='collective', lib='Procédures collectives', dateparution=jour, jugement='{"nature": "Jugement d\'ouverture de sauvegarde"}')
        self.installer(FauxPages([initiale]))
        self.passage()
        crm5688.vu(self.d, 'avocate@example.test', 'B202602103408')
        self.assertEqual(crm5688.alertes(self.d), [])
        corrigee = dict(initiale, jugement='{"nature": "Jugement d\'ouverture de redressement judiciaire"}')
        self.installer(FauxPages([corrigee]))
        self.reculer()
        out = self.passage()
        self.assertEqual((out['nouvelles'], out['corrigees']), (0, 1))
        alertes = crm5688.alertes(self.d)
        self.assertEqual(len(alertes), 1)
        self.assertEqual(alertes[0]['version'], 2)
        self.assertIn('redressement', alertes[0]['detail'])
        from agent import veille56117
        hist = veille56117.versions(self.d, 'B202602103408')
        self.assertEqual((hist[0]['vu_par'], hist[0]['importante']), ('avocate@example.test', 1))
        self.assertIn('sauvegarde', hist[0]['detail'])
        html = crm5688.today_html(self.d, '')
        self.assertIn('Version précédente vue par avocate@example.test', html)
        self.reculer()
        self.assertEqual(self.passage()['corrigees'], 0)             # relue telle quelle : rien ne bouge

    def test_avis_rectificatif_porte_par_l_annonce_initiale(self):
        self.suivre()
        jour = jour_cabinet(-3).isoformat()
        initiale = t88.rec(famille='collective', lib='Procédures collectives', dateparution=jour, jugement='{"nature": "Jugement d\'ouverture"}')
        self.installer(FauxPages([initiale]))
        self.passage()
        crm5688.vu(self.d, 'cabinet', 'B202602103408')
        rect = t88.rec('B202602201234', famille='collective', lib='Procédures collectives', dateparution=jour_cabinet(-1).isoformat(), typeavis='rectificatif',
                       typeavis_lib='Avis rectificatif', jugement='{"nature": "Jugement d\'ouverture (date rectifiée)"}',
                       parutionavisprecedent='{"nomPublication": "BODACC B", "numeroParution": "20260210", "dateParution": "%s", "numeroAnnonce": "3408"}' % jour)
        self.installer(FauxPages([rect, initiale]))
        self.reculer()
        out = self.passage()
        self.assertEqual((out['nouvelles'], out['corrigees']), (0, 1))
        alertes = crm5688.alertes(self.d, inclure_vues=True)
        self.assertEqual([a['annonce'] for a in alertes], ['B202602103408'])   # aucune seconde alerte
        self.assertEqual((alertes[0]['vu_le'], alertes[0]['correction']), ('', 'Avis rectificatif'))
        self.assertIn('Avis rectificatif le', crm5688.page_html(self.d, ''))

    def test_correction_mineure_gardee_sans_rouvrir(self):
        self.suivre()
        initiale = t88.rec(famille='radiation', lib='Radiations', dateparution=jour_cabinet(-2).isoformat())
        self.installer(FauxPages([initiale]))
        self.passage()
        crm5688.vu(self.d, 'cabinet', 'B202602103408')
        self.installer(FauxPages([dict(initiale, ville='Valbrune-sur-Mer')]))
        self.reculer()
        self.assertEqual(self.passage()['corrigees'], 1)
        self.assertEqual(crm5688.alertes(self.d), [])                # vue, et le reste
        from agent import veille56117
        self.assertEqual(veille56117.versions(self.d, 'B202602103408')[0]['importante'], 0)

    def test_un_seul_poste_execute_la_veille_et_bail(self):
        from unittest.mock import patch
        from agent import sync56108_missions as M, veille56117
        self.assertEqual(M.cle_execution(self.d, 'veille5688', {}), 'veille5688')
        self.assertIn('veille5688', dict(M.cles_du_poste(self.d)))
        self.assertEqual(veille56117.poste(self.d)['etat'], 'seul')     # poste seul : la veille reste locale
        recent = datetime.now(timezone.utc).isoformat(timespec='seconds')
        ancien = (datetime.now(timezone.utc) - timedelta(hours=veille56117.BAIL_HEURES + 2)).isoformat(timespec='seconds')
        ligne = {'objet': 'mis-1', 'maj_le': recent, 'executeur': 'b' * 32}
        with patch.object(veille56117, '_missions', return_value=[ligne]), patch.object(M, 'peut_executer', return_value=False), \
                patch.object(M, 'etat_lisible', return_value='Attend le poste « Secrétariat »'):
            p = veille56117.poste(self.d)
            self.assertEqual((p['etat'], p['reprise']), ('poste_ferme', False))
            self.assertIn('vérification à reprendre à son ouverture', p['texte'])
            with self.assertRaises(t88.Stop):
                veille56117.reprendre(self.d, 'avocate@example.test', 'avocat')
            ligne['maj_le'] = ancien
            p = veille56117.poste(self.d)
            self.assertEqual((p['etat'], p['reprise']), ('bail_expire', True))
            self.assertIn('Reprendre la veille sur ce poste', veille56117.poste_html(self.d))
            with patch.object(M, 'reprendre_force') as reprise:
                veille56117.reprendre(self.d, 'avocate@example.test', 'avocat')
            reprise.assert_called_once()
            self.assertTrue(reprise.call_args.kwargs['confirme'])
            with self.assertRaises(t88.Stop):
                veille56117.reprendre(self.d, 'assistant@example.test', 'assistant')
        with patch.object(veille56117, '_missions', return_value=[ligne]), patch.object(M, 'peut_executer', return_value=True), \
                patch.object(M, 'rendre_compte') as compte:
            self.assertEqual(veille56117.poste(self.d)['etat'], 'ce_poste')
            veille56117.apres_passage(self.d)                        # compte rendu : le bail est renouvelé sur tous les postes
        compte.assert_called_once()

    def test_historique_declare_a_l_export(self):
        from agent import export5688
        self.assertIn('annonces_versions56117', {t[2] for t in export5688.tables_exportees()})


# ------------------------------------------------------------------------------------------------ parties du dossier (registre unique)
from test_v5698_fiche import Fiche as _Fiche  # noqa: E402  (base des dossiers 5.6.97-5.6.98 : faux stockage, aucun réseau)
from test_v5697_dossiers import ADMIN  # noqa: E402
import uuid  # noqa: E402


class AvecDossier(_Fiche):
    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        self.http = t88.Faux()
        p = patch.object(reg, 'HTTP_FACTORY', self.http)
        p.start()
        self.addCleanup(p.stop)
        from agent import crm5636
        crm5636.schema(self.desk)
        crm5688.ensure_schema(self.desk)

    def partie(self, did, nom, role, **plus):
        from agent import fiche5698 as F
        return F.ajouter_partie(self.desk, ADMIN, did, {'nom': nom, 'role': role, **plus}, uuid.uuid4().hex)


class PartiesDuDossier(AvecDossier):
    def test_sirens_du_dossier_lit_d_abord_l_onglet_parties(self):
        from agent import societe5688
        d = self.dossier(titre='DURAND c/ ZORVAL', client='DURAND')
        self.partie(d['id'], 'ZORVAL', 'adverse', siren=SIREN)
        self.partie(d['id'], 'KERVILAC', 'cocontractant', siren=AUTRE)
        self.partie(d['id'], 'ZORVAL', 'tiers', siren=SIREN)             # même SIREN sous deux rôles : une seule entrée
        self.assertEqual(societe5688.sirens_du_dossier(self.desk, d['id']), {SIREN: 'ZORVAL', AUTRE: 'KERVILAC'})
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM contacts5636').fetchone()[0], 0)   # rien recopié dans le CRM
        crm5688.suivre(self.desk, 'cabinet', {'siren': SIREN, 'nom': 'ZORVAL', 'evenements': ['radiation']})
        html = societe5688.matter_block_html(self.desk, '/p', d['id'])
        self.assertIn('Veille des sociétés du dossier', html)
        self.assertIn('Prochaine vérification', html)

    # ---------------------------------------------------------------------------------------------- A2 : « Vérifier les parties »
    def preparer(self):
        d = self.dossier(titre='DURAND c/ ZORVAL', client='DURAND')
        ids = {
            'zorval': self.partie(d['id'], 'ZORVAL', 'adverse', siren=SIREN)['id'],
            'zorval_tiers': self.partie(d['id'], 'ZORVAL', 'tiers', siren=SIREN)['id'],
            'kervilac': self.partie(d['id'], 'KERVILAC', 'cocontractant', siren=AUTRE)['id'],
            'martin': self.partie(d['id'], 'MARTIN', 'expert', type_personne='physique')['id'],
            'etrangere': self.partie(d['id'], 'BRUMEVAL HOLDING', 'autre', type_personne='morale', adresse='12 avenue des Arts, Bruxelles, Belgique')['id'],
            'sans_siren': self.partie(d['id'], 'ORLANDEC', 'autre', type_personne='morale')['id'],
            'avocat': self.partie(d['id'], 'BERNARD', 'conseil_adverse')['id'],
        }
        return d, ids

    def lancer(self, d, parties, sources=('entreprises', 'bodacc'), cle=None, **plus):
        from agent import parties56117 as P
        return P.lancer(self.desk, ADMIN, d['id'], {'parties': list(parties), 'sources': list(sources), 'accord': True,
                                                    'cle': cle or 'cle-' + uuid.uuid4().hex[:16], **plus})

    def test_A2_fenetre_lit_le_registre_unique_sans_les_avocats(self):
        from agent import parties56117 as P
        d, ids = self.preparer()
        out = P.dialogue(self.desk, ADMIN, d['id'])
        lignes = {p['id']: p for p in out['parties']}
        self.assertNotIn(ids['avocat'], lignes)
        self.assertEqual(lignes[ids['zorval']]['siren'], SIREN)
        self.assertEqual(lignes[ids['martin']]['motif'], 'non_applicable')
        self.assertEqual(lignes[ids['etrangere']]['motif'], 'non_couvert')
        self.assertEqual(lignes[ids['sans_siren']]['motif'], 'siren_a_completer')
        self.assertEqual(lignes[ids['kervilac']]['role'], 'Cocontractant')       # le rôle du registre, jamais « adverse »
        self.assertFalse(out['sources']['infogreffe']['disponible'])
        self.assertEqual(set(out['options']), {'actes', 'veille'})

    def test_A2_lancement_accord_selection_idempotence(self):
        from agent import parties56117 as P
        d, ids = self.preparer()
        autre = self.dossier(titre='KERVILAC', client='KERVILAC')
        intrus = self.partie(autre['id'], 'MARTIN', 'adverse')['id']
        for data, code in (({'accord': False}, 'accord_requis'), ({'sources': ['pappers']}, 'source_registre_invalide'),
                           ({'parties': [intrus]}, 'selection_parties_invalide'), ({'parties': []}, 'selection_parties_invalide')):
            corps = {'parties': [ids['zorval']], 'sources': ['entreprises'], 'accord': True, 'cle': 'cle-refus-0001', **data}
            with self.assertRaises(t88.Stop) as ex:
                P.lancer(self.desk, ADMIN, d['id'], corps)
            self.assertEqual(str(ex.exception), code)
        a = self.lancer(d, [ids['zorval']], cle='cle-rejeu-0001')
        b = self.lancer(d, [ids['zorval']], cle='cle-rejeu-0001')
        self.assertEqual((a['controle'], b['rejoue']), (b['controle'], True))
        with self.assertRaises(t88.Stop) as ex:
            self.lancer(d, [ids['kervilac']], cle='cle-rejeu-0001')
        self.assertEqual(str(ex.exception), 'cle_idempotence_deja_utilisee')
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='parties56117'").fetchone()[0], 1)

    def test_A2_resultats_par_partie_une_lecture_par_siren_sans_modele(self):
        from unittest.mock import patch
        from agent import arret5643, parties56117 as P
        d, ids = self.preparer()
        self.http.annuaire = t88.ANNUAIRE
        lance = self.lancer(d, [ids['zorval'], ids['zorval_tiers'], ids['kervilac'], ids['martin'], ids['etrangere'], ids['sans_siren']])
        self.desk.setting('missions567:pause', True)                     # IA en pause : le contrôle tourne quand même
        self.assertIn('parties56117', arret5643.DETERMINISTIC)
        with patch('agent.model.Model.complete', side_effect=AssertionError('modèle interdit')):
            out = self.desk.perform('parties56117', {'controle': lance['controle'], 'matter': d['id']})
        self.assertEqual(out['etat'], 'termine')
        c = P.controle(self.desk, ADMIN, d['id'], lance['controle'])
        etats = {(r['partie'], r['source']): r['etat'] for r in c['resultats']}
        self.assertEqual(etats[(ids['zorval'], 'entreprises')], 'lu')
        self.assertEqual(etats[(ids['zorval_tiers'], 'entreprises')], 'lu')
        self.assertEqual(etats[(ids['zorval'], 'bodacc')], 'aucun_avis')
        self.assertEqual(etats[(ids['kervilac'], 'entreprises')], 'a_confirmer')   # l'annuaire ne connaît pas ce SIREN
        self.assertEqual(etats[(ids['martin'], 'registre')], 'non_applicable')
        self.assertEqual(etats[(ids['etrangere'], 'registre')], 'non_couvert')
        self.assertEqual(etats[(ids['sans_siren'], 'registre')], 'siren_a_completer')
        annuaire = [u for u in self.http.urls if 'recherche-entreprises' in u and SIREN in u]
        self.assertEqual(len(annuaire), 1)                                # même SIREN sous deux rôles : une seule lecture
        zorval = next(r for r in c['resultats'] if r['partie'] == ids['zorval'] and r['source'] == 'entreprises')
        self.assertEqual(zorval['donnees']['denomination'], 'ZORVAL')
        self.assertIn('Présidente : DURAND CLAIRE', zorval['donnees']['representants'])
        self.assertTrue(any(x['champ'] == 'adresse' and x['different'] for x in zorval['champs']))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM societes5688').fetchone()[0], 0)   # options non cochées : rien
        self.assertEqual(crm5688.alertes(self.desk), [])                  # la lecture ponctuelle n'écrit rien dans la veille

    def test_A2_appliquer_les_champs_coches_avec_version_et_provenance(self):
        from agent import fiche5698 as F, parties56117 as P
        d, ids = self.preparer()
        self.http.annuaire = t88.ANNUAIRE
        lance = self.lancer(d, [ids['zorval']], sources=('entreprises',))
        P.executer(self.desk, {'controle': lance['controle']})
        r = next(x for x in P.controle(self.desk, ADMIN, d['id'], lance['controle'])['resultats'] if x['source'] == 'entreprises')
        self.assertTrue(r['applicable'])
        out = P.appliquer(self.desk, ADMIN, d['id'], lance['controle'], {'resultat': r['id'], 'champs': ['adresse'], 'version': r['version_depart'],
                                                                         'cle': 'cle-appliquer-0001'})
        self.assertEqual(out['champs'], ['adresse'])
        partie = F._partie(self.desk, d['id'], ids['zorval'])
        self.assertEqual(partie['adresse'], '12 RUE DES LILAS 35000 VALBRUNE')
        self.assertEqual((partie['nom'], partie['role'], partie['siren']), ('ZORVAL', 'adverse', SIREN))   # le reste est conservé
        apres = next(x for x in P.controle(self.desk, ADMIN, d['id'], lance['controle'])['resultats'] if x['id'] == r['id'])
        self.assertEqual((apres['applique_par'], apres['applicable']), ('cabinet', False))
        journal = [j['action'] for j in self.desk.db.execute('SELECT action FROM dossier_journal5697 WHERE dossier_id=?', (d['id'],))]
        self.assertIn('partie_modifiee', journal)

    def test_A2_partie_modifiee_pendant_le_controle_rien_n_est_ecrase(self):
        from agent import fiche5698 as F, parties56117 as P
        d, ids = self.preparer()
        self.http.annuaire = t88.ANNUAIRE
        lance = self.lancer(d, [ids['zorval']], sources=('entreprises',))
        P.executer(self.desk, {'controle': lance['controle']})
        r = next(x for x in P.controle(self.desk, ADMIN, d['id'], lance['controle'])['resultats'] if x['source'] == 'entreprises')
        row = F._partie(self.desk, d['id'], ids['zorval'])
        F.modifier_partie(self.desk, ADMIN, d['id'], ids['zorval'], row['version'], P._formulaire_partie(row, adresse='3 rue saisie à la main'), 'cle-manuel-0001')
        with self.assertRaises(t88.Stop) as ex:
            P.appliquer(self.desk, ADMIN, d['id'], lance['controle'], {'resultat': r['id'], 'champs': ['adresse'], 'version': r['version_depart'], 'cle': 'cle-app-0002'})
        self.assertEqual(str(ex.exception), 'version_perimee')
        self.assertEqual(F._partie(self.desk, d['id'], ids['zorval'])['adresse'], '3 rue saisie à la main')

    def test_A2_donnees_de_test_et_controle_d_un_autre_dossier_refuses(self):
        from agent import parties56117 as P
        d, ids = self.preparer()
        lance = self.lancer(d, [ids['zorval']], sources=('entreprises',))
        P.ensure_schema(self.desk)
        self.desk.db.execute("INSERT INTO resultats_parties56117(id,controle,dossier,partie,siren,version_depart,source,etat,champs_json,donnees_test) "
                             "VALUES('rp-test',?,?,?,?,1,'infogreffe','donnees_test',?,1)",
                             (lance['controle'], d['id'], ids['zorval'], SIREN, json.dumps([{'champ': 'nom', 'propose': 'ENTREPRISE TEST', 'different': True}])))
        self.desk.db.commit()
        with self.assertRaises(t88.Stop) as ex:
            P.appliquer(self.desk, ADMIN, d['id'], lance['controle'], {'resultat': 'rp-test', 'champs': ['nom'], 'version': 1, 'cle': 'cle-test-0001'})
        self.assertEqual(str(ex.exception), 'donnees_de_test')
        autre = self.dossier(titre='KERVILAC', client='KERVILAC')
        with self.assertRaises(t88.Stop) as ex:
            P.controle(self.desk, ADMIN, autre['id'], lance['controle'])
        self.assertEqual(str(ex.exception), 'controle_parties_introuvable')

    def test_A2_siren_complete_dans_la_fenetre_et_homonymes(self):
        from agent import fiche5698 as F, parties56117 as P
        d, ids = self.preparer()
        self.http.annuaire = t88.ANNUAIRE
        found = P.homonymes(self.desk, ADMIN, d['id'], 'ZORVAL')
        self.assertEqual(found['resultats'][0]['siren'], SIREN)
        row = F._partie(self.desk, d['id'], ids['sans_siren'])
        P.completer_siren(self.desk, ADMIN, d['id'], ids['sans_siren'], row['version'], '000010082', 'cle-siren-0001')
        apres = F._partie(self.desk, d['id'], ids['sans_siren'])
        self.assertEqual((apres['siren'], apres['nom'], apres['role'], apres['version']), ('000010082', 'ORLANDEC', 'autre', row['version'] + 1))
        with self.assertRaises(t88.Stop):
            P.completer_siren(self.desk, ADMIN, d['id'], ids['sans_siren'], apres['version'], '000010083', 'cle-siren-0002')   # clé de Luhn fausse

    def test_A2_option_veille_seulement_si_cochee(self):
        from agent import parties56117 as P
        d, ids = self.preparer()
        lance = self.lancer(d, [ids['zorval']], sources=('bodacc',), options=['veille'])
        P.executer(self.desk, {'controle': lance['controle']})
        self.assertEqual([r['siren'] for r in self.desk.db.execute('SELECT siren FROM societes5688')], [SIREN])

    def test_A2_routes_csrf_et_boutons(self):
        import io
        from agent import parties56117 as P, web440
        from test_v5697_dossiers import JETON, ORIGINE
        d, ids = self.preparer()

        def appel(route, data=None, csrf=JETON, role='administrateur'):
            corps = json.dumps(data or {}).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps),
                   'REQUEST_METHOD': 'GET' if data is None else 'POST'}
            out = web440.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', 'm56117/parties/' + route, {}, env['REQUEST_METHOD'])
            return out['status'][:3], json.loads(out['body'])
        statut, corps = appel(d['id'])
        self.assertEqual(statut, '200')
        self.assertTrue(corps['parties'])
        corps_lancer = {'parties': [ids['zorval']], 'sources': ['bodacc'], 'accord': True, 'cle': 'cle-route-0001'}
        self.assertEqual(appel(d['id'] + '/controles', corps_lancer, csrf='faux')[0], '403')
        statut, corps = appel(d['id'] + '/controles', corps_lancer)
        self.assertEqual((statut, corps['etat']), ('202', 'en_attente'))
        self.assertEqual(appel('inconnu')[0], '404')
        self.assertFalse(P.allowed('lecteur', 'POST', 'm56117/parties/x/controles'))
        html = self.page(d['id'], vue='parties')
        self.assertIn('data-v117-parties="%s"' % d['id'], html)
        self.assertIn('data-v117-partie="%s"' % ids['zorval'], html)
        self.assertNotIn('data-v117-partie="%s"' % ids['avocat'], html)
        self.assertIn('/static/v56117-parties.js', html)
        self.assertIn('Vérifier les parties', self.page(d['id']))
        self.assertIn('/static/v56117-parties.js', web440.STATIC)

    def test_A2_tables_declarees_a_l_export(self):
        from agent import export5688
        noms = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue({'controles_parties56117', 'resultats_parties56117', 'infogreffe_appels56117'} <= noms)


class FenetreJS(unittest.TestCase):
    """Logique de la fenêtre (``static/v56117-parties.js``) : crédits estimés, seuls les liens du BODACC cliquables, aucun HTML injecté."""

    def test_logique_et_sans_innerhtml(self):
        import shutil
        import subprocess
        from pathlib import Path
        chemin = Path(reg.__file__).parent / 'static' / 'v56117-parties.js'
        source = chemin.read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', source)
        self.assertNotIn('insertAdjacentHTML', source)
        if not shutil.which('node'):
            self.skipTest('Node.js indisponible')
        script = ("var m=require(%s);console.log(JSON.stringify([m.creditsEstimes([{id:'a',siren:'%s'},{id:'b',siren:'%s'},{id:'c',siren:'%s'}],['a','b','c'],"
                  "['infogreffe'],'production',1),m.creditsEstimes([{id:'a',siren:'%s'}],['a'],['infogreffe'],'test',1),"
                  "m.creditsEstimes([{id:'a',siren:'%s'}],['a'],['entreprises'],'production',1),m.lienBodacc('javascript:alert(1)'),"
                  "m.lienBodacc('https://www.bodacc.fr/pages/x')]))") % (json.dumps(str(chemin)), SIREN, SIREN, AUTRE, SIREN, SIREN)
        out = json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertEqual(out, [2, 0, 0, '', 'https://www.bodacc.fr/pages/x'])


# ------------------------------------------------------------------------------------------------ A3 Infogreffe, A4 INPI, A5 CourtListener
import test_v5652 as t52  # noqa: E402
from agent import adaptateurs5652 as ad, connexions5652 as cx, infogreffe56117 as IG  # noqa: E402

CLE_TEST, CLE_PROD, CLE_PORTAIL = 'cle-test-fictive-0001', 'cle-prod-fictive-0002', 'cle-portail-fictive-0003'
FICHE = {'Metadata': {'CreditsUsed': 1, 'CreditsLeft': 41}, 'Data': {'CodeGreffe': '3501', 'Siren': SIREN, 'Denomination': 'ZORVAL',
                                                                     'FormeJuridique': 'Société par actions simplifiée', 'AdresseSiege': '12 RUE DES LILAS 35000 VALBRUNE'}}


def contexte(provider, env='production', secrets=None, http=None):
    secrets = secrets or {}
    return ad.Context(provider, env, {}, lambda n: secrets.get(n, ''), http=http)


class Infogreffe(t52.Base):
    def setUp(self):
        super().setUp()
        from agent import membres5650
        membres5650.set_rights(self.desk.c['state_dir'], 'admin@example.test', 'avocat@example.test', 'avocat', {'reglages': True})
        self.fake.on('GET', 'api.datainfogreffe.fr/api/v1/Entreprise/FicheIdentite/' + SIREN, FICHE)
        IG.ensure_schema(self.desk)

    def regler(self, env='test'):
        return cx.save(self.desk, 'admin@example.test', 'administrateur', {'provider': IG.PROVIDER_IDENTITE, 'environment': env, 'cle_test': CLE_TEST,
                                                                          'cle_production': CLE_PROD, 'cap_identite_fiche': True})

    def appels(self):
        return [c for c in self.fake.calls if 'datainfogreffe' in c[1]]

    def test_deux_fiches_liens_et_etapes_dans_les_parametres(self):
        html = cx.settings_html(self.desk, '', 'admin@example.test', 'administrateur')
        self.assertIn('Infogreffe — Greffes (open data)', html)
        self.assertIn('Infogreffe — Identité des entreprises (API)', html)
        self.assertIn('>Obtenir une clé API Infogreffe</a>', html)
        self.assertIn('>Documentation de l’API</a>', html)
        self.assertIn('href="https://datainfogreffe.fr/"', html)
        self.assertIn('Copier la clé de test', html)
        self.assertIn('Crédits restants : pas encore connus', html)
        self.assertFalse({c for c, _ in cx.TOOLS.values()} & {IG.CAP_FICHE, IG.CAP_COMMUNE, IG.CAP_LISTE})   # aucun outil de l'agent

    def test_mode_test_marque_donnees_de_test_et_ne_confirme_rien(self):
        self.regler('test')
        out = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', 'DOS-001')
        self.assertEqual(out['etat'], 'lu')
        r = out['resultat']
        self.assertTrue(r['donnees_test'])
        self.assertIn('données de test', r['source'])
        self.assertFalse(IG.confirmer_utilisable(r, SIREN))
        url = self.appels()[0][1]
        self.assertIn('token=' + CLE_TEST, url)                          # la clé de l'environnement choisi
        self.assertNotIn(CLE_PROD, url)

    def test_production_credits_connus_double_clic_une_seule_lecture(self):
        self.regler('production')
        a = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', 'DOS-001')
        b = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', 'DOS-001')
        self.assertEqual(len(self.appels()), 1)
        self.assertTrue(b['rejoue'])
        self.assertTrue(IG.confirmer_utilisable(a['resultat'], SIREN))
        self.assertEqual((a['resultat']['identite']['denomination'], a['resultat']['credits_restants']), ('ZORVAL', 41))
        self.assertEqual(IG.credits_connus(self.desk)['credits'], 41)
        self.assertIn('Crédits restants connus : 41', cx.settings_html(self.desk, '', 'admin@example.test', 'administrateur'))
        self.assertIn('token=' + CLE_PROD, self.appels()[0][1])

    def test_erreurs_traduites_et_cle_jamais_conservee(self):
        self.regler('production')
        for statut, code, reessai in ((401, 'cle_refusee', True), (402, 'credits_insuffisants', True), (429, 'quota_atteint', True), (404, 'siren_non_trouve', False)):
            self.fake.calls.clear()
            self.fake.on('GET', 'FicheIdentite/' + SIREN, {}, status=statut)
            cle = 'essai-%d' % statut
            out = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', cle=cle)
            self.assertEqual((out['etat'], out['code']), ('erreur', code))
            IG.lire_identite(self.desk, SIREN, 'avocate@example.test', cle=cle)
            self.assertEqual(len(self.appels()), 2 if reessai else 1, code)   # rien n'est consommé : nouvel essai permis ; 404 : gardé
        lignes = json.dumps([dict(r) for r in self.desk.db.execute('SELECT * FROM infogreffe_appels56117')])
        audit = json.dumps([tuple(r) for r in self.desk.db.execute('SELECT * FROM audit')], default=str)
        for secret in (CLE_TEST, CLE_PROD):
            self.assertNotIn(secret, lignes)
            self.assertNotIn(secret, audit)
        from agent.erreurs5634 import explain
        self.assertIn('Paramètres', explain('cle_refusee'))
        self.assertIn('datainfogreffe.fr', explain('credits_insuffisants'))

    def test_reponse_perdue_resultat_inconnu_jamais_rejouee(self):
        self.regler('production')
        self.fake.fail['FicheIdentite'] = 'reseau'
        out = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', cle='perdue-1')
        self.assertEqual(out['etat'], 'incertain')
        self.fake.fail.clear()
        again = IG.lire_identite(self.desk, SIREN, 'avocate@example.test', cle='perdue-1')
        self.assertEqual((again['etat'], again['rejoue']), ('incertain', True))
        self.assertEqual(len(self.appels()), 1)

    def test_tester_seulement_en_mode_test(self):
        v = self.regler('production')
        out = cx.test(self.desk, 'admin@example.test', 'administrateur', v['id'])
        self.assertEqual((out['ok'], out['erreur']), (False, 'essai_production_payant'))
        self.assertEqual(self.appels(), [])
        v = self.regler('test')
        self.assertTrue(cx.test(self.desk, 'admin@example.test', 'administrateur', v['id'])['ok'])

    def test_aucune_redirection_suivie_par_le_client_commun(self):
        from agent.common import HTTP, NoRedirect
        h = HTTP(IG.API)
        self.assertTrue(any(isinstance(x, NoRedirect) for x in h.opener.handlers))

    def test_greffes_code_insee_en_texte_et_greffe_associe(self):
        self.fake.on('GET', 'referentiel-communes-greffes/records', {'total_count': 1, 'results': [
            {'commune': 'VALBRUNE', 'code_commune': '01001', 'code_postal': '01400', 'greffe': 'BOURG-EN-BRESSE', 'type_greffe': 'TC'}]})
        g = IG.InfogreffeGreffes(contexte(IG.PROVIDER_GREFFES, secrets={'api_key': CLE_PORTAIL}, http=self.fake))
        out = g.call(IG.CAP_COMMUNE, {'code_insee': '01001'})
        self.assertEqual(out['greffes'][0]['greffe'], 'BOURG-EN-BRESSE')
        self.assertEqual(out['nature'], 'greffe_associe_a_la_commune')
        self.assertIn('pas la juridiction compétente', out['avertissement'])
        url, entetes = self.fake.calls[-1][1], self.fake.calls[-1][3]
        self.assertIn('code_commune%3D%2201001%22', url)                 # zéro en tête conservé
        self.assertEqual(entetes.get('Authorization'), 'Apikey ' + CLE_PORTAIL)
        self.assertNotIn(CLE_PORTAIL, url)
        self.assertEqual(IG.code_insee('2a004'), '2A004')
        for faux in ('1001', 1001, '2C004', '01001 OR 1=1'):
            with self.assertRaises(t52.Stop):
                IG.code_insee(faux)
        sans_cle = IG.InfogreffeGreffes(contexte(IG.PROVIDER_GREFFES, http=self.fake))
        self.fake.on('GET', 'referentiel-communes-greffes/records', {'total_count': 0, 'results': []})
        with self.assertRaises(t52.Stop) as ex:
            sans_cle.call(IG.CAP_COMMUNE, {'code_insee': '35238'})
        self.assertEqual(str(ex.exception), 'donnees_greffes_reservees')
        self.assertNotIn('Authorization', self.fake.calls[-1][3])


class InpiIdentite(t52.Base):
    def test_identite_rne_capacite_distincte_et_a_qualifier(self):
        self.assertIn('à qualifier', cx.PROVIDERS['inpi_rne']['caps']['registre.identite'][0])
        self.fake.on('GET', '/api/companies/' + SIREN, {'siren': SIREN, 'formality': {'content': {'personneMorale': {
            'identite': {'entreprise': {'denomination': 'ZORVAL', 'formeJuridique': '5710'}},
            'adresseEntreprise': {'adresse': {'numVoie': '12', 'typeVoie': 'RUE', 'voie': 'DES LILAS', 'codePostal': '35000', 'commune': 'VALBRUNE'}}}}}})
        inpi = ad.InpiRne(contexte('inpi_rne', secrets={'username': 'compte-fictif', 'password': 'mdp-fictif'}, http=self.fake))
        out = inpi.call('registre.identite', {'siren': SIREN})
        self.assertEqual((out['denomination'], out['qualification']), ('ZORVAL', 'a_qualifier'))
        self.assertEqual(out['adresse'], '12 RUE DES LILAS, 35000 VALBRUNE')


class CourtListenerTypes(t52.Base):
    def setUp(self):
        super().setUp()
        base = 'https://www.courtlistener.com/api/rest/v4'
        self.fake.on('GET', '/search/?', {'results': [{'cluster_id': 501, 'caseName': 'Durand v. Martin', 'dateFiled': '2020-01-02', 'court': 'scotus'}]})
        self.fake.on('GET', '/clusters/501/', {'id': 501, 'case_name': 'Durand v. Martin', 'sub_opinions': [
            base + '/opinions/77/', base + '/opinions/78/', 'https://autre.example.test/opinions/79/']})
        self.fake.on('GET', '/opinions/77/', {'id': 77, 'type': '040dissent', 'plain_text': 'Dissent text.', 'cluster_id': 501})
        self.fake.on('GET', '/opinions/78/', {'id': 78, 'type': '020lead', 'plain_text': 'Lead opinion text.', 'cluster_id': 501})
        self.cl = ad.CourtListener(contexte('us_courtlistener', secrets={'api_key': 'jeton-fictif-123456'}, http=self.fake))

    def test_recherche_rend_un_identifiant_de_cluster_type(self):
        r = self.cl.call('decisions.rechercher', {'query': 'contract'})['resultats'][0]
        self.assertEqual(r['id'], 'cluster:501')

    def test_lecture_du_cluster_passe_par_l_opinion_principale(self):
        out = self.cl.call('decisions.lire', {'id': 'cluster:501'})
        self.assertEqual((out['id'], out['etat'], out['texte']), ('opinion:78', 'lu', 'Lead opinion text.'))
        urls = [c[1] for c in self.fake.calls]
        self.assertFalse(any('/opinions/501/' in u for u in urls))         # un cluster n'est jamais lu comme une opinion
        self.assertFalse(any('autre.example.test' in u for u in urls))
        self.assertEqual(self.cl.call('decisions.lire', {'id': '501'})['id'], 'opinion:78')   # ancienne forme : un cluster
        self.assertEqual(self.cl.call('decisions.lire', {'id': 'opinion:77'})['texte'], 'Dissent text.')

    def test_texte_vide_jamais_presente_comme_lu(self):
        self.fake.on('GET', '/opinions/78/', {'id': 78, 'type': '020lead', 'plain_text': '', 'html_with_citations': '<p>x</p>'})
        self.fake.on('GET', '/opinions/77/', {'id': 77, 'type': '040dissent', 'plain_text': ''})
        out = self.cl.call('decisions.lire', {'id': 'cluster:501'})
        self.assertEqual((out['etat'], out['resultats']), ('texte_non_disponible', []))
        self.assertEqual(out['message'], 'Texte non disponible dans ce format.')

    def test_sonde_de_lecture_lit_vraiment_une_opinion(self):
        out = self.cl.call('decisions.lire', {'sonde': True})
        self.assertEqual(out['etat'], 'lu')
        self.assertTrue(any('/opinions/78/' in c[1] for c in self.fake.calls))
        with self.assertRaises(t52.Stop):
            self.cl.call('decisions.lire', {'id': 'cluster:12; DROP'})


if __name__ == '__main__':
    unittest.main()

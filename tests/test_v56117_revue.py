"""5.6.117, lot B : citations au passage près (B1), état de lecture des documents (B2), revue tabulaire des documents (B3).

Services réels (``citations56117``, ``etatdoc56117``, ``revue56117``, ``recherche5695``, moteur des travaux, index local SQLite temporaire) ;
le modèle est un faux (``FauxModele`` : local, sortie fixée, appels comptés) ; aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL,
KERVILAC, DOS-001, example.test).
"""
import io
import json
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch

from agent import citations56117 as C, etatdoc56117 as ED, membres5650, recherche5695 as R, revue56117 as RV
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex
import test_agent as fx

_ETATS = ED.etats_dossier

ROOT = Path(__file__).resolve().parents[1]
PREFIX = '/agent-courriel'
MID = 'DOS-001'
DURAND = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
BASE = '/Dossiers/DEMO/'
CONTRAT = BASE + 'Contrat KERVILAC.pdf'
SCAN = BASE + 'Scan ZORVAL.pdf'
AVENANT = BASE + 'Avenant ZORVAL.docx'
INCOMPLET = BASE + 'Statuts KERVILAC.pdf'
NOUVEAU = BASE + 'Courrier MARTIN.pdf'
CLAUSE = 'En cas de changement de contrôle de la société KERVILAC, le contrat pourra être résilié par ZORVAL avec un préavis de trois mois.'
TEXTE_CONTRAT = ('[Page 1]\nContrat de distribution entre la société KERVILAC et la société ZORVAL.\nArticle 1 — Objet : distribution exclusive '
                 'des produits dans la région. Le contrat est conclu pour une durée de cinq ans à compter de sa signature.\n'
                 '[Page 2]\nArticle 7 — Changement de contrôle.\n' + CLAUSE + '\nArticle 8 — Prix : le prix annuel est de 120 000 euros hors taxes.\n')
TEXTE_AVENANT = ('Avenant n° 1 au contrat KERVILAC / ZORVAL.\nLes parties modifient l’article 8 conformément à l’annexe 2 ci-jointe.\n'
                 'Produit      Quantité      Prix\nCafé         100           12\nThé          50            8\nSucre        20            3\n'
                 'Fait à Valbrune, le 3 mars 2026, entre DURAND et MARTIN.\n')
TEXTE_INCOMPLET = '[Page 1]\nStatuts de la société KERVILAC, société par actions simplifiée au capital de 10 000 euros.\n[Page 2]\n\n[Page 3]\nArticle 3 — Siège social à Valbrune.\n'


def _refuse_reseau(*a, **k):
    raise AssertionError('aucun appel réseau réel dans ces essais')


class FauxModele:
    """Modèle des essais : local (destination « ollama »), sortie calculée par ``reponse(charge)``, charges reçues gardées."""
    def __init__(self, reponse, appels):
        self.reponse, self.appels = reponse, appels
        self.cfg = {'provider_type': 'ollama', 'model': 'essai-local'}

    def complete(self, messages, temperature=None, max_tokens=3000, json_schema=None):
        charge = json.loads(messages[-1]['content'])
        self.appels.append(charge)
        return json.dumps(self.reponse(charge), ensure_ascii=False)


def reponse_type(charge):
    """Réponse fictive : la clause de changement de contrôle et la durée trouvées dans le contrat (extraits exacts) ; un montant « trouvé »
    avec un extrait inventé ; le reste « absent »."""
    out = []
    for q in charge['questions']:
        if charge['document'] == 'Contrat KERVILAC.pdf' and q['id'] == 'changement_controle':
            out.append({'question': q['id'], 'statut': 'trouve', 'reponse': 'Résiliation possible par ZORVAL, préavis de trois mois.',
                        'extrait': 'en cas de changement de contrôle de la société KERVILAC,  le contrat pourra être résilié par ZORVAL'})
        elif charge['document'] == 'Contrat KERVILAC.pdf' and q['id'] == 'duree':
            out.append({'question': q['id'], 'statut': 'trouve', 'reponse': 'Cinq ans.', 'extrait': 'conclu pour une durée de cinq ans'})
        elif q['id'] == 'montant':
            out.append({'question': q['id'], 'statut': 'trouve', 'reponse': '150 000 euros.', 'extrait': 'le prix annuel est de 150 000 euros'})
        else:
            out.append({'question': q['id'], 'statut': 'absent', 'reponse': ''})
    out.append({'question': 'question_inventee', 'statut': 'trouve', 'reponse': 'x', 'extrait': 'y'})
    return {'reponses': out}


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
        self.index = DocumentIndex(self.f.c['state_dir'])
        self.addCleanup(self.index.db.close)
        self.origin = 'https://cabinet.example.test'
        self.auth = {'origin': self.origin, 'csrf': 'test-csrf', 'prefix': PREFIX}
        self.n = 0
        R._CACHE.clear()
        self.piece(CONTRAT, TEXTE_CONTRAT, '"v1"')
        self.piece(SCAN, '', '"s1"', 'pdf_scan_ocr_necessaire')
        self.piece(AVENANT, TEXTE_AVENANT, '"a1"')
        self.piece(INCOMPLET, TEXTE_INCOMPLET, '"i1"')
        self.index.db.execute('INSERT INTO inventory_seen VALUES(?,?,?)', (MID, 'gen-essai', NOUVEAU))
        self.index.db.commit()

    def piece(self, chemin, texte, etag, erreur=''):
        self.index.remove(MID, chemin)
        self.index.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (MID, chemin, etag, '2026-11-20', texte, erreur))
        self.index.db.commit()
        if texte:
            self.index.put_source(MID, chemin, texte, etag, '2026-11-20', 'document')

    def cle(self):
        self.n += 1
        return 'cle-117b-essai-%04d' % self.n

    def env(self, acteur, data=None, methode='POST', csrf='test-csrf'):
        brut = json.dumps(data or {}).encode()
        return {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.origin, 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
                'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}

    def revue(self, route, data=None, acteur=DURAND, methode='POST', args=None):
        out = RV.api(self.env(acteur, data, methode), self.d, self.auth, PREFIX, RV.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def citations(self, route, data=None, acteur=DURAND, methode='POST', args=None):
        out = C.api(self.env(acteur, data, methode), self.d, self.auth, PREFIX, C.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def ancre(self, chemin=CONTRAT, extrait=CLAUSE):
        return C.ancrer(self.index, MID, chemin, extrait)

    def remplir_et_executer(self, reponse=reponse_type, **extra):
        r = self.revue('remplir', {'d': MID, 'cle': self.cle(), **extra})
        self.assertEqual(r['status'], '200 OK', r['body'])
        appels = []
        with patch.object(RV, '_modele', lambda desk, matter: FauxModele(reponse, appels)):
            out = self.d.perform(RV.JOB, {'demande': r['json']['id'], 'matter': MID})
        return out, appels

    def cellule(self, chemin, question):
        g = RV.grille(self.d, DURAND, MID, self.index)
        ligne = next(l for l in g['lignes'] if l['document']['chemin'] == chemin)
        return next(c for c in ligne['cellules'] if c['question'] == question)


# ================================================================================================ B1 : citations au passage près
class Citations(Base):
    def test_B1_ancrage_document_version_page_positions_extrait_exact(self):
        a = C.ancrer(self.index, MID, CONTRAT, '« en cas de changement de contrôle de la société kervilac »')
        self.assertEqual((a['document'], a['version'], a['page']), (CONTRAT, '"v1"', 2))
        self.assertEqual(TEXTE_CONTRAT[a['debut']:a['fin']], a['extrait'])
        self.assertTrue(a['extrait'].startswith('En cas de changement de contrôle'))     # extrait EXACT de la source, pas celui proposé
        sans_page = C.ancrer(self.index, MID, AVENANT, 'conformément à l’annexe 2')
        self.assertIsNone(sans_page['page'])                                            # un Word n'a pas de page : rien n'est inventé
        self.assertIsNone(C.ancrer(self.index, MID, CONTRAT, 'préavis de six mois'))
        self.assertIsNone(C.ancrer(self.index, MID, CONTRAT, 'contrôle'))               # trop court : jamais « retrouvé »

    def test_B1_relue_retrouvee_puis_piece_modifiee_perd_l_etiquette(self):
        c = self.ancre()
        r = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual((r['etat'], r['libelle'], r['palier']), ('retrouvee', 'Citation exacte', 'exacte'))   # 5.6.128 (P1) : palier
        self.piece(CONTRAT, TEXTE_CONTRAT.replace('trois mois', 'six mois'), '"v2"')
        r = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual((r['etat'], r['motif']), ('a_verifier', 'source_modifiee'))
        self.assertIn('modifiée', r['libelle'])
        # mutation : sans le contrôle de version, l'ancienne citation passerait encore pour retrouvée (texte identique au début)
        with patch.object(C, 'document_indexe', lambda i, m, d: (TEXTE_CONTRAT, '"v1"', '')):
            self.assertEqual(C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]['etat'], 'retrouvee')

    def test_B1_piece_retiree_absente_ou_dossier_interdit(self):
        c = self.ancre()
        with patch('agent.recherche5695.pieces_ecartees', return_value={CONTRAT}):
            self.assertEqual(C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]['motif'], 'source_retiree')
        self.index.remove(MID, CONTRAT)
        self.assertEqual(C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]['motif'], 'document_absent')
        membres5650.set_reserve(self.f.c['state_dir'], MID, ['autre@example.test'])
        r = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual((r['etat'], r['motif'], r['document']), ('a_verifier', 'acces_non_autorise', ''))   # rien n'est dit de la pièce

    def test_B1_positions_decalees_dans_la_meme_version_relues(self):
        c = dict(self.ancre(), debut=0, fin=20)
        r = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual(r['etat'], 'retrouvee')
        self.assertEqual(TEXTE_CONTRAT[r['debut']:r['fin']], r['extrait'])

    def test_B1_libelles_distincts_et_validation_par_version(self):
        c = self.ancre()
        r = self.citations('valider', {'d': MID, 'citation': c, 'argument': 'ZORVAL peut résilier en cas de cession de KERVILAC.', 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        lu = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual(lu['libelle'], 'Citation exacte')                            # 5.6.128 (P1)
        self.assertEqual((lu['validation']['etat'], lu['validation']['libelle']), ('validee', 'Argument validé par l’avocat'))
        self.piece(CONTRAT, TEXTE_CONTRAT + '\nArticle 9 — Divers.', '"v2"')
        lu = C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]
        self.assertEqual(lu['etat'], 'a_verifier')
        self.assertEqual(lu['validation']['etat'], 'version_anterieure')              # la décision humaine reste, dite « à revoir »
        self.assertIn('version antérieure', lu['validation']['libelle'])

    def test_B1_validation_droits_idempotence_refus_et_retrait(self):
        c = self.ancre()
        self.assertEqual(self.citations('valider', {'d': MID, 'citation': c, 'argument': 'x', 'cle': self.cle()}, acteur=ASSISTANT)['status'], '403 Forbidden')
        faux = dict(c, extrait='Une phrase qui ne figure nulle part dans la pièce.')
        r = self.citations('valider', {'d': MID, 'citation': faux, 'argument': 'Argument', 'cle': self.cle()})
        self.assertEqual((r['status'], r['json']['error']), ('409 Conflict', 'citation_non_retrouvee'))
        cle = self.cle()
        r1 = self.citations('valider', {'d': MID, 'citation': c, 'argument': 'Argument A', 'cle': cle})
        r2 = self.citations('valider', {'d': MID, 'citation': c, 'argument': 'Argument A', 'cle': cle})
        self.assertTrue(r2['json'].get('rejoue'))
        self.assertEqual(self.citations('valider', {'d': MID, 'citation': c, 'argument': 'Autre', 'cle': cle})['status'], '409 Conflict')
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM citations56117_validations').fetchone()[0], 1)
        ident = r1['json']['id']
        self.assertEqual(self.citations('retirer', {'d': MID, 'validation': ident, 'version': 7, 'motif': 'Erreur', 'cle': self.cle()})['status'], '409 Conflict')
        r = self.citations('retirer', {'d': MID, 'validation': ident, 'version': 1, 'motif': 'Clause renégociée', 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        ligne = self.d.db.execute('SELECT etat, motif FROM citations56117_validations WHERE id=?', (ident,)).fetchone()
        self.assertEqual(tuple(ligne), ('retiree', 'Clause renégociée'))                 # rien n'est supprimé
        self.assertIsNone(C.relire(self.d, MID, [c], *DURAND, index=self.index)[0]['validation'])

    def test_B1_relire_citations_porte_l_ancre_et_la_piece_retiree(self):
        passages, _ = R.chercher(self.d, MID, 'changement de contrôle résiliation', 5, *DURAND, index=self.index, memoire=False)
        p = next(x for x in passages if x['document'] == CONTRAT)
        cit = {'source_id': p['source_id'], 'version': p['version'], 'section': p['localisateur']['numero'], 'passage': CLAUSE}
        r = R.relire_citations(self.d, MID, [cit], *DURAND, index=self.index)[0]
        self.assertEqual((r['etat'], r['palier']), ('verifiee', r['palier']))
        self.assertIn(r['libelle'], ('Citation exacte', 'Citation retrouvée à la typographie près'))   # 5.6.128 (P1)
        self.assertEqual((r['ancre']['document'], r['ancre']['version'], r['ancre']['page']), (CONTRAT, '"v1"', 2))
        self.assertEqual(TEXTE_CONTRAT[r['ancre']['debut']:r['ancre']['fin']], r['ancre']['extrait'])
        with patch('agent.recherche5695.pieces_ecartees', return_value={CONTRAT}):
            r = R.relire_citations(self.d, MID, [cit], *DURAND, index=self.index)[0]
        self.assertEqual((r['etat'], r['motif']), ('a_verifier', 'source_retiree'))
        self.assertNotIn('ancre', r)

    def test_B1_lecteur_surligne_la_version_citee_et_echappe(self):
        self.piece(AVENANT, TEXTE_AVENANT + '<script>alert(1)</script> Clause spéciale réservée à ZORVAL seulement.', '"a2"')
        c = C.ancrer(self.index, MID, AVENANT, 'Clause spéciale réservée à ZORVAL seulement')
        v = C.lire_passage(self.d, DURAND, PREFIX, MID, c, self.index)
        self.assertEqual(v['etat'], 'retrouvee')
        self.assertIn('<mark class="c117-mark" id="c117-passage" tabindex="-1">Clause spéciale réservée à ZORVAL seulement</mark>', v['html'])
        self.assertNotIn('<script>', v['html'])
        self.assertIn('&lt;script&gt;', v['html'])
        pdf = C.lire_passage(self.d, DURAND, PREFIX, MID, self.ancre(), self.index)
        self.assertEqual((pdf['kind'], pdf['page']), ('pdf', 2))
        self.assertTrue(pdf['fichier_url'].startswith(PREFIX + '/dossier/fichier?'))
        self.piece(CONTRAT, TEXTE_CONTRAT.replace('Article 7', 'Article 9'), '"v2"')
        v = C.lire_passage(self.d, DURAND, PREFIX, MID, dict(self.ancre(), version='"v1"'), self.index)
        self.assertEqual(v['etat'], 'a_verifier')
        self.assertIn('a changé depuis la citation', v['note'])
        self.assertIn('Extrait tel qu’il a été cité', v['html'])                       # jamais la version actuelle présentée comme la version citée
        self.assertIn('version actuelle', v['html'])

    def test_B1_route_passage_404_neutre_pour_un_dossier_interdit(self):
        c = json.dumps(self.ancre())
        with patch.object(C, '_index', lambda desk, index=None: (self.index, False)):
            r = self.citations('passage', methode='GET', args={'d': MID, 'c': c})
            self.assertEqual(r['status'], '200 OK', r['body'])
            membres5650.set_reserve(self.f.c['state_dir'], MID, ['autre@example.test'])
            r = self.citations('passage', methode='GET', args={'d': MID, 'c': c})
        self.assertEqual((r['status'], r['json']['error']), ('404 Not Found', 'introuvable'))
        self.assertNotIn('KERVILAC', r['body'])


# ================================================================================================ B2 : état de chaque document
class EtatDocuments(Base):
    def test_B2_six_etats_deduits_sans_nouvelle_table(self):
        avant = {r[0] for r in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.piece(BASE + 'Plan.dwg', '', '"d1"', 'format_a_convertir_dwg')
        etats = ED.etats_dossier(self.d, MID, self.index)
        self.assertEqual(etats[CONTRAT]['etat'], 'indexe')
        self.assertEqual(etats[SCAN]['etat'], 'ocr_necessaire')
        self.assertEqual(etats[INCOMPLET]['etat'], 'lecture_partielle')
        self.assertIn('page 2', etats[INCOMPLET]['motif'])
        self.assertEqual((etats[BASE + 'Plan.dwg']['etat'], etats[BASE + 'Plan.dwg']['motif']), ('erreur', 'format non pris en charge (à convertir en PDF ou en Word)'))
        self.assertEqual(etats[NOUVEAU]['etat'], 'recu')
        with patch.object(ED, 'analyse_en_cours', return_value=True):
            self.assertEqual(ED.etats_dossier(self.d, MID, self.index)[NOUVEAU]['etat'], 'en_lecture')
        self.assertEqual({r[0] for r in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}, avant)   # lecture seule
        for st in etats.values():
            self.assertNotRegex(st['libelle'] + st['motif'], r'\b[a-z]+_[a-z_]+\b')    # aucun code interne à l'écran
        self.assertEqual([k for k, st in etats.items() if st['complet']], [AVENANT, CONTRAT])

    def test_B2_tableaux_annexes_et_pages_non_lues_signales(self):
        etats = ED.etats_dossier(self.d, MID, self.index)
        codes = {s['code'] for s in etats[AVENANT]['signalements']}
        self.assertEqual(codes, {'tableaux', 'annexes_non_lues'})
        self.assertIn('2', next(s['libelle'] for s in etats[AVENANT]['signalements'] if s['code'] == 'annexes_non_lues'))
        self.assertIn('pages_sans_texte', {s['code'] for s in etats[INCOMPLET]['signalements']})
        self.piece(AVENANT, TEXTE_AVENANT + '\nANNEXE 2\nTarifs révisés.\n', '"a2"')
        self.assertNotIn('annexes_non_lues', {s['code'] for s in ED.etats_dossier(self.d, MID, self.index)[AVENANT]['signalements']})
        self.assertIn('classeur', {s['code'] for s in ED.signalements('a\tb\tc', BASE + 'Tableau.xlsx')})


# ================================================================================================ B3 : revue tabulaire
class Revue(Base):
    def test_B3_sous_vue_revue_en_dernier_defaut_inchange_et_routes(self):
        from agent import fiche_ui5698, shell501, web440
        from agent.standalone_auth import allowed
        self.assertEqual([k for k, _ in fiche_ui5698.SOUS_VUES], ['repertoire', 'type', 'revue'])   # 5.6.117 (lot F, F1) : répertoire d'abord
        html = fiche_ui5698.fichiers_html(self.d, {}, DURAND, PREFIX, {'id': MID, 'path': '/Dossiers/DEMO'}, {'sous': 'type'}, lambda: '<p>PAR-TYPE</p>')
        self.assertIn('PAR-TYPE', html)                                                # « Par type » à un clic, inchangé
        self.assertIn('aria-selected="true" aria-controls="d98-fichiers-panneau">Par type', html)
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            html = fiche_ui5698.fichiers_html(self.d, {}, DURAND, PREFIX, {'id': MID, 'path': '/Dossiers/DEMO'}, {'sous': 'revue'}, lambda: 'X')
        self.assertIn('id="r117-revue"', html)
        self.assertIn('v56117-revue.js', html)
        for route in RV.ECRITURES:
            self.assertTrue(allowed('avocat', 'POST', '/api440/' + RV.PREFIXE + route), route)
            self.assertFalse(allowed('assistant', 'POST', '/api440/' + RV.PREFIXE + route), route)
        self.assertTrue(allowed('assistant', 'GET', '/api440/' + RV.PREFIXE + 'grille'))
        self.assertTrue(allowed('avocat', 'POST', '/api440/' + C.PREFIXE + 'valider'))
        self.assertFalse(allowed('assistant', 'POST', '/api440/' + C.PREFIXE + 'valider'))
        for nom, genre in RV.statiques().items():
            self.assertEqual(web440.STATIC[nom], genre)
            self.assertTrue((ROOT / 'agent' / nom.lstrip('/')).is_file(), nom)

    def vue(self, acteur=DURAND):
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            return RV.vue_html(self.d, acteur, PREFIX, {'id': MID})

    def test_B3_grille_une_ligne_par_document_une_colonne_par_question(self):
        html = self.vue()
        self.assertEqual(html.count('<tr><th scope="row" class="r117-doc"'), 5)
        for _, libelle, _ in RV.JEUX['conseil'][1]:
            self.assertIn('>%s</th>' % libelle, html)
        self.assertIn('Pas encore examiné', html)
        self.assertIn('Document non lu', html)                                         # le scan et le fichier seulement reçu
        self.assertNotIn('Absent des documents lus</span>', html)
        texte = re.sub(r'<[^>]+>', ' ', html.split('<script')[0])
        self.assertNotRegex(texte, r'\b(?:non_lu|a_relire|ocr_necessaire|lecture_partielle|changement_controle)\b')
        self.assertIn('Corriger', html)
        self.assertNotIn('Corriger', self.vue(ASSISTANT))                              # lecture seule pour l'assistant

    def test_B3_ia_en_pause_rien_n_est_lance_message_clair(self):
        self.d.setting('missions567:pause', True)
        r = self.revue('remplir', {'d': MID, 'cle': self.cle()})
        self.assertEqual((r['status'], r['json']['error']), ('409 Conflict', 'ia_en_pause'))
        self.assertIn('aucun remplissage n’a été lancé', r['json']['message'])
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind=?", (RV.JOB,)).fetchone()[0], 0)
        self.assertIn('Remplissage indisponible', self.vue())
        self.assertNotIn('>Remplir la revue</button>', self.vue())

    def test_B3_demande_en_arriere_plan_sans_modele_dans_la_requete(self):
        with patch('agent.model.Model', side_effect=AssertionError('modèle appelé dans la requête web')), \
                patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            r = self.revue('remplir', {'d': MID, 'cle': self.cle()})
            self.assertEqual(r['status'], '200 OK', r['body'])
            self.assertEqual(r['json']['documents'], 3)                                # contrat, avenant, statuts lus en partie ; jamais le scan
            self.assertEqual(self.revue('remplir', {'d': MID, 'cle': self.cle()})['json']['error'], 'remplissage_en_cours')
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind=?", (RV.JOB,)).fetchone()[0], 1)
        self.assertEqual(self.revue('remplir', {'d': MID, 'cle': self.cle()}, acteur=ASSISTANT)['status'], '403 Forbidden')

    def test_B3_remplissage_cellules_sourcees_jamais_absent_sur_lecture_partielle(self):
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            out, appels = self.remplir_et_executer()
            self.assertEqual(out['etat'], 'fait', out)
            self.assertEqual(sorted(a['document'] for a in appels if 'document' in a), ['Avenant ZORVAL.docx', 'Contrat KERVILAC.pdf', 'Statuts KERVILAC.pdf'])
            self.assertTrue(all('citation' in a for a in appels if 'document' not in a))   # 5.6.128 (P1) : jugements de sens seulement
            c = self.cellule(CONTRAT, 'changement_controle')
            self.assertEqual((c['etat'], c['libelle']), ('verifie', 'Vérifié dans la source'))
            self.assertEqual((c['source']['document'], c['source']['version'], c['source']['page']), (CONTRAT, '"v1"', 2))
            self.assertEqual(TEXTE_CONTRAT[c['source']['debut']:c['source']['fin']], c['source']['extrait'])
            self.assertEqual(self.cellule(CONTRAT, 'montant')['etat'], 'a_relire')        # extrait inventé : jamais « vérifié »
            self.assertEqual(self.cellule(CONTRAT, 'garantie')['etat'], 'absent')         # pièce lue en entier
            self.assertEqual(self.cellule(INCOMPLET, 'garantie')['etat'], 'indetermine')  # lue en partie : l'absence n'est pas affirmée
            self.assertEqual(self.cellule(SCAN, 'garantie')['etat'], 'non_lu')            # jamais « clause absente » sur un scan illisible
            self.assertEqual(self.cellule(NOUVEAU, 'duree')['etat'], 'non_lu')
            self.assertFalse(self.d.db.execute("SELECT 1 FROM revue56117_cellules WHERE question='question_inventee'").fetchone())
            html = self.vue()
            self.assertIn('data-c117-citation', html)
            self.assertIn('Voir le passage (p. 2)', html)

    def test_B3_nouvelle_version_ne_remet_en_cause_que_ses_cellules(self):
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            self.remplir_et_executer()
            self.piece(AVENANT, TEXTE_AVENANT + '\nNouvelle mention.', '"a2"')
            self.assertEqual(self.cellule(AVENANT, 'duree')['etat'], 'a_relire')
            self.assertIn('nouvelle version', self.cellule(AVENANT, 'duree')['motif'])
            self.assertEqual(self.cellule(CONTRAT, 'changement_controle')['etat'], 'verifie')
            self.assertEqual(self.cellule(CONTRAT, 'garantie')['etat'], 'absent')
            out, appels = self.remplir_et_executer()
            self.assertEqual([a['document'] for a in appels], ['Avenant ZORVAL.docx'])  # seul le document modifié est relu
            self.assertEqual(self.cellule(AVENANT, 'duree')['etat'], 'absent')

    def test_B3_correction_motif_gardee_historique_et_garde_absent(self):
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            self.remplir_et_executer()
            c = self.cellule(CONTRAT, 'montant')
            base = {'d': MID, 'document': CONTRAT, 'question': 'montant', 'reponse': '120 000 euros HT par an.', 'etat': 'verifie',
                    'extrait': 'le prix annuel est de 120 000 euros hors taxes', 'version': c['revision']}
            self.assertEqual(self.revue('corriger', {**base, 'motif': '', 'cle': self.cle()})['json']['champs'], {'motif': RV.MESSAGES['motif_requis']})
            self.assertEqual(self.revue('corriger', {**base, 'motif': 'x', 'version': 99, 'cle': self.cle()})['status'], '409 Conflict')
            mauvais = self.revue('corriger', {**base, 'extrait': 'prix inventé de toutes pièces', 'motif': 'x', 'cle': self.cle()})
            self.assertEqual(mauvais['json']['error'], 'extrait_introuvable')
            r = self.revue('corriger', {**base, 'motif': 'Montant lu dans l’article 8.', 'cle': self.cle()})
            self.assertEqual(r['status'], '200 OK', r['body'])
            c = self.cellule(CONTRAT, 'montant')
            self.assertEqual((c['etat'], c['reponse'], c['correction']['motif']), ('verifie', '120 000 euros HT par an.', 'Montant lu dans l’article 8.'))
            self.assertEqual(c['source']['page'], 2)
            for chemin in (SCAN, INCOMPLET):                                              # « absent » refusé sur une pièce non lue en entier
                cel = self.cellule(chemin, 'garantie')
                r = self.revue('corriger', {'d': MID, 'document': chemin, 'question': 'garantie', 'reponse': '', 'etat': 'absent',
                                            'motif': 'Rien vu', 'version': cel['revision'], 'cle': self.cle()})
                self.assertEqual(r['json']['error'], 'absent_interdit', chemin)
            out, _ = self.remplir_et_executer(mode='tout')                               # un nouveau remplissage ne touche pas la correction
            c = self.cellule(CONTRAT, 'montant')
            self.assertEqual((c['etat'], c['reponse']), ('verifie', '120 000 euros HT par an.'))
            hist = RV.historique(self.d, MID, CONTRAT, 'montant')
            self.assertEqual([h['nature'] for h in hist], ['remplissage', 'correction', 'remplissage'])
            self.assertEqual(hist[1]['motif'], 'Montant lu dans l’article 8.')
            self.piece(CONTRAT, TEXTE_CONTRAT + '\nArticle 9 — Divers.', '"v2"')
            c = self.cellule(CONTRAT, 'montant')
            self.assertEqual(c['etat'], 'a_relire')                                       # correction faite sur une version antérieure
            self.assertFalse(c['correction']['a_jour'])

    def test_B3_questions_du_cabinet_modifiables_et_jeu_du_dossier(self):
        qs, rev = RV.questions(self.d, 'conseil')
        texte = RV._texte_questions(qs).replace('Montant', 'Montant') + '\nNon-concurrence | Clause de non-concurrence et sa durée'
        r = self.revue('questions', {'jeu': 'conseil', 'questions': texte, 'version': rev, 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        qs2, rev2 = RV.questions(self.d, 'conseil')
        self.assertEqual([q['id'] for q in qs2][:5], [q['id'] for q in qs])          # libellés inchangés : mêmes colonnes
        self.assertEqual((len(qs2), rev2), (6, 1))
        self.assertEqual(self.revue('questions', {'jeu': 'conseil', 'questions': texte, 'version': 0, 'cle': self.cle()})['status'], '409 Conflict')
        self.assertEqual(self.revue('questions', {'jeu': 'conseil', 'questions': '\n', 'version': 1, 'cle': self.cle()})['json']['error'], 'questions_requises')
        self.revue('questions', {'jeu': 'conseil', 'questions': '', 'retablir': True, 'version': 1, 'cle': self.cle()})
        self.assertEqual(len(RV.questions(self.d, 'conseil')[0]), 5)
        self.assertEqual(self.revue('questions', {'jeu': 'conseil', 'questions': texte, 'version': 2, 'cle': self.cle()}, acteur=ASSISTANT)['status'], '403 Forbidden')
        r = self.revue('jeu', {'d': MID, 'jeu': 'contentieux', 'version': 0, 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertIn('>Prétention</th>', self.vue())

    def test_B3_ia_en_pause_au_demarrage_du_travail(self):
        with patch.object(RV.ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k)):
            r = self.revue('remplir', {'d': MID, 'cle': self.cle()})
            self.d.setting('missions567:pause', True)
            appels = []
            with patch.object(RV, '_modele', lambda desk, matter: FauxModele(reponse_type, appels)):
                out = self.d.perform(RV.JOB, {'demande': r['json']['id'], 'matter': MID})
        self.assertEqual(out['etat'], 'bloque')
        self.assertEqual(appels, [])
        self.assertIn('IA en pause', RV.lire_demande(self.d, DURAND, MID, r['json']['id'])['motif'])

    def test_B3_dossier_reserve_404_neutre_et_export_declare(self):
        from agent import export5688
        membres5650.set_reserve(self.f.c['state_dir'], MID, ['autre@example.test'])
        r = self.revue('grille', methode='GET', args={'d': MID})
        self.assertEqual((r['status'], r['json']['error']), ('404 Not Found', 'introuvable'))
        self.assertNotIn('KERVILAC', r['body'])
        self.assertIn('revue56117', export5688.MODULES_DECLARANTS)
        self.assertIn('citations56117', export5688.MODULES_DECLARANTS)
        declarees = {t[2] for t in RV.EXPORT + C.EXPORT} | {t for t, _ in RV.EXPORT_EXCLUES + C.EXPORT_EXCLUES}
        tables = {r[0] for r in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'revue56117%' OR name LIKE 'citations56117%')")}
        self.assertEqual(tables, declarees)


if __name__ == '__main__':
    unittest.main()

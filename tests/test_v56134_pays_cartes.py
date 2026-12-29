"""5.6.134 (lot pays et cartes) : sept cartes « Produire » par droit, document propre, délais des modules existants, packs reçus.

Données fictives (domaines ``.test``), aucun appel réseau. Les tests vérifient le circuit et les refus, pas la qualité juridique."""
import re
import unittest

import test_v56108_questionnaires as q108
from test_v5689_ia import AVOCAT, MID
from agent import bibliotheque5639 as lib, cartes134 as C, juridiction56120 as J, packs56121 as P, produire56120 as PR, questionnaires56108 as Q
from agent.bibliotheque_word5640 import docx_text
from agent.cartes134_textes import CADRE, LANGUES, PLAN, RUBRIQUES, TEXTES
from agent.common import Stop

LOIS = ('FR', 'CA-QC', 'CA-FED', 'BE', 'CH', 'DE', 'ES', 'FI', 'UK-EAW', 'CA-ON')
CARTES = ('divorce', 'pension_alimentaire', 'protection_majeurs', 'succession', 'execution_mobiliere', 'execution_immobiliere', 'penal')


class Contenu(unittest.TestCase):
    def test_chaque_droit_ouvert_a_une_carte_ou_une_explication(self):
        self.assertEqual(set(LOIS), set(J.DROITS_PRIS_EN_CHARGE) | set(J.DROITS_OUVERTS))
        for droit in LOIS:
            for carte in C.CARTES:
                with self.subTest(droit=droit, carte=carte):
                    if (carte, droit) in C.DROITS:
                        self.assertEqual(C.absence(carte, droit), '')
                        self.assertIn(C.ident(carte, droit), lib.BUILTIN)
                    else:
                        self.assertIn('province', C.absence(carte, droit))
        self.assertEqual(len(C.TEMPLATES), 68)

    def test_textes_complets_dans_les_cinq_langues(self):
        for langue in LANGUES:
            self.assertEqual(set(CADRE[langue]), set(CADRE['fr']))
            self.assertEqual(set(RUBRIQUES[langue]), set(RUBRIQUES['fr']))
            for carte in PLAN:
                self.assertEqual(set(TEXTES[carte][langue]), set(TEXTES[carte]['fr']), (carte, langue))
                self.assertGreaterEqual(len(TEXTES[carte][langue]['pieces']), 4)
                self.assertEqual(len(TEXTES[carte][langue]['verifier']), len(TEXTES[carte]['fr']['verifier']))

    def test_questionnaire_court_dans_la_langue_du_droit(self):
        for ident, (carte, droit) in C.VARIANTES.items():
            with self.subTest(ident=ident):
                t = lib.BUILTIN[ident]
                self.assertEqual((t['droit'], t['langue'], t['relecteur']), (droit, C.LANGUE[droit], ''))
                champs = {c['id']: c for c in Q.deriver(t)['champs']}
                self.assertLessEqual(len(champs), 17)
                self.assertEqual({k for k, c in champs.items() if c['type'] == 'partie'}, {'client', 'adverse'})
                self.assertTrue(champs['demandes']['bloquant_signature'])
                self.assertFalse(any(c['libelle'].startswith('Clause') for c in champs.values()))

    def test_trame_sans_crochet_ni_note_interne(self):
        for t in C.TEMPLATES:
            texte = re.sub(r'\[\[.*?\]\]', '', '\n'.join(t['texte']))
            self.assertNotRegex(texte, r'\[|(?i:à vérifier|zu prüfen|por comprobar|to be checked|tarkistettava|axiorhub)', t['id'])
            self.assertEqual(lib.check_structure(t['texte']) or None, None)

    def test_aucun_texte_francais_dans_les_autres_langues(self):
        for (carte, droit), d in C.DROITS.items():
            if C.LANGUE[droit] == 'fr':
                continue
            textes = ' '.join((d['titre'], d['question'], d['regle']) + d['verifier'])
            self.assertNotRegex(textes, r'(?i)\b(?:selon|délai|délais|quel|quelle|avec|pour|à vérifier)\b', (carte, droit))

    def test_reference_non_lue_annoncee_a_l_ecran_seulement(self):
        marques = ('[à vérifier]', '[zu prüfen]', '[por comprobar]', '[to be checked]', '[tarkistettava]')
        self.assertTrue(any(m in v for d in C.DROITS.values() for v in d['verifier'] for m in marques))
        for d in C.DROITS.values():
            self.assertFalse(any(m in d['regle'] for m in marques))
            self.assertTrue(all(u.startswith('https://') for u in d['sources']))


class Delais(unittest.TestCase):
    def test_chaque_delai_vient_d_un_module_existant(self):
        for (carte, droit), d in C.DROITS.items():
            self.assertEqual(len(C.delais(carte, droit)), len(d['delais']), (carte, droit))
        self.assertEqual([(r['nombre'], r['unite']) for r in C.delais('mobilier', 'CH')], [(10, 'jours')])
        self.assertEqual([(r['nombre'], r['unite']) for r in C.delais('divorce', 'FR')], [(1, 'mois')])

    def test_aucun_delai_civil_pour_le_divorce_allemand_ni_pour_le_penal_francais(self):
        self.assertEqual(C.delais('divorce', 'DE'), [])
        self.assertEqual(C.delais('penal', 'FR'), [])
        self.assertIn('Aucun délai enregistré', C.panneau_html(None, 'p134_penal_fr'))

    def test_regle_disparue_jamais_remplacee(self):
        d = {**C.DROITS[('divorce', 'FR')], 'delais': ('FR/inconnue', 'CPC:inconnue', 'AUTRE:x')}
        with q108.patch.dict(C.DROITS, {('divorce', 'FR'): d}):
            self.assertEqual(C.delais('divorce', 'FR'), [])


class Catalogue(unittest.TestCase):
    def test_sept_cartes_une_seule_source(self):
        ids = [c['id'] for c in PR.CATALOGUE]
        for carte in CARTES:
            self.assertEqual(ids.count(carte), 1)
            c = PR.PAR_ID[carte]
            self.assertEqual(c['famille'], 'contentieux')
            self.assertEqual(PR.resoudre(PR.modele_a_ouvrir(c)), carte)
            self.assertGreater(PR.duree(c), 0)
        for ident, (carte, _) in C.VARIANTES.items():
            self.assertEqual(PR.carte_de_trame(ident), C.CATALOGUE[carte])

    def test_bouton_neutre_du_droit(self):
        html = PR.carte_html('/p', PR.PAR_ID['divorce'], 'avocat', personnalisees={'p134_divorce_de'})
        self.assertIn('data-modele="p134_divorce"', html)
        self.assertIn('Modèle du cabinet', html)
        self.assertIn('data-modele="contrat_prestation"', PR.carte_html('/p', PR.PAR_ID['prestation'], 'avocat'))

    def test_recherche(self):
        self.assertIn('protection_majeurs', PR.rechercher('tutelle'))
        self.assertEqual(PR.rechercher('saisie immobilière'), ['execution_immobiliere'])


class Crochets(unittest.TestCase):
    def test_oublis_signales_citations_admises(self):
        paras = [('Le contrat [À COMPLÉTER : date] et [NOM DU TÉMOIN], [zu ergänzen], [TÄYDENNETTÄVÄ: nimi].', 'texte'),
                 ('« Il a dit [sic] que […] [le vendeur] partait [2]. »', 'texte')]
        self.assertEqual(C.crochets(paras), ['[À COMPLÉTER : date]', '[NOM DU TÉMOIN]', '[zu ergänzen]', '[TÄYDENNETTÄVÄ: nimi]'])

    def test_seulement_pour_les_documents_propres(self):
        apercu = {'paras': [('[À COMPLÉTER]', 'texte')]}
        self.assertIsNone(C.controle_crochets({}, apercu))
        self.assertTrue(C.controle_crochets({'document': 'propre'}, apercu)['bloquant'])


class Service(q108.Base):
    def droit(self, code):
        J.ensure_schema(self.desk)
        n = self.compteur()
        etat = J.etat_dossier(self.desk, MID)
        J.enregistrer_droit_dossier(self.desk, AVOCAT[0], AVOCAT[1], MID, {'droit': code, 'version': etat['version'], 'cle': 'cle-droit-%06d' % n})

    def ouvrir_carte(self, carte):
        return self.route('creer', {'modele': PR.modele_a_ouvrir(PR.PAR_ID[carte]), 'dossier': MID, 'reprendre': True})

    def remplir(self, qid, **autres):
        v = self.vue(qid)
        rep = {}
        for c in v['champs']:
            val = True if c['type'] == 'booleen' else '2026-12-01' if c['type'] == 'date' else 'Réponse fictive ' + c['id']
            rep[c['id']] = autres.get(c['id'], val)
        for _ in range(2):   # la question ouverte par un « oui » se répond au second passage
            v = self.vue(qid)
            st, out, _h = self.route('repondre', {'id': qid, 'revision': v['revision'], 'reponses': rep})
            self.assertEqual(st, '200 OK', out)
        return self.vue(qid)

    def test_la_carte_prend_la_trame_du_droit_du_dossier(self):
        for code, attendu in (('DE', 'p134_divorce_de'), ('CA-QC', 'p134_divorce_ca_qc'), ('UK-EAW', 'p134_divorce_uk_eaw'), ('FI', 'p134_divorce_fi'), ('', 'p134_divorce_fr')):
            with self.subTest(code=code):
                self.droit(code)
                st, out, _ = self.ouvrir_carte('divorce')
                self.assertEqual(st, '200 OK', out)
                self.assertEqual(self.vue(out['id'])['modele'], attendu)

    def test_refus_explique_sans_document(self):
        avant = self.desk.db.execute('SELECT COUNT(*) FROM questionnaires56108').fetchone()[0]
        for code, carte, mot in (('CA-FED', 'succession', 'province'), ('US', 'penal', 'Procès'), ('US', 'divorce', 'contenu vérifié')):
            self.droit(code)
            st, out, _ = self.ouvrir_carte(carte)
            self.assertEqual((st, out['error']), ('400 Bad Request', 'carte_sans_contenu'))
            self.assertIn(mot, out['message'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM questionnaires56108').fetchone()[0], avant)

    def test_variante_choisie_expres_gardee_et_reprise(self):
        st, out, _ = self.route('creer', {'modele': 'p134_penal_es', 'dossier': MID})
        self.assertEqual(self.vue(out['id'])['modele'], 'p134_penal_es')
        a = self.ouvrir_carte('penal')[1]
        b = self.ouvrir_carte('penal')[1]
        self.assertEqual(a['id'], b['id'])

    def test_document_final_propre(self):
        self.droit('FI')
        qid = self.ouvrir_carte('divorce')[1]['id']
        v = self.remplir(qid)
        self.assertTrue(v['apercu']['pret_signature'], v['controles'])
        self.assertEqual([x for x in v['controles'] if x['bloquant']], [])
        st, out, _ = self.route('telecharger', {'id': qid, 'revision': v['revision']})
        self.assertEqual(st, '200 OK', out)
        ligne = self.desk.db.execute('SELECT nom, donnees FROM bibliotheque5639_fichiers WHERE jeton=?', (out['url'].rsplit('=', 1)[1],)).fetchone()
        texte = docx_text(ligne['donnees'])
        self.assertNotIn('brouillon', ligne['nom'])
        for absent in ('AxiorHub', 'BROUILLON', 'tarkistettava', '[', 'Article '):
            self.assertNotIn(absent, texte)
        for present in ('Avioliittolain (234/1929) 25 §', 'Lapset', 'Vaatimukset', '01.12.2026'):
            self.assertIn(present, texte)

    def test_crochets_signales_et_document_non_pret(self):
        qid = self.ouvrir_carte('penal')[1]['id']
        v = self.remplir(qid, preuves='Témoignage du [À COMPLÉTER : date].')
        point = [x for x in v['controles'] if x['code'] == 'crochets']
        self.assertEqual(len(point), 1)
        self.assertIn('[À COMPLÉTER : date]', point[0]['message'])
        q = Q.autorise(self.desk, qid, *AVOCAT)
        self.assertFalse(PR.sequence(self.desk, q, *AVOCAT)['pret_signature'])
        with q108.patch('agent.membres5650.current_author', return_value=AVOCAT[0]), q108.patch('agent.membres5650.viewer_role', return_value=AVOCAT[1]):
            page = Q.page_html(self.desk, '/p', {'questionnaire': qid})
        self.assertNotIn('Toutes les données bloquantes sont confirmées', page)
        st, out, _ = self.route('telecharger', {'id': qid, 'revision': v['revision']})
        nom = self.desk.db.execute('SELECT nom FROM bibliotheque5639_fichiers WHERE jeton=?', (out['url'].rsplit('=', 1)[1],)).fetchone()['nom']
        self.assertIn('brouillon', nom)

    def test_rubrique_enfants_absente_si_non(self):
        qid = self.ouvrir_carte('divorce')[1]['id']
        v = self.vue(qid)
        st, out, _ = self.route('repondre', {'id': qid, 'revision': v['revision'], 'reponses': {'enfants_communs': False}})
        self.assertEqual(st, '200 OK', out)
        self.assertNotIn('Enfants', [s['titre'] for s in self.vue(qid)['apercu']['sections']])

    def test_panneau_a_l_ecran(self):
        with q108.patch('agent.membres5650.current_author', return_value=AVOCAT[0]), q108.patch('agent.membres5650.viewer_role', return_value=AVOCAT[1]):
            self.droit('CH')
            qid = self.ouvrir_carte('execution_mobiliere')[1]['id']
            for html in (Q.page_html(self.desk, '/p', {'questionnaire': qid}), PR.page_questions_html(self.desk, '/p', *AVOCAT, {'questionnaire': qid})):
                self.assertIn('Pièces à réunir', html)
                self.assertIn('LP, art. 74', html)
                self.assertIn('Limites', html)
        self.assertEqual(C.panneau_html(self.desk, 'contrat_prestation'), '')


class Packs(unittest.TestCase):
    def test_huit_packs_avec_les_sept_trames_de_preparation(self):
        for code in ('BE', 'CA-FED', 'CA-ON', 'CH', 'DE', 'ES', 'FI', 'GB-EAW'):
            dossier = P.Path(P.__file__).parent / 'data' / 'packs' / code / 'trames'
            noms = {p.name for p in dossier.glob('preparer-*.txt')}
            self.assertEqual(len(noms), 7, code)
            for p in dossier.glob('preparer-*.txt'):
                self.assertNotRegex(p.read_text(encoding='utf-8'), r'(?i)\bintelligence artificielle\b')

    def test_devise_et_date(self):
        self.assertEqual(Q._devise('CH'), 'CHF')
        self.assertEqual(Q.affichage({'type': 'date'}, '2026-12-01', 'fi'), '01.12.2026')


if __name__ == '__main__':
    unittest.main()

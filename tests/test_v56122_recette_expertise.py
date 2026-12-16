"""5.6.122 (lot CJ4) : recette de référence du cabinet « assignation en référé-expertise » (cahier 5.6.122, § 38).

« Rédige une assignation en référé-expertise devant le président du tribunal judiciaire. » Résultat attendu, vérifié ici :
- contexte : dossier de droit français, tribunal judiciaire ; mesure avant tout procès distinguée d'une mesure en cours d'instance ;
- ressources : ax-fr-expertise, pack:FR:expertise et fiche FR/expertise, rien d'autre (aucune compétence CGV, fiscalité espagnole,
  registre étranger ou finance) ; une demande écrite « en anglais » ne change pas le droit ;
- recherche : versions des articles 145, 56, 238 et 472 du CPC à la date utile ; OpenLegi seulement s'il est déclaré qualifié (simulation),
  sinon vérification manuelle ;
- sorties : projet interne, mission technique, bordereau et liste UNIQUE des points à vérifier ; aucune signification, réservation ni
  transmission (aucun brouillon, aucun travail en file) ; analyse d'une assignation reçue : trame « received ».

Faux modèle local en flux (``test_v56121_redaction``) ; résolution de nom bloquée hors de localhost. Données fictives (DURAND, MARTIN,
DOS-001, example.test).
"""
from datetime import date
import socket
import unittest
from unittest.mock import patch

from agent import branchement56122 as B, textes_dates56122 as T
import test_v56121_redaction as TR
import test_v56122_routage_branche as RB

ADMIN = ('cabinet', 'administrateur')
DEMANDE = 'Rédige une assignation en référé-expertise devant le président du tribunal judiciaire'
HORS_SUJET = ('CGV', 'B2C', 'consommateur', 'fiscal', 'IRPF', 'registre étranger', 'Handelsregister', 'Companies House', 'finance', 'bancaire')
QUALIFIE = {'openlegi': {'qualified': True, 'enabled': True, 'read_only': True, 'zones': ['FR'], 'caps': ['law', 'history', 'case']}}


def _reglages_qualifies(desk):
    return {'paused': False, 'strict': False, 'connected': True, 'model_policy': 'local', 'tools': QUALIFIE}


class Textes(unittest.TestCase):
    """Versions à la date utile (relevées sur Légifrance le 2026-12-14)."""

    def test_bascules_145_56_472(self):
        self.assertEqual(T.version('145', '2025-08-31')['legiarti'], 'LEGIARTI000006410268')
        self.assertEqual(T.version('145', '2025-09-01')['legiarti'], 'LEGIARTI000051869339')
        self.assertEqual(T.version('56', '2026-09-30')['legiarti'], 'LEGIARTI000042597344')
        self.assertEqual(T.version('56', '2026-10-01')['legiarti'], 'LEGIARTI000054560943')
        self.assertEqual(T.version('472', '2026-10-01')['legiarti'], 'LEGIARTI000054560950')
        self.assertEqual(T.version('238', '1990-01-01'), T.version('238', '2030-01-01'))
        self.assertIsNone(T.version('145', 'pas une date'))
        self.assertTrue(all(v['url'].startswith('https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI') for v in T.a_date('2026-12-14')))
        self.assertEqual([v['article'] for v in T.a_date(date(2026, 12, 14))], ['145', '56', '238', '472'])

    def test_versions_contigues_sans_trou(self):
        for art in T.ARTICLES:
            lignes = [x for x in T.TEXTES if x[0] == art]
            for avant, apres in zip(lignes, lignes[1:]):
                self.assertEqual(avant[2], apres[1], art)
            self.assertEqual(lignes[-1][2], '', art)

    def test_date_ecrite_dans_la_demande(self):
        self.assertEqual(T.date_de_la_demande(DEMANDE + ', délivrance prévue le 2026-12-20'), date(2026, 12, 20))
        self.assertEqual(T.date_de_la_demande('instance introduite le 2025-06-01'), date(2025, 6, 1))
        self.assertIsNone(T.date_de_la_demande(DEMANDE))

    def test_liste_selon_la_date(self):
        recente = T.controles(date(2026, 12, 14))
        self.assertTrue(any('choix motivé entre la juridiction du fond et celle du lieu d’exécution' in p for p in recente))
        self.assertTrue(any('immeuble' in p and 'seule compétente' in p for p in recente))
        self.assertTrue(any('troisième alinéa de l’article 472' in p for p in recente))
        self.assertTrue(any('vérifier manuellement sur Légifrance' in p for p in recente))
        ancienne = T.controles(date(2025, 6, 1), date_explicite=True)
        self.assertTrue(any('version antérieure de l’article 145' in p for p in ancienne))
        self.assertTrue(any('version antérieure au 1er octobre 2026' in p for p in ancienne))
        self.assertFalse(any('aujourd’hui par défaut' in p for p in ancienne))
        proche = T.controles(date(2026, 9, 20))
        self.assertTrue(any('bascule de version le 2026-10-01' in p for p in proche))
        self.assertTrue(any('Date prévue de délivrance' in p and 'à fixer' in p for p in T.controles(None)))
        self.assertTrue(any('contrôlées par openlegi' in p for p in T.controles(date(2026, 12, 14), 'openlegi')))

    def test_liste_unique_sans_doublon(self):
        self.assertEqual(T.liste_unique(['A b', 'c'], ['a  B', 'd', 'c']), ['A b', 'c', 'd'])


class Plan(RB.Base):
    """Plan du routage commun (côté serveur), avant tout appel au modèle."""

    def test_contexte_et_ressources(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE)
        self.assertTrue(B.retenu(r), r)
        self.assertEqual((r['code'], r['tache'], r['competence_id'], r['trame_id']), ('FR', 'expertise', 'ax-fr-expertise', 'pack:FR:expertise'))
        self.assertTrue(r['connaissances'].strip())
        methode = B.methode(r)
        self.assertEqual(methode.count('COMPÉTENCE « '), 1)
        for mot in HORS_SUJET:
            self.assertNotIn(mot.lower(), methode.lower(), mot)
        for legiarti in ('LEGIARTI000051869339', 'LEGIARTI000054560943', 'LEGIARTI000006410368', 'LEGIARTI000054560950'):
            self.assertIn(legiarti, methode)
        self.assertIn('Aucune signification, aucune réservation d’audience, aucune transmission', methode)
        self.assertEqual(r['verification'], 'manuelle')
        self.assertEqual(r['providers'], [])

    def test_anglais_ne_change_pas_le_droit(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE + ', en anglais. Ne pas utiliser les CGV ni la fiscalité espagnole.')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual((r['code'], r['competence_id'], r['trame_id']), ('FR', 'ax-fr-expertise', 'pack:FR:expertise'))

    def test_liste_unique_des_points(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE + ', délivrance prévue le 2026-12-20')
        self.assertEqual(r['date_utile'], '2026-12-20')
        points = r['points']
        self.assertEqual(len(points), len({' '.join(p.lower().split()) for p in points}), 'doublon dans la liste des points')
        for attendu in ('Litige plausible et motif légitime', 'Parties à appeler, assureurs', 'sans aucune appréciation juridique (article 238)',
                        'Consignation', 'Bordereau des pièces', 'Signification par commissaire de justice et placement',
                        'troisième alinéa de l’article 472', 'version et sources à vérifier'):
            self.assertTrue(any(attendu in p for p in points), attendu)
        self.assertFalse(any('aujourd’hui par défaut' in p for p in points))
        self.assertEqual(B.resume(r)['points'], points)
        self.assertNotIn('competence', B.resume(r))

    def test_date_par_defaut_aujourdhui(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE)
        self.assertEqual(date.fromisoformat(r['date_utile']).year >= 2026, True)
        self.assertTrue(any('aujourd’hui par défaut' in p for p in r['points']))

    def test_openlegi_seulement_si_qualifie(self):
        with patch.object(B, 'reglages', _reglages_qualifies):
            r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE)
        self.assertTrue(B.retenu(r), r)
        self.assertEqual(r['providers'], ['openlegi'])
        self.assertEqual(r['verification'], 'openlegi')
        self.assertIn('par openlegi (source qualifiée)', B.methode(r))
        nq = {'openlegi': dict(QUALIFIE['openlegi'], qualified=False)}
        with patch.object(B, 'reglages', lambda d: dict(_reglages_qualifies(d), tools=nq)):
            r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE)
        self.assertEqual((r['providers'], r['verification']), ([], 'manuelle'))
        self.assertTrue(any('vérifier manuellement sur Légifrance' in p for p in r['points']))

    def test_mesure_en_cours_d_instance_ou_autre_juridiction(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE + ' ; le fond est déjà engagé')
        self.assertFalse(B.retenu(r))
        self.assertIn('voie procédurale', r['raison'])
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'Rédige une assignation en référé expertise devant le tribunal de commerce')
        self.assertFalse(B.retenu(r))
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'Rédige une assignation en référé expertise')
        self.assertFalse(B.retenu(r))
        self.assertIn('tribunal judiciaire', r['raison'])

    def test_dossier_d_un_autre_droit(self):
        RB.droit_du_dossier(self.d, 'ES')
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', DEMANDE)
        self.assertFalse(B.retenu(r))
        self.assertNotIn('date_utile', r)

    def test_assignation_recue_trame_received(self):
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'Analyse l’assignation reçue en référé expertise devant le tribunal judiciaire')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual((r['tache'], r['trame_id']), ('received', 'pack:FR:received'))
        self.assertIn('TEXTES À LA DATE UTILE', B.methode(r))


class Redaction(TR.Base):
    """De bout en bout dans la rédaction directe : une seule méthode transmise, textes datés, rien d'enregistré ni d'envoyé."""

    def test_recette_de_bout_en_bout(self):
        v = self.demarrer(consigne=DEMANDE + ', délivrance prévue le 2026-12-20')
        self.assertEqual(v['routage']['statut'], 'projet_a_relire')
        self.assertEqual((v['routage']['competence_id'], v['routage']['trame_id'], v['routage']['date_utile']),
                         ('ax-fr-expertise', 'pack:FR:expertise', '2026-12-20'))
        s, fin = self.finir(v['id'])
        self.assertEqual(fin['etat'], 'termine')
        systeme = '\n'.join(str(m.get('content')) for m in self.faux.requetes[-1]['messages'] if m['role'] == 'system')
        self.assertEqual(systeme.count('COMPÉTENCE EXTERNE APPROUVÉE PAR LE CABINET'), 1)
        self.assertIn('COMPÉTENCE « ax-fr-expertise »', systeme)
        self.assertIn('Trame retenue « pack:FR:expertise »', systeme)
        self.assertIn('LEGIARTI000054560943', systeme)          # article 56 dans sa version au 2026-12-20
        self.assertNotIn('LEGIARTI000042597344', systeme)       # jamais l'ancienne version pour cette date
        self.assertIn('NON SIGNIFIABLE EN L’ÉTAT', systeme)
        self.assertIn('## Bordereau annexé', systeme)              # trame entière : rien n'est coupé faute de place
        self.assertNotIn('non chargées, faute de place', systeme)
        self.assertIn('TEXTES À LA DATE UTILE (2026-12-20', systeme)
        self.assertIn('PROJET INTERNE À RELIRE, et non un courriel', systeme)   # jamais le cadre « réponse à un courriel »
        self.assertNotIn('réponse à un courriel', systeme)
        self.assertIn('Nature de l’acte : Acte de procédure', systeme)
        self.rien_enregistre_ni_envoye()

    def test_mise_en_demeure_reste_une_correspondance(self):
        v = self.demarrer(consigne='Prépare une mise en demeure, ton ferme')
        self.finir(v['id'])
        systeme = '\n'.join(str(m.get('content')) for m in self.faux.requetes[-1]['messages'] if m['role'] == 'system')
        self.assertIn('réponse à un courriel', systeme)
        self.assertNotIn('PROJET INTERNE À RELIRE', systeme)


if __name__ == '__main__':
    unittest.main()

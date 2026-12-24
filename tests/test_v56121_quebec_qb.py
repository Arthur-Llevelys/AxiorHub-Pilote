"""5.6.121 (lot QB) : les nouveautés « Relire ce contrat », « Faire le point », trames par défaut et modèles de mission suivent le droit
applicable (droit du dossier, sinon du cabinet : ``juridiction56120``).

- QB1 : dossier québécois → playbook québécois (C.c.Q., Loi 25, Charte de la langue française, C.p.c., LPRPDE, Loi sur le droit d'auteur),
  « à faire relire par un avocat québécois », droit transmis à la relecture ; dossier français → playbook français inchangé ; autre droit
  (cadrage seulement) → playbook neutre, sans référence de droit ;
- QB2 : « Faire le point » d'un dossier québécois reprend les échéances du registre québécois (``delais_qc56120``) avec leur source (article
  du C.p.c.) et renvoie à l'onglet Juridiction ; aucune échéance du moteur français ;
- QB3 : trames par défaut québécoises (Letter, NEQ, TPS et TVQ, acte de procédure à la québécoise), trame du cabinet choisie selon son droit ;
- QB4 : un modèle de mission « FR » n'est ni proposé ni déclenché ni lancé sur un dossier québécois.

Même banc que ``test_v56121_prise_en_charge`` (faux modèle local, stockage local, résolution de nom limitée au bouclage) : aucun réseau.
Données fictives (DURAND, MARTIN, KERVILAC, DOS-001) ; dates relatives au jour du cabinet.
"""
import io
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
import uuid
import zipfile

import dates_relatives
from faux_pec56121 import CLAUSES, docx_paragraphes
from test_v56121_prise_en_charge import ADMIN, Base, CONTRAT, lire
from agent import juridiction56120 as J, modeles_mission56120 as MM, prise_en_charge56121 as PC, trames56117 as T, trames_defaut56121 as TD
from agent.common import Stop

PROFIL = {'droits': ['CA-QC'], 'territoire': 'QC', 'juridiction': 'Cour supérieure', 'district': 'Montréal', 'matiere': 'Civil',
          'type_procedure': 'Demande introductive d’instance', 'langue_actes': 'fr', 'langue_client': 'fr', 'date_introduction': '2026-01-15'}
DATA = Path(TD.__file__).resolve().parent / 'data'
INTERDITS_FR = ('droit français', 'RGPD', 'réputé non écrit', 'soumis au droit', 'SIREN', 'tribunal des activités économiques', 'Par ces motifs')


def _schemas_neufs(desk):
    """Bases successives des essais : un identifiant de connexion peut être réemployé ; les schémas sont reposés pour CE bureau."""
    from agent import delais_qc56120 as Q, profil56120 as P
    for mod in (J, P, Q):
        cle = mod._cle_schema(desk) if hasattr(mod, '_cle_schema') else id(desk.db)
        mod._PRETS.discard(cle)


def quebecois(desk, mid='DOS-001', profil=None):
    _schemas_neufs(desk)
    J.ensure_schema(desk)
    etat = J.etat_dossier(desk, mid)
    J.enregistrer_droit_dossier(desk, 'cabinet', 'administrateur', mid, {'droit': 'CA-QC', 'version': etat['version'], 'cle': uuid.uuid4().hex})
    if profil is not None:
        from agent import profil56120 as P
        P.ensure_schema(desk)
        P.enregistrer_profil_dossier(desk, 'cabinet', 'administrateur', mid, {'version': P.profil_dossier(desk, mid)['version'], 'cle': uuid.uuid4().hex,
                                                                              **profil})


def texte_regles(pb):
    return ' '.join(' '.join(str(r.get(k) or '') for k in ('titre', 'position', 'acceptable', 'repli', 'motif', 'seuil')) + ' ' + ' '.join(r.get('sources') or [])
                    for r in pb['regles'])


# ================================================================================================ QB1 — playbook
class PlaybookSelonLeDroit(Base):
    def test_playbook_quebecois_complet_et_sans_droit_francais(self):
        pb = TD.playbook_defaut('CA-QC')
        self.assertEqual(pb['juridiction'], 'CA-QC')
        self.assertIn('à faire relire par un avocat québécois', pb['mention'])
        self.assertEqual(pb['a_faire_relire'], 'à faire relire par un avocat québécois')
        texte = texte_regles(pb) + ' ' + pb['titre'] + ' ' + pb['mention']
        for mot in INTERDITS_FR:
            self.assertNotIn(mot, texte)
        for attendu in ('Code civil du Québec, art. 1474', 'Code civil du Québec, art. 1435', 'Code civil du Québec, art. 1437', 'art. 2125',
                        'P-39.1), art. 18.3', 'Charte de la langue française (RLRQ, c. C-11), art. 55', 'C-25.01), art. 41',
                        'L.C. 2000, ch. 5', 'L.R.C. 1985, ch. C-42), art. 13(4)'):
            self.assertIn(attendu, texte)
        cles = {r['cle'] for r in pb['regles']}
        self.assertTrue({'lois_applicables', 'adhesion_clauses', 'responsabilite_plafond', 'resiliation', 'confidentialite_renseignements',
                         'langue_contrat', 'election_for'} <= cles, cles)
        # chaque article cité dans une règle figure dans la liste des références vérifiées
        verifiees = ' '.join(pb['verification']['references'])
        self.assertEqual(pb['verification']['le'], '2026-12-12')
        for r in pb['regles']:
            for s in r.get('sources') or []:
                for num in re.findall(r'art\. ([0-9.]+)', s):
                    self.assertIn(num.rstrip('.'), verifiees, (r['cle'], s))
            self.assertTrue(r['position'] and r['clause_type'])
            for champ in ('mots',):
                re.compile(r[champ])

    def test_playbook_neutre_sans_reference_de_droit(self):
        pb = TD.playbook_defaut('DE')
        texte = texte_regles(pb) + ' ' + pb['titre'] + ' ' + pb['mention']
        for mot in INTERDITS_FR + ('Québec', 'C.c.Q', 'Code civil', 'Loi 25', 'art.'):
            self.assertNotIn(mot, texte)
        self.assertIn('à faire relire par un avocat du droit applicable', pb['mention'])

    def test_playbook_pour_suit_le_droit_du_dossier_puis_du_cabinet(self):
        self.assertEqual(TD.playbook_pour(self.desk, 'DOS-001')['droit'], 'FR')
        self.assertEqual(TD.playbook_pour(self.desk, 'DOS-001')['contexte'], 'droit français')
        quebecois(self.desk)
        pb = TD.playbook_pour(self.desk, 'DOS-001')
        self.assertEqual((pb['source'], pb['droit']), ('defaut', 'CA-QC'))
        self.assertIn('droit du Québec', pb['contexte'])
        self.assertEqual(TD.playbook_pour(self.desk)['droit'], 'FR')           # sans dossier : droit du cabinet (français)
        with patch('agent.juridiction56120.droit', return_value='US'):
            pb = TD.playbook_pour(self.desk, 'DOS-001')
            self.assertEqual(pb['droit'], 'US')
            self.assertIn('cadrage seulement', pb['contexte'])
            self.assertIn('neutre', pb['titre'])
        with patch('agent.juridiction56120.droit', return_value='DE'):         # 5.6.132 : droit ouvert, plus de « cadrage seulement »
            pb = TD.playbook_pour(self.desk, 'DOS-001')
            self.assertEqual(pb['droit'], 'DE')
            self.assertIn('Droit allemand', pb['contexte'])
            self.assertNotIn('cadrage seulement', pb['contexte'])
            self.assertIn('neutre', pb['titre'])

    def test_playbook_publie_du_cabinet_seulement_pour_son_droit(self):
        from agent import playbook5689 as P
        pb = P.creer(self.desk, {'domaine': 'contrats', 'juridiction': 'FR', 'cote': 'client', 'titre': 'Playbook KERVILAC',
                                 'regles': [{'cle': 'responsabilite_plafond', 'clause_type': 'responsabilite', 'position': 'Plafond au double du prix annuel.',
                                             'risque': 'eleve'}]}, 'cabinet', 'avocat')
        P.publier(self.desk, pb['id'] if isinstance(pb, dict) else pb, 'cabinet', 'avocat')
        self.assertEqual(TD.playbook_pour(self.desk, 'DOS-001')['source'], 'cabinet')
        quebecois(self.desk)
        self.assertEqual(TD.playbook_pour(self.desk, 'DOS-001')['source'], 'defaut')     # le playbook français ne sert jamais au Québec
        pq = P.creer(self.desk, {'domaine': 'contrats', 'juridiction': 'Québec', 'cote': 'client', 'titre': 'Playbook ZORVAL (Québec)',
                                 'regles': [{'cle': 'langue_contrat', 'clause_type': 'autre', 'position': 'Version française d’abord.', 'risque': 'eleve'}]},
                     'cabinet', 'avocat')
        P.publier(self.desk, pq['id'] if isinstance(pq, dict) else pq, 'cabinet', 'avocat')
        pb = TD.playbook_pour(self.desk, 'DOS-001')
        self.assertEqual((pb['source'], pb['titre']), ('cabinet', 'Playbook ZORVAL (Québec)'))


class RelireCeContratQuebec(Base):
    def setUp(self):
        super().setUp()
        (self.stockage / CONTRAT.lstrip('/')).write_bytes(docx_paragraphes(CLAUSES))

    def test_relecture_avec_le_playbook_quebecois_et_le_droit_transmis(self):
        quebecois(self.desk)
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        PC.executer(self.desk, v['id'])
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertIn(v['etat'], ('pret', 'a_completer'), v)
        r = v['resultat']
        self.assertEqual((r['playbook']['source'], r['playbook']['droit']), ('defaut', 'CA-QC'))
        self.assertIn('à faire relire par un avocat québécois', r['playbook']['mention'])
        # le droit est transmis à la relecture (consigne et données envoyées au modèle local)
        corps = ' '.join(json.dumps(q, ensure_ascii=False) for q in self.faux.requetes)
        self.assertIn('droit du Québec', corps)
        self.assertNotIn('Contexte : droit français', corps)
        tableau = TD.texte_docx((self.stockage / r['fichiers'][-1]['chemin'].lstrip('/')).read_bytes())
        joint = ' '.join(tableau)
        self.assertIn('Playbook par défaut pour le Québec', joint)
        self.assertIn('Langue du contrat', joint)
        for mot in ('soumis au droit français', 'RGPD', 'réputé non écrit'):
            self.assertNotIn(mot, joint)
        self.rien_envoye()

    def test_dossier_francais_inchange(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        PC.executer(self.desk, v['id'])
        r = PC.vue(self.desk, ADMIN, v['id'])['resultat']
        self.assertEqual(r['playbook']['droit'], 'FR')
        self.assertIn('à adapter', r['playbook']['mention'])
        corps = ' '.join(json.dumps(q, ensure_ascii=False) for q in self.faux.requetes)
        self.assertIn('Contexte : droit français', corps)


# ================================================================================================ QB2 — faire le point
class FaireLePointQuebec(Base):
    def _echeance_qc(self):
        from agent import delais_qc56120 as Q
        depart = dates_relatives.jour(-10).isoformat()
        return Q.enregistrer(self.desk, ADMIN, 'DOS-001', {'regle': 'qc_cpc_173_mise_en_etat', 'date_evenement': depart, 'cle': 'qb121-' + uuid.uuid4().hex[:12]})

    def _point(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        PC.executer(self.desk, v['id'])
        return PC.vue(self.desk, ADMIN, v['id'], prefix='/p')

    def _francaise(self):
        from agent import echeances450
        echeances450.ensure_schema(self.desk)
        passe, futur = dates_relatives.jour(-20).isoformat(), dates_relatives.jour(30).isoformat()
        self.desk.db.execute("INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,note,created,updated) "
                             "VALUES('e1','DOS-001','delai_fictif','acte',?,?,'a_confirmer','calcul','Délai de réponse (fictif)',?,?)",
                             (passe, futur, passe, passe))
        self.desk.db.commit()

    def test_echeance_quebecoise_avec_sa_source_et_renvoi_vers_l_onglet_juridiction(self):
        quebecois(self.desk, profil=PROFIL)
        self._francaise()                                   # une échéance du moteur français n'apparaît pas pour un dossier québécois
        e = self._echeance_qc()
        self.assertEqual(e['statut'], 'calculee', e)
        v = self._point()
        self.assertEqual(v['etat'], 'pret', v)
        r = v['resultat']
        self.assertEqual(r['droit'], 'CA-QC')
        self.assertEqual(len(r['echeances']), 1, r['echeances'])
        x = r['echeances'][0]
        self.assertEqual(x['date'], e['date_calculee'])
        self.assertEqual(x['etat'], 'à confirmer')
        self.assertIn('C.p.c., art. 173', x['libelle'])
        self.assertIn('Code de procédure civile, RLRQ c C-25.01, art. 173', x['source'])
        self.assertFalse(any('fictif' in y['libelle'] for y in r['echeances']))
        action = next(a for a in r['actions'] if 'échéance' in a['texte'])
        self.assertIn('Juridiction', action['texte'])
        self.assertEqual(action['ouvrir'], '/p/dossier?id=DOS-001&vue=juridiction#qb-delais')
        texte = ' '.join(TD.texte_docx((self.stockage / r['fichiers'][0]['chemin'].lstrip('/')).read_bytes()))
        self.assertIn('art. 173', texte)
        self.rien_envoye()

    def test_juridiction_federale_signalee(self):
        quebecois(self.desk, profil={**PROFIL, 'droits': ['CA-QC', 'CA-FED'], 'juridiction': 'Cour fédérale'})
        v = self._point()
        r = v['resultat']
        tout = ' '.join(r.get('a_verifier') or []) + ' '.join(r.get('remarques') or [])
        self.assertIn('droit fédéral canadien', tout)
        self.assertIn('Cour fédérale', tout)

    def test_dossier_francais_garde_le_moteur_francais(self):
        self._francaise()
        r = self._point()['resultat']
        self.assertEqual(r['droit'], 'FR')
        self.assertEqual([x['libelle'] for x in r['echeances']], ['Délai de réponse (fictif)'])
        action = next(a for a in r['actions'] if 'échéance' in a['texte'])
        self.assertIn('Contentieux › Délais', action['texte'])
        self.assertTrue(action['ouvrir'].startswith('/p/contentieux?dossier=DOS-001'))


# ================================================================================================ QB3 — trames
class TramesSelonLeDroit(Base):
    def test_trames_quebecoises_letter_neq_tps_tvq_a_faire_relire(self):
        for t in TD.TRAMES:
            nom, raw = TD.trame(t, 'CA-QC')
            self.assertEqual(raw, TD.trame(t, 'CA-QC')[1])                   # octets déterministes
            self.assertIn('Québec', nom)
            doc = lire(raw)
            self.assertIn('w:w="12240" w:h="15840"', doc)                     # format Letter
            self.assertIn('à faire relire par un avocat québécois', lire(raw, 'word/header1.xml') + doc)
            texte = ' '.join(TD.texte_docx(raw))
            for mot in ('SIREN', 'TVA', 'tribunal des activités économiques', 'Par ces motifs', 'Bordereau'):
                self.assertNotIn(mot, texte, (t, mot))
        texte = ' '.join(TD.texte_docx(TD.trame('conclusions', 'CA-QC')[1]))
        for attendu in ('CANADA', 'PROVINCE DE QUÉBEC', 'District judiciaire', 'Conclusions recherchées', 'Liste des pièces'):
            self.assertIn(attendu, texte)
        conv = TD.zones(TD.trame('convention_honoraires', 'CA-QC')[1])
        self.assertIn('client_neq', conv)
        self.assertIn('honoraires_taxes', conv)
        self.assertNotIn('client_siren', conv)
        self.assertIn('TPS et TVQ', ' '.join(TD.texte_docx(TD.trame('convention_honoraires', 'CA-QC')[1])))
        # zones du parcours conservées : le même remplissage sert au Québec
        self.assertEqual(set(TD.zones(TD.trame('conclusions')[1])), set(TD.zones(TD.trame('conclusions', 'CA-QC')[1])))
        # trames françaises inchangées : A4, zones SIREN et TVA
        fr = TD.trame('convention_honoraires')[1]
        self.assertIn('w:w="11906" w:h="16838"', lire(fr))
        self.assertIn('client_siren', TD.zones(fr))
        self.assertEqual(T.trame('lettre_mission'), T.trame('lettre_mission', 'FR'))

    def test_trames_neutres_pour_un_autre_droit(self):
        nom, raw = TD.trame('conclusions', 'DE')
        texte = ' '.join(TD.texte_docx(raw))
        for mot in ('Québec', 'CANADA', 'tribunal des activités économiques', 'Par ces motifs', 'SIREN', 'TVA', 'NEQ'):
            self.assertNotIn(mot, texte)
        self.assertIn('neutre', nom)
        self.assertIn('w:w="11906"', lire(raw))
        self.assertIn('w:w="12240"', lire(TD.trame('contrat', 'US')[1]))
        self.assertNotIn('client_siren', TD.zones(T.trame('convention_honoraires', 'DE')[1]))

    def test_trame_pour_selon_le_droit_et_trame_du_cabinet_de_son_droit(self):
        from agent import modele_docx56109 as M
        quebecois(self.desk)
        t = TD.trame_pour(self.desk, 'conclusions', 'DOS-001')
        self.assertEqual((t['source'], t['droit']), ('defaut', 'CA-QC'))
        self.assertIn('à faire relire par un avocat québécois', t['libelle'])
        self.assertIn('qc_demande_introductive', t['references'])
        self.assertEqual(TD.trame_pour(self.desk, 'conclusions')['droit'], 'FR')          # sans dossier : cabinet français
        # une trame du cabinet validée « FR » ne sert pas au dossier québécois ; une trame « CA-QC » validée, si
        nom, raw = TD.trame('contrat')
        m = M.importer(self.desk, 'cabinet', 'avocat', raw, 'Contrat du cabinet', 'contrat', 'FR', '', '', 'cle-qb121-import-fr')
        M.valider(self.desk, 'cabinet', 'avocat', {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], 'cle-qb121-valid-fr')
        self.assertEqual(TD.trame_pour(self.desk, 'contrat')['source'], 'cabinet')
        self.assertEqual(TD.trame_pour(self.desk, 'contrat', 'DOS-001')['source'], 'defaut')
        nom, raw = TD.trame('contrat', 'CA-QC')
        m = M.importer(self.desk, 'cabinet', 'avocat', raw, 'Contrat du cabinet (Québec)', 'contrat', 'CA-QC', '', '', 'cle-qb121-import-qc')
        M.valider(self.desk, 'cabinet', 'avocat', {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], 'cle-qb121-valid-qc')
        t = TD.trame_pour(self.desk, 'contrat', 'DOS-001')
        self.assertEqual((t['source'], t['nom']), ('cabinet', 'Contrat du cabinet (Québec)'))
        self.assertEqual(TD.trame_pour(self.desk, 'contrat')['nom'], 'Contrat du cabinet')

    def test_remplir_defaut_quebec_controle(self):
        raw, controle, nom = TD.remplir_defaut('conclusions', {'juridiction': 'District de Montréal — Cour du Québec', 'faits': '1. KERVILAC a livré.'}, 'CA-QC')
        self.assertTrue(controle.get('ok'))
        texte = ' '.join(TD.texte_docx(raw))
        self.assertIn('District de Montréal — Cour du Québec', texte)
        self.assertIn('Québec', nom)


# ================================================================================================ QB4 — modèles de mission
class ModelesDeMissionSelonLeDroit(Base):
    def test_modeles_francais_ni_proposes_ni_declenches_ni_lances_au_quebec(self):
        from agent import modeles_metier56120 as MT
        instruction = MT.INSTRUCTIONS_TYPES['droits_logiciel_creation']
        self.assertEqual(MM.detecter(instruction), 'droits_logiciel_creation')
        self.assertEqual(MM.detecter(instruction, 'FR'), 'droits_logiciel_creation')
        self.assertEqual(MM.detecter(instruction, 'CA-QC'), '')
        self.assertEqual(MM.detecter(instruction, 'DE'), '')
        self.assertTrue(MM.catalogue('FR'))
        self.assertEqual(MM.catalogue('CA-QC'), [])
        self.assertEqual(MM.catalogue('DE'), [])
        self.assertEqual(len(MM.catalogue()), len(MM.MODELES))                 # sans droit : registre entier (outils existants)
        quebecois(self.desk)
        # fiche du dossier et Produire : aucun modèle français proposé
        bloc = MM.bloc_dossier(self.desk, '/p', {'id': 'DOS-001'})
        self.assertNotIn('data-mm120-lancer="droits_logiciel_creation"', bloc)
        self.assertNotIn('data-mm120-lancer="prospect"', bloc)
        self.assertIn('Aucune mission guidée pour le droit de ce dossier', bloc)
        self.assertNotIn('data-mm120-lancer="', MM.section_produire('/p', 'DOS-001', self.desk))
        self.assertIn('data-mm120-lancer="prospect"', MM.section_produire('/p', '', self.desk))   # cabinet français, sans dossier
        # instruction libre : rien n'est déclenché (la demande suit son chemin habituel)
        self.assertIsNone(MM.depuis_assistant(self.desk, {'instruction': instruction, 'matter': 'DOS-001', 'request_key': 'qb121-assistant-0001'},
                                              'cabinet', 'administrateur'))
        # lancement direct refusé, message lisible, rien d'inscrit
        with self.assertRaises(Stop) as ctx:
            MM.lancer(self.desk, 'cabinet', 'administrateur', {'modele': 'droits_logiciel_creation', 'dossier': 'DOS-001', 'request_key': 'qb121-lancer-00001'})
        self.assertEqual(str(ctx.exception), 'modele_autre_droit')
        self.assertIn('autre droit', MM.message('modele_autre_droit'))
        MM.ensure_schema(self.desk)
        self.assertFalse(self.desk.db.execute("SELECT 1 FROM modeles_mission56120 WHERE dossier='DOS-001'").fetchone())

    def test_dossier_francais_garde_ses_modeles(self):
        bloc = MM.bloc_dossier(self.desk, '/p', {'id': 'DOS-001'})
        self.assertIn('data-mm120-lancer="prospect"', bloc)
        self.assertIn('data-mm120-lancer="droits_logiciel_creation"', bloc)

    def test_modele_quebecois_seulement_au_quebec(self):
        m = dict(MM.MODELES['conseil'])
        m['droit'] = 'QC'
        self.assertTrue(MM.compatible(m, 'CA-QC'))
        self.assertFalse(MM.compatible(m, 'FR'))
        self.assertFalse(MM.compatible(MM.MODELES['conseil'], 'CA-QC'))


class DonneesLivrees(unittest.TestCase):
    def test_fichiers_de_donnees_declares_et_lisibles(self):
        liste = json.loads((Path(TD.__file__).resolve().parent.parent / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        for nom in ('playbook_defaut_qc56121.json', 'playbook_defaut_neutre56121.json'):
            self.assertIn('agent/data/' + nom, liste)
            data = json.loads((DATA / nom).read_text(encoding='utf-8'))
            self.assertEqual(data['format'], 'axiorhub-playbook-defaut-1')
            self.assertTrue(all(r['cle'] and r['clause_type'] and r['position'] for r in data['regles']))
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(TD.trame('courrier', 'CA-QC')[1])).namelist()), 8)


if __name__ == '__main__':
    unittest.main()

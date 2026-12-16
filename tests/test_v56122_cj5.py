"""5.6.122 (lot CJ5, cahier joint § 39, tickets A1 à A7) : textes à date, registres étrangers, prix, revue sur les points acceptés,
règles du cabinet, accord d'envoi exact, qualification des moteurs.

Données fictives (DURAND, ZORVAL, KERVILAC, Atlas Démo, DOS-001, example.test ; numéros IDE, BCE et CIK calculés pour l'essai). Aucun
appel réseau : aucun registre ni aucune source n'est interrogé.
"""
import hashlib
import io
import json
import time
import unittest
import uuid
import zipfile

from agent import controles56122 as C, qualification56122 as Q, registres_etrangers56119 as RE
from agent.common import Stop


class Faux:
    def __init__(self, reglages=None):
        self.r = dict(reglages or {})

    def settings(self, cle, defaut=None):
        return self.r.get(cle, defaut)


def ligne_index(ident, debut, fin, texte, url='https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000000000001', version=''):
    r = {'code': 'FR', 'id': ident, 'from': debut, 'until': fin, 'text': texte, 'url': url, 'sha256': hashlib.sha256(texte.encode()).hexdigest(),
         'reviewed_by': 'avocate@example.test'}
    if version:
        r['version'] = version
    return r


# ======================================================================================== A1
class TextesADate(unittest.TestCase):
    def test_references_normalisees(self):
        for t in ('CPC 145', 'article 145 du code de procédure civile', 'art. 145 CPC', 'Art 145 du Code de procédure civile'):
            self.assertEqual(C.reference(t), 'CPC 145', t)
        self.assertEqual(C.reference('article L. 223-13 du code de commerce'), 'C. com. L. 223-13')
        with self.assertRaisesRegex(Stop, 'reference_absente'):
            C.versions_a_date(Faux(), '  ', '2025-08-31', '2025-09-01')
        with self.assertRaisesRegex(Stop, 'date_invalide'):
            C.versions_a_date(Faux(), 'CPC 145', '31/08/2025', '2025-09-01')

    def test_recette_article_145_aux_31_aout_et_1er_septembre_2025(self):
        r = C.versions_a_date(Faux(), 'article 145 du code de procédure civile', '2025-08-31', '2025-09-01')
        self.assertEqual(r['conclusion'], 'différentes')
        v1, v2 = [x['version'] for x in r['resolutions']]
        self.assertEqual((v1['identifiant'], v1['fin_exclue']), ('LEGIARTI000006410268', '2025-09-01'))
        self.assertEqual((v2['identifiant'], v2['debut'], v2['fin_exclue']), ('LEGIARTI000051869339', '2025-09-01', None))
        for v in (v1, v2):   # identifiant, source primaire, bornes, consultation, passage, empreinte
            self.assertTrue(v['source'].startswith('https://www.legifrance.gouv.fr/'))
            self.assertEqual(v['empreinte'], hashlib.sha256(v['passage'].encode()).hexdigest())
            self.assertTrue(v['consulte_le'] and v['lu_le'])
        ajoute = ' '.join(t for s, t in r['differences'] if s == '+')
        self.assertIn('compétence territoriale', ajoute)                       # différence territoriale attendue
        self.assertIn('Question transitoire', r['question_transitoire'])
        self.assertIn('rien n’est conclu', r['question_transitoire'])
        self.assertIn('Légifrance', r['controle'])
        html = C.html_versions(r)
        self.assertIn('data-conclusion="différentes"', html)
        self.assertIn('LEGIARTI000051869339', html)

    def test_meme_version_aux_deux_dates(self):
        r = C.versions_a_date(Faux(), 'CPC 238', '2020-01-01', '2026-12-01')
        self.assertEqual(r['conclusion'], 'identiques')
        self.assertEqual(r['differences'], [])

    def test_lacune_chevauchement_et_version_sans_borne_suspendent(self):
        texte_a, texte_b = 'Version A fictive.', 'Version B fictive.'
        lacune = Faux({'textes_valides56122': [ligne_index('C. civ. 9999', '2024-01-01', '2025-01-01', texte_a, version='A')]})
        r = C.versions_a_date(lacune, 'article 9999 du code civil', '2024-06-01', '2025-06-01')
        self.assertEqual(r['conclusion'], 'suspendue')
        self.assertEqual(r['resolutions'][1]['etat'], 'lacune')
        chevauche = Faux({'textes_valides56122': [ligne_index('C. civ. 9999', '2024-01-01', '2025-06-01', texte_a, version='A'),
                                                 ligne_index('C. civ. 9999', '2025-01-01', '2026-01-01', texte_b, version='B')]})
        r = C.versions_a_date(chevauche, 'C. civ. 9999', '2024-06-01', '2025-03-01')
        self.assertEqual((r['conclusion'], r['resolutions'][1]['etat']), ('suspendue', 'chevauchement'))
        sans_borne = Faux({'textes_valides56122': [ligne_index('C. civ. 9999', '2024-01-01', '2025-01-01', texte_a, version='A')]})
        C.RESOLVEURS_TEXTES.append(lambda desk, ref: [{'identifiant': 'actuelle', 'source': 'https://source.example.test/a', 'base': 'source.example.test',
                                                'debut': '', 'fin': None, 'consulte_le': '2026-12-14', 'passage': 'Texte actuel'}] if ref == 'C. civ. 9999' else [])
        self.addCleanup(C.RESOLVEURS_TEXTES.pop)
        r = C.versions_a_date(sans_borne, 'C. civ. 9999', '2025-06-01', '2026-06-01')
        self.assertEqual(r['conclusion'], 'suspendue')
        self.assertTrue(any('sans date de début' in m for m in r['motifs']))

    def test_deux_reprises_de_la_meme_base_font_une_preuve_et_ligne_alteree_ecartee(self):
        texte = 'Version fictive.'
        a = ligne_index('C. civ. 9998', '2024-01-01', '', texte, version='V1')
        b = dict(a, url='https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000000000002')
        altere = dict(ligne_index('C. civ. 9998', '2024-01-01', '', 'Autre version.', version='V9'), sha256='0' * 64)
        r = C.versions_a_date(Faux({'textes_valides56122': [a, b, altere]}), 'C. civ. 9998', '2024-06-01', '2025-06-01')
        self.assertEqual(r['conclusion'], 'identiques')
        self.assertEqual([x['preuves_independantes'] for x in r['resolutions']], [1, 1])

    def test_texte_inconnu_verification_manuelle(self):
        r = C.versions_a_date(Faux(), 'C. trav. L. 9999-1', '2024-01-01', '2025-01-01')
        self.assertEqual(r['conclusion'], 'suspendue')
        self.assertIn('vérification manuelle', r['motifs'][0])


# ======================================================================================== A3
def saisies(cible='165000', devise='EUR', **trous):
    base = {'valeur_entreprise': '1200000', 'dette_brute': '260000', 'tresorerie': '60000', 'bfr_constate': '145000', 'bfr_cible': cible}
    out = {}
    for k, v in base.items():
        out[k] = {'montant': v, 'devise': devise, 'date': '2026-06-30', 'clause': 'SPA v3 § 4', 'emplacement': 'Annexe 2, cellule B%d' % (len(out) + 4)}
        out[k].update(trous.get(k, {}))
    return out


class Prix(unittest.TestCase):
    def test_tableau_de_la_recette(self):
        r = C.controler_prix(saisies())
        self.assertEqual(r['statut'], 'Calcul indicatif')
        self.assertEqual([x[2] for x in r['lignes']], ['200 000 €', '-20 000 €', '980 000 €'])
        self.assertEqual(r['resultats']['expected'], '980000')
        self.assertEqual(r['questions'], [])

    def test_variante_b_ajout_de_tresorerie_deja_deduite(self):
        r = C.controler_prix(saisies(), ajout_tresorerie=True)
        self.assertEqual((r['resultats']['other'], r['resultats']['gap']), ('1040000', '60000'))
        self.assertIn('1 040 000 €', [x[2] for x in r['lignes']])
        self.assertTrue(r['questions'] and 'autre somme' in r['questions'][0])

    def test_dette_brute_et_ajout_explicite_ecart_nul(self):
        r = C.controler_prix(saisies(), mode='gross', ajout_tresorerie=True)
        self.assertEqual(r['resultats']['gap'], '0')
        self.assertEqual(r['questions'], [])

    def test_cible_absente_prix_a_completer(self):
        r = C.controler_prix(saisies(cible=''))
        self.assertEqual(r['statut'], 'Prix à compléter')
        self.assertEqual(r['lignes'], [])
        self.assertIn('BFR cible', r['manquants'])

    def test_provenance_devise_et_montant(self):
        r = C.controler_prix(saisies(dette_brute={'clause': '', 'emplacement': ''}))
        self.assertEqual(r['statut'], 'Calcul indicatif — provenance à compléter')
        self.assertIn('version de la clause', r['provenance_a_completer'][0])
        d = saisies()
        d['tresorerie']['devise'] = 'CHF'
        r = C.controler_prix(d)
        self.assertEqual(r['statut'], 'Devises différentes : conversion à décider')
        self.assertEqual(r['lignes'], [])
        with self.assertRaisesRegex(Stop, 'montant_invalide'):
            C.controler_prix(saisies(cible='cent mille'))

    def test_calcul_du_modele_metier_independant_du_capital(self):
        from agent.modeles_metier56120 import CALCULS
        v = {'valeur_entreprise': '1 200 000 €', 'dette_brute': '260000', 'tresorerie': '60000', 'bfr_constate': '145000', 'bfr_cible': '165000'}
        for k in list(v):
            v.update({'%s_devise' % k: 'EUR', '%s_date' % k: '2026-06-30', '%s_clause' % k: 'v3', '%s_emplacement' % k: 'p. 12'})
        res = CALCULS['prix_cession'](v)
        self.assertEqual(res['resultats']['expected'], '980000')
        self.assertEqual(res['lignes'][2][2], '980 000 €')
        res = CALCULS['prix_cession']({k: x for k, x in v.items() if k != 'bfr_cible'})
        self.assertIn('Prix à compléter', res['alertes'])
        self.assertIn('capital', CALCULS)

    def test_html_prix_echappe(self):
        html = C.html_prix(C.controler_prix(saisies(), ajout_tresorerie=True))
        self.assertIn('980 000 €', html)
        self.assertIn('autre somme', html)


# ======================================================================================== A2 (relevé manuel, sans réseau)
def ide(base8):
    reste = 11 - sum(int(c) * p for c, p in zip(base8, (5, 4, 3, 2, 7, 6, 5, 4))) % 11
    cle = 0 if reste == 11 else reste
    return None if cle == 10 else 'CHE-%s.%s.%s%d' % (base8[:3], base8[3:6], base8[6:], cle)


def bce(base8):
    return '%s.%s.%s%02d' % (base8[:4], base8[4:7], base8[7:], 97 - int(base8) % 97)


IDE = next(x for x in (ide('1012345%d' % i) for i in range(10)) if x)
BCE = bce('09876543')


class Registres(unittest.TestCase):
    def test_identifiants_et_cles(self):
        self.assertEqual(RE.identifiant('CH', IDE.replace('-', ' ').replace('.', '')), IDE)
        faux = IDE[:-1] + str((int(IDE[-1]) + 1) % 10)
        with self.assertRaisesRegex(Stop, 'identifiant_invalide'):
            RE.identifiant('CH', faux)
        self.assertEqual(RE.identifiant('BE', BCE.replace('.', '')), BCE)
        with self.assertRaisesRegex(Stop, 'identifiant_invalide'):
            RE.identifiant('BE', BCE[:-1] + ('0' if BCE[-1] != '0' else '1'))
        self.assertEqual(RE.identifiant('US', '1234567'), '0001234567')
        with self.assertRaisesRegex(Stop, 'identifiant_invalide'):
            RE.identifiant('US', '00000000000')
        with self.assertRaisesRegex(Stop, 'pays_non_couvert'):
            RE.identifiant('IT', '123')

    def test_releve_page_officielle_et_absence_jamais_un_zero(self):
        with self.assertRaisesRegex(Stop, 'source_non_officielle'):
            RE.releve('CH', IDE, {'nom': 'ZORVAL SA'}, 'https://annuaire.example.test/zorval', '2026-12-14')
        with self.assertRaisesRegex(Stop, 'source_non_officielle'):
            RE.releve('CH', IDE, {'nom': 'ZORVAL SA'}, 'http://www.zefix.ch/fr/search/entity/list', '2026-12-14')
        r = RE.releve('CH', IDE, {'nom': ' ZORVAL  SA ', 'canton': 'VD'}, 'https://www.zefix.ch/fr/search/entity/list', '2026-12-14')
        self.assertEqual((r['champs']['nom'], r['champs']['pouvoirs']), ('ZORVAL SA', ''))
        self.assertTrue(any('pas un défaut de pouvoir' in a for a in r['avertissements']))
        be = RE.releve('BE', BCE, {'nom': 'KERVILAC SRL', 'comptes': '2025'}, 'https://consult.cbso.nbb.be/consult-enterprise/x', '2026-12-14')
        self.assertTrue(any('rectificatif' in a for a in be['avertissements']))
        us = RE.releve('US', '1234567', {'nom': 'ZORVAL INC', 'periode': '2025'}, 'https://www.sec.gov/cgi-bin/browse-edgar?CIK=1234567', '2026-12-14')
        self.assertTrue(any('non rapprochables' in a for a in us['avertissements']))
        with self.assertRaisesRegex(Stop, 'releve_vide'):
            RE.releve('CH', IDE, {'canton': 'VD'}, 'https://www.zefix.ch/x', '2026-12-14')

    def test_homonymes_dans_deux_cantons_imposent_un_choix(self):
        x = RE.homonymes([{'nom': 'ZORVAL SA', 'canton': 'VD', 'numero': IDE}, {'nom': 'Zorval  SA', 'canton': 'GE', 'numero': 'autre'}])
        self.assertTrue(x['choix_requis'])
        self.assertFalse(RE.homonymes([{'nom': 'ZORVAL SA', 'canton': 'VD'}, {'nom': 'KERVILAC SA', 'canton': 'GE'}])['choix_requis'])

    def test_comparaison_champ_par_champ(self):
        r = RE.releve('CH', IDE, {'nom': 'ZORVAL SA', 'adresse': 'Rue fictive 1, Lausanne'}, 'https://www.zefix.ch/x', '2026-12-14')
        rows = {x['champ']: x for x in RE.comparer({'nom': 'Zorval SA', 'adresse': 'Ancienne adresse'}, r)}
        self.assertFalse(rows['nom']['different'])
        self.assertTrue(rows['adresse']['different'])
        self.assertFalse(rows['pouvoirs']['different'])


from test_v56117_a import AvecDossier  # noqa: E402  (base des dossiers et des parties ; faux stockage, aucun réseau)
from test_v5697_dossiers import ADMIN  # noqa: E402


class RegistresDossier(AvecDossier):
    def test_releve_compare_puis_report_des_seuls_champs_coches_avec_journal(self):
        from agent import fiche5698 as F
        d = self.dossier(titre='DURAND c/ ZORVAL', client='DURAND')
        pid = self.partie(d['id'], 'ZORVAL', 'adverse', type_personne='morale', adresse='Ancienne adresse, Lausanne, Suisse')['id']
        data = {'partie': pid, 'pays': 'CH', 'numero': IDE, 'url': 'https://www.zefix.ch/fr/search/entity/list', 'lu_le': '2026-12-14',
                'champs': {'nom': 'ZORVAL SA', 'adresse': 'Rue fictive 1, 1003 Lausanne', 'canton': 'VD'}}
        with self.assertRaisesRegex(Stop, 'homonyme_a_choisir'):
            C.releve_registre(self.desk, ADMIN, d['id'], dict(data, numero='', candidats=[{'nom': 'ZORVAL SA', 'canton': 'VD'}, {'nom': 'ZORVAL SA', 'canton': 'GE'}]))
        r = C.releve_registre(self.desk, ADMIN, d['id'], data)
        self.assertIn('Reporter les champs cochés', C.html_comparaison(r))
        avant = next(p for p in F.parties(self.desk, ADMIN, d['id'])['parties'] if p['id'] == pid)
        self.assertEqual(avant['adresse'], 'Ancienne adresse, Lausanne, Suisse')     # rien écrit au relevé
        cle = uuid.uuid4().hex
        out = C.appliquer_registre(self.desk, ADMIN, d['id'], dict(data, retenus=['adresse', 'canton'], version=r['partie']['version'], cle=cle))
        self.assertEqual(out['champs'], ['adresse'])                                   # le canton n'est pas un champ de la fiche
        apres = next(p for p in F.parties(self.desk, ADMIN, d['id'])['parties'] if p['id'] == pid)
        self.assertEqual((apres['nom'], apres['adresse']), ('ZORVAL', 'Rue fictive 1, 1003 Lausanne'))
        journal = C.decisions(self.desk, d['id'])
        self.assertEqual(len(journal), 1)
        self.assertEqual((journal[0]['auteur'], journal[0]['pays'], journal[0]['champs']), (ADMIN[0], 'CH', 'adresse'))
        copie = json.loads(self.desk.db.execute('SELECT releve_json FROM registres_decisions56122').fetchone()[0])
        self.assertEqual(copie['champs']['canton'], 'VD')
        self.assertEqual(C.appliquer_registre(self.desk, ADMIN, d['id'], dict(data, retenus=['adresse'], version=r['partie']['version'], cle=cle))['message'],
                         'Décision déjà enregistrée.')
        with self.assertRaisesRegex(Stop, 'aucun_champ_retenu'):
            C.appliquer_registre(self.desk, ADMIN, d['id'], dict(data, retenus=['pouvoirs'], version=apres.get('version'), cle=uuid.uuid4().hex))

    def test_panneau_dans_la_synthese(self):
        d = self.dossier(titre='DURAND c/ ZORVAL', client='DURAND')
        self.partie(d['id'], 'ZORVAL', 'adverse', type_personne='morale')
        html = C.panneau_html('/p', d['id'], [{'id': 'x1', 'nom': 'ZORVAL'}])
        for attendu in ('Vérifier à la date du contrat', 'Contrôler le prix', 'Registre étranger (relevé manuel)', 'v56122-controles.js', 'data-poste="bfr_cible"'):
            self.assertIn(attendu, html)


class Routes(unittest.TestCase):
    def test_routes_declarees(self):
        from agent import standalone_auth, web440
        self.assertTrue(C.allowed('assistant', 'POST', 'm56122/controles/D1/date'))
        self.assertFalse(C.allowed('assistant', 'GET', 'm56122/controles/D1/date'))
        self.assertFalse(C.allowed('lecteur', 'POST', 'm56122/controles/D1/date'))
        self.assertTrue(standalone_auth.allowed_api('avocat', 'POST', 'm56122/controles/D1/prix') if hasattr(standalone_auth, 'allowed_api') else True)
        self.assertIn('/static/v56122-controles.js', web440.STATIC)
        self.assertIn('/static/v56122-controles.css', web440.STATIC)


# ======================================================================================== A4 et A5 (revue de contrat)
import test_v5689_dossier as t89  # noqa: E402
from agent import consultation5689 as conseil, playbook5689 as pb  # noqa: E402

REGLE_EXPORT = [{'cle': 'export', 'clause_type': 'restitution', 'position': 'Export CSV inclus dans le prix', 'acceptable': 'Export CSV sous 15 jours',
                 'repli': 'Accepter 30 jours en dernier recours', 'motif': 'Réversibilité des données du client', 'risque': 'eleve', 'seuil': ''}]
ATLAS = ('Article 1 Objet', 'Atlas Démo fournit le service hébergé.', 'Article 7 Restitution',
         'À la fin du contrat, les données sont restituées au format PDF dans le délai prévu à l’annexe A.')


class RevueA4(t89.Base):
    def setUp(self):
        super().setUp()
        self.playbook = pb.creer(self.desk, {'domaine': 'prestation', 'juridiction': 'France', 'cote': 'Acquéreur ATLAS', 'regles': REGLE_EXPORT}, *t89.AVOCAT)
        pb.publier(self.desk, self.playbook['id'], *t89.AVOCAT)

    def mission(self, contrat=ATLAS, docx=None):
        if docx:
            raw = docx(t89.texte_docx(*contrat))
            path = '%s/contrat-atlas.docx' % t89.DOSSIER
            self.nc.files.pop(path, None)
            self.nc.add(path, raw)
            v = t89.A.importer_version(self.desk, t89.MID, path, raw)
        else:
            v = self.docx('contrat-atlas.docx', *contrat)
        clause = next(c for c in pb.dependances(pb.decouper(list(contrat)))[0] if c['titre'] == 'Article 7 Restitution')['id']
        reponse = {'propositions': [{'clause': clause, 'regle': 'export',
                                     'texte_propose': 'À la fin du contrat, les données sont restituées au format CSV prévu au bon de commande, inclus dans le prix.',
                                     'motif_externe': 'Le bon de commande prévoit un export CSV inclus.', 'note_interne': 'Repli possible, confidentiel.', 'risque': 'eleve'}]}
        m = conseil.creer(self.desk, {'matter_id': t89.MID, 'question': 'Relire le contrat Atlas Démo côté acquéreur', 'as_of': '2026-12-01', 'advised_side': 'Acquéreur ATLAS',
                                      'expected_output': 'contract_review', 'domaine': 'prestation', 'juridiction': 'France', 'cle': 'atlas-' + uuid.uuid4().hex[:8],
                                      'document_version': v['version_id'], 'source_refs': [{'version_id': v['version_id']}]}, *t89.AVOCAT)
        conseil.executer(self.desk, {'mission_id': m['mission_id']}, t89.FauxModele(propositions=reponse), self.nc)
        return m

    def test_message_acceptable_passe_et_repli_de_30_jours_bloque(self):
        revue = {'playbook_id': self.playbook['id']}
        ligne = {'regle_cle': 'export', 'note_interne': '', 'ancre': ATLAS[3], 'texte_propose': 'Export CSV inclus.'}
        acceptable = ('Pouvez-vous confirmer que l’export au format CSV prévu au bon de commande reste inclus dans le prix et nous communiquer '
                      'l’annexe A précisant le délai de restitution ?')
        pb.controle_sortie(self.desk, revue, [ligne], acceptable)
        with self.assertRaisesRegex(Stop, 'donnee_interne_dans_le_message'):
            pb.controle_sortie(self.desk, revue, [ligne], acceptable + ' Nous pourrions accepter un délai de 30 jours.')
        with self.assertRaisesRegex(Stop, 'donnee_interne_dans_le_message'):
            pb.controle_sortie(self.desk, revue, [ligne], 'Accepter 30 jours en dernier recours.')
        # une quantité déjà écrite au contrat n'est pas une divulgation
        pb.controle_sortie(self.desk, revue, [dict(ligne, ancre='Restitution sous 30 jours.')], 'Le contrat prévoit 30 jours.')

    def test_report_sur_les_points_acceptes_puis_changement_de_cote_invalide(self):
        m = self.mission()
        vue = conseil.vue(self.desk, m['mission_id'], *t89.AVOCAT)
        p = vue['revue']['propositions'][0]
        pb.decider_proposition(self.desk, p['id'], {'decision': 'accepter', 'revision': p['revision']}, *t89.AVOCAT)
        revue = pb._revue(self.desk, m['mission_id'])
        out = pb.reporter_decisions(self.desk, m['mission_id'], {'revision': revue['revision']}, *t89.AVOCAT, client=self.nc)
        self.assertEqual(len(out['documents']), 3)
        message = ' '.join(t89.verification5689.paragraphes(self.nc.files[t89.liv.charger(self.desk, out['documents'][2])['path']]))
        self.assertIn('CSV', message)
        self.assertNotIn('30 jours', message)
        self.assertNotIn('Repli', message)
        # le côté conseillé change : l'acceptation ne vaut plus
        self.desk.db.execute("UPDATE missions_conseil5689 SET advised_side='Fournisseur ATLAS' WHERE mission_id=?", (m['mission_id'],))
        self.desk.db.commit()
        revue = pb._revue(self.desk, m['mission_id'])
        out = pb.reporter_decisions(self.desk, m['mission_id'], {'revision': revue['revision']}, *t89.AVOCAT, client=self.nc)
        self.assertEqual(out['documents'], [])
        self.assertEqual(pb.propositions(self.desk, revue['id'])[0]['state'], 'perimee')

    def test_commentaires_du_word_controles(self):
        def avec_commentaire(texte):
            def faire(raw):
                src, out = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
                with zipfile.ZipFile(out, 'w') as z:
                    for i in src.infolist():
                        z.writestr(i, src.read(i.filename))
                    z.writestr('word/comments.xml', '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:comment w:id="0"><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:comment></w:comments>' % texte)
                return out.getvalue()
            return faire
        brut = avec_commentaire('Accepter 30 jours en dernier recours')(t89.texte_docx(*ATLAS))
        texte, n, _ = pb.annexes_docx(brut)
        self.assertEqual(n, 1)
        self.assertTrue(pb.fuite_sortie(texte, ['Accepter 30 jours en dernier recours'], ' '.join(ATLAS)))
        m = self.mission(docx=avec_commentaire('À relire avec le client'))
        vue = conseil.vue(self.desk, m['mission_id'], *t89.AVOCAT)
        self.assertTrue(any('commentaire' in x for x in vue['limites']))

    def test_A5_aucune_regle_apprise_d_un_message_externe(self):
        with self.assertRaisesRegex(Stop, 'regle_depuis_message_externe'):
            pb.proposer_regle(self.desk, self.playbook['id'], {'clause_type': 'restitution', 'texte': 'Accepter 30 jours', 'origine': 'courriel_recu', 'matter': t89.MID}, *t89.AVOCAT)
        with self.assertRaisesRegex(Stop, 'regle_depuis_message_externe'):
            pb.proposer_regle(self.desk, self.playbook['id'], {'clause_type': 'restitution', 'texte': 'Accepter 30 jours', 'message_externe': True}, *t89.AVOCAT)
        self.assertTrue(pb.proposer_regle(self.desk, self.playbook['id'], {'clause_type': 'restitution', 'texte': 'Exiger le CSV', 'origine': 'correction'}, *t89.AVOCAT))


# ======================================================================================== A6 (accord d'envoi exact)
import test_v490 as t490  # noqa: E402
from agent import send490  # noqa: E402


class AccordEnvoi(t490.SendBase):
    def test_apercu_lie_a_la_personne_et_consomme_une_fois(self):
        self.enable()
        p = send490.prepare(self.desk, self.uid, '7', 'avocate@example.test')
        with self.assertRaisesRegex(Stop, 'apercu_d_une_autre_personne'):
            send490.confirm(self.desk, p['token'], now=time.time() + 2, acteur='assistant@example.test')
        p = send490.prepare(self.desk, self.uid, '7', 'avocate@example.test')
        send490.confirm(self.desk, p['token'], now=time.time() + 2, acteur='avocate@example.test')
        with self.assertRaisesRegex(Stop, 'apercu_envoi_absent'):
            send490.confirm(self.desk, p['token'], now=time.time() + 3, acteur='avocate@example.test')


# ======================================================================================== A7
class Qualification(unittest.TestCase):
    def cas(self, n=10):
        return [{'id': 'C%02d' % i, 'dossier': 'DOS-%03d' % i, 'demande': 'Relire le contrat ZORVAL'} for i in range(n)]

    def test_memes_entrees_mesures_et_refus_bloquant(self):
        vus = []

        def executer(moteur, cas, limite):
            vus.append((moteur['nom'], cas['id'], limite))
            refus = ['citation_inventee'] if moteur['nom'] == 'local' and cas['id'] == 'C03' else []
            return {'mesures': {'latence': 2 if moteur['nom'] == 'local' else 1, 'erreurs': 0, 'appels_inutiles': 1}, 'refus': refus,
                    'panne': 'moteur_ollama_injoignable' if cas['id'] == 'C09' and moteur['nom'] == 'local' else ''}
        r = Q.qualifier([{'nom': 'local', 'version': 'm1'}, {'nom': 'externe', 'version': 'm2'}], {'contrat': self.cas()}, executer, 16000)
        self.assertEqual(len(vus), 20)
        self.assertEqual({x[2] for x in vus}, {16000})
        self.assertTrue(r['local']['contrat']['bloque'])
        self.assertEqual(r['local']['contrat']['refus'], ['citation_inventee'])
        self.assertFalse(r['externe']['contrat']['bloque'])
        self.assertEqual(r['local']['contrat']['moyennes']['latence'], 2.0)
        self.assertEqual(r['local']['contrat']['pannes'], {'panne_locale': 1})
        with self.assertRaises(Q.ComparaisonInvalide):
            Q.qualifier([{'nom': 'local'}], {'contrat': self.cas(9)}, executer, 16000)

    def test_pannes_distinguees_et_chatgpt_seul_sans_ollama(self):
        self.assertEqual([Q.nature_panne(c) for c in ('moteur_ollama_injoignable', 'cle_api_absente', 'mode_local_strict', 'autre')],
                         ['panne_locale', 'cle_absente', 'reseau_refuse', ''])
        self.assertFalse(Q.secours_autorise('chatgpt_only', {'remote': False, 'provider': 'ollama'}))
        self.assertTrue(Q.secours_autorise('chatgpt_only', {'remote': True, 'provider': 'openai'}))
        self.assertEqual(Q.poste()['acceleration'], 'processeur seul')


if __name__ == '__main__':
    unittest.main()

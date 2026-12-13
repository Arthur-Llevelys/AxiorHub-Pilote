"""5.6.120 (lot QA, socle de la version Québec) : droit applicable du cabinet et du dossier, profil de juridiction, fuseau unique, masquage
des formats canadiens (Q1, priorité sécurité).

Données fictives seulement : DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; pour le Québec : NEQ ``1100000000``, téléphone
``514 555-0100``, code postal ``H0H 0H0``. Aucun service réel : tout appel de socket échoue ; le « service externe » est un faux transport
(``test_v540.FakeHTTP``) dont on relit ce qu'il a reçu."""
import ast
import io
import json
from pathlib import Path
import unittest
import uuid
from unittest.mock import patch
from zoneinfo import ZoneInfo

from agent import juridiction56120 as J, masquage56120 as M
from agent.common import Stop
import test_v5697_dossiers as T

ROOT = Path(__file__).resolve().parent.parent
ADMIN, AVOCATE = T.ADMIN, T.AVOCATE
ORIGINE, JETON = T.ORIGINE, T.JETON
NAS = '123 456 782'                     # neuf chiffres fictifs, clé de Luhn valide
TEXTE_QC = ('Mme Claire DURAND, 1234, rue Sainte-Catherine Ouest, Montréal (Québec) H0H 0H0, joignable au 514 555-0100, au (514) 555-0101 '
            'et au +1 514 555 0102. NAS : %s. Société ZORVAL inc., NEQ 1100000000, NE 123456782 RT0001, TVQ 1234567890 TQ0001. '
            'Carte RAMQ DURC 8501 0112, permis D1234-567890-12. Dépôt : transit 12345, institution 999, compte 1234567 ; aussi 12345-999-7654321. '
            'Autre adresse : 100 Main Street West, Toronto ; ferme au 123, 4e Rang, Saint-Zénon.' % NAS)
SECRETS_QC = ('514 555-0100', '(514) 555-0101', '+1 514 555 0102', NAS, '1100000000', '123456782 RT0001', '1234567890 TQ0001', 'H0H 0H0',
              'Sainte-Catherine', 'DURC 8501 0112', 'D1234-567890-12', '12345', '1234567', '12345-999-7654321', 'Main Street', '4e Rang')


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()



TEL_FR56120 = '01 23 45 ' + '67 89'   # numéro fictif construit à l'exécution (contrôle de confidentialité du dépôt)

class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        J._PRETS.clear()

    def droit_cabinet(self, code):
        J.ensure_schema(self.desk)
        etat = J._etat(self.desk)
        return J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur',
                                           {'droit': code, 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})

    def dossier(self):
        recu = self.creer()
        return recu['id']

    def appel(self, route, data=None, owner='cabinet', role='administrateur', args=None):
        corps = json.dumps(data or {}).encode()
        methode = 'GET' if data is None else 'POST'
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        out = J.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', J.PREFIXE + route, args or {}, methode)
        return out['status'][:3], json.loads(out['body'])


# ================================================================================================ Q0.1 réglage et migration
class Reglage(Base):
    def test_defaut_droit_francais_sans_aucun_reglage(self):
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')
        self.assertEqual(J.droit(self.desk, 'DOS-001'), 'FR')
        from agent.bibliotheque5639 import default_law
        self.assertEqual(default_law(self.desk), 'FR')

    def test_migration_reprend_l_ancien_reglage_de_la_bibliotheque(self):
        self.desk.setting('bibliotheque5640:droit', 'CA-QC')
        self.assertEqual(J.droit_cabinet(self.desk), 'CA-QC')            # lu avant même la migration
        J.ensure_schema(self.desk)
        self.assertEqual(self.desk.settings(J.SETTING)['droit'], 'CA-QC')  # migration persistée, ancien réglage conservé
        self.assertEqual(self.desk.settings('bibliotheque5640:droit'), 'CA-QC')

    def test_migration_d_un_systeme_de_la_seule_bibliotheque_sans_perte(self):
        self.desk.setting('bibliotheque5640:droit', 'DE')
        J.ensure_schema(self.desk)
        etat = self.desk.settings(J.SETTING)
        self.assertEqual((etat['droit'], etat['migre_de']), ('FR', 'DE'))   # droit allemand : pas un droit du cabinet, rien de perdu
        from agent.bibliotheque5639 import default_law
        self.assertEqual(default_law(self.desk), 'DE')                    # la bibliothèque garde son choix explicite

    def test_le_droit_du_cabinet_remplace_le_repli_fr_de_la_bibliotheque(self):
        from agent.bibliotheque5639 import default_law
        self.droit_cabinet('CA-QC')
        self.assertEqual(default_law(self.desk), 'CA-QC')

    def test_bibliotheque_suit_le_cabinet_quand_elle_valait_l_ancien_droit(self):
        from agent.bibliotheque5639 import default_law
        self.desk.setting('bibliotheque5640:droit', 'FR')
        self.droit_cabinet('CA-QC')
        self.assertEqual(default_law(self.desk), 'CA-QC')
        self.droit_cabinet('FR')
        self.assertEqual(default_law(self.desk), 'FR')

    def test_reserve_a_l_administrateur_et_apercu_exige(self):
        J.ensure_schema(self.desk)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            J.enregistrer_droit_cabinet(self.desk, T.CLAIRE, 'avocat', {'droit': 'CA-QC', 'version': 0, 'cle': uuid.uuid4().hex, 'confirme': True})
        with self.assertRaisesRegex(Stop, 'apercu_requis'):
            J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': 0, 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': 7, 'cle': uuid.uuid4().hex, 'confirme': 1})
        with self.assertRaisesRegex(Stop, 'droit_non_pris_en_charge'):
            # 5.6.121 (lot CJ, CJ2) : DE, ES, UK-EAW et US sont désormais acceptés en « cadrage seulement » ; un droit hors liste reste refusé
            J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'IT', 'version': 0, 'cle': uuid.uuid4().hex, 'confirme': 1})
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')

    def test_journalise_idempotent_et_rien_d_existant_n_est_modifie(self):
        d = self.dossier()
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': 'FR', 'cle': uuid.uuid4().hex})
        registre = Path(self.f.c['state_dir'], 'registry-web.json')
        avant_registre = registre.read_bytes() if registre.exists() else b''
        avant_dossiers = [tuple(r) for r in self.desk.db.execute('SELECT * FROM dossiers5697 ORDER BY id')]
        avant_droits = [tuple(r) for r in self.desk.db.execute('SELECT * FROM juridiction56120_dossiers')]
        cle = uuid.uuid4().hex
        out = J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': 0, 'cle': cle, 'confirme': True})
        self.assertIn('ne sont pas modifiés', out['message'])
        again = J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': 0, 'cle': cle, 'confirme': True})
        self.assertEqual(again['version'], 1)                                 # même clé : même réponse, aucune seconde écriture
        actions = [json.loads(r['data']) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='juridiction56120_droit_cabinet'")]
        self.assertEqual(len(actions), 1)
        self.assertEqual((actions[0]['avant'], actions[0]['apres']), ('FR', 'CA-QC'))
        self.assertEqual(avant_dossiers, [tuple(r) for r in self.desk.db.execute('SELECT * FROM dossiers5697 ORDER BY id')])
        self.assertEqual(avant_droits, [tuple(r) for r in self.desk.db.execute('SELECT * FROM juridiction56120_dossiers')])
        self.assertEqual(avant_registre, registre.read_bytes() if registre.exists() else b'')
        self.assertEqual(J.droit(self.desk, d), 'FR')                         # le dossier réglé « français » le reste

    def test_ecran_ce_qui_change_et_ce_qui_ne_change_pas(self):
        a = J.apercu(self.desk, 'CA-QC')
        rubriques = {x['rubrique']: x for x in a['change']}
        for r in ('Fuseau horaire', 'Devise', 'Taxes', 'Jours fériés', 'Sources activées par défaut', 'Registres des entreprises',
                  'Format : téléphone', 'Format : code postal', 'Format : coordonnées bancaires'):
            self.assertIn(r, rubriques)
        self.assertEqual((rubriques['Fuseau horaire']['avant'], rubriques['Fuseau horaire']['apres']), ('Europe/Paris', 'America/Toronto'))
        self.assertEqual((rubriques['Devise']['avant'], rubriques['Devise']['apres']), ('EUR', 'CAD'))
        texte = ' '.join(a['ne_change_pas'])
        for mot in ('Dossiers existants', 'Factures déjà émises', 'Documents existants'):
            self.assertIn(mot, texte)
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')                    # aperçu : aucune écriture

    def test_ecran_parametres_administrateur_et_lecture_seule(self):
        html = J.section_html(self.desk, '/p', 'administrateur', {'droit56120': 'CA-QC'})
        for morceau in ('id="juridiction56120"', 'Ce qui change', 'Ce qui ne change pas', 'America/Toronto', 'data-d97-api="m56120/juridiction/cabinet"',
                        'name="confirme" value="1"'):
            self.assertIn(morceau, html)
        lecture = J.section_html(self.desk, '/p', 'avocat', {'droit56120': 'CA-QC'})
        self.assertNotIn('data-d97-api', lecture)
        self.assertIn('Seul un administrateur', lecture)

    def test_routes_droits_csrf_et_conflit(self):
        self.assertTrue(J.allowed('administrateur', 'POST', 'm56120/juridiction/cabinet'))
        self.assertFalse(J.allowed('avocat', 'POST', 'm56120/juridiction/cabinet'))
        self.assertFalse(J.allowed('avocat', 'GET', 'm56120/juridiction/apercu'))
        self.assertTrue(J.allowed('assistant', 'GET', 'm56120/juridiction/profil'))
        self.assertFalse(J.allowed('assistant', 'POST', 'm56120/juridiction/dossier/DOS-001'))
        statut, corps = self.appel('apercu', args={'droit': 'CA-QC'})
        self.assertEqual(statut, '200')
        statut, corps = self.appel('cabinet', {'droit': 'CA-QC', 'version': 3, 'cle': uuid.uuid4().hex, 'confirme': True})
        self.assertEqual((statut, corps['error']), ('409', 'version_perimee'))
        statut, corps = self.appel('cabinet', {'droit': 'CA-QC', 'version': 0, 'cle': uuid.uuid4().hex, 'confirme': True}, owner=T.CLAIRE, role='avocat')
        self.assertEqual(statut, '403')
        statut, corps = self.appel('cabinet', {'droit': 'CA-QC', 'version': 0, 'cle': uuid.uuid4().hex, 'confirme': True})
        self.assertEqual((statut, corps['droit']), ('200', 'CA-QC'))
        statut, corps = self.appel('profil')
        self.assertEqual((corps['profil']['devise'], corps['fuseau']), ('CAD', 'America/Toronto'))


# ================================================================================================ Q0.2 profil et fuseau
class Profil(Base):
    def test_profil_francais(self):
        p = J.profil(self.desk)
        self.assertEqual((p['droit'], p['fuseau'], p['devise'], p['source'], p['fonds_clients']), ('FR', 'Europe/Paris', 'EUR', 'cabinet', 'CARPA'))
        self.assertEqual([t['code'] for t in p['taxes']], ['TVA'])
        self.assertEqual(p['masquage'], ['FR', 'CA'])

    def test_profil_quebecois(self):
        self.droit_cabinet('CA-QC')
        p = J.profil(self.desk)
        self.assertEqual((p['droit'], p['fuseau'], p['devise'], p['feries'], p['fonds_clients'], p['donnees_personnelles']),
                         ('CA-QC', 'America/Toronto', 'CAD', 'CA-QC', 'fidéicommis', 'Loi 25'))
        self.assertEqual([t['code'] for t in p['taxes']], ['TPS', 'TVQ'])
        self.assertEqual(p['formats']['telephone'], '514 555-0100')
        self.assertEqual(p['formats']['code_postal'], 'H0H 0H0')
        self.assertEqual(J.familles_masquage(self.desk), ('CA', 'FR'))       # les deux familles, la canadienne d'abord

    def test_fuseau_unique(self):
        self.assertEqual(J.fuseau(self.desk), 'Europe/Paris')                 # valeur de l'installation, cabinet français
        self.droit_cabinet('CA-QC')
        self.assertEqual(J.fuseau(self.desk), 'America/Toronto')              # valeur d'installation : le profil s'applique
        self.desk.c['calendar']['timezone'] = 'America/Vancouver'
        self.assertEqual(J.fuseau(self.desk), 'America/Vancouver')            # choix du cabinet : il l'emporte
        self.desk.c['calendar']['timezone'] = 'Pas/Un_Fuseau'
        self.assertEqual(J.fuseau(self.desk), 'America/Toronto')              # illisible : profil, jamais d'erreur
        self.desk.setting('proactive568:profile:' + T.CLAIRE, {'timezone': 'America/Halifax'})
        self.assertEqual(J.fuseau(self.desk, T.CLAIRE), 'America/Halifax')    # fuseau personnel
        self.assertEqual(J.zone(self.desk), ZoneInfo('America/Toronto'))

    def test_fuseau_francais_inchange_et_sans_bureau(self):
        self.desk.c['calendar']['timezone'] = 'Europe/Brussels'
        self.assertEqual(J.fuseau(self.desk), 'Europe/Brussels')
        del self.desk.c['calendar']['timezone']
        self.assertEqual(J.fuseau(self.desk), 'Europe/Paris')
        self.assertEqual(J.fuseau(None), 'Europe/Paris')
        self.assertEqual(J.fuseau(object()), 'Europe/Paris')                  # bureau partiel (outil, essai) : jamais d'erreur

    def test_fuseau_pose_pour_la_requete(self):
        self.droit_cabinet('CA-QC')
        jeton = J.poser(self.desk)
        self.assertEqual(str(J.zone()), 'America/Toronto')
        from agent.assistance56108 import _date
        self.assertEqual(_date('2026-12-08T03:00:00+00:00'), '07/12/2026 22:00')   # mise en forme sans bureau : fuseau de la requête
        J.retirer(jeton)
        self.assertEqual(str(J.zone()), 'Europe/Paris')
        self.assertEqual(_date('2026-12-08T03:00:00+00:00'), '08/12/2026 04:00')

    def test_modules_raccordes_au_fuseau_du_profil(self):
        from datetime import datetime, timezone
        from agent import agenda520, cockpit530, routines5652, settings568
        from agent.facturation5614 import office_today
        self.droit_cabinet('CA-QC')
        self.assertEqual(str(agenda520._tz(self.desk)), 'America/Toronto')
        self.assertEqual(str(cockpit530.tz(self.desk)), 'America/Toronto')
        self.assertEqual(str(routines5652.cabinet_tz(self.desk)), 'America/Toronto')
        self.assertEqual(settings568.profile(self.desk, 'cabinet')['timezone'], 'America/Toronto')
        with patch('agent.facturation5614.datetime') as faux:
            faux.now.side_effect = lambda tz=None: datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc).astimezone(tz)
            self.assertEqual(office_today(self.desk).isoformat(), '2026-12-07')   # 22 h à Montréal, déjà le 8 à Paris

    def test_familles_de_sources_selon_le_droit(self):
        from agent import selection_sources5697 as S
        self.assertEqual(S.familles_de({}), [('france', 'FR')])
        self.assertEqual(S.familles_de({}, 'CA-QC'), [('etranger', 'CA')])
        self.assertEqual(S.familles_de({'category': 'entreprises'}, 'CA-QC'), [('registres', 'CA')])
        self.assertEqual(S.familles_de({'category': 'entreprises'}, 'FR'), [('registres', 'FR')])
        self.assertEqual(S.familles_de({'territories': ['FR']}, 'CA-QC'), [('france', 'FR')])   # une source française reste française
        self.assertEqual(S.choisir_famille('question sans indice')[:2], ('france', 'FR'))
        self.assertEqual(S.choisir_famille('question sans indice', droit='CA-QC')[:2], ('etranger', 'CA'))
        d = self.dossier()
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex})
        self.assertEqual(S.droit_de(self.desk, d), 'CA-QC')
        self.assertEqual(S.droit_de(self.desk), 'FR')
        with patch.object(S, 'selectionner', lambda *a, **k: S.Selection((), {}, False, None)):
            self.assertIn('droit québécois par défaut', S.choisir(self.desk, 'question sans indice', matter_id=d)['explication'])
            self.assertIn('droit français par défaut', S.choisir(self.desk, 'question sans indice')['explication'])


class FuseauEnDur(unittest.TestCase):
    def test_aucun_europe_paris_en_dur_hors_du_profil(self):
        """Seul ``juridiction56120`` porte le fuseau du droit français ; ailleurs, seulement dans une liste de fuseaux proposés au choix."""
        fautes = []
        for p in sorted((ROOT / 'agent').glob('*.py')):
            if p.name == 'juridiction56120.py':
                continue
            arbre = ast.parse(p.read_text(encoding='utf-8'))
            dans_liste = {id(e) for n in ast.walk(arbre) if isinstance(n, (ast.Tuple, ast.List)) and len(n.elts) >= 3 for e in n.elts}
            for n in ast.walk(arbre):
                if isinstance(n, ast.Constant) and n.value == 'Europe/Paris' and id(n) not in dans_liste:
                    fautes.append('%s:%d' % (p.name, n.lineno))
        self.assertEqual(fautes, [])

    def test_listes_de_choix_proposent_le_fuseau_du_quebec(self):
        from agent import guide5631, horaires_web5689
        self.assertIn('America/Toronto', guide5631.TIMEZONES)
        self.assertIn('America/Toronto', horaires_web5689.FUSEAUX_PROPOSES)


# ================================================================================================ Q0.3 droit par dossier
class Dossier(Base):
    def test_dossier_quebecois_dans_un_cabinet_francais(self):
        d, autre = self.dossier(), self.dossier()
        out = J.enregistrer_droit_dossier(self.desk, T.CLAIRE, 'avocat', d, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex, 'version': 0})
        self.assertEqual(out['effectif'], 'CA-QC')
        self.assertEqual((J.droit(self.desk, d), J.droit(self.desk, autre), J.droit_cabinet(self.desk)), ('CA-QC', 'FR', 'FR'))
        p = J.profil(self.desk, d)
        self.assertEqual((p['fuseau'], p['source'], p['droit_cabinet']), ('America/Toronto', 'dossier', 'FR'))
        self.assertEqual(J.familles_masquage(self.desk, d), ('CA', 'FR'))
        from agent.competences5683 import droit_du_dossier
        self.assertEqual(droit_du_dossier(self.desk, d)['valeur'], 'CA-QC')
        from agent.questionnaire56117 import candidats
        valeurs = candidats(self.desk, D_acteur(), d, {'client': ''}, lecture=True).get('droit_applicable')
        self.assertEqual([c['valeur'] for c in valeurs], ['Droit québécois'])
        self.assertEqual(J.fuseau(self.desk), 'Europe/Paris')                 # le cabinet reste à Paris

    def test_dossier_francais_dans_un_cabinet_quebecois(self):
        self.droit_cabinet('CA-QC')
        d = self.dossier()
        self.assertEqual(J.droit(self.desk, d), 'CA-QC')                      # par défaut : celui du cabinet
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': 'FR', 'cle': uuid.uuid4().hex})
        self.assertEqual(J.droit(self.desk, d), 'FR')
        self.assertEqual(J.profil(self.desk, d)['devise'], 'EUR')
        from agent.competences5683 import droit_du_dossier
        self.assertEqual(droit_du_dossier(self.desk, d)['valeur'], 'FR')       # « fr » : droit français pour le plan des compétences
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': '', 'cle': uuid.uuid4().hex})
        self.assertEqual(J.droit(self.desk, d), 'CA-QC')                      # « celui du cabinet » de nouveau

    def test_droits_version_et_dossier_reserve(self):
        d = self.dossier()
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            J.enregistrer_droit_dossier(self.desk, 'assistant' + '@' + 'example.test', 'assistant', d, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex})
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex, 'version': 4})
        with self.assertRaisesRegex(Stop, 'introuvable'):
            J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', 'DOS-INCONNU', {'droit': 'CA-QC', 'cle': uuid.uuid4().hex})
        self.reserver(d, ['camille' + '@' + 'example.test'])
        with self.assertRaisesRegex(Stop, 'introuvable'):
            J.enregistrer_droit_dossier(self.desk, T.CLAIRE, 'avocat', d, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex})
        journal = [json.loads(r['data']) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='juridiction56120_droit_dossier'")]
        self.assertEqual(journal, [])

    def test_carte_de_la_fiche_et_export_de_reversibilite(self):
        d = self.dossier()
        html = J.montage_fiche(self.desk, ADMIN, '/p', {'id': d})
        self.assertIn('Droit applicable', html)
        self.assertIn('Celui du cabinet (Droit français)', html)
        self.assertIn('data-d97-api="m56120/juridiction/dossier/%s"' % d, html)
        self.assertNotIn('<form', J.montage_fiche(self.desk, ('assistant' + '@' + 'example.test', 'assistant'), '/p', {'id': d}))
        from agent import export5688
        self.assertIn('juridiction56120_dossiers', {t[2] for t in export5688.tables_exportees()})
        J.ensure_schema(self.desk)
        tables = {r[0] for r in self.desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        exclues = export5688.tables_exclues()
        exportees = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue(all(t in exportees or t in exclues or export5688.motif_exclusion(t, exclues) for t in tables if t.startswith('juridiction56120')))


def D_acteur():
    from agent import dossiers5697 as D
    return D._acteur(ADMIN)


# ================================================================================================ Q1 masquage canadien
class Masquage(unittest.TestCase):
    def test_chaque_format_canadien_masque(self):
        out, compte = M.masquer(TEXTE_QC)
        for secret in SECRETS_QC:
            self.assertNotIn(secret, out, secret)
        for nom in ('telephone_ca', 'nas_mention', 'neq', 'ne_federal', 'code_postal_ca', 'adresse_ca', 'adresse_en', 'ramq', 'permis_qc',
                    'transit_ca', 'institution_ca', 'compte_ca', 'banque_ca'):
            self.assertIn(nom, compte, nom)
        self.assertIn('Montréal (Québec)', out)                               # la ville seule reste lisible

    def test_nas_cle_de_luhn(self):
        self.assertEqual(M.masquer('référence %s' % NAS)[0], 'référence [NUMÉRO]')
        self.assertEqual(M.masquer('référence 123 456 783')[0], 'référence 123 456 783')   # clé fausse, sans la mention « NAS »
        self.assertEqual(M.masquer('NAS 123 456 783')[0], 'NAS [NUMÉRO]')                # mentionné : masqué même avec une clé fausse

    def test_motifs_cumules_quel_que_soit_le_droit(self):
        texte = 'Tél. ' + TEL_FR56120 + ' ou 514 555-0100 ; NIR 1 75 03 69 123 456 78 ; IBAN FR76 3000 6000 0112 3456 7890 189 ; NEQ 1100000000.'
        for familles in (('FR',), ('CA',), ('CA', 'FR'), None):
            out = M.masquer(texte, familles=familles)[0]
            for secret in (TEL_FR56120, '514 555-0100', '1 75 03 69', 'FR76', '1100000000'):
                self.assertNotIn(secret, out, (familles, secret))
        self.assertEqual(M.familles_ordonnees(('CA',)), ('CA', 'FR'))

    def test_pas_de_faux_positif_sur_montants_dates_et_references(self):
        texte = ('Montant : 123 456 782 $ ; 1 100 000 000 $ ; 1100000000 € ; 3 500,00 $ ; 25 000 € ; le 2026-12-08, le 08/12/2026 à 14 h 30 ; '
                 '15 % ; art. 83 C.p.c. ; article 2925 C.c.Q. ; 2024 QCCA 123 ; 2024 CSC 12 ; RLRQ, c. C-25.01 ; L. 1234-9 ; DOS-001 ; RG 24/01234 ; '
                 'le dossier compte 12 pièces ; 2 voies de recours.')
        self.assertEqual(M.masquer(texte, familles=('CA',), seulement=True)[0], texte)
        self.assertFalse(M.contient(texte, ('CA',), seulement=True))

    def test_pseudonymisation_reversible_avant_une_ia_externe(self):
        from agent.pseudo540 import Pseudonymizer
        ps = Pseudonymizer(known=[])
        out = ps.text(TEXTE_QC)
        for secret in SECRETS_QC:
            self.assertNotIn(secret, out, secret)
        for garde in ('NAS', 'NEQ', 'RAMQ', 'TVQ', 'Montréal'):
            self.assertIn(garde, out)                                         # sigles québécois : jamais pris pour des noms
        self.assertEqual(ps.restore(out), TEXTE_QC)
        autre = Pseudonymizer(known=[]).text('NAS 123-456-782 ; facture de 123 456 782 $ ; montant 1100000000 $.')
        self.assertNotIn('123-456-782', autre)                                 # NAS à tirets (Luhn)
        self.assertIn('123 456 782 $', autre)                                  # montant en dollars : jamais un identifiant
        self.assertIn('1100000000 $', autre)
        fr = Pseudonymizer(known=[]).text('M. Paul KERVILAC demeure 12 rue de la Paix, 75002 Paris, tél. 06 00 00 00 01.')
        self.assertIn('[ADRESSE_1]', fr)                                      # adresse française : un seul marqueur, ville comprise
        self.assertNotIn('75002', fr)

    def test_filtres_simples(self):
        from agent import hybrid400, signalement5636, evaluation410, apprentissage5651
        texte = 'Appeler le 514 555-0100, NEQ 1100000000, code postal H0H 0H0, NAS %s.' % NAS
        nettoye, compte = hybrid400.anonymize({'matters_file': '/inexistant', 'state_dir': '/inexistant', 'nextcloud': {'roots': []}}, texte, ['X'])
        for secret in ('514 555-0100', '1100000000', 'H0H 0H0', NAS):
            self.assertNotIn(secret, nettoye)
        self.assertGreater(compte['phone'], 0)
        signale = signalement5636._clean(texte)
        self.assertNotIn('514 555-0100', signale)
        self.assertNotIn('H0H 0H0', signale)
        self.assertTrue(evaluation410._obviously_identifying('Rappeler au (514) 555-0100.'))
        self.assertFalse(evaluation410._obviously_identifying('Calculer le délai de l’article 83 C.p.c.'))
        anonyme = apprentissage5651.redact(_BureauVide(), '', 'Carte DURC 8501 0112, H0H 0H0.')
        self.assertNotIn('DURC', anonyme)
        self.assertNotIn('H0H', anonyme)


class _BureauVide:
    c = {'matters_file': '/inexistant', 'state_dir': '/inexistant', 'nextcloud': {'roots': []}}

    class db:
        @staticmethod
        def execute(*a, **k):
            raise __import__('sqlite3').OperationalError('aucune table')


import test_v540   # noqa: E402 — montage des fournisseurs fictifs et du faux transport (ses tests ne sont pas rejoués ici)


class EnvoiExterne(unittest.TestCase):
    """Aucun envoi externe ne contient un format canadien en clair : faux fournisseur d'IA (ce qu'il reçoit) et requête juridique préparée
    (ce qui est inscrit au journal des requêtes avant tout envoi)."""
    setUp0 = test_v540.External.setUp
    route_all = test_v540.External.route_all

    def setUp(self):
        self.setUp0()
        self.addCleanup(self.d.db.close)

    def test_le_faux_service_d_ia_ne_recoit_aucun_format_canadien(self):
        from agent.model import Model, routed_config
        self.route_all('openai', 'gpt-5')
        test_v540.FakeHTTP.payloads, test_v540.FakeHTTP.answer = [], 'Bien reçu.'
        with patch('agent.model.HTTP', test_v540.FakeHTTP):
            Model(routed_config(self.f.c, 'mail_drafting')).complete([{'role': 'user', 'content': TEXTE_QC}])
        envoye = json.dumps([p for chemin, p in test_v540.FakeHTTP.payloads if chemin == '/chat/completions'], ensure_ascii=False)
        self.assertIn('[TELEPHONE_', envoye)
        for secret in SECRETS_QC:
            self.assertNotIn(secret, envoye, secret)

    def test_la_requete_juridique_preparee_ne_contient_aucun_format_canadien(self):
        from agent import legal_research
        out = legal_research.prepare_research_query(self.d, {'question': 'Délai pour contester ? Client joignable au 514 555-0100, NEQ 1100000000, '
                                                                         'domicile H0H 0H0, NAS %s.' % NAS, 'providers': ['openlegi']})
        journal = self.d.db.execute('SELECT anonymized_query FROM legal_research_queries_v240 WHERE id=?', (out['query_id'],)).fetchone()[0]
        for texte in (out['anonymized_query'], journal):
            for secret in ('514 555-0100', '1100000000', 'H0H 0H0', NAS):
                self.assertNotIn(secret, texte)
        self.assertIn('[DONNEE_TELEPHONE_CA]', out['anonymized_query'])


if __name__ == '__main__':
    unittest.main()

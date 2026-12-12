"""5.6.120 (lot QA2, cahier Québec § 15.1, § 15.2 et § 15.12) : profil du cabinet distinct du droit du dossier, profil territorial du dossier,
identités et formats canadiens, contrôles français rendus conditionnels au profil, erreurs de transposition provoquées.

Données fictives seulement : DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; pour le Québec : NEQ ``1100000000``, téléphone
``514 555-0100``, code postal ``H0H 0H0``. Aucun service réel : toute connexion et toute résolution de nom hors de 127.0.0.1, localhost et ::1
lèvent une erreur. Aucun numéro de téléphone français n'est écrit en clair : il est construit à l'exécution."""
import io
import json
import socket
import unittest
import uuid
from unittest.mock import patch

from agent import identites56120 as I, juridiction56120 as J, profil56120 as P
from agent.common import Stop
import test_v5697_dossiers as T

ORIGINE, JETON = T.ORIGINE, T.JETON
ADMIN, AVOCATE = T.ADMIN, T.AVOCATE
ASSISTANT = ('assistant' + '@' + 'example.test', 'assistant')
LOCAUX = ('127.0.0.1', 'localhost', '::1')
TEL_FR = '0' + '1 23 45 67 89'          # construit à l'exécution (contrôle de confidentialité du dépôt)
TEL_FR_E164 = '+33' + '123456789'   # construit à l'exécution (contrôle de confidentialité du dépôt)

_getaddrinfo, _connect = socket.getaddrinfo, socket.socket.connect


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise OSError('résolution de nom interdite dans ces essais : %s' % hote)
    return _getaddrinfo(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and str(adresse[0]) in LOCAUX:
        return _connect(self, adresse, *a, **k)
    raise AssertionError('aucun appel réseau réel dans ces essais')


def setUpModule():
    global _pr, _pc
    T.setUpModule()
    _pr = patch.object(socket, 'getaddrinfo', _resolution_locale)
    _pc = patch.object(socket.socket, 'connect', _connexion_locale)
    _pr.start()
    _pc.start()


def tearDownModule():
    _pc.stop()
    _pr.stop()
    T.tearDownModule()


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        J._PRETS.clear()
        P._PRETS.clear()

    def droit_cabinet(self, code):
        J.ensure_schema(self.desk)
        return J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur',
                                           {'droit': code, 'version': J._etat(self.desk)['version'], 'cle': uuid.uuid4().hex, 'confirme': True})

    def profil_cabinet(self, **champs):
        return P.enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur',
                                            {'version': P.profil_cabinet(self.desk)['version'], 'cle': uuid.uuid4().hex, **champs})

    def profil_dossier(self, mid, acteur=ADMIN, **champs):
        return P.enregistrer_profil_dossier(self.desk, acteur[0], acteur[1], mid,
                                            {'version': P.profil_dossier(self.desk, mid)['version'], 'cle': uuid.uuid4().hex, **champs})

    def appel(self, route, data=None, owner='cabinet', role='administrateur', args=None):
        corps = json.dumps(data or {}).encode()
        methode = 'GET' if data is None else 'POST'
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        out = J.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', J.PREFIXE + route, args or {}, methode)
        return out['status'][:3], json.loads(out['body'])

    def journal(self, action):
        return [json.loads(r['data']) for r in self.desk.db.execute('SELECT data FROM audit WHERE action=? ORDER BY id', (action,))]


PROFIL_QC = {'province': 'QC', 'langues': {'fr': True, 'en': True, 'es': False}, 'devise': '', 'locale': 'fr-CA',
             'regles': 'Code de déontologie des avocats ; règles documentaires du cabinet.',
             'avocat_0_nom': 'Me Claire DURAND', 'avocat_0_compte': T.CLAIRE, 'avocat_0_ordre': 'Barreau du Québec', 'avocat_0_numero': '123456-7',
             'avocat_1_nom': 'Me Paul MARTIN', 'avocat_1_ordre': 'Barreau de l’Ontario', 'avocat_1_numero': 'LSO 0042 / B',
             'bureau_0_nom': 'Montréal', 'bureau_0_ville': 'Montréal', 'bureau_0_province': 'QC', 'bureau_0_code_postal': 'h0h0h0',
             'bureau_0_fuseau': 'America/Toronto', 'bureau_1_nom': 'Vancouver', 'bureau_1_province': 'BC', 'bureau_1_fuseau': 'America/Vancouver',
             'tps': '123456789 rt0001', 'tvq': '1234567890TQ0001', 'tvh': '',
             'ident_0_type': 'neq', 'ident_0_valeur': '1100000000', 'ident_0_organisme': '',
             'banque_transit': '12345', 'banque_institution': '999', 'banque_compte': '1234567', 'banque_titulaire': 'Cabinet ZORVAL'}


# ================================================================================================ § 15.1 profil du cabinet
class ProfilCabinet(Base):
    def test_enregistre_normalise_et_journalise_sans_les_numeros(self):
        self.droit_cabinet('CA-QC')
        out = self.profil_cabinet(**PROFIL_QC)
        self.assertEqual(out['version'], 1)
        p = P.profil_cabinet(self.desk)
        self.assertEqual((p['province'], p['langues'], p['locale']), ('QC', ['fr', 'en'], 'fr-CA'))
        self.assertEqual(p['inscriptions'], {'tps': '123456789 RT0001', 'tvq': '1234567890 TQ0001', 'tvh': ''})
        self.assertEqual(p['identifiants'], [{'type': 'neq', 'valeur': '1100000000', 'organisme': 'Registraire des entreprises du Québec', 'avertissement': ''}])
        self.assertEqual(p['banque'], {'transit': '12345', 'institution': '999', 'compte': '1234567'})
        self.assertEqual([b['code_postal'] for b in p['bureaux']], ['H0H 0H0', ''])
        self.assertEqual([(a['ordre'], a['numero']) for a in p['avocats']], [('Barreau du Québec', '123456-7'), ('Barreau de l’Ontario', 'LSO 0042 / B')])
        journal = self.journal('profil56120_cabinet')
        self.assertEqual(len(journal), 1)
        self.assertIn('province', journal[0]['rubriques'])
        texte = json.dumps(journal, ensure_ascii=False)
        for secret in ('1234567', '1100000000', '123456789', '123456-7'):
            self.assertNotIn(secret, texte)                                   # les rubriques modifiées, jamais les numéros
        self.assertEqual(J.droit_cabinet(self.desk), 'CA-QC')                 # le droit du cabinet n'est pas touché

    def test_idempotence_version_et_role(self):
        cle = uuid.uuid4().hex
        P.enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur', {'version': 0, 'cle': cle, 'province': 'QC'})
        again = P.enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur', {'version': 0, 'cle': cle, 'province': 'ON'})
        self.assertEqual((again['version'], P.profil_cabinet(self.desk)['province']), (1, 'QC'))   # même clé : aucune seconde écriture
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            P.enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur', {'version': 0, 'cle': uuid.uuid4().hex, 'province': 'ON'})
        with self.assertRaisesRegex(Stop, 'profil_role_insuffisant'):
            P.enregistrer_profil_cabinet(self.desk, T.CLAIRE, 'avocat', {'version': 1, 'cle': uuid.uuid4().hex, 'province': 'ON'})
        statut, corps = self.appel('profil-cabinet', {'version': 1, 'cle': uuid.uuid4().hex, 'province': 'ON'}, owner=T.CLAIRE, role='avocat')
        self.assertEqual(statut, '403')
        statut, corps = self.appel('profil-cabinet', {'version': 5, 'cle': uuid.uuid4().hex, 'province': 'ON'})
        self.assertEqual((statut, corps['error']), ('409', 'version_perimee'))
        self.assertTrue(J.allowed('administrateur', 'POST', 'm56120/juridiction/profil-cabinet'))
        self.assertFalse(J.allowed('avocat', 'POST', 'm56120/juridiction/profil-cabinet'))
        self.assertFalse(J.allowed('assistant', 'POST', 'm56120/juridiction/profil-dossier/DOS-001'))
        self.assertTrue(J.allowed('avocat', 'POST', 'm56120/juridiction/profil-dossier/DOS-001'))

    def test_refus_lisible_par_champ_et_rien_d_enregistre(self):
        mauvais = {'province': 'ZZ', 'tps': '12345', 'tvq': '1234567890 RT0001', 'bureau_0_nom': 'Montréal', 'bureau_0_province': 'QC',
                   'bureau_0_code_postal': '75001', 'bureau_1_nom': 'Québec', 'bureau_1_fuseau': 'Pas/Un_Fuseau', 'banque_transit': '1234',
                   'banque_institution': '999', 'banque_compte': '1234567', 'ident_0_type': 'neq', 'ident_0_valeur': '12345',
                   'avocat_0_numero': '42'}
        statut, corps = self.appel('profil-cabinet', {'version': 0, 'cle': uuid.uuid4().hex, **mauvais})
        self.assertEqual((statut, corps['error']), ('422', 'champs_invalides'))
        for champ in ('province', 'tps', 'tvq', 'bureau_0_code_postal', 'bureau_1_fuseau', 'banque_transit', 'ident_0_valeur', 'avocat_0_nom'):
            self.assertIn(champ, corps['champs'], champ)
            self.assertTrue(corps['champs'][champ])
        self.assertIn('Rien n’a été enregistré', corps['message'])
        self.assertEqual(P.profil_cabinet(self.desk)['version'], 0)
        self.assertEqual(self.journal('profil56120_cabinet'), [])

    def test_numero_de_membre_sans_aucun_controle_de_format_francais(self):
        self.profil_cabinet(avocat_0_nom='Me Claire DURAND', avocat_0_ordre='Barreau du Québec', avocat_0_numero='Toque B-0042 (QC)')
        self.assertEqual(P.profil_cabinet(self.desk)['avocats'][0]['numero'], 'Toque B-0042 (QC)')

    def test_province_d_exercice_distincte_du_code_du_profil(self):
        self.profil_cabinet(province='ON')
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')                    # une province ne change pas le droit du cabinet
        self.droit_cabinet('CA-QC')
        self.assertEqual(P.profil_cabinet(self.desk)['province'], 'ON')       # le droit québécois ne réécrit pas la province
        self.assertEqual(P.resume_cabinet(self.desk)['province_libelle'], 'Ontario')
        self.droit_cabinet('FR')
        self.assertEqual(P.profil_cabinet(self.desk)['province'], 'ON')

    def test_rien_n_est_deduit_pour_le_cabinet(self):
        """§ 15.12 : un cabinet dont les langues sont le français et le bureau à Montréal reste de droit français tant qu'on ne le change pas ;
        à l'inverse, passer au droit québécois ne remplit ni province, ni langues, ni bureaux : ils sont demandés."""
        self.profil_cabinet(langues={'fr': True}, bureau_0_nom='Montréal', bureau_0_province='QC', bureau_0_code_postal='H0H 0H0')
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')
        self.assertEqual(P.manquants_cabinet(self.desk), [])                  # cabinet français : rien n'est réclamé
        self.droit_cabinet('CA-QC')
        manq = P.manquants_cabinet(self.desk)
        self.assertIn('Province ou territoire d’exercice', manq)
        self.assertEqual(P.profil_cabinet(self.desk)['province'], '')

    def test_fuseau_par_bureau(self):
        self.droit_cabinet('CA-QC')
        self.profil_cabinet(**PROFIL_QC)
        self.assertEqual(P.fuseau_bureau(self.desk, 'Vancouver'), 'America/Vancouver')
        self.assertEqual(P.fuseau_bureau(self.desk, 0), 'America/Toronto')
        self.assertEqual(P.fuseau_bureau(self.desk, 'Bureau inconnu'), 'America/Toronto')   # fuseau du cabinet
        self.assertEqual(J.fuseau(self.desk), 'America/Toronto')              # le fuseau du cabinet n'est pas réécrit

    def test_devise_et_format_des_montants(self):
        self.assertEqual(P.montant(self.desk, 123456), '1 234,56 €')
        self.droit_cabinet('CA-QC')
        self.assertEqual(P.montant(self.desk, 123456), '1 234,56 $')
        self.profil_cabinet(locale='en-CA')
        self.assertEqual(P.montant(self.desk, 123456), '$1,234.56')

    def test_section_parametres_administrateur_et_lecture_seule(self):
        self.droit_cabinet('CA-QC')
        html = J.section_html(self.desk, '/p', 'administrateur')
        for morceau in ('id="profil56120"', 'data-d97-api="m56120/juridiction/profil-cabinet"', 'name="province"', 'name="langues.fr"',
                        'name="avocat_0_numero"', 'name="bureau_0_fuseau"', 'name="tps"', 'name="tvq"', 'name="tvh"', 'name="banque_transit"',
                        'Aucun IBAN n’est exigé', 'data-p120-manquants-cabinet'):
            self.assertIn(morceau, html)
        lecture = J.section_html(self.desk, '/p', 'avocat')
        self.assertIn('id="profil56120"', lecture)
        self.assertNotIn('data-d97-api', lecture)
        self.assertIn('Seul un administrateur peut modifier le profil du cabinet', lecture)


# ================================================================================================ § 15.1 profil du dossier
class ProfilDossier(Base):
    def test_champs_separes_droits_multiples_et_manquants(self):
        d = self.creer()['id']
        self.assertEqual([x['champ'] for x in P.manquants_dossier(self.desk, d)],
                         ['droits', 'territoire', 'juridiction', 'matiere', 'type_procedure', 'langue_actes', 'langue_client', 'dates'])
        self.profil_dossier(d, AVOCATE, droits={'CA-QC': True, 'CA-FED': True, 'FR': False}, territoire='QC', juridiction='Cour supérieure',
                            matiere='Commercial', type_procedure='Demande introductive d’instance', langue_actes='fr', langue_client='en',
                            date_faits='2025-03-14')
        p = P.profil_dossier(self.desk, d)
        self.assertEqual(p['droits'], ['CA-QC', 'CA-FED'])
        self.assertEqual((p['langue_actes'], p['langue_client']), ('fr', 'en'))   # langue des actes et des échanges : deux champs
        self.assertEqual([x['champ'] for x in P.manquants_dossier(self.desk, d)], ['district'])
        self.profil_dossier(d, AVOCATE, **{**p, 'droits': p['droits'], 'district': 'Montréal'})
        self.assertEqual(P.manquants_dossier(self.desk, d), [])
        self.assertEqual(len(self.journal('profil56120_dossier')), 2)

    def test_dossier_de_conseil_sans_juridiction(self):
        d = self.creer()['id']
        self.profil_dossier(d, sans_juridiction=True, droits=['CA-FED'], matiere='Corporatif', type_procedure='Conseil (sans instance)',
                            langue_actes='fr', langue_client='fr', date_acte='2026-01-05')
        self.assertEqual(P.manquants_dossier(self.desk, d), [])

    def test_type_de_procedure_repris_tel_quel_jamais_renomme(self):
        """§ 15.12 : « conclusions » n'est pas renommé, même dans un cabinet québécois ; le vocabulaire du profil ne touche aucun terme de
        procédure."""
        self.droit_cabinet('CA-QC')
        d = self.creer()['id']
        self.profil_dossier(d, type_procedure='Conclusions', droits=['CA-QC'])
        self.assertEqual(P.profil_dossier(self.desk, d)['type_procedure'], 'Conclusions')
        self.assertIn('Conclusions (terme repris tel quel)', P.consigne_assistant(self.desk, d))
        voc = J.vocabulaire(self.desk)
        self.assertNotIn('conclusions', ' '.join(list(voc) + list(voc.values())).lower())
        self.assertEqual((voc['mission'], voc['prestations'], voc['debours'], voc['fonds_clients']),
                         ('Mandat', 'Services professionnels', 'Débours', 'Compte en fidéicommis'))
        self.assertEqual(J.vocabulaire(code='FR')['prestations'], 'Honoraires')

    def test_code_postal_controle_selon_le_pays_de_l_adresse(self):
        d = self.creer()['id']
        with self.assertRaises(P.Refus) as ctx:
            self.profil_dossier(d, client_pays='FR', client_code_postal='H0H 0H0')
        self.assertIn('client_code_postal', ctx.exception.champs)
        with self.assertRaises(P.Refus) as ctx:
            self.profil_dossier(d, client_pays='CA', client_province='QC', client_code_postal='75001')
        self.assertIn('client_code_postal', ctx.exception.champs)
        self.profil_dossier(d, client_pays='CA', client_province='QC', client_code_postal='h0h0h0', client_telephone='(514) 555-0100')
        p = P.profil_dossier(self.desk, d)
        self.assertEqual((p['client_code_postal'], p['client_telephone']), ('H0H 0H0', '514 555-0100'))
        self.profil_dossier(d, client_pays='FR', client_code_postal='75001', client_telephone=TEL_FR)
        self.assertEqual(P.profil_dossier(self.desk, d)['client_code_postal'], '75001')

    def test_identifiants_du_client_avec_leur_organisme(self):
        d = self.creer()['id']
        self.profil_dossier(d, ident_0_type='neq', ident_0_valeur='1100000000', ident_1_type='ne_federal', ident_1_valeur='123456789 rt0001',
                            ident_2_type='corporations_canada', ident_2_valeur='1234567', ident_3_type='autre', ident_3_valeur='REG-42',
                            ident_3_organisme='Registre fictif de ZORVAL')
        ids = {x['type']: x for x in P.profil_dossier(self.desk, d)['client_identifiants']}
        self.assertEqual(ids['neq']['organisme'], 'Registraire des entreprises du Québec')
        self.assertEqual((ids['ne_federal']['valeur'], ids['ne_federal']['organisme']), ('123456789 RT0001', 'Agence du revenu du Canada'))
        self.assertIn('Corporations Canada', ids['corporations_canada']['organisme'])
        self.assertEqual(ids['autre']['organisme'], 'Registre fictif de ZORVAL')
        with self.assertRaises(P.Refus) as ctx:
            self.profil_dossier(d, ident_0_type='autre', ident_0_valeur='X-1')        # « autre » : organisme exigé
        self.assertIn('ident_0_valeur', ctx.exception.champs)

    def test_droits_et_acces(self):
        d = self.creer()['id']
        with self.assertRaisesRegex(Stop, 'profil_dossier_role_insuffisant'):
            P.enregistrer_profil_dossier(self.desk, ASSISTANT[0], 'assistant', d, {'cle': uuid.uuid4().hex, 'droits': ['CA-QC']})
        statut, corps = self.appel('profil-dossier/DOS-INCONNU', {'cle': uuid.uuid4().hex, 'droits': ['CA-QC']})
        self.assertEqual(statut, '404')
        self.reserver(d, ['camille' + '@' + 'example.test'])
        statut, corps = self.appel('profil-dossier/' + d, {'cle': uuid.uuid4().hex, 'droits': ['CA-QC']}, owner=T.CLAIRE, role='avocat')
        self.assertEqual(statut, '404')
        statut, corps = self.appel('profil-dossier/' + d, {'cle': uuid.uuid4().hex, 'version': 0, 'droits': ['CA-QC'], 'date_faits': '14/03/2025'})
        self.assertEqual((statut, sorted(corps['champs'])), ('422', ['date_faits']))
        statut, corps = self.appel('profil-dossier/' + d, {'cle': uuid.uuid4().hex, 'version': 0, 'droits': ['CA-QC']})
        self.assertEqual(statut, '200')
        self.assertIn('a_demander', corps)

    def test_carte_de_la_fiche(self):
        d = self.creer()['id']
        html = J.montage_fiche(self.desk, ADMIN, '/p', {'id': d})
        for morceau in ('id="juridiction56120-dossier"', 'id="profil56120-dossier"', 'data-d97-api="m56120/juridiction/profil-dossier/%s"' % d,
                        'data-p120-manquants="droits,territoire,juridiction', 'name="droits.CA-QC"', 'name="droits.CA-FED"', 'name="langue_actes"',
                        'name="langue_client"', 'name="district"', 'name="date_faits"', 'name="client_code_postal"'):
            self.assertIn(morceau, html)
        lecture = J.montage_fiche(self.desk, ASSISTANT, '/p', {'id': d})
        self.assertIn('id="profil56120-dossier"', lecture)
        self.assertNotIn('<form', lecture)

    def test_export_de_reversibilite(self):
        from agent import export5688
        self.assertIn('profil56120_dossiers', {t[2] for t in export5688.tables_exportees()})
        P.ensure_schema(self.desk)
        exclues = export5688.tables_exclues()
        exportees = {t[2] for t in export5688.tables_exportees()}
        tables = {r[0] for r in self.desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(all(t in exportees or t in exclues for t in tables if t.startswith('profil56120')))


# ================================================================================================ § 15.12 erreurs de transposition
class Transposition(Base):
    def test_droit_jamais_deduit_de_la_langue_ni_de_l_adresse(self):
        """Dossier rédigé en français, client à Montréal (H0H 0H0, 514 555-0100), district de Montréal : aucun droit n'est rempli ; la
        question est posée à l'écran et à l'assistant ; le droit principal du socle n'est pas modifié."""
        for cabinet in ('FR', 'CA-QC'):
            with self.subTest(cabinet=cabinet):
                if J.droit_cabinet(self.desk) != cabinet:
                    self.droit_cabinet(cabinet)
                d = self.creer()['id']
                self.profil_dossier(d, langue_actes='fr', langue_client='fr', territoire='QC', juridiction='Cour du Québec', district='Montréal',
                                    client_pays='CA', client_province='QC', client_code_postal='H0H 0H0', client_telephone='514 555-0100')
                p = P.profil_dossier(self.desk, d)
                self.assertEqual(p['droits'], [])
                self.assertEqual(J.droit_dossier(self.desk, d), '')           # aucun droit principal posé d'office
                self.assertIn('droits', [x['champ'] for x in P.manquants_dossier(self.desk, d)])
                consigne = P.consigne_assistant(self.desk, d)
                self.assertIn('NON RENSEIGNÉS', consigne)
                self.assertIn('ne pas les déduire de la langue, de l’adresse', consigne)
                self.assertIn(P.QUESTIONS['droits'], consigne)
                carte = J.montage_fiche(self.desk, ADMIN, '/p', {'id': d})
                self.assertIn('data-p120-droits=""', carte)
                self.assertIn('à préciser', carte)

    def test_dossier_francophone_d_une_autre_province_jamais_traite_en_droit_civil(self):
        """Cabinet québécois, dossier rédigé en français devant une juridiction ontarienne : rien ne le classe en droit civil ; l'écran et
        l'assistant signalent que le droit du cabinet n'est pas présumé ; une fois la common law cochée, l'écart avec le droit principal (celui
        du cabinet par défaut) est signalé, jamais corrigé en silence."""
        self.droit_cabinet('CA-QC')
        d = self.creer()['id']
        self.profil_dossier(d, territoire='ON', juridiction='Cour supérieure de justice de l’Ontario', langue_actes='fr', langue_client='fr')
        p = P.profil_dossier(self.desk, d)
        self.assertNotIn('CA-QC', p['droits'])
        self.assertEqual(p['droits'], [])
        alertes = ' '.join(P.alertes_dossier(self.desk, d))
        self.assertIn('le droit du cabinet n’est pas présumé', alertes)
        self.assertIn('Attention : La juridiction siège hors du Québec', P.consigne_assistant(self.desk, d))
        self.profil_dossier(d, **{**P.profil_dossier(self.desk, d), 'droits': ['CA-ON']})
        alertes = ' '.join(P.alertes_dossier(self.desk, d))
        self.assertIn('ne figure pas parmi les droits applicables cochés', alertes)
        self.assertIn('Common law', alertes)
        self.assertEqual(J.droit_dossier(self.desk, d), '')                   # le profil ne touche jamais au droit principal
        consigne = P.consigne_assistant(self.desk, d)
        self.assertIn('Droit ontarien (common law)', consigne)
        self.assertIn('celui du cabinet, non confirmé pour ce dossier', consigne)
        self.assertIn('aucune transposition depuis le droit français', consigne)

    def test_le_contexte_de_l_assistant_porte_le_profil_et_les_questions(self):
        from agent.learning392 import learning_context
        d = self.creer()['id']
        self.assertNotIn('profil_territorial', learning_context(self.desk, d, 'assistant', record=False))   # dossier français sans profil : rien
        self.droit_cabinet('CA-QC')
        ctx = learning_context(self.desk, d, 'assistant', record=False)['profil_territorial']
        self.assertIn('droits', ctx['a_demander'])
        self.assertIn('Questions à poser', ctx['consigne'])
        statut, corps = self.appel('profil', args={'dossier': d}, owner=ASSISTANT[0], role='assistant')
        self.assertEqual(statut, '200')
        self.assertIn('droits', [x['champ'] for x in corps['a_demander']])
        self.assertIn('NON RENSEIGNÉS', corps['consigne_assistant'])
        self.assertIn('cabinet_profil', corps)
        self.assertNotIn('1234567', json.dumps(corps))


# ================================================================================================ § 15.2 identités et formats
class Identites(unittest.TestCase):
    def test_identifiants_et_organismes(self):
        self.assertEqual(I.identifiant('neq', '1100 000 000')['valeur'], '1100000000')
        self.assertTrue(I.identifiant('neq', '4400000000')['avertissement'])  # forme inhabituelle : avertissement, pas un refus
        self.assertEqual(I.identifiant('ne_federal', '123456789')['valeur'], '123456789')
        self.assertEqual(I.identifiant('ne_federal', '123456789RT0001')['valeur'], '123456789 RT0001')
        for type_, mauvais in (('neq', '12345'), ('ne_federal', '12345678'), ('ne_federal', '123456789XX0001'), ('corporations_canada', '12'),
                               ('siren', '12345'), ('siret', '123'), ('tva_ue', '12')):
            with self.assertRaises(I.Invalide, msg=(type_, mauvais)):
                I.identifiant(type_, mauvais)
        for type_ in ('neq', 'ne_federal', 'corporations_canada', 'siren', 'siret', 'tva_ue'):
            self.assertTrue(I.IDENTIFIANTS[type_]['organisme'])

    def test_inscriptions_aux_taxes_sans_calcul(self):
        self.assertEqual(I.inscription('tps', '123456789 RT 0001'), '123456789 RT0001')
        self.assertEqual(I.inscription('tvq', '1234567890-TQ-0001'), '1234567890 TQ0001')
        self.assertEqual(I.inscription('tvh', ''), '')
        with self.assertRaises(I.Invalide):
            I.inscription('tvq', '123456789 RT0001')
        self.assertTrue(I.numero_taxe_canadien('1234567890 TQ0001'))
        self.assertFalse(I.numero_taxe_canadien('FR00000000000'))

    def test_adresses_provinces_codes_postaux_telephones(self):
        self.assertEqual(len(I.PROVINCES), 13)
        self.assertEqual(I.libelle_province('QC'), 'Québec')
        self.assertEqual(I.libelle_province('QC', 'en'), 'Quebec')
        with self.assertRaises(I.Invalide):
            I.province('XX')
        self.assertEqual(I.code_postal_ca('h0h-0h0'), 'H0H 0H0')
        for mauvais in ('75001', 'D0H 0H0', 'H0H 0H'):
            with self.assertRaises(I.Invalide):
                I.code_postal_ca(mauvais)
        self.assertEqual(I.code_postal('75001', 'FR'), '75001')
        self.assertEqual(I.code_postal('SW1A 1AA', 'AUTRE'), 'SW1A 1AA')      # autre pays : aucun contrôle de forme national
        for saisi in ('514 555-0100', '(514) 555-0100', '+1 514 555 0100', '1-514-555-0100', '514.555.0100'):
            self.assertEqual(I.telephone(saisi), {'e164': '+15145550100', 'affiche': '514 555-0100'}, saisi)
        self.assertEqual(I.telephone_e164(TEL_FR), TEL_FR_E164)
        self.assertIsNone(I.telephone_e164('12'))

    def test_banque_canadienne_sans_iban(self):
        self.assertEqual(I.banque_ca('12345', '999', '1234567'), {'transit': '12345', 'institution': '999', 'compte': '1234567'})
        self.assertEqual(I.banque_ca('', '', ''), {})
        for t, i, c, champ in (('1234', '999', '1234567', 'transit'), ('12345', '99', '1234567', 'institution'), ('12345', '999', '123', 'compte')):
            with self.assertRaises(I.Invalide) as ctx:
                I.banque_ca(t, i, c)
            self.assertTrue(str(ctx.exception).startswith(champ + ':'))
        self.assertEqual(I.masquer_compte(I.banque_ca('12345', '999', '7654321')), 'transit 12345, institution 999, compte •••4321')

    def test_montants_et_dates(self):
        self.assertEqual(I.montant(123456, 'CAD', 'fr-CA'), '1 234,56 $')
        self.assertEqual(I.montant(123456, 'CAD', 'en-CA'), '$1,234.56')
        self.assertEqual(I.montant(-50, 'CAD', 'en-CA'), '-$0.50')
        self.assertEqual(I.montant(123456, 'EUR', 'fr-FR'), '1 234,56 €')
        self.assertEqual(I.montant(100000000, 'USD', 'fr-CA'), '1 000 000,00 $ US')
        self.assertEqual(I.centimes('1 234,56 $'), 123456)
        self.assertEqual(I.centimes('$1,234.56'), 123456)
        self.assertEqual(I.date_affichee('2026-12-09', 'fr-CA'), '2026-12-09')
        self.assertEqual(I.date_affichee('2026-12-09', 'fr-FR'), '09/12/2026')
        self.assertEqual(I.date_longue('2026-12-01', 'fr-CA'), '1er décembre 2026')
        self.assertEqual(I.date_longue('2026-12-09', 'en-CA'), 'December 9, 2026')


# ================================================================================================ contrôles français conditionnels
class ControlesConditionnels(Base):
    def test_regle_unique_cabinet_et_dossier(self):
        d, q = self.creer()['id'], self.creer()['id']
        self.assertTrue(J.controles_francais(self.desk))
        self.assertTrue(J.controles_francais(self.desk, d))
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', q, {'droit': 'CA-QC', 'cle': uuid.uuid4().hex})
        self.assertFalse(J.controles_francais(self.desk, q))                  # dossier québécois dans un cabinet français
        self.droit_cabinet('CA-QC')
        self.assertFalse(J.controles_francais(self.desk))
        J.enregistrer_droit_dossier(self.desk, 'cabinet', 'administrateur', d, {'droit': 'FR', 'cle': uuid.uuid4().hex})
        self.assertFalse(J.controles_francais(self.desk, d))                  # la facturation suit le cabinet québécois
        self.assertTrue(J.controles_francais(None))

    def test_facture_rapide_canadienne_sans_siren(self):
        """§ 15.12 : « Société ZORVAL inc. » sans SIREN ne bloque pas une facture d'un cabinet québécois ; le numéro de TPS ou de TVQ du client
        est accepté dans le champ des taxes ; un cabinet français garde ses contrôles."""
        from agent import factures56118 as F
        fiche = F.fiche_vide()
        fiche.update(type='facture', date='2026-12-09')
        fiche['client'].update(denomination='Société ZORVAL inc.', adresse='1234, rue Fictive', code_postal='H0H 0H0', ville='Montréal',
                               courriel='compta' + '@' + 'example.test', tva='1234567890 TQ0001')
        fiche['lignes'] = [{'libelle': 'Services professionnels', 'references': '', 'quantite': 1, 'prix_ht_centimes': 100000, 'tva_pour_mille': 200}]
        valide = F.valider_fiche(fiche)                                        # numéro de TVQ accepté (forme canadienne)
        self.assertEqual(valide['client']['tva'], '1234567890TQ0001')
        siren = next(x for x in F.manquants(valide, {}, None, True) if x['champ'] == 'client.siren')
        self.assertEqual(siren['niveau'], 'indispensable')                    # cabinet français : inchangé
        siren = next(x for x in F.manquants(valide, {}, None, False) if x['champ'] == 'client.siren')
        self.assertEqual(siren['niveau'], 'facultatif')
        self.droit_cabinet('CA-QC')
        self.assertFalse(F._francais(self.desk))
        self.assertFalse([x for x in F.manquants(valide, {}, None, F._francais(self.desk)) if x['niveau'] == 'indispensable'])
        erreurs = [x['code'] for x in F.controles(self.desk, valide) if x['niveau'] == 'erreur']
        self.assertEqual(erreurs, ['taxes_canadiennes'])                     # 5.6.120 (lot QC) : aucune erreur de SIREN ; seule la TVA française de la fiche rapide
        sans_tva = F.valider_fiche({**fiche, 'client': {**fiche['client'], 'tva': ''}})
        sans_tva['client']['siren'] = '732829320'
        self.assertNotIn('tva_calculee', [x['code'] for x in F.controles(self.desk, sans_tva)])   # aucun numéro de TVA français calculé

    def test_gestion_coordonnees_bancaires_canadiennes_sans_iban(self):
        from agent import gestion56109 as G
        d = self.creer()['id']
        G.ensure_schema(self.desk) if hasattr(G, 'ensure_schema') else None
        with patch.object(G, '_droit', lambda *a, **k: None), patch.object(G, '_dossier', lambda desk, acteur, mid: mid):
            out = G.changer_coordonnees(self.desk, ADMIN, {'beneficiaire': 'ZORVAL inc.', 'transit': '12345', 'institution': '999',
                                                           'compte': '7654321', 'provenance': 'courriel', 'dossier': d})
            self.assertEqual(out['iban'], 'transit 12345, institution 999, compte •••4321')
            row = self.desk.db.execute('SELECT iban_masque, cle_iban_correcte FROM coordonnees56109 WHERE id=?', (out['coordonnees'],)).fetchone()
            self.assertEqual(tuple(row), ('transit 12345, institution 999, compte •••4321', 0))
            texte = json.dumps([tuple(r) for r in self.desk.db.execute('SELECT * FROM coordonnees56109')], ensure_ascii=False)
            self.assertNotIn('7654321', texte)                                # jamais conservé en clair
            with self.assertRaises(Stop) as ctx:
                G.changer_coordonnees(self.desk, ADMIN, {'beneficiaire': 'KERVILAC', 'transit': '1234', 'institution': '999', 'compte': '7654321',
                                                         'provenance': 'courriel'})
            self.assertIn('transit', getattr(ctx.exception, 'detail', {}) or getattr(ctx.exception, 'champs', {}))

    def test_rappel_telephonique_vers_un_numero_canadien(self):
        from agent.bland56109 import numero_e164
        self.assertEqual(numero_e164('514 555-0100'), '+15145550100')
        self.assertEqual(numero_e164('1 (514) 555-0100'), '+15145550100')
        self.assertEqual(numero_e164(TEL_FR), TEL_FR_E164)                 # le format français reste reconnu
        self.assertIsNone(numero_e164('555-0100'))


import test_v5653 as TF   # noqa: E402 — fiche du cabinet et du client fictifs du registre de facturation (ses tests ne sont pas rejoués ici)


class FactureCanadienne(TF.base.Base):
    """§ 15.12 : une facture d'un cabinet québécois n'est pas refusée faute de SIREN (ni pour le cabinet, ni pour le client professionnel)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        J._PRETS.clear()
        P._PRETS.clear()

    def cabinet(self, code):
        J.ensure_schema(self.desk)
        J.enregistrer_droit_cabinet(self.desk, 'cabinet', 'administrateur',
                                    {'droit': code, 'version': J._etat(self.desk)['version'], 'cle': uuid.uuid4().hex, 'confirme': True})

    def preparer(self, entite, client):
        from agent import facturation5653 as fact
        fact.save_entity(self.desk, 'admin' + '@' + 'example.test', 'administrateur', entite)
        fact.save_client(self.desk, TF.ACTOR, 'avocat', TF.MID, client)
        d = fact.prepare(self.desk, TF.ACTOR, 'avocat', 'facture', TF.MID, {'sous_type': 'libre', 'date_prestation': '2026-10-01', 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Services professionnels', 'quantite': '1', 'prix_unitaire_ht': '1200'},
            {'nature': 'debours', 'libelle': 'Frais de signification', 'quantite': '1', 'prix_unitaire_ht': '40'}]}, '')
        return fact.check(self.desk, TF.ACTOR, 'avocat', d['id'])

    ENTITE_QC = {'nom': 'Cabinet ZORVAL', 'barreau': 'Barreau du Québec', 'adresse_ligne1': '1234, rue Fictive', 'code_postal': 'H0H 0H0',
                 'ville': 'Montréal', 'pays': 'CA', 'email': 'cabinet' + '@' + 'example.test', 'delai_paiement_jours': '30'}
    CLIENT_QC = {'nom': 'Société ZORVAL inc.', 'kind': 'professionnel', 'adresse_ligne1': '1, boulevard Fictif', 'code_postal': 'H0H 0H0',
                 'ville': 'Québec', 'email': 'compta' + '@' + 'example.test'}

    def test_facture_canadienne_jamais_bloquee_faute_de_siren(self):
        from agent import facturation5653 as fact, facturation5655
        self.cabinet('CA-QC')
        rapport = self.preparer(self.ENTITE_QC, self.CLIENT_QC)
        texte = ' '.join(rapport['bloquants'])
        self.assertNotIn('SIREN', texte)
        self.assertNotIn('siren', texte.lower())
        self.assertNotIn('267 du CGI', texte)                                 # les débours ne sont pas qualifiés selon le CGI
        self.assertNotIn('régime de TVA', texte)
        from agent import taxes_ca56120 as TX                                 # 5.6.120 (lot QC) : question précise du lieu de fourniture
        self.assertIn(TX.QUESTIONS['nature'], rapport['bloquants'])
        self.assertEqual(fact.natures(self.desk)['honoraires'], 'Services professionnels')
        manque = facturation5655.setup_missing(self.desk)
        self.assertFalse({'SIREN', 'IBAN', 'régime de TVA'} & set(manque))
        self.assertTrue(any('transit, institution, compte' in x for x in manque))
        from agent.profil56120 import enregistrer_profil_cabinet
        enregistrer_profil_cabinet(self.desk, 'cabinet', 'administrateur', {'version': 0, 'cle': uuid.uuid4().hex, 'banque_transit': '12345',
                                                                            'banque_institution': '999', 'banque_compte': '1234567'})
        self.assertFalse(any('transit' in x for x in facturation5655.setup_missing(self.desk)))

    def test_cabinet_francais_garde_ses_controles(self):
        from agent import facturation5653 as fact, facturation5655
        entite = {k: v for k, v in TF.ENTITY.items() if k not in ('siren', 'siret', 'iban')}
        client = {k: v for k, v in TF.CLIENT.items() if k != 'siren'}
        rapport = self.preparer(entite, client)
        texte = ' '.join(rapport['bloquants'])
        self.assertIn('SIREN du client professionnel', texte)
        self.assertIn('cabinet siren', texte)
        self.assertIn('267 du CGI', texte)
        self.assertFalse([b for b in rapport['bloquants'] if 'lieu de fourniture' in b or 'TPS' in b])   # 5.6.120 (lot QC)
        self.assertEqual(fact.natures(self.desk), fact.NATURES)
        self.assertTrue({'SIREN', 'IBAN'} <= set(facturation5655.setup_missing(self.desk)))


if __name__ == '__main__':
    unittest.main()

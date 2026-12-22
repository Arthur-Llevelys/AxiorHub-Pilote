"""5.6.129 (lot IN) : intégration à l'existant — export et import (IN1), IA juridiques activées service par service (IN2, décision D3).

Données fictives (SAS EXEMPLE, MARTIN EXEMPLE, domaines example.test) ; aucun réseau : la pseudonymisation, la note du dossier et les
fonctions d'écriture des domaines non autonomes sont remplacées par des doublures.
"""
import copy
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from agent import integrations56129 as I
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
VISIBLES = ([{'id': 'D1', 'client': 'SAS EXEMPLE', 'path': '/Dossiers/D1 - SAS EXEMPLE'}], {'D2'})   # D2 : dossier réservé ou masqué


def bureau():
    tmp = tempfile.mkdtemp(prefix='in129-')
    journal = []
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    d = SimpleNamespace(c={'state_dir': tmp}, db=db, journal=journal, reglages={})
    d.audit = lambda action, detail: journal.append((action, detail))
    d.settings = lambda cle, defaut=None: d.reglages.get(cle, defaut)
    return d


def tables_metier(d):
    from agent import crm5636
    crm5636.schema(d)
    d.db.executescript('''
    CREATE TABLE time500_entries(id TEXT PRIMARY KEY, matter TEXT, day TEXT, minutes INTEGER, rate_cents INTEGER, amount_cents INTEGER,
      label TEXT, origin TEXT, proposal_id TEXT DEFAULT '', validated_at TEXT DEFAULT '', created TEXT DEFAULT '', author TEXT DEFAULT '');
    CREATE TABLE fees500_invoices(id TEXT PRIMARY KEY, matter TEXT, number TEXT, day TEXT, amount_cents INTEGER, origin TEXT,
      external_id TEXT DEFAULT '', note TEXT DEFAULT '', created TEXT DEFAULT '');
    CREATE TABLE b53_documents(id TEXT PRIMARY KEY, kind TEXT, matter TEXT, number TEXT, issue_date TEXT, snapshot_json TEXT, state TEXT);
    ''')
    now = '2026-12-01T10:00:00+00:00'
    for ident, nom, prenom, courriel in (('c1', 'MARTIN', 'Alice', 'alice@example.test'), ('c2', '=CMD|calc', '', ''),
                                         ('c3', 'SECRET', 'Bob', 'bob@example.test')):
        d.db.execute("INSERT INTO contacts5636(id,kind,category,name,first_name,email,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                     (ident, 'personne', 'client', nom, prenom, courriel, now, now))
    d.db.execute("INSERT INTO contact_links5636 VALUES('c3','D2','client',?)", (now,))
    d.db.execute("INSERT INTO time500_entries(id,matter,day,minutes,rate_cents,amount_cents,label,origin,author) VALUES "
                 "('t1','D1','2026-11-02',90,20000,30000,'Rédaction','saisie_manuelle','avocat1'),"
                 "('t2','D2','2026-11-03',60,20000,20000,'Réservé','saisie_manuelle','')")
    d.db.execute("INSERT INTO fees500_invoices(id,matter,number,day,amount_cents,origin) VALUES('f1','D1','F-2026-001','2026-11-30',150000,'manuelle')")
    d.db.execute("INSERT INTO b53_documents VALUES('b1','facture','D1','F-2026-002','2026-12-01',?, 'emis')",
                 (json.dumps({'totaux': {'ht_cents': 100000, 'ttc_cents': 120000}}),))
    d.db.commit()


class Registre(unittest.TestCase):
    def test_logiciels_constats_sources_et_a_verifier(self):
        officiels = ('https://www.secib.septeo.com/', 'https://www.septeo.com/', 'https://www.septeo.legal/', 'https://learn.microsoft.com/',
                     'https://www.jurisoft.fr/', 'docs/INTEGRATIONS.md')
        for cle in ('secib', 'septeo', 'jurisoft'):
            constats = I.LOGICIELS[cle]['constats']
            self.assertTrue(any(not c['confirme'] for c in constats), cle)        # au moins un point resté « [à vérifier] »
            for c in constats:
                if c['confirme']:
                    self.assertTrue(c['source'].startswith(officiels), c)
                else:
                    self.assertTrue(I.libelle(c).endswith(I.A_VERIFIER))
        self.assertIn('Factur-X', ' '.join(c['texte'] for c in I.LOGICIELS['secib']['constats']))

    def test_colonnes_documentees_et_synonymes_coherents(self):
        for d in I.DOMAINES:
            cles = {c for c, _ in I.COLONNES[d]}
            for requis in I.REQUIS[d]:
                self.assertIn(requis, I.ALIAS[d])
            self.assertTrue(set(I.ALIAS[d]) - {'heures', 'note'} <= cles | {'heures', 'note'}, d)
        texte = (ROOT / 'docs' / 'INTEGRATIONS.md').read_text(encoding='utf-8')
        for d in I.DOMAINES:
            for c, _ in I.COLONNES[d]:
                self.assertIn('`%s`' % c, texte, (d, c))

    def test_services_conditions_et_activation_possible(self):
        self.assertEqual(set(I.SERVICES), {'ordalie', 'haiku', 'lexis', 'legora', 'genial', 'hector'})
        for cle, s in I.SERVICES.items():
            c = s['conditions']
            self.assertTrue(c['url'].startswith('https://'), cle)
            self.assertIn(c['statut'], I.STATUTS_CONDITIONS)
            self.assertGreaterEqual(len(c['resume']), 4, cle)
            for p in c['resume']:
                self.assertLess(len(p['texte'].split()), 60)            # paraphrase courte, pas de recopie
        for cle in ('lexis', 'legora', 'genial'):
            self.assertFalse(I.activable(cle)[0], cle)                   # conditions qui excluent l'accès par un logiciel tiers ou une IA
        for cle in ('ordalie', 'haiku', 'hector'):
            self.assertTrue(I.activable(cle)[0], cle)
        self.assertIn('API', I.activable('legora')[1] + I.SERVICES['legora']['connecteur']['texte'])

    def test_conditions_introuvables_non_activable(self):
        services = copy.deepcopy(I.SERVICES)
        services['hector']['conditions']['url'] = ''
        with patch.object(I, 'SERVICES', services):
            ok, raison = I.activable('hector')
        self.assertFalse(ok)
        self.assertIn('conditions d’utilisation à lire [à vérifier]', raison)


class Accords(unittest.TestCase):
    def setUp(self):
        self.d = bureau()

    def test_inactif_par_defaut_puis_accord_puis_retrait(self):
        self.assertFalse(I.autorise(self.d, 'hector'))
        emp = I.empreinte_conditions('hector')
        with self.assertRaises(Stop) as ex:
            I.accepter(self.d, 'avocat1', 'avocat', 'hector', emp, True)
        self.assertEqual(str(ex.exception), 'role_insuffisant')
        for lu in (False, None, 'oui'):
            with self.assertRaises(Stop) as ex:
                I.accepter(self.d, 'admin', 'administrateur', 'hector', emp, lu)
            self.assertEqual(str(ex.exception), 'lecture_requise')
        with self.assertRaises(Stop) as ex:
            I.accepter(self.d, 'admin', 'administrateur', 'hector', 'ancienne', True)
        self.assertEqual(str(ex.exception), 'conditions_changees')
        out = I.accepter(self.d, 'admin', 'administrateur', 'hector', emp, True)
        self.assertTrue(out['actif'])
        self.assertEqual(out['accord']['par'], 'admin')
        self.assertTrue(I.autorise(self.d, 'hector'))
        self.assertFalse(I.autorise(self.d, 'haiku'))                    # service par service
        I.retirer(self.d, 'admin', 'administrateur', 'hector')
        self.assertFalse(I.autorise(self.d, 'hector'))
        actions = [a for a, _ in self.d.journal]
        self.assertIn('integrations56129_accord', actions)
        self.assertIn('integrations56129_retrait', actions)

    def test_service_non_activable_refuse(self):
        with self.assertRaises(Stop) as ex:
            I.accepter(self.d, 'admin', 'administrateur', 'lexis', I.empreinte_conditions('lexis'), True)
        self.assertEqual(str(ex.exception), 'non_activable')

    def test_resume_modifie_fait_tomber_l_accord(self):
        I.accepter(self.d, 'admin', 'administrateur', 'ordalie', I.empreinte_conditions('ordalie'), True)
        services = copy.deepcopy(I.SERVICES)
        services['ordalie']['conditions']['version'] = 'CGU modifiées'
        with patch.object(I, 'SERVICES', services):
            self.assertFalse(I.autorise(self.d, 'ordalie'))
            self.assertFalse(I.etat_service(self.d, 'ordalie')['accord']['a_jour'])


class Preparer(unittest.TestCase):
    def setUp(self):
        self.d = bureau()
        I.accepter(self.d, 'admin', 'administrateur', 'haiku', I.empreinte_conditions('haiku'), True)
        self.pseudo = patch.object(I, 'pseudonymiser', lambda desk, t, dossier='': (t.replace('MARTIN EXEMPLE', '[PERSONNE_1]'),
                                                                                    [{'jeton': '[PERSONNE_1]', 'original': 'MARTIN EXEMPLE'}]))
        self.dossier = patch.object(I, 'controle_dossier', lambda desk, par, role, dossier: str(dossier))
        self.pseudo.start()
        self.dossier.start()
        self.addCleanup(self.pseudo.stop)
        self.addCleanup(self.dossier.stop)

    def test_preparation_pseudonymisee_sans_envoi(self):
        out = I.preparer(self.d, 'avocat1', 'avocat', 'haiku', 'Délai d’appel pour MARTIN EXEMPLE ?', 'D1')
        self.assertNotIn('MARTIN EXEMPLE', out['texte_envoye'])
        self.assertIn('[PERSONNE_1]', out['texte_envoye'])
        self.assertEqual(out['etat'], 'a_autoriser')
        self.assertEqual(out['origine'], 'https://app.haiku.fr')
        self.assertTrue(any('mot de passe' in c for c in out['consignes']))
        self.assertTrue(any('CAPTCHA' in c for c in out['consignes']))
        journal = self.d.db.execute("SELECT details FROM integrations56129_journal WHERE action='preparer'").fetchone()[0]
        self.assertNotIn('MARTIN', journal)                              # journal sans contenu

    def test_refus_service_inactif_role_arret_urgence(self):
        with self.assertRaises(Stop) as ex:
            I.preparer(self.d, 'avocat1', 'avocat', 'hector', 'Question test', '')
        self.assertEqual(str(ex.exception), 'service_inactif')
        with self.assertRaises(Stop) as ex:
            I.preparer(self.d, 'x', 'assistant', 'haiku', 'Question test', '')
        self.assertEqual(str(ex.exception), 'role_insuffisant')
        self.d.reglages['pilotage124:arret'] = {'actif': True}
        with self.assertRaises(Stop) as ex:
            I.preparer(self.d, 'avocat1', 'avocat', 'haiku', 'Question test', '')
        self.assertEqual(str(ex.exception), 'arret_urgence')

    def test_arret_illisible_vaut_arret(self):
        with patch('agent.pilotage56124.arret', side_effect=RuntimeError('base')):
            self.assertTrue(I.arret_enclenche(self.d))

    def test_pseudonymisation_en_echec_rien_n_est_prepare(self):
        with patch.object(I, 'pseudonymiser', side_effect=RuntimeError('x')):
            with self.assertRaises(Stop) as ex:
                I.preparer(self.d, 'avocat1', 'avocat', 'haiku', 'Question test', '')
        self.assertEqual(str(ex.exception), 'pseudonymisation_impossible')

    def test_rapporter_range_la_reponse_noms_retablis(self):
        notes = []
        with patch.object(I, 'deposer_note', lambda desk, par, role, titre, texte, dossier: notes.append((titre, texte, dossier)) or {'id': 1}):
            I.rapporter(self.d, 'avocat1', 'avocat', 'haiku', 'D1', 'Pour [PERSONNE_1], le délai est d’un mois.',
                        [{'jeton': '[PERSONNE_1]', 'original': 'MARTIN EXEMPLE'}])
        titre, texte, dossier = notes[0]
        self.assertEqual(dossier, 'D1')
        self.assertIn('à relire', titre)
        self.assertIn('MARTIN EXEMPLE', texte)
        with self.assertRaises(Stop):
            I.rapporter(self.d, 'avocat1', 'avocat', 'haiku', '', 'Réponse', None)

    def test_controle_dossier_reserve(self):
        self.dossier.stop()
        with patch('agent.acces5697.masques', return_value=set()), \
                patch('agent.common.load_matters', return_value=[{'id': 'D2'}]), \
                patch('agent.membres5650.load', return_value={'reserves': {'D2': ['admin']}}):
            with self.assertRaises(Stop) as ex:
                I.controle_dossier(self.d, 'admin', 'administrateur', 'D2')
        self.assertEqual(str(ex.exception), 'dossier_reserve')
        self.dossier.start()


class Export(unittest.TestCase):
    def setUp(self):
        self.d = bureau()
        tables_metier(self.d)
        p = patch.object(I, '_dossiers_visibles', lambda desk: VISIBLES)
        p.start()
        self.addCleanup(p.stop)

    def lire(self, octets):
        self.assertTrue(octets.startswith(b'\xef\xbb\xbf'))
        texte = octets.decode('utf-8-sig')
        self.assertIn('\r\n', texte)
        return [l.split(';') for l in texte.strip().split('\r\n')]

    def test_contacts_reserve_exclu_et_formule_neutralisee(self):
        nom, corps, kind = I.exporter(self.d, 'admin', 'secib', 'contacts')
        lignes = self.lire(corps)
        self.assertEqual(lignes[0], [c for c, _ in I.COLONNES['contacts']])
        brut = corps.decode('utf-8-sig')
        self.assertIn('MARTIN', brut)
        self.assertNotIn('SECRET', brut)                                  # relié au dossier réservé D2
        self.assertIn("'=CMD|calc", brut)
        self.assertTrue(nom.startswith('contacts-secib-') and kind.startswith('text/csv'))

    def test_temps_et_factures(self):
        temps = self.lire(I.exporter(self.d, 'admin', 'septeo', 'temps')[1])
        self.assertEqual(len(temps), 2)                                   # D2 exclu
        self.assertEqual(temps[1][:5], ['D1', '2026-11-02', '90', '200,00', '300,00'])
        fact = I.exporter(self.d, 'admin', 'jurisoft', 'factures')[1].decode('utf-8-sig')
        self.assertIn('F-2026-001;2026-11-30;1500,00', fact)
        self.assertIn('F-2026-002;2026-12-01;1000,00;1200,00', fact)

    def test_zip_complet_avec_manifeste_et_lisezmoi(self):
        nom, corps, kind = I.exporter(self.d, 'admin', 'secib', 'tout')
        self.assertEqual(kind, 'application/zip')
        with zipfile.ZipFile(io.BytesIO(corps)) as z:
            noms = set(z.namelist())
            self.assertEqual(noms, {'dossiers.csv', 'contacts.csv', 'temps.csv', 'factures.csv', 'LISEZMOI.txt', 'MANIFEST.json'})
            man = json.loads(z.read('MANIFEST.json'))
            import hashlib
            for n, info in man['fichiers'].items():
                self.assertEqual(hashlib.sha256(z.read(n)).hexdigest(), info['sha256'])
            lis = z.read('LISEZMOI.txt').decode('utf-8-sig')
            self.assertIn('[à vérifier]', lis)
            self.assertIn('point-virgule', lis)
        journal = self.d.db.execute("SELECT details FROM integrations56129_journal WHERE action='export'").fetchone()[0]
        self.assertNotIn('MARTIN', journal)

    def test_modele_et_domaine_inconnu(self):
        self.assertEqual(I.modele('temps').decode('utf-8-sig').strip(), ';'.join(c for c, _ in I.COLONNES['temps']))
        with self.assertRaises(Stop):
            I.exporter(self.d, 'admin', 'secib', 'agenda')
        with self.assertRaises(Stop):
            I.exporter(self.d, 'admin', 'inconnu', 'tout')


class LectureCsv(unittest.TestCase):
    def test_synonymes_separateur_et_encodage(self):
        texte = I.decoder('Nom,Prénom,E-mail,Société,Colonne libre\r\nDUPONT,Émile,emile@example.test,SAS EXEMPLE,x\r\n'.encode('cp1252'))
        reconnues, lignes, ignorees = I.lire_csv(texte, 'contacts')
        self.assertEqual(set(reconnues), {'nom', 'prenom', 'courriel', 'societe'})
        self.assertEqual(ignorees, ['Colonne libre'])
        self.assertEqual(lignes[0][1]['prenom'], 'Émile')
        with self.assertRaises(Stop) as ex:
            I.lire_csv('a;b\n1;2\n', 'contacts')
        self.assertEqual(str(ex.exception), 'entetes_inconnus')
        with self.assertRaises(Stop):
            I.lire_csv('   ', 'temps')

    def test_valeurs(self):
        self.assertEqual(I._jour('02/11/2026'), '2026-11-02')
        self.assertIsNone(I._jour('31/02/2026'))
        self.assertEqual(I._centimes('1 234,56 €'), 123456)
        self.assertEqual(I._centimes('1,234.50'), 123450)
        self.assertIsNone(I._centimes('abc'))
        self.assertEqual(I._minutes({'heures': '1:30'}), 90)
        self.assertEqual(I._minutes({'heures': '1,5'}), 90)
        self.assertEqual(I._minutes({'minutes': '45'}), 45)


class Import(unittest.TestCase):
    def setUp(self):
        self.d = bureau()
        tables_metier(self.d)
        p = patch('agent.crm5636.load_matters', return_value=[])            # fiche relue après écriture : registre vide dans l'essai
        p.start()
        self.addCleanup(p.stop)
        for cible, valeur in (('_dossiers_visibles', lambda desk: VISIBLES),
                              ('_titres_existants', lambda desk: {'d1': I._plier('D1 - SAS EXEMPLE'), 'd2': 'reserve'})):
            p = patch.object(I, cible, valeur)
            p.start()
            self.addCleanup(p.stop)

    CONTACTS = ('nom;prenom;courriel;categorie\r\nMARTIN;Alice;alice@example.test;client\r\nAUTRE;Nom;alice@example.test;client\r\n'
                'NOUVEAU;Paul;paul@example.test;confrere\r\nNOUVEAU;Paul;paul@example.test;confrere\r\nINVALIDE;;pas-une-adresse;client\r\n'
                ';;;\r\n')

    def test_apercu_sans_ecriture(self):
        avant = self.d.db.execute('SELECT count(*) FROM contacts5636').fetchone()[0]
        a = I.apercu(self.d, 'admin', 'secib', 'contacts', self.CONTACTS)
        self.assertEqual(a['compte'], {'nouveau': 1, 'doublon': 2, 'conflit': 1, 'refuse': 1})
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM contacts5636').fetchone()[0], avant)
        self.assertIn('Rien n’a été écrit', a['message'])
        self.assertIn('conflit', a['text'])

    def test_import_exige_l_apercu_puis_n_ecrit_que_les_nouvelles(self):
        with self.assertRaises(Stop) as ex:
            I.importer(self.d, 'admin', 'administrateur', 'secib', 'contacts', self.CONTACTS)
        self.assertEqual(str(ex.exception), 'apercu_requis')
        I.apercu(self.d, 'admin', 'secib', 'contacts', self.CONTACTS)
        with self.assertRaises(Stop):                                     # une autre personne n'importe pas sur l'aperçu d'autrui
            I.importer(self.d, 'autre', 'administrateur', 'secib', 'contacts', self.CONTACTS)
        out = I.importer(self.d, 'admin', 'administrateur', 'secib', 'contacts', self.CONTACTS)
        self.assertEqual(out['compte']['ajoutes'], 1)
        rows = self.d.db.execute('SELECT name, email, source FROM contacts5636 ORDER BY name').fetchall()
        self.assertEqual([tuple(r) for r in rows if r[0] == 'NOUVEAU'], [('NOUVEAU', 'paul@example.test', 'import_secib')])
        self.assertEqual(self.d.db.execute("SELECT name FROM contacts5636 WHERE email='alice@example.test'").fetchone()[0], 'MARTIN')
        with self.assertRaises(Stop) as ex:                               # aperçu consommé : un second import en exige un nouveau
            I.importer(self.d, 'admin', 'administrateur', 'secib', 'contacts', self.CONTACTS)
        self.assertIn(str(ex.exception), ('apercu_requis', 'apercu_change'))

    def test_donnees_changees_depuis_l_apercu(self):
        I.apercu(self.d, 'admin', 'secib', 'contacts', self.CONTACTS)
        self.d.db.execute("INSERT INTO contacts5636(id,kind,category,name,first_name,email,created,updated) VALUES "
                          "('c9','personne','confrere','NOUVEAU','Paul','paul@example.test','x','x')")
        with self.assertRaises(Stop) as ex:
            I.importer(self.d, 'admin', 'administrateur', 'secib', 'contacts', self.CONTACTS)
        self.assertEqual(str(ex.exception), 'apercu_change')

    def test_apercu_perime(self):
        I.apercu(self.d, 'admin', 'secib', 'contacts', self.CONTACTS)
        plus_tard = I._maintenant() + I.APERCU_VALIDE + I.timedelta(minutes=1)
        with patch.object(I, '_maintenant', lambda: plus_tard):
            with self.assertRaises(Stop):
                I.importer(self.d, 'admin', 'administrateur', 'secib', 'contacts', self.CONTACTS)

    def test_temps_et_factures_par_les_fonctions_existantes(self):
        ecrits = []
        ecrire = lambda desk, par, role, logiciel, n, cle: ecrits.append(dict(n)) or {}   # noqa: E731
        temps = ('Dossier;Date;Durée;Libellé;Intervenant\r\nD1;02/11/2026;1:30;Rédaction;avocat1\r\nD1;2026-11-05;0:45;Appel;\r\n'
                 'D2;2026-11-05;1:00;Réservé;\r\nD1;2026-13-01;1:00;Date fausse;\r\n')
        factures = ('dossier;numero;date;montant_ht\r\nD1;F-2026-001;2026-11-30;1500,00\r\nD1;F-2026-002;2026-12-01;999,00\r\n'
                    'D1;F-2026-010;2026-12-10;250,50\r\nD1;F-2026-011;2026-12-10;0\r\n')
        with patch.dict(I.ECRIVAINS, {'temps': ecrire, 'factures': ecrire}):
            a = I.apercu(self.d, 'admin', 'septeo', 'temps', temps)
            self.assertEqual(a['compte'], {'nouveau': 1, 'doublon': 1, 'conflit': 0, 'refuse': 2})
            I.importer(self.d, 'admin', 'administrateur', 'septeo', 'temps', temps)
            a = I.apercu(self.d, 'admin', 'septeo', 'factures', factures)
            self.assertEqual(a['compte'], {'nouveau': 1, 'doublon': 1, 'conflit': 1, 'refuse': 1})
            I.importer(self.d, 'admin', 'administrateur', 'septeo', 'factures', factures)
        self.assertEqual(ecrits[0], {'matter': 'D1', 'day': '2026-11-05', 'minutes': 45, 'rate_cents': None, 'label': 'Appel', 'author': ''})
        self.assertEqual(ecrits[1]['number'], 'F-2026-010')
        self.assertEqual(ecrits[1]['amount_cents'], 25050)
        self.assertEqual(len(ecrits), 2)

    def test_dossiers_doublon_conflit_et_refus_de_l_ecriture_rapporte(self):
        appels = []

        def ecrire(desk, par, role, logiciel, n, cle):
            appels.append(n['reference'])
            if n['reference'] == 'D4':
                raise Stop('reference_deja_utilisee')
            return {}
        texte = ('reference;intitule;client\r\nD1;D1 - SAS EXEMPLE;SAS EXEMPLE\r\nD2;Autre intitulé;X\r\nD3;Nouveau dossier;SAS EXEMPLE\r\n'
                 'D4;Course;Y\r\n')
        with patch.dict(I.ECRIVAINS, {'dossiers': ecrire}):
            a = I.apercu(self.d, 'admin', 'generique', 'dossiers', texte)
            self.assertEqual(a['compte'], {'nouveau': 2, 'doublon': 1, 'conflit': 1, 'refuse': 0})
            out = I.importer(self.d, 'admin', 'administrateur', 'generique', 'dossiers', texte)
        self.assertEqual(appels, ['D3', 'D4'])
        self.assertEqual(out['compte']['ajoutes'], 1)
        self.assertEqual(out['refus'][0]['ligne'], 5)

    def test_fichier_depose(self):
        dossier = Path(self.d.c['state_dir']) / I.DOSSIER_DEPOT
        dossier.mkdir()
        (dossier / 'contacts.csv').write_bytes(self.CONTACTS.encode('utf-8-sig'))
        self.assertIn('MARTIN', I._source(self.d, {'fichier': 'contacts.csv'}))
        for nom in ('../desk.sqlite3', 'absent.csv', 'a/b.csv'):
            with self.assertRaises(Stop):
                I._source(self.d, {'fichier': nom})
        with self.assertRaises(Stop) as ex:
            I._source(self.d, {'contenu': 'x' * (I.MAX_CONTENU + 1)})
        self.assertEqual(str(ex.exception), 'fichier_trop_long')


class Ecran(unittest.TestCase):
    def setUp(self):
        self.d = bureau()

    def test_section_par_role(self):
        self.assertEqual(I.section_html(self.d, '/app', 'assistant'), '')
        avocat = I.section_html(self.d, '/app', 'avocat')
        self.assertIn('id="integrations56129"', avocat)
        for absent in ('apercu', 'export?', 'data-api="m56129/integrations/accord"'):
            self.assertNotIn(absent, avocat)
        admin = I.section_html(self.d, '/app', 'administrateur')
        self.assertIn('/app/api440/m56129/integrations/export?logiciel=secib&amp;domaine=tout', admin)
        self.assertIn('data-api="m56129/integrations/apercu"', admin)
        self.assertIn('data-service="hector"', admin)
        self.assertEqual(admin.count('name="lu"'), 3)                    # Ordalie, Haiku, Hector seulement
        self.assertNotIn('type="password"', admin)
        self.assertIn('[à vérifier]', admin)

    def test_droits(self):
        P = I.PREFIXE
        self.assertTrue(I.allowed('avocat', 'GET', P + 'etat'))
        self.assertFalse(I.allowed('assistant', 'GET', P + 'etat'))
        self.assertFalse(I.allowed('avocat', 'GET', P + 'export?logiciel=secib'))
        self.assertTrue(I.allowed('administrateur', 'GET', P + 'export?logiciel=secib'))
        for geste in ('apercu', 'importer', 'accord', 'retrait'):
            self.assertTrue(I.allowed('administrateur', 'POST', P + geste))
            self.assertFalse(I.allowed('avocat', 'POST', P + geste))
        self.assertTrue(I.allowed('avocat', 'POST', P + 'preparer'))
        self.assertFalse(I.allowed('assistant', 'POST', P + 'rapporter'))
        self.assertFalse(I.allowed('administrateur', 'DELETE', P + 'accord'))
        self.assertFalse(I.allowed('administrateur', 'POST', 'm56129/autre/accord'))

    def env(self, role, corps=None, csrf='jeton'):
        b = json.dumps(corps or {}).encode('utf-8')
        return {'HTTP_X_AXIORHUB_USER': 'admin', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'https://axiorhub.test',
                'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(b)), 'wsgi.input': io.BytesIO(b)}

    def test_api(self):
        auth = {'origin': 'https://axiorhub.test', 'csrf': 'jeton'}
        r = I.api(self.env('avocat'), self.d, auth, '/app', I.PREFIXE + 'etat', {}, 'GET')
        self.assertEqual(r['status'], '200 OK')
        self.assertEqual(len(json.loads(r['body'])['services']), 6)
        r = I.api(self.env('avocat'), self.d, auth, '/app', I.PREFIXE + 'export', {'logiciel': 'secib'}, 'GET')
        self.assertEqual(r['status'], '403 Forbidden')
        corps = {'service': 'ordalie', 'empreinte': I.empreinte_conditions('ordalie'), 'lu': True}
        r = I.api(self.env('administrateur', corps, csrf='faux'), self.d, auth, '/app', I.PREFIXE + 'accord', {}, 'POST')
        self.assertEqual(r['status'], '403 Forbidden')
        r = I.api(self.env('administrateur', corps), self.d, auth, '/app', I.PREFIXE + 'accord', {}, 'POST')
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertTrue(I.autorise(self.d, 'ordalie'))
        r = I.api(self.env('administrateur', {'service': 'genial', 'empreinte': 'x', 'lu': True}), self.d, auth, '/app',
                  I.PREFIXE + 'accord', {}, 'POST')
        self.assertEqual(r['status'], '409 Conflict')
        with patch.object(I, '_dossiers_visibles', lambda desk: VISIBLES):
            r = I.api(self.env('administrateur', {'logiciel': 'secib', 'domaine': 'contacts', 'contenu': 'nom\r\nDURAND\r\n'}), self.d, auth,
                      '/app', I.PREFIXE + 'apercu', {}, 'POST')
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertNotIn('_valeurs', json.loads(r['body']))


class Garde(unittest.TestCase):
    def test_aucun_reseau_ni_secret(self):
        source = (ROOT / 'agent' / 'integrations56129.py').read_text(encoding='utf-8')
        for interdit in ('urllib.request', 'http.client', 'import socket', 'requests', 'RAI' + 'NIO', 'password_file', 'type="password"'):
            self.assertNotIn(interdit, source)


if __name__ == '__main__':
    unittest.main()

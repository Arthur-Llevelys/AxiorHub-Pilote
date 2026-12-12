"""5.6.120 (lots PV3 et PV6) : méthodes du cabinet exportables (aller-retour sur une seconde installation, conflits, rien d'écrasé) et paquets de
parcours (quarantaine, relecture par un avocat, statut « expérimental » imposé, signature, paquets malveillants refusés).

Deux installations simulées (dossiers d'état distincts) dans le même processus ; services réels (``bibliotheque5639``, ``modeles5684``,
``modele_docx56109``, ``playbook5689``, ``learning410``, ``apprentissage5651``, ``competences5632``, ``honoraires5653``, ``export5688``,
``modeles_mission56120``). Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 et toute connexion réseau sont refusées. Données
fictives (DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test).
"""
import copy
import hashlib
import io
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from agent import (apprentissage5651 as AP, bibliotheque5639 as LIB, competences5632 as C, export5688 as EX, honoraires5653 as H, learning410 as L,
                   methodes56120 as P, modele_docx56109 as W, modeles5684 as T, modeles_mission56120 as MM, playbook5689 as PB)
from agent.common import Stop, private_json
from agent.desk import Desk

AVOCAT = ('avocat@example.test', 'avocat')
ADMIN = ('admin@example.test', 'administrateur')
ASSISTANT = ('assistant@example.test', 'assistant')
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_getaddrinfo = socket.getaddrinfo
_connect = socket.socket.connect


def _resolution_locale(host, *a, **k):
    if str(host) not in LOCAUX:
        raise AssertionError('résolution de nom refusée dans ces essais : %s' % host)
    return _getaddrinfo(host, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in LOCAUX:
        return _connect(self, adresse, *a, **k)
    raise AssertionError('aucun appel réseau réel dans ces essais')


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale),
                 patch('urllib.request.urlopen', side_effect=AssertionError('adresse appelée'))]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


def installation(racine, nom):
    base = Path(racine) / nom
    state = base / 'state'
    state.mkdir(parents=True)
    cloud = base / 'stockage'
    (cloud / 'Dossiers/DOS-001 - DURAND c. MARTIN').mkdir(parents=True)
    private_json(base / 'matters.json', [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DOS-001 - DURAND c. MARTIN',
                                          'references': ['DOS-001'], 'aliases': ['DURAND'],
                                          'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]}])
    c = {'mode': 'drafts', 'state_dir': str(state), 'matters_file': str(base / 'matters.json'),
         'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'], 'inbox': 'INBOX',
                  'sent': 'Sent', 'drafts': 'Drafts', 'from_name': 'Cabinet Valbrune', 'from_address': 'cabinet@example.test', 'signature': 'Cabinet Valbrune'},
         'nextcloud': {'roots': ['/Dossiers'], 'local_path': str(cloud)}, 'documents': {}, 'ollama': {'model': 'test-local'},
         'calendar': {'urls': [], 'timezone': 'Europe/Paris', 'notice_hours': 0}, 'max_messages_per_run': 2}
    return Desk(c)


def modele_essai(ident='essai_kervilac', libelle='Essai KERVILAC : rupture et calculs'):
    d = copy.deepcopy(MM.MODELES['travail_prudhommes'])
    d.update(id=ident, libelle=libelle, version=1)
    d['questionnaire'] = {k: v for k, v in d['questionnaire'].items() if k not in ('modele_id', 'modele_version')}
    return d


def zip_de(fichiers, manifeste=None, signature=None, sans_manifeste=False, liens=(), entrees_brutes=()):
    """Archive construite à la main (paquets malveillants) : manifeste juste par défaut, sauf indication contraire."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        entrees = []
        for nom, raw in fichiers.items():
            raw = raw if isinstance(raw, bytes) else json.dumps(raw, ensure_ascii=False).encode('utf-8')
            z.writestr(nom, raw)
            entrees.append({'chemin': nom, 'taille': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
        for nom, raw in entrees_brutes:
            z.writestr(nom, raw)
        for nom in liens:
            info = zipfile.ZipInfo(nom)
            info.external_attr = (0o120777 << 16)
            z.writestr(info, b'/etc/passwd')
        if not sans_manifeste:
            m = manifeste or {'format': P.FORMAT_PARCOURS, 'schema': 1, 'cree': '2026-12-09T10:00:00+00:00', 'version': 'essai'}
            octets = json.dumps({**m, 'fichiers': entrees}, ensure_ascii=False).encode('utf-8')
            z.writestr('MANIFEST.json', octets)
            if signature is not None:
                z.writestr('SIGNATURE.json', json.dumps(signature(octets)).encode('utf-8'))
    return buf.getvalue()


def parcours_meta(**plus):
    meta = {'format': P.FORMAT_PARCOURS, 'schema': 1, 'id': 'essai_kervilac', 'version': 1, 'titre': 'Parcours KERVILAC', 'licence': 'CC-BY-4.0',
            'auteur': {'nom': 'Maître ZORVAL'}, 'relecteurs': [{'nom': 'Maître MARTIN', 'date': '2026-12-01'}], 'date_relecture': '2026-12-01',
            'sources': [{'titre': 'Code du travail', 'reference': 'https://www.legifrance.example.test/codes'}],
            'conditions_utilisation': 'Usage interne, à relire par l’avocat.', 'limites_connues': ['Barèmes non qualifiés'],
            'controles_automatiques': ['livrables_indispensables'], 'modeles': ['modeles/essai_kervilac.json']}
    meta.update(plus)
    return meta



CLE_FICTIVE = 'sk' + '-' + 'ABCDEFGHIJKLMNOPQRSTUVWX1234'   # clé fictive construite à l'exécution (contrôle de confidentialité du dépôt)

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        from sqlite_cleanup import close_sqlite_under
        self.addCleanup(close_sqlite_under, self.tmp.name)
        self.a = installation(self.tmp.name, 'poste-a')
        self.b = installation(self.tmp.name, 'poste-b')
        for d in (self.a, self.b):
            self.addCleanup(d.db.close)
        self.addCleanup(self._nettoyer_registre)

    def _nettoyer_registre(self):
        for ident in list(P._DECLARES):
            MM.MODELES.pop(ident, None)
            P._DECLARES.pop(ident, None)

    def semer(self, d):
        """Méthodes fictives du cabinet sur l'installation ``d`` (et ce qui ne doit JAMAIS sortir : dossier, client, secret)."""
        P.ensure_schema(d)
        P._ecrire_modele(d, AVOCAT[0], modele_essai(), 'parcours', 'importer', paquet='essai', meta={'relu_par': AVOCAT[0], 'relu_le': '2026-12-01'})
        P._declarer(d, 'essai_kervilac')
        builtin = sorted(LIB.BUILTIN)[0]
        texte = '\n'.join(LIB.BUILTIN[builtin]['texte']) + '\nClause ajoutée par le cabinet (KERVILAC).'
        T.publish(d, {'modele': builtin, 'texte': texte, 'commentaire': 'Version du cabinet'}, AVOCAT[0])
        LIB.add(d, {'titre': 'Lettre type ZORVAL', 'categorie': 'contrat', 'droit': 'FR', 'texte': 'Madame, Monsieur,\nNous accusons réception.'}, AVOCAT[0])
        LIB.add(d, {'titre': 'Note interne', 'categorie': 'contrat', 'droit': 'FR', 'texte': 'Point sur le dossier DURAND contre MARTIN.'}, AVOCAT[0])
        raw = (Path(W.__file__).resolve().parent / 'data' / W.EXEMPLE).read_bytes()
        w = W.importer(d, AVOCAT[0], 'avocat', raw, 'Conclusions du cabinet', 'conclusions', 'FR', '', 'standard', 'cle-essai-word-0001')
        W.valider(d, AVOCAT[0], 'avocat', {'valider_modele': True}, w['id'], w['sha256'])
        pb = PB.creer(d, {'domaine': 'contrats', 'juridiction': 'FR', 'cote': 'prestataire', 'titre': 'Positions KERVILAC',
                          'regles': [{'cle': 'plafond', 'clause_type': 'responsabilite', 'position': 'Plafond à douze mois d’honoraires', 'risque': 'eleve'}]},
                      AVOCAT[0], 'avocat')
        PB.publier(d, pb['id'], AVOCAT[0], 'avocat')
        L.save_rule(d, 'cabinet', '', 'all', 'style', 'Toujours vouvoyer le client et signer « Le cabinet ».')
        L.save_rule(d, 'matter', 'DOS-001', 'all', 'style', 'Consigne propre au dossier : ne doit jamais sortir.')
        L.save_rule(d, 'cabinet', '', 'assistant', 'other', 'Clé de service ' + CLE_FICTIVE + ' à ne jamais citer.')
        AP.learn(d, AVOCAT[0], {'portee': 'style', 'categorie': 'style', 'avant': 'Nous vous prions de bien vouloir', 'apres': 'Je vous prie de bien vouloir',
                                'consigne': 'Écrire à la première personne du singulier.'})
        C.create(d, AVOCAT[0], {'nom': 'Relecture KERVILAC', 'objectif': 'Relire un projet de contrat selon la méthode du cabinet.',
                                'etapes': 'Lire\nComparer\nSignaler'}, scope='cabinet')
        H.save_settings(d, {'taux_horaire': '250', 'charges_structure': '60000'})

    def exporter(self, d, who=ADMIN):
        raw, nom, resume = P.exporter_methodes(d, who[0], who[1])
        return raw

    def apercu(self, d, raw, who=ADMIN):
        out = P.importer_methodes(d, who[0], who[1], raw, 'methodes.zip')
        row = P._import(d, out['id'])
        return out, json.loads(row['analyse_json'])

    def contenu_zip(self, raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return {n: z.read(n) for n in z.namelist()}


# ======================================================================================== PV3 : export lisible, sans secret ni dossier
class Export(Base):
    def test_export_lisible_documente_et_verifiable(self):
        self.semer(self.a)
        raw = self.exporter(self.a)
        fichiers = self.contenu_zip(raw)
        self.assertIn('LISEZMOI.txt', fichiers)
        manifeste = json.loads(fichiers['MANIFEST.json'])
        self.assertEqual((manifeste['format'], manifeste['schema']), (P.FORMAT_METHODES, P.SCHEMA_VERSION))
        controle = EX.verifier_manifeste(io.BytesIO(raw), formats=(P.FORMAT_METHODES,))
        self.assertTrue(controle['ok'], controle['anomalies'])
        for section, _l, _d in P.SECTIONS:
            self.assertIn('%s/index.json' % section, fichiers)
        compte = {s: manifeste['sections'][s]['elements'] for s, _l, _d in P.SECTIONS}
        self.assertEqual(compte, {'modeles_mission': 1, 'trames': 2, 'modeles_word': 1, 'positions': 1, 'consignes': 1, 'corrections': 1,
                                  'competences': 1, 'bareme': 1})
        modele = json.loads(fichiers['modeles_mission/essai_kervilac.json'])
        self.assertEqual((modele['format'], modele['statut']), (MM.FORMAT, 'experimental'))
        self.assertTrue(any(n.startswith('trames/') and n.endswith('.txt') for n in fichiers))
        self.assertTrue(any(n.startswith('modeles_word/') and n.endswith('.docx') for n in fichiers))
        self.assertIn('consignes/consignes.csv', fichiers)
        lisezmoi = fichiers['LISEZMOI.txt'].decode('utf-8')
        self.assertIn('sans aucun fournisseur d’IA', lisezmoi)
        self.assertIn('docs/format-methodes-56120.md', lisezmoi)

    def test_aucun_secret_ni_donnee_de_dossier(self):
        self.semer(self.a)
        raw = self.exporter(self.a)
        fichiers = self.contenu_zip(raw)
        tout = b'\n'.join(fichiers.values())
        for interdit in (b'DURAND', b'DOS-001', CLE_FICTIVE[:9].encode('ascii'), 'propre au dossier'.encode('utf-8'), b'AXIORHUB-VAULT-V1'):
            self.assertNotIn(interdit, tout, interdit)
        for nom, octets in fichiers.items():
            if nom.endswith('.zip'):
                for interieur in self.contenu_zip(octets).values():
                    self.assertNotIn(b'DURAND', interieur)
        manifeste = json.loads(fichiers['MANIFEST.json'])
        self.assertEqual(manifeste['sections']['trames']['ecartes'], 1)       # « Note interne » : mentionne le dossier DURAND
        self.assertEqual(manifeste['sections']['consignes']['ecartes'], 1)    # valeur secrète
        self.assertNotIn('DURAND', json.dumps(manifeste, ensure_ascii=False))

    def test_registre_illisible_aucun_export(self):
        Path(self.a.c['matters_file']).write_text('{illisible', encoding='utf-8')
        with patch('agent.common.load_matters', side_effect=ValueError('illisible')):
            with self.assertRaisesRegex(Stop, 'registre_dossiers_illisible'):
                P.exporter_methodes(self.a, *ADMIN)

    def test_role_assistant_refuse(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.exporter_methodes(self.a, *ASSISTANT)
        self.assertEqual(P.section_html(self.a, '/p', *ASSISTANT), '')

    def test_tables_declarees_a_l_export(self):
        P.ensure_schema(self.a)
        self.assertIn('methodes56120', EX.MODULES_DECLARANTS)
        exportees = {t[2] for t in EX.tables_exportees()}
        self.assertTrue({'methodes56120_modeles', 'methodes56120_journal'} <= exportees)
        self.assertIn('methodes56120_imports', EX.tables_exclues())
        bilan = EX.perimetre(self.a.db, EX.tables_exportees(), {})
        self.assertFalse([t for t in bilan['non_couvertes'] if t.startswith('methodes56120')])


# ======================================================================================== PV3 : aller-retour et conflits
class AllerRetour(Base):
    def test_aller_retour_sur_une_seconde_installation(self):
        self.semer(self.a)
        raw = self.exporter(self.a)
        out, analyse = self.apercu(self.b, raw)
        self.assertEqual(out['compte']['nouveau'], 9, [(x['section'], x['statut'], x.get('motif')) for x in analyse['elements']])
        self.assertEqual(out['compte']['refuse'], 0)
        avant = P.compter_methodes(self.b)
        self.assertEqual(sum(avant.values()), 0)                         # l'aperçu n'écrit rien
        res = P.appliquer(self.b, *ADMIN, out['id'], 1, {})
        self.assertEqual(res['compte'].get('nouveau'), 9, res['resultats'])
        apres = P.compter_methodes(self.b)
        self.assertEqual(apres, {'modeles_mission': 1, 'trames': 2, 'modeles_word': 1, 'positions': 1, 'consignes': 1, 'corrections': 1,
                                 'competences': 1, 'bareme': 1})
        # statut « expérimental » conservé, versions à relire : rien n'est validé par l'import
        self.assertEqual(self.b.db.execute("SELECT statut FROM methodes56120_modeles WHERE id='essai_kervilac'").fetchone()[0], 'experimental')
        P.charger_modeles(self.b)
        self.assertEqual(MM.MODELES['essai_kervilac']['statut'], 'experimental')
        self.assertEqual(self.b.db.execute('SELECT etat FROM modeles_actes56109').fetchone()[0], 'brouillon')
        self.assertEqual(self.b.db.execute('SELECT etat FROM playbooks5689').fetchone()[0], 'brouillon')
        self.assertEqual(self.b.db.execute("SELECT enabled FROM skill_state5632 WHERE scope='cabinet'").fetchone()[0], 0)
        self.assertEqual(H.settings(self.b)['taux_horaire'], '250')
        # retour vers la première installation : tout est identique, rien n'est perdu
        retour = self.exporter(self.b)
        out2, analyse2 = self.apercu(self.a, retour)
        self.assertEqual(out2['compte']['identique'], 9, [(x['section'], x['cle'], x['statut'], x.get('motif')) for x in analyse2['elements']])

    def test_conflits_rien_n_est_ecrase_sans_decision(self):
        self.semer(self.a)
        raw = self.exporter(self.a)
        H.save_settings(self.b, {'taux_horaire': '300'})
        builtin = sorted(LIB.BUILTIN)[0]
        T.publish(self.b, {'modele': builtin, 'texte': '\n'.join(LIB.BUILTIN[builtin]['texte']) + '\nClause locale MARTIN-LOCAL.', 'commentaire': 'Locale'},
                  AVOCAT[0])
        out, analyse = self.apercu(self.b, raw)
        conflits = {x['section']: x for x in analyse['elements'] if x['statut'] == 'different'}
        self.assertEqual(set(conflits), {'bareme', 'trames'})
        self.assertEqual(conflits['bareme']['defaut'], 'garder_local')
        self.assertEqual(conflits['trames']['decisions'], ['garder_local', 'nouvelle_version'])
        # sans décision : la version locale reste
        P.appliquer(self.b, *ADMIN, out['id'], 1, {})
        self.assertEqual(H.settings(self.b)['taux_horaire'], '300')
        self.assertIn('MARTIN-LOCAL', T.current(self.b, builtin)['text'])
        # nouvelle décision explicite : remplacer le barème (ancien gardé au journal), nouvelle version de la trame (l'ancienne reste)
        out, analyse = self.apercu(self.b, raw)
        conflits = {x['section']: x for x in analyse['elements'] if x['statut'] == 'different'}
        res = P.appliquer(self.b, *ADMIN, out['id'], 1, {conflits['bareme']['eid']: 'remplacer', conflits['trames']['eid']: 'nouvelle_version'})
        self.assertEqual(res['compte'].get('remplacer'), 1, res['resultats'])
        self.assertEqual(H.settings(self.b)['taux_horaire'], '250')
        journal = self.b.db.execute("SELECT detail FROM methodes56120_journal WHERE evenement='bareme_remplace'").fetchone()
        self.assertEqual(json.loads(journal[0])['ancienne_valeur']['taux_horaire'], '300')
        versions = [r['text'] for r in self.b.db.execute('SELECT text FROM template_versions5684 WHERE template_id=? ORDER BY version', (builtin,))]
        self.assertTrue(any('MARTIN-LOCAL' in t for t in versions) and 'KERVILAC' in versions[-1])
        self.assertEqual(T.current(self.b, builtin)['state'], 'draft')   # à relire avant validation

    def test_decision_inconnue_et_revision_perimee(self):
        self.semer(self.a)
        out, analyse = self.apercu(self.b, self.exporter(self.a))
        with self.assertRaisesRegex(Stop, 'decision_invalide'):
            P.appliquer(self.b, *ADMIN, out['id'], 1, {analyse['elements'][0]['eid']: 'ecraser'})
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            P.appliquer(self.b, *ADMIN, out['id'], 7, {})
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.appliquer(self.b, *AVOCAT, out['id'], 1, {})
        P.abandonner(self.b, *ADMIN, out['id'])
        self.assertEqual(sum(P.compter_methodes(self.b).values()), 0)
        self.assertFalse((Path(self.b.c['state_dir']) / P.DOSSIER / (out['id'] + '.zip')).exists())

    def test_modele_qualifie_importe_reste_experimental(self):
        decl = modele_essai('essai_zorval', 'Essai ZORVAL')
        decl['statut'] = 'qualifie'
        index = [{'cle': 'essai_zorval', 'libelle': 'Essai ZORVAL', 'empreinte': '0', 'fichiers': ['modeles_mission/essai_zorval.json'], 'statut': 'qualifie'}]
        raw = zip_de({'modeles_mission/index.json': index, 'modeles_mission/essai_zorval.json': decl},
                     {'format': P.FORMAT_METHODES, 'schema': 1, 'cree': '2026-12-09', 'version': 'essai', 'sections': {'modeles_mission': {}}})
        out, _a = self.apercu(self.b, raw)
        P.appliquer(self.b, *ADMIN, out['id'], 1, {})
        P.charger_modeles(self.b)
        self.assertEqual(MM.MODELES['essai_zorval']['statut'], 'experimental')

    def test_modele_fourni_jamais_remplace(self):
        decl = copy.deepcopy(MM.MODELES['prospect'])
        decl['libelle'] = 'Prospect modifié'
        index = [{'cle': 'prospect', 'libelle': 'Prospect modifié', 'empreinte': '0', 'fichiers': ['modeles_mission/prospect.json']}]
        raw = zip_de({'modeles_mission/index.json': index, 'modeles_mission/prospect.json': decl},
                     {'format': P.FORMAT_METHODES, 'schema': 1, 'cree': '2026-12-09', 'version': 'essai', 'sections': {}})
        out, analyse = self.apercu(self.b, raw)
        x = analyse['elements'][0]
        self.assertEqual((x['statut'], x['defaut'], x['decisions']), ('different', 'ignorer', ['ignorer', 'copie']))
        P.appliquer(self.b, *ADMIN, out['id'], 1, {x['eid']: 'copie'})
        P.charger_modeles(self.b)
        self.assertEqual(MM.MODELES['prospect']['statut'], 'qualifie')
        self.assertEqual(MM.MODELES['prospect']['libelle'], 'Prospect : de la demande à la lettre de mission')
        self.assertEqual(MM.MODELES['prospect_c1']['statut'], 'experimental')


# ======================================================================================== PV3 : archives refusées
class ArchivesRefusees(Base):
    def methodes(self, fichiers, **k):
        return zip_de(fichiers, {'format': P.FORMAT_METHODES, 'schema': 1, 'cree': '2026-12-09', 'version': 'essai', 'sections': {}}, **k)

    def refus(self, raw, code, genre='methodes'):
        with self.assertRaises(P.Refus) as ctx:
            if genre == 'methodes':
                P.importer_methodes(self.b, *ADMIN, raw)
            else:
                P.importer_parcours(self.b, *AVOCAT, raw)
        self.assertEqual(ctx.exception.code, code, ctx.exception.precision)
        self.assertTrue(P.message(code))
        return ctx.exception

    def test_archives_piegees(self):
        self.refus(b'pas une archive', 'archive_illisible')
        self.refus(self.methodes({'../evil.json': []}), 'chemin_hors_dossier')
        self.refus(self.methodes({'/abs.json': []}), 'chemin_hors_dossier')
        self.refus(self.methodes({'trames/x.txt': b'a'}, liens=('trames/lien.txt',)), 'archive_piegee')
        self.refus(self.methodes({'trames/x.txt': b'a'}, entrees_brutes=(('trames/x.txt', b'b'),)), 'archive_piegee')
        self.refus(self.methodes({'trames/bombe.txt': b'0' * 5_000_000}), 'archive_piegee')
        self.refus(self.methodes({'trames/x.py': b'print(1)'}), 'fichier_interdit')
        self.refus(self.methodes({'trames/page.html': b'<html>'}), 'fichier_interdit')
        self.refus(self.methodes({'trames/x.txt': b'a'}, sans_manifeste=True), 'manifeste_absent')
        self.refus(self.methodes({}, entrees_brutes=(('trames/ajout.txt', b'hors manifeste'),)), 'manifeste_incorrect')
        self.refus(zip_de({'a.json': []}, {'format': 'axiorhub-export-1', 'schema': 1}), 'format_inconnu')
        self.refus(zip_de({'a.json': []}, {'format': P.FORMAT_METHODES, 'schema': 99}), 'schema_trop_recent')
        self.refus(self.methodes({'trames/index.json': b'[' * 200 + b']' * 200}), 'json_illisible')
        with patch.dict(P.LIMITES['methodes'], archive=1000):
            self.refus(self.methodes({'trames/x.txt': b''.join(hashlib.sha256(b'%d' % i).digest() for i in range(200))}), 'archive_trop_volumineuse')
        self.assertFalse(self.b.db.execute('SELECT COUNT(*) FROM methodes56120_imports').fetchone()[0])

    def test_element_refuse_reste_lisible_et_n_arrete_pas_les_autres(self):
        mauvais = modele_essai('essai_mauvais')
        mauvais['etapes'][0]['action'] = 'courriel.envoyer'
        bon = modele_essai('essai_bon', 'Essai bon')
        index = [{'cle': 'essai_mauvais', 'libelle': 'Mauvais', 'fichiers': ['modeles_mission/essai_mauvais.json']},
                 {'cle': 'essai_bon', 'libelle': 'Bon', 'fichiers': ['modeles_mission/essai_bon.json']}]
        raw = self.methodes({'modeles_mission/index.json': index, 'modeles_mission/essai_mauvais.json': mauvais, 'modeles_mission/essai_bon.json': bon})
        out, analyse = self.apercu(self.b, raw)
        statuts = {x['cle']: (x['statut'], x.get('motif', '')) for x in analyse['elements']}
        self.assertEqual(statuts['essai_mauvais'][0], 'refuse')
        self.assertIn('action inconnue', statuts['essai_mauvais'][1])
        self.assertEqual(statuts['essai_bon'][0], 'nouveau')
        res = P.appliquer(self.b, *ADMIN, out['id'], 1, {})
        self.assertEqual(res['compte'], {'refuse': 1, 'nouveau': 1})


# ======================================================================================== PV6 : paquets de parcours
class Parcours(Base):
    def exporter_parcours(self, d, signer=False, **plus):
        data = {'modele': 'travail_prudhommes', 'titre': 'Rupture KERVILAC', 'version': '2', 'licence': 'CC-BY-4.0', 'auteur': 'Maître ZORVAL',
                'relecteur': 'Maître MARTIN', 'date_relecture': '2026-12-01', 'sources': 'Code du travail, articles relus le 1er décembre 2026',
                'limites': 'Barèmes non qualifiés\nAucun délai calculé', 'signer': signer, **plus}
        raw, nom, resume = P.exporter_parcours(d, *AVOCAT, data)
        return raw, nom, resume

    def test_export_puis_quarantaine_puis_relecture(self):
        raw, nom, resume = self.exporter_parcours(self.a, signer=True)
        self.assertEqual(nom, 'parcours-travail_prudhommes-v2.zip')
        fichiers = self.contenu_zip(raw)
        self.assertEqual(set(fichiers), {'LISEZMOI.txt', 'PARCOURS.json', 'MANIFEST.json', 'SIGNATURE.json', 'modeles/travail_prudhommes.json'})
        meta = json.loads(fichiers['PARCOURS.json'])
        for cle in ('licence', 'auteur', 'relecteurs', 'date_relecture', 'sources', 'conditions_utilisation', 'limites_connues', 'controles_automatiques',
                    'version'):
            self.assertIn(cle, meta)
        self.assertEqual(json.loads(fichiers['modeles/travail_prudhommes.json'])['statut'], 'experimental')
        self.assertNotIn(b'v1:', b''.join(fichiers.values()))            # la clé privée de l'auteur ne sort jamais
        # quarantaine sur la seconde installation : rien n'est proposé avant la relecture
        out = P.importer_parcours(self.b, *AVOCAT, raw, nom)
        self.assertEqual(out['etat'], 'quarantaine')
        row = P._import(self.b, out['id'])
        analyse = json.loads(row['analyse_json'])
        self.assertTrue(analyse['signature']['signe'])
        self.assertEqual(analyse['modeles'][0]['mode'], 'copie')           # identifiant d'un modèle fourni : enregistré comme copie
        self.assertFalse(self.b.db.execute('SELECT COUNT(*) FROM methodes56120_modeles').fetchone()[0])
        self.assertNotIn('travail_prudhommes_c1', [m['id'] for m in MM.catalogue()])
        with self.assertRaisesRegex(Stop, 'validation_avocat_requise'):
            P.relire(self.b, *ASSISTANT, out['id'], row['sha256'], True)
        with self.assertRaisesRegex(Stop, 'confirmation_relecture_requise'):
            P.relire(self.b, *AVOCAT, out['id'], row['sha256'], False)
        with self.assertRaisesRegex(Stop, 'empreinte_perimee'):
            P.relire(self.b, *AVOCAT, out['id'], '0' * 64, True)
        res = P.relire(self.b, *AVOCAT, out['id'], row['sha256'], True, 'Relu sur le code du travail.')
        self.assertEqual(res['modeles'][0]['id'], 'travail_prudhommes_c1')
        cat = {m['id']: m for m in MM.catalogue()}
        self.assertEqual(cat['travail_prudhommes_c1']['statut'], 'experimental')
        self.assertEqual(cat['travail_prudhommes']['statut'], 'experimental')
        r = self.b.db.execute("SELECT relu_par, statut, licence, auteur FROM methodes56120_modeles WHERE id='travail_prudhommes_c1'").fetchone()
        self.assertEqual(tuple(r), (AVOCAT[0], 'experimental', 'CC-BY-4.0', 'Maître ZORVAL'))
        with self.assertRaisesRegex(Stop, 'deja_traite'):
            P.relire(self.b, *AVOCAT, out['id'], row['sha256'], True)
        # le même paquet n'est pas mis deux fois en quarantaine
        self.assertEqual(P.importer_parcours(self.b, *AVOCAT, raw, nom)['etat'], 'active')
        P.retirer(self.b, *AVOCAT, out['id'])
        self.assertNotIn('travail_prudhommes_c1', [m['id'] for m in MM.catalogue()])

    def test_paquet_non_signe_et_signature_falsifiee(self):
        raw, nom, _r = self.exporter_parcours(self.a)
        out = P.importer_parcours(self.b, *AVOCAT, raw, nom)
        self.assertFalse(json.loads(P._import(self.b, out['id'])['analyse_json'])['signature']['signe'])
        signe, _n, _r = self.exporter_parcours(self.a, signer=True, version='3')
        fichiers = self.contenu_zip(signe)
        sig = json.loads(fichiers['SIGNATURE.json'])
        sig['signature'] = sig['signature'][:-6] + ('AAAAA=' if not sig['signature'].endswith('AAAAA=') else 'BBBBB=')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            for n, v in fichiers.items():
                z.writestr(n, json.dumps(sig).encode() if n == 'SIGNATURE.json' else v)
        with self.assertRaises(P.Refus) as ctx:
            P.importer_parcours(self.b, *AVOCAT, buf.getvalue(), 'falsifie.zip')
        self.assertIn(ctx.exception.code, ('signature_invalide', 'signature_illisible'))
        self.assertEqual(self.b.db.execute("SELECT COUNT(*) FROM methodes56120_imports WHERE etat='refuse'").fetchone()[0], 1)

    def test_paquets_malveillants_refuses(self):
        def paquet(meta=None, decl=None, extra=None, **k):
            fichiers = {'PARCOURS.json': meta or parcours_meta(), 'modeles/essai_kervilac.json': decl or modele_essai()}
            fichiers.update(extra or {})
            return zip_de(fichiers, **k)
        cas = []
        d = modele_essai()
        d['etapes'][0]['action'] = 'courriel.envoyer'
        cas.append((paquet(decl=d), 'modele_invalide'))                                   # action inconnue
        cas.append((paquet(meta=parcours_meta(commande='rm -rf')), 'champ_inattendu'))     # champ inattendu
        d = modele_essai()
        d['executer'] = 'oui'
        cas.append((paquet(decl=d), 'modele_invalide'))                                   # champ inattendu dans le modèle
        d = modele_essai()
        d['libelle'] = 'Essai <script>alert(1)</script>'
        cas.append((paquet(decl=d), 'script_interdit'))
        cas.append((paquet(extra={'modeles/outil.py': b'import os'}), 'fichier_interdit'))   # script
        cas.append((paquet(extra={'modeles/page.json': []}), 'champ_inattendu'))             # fichier non déclaré
        d = modele_essai()
        d['objectif'] = 'Voir https://ressource.example.test/x pour la suite'
        cas.append((paquet(decl=d), 'adresse_web_interdite'))                               # adresse jamais appelée
        d = modele_essai()
        etape = next(x for x in d['etapes'] if x['action'] == 'calcul.tableau')
        etape['parametres'] = {**etape['parametres'], 'calcul': 'calcul_inexistant'}
        cas.append((paquet(decl=d), 'calcul_inconnu'))
        cas.append((paquet(meta=parcours_meta(modeles=['../modeles/essai_kervilac.json'])), 'chemin_hors_dossier'))
        cas.append((zip_de({'PARCOURS.json': parcours_meta(), '../evil.json': []}), 'chemin_hors_dossier'))
        cas.append((paquet(extra={'modeles/inclus.zip': b'PK'}), 'fichier_interdit'))       # archive dans l'archive
        cas.append((paquet(liens=('modeles/lien.json',)), 'archive_piegee'))
        cas.append((paquet(meta=parcours_meta(licence='libre de tout')), 'licence_inconnue'))
        cas.append((paquet(meta=parcours_meta(date_relecture='hier')), 'date_invalide'))
        cas.append((paquet(meta=parcours_meta(auteur={'nom': 'ZORVAL', 'adresse': 'x'})), 'champ_inattendu'))
        cas.append((paquet(extra={'LISEZMOI.txt': b'0' * 2_000_000}), 'archive_trop_volumineuse'))   # taille
        cas.append((paquet(manifeste={'format': P.FORMAT_METHODES, 'schema': 1}), 'format_inconnu'))
        for raw, code in cas:
            with self.subTest(code=code):
                with self.assertRaises(P.Refus) as ctx:
                    P.importer_parcours(self.b, *AVOCAT, raw, 'malveillant.zip')
                self.assertEqual(ctx.exception.code, code, ctx.exception.precision)
        self.assertEqual(self.b.db.execute("SELECT COUNT(*) FROM methodes56120_imports WHERE etat='refuse'").fetchone()[0], len(cas))
        self.assertFalse(self.b.db.execute('SELECT COUNT(*) FROM methodes56120_modeles').fetchone()[0])
        self.assertFalse(list((Path(self.b.c['state_dir']) / P.DOSSIER).glob('*.zip')))

    def test_paquet_valide_construit_a_la_main(self):
        raw = zip_de({'PARCOURS.json': parcours_meta(), 'modeles/essai_kervilac.json': modele_essai()})
        out = P.importer_parcours(self.b, *AVOCAT, raw, 'essai.zip')
        row = P._import(self.b, out['id'])
        analyse = json.loads(row['analyse_json'])
        self.assertEqual(analyse['meta']['sources'][0]['reference'], 'https://www.legifrance.example.test/codes')   # gardée comme texte
        self.assertEqual(analyse['modeles'][0]['mode'], '')
        P.relire(self.b, *AVOCAT, out['id'], row['sha256'], True)
        self.assertEqual(MM.MODELES['essai_kervilac']['statut'], 'experimental')
        # version supérieure du même paquet : nouvelle version du même modèle, l'ancienne ligne reste
        d = modele_essai()
        d['version'] = 2
        raw2 = zip_de({'PARCOURS.json': parcours_meta(version=2), 'modeles/essai_kervilac.json': d})
        out2 = P.importer_parcours(self.b, *AVOCAT, raw2, 'essai-v2.zip')
        P.relire(self.b, *AVOCAT, out2['id'], P._import(self.b, out2['id'])['sha256'], True)
        versions = [r[0] for r in self.b.db.execute("SELECT version FROM methodes56120_modeles WHERE id='essai_kervilac' ORDER BY version")]
        self.assertEqual(versions, [1, 2])
        self.assertEqual(MM.MODELES['essai_kervilac']['version'], 2)

    def test_mission_lancee_depuis_un_modele_relu(self):
        raw = zip_de({'PARCOURS.json': parcours_meta(), 'modeles/essai_kervilac.json': modele_essai()})
        out = P.importer_parcours(self.b, *AVOCAT, raw, 'essai.zip')
        P.relire(self.b, *AVOCAT, out['id'], P._import(self.b, out['id'])['sha256'], True)
        html = MM.section_produire('/p', 'DOS-001', self.b)
        self.assertIn('data-carte="mm-essai_kervilac"', html)
        self.assertIn('Expérimental', html)


# ======================================================================================== routes et écran
class Routes(Base):
    def appel(self, route, corps=None, brut=None, who=ADMIN, args=None, csrf='jeton'):
        if brut is not None:
            raw, kind = brut, 'application/octet-stream'
        else:
            raw, kind = json.dumps(corps or {}).encode(), 'application/json'
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': csrf,
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': kind, 'wsgi.input': io.BytesIO(raw), 'REQUEST_METHOD': 'POST'}
        return P.api(env, self.a, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', P.PREFIXE + route, args or {}, 'POST')

    def test_droits(self):
        self.assertTrue(P.allowed('administrateur', 'POST', P.PREFIXE + 'importer'))
        self.assertFalse(P.allowed('avocat', 'POST', P.PREFIXE + 'importer'))
        self.assertTrue(P.allowed('avocat', 'POST', P.PREFIXE + 'parcours/importer'))
        self.assertTrue(P.allowed('avocat', 'POST', P.PREFIXE + 'exporter'))
        self.assertFalse(P.allowed('assistant', 'POST', P.PREFIXE + 'exporter'))
        self.assertFalse(P.allowed('assistant', 'GET', P.PREFIXE + 'etat'))
        self.assertFalse(P.allowed('administrateur', 'POST', P.PREFIXE + 'supprimer'))

    def test_export_et_import_par_les_routes(self):
        self.semer(self.a)
        out = self.appel('exporter', {})
        self.assertEqual(out['kind'], 'application/zip')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        self.assertTrue(any(k == 'Content-Disposition' and 'attachment' in v for k, v in out['headers']))
        out = self.appel('parcours/exporter', {'modele': 'essai_kervilac', 'auteur': 'Maître ZORVAL', 'licence': 'cabinet'}, who=AVOCAT)
        self.assertEqual(out['kind'], 'application/zip', out['body'])
        paquet = out['body']
        refus = self.appel('parcours/importer', brut=b'pas un zip', who=AVOCAT)
        self.assertEqual(refus['status'], '422 Unprocessable Entity')
        self.assertEqual(json.loads(refus['body'])['error'], 'archive_illisible')
        out = self.appel('importer', brut=paquet)
        self.assertEqual(json.loads(out['body'])['error'], 'format_inconnu')
        out = self.appel('exporter', {}, csrf='autre')
        self.assertEqual(out['status'], '403 Forbidden')
        out = self.appel('importer', brut=b'x', who=AVOCAT)
        self.assertEqual(out['status'], '403 Forbidden')

    def test_section_des_parametres(self):
        html = P.section_html(self.a, '/p', *ADMIN)
        for morceau in ('id="methodes120"', 'Exporter mes méthodes', 'Importer des méthodes (aperçu)', 'Exporter un parcours',
                        'Importer un paquet (quarantaine)', '/p/static/v56120-methodes.js'):
            self.assertIn(morceau, html)
        html = P.section_html(self.a, '/p', *AVOCAT)
        self.assertIn('Réservé à l’administrateur du cabinet.', html)
        self.assertEqual(P.statiques()['/static/v56120-methodes.css'], 'text/css')


if __name__ == '__main__':
    unittest.main()

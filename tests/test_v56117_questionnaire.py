"""5.6.117, lot C : questionnaire natif → convention d'honoraires et lettre de mission (C1), Docassemble facultatif (C2).

Services réels (``questionnaire56117``, ``docassemble56117``, ``modele_docx56109``, ``catalogue56109``, ``fiche5698``, ``connexions5652``,
registre des livrables) ; stockage simulé (``Stockage`` de ``test_v5689_livrables``) ; conversion PDF simulée (aucun LibreOffice : un PDF
réel est fabriqué à partir du texte du Word produit, pour que la relecture du PDF soit réellement exercée) ; Docassemble : faux serveur
HTTP local (127.0.0.1, port libre) — aucun autre appel réseau. Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import re
import socket
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import uuid
import xml.etree.ElementTree as ET
import zipfile

import dates_relatives as dr
import test_v5689_livrables as t89
from agent import catalogue56109 as CAT, connexions5652 as CX, docassemble56117 as DA, dossiers5697 as D, fiche5698 as F
from agent import modele_docx56109 as M, questionnaire56117 as Q, trames56117 as T
from agent.common import Stop
from agent.pieces510 import docx_to_pdf as CONVERSION_REELLE

AVOCAT = ('avocate@example.test', 'avocat')
ASSISTANT = ('assistant@example.test', 'assistant')
ADMIN = ('cabinet', 'administrateur')
MID = 'DOS-001'
CLE_API = 'cle-essai-docassemble-0001'
ENTRETIEN = 'docassemble.cabinetessai:data/questions/mission_conseil.yml'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

_connect = socket.socket.connect


def _local_seulement(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in ('127.0.0.1', 'localhost'):
        return _connect(self, adresse, *a, **k)
    raise AssertionError('aucun appel réseau réel dans ces essais')


def setUpModule():
    global _p
    _p = patch.object(socket.socket, 'connect', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


# ------------------------------------------------------------------------------------------------ PDF simulé (texte réel, pages réelles)
def texte_docx(raw):
    racine = ET.fromstring(zipfile.ZipFile(io.BytesIO(raw)).read('word/document.xml'))
    return [''.join(t.text or '' for t in p.iter(W + 't')) for p in racine.iter(W + 'p')]


def pdf_de_lignes(lignes, par_page=40):
    """PDF minimal mais réel (Helvetica, WinAnsi) : une ligne de texte par paragraphe, ``par_page`` lignes par page."""
    pages = [lignes[i:i + par_page] for i in range(0, len(lignes), par_page)] or [[]]
    objets = {1: b'<< /Type /Catalog /Pages 2 0 R >>', 3: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'}
    kids, n = [], 4
    for page in pages:
        flux = b'BT /F1 10 Tf 40 800 Td 12 TL ' + b''.join(
            b'(' + l.replace(' ', ' ').replace(' ', ' ').encode('cp1252', 'replace').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)') + b") ' " for l in page) + b'ET'
        objets[n] = b'<< /Length %d >>\nstream\n' % len(flux) + flux + b'\nendstream'
        objets[n + 1] = b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>' % n
        kids.append(n + 1)
        n += 2
    objets[2] = b'<< /Type /Pages /Kids [%s] /Count %d >>' % (b' '.join(b'%d 0 R' % k for k in kids), len(kids))
    out, positions = io.BytesIO(), {}
    out.write(b'%PDF-1.4\n')
    for i in sorted(objets):
        positions[i] = out.tell()
        out.write(b'%d 0 obj\n' % i + objets[i] + b'\nendobj\n')
    debut = out.tell()
    out.write(b'xref\n0 %d\n0000000000 65535 f \n' % (max(objets) + 1))
    for i in range(1, max(objets) + 1):
        out.write(b'%010d 00000 n \n' % positions[i])
    out.write(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (max(objets) + 1, debut))
    return out.getvalue()


def faux_pdf(raw, timeout=120):
    return pdf_de_lignes([l for l in texte_docx(raw) if l.strip()])


# ------------------------------------------------------------------------------------------------ faux serveur Docassemble
class Etat:
    def __init__(self):
        self.version = '1.0.0'
        self.sessions = {}
        self.requetes = []


class Gestionnaire(BaseHTTPRequestHandler):
    etat = None

    def log_message(self, *a):
        pass

    def _repondre(self, code, corps=None):
        brut = b'' if corps is None else json.dumps(corps).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(brut)))
        self.end_headers()
        self.wfile.write(brut)

    def _question(self, s):
        v = s['variables']
        if 'client_representant' not in v:
            return {'questionType': 'fields', 'questionText': 'Qui représente le client ?', 'questionName': 'q_representant', 'event_list': ['client_representant'],
                    'fields': [{'variable_name': 'client_representant', 'label': 'Représentant', 'datatype': 'text', 'required': True},
                               {'variable_name': 'urgence', 'label': 'Urgent ?', 'datatype': 'yesno'}]}
        return {'questionType': 'deadend', 'questionText': 'Merci, questionnaire terminé.'}

    def _session(self, q, corps=None):
        src = corps if corps is not None else q
        s = self.etat.sessions.get(src.get('session'))
        if not s or src.get('i') != ENTRETIEN or src.get('secret') != s['secret']:
            return None
        return s

    def _traiter(self, methode):
        partie = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(partie.query).items()}
        corps = None
        if methode == 'POST':
            corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        self.etat.requetes.append((methode, partie.path, dict(q), corps, self.headers.get('X-API-Key')))
        if self.headers.get('X-API-Key') != CLE_API:
            return self._repondre(403, 'Access Denied')
        if partie.path == '/api/user' and methode == 'GET':
            return self._repondre(200, {'email': 'instance@example.test', 'privileges': ['developer'], 'first_name': 'Essai'})
        if partie.path == '/api/package' and methode == 'GET':
            return self._repondre(200, [{'name': 'docassemble.base', 'version': '1.5.0', 'type': 'pip'},
                                        {'name': 'docassemble.cabinetessai', 'version': self.etat.version, 'type': 'git',
                                         'git_url': 'https://git.example.test/cabinet/questionnaires', 'branch': 'main'}])
        if partie.path == '/api/session/new' and methode == 'GET':
            if q.get('i') != ENTRETIEN:
                return self._repondre(400, 'Insufficient permissions to run this interview.')
            sid = 'S%d' % (len(self.etat.sessions) + 1)
            self.etat.sessions[sid] = {'secret': 'secret-essai-%s' % sid, 'variables': {}}
            return self._repondre(200, {'i': ENTRETIEN, 'session': sid, 'encrypted': True, 'secret': 'secret-essai-%s' % sid})
        if partie.path == '/api/session/question' and methode == 'GET':
            s = self._session(q)
            return self._repondre(200, self._question(s)) if s else self._repondre(400, 'Unable to obtain interview dictionary')
        if partie.path == '/api/session' and methode == 'POST':
            s = self._session(q, corps)
            if not s or not isinstance(corps.get('variables'), dict):
                return self._repondre(400, 'Malformed variables')
            s['variables'].update(corps['variables'])
            return self._repondre(200, self._question(s))
        if partie.path == '/api/session' and methode == 'GET':
            s = self._session(q)
            return self._repondre(200, {**s['variables'], '_internal': {'x': 1}, 'objet_complexe': {'a': 1}}) if s else self._repondre(400, 'x')
        if partie.path == '/api/session' and methode == 'DELETE':
            self.etat.sessions.pop(q.get('session'), None)
            return self._repondre(204)
        return self._repondre(404, 'not found')

    def do_GET(self):
        self._traiter('GET')

    def do_POST(self):
        self._traiter('POST')

    def do_DELETE(self):
        self._traiter('DELETE')


# ------------------------------------------------------------------------------------------------ socle commun
class Base(t89.Base):
    def setUp(self):
        super().setUp()
        D._SCHEMA_PRET.clear()
        D.ensure_schema(self.desk)
        D.migrer(self.desk, ADMIN, simulation=False)
        M.ensure_schema(self.desk)
        Q.ensure_schema(self.desk)
        DA.ensure_schema(self.desk)
        for cible, valeur in ((M, '_client'),):
            p = patch.object(cible, valeur, return_value=self.nc)
            p.start()
            self.addCleanup(p.stop)
        p = patch('agent.pieces510.docx_to_pdf', side_effect=faux_pdf)
        p.start()
        self.addCleanup(p.stop)
        self.n = 0

    def cle(self):
        self.n += 1
        return 'cle-117c-%s-%04d' % (uuid.uuid4().hex[:6], self.n)

    def appel(self, route, body=None, args=None, who=AVOCAT, module=Q):
        methode = 'POST' if body is not None else 'GET'
        raw = json.dumps(body or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'REQUEST_METHOD': methode}
        out = module.api(env, self.desk, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', module.PREFIXE + route, args or {}, methode)
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        out['json'] = json.loads(out['body'])
        return out

    def etat(self, who=AVOCAT):
        return Q.etat(self.desk, who, MID)

    def champ(self, cle, et=None):
        return next(v for v in (et or self.etat())['champs'] if v['cle'] == cle)

    def partie(self, **donnees):
        return F.ajouter_partie(self.desk, AVOCAT, MID, donnees, self.cle())

    def offre(self, **plus):
        contenu = {'libelle': 'Conseil — audit de contrat', 'categorie': 'affaires', 'type_mission': 'conseil', 'mode': 'forfait', 'fixe_ht': '1 500',
                   'tva_statut': True, 'tva_pct': '20', 'provision_pct': '30', 'inclus': 'Analyse du contrat\nNote de synthèse\nUn rendez-vous',
                   'exclus': 'Négociation avec le cocontractant', 'modalites': 'Paiement à réception de facture.'}
        contenu.update(plus)
        ident = CAT.creer(self.desk, ADMIN, contenu)['id']
        CAT.publier(self.desk, ADMIN, ident, 1, dr.jour(-30).isoformat())
        return ident

    def cabinet(self):
        from agent import cabinet_profile5689 as CP
        profil = CP.lire(self.desk)
        CP.enregistrer(self.desk, 'cabinet', 'administrateur', {'revision': profil['revision'], 'nom_cabinet': 'Cabinet ZORVAL Avocats', 'barreau': 'Valbrune',
                                                               'adresse': '3 place du Palais, Valbrune'})

    def repondre(self, reponses, autres=None, who=AVOCAT):
        return Q.repondre(self.desk, who, MID, reponses, autres or {}, self.etat(who)['revision'], self.cle())

    def modeles_valides(self):
        out = {}
        for t in Q.TYPES_DOC:
            m = Q.importer_trame(self.desk, AVOCAT, t, self.cle())['modele']
            out[t] = M.valider(self.desk, AVOCAT[0], AVOCAT[1], {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], self.cle())
        return out

    def complet(self):
        """Dossier dont toutes les questions obligatoires ont une valeur (sources ou réponses)."""
        self.cabinet()
        self.offre()
        self.desk.db.execute("UPDATE dossiers5697 SET client='KERVILAC' WHERE id=?", (MID,))
        self.desk.db.execute("UPDATE dossier_parties5697 SET nom='KERVILAC', nom_norm='kervilac' WHERE dossier_id=? AND role='client'", (MID,))
        self.desk.db.commit()
        self.repondre({'client_adresse': '12 rue des Lilas, Valbrune', 'objet_mission': 'Audit du contrat de distribution conclu avec la société ZORVAL.',
                       'avocat_nom': 'Maître Claire DURAND', 'date_debut': dr.jour(3).isoformat(), 'client_courriel': 'contact@example.test'})


# ------------------------------------------------------------------------------------------------ C1 : préremplissage sourcé
class C1Prerempli(Base):
    def test_C1_valeur_reprise_avec_sa_source_et_seules_les_manquantes_posees(self):
        self.cabinet()
        et = self.etat()
        nom = self.champ('client_nom', et)
        self.assertEqual((nom['origine'], nom['valeur']), ('source', 'Client DEMO'))
        self.assertIn('Fiche du dossier — client inscrit sur la fiche', nom['groupes'][0]['sources'])
        self.assertIn('Parties du dossier — saisie du cabinet', nom['groupes'][0]['sources'])
        self.assertEqual(self.champ('cabinet_nom', et)['groupes'][0]['sources'], ['Paramètres › Cabinet'])
        self.assertIn('client_adresse', et['questions'])
        self.assertIn('objet_mission', et['questions'])
        self.assertNotIn('client_nom', et['questions'])
        self.assertNotIn('cabinet_nom', et['questions'])
        self.assertNotIn('prestation', et['questions'])          # aucun barème publié : la question n'a pas d'objet
        self.assertFalse(et['complet'])

    def test_C1_valeurs_contradictoires_signalees_jamais_departagees(self):
        self.partie(nom='KERVILAC', role='client', type_personne='morale', siren='732829320', adresse='1 rue de la Paix, Valbrune')
        et = self.etat()
        nom = self.champ('client_nom', et)
        self.assertEqual(nom['origine'], 'contradiction')
        self.assertEqual(nom['valeur'], '')
        self.assertEqual({g['valeur'] for g in nom['groupes']}, {'Client DEMO', 'KERVILAC'})
        self.assertIn('client_nom', et['manquants_requis'])
        # tant que le client n'est pas choisi, ses autres données (adresse de l'un, de l'autre) ne sont pas posées comme questions
        self.partie(nom='DURAND', role='client', courriel='durand@example.test')
        et = self.etat()
        self.assertEqual(self.champ('client_courriel', et)['origine'], 'attente')
        self.assertNotIn('client_courriel', et['questions'])
        # le client choisi par l'avocat filtre les autres données du client (seules celles de KERVILAC restent)
        self.repondre({'client_nom': 'KERVILAC'})
        et = self.etat()
        nom = self.champ('client_nom', et)
        self.assertEqual((nom['origine'], nom['valeur']), ('avocat', 'KERVILAC'))
        self.assertIn('Parties du dossier', nom['source_retenue'])
        self.assertEqual([g['valeur'] for g in nom['ecarts']], ['Client DEMO', 'DURAND'])
        self.assertEqual(self.champ('client_siren', et)['valeur'], '732829320')
        self.assertEqual(self.champ('client_type', et)['affichage'], 'Personne morale')
        self.assertEqual(self.champ('client_adresse', et)['valeur'], '1 rue de la Paix, Valbrune')

    def test_C1_reponse_de_l_avocat_jamais_ecrasee_par_un_nouveau_preremplissage(self):
        self.repondre({'client_adresse': '12 rue des Lilas, Valbrune'})
        self.assertEqual(self.champ('client_adresse')['origine'], 'avocat')
        # une nouvelle source arrive (adresse saisie dans les Parties) : la réponse reste, l'écart est seulement signalé
        pid = self.desk.db.execute("SELECT id, version FROM dossier_parties5697 WHERE dossier_id=? AND role='client'", (MID,)).fetchone()
        F.modifier_partie(self.desk, AVOCAT, MID, pid['id'], pid['version'], {'nom': 'Client DEMO', 'role': 'client', 'adresse': '5 avenue Neuve, Valbrune'}, self.cle())
        a = self.champ('client_adresse')
        self.assertEqual((a['origine'], a['valeur']), ('avocat', '12 rue des Lilas, Valbrune'))
        self.assertEqual([g['valeur'] for g in a['ecarts']], ['5 avenue Neuve, Valbrune'])
        brut = json.loads(self.desk.db.execute('SELECT reponses FROM questionnaire56117 WHERE matter=?', (MID,)).fetchone()[0])
        self.assertEqual(brut['client_adresse']['valeur'], '12 rue des Lilas, Valbrune')
        # seul un geste de l'avocat retire sa réponse ; la source redevient visible
        Q.effacer(self.desk, AVOCAT, MID, 'client_adresse', self.etat()['revision'], self.cle())
        a = self.champ('client_adresse')
        self.assertEqual((a['origine'], a['valeur']), ('source', '5 avenue Neuve, Valbrune'))
        hist = [r[0] for r in self.desk.db.execute('SELECT champ FROM questionnaire56117_historique WHERE matter=? ORDER BY id', (MID,))]
        self.assertEqual(hist, ['client_adresse', 'client_adresse'])

    def test_C1_crm_et_registre_confirme_sont_des_sources(self):
        from agent import crm5636
        crm5636.schema(self.desk)
        quand = '2026-11-20T10:00:00+00:00'
        self.desk.db.execute("INSERT INTO contacts5636(id,kind,category,name,company,email,address,siren,created,updated) VALUES('c1','societe','client','KERVILAC',"
                             "'KERVILAC','direction@example.test','8 quai Sud, Valbrune','732829320',?,?)", (quand, quand))
        self.desk.db.execute("INSERT INTO contact_links5636 VALUES('c1',?,'client',?)", (MID, quand))
        self.desk.db.execute("CREATE TABLE IF NOT EXISTS fiche_registre5688(contact TEXT NOT NULL, champ TEXT NOT NULL, valeur TEXT NOT NULL, source TEXT NOT NULL, "
                             "lu_le TEXT NOT NULL, confirme_par TEXT NOT NULL, confirme_le TEXT NOT NULL, PRIMARY KEY(contact, champ))")
        self.desk.db.execute("INSERT OR REPLACE INTO fiche_registre5688 VALUES('c1','forme_juridique','SAS','recherche_entreprises',?,'cabinet',?)", (quand, quand))
        self.desk.db.commit()
        self.repondre({'client_nom': 'KERVILAC'})
        et = self.etat()
        self.assertEqual(self.champ('client_forme', et)['valeur'], 'SAS')
        self.assertTrue(self.champ('client_forme', et)['groupes'][0]['sources'][0].startswith('Registre des entreprises — lu le 20 novembre 2026'))
        self.assertEqual(self.champ('client_courriel', et)['valeur'], 'direction@example.test')
        self.assertEqual(self.champ('client_adresse', et)['groupes'][0]['sources'][0][:15], 'Contacts (CRM) ')

    def test_C1_saisie_controlee_et_droits(self):
        for valeurs, code in (({'client_siren': '123456789'}, 'valeur_invalide'), ({'date_debut': '31/12/2026'}, 'valeur_invalide'),
                              ({'client_courriel': 'pas-une-adresse'}, 'valeur_invalide'), ({'inconnu': 'x'}, 'champ_inconnu'),
                              ({'client_nom': 'A\nB'}, 'valeur_invalide'), ({'client_type': 'autre'}, 'valeur_invalide')):
            with self.assertRaisesRegex(Stop, code):
                self.repondre(valeurs)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            Q.repondre(self.desk, ASSISTANT, MID, {'objet_mission': 'x'}, {}, 0, self.cle())
        r = self.appel('repondre', {'d': MID, 'version': 0, 'cle': self.cle(), 'reponses': {'objet_mission': 'Conseil'}}, who=ASSISTANT)
        self.assertEqual(r['status'][:3], '403')
        r = self.appel('etat', args={'d': 'DOS-INCONNU'})
        self.assertEqual((r['status'][:3], r['json']['error']), ('404', 'introuvable'))

    def test_C1_version_perimee_et_idempotence(self):
        cle = self.cle()
        r1 = Q.repondre(self.desk, AVOCAT, MID, {'objet_mission': 'Audit'}, {}, 0, cle)
        r2 = Q.repondre(self.desk, AVOCAT, MID, {'objet_mission': 'Audit'}, {}, 0, cle)
        self.assertEqual((r1['revision'], r2['revision'], r2.get('rejoue')), (1, 1, True))
        with self.assertRaisesRegex(Stop, 'cle_reutilisee'):
            Q.repondre(self.desk, AVOCAT, MID, {'objet_mission': 'Autre'}, {}, 0, cle)
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            Q.repondre(self.desk, AVOCAT, MID, {'objet_mission': 'Autre'}, {}, 0, self.cle())
        r = self.appel('repondre', {'d': MID, 'version': 0, 'cle': self.cle(), 'reponses': {'objet_mission': 'Autre'}})
        self.assertEqual(r['status'][:3], '409')
        self.assertEqual(self.champ('objet_mission')['valeur'], 'Audit')

    def test_C1_lecture_sans_ecriture(self):
        self.repondre({'objet_mission': 'Audit'})
        ecritures = []
        self.desk.db.set_trace_callback(lambda sql: ecritures.append(sql) if re.match(r'\s*(INSERT|UPDATE|DELETE|REPLACE)', sql, re.I) else None)
        try:
            self.etat()
            Q.vue_html(self.desk, AVOCAT, '/p', {'id': MID})
        finally:
            self.desk.db.set_trace_callback(None)
        self.assertEqual([s for s in ecritures if 'questionnaire56117' in s or 'docassemble56117' in s], [])


# ------------------------------------------------------------------------------------------------ C1 : honoraires lus dans le barème
class C1Honoraires(Base):
    def test_C1_bareme_publie_preremplit_les_honoraires_avec_leur_source(self):
        self.offre()
        et = self.etat()
        self.assertEqual(self.champ('prestation', et)['origine'], 'source')
        montant = self.champ('honoraires_montant', et)
        self.assertEqual(montant['valeur'], CAT.fmt(150000) + ' HT')
        self.assertIn('Barème du cabinet — « Conseil — audit de contrat », version 1', montant['groupes'][0]['sources'][0])
        self.assertEqual(self.champ('honoraires_tva', et)['valeur'], 'TVA 20 %% : 300,00 € ; total TTC : %s' % CAT.fmt(180000))
        self.assertEqual(self.champ('provision', et)['valeur'], '450,00 € HT, à verser à la signature')
        self.assertEqual(self.champ('perimetre', et)['valeur'], 'Analyse du contrat\nNote de synthèse\nUn rendez-vous')
        self.assertTrue(et['honoraires']['source_texte'].startswith('Barème du cabinet : « Conseil — audit de contrat », version 1, en vigueur depuis le'))

    def test_C1_critere_du_bareme_pose_comme_question(self):
        self.offre(champ_1_id='volume', champ_1_question='Le contrat dépasse-t-il 50 pages ?', champ_1_type='booleen', champ_1_obligatoire=True,
                   regle_1_libelle='Contrat volumineux', regle_1_champ='volume', regle_1_op='eq', regle_1_valeur='oui', regle_1_action='ajout_fixe',
                   regle_1_montant='500')
        et = self.etat()
        self.assertEqual([c['cle'] for c in et['criteres']], ['critere_volume'])
        self.assertEqual(self.champ('honoraires_montant', et)['origine'], 'manquant')
        self.repondre({'critere_volume': 'oui'})
        self.assertEqual(self.champ('honoraires_montant')['valeur'], CAT.fmt(200000) + ' HT')

    def test_C1_taux_horaire_confirme_a_defaut_de_prestation_publiee(self):
        from agent import honoraires5653 as H
        self.assertEqual(self.champ('honoraires_montant')['origine'], 'manquant')   # taux technique non confirmé : jamais proposé
        H.save_settings(self.desk, {'taux_horaire': '250'})
        m = self.champ('honoraires_montant')
        self.assertEqual((m['origine'], m['valeur']), ('source', '250,00 € HT de l’heure'))
        self.assertIn('taux horaire du cabinet (confirmé)', m['groupes'][0]['sources'][0])

    def test_C1_plusieurs_prestations_choix_de_l_avocat(self):
        a = self.offre()
        b = self.offre(libelle='Conseil — consultation écrite', fixe_ht='900')
        et = self.etat()
        self.assertEqual(self.champ('prestation', et)['origine'], 'contradiction')
        self.assertIn('prestation', et['manquants_requis'])
        self.repondre({'prestation': b})
        self.assertEqual(self.champ('honoraires_montant')['valeur'], '900,00 € HT')
        with self.assertRaisesRegex(Stop, 'valeur_invalide'):
            self.repondre({'prestation': 'prestation-inconnue'})
        self.assertNotEqual(a, b)


# ------------------------------------------------------------------------------------------------ C1 : production Word + PDF
class C1Production(Base):
    def test_C1_trames_d_exemple_admissibles_et_deterministes(self):
        for t in Q.TYPES_DOC:
            nom, raw = T.trame(t)
            self.assertEqual(raw, T.trame(t)[1])
            analyse = M.inspecter(raw)
            self.assertTrue(set(analyse['champs']) <= set(Q.ZONES), set(analyse['champs']) - set(Q.ZONES))
            self.assertIn('word/numbering.xml', analyse['protegees'])
            self.assertIn('word/header1.xml', analyse['protegees'])

    def test_C1_production_complete_word_et_pdf_verifie_sans_ecraser(self):
        self.complet()
        self.modeles_valides()
        et = self.etat()
        self.assertTrue(et['complet'], et['manquants_requis'])
        dossier = '/Dossiers/DEMO/20_Actes_et_conclusions/90_AxiorHub_Brouillons'
        existant = [p for p in self.nc.files]
        r = self.appel('produire', {'d': MID, 'version': et['revision'], 'cle': self.cle(), 'type_convention_honoraires': True, 'type_lettre_mission': True})
        self.assertEqual(r['status'][:3], '200', r['json'])
        prods = r['json']['productions']
        self.assertEqual([p['type_acte'] for p in prods], ['convention_honoraires', 'lettre_mission'])
        for p in prods:
            self.assertTrue(p['pret'])
            self.assertEqual((p['etat_docx'], p['etat_pdf']), ('pret', 'verifie'), p['controle_pdf'])
            self.assertTrue(p['docx_chemin'].startswith(dossier) and p['pdf_chemin'].startswith(dossier))
            self.assertGreaterEqual(p['pdf_pages'], 1)
            self.assertEqual(p['controle_pdf']['manquants'], [])
            texte = '\n'.join(texte_docx(self.nc.files[p['docx_chemin']]))
            self.assertIn('KERVILAC', texte)
            self.assertIn('Maître Claire DURAND', texte)
            self.assertIn(CAT.fmt(150000) + ' HT', texte)
            self.assertIn(Q.date_fr(dr.jour(3).isoformat()) if p['type_acte'] == 'lettre_mission' else 'Barème du cabinet', texte)
            self.assertTrue(self.nc.files[p['pdf_chemin']].startswith(b'%PDF-'))
        # styles, numérotation et en-têtes du modèle conservés octet pour octet
        modele = M.octets_modele(self.desk, M.lister(self.desk)[0])
        produit = self.nc.files[prods[0]['docx_chemin']] if M.lister(self.desk)[0]['type_acte'] == 'convention_honoraires' else self.nc.files[prods[1]['docx_chemin']]
        with zipfile.ZipFile(io.BytesIO(modele)) as a, zipfile.ZipFile(io.BytesIO(produit)) as b:
            for nom in ('word/styles.xml', 'word/numbering.xml', 'word/header1.xml', 'word/footer1.xml'):
                self.assertEqual(a.read(nom), b.read(nom), nom)
        # rien d'existant n'a été remplacé ; aucun envoi (aucune opération de signature préparée)
        self.assertFalse([e for e in self.nc.ecritures if e[0] == 'remplacement'])
        self.assertTrue(all(p in self.nc.files for p in existant))
        CX.ensure_schema(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM connexion_ops5652').fetchone()[0], 0)
        # registre commun des livrables : Word et PDF inscrits
        chemins = {r[0] for r in self.desk.db.execute('SELECT path FROM prepared_items5689 WHERE matter_id=?', (MID,))}
        self.assertTrue({p['pdf_chemin'] for p in prods} <= chemins)

    def test_C1_rejeu_meme_cle_et_seconde_production_sous_un_nom_libre(self):
        self.complet()
        self.modeles_valides()
        et = self.etat()
        cle = self.cle()
        r1 = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], cle, self.nc)
        nb = len(self.nc.files)
        r2 = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], cle, self.nc)
        self.assertTrue(r2.get('rejoue'))
        self.assertEqual(len(self.nc.files), nb)
        r3 = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        self.assertNotEqual(r1['productions'][0]['pdf_chemin'], r3['productions'][0]['pdf_chemin'])
        self.assertFalse([e for e in self.nc.ecritures if e[0] == 'remplacement'])

    def test_C1_refus_motives_avant_toute_ecriture(self):
        et = self.etat()
        with self.assertRaisesRegex(Stop, 'questionnaire_incomplet'):
            Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        self.complet()
        et = self.etat()
        with self.assertRaisesRegex(Stop, 'modele_a_valider'):
            Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'] - 1, self.cle(), self.nc)
        with self.assertRaisesRegex(Stop, 'documents_requis'):
            Q.produire(self.desk, AVOCAT, MID, [], et['revision'], self.cle(), self.nc)
        # modèle du cabinet avec une zone inconnue du questionnaire : refus nommé, rien n'est écrit
        nom, raw = T.trame('lettre_mission')
        z = zipfile.ZipFile(io.BytesIO(raw))
        parts = {n: z.read(n) for n in z.namelist()}
        parts['word/document.xml'] = parts['word/document.xml'].replace(b'axh:droit_applicable', b'axh:clause_speciale')
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as zz:
            for n, d in parts.items():
                zz.writestr(n, d)
        m = M.importer(self.desk, AVOCAT[0], AVOCAT[1], out.getvalue(), 'Lettre du cabinet', 'lettre_mission', 'FR', '', '', self.cle())
        M.valider(self.desk, AVOCAT[0], AVOCAT[1], {'valider_modele': True}, m['id'], m['sha256'], self.cle())
        avant = dict(self.nc.files)
        r = self.appel('produire', {'d': MID, 'version': et['revision'], 'cle': self.cle(), 'type_lettre_mission': True})
        self.assertEqual((r['status'][:3], r['json']['error']), ('409', 'zones_inconnues'))
        self.assertIn('clause_speciale', r['json']['message'])
        self.assertEqual(self.nc.files, avant)

    def test_C1_pdf_indisponible_ou_texte_non_retrouve_dit_tel_quel(self):
        self.complet()
        self.modeles_valides()
        et = self.etat()
        with patch('agent.pieces510.docx_to_pdf', return_value=None):
            r = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        p = r['productions'][0]
        self.assertEqual((p['etat_docx'], p['etat_pdf'], p['pdf_chemin']), ('pret', 'indisponible', ''))
        with patch('agent.pieces510.docx_to_pdf', side_effect=lambda raw, timeout=120: pdf_de_lignes(['Convention', 'texte tronqué'])):
            r = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        p = r['productions'][0]
        self.assertEqual(p['etat_pdf'], 'a_relire')
        self.assertIn('client_nom', p['controle_pdf']['manquants'])
        with patch('agent.pieces510.docx_to_pdf', return_value=b'%PDF-1.4 abime'):
            r = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        self.assertEqual(r['productions'][0]['etat_pdf'], 'non_conforme')

    def test_C1_pdf_reel_par_libreoffice_si_le_poste_l_a(self):
        """Conversion réelle (LibreOffice du poste) : le PDF produit depuis les trames est rouvert, ses pages comptées et son texte relu."""
        from agent.portable import which
        if not which('libreoffice'):
            self.skipTest('LibreOffice absent : conversion réelle non essayée sur ce poste')
        self.complet()
        self.modeles_valides()
        et = self.etat()
        with patch('agent.pieces510.docx_to_pdf', side_effect=CONVERSION_REELLE):
            r = Q.produire(self.desk, AVOCAT, MID, list(Q.TYPES_DOC), et['revision'], self.cle(), self.nc)
        for p in r['productions']:
            self.assertEqual(p['etat_pdf'], 'verifie', p['controle_pdf'])
            self.assertGreaterEqual(p['pdf_pages'], 1)

    def test_C1_verification_du_pdf_compte_les_pages(self):
        lignes = ['Ligne %d' % i for i in range(95)]
        c = Q.verifier_pdf(pdf_de_lignes(lignes), {'a': 'Ligne 94', 'b': 'Ligne 3\nLigne 50'})
        self.assertEqual((c['ok'], c['pages'], c['manquants']), (True, 3, []))
        self.assertEqual(Q.verifier_pdf(b'pas un pdf', {})['lisible'], False)

    def test_C1_vue_et_signature_existante_proposee_sur_le_pdf(self):
        self.complet()
        self.modeles_valides()
        et = self.etat()
        r = Q.produire(self.desk, AVOCAT, MID, ['convention_honoraires'], et['revision'], self.cle(), self.nc)
        html = Q.vue_html(self.desk, AVOCAT, '/p', {'id': MID})
        self.assertIn('Données retenues', html)
        self.assertIn(e_html(r['productions'][0]['pdf_nom']), html)
        self.assertIn('Paramètres › Connexions', html)          # aucune connexion de signature : renvoi vers les Paramètres
        self.assertNotIn('snake', html)
        with patch.object(CX, '_connections_for', return_value=[{'provider': 'youtrust'}]):
            html = Q.vue_html(self.desk, AVOCAT, '/p', {'id': MID})
        self.assertIn('data-api="m5652/outil/preparer"', html)
        self.assertIn('value="%s"' % e_html(r['productions'][0]['pdf_chemin']), html)
        self.assertIn('rien n’est envoyé', html)

    def test_C1_lien_depuis_gestion_et_page_du_dossier(self):
        from agent import dossier5679
        html = Q.lien_gestion('/p', {'id': MID})
        self.assertIn('vue=mission-conseil', html)
        self.assertIn("view == 'mission-conseil'", open(dossier5679.__file__, encoding='utf-8').read())


def e_html(texte):
    from html import escape
    return escape(texte, quote=True)


# ------------------------------------------------------------------------------------------------ C2 : Docassemble facultatif
class C2Docassemble(Base):
    def setUp(self):
        super().setUp()
        Gestionnaire.etat = self.serveur = Etat()
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Gestionnaire)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = 'http://127.0.0.1:%d' % self.httpd.server_address[1]

    def regler(self, session=True):
        vue = CX.save(self.desk, 'cabinet', 'administrateur', {'provider': DA.PROVIDER, 'portee': 'cabinet', 'base_url': self.base, 'api_key': CLE_API,
                                                                'cap_questionnaire_read': True, 'cap_questionnaire_session': session})
        return CX.test(self.desk, 'cabinet', 'administrateur', vue['id'])

    def approuver(self, variables=('client_representant', 'objet_mission')):
        return self.appel('approuver', {'cle': self.cle(), 'entretien': ENTRETIEN, 'titre': 'Mission de conseil (long)', 'relu': True,
                                        **{'var_' + v: True for v in variables}}, who=ADMIN, module=DA)

    def test_C2_sans_docassemble_le_formulaire_natif_suffit(self):
        self.assertFalse(DA.configure(self.desk))
        self.assertEqual(DA.panneau_html(self.desk, '/p', self.etat()), '')
        self.assertNotIn('Docassemble', Q.vue_html(self.desk, AVOCAT, '/p', {'id': MID}))
        self.assertEqual(self.serveur.requetes, [])

    def test_C2_fiche_de_connexion_cle_au_coffre_et_test_sans_effet(self):
        self.assertNotIn(DA.PROVIDER, CX.PROVIDERS)                                # fiche à part, hors des outils de l'agent
        self.assertEqual(CX._spec(DA.PROVIDER)['label'], 'Docassemble (instance du cabinet)')
        self.assertEqual(CX.FAMILIES['questionnaires'], 'Questionnaires')
        r = self.regler()
        self.assertTrue(r['ok'], r)
        self.assertEqual(self.serveur.requetes[-1][:2], ('GET', '/api/user'))
        self.assertEqual(self.serveur.requetes[-1][4], CLE_API)                 # clé en en-tête seulement
        self.assertNotIn(CLE_API, json.dumps(self.serveur.requetes[-1][2]))     # jamais dans l'adresse
        row = DA.connexion(self.desk)
        self.assertNotIn(CLE_API, row['params_json'] + row['secrets_json'] + row['identity_json'])
        html = CX.settings_html(self.desk, '/p', 'cabinet', 'administrateur')
        self.assertIn('Docassemble (instance du cabinet)', html)
        self.assertIn('À qualifier', html)
        self.assertNotIn(CLE_API, html)
        self.assertTrue(DA.configure(self.desk))
        ad = CX.adapter(self.desk, DA.connexion(self.desk))                           # qualification des capacités : lectures sans effet
        self.assertEqual(ad.call('questionnaire.read', {})['paquets'], 2)
        self.assertEqual(ad.call('questionnaire.session', {})['compte'], 'instance@example.test')
        self.assertEqual(self.serveur.sessions, {})

    def test_C2_approbation_reservee_a_l_administrateur_version_figee(self):
        self.regler()
        r = self.appel('approuver', {'cle': self.cle(), 'entretien': ENTRETIEN, 'titre': 'X', 'relu': True}, module=DA)
        self.assertEqual(r['status'][:3], '403')
        for entretien in ('https://git.example.test/questions.yml', 'docassemble.x:data/questions/../secret.yml', 'question: |\n  code: os.system("x")'):
            r = self.appel('approuver', {'cle': self.cle(), 'entretien': entretien, 'titre': 'X', 'relu': True}, who=ADMIN, module=DA)
            self.assertEqual(r['json']['error'], 'entretien_invalide')
        r = self.appel('approuver', {'cle': self.cle(), 'entretien': ENTRETIEN, 'titre': 'X'}, who=ADMIN, module=DA)
        self.assertEqual(r['json']['error'], 'relecture_requise')
        r = self.approuver()
        self.assertEqual(r['status'][:3], '200', r['json'])
        q = DA.approuves(self.desk)[0]
        self.assertEqual((q['paquet'], q['version_paquet'], json.loads(q['variables'])), ('docassemble.cabinetessai', '1.0.0', ['client_representant', 'objet_mission']))
        self.assertEqual(len(q['empreinte']), 64)
        self.assertIn('Mission de conseil (long)', DA.section_html(self.desk, '/p', 'cabinet', 'administrateur'))
        r = self.appel('approuver', {'cle': self.cle(), 'entretien': 'docassemble.absent:data/questions/x.yml', 'titre': 'X', 'relu': True}, who=ADMIN, module=DA)
        self.assertEqual(r['json']['error'], 'paquet_absent')

    def test_C2_parcours_complet_session_reprise_comme_source_jamais_comme_reponse(self):
        self.regler()
        self.approuver()
        self.repondre({'objet_mission': 'Audit du contrat (réponse de l’avocat)'})
        qid = DA.approuves(self.desk)[0]['id']
        r = DA.lancer(self.desk, AVOCAT, MID, qid, self.cle())
        self.assertEqual(r['etat'], 'en_cours')
        self.assertEqual(r['transmis'], ['objet_mission'])                       # valeur connue transmise, variable déclarée seulement
        self.assertEqual([c['nom'] for c in r['question']['champs']], ['client_representant', 'urgence'])
        s = self.desk.db.execute('SELECT * FROM docassemble56117_sessions').fetchone()
        self.assertNotIn('secret-essai', json.dumps(dict(s)))                    # secret de session au coffre, jamais en base
        self.assertTrue(DA._secret(self.desk, s['id']).startswith('secret-essai'))
        html = Q.vue_html(self.desk, AVOCAT, '/p', {'id': MID})
        self.assertIn('Qui représente le client ?', html)
        self.assertNotIn('secret-essai', html)
        # une variable hors de la question courante est refusée ; un autre compte n'ouvre pas la session
        with self.assertRaisesRegex(Stop, 'variable_inconnue'):
            DA.repondre(self.desk, AVOCAT, s['id'], {'objet_mission': 'x'}, s['revision'], self.cle())
        with self.assertRaisesRegex(Stop, 'introuvable'):
            DA.repondre(self.desk, ('autre@example.test', 'avocat'), s['id'], {'client_representant': 'x'}, s['revision'], self.cle())
        r = self.appel('repondre', {'cle': self.cle(), 'session': s['id'], 'version': s['revision'],
                                    'reponses': {'client_representant': 'Mme Alice MARTIN, présidente', 'urgence': 'non'}}, module=DA)
        self.assertEqual((r['status'][:3], r['json']['etat']), ('200', 'termine'), r['json'])
        poste = [x for x in self.serveur.requetes if x[0] == 'POST'][-1][3]
        self.assertEqual((poste['variables']['urgence'], poste['question_name'], poste['event_list']), (False, 'q_representant', ['client_representant']))
        r = self.appel('reprendre', {'cle': self.cle(), 'session': s['id']}, module=DA)
        self.assertEqual(r['json']['reprises'], ['client_representant', 'objet_mission'])
        et = self.etat()
        rep = self.champ('client_representant', et)
        self.assertEqual((rep['origine'], rep['valeur']), ('source', 'Mme Alice MARTIN, présidente'))
        self.assertTrue(rep['groupes'][0]['sources'][0].startswith('Questionnaire Docassemble — « Mission de conseil (long) »'))
        objet = self.champ('objet_mission', et)
        self.assertEqual((objet['origine'], objet['valeur']), ('avocat', 'Audit du contrat (réponse de l’avocat)'))
        # suppression de la session sur l'instance : geste explicite, réponses reprises conservées
        r = self.appel('supprimer', {'cle': self.cle(), 'session': s['id']}, module=DA)
        self.assertEqual(r['status'][:3], '200')
        self.assertEqual(self.serveur.requetes[-1][:2], ('DELETE', '/api/session'))
        self.assertFalse(DA._coffre(self.desk, s['id']).exists())
        self.assertEqual(self.champ('client_representant')['valeur'], 'Mme Alice MARTIN, présidente')

    def test_C2_paquet_modifie_sur_l_instance_bloque_le_lancement(self):
        self.regler()
        self.approuver()
        qid = DA.approuves(self.desk)[0]['id']
        self.serveur.version = '1.0.1'
        avant = len(self.serveur.sessions)
        with self.assertRaisesRegex(Stop, 'version_modifiee'):
            DA.lancer(self.desk, AVOCAT, MID, qid, self.cle())
        self.assertEqual(len(self.serveur.sessions), avant)
        r = self.appel('retirer', {'cle': self.cle(), 'questionnaire': qid, 'version': 1}, who=ADMIN, module=DA)
        self.assertEqual(r['status'][:3], '200')
        with self.assertRaisesRegex(Stop, 'questionnaire_retire'):
            DA.lancer(self.desk, AVOCAT, MID, qid, self.cle())

    def test_C2_capacite_session_non_activee_ou_instance_injoignable(self):
        self.regler(session=False)
        self.approuver()
        qid = DA.approuves(self.desk)[0]['id']
        with self.assertRaisesRegex(Stop, 'non_configure'):
            DA.lancer(self.desk, AVOCAT, MID, qid, self.cle())
        self.regler(session=True)
        self.httpd.shutdown()
        self.httpd.server_close()
        with self.assertRaisesRegex(Stop, 'instance_indisponible'):
            DA.lancer(self.desk, AVOCAT, MID, qid, self.cle())

    def test_C2_question_non_prise_en_charge_jamais_devinee(self):
        q = DA.normaliser_question({'questionType': 'fields', 'fields': [{'variable_name': "x['cle']", 'datatype': 'text'}]})
        self.assertFalse(q['pris_en_charge'])
        q = DA.normaliser_question({'questionType': 'signature', 'questionText': '<b>Signez</b>'})
        self.assertEqual((q['pris_en_charge'], q['texte']), (False, 'Signez'))
        q = DA.normaliser_question({'questionType': 'fields', 'fields': [{'variable_name': 'choix', 'datatype': 'radio', 'choices': []}]})
        self.assertFalse(q['pris_en_charge'])
        self.assertTrue(DA.normaliser_question({'questionType': 'deadend'})['fin'])

    def test_C2_routes_et_droits(self):
        self.assertFalse(DA.allowed('assistant', 'POST', DA.PREFIXE + 'lancer'))
        self.assertFalse(DA.allowed('avocat', 'POST', DA.PREFIXE + 'approuver'))
        self.assertTrue(DA.allowed('administrateur', 'POST', DA.PREFIXE + 'approuver'))
        self.assertFalse(DA.allowed('avocat', 'GET', DA.PREFIXE + 'lancer'))
        self.assertTrue(Q.allowed('assistant', 'GET', Q.PREFIXE + 'etat'))
        self.assertFalse(Q.allowed('assistant', 'POST', Q.PREFIXE + 'produire'))
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('avocat', 'POST', '/api440/' + Q.PREFIXE + 'produire'))
        self.assertFalse(standalone_auth.allowed('assistant', 'POST', '/api440/' + Q.PREFIXE + 'produire'))
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/' + DA.PREFIXE + 'approuver'))
        self.assertTrue(standalone_auth.allowed('avocat', 'POST', '/api440/' + DA.PREFIXE + 'lancer'))


if __name__ == '__main__':
    unittest.main()

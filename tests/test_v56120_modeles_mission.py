"""5.6.120 (lot MM) : moteur des modèles de mission et trois parcours de base (Prospect, Conseil, Contentieux), qualifiés de bout en bout.

Services réels (``modeles_mission56120``, ``questionnaire56117``, ``modele_docx56109``, ``honoraires5653``, ``livrables5689``,
``corrections56119``, ``pieces56117``, ``procedure568``, ``gestion56109``, ``mailbox``) ; stockage simulé (``Stockage`` de
``test_v5689_livrables``) ; conversion PDF simulée ou absente (générateur intégré) ; messagerie : faux serveur IMAP en mémoire
(``fake_imap440``) derrière la vraie ``Mailbox`` — aucun SMTP, aucun envoi. Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 et
toute connexion réseau sont refusées. Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
from email import policy
from email.parser import BytesParser
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch
import uuid
import zipfile

import test_v56117_questionnaire as t117
from fake_imap440 import FakeIMAP
from agent import modele_docx56109 as M, modeles_mission56120 as MM, questionnaire56117 as Q, trames56117 as T
from agent.common import Stop

AVOCAT = t117.AVOCAT
MID = 'DOS-001'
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
                 patch('smtplib.SMTP.connect', side_effect=AssertionError('envoi SMTP tenté')),
                 patch('smtplib.SMTP.send_message', side_effect=AssertionError('envoi SMTP tenté'))]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


def docx_de(paragraphes, titre=''):
    """DOCX simple (styles et numérotation des trames d'exemple) : un paragraphe « Corps » par ligne."""
    corps = ([T._p(titre, 'Titre')] if titre else []) + [T._p(p) for p in paragraphes]
    return T.paquet(T._document(corps))


def brouillons():
    out = []
    for uid, item in sorted(FakeIMAP.folders.get('Drafts', {}).items()):
        out.append((uid, item['flags'], BytesParser(policy=policy.default).parsebytes(item['raw'])))
    return out


class Base(t117.Base):
    def setUp(self):
        super().setUp()
        FakeIMAP.reset()
        secret = Path(self.f.c['state_dir']) / 'imap-mm120.secret'
        secret.write_text('mot-de-passe-fictif', encoding='utf-8')
        os.chmod(secret, 0o600)
        self.desk.c['mail'] = {**self.desk.c['mail'], 'enabled': True, 'password_file': str(secret), 'port': 993}
        p = patch('agent.mailbox.imaplib.IMAP4_SSL', FakeIMAP)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(MM, '_client', return_value=self.nc)
        p.start()
        self.addCleanup(p.stop)
        MM.ensure_schema(self.desk)
        self.k = 0

    def cle(self):
        self.k += 1
        return 'cle-mm120-%s-%04d' % (uuid.uuid4().hex[:8], self.k)

    def courriel(self, expediteur='prospect@example.test', objet='Analyse de nos conditions générales de vente'):
        cle = hashlib.sha256(b'courriel-prospect-mm120-' + expediteur.encode()).hexdigest()
        d = Path(self.f.c['state_dir']) / 'reports'
        d.mkdir(exist_ok=True)
        (d / (cle + '.json')).write_text(json.dumps({'sender': expediteur, 'subject': objet, 'message_id': '<demande-1@example.test>'}), encoding='utf-8')
        return cle

    def lancer(self, modele, who=AVOCAT, **plus):
        data = {'modele': modele, 'request_key': plus.pop('request_key', self.cle()), 'dossier': MID, 'origine': plus.pop('origine', 'dossier'), **plus}
        return MM.lancer(self.desk, who[0], who[1], data)

    def mission(self, carte):
        return MM._acces(self.desk, AVOCAT[0], AVOCAT[1], carte['id'])

    def repondre(self, carte, reponses):
        v = carte['modele120']
        return MM.repondre(self.desk, AVOCAT[0], AVOCAT[1], carte['id'], v['revision'], reponses)

    def retenir_tout(self, carte):
        qs = [q for q in carte['modele120']['manque']['questions'] if q['proposition'] is not None]
        self.assertTrue(qs, 'aucune proposition à retenir')
        return self.repondre(carte, {q['champ']: {'retenir': True} for q in qs})

    def completer(self, carte):
        manque = {q['champ'] for q in carte['modele120']['manque']['questions']}
        reponses = {'client_adresse': '12 rue des Lilas, Valbrune', 'avocat_nom': 'Maître Claire DURAND'}
        if 'client_nom' in manque:
            reponses['client_nom'] = 'SAS KERVILAC'
        if 'cabinet_nom' in manque:
            reponses['cabinet_nom'] = 'Cabinet ZORVAL Avocats'
        return self.repondre(carte, reponses)

    def etape(self, carte, ident):
        return next(x for x in carte['modele120']['etapes'] if x['id'] == ident)

    def question(self, carte, champ):
        return next((q for q in carte['modele120']['manque']['questions'] if q['champ'] == champ), None)


# Modèle d'essai du moteur (forme de l'ancien modèle d'exemple « fonds de commerce », remplacé en MM3 par le modèle n° 14 de ``modeles_metier56120``)
ESSAI = {
    'format': MM.FORMAT, 'id': 'essai_moteur', 'version': 1, 'statut': 'experimental', 'famille': 'societes', 'libelle': 'Essai du moteur',
    'objectif': 'Tenir un tableau de suivi calculé par le code.', 'role_avocat': 'Conseil', 'perimetre': ['Tenir le tableau de suivi'],
    'interdits': ['envoyer_courriel', 'signer_document', 'emettre_facture'],
    'declencheurs': {'groupes': [['essai du moteur', 'mission guidee']], 'exclus': []},
    'documents_entree': [{'id': 'bail', 'libelle': 'Bail commercial', 'genre': 'document', 'indispensable': False}],
    'questionnaire': {'format': 'axiorhub-questionnaire-1', 'champs': [
        {'id': 'prix', 'libelle': 'Prix envisagé (HT)', 'type': 'montant', 'groupe': 'economie', 'devise': 'EUR'},
        {'id': 'niveau', 'libelle': 'Niveau de complexité', 'type': 'choix', 'groupe': 'economie', 'options': MM.NIVEAUX}]},
    'etapes': [
        {'id': 'preparer', 'libelle': 'Préparer', 'action': 'suivi.prochaine', 'competence': 'controle_code', 'requiert': ['niveau']},
        {'id': 'tableau', 'libelle': 'Tableau', 'action': 'tableau.suivi', 'competence': 'controle_code', 'livrables': ['tableau'],
         'parametres': {'titre': 'Suivi', 'livrable': 'tableau', 'elements': [{'libelle': 'Bail commercial', 'document': ['bail']}, {'libelle': 'Prix', 'champ': 'prix'}]}},
        {'id': 'suivi', 'libelle': 'Prochaine action', 'action': 'suivi.prochaine', 'competence': 'controle_code', 'apres': ['tableau']}],
    'livrables': [{'id': 'tableau', 'role': 'document', 'libelle': 'Tableau de suivi', 'indispensable': True}],
    'controles_fin': ['livrables_indispensables', 'aucun_envoi'],
    'prochaine_action': {'libelle': 'Complétez le tableau.', 'suivi_jours': 0, 'detail': '', 'suivi': 'Point d’étape'}}


# ================================================================================================ 1. format et registre
class Format(unittest.TestCase):
    def test_trois_parcours_de_base_qualifies_et_vingt_modeles_experimentaux_declares(self):
        ids = {m['id']: m['statut'] for m in MM.catalogue()}
        self.assertEqual({k: v for k, v in ids.items() if v == 'qualifie'}, {'prospect': 'qualifie', 'conseil': 'qualifie', 'contentieux': 'qualifie'})
        self.assertEqual(len([v for v in ids.values() if v == 'experimental']), 20)   # MM3 : ``modeles_metier56120`` (dont « acquisition_fonds »)
        self.assertEqual(ids['acquisition_fonds'], 'experimental')
        for m in MM.MODELES.values():
            self.assertEqual(m['questionnaire']['format'], 'axiorhub-questionnaire-1')
            self.assertTrue(all(x['action'] in MM.ACTIONS for x in m['etapes']))

    def test_format_refuse_action_inconnue_ordre_et_livrable_orphelin(self):
        base = json.loads(json.dumps(ESSAI))
        base['id'] = 'essai_format'
        for modif, attendu in (
                (lambda m: m['etapes'][0].update(action='executer_du_code'), 'action inconnue'),
                (lambda m: m['etapes'][0].update(apres=['suivi']), 'dépend'),
                (lambda m: m['etapes'][1].update(livrables=[]), 'indispensable'),
                (lambda m: m['etapes'][0].update(requiert=['inexistant']), 'requiert'),
                (lambda m: m.update(format='autre'), 'format'),
                (lambda m: m.update(script='x'), 'clés admises')):
            m = json.loads(json.dumps(base))
            modif(m)
            with self.assertRaises(MM.ModeleInvalide) as ctx:
                MM.valider_modele(m)
            self.assertIn(attendu, str(ctx.exception))

    def test_un_nouveau_modele_se_declare_sans_toucher_au_moteur(self):
        m = json.loads(json.dumps(ESSAI))
        m.update(id='essai_vingt', libelle='Modèle d’essai', statut='experimental')
        try:
            MM.declarer(m)
            self.assertIn('essai_vingt', {x['id'] for x in MM.catalogue()})
        finally:
            MM.MODELES.pop('essai_vingt', None)

    def test_instruction_libre_reconnue_par_le_code(self):
        self.assertEqual(MM.detecter('Prépare la lettre de mission de ce prospect avec le PDF au brouillon'), 'prospect')
        self.assertEqual(MM.detecter('Voici les nouvelles conclusions adverses : mets à jour notre projet'), 'contentieux')
        self.assertEqual(MM.detecter('Prépare le projet de CGV sur la trame du cabinet'), 'conseil')
        # demandes ordinaires : jamais prises (devis seul, question, pièces)
        for t in ('Prépare un devis d’analyse de CGV à 800 € HT pour le prospect de ce mail', 'Quel est le délai d’appel ?',
                  'Prépare les pièces au soutien de ces conclusions', 'Crée une facture pour la lettre de mission du prospect'):
            self.assertEqual(MM.detecter(t), '', t)


# ================================================================================================ 2. parcours Prospect, de bout en bout
class Prospect(Base):
    def preparer(self, mail=True):
        self.cabinet()
        self.modeles_valides()
        return self.lancer('prospect', context={'mail_key': self.courriel()} if mail else {}, origine='courriel')

    def jusqu_au_brouillon(self):
        c = self.preparer()
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        return self.completer(c)

    def test_P1_lancement_questions_regroupees_et_propositions_sourcees(self):
        c = self.preparer()
        v = c['modele120']
        self.assertEqual(c['kind'], MM.KIND)
        self.assertTrue(c['id'].startswith('mm120-'))
        self.assertEqual(v['etat'], 'a_completer')
        self.assertEqual(set(v), {'id', 'revision', 'etat', 'etat_libelle', 'modele', 'objectif', 'manque', 'travaux', 'reste_a_verifier', 'prochaine', 'etapes',
                                  'empreinte', 'controles', 'note', 'validation', 'envoye', 'sources_officielles', 'continuite'})   # 5.6.120 (PV5) : suite de gestion
        q = self.question(c, 'client_courriel')
        self.assertEqual(q['proposition'], 'prospect@example.test')
        self.assertTrue(q['sources'] and 'Courriel reçu' in q['sources'][0]['titre'])
        # la demande est lue (branche indépendante) ; les honoraires attendent la prestation ; rien n'est retenu sans geste
        self.assertEqual(self.etape(c, 'demande')['etat'], 'fait')
        self.assertEqual(self.etape(c, 'honoraires')['etat'], 'a_completer')
        self.assertNotIn('client_courriel', self.mission(c)['reponses'])
        self.assertEqual(v['prochaine']['code'], 'completer')
        self.assertFalse(brouillons())

    def test_P2_honoraires_calcules_par_le_code_depuis_le_bareme(self):
        from agent import honoraires5653 as H
        c = self.preparer()
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        attendu = H.estimate(self.desk, {'mode': 'forfait', 'diligences': H.diligences_for(self.desk, 'Conditions générales de vente', 'standard')})
        q = self.question(c, 'honoraires_ht')
        self.assertEqual(q['proposition'], '%d.%02d' % divmod(attendu['propose_ht_cents'], 100))
        self.assertIn('Barème du cabinet', q['sources'][0]['titre'])
        self.assertEqual(self.etape(c, 'honoraires')['recus']['propose_ht_cents'], attendu['propose_ht_cents'])
        self.assertNotIn('honoraires_ht', self.mission(c)['reponses'])

    def test_P3_bout_en_bout_pdf_exact_joint_au_brouillon_verifie_stockage_et_brouillons(self):
        c = self.jusqu_au_brouillon()
        v = c['modele120']
        self.assertEqual(v['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in v['etapes']])
        m = self.mission(c)
        pdf = m['livrables']['lettre_pdf']
        word = m['livrables']['lettre_word']
        # Word : modèle du cabinet, styles et en-têtes conservés ; PDF : vrai PDF relu dans le stockage
        self.assertTrue(self.nc.files[word['chemin']].startswith(b'PK'))
        modele = M.octets_modele(self.desk, next(r for r in M.lister(self.desk) if r['type_acte'] == 'lettre_mission' and r['etat'] == 'valide'))
        with zipfile.ZipFile(io.BytesIO(modele)) as a, zipfile.ZipFile(io.BytesIO(self.nc.files[word['chemin']])) as b:
            for nom in ('word/styles.xml', 'word/numbering.xml', 'word/header1.xml', 'word/footer1.xml'):
                self.assertEqual(a.read(nom), b.read(nom), nom)
        self.assertTrue(self.nc.files[pdf['chemin']].startswith(b'%PDF-'))
        self.assertEqual(hashlib.sha256(self.nc.files[pdf['chemin']]).hexdigest(), pdf['sha256'])
        # Brouillons (faux IMAP) : UN brouillon, drapeau \Draft, bon destinataire, la pièce jointe est EXACTEMENT le PDF du stockage
        b = brouillons()
        self.assertEqual(len(b), 1)
        uid, flags, msg = b[0]
        self.assertIn('\\Draft', flags)
        self.assertEqual(str(msg['To']), 'prospect@example.test')
        self.assertEqual(str(msg['In-Reply-To']), '<demande-1@example.test>')
        pieces = list(msg.iter_attachments())
        self.assertEqual(len(pieces), 1)
        self.assertEqual(hashlib.sha256(pieces[0].get_payload(decode=True)).hexdigest(), pdf['sha256'])
        preuve = m['livrables']['courriel']['preuve']
        self.assertEqual((preuve['mode'], preuve['uid'], preuve['piece_sha256'], preuve['envoye']), ('imap', str(uid), pdf['sha256'], False))
        self.assertTrue(preuve['message_id'].startswith('<axiorhub-mm120-'))
        # registre commun : Word et PDF inscrits au dossier (même lecteur, même référence partout)
        chemins = {r[0] for r in self.desk.db.execute('SELECT path FROM prepared_items5689 WHERE matter_id=?', (MID,))}
        self.assertTrue({word['chemin'], pdf['chemin']} <= chemins)
        travaux = {t['id']: t for t in v['travaux']}
        self.assertTrue(travaux['lettre_pdf']['href'].startswith('/livrables/'))
        self.assertRegex(travaux['lettre_pdf']['reference'], r'^[0-9A-F]{4}-[0-9A-F]{4}$')
        self.assertEqual(v['prochaine']['code'], 'valider')
        self.assertFalse([x for x in FakeIMAP.log if x[0] == 'APPEND' and x[1] != 'Drafts'])

    def test_P4_rejeu_sans_doublon_ni_reecriture(self):
        cle = self.cle()
        self.cabinet()
        self.modeles_valides()
        c = self.lancer('prospect', request_key=cle, context={'mail_key': self.courriel()})
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        c = self.completer(c)
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        ecritures, appends = len(self.nc.ecritures), len([x for x in FakeIMAP.log if x[0] == 'APPEND'])
        # même clé : même mission ; reprise et vérification : aucun nouveau fichier, aucun nouveau dépôt
        again = self.lancer('prospect', request_key=cle, context={'mail_key': self.courriel()})
        self.assertEqual(again['id'], c['id'])
        c2 = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'brouillon': {}, 'lettre': {}})
        c3 = MM.verifier(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
        self.assertEqual(c3['modele120']['verification']['ecarts'], {})
        self.assertEqual((len(self.nc.ecritures), len([x for x in FakeIMAP.log if x[0] == 'APPEND'])), (ecritures, appends))
        self.assertEqual(len(brouillons()), 1)
        self.assertEqual(c2['modele120']['etat'], 'a_valider')
        with self.assertRaises(Stop) as ctx:
            self.lancer('prospect', request_key=cle, context={'mail_key': self.courriel('autre@example.test')})
        self.assertEqual(str(ctx.exception), 'requete_reutilisee_avec_autres_donnees')

    def test_P5_depot_incertain_partiel_sans_second_depot_aveugle(self):
        c = self.preparer()
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        perdu = {'n': 0}
        vraie = FakeIMAP.append

        def append_perdu(self_imap, folder, flags, stamp, raw):   # dépôt NON fait et réponse perdue
            perdu['n'] += 1
            raise OSError('réponse perdue')
        with patch.object(FakeIMAP, 'append', append_perdu):
            c = self.completer(c)
            self.assertEqual(self.etape(c, 'brouillon')['etat'], 'partiel')
            self.assertEqual(c['modele120']['etat'], 'partielle')
            self.assertTrue(c['modele120']['prochaine']['redeposer'])
            # reprise sans geste : on relit Brouillons, on ne redépose pas
            c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
            self.assertEqual(perdu['n'], 1)
        self.assertEqual(self.etape(c, 'brouillon')['etat'], 'partiel')
        self.assertTrue(self.mission(c)['etapes']['brouillon']['recus'].get('depot_brouillon', {}).get('message_id'))
        # geste de l'avocat après vérification : un seul dépôt
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'brouillon': {'redeposer': True}})
        self.assertEqual(self.etape(c, 'brouillon')['etat'], 'fait')
        self.assertEqual(len(brouillons()), 1)
        self.assertIs(FakeIMAP.append, vraie)

    def test_P6_depot_fait_reponse_perdue_rapproche_sans_doublon(self):
        c = self.preparer()
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        vraie = FakeIMAP.append

        def append_puis_perte(self_imap, *a):
            vraie(self_imap, *a)
            raise OSError('réponse perdue après le dépôt')
        with patch.object(FakeIMAP, 'append', append_puis_perte):
            c = self.completer(c)
        self.assertEqual(self.etape(c, 'brouillon')['etat'], 'fait')
        self.assertEqual(len(brouillons()), 1)

    def test_P7_sans_libreoffice_pdf_integre_relu_et_dit(self):
        with patch('agent.pieces510.docx_to_pdf', return_value=None):
            c = self.jusqu_au_brouillon()
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        m = self.mission(c)
        self.assertEqual(m['livrables']['lettre_pdf']['mode'], 'integre')
        self.assertTrue(any('sans LibreOffice' in r for r in c['modele120']['reste_a_verifier']))
        pieces = list(brouillons()[0][2].iter_attachments())
        self.assertEqual(hashlib.sha256(pieces[0].get_payload(decode=True)).hexdigest(), m['livrables']['lettre_pdf']['sha256'])

    def test_P8_sans_modele_valide_trame_par_defaut_dite_puis_modele_du_cabinet(self):
        # 5.6.121 (lot PM, PM2) : au premier usage, la mission ne bloque plus faute de modèle validé : la lettre est préparée sur la trame
        # PAR DÉFAUT et le résultat le dit ; dès que le modèle du cabinet est validé, une nouvelle mission l'utilise (il prime).
        self.cabinet()
        c = self.lancer('prospect', context={'mail_key': self.courriel()})
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        c = self.completer(c)
        e = self.etape(c, 'lettre')
        self.assertEqual(e['etat'], 'fait', e['message'])
        self.assertIn('trame par défaut', e['message'])
        m = self.mission(c)
        self.assertTrue(m['livrables']['lettre_word'].get('trame_defaut'))
        self.assertIn('trame par défaut', m['livrables']['lettre_word']['nom'])
        self.assertTrue(any('Trame par défaut' in r for r in c['modele120']['reste_a_verifier']))
        self.assertEqual(c['modele120']['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        self.modeles_valides()
        c2 = self.lancer('prospect', context={'mail_key': self.courriel()})
        c2 = self.repondre(c2, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c2 = self.retenir_tout(c2)
        c2 = self.completer(c2)
        self.assertEqual(self.etape(c2, 'lettre')['etat'], 'fait')
        self.assertNotIn('trame par défaut', self.etape(c2, 'lettre')['message'])
        self.assertFalse(self.mission(c2)['livrables']['lettre_word'].get('trame_defaut'))

    def test_P9_validation_par_empreinte_et_ecart_relu(self):
        c = self.jusqu_au_brouillon()
        with self.assertRaises(Stop):
            MM.valider(self.desk, t117.ASSISTANT[0], t117.ASSISTANT[1], c['id'], c['modele120']['empreinte'])
        with self.assertRaises(Stop) as ctx:
            MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], 'empreinte-perimee')
        self.assertEqual(str(ctx.exception), 'empreinte_perimee')
        v = MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], c['modele120']['empreinte'])
        self.assertEqual(v['modele120']['etat'], 'validee')
        self.assertFalse(v['modele120']['envoye'])
        # un fichier modifié hors d'AxiorHub : la vérification le voit, l'étape redevient partielle, rien n'est recréé
        pdf = self.mission(c)['livrables']['lettre_pdf']['chemin']
        self.nc.files[pdf] = self.nc.files[pdf] + b'%modifie'
        v = MM.verifier(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
        self.assertIn('lettre_pdf', v['modele120']['verification']['ecarts'])
        self.assertEqual(v['modele120']['etat'], 'partielle')


# ================================================================================================ 3. moteur : garanties communes
class Moteur(Base):
    def _modele_essai(self, ident, action_nom, ia=False):
        m = json.loads(json.dumps(ESSAI))
        m.update(id=ident, libelle='Essai du moteur', statut='experimental')
        m['etapes'] = [{'id': 'faire', 'libelle': 'Faire', 'action': action_nom, 'livrables': ['tableau'], 'ia': ia},
                       {'id': 'suivi', 'libelle': 'Suivi', 'action': 'suivi.prochaine', 'competence': 'controle_code'}]
        MM.declarer(m)
        self.addCleanup(MM.MODELES.pop, ident, None)

    def test_M1_livrable_indispensable_manquant_jamais_fait(self):
        MM.action('essai.sans_livrable')(lambda ctx: {'etat': 'fait', 'message': 'annoncé fait'})
        self.addCleanup(MM.ACTIONS.pop, 'essai.sans_livrable', None)
        self._modele_essai('essai_manquant', 'essai.sans_livrable')
        c = self.lancer('essai_manquant')
        self.assertEqual(self.etape(c, 'faire')['etat'], 'partiel')
        self.assertIn('Livrable indispensable manquant', self.etape(c, 'faire')['message'])
        self.assertEqual(self.etape(c, 'suivi')['etat'], 'fait')        # branche indépendante : elle continue
        self.assertEqual(c['modele120']['etat'], 'partielle')
        with self.assertRaises(Stop):
            MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], c['modele120']['empreinte'])

    def test_M2_ia_en_pause_les_autres_branches_continuent(self):
        self._modele_essai('essai_pause', 'tableau.suivi', ia=True)
        self.desk.setting('missions567:pause', True)
        c = self.lancer('essai_pause')
        self.assertEqual(self.etape(c, 'faire')['etat'], 'ia_en_pause')
        self.assertEqual(self.etape(c, 'suivi')['etat'], 'fait')
        self.desk.setting('missions567:pause', False)
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'])
        self.assertEqual(self.etape(c, 'faire')['etat'], 'fait')

    def test_M3_meme_objet_missions_dossier_produire(self):
        from agent import missions567, web567
        c = self.lancer('acquisition_fonds')
        self.assertIn(c['id'], [x['id'] for x in missions567.listing(self.desk, AVOCAT[0])])
        env = {'HTTP_X_AXIORHUB_USER': AVOCAT[0], 'HTTP_X_AXIORHUB_ROLE': AVOCAT[1]}
        out = web567.api(env, self.desk, {}, '', 'm567/mission', {'id': c['id']}, 'GET')
        self.assertEqual(json.loads(out['body'])['id'], c['id'])
        html = MM.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT[0], AVOCAT[1])
        self.assertIn('/p/missions#mission-' + c['id'], html)
        self.assertIn('data-mm120-lancer="prospect"', MM.section_produire('/p', MID))
        # une autre personne ne voit pas la mission (même 404 neutre)
        with self.assertRaises(Stop):
            MM.carte_mission(self.desk, c['id'], 'autre@example.test', 'avocat')

    def test_M4_dossier_requis_et_documents_du_dossier_seulement(self):
        with self.assertRaises(Stop) as ctx:
            MM.lancer(self.desk, AVOCAT[0], AVOCAT[1], {'modele': 'conseil', 'request_key': self.cle()})
        self.assertEqual(str(ctx.exception), 'dossier_requis')
        with self.assertRaises(Stop) as ctx:
            self.lancer('conseil', documents=['/Dossiers/AUTRE/contrat.docx'])
        self.assertEqual(str(ctx.exception), 'source_mission_autre_dossier')
        self.assertTrue(MM.message('source_mission_autre_dossier'))

    def test_M5_routes_droits_et_messages_lisibles(self):
        self.assertTrue(MM.allowed('assistant', 'POST', MM.PREFIXE + 'repondre'))
        self.assertFalse(MM.allowed('assistant', 'POST', MM.PREFIXE + 'valider'))
        self.assertTrue(MM.allowed('avocat', 'GET', MM.PREFIXE + 'carte?id=x'))
        self.assertFalse(MM.allowed('avocat', 'DELETE', MM.PREFIXE + 'carte'))
        env = {'HTTP_X_AXIORHUB_USER': AVOCAT[0], 'HTTP_X_AXIORHUB_ROLE': AVOCAT[1]}
        out = MM.api(env, self.desk, {}, '', MM.PREFIXE + 'carte', {'id': 'mm120-' + '0' * 24}, 'GET')
        self.assertEqual(out['status'][:3], '404')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        self.assertEqual(json.loads(out['body'])['message'], MM.MESSAGES['mission_absente'])

    def test_M6_depuis_l_assistant_sans_dossier_puis_avec(self):
        data = {'instruction': 'Prépare la lettre de mission pour ce prospect et joins le PDF', 'request_key': self.cle()}
        with patch('agent.docrequest520.rattachement', return_value={'dossier': None, 'candidats': []}):
            fil = MM.depuis_assistant(self.desk, data, AVOCAT[0], AVOCAT[1])
        self.assertEqual(fil['result']['text'], MM.MESSAGES['dossier_requis'])
        c = MM.depuis_assistant(self.desk, {**data, 'matter': MID}, AVOCAT[0], AVOCAT[1])
        self.assertEqual(c['kind'], MM.KIND)
        self.assertIsNone(MM.depuis_assistant(self.desk, {'instruction': 'Quel temps fait-il ?', 'request_key': self.cle()}, AVOCAT[0], AVOCAT[1]))


# ================================================================================================ 4. parcours Conseil, de bout en bout
CONTRAT = '/Dossiers/DEMO/10_Pieces/CGV KERVILAC (client).docx'
CLAUSES = ['CONDITIONS GÉNÉRALES DE VENTE', 'Article 1 – Objet : les présentes conditions générales de vente régissent les ventes de la société KERVILAC.',
           'Article 2 – Prix : les prix sont indiqués hors taxes et payables à trente jours.',
           'Article 3 – Droit applicable : les présentes sont soumises au droit français.']


class Conseil(Base):
    def preparer(self):
        self.nc.add(CONTRAT, docx_de(CLAUSES))
        m = MM.importer_trame_contrat(self.desk, AVOCAT[0], AVOCAT[1], self.cle())
        M.valider(self.desk, AVOCAT[0], AVOCAT[1], {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], self.cle())
        c = self.lancer('conseil', documents=[CONTRAT], instruction='Refonte des CGV de KERVILAC : clause de prix à revoir')
        self.assertEqual(self.etape(c, 'lecture')['etat'], 'fait')
        c = self.retenir_tout(c)
        c = self.repondre(c, {'client_nom': 'SAS KERVILAC', 'position_client': 'Vendeur ou prestataire', 'niveau': 'Standard',
                              'points_prioritaires': 'Pénalités de retard\nClause de réserve de propriété'})
        return self.retenir_tout(c)

    def test_C1b_modele_importe_du_cabinet_avec_ses_propres_questions(self):
        # 5.6.122 (lot MT) : modèle du cabinet aux zones posées depuis ses blancs ([DENOMINATION], « Prix : …… euros ») ; la mission ne
        # connaît pas ces questions : elle produit quand même le projet et dit ce qui reste à compléter (rien d'inventé)
        from agent import blancs56122 as B
        from faux_pec56121 import docx_paragraphes
        raw = docx_paragraphes(['CONDITIONS GÉNÉRALES DE VENTE DE [DENOMINATION]', 'Prix : ........ euros hors taxes.', 'Texte fixe du modèle.'])
        octets, _a = B.transformer(raw, [dict(x, garder=True) for x in B.reperer(raw)])
        m = M.importer(self.desk, AVOCAT[0], AVOCAT[1], octets, 'CGV du cabinet', 'contrat', 'FR', '', 'cadre', self.cle())
        M.valider(self.desk, AVOCAT[0], AVOCAT[1], {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], self.cle())
        self.nc.add(CONTRAT, docx_de(CLAUSES))
        c = self.lancer('conseil', documents=[CONTRAT], instruction='Refonte des CGV de KERVILAC : clause de prix à revoir')
        c = self.retenir_tout(c)
        c = self.repondre(c, {'client_nom': 'SAS KERVILAC', 'position_client': 'Vendeur ou prestataire', 'niveau': 'Standard',
                              'points_prioritaires': 'Pénalités de retard'})
        c = self.retenir_tout(c)
        projet = self.etape(c, 'projet')
        self.assertEqual(projet['etat'], 'fait', projet['message'])
        self.assertIn('À compléter dans le document', projet['message'])
        self.assertIn('Denomination', projet['message'])

    def test_C1_questions_ciblees_projet_sur_la_trame_styles_conserves_apres_reouverture(self):
        c = self.preparer()
        self.assertEqual(self.etape(c, 'projet')['etat'], 'fait', self.etape(c, 'projet')['message'])
        m = self.mission(c)
        self.assertEqual(m['reponses']['type_document']['valeur'], 'Conditions générales de vente')
        self.assertEqual(m['reponses']['droit_applicable']['valeur'], 'Droit français')
        projet = m['livrables']['projet_word']
        modele = M.octets_modele(self.desk, next(r for r in M.lister(self.desk) if r['type_acte'] == 'contrat'))
        produit = self.nc.files[projet['chemin']]
        with zipfile.ZipFile(io.BytesIO(modele)) as a, zipfile.ZipFile(io.BytesIO(produit)) as b:
            for nom in ('word/styles.xml', 'word/numbering.xml', 'word/header1.xml', 'word/footer1.xml'):
                self.assertEqual(a.read(nom), b.read(nom), nom)
        texte = '\n'.join(MM._texte_docx(produit))
        for clause in CLAUSES:
            self.assertIn(clause, texte)
        self.assertIn('Pénalités de retard', texte)
        self.assertTrue(projet['controle_styles'])
        # texte proposé gardé pour l'apprentissage des corrections (comparaison avec la version que l'avocat validera)
        garde = self.desk.db.execute('SELECT texte FROM corrections56119_textes WHERE document_id=?', (projet['document_id'],)).fetchone()
        self.assertIn(CLAUSES[2], garde['texte'])
        # comparaison faite, puis la version remise attend le geste de l'avocat : pas « à valider »
        self.assertEqual(self.etape(c, 'comparaison')['etat'], 'fait')
        self.assertEqual(self.etape(c, 'remise')['etat'], 'geste')
        self.assertEqual(c['modele120']['etat'], 'geste')
        self.assertEqual(c['modele120']['prochaine']['code'], 'geste')

    def test_C2_comparaison_des_modifications_de_l_avocat_puis_version_remise_et_diligence(self):
        c = self.preparer()
        chemin = self.mission(c)['livrables']['projet_word']['chemin']
        # l'avocat corrige le projet dans son éditeur : une phrase changée
        docx = self.nc.files[chemin]
        with zipfile.ZipFile(io.BytesIO(docx)) as z:
            xml = z.read('word/document.xml').decode('utf-8').replace('payables à trente jours', 'payables à quarante-cinq jours fin de mois')
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as w:
                for n in z.namelist():
                    w.writestr(n, xml if n == 'word/document.xml' else z.read(n))
            corrige = out.getvalue()
        self.nc.files[chemin] = corrige
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'comparaison': {}})
        m = self.mission(c)
        md = self.nc.files[m['livrables']['comparaison']['chemin']].decode('utf-8')
        self.assertIn('quarante-cinq jours fin de mois', md)
        self.assertEqual(m['livrables']['projet_word']['sha256'], hashlib.sha256(corrige).hexdigest())
        # version remise : la version ACTUELLE (corrigée) conservée telle quelle, avec sa preuve
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'remise': {'remise': True, 'preuve': 'Remis au client par courriel le 8 décembre'}})
        m = self.mission(c)
        remise = m['livrables']['version_remise']
        self.assertEqual(self.nc.files[remise['chemin']], corrige)
        self.assertNotEqual(remise['chemin'], chemin)
        self.assertEqual(remise['remis']['preuve'], 'Remis au client par courriel le 8 décembre')
        # diligence inscrite à la préfacturation, durée inconnue (jamais zéro), rien de facturé
        row = self.desk.db.execute("SELECT * FROM prefact_diligences56109 WHERE matter=?", (MID,)).fetchone()
        self.assertIsNotNone(row)
        self.assertIsNone(row['minutes'])
        self.assertEqual(c['modele120']['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        self.assertEqual(MM.verifier(self.desk, AVOCAT[0], AVOCAT[1], c['id'])['modele120']['verification']['ecarts'], {})

    def test_C3_sans_modele_du_cabinet_valide_trame_par_defaut_dite(self):
        # 5.6.121 (lot PM, PM2) : plus de blocage au premier usage : projet sur la trame par défaut, dit dans le message et le livrable
        self.nc.add(CONTRAT, docx_de(CLAUSES))
        c = self.lancer('conseil', documents=[CONTRAT])
        c = self.retenir_tout(c)
        c = self.repondre(c, {'client_nom': 'SAS KERVILAC', 'position_client': 'Vendeur ou prestataire', 'niveau': 'Simple'})
        e = self.etape(c, 'projet')
        self.assertEqual(e['etat'], 'fait', e['message'])
        self.assertIn('trame par défaut', e['message'])
        liv = self.mission(c)['livrables']['projet_word']
        self.assertTrue(liv.get('trame_defaut'))
        texte = '\n'.join(MM._texte_docx(self.nc.files[liv['chemin']]))
        self.assertIn('Trame par défaut', texte)
        self.assertIn('SAS KERVILAC', texte)
        self.assertEqual(self.etape(c, 'honoraires')['etat'], 'fait')      # branche indépendante


# ================================================================================================ 5. parcours Contentieux, de bout en bout
DOSSIER_BR = '/Dossiers/DEMO/20_Actes_et_conclusions/90_AxiorHub_Brouillons'
ADV1 = '/Dossiers/DEMO/30_Procedure/Conclusions adverses n1.docx'
ADV2 = '/Dossiers/DEMO/30_Procedure/Conclusions adverses n2.docx'
ADV3 = '/Dossiers/DEMO/30_Procedure/Conclusions adverses n3.docx'
PROJET = DOSSIER_BR + '/Projet de conclusions DURAND.docx'
V1 = ['CONCLUSIONS EN DÉFENSE', 'Pour : SAS ZORVAL', 'Contre : Monsieur DURAND', 'Le contrat du 2 janvier 2026 a été exécuté par la société ZORVAL.',
      'La demande de Monsieur DURAND est infondée.', 'PAR CES MOTIFS', 'Débouter Monsieur DURAND de toutes ses demandes.']
V2 = V1[:5] + ['En outre, la clause de non-concurrence invoquée est nulle faute de contrepartie (pièce adverse n° 4).',
               'L’affaire est renvoyée à l’audience de plaidoirie du 12 mars 2027 à 14 heures.'] + V1[5:] + [
    'Condamner Monsieur DURAND à payer 5 000 euros au titre de l’article 700 du code de procédure civile.']
V3 = V2 + ['Ordonner l’exécution provisoire de la décision à intervenir.']
PROPOSE = ['CONCLUSIONS EN RÉPONSE', 'Pour : Monsieur DURAND', 'Le contrat du 2 janvier 2026 lie les parties.',
           'La société ZORVAL a manqué à ses obligations.', 'PAR CES MOTIFS', 'Condamner la SAS ZORVAL à payer 10 000 euros.',
           'BORDEREAU DE PIÈCES COMMUNIQUÉES', 'Pièce n° 1 : Contrat du 2 janvier 2026', 'Pièce n° 2 : Mise en demeure du 3 mars 2026']


class Contentieux(Base):
    def corriger(self, chemin, avant, apres):
        docx = self.nc.files[chemin]
        with zipfile.ZipFile(io.BytesIO(docx)) as z:
            xml = z.read('word/document.xml').decode('utf-8')
            self.assertIn(avant, xml)
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as w:
                for n in z.namelist():
                    w.writestr(n, xml.replace(avant, apres) if n == 'word/document.xml' else z.read(n))
        self.nc.files[chemin] = out.getvalue()

    def preparer(self):
        from agent import corrections56119, livrables5689 as liv
        self.nc.add(ADV1, docx_de(V1))
        self.nc.add(ADV2, docx_de(V2))
        propose = docx_de(PROPOSE)
        self.nc.add(PROJET, propose)
        sha = hashlib.sha256(propose).hexdigest()
        liv.ensure_schema(self.desk)
        liv.observe(self.desk, {'service': 'essai_contentieux', 'object': 'projet-1', 'version': sha, 'matter': MID, 'kind': 'conclusions', 'path': PROJET,
                                'sha256': sha, 'title': 'Projet de conclusions DURAND', 'state': 'verified'})
        r = self.desk.db.execute('SELECT document_id, version_id FROM prepared_items5689 WHERE path=?', (PROJET,)).fetchone()
        corrections56119.garder_version(self.desk, r['document_id'], r['version_id'], '\n'.join(PROPOSE))
        self.desk.db.commit()
        # l'avocat a corrigé le projet proposé par AxiorHub
        self.corriger(PROJET, 'a manqué à ses obligations', 'a gravement manqué à ses obligations contractuelles')

    def test_K1_nouveautes_sourcees_dates_arguments_mise_a_jour_corrections_conservees(self):
        self.preparer()
        c = self.lancer('contentieux', documents=[ADV1, ADV2, PROJET], instruction='Voici les nouvelles conclusions adverses : mets à jour notre projet')
        etats = {x['id']: (x['etat'], x['message']) for x in c['modele120']['etapes']}
        for e_ in ('classement', 'nouveautes', 'arguments', 'mise_a_jour', 'bordereau'):
            self.assertEqual(etats[e_][0], 'fait', (e_, etats[e_]))
        m = self.mission(c)
        nouveautes = m['etapes']['nouveautes']['recus']['_liste']
        textes = [x['texte'] for x in nouveautes]
        self.assertTrue(any('non-concurrence' in t for t in textes))
        self.assertTrue(any('article 700' in t and x['nature'] == 'demande' for x, t in zip(nouveautes, textes)))
        self.assertFalse(any(t == V1[3] for t in textes))                 # rien de connu n'est présenté comme nouveau
        self.assertEqual(next(x for x in nouveautes if 'non-concurrence' in x['texte'])['pieces'], ['4'])
        self.assertTrue(all(x['source'] == ADV2 and x['n'] >= 1 for x in nouveautes))
        # projet mis à jour : nouveau fichier ; la correction de l'avocat conservée ; section insérée avant le dispositif ; styles identiques
        maj = m['livrables']['projet_maj']
        self.assertNotEqual(maj['chemin'], PROJET)
        texte = MM._texte_docx(self.nc.files[maj['chemin']])
        self.assertIn('La société ZORVAL a gravement manqué à ses obligations contractuelles.', texte)
        self.assertNotIn('La société ZORVAL a manqué à ses obligations.', texte)
        i_section = next(i for i, x in enumerate(texte) if x.startswith('Réponse aux nouveaux moyens adverses'))
        self.assertLess(i_section, texte.index('PAR CES MOTIFS'))
        self.assertGreaterEqual(m['etapes']['mise_a_jour']['recus']['corrections_conservees'], 1)
        with zipfile.ZipFile(io.BytesIO(self.nc.files[PROJET])) as a, zipfile.ZipFile(io.BytesIO(self.nc.files[maj['chemin']])) as b:
            for nom in ('word/styles.xml', 'word/numbering.xml', 'word/header1.xml', 'word/footer1.xml'):
                self.assertEqual(a.read(nom), b.read(nom), nom)
        # le fichier de l'avocat n'a pas été touché
        self.assertNotIn(('remplacement', PROJET), self.nc.ecritures)
        # bordereau : les deux pièces du projet, Word et PDF
        bw = m['livrables']['bordereau_word']
        self.assertIn('Mise en demeure du 3 mars 2026', '\n'.join(MM._texte_docx(self.nc.files[bw['chemin']])))
        self.assertTrue(self.nc.files[m['livrables']['bordereau_pdf']['chemin']].startswith(b'%PDF-'))
        self.assertEqual(m['etapes']['bordereau']['recus']['pieces'], 2)
        # dates à vérifier : relevées par le moteur de règles, avec leur passage, rien d'inscrit
        self.assertEqual(self.etape(c, 'dates')['etat'], 'fait', self.etape(c, 'dates')['message'])
        dates = m['livrables']['dates']['tableau']
        self.assertTrue(any('2027' in x['texte'] and 'audience' in x['passage'] for x in dates), dates)
        # la version remise attend le geste : rien n'est « terminé »
        self.assertEqual(c['modele120']['etat'], 'geste')
        self.assertFalse(brouillons())

    def test_K2_version_remise_preuve_compte_rendu_puis_reanalyse_sans_perdre_les_corrections(self):
        self.preparer()
        c = self.lancer('contentieux', documents=[ADV1, ADV2, PROJET])
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'remise': {'remise': True, 'preuve': 'Accusé RPVA fictif n° 2026-0001'}})
        m = self.mission(c)
        self.assertEqual(m['livrables']['version_remise']['remis']['preuve'], 'Accusé RPVA fictif n° 2026-0001')
        self.assertEqual(self.nc.files[m['livrables']['version_remise']['chemin']], self.nc.files[m['livrables']['projet_maj']['chemin']])
        self.assertEqual(self.etape(c, 'compte_rendu')['etat'], 'fait', self.etape(c, 'compte_rendu')['message'])
        b = brouillons()
        self.assertEqual(len(b), 1)
        self.assertEqual(str(b[0][2]['To']), 'client@example.test')
        corps = b[0][2].get_body(preferencelist=('plain',)).get_content()
        self.assertIn('non-concurrence', corps)
        self.assertIn('remises le', corps)
        self.assertEqual(c['modele120']['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        # réanalyse : l'avocat corrige encore la version mise à jour, une troisième écriture adverse arrive → nouvelle mise à jour
        maj = m['livrables']['projet_maj']['chemin']
        self.corriger(maj, 'Le contrat du 2 janvier 2026 lie les parties.', 'Le contrat signé le 2 janvier 2026 lie les parties.')
        self.nc.add(ADV3, docx_de(V3))
        c2 = self.lancer('contentieux', documents=[ADV2, ADV3, maj])
        m2 = self.mission(c2)
        self.assertEqual(self.etape(c2, 'mise_a_jour')['etat'], 'fait', self.etape(c2, 'mise_a_jour')['message'])
        texte = '\n'.join(MM._texte_docx(self.nc.files[m2['livrables']['projet_maj']['chemin']]))
        self.assertIn('gravement manqué à ses obligations contractuelles', texte)       # première correction
        self.assertIn('Le contrat signé le 2 janvier 2026 lie les parties.', texte)    # seconde correction
        self.assertIn('exécution provisoire', texte)
        self.assertEqual([x['texte'] for x in m2['etapes']['nouveautes']['recus']['_liste']], ['Ordonner l’exécution provisoire de la décision à intervenir.'])
        self.assertGreaterEqual(m2['etapes']['mise_a_jour']['recus']['corrections_conservees'], 1)

    def test_K3_ambiguite_du_projet_question_au_lieu_de_deviner(self):
        self.preparer()
        autre = DOSSIER_BR + '/Projet de conclusions DURAND (ancien).docx'
        self.nc.add(autre, docx_de(PROPOSE))
        c = self.lancer('contentieux', documents=[ADV1, ADV2, PROJET, autre])
        q = self.question(c, 'doc_projet')
        self.assertIsNotNone(q)
        self.assertEqual(self.etape(c, 'mise_a_jour')['etat'], 'a_completer')
        self.assertEqual(self.etape(c, 'nouveautes')['etat'], 'fait')    # les branches indépendantes continuent


if __name__ == '__main__':
    unittest.main()

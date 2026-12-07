"""5.6.118 (lot O, O1 et O2) : carte commune « Résultat à valider » (``resultat56118``).

Manifeste (rôle, chemin, empreinte, aperçu, état), empreinte d'ensemble invalidée par tout changement, « Reste à vérifier » jamais caché,
questions regroupées (trois à cinq d'abord, le reste replié), relecture des fichiers avant validation, routes (rôles, no-store, CSRF),
alignement de la carte des devis et factures (lot D), projet RPVA sans code (``envoi_portail56111``), fonction commune du PDF rouvert
(``questionnaire56117.pdf_rouvert``). Données fictives seulement ; aucun service réel.
"""
import hashlib
import io
import json
import unittest
from unittest.mock import patch

from agent import envoi_portail56111 as portail, factures56118 as F, resultat56118 as R, taches5614
from agent.common import Stop
import test_v56118_conclusions as C


class FauxStockage:
    def __init__(self, fichiers):
        self.fichiers = dict(fichiers)
        self.ecrits = []

    def stat(self, chemin):
        if chemin not in self.fichiers:
            raise Stop('http_404')
        return {'path': chemin}

    def download(self, info):
        return self.fichiers[info['path']]

    def put_file(self, chemin, data, mime):
        self.ecrits.append(chemin)
        self.fichiers[chemin] = data


class Manifeste(unittest.TestCase):
    def elements(self):
        return [R.element('acte_word', 'Conclusions', 'acte', '/D/c.docx', 'a' * 64, apercu='Texte  des   conclusions'),
                R.element('piece', 'Pièce n° 1', 'pieces', '/D/p1.pdf', 'b' * 64, pages=2, numero='1')]

    def test_empreinte_d_ensemble_changee_par_tout_changement(self):
        e = self.elements()
        base = R.empreinte(e, ['à vérifier'])
        self.assertEqual(base, R.empreinte([dict(x) for x in e], ['à vérifier']))
        for modif in ({'sha256': 'c' * 64}, {'chemin': '/D/autre.pdf'}, {'etat': 'a_verifier'}):
            autre = [dict(x) for x in e]
            autre[1].update(modif)
            self.assertNotEqual(base, R.empreinte(autre, ['à vérifier']), modif)
        self.assertNotEqual(base, R.empreinte(e, ['à vérifier', 'autre point']))
        self.assertNotEqual(base, R.empreinte(e[:1], ['à vérifier']))

    def test_carte_reste_a_verifier_et_aucun_envoi(self):
        carte = R.carte('', self.elements(), ['Pièce n° 7 manquante', ''])
        self.assertEqual(carte['titre'], 'Résultat à valider')
        self.assertEqual(carte['reste_a_verifier'], ['Pièce n° 7 manquante'])
        self.assertEqual(carte['comptes'], {'acte_word': 1, 'piece': 1})
        self.assertEqual(carte['elements'][0]['apercu'], 'Texte des conclusions')
        self.assertEqual(carte['elements'][0]['role_libelle'], 'Conclusions (Word)')
        self.assertFalse(carte['envoye'] or carte['depose'] or carte['signe'])
        self.assertIn('Rien n’a été envoyé', carte['note'])
        self.assertEqual(R.element('inconnu')['role'], 'document')

    def test_questions_regroupees_trois_a_cinq_ouvertes(self):
        decisions = [{'id': 'd1', 'kind': 'questions_resultat', 'payload': {'questions': [
            R.question('q%d' % i, 'Question %d' % i, 'indispensable' if i < 6 else 'facultatif') for i in range(8)]}},
            {'id': 'd2', 'kind': 'perimetre_lecture', 'question': 'Tout lire ?', 'payload': {'options': ['tout', 'essentielles']}},
            {'id': 'd3', 'kind': 'validation', 'payload': {}}]
        qs = R.questions_de(decisions)
        self.assertEqual(len(qs), 9)
        self.assertEqual({q['decision'] for q in qs}, {'d1', 'd2'})
        carte = R.carte('x', [], [], qs)
        self.assertEqual(sum(1 for q in carte['questions'] if q['ouverte']), 5)
        self.assertEqual(carte['questions'][0]['niveau_libelle'], 'Indispensable pour cette étape')
        peu = R.carte('x', [], [], [R.question('a', 'A', 'facultatif'), R.question('b', 'B', 'facultatif'), R.question('c', 'C', 'facultatif'), R.question('d', 'D', 'facultatif')])
        self.assertEqual(sum(1 for q in peu['questions'] if q['ouverte']), 3)

    def test_relire_signale_fichier_modifie_ou_absent(self):
        e = self.elements()
        stockage = FauxStockage({'/D/c.docx': b'x', '/D/p1.pdf': b'y'})
        e[0]['sha256'], e[1]['sha256'] = hashlib.sha256(b'x').hexdigest(), hashlib.sha256(b'y').hexdigest()
        self.assertEqual(R.relire(stockage, e), [])
        stockage.fichiers['/D/p1.pdf'] = b'modifie'
        self.assertEqual(len(R.relire(stockage, e)), 1)
        del stockage.fichiers['/D/c.docx']
        self.assertIn('introuvable', ' '.join(R.relire(stockage, e)))

    def test_droits_des_routes(self):
        self.assertTrue(R.allowed('assistant', 'GET', 'm56118/resultat/carte?mission=x'))
        self.assertTrue(R.allowed('assistant', 'POST', 'm56118/resultat/repondre'))
        self.assertFalse(R.allowed('assistant', 'POST', 'm56118/resultat/valider'))
        self.assertTrue(R.allowed('avocat', 'POST', 'm56118/resultat/valider'))
        self.assertFalse(R.allowed('invite', 'GET', 'm56118/resultat/carte'))
        self.assertFalse(R.allowed('avocat', 'DELETE', 'm56118/resultat/carte'))
        self.assertFalse(R.allowed('avocat', 'POST', 'm56118/resultat/envoyer'))


class PdfCommun(unittest.TestCase):
    def test_pdf_rouvert_ecrit_a_cote_sans_ecraser_et_controle(self):
        from agent import questionnaire56117 as Q
        stockage = FauxStockage({'/D/Acte.pdf': b'%PDF-existant'})
        with patch('agent.pieces510.docx_to_pdf', side_effect=lambda raw, timeout=120: C.pdf('CONCLUSIONS pour DURAND', 'RG 24/01234')):
            out = Q.pdf_rouvert(None, stockage, b'docx', '/D/Acte.docx', {'titre': 'CONCLUSIONS pour DURAND'})
        self.assertEqual(out['etat_pdf'], 'verifie')
        self.assertEqual(out['pdf_chemin'], '/D/Acte (2).pdf')
        self.assertEqual(stockage.fichiers['/D/Acte.pdf'], b'%PDF-existant')
        self.assertEqual(out['pdf_sha256'], hashlib.sha256(stockage.fichiers['/D/Acte (2).pdf']).hexdigest())
        with patch('agent.pieces510.docx_to_pdf', return_value=None):
            self.assertEqual(Q.pdf_rouvert(None, stockage, b'docx', '/D/Acte.docx', {})['etat_pdf'], 'indisponible')
        with patch('agent.pieces510.docx_to_pdf', side_effect=lambda raw, timeout=120: C.pdf('Autre texte')):
            self.assertEqual(Q.pdf_rouvert(None, stockage, b'docx', '/D/Acte.docx', {'titre': 'CONCLUSIONS pour DURAND'})['etat_pdf'], 'a_relire')


class Factures(unittest.TestCase):
    def test_carte_commune_des_devis_et_validation_sur_l_empreinte(self):
        fiche = {'type': 'devis', 'outil': 'invoice_ninja'}
        resultat = {'brouillon': {'reference': 'D-2026-0001', 'client': 'SAS KERVILAC', 'total_ttc_centimes': 96000},
                    'pdf': {'nom': 'Devis-D-2026-0001.pdf', 'sha256': 'a' * 64, 'taille': 1200},
                    'courriel': {'destinataire': 'compta@kervilac.example.test', 'objet': 'Devis', 'piece': 'Devis-D-2026-0001.pdf', 'piece_sha256': 'a' * 64, 'mode': 'imap'},
                    'reste_a_verifier': ['Relire le brouillon']}
        carte = F.carte_commune(fiche, resultat)
        self.assertEqual([e['role'] for e in carte['elements']], ['brouillon_facture', 'pdf_facture', 'projet_courriel'])
        self.assertEqual(carte['reste_a_verifier'], ['Relire le brouillon'])
        self.assertEqual(carte['source'], 'facture56118')
        self.assertFalse(carte['envoye'])
        resultat['pdf']['sha256'] = 'b' * 64
        self.assertNotEqual(F.carte_commune(fiche, resultat)['empreinte'], carte['empreinte'])


class Routes(C.Base):
    def env(self, methode='GET', corps=None, role='avocat', csrf='jeton-csrf', compte=C.AVOCAT):
        brut = json.dumps(corps or {}).encode()
        return {'REQUEST_METHOD': methode, 'HTTP_X_AXIORHUB_USER': compte, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'http://127.0.0.1:8797',
                'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}

    def test_carte_fichier_validation_et_refus(self):
        auth = {'origin': 'http://127.0.0.1:8797', 'csrf': 'jeton-csrf'}
        m, carte = self.jusquau_resultat()
        out = R.api(self.env(), self.desk, auth, '', 'm56118/resultat/carte', {'mission': m['id']}, 'GET')
        self.assertEqual(out['status'], '200 OK')
        self.assertIn('no-store', dict(out['headers'])['Cache-Control'])
        lue = json.loads(out['body'])
        self.assertEqual(lue['empreinte'], carte['empreinte'])
        self.assertTrue(lue['validable'])
        autre = R.api(self.env(compte='autre@example.test'), self.desk, auth, '', 'm56118/resultat/carte', {'mission': m['id']}, 'GET')
        self.assertEqual(autre['status'], '404 Not Found')
        piece = next(e for e in lue['elements'] if e['role'] == 'piece')
        f = R.api(self.env(), self.desk, auth, '', 'm56118/resultat/fichier', {'mission': m['id'], 'n': str(piece['n'])}, 'GET')
        self.assertEqual((f['status'], f['kind'], hashlib.sha256(f['body']).hexdigest()), ('200 OK', 'application/pdf', piece['sha256']))
        refus = R.api(self.env('POST', {'mission': m['id'], 'empreinte': carte['empreinte']}, role='assistant'), self.desk, auth, '', 'm56118/resultat/valider', {}, 'POST')
        self.assertEqual(refus['status'], '403 Forbidden')
        csrf = R.api(self.env('POST', {'mission': m['id'], 'empreinte': carte['empreinte']}, csrf='faux'), self.desk, auth, '', 'm56118/resultat/valider', {}, 'POST')
        self.assertEqual(csrf['status'], '403 Forbidden')
        perime = R.api(self.env('POST', {'mission': m['id'], 'empreinte': '0' * 64}), self.desk, auth, '', 'm56118/resultat/valider', {}, 'POST')
        self.assertEqual(perime['status'], '409 Conflict')
        ok = R.api(self.env('POST', {'mission': m['id'], 'empreinte': carte['empreinte']}), self.desk, auth, '', 'm56118/resultat/valider', {}, 'POST')
        self.assertEqual(ok['status'], '200 OK', ok['body'])
        self.assertEqual(json.loads(ok['body'])['etat'], 'validee')

    def test_projet_rpva_sans_code_et_remplacement(self):
        m, carte = self.jusquau_resultat()
        rpva = next(e for e in carte['elements'] if e['role'] == 'projet_rpva')
        row = portail._envoi(self.desk, rpva['origine'])
        acteur = (C.AVOCAT, 'avocat')
        vue = portail.vue(self.desk, acteur, row['id'])
        self.assertEqual(vue['etat'], 'projet')
        self.assertIsNone(vue['code'])
        self.assertFalse(vue['envoi_automatique'])
        with self.assertRaisesRegex(Stop, 'etat_incompatible'):
            portail.nouveau_code(self.desk, acteur, row['id'])
        pieces = [{'rang': p['ordre'], 'ref': 'l|%s|%s' % (p['document_id'], p['version_id'])} for p in portail._pieces(self.desk, row['id'])]
        nouveau = portail.projet(self.desk, acteur, {'cle': 'essai-remplacement-01', 'dossier': C.MID, 'destinataire': 'Greffe', 'objet': 'Conclusions corrigées',
                                                     'message': 'Texte corrigé.', 'pieces': pieces, 'remplace': row['id']})
        self.assertEqual(nouveau['etat'], 'projet')
        self.assertEqual(portail._envoi(self.desk, row['id'])['etat'], 'perimee')
        with self.assertRaisesRegex(Stop, 'cle_reutilisee'):
            portail.projet(self.desk, acteur, {'cle': 'essai-remplacement-01', 'dossier': C.MID, 'destinataire': 'Greffe', 'objet': 'Autre objet', 'message': 'x', 'pieces': pieces})
        with self.assertRaisesRegex(Stop, 'piece_hors_registre'):
            portail.projet(self.desk, acteur, {'cle': 'essai-hors-registre-01', 'dossier': C.MID, 'destinataire': 'Greffe', 'objet': 'x', 'message': 'x',
                                               'pieces': [{'rang': 1, 'ref': 'f|' + C.DOSSIER + '/Pièces/01 - Contrat de prestation.pdf'}]})
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            portail.activer_projet(self.desk, (C.AVOCAT, 'assistant'), nouveau['id'])

    def test_questions_repondues_par_la_route(self):
        auth = {'origin': 'http://127.0.0.1:8797', 'csrf': 'jeton-csrf'}
        m = self.tourner(self.mission('questions-route-0001')['id'])
        carte = taches5614.carte_resultat(self.desk, m['id'], C.AVOCAT)
        q = next(q for q in carte['questions'] if q['id'] == 'rpva:destinataire')
        out = R.api(self.env('POST', {'mission': m['id'], 'reponses': {q['decision']: {q['id']: 'Greffe du tribunal judiciaire'}}}), self.desk, auth, '',
                    'm56118/resultat/repondre', {}, 'POST')
        self.assertEqual(out['status'], '200 OK', out['body'])
        self.assertEqual(taches5614.get(self.desk, m['id'], C.AVOCAT)['answers']['rpva']['destinataire'], 'Greffe du tribunal judiciaire')
        deja = R.api(self.env('POST', {'mission': m['id'], 'reponses': {q['decision']: {q['id']: 'x'}}}), self.desk, auth, '', 'm56118/resultat/repondre', {}, 'POST')
        self.assertEqual(deja['status'], '409 Conflict')


if __name__ == '__main__':
    unittest.main()

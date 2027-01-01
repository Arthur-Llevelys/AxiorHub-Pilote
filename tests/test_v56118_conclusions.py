"""5.6.118 (lot O, cas 1) : « Réponds aux dernières conclusions de MARTIN » → résultat complet à valider.

Chaîne du parcours CONCLUSIONS (``taches5614``) jusqu'à la carte « Résultat à valider » : conclusions Word assemblées et contrôlées, PDF
rouvert (fonction commune ``questionnaire56117.pdf_rouvert``), bordereau tiré du registre des pièces (source unique : acte, bordereau
produit et pièces tamponnées concordent), pièces numérotées et tamponnées (``pieces56117`` dans la mission, format de la préférence du
cabinet), pièce en doute et destinataire RPVA posés en questions regroupées, projet RPVA (``envoi_portail56111``, état « projet », aucun
code avant la validation), validation de l'ensemble sur l'empreinte, correction ciblée, aiguillage (``pieces56117.detecter``), O2 (rien
n'est envoyé, déposé ni signé).

Données fictives : DOS-001 « DURAND c. MARTIN », pièces fictives, domaine example.test. Stockage : dossier local (``dav.LocalFolder``).
Le modèle est un faux (par schéma) ; la conversion Word → PDF est simulée (texte du Word mis en PDF par le générateur intégré) ;
aucun service réel n'est contacté.
"""
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from agent import envoi_portail56111 as portail, parcours5614, pieces56117 as P, resultat56118 as R, taches5614
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

MID = 'DOS-001'
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
AVOCAT = 'avocat@example.test'
DEMANDE = 'Réponds aux dernières conclusions de MARTIN'


def docx(*paragraphes):
    corps = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % t.replace('&', '&amp;').replace('<', '&lt;') for t in paragraphes)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml', '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % corps)
    return buf.getvalue()


def pdf(*lignes):
    return P.pdf_texte([(False, 11.0, l) for l in lignes])


def faux_pdf(raw, timeout=120):
    """Conversion simulée : le texte du Word mis en PDF par le générateur intégré (aucun LibreOffice requis)."""
    return P.pdf_texte([(False, 11.0, t) for t in P._texte_docx(raw).splitlines() if t.strip()][:200])


ARTICLE_LU = {'id': 'V1', 'titre': 'Article 1231-1, Code civil', 'reference': 'Article 1231-1, Code civil', 'sur': True, 'url': '', 'version': 'en vigueur depuis le 2016-10-01',
              'texte': 'Le débiteur est condamné, s’il y a lieu, au paiement de dommages et intérêts soit à raison de l’inexécution de l’obligation, soit à raison du retard dans l’exécution.'}


class Modele:
    """Faux modèle par schéma : cadrage (procédure tj / fond / avocat), analyses, sections citant les pièces n° 1, 2, 4 et 7."""
    def __init__(self):
        self.appels = []

    def complete(self, messages, temperature=0, max_tokens=0, json_schema=None):
        corps = json.loads(messages[-1]['content'])
        self.appels.append(corps)
        props = (json_schema or {}).get('properties', {})
        if 'objectif' in props:
            return json.dumps({'objectif': 'Répondre aux conclusions de MARTIN', 'pretentions_envisagees': ['paiement'], 'delai': '', 'juridiction': 'tj', 'voie': 'fond',
                               'representation': 'avocat', 'champs_manquants': [], 'summary': 'Cadrage fait'})
        if 'sections' in props:
            return json.dumps({'sections': [], 'summary': 'rien à corriger'})
        if 'paragraphes' in props:
            texte = ('Conclusions pour DURAND, demandeur, RG n° 24/01234. Faits et procédure : le contrat (pièce n° 1) et la facture (pièce n° 2) sont produits. '
                     'Discussion : l’attestation (pièce n° 4) et le constat (pièce n° 7) répondent aux moyens adverses. PAR CES MOTIFS, condamner MARTIN aux dépens.')
            return json.dumps({'titre': str(corps.get('section', 'Section')), 'paragraphes': [{'style': 'texte', 'texte': texte, 'source_ids': []}], 'a_completer': [], 'summary': 'ok'})
        return json.dumps({'items': [{'texte': 'Moyen adverse sur la facture', 'statut': 'allegue', 'source_ids': []}], 'champs_manquants': [], 'notes': [], 'summary': '1 élément'})


class Controleur:
    def complete(self, messages, temperature=0, max_tokens=0, json_schema=None):
        return json.dumps({'defauts': [], 'affirmations_sans_appui': [], 'couverture_complete': True})


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.base / 'stockage'
        self.d = self.root / DOSSIER.lstrip('/')
        self.d.mkdir(parents=True)
        private_json(self.f.matter_file, [{'id': MID, 'client_name': 'DURAND', 'path': DOSSIER, 'references': [MID, 'RG 24/01234'], 'aliases': ['DURAND'],
                                           'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]}])
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.root), 'url': ''}
        self.f.c['mail']['enabled'] = False
        self.f.c.setdefault('model_routing', {})['control'] = {'provider': 'ollama', 'model': 'controle-essai'}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.modele = Modele()
        for p in (patch('agent.taches5614._model', side_effect=lambda d, m, r: (self.modele, {'purpose': parcours5614.ROLES[r][1], 'provider': 'faux', 'model': 'faux-' + r})),
                  patch('agent.controle5614._control_model', return_value=Controleur()),
                  patch('agent.control470.quality', return_value={'mentions': None, 'citations': {'items': [], 'counts': {}, 'total': 0, 'needs_check': False, 'headline': '', 'sources': {}}, 'fact_date': ''}),
                  patch('agent.legal_research.research_enabled_mcp', return_value={'status': 'not_configured', 'verified_authorities': [], 'leads': [], 'connectors': []}),
                  patch('agent.pieces510.docx_to_pdf', side_effect=faux_pdf),
                  patch('agent.fiabilite135.lire_manquantes', return_value=[ARTICLE_LU]),      # 5.6.135 : l'article cité par l'IA d'essai a été lu
                  patch('agent.pieces56117._office_pdf', return_value=(None, 'absent'))):
            p.start()
            self.addCleanup(p.stop)
        self.envois = []
        for cible in ('smtplib.SMTP.sendmail', 'smtplib.SMTP_SSL.sendmail'):
            p = patch(cible, side_effect=lambda *a, **k: self.envois.append(a) or (_ for _ in ()).throw(AssertionError('envoi SMTP tenté')))
            p.start()
            self.addCleanup(p.stop)
        self.semer()

    def ecrire(self, rel, data):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return DOSSIER + '/' + rel

    def semer(self):
        self.ecrire('Procédure/Conclusions DURAND 2026-10-01.docx', docx('CONCLUSIONS pour DURAND', 'RG n° 24/01234', 'Nous demandons le paiement de la facture.'))
        self.ecrire('Procédure/Conclusions adverses MARTIN 2026-11-25.docx', docx('CONCLUSIONS pour MARTIN', 'La facture serait contestée.', 'PAR CES MOTIFS débouter DURAND.'))
        self.ecrire('Pièces/01 - Contrat de prestation.pdf', pdf('CONTRAT DE PRESTATION fictif entre DURAND et MARTIN'))
        self.ecrire('Pièces/02 - Facture KERVILAC.pdf', pdf('FACTURE fictive KERVILAC'))
        self.ecrire('Pièces/04 - Attestation ZORVAL.pdf', pdf('ATTESTATION fictive de M. ZORVAL'))
        self.ecrire('Pièces/04 - Attestation ZORVAL signée.pdf', pdf('ATTESTATION signée fictive de M. ZORVAL'))
        self.originaux = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.d.rglob('*') if p.is_file()}

    def mission(self, cle='conclusions-essai-0001'):
        return taches5614.create(self.desk, {'instruction': DEMANDE, 'matter': MID, 'parcours': 'conclusions', 'request_key': cle.ljust(20, 'x'),
                                          'approfondie': True}, AVOCAT)   # 5.6.123 : chaîne complète avec la recherche approfondie, demandée

    def tourner(self, ident, tours=14):
        for _ in range(tours):
            taches5614.advance(self.desk, ident)
            if not taches5614.run_pending(self.desk, ident):
                break
        return taches5614.get(self.desk, ident, AVOCAT)

    def jusquau_resultat(self):
        m = self.tourner(self.mission()['id'])
        carte = taches5614.carte_resultat(self.desk, m['id'], AVOCAT)
        self.assertEqual(carte['etat'], 'questions', carte.get('prochaine_action'))
        reponses = {}
        for q in carte['questions']:
            if q['id'].startswith('piece:'):
                signee = next(s['valeur'] for s in q['suggestions'] if 'signée' in s['libelle'])
                reponses.setdefault(q['decision'], {})[q['id']] = signee
            elif q['id'] == 'rpva:destinataire':
                reponses.setdefault(q['decision'], {})[q['id']] = 'Maître KERVILAC, avocat de MARTIN'
        taches5614.repondre_resultat(self.desk, m['id'], reponses, AVOCAT)
        m = self.tourner(m['id'])
        return m, taches5614.carte_resultat(self.desk, m['id'], AVOCAT)


class Chaine(Base):
    def test_mission_rend_un_resultat_complet_puis_valide_l_ensemble(self):
        m = self.tourner(self.mission()['id'])
        by = {t['code']: t for t in m['tasks']}
        self.assertEqual(len(m['tasks']), len(parcours5614.CONCLUSIONS))
        self.assertTrue(by['C03']['result']['content']['automatique'])                       # un seul candidat de chaque côté : retenu d'office, signalé
        self.assertEqual(by['C09']['result_outcome'], 'bloque')                               # mode local strict : la recherche n'arrête pas la mission
        self.assertEqual(by['C16']['run_state'], 'terminee')
        bordereau = by['C15']['result']['content']
        self.assertEqual([i['numero'] for i in bordereau['items']], [1, 2, 4, 7])
        self.assertEqual({i['numero']: i['statut'] for i in bordereau['items']}, {1: 'presente', 2: 'presente', 4: 'a_choisir', 7: 'manquante'})
        # questions regroupées : la pièce n° 4 en doute et le destinataire du projet RPVA, dans une seule décision
        carte = taches5614.carte_resultat(self.desk, m['id'], AVOCAT)
        self.assertEqual(carte['etat'], 'questions')
        self.assertEqual({q['id'] for q in carte['questions'] if q['niveau'] == 'indispensable'}, {'piece:3', 'rpva:destinataire'})
        self.assertEqual(len({q['decision'] for q in carte['questions']}), 1)
        q4 = next(q for q in carte['questions'] if q['id'] == 'piece:3')
        self.assertIn('Exclure cette pièce', [s['libelle'] for s in q4['suggestions']])
        self.assertTrue(all(q['ouverte'] for q in carte['questions'] if q['niveau'] == 'indispensable'))
        self.assertFalse(list((self.d).glob('Pièces – *')))                                   # rien de produit avant les réponses

        m, carte = self.jusquau_resultat()
        self.assertEqual(m['state'], 'a_valider')
        roles = [e['role'] for e in carte['elements']]
        for role in ('acte_word', 'acte_pdf', 'bordereau_word', 'bordereau_pdf', 'piece', 'pieces_fusion', 'compte_rendu', 'projet_rpva'):
            self.assertIn(role, roles)
        pieces = [e for e in carte['elements'] if e['role'] == 'piece']
        self.assertEqual([e['numero'] for e in pieces], ['1', '2', '4'])
        self.assertIn('signée', pieces[2]['chemin'])
        for e in carte['elements']:
            if e['chemin']:
                fichier = self.root / e['chemin'].lstrip('/')
                self.assertTrue(fichier.is_file(), e['chemin'])
                self.assertEqual(hashlib.sha256(fichier.read_bytes()).hexdigest(), e['sha256'])
        pdf_acte = next(e for e in carte['elements'] if e['role'] == 'acte_pdf')
        self.assertEqual(pdf_acte['etat'], 'pret')
        self.assertIn('/20_Actes_et_conclusions/90_AxiorHub_Brouillons/', pdf_acte['chemin'])
        # bordereau produit = bordereau de l'acte (source unique) ; pièce n° 7 manquante signalée, jamais cachée
        texte_bordereau = P._texte_docx((self.root / next(e for e in carte['elements'] if e['role'] == 'bordereau_word')['chemin'].lstrip('/')).read_bytes())
        for n in ('1', '2', '4', '7'):
            self.assertIn(n, texte_bordereau)
        self.assertTrue(any('Pièce n° 7' in x for x in carte['reste_a_verifier']))
        self.assertTrue(any('Aucune référence juridique vérifiée' in x for x in carte['reste_a_verifier']))
        self.assertTrue(any('retenues d’office' in x for x in carte['reste_a_verifier']))
        # tampon « PIÈCE N° » dans la pièce produite
        from agent._vendor import pypdf
        lu = pypdf.PdfReader(io.BytesIO((self.root / pieces[0]['chemin'].lstrip('/')).read_bytes()))
        self.assertIn('1', ''.join(p.extract_text() or '' for p in lu.pages))
        # projet RPVA : état « projet », aucun code émis, pièces jointes inscrites au registre
        rpva = next(e for e in carte['elements'] if e['role'] == 'projet_rpva')
        envoi = portail._envoi(self.desk, rpva['origine'])
        self.assertEqual(envoi['etat'], 'projet')
        self.assertEqual(envoi['destinataire'], 'Maître KERVILAC, avocat de MARTIN')
        self.assertIn('RG 24/01234', envoi['objet'])
        jointes = portail._pieces(self.desk, envoi['id'])
        self.assertEqual(len(jointes), 2 + len(pieces))
        self.assertTrue(all(p['source'] == 'livrable' for p in jointes))
        from agent import confirmations56111 as garde
        garde.ensure_schema(self.desk)
        self.assertIsNone(garde.etat(self.desk, portail.CHEMIN, envoi['id']))                 # aucun code avant la validation
        with self.assertRaises(Stop):
            portail.confirmer(self.desk, (AVOCAT, 'avocat'), envoi['id'], '000000')
        # originaux intacts
        for p, sha in self.originaux.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), sha, p)
        # validation de l'ensemble : empreinte affichée exigée, puis activation du projet (code émis une fois)
        with self.assertRaisesRegex(Stop, 'empreinte_requise'):
            taches5614.control(self.desk, {'id': m['id'], 'action': 'validate', 'sha256': next(e for e in carte['elements'] if e['role'] == 'acte_word')['sha256']}, AVOCAT)
        with self.assertRaisesRegex(Stop, 'empreinte_perimee'):
            taches5614.valider_resultat(self.desk, m['id'], 'f' * 64, '', AVOCAT)
        fait = taches5614.valider_resultat(self.desk, m['id'], carte['empreinte'], '', AVOCAT)
        self.assertEqual(fait['etat'], 'validee')
        self.assertEqual(fait['validation']['sha256'], carte['empreinte'])
        self.assertFalse(fait['envoye'])
        # sans profil e-Barreau déclaré : le projet reste un projet (signalé), aucun code
        self.assertEqual(portail._envoi(self.desk, envoi['id'])['etat'], 'projet')
        self.assertEqual(fait['rpva']['erreur'], 'profil_absent')
        self.assertTrue(any('Aucun profil e-Barreau' in x for x in carte['reste_a_verifier']))
        self.assertEqual(self.envois, [])

    def test_avec_profil_e_barreau_la_validation_emet_le_code_sans_rien_envoyer(self):
        from agent import collecte_portail56109 as C
        C.ensure_schema(self.desk)
        C.enregistrer_profil(self.desk, 'admin@example.test', 'administrateur', {'portail': 'ebarreau', 'libelle': 'e-Barreau du cabinet', 'compte': 'cabinet-essai',
                                                                                  'url_entree': 'https://ebarreau.example.test/'})
        m, carte = self.jusquau_resultat()
        rpva = next(e for e in carte['elements'] if e['role'] == 'projet_rpva')
        self.assertEqual(rpva['etat'], 'pret')
        fait = taches5614.valider_resultat(self.desk, m['id'], carte['empreinte'], '', AVOCAT)
        self.assertTrue(fait['rpva']['code'])
        envoi = portail._envoi(self.desk, rpva['origine'])
        self.assertEqual(envoi['etat'], 'preparee')                                           # confirmable par l'avocat ; transmis par lui seul
        self.assertEqual(envoi['transmis_le'], '')
        self.assertEqual(self.envois, [])

    def test_fichier_modifie_rend_la_validation_a_renouveler(self):
        m, carte = self.jusquau_resultat()
        piece = next(e for e in carte['elements'] if e['role'] == 'piece')
        (self.root / piece['chemin'].lstrip('/')).write_bytes(b'%PDF-1.4 modifie')
        with self.assertRaisesRegex(Stop, 'resultat_modifie_depuis_presentation'):
            taches5614.valider_resultat(self.desk, m['id'], carte['empreinte'], '', AVOCAT)
        self.assertEqual(taches5614.carte_resultat(self.desk, m['id'], AVOCAT)['etat'], 'a_renouveler')
        with self.assertRaises(Stop):
            taches5614.fichier_resultat(self.desk, m['id'], AVOCAT, False, str(piece['n']))

    def test_correction_ciblee_ne_relance_que_la_partie(self):
        m, carte = self.jusquau_resultat()
        avant = {t['code']: t['artifact'] for t in m['tasks']}
        appels = len(self.modele.appels)
        ancien_rpva = next(e for e in carte['elements'] if e['role'] == 'projet_rpva')['origine']
        apres = taches5614.corriger_resultat(self.desk, m['id'], 'pdf', 'Refaire le PDF', AVOCAT)
        self.assertNotEqual(apres['etat'], 'a_valider')
        m = self.tourner(m['id'])
        par = {t['code']: t for t in m['tasks']}
        for code in ('C04', 'C12', 'C13', 'C15', 'C16', 'C19'):
            self.assertEqual(par[code]['artifact'], avant[code], code)                           # conclusions, bordereau et pièces conservés
        self.assertNotEqual(par['C20']['artifact'], avant['C20'])
        self.assertEqual(len(self.modele.appels), appels)                                      # aucun nouvel appel au modèle
        nouvelle = taches5614.carte_resultat(self.desk, m['id'], AVOCAT)
        self.assertEqual(nouvelle['etat'], 'a_valider')
        self.assertNotEqual(nouvelle['empreinte'], carte['empreinte'])
        ancien_pdf = next(e for e in carte['elements'] if e['role'] == 'acte_pdf')
        nouveau_pdf = next(e for e in nouvelle['elements'] if e['role'] == 'acte_pdf')
        self.assertNotEqual(nouveau_pdf['chemin'], ancien_pdf['chemin'])                       # nouvelle version écrite à côté, jamais d'écrasement
        nouveau_rpva = next(e for e in nouvelle['elements'] if e['role'] == 'projet_rpva')['origine']
        if nouveau_pdf['sha256'] == ancien_pdf['sha256']:
            self.assertEqual(nouveau_rpva, ancien_rpva)                                          # contenu identique : même projet (aucun doublon)
        else:
            self.assertEqual(portail._envoi(self.desk, ancien_rpva)['etat'], 'perimee')        # contenu corrigé : l'ancien projet ne peut plus servir
        self.assertEqual(sorted(p['code'] for p in nouvelle['parties']), ['acte', 'bordereau', 'pdf', 'pieces', 'rpva'])


class Aiguillage(unittest.TestCase):
    def test_mission_de_conclusions_n_est_pas_captee_par_la_carte_des_pieces(self):
        for t in ('Réponds aux dernières conclusions de MARTIN et prépare les pièces', 'Rédige les conclusions en réponse et prépare le bordereau des pièces'):
            self.assertEqual(P.detecter(t), '', t)
            self.assertEqual(parcours5614.detect(t), 'conclusions', t)
        self.assertEqual(P.detecter('Prépare les pièces au soutien des conclusions'), 'conclusions')
        self.assertEqual(P.detecter('Est-ce que tu peux préparer les pièces au soutien des conclusions devant le Conseil de prud\'hommes ?'), 'conclusions')


class AucunEnvoi(unittest.TestCase):
    """O2 : aucun module du lot O n'appelle d'envoi, de dépôt externe ni de signature."""
    def test_aucune_fonction_d_envoi_dans_les_modules_du_lot(self):
        racine = Path(__file__).resolve().parents[1] / 'agent'
        source = (racine / 'resultat56118.py').read_text(encoding='utf-8')
        for interdit in ('smtplib', 'sendmail', 'send_message', 'transmettre(', 'declarer_transmis', 'signer(', 'confirmer('):
            self.assertNotIn(interdit, source)
        t = (racine / 'taches5614.py').read_text(encoding='utf-8')
        lot = t[t.index('5.6.118 (lot O) : résultat complet'):t.index("EXECUTORS = {")]
        for interdit in ('smtplib', 'sendmail', 'portail.confirmer', 'declarer_transmis', 'preremplir', 'activer_projet'):
            self.assertNotIn(interdit, lot)
        self.assertTrue(R.carte('x', [])['envoye'] is False and R.carte('x', [])['depose'] is False and R.carte('x', [])['signe'] is False)


if __name__ == '__main__':
    unittest.main()

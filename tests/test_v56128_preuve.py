"""5.6.128 (P3) : grille de preuve — « Vérifier ma thèse ».

Services réels (``preuve56128``, ``revue56117``, ``etatdoc56117``, moteur des travaux, index local SQLite temporaire, lacunes et demandes de
pièces) ; le modèle est un faux (local, sortie fixée, appels comptés) ; le dépôt du brouillon est simulé ; aucun réseau. Données fictives
(DURAND, ZORVAL, DOS-001, example.test).
"""
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import etatdoc56117 as ED, preuve56128 as PR, recherche5695 as R
from agent.desk import Desk
from agent.index import DocumentIndex
import test_agent as fx

_ETATS = ED.etats_dossier
ROOT = Path(__file__).resolve().parents[1]
PREFIX = '/agent-courriel'
MID = 'DOS-001'
DURAND = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
BASE = '/Dossiers/DEMO/'
CONSTAT = BASE + 'Constat amiable ZORVAL.pdf'
CERTIFICAT = BASE + 'Certificat médical DURAND.pdf'
NOUVELLE = BASE + 'Attestation témoin.pdf'
FAUTE = 'Le véhicule conduit par M. ZORVAL a franchi le feu rouge et percuté le véhicule de Mme DURAND à l’arrêt.'
BLESSURE = 'Le médecin constate une entorse cervicale ; une incapacité de travail de dix jours est prescrite.'
TEXTE_CONSTAT = '[Page 1]\nConstat amiable du 3 mars 2026 à Valbrune.\n' + FAUTE + '\nLes deux conducteurs ont signé le constat.\n'
TEXTE_CERTIFICAT = '[Page 1]\nCertificat médical initial (fictif) du 4 mars 2026.\n' + BLESSURE + '\n'
TEXTE_TEMOIN = ('[Page 1]\nAttestation (fictive). J’ai vu le choc : la blessure de Mme DURAND résulte directement de la collision provoquée '
                'par le véhicule de M. ZORVAL.\n')


def _refuse_reseau(*a, **k):
    raise AssertionError('aucun appel réseau réel dans ces essais')


class FauxModele:
    def __init__(self, reponse, appels):
        self.reponse, self.appels = reponse, appels
        self.cfg = {'provider_type': 'ollama', 'model': 'essai-local'}

    def complete(self, messages, temperature=None, max_tokens=3000, json_schema=None):
        charge = json.loads(messages[-1]['content'])
        self.appels.append(charge)
        return json.dumps(self.reponse(charge), ensure_ascii=False)


def reponse_type(charge):
    """Constat : faute établie ; certificat : préjudice en partie ; attestation : causalité établie ; le reste : absent."""
    doc = charge.get('document', '')
    out = []
    for c in charge.get('conditions', []):
        r = {'condition': c['id'], 'statut': 'absent', 'reponse': 'Rien sur ce point.'}
        if 'Constat' in doc and c['id'] == 'faute':
            r = {'condition': 'faute', 'statut': 'etablit', 'reponse': 'Feu rouge franchi par M. ZORVAL.', 'extrait': FAUTE}
        if 'Certificat' in doc and c['id'] == 'prejudice':
            r = {'condition': 'prejudice', 'statut': 'partiel', 'reponse': 'Blessure constatée, montant non chiffré.', 'extrait': BLESSURE}
        if 'Attestation' in doc and c['id'] == 'causalite':
            r = {'condition': 'causalite', 'statut': 'etablit', 'reponse': 'Lien direct attesté.',
                 'extrait': 'la blessure de Mme DURAND résulte directement de la collision provoquée par le véhicule de M. ZORVAL.'}
        out.append(r)
    return {'reponses': out}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse_reseau)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.index = DocumentIndex(self.f.c['state_dir'])
        self.addCleanup(self.index.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}
        self.n = 0
        R._CACHE.clear()
        self.piece(CONSTAT, TEXTE_CONSTAT, '"c1"')
        self.piece(CERTIFICAT, TEXTE_CERTIFICAT, '"m1"')
        p = patch.object(ED, 'etats_dossier', lambda desk, mid, index=None, **k: _ETATS(desk, mid, self.index, **k))
        p.start()
        self.addCleanup(p.stop)

    def piece(self, chemin, texte, etag):
        self.index.remove(MID, chemin)
        self.index.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (MID, chemin, etag, '2026-11-20', texte, ''))
        self.index.db.commit()
        self.index.put_source(MID, chemin, texte, etag, '2026-11-20', 'document')

    def cle(self):
        self.n += 1
        return 'cle-128p3-essai-%04d' % self.n

    def env(self, acteur, data=None, methode='POST'):
        brut = json.dumps(data or {}).encode()
        return {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
                'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}

    def appel(self, route, data=None, acteur=DURAND, methode='POST', args=None):
        out = PR.api(self.env(acteur, data, methode), self.d, self.auth, PREFIX, PR.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def these_1240(self):
        r = self.appel('these', {'d': MID, 'cle': self.cle(), 'fondement': 'cc1240', 'version': 0,
                                 'conditions': PR.texte_conditions(PR.conditions_proposees('cc1240'))})
        self.assertEqual(r['status'], '200 OK', r['body'])

    def verifier(self, reponse=reponse_type, **extra):
        r = self.appel('verifier', {'d': MID, 'cle': self.cle(), **extra})
        self.assertEqual(r['status'], '200 OK', r['body'])
        appels = []
        with patch.object(PR.R, '_modele', lambda desk, matter: FauxModele(reponse, appels)):
            out = self.d.perform(PR.JOB, {'demande': r['json']['id'], 'matter': MID})
        return out, appels

    def ligne(self, cid):
        return next(l for l in PR.bilan(self.d, MID)['conditions'] if l['id'] == cid)


class Conditions(Base):
    def test_P3_conditions_proposees_et_saisies(self):
        self.assertEqual([c['id'] for c in PR.conditions_proposees('cc1240')], ['faute', 'prejudice', 'causalite'])
        self.assertIn('mise_en_demeure', [c['id'] for c in PR.conditions_proposees('cc1231-1')])
        conds = PR.lire_conditions('Faute | fait fautif\n\n- Préjudice moral\nPréjudice moral\n')
        self.assertEqual([c['id'] for c in conds], ['faute', 'prejudice_moral', 'prejudice_moral_2'])
        self.assertEqual(conds[0]['consigne'], 'fait fautif')
        garde = PR.lire_conditions('Préjudice moral | revu', anciennes=[{'id': 'ancien_id', 'libelle': 'Préjudice moral'}])
        self.assertEqual(garde[0]['id'], 'ancien_id')                                  # libellé inchangé : ses lectures restent valables
        for texte, code in (('', 'conditions_requises'), ('\n'.join('C%d' % i for i in range(9)), 'trop_de_conditions')):
            r = self.appel('these', {'d': MID, 'cle': self.cle(), 'fondement': 'cc1240', 'conditions': texte, 'version': 0})
            self.assertEqual(r['json']['error'], code)
            self.assertIn('conditions', r['json']['champs'])

    def test_P3_autre_fondement_avec_intitule(self):
        r = self.appel('these', {'d': MID, 'cle': self.cle(), 'fondement': 'autre', 'intitule': 'Article L. 1235-3 du Code du travail (fictif)',
                                 'conditions': 'Licenciement\nAbsence de cause réelle et sérieuse', 'version': 0})
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertEqual(PR.these(self.d, MID)['libelle'], 'Article L. 1235-3 du Code du travail (fictif)')
        r = self.appel('these', {'d': MID, 'cle': self.cle(), 'fondement': 'cc1240', 'conditions': 'Faute', 'version': 0})
        self.assertEqual(r['json']['error'], 'version_perimee')                       # révision relue : pas d'écrasement silencieux


class Grille(Base):
    def test_P3_presente_partielle_manquante_calculees_par_le_code(self):
        self.these_1240()
        with patch('agent.model.Model', side_effect=AssertionError('modèle appelé dans la requête web')):
            r = self.appel('verifier', {'d': MID, 'cle': self.cle()})
        self.assertEqual((r['status'], r['json']['documents']), ('200 OK', 2), r['body'])
        appels = []
        with patch.object(PR.R, '_modele', lambda desk, matter: FauxModele(reponse_type, appels)):
            self.d.perform(PR.JOB, {'demande': r['json']['id'], 'matter': MID})
        self.assertEqual(len(appels), 2)                                               # une lecture par pièce
        self.assertEqual(appels[0]['fondement'], 'Article 1240 du Code civil — responsabilité pour faute')
        self.assertEqual([c['id'] for c in appels[0]['conditions']], ['faute', 'prejudice', 'causalite'])
        faute, prejudice, causalite = self.ligne('faute'), self.ligne('prejudice'), self.ligne('causalite')
        self.assertEqual((faute['etat'], prejudice['etat'], causalite['etat']), ('present', 'partiel', 'manquant'))
        self.assertEqual(faute['preuves'][0]['document'], 'Constat amiable ZORVAL.pdf')
        self.assertEqual(faute['preuves'][0]['palier'], 'exacte')
        self.assertIn('franchi le feu rouge', faute['preuves'][0]['extrait'])
        self.assertIn('Établie par 1 pièce', faute['pourquoi'])
        self.assertIn('y contribue', prejudice['pourquoi'])
        self.assertEqual(causalite['pourquoi'], 'Aucune pièce lue ne l’établit.')
        self.assertEqual(PR.bilan(self.d, MID)['manquantes'], ['causalite'])

    def test_P3_extrait_invente_jamais_present(self):
        self.these_1240()

        def invente(charge):
            return {'reponses': [{'condition': 'faute', 'statut': 'etablit', 'reponse': 'Excès de vitesse.',
                                  'extrait': 'Le conducteur roulait à 150 km/h en agglomération selon le procès-verbal.'}]}
        self.verifier(invente)
        self.assertEqual(self.ligne('faute')['etat'], 'manquant')                      # extrait introuvable : rien d'établi

    def test_P3_nouvelle_piece_relue_seule_et_grille_mise_a_jour(self):
        self.these_1240()
        self.verifier()
        self.piece(NOUVELLE, TEXTE_TEMOIN, '"t1"')
        self.assertIn('1 pièce pas encore lue pour cette condition', self.ligne('causalite')['reserves'])
        self.d.setting('missions567:pause', True)
        self.assertEqual(PR.signaler(self.d, MID), '')                                 # IA en pause : rien n'est lancé
        self.d.setting('missions567:pause', False)
        ident = PR.signaler(self.d, MID)
        self.assertTrue(ident)
        self.assertEqual(PR.signaler(self.d, MID), '')                                 # une seule vérification en file
        docs = json.loads(self.d.db.execute('SELECT documents FROM preuve56128_demandes WHERE id=?', (ident,)).fetchone()[0])
        self.assertEqual(docs, [NOUVELLE])                                             # seules les pièces nouvelles ou modifiées
        appels = []
        with patch.object(PR.R, '_modele', lambda desk, matter: FauxModele(reponse_type, appels)):
            self.d.perform(PR.JOB, {'demande': ident, 'matter': MID})
        self.assertEqual(len(appels), 1)
        self.assertEqual(self.ligne('causalite')['etat'], 'present')

    def test_P3_correction_de_l_avocat_prime(self):
        self.these_1240()
        self.verifier()
        r = self.appel('avis', {'d': MID, 'cle': self.cle(), 'condition': 'prejudice', 'etat': 'present', 'note': 'Facture du garage reçue.'})
        self.assertEqual(r['status'], '200 OK', r['body'])
        l = self.ligne('prejudice')
        self.assertEqual((l['etat'], l['calcule'], l['avis']['note']), ('present', 'partiel', 'Facture du garage reçue.'))
        self.appel('avis', {'d': MID, 'cle': self.cle(), 'condition': 'prejudice', 'etat': ''})
        self.assertEqual(self.ligne('prejudice')['etat'], 'partiel')
        r = self.appel('avis', {'d': MID, 'cle': self.cle(), 'condition': 'inconnue', 'etat': 'present'})
        self.assertEqual(r['json']['error'], 'condition_inconnue')

    def test_P3_demande_au_client_deposee_jamais_envoyee(self):
        from agent import memoire5651, parcours5657
        self.these_1240()
        self.verifier()
        deposes = []

        def deposer(desk, owner, rid, box=None):
            deposes.append(rid)
            return dict(parcours5657.request(desk, rid), state='deposee')
        with patch.object(parcours5657, 'deposit_request', deposer), patch('smtplib.SMTP', side_effect=AssertionError('envoi interdit')), \
                patch('smtplib.SMTP_SSL', side_effect=AssertionError('envoi interdit')):
            r = self.appel('demander', {'d': MID, 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertTrue(r['json']['depose'])
        self.assertIn('Rien n’est envoyé', r['json']['message'])
        self.assertEqual(len(deposes), 1)
        attendus = [g['expected'] for g in memoire5651.gaps(self.d, MID)]
        self.assertIn('Pièce établissant « Lien de causalité » (Article 1240 du Code civil)', attendus)
        self.assertFalse(any('Faute' in a for a in attendus))                          # condition présente : rien à demander
        req = parcours5657.request(self.d, r['json']['demande'])
        self.assertIn('Lien de causalité', req['body'])
        with patch.object(parcours5657, 'deposit_request', deposer):
            r = self.appel('demander', {'d': MID, 'cle': self.cle(), 'partielles': True})
        self.assertIn('Préjudice', parcours5657.request(self.d, r['json']['demande'])['body'])


class Ecran(Base):
    def test_P3_routes_droits_fichiers_et_section(self):
        from agent import shell501, web440
        from agent.standalone_auth import allowed
        for route in PR.ECRITURES:
            self.assertTrue(allowed('avocat', 'POST', '/api440/' + PR.PREFIXE + route), route)
            self.assertFalse(allowed('assistant', 'POST', '/api440/' + PR.PREFIXE + route), route)
        self.assertTrue(allowed('assistant', 'GET', '/api440/' + PR.PREFIXE + 'grille'))
        for nom, genre in PR.statiques().items():
            self.assertEqual(web440.STATIC[nom], genre)
            self.assertTrue((ROOT / 'agent' / nom.lstrip('/')).is_file(), nom)
        self.assertIn('v56128-preuve.css', shell501.BUNDLE)
        self.assertIn('Vérifier ma thèse', PR.section_html(self.d, PREFIX, DURAND, MID))
        self.assertEqual(PR.section_html(self.d, PREFIX, ASSISTANT, MID), '')         # pas de thèse : rien pour l'assistant
        r = self.appel('these', {'d': MID, 'cle': self.cle(), 'fondement': 'cc1240', 'conditions': 'Faute', 'version': 0}, acteur=ASSISTANT)
        self.assertEqual(r['status'], '403 Forbidden')
        self.these_1240()
        self.verifier()
        html = PR.section_html(self.d, PREFIX, DURAND, MID)
        for attendu in ('1 présente, 1 partielle, 1 manquante', 'Constat amiable ZORVAL.pdf', 'Préparer la demande de pièces au client',
                        'Citation exacte', 'Rien n’est envoyé'):
            self.assertIn(attendu, html)
        lecture = PR.section_html(self.d, PREFIX, ASSISTANT, MID)
        self.assertIn('Lien de causalité', lecture)
        self.assertNotIn('Préparer la demande', lecture)                               # lecture seule

    def test_P3_tables_declarees_a_l_export_et_a_la_reprise(self):
        from agent import desk as D, export5688, reprise56118, web
        self.assertIn('preuve56128', export5688.MODULES_DECLARANTS)
        self.assertIn(PR.JOB, D.JOBS)
        self.assertIn(PR.JOB, web.JOB_LABELS)
        self.assertIn('preuve56128_demandes', [r[0] for r in reprise56118.REGISTRES])
        src = (ROOT / 'agent' / 'delta56100.py').read_text(encoding='utf-8')
        self.assertIn('preuve56128.signaler(desk, mid, acteur)', src)


if __name__ == '__main__':
    unittest.main()

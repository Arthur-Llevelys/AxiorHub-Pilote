"""5.6.122 (lot CJ3) : routage commun branché (cahier 5.6.122, § 37 et § 42 « Branchement de l'application »).

``routage56122.prepare`` est appelé à la création et à la reprise des travaux de rédaction directe (``redaction56121``), de « Relire ce
contrat » (``prise_en_charge56121``) et du plan d'outils de l'assistant (``assistant56121``), seulement quand la nature du travail est
reconnue et qu'un dossier est désigné ; aucun deuxième choix de compétence ensuite ; trace sans texte client ; plan à préciser : la
question est affichée, aucun appel au modèle.

Faux modèles (bouclage local ou objets factices) ; toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée. Données
fictives (DURAND, MARTIN, DOS-001, example.test).
"""
import hashlib
import json
import socket
import unittest
from unittest.mock import patch

from agent import assistant56121 as asst, branchement56122 as B, competences5632 as C, juridiction56120 as J, routage56122 as R
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx
import test_v56121_prise_en_charge as TP
import test_v56121_redaction as TR

LOCAUX = ('127.0.0.1', 'localhost', '::1')
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
METHODE_CABINET = 'Méthode fictive du cabinet DURAND : lire la clause de responsabilité en premier.'
_vrai_getaddrinfo = socket.getaddrinfo


def _getaddrinfo(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise OSError('résolution de nom interdite dans ces essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


def droit_du_dossier(desk, code, dossier='DOS-001'):
    desk.db.executescript(J.SCHEMA)
    desk.db.execute('INSERT OR REPLACE INTO juridiction56120_dossiers(matter, droit) VALUES(?,?)', (dossier, code))
    desk.db.commit()


def methode_du_cabinet(desk, nom='ax-fr-review', texte=METHODE_CABINET):
    C.schema(desk)
    desk.db.execute('INSERT INTO skills5632 VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    ('s-' + nom, '1', 'import', 'admin', 'cabinet', nom, 'Méthode', '{}', texte, 'x' * 64, '', '2026-12-14'))
    desk.db.execute('INSERT INTO skill_state5632 VALUES(?,?,?,?,?,?,?)', ('s-' + nom, '1', 1, 'admin', 'cabinet', 1, '2026-12-14'))
    desk.db.commit()


def journal(desk):
    try:
        return [dict(r) for r in desk.db.execute('SELECT * FROM routage56122_journal ORDER BY id')]
    except Exception:   # noqa: BLE001 — table pas encore créée
        return []


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket, 'getaddrinfo', _getaddrinfo)
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)


class Perimetre(Base):
    def test_sans_tache_reconnue_ou_sans_dossier_rien_ne_change(self):
        self.assertIsNone(B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'accepte le principe, ton cordial'))
        self.assertIsNone(B.plan_travail(self.d, ADMIN, 'redaction', '', 'Prépare une mise en demeure'))
        self.assertIsNone(B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', ''))
        self.assertEqual(journal(self.d), [])

    def test_plan_retenu_trace_sans_texte_client(self):
        instruction = 'Prépare une mise en demeure pour MARTIN, facture impayée de 1 200 euros'
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', instruction, travail='essai-1')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual((r['code'], r['tache'], r['competence_id'], r['trame_id']), ('FR', 'demand', 'ax-fr-demand', 'pack:FR:demand'))
        self.assertRegex(r['preview_hash'], '^[0-9a-f]{64}$')
        self.assertEqual(r['empreinte'], hashlib.sha256(instruction.encode('utf-8')).hexdigest())
        self.assertTrue(r['trame'] and r['competence'])
        lignes = journal(self.d)
        self.assertEqual(len(lignes), 1)
        ligne = lignes[0]
        self.assertEqual((ligne['parcours'], ligne['moment'], ligne['travail'], ligne['dossier'], ligne['statut']),
                         ('redaction', 'creation', 'essai-1', 'DOS-001', 'projet_a_relire'))
        self.assertEqual((ligne['competence'], ligne['trame'], ligne['preview_hash'], ligne['empreinte']),
                         ('ax-fr-demand', 'pack:FR:demand', r['preview_hash'], r['empreinte']))
        brut = json.dumps(lignes, ensure_ascii=False)
        for morceau in ('MARTIN', '1 200', 'facture', r['trame'][:40]):
            self.assertNotIn(morceau, brut)
        self.assertFalse({'competence', 'trame', 'connaissances', 'empreinte'} & set(B.resume(r)))   # résumé public : identifiants seulement

    def test_methode_du_cabinet_prioritaire_jamais_journalisee(self):
        methode_du_cabinet(self.d)
        r = B.plan_travail(self.d, AVOCAT, 'prise_en_charge', 'DOS-001', 'Relire le contrat.')
        self.assertTrue(B.retenu(r), r)
        self.assertEqual(r['competence'], METHODE_CABINET)
        self.assertEqual(r['competence_id'], 'cabinet:ax-fr-review')
        self.assertIn(METHODE_CABINET, B.methode(r))
        self.assertNotIn('DURAND', json.dumps(journal(self.d), ensure_ascii=False))

    def test_plan_a_preciser_question_et_points(self):
        droit_du_dossier(self.d, 'US')
        r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'Relis le contrat de prestation')
        self.assertFalse(B.retenu(r))
        self.assertEqual(r['statut'], 'a_preciser')
        self.assertTrue(r['question'].startswith(B.INTRO), r['question'])
        self.assertIn('Préciser le code de l’État', r['question'])
        self.assertIn(B.POINTS + 'version et sources à vérifier ; rôle du client', r['question'])
        self.assertEqual(B.methode(r), '')
        self.assertEqual(journal(self.d)[-1]['statut'], 'a_preciser')
        with self.assertRaises(B.APreciser) as refus:
            B.appeler(self.d, 'essai', 'Système', {}, 'DOS-001', r)
        self.assertEqual(str(refus.exception), 'routage_a_preciser')
        self.assertEqual(refus.exception.question, r['question'])

    def test_acces_au_dossier_verifie(self):
        with patch('agent.acces5697.peut_lire_dossier', return_value=False):
            r = B.plan_travail(self.d, AVOCAT, 'assistant', 'DOS-001', 'Relis le contrat de prestation')
        self.assertEqual((r['statut'], r['raison']), ('a_preciser', 'Accès au dossier requis'))
        r = B.plan_travail(self.d, ADMIN, 'assistant', 'DOS-404', 'Relis le contrat de prestation')
        self.assertEqual(r['raison'], 'Accès au dossier requis')

    def test_pause_de_l_ia_aucun_modele(self):
        with patch('agent.arret5643.reason_to_stop', return_value='ia_en_pause'):
            r = B.plan_travail(self.d, ADMIN, 'redaction', 'DOS-001', 'Prépare une mise en demeure')
        self.assertEqual(r['statut'], 'manuel')
        self.assertFalse(B.retenu(r))
        with self.assertRaises(Stop) as refus:
            B.appeler(self.d, 'essai', 'Système', {}, 'DOS-001', r)
        self.assertEqual(str(refus.exception), 'ia_en_pause')

    def test_politique_stricte_lue_cote_serveur(self):
        with patch('agent.data_policy5689.charger', return_value={'mode': 'local_strict'}):
            self.assertTrue(B.reglages(self.d)['strict'])
        with patch('agent.data_policy5689.charger', side_effect=RuntimeError('illisible')):
            self.assertTrue(B.reglages(self.d)['strict'])
        self.assertEqual((B.reglages(self.d)['connected'], B.reglages(self.d)['model_policy']), (False, 'local'))

    def test_table_declaree_a_l_export(self):
        from agent import export5688
        self.assertIn('routage56122_journal', [t[2] for t in export5688.tables_exportees()])


class AucunDeuxiemeChoix(Base):
    def test_appel_avec_la_seule_methode_du_plan(self):
        r = B.plan_travail(self.d, ADMIN, 'assistant', 'DOS-001', 'Prépare une mise en demeure')
        vus = {}

        class Faux:
            cfg = {'provider_type': 'ollama', 'provider_id': 'ollama', 'model': 'faux-local', 'skill_instructions': 'Extension historique fictive'}

            def complete(self, messages, temperature=None, max_tokens=None, json_schema=None):
                vus['methode'] = C.current_instructions()
                vus['extensions'] = self.cfg.get('skill_instructions')
                return '{"ok": true}'
        faux = Faux()
        with patch('agent.competences5632.pour_etape', side_effect=AssertionError('deuxième sélection de compétences')):
            data = B.appeler(self.d, 'essai_cj3', 'Système fictif', {'demande': 'x'}, 'DOS-001', r, modele=faux)
        self.assertEqual(data, {'ok': True})
        self.assertEqual(vus['methode'], B.methode(r))
        self.assertIn('COMPÉTENCE « ax-fr-demand »', vus['methode'])
        self.assertIn('Trame retenue « pack:FR:demand »', vus['methode'])
        self.assertEqual(vus['extensions'], '')
        self.assertEqual(faux.cfg['skill_instructions'], 'Extension historique fictive')   # rétabli après l'appel
        self.assertEqual(C.current_instructions(), '')


# ================================================================================================ rédaction directe
class Redaction(TR.Base):
    def test_mise_en_demeure_methode_et_trame_du_plan(self):
        v = self.demarrer(consigne='Prépare une mise en demeure, ton ferme')
        self.assertEqual(v['dossier'], 'DOS-001')
        self.assertEqual(v['routage']['statut'], 'projet_a_relire')
        self.assertEqual((v['routage']['competence_id'], v['routage']['trame_id']), ('ax-fr-demand', 'pack:FR:demand'))
        self.assertNotIn('competence', v['routage'])
        s, fin = self.finir(v['id'])
        self.assertEqual(fin['etat'], 'termine')
        systeme = '\n'.join(str(m.get('content')) for m in self.faux.requetes[-1]['messages'] if m['role'] == 'system')
        self.assertIn('COMPÉTENCE « ax-fr-demand »', systeme)
        self.assertIn('Trame retenue « pack:FR:demand »', systeme)
        self.assertEqual(systeme.count('COMPÉTENCE EXTERNE APPROUVÉE PAR LE CABINET'), 1)
        ligne = journal(self.desk)[-1]
        self.assertEqual((ligne['parcours'], ligne['moment'], ligne['tache']), ('redaction', 'creation', 'demand'))
        self.assertNotIn('ferme', json.dumps(journal(self.desk), ensure_ascii=False))
        self.rien_enregistre_ni_envoye()

    def test_recommencer_est_une_reprise(self):
        v = self.demarrer(consigne='Prépare une mise en demeure')
        self.finir(v['id'])
        v = self.demarrer(consigne='Prépare une mise en demeure', mode='recommencer')
        self.finir(v['id'])
        self.assertEqual([x['moment'] for x in journal(self.desk)], ['creation', 'reprise'])

    def test_consigne_ordinaire_comportement_inchange(self):
        v = self.demarrer(consigne='accepte le principe, ton cordial')
        self.assertNotIn('routage', v)
        self.finir(v['id'])
        systeme = '\n'.join(str(m.get('content')) for m in self.faux.requetes[-1]['messages'] if m['role'] == 'system')
        self.assertNotIn('Trame retenue', systeme)
        self.assertEqual(journal(self.desk), [])

    def test_plan_a_preciser_question_affichee_sans_appel_au_modele(self):
        droit_du_dossier(self.desk, 'US')
        with self.assertRaises(B.APreciser) as refus:
            self.demarrer(consigne='Relis le contrat joint')
        self.assertIn('Préciser le code de l’État', refus.exception.question)
        r = self.call('/api440/m56121/redaction/demarrer', 'POST', {'uid': self.uid, 'dossier': 'INBOX', 'consigne': 'Relis le contrat joint'})
        self.assertEqual(r['status'], '409 Conflict')
        corps = json.loads(r['body'])
        self.assertEqual(corps['error'], 'routage_a_preciser')
        self.assertTrue(corps['message'].startswith(B.INTRO))
        self.assertIn(B.POINTS, corps['message'])
        self.assertEqual(corps['routage']['statut'], 'a_preciser')
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(TR.RD.SESSIONS, {})
        self.rien_enregistre_ni_envoye()


# ================================================================================================ « Relire ce contrat »
class RelireCeContrat(TP.Base):
    def setUp(self):
        super().setUp()
        (self.stockage / TP.CONTRAT.lstrip('/')).write_bytes(TP.docx_paragraphes(TP.CLAUSES))

    def lancer(self, consigne=''):
        cible = {'type': 'document', 'dossier': 'DOS-001', 'chemin': TP.CONTRAT}
        if consigne:
            cible['consigne'] = consigne
        v = TP.PC.prendre_en_charge(self.desk, ADMIN, 'contrat', cible, lancer=False)
        self.assertEqual(v['etat'], 'en_cours')
        TP.PC.executer(self.desk, v['id'])
        return v['id'], TP.PC.vue(self.desk, ADMIN, v['id'])

    def test_revue_avec_le_plan_cree_puis_revalide(self):
        methode_du_cabinet(self.desk)
        tid, v = self.lancer()
        self.assertIn(v['etat'], ('pret', 'a_completer'), v)
        self.assertEqual(v['resultat']['modifications'], 2)
        routage = v['resultat']['technique']['routage']
        self.assertEqual((routage['statut'], routage['competence_id'], routage['trame_id']), ('projet_a_relire', 'cabinet:ax-fr-review', 'pack:FR:review'))
        self.assertEqual([(x['moment'], x['travail']) for x in journal(self.desk)], [('creation', tid), ('reprise', tid)])
        systeme = '\n'.join(str(m.get('content')) for m in self.faux.requetes[-1]['messages'] if m['role'] == 'system')
        self.assertIn(METHODE_CABINET, systeme)
        self.assertIn('Trame retenue « pack:FR:review »', systeme)
        self.assertNotIn('DURAND', json.dumps(journal(self.desk), ensure_ascii=False))
        self.rien_envoye()

    def test_plan_a_preciser_tableau_seul_et_question(self):
        droit_du_dossier(self.desk, 'US')
        _tid, v = self.lancer()
        self.assertEqual(v['etat'], 'a_completer', v)
        self.assertEqual(v['question']['genre'], 'routage')
        self.assertIn('Préciser le code de l’État', v['question']['texte'])
        self.assertEqual(v['resultat']['modifications'], 0)
        self.assertEqual(len(v['resultat']['fichiers']), 1)                 # tableau du playbook : opération indépendante du modèle
        self.assertEqual(self.faux.requetes, [])                             # aucun appel au modèle
        self.rien_envoye()


# ================================================================================================ plan d'outils de l'assistant
class FauxModele:
    def __init__(self):
        self.cfg = {'provider_type': 'ollama', 'provider_id': 'ollama', 'model': 'faux-local'}
        self.demandes = []

    def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
        self.demandes.append({'charge': json.loads(messages[1]['content']), 'methode': C.current_instructions(),
                              'outils': list(json_schema['properties']['etapes']['items']['properties']['outil']['enum'])})
        return json.dumps({'explication': 'Je lis le dossier.', 'etapes': [{'outil': 'fiche_dossier', 'arguments': {'dossier': 'DOS-001'}}]})


class Assistant(Base):
    def setUp(self):
        super().setUp()
        self.modele = FauxModele()
        p = patch.object(asst, 'FABRIQUE_MODELE', lambda desk, dossier: self.modele)
        p.start()
        self.addCleanup(p.stop)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': '/agent-courriel'}

    def test_plan_du_routage_joint_et_seule_methode(self):
        plan = asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Relis le contrat de prestation du dossier', 'DOS-001', '/agent-courriel', self.auth)
        self.assertEqual([e['outil'] for e in plan['etapes']], ['fiche_dossier'])
        self.assertEqual(plan['routage']['tache'], 'review')
        d = self.modele.demandes[0]
        self.assertEqual(d['charge']['plan_du_routage']['competence'], 'ax-fr-review')
        self.assertEqual(d['charge']['plan_du_routage']['trame'], 'pack:FR:review')
        self.assertIn('COMPÉTENCE « ax-fr-review »', d['methode'])
        self.assertNotIn('situation_societe', d['outils'])                    # aucune source extérieure hors du plan
        self.assertEqual([(x['parcours'], x['moment'], x['travail']) for x in journal(self.d)], [('assistant', 'creation', plan['id'])])

    def test_instruction_ordinaire_inchangee(self):
        plan = asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Fais le point du dossier', 'DOS-001', '/agent-courriel', self.auth)
        self.assertNotIn('routage', plan)
        self.assertNotIn('plan_du_routage', self.modele.demandes[0]['charge'])
        self.assertEqual(journal(self.d), [])

    def test_plan_a_preciser_question_sans_appel(self):
        droit_du_dossier(self.d, 'US')
        plan = asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Relis le contrat de prestation du dossier', 'DOS-001', '/agent-courriel', self.auth)
        self.assertEqual(plan['etapes'], [])
        self.assertTrue(plan['explication'].startswith(B.INTRO))
        self.assertEqual(plan['routage']['statut'], 'a_preciser')
        self.assertEqual(self.modele.demandes, [])

    def test_derouler_agent_a_preciser_sans_appel(self):
        droit_du_dossier(self.d, 'US')
        from agent import outils56121 as ot
        ctx = ot.Contexte(self.d, AVOCAT[0], AVOCAT[1], 'agent', prefix='/agent-courriel', auth=self.auth, dossier='DOS-001')
        explication, etapes = asst.derouler(self.d, ctx, 'Relis le contrat de prestation du dossier', None)
        self.assertTrue(explication.startswith(B.INTRO))
        self.assertEqual((etapes, self.modele.demandes), ([], []))


if __name__ == '__main__':
    unittest.main()

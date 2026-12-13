"""5.6.121 (lot SVA, cahier § 11 : SV1, SV2, SV3, SV6) : utile sans dizaines de validations.

- SV1 : la cible suffit — le travail adapté est désigné d'office (``proposer`` : ``auto``), un courriel sans dossier est préparé sans question
  bloquante, le contrat évident est retenu d'office, le dossier nommé dans « Confiez un travail » aussi ; les choix sont dits en une ligne et
  corrigeables après coup ; budget de gestes par travail (« Préparer ma réponse » : relire, puis déposer).
- SV2 : aucune étape à valider ; le détail technique reste à part ; une seule question.
- SV3 : au premier dépôt sans messagerie reliée, refus lisible et carte « Reliez votre messagerie : adresse et mot de passe suffisent »
  (adresse préremplie, mot de passe jamais prérempli ni affiché) ; aucun dépôt tenté ; le dépôt passe dès la messagerie reliée.
- SV6 : « À vérifier » réservé aux affirmations sans source et aux échéances ; le reste en remarques.
Les contrôles restent entiers : droit « déposer », dépôt seulement sur geste, rien d'envoyé.

Faux modèle LOCAL (``faux_flux56121``), fausse messagerie IMAP (``fake_imap440``), stockage local ; toute résolution de nom hors de 127.0.0.1 /
localhost / ::1 est refusée (classe ``Base`` du lot PC). Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test).
"""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from fake_imap440 import FakeIMAP
from faux_pec56121 import CLAUSES, courriel, docx_paragraphes
from test_v56121_prise_en_charge import ADMIN, Base, CONTRAT
from agent import prise_en_charge56121 as PC
from agent.common import Stop, private_json


class Budget(Base):
    """SV1 : « Préparer ma réponse » en deux gestes au plus — Prendre en charge (le résultat s'affiche à relire), puis Déposer."""

    def test_preparer_ma_reponse_deux_gestes(self):
        uid = FakeIMAP.add('INBOX', courriel(mid='<sva-1@example.test>'))
        cible = {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'}
        gestes = 0
        p = PC.proposer(self.desk, ADMIN, cible)
        self.assertEqual(p['auto'], 'reponse')                         # lancé d'office : aucun clic « Préparer ma réponse »
        gestes += 1                                                     # 1. « Prendre en charge » sur le courriel
        v = PC.prendre_en_charge(self.desk, ADMIN, p['auto'], p['cible'])
        self.assertEqual(v['etat'], 'en_cours')
        self.travailler()
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertIn(v['etat'], ('pret', 'a_completer'))              # la question éventuelle ne bloque pas le dépôt
        self.assertTrue(v['resultat']['depot_possible'])
        gestes += 1                                                     # 2. « Déposer dans Brouillons »
        out = PC.deposer(self.desk, ADMIN, v['id'])
        self.assertIn('Rien n’a été envoyé', out['message'])
        self.assertLessEqual(gestes, PC.BUDGETS['reponse'])
        self.assertEqual(v['budget']['gestes'], 2)
        self.rien_envoye()

    def test_courriel_inconnu_jamais_de_question_de_dossier(self):
        uid = FakeIMAP.add('INBOX', courriel(objet='Prise de contact (fictive)', expediteur='Paul ZORVAL <zorval@example.test>', mid='<sva-2@example.test>',
                                             pieces=False, corps='Bonjour Maître,\nJe souhaite vous consulter.\nPaul ZORVAL'))
        v = PC.prendre_en_charge(self.desk, ADMIN, '', {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'})
        self.assertEqual(v['etat'], 'en_cours', v)                      # jamais « Dossier à choisir »
        self.assertIsNone(v['question'])
        dossier = [c for c in v['choix'] if c['quoi'] == 'Dossier'][0]
        self.assertEqual((dossier['valeur'], dossier['corriger']), ('aucun', 'dossier'))
        self.travailler()
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertTrue(v['termine'])
        self.assertTrue(v['resultat']['dossier_propose']['client_name'])   # création préremplie, proposée après coup

    def test_budgets_des_trois_travaux(self):
        self.assertEqual(set(PC.BUDGETS), set(PC.INTENTIONS))
        self.assertTrue(all(n <= 2 for n in PC.BUDGETS.values()))
        self.assertTrue(all(len(PC.GESTES[k]) <= PC.BUDGETS[k] for k in PC.INTENTIONS))


class ChoixEvidents(Base):
    """SV1 : contrat évident, dossier nommé, choix dits en une ligne, corrections après coup."""

    def setUp(self):
        super().setUp()
        (self.stockage / CONTRAT.lstrip('/')).write_bytes(docx_paragraphes(CLAUSES))

    def test_contrat_evident_retenu_d_office(self):
        p = PC.proposer(self.desk, ADMIN, {'type': 'dossier', 'dossier': 'DOS-001'}, 'contrat')
        self.assertEqual(p['auto'], 'contrat')
        self.assertEqual((p['cible']['type'], p['cible']['chemin']), ('document', CONTRAT))
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        self.assertEqual(v['etat'], 'en_cours')
        self.assertEqual(v['cible']['chemin'], CONTRAT)
        PC.executer(self.desk, v['id'])
        v = PC.vue(self.desk, ADMIN, v['id'])
        quoi = {c['quoi']: c for c in v['choix']}
        self.assertEqual(quoi['Contrat']['valeur'], Path(CONTRAT).name)
        self.assertEqual(quoi['Playbook']['raison'], 'par défaut, à adapter')
        self.assertEqual(v['autre_travail']['intention'], 'point')

    def test_deux_contrats_une_seule_question(self):
        (self.stockage / 'Dossiers' / 'DEMO' / 'Avenant au contrat MARTIN.docx').write_bytes(docx_paragraphes(CLAUSES))
        p = PC.proposer(self.desk, ADMIN, {'type': 'dossier', 'dossier': 'DOS-001'}, 'contrat')
        self.assertEqual(p['auto'], '')
        self.assertIn('Quel contrat', p['question'])
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        self.assertEqual(v['etat'], 'a_preciser')

    def test_dossier_nomme_dans_confiez_un_travail(self):
        self.assertEqual(PC.dossier_nomme(self.desk, 'cabinet', 'administrateur', 'Fais le point sur le dossier DOS-001'), 'DOS-001')
        self.assertEqual(PC.dossier_nomme(self.desk, 'cabinet', 'administrateur', 'Fais le point'), '')
        with patch.object(PC, 'threading') as fils:
            sortie = PC.pour_bureau('point')(self.desk, 'cabinet', 'administrateur', {'texte': 'Fais le point sur le dossier DOS-001', 'prefix': ''})
        self.assertTrue(fils.Thread.called)                             # lancé d'office, sans question de dossier
        self.assertIn('travail=pec-', sortie['ouvrir'])
        r = self.desk.db.execute('SELECT dossier, etat FROM pec56121_travaux ORDER BY cree DESC LIMIT 1').fetchone()
        self.assertEqual((r['dossier'], r['etat']), ('DOS-001', 'en_cours'))

    def test_relancer_avec_une_consigne_remplace_l_ancien(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        self.assertFalse(PC.remplacer(self.desk, ADMIN, v['id'], 'autre'))   # en préparation : jamais remplacé
        PC.executer(self.desk, v['id'])
        v2 = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001', 'consigne': 'insister sur les délais'}, lancer=False)
        self.assertTrue(PC.remplacer(self.desk, ADMIN, v['id'], v2['id']))
        self.assertNotIn(v['id'], [x['id'] for x in PC.travaux_recents(self.desk, ADMIN)])
        self.assertIn({'quoi': 'Consigne', 'valeur': 'insister sur les délais', 'raison': 'donnée par vous'}, PC.vue(self.desk, ADMIN, v2['id'])['choix'])

    def test_resultat_sans_etapes_a_valider(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'point', {'type': 'dossier', 'dossier': 'DOS-001'}, lancer=False)
        PC.executer(self.desk, v['id'])
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertNotIn('plan', v)
        self.assertNotIn('etapes', v)
        self.assertNotIn('etapes', v['resultat'])
        self.assertIn('technique', v['resultat'])                      # le détail existe, à part (replié à l'écran)
        self.assertTrue(all(set(c) <= {'quoi', 'valeur', 'raison', 'corriger'} for c in v['choix']))


class MessagerieAuBesoin(Base):
    """SV3 : la messagerie se relie au moment du dépôt ; aucun dépôt n'est tenté avant."""

    def _preparer(self):
        uid = FakeIMAP.add('INBOX', courriel(mid='<sva-3@example.test>'))
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {'type': 'courriel', 'uid': uid, 'boite': 'INBOX'})
        self.travailler()
        return PC.vue(self.desk, ADMIN, v['id'])

    def _sans_mot_de_passe(self):
        self.vrai_secret = self.desk.c['mail']['password_file']
        self.desk.c['mail']['password_file'] = str(Path(self.vrai_secret).with_name('absent.secret'))
        self.f.c['mail']['password_file'] = self.desk.c['mail']['password_file']
        private_json(self.config, self.f.c)

    def test_depot_sans_messagerie_carte_puis_reprise(self):
        v = self._preparer()
        self.assertTrue(PC.messagerie_reliee(self.desk))
        self._sans_mot_de_passe()
        self.assertFalse(PC.messagerie_reliee(self.desk))
        with patch('agent.intelligence.deposit_draft') as depot:
            with self.assertRaises(Stop) as ctx:
                PC.deposer(self.desk, ADMIN, v['id'])
        self.assertEqual(str(ctx.exception), 'messagerie_a_relier')
        self.assertFalse(depot.called)                                    # rien n'est tenté
        self.assertIn('adresse et mot de passe suffisent', PC.message('messagerie_a_relier'))
        v = PC.vue(self.desk, ADMIN, v['id'])
        self.assertTrue(v['a_configurer']['messagerie'])
        # la page porte la carte (cachée jusqu'au besoin), adresse préremplie, mot de passe vide
        r = self.call('/prendre-en-charge', query='travail=' + v['id'])
        html = r['body'].decode('utf-8')
        self.assertIn('data-pec121-relier', html)
        self.assertIn('Reliez votre messagerie : adresse et mot de passe suffisent', html)
        self.assertIn('data-ac120="trouver"', html)                    # carte existante : recherche, test, coffre
        self.assertIn('data-pec121-adresse="%s"' % PC.adresse_proposee(self.desk, 'cabinet'), html)
        self.assertNotIn('password-test-only', html)
        r = self.call('/api440/m56121/pec/deposer', 'POST', {'travail': v['id']})
        self.assertTrue(r['status'].startswith('409'), r['status'])
        self.assertEqual(json.loads(r['body'])['error'], 'messagerie_a_relier')
        self.assertFalse(self.appends())
        # messagerie reliée (par la carte) : le dépôt reprend
        self.desk.c['mail']['password_file'] = self.vrai_secret
        out = PC.deposer(self.desk, ADMIN, v['id'])
        self.assertIn('Rien n’a été envoyé', out['message'])
        self.rien_envoye()

    def test_mot_de_passe_refuse_au_depot(self):
        v = self._preparer()
        with patch('agent.intelligence.deposit_draft', side_effect=Stop('imap_identifiants_refuses')):
            with self.assertRaises(Stop) as ctx:
                PC.deposer(self.desk, ADMIN, v['id'])
        self.assertEqual(str(ctx.exception), 'messagerie_mot_de_passe_refuse')
        with patch('agent.intelligence.deposit_draft', side_effect=Stop('brouillon_deja_depose_ou_incertain')):
            with self.assertRaises(Stop) as ctx:                         # les autres refus restent les mêmes (aucun contrôle affaibli)
                PC.deposer(self.desk, ADMIN, v['id'])
        self.assertEqual(str(ctx.exception), 'brouillon_deja_depose_ou_incertain')

    def test_reponse_sans_courriel_ni_messagerie(self):
        self._sans_mot_de_passe()
        v = PC.prendre_en_charge(self.desk, ADMIN, 'reponse', {})
        self.assertEqual(v['etat'], 'a_preciser')
        self.assertIn('reliez votre messagerie', v['message'])
        r = self.call('/prendre-en-charge', query='travail=' + v['id'])
        html = r['body'].decode('utf-8')
        self.assertIn('data-pec121-relier', html)
        self.assertNotIn('data-pec121-relier data-pec121-adresse="%s" hidden' % PC.adresse_proposee(self.desk, 'cabinet'), html)   # visible d'emblée

    def test_adresse_proposee(self):
        self.desk.c['mail'].update({'from_address': 'cabinet@example.test', 'username': 'cabinet'})
        self.assertEqual(PC.adresse_proposee(self.desk, 'cabinet'), 'cabinet@example.test')
        self.desk.c['mail'].update({'from_address': 'agent@example.com', 'username': 'agent@example.com'})
        self.assertEqual(PC.adresse_proposee(self.desk, 'durand@example.test'), 'durand@example.test')
        self.assertEqual(PC.adresse_proposee(self.desk, 'cabinet'), '')

    def test_droit_deposer_toujours_exige(self):
        v = self._preparer()
        with patch('agent.membres5650.effective_rights', return_value={'deposer': False}):
            with self.assertRaises(Stop) as ctx:
                PC.deposer(self.desk, ADMIN, v['id'])
        self.assertEqual(str(ctx.exception), 'droit_deposer_requis')


class Alertes(unittest.TestCase):
    """SV6 : « À vérifier » seulement pour l'affirmation sans source et l'échéance."""

    def test_classement(self):
        av, rq = PC.classer_alertes([
            '2 élément(s) absent(s) des sources transmises, marqué(s) « [À VÉRIFIER : …] » : date 12 mars.',
            'Référence(s) à vérifier, absente(s) des sources juridiques consultées : article 1231-5.',
            'Recherche juridique avant rédaction impossible (panne) : le droit cité est à vérifier.',
            'Échéance proposée : délai de réponse à confirmer.',
            'Pièce(s) jointe(s) lue(s) en partie (4000 premiers caractères) : Devis.pdf',
            'Une action proposée sans source a été écartée.',
            '2 proposition(s) écartée(s) au contrôle (clause, règle ou passage introuvable).',
            'Motif retiré : il reprenait une donnée interne du playbook (Article 3).',
            '', None])
        self.assertEqual(len(av), 4, av)
        self.assertEqual(len(rq), 4, rq)
        self.assertTrue(all('écartée' not in x and 'retiré' not in x for x in av))


if __name__ == '__main__':
    unittest.main()

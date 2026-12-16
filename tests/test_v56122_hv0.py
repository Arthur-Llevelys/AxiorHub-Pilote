"""5.6.122 (lot HV, HV0) : trois corrections avant toute extension (document « Harvey » de l'avocat, 2026-12-14).

HV0.1 un seul calcul des moteurs permis ; HV0.2 état réel et appels d'un travail (sans contenu) ; HV0.3 trois tendances et corrections de
fond. Données fictives ; aucun modèle appelé ; aucune résolution de nom hors de la machine.
"""
import json
import socket
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import moteurs56122 as M, qualite56121 as Q, preferences_web56121 as pw, jobview561 as J
from agent import reponse_rapide56121 as R, redaction56121 as RD
from agent.common import Stop
from test_v56121_svb import Base, AVOCATE, PROPOSE, il_y_a

_vrai_getaddrinfo = socket.getaddrinfo

REGISTRE = {'ollama': {'type': 'ollama', 'enabled': True, 'model': 'local-fictif'},
            'chatgpt': {'type': 'chatgpt', 'enabled': True, 'external_data_allowed': True, 'model': 'distant-fictif'},
            'mistral': {'type': 'mistral', 'enabled': True, 'external_data_allowed': True, 'model': 'mistral-fictif'}}


def _local_seulement(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


def regle(mode, fournisseurs=()):
    return {'mode': mode, 'fournisseurs': list(fournisseurs)}


class Selection(unittest.TestCase):
    """HV0.1 : intersection du mode du cabinet, de la politique des données et du choix de la fonction ; jamais de repli hors du mode."""

    def setUp(self):
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        self.audits = []
        self.desk = SimpleNamespace(c={'state_dir': ''}, settings=lambda k, d=None: d, audit=lambda a, d: self.audits.append((a, d)))
        p = patch('agent.ai_gateway.provider_registry', return_value=REGISTRE)
        p.start()
        self.addCleanup(p.stop)
        self.refuses = set()

        def exiger(config, outil, pid, **k):
            if pid in self.refuses:
                raise Stop('politique_externe_dossier_exclu')
        p = patch('agent.data_policy5689.exiger', side_effect=exiger)
        p.start()
        self.addCleanup(p.stop)
        self.locaux = 0

    def local(self):
        self.locaux += 1
        return {'model': 'local-fictif'}

    def choisir(self, rule, choix, dossier='DOS-001'):
        with patch.object(M, 'regle', return_value=rule):
            return M.selectionner(self.desk, 'assistant', choix, AVOCATE, 'avocat', dossier, self.local,
                                  lambda pid: {'model': REGISTRE[pid]['model'], 'provider_id': pid}, objet='cette question')

    def test_sans_politique_local_par_defaut_externe_si_admis_local_avec_avis_si_refuse(self):
        self.assertEqual(self.choisir(None, {'source': 'defaut'})['source'], 'local')
        c = self.choisir(None, {'source': 'externe', 'fournisseur': 'chatgpt'})
        self.assertEqual((c['source'], c['fournisseur'], c['note']), ('externe', 'chatgpt', ''))
        self.refuses.add('chatgpt')
        c = self.choisir(None, {'source': 'externe', 'fournisseur': 'chatgpt'})
        self.assertEqual(c['source'], 'local')
        self.assertIn('le modèle local répond', c['note'])

    def test_mode_chatgpt_seul_jamais_le_local(self):
        c = self.choisir(regle('chatgpt'), {'source': 'defaut'})
        self.assertEqual((c['source'], c['fournisseur']), ('externe', 'chatgpt'))
        self.assertIn('Abonnement ChatGPT uniquement', c['note'])
        self.assertEqual(self.locaux, 0)

    def test_mode_chatgpt_seul_fournisseur_choisi_hors_mode_remplace_par_celui_du_cabinet(self):
        c = self.choisir(regle('chatgpt'), {'source': 'externe', 'fournisseur': 'mistral'})
        self.assertEqual(c['fournisseur'], 'chatgpt')
        self.assertIn('Fournisseur choisi refusé', c['note'])

    def test_intersection_vide_demande_suspendue_rien_envoye(self):
        self.refuses.add('chatgpt')
        with self.assertRaises(Stop) as ctx:
            self.choisir(regle('chatgpt'), {'source': 'defaut'})
        self.assertEqual(str(ctx.exception), 'moteur_aucun_permis')
        self.assertEqual(self.locaux, 0)
        self.assertEqual(self.audits[-1][0], 'moteur56122_suspendu')
        self.assertNotIn('DOS-001', json.dumps(self.audits[-1][1]))          # le journal ne garde ni dossier ni texte

    def test_mode_local_choix_externe_refuse_le_local_repond(self):
        c = self.choisir(regle('local'), {'source': 'externe', 'fournisseur': 'chatgpt'})
        self.assertEqual(c['source'], 'local')
        self.assertIn('le modèle local répond', c['note'])

    def test_mode_automatique_sans_le_local(self):
        c = self.choisir(regle('auto', ['mistral']), {'source': 'defaut'})
        self.assertEqual((c['source'], c['fournisseur']), ('externe', 'mistral'))
        c = self.choisir(regle('auto', ['mistral', 'ollama']), {'source': 'defaut'})
        self.assertEqual(c['source'], 'local')

    def test_message_lisible(self):
        from agent.erreurs5634 import MESSAGES
        self.assertIn('Rien n’a été envoyé', MESSAGES['moteur_aucun_permis'])

    def test_les_deux_selecteurs_respectent_le_mode_du_cabinet(self):
        """Témoins du document « Harvey » (réponse rapide et rédaction de courriel), rejoués dans le mode « ChatGPT seul »."""
        for module in (R, RD):
            with self.subTest(module=module.__name__), patch.object(M, 'regle', return_value=regle('chatgpt')), \
                    patch.object(module, 'config_locale', side_effect=AssertionError('local interdit')), \
                    patch.object(module, 'config_externe', side_effect=lambda config, pid: {'model': REGISTRE[pid]['model']}), \
                    patch.object(module, 'reglage', return_value={'source': 'defaut', 'local': '', 'fournisseur': '', 'revision': 0}):
                c = module.choisir_modele(self.desk, AVOCATE, 'avocat', 'DOS-001')
                self.assertEqual(c['source'], 'externe')
                self.refuses.add('chatgpt')
                with self.assertRaises(Stop):
                    module.choisir_modele(self.desk, AVOCATE, 'avocat', 'DOS-001')
                self.refuses.discard('chatgpt')


class EtatReel(unittest.TestCase):
    """HV0.2 : l'état réel et les derniers appels d'un travail, sans aucun contenu."""

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        from agent import trace480
        trace480.ensure_schema(self.db)
        self.desk = SimpleNamespace(db=self.db)
        self.db.execute("INSERT INTO trace_calls480(at, job_id, provider, model, external, status, error, duration_ms) VALUES "
                        "('2026-12-15T09:00:00+00:00','7','ollama','local-fictif',0,'error','operation_annulee',4200)")
        self.db.commit()

    def test_arret_demande_dit_que_le_fournisseur_peut_encore_calculer(self):
        with patch.object(J, '_fmt', return_value='10:00'):
            html = J.appels_html(self.desk, 7, 'cancel_requested', 'user')
        self.assertIn('data-c122-etat="cancel_requested"', html)
        self.assertIn('peut encore calculer', html)
        self.assertIn('ollama · local-fictif · local · interrompu ou en échec · 4 s', html)
        self.assertNotIn('operation_annulee', html)                          # aucun détail technique, aucun contenu

    def test_annule_aucun_resultat_accepte(self):
        phrase = J.etat_reel('cancelled', 'parent', J.appels(self.desk, 7))
        self.assertIn('Aucun résultat ne sera plus accepté', phrase)
        self.assertIn('annulation du travail parent', phrase)
        self.assertIn('interrompu', phrase)

    def test_suspendu_et_en_file(self):
        self.assertIn('il repartira', J.etat_reel('suspended', 'pause_horaire', []))
        self.assertIn('aucun appel', J.etat_reel('pending', '', []))
        self.assertEqual(J.appels(self.desk, 99), [])


class Tendances(Base):
    """HV0.3 : baisse, hausse et stabilité ; corrections de fond comptées à part."""

    def test_corrections_de_fond_comptees_sans_texte(self):
        f = Q.corrections_de_fond('Le prix est de 250 000 € payable sous 10 jours (article 1104).',
                                  'Le prix est de 185 000 € payable sous 20 jours (article 1104).')
        self.assertEqual((f['montants'], f['dates'], f['references']), (2, 2, 0))
        f = Q.corrections_de_fond('Le vendeur garantit la créance.', 'Le vendeur ne garantit pas la créance.')
        self.assertGreaterEqual(f['negations'], 1)
        self.assertEqual(Q.corrections_de_fond('Bonjour, cordialement.', 'Bonjour, bien à vous.')['total'], 0)

    def test_stabilite_affichee(self):
        for jours in (20, 1):
            for i in range(5):
                self.cycle(pret_le=il_y_a(days=jours, minutes=i + 1), utilise_le=il_y_a(days=jours, minutes=i))
        p = Q.progres(self.d, AVOCATE)
        self.assertEqual(p['tendance'], 'stable')
        self.assertIn('Vos corrections sont stables', pw.retenu_html(self.d, '/p', AVOCATE, 'avocat'))

    def test_tableau_tendance_et_fond_par_type(self):
        montant = PROPOSE.replace('trois mois', '3 mois pour 1 200 €')
        for i in range(5):
            self.cycle(propose=montant, final=montant.replace('1 200 €', '1 500 €'), pret_le=il_y_a(days=20, minutes=i + 1), utilise_le=il_y_a(days=20, minutes=i))
        for i in range(5):
            self.cycle(propose=montant, final=montant.replace('1 200 €', '1 500 €'), pret_le=il_y_a(days=1, minutes=i + 1), utilise_le=il_y_a(days=1, minutes=i))
        t = {x['travail']: x for x in Q.tendances(self.d, AVOCATE)}['reponse']
        self.assertEqual((t['mesures'], t['fond_avant'], t['fond_apres'], t['tendance']), (10, 10, 10, 'stable'))
        html = pw._qualite_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('data-q122-tendance="stable"', html)
        self.assertIn('10 → 10', html)
        brut = self.d.db.execute('SELECT detail FROM qualite56122_fond LIMIT 1').fetchone()[0]
        self.assertNotIn('1 500', brut)                                     # nombres seulement, jamais le texte


if __name__ == '__main__':
    unittest.main()

"""5.6.132, lot PM : six étapes, états constatés et datés, entrée unique des Paramètres. Données fictives, aucun réseau."""
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from test_v5689_dossier import Base
from agent import etapes132 as V, fiches132, parametres5621, parcours132 as P


class Etapes(Base):
    def regler(self, **sante):
        self.desk.setting('health', {'at': datetime.now(timezone.utc).isoformat(), **sante})

    def etat(self, cle):
        return V.etats(self.desk)[0][cle]

    def test_jamais_verifie_n_est_pas_pret(self):
        self.desk.setting('health', {})
        self.desk.c['nextcloud'] = {**self.desk.c['nextcloud'], 'url': 'https://nuage.example.test'}
        etapes, quand, ancien = V.etats(self.desk)
        self.assertEqual((etapes['stockage']['etat'], quand, ancien), (V.REGLER, None, True))

    def test_panne_dite_en_clair(self):
        self.desk.c['nextcloud'] = {**self.desk.c['nextcloud'], 'url': 'https://nuage.example.test'}
        self.regler(nextcloud='connexion_refusee', ollama='ok')
        s = self.etat('stockage')
        self.assertEqual(s['etat'], V.DEFAUT)
        self.assertNotIn('connexion_refusee', s['points'][0]['constat'])
        self.regler(nextcloud='ok')
        self.assertEqual(self.etat('stockage')['points'][0]['etat'], V.OK)

    def test_messagerie_facultative(self):
        self.desk.c['mail'] = {}
        self.assertEqual(self.etat('messagerie')['etat'], V.FACULTATIF)

    def test_ia_locale_en_panne_mais_une_autre_repond(self):
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': 'essai'}
        self.regler(ollama='connexion_refusee')
        self.assertEqual(self.etat('ia')['etat'], V.DEFAUT)
        self.regler(ollama='connexion_refusee', ai_providers={'autre': {'status': 'ok'}})
        self.assertEqual(self.etat('ia')['etat'], V.OK)

    def test_modele_de_recherche_manquant_dit_a_l_avocat(self):
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': 'essai'}
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'modele-de-recherche'}
        self.regler(ollama='ok', embeddings='service_refuse_404')
        ia = self.etat('ia')
        self.assertEqual(ia['etat'], V.REGLER)
        self.assertIn('par les mots seuls', ' '.join(p['constat'] for p in ia['points']))
        self.regler(ollama='ok', embeddings='ok')
        self.assertEqual(self.etat('ia')['etat'], V.OK)
        self.regler(ollama='connexion_refusee', embeddings='connexion_refusee')      # une seule panne annoncée
        self.assertNotIn('par les mots seuls', ' '.join(p['constat'] for p in self.etat('ia')['points']))

    def test_controle_ancien_signale_et_controle_casse_jamais_pret(self):
        self.regler()
        self.assertFalse(V.etats(self.desk)[2])
        self.assertTrue(V.etats(self.desk, datetime.now(timezone.utc) + timedelta(days=2))[2])
        with patch.dict(V.CONTROLES, {'droit': lambda d, s: 1 / 0}):
            self.assertEqual(self.etat('droit')['etat'], V.DEFAUT)

    def test_page_boutons_et_reglage(self):
        env, auth = {}, {'csrf': 'c' * 40, 'origin': 'https://example.test'}
        statut, html = P.page(self.desk, 'cabinet', '', auth['csrf'], {'faire': 'lecture132', 'etat': 'non'}, {}, env, auth)
        self.assertEqual(statut, '200 OK')
        self.assertFalse(fiches132.active(self.desk))
        self.assertIn('Activer la lecture automatique des pièces', html)
        self.assertEqual(html.count('<details id="etape-'), 6)
        P.page(self.desk, 'cabinet', '', auth['csrf'], {'faire': 'verifier132'}, {}, env, auth)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='health'").fetchone()[0], 1)

    def test_entree_unique(self):
        html = V.resume_html(self.desk, '')
        self.assertIn('étapes prêtes sur 6', html)
        self.assertEqual(html.count('<tr>'), 6)
        self.assertIn('vue=cabinet132', html)
        self.assertTrue(callable(parametres5621._apercu))


if __name__ == '__main__':
    unittest.main()

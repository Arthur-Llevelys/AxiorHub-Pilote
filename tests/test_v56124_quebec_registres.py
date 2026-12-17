"""5.6.124 (demande de l'avocat) : registres québécois (RDPRM, registre foncier) en liens guidés et portail des Services judiciaires
numériques (Lexius, Greffe numérique judiciaire du Québec). Aucun appel réseau ; données fictives."""
import unittest

from agent import actes_qc56120 as A
from agent import registres_qc56120 as R


class Registres(unittest.TestCase):
    def test_rdprm_et_registre_foncier_proposes_selon_le_regime(self):
        for regime in ('quebec', 'federal'):
            ids = [r['id'] for r in R.registres_pour({'regime': regime})['registres']]
            self.assertIn('req', ids)
            self.assertIn('rdprm', ids)
            self.assertIn('registre_foncier', ids)
        self.assertEqual(R.registres_pour({})['registres'], [])                       # régime à préciser : rien d'office
        self.assertEqual(R.registres_pour({'regime': 'etranger'})['registres'], [])

    def test_liens_officiels_https_et_sources_controlees(self):
        for cle in ('rdprm', 'registre_foncier'):
            reg = R.REGISTRES[cle]
            self.assertEqual(reg['mode'], 'lien_guide')
            for _nom, url in reg['liens']:
                self.assertTrue(url.startswith('https://'), url)
                self.assertTrue(R.source_officielle(url, cle), url)
        self.assertFalse(R.source_officielle('https://www.exemple.test/rdprm', 'rdprm'))
        self.assertFalse(R.source_officielle('http://www.rdprm.gouv.qc.ca/Consultation/', 'rdprm'))   # HTTPS seulement

    def test_portail_du_depot(self):
        self.assertTrue(A.PORTAIL.startswith('https://lexius-gnjq.justice.gouv.qc.ca/'))


if __name__ == '__main__':
    unittest.main()

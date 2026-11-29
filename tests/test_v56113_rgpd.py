"""5.6.113 (RGPD) : documents pour le cabinet — registre, AIPD, clause de lettre de mission, note de confidentialité — remplis au
téléchargement avec les réglages (services activés, transferts, durées, mesures), en Markdown et en Word ; administrateur seulement.

Données fictives (SAS EXEMPLE, DURAND, example.test) ; aucun réseau.
"""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from agent import conservation56113 as C, rgpd56113 as G
from test_v56109_historique import ADMIN, DURAND, PREFIX
from test_v56113_conservation import Conservation

ROOT = Path(__file__).resolve().parents[1]
INTERDITS = ('généré par ia', 'généré par l’ia', 'généré par une ia', 'vous interagissez', 'règlement européen sur l’ia', 'règlement sur l’ia',
             'ai act', 'rédigé avec l’aide', 'contenu généré')


class Documents(Conservation):
    def test_modeles_du_depot_sans_donnee_et_avec_l_avertissement(self):
        for genre, (fichier, _) in G.MODELES.items():
            texte = (ROOT / 'docs' / fichier).read_text(encoding='utf-8')
            if genre != 'confidentialite':
                self.assertIn('Aide à adapter et à valider par le cabinet, responsable du traitement', texte)
                self.assertIn('{{cabinet}}', texte)                         # valeur du cabinet remplie au téléchargement
            self.assertFalse([m for m in INTERDITS if m in texte.lower()], fichier)

    def test_registre_rempli_avec_les_reglages(self):
        self.d.setting('cabinet5631:cabinet', 'SAS EXEMPLE AVOCATS')
        self.appel('POST', 'reglage', {'revision': 0, 'durees': {'reunions_audio': '90'}})
        self.d.c['ai_providers'] = {'essai': {'type': 'anthropic', 'enabled': True, 'external_data_allowed': True}}
        md = G.markdown(self.d, 'registre')
        self.assertNotIn('{{', md)
        self.assertIn('Aide à adapter et à valider par le cabinet', md)
        self.assertIn('| Réunions : audio | 90 jours | non |', md)                  # durées = tableau « Données et conservation »
        self.assertIn('| Dossiers et leurs pièces | 5 ans | jamais |', md)
        self.assertIn('Anthropic', md)
        self.assertIn('hors de l’Union européenne : Anthropic', md)                # transfert hors UE selon les fournisseurs activés
        self.assertIn('article 9', md)
        self.assertIn("Contenus relus et validés par l'avocat, sous sa responsabilité éditoriale.", md)
        self.assertFalse([m for m in INTERDITS if m in md.lower()])

    def test_sans_service_externe_aucun_transfert(self):
        self.d.c['ai_providers'] = {}
        md = G.markdown(self.d, 'aipd')
        self.assertIn('Aucun service externe situé hors de l’Union européenne', md)
        clause = G.markdown(self.d, 'clause')
        self.assertIn('Aucun service externe n’est activé à ce jour', clause)
        self.assertIn("sans recours à un service externe d'intelligence artificielle", clause)
        self.assertNotIn('{{', clause)
        self.assertFalse([m for m in INTERDITS if m in clause.lower()])

    def test_word_produit_par_le_generateur_existant(self):
        self.d.setting('cabinet5631:cabinet', 'SAS EXEMPLE AVOCATS')
        raw = G.docx(self.d, 'clause')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read('word/document.xml').decode('utf-8')
        self.assertIn('SAS EXEMPLE AVOCATS', xml)
        self.assertIn('Aide à adapter et à valider par le cabinet', xml)
        self.assertNotIn('projet à relire', xml.lower())                             # pas de mention ajoutée

    def test_note_de_confidentialite_completee(self):
        md = G.markdown(self.d, 'confidentialite')
        self.assertIn('Réglages actuels du cabinet', md)
        self.assertIn('Données et conservation (5.6.113)', md)
        self.assertIn('226-1', md)

    def test_telechargement_reserve_a_l_administrateur(self):
        refus = self.appel('GET', 'document', qui=DURAND, args={'type': 'registre', 'format': 'md'})
        self.assertEqual(refus['status'], '403 Forbidden')
        ok = self.appel('GET', 'document', args={'type': 'registre', 'format': 'docx'})
        self.assertEqual((ok['status'], ok['kind']), ('200 OK', G.DOCX_MIME))
        self.assertIn("filename*=UTF-8''registre-des-traitements.docx", dict(ok['headers'])['Content-Disposition'])
        md = self.appel('GET', 'document', args={'type': 'aipd', 'format': 'md'})
        self.assertTrue(md['body'].decode('utf-8').startswith('# Trame d'))
        inconnu = self.appel('GET', 'document', args={'type': 'autre', 'format': 'md'})
        self.assertEqual(inconnu['json']['error'], 'document_inconnu')
        trace = self.d.db.execute("SELECT data FROM audit WHERE action='rgpd56113_document' ORDER BY id DESC").fetchone()[0]
        self.assertEqual(json.loads(trace), {'document': 'aipd', 'format': 'md'})

    def test_liens_dans_la_rubrique(self):
        html = C.section_html(self.d, PREFIX, 'administrateur')
        self.assertIn('Documents pour le cabinet', html)
        for genre in G.MODELES:
            self.assertIn('document?type=%s&amp;format=docx' % genre, html)


if __name__ == '__main__':
    unittest.main()

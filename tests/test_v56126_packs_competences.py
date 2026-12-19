"""5.6.126 : packs de compétences MikeOSS (licence MIT) fournis avec AxiorHub — décision de l'avocat « All, as packs » (18 décembre 2026).

- Contenu livré : 11 packs, 169 compétences ; textes d'origine (en-tête YAML lisible par le lecteur strict), licence MIT, auteur, source à
  la révision, titre et description en français ; colonnes converties pour chaque revue tabulaire ; aucun fichier exécutable.
- Installation : toutes DÉSACTIVÉES ; un pack s'active d'un geste (approbation de chaque compétence, version épinglée) et se désactive
  de même ; rôle administrateur ou avocat seulement.
- Droit : une compétence finlandaise n'est jamais candidate pour un dossier français ; RGPD et méthodes générales restent génériques.
- Revue : seules les revues tabulaires d'un pack ACTIVÉ apparaissent comme jeux de questions, avec leurs colonnes ; désactiver le pack
  ramène le dossier au jeu par défaut.
Données fictives, aucun modèle ni réseau."""
import json
from pathlib import Path
import unittest

from agent import competences5632 as c32, packs_competences56126 as P, revue56117 as RV, yaml5683 as Y
from agent.common import Stop
from test_v56117_revue import Base as RevueBase, DURAND, MID

RACINE = Path(__file__).resolve().parents[1] / 'resources' / 'skills'
EXECUTABLES = ('.py', '.js', '.sh', '.ps1', '.bat', '.cmd', '.exe', '.dll')


class Contenu(unittest.TestCase):
    def test_index_onze_packs_169_competences(self):
        packs = P.index()['packs']
        self.assertEqual(len(packs), 11)
        self.assertEqual(sum(len(p['dossiers']) for p in packs), 169)
        self.assertEqual(P.index()['source']['licence'], 'MIT')
        self.assertTrue((RACINE / 'mike' / 'LICENSE-MIT.txt').read_text(encoding='utf-8').startswith('MIT License'))
        self.assertIn('Provenance', (RACINE / 'mike' / 'PROVENANCE.md').read_text(encoding='utf-8'))
        for p in packs:
            self.assertTrue(p['titre'] and len(p['titre']) <= 80, p['cle'])
            self.assertTrue(p['description'])
        self.assertEqual({p['cle'] for p in packs if p['suggere']}, {'general', 'eu-gdpr', 'eu-ai-governance', 'legal-verification'})

    def test_chaque_manifeste_complet_desactive_mit_et_source(self):
        ids = set()
        for d in P.dossiers():
            m = json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8'))
            self.assertTrue(m['id'].startswith('builtin.mike.'), d)
            self.assertNotIn(m['id'], ids)
            ids.add(m['id'])
            self.assertIs(m['enabled_default'], False)
            self.assertEqual(m['license'], 'MIT')
            self.assertTrue(m['author'])
            self.assertIn('/tree/', m['source'])
            self.assertTrue(0 < len(m['name']) <= 80, d)
            self.assertEqual(m['instructions'], ['SKILL.md'])
            meta, _ = Y.frontmatter((RACINE / d / 'SKILL.md').read_text(encoding='utf-8'))   # texte d'origine, en-tête lisible
            self.assertEqual(meta['name'], m['mike']['nom'])
            if m['mike']['type'] == 'tabular':
                colonnes = json.loads((RACINE / d / m['revue']).read_text(encoding='utf-8'))
                self.assertTrue(0 < len(colonnes) <= P.MAX_COLONNES, d)
                self.assertTrue(all(c['libelle'] and c['consigne'] for c in colonnes))
        self.assertEqual(len(ids), 169)

    def test_aucun_fichier_executable(self):
        fichiers = [f for f in (RACINE / 'mike').rglob('*') if f.is_file()]
        self.assertFalse([f for f in fichiers if f.suffix.lower() in EXECUTABLES])
        self.assertEqual({f.suffix.lower() for f in fichiers} - {'.md', '.json', '.yaml', '.txt', '.docx'}, set())

    def test_droit_etranger_jamais_candidat_pour_un_dossier_francais(self):
        def manifeste(cle, nom):
            return json.loads((RACINE / 'mike' / cle / nom / 'manifest.json').read_text(encoding='utf-8'))
        fi = next(json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8')) for d in P.pack('finnish-law')['dossiers'])
        self.assertEqual(fi['jurisdictions'], ['FI'])
        self.assertFalse(c32.compatible_droit(fi, 'FR'))
        self.assertTrue(c32.compatible_droit(fi, 'FI'))
        rgpd = next(json.loads((RACINE / d / 'manifest.json').read_text(encoding='utf-8')) for d in P.pack('eu-gdpr')['dossiers'])
        self.assertEqual(rgpd['jurisdictions'], [])
        self.assertTrue(c32.compatible_droit(rgpd, 'FR'))
        self.assertTrue(c32.compatible_droit(manifeste('general', 'nda-review'), 'FR'))


class Activation(RevueBase):
    def setUp(self):
        super().setUp()
        c32.ensure_builtin(self.d)

    def etat(self, sid):
        return self.d.db.execute('SELECT enabled FROM skill_state5632 WHERE id=?', (sid,)).fetchone()[0]

    def test_installees_desactivees_puis_pack_active_et_desactive(self):
        ids = P.ids_du_pack('eu-gdpr')
        self.assertEqual(len(ids), 7)
        self.assertEqual([self.etat(i) for i in ids], [0] * 7)
        etat = {p['cle']: p for p in P.etats(self.d)}
        self.assertEqual((etat['eu-gdpr']['total'], etat['eu-gdpr']['actives']), (7, 0))
        out = P.activer(self.d, DURAND[0], 'avocat', 'eu-gdpr', True)
        self.assertEqual(out['competences'], 7)
        self.assertIn('activé', out['message'])
        self.assertEqual([self.etat(i) for i in ids], [1] * 7)
        epingles = self.d.db.execute('SELECT COUNT(*) FROM competences56119_epingles WHERE id LIKE ?', ('builtin.mike.eu_gdpr.%',)).fetchone()[0]
        self.assertEqual(epingles, 7)                                   # chaque compétence approuvée, version épinglée
        self.assertEqual({p['cle']: p for p in P.etats(self.d)}['eu-gdpr']['actives'], 7)
        self.assertEqual(self.etat(P.ids_du_pack('finnish-law')[0]), 0)  # les autres packs restent désactivés
        P.activer(self.d, DURAND[0], 'administrateur', 'eu-gdpr', False)
        self.assertEqual([self.etat(i) for i in ids], [0] * 7)
        c32.ensure_builtin(self.d)                                      # réinstallation : le choix de l'avocat est conservé
        self.assertEqual([self.etat(i) for i in ids], [0] * 7)

    def test_role_et_pack_inconnu_refuses(self):
        for role in ('assistant', 'collaborateur', ''):
            with self.assertRaises(Stop) as ex:
                P.activer(self.d, 'x@example.test', role, 'eu-gdpr', True)
            self.assertEqual(str(ex.exception), 'role_insuffisant')
        with self.assertRaises(Stop) as ex:
            P.activer(self.d, DURAND[0], 'avocat', 'inexistant', True)
        self.assertEqual(str(ex.exception), 'pack_inconnu')

    def test_section_de_la_page_competences(self):
        html = P.section_html(self.d, 'avocat', lambda route, champs, bouton: '<form data-route="%s">%s</form>' % (route, bouton))
        self.assertEqual(html.count('k56126-pack"'), 11)
        self.assertIn('Activer le pack', html)
        self.assertIn('licence MIT', html)
        self.assertNotIn('Activer le pack', P.section_html(self.d, 'assistant', lambda *a: 'BOUTON'))

    def test_revue_tabulaire_d_un_pack_active(self):
        jeu = 'mike.general.nda_tabular_review'
        self.assertNotIn(jeu, RV.tous_jeux(self.d))                     # pack désactivé : rien de proposé
        P.activer(self.d, DURAND[0], 'avocat', 'general', True)
        jeux = RV.tous_jeux(self.d)
        self.assertIn(jeu, jeux)
        self.assertIn('conseil', jeux)
        qs, rev = RV.questions(self.d, jeu)
        self.assertEqual(rev, 0)
        self.assertEqual(qs[0]['id'], 'c00')
        self.assertTrue(all(q['libelle'] and q['consigne'] for q in qs))
        r = self.revue('jeu', {'d': MID, 'jeu': jeu, 'version': 0, 'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['body'])
        g = RV.grille(self.d, DURAND, MID, self.index)
        self.assertEqual((g['jeu'], len(g['questions'])), (jeu, len(qs)))
        self.assertEqual(g['jeu_libelle'], jeux[jeu][0])
        P.activer(self.d, DURAND[0], 'avocat', 'general', False)
        self.assertEqual(RV.grille(self.d, DURAND, MID, self.index)['jeu'], 'conseil')   # pack désactivé : jeu par défaut


if __name__ == '__main__':
    unittest.main()

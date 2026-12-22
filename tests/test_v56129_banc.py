"""5.6.129 (lots RM, PR2 et QR) : banc public de rédaction, maturité fonction par fonction, README.

- cas fictifs chargés et contrôlés (au moins 12 en français, 2 par langue étrangère des packs), compatibles avec l'outil de la 5.6.118 ;
- le jeu de vérification n'est JAMAIS servi au réglage (refus explicite, fuite détectée) ;
- notation automatique partielle (structure, éléments, citations, longueur) et rapport JSON ; références à la note maximale ;
- aucune donnée réelle ; banc figé par son manifeste ;
- README : mention « VERSION EXPERIMENTALE » gardée (décision D5), poste d'abord, renvois vers les documents ; docs/MATURITE.md conforme au
  registre du logiciel.
"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from agent import redaction_banc56129 as B
from agent import socle56122 as S
from agent.fonctions5631 import FUNCTIONS

ROOT = Path(__file__).resolve().parents[1]
BANC = ROOT / 'bench' / 'public56129'
AUTEUR = 'rai' + 'nio'          # écrit en deux morceaux : le contrôle de confidentialité du dépôt ne cite l'auteur nulle part ici


def _copie_du_banc(test):
    dossier = Path(tempfile.mkdtemp(prefix='axh-banc56129-'))
    test.addCleanup(shutil.rmtree, dossier, True)
    cible = dossier / 'redaction'
    shutil.copytree(B.RACINE, cible)
    return cible


def _ecrire_json(chemin, valeur):
    chemin.write_text(json.dumps(valeur, ensure_ascii=False, indent=1), encoding='utf-8')


class Cas(unittest.TestCase):
    def setUp(self):
        self.jeux = B.charger_tous()

    def test_cas_charges_par_langue_et_genre(self):
        tous = self.jeux['reglage']['cas'] + self.jeux['verification']['cas']
        par_langue = {}
        for c in tous:
            par_langue[c['langue']] = par_langue.get(c['langue'], 0) + 1
        self.assertGreaterEqual(par_langue['fr'], 12)
        for lg in ('en', 'de', 'es'):
            self.assertGreaterEqual(par_langue[lg], 2, lg)
            for nom in B.JEUX:                                     # une langue étrangère dans chacun des deux jeux
                self.assertTrue([c for c in self.jeux[nom]['cas'] if c['langue'] == lg], (nom, lg))
        self.assertEqual({c['genre'] for c in tous if c['langue'] == 'fr'}, set(B.GENRES))
        self.assertEqual(len({c['id'] for c in tous}), len(tous))
        for c in tous:
            ref = B.reference(c)
            self.assertGreater(B.mots(ref), 100, c['id'])
            self.assertTrue(c['id'].startswith(B.PREFIXES[c['jeu']]))

    def test_compatible_avec_l_outil_de_mesure_56118(self):
        from agent import qualification56118 as Q
        for nom in B.JEUX:
            jeu = Q.charger_jeu(B.RACINE / ('%s.json' % nom))
            self.assertEqual(jeu['nombre'], self.jeux[nom]['nombre'])
            self.assertEqual({c['tache'] for c in jeu['cas']}, {'redaction'})

    def test_grille_ecrite_et_bareme_sur_100(self):
        g = B.charger_grille()
        b = B.bareme(g)
        self.assertEqual(sum(b.values()), 100)
        self.assertEqual(sum(v for k, v in b.items() if k not in B.MANUELS), 55)
        md = (B.RACINE / 'grille.md').read_text(encoding='utf-8')
        for c in g['criteres']:
            self.assertRegex(md, r'\(`%s`\) \| %d \|' % (c['id'], c['points']))

    def test_banc_fige_par_son_manifeste(self):
        self.assertEqual(B.controler_manifeste(), [])
        copie = _copie_du_banc(self)
        ref = copie / 'references' / 'RDV-FR-02.md'
        ref.write_text(ref.read_text(encoding='utf-8') + '\nAjout.\n', encoding='utf-8')
        (copie / 'references' / 'RDV-FR-99.md').write_text('x', encoding='utf-8')
        diff = B.controler_manifeste(copie)
        self.assertIn('modifie:references/RDV-FR-02.md', diff)
        self.assertIn('non_declare:references/RDV-FR-99.md', diff)
        # fins de ligne Windows : même empreinte
        p = copie / 'grille.md'
        p.write_bytes(p.read_bytes().replace(b'\n', b'\r\n'))
        self.assertNotIn('modifie:grille.md', B.controler_manifeste(copie))

    def test_citations_des_references_relues_ou_marquees(self):
        verifiees = json.loads((B.RACINE / 'citations-verifiees.json').read_text(encoding='utf-8'))
        cles = {t['cle'] for t in verifiees['textes']}
        for t in verifiees['textes']:
            self.assertTrue(t['source'].startswith(('https://www.legifrance.gouv.fr/', 'https://www.gesetze-im-internet.de/',
                                                    'https://www.boe.es/', 'https://www.legislation.gov.uk/')), t)
        for nom in B.JEUX:
            for c in self.jeux[nom]['cas']:
                for x in B.citations(B.reference(c), c['langue']):
                    # toute citation d'une référence est relue sur une source officielle, ou porte « [à vérifier] »
                    self.assertTrue(x['marquee'] or x['cle'] in cles, (c['id'], x))
                for x in c['attendu'].get('citations_attendues') or []:
                    self.assertIn(x, cles, c['id'])


class Separation(unittest.TestCase):
    def test_verification_jamais_servie_au_reglage(self):
        verif = B.charger_jeu('verification')
        for c in verif['cas']:
            with self.assertRaises(B.VerificationInterdite):
                B.servir_au_reglage([c])
        reglage = B.jeu_de_reglage()
        with self.assertRaises(B.VerificationInterdite):        # un seul cas de vérification dans un lot : tout le lot est refusé
            B.servir_au_reglage(reglage['cas'] + verif['cas'][:1])
        servis = B.servir_au_reglage(reglage['cas'])
        self.assertEqual(len(servis), reglage['nombre'])
        ids_v = {c['id'] for c in verif['cas']}
        tout = json.dumps(servis, ensure_ascii=False)
        self.assertFalse([i for i in ids_v if i in tout])
        for c in verif['cas']:                                    # aucune phrase des références de vérification
            plus_longue = max(B.reference(c).splitlines(), key=len)
            self.assertNotIn(plus_longue, tout, c['id'])
        # un cas maquillé (identifiant de réglage, mais jeu « verification ») est refusé aussi
        faux = dict(verif['cas'][0], id='RDR-FR-99')
        with self.assertRaises(B.VerificationInterdite):
            B.servir_au_reglage([faux])

    def test_fuite_vers_le_jeu_de_reglage_detectee(self):
        copie = _copie_du_banc(self)
        reglage = json.loads((copie / 'reglage.json').read_text(encoding='utf-8'))
        verif = json.loads((copie / 'verification.json').read_text(encoding='utf-8'))
        # 1. un cas de vérification recopié sous un identifiant de réglage : même consigne → fuite
        fuite = dict(verif['cas'][0], id='RDR-FR-99', jeu='reglage', reference='references/RDR-FR-99.md')
        (copie / 'references' / 'RDR-FR-99.md').write_text(B.reference(verif['cas'][0]), encoding='utf-8')
        _ecrire_json(copie / 'reglage.json', dict(reglage, cas=reglage['cas'] + [fuite]))
        with self.assertRaises(B.VerificationInterdite):
            B.jeu_de_reglage(copie)
        # 2. un cas marqué « verification » dans le fichier de réglage : refusé au chargement
        _ecrire_json(copie / 'reglage.json', dict(reglage, cas=reglage['cas'] + [verif['cas'][1]]))
        with self.assertRaises(B.JeuInvalide):
            B.jeu_de_reglage(copie)
        # 3. un cas de réglage qui pointe vers une référence de vérification : refusé
        detourne = dict(reglage['cas'][0], reference=verif['cas'][0]['reference'])
        _ecrire_json(copie / 'reglage.json', dict(reglage, cas=[detourne] + reglage['cas'][1:]))
        with self.assertRaises(B.JeuInvalide):
            B.jeu_de_reglage(copie)
        # 4. l'en-tête du fichier ne peut pas changer de jeu
        _ecrire_json(copie / 'reglage.json', dict(reglage, jeu='verification'))
        with self.assertRaises(B.JeuInvalide):
            B.charger_jeu('reglage', copie)

    def test_consignes_au_modele_sans_reference_ni_attendu(self):
        verif = B.charger_jeu('verification')
        for x, c in zip(B.consignes(verif), verif['cas']):
            texte = x['systeme'] + x['utilisateur']
            self.assertEqual(set(x), {'id', 'langue', 'genre', 'systeme', 'utilisateur'})
            for ligne in B.reference(c).splitlines():
                if len(ligne) > 80:
                    self.assertNotIn(ligne, texte, c['id'])
            for groupe in c['attendu'].get('ne_doit_pas_contenir') or []:
                self.assertNotIn(groupe, texte, c['id'])
            self.assertIn(c['consigne'], texte)


class Notation(unittest.TestCase):
    def setUp(self):
        self.grille = B.charger_grille()
        self.verif = B.charger_jeu('verification')
        self.cas = {c['id']: c for c in self.verif['cas']}

    def test_references_a_la_note_automatique_maximale(self):
        for nom in B.JEUX:
            jeu = B.charger_jeu(nom)
            r = B.rapport(jeu, {c['id']: B.reference(c) for c in jeu['cas']}, self.grille, modele='references')
            for x in r['cas']:
                self.assertEqual(x['auto'], 55.0, (x['id'], x['criteres']))
                self.assertEqual(x['ecart_auto'], 0.0)
                self.assertIsNone(x['criteres']['exactitude']['points'])     # jamais inventée : relecture humaine
                self.assertIsNone(x['criteres']['ton']['points'])

    def test_sortie_absente_notee_zero(self):
        r = B.rapport(self.verif, {}, self.grille)
        self.assertEqual(r['synthese']['rendus'], 0)
        self.assertTrue(all(x['absent'] and x['auto'] == 0 for x in r['cas']))
        self.assertEqual(r['synthese']['ecart_auto_moyen'], 55.0)

    def test_texte_degrade_perd_des_points_et_dit_pourquoi(self):
        c = self.cas['RDV-FR-02']
        ref = B.reference(c)
        texte = ref.replace('article 1648 du code civil', 'article 1648').replace('28 septembre 2026', 'fin septembre')
        texte += '\nMa cliente vous rappelle le délai d’un an pour agir.\n'
        x = B.noter_cas(c, texte, self.grille)
        self.assertLess(x['auto'], 55)
        self.assertIn('28 septembre 2026', x['criteres']['completude']['manquants'])
        self.assertIn('délai d’un an', x['criteres']['completude']['interdits'])
        self.assertIn('CC 1648', x['criteres']['citations']['attendues_manquantes'])
        self.assertTrue(x['criteres']['citations']['incompletes'])
        court = B.noter_cas(c, 'Objet : mise en demeure. SORBELLE c/ CAFELIS.', self.grille)
        self.assertEqual(court['criteres']['longueur']['points'], 0.0)

    def test_citations_relevees_dans_les_quatre_langues(self):
        fr = B.citations('Vu les articles 1344 et 1231-6 du code civil, l’article 700 du code de procédure civile, '
                         'l’article 9 du contrat, l’article 12 [à vérifier] et l’article L. 441-10 du code de commerce.', 'fr')
        cles = [x['cle'] for x in fr]
        self.assertEqual(cles[:3], ['CC 1344', 'CC 1231-6', 'CPC 700'])
        self.assertIn('CCOM L441-10', cles)
        self.assertNotIn('? 9', cles)                                  # renvoi au contrat : pas une citation
        douze = [x for x in fr if x['cle'] == '? 12'][0]
        self.assertTrue(douze['marquee'] and not douze['complete'])
        self.assertEqual([x['cle'] for x in B.citations('Article 12 – Force majeure\nTexte.', 'fr')], [])   # titre de clause
        self.assertEqual([x['cle'] for x in B.citations('gemäß §§ 286, 288 Abs. 2 und 5 BGB', 'de')], ['BGB 286', 'BGB 288'])
        self.assertEqual([x['cle'] for x in B.citations('artículos 1100 y 1108 del Código Civil; artículo 5 de la Ley 3/2004', 'es')],
                         ['CC-ES 1100', 'CC-ES 1108', 'LEY-3/2004 5'])
        self.assertEqual([x['cle'] for x in B.citations('under section 2(1) of the Unfair Contract Terms Act 1977', 'en')],
                         ['UCTA1977 2'])
        self.assertFalse(B.citations('see section 4 above', 'en')[0]['complete'])

    def test_rapport_json_complet_et_stable(self):
        sorties = {c['id']: B.reference(c) for c in self.verif['cas'][:3]}
        sorties['RDX-FR-01'] = 'inconnu'
        r = B.rapport(self.verif, sorties, self.grille, modele='gemma4-e2b')
        self.assertEqual(json.loads(B.rapport_json(r)), r)
        self.assertEqual(B.rapport_json(r), B.rapport_json(B.rapport(self.verif, sorties, self.grille, modele='gemma4-e2b')))
        self.assertEqual(r['empreinte_jeu'], self.verif['empreinte'])
        self.assertEqual(r['ignores'], ['RDX-FR-01'])
        self.assertEqual(set(r['synthese']['par_langue']), {'fr', 'en', 'de', 'es'})
        self.assertEqual(set(r['synthese']['par_genre']), set(B.GENRES))
        self.assertEqual(r['synthese']['rendus'], 3)
        self.assertIsNone(r['le'])                                    # aucune date lue de l'horloge
        self.assertEqual((r['auto_max'], r['manuel_max']), (55, 45))
        self.assertEqual(B.lire_sorties([{'id': 'A', 'texte': 'x'}]), {'A': 'x'})
        with self.assertRaises(B.JeuInvalide):
            B.lire_sorties('texte')

    def test_notes_humaines_bornees(self):
        r = B.rapport(self.verif, {c['id']: B.reference(c) for c in self.verif['cas']}, self.grille)
        c = B.combiner(r, {'RDV-FR-01': {'exactitude': 28, 'ton': 15}, 'RDV-FR-02': {'exactitude': 99, 'ton': 10}}, self.grille)
        lignes = {x['id']: x for x in c['cas']}
        self.assertEqual(lignes['RDV-FR-01']['total'], 98.0)
        self.assertIsNone(lignes['RDV-FR-02']['total'])               # note hors barème : ignorée, total vide
        self.assertIsNone(lignes['RDV-FR-03']['total'])
        self.assertEqual(c['synthese']['total_moyen_cas_relus'], 98.0)
        self.assertIsNone(r['cas'][0].get('total'))                   # le rapport d'origine n'est pas modifié

    def test_ligne_de_commande(self):
        dossier = Path(tempfile.mkdtemp(prefix='axh-banc56129-cli-'))
        self.addCleanup(shutil.rmtree, dossier, True)
        consignes = dossier / 'consignes.jsonl'
        self.assertEqual(B.main(['consignes', '--jeu', 'verification', '--sortie', str(consignes)]), 0)
        lignes = [json.loads(l) for l in consignes.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(lignes), self.verif['nombre'])
        sorties = dossier / 'sorties.json'
        sorties.write_text(json.dumps({lignes[0]['id']: 'Objet : essai'}), encoding='utf-8')
        rapport = dossier / 'rapport.json'
        self.assertEqual(B.main(['noter', '--jeu', 'verification', '--sorties', str(sorties), '--modele', 'essai',
                                 '--le', '2026-12-22', '--sortie', str(rapport)]), 0)
        r = json.loads(rapport.read_text(encoding='utf-8'))
        self.assertEqual((r['modele'], r['le'], r['synthese']['rendus']), ('essai', '2026-12-22', 1))


class DonneesFictives(unittest.TestCase):
    FICHIERS = sorted([p for p in BANC.rglob('*') if p.is_file() and p.suffix in ('.json', '.md', '.py')]
                      + [ROOT / 'docs' / 'BANC-PUBLIC.md', ROOT / 'docs' / 'MATURITE.md'])

    def test_aucune_donnee_reelle(self):
        spec = importlib.util.spec_from_file_location('privacy_scan_56129', ROOT / 'scripts' / 'privacy-scan.py')
        scan = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scan)
        self.assertGreater(len(self.FICHIERS), 25)
        for p in self.FICHIERS:
            rel = p.relative_to(ROOT).as_posix()
            texte = p.read_text(encoding='utf-8')
            self.assertEqual(scan.scan_text(rel, texte), [], rel)          # ni auteur, ni adresse, ni téléphone, ni IP, ni secret
            self.assertNotRegex(texte, '(?i)' + AUTEUR, rel)
            for courriel in re.findall(r'[\w.+-]+@([\w-]+(?:\.[\w-]+)+)', texte):
                self.assertTrue(courriel.endswith('.test'), (rel, courriel))
            self.assertNotRegex(texte, r'\bFR\d{2}(?: ?\d{4}){5}', rel)        # aucun IBAN
            for url in re.findall(r'https?://([^/\s)"\'`]+)', texte):
                self.assertIn(url, ('www.legifrance.gouv.fr', 'www.gesetze-im-internet.de', 'www.boe.es', 'www.legislation.gov.uk',
                                    '127.0.0.1:8888', '127.0.0.1:11434'), (rel, url))

    def test_cas_ancres_dans_la_fiction(self):
        for nom in B.JEUX:
            jeu = B.charger_jeu(nom)
            self.assertTrue(jeu['cabinet']['courriel'].endswith('.example.test'))
            for c in jeu['cas']:
                texte = json.dumps(c, ensure_ascii=False)
                self.assertNotRegex(texte, r'\b(?:Paris|Lyon|Marseille|London|Berlin|Madrid)\b', c['id'])   # villes inventées


class Documentation(unittest.TestCase):
    def test_readme_garde_la_mention_et_renvoie_vers_les_documents(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn('**ATTENTION : VERSION EXPERIMENTALE**', readme)        # décision D5 : mention globale gardée telle quelle
        for doc in ('docs/MATURITE.md', 'docs/BANC-PUBLIC.md', 'docs/SECURITE.md'):
            self.assertIn('](%s)' % doc, readme)
        for doc in ('docs/MATURITE.md', 'docs/BANC-PUBLIC.md'):
            self.assertTrue((ROOT / doc).is_file(), doc)
        self.assertNotRegex(readme, r'(?i)cabinet\s+' + AUTEUR)
        # le poste d'abord, relié par le réseau local ou Tailscale ; le serveur en option
        self.assertLess(readme.index('## Votre poste d\'abord'), readme.index('## Installer'))
        self.assertLess(readme.index('Poste Windows 11'), readme.index('**Serveur Linux**'))
        for mot in ('Tailscale', 'réseau local', 'option'):
            self.assertIn(mot, readme)
        self.assertLess(len(readme.splitlines()), 330)                       # raccourci : le détail est dans docs/

    def test_maturite_conforme_au_registre(self):
        doc = (ROOT / 'docs' / 'MATURITE.md').read_text(encoding='utf-8')
        self.assertIn('VERSION EXPERIMENTALE', doc)
        niveaux = {'Stable': 'stable', 'À l’essai': 'essai', 'Expérimental': 'experimental'}
        courant, lus = None, {}
        for ligne in doc.splitlines():
            m = re.match(r'^## (Stable|À l’essai|Expérimental) \((\d+)\)$', ligne)
            if m:
                courant = niveaux[m.group(1)]
                continue
            if ligne.startswith('## '):
                courant = None
            m = re.match(r'^\| [^|]+ \| `([a-z_]+)` \| `([^`]+)` \| (oui|non) \|(.*)$', ligne)
            if m and courant:
                fid = m.group(1)
                self.assertNotIn(fid, lus)
                lus[fid] = courant
                self.assertEqual(m.group(3) == 'oui', fid in S.SOCLE, fid)
                if courant == 'stable':                                     # rien de stable sans preuve dans les tests
                    preuves = re.findall(r'`(test_[\w]+\.py)`', m.group(4))
                    self.assertTrue(preuves, fid)
                    for p in preuves:
                        self.assertTrue((ROOT / 'tests' / p).is_file(), p)
        self.assertEqual(lus, {f[0]: S.maturite(f[0]) for f in FUNCTIONS})
        for niv, titre in (('stable', 'Stable'), ('essai', 'À l’essai'), ('experimental', 'Expérimental')):
            self.assertIn('## %s (%d)' % (titre, sum(1 for f in FUNCTIONS if S.maturite(f[0]) == niv)), doc)

    def test_banc_public_sans_score_non_mesure(self):
        doc = (ROOT / 'docs' / 'BANC-PUBLIC.md').read_text(encoding='utf-8')
        resultats = doc.split('## Résultats', 1)[1].split('\n## ', 1)[0]
        lignes = [l for l in resultats.splitlines() if l.startswith('| ') and not l.startswith('| Modèle') and not l.startswith('|---')]
        self.assertEqual(len(lignes), 4)
        for nom in ('Gemma 4 E2B', 'Gemma 4 26B', 'Qwen3.5-9B', 'Qwen4'):
            self.assertIn(nom, resultats)
        for l in lignes:
            cellules = [x.strip() for x in l.strip('|').split('|')][1:]
            self.assertEqual(set(cellules), {'à mesurer'}, l)
        self.assertNotRegex(doc, r'\d+(?:[.,]\d+)?\s?%')                     # aucun pourcentage annoncé
        for chemin in ('bench/public56129/rediger_local.py', 'agent/cas56127/verification.json', 'scripts/mesure-qualification56118.py'):
            self.assertIn(chemin, doc)
            self.assertTrue((ROOT / chemin).is_file(), chemin)

    def test_outil_de_redaction_locale_refuse_une_adresse_publique(self):
        spec = importlib.util.spec_from_file_location('rediger_local_56129', BANC / 'rediger_local.py')
        outil = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(outil)
        self.assertTrue(outil.adresse_locale('http://127.0.0.1:8888'))
        self.assertTrue(outil.adresse_locale('http://192.168.1.20:11434'))
        for url in ('https://api.example.test', 'http://8.8.8.8', 'ftp://127.0.0.1', 'http://'):
            self.assertFalse(outil.adresse_locale(url), url)
        erreur = io.StringIO()
        with contextlib.redirect_stderr(erreur):
            code = outil.main(['--consignes', 'x.jsonl', '--modele', 'm', '--adresse', 'https://api.example.test', '--sortie', 'y.json'])
        self.assertEqual(code, 2)
        self.assertIn('Adresse refusée', erreur.getvalue())


if __name__ == '__main__':
    unittest.main()

"""5.6.116 (lot L3) : page Courriels allégée — barre du courriel sur une ligne (E1), états utiles et « Classer dans un dossier » (E2), barre de
la liste allégée (E3), colonne des dossiers redimensionnable (E5), erreurs en clair (E6).

Le comportement à l'écran est vérifié par les parcours Edge P116q à P116u (``scripts/parcours_p116l3.py``) ; ici : montage sur la page (nouvelle
interface seulement), fichiers servis, feuille regroupée à jour, traductions, repères indépendants de la langue, sûreté du script (aucun HTML
injecté, stockage du navigateur toujours protégé), et la règle « message en clair » de l'E6 exécutée par Node quand il est présent.
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from agent import boite56106, ecrans5632 as E
from test_v56106_liste import Base
from test_v56107_langues import litteraux_js, texte_visible_js

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
JS = STATIC / 'v56116-courriels.js'
CSS = STATIC / 'v56116-courriels.css'
REPLI = 'Une erreur est survenue. Réessayez ; si elle persiste, voyez Paramètres › Diagnostic.'


def source():
    return JS.read_text(encoding='utf-8')


# --------------------------------------------------------------------------------------------- montage
class Montage(Base):
    def test_page_nouvelle_interface_charge_le_script_apres_le_lot_L(self):
        page = self.call('/courriels', query='vue=boite')['body']
        self.assertIn('/static/v56116-courriels.js', page)
        self.assertLess(page.index('/static/v56106-liste.js'), page.index('/static/v56116-courriels.js'))

    def test_contre_exemple_presentation_historique_sans_le_script(self):
        from agent import interface56100
        interface56100.regler_cabinet(self.desk, False)
        self.assertNotIn('/static/v56116-courriels.js', self.call('/courriels', query='vue=boite')['body'])

    def test_monter_rend_les_deux_scripts(self):
        body, head = boite56106.monter('<section class="bx5625" id="bx5625"></section>', '', '/p', None, 'cabinet')
        self.assertIn('class="bx5625 bx56106"', body)
        self.assertEqual(re.findall(r'src="([^"]+)"', head), ['/p/static/v56106-liste.js', '/p/static/v56116-courriels.js'])

    def test_fichiers_servis_et_feuille_regroupee_a_jour(self):
        from agent.shell501 import BUNDLE
        from agent.web440 import STATIC as SERVIS
        self.assertEqual(SERVIS['/static/v56116-courriels.js'], 'text/javascript')
        self.assertEqual(SERVIS['/static/v56116-courriels.css'], 'text/css')
        self.assertIn('v56116-courriels.css', BUNDLE)
        self.assertLess(BUNDLE.index('v56106-liste.css'), BUNDLE.index('v56116-courriels.css'))   # après la feuille du lot L qu'elle complète
        self.assertIn(CSS.read_text(encoding='utf-8').strip()[-80:], (STATIC / 'app520.css').read_text(encoding='utf-8'))
        r = self.call('/static/v56116-courriels.js')
        self.assertTrue(r['status'].startswith('200'), r['status'])


# --------------------------------------------------------------------------------------------- E1 à E6 : contenu du script
class Script(unittest.TestCase):
    def test_E1_barre_une_ligne_et_commandes_d_origine_deplacees(self):
        js, css = source(), CSS.read_text(encoding='utf-8')
        self.assertIn('flex-wrap:nowrap', css)
        self.assertIn('container-type:inline-size', css)                 # libellés repliés seulement si la barre est vraiment étroite
        for cle in ("'repondre-tous'", "'plus-tard'", "'repondre-ia'", "'marquer'", "'routine'", "'imprimer'", "'enregistrer'", "'conversation'",
                    "'tache'", "'agenda'", "'transferer'", "'archiver'", "'supprimer'", "'classer'"):
            self.assertIn(cle, js)
        # rien n'est recodé : les boutons d'origine sont déplacés ; une commande inconnue reste accessible dans « Plus »
        self.assertIn("dansMenu(s.plus.panneau, n, n.getAttribute('data-q116') || 'autre')", js)
        self.assertIn("s.reserve.appendChild(n)", js)
        self.assertIn("'aria-haspopup': 'menu'", js)
        for touche in ("'ArrowDown'", "'ArrowUp'", "'Home'", "'End'", "'Escape'", "'Tab'"):
            self.assertIn(touche, js)

    def test_E1_point_d_accroche_du_lot_L2(self):
        js = source()
        self.assertIn("n.id = 'q116-repondre-ia'", js)
        self.assertIn('repondreIA: function ()', js)
        self.assertIn('[data-q116="repondre-ia"]', js)

    def test_E1_classer_un_seul_panneau(self):
        js = source()
        for x in ("agirSur('move'", "agirSur('classer'", "agirSur('sous_dossier'", "'Rechercher un dossier…'", 'm567/matters', '.bx5625-classer-btn'):
            self.assertIn(x, js)

    def test_E2_etats_utiles_seulement(self):
        js = source()
        for libelle in ('À examiner', 'Brouillon prêt', 'Envoi programmé', 'Attention'):
            self.assertIn("'" + libelle + "'", js)
        self.assertNotIn("'Ignoré'", js)
        self.assertIn("s.classList.add('ax-technique')", js)          # les autres états : seulement avec les détails techniques
        self.assertIn("egal(p.textContent, 'Dossier : à choisir')", js)
        self.assertIn("'📁 Classer dans un dossier'", js)

    def test_E3_barre_de_la_liste(self):
        js, css = source(), CSS.read_text(encoding='utf-8')
        self.assertIn('.c5670-traiter:disabled{display:none}', css)    # « Traiter (IA) » seulement avec une sélection
        self.assertIn('.c5670-all{display:none}', css)
        self.assertIn("id: 'q116-tout'", js)
        self.assertIn('[data-role="sent"]', js)                         # « Envois programmés » sous « Envoyés »
        self.assertIn("'Filtrer'", js)

    def test_E5_largeur_memorisee_stockage_protege(self):
        js = source()
        self.assertIn("'axh-q116-dossiers'", js)
        for ligne in js.splitlines():
            if 'localStorage' in ligne and not ligne.strip().startswith(('//', '/*', '*')):
                self.assertIn('try {', ligne, ligne)                    # chaque accès dans un try/catch (navigation privée, stockage bloqué)
        self.assertIn("role: 'separator'", js)
        self.assertIn("'aria-valuenow'", js)

    def test_surete_aucun_html_injecte_et_reperes_independants_de_la_langue(self):
        js = source()
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('insertAdjacentHTML', js)
        self.assertEqual(re.findall(r"""\[title="[^"]*[A-Za-zÀ-ÿ]{3}[^"]*"\]|\[title="' \+""", js), [])
        self.assertIn('t === fr || t === tr(fr)', js)                    # infobulle française OU traduite (v5634t.js)

    def test_traductions_de_toutes_les_phrases_du_script(self):
        tables = {l: E.dictionary(l) for l in ('en', 'de', 'es')}
        manquants, vus = [], 0
        for no, s in litteraux_js(JS):
            if not texte_visible_js(s) and s not in ('Classer…', 'Affichage', 'Filtrer', 'Attention', 'Classer ce courriel', 'Autres réponses',
                                                     'Plus d’actions', 'Brouillon prêt', 'Envoi programmé'):
                continue
            vus += 1
            for lang, table in tables.items():
                if E.phrase(s, table) is None:
                    manquants.append('%d (%s) %s' % (no, lang, s))
        self.assertGreater(vus, 20)
        self.assertEqual(manquants, [])
        self.assertEqual(E.phrase('Déplacer dans « Expertises DOS-001 »', tables['en']), 'Move to “Expertises DOS-001”')
        self.assertEqual(E.phrase(REPLI, tables['de']), 'Ein Fehler ist aufgetreten. Versuchen Sie es erneut; wenn er weiter auftritt, siehe Einstellungen › Diagnose.')

    def test_libelles_courts_dans_les_trois_langues(self):
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            for k in ('Classer…', 'Plus ▾', 'Filtrer', 'Tout cocher', 'Brouillon prêt', 'À examiner', 'Attention'):
                self.assertLessEqual(len(table[k]), len(k) + 6, (lang, k, table[k]))


# --------------------------------------------------------------------------------------------- E6 : la règle, exécutée par Node
NODE = shutil.which('node')
HARNAIS = r"""
const vm = require('vm'), fs = require('fs');
const doc = { readyState: 'loading', addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; } };
const win = { addEventListener() {} };
const ctx = { window: win, document: doc, setTimeout, MutationObserver: function () { this.observe = function () {}; }, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const api = win.axh56116Courriels, cas = JSON.parse(process.argv[2]);
process.stdout.write(JSON.stringify(cas.map(c => c[0] === 'message' ? api.messageClair(c[1]) : api.texteClair(c[1], c[2]))));
"""


@unittest.skipUnless(NODE, 'Node absent : la règle E6 est vérifiée par le parcours P116u')
class Erreurs(unittest.TestCase):
    def executer(self, cas):
        sortie = subprocess.run([NODE, '-e', HARNAIS, str(JS), json.dumps(cas)], capture_output=True, text=True, encoding='utf-8', timeout=30, check=True)
        return json.loads(sortie.stdout)

    def test_E6_codes_et_messages_techniques_remplaces(self):
        r = self.executer([['message', {'message': 'message_trop_volumineux'}], ['message', 'introuvable'], ['message', 'Failed to fetch'],
                           ['message', 'NetworkError when attempting to fetch resource.'], ['message', {'message': ''}],
                           ['texte', 'Dossiers indisponibles : reponse_invalide', False], ['texte', 'Affichage enrichi indisponible : introuvable', False],
                           ['texte', 'Brouillon non enregistré (erreur_imap_append)', False]])
        self.assertEqual(r[:5], [REPLI] * 5)
        self.assertEqual(r[5], {'texte': 'Dossiers indisponibles. ' + REPLI, 'code': 'reponse_invalide'})
        self.assertEqual(r[6], {'texte': 'Affichage enrichi indisponible. ' + REPLI, 'code': 'introuvable'})
        self.assertEqual(r[7], {'texte': 'Brouillon non enregistré. ' + REPLI, 'code': 'erreur_imap_append'})

    def test_E6_contre_exemples_message_clair_garde(self):
        clairs = ['La boîte a changé depuis l’affichage de la liste (réindexée par le serveur) : rien n’a été fait. Rechargez la liste.',
                  'Choisissez le dossier client.', '3 déplacés dans la Corbeille.', 'Page 1 / 3 · 57 courriel(s)', 'Statut : actif']
        r = self.executer([['message', c] for c in clairs[:4]] + [['texte', 'Statut : actif', False], ['texte', 'Heure : 10 h', True],
                                                                  ['texte', 'Objet : rapport_final', False], ['texte', 'Pièce (piece_jointe_1)', False]])
        self.assertEqual(r[:4], clairs[:4])
        self.assertEqual(r[4:], [None] * 4)                              # hors bloc d'erreur, sans libellé d'échec : jamais pris pour un code


if __name__ == '__main__':
    unittest.main()

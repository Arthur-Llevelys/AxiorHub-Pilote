"""5.6.122 (lot assistant, fenêtre et composeur) : carte de mission allégée dans le volet « Assistant AxiorHub ».

Dans le volet : état, titre court, réponse ou aperçu du brouillon, gestes principaux et une ligne « N point(s) à compléter » ; le reste dans
UN pli « Détails » (data-cle). La page Missions garde sa présentation complète. Côté serveur : ``titre_court`` (nom seul de l'expéditeur,
jamais son adresse) et ``result.apercu`` (début du brouillon déposé). Composeur : dossier en pastille, aide et état masqués à l'écran
(l'état s'affiche quand il porte un message à voir). Données fictives seulement."""
import json
import pathlib
import re
import shutil
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

from agent import missions567 as M

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
CLE = 'a' * 64


def lire(nom):
    return (STATIC / nom).read_text(encoding='utf-8')


class Desk:
    def __init__(self, corps_projet=''):
        self.c = {'state_dir': '.'}
        self.db = sqlite3.connect(':memory:')
        if corps_projet:
            self.db.execute('CREATE TABLE manual_drafts(mail_key TEXT PRIMARY KEY, data TEXT, created TEXT)')
            self.db.execute('INSERT INTO manual_drafts VALUES (?,?,?)', (CLE, json.dumps({'result': {'body': corps_projet}}), ''))


def mission(**x):
    row = {'kind': 'mail', 'state': 'verified', 'instruction': 'Réponds au courriel', 'context': {'mail_key': CLE}, 'result': {'message': 'ok'}}
    row.update(x)
    return row


class TitreCourt(unittest.TestCase):
    def test_nom_seul_jamais_l_adresse(self):
        self.assertEqual(M.nom_seul('Jean DURAND <jean.durand@example.test>'), 'Jean DURAND')
        self.assertEqual(M.nom_seul('"MARTIN, Paul" <p.martin@example.test>'), 'MARTIN, Paul')
        self.assertEqual(M.nom_seul('Jean DURAND jean.durand@example.test'), 'Jean DURAND')
        for adresse in ('jean.durand@example.test', '<jean.durand@example.test>', 'x@example.test <x@example.test>', ''):
            self.assertEqual(M.nom_seul(adresse), '', adresse)

    def test_titre_depuis_le_rapport_du_courriel(self):
        row = mission()
        rapport = {'from': 'Jean DURAND <jean.durand@example.test>', 'sender': 'jean.durand@example.test', 'subject': 'RE: Relevé DOS-001',
                   'draft_body': 'Bonjour,\n\nNous accusons réception de votre relevé.\n' + 'Suite du texte. ' * 40}
        with patch('agent.desk.report_for', return_value=rapport):
            M._courriel122(Desk(), row)
        self.assertEqual(row['titre_court'], 'Réponse à Jean DURAND : Relevé DOS-001')
        self.assertNotIn('@', row['titre_court'])
        self.assertTrue(row['result']['apercu'].startswith('Bonjour, Nous accusons réception'))
        self.assertLessEqual(len(row['result']['apercu']), M.APERCU_MAX)
        self.assertNotIn('\n', row['result']['apercu'])

    def test_adresse_seule_dans_le_rapport_jamais_reprise(self):
        row = mission()
        with patch('agent.desk.report_for', return_value={'sender': 'jean.durand@example.test', 'subject': 'Audience DOS-001'}):
            M._courriel122(Desk(), row)
        self.assertEqual(row['titre_court'], 'Réponse au courriel : Audience DOS-001')
        self.assertNotIn('apercu', row['result'])                                     # aucun corps connu : rien à montrer

    def test_repli_sur_la_consigne_brute(self):
        consigne = 'rédiger une réponse au mail 12/12/2026 10:05 | Jean DURAND <jean.durand@example.test> | Re: Relevé DOS-001 | suite'
        self.assertEqual(M._consigne122(consigne), ('Jean DURAND', 'Re: Relevé DOS-001 | suite'))
        self.assertEqual(M._consigne122('Rédige une réponse au courriel 12/12 | MARTIN martin@example.test | Audience'), ('MARTIN', 'Audience'))
        self.assertEqual(M._consigne122('Prépare un mémo | DURAND | objet'), ('', ''))
        row = mission(instruction=consigne, context={})
        M._courriel122(Desk(), row)                                                   # pas de clé de courriel : la consigne seule
        self.assertEqual(row['titre_court'], 'Réponse à Jean DURAND : Relevé DOS-001 | suite')
        self.assertNotIn('@', row['titre_court'])

    def test_titre_borne_et_absent_sans_rien(self):
        self.assertLessEqual(len(M.titre_court('DURAND', 'x' * 400)), M.TITRE_COURT_MAX)
        self.assertEqual(M.titre_court('', ''), '')
        row = mission(instruction='Réponds-lui poliment', context={})
        M._courriel122(Desk(), row)
        self.assertNotIn('titre_court', row)

    def test_apercu_du_projet_non_depose_et_pas_pour_une_reponse_en_texte(self):
        row = mission(state='prepared')
        with patch('agent.desk.report_for', side_effect=M.Stop('rapport_absent_ou_expire')):
            M._courriel122(Desk('Maître,\nVoici notre position.'), row)
        self.assertEqual(row['result']['apercu'], 'Maître, Voici notre position.')
        row = mission(result={'text': 'Réponse dans le fil'})
        with patch('agent.desk.report_for', return_value={'draft_body': 'Corps'}):
            M._courriel122(Desk(), row)
        self.assertNotIn('apercu', row['result'])
        row = mission(state='running')
        with patch('agent.desk.report_for', return_value={'draft_body': 'Corps'}):
            M._courriel122(Desk(), row)
        self.assertNotIn('apercu', row['result'])

    def test_branche_dans_get_et_title_inchange(self):
        src = (ROOT / 'agent' / 'missions567.py').read_text(encoding='utf-8')
        i = src.index("row['title'], row['subtitle'], row['automatic'] =")
        self.assertIn("_courriel122(desk, row)", src[i:i + 600])
        self.assertIn("if row.get('kind') == 'mail':", src[i:i + 600])


class CarteDuVolet(unittest.TestCase):
    def setUp(self):
        self.js = lire('v567.js')
        self.compacter = self.js[self.js.index('  function compacter(m, c) {'):self.js.index('  function completer122(c) {')]

    def test_un_seul_pli_details_avec_cle(self):
        self.assertIn("d = el('details', undefined, 'v122-details'); d.dataset.cle = 'details122';", self.compacter)
        self.assertIn("el('summary', 'Détails de la mission', 'v122-resume')", self.compacter)
        self.assertNotIn("'Accord et échanges'", self.js)
        self.assertEqual(self.js.count("'v122-details'"), 1)
        self.assertIn("if (!options.page || reponseIci || ['error', 'interrupted'].includes(m.state)) compacter(m, c);", self.js)
        self.assertNotIn('actionsSecondaires(m, c);   //', self.js)                 # la ligne de liens est dans le pli

    def test_secondaires_deplaces_dans_le_pli(self):
        for sel in ("tous('p.muted')", "'.mission5697-geste'", "'.v122-prepare'", "'.v122-depot'", "'.v122-emplacement'", "'.ws-ai-checks'",
                    "'.v122-controle'", "'.ws-ai-diff'", "'.n56118-echanges'", ".n56118-detail')", "'.mission115-dossier-carte'", "'.ia89-proposees'",
                    "'.mission115-sources'", "'.mission115-preparation'", '[data-mission-control="pause"]'):
            self.assertIn(sel, self.compacter, sel)
        # « Prendre en charge » ou une extension en attente : l'accord reste visible, seul son détail passe dans le pli
        self.assertIn("accord.querySelector('.n56118-extension, [data-accord56118=\"prendre\"]')", self.compacter)
        lignes = self.js[self.js.index('  function actionsSecondaires(m, c) {'):]
        lignes = lignes[:lignes.index('\n  }\n')]
        for texte in ("a.ax108-recu-lien", "'Annuler la mission'", "'v119-actions v122-actions'"):
            self.assertIn(texte, lignes)

    def test_classes_stables_des_elements_deplaces(self):
        for fragment in ("'ws-ai-result-meta v122-prepare'", "'ws-ai-result-meta v122-depot'", "'ws-ai-result-meta v122-emplacement'",
                         "'ws-ai-result-meta v122-controle'", "el('details', undefined, 'v122-completer'); d.dataset.cle = 'completer';"):
            self.assertIn(fragment, self.js, fragment)
        ia = lire('v5689-ia.js')
        for fragment in ("r.informations_manquantes || [], 'ia89-manquantes')", "r.points_a_decider || [], 'ia89-a-decider')", "'ia89-proposees')"):
            self.assertIn(fragment, ia, fragment)

    def test_informations_manquantes_fusionnees_une_ligne(self):
        f = self.js[self.js.index('  function completer122(c) {'):self.js.index('  const annulable = m =>')]
        self.assertIn("':scope > .ia89-manquantes'", f)
        self.assertIn("ul.childElementCount + ' point(s) à compléter'", f)
        self.assertIn('manque.remove();', f)

    def test_titre_court_et_apercu_dans_le_volet_seulement(self):
        bloc = self.js[self.js.index('  function demandeBloc(m, court) {'):self.js.index('  // 5.6.115 (E1) : sources en liste lisible')]
        self.assertIn("abrege = !!(court && m.titre_court && m.titre_court !== t)", bloc)
        self.assertIn('h.textContent = String(m.titre_court)', bloc)
        self.assertIn("if (abrege || t.length > 160", bloc)                            # la demande entière reste lisible
        self.assertIn("demandeBloc(m, !options.page)", self.js)
        self.assertIn("else if (r.apercu && !options.page) { const a = el('blockquote', r.apercu, 'v122-apercu');", self.js)

    def test_scripts_differes_rangés_aussi(self):
        for nom in ('axiorhubResultat56118', 'axiorhubProcedure56120', 'axiorhubModeles56120'):
            self.assertIn("window.%s?.carte(m, c); if (c.dataset.v122) compacter(m, c); }" % nom, self.js, nom)
        self.assertIn("if (!x.classList.contains('ax-technique')) (pied115 || d).before(x);", self.compacter)

    def test_page_missions_reponse_d_abord(self):
        # 5.6.134 : page Missions aussi pour une question répondue ou en échec ; reçu, choix de l'IA et « Dossier possible » dans le pli
        for x in (".ax108-recu", ".mission115-possible", ".m82-choix", ".q124-relance-bloc"):
            self.assertIn(x, self.compacter)
        self.assertNotIn('compacter(', self.js[self.js.index('  PM = (() => {'):])

    def test_sans_innerhtml_ni_style_en_ligne(self):
        for nom in ('v567.js', 'v5689-ia.js', 'v56118-mission.js', 'v5696-affichage.js'):
            src = lire(nom)
            self.assertNotIn('.innerHTML =', src.replace("zone.innerHTML = v.html || '';", ''), nom)   # seul repli serveur historique (U06)
            self.assertNotIn('setAttribute(\'style\'', src, nom)

    def test_syntaxe_valide(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node absent')
        for nom in ('v567.js', 'v5689-ia.js', 'v56118-mission.js', 'v5696-affichage.js'):
            r = subprocess.run([node, '--check', str(STATIC / nom)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, nom + r.stderr)


class Composeur(unittest.TestCase):
    def test_etat_masque_sauf_message_a_voir(self):
        js, aff = lire('v567.js'), lire('v5696-affichage.js')
        self.assertIn("status.dataset.v122Courant = courant ? '1' : ''; status.dataset.v122Ecrit = String(++ecrits122);", js)
        for courant in ("note('Envoi en cours…', true)", "note(m.panneau?.libelle || m.label, true)", "note('Nouvel essai…', true)"):
            self.assertIn(courant, js)
        self.assertIn("note('Refusée : ' + e.message);", js)                            # un refus reste visible
        self.assertIn("statut.toggleAttribute('data-v122-voir'", aff)
        self.assertIn("attributeFilter: ['data-v122-ecrit']", aff)
        self.assertIn("if (!ecrit) return;", aff)                                       # traduction sur place : rien ne change
        css = lire('v56119-volet.css')
        self.assertIn("#ws-ai-dock #ws-ai-status:not([data-v122-voir])", css)
        self.assertIn("#ws-ai-dock #ws-ai-status[data-v122-voir] { block-size: auto; clip-path: none;", css)

    def test_aide_en_info_bulle_et_dossier_en_pastille(self):
        aff, css = lire('v5696-affichage.js'), lire('v56119-volet.css')
        self.assertIn("if (aide && question && !question.title) question.title = aide.textContent.trim();", aff)
        self.assertIn("#ws-ai-dock .ws-ai-hint, #ws-ai-dock:not([data-a96-contexte]) .m82-active,", css)
        self.assertIn("#ws-ai-dock:not([data-a96-contexte]) .ws-ai-dossier :is(label, input[type=search]) { display: none; }", css)
        self.assertIn("#ws-ai-dock:not([data-a96-contexte]) .ws-ai-dossier > select { border: 1px solid", css)
        self.assertNotRegex(css, r'(?<![-\w(])color\s*:\s*#')                         # jetons seulement (repli dans var())
        from agent import ui_helpers
        html = ui_helpers.assistant_dock('/p', 'csrf', [], '/dossiers', True)
        self.assertIn('<p class="ws-ai-hint">Ctrl+Entrée envoie aussi.', html)          # HTML serveur inchangé
        self.assertIn('title="Envoyer l’instruction (Ctrl+Entrée)"', html)
        self.assertIn('<label for="ws-ai-matter-search">Dossier facultatif</label>', html)

    def test_feuille_dans_le_paquet(self):
        from agent.shell501 import BUNDLE
        self.assertIn('v56119-volet.css', BUNDLE)
        self.assertNotIn('.v119-pli', lire('v56119-volet.css'))                          # plus de plis commandés par lien

    def test_textes_lf_utf8(self):
        for chemin in [STATIC / n for n in ('v567.js', 'v5689-ia.js', 'v5696-affichage.js', 'v56119-volet.css')] + [ROOT / 'agent' / 'missions567.py']:
            self.assertNotIn(b'\r\n', chemin.read_bytes(), chemin.name)


if __name__ == '__main__':
    unittest.main()

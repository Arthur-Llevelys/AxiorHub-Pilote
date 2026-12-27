"""5.6.118 (lot L, U01 à U04) : ergonomie, réactivité et parcours de bout en bout.

- « Refuser » de 3 s (décision 4) aussi dans le volet des missions et dans la vue agrandie de l'assistant : le choix part AVEC la demande ;
- une seule paire Pause / Reprendre sur la carte de mission (accord du lot I et mission), état relu du serveur ;
- lecteur « À relire » en largeur réduite (corps jamais écrasé, barre de décision collée), volet de l'assistant (texte du fil lisible,
  saisie allégée à 390 px), feuille v56118-ergonomie.css (les feuilles « épurées » 5.6.113 restent figées) ;
- sauvegarde sûre branchée dans le lecteur même quand son script passe avant v56118-sauvegarde.js (« fermer et reprendre sans perte ») ;
- fiche dossier : les trois derniers résultats réels de l'IA ;
- protocole et script de mesure de la réactivité (aucun service réel) ; parcours P118u inscrit en dernier au banc.
Données fictives seulement (DURAND, MARTIN, DOS-001, example.test).
"""
import json
from pathlib import Path
import re
import subprocess
import shutil
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
AT = chr(64)


def lire(nom):
    return (STATIC / nom).read_text(encoding='utf-8')


class RefuserAvantEnvoi(unittest.TestCase):
    def test_volet_des_missions_attend_le_choix_avant_d_envoyer(self):
        js = lire('v567.js')
        envoi = js[js.index('async function envoyer(mode)'):js.index("api('mission/create', payload)")]
        self.assertIn('window.AX118.avantEnvoi({dossier: champs.matter, fil: champs.context.thread_id', envoi)   # AVANT l'envoi (5.6.119 : + modèle forcé, lot E3)
        self.assertIn("outils118: outils", envoi)
        self.assertIn("['accepte', 'refuse'].includes(outils)", envoi)              # rien d'autre n'est transmis
        # une reprise (reçu incertain) garde la tentative gelée : même clé, même choix, pas de second « Refuser »
        self.assertIn('if (tentativeIncertaine && empreinte(champs) === tentativeIncertaine.empreinte) payload = tentativeIncertaine.payload;', envoi)
        self.assertIn("if (mode === 'reprendre') { if (!tentativeIncertaine) return; payload = tentativeIncertaine.payload; }", envoi)

    def test_script_du_refuser_charge_avant_le_volet_et_une_seule_fois(self):
        from agent import ui_helpers
        html = ui_helpers.enhance('<html><head></head><body><main id="ws-main"></main></body></html>', '/p', 'jeton', False, [], '/aujourdhui')
        self.assertLess(html.index('/static/v56118-moteur.js'), html.index('/static/v567.js'))
        self.assertIn('if (window.AX118) return;', lire('v56118-moteur.js'))     # une page qui l'inclut deux fois ne le lance qu'une fois

    def test_vue_agrandie_refuser_avant_htmx_et_choix_dans_le_formulaire(self):
        js = lire('v56109-historique.js')
        bloc = js[js.index('5.6.118 (lot L, décision 4)'):js.index("envoyer('brouillon', { contexte: contexte, texte: '' }, true)")]
        self.assertIn('ev.stopImmediatePropagation();', bloc)                      # htmx (hx-post) n'envoie qu'au second passage
        self.assertIn('}, true);', bloc)                                           # phase de capture
        self.assertIn("i.name = 'outils118'", bloc)
        self.assertIn('f.requestSubmit()', bloc)
        web = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        self.assertIn("page_context={'outils118':form['outils118']} if form.get('outils118') in ('accepte','refuse') else None", web)

    def test_choix_transmis_au_travail_et_valeur_inconnue_ecartee(self):
        from agent import integration
        self.assertEqual(integration._page_context({'outils118': 'refuse'}).get('outils118'), 'refuse')
        self.assertNotIn('outils118', integration._page_context({'outils118': 'tout'}))

    def test_mission_du_volet_garde_le_choix_jusqu_au_travail(self):
        # le contexte de création admet seulement « accepte » / « refuse », et la question part avec ce choix dans page_context
        src = (ROOT / 'agent' / 'missions567.py').read_text(encoding='utf-8')
        self.assertIn("if raw.get('outils118') in ('accepte', 'refuse'):", src)
        self.assertIn("extra['outils118'] = raw['outils118']", src)
        self.assertRegex(src, r"page_context=\{k:ctx\.get\(k\) for k in \([^)]*'outils118'[^)]*\)\}")


class PaireUniquePauseReprendre(unittest.TestCase):
    def test_bloc_de_l_accord_ne_porte_plus_pause_ni_reprendre(self):
        js = lire('v56118-mission.js')
        self.assertIn("const PAIRE = ['pause', 'reprendre'];", js)
        self.assertIn('(acc.actions || []).filter(x => !PAIRE.includes(x))', js)
        self.assertIn("arreter: 'Arrêter l’accord'", js)
        self.assertIn('changer(action, id, version) { return envoyer(action, {id, version}); }', js)
        self.assertIn('window.axh567Relire?.(box?.dataset.accord56118Mission)', js)   # carte entière relue après Prendre en charge / Arrêter

    def test_pied_une_seule_paire_etat_relu_du_serveur(self):
        js = lire('v567.js')
        pied = js[js.index('function pied(m, r, options)'):js.index('function paire(m, p)')]
        self.assertNotIn("'Suspendre'", pied)
        self.assertEqual(pied.count('paire(m, p);'), 1)
        paire = js[js.index('function paire(m, p)'):js.index('async function basculer(c, b, action)')]
        self.assertEqual(paire.count("el('button', 'Reprendre')"), 1)
        self.assertEqual(paire.count("el('button', 'Pause', 'ghost')"), 1)
        self.assertIn('if (arretee || accordPause)', paire)                      # en pause si l'un des deux l'est : un seul bouton
        basculer = js[js.index('async function basculer(c, b, action)'):js.index('// 5.6.115 (C1) : demande partie sans dossier')]
        self.assertLess(basculer.index('AX56118mission.changer'), basculer.index("api('mission/control'"))   # l'accord d'abord
        self.assertIn("!(erreur && action === 'resume')", basculer)              # reprise de l'accord refusée : la mission ne repart pas
        self.assertIn("api('mission?id=' + encodeURIComponent(c.dataset.missionId))", basculer)   # état RELU après l'action
        self.assertIn('if (b.dataset.paire118) { await basculer(c, b, action); return; }', js)

    def test_carte_jamais_blanche_pendant_une_mise_a_jour(self):
        """5.6.134 (essais 12 et 13) : l'ancien contenu reste, inactif, jusqu'à la réponse du serveur ; un refus l'efface. P117ha compte les passages à vide."""
        js = lire('v567.js')
        corps = js[js.index('function remplacerCarte('):js.index('function carteProvisoire(')]
        self.assertLess(corps.index('garderContenu134(zone, neuve);'), corps.index('zone.replaceChildren(neuve)'))
        self.assertIn('attente.inert = true', js)
        for nom, classe in (('v56117-pieces.js', 'p117h-corps'), ('v56118-resultat.js', 'r118-corps'), ('v56118-factures.js', 'f118-corps')):
            t = lire(nom)
            self.assertIn("'%s'" % classe, js)
            self.assertIn(classe, t)
            self.assertIn("querySelectorAll('.v134-attente')", t, nom)

    @unittest.skipUnless(shutil.which('node'), 'node absent')
    def test_paire_selon_les_etats(self):
        js = lire('v567.js')
        source = js[js.index('function paire(m, p)'):js.index('async function basculer(c, b, action)')]
        programme = r"""
const el = (tag, text, cls) => ({tag, textContent: text, className: cls || '', dataset: {}, type: ''});
%s
const cas = [
  [{state: 'queued', accord56118: {accord: {id: 'a1', revision: 2, etat: 'active'}}}],
  [{state: 'paused', accord56118: {accord: {id: 'a1', revision: 3, etat: 'suspendue'}}}],
  [{state: 'answered', accord56118: {accord: {id: 'a1', revision: 3, etat: 'suspendue'}}}],
  [{state: 'running'}], [{state: 'paused'}], [{state: 'answered'}],
  [{state: 'answered', accord56118: {accord: {id: 'a1', revision: 4, etat: 'revoquee'}}}]];
console.log(JSON.stringify(cas.map(([m]) => { const p = {n: [], append(b) { this.n.push(b); }}; paire(m, p);
  return p.n.map(b => [b.textContent, b.dataset.missionControl, b.dataset.missionAussi, b.dataset.accordId || '']); })));
""" % source
        sortie = subprocess.run(['node', '-e', programme], capture_output=True, text=True, timeout=30, check=True).stdout
        self.assertEqual(json.loads(sortie), [
            [['Pause', 'pause', '1', 'a1']],          # mission en file et accord actif : une pause pour les deux
            [['Reprendre', 'resume', '1', 'a1']],     # les deux en pause : une reprise pour les deux
            [['Reprendre', 'resume', '', 'a1']],      # mission finie, accord en pause : l'accord seul
            [['Pause', 'pause', '1', '']], [['Reprendre', 'resume', '1', '']], [],
            []])                                       # accord arrêté, mission finie : aucune paire


    def test_textes_nouveaux_traduits(self):
        phrases = {'Arrêter l’accord', 'Pause', 'Reprendre', 'Mise en pause…', 'Reprise…', 'Reprendre la mission et son accord',
                   'Reprendre l’accord de la mission', 'Reprendre la mission', 'Mettre en pause la mission et son accord (aucun nouvel effet externe)',
                   'Mettre l’accord en pause (aucun nouvel effet externe)', 'Mettre la mission en pause'}
        for lang in ('en', 'de', 'es'):
            d = json.loads((ROOT / ('agent/locales/ecrans_%s.json' % lang)).read_text(encoding='utf-8'))
            self.assertEqual(sorted(p for p in phrases if p not in d), [], lang)


class Tailles(unittest.TestCase):
    def test_feuille_inscrite_avant_v56112_et_hors_des_feuilles_figees(self):
        from agent.shell501 import BUNDLE
        from agent.ui_tokens5689 import FEUILLES_EPUREES
        self.assertIn('v56118-ergonomie.css', BUNDLE)
        self.assertLess(BUNDLE.index('v56118-ergonomie.css'), BUNDLE.index('v56112.css'))
        self.assertNotIn('v56118-ergonomie.css', FEUILLES_EPUREES)
        self.assertIn('/* ==== v56118-ergonomie.css ==== */', lire('app520.css'))

    def test_lecteur_en_largeur_reduite_un_seul_defilement_barre_collee(self):
        css = lire('v56118-ergonomie.css')
        bloc = css[css.index('@media (max-width: 64rem)'):]
        for regle in ('.ax100-relecture[data-vue=detail] { block-size: auto;', '.ax100-relecture[data-vue=detail] .ax100-lecteur { display: block; }',
                      'overflow: visible; }', 'position: sticky; inset-block-end: 0;', ':has(.ax118-details[open]) { position: static; }',
                      '.ax118-completer:not([hidden]) { max-block-size: none; overflow: visible; }'):
            self.assertIn(regle, bloc)

    def test_volet_texte_du_fil_lisible_et_saisie_allegee(self):
        css = lire('v56118-ergonomie.css')
        self.assertIn('aside:where(.ws-ai-dock) p { color: inherit; }', css)   # même spécificité que « aside p », toute classe garde la main
        mobile = css[css.index('@media (max-width: 40rem)'):css.index('@media (max-width: 64rem)')]
        self.assertIn('#ws-ai-dock .h109-tete-barre { flex-wrap: wrap; overflow: visible; }', mobile)
        self.assertIn('#ws-ai-dock:not([data-a96-contexte]) .ws-ai-dossier:not(:focus-within) :is(label, input[type=search])', mobile)   # recherche à un clic
        self.assertNotIn('.ws-ai-dossier:not(:focus-within), ', mobile)          # la liste des dossiers reste visible
        self.assertNotRegex(css, r'(?<![-\w(])color\s*:\s*#')                  # couleurs : jetons seulement (repli dans var())

    def test_secondaires_de_la_carte_en_contour(self):
        css = lire('v56118-ergonomie.css')
        self.assertIn(':root body[data-carbon] .mission567-card button.ghost { background: transparent;', css)
        self.assertIn(':root[data-style=epure] body[data-carbon] .mission567-card button.ghost', css)


class SansPerte(unittest.TestCase):
    def test_sauvegarde_branchee_apres_le_module_meme_charge_plus_tard(self):
        js = lire('v56100-lecteur.js')
        relier = js[js.index('function relier(article, lecteur, ui101)'):js.index("var report = article.querySelector('[data-ax100-report]');")]
        self.assertIn("racine.document.addEventListener('DOMContentLoaded', brancher, { once: true });", relier)
        self.assertIn("if (racine.axSauvegarde118 || !racine.document || racine.document.readyState === 'complete') brancher();", relier)


class FicheDossier(unittest.TestCase):
    def test_trois_derniers_resultats_reels(self):
        from agent import dossiers56100, resultats56100
        lignes = [{'lien': '/livrables/doc%d?version=v%d' % (i, i), 'libelle': 'Note fictive DURAND %d' % i, 'date_locale': '0%d/12' % i} for i in range(1, 4)]
        with patch.object(resultats56100, 'du_dossier', return_value=lignes) as du:
            champs = dict(dossiers56100._champs_u111(None, SimpleNamespace(compte='cabinet', role='avocat'), '/p', 'DOS-001'))
        self.assertEqual(du.call_args[0][3], 3)
        valeur = champs['Derniers résultats de l’IA']
        self.assertEqual(valeur.count('<a href='), 3)
        self.assertIn('/p/livrables/doc3?version=v3', valeur)


class MesureEtParcours(unittest.TestCase):
    def test_protocole_ecrit(self):
        doc = (ROOT / 'docs' / 'MESURE-REACTIVITE-5.6.118.md').read_text(encoding='utf-8')
        for mot in ('Machine', 'Cabinet fictif', 'Cache', 'Réseau', 'IA active ou en pause', '300 ms', '500 ms', '200 ms', 'objectifs', 'mesure_reactivite56118.py'):
            self.assertIn(mot, doc)
        self.assertNotIn(AT, doc.replace('example.test', ''))

    def test_script_de_mesure_sans_service_reel(self):
        src = (ROOT / 'scripts' / 'mesure_reactivite56118.py').read_text(encoding='utf-8')
        self.assertIn("OBJECTIFS = {'ecran_local_aujourdhui': 500, 'ecran_local_a_relire': 500, 'premiere_selection': 200, 'retour_liste': 300, 'retour_navigateur': 300}", src)
        self.assertNotRegex(src, r'https?://(?!127\.0\.0\.1)[a-z]')               # aucune adresse réelle
        self.assertNotRegex(src, r'\b(8769|8797|8888)\b')
        self.assertIn('regles_resolution()', src)                                  # navigateur sans accès hors du banc

    def test_parcours_p118u_inscrit_en_dernier(self):
        nav = (ROOT / 'scripts' / 'parcours-navigateur.py').read_text(encoding='utf-8')
        imports = re.findall(r'^import (parcours_p\w+)', nav, re.M)
        self.assertEqual(imports[-1], 'parcours_p118u')
        src = (ROOT / 'scripts' / 'parcours_p118u.py').read_text(encoding='utf-8')
        for etape in ('_pagination_annulee', '_dix_courriels', '_pause_et_reprise', '_reseau_coupe', '_acces_revoque', '_vue_agrandie', '_tailles'):
            self.assertIn('    %s(banc, s, p, sortie, mesures' % etape, src)


if __name__ == '__main__':
    unittest.main()

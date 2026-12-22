"""5.6.122 (lot assistant, partie C « Ergonomie ») : six demandes de l'avocat (notes-56122/lot-assistant-plan.md, § Ergonomie).

1. Audiences › Modifier : « Autre avocat… » + nom libre (confrère, substitut, postulant), gardé avec l'audience et affiché partout.
2. Courriels › rédaction en direct : micro à côté de « Rédiger » (dictée locale commune) qui remplit la consigne.
3. Paramètres › Messagerie › Signature : zone pleine largeur (~8 lignes), bordure, texte d'invite « Collez ici votre signature ».
4. Envoi en un geste depuis À relire (réponse préparée : dépôt puis LA confirmation) et « Quand l'envoyer ? » dans la confirmation de Courriels ;
   radios alignés sur leur libellé.
5. Menu « Répondre » : libellés renommés (et traductions).
6. Produire › Rédiger : « Nouveau dossier », « Rédiger sans dossier », « + Nouvelle carte » dans chaque catégorie (modèle de mission du cabinet).

Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test) ; aucun appel réseau ; aucune IA réelle (mission d'assistance simulée).
"""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import MagicMock, patch

from agent import agenda5688, audiences5688 as au, membres5650
from agent.common import Stop
from agent.erreurs5634 import explain
import test_v5688_agenda as t88

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'


def lire(nom):
    return (STATIC / nom).read_text(encoding='utf-8')


# ================================================================================================ 1. avocat hors cabinet
class AvocatLibre(t88.Base):
    def test_autre_avocat_garde_avec_l_audience_et_affiche(self):
        ident = self.hearing(avocat=au.AUTRE, avocat_libre='  Me   ZORVAL (postulant) ')
        h = au.get(self.desk, ident)
        self.assertEqual((h['avocat'], h['avocat_libre'], h['avocat_nom'], h['sans_avocat']), ('', 'Me ZORVAL (postulant)', 'Me ZORVAL (postulant)', False))
        self.assertEqual(au.public(h)['avocat_libre'], 'Me ZORVAL (postulant)')
        html = agenda5688.detail_html(self.desk, {}, '/p', ident, 'avocat')
        self.assertIn('<dt>Avocat</dt><dd>Me ZORVAL (postulant)</dd>', html)                  # fiche : ligne Avocat, sans alerte
        self.assertIn('<option value="__autre__" selected>Autre avocat…</option>', html)       # formulaire Modifier : choix gardé
        self.assertIn('name="avocat_libre" maxlength="120" value="Me ZORVAL (postulant)"', html)
        self.assertIn('<option value="%s">Me DURAND</option>' % t88.LAWYER, html)                # comptes du cabinet toujours au choix
        self.assertIn('Sans avocat désigné', html)

    def test_nom_requis_puis_retour_a_un_compte(self):
        with self.assertRaisesRegex(Stop, 'avocat_libre_vide'):
            self.hearing(avocat=au.AUTRE, avocat_libre='  ')
        self.assertIn('confrère, substitut, postulant', explain('avocat_libre_vide'))
        ident = self.hearing(avocat=au.AUTRE, avocat_libre='Me ZORVAL')
        h = au.get(self.desk, ident)
        out = au.save(self.desk, {'id': ident, 'version': h['version'], 'avocat': t88.COLLEAGUE}, t88.LAWYER)
        self.assertNotIn('Sans avocat', out['message'])
        h = au.get(self.desk, ident)
        self.assertEqual((h['avocat'], h['avocat_libre'], h['avocat_nom']), (t88.COLLEAGUE, '', 'Me MARTIN'))
        au.save(self.desk, {'id': ident, 'version': h['version'], 'notes': 'Sans changer d’avocat.'}, t88.LAWYER)   # champ absent : inchangé
        self.assertEqual(au.get(self.desk, ident)['avocat'], t88.COLLEAGUE)

    def test_filtres_et_mentions(self):
        libre = self.hearing(avocat=au.AUTRE, avocat_libre='Me ZORVAL')
        sans = self.hearing(avocat='', start=t88.later(21))
        self.assertEqual([h['id'] for h in au.listing(self.desk, au.AUTRE)], [libre])
        self.assertEqual([h['id'] for h in au.listing(self.desk, au.SANS)], [sans])
        out = au.save(self.desk, {'id': libre, 'version': au.get(self.desk, libre)['version'], 'avocat': au.AUTRE, 'avocat_libre': 'Me ZORVAL'}, t88.LAWYER)
        self.assertEqual(out['message'], 'Audience enregistrée.')
        html = agenda5688.suivi_html(self.desk, {}, '/p', {}, 'avocat')
        self.assertIn('<option value="__autre__">Avocat hors cabinet</option>', html)
        self.assertIn('Me ZORVAL', html)
        self.assertIn('avocat_libre', {r[1] for r in self.desk.db.execute('PRAGMA table_info(audiences5688)')})

    def test_rappel_et_matin_disent_le_nom(self):
        src = (ROOT / 'agent' / 'rappels5688.py').read_text(encoding='utf-8')
        self.assertIn("item.get('avocat_libre') or au.SANS_AVOCAT", src)
        self.assertIn("e(h.get('avocat_libre') or '')", (ROOT / 'agent' / 'matin5688.py').read_text(encoding='utf-8'))

    def test_champ_du_nom_revele_par_le_choix_sans_script(self):
        css = lire('v5688-agenda.css')
        self.assertIn('.t88-avocat .t88-libre{display:none}', css)
        self.assertIn('.t88-avocat:has(select[name=avocat] option[value="__autre__"]:checked) .t88-libre{display:grid}', css)


# ================================================================================================ 2. micro de la consigne
class MicroConsigne(unittest.TestCase):
    def test_micro_a_cote_de_rediger_par_la_dictee_commune(self):
        js = lire('v56121-redaction.js')
        self.assertIn("window.axiorhubDictee108.monter(consigne, { type: 'texte', apres: b.rediger })", js)
        self.assertIn("micro.setAttribute('data-rd121', 'micro')", js)
        self.assertNotIn('getUserMedia', js)                              # aucune capture propre : la dictée locale commune
        self.assertNotIn('innerHTML', js)
        aide = (ROOT / 'agent' / 'ui_helpers.py').read_text(encoding='utf-8')
        self.assertIn('/static/v56108-dictee.js', aide)                     # chargée sur toutes les pages
        self.assertIn('.rd121-boutons .ax108-dictee', lire('v56121-redaction.css'))
        dictee = lire('v56108-dictee.js')
        self.assertIn('place.parentNode.insertBefore(bouton, place.nextSibling)', dictee)   # le bouton se place juste après « Rédiger »


# ================================================================================================ 3. zone de la signature
class Signature(unittest.TestCase):
    def test_zone_pleine_largeur_avec_texte_d_invite(self):
        src = (ROOT / 'agent' / 'web5632.py').read_text(encoding='utf-8')
        self.assertIn('data-placeholder="Collez ici votre signature"', src)
        from agent.ecrans5632 import ATTR
        self.assertTrue(ATTR.search('<div data-placeholder="Collez ici votre signature">'))   # attribut traduit comme un placeholder
        css = lire('v5632.css')
        self.assertIn('#signature-webmail>.m5632-sigbar,#signature-webmail>.m5632-sig,#signature-webmail>.f5632-hint{flex:1 1 100%;min-width:0}', css)
        self.assertIn('min-height:calc(8 * 1.5em + 20px)', css)
        self.assertIn('.m5632-sig:empty::before{content:attr(data-placeholder)', css)
        self.assertRegex(css, r'\.m5632-sig\{[^}]*border:1px solid')
        # ordre : barre, zone, puis « Ajoutée à » et les cases
        self.assertLess(src.index('m5632-sigbar'), src.index('class="m5632-sig"'))
        self.assertLess(src.index("<legend>Signature</legend>%s<p class=\"f5632-hint\">Ajoutée à :</p>%s"), src.index('Enregistrer la signature et la police'))


# ================================================================================================ 4. envoi en un geste
class EnvoiUnGeste(unittest.TestCase):
    def test_a_relire_reponse_preparee_deposee_puis_une_seule_confirmation(self):
        js = lire('v56111-envoi-relecture.js')
        self.assertNotIn('Pour envoyer : « Mettre dans mes brouillons »', js)
        self.assertIn("(type !== 'imap' && type !== 'proposition')", js)
        depot = js.index("+ '/deposer'")
        apercu = js.index("appel('/api440/send/prepare', { uid: recu.uid, uidvalidity: '' })")
        confirmation = js.index('confirmerQuand(t, heure')
        self.assertLess(depot, apercu)
        self.assertLess(apercu, confirmation)                                # dépôt, aperçu, puis seulement la confirmation
        self.assertIn("recu.etat !== 'depose' || !recu.uid", js)            # rien sans dépôt relu chez le fournisseur
        self.assertIn('if (!jeton) return;', js)
        self.assertNotIn("'/api440/send/confirm'", js)
        self.assertIn('article.axSauver()', js)                              # la saisie est enregistrée avant l'aperçu
        self.assertEqual(set(re.findall(r"'/api440/([a-z0-9/]+)", js)), {'send/status', 'send/prepare', 'm56100/relecture/'})
        lecteur = lire('v56100-lecteur.js')
        self.assertIn('article.axApresDepot = function (id, recu) { return lecteur.apresDepot(id, recu); };', lecteur)
        self.assertIn("return apresRecu(id, recu, typeDe(projet), 'deposer');", lecteur)

    def test_courriels_quand_dans_la_confirmation(self):
        js = lire('v5628.js')
        self.assertIn("el('legend', { text: 'Quand l’envoyer ?' })", js)
        self.assertIn("option('date', 'Date choisie…')", js)
        self.assertIn('maintenant.checked = true;', js)
        self.assertIn("if (bq && row[0] === 'Départ') return;", js)
        self.assertIn('reporterQuand(heure);', js)
        self.assertLess(js.index('reporterQuand(heure);'), js.index('confirmer(r).then(fini).catch'))
        self.assertIn("if (r.confirm_each === false) { sendDirect(r); return; }", js)   # réglage « sans seconde confirmation » inchangé
        self.assertIn("api(duCompte('m5628/envoyer'), p)", js)                # « Envoyer » enregistre lui-même dans Brouillons (5.6.129 : du compte de la rédaction)

    def test_radios_alignes_et_date_seulement_si_choisie(self):
        css = lire('v56100-lecteur.css')
        self.assertIn('.u115-quand input[type=radio] { flex: 0 0 auto; inline-size: auto;', css)
        self.assertIn('white-space: nowrap', css)
        self.assertIn('.u115-quand [hidden] { display: none !important; }', css)
        # la règle « pleine largeur » des champs du panneau précède la correction (même spécificité ou moindre : la correction l'emporte)
        self.assertLess(css.index('.ax101-panneau textarea, .ax101-panneau input {'), css.index('.u115-quand input[type=radio] {'))
        js = lire('v56111-envoi-relecture.js')
        self.assertIn("date.hidden = c !== 'date';", js)
        self.assertIn('maintenant.checked = true;', js)

    def test_apercu_sans_uidvalidity_relit_le_brouillon(self):
        from agent import send490
        faux = MagicMock()
        faux.fetch.return_value = MagicMock(uidvalidity='7', flags=('\\Draft',))
        desk = MagicMock()
        desk.c = {'mail': {'drafts': 'Drafts'}}
        with patch.object(send490, 'Mailbox', return_value=faux), patch('agent.lecture56116.exiger_complet'):
            self.assertEqual(send490._load(desk, '42', '').uidvalidity, '7')
            with self.assertRaisesRegex(Stop, 'uidvalidity_modifiee'):
                send490._load(desk, '42', '8')
        faux.fetch.assert_called_with('Drafts', '42')


# ================================================================================================ 5. libellés du menu « Répondre »
class Libelles(unittest.TestCase):
    NOUVEAU_IA = 'Générer une réponse avec l’IA dans les projets à relire'
    NOUVEAU_DIRECT = 'Rédiger en direct la réponse avec l’IA'

    def test_menu_renomme_partout(self):
        v5628, courriels = lire('v5628.js'), lire('v56116-courriels.js')
        titre = self.NOUVEAU_IA + ' (brouillon préparé par l’agent, même pour un courriel ignoré)'
        self.assertIn("mk('✨ %s', '%s'" % (self.NOUVEAU_IA, titre), v5628)
        self.assertIn("ia: '%s'" % titre, courriels)                         # le bouton reste reconnu et rangé dans « Répondre ▾ »
        self.assertNotIn('Répondre avec l’IA', v5628)
        self.assertIn("mk('✍ %s', '%s (consigne" % (self.NOUVEAU_DIRECT, self.NOUVEAU_DIRECT), lire('v56121-redaction.js'))
        self.assertNotIn("'✍ Rédiger la réponse'", lire('v56121-redaction.js'))
        v5625 = lire('v5625.js')
        self.assertIn("el('h3', { text: '%s' })" % self.NOUVEAU_IA, v5625)  # en-tête de la section qui répétait le libellé
        self.assertIn("text: '✨ %s'" % self.NOUVEAU_IA, v5625)
        self.assertIn("text: '%s' })" % self.NOUVEAU_IA, lire('v56116-repondre.js'))
        from agent import redaction56121
        self.assertIn(self.NOUVEAU_DIRECT, redaction56121.MESSAGES['session_introuvable'])



# ================================================================================================ 6. Produire › Rédiger
import test_v56120_modeles_mission as tmm  # noqa: E402
from agent import methodes56120 as P, modeles_mission56120 as MM, produire56120 as PR  # noqa: E402

ASSISTANT = ('assistant@example.test', 'assistant')


class Rediger(tmm.Base):
    def setUp(self):
        super().setUp()
        P.ensure_schema(self.desk)
        self.addCleanup(self._nettoyer)

    def _nettoyer(self):
        for ident in list(P._DECLARES):
            MM.MODELES.pop(ident, None)
            P._DECLARES.pop(ident, None)

    def page(self, who=tmm.AVOCAT, **args):
        return PR.page_cartes_html(self.desk, '/p', who[0], who[1], args)

    def carte(self, **plus):
        data = {'titre': 'Note de synthèse DURAND', 'description': 'Synthèse du dossier pour le client.', 'categorie': 'contentieux',
                'instructions': 'Rédiger une note de synthèse claire, en trois parties, pour le client DURAND.', 'questions': 'Point principal\nDate de l’audience (date)'}
        data.update(plus)
        return P.creer_carte(self.desk, *tmm.AVOCAT, data)

    def test_boutons_a_cote_du_dossier_et_cartes_qui_exigent_un_dossier(self):
        html = self.page()
        self.assertIn('href="/p/dossiers/nouveau?retour=production" data-p122-nouveau-dossier>Nouveau dossier</a>', html)
        self.assertIn('data-p122-sans-dossier aria-pressed="false">Rédiger sans dossier</button>', html)
        self.assertRegex(html, r'data-carte="cgv_pro" data-parcours="questionnaire" data-dossier-requis="1"')
        self.assertRegex(html, r'data-carte="assignation" data-parcours="mission" data-dossier-requis="1"')
        self.assertRegex(html, r'data-carte="bordereau" data-parcours="page" data-mots')          # une page choisit elle-même le dossier
        self.assertIn('Cette carte se rédige dans un dossier : choisissez-le ou créez-le en haut de la page.', html)
        self.assertRegex(html, r'data-carte="mm-[a-z_]+" data-parcours="modele_mission" data-dossier-requis="1"')
        js = lire('v56120-produire.js')
        self.assertIn('if (!d) { dossierRequis(b); return; }', js)
        self.assertNotIn("etatPage.setAttribute('data-erreur', '1'); choixDossier.focus(); return; }", js)
        self.assertIn('p120.axDossierRequis(b)', lire('v56120-modeles-mission.js'))

    def test_nouveau_dossier_revient_sur_produire(self):
        from agent import dossiers_ui5697
        src = (ROOT / 'agent' / 'dossiers_ui5697.py').read_text(encoding='utf-8')
        self.assertIn("e(prefix + '/production?dossier=', quote=True)) if args.get('retour') == 'production'", src)
        self.assertTrue(hasattr(dossiers_ui5697, 'page_nouveau'))
        js = lire('v5697-dossiers.js')
        self.assertIn("if (apres === 'ouvrir' && retour && r.id) { window.location.href = retour + encodeURIComponent(r.id); return; }", js)
        html = self.page(dossier=tmm.MID)
        self.assertIn('<option value="%s" selected>' % tmm.MID, html)                               # le dossier créé est repris

    def test_nouvelle_carte_dans_chaque_categorie_pour_l_avocat(self):
        html = self.page()
        for fid, _l in PR.FAMILLES:
            section = html.split('data-famille="%s"' % fid, 1)[1].split('</section>', 1)[0]
            self.assertIn('+ Nouvelle carte', section, fid)
            self.assertIn('<option value="%s" selected>' % fid, section)
        missions = html.split('data-famille="missions"', 1)[1].split('</section>', 1)[0]
        self.assertIn('+ Nouvelle carte', missions)
        self.assertNotIn('+ Nouvelle carte', self.page(ASSISTANT))
        self.assertNotIn('style=', html)

    def test_creation_reservee_et_textes_controles(self):
        with self.assertRaisesRegex(Stop, 'carte_creation_reservee'):
            P.creer_carte(self.desk, *ASSISTANT, {'titre': 'Essai', 'instructions': 'x' * 20, 'categorie': 'contrats'})
        for plus, code in (({'titre': 'ab'}, 'carte_titre_requis'), ({'instructions': 'court'}, 'carte_instructions_requises'),
                           ({'categorie': 'missions'}, 'carte_categorie_inconnue'), ({'questions': '\n'.join('Q%d' % i for i in range(13))}, 'carte_questions_invalides'),
                           ({'instructions': 'Voir https://exemple.example.test/modele avant de rédiger.'}, 'adresse_web_interdite'),
                           ({'description': 'd' * 301}, 'carte_description_trop_longue')):
            with self.subTest(code=code), self.assertRaisesRegex(Stop, code):
                self.carte(**plus)
        self.assertFalse(self.desk.db.execute('SELECT COUNT(*) FROM methodes56120_modeles').fetchone()[0])   # rien d'écrit

    def test_carte_creee_rangee_dans_sa_categorie(self):
        out = self.carte()
        self.assertTrue(out['id'].startswith('carte_note_de_synthese'))
        row = self.desk.db.execute('SELECT statut, origine, relu_par FROM methodes56120_modeles WHERE id=?', (out['id'],)).fetchone()
        self.assertEqual(tuple(row), ('experimental', 'carte', tmm.AVOCAT[0]))
        m = MM.modele(out['id'])
        self.assertEqual((m['famille'], m['statut']), ('contentieux', 'experimental'))
        self.assertEqual([(c['id'], c['type']) for c in m['questionnaire']['champs']], [('q1', 'texte'), ('q2', 'date')])
        self.assertEqual([x['action'] for x in m['etapes']], ['consigne.note', 'consigne.redaction'])
        self.assertTrue(m['etapes'][1]['ia'])
        html = self.page()
        contentieux = html.split('data-famille="contentieux"', 1)[1].split('</section>', 1)[0]
        self.assertIn('data-mm120-lancer="%s"' % out['id'], contentieux)
        self.assertIn('Carte du cabinet', contentieux)
        self.assertLess(contentieux.index(out['id']), contentieux.index('+ Nouvelle carte'))       # « + Nouvelle carte » en dernier
        missions = html.split('data-famille="missions"', 1)[1].split('</section>', 1)[0]
        self.assertNotIn(out['id'], missions)                                                   # pas en double dans Missions guidées
        deux = self.carte()                                                                     # même titre : nouvel identifiant
        self.assertNotEqual(deux['id'], out['id'])
        sans = self.carte(titre='Courrier ZORVAL', categorie='cabinet', questions='')
        self.assertEqual([c['id'] for c in MM.modele(sans['id'])['questionnaire']['champs']], ['precisions'])

    def test_commencer_puis_note_et_redaction_demandee(self):
        ident = self.carte()['id']
        cree = MagicMock(return_value={'id': 'mission-fictive-0001', 'state': 'decision'})
        with patch('agent.missions567.create', cree), patch('agent.missions567.owner_for', return_value='cabinet'), \
                patch.object(MM, '_ia_en_pause', return_value=False):
            c = self.lancer(ident, origine='produire')
            self.assertEqual(c['modele120']['etat'], 'a_completer')
            self.assertFalse(cree.called)                                   # rien n'est rédigé avant les réponses de l'avocat
            c = self.repondre(c, {'q1': 'Rupture du contrat avec MARTIN', 'q2': '2027-02-10'})
        etapes = {x['id']: x['etat'] for x in c['modele120']['etapes']}
        self.assertEqual(etapes, {'note': 'fait', 'redaction': 'fait'})
        self.assertEqual(c['modele120']['etat'], 'a_valider')
        instruction = cree.call_args[0][1]['instruction']
        self.assertIn('trois parties', instruction)
        self.assertIn('Rupture du contrat avec MARTIN', instruction)
        self.assertEqual(cree.call_args[0][1]['matter'], tmm.MID)
        self.assertIn('note_travail', [t['id'] for t in c['modele120']['travaux']])
        note = self.mission(c)['livrables']['note_travail']
        texte = self.nc.files[note['chemin']].decode('utf-8')
        self.assertIn('## Instructions du cabinet', texte)
        self.assertIn('Rupture du contrat avec MARTIN', texte)

    def test_route_et_sans_dossier_refuse(self):
        self.assertTrue(P.allowed('avocat', 'POST', P.PREFIXE + 'carte'))
        self.assertFalse(P.allowed('assistant', 'POST', P.PREFIXE + 'carte'))
        ident = self.carte()['id']
        with self.assertRaisesRegex(Stop, 'dossier_requis'):
            MM.lancer(self.desk, *tmm.AVOCAT, {'modele': ident, 'request_key': self.cle(), 'origine': 'produire'})
        js = lire('v56120-produire.js')
        self.assertIn("appel('m56120/methodes/carte'", js)
        self.assertNotIn('innerHTML', js)


if __name__ == '__main__':
    unittest.main()

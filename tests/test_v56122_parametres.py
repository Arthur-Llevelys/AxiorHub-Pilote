"""5.6.122 (lots PT1 à PT4) : Paramètres — droit applicable et packs (désactiver un pack), ce que le droit active ou désactive (compétences,
sources, connaissances : aperçu, geste, choix du cabinet conservé, « à régler », journal, retour), présentation par défaut d'Aujourd'hui,
inventaire de tous les réglages, recherche réglage par réglage, « Essentiel / Tout ».

Application réelle (WSGI), aucun réseau, données fictives (DURAND, DOS-001, example.test).
"""
import hashlib
import json
import re
import unittest

import inventaire_reglages56122 as INV
import test_v440_web as tw
from agent import droit56122 as DR, juridiction56120 as J, reglages56122 as R, sources5632 as S
from agent.common import Stop
from agent.desk import Desk

ADMIN = ('cabinet', 'administrateur')


class Base(unittest.TestCase):
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def competence(self, sid, zones, actif=True, choix=False):
        import agent.competences5632 as C
        C.ensure_builtin(self.desk)
        manifest = {'name': sid, 'jurisdictions': zones, 'situations': ['expertise']}
        texte = 'Méthode fictive %s.' % sid
        self.desk.db.execute('INSERT INTO skills5632 VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (sid, '1.0.0', 'import', 'cabinet', 'cabinet', 'Compétence ' + sid, '',
                                                                                      json.dumps(manifest), texte, hashlib.sha256(texte.encode()).hexdigest(), '', '2026-12-01'))
        self.desk.db.execute('INSERT INTO skill_state5632 VALUES(?,?,?,?,?,?,?)', (sid, '1.0.0', 1 if actif else 0, 'cabinet', 'cabinet', 1 if choix else 0, '2026-12-01'))
        self.desk.db.commit()

    def source(self, pid, actif=True, origine='', test_ok=False):
        ident = S.item_id(pid)
        item = {'id': ident, 'kind': 'connector', 'provider': pid, 'enabled': actif, 'status': 'enabled' if actif else 'disabled', 'activation_origine': origine,
                'external_data_allowed': True, 'last_test': {'status': 'ok', 'secret_version': 0} if test_ok else {}, 'secret_version': 0}
        self.desk.setting('lawve:item:' + ident, item)
        self.desk.c.setdefault('lawve_extensions', {})[ident] = item

    def droit_cabinet(self, code):
        self.desk.setting(J.SETTING, {'droit': code, 'version': 1, 'cle': 'essai-%s-0001' % code.lower(), 'modifie_par': 'cabinet'})


class Outils(Base):
    def test_apercu_geste_choix_du_cabinet_a_regler_journal_et_retour(self):
        self.droit_cabinet('CA-QC')
        self.competence('fiscal-es', ['ES'])                         # compétence espagnole active, sans choix exprès : à désactiver
        self.competence('quebec-civil', ['CA-QC'], actif=False)       # compétence de ce droit, éteinte : à activer
        self.competence('fiscal-es-garde', ['ES'], choix=True)         # choix exprès du cabinet : conservé
        self.competence('methode-fr', ['FR'])                          # française : méthode générale, jamais changée
        self.source('pappers_mcp', test_ok=True)                       # registre français actif sous Québec : à désactiver (B04)
        self.source('openlegi', origine='utilisateur')                 # activée à la main : conservée
        a = DR.apercu(self.desk)
        par = {(c['type'], c['id']): c for c in a['changements']}
        self.assertEqual(par[('competence', 'fiscal-es')]['etat'], 'a_appliquer')
        self.assertFalse(par[('competence', 'fiscal-es')]['apres'])
        self.assertEqual(par[('competence', 'quebec-civil')]['etat'], 'a_appliquer')
        self.assertEqual(par[('competence', 'fiscal-es-garde')]['etat'], 'choix_du_cabinet')
        self.assertNotIn(('competence', 'methode-fr'), par)
        self.assertEqual(par[('source', 'pappers_mcp')]['etat'], 'a_appliquer')
        self.assertEqual(par[('source', 'openlegi')]['etat'], 'choix_du_cabinet')
        self.assertEqual(par[('source', 'ca_quebec')]['etat'], 'a_regler')     # source du Québec non connectée : jamais activée ni appelée
        self.assertEqual(a['a_appliquer'], 3)
        with self.assertRaises(Stop):
            DR.appliquer(self.desk, ADMIN, 'empreinte-perimee')
        out = DR.appliquer(self.desk, ADMIN, a['empreinte'])
        etat = lambda sid: self.desk.db.execute('SELECT enabled, user_choice FROM skill_state5632 WHERE id=?', (sid,)).fetchone()   # noqa: E731
        self.assertEqual(tuple(etat('fiscal-es')), (0, 0))                       # changé sans devenir un « choix » de personne
        self.assertEqual(tuple(etat('quebec-civil')), (1, 0))
        self.assertEqual(tuple(etat('fiscal-es-garde')), (1, 1))
        self.assertFalse(S._item(self.desk, 'pappers_mcp')['enabled'])
        self.assertEqual(S._item(self.desk, 'pappers_mcp')['activation_origine'], 'pack56122')
        self.assertTrue(S._item(self.desk, 'openlegi')['enabled'])
        self.assertEqual(DR.apercu(self.desk)['a_appliquer'], 0)
        # une personne rallume ensuite « quebec-civil » à la main… puis le retour ne touche pas à ce choix
        self.desk.db.execute('UPDATE skill_state5632 SET enabled=0, user_choice=1 WHERE id=?', ('quebec-civil',))
        self.desk.db.commit()
        r = DR.revenir(self.desk, ADMIN, out['id'])
        self.assertIn('2 réglage(s) remis comme avant', r['message'])
        self.assertIn('Compétence quebec-civil', r['message'])
        self.assertEqual(tuple(etat('fiscal-es')), (1, 0))
        self.assertEqual(tuple(etat('quebec-civil')), (0, 1))
        self.assertTrue(S._item(self.desk, 'pappers_mcp')['enabled'])
        with self.assertRaises(Stop):
            DR.revenir(self.desk, ADMIN, out['id'])
        self.assertEqual(DR.journal(self.desk)[0]['etat'], 'annule')

    def test_droit_francais_ne_touche_ni_le_general_ni_le_francais(self):
        self.competence('methode-fr', ['FR'])
        self.source('justicelibre')
        a = DR.apercu(self.desk)
        self.assertEqual([c for c in a['changements'] if c['etat'] == 'a_appliquer' or c['type'] == 'competence'], [])
        self.assertEqual(a['a_appliquer'], 0)
        self.assertTrue(all(c['etat'] == 'a_regler' and c['apres'] for c in a['changements']))   # sources françaises à connecter : signalées, jamais activées

    def test_connaissances_du_pack(self):
        k = DR.connaissances('FR')
        self.assertTrue(any('legifrance' in s['url'] for s in k['sources']))
        self.assertIn('expertise', k['trames'])


class Packs(Base):
    def test_desactiver_reactiver_sans_supprimer(self):
        self.assertTrue(J.disponible(self.desk, 'DE'))
        with self.assertRaises(Stop):
            DR.pack_actif(self.desk, ADMIN, 'FR', False)
        self.droit_cabinet('ES')
        with self.assertRaises(Stop):
            DR.pack_actif(self.desk, ADMIN, 'ES', False)              # droit du cabinet : jamais désactivé
        DR.pack_actif(self.desk, ADMIN, 'DE', False)
        self.assertFalse(J.disponible(self.desk, 'DE'))
        self.assertNotIn('value="DE"', J._options('FR', desk=self.desk))
        html = DR.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('Réactiver', html)
        self.assertIn('/p/packs-de-droit', html)
        DR.pack_actif(self.desk, ADMIN, 'DE', True)
        self.assertTrue(J.disponible(self.desk, 'DE'))
        with self.assertRaises(Stop):
            DR.pack_actif(self.desk, ADMIN, 'XX', False)

    def test_routes_et_rubrique(self):
        self.assertTrue(DR.allowed('administrateur', 'POST', 'm56122/droit/appliquer'))
        self.assertFalse(DR.allowed('avocat', 'POST', 'm56122/droit/appliquer'))
        self.assertTrue(DR.allowed('avocat', 'GET', 'm56122/droit/apercu'))
        r = self.call('/api440/m56122/droit/apercu')
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(json.loads(r['body'])['code'], 'FR')
        r = self.call('/api440/m56122/droit/pack-actif', 'POST', {'code': 'FR', 'actif': ''})
        self.assertTrue(r['status'].startswith('400'), r['body'])
        page = self.call('/parametres', query='rubrique=droit')['body'].decode()
        for ident in ('droit-cabinet', 'packs-droit', 'outils-du-droit', 'cadrage-ia'):
            self.assertIn('id="%s"' % ident, page)
        self.assertIn('Droit et recherche', page)


class Aujourdhui(Base):
    def test_presentation_par_defaut_dans_parametres(self):
        page = self.call('/parametres', query='rubrique=interface')['body'].decode()
        self.assertIn('data-api="m5689/accueil/presentation"', page)
        self.assertIn('<option value="essentiel" selected>', page)
        r = self.call('/api440/m5689/accueil/presentation', 'POST', {'presentation': 'complet'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        page = self.call('/parametres', query='rubrique=interface')['body'].decode()
        self.assertIn('<option value="complet" selected>', page)


class Reglages(Base):
    def test_aucun_reglage_affiche_absent_de_l_inventaire(self):
        attendu = {(x['rubrique'], x['nom'], x['section']) for x in R.inventaire()['reglages']}
        rendu = INV.releve_tout(self)
        absents = sorted({(x['rubrique'], x['nom'], x['section']) for x in rendu} - attendu)
        self.assertEqual(absents, [], 'réglage nouveau : lancez scripts/reglages-inventaire.py et relisez son libellé et son aide')
        self.assertGreater(len(rendu), 700)
        self.assertFalse([x for x in rendu if x['libelle'] == x['nom']], 'réglage sans libellé lisible')

    def test_recherche_reglage_par_reglage_et_droits(self):
        r = json.loads(self.call('/api440/m56122/reglages/chercher', query='q=ollama')['body'])
        self.assertTrue(r['resultats'])
        self.assertTrue(all('/parametres?rubrique=' in x['lien'] and '&champ=' in x['lien'] for x in r['resultats']))
        r2 = json.loads(self.call('/api440/m56122/reglages/chercher', query='q=imap')['body'])
        self.assertTrue(any(x['rubrique'] == 'connexions' for x in r2['resultats']), r2)
        r = self.call('/api440/m56122/reglages/chercher', query='q=a')
        self.assertTrue(r['status'].startswith('400'))
        self.assertFalse(R.allowed('client', 'GET', 'm56122/reglages/chercher'))

    def test_essentiel_et_tout(self):
        page = self.call('/parametres', query='rubrique=connexions')['body'].decode()
        self.assertIn('data-p122-niveau="essentiel"', page)
        self.assertIn('/static/v56122-reglages.js', page)
        sections = re.findall(r'<details[^>]*class="([^"]*p5621-section[^"]*)"', page)
        self.assertTrue(any('p122-avance' in c for c in sections) or len(sections) == 1)
        self.assertTrue(R.essentiel('nextcloud_url') and R.essentiel('imap_password') and not R.essentiel('l3_supprimer'))


if __name__ == '__main__':
    unittest.main()


class Aides(Base):
    """Lot PT3 : une phrase d'aide sous chaque réglage, sans donnée réelle, cherchable."""

    def test_chaque_reglage_affiche_a_son_aide(self):
        rendu = INV.releve_tout(self)
        sans = sorted('%s|%s|%s' % (x['rubrique'], x['nom'], x['section']) for x in rendu if not x['aide'])
        self.assertEqual(sans, [], 'réglage sans aide : ajoutez sa phrase dans agent/data/aides_reglages56122.json')

    def test_aides_propres_et_rattachees(self):
        inv = {(x['rubrique'], x['nom']) for x in R.inventaire()['reglages']}
        inv3 = {(x['rubrique'], x['nom'], re.sub(r'\d+', '#', x['section'])) for x in R.inventaire()['reglages']}
        table = R.aides()
        self.assertGreater(len(table), 600)
        for cle, texte in table.items():
            morceaux = tuple(cle.split('|'))
            self.assertIn(morceaux, inv3 if len(morceaux) == 3 else inv, 'aide orpheline : ' + cle)
            self.assertTrue(0 < len(texte) <= 180, cle)
            self.assertNotRegex(texte, r'[\w.+-]+@(?!example\.test)[\w-]+\.\w|\b0[1-9](?:[ .]?\d\d){4}\b|\d+\.\d+\.\d+\.\d+', cle)

    def test_aide_sous_le_reglage_et_dans_la_recherche(self):
        cle, texte = next((k, v) for k, v in sorted(R.aides().items()) if k.startswith('agenda|'))
        page = self.call('/parametres', query='rubrique=agenda')['body'].decode()
        self.assertIn('<small class="hint p122-aide">', page)
        from html import escape
        self.assertIn(escape(texte), page)
        html = '<details class="p5621-section"><summary>Essai</summary><label>Début <input name="essai_x"></label><p>suite</p></details>'
        R._AIDES['table'] = {'agenda|essai_x': 'Phrase d’essai'}
        try:
            out = R.ajouter_aides(html, 'agenda')
            self.assertIn('</label><small class="hint p122-aide">Phrase d’essai</small>', out)
            self.assertEqual(R.ajouter_aides(out, 'agenda'), out, 'une aide déjà présente n’est pas doublée')
        finally:
            R._AIDES.clear()

    def test_section_d_un_pli_referme_ne_deborde_pas(self):
        html = ('<details open><summary>Ajouter une prestation</summary><label>A<input name="a"></label>'
                '<details><summary>Autres conditions</summary><label>B<input name="b"></label></details>'
                '<label>C<input name="c"></label></details><h2>Plus bas</h2><label>D<input name="d"></label>')
        sections = {x['nom']: x['section'] for x in R.releve(html)}
        self.assertEqual(sections, {'a': 'Ajouter une prestation', 'b': 'Autres conditions', 'c': 'Ajouter une prestation', 'd': 'Plus bas'})

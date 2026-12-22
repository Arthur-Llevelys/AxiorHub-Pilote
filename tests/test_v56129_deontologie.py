"""5.6.129 (lots DE et PR4) : section « Déontologie », contrat de sous-traitance (RGPD et § 43e BRAO), avis anonymes.

Données fictives (SAS EXEMPLE AVOCATS, HEBERGEUR EXEMPLE, example.test) ; aucun réseau.
"""
import io
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from agent import avis56129 as A, deontologie56129 as D
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
# décision du cabinet (5.6.113) : aucune mention fondée sur la transparence du règlement européen sur l'IA
INTERDITS = ('généré par ia', 'généré par l’ia', 'vous interagissez', 'règlement européen sur l’ia', 'règlement sur l’ia', 'ai act',
             'rédigé avec l’aide', 'contenu généré')
REGLAGES = {'cabinet': 'SAS EXEMPLE AVOCATS', 'barreau': 'Lyon', 'date': '22/12/2026',
            'services': [{'nom': 'Anthropic', 'usage': 'modèle d’IA externe', 'donnees': 'extraits pseudonymisés', 'lieu': 'États-Unis'}],
            'transferts': 'Services activés dont le siège est hors de l’Union européenne : Anthropic.',
            'durees': '| Catégorie | Durée |\n|---|---|\n| Dossiers | 5 ans |', 'mesures': '- Sauvegarde chiffrée.',
            'prestataire': {'nom': 'HEBERGEUR EXEMPLE', 'adresse': '1 rue Exemple, 69000 Lyon', 'prestation': 'hébergement du serveur',
                            'contact': 'dpo@example.test'}}


def faux_bureau():
    journal = []
    d = SimpleNamespace(c={}, db=sqlite3.connect(':memory:'), journal=journal)
    d.audit = lambda action, detail: journal.append((action, detail))
    return d


class Section(unittest.TestCase):
    def test_rendu_pour_chaque_role_et_rien_pour_un_inconnu(self):
        d = faux_bureau()
        for role in D.ROLES:
            html = D.section_html(d, '/app', role)
            self.assertIn('id="deontologie56129"', html)
            self.assertIn('<h2>Déontologie</h2>', html)
        self.assertEqual(D.section_html(d, '/app', 'invite'), '')
        self.assertIn('dpa?variante=de&amp;format=docx', D.section_html(d, '/app', 'administrateur'))
        self.assertNotIn('dpa?variante', D.section_html(d, '/app', 'avocat'))     # téléchargement : administrateur seulement

    def test_chaque_juridiction_et_chaque_theme(self):
        html = D.section_html(faux_bureau(), '/app', 'avocat')
        for code, nom in (('FR', 'France'), ('DE', 'Allemagne'), ('ES', 'Espagne'), ('CA', 'Canada (Québec et autres provinces)'),
                          ('GB', 'Angleterre et pays de Galles')):
            self.assertIn('data-juridiction="%s"' % code, html)
            self.assertIn(nom, html)
            refs = D.references(code)
            self.assertEqual({r['theme'] for r in refs}, {t for t, _ in D.THEMES}, code)   # les quatre thèmes, chacun référencé
            self.assertTrue(any(r['verifie'] for r in refs), code)
            for theme, _ in D.THEMES:
                self.assertTrue(D.mesures(code, theme), (code, theme))
        for attendu in ('art. 66-5', 'art. 226-13', 'RIN', '§ 43e', '§ 203', '§ 50', 'art. 542.3', '135/2021', 'c. C-12', 'B-1, r. 3.1',
                        'P-39.1, art. 18.3', 'para. 6.3', 'UK GDPR, art. 28'):
            self.assertIn(attendu, html)
        self.assertIn('Québec', html)
        self.assertIn('Ontario', html)

    def test_a_verifier_la_ou_il_faut(self):
        html = D.section_html(faux_bureau(), '/app', 'avocat')
        for r in D.references():
            if r['verifie']:
                self.assertTrue(r['source'], r['texte'])
                self.assertNotIn(D.A_VERIFIER, D.libelle(r))
            else:
                self.assertTrue(D.libelle(r).endswith(' [à vérifier]'), r['texte'])
            self.assertIn(D.libelle(r).replace('’', '’'), html.replace('&#x27;', "'"))
        non_verifiees = {r['texte'] for r in D.references() if not r['verifie']}
        self.assertIn('Autres provinces — Code type de déontologie professionnelle de la Fédération des ordres professionnels de juristes du '
                      'Canada, règle 3.3-1', non_verifiees)
        self.assertIn('BORA, § 2', non_verifiees)
        verifiees = {r['texte'] for r in D.references() if r['verifie']}
        self.assertIn('BRAO, § 43e', verifiees)
        self.assertIn('Loi n° 71-1130 du 31 décembre 1971, art. 66-5', verifiees)
        self.assertIn('référence(s) à vérifier', html)
        # une référence sans source n'est jamais présentée comme vérifiée
        self.assertFalse(D._r('Texte', 'objet', source='', verifie=True)['verifie'])

    def test_echappement(self):
        d = faux_bureau()
        with patch.object(D, '_services_actifs', return_value=['<script>alert(1)</script>']):
            html = D.section_html(d, '/a"b', 'administrateur')
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        self.assertNotIn('href="/a"b', html)
        self.assertIn('/a&quot;b/api440/', html)

    def test_etat_illisible_dit_non_disponible(self):
        with patch.object(D, '_services_actifs', side_effect=RuntimeError('panne')):
            html = D.section_html(faux_bureau(), '/app', 'avocat')
        self.assertIn('état non disponible', html)

    def test_aucune_mention_interdite(self):
        textes = [D.section_html(faux_bureau(), '/app', 'administrateur').lower(), D.dpa_markdown(REGLAGES, 'ue').lower(),
                  D.dpa_markdown(REGLAGES, 'de').lower()]
        for t in textes:
            self.assertFalse([m for m in INTERDITS if m in t])


class Contrat(unittest.TestCase):
    def test_dpa_rempli_avec_des_reglages_fictifs(self):
        md = D.dpa_markdown(REGLAGES, 'ue')
        self.assertNotIn('{{', md)
        self.assertIn('Aide à adapter et à valider par le cabinet, responsable du traitement', md)
        for attendu in ('SAS EXEMPLE AVOCATS', 'barreau de Lyon', 'HEBERGEUR EXEMPLE', 'hébergement du serveur', 'dpo@example.test',
                        '| Anthropic | modèle d’IA externe | extraits pseudonymisés | États-Unis |', 'hors de l’Union européenne : Anthropic',
                        'article 28', 'article 66-5', 'article 226-13', 'restitue ou supprime', 'audits', 'Fait le 22/12/2026'):
            self.assertIn(attendu, md)
        self.assertIn('Lieu du traitement et de l\'hébergement : [à compléter]', md)          # réglage absent : à compléter

    def test_variante_allemande(self):
        md = D.dpa_markdown(REGLAGES, 'de')
        self.assertNotIn('{{', md)
        for attendu in ('§ 43e', 'Textform', '§ 203 Abs. 4 StGB', 'Art. 28', '§ 50 Abs. 1 BRAO', 'SAS EXEMPLE AVOCATS', 'HEBERGEUR EXEMPLE',
                        '| Anthropic |', 'Ort der Leistungserbringung und der Speicherung : [zu ergänzen]'):
            self.assertIn(attendu, md)
        self.assertIn('kein externer Dienst', D.dpa_markdown(dict(REGLAGES, services=[]), 'de'))
        self.assertIn('Aucun service externe', D.dpa_markdown({}, 'ue'))

    def test_reglages_vides_et_variante_inconnue(self):
        md = D.dpa_markdown({}, 'ue')
        self.assertNotIn('{{', md)
        self.assertIn('[à compléter]', md)
        with self.assertRaises(Stop):
            D.dpa_markdown(REGLAGES, 'xx')

    def test_word(self):
        corps = D.dpa_docx(REGLAGES, 'ue')
        with zipfile.ZipFile(io.BytesIO(corps)) as z:
            xml = z.read('word/document.xml').decode('utf-8')
        self.assertIn('SAS EXEMPLE AVOCATS', xml)
        self.assertNotIn('{{', xml)

    def test_reglages_du_bureau_jamais_bloquants_et_telechargement_journalise_sans_contenu(self):
        d = faux_bureau()
        r = D.reglages_cabinet(d, {'nom': 'HEBERGEUR EXEMPLE'})
        self.assertEqual(r['services'], [])
        out = D.telecharger_dpa(d, 'ue', 'md', {'nom': 'HEBERGEUR EXEMPLE'})
        self.assertEqual(out['status'], '200 OK')
        self.assertIn(b'HEBERGEUR EXEMPLE', out['body'])
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        self.assertEqual(d.journal, [('deontologie56129_dpa', {'variante': 'ue', 'format': 'md'})])
        with self.assertRaises(Stop):
            D.telecharger_dpa(d, 'ue', 'pdf')

    def test_route_reservee_a_l_administrateur(self):
        self.assertTrue(D.allowed('administrateur', 'GET', D.PREFIXE + 'dpa?variante=ue'))
        for role in ('avocat', 'collaborateur', 'assistant'):
            self.assertFalse(D.allowed(role, 'GET', D.PREFIXE + 'dpa'))
        self.assertFalse(D.allowed('administrateur', 'POST', D.PREFIXE + 'dpa'))
        d = faux_bureau()
        refus = D.api({'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_X_AXIORHUB_USER': 'me.exemple'}, d, {}, '/app', D.PREFIXE + 'dpa',
                      {'variante': 'ue'}, 'GET')
        self.assertEqual(refus['status'], '403 Forbidden')
        ok = D.api({'HTTP_X_AXIORHUB_ROLE': 'administrateur'}, d, {}, '/app', D.PREFIXE + 'dpa', {'variante': 'de', 'format': 'md'}, 'GET')
        self.assertEqual(ok['status'], '200 OK')
        self.assertIn('auftragsverarbeitung', dict(ok['headers'])['Content-Disposition'])

    def test_modeles_du_depot_sans_donnee(self):
        for fichier, _, _ in D.DPA.values():
            texte = (ROOT / 'agent' / 'modeles56129' / fichier).read_text(encoding='utf-8')
            self.assertIn('{{cabinet}}', texte)
            self.assertNotIn('@', texte)


class Avis(unittest.TestCase):
    def test_nettoyage_masque_et_ne_garde_que_les_champs_admis(self):
        p = A.nettoyer({'note': '4', 'texte': 'Écrivez à me.exemple@example.test ou au 06 12 34 56 78, voir https://exemple.test/x',
                        'utilisateur': 'me.exemple', 'ip': '192.0.2.1', 'signature': 'Me Exemple', 'profil': 'inconnu'})
        self.assertEqual(set(p), {'note', 'texte', 'profil', 'accord_publication', 'signature'})
        self.assertNotIn('example.test', p['texte'])
        self.assertNotIn('06 12', p['texte'])
        self.assertIn('[adresse masquée]', p['texte'])
        self.assertIn('[numéro masqué]', p['texte'])
        self.assertIn('[lien masqué]', p['texte'])
        self.assertEqual(p['signature'], '')            # signature écartée sans double accord
        self.assertEqual(p['profil'], '')
        self.assertEqual(p['accord_publication'], 0)
        signe = A.nettoyer({'texte': 'Bien.', 'accord_publication': 'on', 'accord_signature': 'on', 'signature': 'Me Exemple'})
        self.assertEqual(signe['signature'], 'Me Exemple')
        sans_publication = A.nettoyer({'texte': 'Bien.', 'accord_signature': 'on', 'signature': 'Me Exemple'})
        self.assertEqual(sans_publication['signature'], '')
        for mauvais in ({'note': '9'}, {'note': 'x', 'texte': 'a'}):
            with self.assertRaises(Stop):
                A.nettoyer(mauvais)
        with self.assertRaises(Stop):
            A.nettoyer({'texte': '   '})

    def test_sans_accord_jamais_publiable(self):
        self.assertFalse(A.publiable({'accord_publication': 0, 'texte': 'Très utile.'}))
        self.assertFalse(A.publiable({'accord_publication': 1, 'texte': '  '}))
        self.assertFalse(A.publiable({'accord_publication': 1, 'texte': 'Utile.', 'accord_retire': 1}))
        self.assertTrue(A.publiable({'accord_publication': 1, 'texte': 'Utile.'}))
        d = faux_bureau()
        A.deposer(d, {'texte': 'Avis sans accord.', 'note': 5})
        avis_id = A.liste(d)[0]['id']
        with self.assertRaises(Stop) as ctx:
            A.publier(d, avis_id)
        self.assertEqual(str(ctx.exception).split(':')[0], 'accord_absent')
        d.db.execute('UPDATE avis56129 SET publie=1')          # même forcé en base, il n'entre pas dans la page publiée
        self.assertNotIn('Avis sans accord.', A.markdown_publies(A.liste(d)))
        self.assertIn('Aucun avis publié', A.markdown_publies(A.liste(d)))

    def test_depot_anonyme_au_mois_et_publication_avec_accord(self):
        from datetime import datetime
        d = faux_bureau()
        A.schema(d)
        colonnes = [r[1] for r in d.db.execute('PRAGMA table_info(avis56129)')]
        for interdit in ('owner', 'utilisateur', 'auteur', 'ip', 'poste', 'created'):
            self.assertNotIn(interdit, colonnes)
        recu = A.deposer(d, {'texte': 'Gain de temps réel.', 'note': '5', 'profil': 'petit', 'accord_publication': 'on'},
                         maintenant=datetime(2026, 12, 22, 15, 47))
        self.assertTrue(recu['code_retrait'])
        self.assertEqual(A.EXPORT[0][2], 'avis56129')            # table déclarée pour l'export intégral
        a = A.liste(d)[0]
        self.assertEqual(a['mois'], '2026-12')
        self.assertTrue(a['publiable'])
        self.assertEqual(d.journal, [])                        # aucun audit au dépôt (il porterait l'auteur)
        A.publier(d, a['id'])
        page = A.markdown_publies(A.liste(d))
        self.assertIn('Gain de temps réel.', page)
        self.assertIn('— anonyme', page)
        self.assertIn('cabinet de 2 à 10 personnes', page)
        self.assertNotIn(recu['code_retrait'], page)
        # retrait de l'accord par le code : plus publié, plus publiable
        with self.assertRaises(Stop):
            A.retirer_accord(d, 'MAUVAIS')
        A.retirer_accord(d, recu['code_retrait'].lower())
        a = A.liste(d)[0]
        self.assertFalse(a['publiable'])
        self.assertEqual(a['publie'], 0)
        with self.assertRaises(Stop):
            A.publier(d, a['id'])
        self.assertNotIn('Gain de temps réel.', A.markdown_publies(A.liste(d)))
        with self.assertRaises(Stop):
            A.publier(d, 999)

    def test_ecran_et_droits(self):
        d = faux_bureau()
        A.deposer(d, {'texte': '<script>alert(1)</script>', 'accord_publication': 'on'})
        html = A.section_html(d, '/app', 'administrateur')
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('Publier', html)
        self.assertNotIn('checked', A.formulaire_html('/app'))      # cases d'accord décochées par défaut
        self.assertNotIn('Avis reçus', A.section_html(d, '/app', 'avocat'))
        self.assertEqual(A.section_html(d, '/app', 'invite'), '')
        for role in A.ROLES:
            self.assertTrue(A.allowed(role, 'POST', A.PREFIXE + 'deposer'))
            self.assertTrue(A.allowed(role, 'POST', A.PREFIXE + 'retirer'))
        for role in ('avocat', 'collaborateur', 'assistant'):
            self.assertFalse(A.allowed(role, 'POST', A.PREFIXE + 'publier'))
            self.assertFalse(A.allowed(role, 'GET', A.PREFIXE + 'liste'))
        self.assertTrue(A.allowed('administrateur', 'GET', A.PREFIXE + 'publies.md'))
        self.assertFalse(A.allowed('administrateur', 'DELETE', A.PREFIXE + 'publier'))


if __name__ == '__main__':
    unittest.main()

"""5.6.121 (lot PE, cahier § 15) : présentable à des avocats étrangers.

Pour chaque droit « cadrage seulement » (DE, ES, UK-EAW, US) : aucune des chaînes françaises interdites sur les écrans clés (premier
lancement, Aujourd'hui, Paramètres › Droit applicable, onglet Juridiction du dossier, travaux du dossier, messagerie @avocat.fr) et le
bandeau « assistance générale, aucun module vérifié pour ce droit » présent ; dossier fictif neutre dans la langue du droit, devise du profil ;
dates d'un cabinet américain au format du profil. Le droit français (témoin) est inchangé.

Données fictives seulement (DURAND, MARTIN, DOS-001, example.test). Aucun service réel : résolution de nom et connexions refusées hors de
l'hôte local, modèle interdit ou faux Ollama absent (port fermé).
"""
import socket
import unittest
import uuid
from unittest.mock import patch

import test_v5697_dossiers as T
import test_v56121_premier as tpl
from test_v5696_accueil import Base as BaseAccueil
from agent import juridiction56120 as J
from agent import premier56121 as P
from agent import premiere_impression56121 as PE

CADRAGE = ('DE', 'ES', 'UK-EAW', 'US')
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo
_CONNECT = socket.socket.connect
# Institutions, procédures et formats propres au droit français (ou québécois) qu'un avocat d'un autre droit ne doit pas voir
INTERDITS = ('RPVA', 'e-Barreau', 'Portalis', 'CARPA', 'URSSAF', 'tribunal judiciaire', 'TJ Valbrune', 'RG 24/', 'SIREN', 'Légifrance',
             'Infogreffe', 'BODACC', 'bâtonnier', 'Bâtonnier', '@avocat.fr', 'Maître,', 'Me [Votre nom]', 'Pièce n°', '€ TTC', 'Revenu Québec',
             'NEQ', 'Registraire des entreprises', 'Charte de la langue française', 'TPS', 'TVQ', 'CPAM', 'prud’hommes')


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise AssertionError('résolution de nom non simulée : %r' % (hote,))
    return _GETADDRINFO(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in LOCAUX:
        return _CONNECT(self, adresse, *a, **k)
    raise AssertionError('aucune connexion réseau réelle dans ces essais')


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale),
                 patch.object(P, 'PAUSE_ETAPE', 0)]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


def regler_droit(desk, code):
    J.ensure_schema(desk)
    etat = J._etat(desk)
    if J.droit_cabinet(desk) != code:
        J.enregistrer_droit_cabinet(desk, 'cabinet', 'administrateur', {'droit': code, 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})
    return J.droit_cabinet(desk)


class Verif:
    def sans_interdits(self, html, code, ou):
        for mot in INTERDITS:
            self.assertNotIn(mot, html, '%s : « %s » affiché pour le droit %s' % (ou, mot, code))
        if code in ('UK-EAW', 'US'):
            self.assertNotIn('€', html, '%s : euro affiché pour le droit %s' % (ou, code))

    def bandeau(self, html, code, lieu):
        self.assertIn('data-pe121-bandeau="%s"' % code, html)
        self.assertIn('data-pe121-lieu="%s"' % lieu, html)
        self.assertIn(J.note_droit(code), html)                                       # 5.6.132 : « à vérifier » pour un droit ouvert
        self.assertEqual(J.NOTE_CADRAGE in html.split('data-pe121-bandeau', 1)[1].split('</aside>')[0], not J.droit_ouvert(code))


# ================================================================================================ bandeau
class Bandeau(unittest.TestCase):
    def test_present_pour_les_droits_cadrage_seulement_absent_sinon(self):
        class Bureau:
            pass
        for code in CADRAGE:
            html = PE.bandeau_html(Bureau(), 'essai', code=code, prefix='/p')
            self.assertIn('data-pe121-bandeau="%s"' % code, html)
            self.assertIn(J.libelle_affiche(code), html)
            self.assertIn('/p/parametres?rubrique=cabinet#juridiction56120', html)
        self.assertEqual(PE.bandeau_html(Bureau(), 'essai', code='GB-EAW'), PE.bandeau_html(Bureau(), 'essai', code='UK-EAW'))
        for code in ('FR', 'CA-QC'):
            self.assertEqual(PE.bandeau_html(Bureau(), 'essai', code=code), '')

    def test_bureau_en_panne_aucun_bandeau(self):
        self.assertEqual(PE.bandeau_html(object(), 'essai'), '')


# ================================================================================================ premier lancement
class PremierLancement(tpl.Base, Verif):
    ollama_actif = False

    def test_ecran_et_dossier_fictif_neutres_pour_chaque_droit(self):
        for code in CADRAGE:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                html = P.page_html(self.desk, '/p', 'admin@example.test', 'administrateur')
                self.bandeau(html, code, 'premier')
                self.assertIn('data-droit="%s"' % code, html)
                self.assertIn('value="%s" checked' % code, html)                      # « Vous exercez … » : le droit du cabinet d'abord
                self.assertLess(html.index('value="%s"' % code), html.index('value="FR"'))
                self.assertIn(PE.NEUTRE[code]['titre'].replace('&', '&amp;'), html)
                self.assertIn(PE.apport_droit(code), html)                                # « Et pour votre cabinet ? » : la limite, pas « France ou Québec »
                self.sans_interdits(html, code, 'premier écran')

    def test_travail_fictif_simule_dans_la_langue_du_droit(self):
        attendus = {'DE': ('Anlage 1', '48.600 €', '[ZU ERGÄNZEN', 'Rechtsanwalt'), 'ES': ('documento n.º 1', '48.600 €', '[POR COMPLETAR', 'abogado'),
                    'UK-EAW': ('document 1', '£48,600', '[TO COMPLETE', 'Solicitor'), 'US': ('Exhibit 1', '$48,600', '[TO COMPLETE', 'Attorney at Law')}
        for code, (piece, montant, marque, titre) in attendus.items():
            with self.subTest(droit=code):
                statut, d = self.appel('travail', {'droit': code})
                self.assertEqual(statut, '200 OK', d)
                t = self.attendre(d['id'])
                self.assertEqual((t['etat'], t['mode'], t['droit']), ('termine', 'simule', code))
                for attendu in (piece, montant, marque, titre):
                    self.assertIn(attendu, t['texte'])
                self.assertEqual(t['a_completer'], 2)
                self.assertNotIn('pièce n°', t['texte'].lower())
                self.sans_interdits(t['texte'], code, 'brouillon fictif')
                controle = next(x for x in t['etapes'] if x['cle'] == 'controle')['detail']
                self.assertTrue(controle.startswith('pièces citées : 1, 2, 4'), controle)
                self.assertTrue(t['pieces'][0].startswith(PE.NEUTRE[code]['reference'] % 1), t['pieces'][0])
                statut, raw = self.appel('document', args={'id': d['id']})
                xml = tpl.texte_docx(raw)
                self.assertIn(PE.NEUTRE[code]['note_simule'], xml)
                self.assertIn(montant, xml)
                self.assertEqual(self.ollama.requetes_chat(), [])
        statut, d = self.appel('travail', {'droit': 'XX'})
        self.assertEqual(d['error'], 'droit_invalide')

    def test_consigne_du_modele_dans_la_langue_sans_droit_francais(self):
        d = P.donnees_fictives('DE')
        messages = P.messages_modele(d, '')
        systeme, demande = messages[0]['content'], messages[1]['content']
        self.assertIn('allemand', systeme)
        self.assertNotIn('français juridique', systeme)
        self.assertIn('[ZU ERGÄNZEN', systeme)
        self.assertNotIn('RG ', demande)
        self.assertTrue(all(len(x[0]) == 10 and x[0][4] == '-' for x in d['dossier']['chronologie']))   # dates AAAA-MM-JJ du profil

    def test_droit_francais_temoin_inchange(self):
        regler_droit(self.desk, 'FR')
        html = P.page_html(self.desk, '/p', 'admin@example.test', 'administrateur')
        self.assertNotIn('data-pe121-bandeau', html)
        self.assertIn('data-droit="FR"', html)
        self.assertIn('value="FR" checked', html)
        self.assertNotIn('value="DE"', html)
        self.assertNotIn(PE.APPORT_DROIT, html)
        self.assertNotIn(PE.APPORT_OUVERT, html)
        statut, d = self.appel('travail', {})
        t = self.attendre(d['id'])
        self.assertEqual(t['texte'], P.EXEMPLE)
        self.assertIn('pièces citées : n° 1, 2, 4', next(x for x in t['etapes'] if x['cle'] == 'controle')['detail'])


# ================================================================================================ Aujourd'hui
class Aujourdhui(BaseAccueil, Verif):
    def test_bandeau_en_tete_pour_un_droit_cadrage_seulement(self):
        for code in CADRAGE:
            with self.subTest(droit=code):
                regler_droit(self.d, code)
                html = self.page()
                self.bandeau(html, code, 'aujourdhui')
                self.assertLess(html.index('data-pe121-bandeau'), html.index('id="u121"'))
                self.sans_interdits(html, code, 'Aujourd’hui')

    def test_droit_francais_sans_bandeau(self):
        self.assertNotIn('data-pe121-bandeau', self.page())


# ================================================================================================ Paramètres et fiche du dossier
class DroitApplicable(T.Base, Verif):
    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        J._PRETS.clear()

    def test_parametres_droit_applicable(self):
        for code in CADRAGE:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                html = J.section_html(self.desk, '/p', 'administrateur')
                self.bandeau(html, code, 'parametres')
                self.assertIn('data-pe121-masque="profil"', html)
                self.assertNotIn('id="profil56120"', html)
                self.assertNotIn('id="langue56120"', html)
                self.sans_interdits(html.split('<form', 1)[0] + html.split('</form>')[-1], code, 'Paramètres › Droit applicable')

    def test_parametres_droit_francais_inchange(self):
        regler_droit(self.desk, 'FR')
        html = J.section_html(self.desk, '/p', 'administrateur')
        self.assertNotIn('data-pe121', html)
        self.assertIn('id="profil56120"', html)

    def test_onglet_juridiction_du_dossier(self):
        from agent import fiche_ui5698
        mid = self.creer()['id']
        for code in CADRAGE:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                carte = J.montage_fiche(self.desk, T.ADMIN, '/p', {'id': mid})
                self.bandeau(carte, code, 'dossier')
                self.assertIn('data-pe121-masque="dossier"', carte)
                lib = J.libelle_affiche(code)
                self.assertIn('Ce dossier relève du %s.' % (lib[:1].lower() + lib[1:]), carte)
                onglet = fiche_ui5698.juridiction_html(self.desk, T.ADMIN, '/p', {'id': mid})
                self.assertNotIn('id="profil56120-dossier"', onglet)
                self.sans_interdits(onglet.replace(carte, ''), code, 'onglet Juridiction')
                self.assertNotIn('e-Barreau', onglet)

    def test_onglet_juridiction_francais_inchange(self):
        from agent import fiche_ui5698
        mid = self.creer()['id']
        regler_droit(self.desk, 'FR')
        carte = J.montage_fiche(self.desk, T.ADMIN, '/p', {'id': mid})
        # 5.6.122 : mêmes phrases, chacune dans son élément (traduites séparément à la sortie)
        self.assertIn('<span>Ce dossier relève du droit français.</span> <span>Il suit le droit du cabinet.</span>', carte)
        self.assertNotIn('data-pe121', carte)
        onglet = fiche_ui5698.juridiction_html(self.desk, T.ADMIN, '/p', {'id': mid})
        self.assertNotIn('data-pe121', onglet)

    def test_outils_francais_du_dossier_masques(self):
        from agent import avocatfr56106, connexions5652, formalites56109
        mid = self.creer()['id']
        regler_droit(self.desk, 'FR')
        self.assertIn('@avocat.fr', avocatfr56106.section_html(self.desk, '/p', 'cabinet', 'administrateur', {}))
        self.assertIn('SIREN', connexions5652.matter_panel_html(self.desk, '/p', mid, 'cabinet'))
        for code in CADRAGE:
            with self.subTest(droit=code):
                regler_droit(self.desk, code)
                self.assertEqual(avocatfr56106.section_html(self.desk, '/p', 'cabinet', 'administrateur', {}), '')
                self.assertEqual(avocatfr56106.carte_guide(self.desk, {}, '/p', admin=True, owner='cabinet'), '')
                self.assertNotIn('SIREN', connexions5652.matter_panel_html(self.desk, '/p', mid, 'cabinet'))
                self.assertEqual(formalites56109.section_finances_html(self.desk, '/p', T.ADMIN, mid), '')


# ================================================================================================ dates d'un cabinet américain
class DatesDuProfil(T.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(J.effacer)
        J._PRETS.clear()

    def rendu(self, code, lang='en'):
        from agent import ecrans5632
        regler_droit(self.desk, code)
        J.effacer()
        J.poser(self.desk)
        return ecrans5632.translate_html('<p>03/04/2026</p><p>Réf. 24/01234</p>', lang)

    def test_etats_unis_aaaa_mm_jj(self):
        html = self.rendu('US')
        self.assertIn('2026-04-03', html)
        self.assertNotIn('03/04/2026', html)
        self.assertIn('24/01234', html)                 # une référence n'est pas une date

    def test_angleterre_et_droit_francais_inchanges(self):
        self.assertIn('03/04/2026', self.rendu('UK-EAW'))
        self.assertIn('03/04/2026', self.rendu('FR'))
        self.assertIn('03.04.2026', self.rendu('US', 'de'))   # interface allemande : usage de la langue

    def test_sans_droit_pose_rien_ne_change(self):
        from agent import ecrans5632, shell501
        regler_droit(self.desk, 'US')
        J.effacer()
        avant = getattr(shell501._ctx, 'cfg', None)
        self.addCleanup(setattr, shell501._ctx, 'cfg', avant)
        shell501._ctx.cfg = None
        self.assertEqual(J.droit_courant(), '')
        self.assertIn('03/04/2026', ecrans5632.translate_html('<p>03/04/2026</p>', 'en'))

    def test_page_sans_droit_pose_lit_la_configuration(self):
        """Pages qui ne posent pas le droit (``poser``) : droit du cabinet lu en lecture seule dans la base de la configuration en cours."""
        from agent import ecrans5632, shell501
        regler_droit(self.desk, 'US')
        J.effacer()
        J._DROIT_CONFIG.clear()
        avant = getattr(shell501._ctx, 'cfg', None)
        self.addCleanup(setattr, shell501._ctx, 'cfg', avant)
        shell501.set_context(self.desk.c)
        self.assertEqual(J.droit_de_config(self.desk.c), 'US')
        self.assertIn('2026-04-03', ecrans5632.translate_html('<p>mis à jour le 03/04/2026</p>', 'en'))
        self.assertEqual(J.droit_de_config({'state_dir': ''}), '')


if __name__ == '__main__':
    unittest.main()

"""5.6.130 (lot NS) : Haiku et Hector AI par le navigateur supervisé. Page simulée côté Python, données fictives, aucun réseau."""
import json
import re
import unittest
from unittest.mock import patch

from agent import integrations56129 as IG, navigateur5673 as nv, seances56130 as S
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures

MOI, ROLE = 'avocat@cabinet.test', 'avocat'
VUE = 'Accueil\n%s\nService fictif'


class FauxPilote:
    """``controles`` : (rôle, nom) présents dans la page ; la réponse apparaît après « Envoyer »."""

    def __init__(self, controles=(('textbox', 'Votre question'), ('button', 'Envoyer')), adresse='https://app.haiku.fr/c', connexion=0, reponse='Cinq ans.'):
        self.controles, self.url, self.connexion, self.reponse = list(controles), adresse, connexion, reponse
        self.saisi, self.clics, self.corps = [], 0, ''

    def ouvrir(self, url):
        self.ouverte = url

    def adresse(self):
        return self.url

    def verification(self):
        return False

    def connexion_refusee(self):
        return False

    def connexion_requise(self):
        self.connexion -= 1
        return self.connexion >= 0

    def texte(self):
        return VUE % self.corps

    def compter(self, roles, motif):
        return len([1 for r, n in self.controles if r in roles and re.fullmatch(motif, n)])

    def saisir(self, roles, motif, texte):
        self.saisi.append(texte)

    def cliquer(self, roles, motif):
        self.clics += 1
        self.corps = self.saisi[-1] + ('\n' + self.reponse if self.reponse else '')


class Seances(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(lambda: self.desk.db.close())
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)
        for cible, valeur in (('autorise', lambda d, s: s in self.ouverts), ('arret_enclenche', lambda d: self.arret),
                              ('controle_dossier', self._dossier),
                              ('pseudonymiser', lambda d, t, m='': (t.replace('MARTIN', '[PERSONNE_1]'), [{'jeton': '[PERSONNE_1]', 'original': 'MARTIN'}])),
                              ('deposer_note', lambda d, par, role, titre, texte, dossier: self.notes.append((titre, texte, dossier)) or {'id': 1})):
            p = patch.object(IG, cible, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.ouverts, self.arret, self.notes, self.reserve = {'haiku', 'hector'}, False, [], set()

    def _dossier(self, desk, par, role, dossier):
        if dossier in self.reserve:
            raise Stop('dossier_reserve')
        return dossier

    def ligne(self, ident):
        return self.desk.db.execute('SELECT * FROM seances56130_demandes WHERE id=?', (ident,)).fetchone()

    def preparer(self, service='haiku', dossier='D1', question='Quel délai pour MARTIN ?'):
        return S.preparer(self.desk, MOI, ROLE, service, question, dossier)['id']

    def executer(self, pilote, ident=None, main=None):
        """Séance jouée dans le fil du test : horloge simulée, ``main`` joue l'avocat quand la main lui est rendue."""
        ident = ident or self.preparer()
        mains = []

        def attente(seance, pending, delai=None):
            mains.append(pending)
            if main:
                main(pilote, pending, seance)
            return 'reprendre'

        class Fil:
            def __init__(self, target, **_k):
                self.target = target

            def start(self):
                m, t = self.target.__self__, [0.0]
                m.horloge = lambda: t[0]
                m.dormir = lambda s: t.__setitem__(0, t[0] + s)
                self.target()
        with patch.object(S.threading, 'Thread', Fil), patch.object(nv.Session, 'wait', attente):
            S.autoriser(self.desk, MOI, ROLE, ident, S.empreinte(self.ligne(ident)), pilote=pilote)
        return ident, mains

    def test_demande_envoyee_une_fois_reponse_a_relire_puis_rangee(self):
        p = FauxPilote(connexion=1)
        ident, mains = self.executer(p)
        self.assertEqual([m['kind'] for m in mains], ['connexion', 'connexion'])   # conversation vide, puis connexion encore demandée
        self.assertIn('nouvelle conversation', mains[0]['question'])
        self.assertEqual((p.saisi, p.clics), (['Quel délai pour [PERSONNE_1] ?'], 1))
        r = self.ligne(ident)
        self.assertEqual((r['etat'], r['reponse'], r['motif']), ('a_relire', 'Cinq ans.', ''))
        self.assertEqual(self.notes, [])                       # rien n'est rangé sans relecture
        S.ranger(self.desk, MOI, ROLE, ident, 'Cinq ans, corrigé.')
        self.assertEqual(len(self.notes), 1)
        self.assertIn('Haiku', self.notes[0][0])
        self.assertIn('Cinq ans, corrigé.', self.notes[0][1])
        with self.assertRaisesRegex(Stop, 'demande_deja_decidee'):
            S.ranger(self.desk, MOI, ROLE, ident, 'Encore')
        self.assertEqual(nv.manager(self.desk.c).session.state, 'termine')

    def test_controle_ambigu_la_main_a_l_avocat(self):
        p = FauxPilote(controles=(('textbox', 'Question'), ('textbox', 'Autre')))

        def main(pilote, pending, _s):
            if pending['kind'] == 'connexion':
                return
            pilote.corps = 'Quel délai pour [PERSONNE_1] ?\nDeux ans.'
        ident, mains = self.executer(p, main=main)
        self.assertIn('Collez', mains[1]['question'])
        self.assertEqual((p.saisi, p.clics, self.ligne(ident)['reponse']), ([], 0, 'Deux ans.'))
        p = FauxPilote(controles=(('textbox', 'Question'), ('button', 'Envoyer un fichier')))
        ident, mains = self.executer(p, main=main)
        self.assertIn('Envoyez', mains[1]['question'])
        self.assertEqual((len(p.saisi), p.clics), (1, 0))

    def test_autre_site_rien_n_est_ecrit(self):
        for adresse in ('https://faux-haiku.fr/', 'http://app.haiku.fr/', 'https://haiku.fr.exemple.test/', 'https://accounts.google.com/'):
            p = FauxPilote(adresse=adresse)
            ident, _ = self.executer(p)
            self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['motif'], p.saisi), ('echec', 'site_inattendu', []), adresse)
        self.assertTrue(S.chez_le_service('hector', 'https://app.hector.legal/c'))

    def test_reponse_non_reconnue_a_coller(self):
        ident, _ = self.executer(FauxPilote(reponse=''))
        self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['motif']), ('a_relire', 'reponse_a_coller'))

    def test_arret_avant_et_apres_l_envoi(self):
        def arreter(_pilote, _pending, seance):
            seance.stop_flag = True
        ident, _ = self.executer(FauxPilote(connexion=1), main=arreter)
        self.assertEqual(self.ligne(ident)['etat'], 'arretee')
        p = FauxPilote(controles=(('textbox', 'Question'),))    # bouton absent : la demande est tenue pour partie
        ident, _ = self.executer(p, main=lambda pi, pe, s: pe['kind'] == 'connexion' or arreter(pi, pe, s))
        self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['motif']), ('a_relire', 'reponse_a_coller'))

    def test_accord_retire_arret_d_urgence_pause_reserve(self):
        def retirer(_pilote, _pending, _s):
            self.ouverts.discard('haiku')
        ident, _ = self.executer(FauxPilote(connexion=1), main=retirer)
        self.assertEqual((self.ligne(ident)['etat'], self.ligne(ident)['motif']), ('echec', 'service_inactif'))
        ident = self.preparer('hector')
        vue = S.empreinte(self.ligne(ident))
        for prepare, code in ((lambda: setattr(self, 'arret', True), 'arret_urgence'), (lambda: (setattr(self, 'arret', False), self.reserve.add('D1')), 'dossier_reserve'),
                              (lambda: (self.reserve.clear(), self.desk.setting('missions567:pause', True)), 'ia_en_pause')):
            prepare()
            with self.assertRaisesRegex(Stop, code):
                S.autoriser(self.desk, MOI, ROLE, ident, vue, pilote=FauxPilote())
        self.assertEqual(self.ligne(ident)['etat'], 'a_autoriser')

    def test_accord_sur_le_texte_montre_et_un_seul_geste(self):
        ident = self.preparer()
        with self.assertRaisesRegex(Stop, 'demande_changee'):
            S.autoriser(self.desk, MOI, ROLE, ident, 'autre', pilote=FauxPilote())
        with self.assertRaisesRegex(Stop, 'introuvable'):
            S.refuser(self.desk, 'autre@cabinet.test', ROLE, ident)
        S.refuser(self.desk, MOI, ROLE, ident)
        with self.assertRaisesRegex(Stop, 'demande_deja_decidee'):
            S.autoriser(self.desk, MOI, ROLE, ident, S.empreinte(self.ligne(ident)), pilote=FauxPilote())

    def test_application_fermee_jamais_renvoyee(self):
        a, b = self.preparer(), self.preparer()
        self.desk.db.execute("UPDATE seances56130_demandes SET etat='en_cours', seance='perdue'")
        self.desk.db.execute("UPDATE seances56130_demandes SET parti='2026-12-23T10:00:00+00:00' WHERE id=?", (b,))
        self.desk.db.commit()
        S.liste(self.desk, MOI)
        self.assertEqual((self.ligne(a)['etat'], self.ligne(b)['etat']), ('echec', 'a_relire'))

    def test_carte(self):
        ident = self.preparer(question='Délai pour MARTIN <b> ?')
        h = S.carte_html(self.desk, '/x', MOI, ROLE)
        self.assertIn('[PERSONNE_1] &lt;b&gt;', h)
        self.assertIn(S.empreinte(self.ligne(ident)), h)
        self.assertEqual(S.carte_html(self.desk, '', MOI, 'assistant'), '')
        self.desk.db.execute('DELETE FROM seances56130_demandes')
        self.ouverts.clear()
        self.assertEqual(S.carte_html(self.desk, '', MOI, ROLE), '')

    def test_droits(self):
        for role in ('administrateur', 'avocat'):
            self.assertTrue(S.allowed(role, 'POST', S.PREFIXE + 'autoriser') and S.allowed(role, 'GET', S.PREFIXE + 'etat'))
        self.assertFalse(S.allowed('assistant', 'POST', S.PREFIXE + 'autoriser'))
        self.assertFalse(S.allowed('avocat', 'GET', S.PREFIXE + 'autoriser'))
        self.assertFalse(S.allowed('avocat', 'POST', 'm56129/integrations/accord'))

    def test_extraction(self):
        page = 'Accueil\nQuestion A\nLigne B\nRéponse une\n\nCopier\nService'
        self.assertEqual(S.extraire(page, 'Accueil\nService', 'Question A\nLigne B'), 'Réponse une')
        self.assertEqual(S.extraire('Accueil', 'Accueil', 'Question'), '')
        self.assertEqual(json.loads(json.dumps(S.EXPORT))[0][2], 'seances56130_demandes')


if __name__ == '__main__':
    unittest.main()

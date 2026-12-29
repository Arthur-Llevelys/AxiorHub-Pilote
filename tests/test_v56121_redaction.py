"""5.6.121 (lot RD) : « Rédiger la réponse » en direct dans le lecteur de Courriels.

Faux modèle local en flux sur l'adresse de bouclage (``faux_flux56121``), fausse messagerie IMAP (``fake_imap440``), application réelle
(WSGI). Toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée et relevée : aucun réseau réel. Données fictives
(DURAND, MARTIN, DOS-001, example.test). Dates relatives au jour du cabinet (``dates_relatives``).
"""
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import json
import socket
import time
import unittest
from unittest.mock import patch

import dates_relatives
from fake_imap440 import FakeIMAP
from faux_flux56121 import FauxFlux
import test_v440_web as tw
from agent import redaction56121 as RD
from agent import creneaux56116 as C
from agent.common import Stop
from agent.desk import Desk

LOCAUX = ('127.0.0.1', 'localhost', '::1')
ADMIN = ('cabinet', 'administrateur')


def courriel(objet='Rendez-vous DOS-001 (fictif)', corps='Bonjour Maître,\nPourrions-nous convenir d’un rendez-vous pour le dossier DOS-001 ?\n'
             'Bien cordialement,\nClaire DURAND', mid='<rd121-1@example.test>', expediteur='Claire DURAND <client@example.test>'):
    m = EmailMessage()
    m['From'], m['To'], m['Subject'], m['Message-ID'] = expediteur, 'cabinet@example.test', objet, mid
    m['Date'] = 'Mon, 16 Nov 2026 09:00:00 +0100'
    m.set_content(corps)
    return m.as_bytes()


class Base(unittest.TestCase):
    """Application réelle (WSGI), fausse messagerie et faux modèle en flux ; les essais de ``test_v440_web`` ne sont pas repris."""
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        self.resolus = []
        vrai = socket.getaddrinfo

        def garde(host, *a, **k):
            self.resolus.append(host)
            if str(host) not in LOCAUX:
                raise OSError('résolution refusée pendant les essais : %s' % host)
            return vrai(host, *a, **k)
        g = patch('socket.getaddrinfo', garde)
        g.start()
        self.addCleanup(g.stop)
        self.faux = FauxFlux()
        self.addCleanup(self.faux.arreter)
        self.f.c['ollama'] = {'url': self.faux.url, 'model': 'faux-flux', 'timeout_seconds': 20}
        self.f.c['calendar']['urls'] = []        # aucun agenda en ligne : Agenda personnel du cabinet seulement
        from agent.common import private_json
        private_json(self.config, self.f.c)      # configuration relue par l'application à chaque requête
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.uid = FakeIMAP.add('INBOX', courriel())
        self.brouillons = len(FakeIMAP.folders['Drafts'])
        self.travaux = self.desk.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        self.addCleanup(self._purger)

    def _purger(self):
        for s in list(RD.SESSIONS.values()):
            s.couper('arrete')
        RD.SESSIONS.clear()
        RD._SHOW.clear()

    def demarrer(self, acteur=ADMIN, **data):
        base = {'uid': self.uid, 'dossier': 'INBOX'}
        base.update(data)
        return RD.demarrer(Desk(self.f.c), acteur, base)

    def finir(self, sid, owner='cabinet', delai=10.0):
        s = RD.session(sid, owner)
        depuis, fin = 0, time.monotonic() + delai
        while time.monotonic() < fin:
            v = RD.suivre(s, depuis, 0.5)
            depuis = v['longueur']
            if v['fini']:
                return s, v
        self.fail('flux non terminé : %r' % s.vue(0))

    def attendre(self, condition, delai=5.0):
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def rien_enregistre_ni_envoye(self):
        self.assertEqual(len(FakeIMAP.folders['Drafts']), self.brouillons, 'un brouillon a été déposé sans geste')
        self.assertFalse([x for x in FakeIMAP.log if 'APPEND' in str(x).upper()], 'APPEND sans geste')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], self.travaux, 'un travail a été mis en file sans geste')
        self.assertFalse([h for h in self.resolus if str(h) not in LOCAUX], 'résolution hors bouclage : %r' % self.resolus)


class Flux(Base):
    def test_premier_mot_en_moins_de_2_s_et_texte_complet(self):
        v = self.demarrer(consigne='accepte le principe, ton cordial')
        self.assertEqual(v['modele']['source'], 'local')
        s, fin = self.finir(v['id'])
        self.assertEqual(fin['etat'], 'termine')
        self.assertEqual(s.texte, self.faux.texte)
        self.assertIsNotNone(s.premier_mot_ms)
        self.assertLess(s.premier_mot_ms, 2000)
        req = self.faux.requetes[-1]
        self.assertTrue(req['stream'])
        self.assertEqual(req['model'], 'faux-flux')
        self.assertIs(req.get('think'), None)   # « completion » seule : l'option de réflexion n'est pas envoyée
        utilisateur = json.loads(req['messages'][-1]['content'])
        self.assertEqual(utilisateur['consigne_de_l_avocat'], 'accepte le principe, ton cordial')
        self.assertIn('rendez-vous', utilisateur['courriel_recu']['texte'])
        self.assertTrue(any('[À COMPLÉTER : créneaux]' in str(m.get('content')) for m in req['messages'] if m['role'] == 'system'))
        self.rien_enregistre_ni_envoye()

    def test_arret_au_milieu_coupe_la_generation(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.03
        v = self.demarrer()
        s = RD.session(v['id'], 'cabinet')
        self.assertTrue(self.attendre(lambda: len(s.texte) > 20))
        vue = RD.arreter(s, 0)
        self.assertEqual(vue['etat'], 'arrete')
        self.assertEqual(vue['code'], 'arrete')
        longueur = len(s.texte)
        time.sleep(0.4)
        self.assertEqual(len(s.texte), longueur, 'le texte grandit encore après « Arrêter »')
        self.assertLess(longueur, len(self.faux.texte))
        self.assertTrue(self.attendre(lambda: self.faux.coupures, 3.0), 'le modèle n’a pas vu la coupure')
        self.assertFalse(self.faux.fins)
        self.rien_enregistre_ni_envoye()

    def test_page_fermee_coupe_le_flux(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(150))
        self.faux.delai = 0.03
        with patch.object(RD, 'ABANDON', 0.4):
            v = self.demarrer()
            s = RD.session(v['id'], 'cabinet')
            self.assertTrue(self.attendre(lambda: s.termine(), 4.0))
        self.assertEqual((s.etat, s.code), ('arrete', 'page_fermee'))
        self.assertTrue(self.attendre(lambda: self.faux.coupures, 3.0))

    def test_recommencer_remplace_la_redaction_precedente(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.03
        a = self.demarrer()
        sa = RD.session(a['id'], 'cabinet')
        self.assertTrue(self.attendre(lambda: sa.texte))
        self.faux.texte, self.faux.delai = 'Nouvelle version, plus brève.', 0.01
        b = self.demarrer(mode='recommencer', consigne='plus bref')
        self.assertEqual((sa.etat, sa.code), ('arrete', 'remplacee'))
        sb, fin = self.finir(b['id'])
        self.assertEqual(sb.texte, 'Nouvelle version, plus brève.')
        self.assertEqual(json.loads(self.faux.requetes[-1]['messages'][-1]['content'])['consigne_de_l_avocat'], 'plus bref')

    def test_plus_court_et_plus_formel_transmettent_le_projet_corrige(self):
        for mode in ('plus_court', 'plus_formel'):
            v = self.demarrer(mode=mode, projet='Bonjour Madame,\n\nTexte corrigé par Maître KERVILAC.\n\nBien à vous,')
            self.finir(v['id'])
            charge = json.loads(self.faux.requetes[-1]['messages'][-1]['content'])
            self.assertIn('Texte corrigé par Maître KERVILAC.', charge['projet_actuel'])
            self.assertIn('Réécris', charge['demande'])
        with self.assertRaises(Stop) as ctx:
            self.demarrer(mode='plus_court', projet='  ')
        self.assertEqual(str(ctx.exception), 'projet_vide')

    def test_bloc_de_reflexion_retire(self):
        self.faux.texte = '<think>je réfléchis longuement</think>\n\nBonjour Madame,'
        v = self.demarrer()
        s, _ = self.finir(v['id'])
        self.assertEqual(s.texte, 'Bonjour Madame,')

    def test_moteur_local_compatible_openai_en_flux(self):
        s = RD.Session('cabinet', 'administrateur', 'cle', 'rediger')
        cfg = {'provider_type': 'openai_local', 'type': 'openai_local', 'url': self.faux.url, 'model': 'faux-flux', 'enabled': True,
               'state_dir': self.f.c['state_dir']}
        http, chemin, corps, genre = RD.requete_locale(cfg, [{'role': 'user', 'content': 'x'}])
        self.assertEqual((chemin, genre), ('/v1/chat/completions', 'sse'))
        RD.lire_flux(s, http, chemin, corps, genre)
        self.assertEqual(s.texte, self.faux.texte)
        self.assertTrue(self.faux.requetes[-1]['stream'])


class Occupe(Base):
    def test_moteur_occupe_503_propose_le_travail_de_fond(self):
        self.faux.code = 503
        v = self.demarrer()
        s, fin = self.finir(v['id'])
        self.assertEqual((fin['etat'], fin['code']), ('occupe', 'modele_occupe'))
        self.assertTrue(fin['occupe'])
        self.assertIn('arrière-plan', fin['message'])
        self.rien_enregistre_ni_envoye()

    def test_premier_mot_trop_tardif(self):
        self.faux.delai_premier = 3.0
        with patch.object(RD, 'DELAI_PREMIER_MOT', 0.4):
            v = self.demarrer()
            s, fin = self.finir(v['id'])
        self.assertEqual((fin['etat'], fin['code']), ('occupe', 'modele_lent'))

    def test_une_seule_redaction_locale_a_la_fois(self):
        self.faux.texte = ' '.join('Phrase %d.' % i for i in range(100))
        self.faux.delai = 0.05
        self.demarrer()
        with self.assertRaises(Stop) as ctx:
            self.demarrer(acteur=('avocate@example.test', 'administrateur'))
        self.assertEqual(str(ctx.exception), 'modele_occupe')

    def test_moteur_injoignable(self):
        port = self.faux.serveur.server_address[1]
        self.faux.arreter()
        self.f.c['ollama']['url'] = 'http://127.0.0.1:%d' % port
        v = self.demarrer()
        s, fin = self.finir(v['id'])
        self.assertEqual((fin['etat'], fin['code']), ('occupe', 'modele_local_injoignable'))
        self.assertTrue(fin['occupe'])


class ModeleExterne(Base):
    def _externe(self):
        self.f.c['ai_providers'] = {'mistral': {'type': 'mistral', 'url': 'https://api.example.test/v1', 'model': 'modele-fictif', 'enabled': True,
                                                'external_data_allowed': True, 'secret_file': ''}}
        d = Desk(self.f.c)
        RD.enregistrer_reglage(d, 'cabinet', {'source': 'externe', 'fournisseur': 'mistral'})
        d.db.close()

    def test_dossier_interdisant_l_externe_aucun_appel_externe(self):
        self._externe()
        self.f.c['hybrid_routing'] = {'excluded_matters': ['DOS-001']}
        construits = []
        with patch('agent.model.Model', side_effect=lambda cfg: construits.append(cfg)):
            v = self.demarrer()
            s, fin = self.finir(v['id'])
        self.assertEqual(v['modele']['source'], 'local')
        self.assertIn('Modèle externe non utilisé', v['note'])
        self.assertEqual(fin['etat'], 'termine')
        self.assertEqual(construits, [], 'un modèle externe a été construit')
        self.assertEqual(len(self.faux.requetes), 1)
        self.rien_enregistre_ni_envoye()

    def test_externe_choisi_et_admis_passe_par_le_modele_commun(self):
        self._externe()
        appels = []

        class Faux:
            def __init__(self, cfg):
                appels.append(cfg)

            def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
                appels.append(messages)
                return 'Bonjour Madame,\n\nRéponse fictive.'
        with patch('agent.model.Model', Faux):
            v = self.demarrer()
            s, fin = self.finir(v['id'])
        self.assertEqual(v['modele']['source'], 'externe')
        self.assertEqual(s.texte, 'Bonjour Madame,\n\nRéponse fictive.')
        self.assertEqual(appels[0]['provider_id'], 'mistral')
        self.assertIn('pseudo', appels[0])            # la pseudonymisation de ``Model._feuille`` s'applique (configuration transmise)
        self.assertEqual(self.faux.requetes, [])       # le modèle local n'a pas été appelé

    def test_reglage_par_compte(self):
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        self.assertEqual(RD.reglage(d, 'cabinet')['source'], 'local')
        with self.assertRaises(Stop) as ctx:
            RD.enregistrer_reglage(d, 'cabinet', {'source': 'externe', 'fournisseur': 'inconnu'})
        self.assertEqual(str(ctx.exception), 'fournisseur_externe_choix_invalide')
        self.assertIn('Modèle local (recommandé)', RD.section_html(d, '/agent-courriel', 'cabinet', 'avocat'))
        self.assertEqual(RD.section_html(d, '/agent-courriel', 'x', 'assistant'), '')


class Controles(unittest.TestCase):
    def setUp(self):
        self.tz = dates_relatives.FUSEAU
        self.now = dates_relatives.maintenant_cabinet()
        j = self.now.date() + timedelta(days=3)
        while j.weekday() > 4:
            j += timedelta(days=1)
        self.jour = j
        lecture = C.Lecture()
        lecture.relie = True
        debut = datetime.combine(j, datetime.min.time()).replace(hour=10, tzinfo=self.tz)
        lecture.ajouter(debut, debut + timedelta(minutes=90), False, self.tz)
        libre = debut + timedelta(days=1)
        while libre.weekday() > 4:
            libre += timedelta(days=1)
        self.libre = libre
        self.agenda = {'statut': 'ok', 'lecture': lecture, 'reserves': [], 'tz': self.tz, 'duree': 60, 'verifie_libelle': '9 h 12',
                       'creneaux': [{'libelle': C.libelle(libre.replace(hour=14)), 'start': libre.replace(hour=14).isoformat()}]}

    def ecrit(self, d, h):
        return '%s %d %s à %d h' % (C.JOURS[d.weekday()], d.day, C.MOIS[d.month - 1], h)

    def test_creneau_occupe_remplace_libre_verifie_repere_complete(self):
        occupe, libre = self.ecrit(self.jour, 10), self.ecrit(self.libre.date(), 16)
        texte = ('Bonjour,\n\nJe vous propose le %s.\n\nJe confirme aussi notre rendez-vous du %s.\n\n[À COMPLÉTER : créneaux]\n\nBien à vous,'
                 % (occupe, libre))
        corrections, alertes, infos = RD.controler_creneaux(texte, self.agenda, maintenant=self.now)
        avant = [c['avant'] for c in corrections]
        self.assertIn(occupe, avant)
        self.assertIn('[À COMPLÉTER : créneaux]', avant)
        c = next(c for c in corrections if c['avant'] == occupe)
        self.assertEqual(c['apres'], self.agenda['creneaux'][0]['libelle'])   # phrase de proposition : créneau libre vérifié
        self.assertIn('occupé', c['motif'])
        self.assertTrue(any(libre in i for i in infos))
        self.assertEqual(alertes, [])

    def test_agenda_injoignable_aucune_date_presentee_comme_verifiee(self):
        texte = 'Je vous propose le %s.' % self.ecrit(self.jour, 10)
        corrections, alertes, infos = RD.controler_creneaux(texte, {'statut': 'injoignable', 'tz': self.tz}, maintenant=self.now)
        self.assertEqual((corrections, infos), ([], []))
        self.assertTrue(alertes and 'non vérifié' in alertes[0]['motif'])

    def test_date_passee_ou_sans_heure_non_controlee(self):
        hier = self.now.date() - timedelta(days=2)
        texte = 'Vous m’écriviez le %s à 9 h ; l’audience est fixée au %d %s.' % (self.ecrit(hier, 9).split(' à ')[0], self.jour.day, C.MOIS[self.jour.month - 1])
        self.assertEqual(RD.controler_creneaux(texte, self.agenda, maintenant=self.now), ([], [], []))

    def test_citations(self):
        texte = 'Conformément à l’article 1240 du code civil, et comme vous l’écriviez : « nous ne réglerons jamais cette facture avant la fin du mois ».'
        alertes = RD.controler_citations(texte, ['Bonjour Maître, voici notre position sur la facture.'])
        motifs = ' '.join(a['motif'] for a in alertes)
        self.assertIn('1240', motifs)
        self.assertIn('guillemets', motifs)
        self.assertEqual(RD.controler_citations('Comme vous l’écriviez : « voici notre position sur la facture ».',
                                                ['Bonjour Maître, voici notre position sur la facture.']), [])

    def test_destinataires_inconnus(self):
        alertes = RD.controler_adresses('Écrivez à inconnu@example.test ou à client@example.test.', [('a', 'zorval@example.test'), ('cc', '')],
                                        ['client@example.test'])
        self.assertEqual(sorted(a['champ'] or a['texte'] for a in alertes), ['a', 'inconnu@example.test'])
        self.assertEqual(RD.controler_adresses('Écrivez à martin@example.test.', [], [], contact=lambda a: a == 'martin@example.test'), [])


class ControleDeFinDeFlux(Base):
    def test_creneau_occupe_dans_l_agenda_personnel(self):
        from agent import agenda5634
        d = Desk(self.f.c)
        self.addCleanup(d.db.close)
        tz = C.zone(d)
        j = dates_relatives.maintenant_cabinet().date() + timedelta(days=4)
        while j.weekday() > 4:
            j += timedelta(days=1)
        agenda5634.create(d, {'title': 'Audience MARTIN (fictive)', 'start': j.isoformat() + 'T09:00', 'duration_minutes': 120})
        ecrit = '%s %d %s à 10 h' % (C.JOURS[j.weekday()], j.day, C.MOIS[j.month - 1])
        self.faux.texte = 'Bonjour Madame,\n\nJe vous propose un rendez-vous le %s.\n\nBien à vous,' % ecrit
        v = self.demarrer()
        s, fin = self.finir(v['id'])
        r = RD.controler(d, s, {'texte': s.texte, 'a': 'Claire DURAND <client@example.test>', 'cc': ''})
        corr = [c for c in r['corrections'] if c['avant'] == ecrit]
        self.assertTrue(corr, r)
        self.assertIn('occupé', corr[0]['motif'])
        self.assertNotIn(ecrit, corr[0]['apres'])
        self.assertEqual([a for a in r['alertes'] if a['genre'] == 'adresse'], [])
        inscrits = d.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0]
        self.assertEqual(inscrits, 1, 'un rendez-vous a été inscrit dans l’agenda')
        self.rien_enregistre_ni_envoye()


class Routes(Base):
    def test_routes_roles_session_du_compte_et_csrf(self):
        self.assertTrue(RD.allowed('avocat', 'POST', 'm56121/redaction/demarrer'))
        self.assertFalse(RD.allowed('assistant', 'POST', 'm56121/redaction/demarrer'))
        self.assertFalse(RD.allowed('avocat', 'GET', 'm56121/redaction/demarrer'))
        r = self.call('/api440/m56121/redaction/demarrer', 'POST', {'uid': self.uid, 'dossier': 'INBOX'}, csrf=False)
        self.assertTrue(r['status'].startswith(('400', '403')), r)
        r = self.call('/api440/m56121/redaction/demarrer', 'POST', {'uid': self.uid, 'dossier': 'INBOX', 'consigne': 'ton cordial'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        v = json.loads(r['body'])
        self.assertIn('no-store', r['headers'].get('Cache-Control', ''))
        fin = time.monotonic() + 10
        depuis = 0
        while time.monotonic() < fin:
            g = json.loads(self.call('/api440/m56121/redaction/suivre', query='id=%s&depuis=%d' % (v['id'], depuis))['body'])
            depuis = g['longueur']
            if g['fini']:
                break
        self.assertEqual(g['etat'], 'termine')
        autre = RD.Session('quelquun@example.test', 'avocat', 'k', 'rediger')
        RD.SESSIONS[autre.id] = autre
        r = self.call('/api440/m56121/redaction/suivre', query='id=%s' % autre.id)
        self.assertTrue(r['status'].startswith('404'), r)
        self.assertEqual(json.loads(r['body'])['error'], 'session_introuvable')
        r = self.call('/api440/m56121/redaction/demarrer', 'POST', {'uid': 9999, 'dossier': 'INBOX'})
        self.assertTrue(r['status'].startswith('404'), r['body'])
        self.rien_enregistre_ni_envoye()

    def test_page_courriels_charge_le_script(self):
        page = self.call('/courriels', query='vue=boite')['body'].decode()
        self.assertIn('/static/v56121-redaction.js', page)


if __name__ == '__main__':
    unittest.main()

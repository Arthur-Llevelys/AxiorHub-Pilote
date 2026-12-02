"""5.6.115 (lot L2 « À relire et Courriels ») : C4, D1 à D4, E1 à E3.

- C4 : tout double crochet résiduel (« [[VARIANTE 1]] », « [[OPTION 2]] », « [[NOM]] »…) est reconnu comme un choix ou signalé comme un trou ;
  il bloque toujours l'envoi et le dépôt « prêt à envoyer » ; les lignes « Variante A / B » sans ▸ sont reconnues ; un [[CHOIX n]] sans
  variante est signalé (décision attendue) au lieu d'être retiré sans bruit.
- D1 : « Envoyer… » d'À relire passe par la file des envois programmés (horaires proposés, délai d'annulation, trace).
- D2 : « Répondre plus tard » ouvre la réponse avec les horaires proposés ; rien ne part sans la confirmation de la personne.
- D3 : « Relancer si pas de réponse le… » : brouillon de relance dans À relire à l'échéance, jamais envoyé ; réglage manquant dit en clair.
- D4 : réponses types (accusé de réception, demande de pièces, absence) déposées en brouillon par une routine « quand un message arrive ».
- E1 à E3 : À relire tient dans un écran (hauteur remesurée, plus de minimum de 40rem, trois actions + « Plus »), détails techniques
  repliés en ``ax-technique`` ou dans Paramètres › Courriels, libellés d'avocat ; vue assistée de Courriels avec défilement interne.
Données fictives (DURAND, MARTIN, DOS-001, example.test), faux IMAP et faux SMTP, aucun réseau.
"""
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
import json
import re
import time
import unittest
from unittest.mock import patch

from agent import redaction5695 as rd, sens5643 as sn
from agent.common import Stop
from agent.mailbox import Mail, make_draft
import dates_relatives as dr

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
CFG = {'from_name': 'Maître Exemple', 'from_address': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'],
       'username': 'cabinet@example.test', 'signature': 'Maître Exemple', 'inbox': 'INBOX', 'sent': 'Sent', 'drafts': 'Drafts'}
VARIANTES = [{'point': 'acceptation de la proposition', 'options': [
    {'libelle': 'si vous acceptez', 'texte': 'Notre cliente accepte la proposition de règlement amiable de MARTIN.'},
    {'libelle': 'si vous refusez', 'texte': 'Notre cliente ne peut pas accepter cette proposition en l’état.'}]}]


def lire(nom):
    return (STATIC / nom).read_text(encoding='utf-8')


def courriel(de, a, objet, mid, quand, refs='', corps='Bonjour,\n\nTexte fictif.'):
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'], m['Message-ID'] = de, a, objet, mid
    if refs:
        m['In-Reply-To'] = refs
        m['References'] = refs
    m.set_content(corps)
    src = BytesParser(policy=policy.default).parsebytes(m.as_bytes())
    return src, quand


# ================================================================================================ C4
class C4Marqueurs(unittest.TestCase):
    def test_C4_variante_numerotee_lue_comme_choix(self):
        r = rd.preparer({'body': 'Maître,\n\nNous accusons réception.\n\n[[VARIANTE 1]]\n\nBien cordialement,', 'variantes': VARIANTES})
        self.assertIn('[[CHOIX 1]]', r['body'])
        corps = rd.assembler(r['body'], r['variantes'])
        self.assertNotIn('[[', corps)
        self.assertIn('▸ Variante A (si vous acceptez)', corps)
        self.assertEqual(rd.compter(corps)['choix'], 1)
        for forme in ('[[OPTION 1]]', '[[ Variante A ]]', '[[ALTERNATIVE 1]]', '[[choix n° 1]]'):
            self.assertIn('▸ Choix à faire', rd.assembler('Bonjour,\n\n%s\n\nCordialement,' % forme, VARIANTES), forme)

    def test_C4_double_crochet_residuel_bloque_toujours_l_envoi(self):
        for texte in ('Bonjour,\n\n[[VARIANTE 1]]\n\nCordialement,', 'Texte [[OPTION 2]] reste.', 'Cher [[NOM DU CLIENT]],', '[[À COMPLÉTER]]'):
            self.assertIn(sn.blocage_envoi('Re: dossier DOS-001', texte), ('brouillon_variante_a_choisir', 'brouillon_a_completer'), texte)
            self.assertTrue(rd.reste_a_faire(texte), texte)
            self.assertEqual(sn.redaction_status(texte + ' ' + 'x' * 200), 'partial', texte)
        self.assertEqual(sn.blocage_envoi('Re: x', '<p>Bonjour</p><p>[[VARIANTE 2]]</p>'), 'brouillon_variante_a_choisir')   # partie HTML
        self.assertEqual(sn.blocage_envoi('Re: x', 'Bonjour,\n\nTexte complet, sans repère.\n\nCordialement,'), '')

    def test_C4_autre_double_crochet_devient_un_trou_signale(self):
        corps = rd.assembler('Cher [[NOM DU CLIENT]],\n\nBien reçu.\n\n[[À COMPLÉTER : date d’audience]]\n\nCordialement,', [])
        self.assertIn('[À COMPLÉTER : NOM DU CLIENT]', corps)
        self.assertIn('[À COMPLÉTER : date d’audience]', corps)
        self.assertNotIn('[[', corps)
        self.assertEqual(rd.compter(corps)['marqueurs'], 2)
        self.assertEqual(sn.blocage_envoi('Re: x', corps), 'brouillon_a_completer')

    def test_C4_lignes_variante_sans_signe_reconnues(self):
        t = ('Bonjour,\n\nVariante A (si vous acceptez)\nNous acceptons.\n\nVariante B (si vous refusez)\nNous refusons.\n\nCordialement,')
        b = rd.blocs(t)
        self.assertEqual(len(b), 1)
        self.assertEqual([o['lettre'] for o in b[0]['options']], ['A', 'B'])
        self.assertFalse(b[0]['complet'])                     # sans « Fin des variantes » : choix à finir dans le texte
        self.assertEqual(rd.compter(t)['choix'], 1)
        self.assertEqual(sn.blocage_envoi('Re: x', t), 'brouillon_variante_a_choisir')
        self.assertEqual(sn.blocage_envoi('Re: x', '<div>Variante B</div>'), 'brouillon_variante_a_choisir')
        with self.assertRaisesRegex(Stop, 'bloc_variantes_incomplet'):
            rd.garder(t, 1, 'A')
        complet = t.replace('Nous refusons.', 'Nous refusons.\nFin des variantes')
        self.assertEqual(rd.garder(complet, 1, 'A'), 'Bonjour,\n\nNous acceptons.\n\nCordialement,')
        for phrase in ('Une variante A de la clause reste possible.', 'Variante A : nous acceptons votre offre du 3 mars.'):
            self.assertEqual(sn.blocage_envoi('Re: x', phrase), '', phrase)   # une phrase n'est pas un en-tête

    def test_C4_choix_sans_variante_signale_au_lieu_d_etre_retire(self):
        r = rd.preparer({'body': 'Bonjour,\n\n[[CHOIX 1]]\n\nCordialement,', 'variantes': []})
        self.assertIn(rd.SANS_VARIANTES, r['body'])
        self.assertEqual(rd.compter(r['body'])['marqueurs'], 1)
        self.assertEqual(sn.blocage_envoi('Re: x', r['body']), 'brouillon_a_completer')
        mal_numerote = rd.assembler('Bonjour,\n\n[[CHOIX 3]]\n\nCordialement,', VARIANTES)   # d'autres points existent : bloc placé (R27)
        self.assertNotIn('[[', mal_numerote)
        self.assertIn('▸ Choix à faire', mal_numerote)
        vide = rd.preparer({'body': 'Bonjour,\n\n[[CHOIX 1]]\n\nCordialement,', 'variantes': [{'point': 'montant', 'options': []}]})
        self.assertIn(rd.SANS_VARIANTES, vide['body'])        # point sans aucune option : décision attendue signalée
        # le contrôle métier le relève (décision et non fait : correction demandée au modèle), le projet reste bloqué
        out = rd.verifier(object(), {}, {'body': 'Bonjour,\n\n[[CHOIX 1]]\n\nCordialement,', 'variantes': []}, {})
        self.assertTrue(any('position' in x for x in out['controle5695']['ecarts']), out['controle5695'])
        self.assertTrue(rd.reste_a_faire(out['body']))

    def test_C4_depot_marque_l_objet_meme_hors_variantes(self):
        src, quand = courriel('Confrère <confrere@example.test>', 'cabinet@example.test', 'DOS-001 : calendrier', '<c4@example.test>',
                              datetime.now(timezone.utc))
        mail = Mail('1', '7', 'INBOX', set(), quand, src)
        draft = make_draft(mail, CFG, 'Cher Confrère,\n\n[[VARIANTE 1]]\n\nBien à vous,', 'b' * 64)
        self.assertTrue(str(draft['Subject']).startswith('[À RELIRE'), draft['Subject'])   # jamais déposé « prêt à envoyer »

    def test_C4_variante_dans_une_option_n_est_pas_du_texte(self):
        r = rd.preparer({'body': 'Bonjour,\n\n[[CHOIX 1]]\n\nCordialement,', 'variantes': [{'point': 'p', 'options': [
            {'libelle': 'a', 'texte': '[[VARIANTE 1]] Nous acceptons la proposition de DURAND.'},
            {'libelle': 'b', 'texte': 'Nous refusons la proposition de DURAND en l’état.'}]}]})
        self.assertNotIn('[[', json.dumps(r['variantes'], ensure_ascii=False))


class C4EnvoiRefuse(unittest.TestCase):
    """L'aperçu d'envoi (premier clic, avant toute mise en file) refuse un brouillon qui contient encore un « [[…]] »."""

    def test_C4_apercu_refuse_le_brouillon(self):
        import test_v490
        from fake_imap440 import FakeIMAP
        from agent import send490
        cas = test_v490.SendBase('run')
        cas.setUp()
        try:
            cas.enable()
            src = BytesParser(policy=policy.default).parsebytes(test_v490.raw_inbound())
            mail = Mail('1', '7', 'INBOX', set(), datetime.now(timezone.utc), src)
            brut = make_draft(mail, CFG, 'Cher Confrère,\n\n[[VARIANTE 1]]\n\nBien à vous,', 'a' * 64)   # même projet que le dossier DEMO
            brut.replace_header('Subject', 'Re: FIMEX - BERTIN : calendrier')          # mention d'objet retirée à la main : ne suffit pas
            uid = FakeIMAP.add('Drafts', brut.as_bytes(policy=policy.SMTP), ['\\Draft'])
            with self.assertRaisesRegex(Stop, 'brouillon_variante_a_choisir'):
                send490.prepare(cas.desk, uid, '7')
            self.assertEqual(test_v490.FakeSMTP.sent, [])
        finally:
            cas.doCleanups()


# ================================================================================================ D1 et D2
class D1Programmer(unittest.TestCase):
    def test_D1_envoyer_passe_par_la_file_programmee(self):
        js = lire('v56111-envoi-relecture.js')
        self.assertNotIn("'/api440/send/confirm'", js)                   # plus aucun envoi immédiat hors file
        self.assertIn("'/api440/send/prepare'", js)
        self.assertIn('confirmerQuand(t, heure', js)
        self.assertIn('if (!jeton) return;', js)                          # aucune confirmation sans aperçu
        for libelle in ('Quand l’envoyer ?', 'Date choisie…', 'Programmer l’envoi', 'Voir les envois programmés', '#envois-programmes'):
            self.assertIn(libelle, js)
        envoi = lire('v56106-envoi.js')
        self.assertIn("api('m56106/envoi/confirmer', { token: token, quand: quand || ''", envoi)
        for libelle in ('Dans 1 h', 'Ce soir 18 h', 'Demain 9 h', 'Lundi 9 h'):
            self.assertIn(libelle, envoi)
        self.assertIn('horaires: horaires, programmer: programmer, confirmerQuand: confirmerQuand', envoi)

    def test_D1_demain_9h_programme_dans_la_file_puis_annulable(self):
        import test_v56106_envoi as t
        cas = t.Base('run')
        cas.setUp()
        try:
            from agent import envoi56106 as E, send490
            demain = (datetime.now(t.PARIS) + timedelta(days=1)).strftime('%Y-%m-%dT09:00')
            p = send490.prepare(cas.desk, cas.uid, '7')
            with patch.object(send490, '_smtp_send', side_effect=AssertionError('aucun envoi à la confirmation')):
                out = E.mettre_en_file(cas.desk, 'durand', 'avocat', p['token'], demain, now=time.time() + 2)
            self.assertEqual(out['genre'], 'programme')
            self.assertIn('09 h 00', out['depart_libelle'])
            ids = [x['id'] for x in E.liste(cas.desk, 'durand')['elements']]
            self.assertIn(out['id'], ids)                                  # trace dans « Envois programmés »
            self.assertTrue(E.annuler(cas.desk, 'durand', out['id'], out['version'])['annule'])
            self.assertEqual(t.FakeSMTP.sent, [])
        finally:
            cas.doCleanups()

    def test_D1_garde_fou_personne_seulement(self):
        from agent import envoi56106 as E

        class Faux:
            active_job_id = 'job-1'
        with self.assertRaisesRegex(Stop, 'envoi_reserve_a_une_personne'):
            E.mettre_en_file(Faux(), 'durand', 'avocat', 'jeton', '')


class D2PlusTard(unittest.TestCase):
    def test_D2_repondre_plus_tard_ouvre_la_reponse_programmee(self):
        js = lire('v5628.js')
        self.assertIn("mk('🕑 Répondre plus tard'", js)
        self.assertIn("compose('repondre', m, c, { plusTard: true })", js)
        self.assertIn('envoi().programmer(form.querySelector(\'.bx5628-options-envoi\'))', js)
        envoi = lire('v56106-envoi.js')
        bloc = envoi[envoi.index('function programmer(zone)'):envoi.index('function confirmerQuand')]
        self.assertNotIn('api(', bloc)                                    # programmer ne fait que préparer : aucun appel, aucun envoi


# ================================================================================================ D3
class FausseBoite:
    def __init__(self, messages, fil=()):
        self.messages, self.fil, self.depots, self.fermee = dict(messages), list(fil), [], False

    def fetch(self, folder, uid, headers_only=False, **_):
        if (folder, str(uid)) not in self.messages:
            raise Stop('message_imap_disparu')
        return self.messages[(folder, str(uid))]

    def thread(self, mail, autoriser=None):
        return list(self.fil)

    def find_own_draft(self, mid):
        return any(str(d['Message-ID']) == mid for d in self.depots)

    def append_draft(self, draft):
        self.depots.append(draft)

    def verify_draft(self, draft):
        return {'ok': True}

    def close(self):
        self.fermee = True


class D3Relance(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.desk.c['mode'] = 'drafts'
        self.envoye = datetime.now(timezone.utc) - timedelta(days=2)
        src, _ = courriel('Maître Exemple <cabinet@example.test>', 'DURAND <durand@example.test>', 'DOS-001 : pièces', '<envoi-1@example.test>',
                          self.envoye)
        self.original = Mail('12', '5', 'Sent', set(), self.envoye, src)
        self.boite = FausseBoite({('Sent', '12'): self.original})

    def activer(self, owner='durand'):
        self.desk.setting('proactive568:profile:' + owner, {'enabled': True, 'roles': ['A1']})

    def test_D3_reglage_manquant_dit_en_clair(self):
        from agent import relance56115 as R
        e = R.etat(self.desk, 'durand', 'Sent', '12')
        self.assertFalse(e['possible'])
        self.assertEqual([m['code'] for m in e['motifs']], ['suivi_reponses_desactive'])
        self.assertIn('Proactivité', e['motifs'][0]['texte'])
        self.assertEqual(e['motifs'][0]['lien'], '/parametres/proactivite')
        self.desk.c['mode'] = 'observe'
        self.desk.setting('automation:automatic_mail_drafts_enabled', False)
        self.assertEqual(R.conditions(self.desk, 'durand')[:2], ['mode_observation', 'brouillons_automatiques_en_pause'])
        with self.assertRaisesRegex(Stop, 'mode_observation'):
            R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', dr.jour(7).isoformat(),
                         box=self.boite)

    def test_D3_relance_preparee_en_brouillon_jamais_envoyee(self):
        from agent import relance56115 as R
        self.activer()
        now = time.time()
        date = dr.jour(3).isoformat()
        with patch('agent.send490._smtp_send', side_effect=AssertionError('aucun envoi')):
            out = R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', date, now=now, box=self.boite)
            self.assertEqual(out['etat'], 'programmee')
            self.assertIn('Rien ne part sans vous', out['message'])
            self.assertEqual(R.echeances(self.desk, now=now + 3600, box=self.boite), {})          # pas encore l'heure
            self.assertEqual(R.echeances(self.desk, now=now + 4 * 86400, box=self.boite), {'preparee': 1})
        self.assertEqual(len(self.boite.depots), 1)
        d = self.boite.depots[0]
        self.assertEqual(str(d['To']), 'durand@example.test')
        self.assertEqual(str(d['In-Reply-To']), '<envoi-1@example.test>')
        self.assertEqual(str(d['X-AxiorHub-Automation']), 'relance56115')
        self.assertTrue(str(d['Subject']).startswith('Re: DOS-001'))
        self.assertIn('resté sans réponse', d.get_body(('plain',)).get_content())
        self.assertEqual(R.echeances(self.desk, now=now + 5 * 86400, box=self.boite), {})          # une seule fois
        self.assertEqual(len(self.boite.depots), 1)
        self.assertEqual(R.etat(self.desk, 'durand', 'Sent', '12')['relances'][0]['etat'], 'preparee')

    def test_D3_reponse_recue_aucune_relance(self):
        from agent import relance56115 as R
        self.activer()
        src, _ = courriel('DURAND <durand@example.test>', 'cabinet@example.test', 'Re: DOS-001 : pièces', '<rep-1@example.test>',
                          self.envoye + timedelta(days=1), refs='<envoi-1@example.test>')
        self.boite.fil = [Mail('3', '9', 'INBOX', set(), self.envoye + timedelta(days=1), src)]
        now = time.time()
        R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', dr.jour(2).isoformat(), now=now, box=self.boite)
        self.assertEqual(R.echeances(self.desk, now=now + 3 * 86400, box=self.boite), {'reponse_recue': 1})
        self.assertEqual(self.boite.depots, [])

    def test_D3_reglage_retire_avant_l_echeance(self):
        from agent import relance56115 as R
        self.activer()
        now = time.time()
        R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', dr.jour(2).isoformat(), now=now, box=self.boite)
        self.desk.setting('automation:automatic_mail_drafts_enabled', False)
        self.assertEqual(R.echeances(self.desk, now=now + 3 * 86400, box=self.boite), {'impossible': 1})
        vue = R.etat(self.desk, 'durand', 'Sent', '12')['relances'][0]
        self.assertIn('en pause', vue['motif'])
        self.assertEqual(self.boite.depots, [])

    def test_D3_refus_message_recu_date_et_annulation(self):
        from agent import relance56115 as R
        self.activer()
        src, _ = courriel('DURAND <durand@example.test>', 'cabinet@example.test', 'Question', '<recu-1@example.test>', self.envoye)
        self.boite.messages[('INBOX', '4')] = Mail('4', '5', 'INBOX', set(), self.envoye, src)
        demain = dr.jour(2).isoformat()
        with self.assertRaisesRegex(Stop, 'relance_message_non_envoye'):
            R.programmer(self.desk, 'durand', 'avocat', 'INBOX', '4', '5', demain, box=self.boite)
        for mauvaise in ('2020-01-01', dr.jour(0).isoformat(), 'demain'):
            with self.assertRaisesRegex(Stop, 'relance_date_invalide'):
                R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', mauvaise, box=self.boite)
        out = R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', demain, box=self.boite)
        with self.assertRaisesRegex(Stop, 'relance_introuvable'):
            R.annuler(self.desk, 'martin', out['id'])                  # la relance d'une autre personne : même réponse qu'absente
        self.assertEqual(R.annuler(self.desk, 'durand', out['id'])['etat'], 'annulee')
        self.assertEqual(R.echeances(self.desk, now=time.time() + 9 * 86400, box=self.boite), {})

    def test_D3_routes_et_droit(self):
        from agent import envoi56106 as E
        self.assertTrue(E.allowed('avocat', 'GET', 'm56106/envoi/relance_etat?uid=1'))
        self.assertTrue(E.allowed('avocat', 'POST', 'm56106/envoi/relance'))
        self.assertFalse(E.allowed('assistant', 'POST', 'm56106/envoi/relance'))
        self.assertIsNone(E.droit_requis('m56106/envoi/relance', 'POST'))       # prépare un brouillon, n'envoie rien
        self.assertEqual(E.droit_requis('m56106/envoi/confirmer', 'POST'), 'envoyer')
        js = lire('v5628.js')
        self.assertIn("if (c.role === 'sent') mk('⏰ Relancer si pas de réponse…'", js)
        self.assertIn("api('m56106/envoi/relance_etat?'", js)

    def test_D3_personne_seulement(self):
        from agent import relance56115 as R
        self.activer()
        self.desk.active_job_id = 'travail-1'
        with self.assertRaisesRegex(Stop, 'envoi_reserve_a_une_personne'):
            R.programmer(self.desk, 'durand', 'avocat', 'Sent', '12', '5', dr.jour(2).isoformat(), box=self.boite)


# ================================================================================================ D4
class D4ReponsesTypes(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.desk.c['mode'] = 'drafts'
        from agent import routine_message56106 as RM
        self.RM = RM
        src, quand = courriel('DURAND <durand@example.test>', 'cabinet@example.test', 'Nouveau dossier DOS-001', '<arrivee-1@example.test>',
                              datetime.now(timezone.utc))
        self.mail = Mail('8', '5', 'INBOX', set(), quand, src)

    def ctx(self, boite):
        return {'desk': self.desk, 'mail': self.mail, 'key': 'k' * 64, 'matter': 'DOS-001', 'pid': 'passage-1', 'boite_depot': boite,
                'routine': {'id': 'routine-1', 'version': 1, 'title': 'Accusés'}, 'res': {'produit': [], 'a_decider': [], 'impossible': []}}

    def test_D4_actions_proposees_jamais_d_envoi(self):
        for k in ('type_accuse', 'type_pieces', 'type_absence'):
            self.assertIn(k, self.RM.ACTIONS)
            self.assertIn('brouillon à valider', self.RM.ACTIONS[k])
            self.assertIn(k, self.RM.FAIRE)
        source = (ROOT / 'agent' / 'routine_message56106.py').read_text(encoding='utf-8')
        bloc = source[source.index('def _action_type'):source.index('FAIRE = {')]
        for interdit in ('send490', 'smtp', 'mettre_en_file', 'deliver'):
            self.assertNotIn(interdit, bloc)

    def test_D4_brouillon_depuis_le_modele_du_cabinet(self):
        from agent import redaction56106
        redaction56106.ensure_schema(self.desk)
        redaction56106.creer(self.desk, 'durand', 'Accusé de réception — clients', '<p>Bonjour,</p><p>Bien reçu, nous revenons vers vous.</p>')
        titre, texte = self.RM.modele_type(self.desk, 'type_accuse')
        self.assertEqual(titre, 'Accusé de réception — clients')
        self.assertIn('Bien reçu, nous revenons vers vous.', texte)
        self.assertEqual(self.RM.modele_type(self.desk, 'type_absence')[0], '')       # aucun modèle : texte sobre par défaut
        self.RM.ensure_schema(self.desk)
        boite = FausseBoite({})
        c = self.ctx(boite)
        self.RM._action_type(c, 'type_accuse')
        self.RM._action_type(c, 'type_accuse')                          # même courriel, même routine : aucun second dépôt
        self.assertEqual(len(boite.depots), 1)
        d = boite.depots[0]
        self.assertEqual(str(d['To']), 'durand@example.test')
        self.assertEqual(str(d['In-Reply-To']), '<arrivee-1@example.test>')
        self.assertIn('Bien reçu, nous revenons vers vous.', d.get_body(('plain',)).get_content())
        self.assertIn('À relire', c['res']['produit'][0])

    def test_D4_reglages_respectes(self):
        self.RM.ensure_schema(self.desk)
        self.desk.c['mode'] = 'observe'
        boite = FausseBoite({})
        with self.assertRaisesRegex(Stop, 'depot_brouillon_automatique_desactive'):
            self.RM._action_type(self.ctx(boite), 'type_pieces')
        self.assertEqual(boite.depots, [])
        self.assertIn('mode observation', self.RM._explication('depot_brouillon_automatique_desactive'))


# ================================================================================================ E1 à E3
class E3Pages(unittest.TestCase):
    def test_E3_relecture_sans_minimum_et_remesuree(self):
        css = lire('v56100-lecteur.css')
        regle = css[css.index('.ax100-relecture {'):css.index('}', css.index('.ax100-relecture {'))]
        self.assertNotIn('min(40rem', regle)                                # grand écran : aucune hauteur minimale de 40rem
        self.assertIn('@media (max-width: 64rem) {\n  .ax100-relecture { min-block-size: min(40rem', css)   # gardée en petite largeur
        self.assertIn('.ax115-plus-menu', css)
        js = lire('v56100-lecteur.js')
        self.assertIn('new racine.ResizeObserver(remesurer)', js)
        self.assertIsNone(re.search(r'\.focus\(\)', js), 'focus() sans preventScroll')
        for marque in ('data-ax115-plus-bouton', "'aria-expanded': 'false'", "ev.key === 'ArrowDown'", "ev.key === 'Escape'", 'fermerPlus(true)'):
            self.assertIn(marque, js)
        self.assertIn('article.axRanger = ranger', js)

    def test_E2_libelles_d_avocat(self):
        from agent import relecture56100 as rl, relecture56101 as r101
        h = rl.lecteur_html('/p')
        self.assertIn('>Mettre dans mes brouillons</button>', h)
        self.assertIn('data-action="retenir" disabled>Valider</button>', h)
        self.assertNotIn('Déposer dans Brouillons', h)
        self.assertEqual(dict(r101.SOUS_FILTRES), {'proposition': 'Projets de réponse', 'brouillon': 'Dans mes brouillons'})
        self.assertEqual(rl.LIBELLES_ETAT['depose'], 'Dans mes brouillons')
        js = lire('v56100-lecteur.js')
        self.assertIn('>Mettre dans mes brouillons</button>', js)

    def test_E1_etat_des_sources_technique_et_dans_parametres(self):
        import test_agent as fixtures
        from agent.desk import Desk
        from agent import relecture56100 as rl
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        desk = Desk(f.c)
        self.addCleanup(desk.db.close)
        h = rl.etat_sources_html(desk)
        self.assertIn('À relire : état des sources', h)
        self.assertRegex(h, r'Propositions à jour|Synchronisation en cours')
        page = rl.page_html(desk, '/p', ('cabinet', 'administrateur'), {})
        self.assertIn('<details class="ax100-diagnostic ax-technique">', page)
        self.assertNotIn('Pourquoi peu de brouillons', page)
        source = (ROOT / 'agent' / 'relecture56100.py').read_text(encoding='utf-8')
        self.assertIn('<details class="ax100-diagnostic ax-technique"><summary>État des sources</summary>', source)
        web = (ROOT / 'agent' / 'web440.py').read_text(encoding='utf-8')
        relire = web[web.index('def relire_page'):web.index('RELIRE_PARAMS')]
        self.assertNotIn('mail_pipeline_html(desk, prefix, compact=True) + relecture56100', relire)
        param = (ROOT / 'agent' / 'parametres5621.py').read_text(encoding='utf-8')
        self.assertIn('_pipeline115(desk, prefix) + _sources115(desk)', param)

    def test_E3_vue_assistee_defilement_interne(self):
        css, js = lire('v56100-lecteur.css'), lire('v5696-courriels.js')      # v5696-courriels.css est figée (style Classique)
        self.assertIn('.cx96 { block-size: var(--cx96-haut', css)
        self.assertIn('.cx96-lignes { max-height: none; min-block-size: 0; overflow: auto;', css)
        self.assertIn("racine.style.setProperty('--cx96-haut'", js)
        self.assertIn('ResizeObserver', js)


if __name__ == '__main__':
    unittest.main()

"""5.6.121 (lot OT) : AxiorHub comme boîte à outils de l'IA — registre unique, trois niveaux, plan visible, garde-fous, client MCP de test.

Faux modèle local qui propose des appels d'outils (JSON contraint) ; aucune connexion hors de 127.0.0.1 et aucune résolution de nom hors de
localhost (l'essai échoue sinon). Données fictives (DOS-001 « Client DEMO », DOS-002 ZORVAL réservé, example.test) ; dates relatives.
"""
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import assistant56121 as asst, claude5675 as cl, membres5650, outils56121 as ot
from agent.common import Stop, private_json
from agent.desk import Desk
from dates_relatives import jour
import test_agent as fx

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
_vrai_connect = socket.socket.connect
_vrai_getaddrinfo = socket.getaddrinfo


def _connect(self, adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))
    return _vrai_connect(self, adresse)


def _getaddrinfo(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('résolution de nom interdite dans ces essais : ' + str(hote))
    return _vrai_getaddrinfo(hote, *a, **k)


class FauxModele:
    """Modèle local factice : rend, dans l'ordre, les réponses préparées (objets JSON) et garde chaque demande (messages, schéma)."""

    def __init__(self, *reponses):
        self.cfg = {'provider_type': 'ollama', 'provider_id': 'ollama', 'model': 'faux-local'}
        self.reponses = list(reponses)
        self.demandes = []

    def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
        self.demandes.append({'messages': messages, 'schema': json_schema})
        r = self.reponses.pop(0) if self.reponses else {'etapes': []}
        return json.dumps(r, ensure_ascii=False)


def demain_10h():
    return jour(1).isoformat() + 'T10:00'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        matters = self.f.matters + [{'id': 'DOS-002', 'client_name': 'ZORVAL', 'path': '/Dossiers/ZORVAL', 'references': ['DOS-002'], 'aliases': ['ZORVAL'],
                                     'correspondents': []}]
        private_json(self.f.matter_file, matters)
        for cible, nom, fn in ((socket.socket, 'connect', _connect), (socket, 'getaddrinfo', _getaddrinfo)):
            p = patch.object(cible, nom, fn)
            p.start()
            self.addCleanup(p.stop)
        membres5650.set_reserve(self.f.c['state_dir'], 'DOS-002', ['kervilac@example.test'])
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.addCleanup(membres5650.clear)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': '/agent-courriel'}

    def ctx(self, acteur=ADMIN, canal='assistant', **k):
        return ot.Contexte(self.d, acteur[0], acteur[1], canal, prefix='/agent-courriel', auth=self.auth, **k)

    def appel(self, acteur, nom, args=None, **k):
        c = self.ctx(acteur, **k)
        with ot.portee(c):
            return ot.appeler(c, nom, args or {})

    def journal(self, outil=None):
        q = 'SELECT canal,compte,outil,niveau,ok,code,plan FROM outils56121_journal' + (' WHERE outil=?' if outil else '') + ' ORDER BY id'
        return [tuple(r) for r in self.d.db.execute(q, (outil,) if outil else ())]

    def evenements(self):
        from agent import agenda5634
        agenda5634.schema(self.d)
        return self.d.db.execute("SELECT title, matter FROM agenda5634 WHERE status='actif'").fetchall()


class Registre(Base):
    def test_OT1_registre_unique_et_outils_du_connecteur_inchanges(self):
        noms = {o['nom'] for o in ot.tous()}
        for nom, _titre, _desc, _schema, fonction, lecture in cl.TOOLS:      # mêmes noms, mêmes fonctions, même nature
            self.assertIn(nom, noms)
            self.assertIs(ot.outil(nom)['fonction'], fonction)
            self.assertEqual(ot.outil(nom)['niveau'], 'lire' if lecture else 'preparer')
        for nom in ('factures_a_suivre', 'veille_juridique', 'registres_pi', 'metarecherche', 'recherche_juridique', 'point_du_jour', 'signatures_en_cours',
                    'proposer_facture', 'preparer_relances', 'preparer_enveloppe_signature', 'preparer_evenement', 'preparer_briefing', 'preparer_conclusions',
                    'inscrire_agenda', 'emettre_facture', 'envoyer_signature', 'envoyer_courriel'):
            self.assertIn(nom, noms)
        for o in ot.tous():
            self.assertEqual(o['schema']['type'], 'object', o['nom'])
            self.assertIn(o['niveau'], ot.NIVEAUX)
        self.assertEqual({t['name'] for t in cl.tools_list()}, {o['nom'] for o in ot.tous() if o['mcp']})
        self.assertTrue(all(t['_meta']['axiorhub/niveau'] == 'lire' for t in cl.tools_list(writing=False)))
        self.assertIn('situation_societe', {t['name'] for t in cl.tools_list(writing=False)})

    def test_OT1_une_fonction_devient_outil_par_une_declaration(self):
        ot.tous()
        ot.declarer('essai_horloge', 'Heure du cabinet', 'Rend l’heure (essai).', {'type': 'object', 'properties': {}, 'additionalProperties': False},
                    'lire', lambda ctx, args: {'heure': '10:00'})
        self.addCleanup(ot.REGISTRE.pop, 'essai_horloge', None)
        self.assertIn('essai_horloge', {t['name'] for t in cl.tools_list()})
        self.assertIn('essai_horloge', {o['nom'] for o in ot.catalogue(self.ctx(ASSISTANT))})
        self.assertEqual(self.appel(ASSISTANT, 'essai_horloge'), {'heure': '10:00'})
        ot.brancher('essai_horloge', lambda ctx, args: {'heure': '11:00'})        # branchement d'un lot ultérieur (ex. SG) : même nom, même contrat
        self.assertEqual(self.appel(ASSISTANT, 'essai_horloge'), {'heure': '11:00'})

    def test_OT2_lire_sans_confirmation_et_dossier_reserve_invisible(self):
        out = self.appel(AVOCAT, 'lister_dossiers')
        self.assertEqual([d['dossier'] for d in out['dossiers']], ['DOS-001'])
        with self.assertRaises(Stop) as refus:
            self.appel(AVOCAT, 'fiche_dossier', {'dossier': 'DOS-002'})
        self.assertEqual(str(refus.exception), 'dossier_introuvable_ou_non_accessible')
        self.assertIn('DOS-002', [d['dossier'] for d in self.appel(ADMIN, 'lister_dossiers')['dossiers']])
        self.assertEqual(self.journal('lister_dossiers')[0][:6], ('assistant', AVOCAT[0], 'lister_dossiers', 'lire', 1, ''))
        self.assertEqual(self.journal('fiche_dossier')[0][4:6], (0, 'dossier_introuvable_ou_non_accessible'))

    def test_OT2_agir_jamais_execute_sans_le_clic_de_l_avocat(self):
        args = {'titre': 'Rendez-vous DURAND', 'debut': demain_10h(), 'dossier': 'DOS-001'}
        out = self.appel(AVOCAT, 'inscrire_agenda', args)
        self.assertEqual(out['etat'], 'a_confirmer')
        self.assertIn('rien n’a été fait', out['message'])
        self.assertEqual(self.evenements(), [])                                 # rien d'inscrit sur la seule décision de l'IA
        props = ot.propositions(self.d, *AVOCAT)
        self.assertEqual([p['id'] for p in props], [out['proposition']])
        self.assertTrue(props[0]['confirmable'])
        file = ot.queue_items(self.d, '/agent-courriel', *AVOCAT)
        self.assertEqual(file[0]['class'], 'outil_ia')
        with self.assertRaises(Stop) as refus:                                 # un assistant ne confirme pas
            ot.confirmer(self.d, 'martin@example.test', 'assistant', out['proposition'])
        self.assertEqual(str(refus.exception), 'ot56121_proposition_absente')
        fait = ot.confirmer(self.d, AVOCAT[0], AVOCAT[1], out['proposition'], '/agent-courriel')
        self.assertTrue(fait['fait'])
        self.assertEqual([tuple(r) for r in self.evenements()], [('Rendez-vous DURAND', 'DOS-001')])
        with self.assertRaises(Stop):                                            # une seule fois
            ot.confirmer(self.d, AVOCAT[0], AVOCAT[1], out['proposition'])
        self.assertEqual(len(self.evenements()), 1)

    def test_OT2_proposition_inexecutable_refusee_des_la_preparation(self):
        with self.assertRaises(Stop) as refus:
            self.appel(AVOCAT, 'inscrire_agenda', {'titre': 'Rendez-vous', 'debut': 'demain matin'})
        self.assertEqual(str(refus.exception), 'ot56121_creneau_invalide')
        self.assertEqual(ot.propositions(self.d, *AVOCAT), [])

    def test_OT2_preparer_carte_a_valider_puis_ecartee(self):
        out = self.appel(AVOCAT, 'preparer_evenement', {'titre': 'Audience DOS-001', 'debut': demain_10h(), 'dossier': 'DOS-001', 'nature': 'audience'})
        self.assertEqual(out['etat'], 'a_valider')
        self.assertEqual(self.evenements(), [])
        ot.ecarter(self.d, AVOCAT[0], AVOCAT[1], out['proposition'])
        self.assertEqual(ot.propositions(self.d, *AVOCAT), [])
        self.assertEqual(self.evenements(), [])
        point = self.appel(AVOCAT, 'preparer_briefing')
        self.assertEqual(point['etat'], 'a_relire')
        p = ot.propositions(self.d, *AVOCAT)[0]
        self.assertIn('# Point du jour', p['resume'])
        ot.relue(self.d, AVOCAT[0], AVOCAT[1], p['id'])
        self.assertEqual(ot.propositions(self.d, *AVOCAT), [])

    def test_OT4_refus_hors_droits(self):
        noms = {o['nom'] for o in ot.catalogue(self.ctx(ASSISTANT))}
        for interdit in ('preparer_brouillon', 'emettre_facture', 'envoyer_courriel', 'envoyer_signature', 'proposer_facture', 'preparer_relances'):
            self.assertNotIn(interdit, noms)
        self.assertIn('inscrire_agenda', noms)                                   # droit « agenda » de l'assistant : proposition seulement
        for nom, args in (('preparer_brouillon', {'corps': 'Bonjour', 'destinataires': 'client@example.test'}), ('emettre_facture', {'dossier': 'DOS-001'})):
            with self.assertRaises(Stop) as refus:
                self.appel(ASSISTANT, nom, args)
            self.assertEqual(str(refus.exception), 'ot56121_droit_manquant')
        self.assertEqual([r[4:6] for r in self.journal('emettre_facture')], [(0, 'ot56121_droit_manquant')])
        membres5650.set_rights(self.f.c['state_dir'], 'cabinet', AVOCAT[0], 'avocat', {'facturation': False})
        with self.assertRaises(Stop):
            self.appel(AVOCAT, 'emettre_facture', {'dossier': 'DOS-001'})

    def test_OT4_categorie_fermee_et_dossier_exclu_sans_outil_exterieur(self):
        self.d.setting('ia_vue5688', {'factures': False})
        with self.assertRaises(Stop) as refus:
            self.appel(AVOCAT, 'factures_a_suivre')
        self.assertEqual(str(refus.exception), 'ot56121_categorie_fermee')
        self.f.c['hybrid_routing'] = {'excluded_matters': ['DOS-001']}
        c = self.ctx(AVOCAT, dossier='DOS-001')
        self.assertIn('DOS-001', c.exclus)
        offerts = {o['nom'] for o in asst.offerts(c)}
        self.assertFalse(offerts & {'metarecherche', 'recherche_juridique', 'situation_societe'})
        with ot.portee(c), self.assertRaises(Stop) as refus:
            ot.appeler(c, 'metarecherche', {'requete': 'clause de non-concurrence'})
        self.assertEqual(str(refus.exception), 'ot56121_dossier_exclu')
        vus = []
        with patch.object(asst, 'FABRIQUE_MODELE', None), patch('agent.chaine5689.modele_pour', lambda desk, m, p: vus.append(__import__('agent.model', fromlist=['x']).local_seul_actif()) or FauxModele()):
            asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Fais le point du dossier', 'DOS-001', '/agent-courriel', self.auth)
        self.assertEqual(vus, [True])                                            # dossier exclu : modèle local seul

    def test_OT4_quota_horaire(self):
        with patch.object(ot, 'PLAFOND_HEURE', 2):
            self.appel(AVOCAT, 'point_du_jour')
            self.appel(AVOCAT, 'point_du_jour')
            with self.assertRaises(Stop) as refus:
                self.appel(AVOCAT, 'point_du_jour')
        self.assertEqual(str(refus.exception), 'ot56121_quota')

    def test_OT4_arguments_controles_par_le_schema(self):
        with self.assertRaises(Stop) as refus:
            self.appel(AVOCAT, 'lister_dossiers', {'limite': 'tout', 'inconnu': 1})
        self.assertEqual(str(refus.exception), 'ot56121_arguments_invalides')

    def test_metarecherche_refuse_une_donnee_de_dossier_sans_reseau(self):
        with self.assertRaises(Stop) as refus:
            self.appel(AVOCAT, 'metarecherche', {'requete': 'jurisprudence DOS-001 Client DEMO'})
        self.assertEqual(str(refus.exception), 'ot56121_requete_dossier')
        out = self.appel(AVOCAT, 'metarecherche', {'requete': 'délai de prescription biennale'})   # désactivée par défaut : aucune tentative
        self.assertFalse(out['ok'])


class Plan(Base):
    def setUp(self):
        super().setUp()
        p = patch.object(asst, 'FABRIQUE_MODELE', lambda desk, dossier: self.modele)
        p.start()
        self.addCleanup(p.stop)

    def test_OT3_instruction_en_plusieurs_etapes_lire_preparer_proposer(self):
        self.modele = FauxModele(
            {'explication': 'Je lis le dossier et l’agenda, puis je prépare.', 'etapes': [
                {'outil': 'fiche_dossier', 'arguments': {'dossier': 'DOS-001'}, 'pourquoi': 'Contexte'},
                {'outil': 'echeances', 'arguments': {'jours': 14}, 'pourquoi': 'Dates'},
                {'outil': 'preparer_briefing', 'arguments': {}},
                {'outil': 'inscrire_agenda', 'arguments': {'titre': 'à fixer', 'debut': 'à fixer'}},
                {'outil': 'supprimer_tout', 'arguments': {}}]},                    # outil inconnu : écarté
            {'etapes': [{'outil': 'preparer_briefing', 'arguments': {}},
                        {'outil': 'inscrire_agenda', 'arguments': {'titre': 'Point DURAND', 'debut': demain_10h(), 'dossier': 'DOS-001'}}]})
        plan = asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Fais le point du dossier et propose un rendez-vous demain', 'DOS-001', '/agent-courriel', self.auth)
        self.assertEqual([e['outil'] for e in plan['etapes']], ['fiche_dossier', 'echeances', 'preparer_briefing', 'inscrire_agenda'])
        self.assertEqual([e['niveau'] for e in plan['etapes']], ['lire', 'lire', 'preparer', 'agir'])
        self.assertTrue(all(e['etat'] == 'a_faire' for e in plan['etapes']))       # plan affiché : rien n'est exécuté
        self.assertEqual(self.journal(), [])
        schema = self.modele.demandes[0]['schema']
        self.assertIn('inscrire_agenda', schema['properties']['etapes']['items']['properties']['outil']['enum'])
        self.assertEqual(schema['properties']['etapes']['maxItems'], ot.PLAFOND_ETAPES)
        etats = []
        while True:
            r = asst.etape(self.d, AVOCAT[0], AVOCAT[1], plan['id'], '/agent-courriel', self.auth)
            if r['etape'] is None:
                break
            etats.append((r['etape']['outil'], r['etape']['etat']))
        self.assertEqual(etats, [('fiche_dossier', 'fait'), ('echeances', 'fait'), ('preparer_briefing', 'propose'), ('inscrire_agenda', 'propose')])
        revision = self.modele.demandes[1]
        self.assertIn('résultats sont joints', revision['messages'][0]['content'])
        charge = json.loads(revision['messages'][1]['content'])
        self.assertEqual([x['outil'] for x in charge['resultats_des_lectures']], ['fiche_dossier', 'echeances'])
        self.assertNotIn('fiche_dossier', revision['schema']['properties']['etapes']['items']['properties']['outil']['enum'])
        self.assertEqual(self.evenements(), [])                                  # l'action reste une proposition
        props = {p['outil']: p for p in ot.propositions(self.d, *AVOCAT)}
        self.assertEqual(props['inscrire_agenda']['etat'], 'a_confirmer')
        self.assertEqual(props['preparer_briefing']['etat'], 'a_relire')
        self.assertEqual({r[6] for r in self.journal()}, {plan['id']})
        self.assertEqual(asst.plan(self.d, AVOCAT[0], AVOCAT[1], plan['id'])['etat'], 'termine')

    def test_OT3_arret_entre_deux_etapes_et_plafond(self):
        self.modele = FauxModele({'etapes': [{'outil': 'point_du_jour', 'arguments': {}}] * 12})
        plan = asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Fais le point', '', '/agent-courriel', self.auth)
        self.assertEqual(len(plan['etapes']), ot.PLAFOND_ETAPES)                # plafond d'appels par instruction
        asst.etape(self.d, AVOCAT[0], AVOCAT[1], plan['id'])
        arret = asst.arreter(self.d, AVOCAT[0], AVOCAT[1], plan['id'])
        self.assertEqual(arret['plan']['etat'], 'arrete')
        self.assertEqual([e['etat'] for e in arret['plan']['etapes']][:2], ['fait', 'arrete'])
        with self.assertRaises(Stop) as refus:
            asst.etape(self.d, AVOCAT[0], AVOCAT[1], plan['id'])
        self.assertEqual(str(refus.exception), 'ot56121_plan_arrete')
        self.assertEqual(len(self.journal('point_du_jour')), 1)

    def test_OT3_outils_offerts_selon_les_droits_et_plan_d_un_autre_compte_invisible(self):
        self.modele = FauxModele({'etapes': [{'outil': 'emettre_facture', 'arguments': {'dossier': 'DOS-001'}}, {'outil': 'lister_dossiers', 'arguments': {}}]})
        plan = asst.planifier(self.d, ASSISTANT[0], ASSISTANT[1], 'Émets la facture du dossier', '', '/agent-courriel', self.auth)
        self.assertNotIn('emettre_facture', self.modele.demandes[0]['schema']['properties']['etapes']['items']['properties']['outil']['enum'])
        self.assertEqual([e['outil'] for e in plan['etapes']], ['lister_dossiers'])
        with self.assertRaises(Stop):
            asst.plan(self.d, AVOCAT[0], AVOCAT[1], plan['id'])
        with self.assertRaises(Stop) as refus:                                   # dossier réservé : aucun plan
            asst.planifier(self.d, AVOCAT[0], AVOCAT[1], 'Fais le point', 'DOS-002', '/agent-courriel', self.auth)
        self.assertEqual(str(refus.exception), 'dossier_introuvable_ou_non_accessible')


# ================================================================================================ client MCP de test
import test_v5648 as t48   # noqa: E402
import test_v5675 as t75   # noqa: E402


class ClientMcp(t75.Base):
    def setUp(self):
        super().setUp()
        self.enable()

    def compte(self, ident, role):
        admin = self.admin_cookie()
        r = self.api('m5636/comptes/ajouter', {'ident': ident, 'name': 'Compte fictif', 'role': role, 'password': 'provisoire-fictif-1'}, admin)
        self.assertTrue(r['status'].startswith('200'), r['body'])
        return t48.CabinetAccounts.first_login(self, ident, 'provisoire-fictif-1')

    def noms(self, access):
        r = self.rpc(access, 'tools/list')
        self.assertEqual(r['status'], '200 OK', r['body'])
        return {t['name']: t for t in json.loads(r['body'])['result']['tools']}

    def test_tools_list_filtre_par_role_et_tools_call_journalise(self):
        _c, tok = self.tokens()
        admin = self.noms(tok['access_token'])
        self.assertTrue({t[0] for t in cl.TOOLS} <= set(admin))
        self.assertEqual(admin['inscrire_agenda']['_meta']['axiorhub/niveau'], 'agir')
        self.assertTrue(admin['lister_dossiers']['annotations']['readOnlyHint'])
        _c, tok_as = self.tokens(self.compte('martin@example.test', 'assistant'))
        assistant = self.noms(tok_as['access_token'])
        self.assertIn('lister_dossiers', assistant)
        for interdit in ('preparer_brouillon', 'emettre_facture', 'envoyer_courriel', 'proposer_facture'):
            self.assertNotIn(interdit, assistant)
        res, texte = self.tool(tok['access_token'], 'inscrire_agenda', {'titre': 'Rendez-vous fictif', 'debut': demain_10h(), 'dossier': 'DOS-001'})
        self.assertFalse(res['isError'], texte)
        self.assertIn('proposition', json.loads(texte))
        res, texte = self.tool(tok_as['access_token'], 'emettre_facture', {'dossier': 'DOS-001'})
        self.assertTrue(res['isError'])
        self.assertIn('ot56121_droit_manquant', texte)
        d = Desk(json.loads(Path(self.config).read_text(encoding='utf-8')))
        self.addCleanup(d.db.close)
        lignes = [tuple(r) for r in d.db.execute("SELECT canal,outil,niveau,ok FROM outils56121_journal ORDER BY id")]
        self.assertIn(('mcp', 'inscrire_agenda', 'agir', 1), lignes)
        self.assertIn(('mcp', 'emettre_facture', 'agir', 0), lignes)
        from agent import agenda5634
        agenda5634.schema(d)
        self.assertEqual(d.db.execute("SELECT COUNT(*) FROM agenda5634").fetchone()[0], 0)   # MCP : une proposition, jamais l'action
        appels = cl.connect(str(self.state))
        self.addCleanup(appels.close)
        self.assertEqual([tuple(r) for r in appels.execute("SELECT outil, ok FROM claude5675_appels WHERE outil IN ('inscrire_agenda','emettre_facture') ORDER BY id")],
                         [('inscrire_agenda', 1), ('emettre_facture', 0)])


class Page(t48.Base):
    def test_page_et_routes(self):
        cookie = self.admin_cookie()
        page = self.request('/agents-ia', cookie=cookie)
        self.assertTrue(page['status'].startswith('200'), page['body'][:300])
        for texte in ('Agents et outils de l’IA', 'Donner une instruction', 'Propositions à valider', 'Agents prêts à l’emploi', 'Décrivez ce que l’agent doit faire'):
            self.assertIn(texte, page['body'])
        r = self.call('/api440/m56121/outils/confirmer', 'POST', {'proposition': 'pr-inconnue'}, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})
        self.assertTrue(r['status'].startswith('403'), r)                        # sans le geste explicite de l'interface : refus
        r = self.call('/api440/m56121/outils/catalogue', 'GET', None, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})
        self.assertTrue(r['status'].startswith('200'), r)


if __name__ == '__main__':
    unittest.main()

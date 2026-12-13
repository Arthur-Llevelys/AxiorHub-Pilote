"""5.6.121 (lot RG) : registre RGPD vu depuis le dossier ; demandes des personnes suivies jusqu'à la réponse validée ; effacement proposé,
jamais exécuté sans l'administrateur.

Données fictives (DOS-001, Paul DURAND, ZORVAL) ; dates relatives au jour du cabinet ; aucun réseau.
"""
from datetime import date, timedelta
import io
import json
import socket
import unittest
from unittest.mock import patch
import uuid

from agent import personnes56113 as P, registre_rgpd56121 as R
from agent.common import Stop
from agent.desk import Desk
from dates_relatives import jour
import test_agent as fx

PREFIX = '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
_vrai_getaddrinfo = socket.getaddrinfo


def _getaddrinfo(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('résolution de nom interdite dans ces essais : ' + str(hote))
    return _vrai_getaddrinfo(hote, *a, **k)


def cle():
    return uuid.uuid4().hex


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket, 'getaddrinfo', _getaddrinfo)
        p.start()
        self.addCleanup(p.stop)
        R._PRETS.clear()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}
        self.aujourdhui = R.aujourdhui(self.d)

    def semer(self):
        db = self.d.db
        for i in range(2):
            db.execute('INSERT INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)',
                       ('k%d' % i, 'done', 'DOS-001', 'Courrier de Paul DURAND %d' % i, 'paul.durand@example.test', jour(-20).isoformat(), jour(-20).isoformat()))
        db.execute("INSERT INTO notes56113(auteur,dossier,titre,texte,revision,partage,etat_memoire,cree,modifie,modifie_par) VALUES(?,?,?,?,1,0,'',?,?,?)",
                   ('cabinet', 'DOS-001', 'Note ZORVAL', 'Appel de Paul DURAND', jour(-15).isoformat(), jour(-15).isoformat(), 'cabinet'))
        db.execute("INSERT OR REPLACE INTO matter_portfolio(matter,state,manual_state,pinned,last_external_activity,last_mail_activity,last_document_activity,next_event,open_tasks,reasons,updated) "
                   "VALUES(?,?,'',0,'',?,'','',0,'[]',?)", ('DOS-001', 'ouvert', jour(-20).isoformat(), jour(-30).isoformat()))
        from agent.releve56121 import ensure_schema
        ensure_schema(self.d)
        db.execute("INSERT INTO releves56121(at,nature,compte,dossiers,fournisseur,modele,finalite,texte) VALUES(?,?,?,?,?,?,?,?)",
                   (jour(-5).isoformat() + 'T10:00:00+00:00', 'envoi', 'cabinet', json.dumps(['DOS-001']), 'openai', 'modele-fictif', 'redaction', '[PERSONNE_1]'))
        db.execute("INSERT INTO releves56121(at,nature,compte,dossiers,fournisseur,modele,finalite,texte) VALUES(?,?,?,?,?,?,?,?)",
                   (jour(-4).isoformat() + 'T10:00:00+00:00', 'envoi', 'cabinet', json.dumps(['DOS-999']), 'anthropic', 'autre', 'redaction', 'x'))
        from agent import sorties56113 as S
        S.ensure_schema(self.d)
        db.execute("INSERT INTO sorties56113(at,service,hote,fonction,dossiers,volume,pseudonymise,decision) VALUES(?,?,?,?,?,?,?,?)",
                   (jour(-3).isoformat(), 'ordalie', 'ordalie.com', 'recherche', 'DOS-001', 100, 1, 'admis'))
        db.commit()

    def inscrire(self, type_='acces', recue=-3, acteur=AVOCAT, **extra):
        return R.inscrire(self.d, *acteur, {'cle': cle(), 'type': type_, 'recue_le': jour(recue).isoformat(), 'reference': 'Demande DRP fictive',
                                            'canal': 'courriel', **extra})

    def api(self, route, data=None, acteur=ADMIN, args=None, csrf='test-csrf'):
        methode = 'GET' if data is None else 'POST'
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
        out = R.api(env, self.d, self.auth, PREFIX, R.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body'])
        return out


# ---------------------------------------------------------------------------------------------------- registre du dossier
class Registre(Base):
    def test_RG01_registre_d_un_dossier_fictif(self):
        self.semer()
        r = R.registre_dossier(self.d, *AVOCAT, 'DOS-001')
        self.assertEqual(r['categories']['courriels']['nombre'], 2)
        self.assertEqual(r['categories']['notes']['nombre'], 1)
        self.assertNotIn('Paul DURAND', json.dumps(r['categories']))          # nombres seulement, jamais le contenu
        c = r['conservation']
        self.assertEqual(c['derniere_activite'], jour(-20).isoformat())
        self.assertEqual(c['echeance'], (jour(-20) + timedelta(days=5 * 365)).isoformat())
        self.assertFalse(c['echeance_depassee'])
        self.assertIn('Aucune suppression automatique', c['suppression'])
        self.assertEqual([x['fournisseur'] for x in r['destinataires']['ia']], ['openai'])   # l'envoi d'un autre dossier n'apparaît pas
        self.assertEqual([x['service'] for x in r['destinataires']['services']], ['ordalie'])
        self.assertTrue(r['bases']['proposee'])
        self.assertEqual(r['bases']['bases'], list(R.BASES_PROPOSEES))
        html = R.registre_html(self.d, PREFIX, *AVOCAT, {'dossier': 'DOS-001'})
        for attendu in ('data-rg121-cat="courriels"', 'data-rg121-ia="openai"', 'Bases proposées, à valider par l’avocat', 'art. 6, paragraphe 1, b du RGPD',
                        'Données et conservation', 'data-rg121-echeance'):
            self.assertIn(attendu, html)
        with self.assertRaises(Stop) as ctx:
            R.registre_dossier(self.d, *ASSISTANT, 'DOS-001')
        self.assertEqual(str(ctx.exception), 'rgpd56121_role')
        with self.assertRaises(Stop) as ctx:
            R.registre_dossier(self.d, *AVOCAT, 'DOS-INCONNU')
        self.assertEqual(str(ctx.exception), 'rgpd56121_dossier_introuvable')
        bloc = R.bloc_dossier(self.d, PREFIX, {'id': 'DOS-001'}, AVOCAT)
        self.assertIn('/registre-rgpd?dossier=DOS-001', bloc)
        self.assertEqual(R.bloc_dossier(self.d, PREFIX, {'id': 'DOS-001'}, ASSISTANT), '')

    def test_RG02_bases_legales_validees_par_une_personne(self):
        out = R.regler_bases(self.d, *AVOCAT, {'cle': cle(), 'version': 0, 'dossier': 'DOS-001', 'bases': {'contrat': True}, 'sensibles': True})
        self.assertEqual(out['bases'], ['contrat', 'droits_en_justice'])        # données sensibles : art. 9, paragraphe 2, f ajouté
        self.assertEqual(out['validee_par'], AVOCAT[0])
        with self.assertRaises(Stop) as ctx:
            R.regler_bases(self.d, *AVOCAT, {'cle': cle(), 'version': 0, 'dossier': 'DOS-001', 'bases': {'contrat': True}})
        self.assertEqual(str(ctx.exception), 'rgpd56121_version_perimee')
        with self.assertRaises(Stop) as ctx:
            R.regler_bases(self.d, 'ia', 'avocat', {'cle': cle(), 'version': 1, 'dossier': 'DOS-001', 'bases': {'contrat': True}})
        self.assertEqual(str(ctx.exception), 'rgpd56121_humain_requis')
        with self.assertRaises(Stop) as ctx:
            R.regler_bases(self.d, *AVOCAT, {'cle': cle(), 'version': 1, 'dossier': 'DOS-001', 'bases': {}})
        self.assertEqual(ctx.exception.champs, {'bases': 'Choisissez au moins une base légale.'})

    def test_RG03_tables_declarees_a_l_export(self):
        from agent import export5688 as EX
        R.ensure_schema(self.d)
        self.assertIn('registre_rgpd56121', EX.MODULES_DECLARANTS)
        bilan = EX.perimetre(self.d.db, EX.tables_exportees(), {})
        self.assertFalse([t for t in bilan['non_couvertes'] if t.startswith('rgpd_')])


# ---------------------------------------------------------------------------------------------------- demandes des personnes
class Demandes(Base):
    def test_RG04_delai_d_un_mois_et_calcul_des_mois(self):
        self.assertEqual(R.ajouter_mois(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(R.ajouter_mois(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(R.ajouter_mois(date(2027, 11, 15), 3), date(2028, 2, 15))
        d = self.inscrire(recue=-3)
        self.assertEqual(d['echeance'], R.ajouter_mois(jour(-3), 1).isoformat())
        self.assertTrue(d['numero'].startswith('DRP-%d-' % self.aujourdhui.year))
        self.assertEqual(d['etape'], 'recue')
        self.assertTrue(d['prolongation_possible'])
        with self.assertRaises(Stop) as ctx:
            self.inscrire(recue=3)
        self.assertIn('futur', ctx.exception.champs['recue_le'])
        with self.assertRaises(Stop):
            self.inscrire(acteur=ASSISTANT)
        ancienne = self.inscrire(recue=-40)
        self.assertTrue(ancienne['en_retard'])
        self.assertFalse(ancienne['prolongation_possible'])
        self.assertTrue(any(ancienne['numero'] in x and 'dépassée' in x for x in R.a_faire(self.d)))
        with self.assertRaises(Stop) as ctx:
            R.prolonger(self.d, *AVOCAT, {'cle': cle(), 'version': 1, 'id': ancienne['id'], 'motif': 'Complexité', 'informee_le': jour(0).isoformat()})
        self.assertEqual(str(ctx.exception), 'rgpd56121_prolongation_tardive')

    def test_RG05_prolongation_de_deux_mois_signalee_et_motivee(self):
        d = self.inscrire(recue=-5)
        with self.assertRaises(Stop) as ctx:
            R.prolonger(self.d, *AVOCAT, {'cle': cle(), 'version': 1, 'id': d['id'], 'motif': '', 'informee_le': jour(0).isoformat()})
        self.assertIn('motif', ctx.exception.champs)
        out = R.prolonger(self.d, *AVOCAT, {'cle': cle(), 'version': 1, 'id': d['id'], 'motif': 'Nombre de demandes', 'informee_le': jour(0).isoformat()})
        self.assertEqual(out['limite'], R.ajouter_mois(jour(-5), 3).isoformat())
        self.assertTrue(out['prolongee'])
        with self.assertRaises(Stop) as ctx:
            R.prolonger(self.d, *AVOCAT, {'cle': cle(), 'version': 2, 'id': d['id'], 'motif': 'x', 'informee_le': jour(0).isoformat()})
        self.assertEqual(str(ctx.exception), 'rgpd56121_deja_prolongee')
        html = R.demande_html(self.d, PREFIX, *AVOCAT, d['id'])
        self.assertIn('data-rg121-prolongee', html)
        self.assertIn('Art. 12, paragraphe 3 du RGPD', html)

    def test_RG06_demande_d_acces_suivie_jusqu_a_la_reponse_validee(self):
        d = self.inscrire('acces', recue=-2, dossier='DOS-001')
        self.assertEqual(d['dossier'], 'DOS-001')
        d = R.preparer_reponse(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id']})
        self.assertEqual(d['etape'], 'preparee')
        self.assertIn(d['numero'], d['reponse'])
        self.assertIn('[À compléter par l’avocat', d['reponse'])
        texte = d['reponse'].replace('[À compléter par l’avocat : éléments non communiqués (secret professionnel, droits de tiers) et motif.]', 'Aucun élément retenu.')
        d = R.preparer_reponse(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'reponse': texte})
        # l'IA ou un assistant ne valident pas ; une empreinte périmée est refusée
        with self.assertRaises(Stop) as ctx:
            R.valider_reponse(self.d, 'ia', 'avocat', {'cle': cle(), 'version': d['version'], 'id': d['id'], 'empreinte': R._sha(texte)})
        self.assertEqual(str(ctx.exception), 'rgpd56121_humain_requis')
        with self.assertRaises(Stop):
            R.valider_reponse(self.d, *ASSISTANT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'empreinte': R._sha(texte)})
        with self.assertRaises(Stop) as ctx:
            R.valider_reponse(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'empreinte': R._sha('autre')})
        self.assertEqual(str(ctx.exception), 'rgpd56121_reponse_modifiee')
        with self.assertRaises(Stop) as ctx:
            R.noter_envoi(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'repondue_le': jour(0).isoformat()})
        self.assertEqual(str(ctx.exception), 'rgpd56121_reponse_non_validee')
        d = R.valider_reponse(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'empreinte': R._sha(texte)})
        self.assertEqual((d['etape'], d['reponse_validee_par']), ('validee', AVOCAT[0]))
        with self.assertRaises(Stop) as ctx:
            R.preparer_reponse(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'reponse': 'autre'})
        self.assertEqual(str(ctx.exception), 'rgpd56121_reponse_validee')
        k = cle()
        d = R.noter_envoi(self.d, *AVOCAT, {'cle': k, 'version': d['version'], 'id': d['id'], 'repondue_le': jour(0).isoformat()})
        self.assertEqual(d['etape'], 'repondue')
        self.assertFalse(d['ouverte'])
        self.assertEqual(R.noter_envoi(self.d, *AVOCAT, {'cle': k, 'version': d['version'] - 1, 'id': d['id'], 'repondue_le': jour(0).isoformat()})['id'], d['id'])
        actions = [x['action'] for x in R.journal(self.d, d['id'])]
        self.assertEqual(actions, ['reception', 'reponse_preparee', 'reponse_preparee', 'reponse_validee', 'reponse_envoyee'])
        audit = json.dumps([dict(r) for r in self.d.db.execute("SELECT * FROM audit WHERE action LIKE 'rgpd56121_%'")])
        self.assertNotIn('Aucun élément retenu', audit)                           # journal sans contenu
        self.assertIn('data-rg121-envoyee', R.demande_html(self.d, PREFIX, *AVOCAT, d['id']))

    def test_RG07_export_des_donnees_de_la_personne_par_l_administrateur(self):
        self.semer()
        d = self.inscrire('acces')
        with self.assertRaises(Stop) as ctx:
            R.exporter(self.d, *AVOCAT, {'cle': cle(), 'version': 1, 'id': d['id'], 'termes': 'Paul DURAND'})
        self.assertEqual(str(ctx.exception), 'rgpd56121_role_admin')
        out = self.api('exporter', {'cle': cle(), 'version': 1, 'id': d['id'], 'termes': 'Paul DURAND'})
        self.assertEqual(out['status'][:3], '200', out['json'])
        self.assertTrue(out['json']['url'].startswith(PREFIX + '/api440/m56113/personnes/telecharger?id='))
        self.assertTrue(R.demande(self.d, d['id'])['export_id'])
        corps, _nom = P.telecharger(self.d, out['json']['export']['id'])
        self.assertTrue(corps.startswith(b'PK'))
        for table in R.TABLES:                                                   # les termes cherchés ne sont gardés nulle part ici
            self.assertNotIn('Paul DURAND', json.dumps([dict(r) for r in self.d.db.execute('SELECT * FROM %s' % table)]))
        refus = self.api('exporter', {'cle': cle(), 'version': 2, 'id': d['id'], 'termes': ''})
        self.assertEqual(refus['json']['error'], 'termes_requis')
        self.assertIn('terme', refus['json']['message'])


# ---------------------------------------------------------------------------------------------------- effacement : proposition seulement
class Effacement(Base):
    def test_RG08_effacement_propose_jamais_execute_sans_l_administrateur(self):
        self.semer()
        avant = self.d.db.execute("SELECT COUNT(*) FROM work_items WHERE subject LIKE '%Paul DURAND%'").fetchone()[0]
        d = self.inscrire('effacement', dossier='DOS-001')
        d = R.proposer_effacement_ia(self.d, d['id'], 'La personne demande l’effacement.')
        self.assertEqual((d['mesure'], d['mesure_proposee_par']), ('proposee', 'IA (proposition)'))
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM work_items WHERE subject LIKE '%Paul DURAND%'").fetchone()[0], avant)
        # ni un avocat, ni l'IA ne décident ; rien n'est relié tant que rien n'est accepté
        with self.assertRaises(Stop) as ctx:
            R.decider(self.d, *AVOCAT, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'decision': 'acceptee'})
        self.assertEqual(str(ctx.exception), 'rgpd56121_role_admin')
        with self.assertRaises(Stop) as ctx:
            R.decider(self.d, 'ia', 'administrateur', {'cle': cle(), 'version': d['version'], 'id': d['id'], 'decision': 'acceptee'})
        self.assertEqual(str(ctx.exception), 'rgpd56121_humain_requis')
        self.assertEqual(self.api('decider', {'cle': cle(), 'version': d['version'], 'id': d['id'], 'decision': 'acceptee'}, acteur=AVOCAT)['status'][:3], '403')
        with self.assertRaises(Stop) as ctx:
            R.noter_execution(self.d, *ADMIN, {'cle': cle(), 'version': d['version'], 'id': d['id']})
        self.assertEqual(str(ctx.exception), 'rgpd56121_mesure_non_acceptee')
        with self.assertRaises(Stop) as ctx:
            R.decider(self.d, *ADMIN, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'decision': 'refusee'})
        self.assertEqual(str(ctx.exception), 'rgpd56121_motif_requis')
        d = R.decider(self.d, *ADMIN, {'cle': cle(), 'version': d['version'], 'id': d['id'], 'decision': 'acceptee'})
        self.assertEqual(d['mesure'], 'acceptee')
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM work_items WHERE subject LIKE '%Paul DURAND%'").fetchone()[0], avant)   # accepter n'efface rien
        with self.assertRaises(Stop) as ctx:
            R.noter_execution(self.d, *ADMIN, {'cle': cle(), 'version': d['version'], 'id': d['id']})
        self.assertEqual(str(ctx.exception), 'rgpd56121_execution_introuvable')
        # geste de l'administrateur dans « Données d'une personne » : aperçu, puis confirmation
        ap = P.apercu(self.d, ADMIN, {'action': 'anonymiser', 'termes': 'Paul DURAND', 'modules': sorted({P.module_de('work_items'), P.module_de('notes56113')})})
        P.executer(self.d, ADMIN, {'action': 'anonymiser', 'termes': 'Paul DURAND', 'jeton': ap['jeton'], 'confirmation': 'ANONYMISER', 'irreversible': True,
                                   'conservation_lue': True})
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM work_items WHERE subject LIKE '%Paul DURAND%'").fetchone()[0], 0)
        d = R.noter_execution(self.d, *ADMIN, {'cle': cle(), 'version': d['version'], 'id': d['id']})
        self.assertEqual(d['mesure'], 'executee')
        self.assertTrue(d['mesure_journal'])
        self.assertEqual([x['action'] for x in R.journal(self.d, d['id'])], ['reception', 'effacement_propose', 'decision', 'effacement_execute'])
        self.assertEqual(R.journal(self.d, d['id'])[1]['par'], 'ia')

    def test_RG09_effacement_seulement_pour_une_demande_d_effacement_et_opposition_decidee(self):
        d = self.inscrire('acces')
        with self.assertRaises(Stop) as ctx:
            R.proposer_effacement_ia(self.d, d['id'])
        self.assertEqual(str(ctx.exception), 'rgpd56121_mesure_impossible')
        o = self.inscrire('opposition')
        o = R.decider(self.d, *ADMIN, {'cle': cle(), 'version': o['version'], 'id': o['id'], 'decision': 'refusee',
                                        'motif': R.REFUS_EFFACEMENT[1]})
        self.assertEqual(o['mesure'], 'refusee')
        self.assertIn('Opposition refusée', R.demande_html(self.d, PREFIX, *ADMIN, o['id']))


# ---------------------------------------------------------------------------------------------------- routes et écrans
class Routes(Base):
    def test_RG10_routes_droits_csrf_et_pages(self):
        self.assertTrue(R.allowed('avocat', 'POST', R.PREFIXE + 'inscrire'))
        self.assertFalse(R.allowed('avocat', 'POST', R.PREFIXE + 'decider'))
        self.assertTrue(R.allowed('administrateur', 'POST', R.PREFIXE + 'execution'))
        self.assertFalse(R.allowed('assistant', 'GET', R.PREFIXE + 'demandes'))
        refus = self.api('inscrire', {'cle': cle(), 'type': 'acces', 'recue_le': jour(0).isoformat(), 'reference': 'x'}, csrf='mauvais')
        self.assertEqual(refus['status'][:3], '403')
        out = self.api('inscrire', {'cle': cle(), 'type': 'acces', 'recue_le': jour(0).isoformat(), 'reference': 'Réf. fictive'}, acteur=AVOCAT)
        self.assertEqual(out['status'][:3], '200', out['json'])
        champs = self.api('inscrire', {'cle': cle(), 'type': '', 'recue_le': 'demain', 'reference': ''}, acteur=AVOCAT)
        self.assertEqual(champs['status'][:3], '422')
        self.assertEqual(set(champs['json']['champs']), {'type', 'recue_le', 'reference'})
        liste = self.api('demandes', acteur=AVOCAT)
        self.assertEqual(len(liste['json']['demandes']), 1)
        self.assertEqual(self.api('inconnue', {}, acteur=AVOCAT)['status'][:3], '404')
        conflit = self.api('reponse', {'cle': cle(), 'version': 9, 'id': out['json']['id']}, acteur=AVOCAT)
        self.assertEqual(conflit['status'][:3], '409')
        page = R.demandes_html(self.d, PREFIX, *AVOCAT, {})
        self.assertIn('data-d97-api="m56121/rgpd/inscrire"', page)
        self.assertIn(out['json']['numero'], page)
        self.assertNotIn('data-rg121-aucune', page)
        fiche = R.demande_html(self.d, PREFIX, *AVOCAT, out['json']['id'])
        self.assertIn('Enregistrer la réponse préparée', fiche)
        self.assertNotIn('Préparer l’export', fiche)                                  # export : administrateur seulement
        self.assertIn('Préparer l’export', R.demande_html(self.d, PREFIX, *ADMIN, out['json']['id']))
        carte = R.carte_html(self.d, PREFIX)                                           # carte de « Données et conservation »
        self.assertIn('data-rg121-ouvertes="1"', carte)
        from agent.donnees_extensions56113 import cartes_admin_html
        self.assertIn('id="rg121-carte"', cartes_admin_html(self.d, PREFIX))


if __name__ == '__main__':
    unittest.main()

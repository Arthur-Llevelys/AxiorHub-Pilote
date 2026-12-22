"""5.6.129 (lot B, étape 1) : registre des comptes de messagerie et migration du compte historique (matrice M1 du dossier technique :
migration répétée et restauration, aucune perte ni duplication) ; préférences de rédaction plein écran (B3).

Base temporaire réelle, compte fictif (cabinet@example.test sur mail.example.test) ; aucun réseau.
"""
import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import comptes56129 as CP
from agent.common import Stop
from agent.desk import Desk
from agent.messages5697 import compte_de
import test_agent as fx


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.c['mail']['own_addresses'] = ['cabinet@example.test', 'accueil@example.test']
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        CP._ECHECS_AUTOMATIQUES.clear()
        # tables de messagerie déjà remplies (fictives) : la migration ne doit pas les toucher
        self.d.db.execute("INSERT INTO settings VALUES ('fictif:reglage', '\"valeur\"')")
        self.d.db.commit()

    def registre(self):
        return [tuple(r) for r in self.d.db.execute('SELECT id, historique, defaut FROM comptes56129')]


class Migration(Base):
    def test_M1_essai_a_blanc_n_ecrit_rien(self):
        avant = [r[0] for r in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        p = CP.plan(self.d)
        self.assertEqual(p['compte']['id'], 'cabinet@example.test@mail.example.test')
        self.assertEqual([i['adresse'] for i in p['identites']], ['cabinet@example.test', 'accueil@example.test'])
        self.assertEqual(p['identites'][1]['statut'], 'a_confirmer')
        self.assertIn('settings', p['inventaire'])
        self.assertEqual([r[0] for r in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'")], avant)
        self.assertEqual(CP.etat(self.d), 'absent')

    def test_M1_identifiant_historique_exactement_conserve(self):
        r = CP.migrer(self.d, 'admin')
        self.assertEqual(r['compte'], compte_de(self.f.c['mail']))
        self.assertEqual(self.registre(), [(compte_de(self.f.c['mail']), 1, 1)])
        self.assertIs(CP.config_compte(self.d, r['compte']), self.f.c['mail'])   # la configuration reste celle de la messagerie, lue telle quelle
        ids = CP.identites(self.d, r['compte'])
        self.assertEqual([(i['adresse'], i['defaut'], i['statut']) for i in ids],
                         [('cabinet@example.test', 1, 'confirmee'), ('accueil@example.test', 0, 'a_confirmer')])
        self.assertEqual(ids[0]['signature_texte'], 'Maître Exemple')

    def test_M1_tables_de_messagerie_inchangees_et_copie_valide(self):
        avant = CP.inventaire(self.d.db)
        r = CP.migrer(self.d, 'admin')
        self.assertEqual(CP.inventaire(self.d.db), avant)
        copie = Path(self.f.c['state_dir']) / 'comptes56129' / r['copie_de_securite']
        c = sqlite3.connect(copie)
        try:
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute("SELECT value FROM settings WHERE key='fictif:reglage'").fetchone()[0], '"valeur"')
        finally:
            c.close()

    def test_M1_migration_repetee_sans_duplication(self):
        CP.migrer(self.d, 'admin')
        CP.migrer(self.d, 'admin')
        CP.comptes(self.d)
        self.assertEqual(len(self.registre()), 1)
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM identites56129').fetchone()[0], 2)

    def test_M1_retour_arriere_puis_aucune_migration_automatique(self):
        CP.migrer(self.d, 'admin')
        avant = CP.inventaire(self.d.db)
        CP.revenir(self.d, 'admin')
        self.assertEqual(self.registre(), [])
        self.assertEqual(CP.inventaire(self.d.db), avant)
        self.assertEqual(CP.comptes(self.d), [])          # pas de réinscription silencieuse
        self.assertEqual(CP.etat(self.d), 'retour')
        CP.migrer(self.d, 'admin')                         # un nouveau geste la relance
        self.assertEqual(len(self.registre()), 1)
        self.assertEqual([j['action'] for j in CP.journal(self.d)], ['migration', 'retour', 'migration'])

    def test_M1_retour_refuse_si_un_compte_a_ete_ajoute(self):
        CP.migrer(self.d, 'admin')
        self.d.db.execute("INSERT INTO comptes56129(id, libelle, config, historique, cree_le, modifie_le) VALUES('autre@imap.example.test', 'Autre', '{}', 0, 'x', 'x')")
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'comptes_ajoutes'):
            CP.revenir(self.d, 'admin')
        self.assertEqual(len(self.registre()), 2)

    def test_M1_premiere_lecture_inscrit_le_compte(self):
        self.assertEqual([c['id'] for c in CP.comptes(self.d)], [compte_de(self.f.c['mail'])])
        self.assertEqual(CP.journal(self.d)[0]['action'], 'migration_automatique')

    def test_M1_inventaire_different_annule_tout(self):
        vrai = CP.inventaire
        appels = []

        def inventaire(db):
            appels.append(1)
            out = vrai(db)
            if len(appels) == 2:
                out['settings'] = {'lignes': -1, 'empreinte': 'x'}
            return out
        with patch.object(CP, 'inventaire', side_effect=inventaire):
            with self.assertRaisesRegex(Stop, 'migration_incoherente'):
                CP.migrer(self.d, 'admin')
        self.assertEqual(self.registre(), [])
        self.assertEqual(CP.etat(self.d), 'absent')

    def test_M1_copie_de_securite_en_echec_avant_toute_ecriture(self):
        with patch('agent.sauvegarde5688.copie_sqlite', return_value=False):
            with self.assertRaisesRegex(Stop, 'sauvegarde_migration_invalide'):
                CP.migrer(self.d, 'admin')
            self.assertEqual(CP.comptes(self.d), [])
            CP.comptes(self.d)                            # une seule tentative automatique par processus
        self.assertEqual(self.registre(), [])

    def test_M1_messagerie_non_configuree(self):
        self.f.c['mail']['enabled'] = False
        r = CP.migrer(self.d, 'admin')
        self.assertEqual(r['compte'], '')
        self.assertEqual(self.registre(), [])
        self.assertEqual(CP.etat(self.d), 'migre')


class Preferences(Base):
    def test_B3_deux_reglages_independants_par_utilisateur(self):
        self.assertEqual(CP.preferences(self.d, 'avocat1'), {'new_fullscreen': False, 'reply_fullscreen': False})   # comportement de la 5.6.127
        CP.regler_preferences(self.d, 'avocat1', {'new_fullscreen': True})
        self.assertEqual(CP.preferences(self.d, 'avocat1'), {'new_fullscreen': True, 'reply_fullscreen': False})
        self.assertEqual(CP.preferences(self.d, 'avocat2'), {'new_fullscreen': False, 'reply_fullscreen': False})
        for combinaison in ((False, False), (True, False), (False, True), (True, True)):
            p = CP.regler_preferences(self.d, 'avocat1', dict(zip(('new_fullscreen', 'reply_fullscreen'), combinaison)))
            attendu = ['plein_ecran' if x else 'volet' for x in combinaison]
            self.assertEqual([CP.mode_redaction(p, 'new'), CP.mode_redaction(p, 'reply')], attendu)
            self.assertEqual(CP.mode_redaction(p, 'reply_all'), attendu[1])
            self.assertEqual(CP.mode_redaction(p, 'forward'), attendu[1])

    def test_B3_booleens_stricts(self):
        for valeur in ('true', 1, None, 'on', [True]):
            with self.assertRaisesRegex(Stop, 'preference_invalide'):
                CP.regler_preferences(self.d, 'avocat1', {'reply_fullscreen': valeur})
        self.assertEqual(CP.preferences(self.d, 'avocat1')['reply_fullscreen'], False)


class Acces(Base):
    def test_gestes_reserves(self):
        for geste in ('essai', 'migrer', 'revenir', 'ajouter', 'tester', 'suspendre', 'retirer'):
            self.assertTrue(CP.allowed('administrateur', 'POST', CP.PREFIXE + geste))
            for role in ('avocat', 'assistant'):
                self.assertFalse(CP.allowed(role, 'POST', CP.PREFIXE + geste))
            self.assertFalse(CP.allowed('administrateur', 'GET', CP.PREFIXE + geste))
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(CP.allowed(role, 'POST', CP.PREFIXE + 'preferences'))
        self.assertFalse(CP.allowed('lecteur', 'POST', CP.PREFIXE + 'preferences'))

    def test_page_et_export(self):
        html = CP.section_html(self.d, '/api/', 'admin', 'administrateur')
        self.assertIn('cabinet@example.test@mail.example.test', html)
        self.assertIn('Essai à blanc', html)
        self.assertNotIn('Essai à blanc', CP.section_html(self.d, '/api/', 'avocat1', 'avocat'))
        from agent.export5688 import tables_exportees
        self.assertTrue({'comptes56129', 'identites56129', 'migration56129'} <= {t[2] for t in tables_exportees()})
        json.dumps(CP.plan(self.d))   # l'essai à blanc est sérialisable tel quel


FORMULAIRE = {'libelle': 'Administration', 'adresse': 'admin@exemple-cabinet.test', 'nom': 'Secrétariat', 'hote_imap': 'imap.exemple-cabinet.test',
              'port_imap': '993', 'securite_imap': 'ssl', 'mot_de_passe': 'mot-de-passe-fictif-1', 'reception': 'INBOX', 'brouillons': 'Brouillons',
              'envoyes': 'Envoyés', 'hote_smtp': 'smtp.exemple-cabinet.test', 'port_smtp': '587', 'securite_smtp': 'starttls'}


class FauxMoteur:
    """Moteur de relève simulé : note la configuration reçue et la clé qu'il donnerait au message 7 de la réception."""
    vus = []

    def __init__(self, c):
        self.c = c
        if c['mail']['host'] == 'imap.en-panne.test':
            from agent.common import Stop as S
            raise S('imap_serveur_introuvable')

    def run(self):
        from agent.common import digest
        m = self.c['mail']
        FauxMoteur.vus.append(digest('|'.join([m['username'] + '@' + m['host'], m['inbox'], '1', '7'])))
        return {'examined': 1}


class FausseBoite:
    class conn:
        @staticmethod
        def list():
            return 'OK', [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Drafts) "/" "Brouillons"', b'(\\HasNoChildren \\Sent) "/" "Envoy&AOk-s"']

    def close(self):
        pass


class ComptesAjoutes(Base):
    def setUp(self):
        super().setUp()
        FauxMoteur.vus = []

    def ajouter(self, **autres):
        return CP.ajouter(self.d, 'admin', dict(FORMULAIRE, **autres))

    def test_B1_ajout_mot_de_passe_au_coffre_seulement(self):
        r = self.ajouter()
        self.assertEqual(r['compte'], 'admin@exemple-cabinet.test@imap.exemple-cabinet.test')
        ligne = self.d.db.execute('SELECT config FROM comptes56129 WHERE id=?', (r['compte'],)).fetchone()[0]
        self.assertNotIn('mot-de-passe-fictif-1', ligne)
        cfg = json.loads(ligne)
        self.assertEqual(cfg['smtp']['password_file'], cfg['password_file'])
        from agent.common import read_secret
        self.assertEqual(read_secret(cfg['password_file']), 'mot-de-passe-fictif-1')
        self.assertNotIn('mot-de-passe-fictif-1', CP.section_html(self.d, '/api/', 'admin', 'administrateur'))
        self.assertEqual([i['adresse'] for i in CP.identites(self.d, r['compte'])], ['admin@exemple-cabinet.test'])
        self.assertEqual([c['historique'] for c in CP.comptes(self.d)], [1, 0])   # le compte historique a été inscrit d'abord

    def test_B1_controles_de_forme(self):
        for champs, code in (({'adresse': 'pas-une-adresse'}, 'adresse_invalide'), ({'hote_imap': 'https://imap.exemple.test/'}, 'hote_invalide'),
                             ({'port_imap': '70000'}, 'port_invalide'), ({'securite_imap': 'clair'}, 'securite_invalide'),
                             ({'brouillons': 'INBOX'}, 'dossiers_confondus'), ({'mot_de_passe': ''}, 'mot_de_passe_requis')):
            with self.assertRaisesRegex(Stop, code):
                self.ajouter(**champs)
        self.ajouter()
        with self.assertRaisesRegex(Stop, 'compte_existant'):
            self.ajouter()
        with self.assertRaisesRegex(Stop, 'compte_existant'):   # le compte historique ne peut pas être inscrit une seconde fois
            self.ajouter(adresse='cabinet@example.test', utilisateur='cabinet@example.test', hote_imap='mail.example.test')

    def test_B1_trois_comptes_memes_uid_cles_distinctes_et_panne_isolee(self):
        self.ajouter()
        self.ajouter(adresse='associe@autre-cabinet.test', hote_imap='imap.autre-cabinet.test')
        self.ajouter(adresse='panne@en-panne.test', hote_imap='imap.en-panne.test')
        r = CP.relever_comptes_ajoutes(self.d, moteur=FauxMoteur)
        self.assertEqual(r['panne@en-panne.test@imap.en-panne.test'], {'erreur': 'imap_serveur_introuvable'})
        self.assertEqual(len(FauxMoteur.vus), 2)
        self.assertEqual(len(set(FauxMoteur.vus)), 2)               # même UID, même validité : clés différentes par compte
        self.assertEqual(CP.etat_releve(self.d, 'panne@en-panne.test@imap.en-panne.test')['erreur'], 'imap_serveur_introuvable')
        self.assertEqual(CP.etat_releve(self.d, 'admin@exemple-cabinet.test@imap.exemple-cabinet.test')['examines'], 1)

    def test_B1_configuration_du_compte_et_regles_du_cabinet(self):
        ident = self.ajouter()['compte']
        self.f.c['mail']['excluded_domains'] = ['publicite.test']
        c = CP.config_pour(self.d, ident)
        self.assertEqual((c['mail']['host'], c['mail']['drafts'], c['mail']['from_address']), ('imap.exemple-cabinet.test', 'Brouillons', 'admin@exemple-cabinet.test'))
        self.assertEqual(c['mail']['excluded_domains'], ['publicite.test'])        # règles du cabinet reprises
        self.assertIn('cabinet@example.test', c['mail']['own_addresses'])           # jamais de réponse à une adresse du cabinet
        self.assertEqual(self.f.c['mail']['host'], 'mail.example.test')            # la configuration historique n'est pas modifiée
        self.assertIs(CP.config_pour(self.d, CP.compte_historique(self.f.c)), self.d.c)

    def test_B1_suspendu_jamais_releve_puis_reactive(self):
        ident = self.ajouter()['compte']
        CP.suspendre(self.d, 'admin', ident, False)
        self.assertEqual(CP.relever_comptes_ajoutes(self.d, moteur=FauxMoteur), {})
        CP.suspendre(self.d, 'admin', ident, True)
        self.assertEqual(list(CP.relever_comptes_ajoutes(self.d, moteur=FauxMoteur)), [ident])
        with self.assertRaisesRegex(Stop, 'compte_historique'):
            CP.suspendre(self.d, 'admin', CP.compte_historique(self.f.c), False)

    def test_B1_test_de_connexion_sans_ecriture(self):
        ident = self.ajouter(envoyes='Envoy&AOk-s')['compte']
        r = CP.tester(self.d, ident, boite=FausseBoite())
        self.assertTrue(r['ok'])
        self.assertEqual(r['speciaux'], {'drafts': 'Brouillons', 'sent': 'Envoy&AOk-s'})
        r = CP.tester(self.d, self.ajouter(adresse='b@exemple-cabinet.test', envoyes='Archives envoyées')['compte'], boite=FausseBoite())
        self.assertFalse(r['ok'])
        self.assertEqual(r['manquants'], ['Archives envoyées'])

    def test_B1_retrait_garde_les_courriels_et_efface_le_secret(self):
        ident = self.ajouter()['compte']
        secret = Path(json.loads(self.d.db.execute('SELECT config FROM comptes56129 WHERE id=?', (ident,)).fetchone()[0])['password_file'])
        self.assertTrue(secret.is_file())
        avant = CP.inventaire(self.d.db)
        CP.retirer(self.d, 'admin', ident)
        self.assertFalse(secret.exists())
        self.assertEqual(CP.inventaire(self.d.db), avant)
        self.assertEqual([c['historique'] for c in CP.comptes(self.d)], [1])
        with self.assertRaisesRegex(Stop, 'compte_historique'):
            CP.retirer(self.d, 'admin', CP.compte_historique(self.f.c))
        CP.revenir(self.d, 'admin')                                  # plus aucun compte ajouté : le retour arrière redevient possible


if __name__ == '__main__':
    unittest.main()

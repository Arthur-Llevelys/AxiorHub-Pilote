"""5.6.129 (lot CS) : réseaux du cabinet — connexion par l'API officielle, contrôle déontologique, publication validée une à une (D2),
échanges publics rattachés au CRM sur geste seulement.

Données fictives (Maître Exemple, barreau d'Exempleville, domaines .test) ; aucun réseau : transport simulé, ``common.HTTP`` remplacé.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent import reseaux56129 as R
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
JETON = 'jeton-fictif-0123456789-NE-PAS-AFFICHER'
T0 = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)
HEURE = '2027-01-05T09:00:00+00:00'
PROPRE = 'Réforme de la procédure civile : ce qui change au 1er janvier.\n\nMaître Exemple, avocat au barreau d’Exempleville'


def faux_bureau():
    base = Path(tempfile.mkdtemp(prefix='reseaux56129-'))
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    reglages, journal = {}, []
    d = SimpleNamespace(c={'state_dir': str(base)}, db=db, journal=journal, base=base, reglages=reglages)
    d.settings = lambda cle, defaut=None: json.loads(reglages[cle]) if cle in reglages else defaut
    d.setting = lambda cle, valeur: reglages.__setitem__(cle, json.dumps(valeur))
    d.audit = lambda action, detail: journal.append((action, detail))
    return d


class Transport:
    """Transport simulé : enregistre chaque appel, renvoie la réponse prévue (ou lève)."""

    def __init__(self, statut=201, entetes=None, corps=b'{"id": "123_456"}', erreur=None):
        self.appels, self.statut, self.entetes, self.corps, self.erreur = [], statut, entetes or {'x-restli-id': 'urn:li:share:1'}, corps, erreur

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url, dict(entetes), corps))
        if self.erreur is not None:
            raise self.erreur
        return self.statut, self.entetes, self.corps


class Base(unittest.TestCase):
    def setUp(self):
        self.d = faux_bureau()
        self.addCleanup(shutil.rmtree, self.d.base, True)
        self.addCleanup(self.d.db.close)

    def connecter(self, plateforme='linkedin', identifiant='urn:li:organization:12345'):
        return R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': plateforme, 'identifiant': identifiant, 'jeton': JETON})

    def validee(self, texte=PROPRE, plateforme='linkedin', heure=HEURE):
        p = R.proposer(self.d, 'assistant1', plateforme, texte, heure)
        return R.valider(self.d, 'avocat1', p['id'], avertissements_lus=True, maintenant=T0)


# ================================================================================================ contrôle déontologique
class Controle(Base):
    def codes(self, texte, clients=()):
        return {a['code'] for a in R.controle(texte, clients)}

    def test_texte_propre_sans_avertissement(self):
        self.assertEqual(R.controle(PROPRE), [])

    def test_chaque_risque_signale(self):
        cas = {'resultats_chiffres': 'Taux de réussite de 95 % ! avocat', 'comparaison': 'Le meilleur cabinet de la ville, avocat',
               'sollicitation': '@Jean.Fictif besoin d’un avocat ?', 'secret': 'Mon client a obtenu gain de cause, avocat',
               'trompeuse': 'Avocat spécialiste, résultat garanti', 'identification': 'Réforme de la procédure civile.'}
        for code, texte in cas.items():
            self.assertIn(code, self.codes(texte), code)
        self.assertEqual(self.codes('Nous accompagnons la SARL FICTIVE EXEMPLE, avocat', ['SARL FICTIVE EXEMPLE']) & {'nom_client'}, {'nom_client'})

    def test_references_verifiees_et_a_verifier(self):
        for a in R.controle('Taux de réussite de 95 %, le meilleur, @untel, mon client, garanti'):
            self.assertTrue(a['references'], a['code'])
        self.assertIn('RIN, art. 10.2', R.libelle_reference('rin_10_2'))
        self.assertIn('Décret n° 2023-552 du 30 juin 2023, art. 15', R.libelle_reference('decret_15'))
        self.assertTrue(R.libelle_reference('resultats').endswith('[à vérifier]'))
        for cle, r in R.REFERENCES.items():
            self.assertEqual(r['verifie'], bool(r['source']), cle)     # vérifiée ⇔ source citée

    def test_nom_client_lu_dans_le_crm_sans_ecriture(self):
        from agent import crm5636
        crm5636.schema(self.d)
        self.d.db.execute("INSERT INTO contacts5636(id, kind, category, name, first_name, created, updated) VALUES('c1','personne','client',"
                          "'Fictivier','Paule','x','x')")
        self.d.db.commit()
        self.assertIn('Paule Fictivier', R.noms_clients(self.d))
        p = R.proposer(self.d, 'assistant1', 'linkedin', 'Félicitations à Paule Fictivier, avocat', HEURE)
        self.assertIn('nom_client', {a['code'] for a in p['controle']})   # averti, pas interdit
        self.assertEqual(p['etat'], 'a_valider')


# ================================================================================================ connexions et coffre
class Connexion(Base):
    def test_jeton_au_coffre_jamais_en_base_ni_affiche(self):
        self.connecter()
        brut = json.dumps(self.d.reglages)
        self.assertNotIn(JETON, brut)
        self.assertIn('urn:li:organization:12345', brut)
        for row in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for ligne in self.d.db.execute('SELECT * FROM "%s"' % row[0]):
                self.assertNotIn(JETON, json.dumps(list(ligne), default=str))
        chemin = Path(self.d.base) / 'vault' / 'reseaux56129' / 'linkedin.secret'
        self.assertTrue(chemin.is_file())
        self.assertNotIn(JETON, chemin.read_text(encoding='utf-8'))      # chiffré
        self.assertEqual(R._jeton(self.d, 'linkedin'), JETON)
        for role in R.ROLES:
            self.assertNotIn(JETON, R.section_html(self.d, '/app', role))
        self.assertNotIn(JETON, json.dumps(R.connexion(self.d, 'linkedin')))
        self.assertNotIn(JETON, json.dumps(self.d.journal))

    def test_identifiants_controles(self):
        for plateforme, faux in (('linkedin', 'https://www.linkedin.example.test/in/x'), ('facebook', 'page-fictive'), ('google', 'locations/1')):
            with self.assertRaises(Stop) as ctx:
                R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': plateforme, 'identifiant': faux, 'jeton': JETON})
            self.assertEqual(str(ctx.exception), 'identifiant_invalide')
        with self.assertRaises(Stop):
            R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'twitter', 'identifiant': 'x', 'jeton': JETON})
        with self.assertRaises(Stop):
            R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'facebook', 'identifiant': '1234', 'jeton': 'a b'})

    def test_retirer_efface_le_jeton(self):
        self.connecter()
        R.retirer_connexion(self.d, 'avocat1', 'linkedin')
        self.assertIsNone(R.connexion(self.d, 'linkedin'))
        self.assertFalse((Path(self.d.base) / 'vault' / 'reseaux56129' / 'linkedin.secret').exists())


# ================================================================================================ requêtes vers les API officielles
class Requetes(Base):
    def test_requetes_officielles(self):
        cnx = {'identifiant': 'urn:li:person:abc', 'version': '202611'}
        m, url, h, corps = R.requete('linkedin', cnx, 'Texte', JETON)
        self.assertEqual((m, url), ('POST', 'https://api.linkedin.com/rest/posts'))
        self.assertEqual(h['X-Restli-Protocol-Version'], '2.0.0')
        self.assertEqual(h['Linkedin-Version'], '202611')
        c = json.loads(corps)
        self.assertEqual((c['author'], c['commentary'], c['lifecycleState'], c['visibility']), ('urn:li:person:abc', 'Texte', 'PUBLISHED', 'PUBLIC'))
        m, url, h, corps = R.requete('facebook', {'identifiant': '1234567', 'version': 'v27.0'}, 'Texte', JETON)
        self.assertEqual(url, 'https://graph.facebook.com/v27.0/1234567/feed')
        self.assertEqual(json.loads(corps), {'message': 'Texte'})
        m, url, h, corps = R.requete('google', {'identifiant': 'accounts/1/locations/2', 'version': 'v4'}, 'Texte', JETON)
        self.assertEqual(url, 'https://mybusiness.googleapis.com/v4/accounts/1/locations/2/localPosts')
        self.assertEqual(json.loads(corps), {'languageCode': 'fr', 'summary': 'Texte', 'topicType': 'STANDARD'})
        for p in R.PLATEFORMES:
            u = R.requete(p, {'identifiant': {'linkedin': 'urn:li:person:a', 'facebook': '1', 'google': 'accounts/1/locations/2'}[p],
                              'version': R.PLATEFORMES[p]['version_defaut']}, 'x', JETON)[1]
            self.assertIn(re.match(r'https://([^/]+)/', u).group(1), R.HOTES_OFFICIELS)
            self.assertNotIn(JETON, u)                                     # jamais dans l'adresse

    def test_transport_officiel_refuse_tout_autre_hote(self):
        with patch('agent.common.HTTP') as http:
            for url in ('https://api.linkedin.example.test/rest/posts', 'http://api.linkedin.com/rest/posts', 'https://x' + '@' + 'api.linkedin.com/rest/posts'):
                with self.assertRaises(Stop) as ctx:
                    R.transport_officiel('POST', url, {}, b'{}')
                self.assertEqual(str(ctx.exception), 'reseaux_hote_refuse')
            http.assert_not_called()

    def test_transport_officiel_passe_par_common_http(self):
        class FauxHTTP:
            crees = []

            def __init__(self, base, **kw):
                FauxHTTP.crees.append(base)
                self.last_headers = {'x-restli-id': 'urn:li:share:9'}

            def request(self, methode, url, data=None, headers=None, limit=0):
                return b'{}'
        with patch('agent.common.HTTP', FauxHTTP):
            statut, entetes, corps = R.transport_officiel('POST', 'https://api.linkedin.com/rest/posts', {'Authorization': 'Bearer x'}, b'{}')
        self.assertEqual((statut, FauxHTTP.crees), (200, ['https://api.linkedin.com']))
        source = (ROOT / 'agent' / 'reseaux56129.py').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'urlopen\(|HTTPS?Connection\(|build_opener\(|socket\.|smtplib|send490', source))

    def test_issues_du_transport_de_production(self):
        from agent.erreurs5634 import http_error

        def faux(erreur):
            class F:
                def __init__(self, base, **kw):
                    self.last_headers = {}

                def request(self, *a, **k):
                    raise erreur
            return F
        with patch('agent.common.HTTP', faux(http_error(401, 'POST', 'https://api.linkedin.com/rest/posts'))):
            self.assertEqual(R.transport_officiel('POST', 'https://api.linkedin.com/rest/posts', {}, b'{}')[0], 401)
        with patch('agent.common.HTTP', faux(Stop('delai_http_depasse'))), self.assertRaises(R.Incertain):
            R.transport_officiel('POST', 'https://api.linkedin.com/rest/posts', {}, b'{}')
        with patch('agent.common.HTTP', faux(Stop('destination_non_autorisee'))), self.assertRaises(Stop):
            R.transport_officiel('POST', 'https://api.linkedin.com/rest/posts', {}, b'{}')


# ================================================================================================ D2 : validée une à une, part seule
class Calendrier(Base):
    def setUp(self):
        super().setUp()
        self.connecter()

    def test_rien_ne_part_sans_validation(self):
        p = R.proposer(self.d, 'assistant1', 'linkedin', PROPRE, HEURE)
        t = Transport()
        self.assertEqual(R.tick(self.d, T0 + timedelta(days=2), transport=t), [])
        self.assertEqual(t.appels, [])
        self.assertEqual(R.publication(self.d, p['id'])['etat'], 'a_valider')

    def test_validee_part_seule_a_l_heure_une_seule_fois(self):
        p = self.validee()
        t = Transport()
        self.assertEqual(R.tick(self.d, T0, transport=t), [])                    # avant l'heure : rien
        self.assertEqual(t.appels, [])
        rendu = R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual(rendu, [{'id': p['id'], 'etat': 'publiee'}])
        self.assertEqual(len(t.appels), 1)
        methode, url, entetes, corps = t.appels[0]
        self.assertEqual(entetes['Authorization'], 'Bearer ' + JETON)
        self.assertEqual(json.loads(corps)['commentary'], PROPRE)
        q = R.publication(self.d, p['id'])
        self.assertEqual((q['etat'], q['reference']), ('publiee', 'urn:li:share:1'))
        R.tick(self.d, datetime(2027, 1, 5, 9, 5, tzinfo=timezone.utc), transport=t)
        self.assertEqual(len(t.appels), 1)                                       # jamais deux fois
        actions = [j['action'] for j in R.journal(self.d)]
        self.assertEqual(actions[:3], ['publiee', 'validee', 'proposee'])
        self.assertNotIn(JETON, json.dumps(R.journal(self.d)))
        self.assertEqual(self.d.journal[-1][0], 'reseaux56129_publiee')

    def test_validation_une_a_une(self):
        a = R.proposer(self.d, 'assistant1', 'linkedin', PROPRE, HEURE)
        b = R.proposer(self.d, 'assistant1', 'linkedin', PROPRE + ' (bis)', HEURE)
        for valeur in ([a['id'], b['id']], a['id'] + ',' + b['id']):
            with self.assertRaises(Stop) as ctx:
                R.valider(self.d, 'avocat1', valeur, True, T0)
            self.assertEqual(str(ctx.exception), 'validation_une_a_une')
        R.valider(self.d, 'avocat1', a['id'], True, T0)
        t = Transport()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual(len(t.appels), 1)                                       # seule celle validée part
        self.assertEqual(R.publication(self.d, b['id'])['etat'], 'a_valider')

    def test_conditions_de_validation(self):
        p = R.proposer(self.d, 'assistant1', 'linkedin', 'Le meilleur cabinet, avocat', HEURE)
        with self.assertRaises(Stop) as ctx:
            R.valider(self.d, 'avocat1', p['id'], False, T0)
        self.assertEqual(str(ctx.exception), 'avertissements_a_lire')         # avertit, l'avocat décide
        with self.assertRaises(Stop) as ctx:
            R.valider(self.d, 'avocat1', p['id'], True, datetime(2027, 2, 1, tzinfo=timezone.utc))
        self.assertEqual(str(ctx.exception), 'heure_passee')
        sans_heure = R.proposer(self.d, 'assistant1', 'linkedin', PROPRE)
        with self.assertRaises(Stop):
            R.valider(self.d, 'avocat1', sans_heure['id'], True, T0)
        fb = R.proposer(self.d, 'assistant1', 'facebook', PROPRE, HEURE)
        with self.assertRaises(Stop) as ctx:
            R.valider(self.d, 'avocat1', fb['id'], True, T0)
        self.assertEqual(str(ctx.exception), 'connexion_absente')
        ok = R.valider(self.d, 'avocat1', p['id'], True, T0)
        self.assertEqual((ok['etat'], ok['valide_par'], ok['avertissements_lus']), ('validee', 'avocat1', 1))
        self.assertIn('annulable', ok['message'])

    def test_modifiee_apres_validation_redevient_a_valider(self):
        p = self.validee()
        q = R.modifier(self.d, 'assistant1', p['id'], {'texte': PROPRE + ' Modifié.'})
        self.assertEqual((q['etat'], q['valide_par']), ('a_valider', ''))
        t = Transport()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual(t.appels, [])
        self.assertIn('validation à refaire', [j['detail'] for j in R.journal(self.d) if j['action'] == 'modifiee'])
        r = self.validee()
        R.modifier(self.d, 'assistant1', r['id'], {'heure': '2027-01-06T09:00:00+00:00'})
        self.assertEqual(R.publication(self.d, r['id'])['etat'], 'a_valider')

    def test_contenu_change_en_base_n_est_jamais_publie(self):
        p = self.validee()
        self.d.db.execute("UPDATE reseaux56129_publications SET texte='Texte substitué' WHERE id=?", (p['id'],))
        self.d.db.commit()
        t = Transport()
        rendu = R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual((t.appels, rendu[0]['etat']), ([], 'a_valider'))

    def test_annulable_jusqu_au_depart(self):
        p = self.validee()
        self.assertEqual(R.annuler(self.d, 'assistant1', p['id'])['etat'], 'annulee')
        t = Transport()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual(t.appels, [])
        r = self.validee()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        with self.assertRaises(Stop) as ctx:
            R.annuler(self.d, 'avocat1', r['id'])
        self.assertEqual(str(ctx.exception), 'etat_incompatible')                # partie : trop tard
        with self.assertRaises(Stop):
            R.modifier(self.d, 'avocat1', r['id'], {'texte': 'x avocat'})

    def test_retard_excessif_expire_sans_publier(self):
        p = self.validee()
        t = Transport()
        rendu = R.tick(self.d, datetime(2027, 1, 5, 9, 0, tzinfo=timezone.utc) + R.RETARD_MAX + timedelta(minutes=1), transport=t)
        self.assertEqual((t.appels, rendu), ([], [{'id': p['id'], 'etat': 'expiree'}]))

    def test_issue_incertaine_jamais_relancee(self):
        p = self.validee()
        t = Transport(erreur=R.Incertain('delai_http_depasse'))
        quand = datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc)
        R.tick(self.d, quand, transport=t)
        self.assertEqual(R.publication(self.d, p['id'])['etat'], 'incertaine')
        R.tick(self.d, quand + timedelta(hours=1), transport=t)
        self.assertEqual(len(t.appels), 1)

    def test_refus_et_erreur_http(self):
        a = self.validee()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=Transport(statut=401, corps=b''))
        self.assertEqual((R.publication(self.d, a['id'])['etat'], R.publication(self.d, a['id'])['erreur']), ('echec', 'http_401'))
        b = self.validee(heure='2027-01-05T10:00:00+00:00')
        R.tick(self.d, datetime(2027, 1, 5, 10, 1, tzinfo=timezone.utc), transport=Transport(erreur=Stop('destination_non_autorisee')))
        self.assertEqual(R.publication(self.d, b['id'])['erreur'], 'destination_non_autorisee')

    def test_reservation_orpheline_devient_incertaine(self):
        p = self.validee()
        self.d.db.execute("UPDATE reseaux56129_publications SET etat='en_cours', modifie_le='2027-01-05T09:00:00+00:00' WHERE id=?", (p['id'],))
        self.d.db.commit()
        t = Transport()
        R.tick(self.d, datetime(2027, 1, 5, 10, 0, tzinfo=timezone.utc), transport=t)
        self.assertEqual((R.publication(self.d, p['id'])['etat'], t.appels), ('incertaine', []))

    def test_connexion_retiree_avant_l_heure(self):
        p = self.validee()
        R.retirer_connexion(self.d, 'avocat1', 'linkedin')
        t = Transport()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual((t.appels, R.publication(self.d, p['id'])['erreur']), ([], 'connexion_absente'))

    def test_plusieurs_validees_partent_chacune_seule(self):
        R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'google', 'identifiant': 'accounts/1/locations/2', 'jeton': JETON})
        a, b = self.validee(), self.validee(plateforme='google')
        t = Transport(corps=b'{"name": "accounts/1/locations/2/localPosts/9"}')
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc), transport=t)
        self.assertEqual(len(t.appels), 2)
        self.assertEqual(R.publication(self.d, b['id'])['reference'], 'accounts/1/locations/2/localPosts/9')
        self.assertEqual({R.publication(self.d, x['id'])['etat'] for x in (a, b)}, {'publiee'})

    def test_horloge_en_secondes(self):
        p = self.validee()
        R.tick(self.d, datetime(2027, 1, 5, 9, 1, tzinfo=timezone.utc).timestamp(), transport=Transport())
        self.assertEqual(R.publication(self.d, p['id'])['etat'], 'publiee')


# ================================================================================================ veille
class Veille(Base):
    def test_proposition_depuis_la_veille(self):
        from agent import veille5632
        veille5632.schema(self.d)
        self.d.db.execute("INSERT INTO veille_items5632(id, owner, theme, kind, source_kind, source, url, title, published, decided, consulted, summary, "
                          "reason, content_sha256, run_id) VALUES('v1','cabinet','procédure','loi','flux','Source fictive','https://source.example.test/a',"
                          "'Décret fictif sur la procédure','2026-12-20','','2026-12-21','Résumé fictif du texte.','','h',1)")
        self.d.db.commit()
        self.d.setting(R.CLE_SIGNATURE, 'Maître Exemple, avocat au barreau d’Exempleville')
        self.assertEqual([i['id'] for i in R.sujets_veille(self.d)], ['v1'])
        p = R.proposer_depuis_veille(self.d, 'assistant1', 'v1', 'linkedin')
        self.assertEqual((p['etat'], p['origine'], p['origine_url']), ('a_valider', 'v1', 'https://source.example.test/a'))
        for morceau in ('Décret fictif sur la procédure', 'Résumé fictif du texte.', 'Source : https://source.example.test/a', 'avocat au barreau'):
            self.assertIn(morceau, p['texte'])
        self.assertEqual(self.d.db.execute("SELECT status FROM veille_items5632 WHERE id='v1'").fetchone()[0], 'new')   # veille non modifiée
        with self.assertRaises(Stop):
            R.proposer_depuis_veille(self.d, 'assistant1', 'inconnu', 'linkedin')

    def test_sans_veille(self):
        self.assertEqual(R.sujets_veille(self.d), [])


# ================================================================================================ CS3 : échanges publics et CRM
AVIS = {'reviews': [{'reviewId': 'r1', 'reviewer': {'displayName': 'Paule Fictivier'}, 'starRating': 'FIVE', 'comment': 'Très bon accueil.',
                     'createTime': '2026-12-01T10:00:00Z'},
                    {'reviewId': 'r2', 'reviewer': {'displayName': 'Inconnu Exemple'}, 'starRating': 'THREE', 'createTime': '2026-12-02T10:00:00Z'}]}
MESSAGES = {'data': [{'id': 'conv1', 'messages': {'data': [
    {'id': 'm1', 'message': 'Bonjour, une question.', 'from': {'id': '555', 'name': 'Jean Fictif'}, 'created_time': '2026-12-03T08:00:00+0000'},
    {'id': 'm2', 'message': 'Réponse de la page', 'from': {'id': '1234567', 'name': 'Cabinet Exemple'}, 'created_time': '2026-12-03T09:00:00+0000'}]}}]}


class Echanges(Base):
    def crm(self):
        from agent import crm5636
        crm5636.schema(self.d)
        self.d.db.execute("INSERT INTO contacts5636(id, kind, category, name, first_name, created, updated) VALUES('c1','personne','client',"
                          "'Fictivier','Paule','x','x')")
        self.d.db.commit()

    def empreinte_crm(self):
        rows = [json.dumps(list(r), default=str) for r in self.d.db.execute('SELECT * FROM contacts5636 ORDER BY id')]
        return hashlib.sha256('\n'.join(rows).encode()).hexdigest(), len(rows)

    def test_lecture_pure(self):
        avis = R.lire_avis_google(AVIS)
        self.assertEqual([(a['reference'], a['note'], a['auteur']) for a in avis], [('r1', 5, 'Paule Fictivier'), ('r2', 3, 'Inconnu Exemple')])
        msgs = R.lire_messages_facebook(MESSAGES, '1234567')
        self.assertEqual([m['reference'] for m in msgs], ['m1'])                # message de la page exclu

    def test_relever_sans_ecrire_dans_le_crm(self):
        self.crm()
        avant = self.empreinte_crm()
        R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'google', 'identifiant': 'accounts/1/locations/2', 'jeton': JETON})
        t = Transport(statut=200, corps=json.dumps(AVIS).encode())
        out = R.relever(self.d, 'avocat1', 'google', transport=t)
        self.assertEqual((out['lus'], out['nouveaux']), (2, 2))
        self.assertEqual(t.appels[0][:2], ('GET', 'https://mybusiness.googleapis.com/v4/accounts/1/locations/2/reviews'))
        self.assertEqual(R.relever(self.d, 'avocat1', 'google', transport=t)['nouveaux'], 0)   # pas de doublon
        self.assertEqual(self.empreinte_crm(), avant)
        ex = {x['reference']: x for x in R.echanges(self.d)}
        self.assertEqual(ex['r1']['propose']['id'], 'c1')                      # proposé, non rattaché
        self.assertEqual(ex['r1']['contact'], '')
        self.assertIsNone(ex['r2']['propose'])
        R.rattacher(self.d, 'avocat1', ex['r1']['id'], 'c1')
        self.assertEqual(self.empreinte_crm(), avant)                           # rattacher ne modifie pas la fiche
        self.assertEqual([x['reference'] for x in R.echanges(self.d, contact='c1')], ['r1'])
        self.assertIn('Très bon accueil.', R.bloc_contact_html(self.d, 'c1'))
        with self.assertRaises(Stop):
            R.rattacher(self.d, 'avocat1', ex['r2']['id'], 'inconnu')
        with patch('agent.crm5636._labels', return_value={}):              # registre des dossiers absent du faux bureau
            R.creer_contact(self.d, 'avocat1', ex['r2']['id'])
        self.assertEqual(self.empreinte_crm()[1], avant[1] + 1)                 # une fiche, sur geste
        nouvelle = self.d.db.execute("SELECT category, source, name FROM contacts5636 WHERE id<>'c1'").fetchone()
        self.assertEqual(tuple(nouvelle), ('a_classer', 'reseaux56129', 'Inconnu Exemple'))
        R.detacher(self.d, 'avocat1', ex['r1']['id'])
        self.assertEqual(R.echanges(self.d, contact='c1'), [])

    def test_messages_facebook_et_linkedin(self):
        R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'facebook', 'identifiant': '1234567', 'jeton': JETON})
        t = Transport(statut=200, corps=json.dumps(MESSAGES).encode())
        self.assertEqual(R.relever(self.d, 'avocat1', 'facebook', transport=t)['nouveaux'], 1)
        self.assertTrue(t.appels[0][1].startswith('https://graph.facebook.com/v27.0/1234567/conversations?platform=messenger'))
        with self.assertRaises(Stop):
            R.relever(self.d, 'avocat1', 'linkedin', transport=t)
        with self.assertRaises(Stop):
            R.relever(self.d, 'avocat1', 'google', transport=t)              # non connecté


# ================================================================================================ droits, route et écran
class Route(Base):
    def env(self, role, data=None, methode='POST'):
        corps = json.dumps(data or {}).encode()
        return {'HTTP_X_AXIORHUB_USER': role + '1', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'https://cabinet.example.test',
                'HTTP_X_CSRF_TOKEN': 'csrf-fictif', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)),
                'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}

    def appel(self, role, route, data=None, methode='POST'):
        auth = {'origin': 'https://cabinet.example.test', 'csrf': 'csrf-fictif'}
        r = R.api(self.env(role, data, methode), self.d, auth, '/app', R.PREFIXE + route, {}, methode)
        return r['status'], json.loads(r['body'])

    def test_matrice_des_droits(self):
        for role in R.ROLES:
            self.assertTrue(R.allowed(role, 'GET', R.PREFIXE + 'liste'))
            for r in R.POST_TOUS:
                self.assertTrue(R.allowed(role, 'POST', R.PREFIXE + r), (role, r))
            for r in R.POST_DECISION:
                self.assertEqual(R.allowed(role, 'POST', R.PREFIXE + r), role in ('avocat', 'administrateur'), (role, r))
        self.assertFalse(R.allowed('invite', 'GET', R.PREFIXE + 'liste'))
        self.assertFalse(R.allowed('avocat', 'DELETE', R.PREFIXE + 'liste'))
        self.assertFalse(R.allowed('avocat', 'POST', R.PREFIXE + 'publier-tout'))

    def test_parcours_par_la_route(self):
        statut, out = self.appel('avocat', 'connexion', {'plateforme': 'linkedin', 'identifiant': 'urn:li:person:abc', 'jeton': JETON})
        self.assertEqual(statut, '200 OK')
        self.assertNotIn(JETON, json.dumps(out))
        statut, p = self.appel('assistant', 'proposer', {'plateforme': 'linkedin', 'texte': PROPRE, 'heure': '2099-01-05T09:00'})
        self.assertEqual((statut, p['etat']), ('200 OK', 'a_valider'))
        statut, out = self.appel('assistant', 'valider', {'id': p['id']})
        self.assertEqual((statut, out['error']), ('403 Forbidden', 'role_insuffisant'))
        statut, out = self.appel('collaborateur', 'valider', {'id': p['id']})
        self.assertEqual(statut, '403 Forbidden')
        statut, out = self.appel('avocat', 'valider', {'id': [p['id']]})
        self.assertEqual(out['error'], 'validation_une_a_une')
        statut, out = self.appel('avocat', 'valider', {'id': p['id']})
        self.assertEqual((statut, out['etat']), ('200 OK', 'validee'))
        statut, liste = self.appel('assistant', 'liste', methode='GET')
        self.assertEqual(statut, '200 OK')
        self.assertNotIn(JETON, json.dumps(liste))
        self.assertNotIn('empreinte', json.dumps(liste['publications']))
        statut, out = self.appel('assistant', 'annuler', {'id': p['id']})
        self.assertEqual(out['etat'], 'annulee')
        statut, out = self.appel('avocat', 'controler', {'texte': 'Le meilleur, garanti'})
        self.assertEqual({a['code'] for a in out['avertissements']} >= {'comparaison', 'trompeuse', 'identification'}, True)

    def test_csrf_exige(self):
        env = self.env('avocat', {'plateforme': 'linkedin', 'texte': PROPRE})
        env['HTTP_X_CSRF_TOKEN'] = 'autre'
        r = R.api(env, self.d, {'origin': 'https://cabinet.example.test', 'csrf': 'csrf-fictif'}, '/app', R.PREFIXE + 'proposer', {}, 'POST')
        self.assertEqual(json.loads(r['body'])['error'], 'origine_ou_csrf_refuse')

    def test_ecran(self):
        self.assertEqual(R.section_html(self.d, '/app', 'invite'), '')
        R.enregistrer_connexion(self.d, 'avocat1', {'plateforme': 'linkedin', 'identifiant': 'urn:li:person:abc', 'jeton': JETON})
        R.proposer(self.d, 'assistant1', 'linkedin', '<script>alert(1)</script> le meilleur', HEURE)
        avocat = R.section_html(self.d, '/app', 'avocat')
        assistant = R.section_html(self.d, '/app', 'assistant')
        self.assertNotIn('<script>alert', avocat)
        self.assertIn('&lt;script&gt;', avocat)
        self.assertIn('data-api="m56129/reseaux/valider"', avocat)
        self.assertIn('name="avertissements_lus"', avocat)
        self.assertIn('partira SEULE', avocat)
        self.assertNotIn('data-api="m56129/reseaux/valider"', assistant)
        self.assertNotIn('name="jeton"', assistant)
        self.assertIn('name="jeton"', avocat)
        self.assertIn('type="password"', avocat)
        for texte in ('RIN, art. 10.2', 'Décret n° 2023-552 du 30 juin 2023, art. 15', '[à vérifier]', 'w_organization_social', 'pages_manage_posts',
                      'business.manage'):
            self.assertIn(texte, avocat)


class Structure(unittest.TestCase):
    def test_export_declare_toutes_les_tables(self):
        tables = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', R.SCHEMA))
        self.assertEqual(tables, {t[2] for t in R.EXPORT})

    def test_aucune_donnee_reelle_ni_secret(self):
        for nom in ('agent/reseaux56129.py', 'tests/test_v56129_reseaux.py', 'docs/RESEAUX.md'):
            texte = (ROOT / nom).read_text(encoding='utf-8')
            self.assertNotIn('RAIN' + 'IO', texte.upper(), nom)
            self.assertIsNone(re.search(r'EAA[A-Za-z0-9]{20,}|AQ[A-Za-z0-9_-]{40,}|ya29\.[A-Za-z0-9_-]{20,}', texte), nom)   # jetons réels


if __name__ == '__main__':
    unittest.main()

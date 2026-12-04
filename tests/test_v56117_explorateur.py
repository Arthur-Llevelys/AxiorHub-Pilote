"""5.6.117, lot F (F1, F2, F3, F5, F6) : explorateur de fichiers commun (vue « Par répertoire » d'un dossier, page « Explorateur de fichiers »).

Faux Nextcloud en mémoire (celui de ``test_v56103_fichiers``) complété de la corbeille WebDAV ``remote.php/dav/trashbin/<compte>/trash``
(PROPFIND, MOVE vers ``restore``, DELETE, GET) ; dossier local du serveur (``dav.LocalFolder``) et disque d'un poste dans des dossiers
temporaires ; faux client OCS pour les liens ; convertisseur simulé. Données fictives (DURAND, KERVILAC, DOS-002), aucun réseau, aucun
modèle. Identifiants : F1 vue par défaut, F3 actions, F5 page et registre, F6 corbeille et suppression définitive, S sûreté.
"""
import email.utils
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import urllib.parse as U

import test_v56103_fichiers as T
from agent import explorateur56117 as X, fichiers56103 as F
from agent.common import Stop
from agent.erreurs5634 import http_error

DURAND, ADMIN, ASSISTANT = T.DURAND, T.ADMIN, T.ASSISTANT
TRASH = '/remote.php/dav/trashbin/cabinet/'


class FakeNCCorbeille(T.FakeNC):
    """Faux Nextcloud avec corbeille : un DELETE range l'élément (et son contenu) sous « nom.d<horodatage> » ; MOVE vers ``restore`` le remet à
    son emplacement d'origine (« (restored) » si le nom est pris, comme Nextcloud) ; DELETE dans la corbeille le supprime."""

    def __init__(self):
        super().__init__()
        self.corbeille = {}

    def request(self, method, url, data=None, headers=None, limit=12_000_000):
        headers = headers or {}
        chemin = U.unquote(U.urlsplit(url).path)
        if chemin.startswith(TRASH):
            return self._corbeille(method, url, chemin[len(TRASH):], headers, limit)
        if method == 'DELETE':
            p = self._chemin(url)[1]
            n = self.t.get(p)
            if n is None:
                raise http_error(404, method, url)
            if headers.get('If-Match') and headers['If-Match'] != n['etag']:
                raise http_error(412, method, url)
            self.horloge += 1
            ident = '%s.d%d' % (p.rsplit('/', 1)[-1], self.horloge)
            self.corbeille[ident] = {'orig': p, 'quand': self.horloge, 'noeuds': {k: self.t.pop(k) for k in sorted(self.t) if k == p or k.startswith(p + '/')}}
            self.journal.append((method, url))
            return b''
        return super().request(method, url, data, headers, limit)

    def _corbeille(self, method, url, reste, headers, limit):
        self.journal.append((method, url))
        err = lambda code: http_error(code, method, url)
        if reste.rstrip('/') == 'trash' and method == 'PROPFIND':
            corps = '<d:response><d:href>%s</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>' % U.quote(TRASH + 'trash/')
            for ident, it in self.corbeille.items():
                n = it['noeuds'][it['orig']]
                corps += ('<d:response><d:href>%s</d:href><d:propstat><d:prop><nc:trashbin-filename>%s</nc:trashbin-filename>'
                          '<nc:trashbin-original-location>%s</nc:trashbin-original-location><nc:trashbin-deletion-time>%d</nc:trashbin-deletion-time>'
                          '<nc:trashbin-deleted-by-display-name>DURAND Claire</nc:trashbin-deleted-by-display-name><d:resourcetype>%s</d:resourcetype>%s'
                          '</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>') % (
                    U.quote(TRASH + 'trash/' + ident), it['orig'].rsplit('/', 1)[-1], it['orig'].lstrip('/'), it['quand'],
                    '<d:collection/>' if n['dir'] else '', '' if n['dir'] else '<d:getcontentlength>%d</d:getcontentlength>' % len(n['data']))
            return self._ms(corps)
        if not reste.startswith('trash/'):
            raise err(404)
        ident = reste[len('trash/'):]
        it = self.corbeille.get(ident)
        if it is None:
            raise err(404)
        if method == 'GET':
            return it['noeuds'][it['orig']]['data']
        if method == 'DELETE':
            del self.corbeille[ident]
            return b''
        if method == 'MOVE':
            assert U.unquote(U.urlsplit(headers['Destination']).path) == TRASH + 'restore/' + ident
            orig = it['orig']
            parent = orig.rsplit('/', 1)[0]
            if parent not in self.t:
                orig = '/' + orig.rsplit('/', 1)[-1]                       # comme Nextcloud : dossier d'origine absent → racine du compte
            if orig in self.t:
                stem, dot, ext = orig.rsplit('/', 1)[-1].partition('.')
                orig = parent + '/' + stem + ' (restored)' + (dot + ext if dot else '')
            for k, n in it['noeuds'].items():
                self.t[orig + k[len(it['orig']):]] = n
            del self.corbeille[ident]
            return b''
        raise err(405)


class FauxOCS:
    def __init__(self):
        self.partages, self.n = {}, 10

    def creer(self, path, type_partage, destinataire='', permissions=1, mot_de_passe='', expiration=''):
        self.n += 1
        self.partages[str(self.n)] = {'id': str(self.n), 'path': path, 'share_type': type_partage, 'permissions': permissions, 'password': mot_de_passe,
                                      'expiration': expiration + ' 00:00:00', 'url': 'https://nc.example.test/s/jeton%d' % self.n, 'uid_owner': 'cabinet'}
        return dict(self.partages[str(self.n)])

    def chercher(self, path):
        return [dict(x) for x in self.partages.values() if x['path'] == path]

    def lire(self, ident):
        return self.partages.get(str(ident))

    def supprimer(self, ident):
        self.partages.pop(str(ident), None)


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.nc = FakeNCCorbeille()
        self.nc.mkdir('/Dossiers/DEMO')
        self.nc.mkdir('/Dossiers/KERVILAC')
        self.nc.mkdir('/Dossiers/DEMO/Pièces')
        self.nc.put('/Dossiers/DEMO/Assignation.pdf', b'%PDF assignation DURAND')
        self.nc.put('/Dossiers/DEMO/Bail.pdf', b'%PDF bail commercial')
        self.nc.put('/Dossiers/DEMO/Note.docx', b'PK note')
        self.nc.put('/Dossiers/KERVILAC/Secret DURAND.pdf', b'%PDF reserve')
        self.dav = T.nouveau_dav(self.nc)
        self.mid = self.f.matters[0]['id']

    def el(self, chemin):
        x = self.entree(chemin)
        return {'s': 'nextcloud', 'p': chemin, 'etag': x['etag']}

    def noms(self, dossier, acteur=DURAND):
        return [x['nom'] for x in F.lister(self.desk, {}, acteur, 'nextcloud', dossier, self.src())['entrees']]


# ================================================================================================ F1 : vue par défaut du dossier
class VueDossier(Base):
    def test_F1_repertoire_premier_et_par_defaut_anciens_liens_gardes(self):
        from agent import fiche_ui5698 as V
        self.assertEqual([k for k, _ in V.SOUS_VUES][:2], ['repertoire', 'type'])
        self.assertEqual(V.SOUS_VUES[-1][0], 'revue')
        m = {'id': self.mid, 'path': '/Dossiers/DEMO'}
        with patch.object(V, 'repertoire_html', lambda *a, **k: '<p>REPERTOIRE</p>'):
            defaut = V.fichiers_html(self.desk, {}, DURAND, T.PREFIX, m, {}, lambda: '<p>PAR-TYPE</p>')
            type_ = V.fichiers_html(self.desk, {}, DURAND, T.PREFIX, m, {'sous': 'type'}, lambda: '<p>PAR-TYPE</p>')
            ancien = V.fichiers_html(self.desk, {}, DURAND, T.PREFIX, m, {'sous': 'repertoire'}, lambda: '<p>PAR-TYPE</p>')
            documents = V.fichiers_html(self.desk, {}, DURAND, T.PREFIX, m, {'vue': 'documents'}, lambda: '<p>PAR-TYPE</p>')
        self.assertIn('REPERTOIRE', defaut)
        self.assertIn('aria-selected="true" aria-controls="d98-fichiers-panneau">Par répertoire', defaut)
        self.assertLess(defaut.index('Par répertoire'), defaut.index('Par type'))
        self.assertIn('PAR-TYPE', type_)
        self.assertIn('REPERTOIRE', ancien)
        self.assertIn('PAR-TYPE', documents)                                              # ancienne adresse « vue=documents » : liste des documents

    def test_F1_composant_monte_sur_le_tableau_du_serveur_sans_mention_lecture_seule(self):
        with patch('agent.fichiers5670.client', return_value=self.dav):
            html = X.vue_dossier_html(self.desk, {}, DURAND, T.PREFIX, {'id': self.mid, 'client_name': 'DURAND'}, '/Dossiers/DEMO', 'Pièces', '<table>REPLI</table>')
        self.assertIn('data-x117-repli><table>REPLI</table>', html)                      # sans script : le tableau reste lisible
        cfg = json.loads(re.search(r'data-x117-config="([^"]+)"', html).group(1).replace('&quot;', '"').replace('&#x27;', "'").replace('&amp;', '&'))
        self.assertEqual((cfg['mode'], cfg['racine'], cfg['chemin'], cfg['dossier']['id']), ('dossier', '/Dossiers/DEMO', '/Dossiers/DEMO/Pièces', self.mid))
        self.assertIn('v56117-explorateur.js', html)
        self.assertEqual(cfg['signature'], T.PREFIX + '/static/v56117-signature.js')
        from agent import fiche_ui5698
        self.assertNotIn('utilisez Nextcloud', Path(fiche_ui5698.__file__).read_text(encoding='utf-8'))


# ================================================================================================ F3 : actions
class Actions(Base):
    def test_F3_liste_reperes_dossier_axiorhub_et_corbeilles_masquees(self):
        with patch('agent.fichiers5670.client', return_value=self.dav):
            out = X.lister(self.desk, {}, DURAND, 'nextcloud', '/Dossiers', self.src())
        demo = next(x for x in out['entrees'] if x['nom'] == 'DEMO')
        self.assertEqual(demo['dossier_axiorhub']['id'], self.mid)
        self.assertNotIn('KERVILAC', [x['nom'] for x in out['entrees']])                  # dossier réservé : absent
        out = X.lister(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Pièces', self.src())
        self.assertEqual(out['dossier']['id'], self.mid)

    def test_F3_coller_copie_nom_libre_jamais_d_ecrasement_puis_annuler(self):
        self.nc.put('/Dossiers/DEMO/Pièces/Bail.pdf', b'%PDF autre bail')
        out = X.coller(self.desk, {}, DURAND, 'copier', [self.el('/Dossiers/DEMO/Bail.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces', self.cle(), self.src())
        self.assertEqual(out['faits'][0]['apres'], '/Dossiers/DEMO/Pièces/Bail (2).pdf')
        self.assertEqual(self.nc.lire('/Dossiers/DEMO/Pièces/Bail.pdf'), b'%PDF autre bail')   # l'existant n'est pas touché
        self.assertIn('Nom déjà pris', out['message'])
        X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), self.src())
        self.assertNotIn('/Dossiers/DEMO/Pièces/Bail (2).pdf', self.nc.t)                 # la copie est partie à la corbeille
        self.assertTrue(any(it['orig'] == '/Dossiers/DEMO/Pièces/Bail (2).pdf' for it in self.nc.corbeille.values()))

    def test_F3_couper_coller_deplace_et_annuler_remet_en_place(self):
        cle = self.cle()
        out = X.coller(self.desk, {}, DURAND, 'deplacer', [self.el('/Dossiers/DEMO/Bail.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces', cle, self.src())
        self.assertIn('/Dossiers/DEMO/Pièces/Bail.pdf', self.nc.t)
        self.assertNotIn('/Dossiers/DEMO/Bail.pdf', self.nc.t)
        with self.assertRaises(Stop) as ex:                                              # couper puis coller au même endroit : rien à faire
            X.coller(self.desk, {}, DURAND, 'deplacer', [self.el('/Dossiers/DEMO/Pièces/Bail.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces', self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'deja_a_cet_endroit')
        X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), self.src())
        self.assertIn('/Dossiers/DEMO/Bail.pdf', self.nc.t)
        with self.assertRaises(Stop) as ex:                                              # une annulation ne se rejoue pas
            X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'annulation_introuvable')

    def test_F3_annulation_refusee_si_l_element_a_change(self):
        out = X.renommer(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', self.entree('/Dossiers/DEMO/Bail.pdf')['etag'], 'Bail commercial.pdf',
                         self.cle(), self.src())
        self.assertIn('/Dossiers/DEMO/Bail commercial.pdf', self.nc.t)
        self.nc.put('/Dossiers/DEMO/Bail commercial.pdf', b'%PDF bail modifie')            # modifié depuis le renommage
        with self.assertRaises(Stop) as ex:
            X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'annulation_element_change')
        self.assertIn('/Dossiers/DEMO/Bail commercial.pdf', self.nc.t)
        with self.assertRaises(Stop) as ex:                                              # l'annulation d'une autre personne est introuvable
            X.annuler(self.desk, {}, ADMIN, out['annulation']['id'], self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'annulation_introuvable')

    def test_F3_renommer_un_element_sans_ecrasement(self):
        with self.assertRaises(Stop) as ex:
            X.renommer(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', self.entree('/Dossiers/DEMO/Bail.pdf')['etag'], 'Assignation.pdf', self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'deja_existant')
        self.assertEqual(self.nc.lire('/Dossiers/DEMO/Assignation.pdf'), b'%PDF assignation DURAND')
        with self.assertRaises(Stop) as ex:
            X.renommer(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', '', 'a/b.pdf', self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'nom_invalide')

    def test_F3_nouveau_dossier_word_texte_nom_libre(self):
        out = X.nouveau(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', 'docx', '', self.cle(), self.src())
        self.assertEqual(out['chemin'], '/Dossiers/DEMO/Nouveau document.docx')
        self.assertTrue(self.nc.lire(out['chemin']).startswith(b'PK'))
        deux = X.nouveau(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', 'docx', '', self.cle(), self.src())
        self.assertEqual(deux['chemin'], '/Dossiers/DEMO/Nouveau document (2).docx')
        txt = X.nouveau(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', 'txt', 'Mémo', self.cle(), self.src())
        self.assertEqual(txt['chemin'], '/Dossiers/DEMO/Mémo.txt')
        dossier = X.nouveau(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', 'dossier', 'Pièces', self.cle(), self.src())
        self.assertEqual(dossier['chemin'], '/Dossiers/DEMO/Pièces (2)')
        self.assertTrue(self.nc.t['/Dossiers/DEMO/Pièces (2)']['dir'])

    def test_F3_supprimer_met_a_la_corbeille_et_annuler_restaure(self):
        out = X.supprimer(self.desk, {}, DURAND, [self.el('/Dossiers/DEMO/Bail.pdf'), self.el('/Dossiers/DEMO/Pièces')], self.cle(), self.src())
        self.assertEqual(out['faits'], ['Bail.pdf', 'Pièces'])
        self.assertNotIn('/Dossiers/DEMO/Bail.pdf', self.nc.t)
        self.assertEqual(len(self.nc.corbeille), 2)                                       # corbeille de Nextcloud, jamais une suppression
        X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), self.src())
        self.assertIn('/Dossiers/DEMO/Bail.pdf', self.nc.t)
        self.assertIn('/Dossiers/DEMO/Pièces', self.nc.t)
        self.assertEqual(self.nc.corbeille, {})

    def test_F3_dossier_reserve_et_racine_refuses_avant_tout_effet(self):
        avant = len(self.nc.journal)
        for fn in (lambda: X.supprimer(self.desk, {}, DURAND, [{'s': 'nextcloud', 'p': '/Dossiers/KERVILAC/Secret DURAND.pdf', 'etag': 'x'}], self.cle(), self.src()),
                   lambda: X.coller(self.desk, {}, DURAND, 'copier', [{'s': 'nextcloud', 'p': '/Dossiers/KERVILAC/Secret DURAND.pdf', 'etag': ''}], 'nextcloud', '/Dossiers/DEMO', self.cle(), self.src()),
                   lambda: X.renommer(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/KERVILAC/Secret DURAND.pdf', '', 'x.pdf', self.cle(), self.src())):
            with self.assertRaises(Stop) as ex:
                fn()
            self.assertEqual(str(ex.exception), 'introuvable')
        self.assertEqual(len(self.nc.journal), avant)
        with self.assertRaises(Stop) as ex:
            X.supprimer(self.desk, {}, ADMIN, [{'s': 'nextcloud', 'p': '/Dossiers', 'etag': 'x'}], self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'racine_non_modifiable')
        with self.assertRaises(Stop) as ex:                                              # l'administrateur voit KERVILAC mais n'en sort pas une pièce
            X.coller(self.desk, {}, ADMIN, 'deplacer', [{'s': 'nextcloud', 'p': '/Dossiers/KERVILAC/Secret DURAND.pdf', 'etag': ''}], 'nextcloud', '/Dossiers/DEMO', self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'introuvable')
        self.assertIn('/Dossiers/KERVILAC/Secret DURAND.pdf', self.nc.t)

    def test_F3_idempotence_meme_cle_meme_recu(self):
        cle = self.cle()
        un = X.coller(self.desk, {}, DURAND, 'copier', [self.el('/Dossiers/DEMO/Bail.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces', cle, self.src())
        deux = X.coller(self.desk, {}, DURAND, 'copier', [self.el('/Dossiers/DEMO/Bail.pdf')], 'nextcloud', '/Dossiers/DEMO/Pièces', cle, self.src())
        self.assertTrue(deux.get('rejoue'))
        self.assertEqual(un['faits'], deux['faits'])
        self.assertEqual(sum(1 for m, _ in self.nc.journal if m == 'COPY'), 1)

    def test_F3_convertir_ecrit_a_cote_sans_remplacer(self):
        faux = lambda raw, nom, vers: (b'%PDF converti', nom.rsplit('.', 1)[0] + '.pdf', False)
        out = X.convertir(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Note.docx', 'pdf', self.cle(), self.src(), convertisseur=faux)
        self.assertEqual(out['chemin'], '/Dossiers/DEMO/Note.pdf')
        self.assertEqual(self.nc.lire('/Dossiers/DEMO/Note.docx'), b'PK note')
        out = X.convertir(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Note.docx', 'pdf', self.cle(), self.src(), convertisseur=faux)
        self.assertEqual(out['chemin'], '/Dossiers/DEMO/Note (2).pdf')                    # nom pris : jamais d'écrasement
        with self.assertRaises(Stop) as ex:
            X.convertir(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Note.docx', 'docx', self.cle(), self.src(), convertisseur=faux)
        self.assertEqual(str(ex.exception), 'conversion_format')
        faux_word = lambda raw, nom, vers: (b'PK word', 'Bail (à relire).docx', True)
        out = X.convertir(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', 'docx', self.cle(), self.src(), convertisseur=faux_word)
        self.assertTrue(out['a_relire'])
        self.assertIn('à relire', out['message'])
        row = self.desk.db.execute("SELECT data FROM audit WHERE action='explorateur56117_conversion' ORDER BY id DESC").fetchone()
        self.assertIn('sha256_original', row[0])

    def test_F3_convertisseur_reel_refuse_un_format_et_dit_libreoffice_absent(self):
        with self.assertRaises(Stop) as ex:
            X.convertir_octets(b'x', 'photo.png', 'pdf')
        self.assertEqual(str(ex.exception), 'conversion_format')
        with patch('agent.portable.which', return_value=None):
            with self.assertRaises(Stop) as ex:
                X.convertir_octets(b'PK', 'Note.docx', 'pdf')
        self.assertEqual(str(ex.exception), 'conversion_indisponible')


# ================================================================================================ partage par lien
class Partage(Base):
    def test_F3_lien_14_jours_par_defaut_90_au_plus_et_retrait_verifie(self):
        ocs = FauxOCS()
        out = X.partager(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', None, '', self.cle(), self.src(), ocs=ocs)
        p = next(iter(ocs.partages.values()))
        from datetime import datetime, timedelta
        attendu = (datetime.now(F._zone(self.desk)).date() + timedelta(days=14)).isoformat()
        self.assertEqual((p['share_type'], p['permissions'], p['expiration'][:10]), (3, 1, attendu))
        self.assertIn('jeton', out['lien']['url'])
        journal = self.desk.db.execute("SELECT data FROM audit WHERE action='explorateur56117_lien_cree'").fetchone()[0]
        self.assertNotIn('jeton', journal)                                               # le lien n'est jamais écrit au journal
        for jours in (0, 91, 'x'):
            with self.assertRaises(Stop) as ex:
                X.partager(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', jours, '', self.cle(), self.src(), ocs=ocs)
            self.assertEqual(str(ex.exception), 'expiration_invalide')
        with self.assertRaises(Stop) as ex:
            X.partager(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', 14, 'court', self.cle(), self.src(), ocs=ocs)
        self.assertEqual(str(ex.exception), 'mot_de_passe_invalide')
        liens = X.liens(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', self.src(), ocs=ocs)
        self.assertEqual(len(liens['liens']), 1)
        r = X.retirer_lien(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Bail.pdf', liens['liens'][0]['id'], self.cle(), self.src(), ocs=ocs)
        self.assertTrue(r['ok'])
        self.assertEqual(ocs.partages, {})

    def test_F3_dossier_et_correspondance_confidentielle_refuses(self):
        ocs = FauxOCS()
        with self.assertRaises(Stop) as ex:
            X.partager(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Pièces', 14, '', self.cle(), self.src(), ocs=ocs)
        self.assertEqual(str(ex.exception), 'partage_fichier_seulement')
        self.nc.put('/Dossiers/DEMO/Lettre officielle confidentielle entre avocats.pdf', b'%PDF conf')
        with self.assertRaises(Stop) as ex:
            X.partager(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO/Lettre officielle confidentielle entre avocats.pdf', 14, '', self.cle(), self.src(), ocs=ocs)
        self.assertEqual(str(ex.exception), 'correspondance_confidentielle')
        self.assertEqual(ocs.partages, {})


# ================================================================================================ F6 : corbeille et suppression définitive
class Corbeille(Base):
    def jeter(self, *chemins, acteur=DURAND):
        return X.supprimer(self.desk, {}, acteur, [self.el(c) for c in chemins], self.cle(), self.src())

    def test_F6_liste_emplacement_date_auteur_taille_et_filtre_par_dossier(self):
        self.jeter('/Dossiers/DEMO/Bail.pdf')
        X.supprimer(self.desk, {}, ADMIN, [{'s': 'nextcloud', 'p': '/Dossiers/KERVILAC/Secret DURAND.pdf',
                                           'etag': self.nc.t['/Dossiers/KERVILAC/Secret DURAND.pdf']['etag']}], self.cle(), self.src())
        out = X.corbeille_lister(self.desk, {}, DURAND, 'nextcloud', '', self.src())
        self.assertEqual([x['nom'] for x in out['entrees']], ['Bail.pdf'])                   # élément d'un dossier réservé : invisible
        x = out['entrees'][0]
        self.assertEqual((x['origine'], x['auteur'], x['taille'], x['dossier_axiorhub']['id']), ('/Dossiers/DEMO/Bail.pdf', 'DURAND Claire', 20, self.mid))
        self.assertTrue(x['supprime_le'])
        self.assertFalse(out['suppression_definitive'])
        admin = X.corbeille_lister(self.desk, {}, ADMIN, 'nextcloud', '', self.src())
        self.assertEqual(len(admin['entrees']), 2)
        self.assertIn('ne la vide jamais', admin['note'])
        sous = X.corbeille_lister(self.desk, {}, ADMIN, 'nextcloud', '/Dossiers/KERVILAC', self.src())
        self.assertEqual([x['nom'] for x in sous['entrees']], ['Secret DURAND.pdf'])
        reserve = [i for i, it in self.nc.corbeille.items() if 'KERVILAC' in it['orig']][0]
        with self.assertRaises(Stop) as ex:
            X.restaurer(self.desk, {}, DURAND, 'nextcloud', [reserve], self.cle(), self.src())
        self.assertEqual(str(ex.exception), 'element_corbeille_inconnu')

    def test_F6_restaurer_nom_pris_restaure_et_dossier_recree(self):
        self.jeter('/Dossiers/DEMO/Bail.pdf')
        self.nc.put('/Dossiers/DEMO/Bail.pdf', b'%PDF nouveau bail')
        ident = next(iter(self.nc.corbeille))
        out = X.restaurer(self.desk, {}, DURAND, 'nextcloud', [ident], self.cle(), self.src())
        self.assertEqual(out['chemins'], ['/Dossiers/DEMO/Bail (restauré).pdf'])
        self.assertEqual(self.nc.lire('/Dossiers/DEMO/Bail.pdf'), b'%PDF nouveau bail')     # jamais d'écrasement
        self.assertEqual(self.nc.lire('/Dossiers/DEMO/Bail (restauré).pdf'), b'%PDF bail commercial')
        self.nc.put('/Dossiers/DEMO/Pièces/Conclusions.pdf', b'%PDF conclusions')
        self.jeter('/Dossiers/DEMO/Pièces/Conclusions.pdf')
        self.jeter('/Dossiers/DEMO/Pièces')
        ident = next(i for i, it in self.nc.corbeille.items() if it['orig'].endswith('Conclusions.pdf'))
        out = X.restaurer(self.desk, {}, DURAND, 'nextcloud', [ident], self.cle(), self.src())
        self.assertEqual(out['chemins'], ['/Dossiers/DEMO/Pièces/Conclusions.pdf'])          # dossier d'origine recréé
        self.assertTrue(self.nc.t['/Dossiers/DEMO/Pièces']['dir'])

    def test_F6_suppression_definitive_deux_validations_administrateur_par_defaut(self):
        self.jeter('/Dossiers/DEMO/Bail.pdf', '/Dossiers/DEMO/Note.docx')
        ids = sorted(self.nc.corbeille)
        for acteur in (DURAND, ASSISTANT):
            with self.assertRaises(Stop) as ex:
                X.preparer_suppression(self.desk, {}, acteur, 'nextcloud', ids, interactif=True, sources_=self.src())
            self.assertEqual(str(ex.exception), 'suppression_definitive_refusee')
        with self.assertRaises(Stop) as ex:                                              # hors de l'interface (assistant, agent, tâche) : refus
            X.preparer_suppression(self.desk, {}, ADMIN, 'nextcloud', ids, sources_=self.src())
        self.assertEqual(str(ex.exception), 'confirmation_requise')
        prep = X.preparer_suppression(self.desk, {}, ADMIN, 'nextcloud', ids, interactif=True, sources_=self.src())
        self.assertEqual(len(prep['elements']), 2)
        self.assertEqual(prep['mot'], 'SUPPRIMER')
        self.assertIn('définitive et ne pourra pas être annulée', prep['avertissement'])
        self.assertEqual(len(self.nc.corbeille), 2)                                        # la première validation n'a aucun effet
        for mot in ('', 'supprimer', 'OUI'):
            with self.assertRaises(Stop) as ex:
                X.supprimer_definitivement(self.desk, {}, ADMIN, 'nextcloud', prep['jeton'], mot, self.cle(), interactif=True, sources_=self.src())
            self.assertEqual(str(ex.exception), 'mot_confirmation_faux')
        with self.assertRaises(Stop) as ex:
            X.supprimer_definitivement(self.desk, {}, ADMIN, 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), sources_=self.src())
        self.assertEqual(str(ex.exception), 'confirmation_requise')
        with self.assertRaises(Stop) as ex:                                              # jeton d'une autre personne
            X.supprimer_definitivement(self.desk, {}, ('autre@example.test', 'administrateur'), 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), interactif=True, sources_=self.src())
        self.assertEqual(str(ex.exception), 'confirmation_expiree')
        out = X.supprimer_definitivement(self.desk, {}, ADMIN, 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), interactif=True, sources_=self.src())
        self.assertEqual(out['supprimes'], 2)
        self.assertEqual(self.nc.corbeille, {})
        lignes = [json.loads(r[0]) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='explorateur56117_suppression_definitive'")]
        self.assertEqual(sorted(l['nom'] for l in lignes), ['Bail.pdf', 'Note.docx'])
        bail = next(l for l in lignes if l['nom'] == 'Bail.pdf')
        self.assertEqual((bail['sha256'], bail['taille'], bail['par']), (hashlib.sha256(b'%PDF bail commercial').hexdigest(), 20, 'cabinet'))
        self.assertNotIn('bail commercial', json.dumps(lignes))                             # le contenu n'est pas gardé
        with self.assertRaises(Stop) as ex:                                              # jeton à usage unique
            X.supprimer_definitivement(self.desk, {}, ADMIN, 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), interactif=True, sources_=self.src())
        self.assertEqual(str(ex.exception), 'confirmation_expiree')

    def test_F6_jeton_expire_et_droit_ouvert_aux_avocats_par_l_administrateur(self):
        self.jeter('/Dossiers/DEMO/Bail.pdf')
        ids = list(self.nc.corbeille)
        with self.assertRaises(Stop) as ex:
            X.regler(self.desk, DURAND, True, self.cle())
        self.assertEqual(str(ex.exception), 'role_insuffisant')
        X.regler(self.desk, ADMIN, True, self.cle())
        prep = X.preparer_suppression(self.desk, {}, DURAND, 'nextcloud', ids, interactif=True, sources_=self.src())
        self.desk.db.execute("UPDATE explorateur56117_confirmations SET expire='2000-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        with self.assertRaises(Stop) as ex:
            X.supprimer_definitivement(self.desk, {}, DURAND, 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), interactif=True, sources_=self.src())
        self.assertEqual(str(ex.exception), 'confirmation_expiree')
        self.assertEqual(len(self.nc.corbeille), 1)
        with self.assertRaises(Stop):
            X.preparer_suppression(self.desk, {}, ASSISTANT, 'nextcloud', ids, interactif=True, sources_=self.src())

    def test_F6_routes_roles_et_jamais_par_l_ia(self):
        from agent.standalone_auth import allowed
        base = '/api440/m56103/fichiers/x117/'
        self.assertFalse(allowed('assistant', 'POST', base + 'supprimer-definitivement'))
        self.assertFalse(allowed('assistant', 'POST', base + 'preparer-suppression'))
        self.assertTrue(allowed('avocat', 'POST', base + 'preparer-suppression'))        # le service refuse tant que l'administrateur n'a pas ouvert
        self.assertFalse(allowed('avocat', 'POST', base + 'reglage'))
        from agent.fichiers_web56103 import allowed as allowed_route
        self.assertFalse(allowed_route('administrateur', 'GET', 'm56103/fichiers/x117/supprimer-definitivement'))
        self.assertFalse(allowed_route('avocat', 'POST', 'm56103/fichiers/x117/inconnue'))
        self.assertTrue(allowed('assistant', 'POST', base + 'supprimer'))
        # aucun outil de l'assistant, agent, tâche programmée ou règle ne référence la suppression définitive
        agent = Path(X.__file__).parent
        for f in agent.rglob('*.py'):
            if f.name in ('explorateur56117.py', 'fichiers_web56103.py'):
                continue
            texte = f.read_text(encoding='utf-8', errors='replace')
            for mot in ('supprimer_definitivement', 'preparer_suppression', 'supprimer-definitivement', 'trashbin'):
                self.assertNotIn(mot, texte, '%s cite %s' % (f.name, mot))
        source = Path(X.__file__).read_text(encoding='utf-8')
        self.assertNotIn("'DELETE', self._base_nc() + '/trash',", source)                 # jamais de vidage complet de la corbeille

    def test_F6_route_web_suppression_definitive_avec_csrf(self):
        self.jeter('/Dossiers/DEMO/Bail.pdf')
        ids = list(self.nc.corbeille)
        r = self.appel('x117/preparer-suppression', {'s': 'nextcloud', 'ids': ids}, acteur=ADMIN, csrf='mauvais')
        self.assertEqual(r['status'], '403 Forbidden')
        r = self.appel('x117/preparer-suppression', {'s': 'nextcloud', 'ids': ids}, acteur=DURAND)
        self.assertEqual((r['status'], r['json']['error']), ('403 Forbidden', 'suppression_definitive_refusee'))
        r = self.appel('x117/preparer-suppression', {'s': 'nextcloud', 'ids': ids}, acteur=ADMIN)
        self.assertEqual(r['status'], '200 OK')
        jeton = r['json']['jeton']
        r = self.appel('x117/supprimer-definitivement', {'s': 'nextcloud', 'jeton': jeton, 'mot': 'supprimer', 'cle': self.cle()}, acteur=ADMIN)
        self.assertEqual(r['json']['error'], 'mot_confirmation_faux')
        self.assertEqual(len(self.nc.corbeille), 1)
        r = self.appel('x117/supprimer-definitivement', {'s': 'nextcloud', 'jeton': jeton, 'mot': 'SUPPRIMER', 'cle': self.cle()}, acteur=ADMIN)
        self.assertEqual(r['status'], '200 OK', r['json'])
        self.assertEqual(self.nc.corbeille, {})
        self.assertEqual(r['entetes']['Cache-Control'], 'private, no-store')


class StockagesLocaux(T.Base):
    """Corbeille « .axiorhub-corbeille » : dossier local du serveur (``dav.LocalFolder``) et disque d'un poste (``SourceLocale``)."""

    def test_F6_dossier_local_du_serveur_dossier_et_fichier_restaurables(self):
        from agent.dav import DAV
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'Dossiers' / 'DEMO' / 'Pièces').mkdir(parents=True)
            (Path(td) / 'Dossiers' / 'DEMO' / 'Bail.pdf').write_bytes(b'%PDF bail local')
            (Path(td) / 'Dossiers' / 'DEMO' / 'Pièces' / 'P1.pdf').write_bytes(b'%PDF p1')
            dav = DAV({'local_path': td, 'roots': ['/Dossiers']})
            src = {'nextcloud': F.SourceNextcloud(self.desk, dav)}
            self.assertEqual(X.genre(src['nextcloud']), 'local')
            entrees = {x['nom']: x for x in F.lister(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', src)['entrees']}
            out = X.supprimer(self.desk, {}, DURAND, [{'s': 'nextcloud', 'p': '/Dossiers/DEMO/Bail.pdf', 'etag': entrees['Bail.pdf']['etag']},
                                                      {'s': 'nextcloud', 'p': '/Dossiers/DEMO/Pièces', 'etag': ''}], self.cle(), src)
            self.assertFalse((Path(td) / 'Dossiers' / 'DEMO' / 'Pièces').exists())
            self.assertTrue((Path(td) / 'Dossiers' / 'DEMO' / '.axiorhub-corbeille').is_dir())
            c = X.corbeille_lister(self.desk, {}, DURAND, 'nextcloud', '', src)
            self.assertEqual(sorted(x['nom'] for x in c['entrees']), ['Bail.pdf', 'Pièces'])
            self.assertEqual([x['nom'] for x in F.lister(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', src)['entrees']], [])   # corbeille masquée
            X.annuler(self.desk, {}, DURAND, out['annulation']['id'], self.cle(), src)
            self.assertEqual((Path(td) / 'Dossiers' / 'DEMO' / 'Pièces' / 'P1.pdf').read_bytes(), b'%PDF p1')
            self.assertEqual((Path(td) / 'Dossiers' / 'DEMO' / 'Bail.pdf').read_bytes(), b'%PDF bail local')
            entrees = {x['nom']: x for x in F.lister(self.desk, {}, DURAND, 'nextcloud', '/Dossiers/DEMO', src)['entrees']}
            X.supprimer(self.desk, {}, DURAND, [{'s': 'nextcloud', 'p': '/Dossiers/DEMO/Bail.pdf', 'etag': entrees['Bail.pdf']['etag']}], self.cle(), src)
            ident = X.corbeille_lister(self.desk, {}, ADMIN, 'nextcloud', '', src)['entrees'][0]['id']
            prep = X.preparer_suppression(self.desk, {}, ADMIN, 'nextcloud', [ident], interactif=True, sources_=src)
            X.supprimer_definitivement(self.desk, {}, ADMIN, 'nextcloud', prep['jeton'], 'SUPPRIMER', self.cle(), interactif=True, sources_=src)
            self.assertEqual(list((Path(td) / 'Dossiers' / 'DEMO' / '.axiorhub-corbeille').iterdir()), [])
            with self.assertRaises(Stop) as ex:                                          # identifiant forgé hors corbeille
                X.preparer_suppression(self.desk, {}, ADMIN, 'nextcloud', ['/Dossiers/DEMO/Pièces'], interactif=True, sources_=src)
            self.assertEqual(str(ex.exception), 'element_corbeille_inconnu')

    def test_F6_disque_du_poste_corbeille_puis_restauration_nom_pris(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'Dossier client').mkdir()
            (Path(td) / 'Dossier client' / 'Contrat.docx').write_bytes(b'PK contrat')
            loc = F.SourceLocale(self.desk, [{'id': 'p1', 'chemin': td, 'nom': 'Poste'}])
            src = {'local': loc}
            self.assertIn('corbeille', loc.capacites())
            e = next(x for x in loc.lister('/p1/Dossier client'))
            X.supprimer(self.desk, {}, DURAND, [{'s': 'local', 'p': '/p1/Dossier client/Contrat.docx', 'etag': e['etag']}], self.cle(), src)
            self.assertFalse((Path(td) / 'Dossier client' / 'Contrat.docx').exists())
            (Path(td) / 'Dossier client' / 'Contrat.docx').write_bytes(b'PK nouveau')
            c = X.corbeille_lister(self.desk, {}, DURAND, 'local', '', src)
            self.assertEqual([x['origine'] for x in c['entrees']], ['/p1/Dossier client/Contrat.docx'])
            out = X.restaurer(self.desk, {}, DURAND, 'local', [c['entrees'][0]['id']], self.cle(), src)
            self.assertEqual(out['chemins'], ['/p1/Dossier client/Contrat (restauré).docx'])
            self.assertEqual((Path(td) / 'Dossier client' / 'Contrat.docx').read_bytes(), b'PK nouveau')


# ================================================================================================ F5 : page et registre
class Page(Base):
    requete = T.Page.requete

    def test_F5_page_explorateur_famille_dossiers_et_deux_volets(self):
        r = self.requete('/fichiers')
        self.assertTrue(r['status'].startswith('200'), r['status'])
        corps = r['body']
        self.assertIn('class="x117 x117-cabinet"', corps)
        self.assertIn('/static/v56117-explorateur.js', corps)
        self.assertIn('/static/v56117-explorateur.css', corps)
        self.assertIn('Explorateur de fichiers', corps)
        self.assertIn('data-f101-famille="dossiers"', corps)
        nav = re.search(r'<nav class="[^"]*f101-onglets[^"]*"[^>]*>(.*?)</nav>', corps).group(1)
        self.assertLess(nav.index('Explorateur de fichiers'), nav.index('>Dossiers<'))    # premier onglet de la famille des dossiers
        self.assertIn('/fichiers?volets=2', corps)
        self.assertNotRegex(corps, r'<script>(?!\s*</script>)[^<]')
        self.assertEqual(r['headers'].get('Cache-Control'), 'private, no-store')
        deux = self.requete('/fichiers', 'volets=2')
        self.assertEqual(deux['body'].count('class="f103-volet"'), 2)
        js = self.requete('/static/v56117-explorateur.js')
        self.assertTrue(js['status'].startswith('200'))
        self.assertNotIn('innerHTML', js['body'])
        for attendu in ('axiorhubSignature', 'La signature électronique n’est pas disponible sur cette installation', 'SUPPRIMER', "'Ctrl+Z'", 'contextmenu'):
            self.assertIn(attendu, js['body'])
        css = self.requete('/static/v56117-explorateur.css')
        self.assertTrue(css['status'].startswith('200'))

    def test_F5_registre_libelle_ctrl_k_et_entree_de_famille(self):
        from agent import familles56101 as fam, fonctions5631 as reg, i18n5631, palette5688
        self.assertEqual(i18n5631.t('fn.fichiers.label', 'fr'), 'Explorateur de fichiers')
        self.assertEqual(fam.membres('dossiers'), ['fichiers', 'dossiers'])
        rows = reg.entries(self.desk.c, 'avocat', 'fr')
        panneau = ''.join(fam.panneau(rows, '', T.PREFIX, 'fr'))
        entree = re.search(r'data-f101-famille="dossiers"><a href="([^"]+)"', panneau).group(1)
        self.assertEqual(entree, T.PREFIX + '/dossiers')                                # l'entrée de la famille ouvre toujours les dossiers
        res = palette5688.search(self.desk, 'explorateur')
        self.assertIn('/fichiers', [r['url'] for g in res['groupes'] if g['id'] == 'fonctions' for r in g['resultats']])
        self.assertEqual(reg.audit(), [])
        self.assertEqual(fam.audit(), [])

    def test_F5_routes_explorateur_liste_et_arbre(self):
        r = self.appel('x117/lister', methode='GET', args={'s': 'nextcloud', 'p': '/Dossiers/DEMO'})
        self.assertEqual(r['status'], '200 OK')
        self.assertEqual([x['nom'] for x in r['json']['entrees']], ['Pièces', 'Assignation.pdf', 'Bail.pdf', 'Note.docx'])
        r = self.appel('x117/arbre', methode='GET', args={'s': 'nextcloud', 'p': '/Dossiers'})
        self.assertEqual([x['nom'] for x in r['json']['dossiers']], ['DEMO'])
        r = self.appel('x117/lister', methode='GET', args={'s': 'nextcloud', 'p': '/Dossiers/KERVILAC'})
        self.assertEqual(r['status'], '404 Not Found')
        r = self.appel('x117/coller', {'mode': 'copier', 'elements': [self.el('/Dossiers/DEMO/Bail.pdf')], 's': 'nextcloud', 'p': '/Dossiers/DEMO/Pièces',
                                       'cle': self.cle()})
        self.assertEqual(r['status'], '200 OK', r['json'])
        self.assertIn('/Dossiers/DEMO/Pièces/Bail.pdf', self.nc.t)

    def test_F5_carte_des_parametres_et_export_declare(self):
        html = X.carte_html(self.desk, T.PREFIX)
        self.assertIn('data-d97-api="m56103/fichiers/x117/reglage"', html)
        self.assertIn('name="avocats"', html)
        from agent import donnees_extensions56113, export5688
        self.assertIn(('explorateur56117', 'carte_html'), donnees_extensions56113.CARTES)
        self.assertIn('explorateur56117', export5688.MODULES_DECLARANTS)
        exclues = export5688.tables_exclues()
        self.assertIn('explorateur56117_annulations', exclues)
        self.assertIn('explorateur56117_confirmations', exclues)


if __name__ == '__main__':
    unittest.main()

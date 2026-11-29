"""5.6.113 (RGPD) : « Données et conservation » — durées INFORMATIVES, avertissements, suppression seulement après confirmation de
l'administrateur, purge automatique facultative (décochée par défaut), dossiers jamais proposés à la suppression.

Données fictives (DURAND, MARTIN, DOS-001, DOS-002, example.test) ; aucun réseau, aucun modèle.
"""
from datetime import datetime, timedelta, timezone
import io
import json
import unittest

from agent import conservation56113 as C, notes56113 as N, reunions56113 as R
from test_v56109_historique import ADMIN, DURAND, PREFIX
from test_v56113_reunions import Commun


def il_y_a(jours):
    return (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat(timespec='seconds')


class Conservation(Commun):
    def appel(self, methode, route, data=None, qui=ADMIN, args=None):
        if methode == 'POST':
            raw = json.dumps(data or {}).encode()
            env = {'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
                   'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        else:
            env = {'REQUEST_METHOD': 'GET', 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        out = C.api(env, self.d, self.auth, PREFIX, C.PREFIXE + route, args or {}, methode)
        if out['kind'].startswith('application/json'):
            out['json'] = json.loads(out['body'])
        return out

    def vieille_reunion(self, jours=800):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.d.db.execute("UPDATE reunions56113 SET etat='validee', created=? WHERE id=?", (il_y_a(jours), rid))
        self.d.db.commit()
        return rid

    def test_par_defaut_aucune_purge_automatique(self):
        regl = C.reglage(self.d)
        self.assertFalse(any(regl['auto'].values()))
        self.assertIsNone(regl['durees']['notes_audio'])                     # audio des notes : jusqu'à suppression
        rid = self.vieille_reunion()
        self.assertEqual(C.maintenance(self.d, stamp=10 ** 9), {})
        from agent import activity431
        activity431.maintenance(self.d)
        self.assertTrue(R.racine(self.d, rid).exists())                     # rien n'est effacé
        self.assertEqual(self.d.db.execute('SELECT audio_supprime FROM reunions56113 WHERE id=?', (rid,)).fetchone()[0], 0)

    def test_avertissement_a_l_echeance_sans_contenu(self):
        rid = self.vieille_reunion()
        s = C.etat(self.d)
        ligne = next(x for x in s['categories'] if x['cle'] == 'reunions_audio')
        self.assertEqual(ligne['a_examiner'], 1)
        self.assertEqual([x['id'] for x in ligne['apercu']], [rid])
        self.assertEqual(set(ligne['apercu'][0]), {'id', 'date', 'dossier'})      # identifiant, date, dossier : jamais le contenu
        self.assertNotIn('Rendez-vous DURAND', json.dumps(s, ensure_ascii=False))
        html = C.section_html(self.d, PREFIX, 'administrateur')
        self.assertIn('Données à examiner', html)
        self.assertIn('data-cons113-action="supprimer" data-categorie="reunions_audio" data-nombre="1"', html)
        self.assertNotIn('Rendez-vous DURAND', html)
        self.assertIn('Données à examiner', C.bandeau_html(self.d, PREFIX, 'administrateur'))
        self.assertEqual(C.bandeau_html(self.d, PREFIX, 'collaborateur'), '')      # rappel pour l'administrateur seulement
        self.assertEqual(C.section_html(self.d, PREFIX, 'collaborateur'), '')

    def test_suppression_seulement_apres_confirmation_exacte_de_l_administrateur(self):
        rid = self.vieille_reunion()
        refus = self.appel('POST', 'action', {'categorie': 'reunions_audio', 'action': 'supprimer', 'tous': True}, qui=DURAND)
        self.assertEqual(refus['status'], '403 Forbidden')                  # pas l'administrateur
        sans = self.appel('POST', 'action', {'categorie': 'reunions_audio', 'action': 'supprimer', 'tous': True})
        self.assertEqual(sans['json']['error'], 'confirmation_requise')
        faux = self.appel('POST', 'action', {'categorie': 'reunions_audio', 'action': 'supprimer', 'tous': True, 'confirmation': 'SUPPRIMER 2'})
        self.assertEqual(faux['json']['error'], 'confirmation_requise')     # le nombre doit être exact
        self.assertTrue(R.racine(self.d, rid).exists())
        ok = self.appel('POST', 'action', {'categorie': 'reunions_audio', 'action': 'supprimer', 'ids': [rid], 'confirmation': 'SUPPRIMER 1'})
        self.assertEqual((ok['status'], ok['json']['nombre']), ('200 OK', 1))
        self.assertFalse(R.racine(self.d, rid).exists())
        self.assertEqual(self.d.db.execute('SELECT audio_supprime FROM reunions56113 WHERE id=?', (rid,)).fetchone()[0], 1)
        trace = self.d.db.execute("SELECT data FROM audit WHERE action='conservation56113_supprimer' ORDER BY id DESC").fetchone()[0]
        self.assertEqual(json.loads(trace), {'categorie': 'reunions_audio', 'nombre': 1})   # nombre seulement

    def test_element_non_echu_jamais_traite(self):
        recente = self.reunion()
        self.morceau(recente, 0)
        self.d.db.execute("UPDATE reunions56113 SET etat='validee' WHERE id=?", (recente,))
        self.d.db.commit()
        out = self.appel('POST', 'action', {'categorie': 'reunions_audio', 'action': 'supprimer', 'ids': [recente], 'confirmation': 'SUPPRIMER 1'})
        self.assertEqual((out['status'], out['json']['error']), ('409 Conflict', 'elements_non_echus'))
        self.assertTrue(R.racine(self.d, recente).exists())

    def test_dossiers_jamais_proposes_a_la_suppression(self):
        from agent import portfolio
        portfolio.ensure_schema(self.d) if hasattr(portfolio, 'ensure_schema') else None
        cols = [r[1] for r in self.d.db.execute('PRAGMA table_info(matter_portfolio)')]
        valeurs = {c: '' for c in cols}
        valeurs.update({'matter': 'DOS-001', 'state': 'actif', 'manual_state': '', 'pinned': 0, 'last_external_activity': il_y_a(3000),
                        'last_mail_activity': il_y_a(3000), 'last_document_activity': il_y_a(3000), 'updated': il_y_a(3000)})
        for c in cols:
            if valeurs[c] == '' and c not in ('matter',):
                typ = self.d.db.execute('SELECT type FROM pragma_table_info(?) WHERE name=?', ('matter_portfolio', c)).fetchone()[0]
                valeurs[c] = 0 if 'INT' in typ.upper() else ''
        self.d.db.execute('INSERT OR REPLACE INTO matter_portfolio(%s) VALUES(%s)' % (','.join(cols), ','.join('?' * len(cols))), [valeurs[c] for c in cols])
        self.d.db.commit()
        ligne = next(x for x in C.etat(self.d)['categories'] if x['cle'] == 'dossiers')
        self.assertEqual(ligne['a_examiner'], 1)                            # signalé « à examiner »…
        self.assertFalse(ligne['supprimer'])                                # … jamais proposé à la suppression
        self.assertFalse(ligne['auto_possible'])
        out = self.appel('POST', 'action', {'categorie': 'dossiers', 'action': 'supprimer', 'tous': True, 'confirmation': 'SUPPRIMER 1'})
        self.assertEqual(out['json']['error'], 'action_impossible')
        regl = self.appel('POST', 'reglage', {'revision': 0, 'auto': {'dossiers': True}})
        self.assertEqual(regl['json']['error'], 'purge_impossible')
        self.assertNotIn('data-cons113-action="supprimer" data-categorie="dossiers"', C.section_html(self.d, PREFIX, 'administrateur'))

    def test_purge_automatique_seulement_si_cochee_par_l_administrateur(self):
        rid = self.vieille_reunion()
        self.assertEqual(self.appel('POST', 'reglage', {'revision': 0, 'auto': {'reunions_audio': True}}, qui=DURAND)['status'], '403 Forbidden')
        self.assertEqual(self.appel('POST', 'reglage', {'revision': 5, 'auto': {'reunions_audio': True}})['status'], '409 Conflict')
        ok = self.appel('POST', 'reglage', {'revision': 0, 'auto': {'reunions_audio': True}, 'durees': {'notes_audio': 'jusqua_suppression'}})
        self.assertEqual(ok['status'], '200 OK', ok['json'])
        self.assertEqual(C.etat(self.d)['prochaine_purge'], {'reunions_audio': 1})       # aperçu de la prochaine purge (nombre)
        self.assertEqual(C.maintenance(self.d, stamp=10 ** 9), {'reunions_audio': 1})
        self.assertFalse(R.racine(self.d, rid).exists())
        self.assertEqual(C.maintenance(self.d, stamp=10 ** 9 + 60), {})                 # une fois par jour au plus

    def test_reunion_abandonnee_signalee_puis_supprimee_sur_confirmation(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.d.db.execute("UPDATE reunions56113 SET etat='abandonnee', abandonnee_le=? WHERE id=?", (il_y_a(10), rid))
        self.d.db.commit()
        R.maintenance(self.d)
        self.assertTrue(R.racine(self.d, rid).exists())
        self.assertEqual([x['id'] for x in C.elements(self.d, 'reunions_abandonnees')], [rid])
        ok = self.appel('POST', 'action', {'categorie': 'reunions_abandonnees', 'action': 'supprimer', 'tous': True, 'confirmation': 'SUPPRIMER 1'})
        self.assertEqual(ok['json']['nombre'], 1)
        self.assertFalse(R.racine(self.d, rid).exists())

    def test_dossier_reserve_traite_comme_les_autres_sans_contenu(self):
        rid = self.reunion(qui=DURAND, dossier='DOS-001')
        self.morceau(rid, 0)
        self.d.db.execute("UPDATE reunions56113 SET etat='validee', created=? WHERE id=?", (il_y_a(800), rid))
        self.d.db.commit()
        ligne = next(x for x in C.etat(self.d)['categories'] if x['cle'] == 'reunions_audio')
        self.assertEqual(ligne['a_examiner'], 1)
        self.assertEqual(set(ligne['apercu'][0]), {'id', 'date', 'dossier'})

    def test_notes_supprimees_au_nom_de_l_auteur_apres_confirmation(self):
        N.ensure_schema(self.d)
        n = N.creer(self.d, DURAND[0], DURAND[1], 'Note DURAND', 'Texte fictif', 'DOS-001')
        nid = n['note']['id'] if 'note' in n else n['id']
        self.d.db.execute('UPDATE notes56113 SET modifie=? WHERE id=?', (il_y_a(2000), nid))
        self.d.db.commit()
        self.assertEqual([x['id'] for x in C.elements(self.d, 'notes')], [str(nid)])
        ok = self.appel('POST', 'action', {'categorie': 'notes', 'action': 'supprimer', 'tous': True, 'confirmation': 'SUPPRIMER 1'})
        self.assertEqual(ok['json']['nombre'], 1, ok['json'])
        self.assertIsNone(self.d.db.execute('SELECT 1 FROM notes56113 WHERE id=?', (nid,)).fetchone())

    def test_reglage_et_liste_csv(self):
        self.vieille_reunion()
        out = self.appel('POST', 'reglage', {'revision': 0, 'durees': {'reunions_audio': '30'}})
        self.assertEqual(out['json']['durees']['reunions_audio'], 30)
        self.assertEqual(self.appel('POST', 'reglage', {'revision': 1, 'durees': {'reunions_audio': '0'}})['json']['error'], 'duree_invalide')
        csv = self.appel('GET', 'liste.csv', args={'categorie': 'reunions_audio'})
        self.assertTrue(csv['body'].startswith('identifiant;date;dossier\n'))
        self.assertNotIn('Rendez-vous', csv['body'])
        self.assertEqual(self.appel('GET', 'etat', qui=DURAND)['status'], '403 Forbidden')
        self.assertFalse(C.allowed('collaborateur', 'GET', C.PREFIXE + 'etat'))
        self.assertTrue(C.allowed('administrateur', 'POST', C.PREFIXE + 'action'))

    def test_rubrique_reservee_a_l_administrateur(self):
        from agent import parametres5621 as P
        self.assertIn('donnees', P.ADMIN_ONLY)
        self.assertIn('donnees', P.BUILDERS)


if __name__ == '__main__':
    unittest.main()

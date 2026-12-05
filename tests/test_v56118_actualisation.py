"""5.6.118 (lot F2, audit E01) : « À actualiser » sur les livrables du registre.

Données fictives (DURAND, MARTIN, DOS-001, example.test) ; stockage simulé (``Stockage`` de ``test_v5689_livrables``) ; aucun réseau, aucun
modèle. Une section n'est signalée que si le CONTENU d'une de ses sources a changé (ou si elle a disparu, est illisible, a été corrigée) ;
une nouvelle date de contrôle n'invalide rien ; rien n'est réécrit dans le livrable ; « Toujours à jour » vaut pour un état de la source.
"""
import unittest

import test_v56109_livrables as T109
from test_v5689_livrables import AVOCAT, texte_docx
from agent import actualisation56118 as AC, livrables5689 as liv, livrables_web5689 as web

PIECE_A = '/Dossiers/DEMO/PIECES/Contrat DURAND.docx'
PIECE_B = '/Dossiers/DEMO/PIECES/Avenant MARTIN.docx'


class Base(T109.Base):
    def sources(self):
        self.octets_a = texte_docx('Contrat fictif DURAND.')     # mêmes octets réutilisés : le .docx des essais est daté
        a = self.demande('r1', path=PIECE_A, raw=self.octets_a)
        b = self.demande('r2', path=PIECE_B, raw=texte_docx('Avenant fictif MARTIN.'))
        return a, b

    def livrable(self, a, b):
        """Deux sections : « Faits » (source A) et « Droit » (source B)."""
        doc = self.creer()['document_id']
        p = self.contenu(doc)['payload']
        table = p['blocks'][0]
        table['rows'].append({'id': 'L1', 'cells': ['12 mars', 'Commande', 'Établi', 'Contrat', ''], 'statut': 'trouve', 'source_ids': [a['id']]})
        p['blocks'] = [{'id': 'h1', 'type': 'heading', 'source_ids': [], 'text': 'Faits'}, table,
                       {'id': 'h2', 'type': 'heading', 'source_ids': [], 'text': 'Droit'},
                       {'id': 'p2', 'type': 'paragraph', 'source_ids': [b['id']], 'text': 'L’avenant fictif prolonge le contrat.'}]
        out = self.enregistrer(doc, p, 1)
        self.assertEqual(out['status'], '200 OK', out.get('json'))
        return doc

    def etat(self, doc):
        return AC.etat(self.desk, liv.charger(self.desk, doc))

    def modifier(self, path, texte):
        self.nc.add(path, texte_docx(texte))
        liv.synchroniser_fichiers(self.desk, self.nc)


class AActualiser(Base):
    def test_F2_seule_la_section_dont_la_source_a_change_est_signalee_avec_comparaison(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.assertFalse(self.etat(doc)['a_actualiser'])
        self.modifier(PIECE_A, 'Contrat fictif DURAND, clause 4 modifiée.')
        e = self.etat(doc)
        self.assertTrue(e['a_actualiser'])
        self.assertEqual([s['titre'] for s in e['sections']], ['Faits'])          # « Droit » (source B) n'est pas touchée
        m = e['sections'][0]['sources'][0]
        self.assertEqual((m['ref'], m['motif']), (a['id'], 'modifiee'))
        self.assertEqual(m['comparer']['avant'], a['version_id'])
        nouvelle = liv.charger(self.desk, a['document_id'])
        self.assertEqual(m['comparer']['apres'], nouvelle['version_id'])

    def test_F2_nouvelle_date_ou_nouvel_etag_sans_changement_de_contenu_n_invalide_rien(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.nc.add(PIECE_A, self.octets_a)                              # même contenu, nouvel ETag
        liv.synchroniser_fichiers(self.desk, self.nc)
        self.desk.db.execute("UPDATE prepared_items5689 SET checked_at='2030-01-01T00:00:00+00:00' WHERE id=?", (a['id'],))
        self.desk.db.commit()
        self.assertFalse(self.etat(doc)['a_actualiser'])
        # version remplacée par une version de MÊME empreinte (réinscription) : rien non plus
        row = liv.charger(self.desk, a['document_id'])
        liv._nouvelle_version(self.desk, {'service': 'essai', 'object': 'meme-contenu', 'version': 'v2', 'matter': row['matter_id'], 'title': row['title'],
                                          'path': row['path'], 'sha256': row['sha256'], 'state': 'verified'}, row['document_id'], 'meme-v2', dict(row))
        self.desk.db.commit()
        self.assertFalse(self.etat(doc)['a_actualiser'])

    def test_F2_source_supprimee_ou_illisible(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.desk.db.execute("UPDATE prepared_items5689 SET lifecycle='archived' WHERE id=?", (b['id'],))
        self.desk.db.execute("UPDATE prepared_items5689 SET check_error='relecture_impossible' WHERE id=?", (a['id'],))
        self.desk.db.commit()
        motifs = {s['titre']: s['sources'][0]['motif'] for s in self.etat(doc)['sections']}
        self.assertEqual(motifs, {'Faits': 'illisible', 'Droit': 'supprimee'})

    def test_F2_rien_n_est_reecrit_dans_le_livrable(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        avant = self.contenu(doc)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        self.etat(doc)
        web.actualisation_html(liv.carte(liv.charger(self.desk, doc), *liv._labels(self.desk), (), self.desk, '/p'), '/p')
        apres = self.contenu(doc)
        self.assertEqual((apres['revision'], apres['payload']), (avant['revision'], avant['payload']))

    def test_F2_toujours_a_jour_vaut_pour_cet_etat_de_la_source_seulement(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        m = self.etat(doc)['sections'][0]['sources'][0]
        faux = self.api('livrables/%s/toujours-a-jour' % doc, body={'source': m['ref'], 'signature': 'modifiee:autre'})
        self.assertEqual(faux['status'], '409 Conflict')
        ok = self.api('livrables/%s/toujours-a-jour' % doc, body={'source': m['ref'], 'signature': m['signature']})
        self.assertEqual(ok['status'], '200 OK', ok['body'])
        self.assertFalse(self.etat(doc)['a_actualiser'])
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 3.')             # nouveau changement : de nouveau signalé
        self.assertTrue(self.etat(doc)['a_actualiser'])

    def test_F2_toujours_a_jour_refuse_sans_droit_de_valider(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        m = self.etat(doc)['sections'][0]['sources'][0]
        out = self.api('livrables/%s/toujours-a-jour' % doc, body={'source': m['ref'], 'signature': m['signature']}, who=T109.ASSISTANT)
        self.assertIn(out['status'], ('403 Forbidden',))
        self.assertTrue(self.etat(doc)['a_actualiser'])

    def test_F2_carte_liste_et_fiche_disent_a_actualiser_et_pourquoi(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        carte = liv.carte(liv.charger(self.desk, doc), *liv._labels(self.desk), (), self.desk, '/p')
        self.assertTrue(carte['actualisation']['a_actualiser'])
        self.assertIn('À actualiser', web._ligne(carte, ''))
        html = web.actualisation_html(carte, '/p')
        for attendu in ('À actualiser', 'Pourquoi ?', 'Faits', 'Comparer la source', 'Toujours à jour', 'rien n’est remplacé automatiquement'):
            self.assertIn(attendu, html)
        self.assertNotIn('Droit', html)
        self.assertNotIn('Toujours à jour', web.actualisation_html(carte, '/p', formulaires=False))
        # API du registre : même état
        out = self.js(self.api('livrables', args={'dossier': carte['matter_id']}))
        self.assertTrue(next(c for c in out['items'] if c['document_id'] == doc)['actualisation']['a_actualiser'])

    def test_F2_fiche_du_document_avocat_voit_toujours_a_jour_assistant_non(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        shell = lambda title, body, *x: body
        pages = {}
        for qui in (AVOCAT, T109.ASSISTANT):
            env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1]}
            pages[qui[1]] = web.page_route(env, self.f.c, {'csrf': 'c'}, '/p', '/livrables/' + doc, {}, shell)['body']
        self.assertIn('Pourquoi ?', pages['avocat'])
        self.assertIn('toujours-a-jour', pages['avocat'])
        self.assertIn('Pourquoi ?', pages['assistant'])
        self.assertNotIn('toujours-a-jour', pages['assistant'])

    def test_F2_livrable_non_structure_section_document_entier(self):
        a, _b = self.sources()
        liv.observe(self.desk, {'service': 'essai56118', 'object': 'note-1', 'version': '1', 'document_id': 'note-essai-1', 'matter': a['matter_id'], 'kind': 'note',
                                'title': 'Note fictive DURAND', 'state': 'preparing', 'sources': [a['id']]})
        self.desk.db.commit()
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        e = self.etat('note-essai-1')
        self.assertEqual([s['titre'] for s in e['sections']], [AC.DOCUMENT_ENTIER])

    def test_F2_piece_du_dossier_corrigee_par_l_avocat_remplacee_ou_retiree(self):
        from agent import assertions5689 as AS
        AS.ensure_schema(self.desk)
        a, _b = self.sources()
        quand = '2026-12-01T10:00:00+00:00'
        self.desk.db.execute("INSERT INTO source_versions5689(version_id,cabinet_id,matter,source_id,sha256,importe_le) VALUES('V1','cabinet',?,'P1','aaa',?)",
                             (a['matter_id'], quand))
        liv.observe(self.desk, {'service': 'essai56118', 'object': 'note-2', 'version': '1', 'document_id': 'note-essai-2', 'matter': a['matter_id'], 'kind': 'note',
                                'title': 'Note fictive MARTIN', 'state': 'preparing', 'when': quand, 'sources': ['P1@V1']})
        self.desk.db.commit()
        self.assertFalse(self.etat('note-essai-2')['a_actualiser'])
        self.desk.db.execute("INSERT INTO case_assertions5689(id,cabinet_id,matter,kind,statement,asserted_by,status,version_id,created,updated) "
                             "VALUES('A1','cabinet',?,'fact','Date du contrat fictif','avocate@example.test','validated','V1',?,?)", (a['matter_id'], quand, quand))
        self.desk.db.execute("INSERT INTO assertion_events5689(id,matter,assertion,revision_obtenue,action,acteur,at) VALUES('E1',?,'A1',2,'corriger','avocate@example.test',"
                             "'2026-12-02T09:00:00+00:00')", (a['matter_id'],))
        self.desk.db.commit()
        self.assertEqual(self.etat('note-essai-2')['sections'][0]['sources'][0]['motif'], 'corrigee')
        self.desk.db.execute("UPDATE source_versions5689 SET etat='retiree' WHERE version_id='V1'")
        self.desk.db.commit()
        self.assertEqual(self.etat('note-essai-2')['sections'][0]['sources'][0]['motif'], 'supprimee')

    def test_F2_version_remplacee_du_livrable_ne_porte_pas_l_etat(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.modifier(PIECE_A, 'Contrat fictif DURAND, version 2.')
        courante = liv.charger(self.desk, doc)
        self.desk.db.execute("UPDATE prepared_items5689 SET lifecycle='replaced' WHERE id=?", (courante['id'],))
        self.desk.db.commit()
        self.assertFalse(AC.etat(self.desk, self.desk.db.execute('SELECT * FROM prepared_items5689 WHERE id=?', (courante['id'],)).fetchone())['a_actualiser'])


if __name__ == '__main__':
    unittest.main()

"""5.6.119 (audit 5.6.118, R02) : portée de la vérification des résultats de facturation.

La carte « Résultat à valider » distingue **les fichiers locaux vérifiés** (PDF contrôlé, projet .eml : présents et de même empreinte) et
**l'état chez le prestataire** ; « Vérifier chez le prestataire » relit, dans le travail de fond, le devis Invoice Ninja (toujours brouillon,
même client, même PDF) et le projet de courriel dans « Brouillons » (présent, même destinataire, même pièce jointe). Un échec ou une
indisponibilité donne « vérification distante incomplète », sans aucune réémission (ni devis, ni client, ni dépôt IMAP).

Invoice Ninja simulé (``tests/profils_simule/invoice_ninja_api.py``, 127.0.0.1) et boîte IMAP simulée de ``test_v56118_factures`` ; données
fictives (SAS KERVILAC, example.test). Exécuter avec PYTHONPATH=<racine>:<racine>/tests.
"""
import hashlib
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import test_v56118_factures as TF
from agent import factures56118 as F
from agent import invoice_ninja56118 as N
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]


class Base(TF.Base):
    def resultat_pret(self):
        """Devis préparé de bout en bout : brouillon Invoice Ninja, PDF contrôlé, projet de courriel dans « Brouillons »."""
        ident = self.devis_pret()
        self.preparer(ident)
        self.assertEqual(self.travailler(), 1)
        v = self.vue(ident)
        self.assertEqual(v['etat'], 'a_valider', v['message'])
        return ident

    def verifier(self, ident, cle='cle-verifier-0001'):
        return F.verifier_distant(self.desk, self.acteur, ident, {'cle': cle})

    def verifier_et_travailler(self, ident, cle='cle-verifier-0001'):
        r = self.verifier(ident, cle)
        self.assertEqual(r['verification'], 'en_cours')
        self.assertEqual(self.travailler(), 1)
        return self.vue(ident)['verification_distante']

    def points(self, vd):
        return {p['id']: (p['etat'], p['motif']) for p in vd['points']}

    def devis(self):
        return next(iter(self.ninja.objets['quotes'].values()))

    def figer(self):
        """État distant avant vérification : écritures Invoice Ninja et dépôts IMAP (aucun ne doit s'ajouter)."""
        return list(self.ninja.ecritures()), sum(len(v) for v in TF.FausseBoite.boites.values())


# ================================================================================================ deux portées sur la carte
class Portees(Base):
    def test_carte_distingue_fichiers_locaux_et_etat_chez_le_prestataire(self):
        ident = self.resultat_pret()
        v = self.vue(ident)
        self.assertEqual(v['verification_locale']['etat'], 'verifies')
        self.assertEqual([(f['genre'], f['etat']) for f in v['verification_locale']['fichiers']], [('PDF contrôlé', 'identique')])
        self.assertEqual(v['verification_locale']['message'], F.VERIF_LOCALE['verifies'])
        self.assertIsNone(v['verification_distante'])                      # jamais revérifié depuis la préparation
        self.assertTrue(v['verification_distante_possible'])

    def test_fichier_local_modifie_signale_sans_reseau(self):
        ident = self.resultat_pret()
        res = self.vue(ident)['resultat']
        p = Path(self.desk.c['state_dir']) / 'factures56118' / ident / res['pdf']['nom']
        p.write_bytes(p.read_bytes() + b'\n% ajout')
        avant = len(self.ninja.requetes)
        v = self.vue(ident)
        self.assertEqual((v['verification_locale']['etat'], v['verification_locale']['fichiers'][0]['etat']), ('a_reverifier', 'modifie'))
        self.assertEqual(len(self.ninja.requetes), avant)                  # la portée locale ne contacte jamais le prestataire
        p.unlink()
        self.assertEqual(self.vue(ident)['verification_locale']['fichiers'][0]['etat'], 'absent')

    def test_projet_eml_compte_dans_les_fichiers_locaux(self):
        with patch.object(F, 'BOITE', None):
            ident = self.resultat_pret()
            v = self.vue(ident)
        self.assertEqual([f['genre'] for f in v['verification_locale']['fichiers']], ['PDF contrôlé', 'Projet de courriel (.eml)'])
        self.assertEqual(v['verification_locale']['etat'], 'verifies')

    def test_avant_tout_depot_rien_a_verifier_a_distance(self):
        ident = self.devis_pret()
        self.assertFalse(self.vue(ident)['verification_distante_possible'])
        with self.assertRaises(Stop) as ctx:
            self.verifier(ident)
        self.assertEqual(str(ctx.exception), 'etat_incompatible')


# ================================================================================================ relecture distante
class Relecture(Base):
    def test_tout_conforme_lecture_seule_aucune_reemission(self):
        ident = self.resultat_pret()
        ecritures, depots = self.figer()
        version = self.vue(ident)['version']
        etat_fiche = self.vue(ident)['etat']
        vd = self.verifier_et_travailler(ident)
        self.assertEqual(vd['etat'], 'complete', vd)
        self.assertEqual(vd['libelle'], F.VERIF_ETATS['complete'])
        self.assertEqual(self.points(vd), {'brouillon_statut': ('conforme', ''), 'brouillon_client': ('conforme', ''), 'brouillon_pdf': ('conforme', ''),
                                           'courriel_present': ('conforme', ''), 'courriel_destinataire': ('conforme', ''), 'courriel_piece': ('conforme', '')})
        self.assertEqual(self.figer(), (ecritures, depots))                # rien de recréé, rien de redéposé
        self.assertEqual(self.ninja.interdites, [])
        self.assertIn(('GET', '/api/v1/quotes/' + self.devis()['id']), self.ninja.requetes)
        self.assertIn(('GET', '/api/v1/quotes/%s/download' % self.devis()['id']), self.ninja.requetes)
        v = self.vue(ident)
        self.assertEqual(v['etat'], etat_fiche)                            # l'état de la fiche ne change pas
        self.assertGreater(v['version'], version)
        self.assertTrue(vd['faite_le'])
        self.assertNotIn('auteur', vd)
        self.assertNotIn('jeton', vd)
        # validation toujours possible après la vérification (nouvelle version de la carte)
        valide = F.valider(self.desk, self.acteur, ident, {'version': v['version']})
        self.assertEqual(valide['etat'], 'validee')
        self.assertEqual(valide['verification_distante']['etat'], 'complete')

    def test_devis_emis_client_change_pdf_change_ecarts_nommes(self):
        ident = self.resultat_pret()
        d = self.devis()
        d['status_id'] = '2'                                               # émis dans l'outil par quelqu'un
        d['client_id'] = 'cli9999'
        self.ninja.pdf_altere = True                                       # le PDF rendu porte un autre total
        vd = self.verifier_et_travailler(ident)
        self.assertEqual(vd['etat'], 'ecarts')
        p = self.points(vd)
        self.assertEqual(p['brouillon_statut'], ('ecart', 'statut_change'))
        self.assertEqual(p['brouillon_client'], ('ecart', 'client_change'))
        self.assertEqual(p['brouillon_pdf'], ('ecart', 'pdf_different'))
        libelles = {x['id']: x['motif_libelle'] for x in vd['points']}
        self.assertEqual(libelles['brouillon_statut'], F.VERIF_MOTIFS['statut_change'])
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')            # aucune décision prise à la place de l'avocat

    def test_pdf_regenere_concordant_dit_tel_quel(self):
        ident = self.resultat_pret()
        reel = N.relire

        def regenere(*a, **k):
            lu = reel(*a, **k)
            lu['pdf'] = lu['pdf'] + b'\n'                                 # autres octets, même contenu lisible
            return lu
        with patch.object(N, 'relire', side_effect=regenere):
            vd = self.verifier_et_travailler(ident)
        self.assertEqual(self.points(vd)['brouillon_pdf'], ('ecart', 'pdf_regenere'))

    def test_devis_supprime_dans_l_outil(self):
        ident = self.resultat_pret()
        self.ninja.objets['quotes'].clear()
        vd = self.verifier_et_travailler(ident)
        self.assertEqual(vd['etat'], 'ecarts')
        self.assertEqual(self.points(vd)['brouillon_statut'], ('ecart', 'objet_absent'))

    def test_prestataire_injoignable_verification_incomplete_sans_reemission(self):
        ident = self.resultat_pret()
        ecritures, depots = self.figer()
        self.ninja.arreter()
        vd = self.verifier_et_travailler(ident)
        self.assertEqual(vd['etat'], 'incomplete')
        self.assertTrue(vd['message'].startswith('Vérification distante incomplète'))
        self.assertEqual(self.points(vd)['brouillon_statut'], ('indisponible', 'prestataire_indisponible'))
        self.assertEqual(self.points(vd)['courriel_present'], ('conforme', ''))   # l'autre portée reste relue
        self.assertEqual(vd['note'], F.VERIF_NOTE)
        self.assertEqual(self.figer(), (ecritures, depots))
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='facture56118' AND status='pending'").fetchone()[0], 0)
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')

    def test_jeton_refuse_acces_refuse(self):
        ident = self.resultat_pret()
        self.ninja.jeton = 'autre-jeton-fictif'
        vd = self.verifier_et_travailler(ident)
        self.assertEqual((vd['etat'], self.points(vd)['brouillon_statut']), ('incomplete', ('indisponible', 'acces_refuse')))

    def test_politique_ou_configuration_absente_incomplete(self):
        ident = self.resultat_pret()
        self.desk.c['invoice_ninja']['enabled'] = False
        vd = self.verifier_et_travailler(ident)
        self.assertEqual((vd['etat'], self.points(vd)['brouillon_statut']), ('incomplete', ('indisponible', 'prestataire_indisponible')))

    def test_relecture_sans_accord_d_ecriture(self):
        """La relecture n'écrit rien : elle reste possible quand l'accord d'écriture a été retiré depuis."""
        ident = self.resultat_pret()
        self.desk.c['invoice_ninja']['write_enabled'] = False
        vd = self.verifier_et_travailler(ident)
        self.assertEqual(vd['etat'], 'complete', vd)

    def test_projet_de_courriel_supprime_ou_modifie(self):
        ident = self.resultat_pret()
        TF.FausseBoite.boites['Drafts'].clear()
        vd = self.verifier_et_travailler(ident, 'cle-verifier-0002')
        self.assertEqual((vd['etat'], self.points(vd)['courriel_present']), ('ecarts', ('ecart', 'courriel_absent')))
        self.assertNotIn('courriel_piece', self.points(vd))
        self.assertEqual(TF.FausseBoite.boites['Drafts'], [])             # jamais redéposé

    def test_destinataire_et_piece_jointe_changes(self):
        ident = self.resultat_pret()
        m = TF.FausseBoite.boites['Drafts'][0]
        from email import policy
        from email.message import EmailMessage
        autre = EmailMessage(policy=policy.default)
        autre['To'] = 'autre@example.test'
        autre['Subject'] = m.subject
        autre['Message-ID'] = m.mid
        autre.set_content('Texte fictif.')
        autre.add_attachment(b'%PDF-1.4 autre\n%%EOF', maintype='application', subtype='pdf', filename='autre.pdf')
        m.msg = autre
        m.flags = set()
        vd = self.verifier_et_travailler(ident)
        p = self.points(vd)
        self.assertEqual((p['courriel_present'], p['courriel_destinataire'], p['courriel_piece']),
                         (('ecart', 'plus_brouillon'), ('ecart', 'destinataire_change'), ('ecart', 'piece_changee')))

    def test_messagerie_injoignable_incomplete(self):
        ident = self.resultat_pret()
        with patch.object(TF.FausseBoite, 'search', side_effect=OSError('injoignable')):
            vd = self.verifier_et_travailler(ident)
        self.assertEqual((vd['etat'], self.points(vd)['courriel_present']), ('incomplete', ('indisponible', 'messagerie_indisponible')))

    def test_saisie_guidee_non_verifiable_a_distance(self):
        ident = self.resultat_pret()
        res = json.loads(self.desk.db.execute('SELECT resultat_json FROM factures56118 WHERE id=?', (ident,)).fetchone()[0])
        res['brouillon'].update(comment='saisi_par_avocat', id='')
        self.desk.db.execute('UPDATE factures56118 SET resultat_json=? WHERE id=?', (json.dumps(res), ident))
        self.desk.db.commit()
        avant = len(self.ninja.requetes)
        vd = self.verifier_et_travailler(ident)
        self.assertEqual((vd['etat'], self.points(vd)['brouillon_statut']), ('incomplete', ('non_verifiable', 'saisie_guidee')))
        self.assertEqual(len(self.ninja.requetes), avant)

    def test_droit_retire_avant_la_relecture(self):
        ident = self.resultat_pret()
        self.verifier(ident)
        avant = len(self.ninja.requetes)
        with patch.object(N, '_droit', side_effect=Stop('role_insuffisant')):
            self.travailler()
        vd = self.vue(ident)['verification_distante']
        self.assertEqual((vd['etat'], vd['motif'], vd['points']), ('incomplete', 'droit_retire', []))
        self.assertEqual(len(self.ninja.requetes), avant)


# ================================================================================================ demande : idempotence, travail, route
class Demande(Base):
    def test_idempotence_et_une_seule_verification_a_la_fois(self):
        ident = self.resultat_pret()
        r1 = self.verifier(ident, 'cle-verifier-aaaa')
        self.assertEqual(self.verifier(ident, 'cle-verifier-aaaa'), r1)    # même clé : même reçu, pas de second travail
        with self.assertRaises(Stop) as ctx:
            self.verifier(ident, 'cle-verifier-bbbb')
        self.assertEqual(str(ctx.exception), 'verification_deja_en_cours')
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='facture56118' AND status='pending'").fetchone()[0], 1)
        self.assertEqual(self.vue(ident)['verification_distante']['etat'], 'en_cours')
        self.assertEqual(self.travailler(), 1)
        self.assertEqual(self.vue(ident)['verification_distante']['etat'], 'complete')
        self.verifier(ident, 'cle-verifier-cccc')                           # une nouvelle vérification après la précédente

    def test_travail_annule_jamais_affiche_en_cours(self):
        ident = self.resultat_pret()
        r = self.verifier(ident)
        self.desk.db.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (r['job'],))
        self.desk.db.commit()
        vd = self.vue(ident)['verification_distante']
        self.assertEqual((vd['etat'], vd['motif']), ('incomplete', 'travail_interrompu'))
        self.verifier(ident, 'cle-verifier-apres-annulation')             # reprise possible

    def test_travail_perime_sans_effet(self):
        ident = self.resultat_pret()
        self.verifier(ident)
        args = json.loads(self.desk.db.execute("SELECT args FROM jobs WHERE kind='facture56118' AND status='pending'").fetchone()[0])
        self.assertEqual(F.executer(self.desk, dict(args, jeton='autre')), {'etat': 'perimee'})

    def test_route_api_202_puis_vue(self):
        ident = self.resultat_pret()
        env = {'REQUEST_METHOD': 'POST'}
        with patch('agent.web440.check_post', return_value={'cle': 'cle-route-verifier-01'}), \
                patch('agent.web567.actor', return_value=self.acteur):
            out = F.api(env, self.desk, {}, '', 'm56118/factures/%s/verifier' % ident, {}, 'POST')
            self.assertEqual(out['status'], '202 Accepted', out['body'])
            again = F.api(env, self.desk, {}, '', 'm56118/factures/%s/verifier' % ident, {}, 'POST')
            self.assertEqual(again['status'], '202 Accepted')
            with patch('agent.web440.check_post', return_value={'cle': 'cle-route-verifier-02'}):
                conflit = F.api(env, self.desk, {}, '', 'm56118/factures/%s/verifier' % ident, {}, 'POST')
            self.assertEqual(conflit['status'], '409 Conflict')
            self.assertEqual(json.loads(conflit['body'])['message'], F.MESSAGES['verification_deja_en_cours'])
            vue = F.api({'REQUEST_METHOD': 'GET'}, self.desk, {}, '', 'm56118/factures/%s' % ident, {}, 'GET')
        d = json.loads(vue['body'])
        self.assertEqual((d['verification_distante']['etat'], d['verification_locale']['etat']), ('en_cours', 'verifies'))

    def test_messages_dans_les_tables(self):
        for dico in (F.VERIF_ETATS, F.VERIF_POINTS, F.VERIF_POINT_ETATS, F.VERIF_MOTIFS, F.VERIF_LOCALE):
            for v in dico.values():
                self.assertTrue(v and v[0].isupper() and not re.search(r'\b[a-z]+_[a-z_]+\b', v), v)
        self.assertIn('rien_a_verifier_a_distance', F.MESSAGES)
        self.assertEqual(F.STATUTS['verification_deja_en_cours'], '409 Conflict')


# ================================================================================================ écran
class Ecran(unittest.TestCase):
    def test_script_de_la_carte(self):
        js = (ROOT / 'agent' / 'static' / 'v56118-factures.js').read_text(encoding='utf-8')
        for attendu in ('Fichiers locaux vérifiés', 'État chez le prestataire', 'Vérifier chez le prestataire', "self.envoyer('verifier'",
                        'verification_distante', 'verification_locale', "vd.etat === 'en_cours'"):
            self.assertIn(attendu, js)
        self.assertNotIn('innerHTML', js)
        # la reprise sur un résultat partiel (B118-07) n'est pas défaite
        self.assertIsNotNone(re.search(r"if \(v\.etat === 'incertain' \|\|(.{0,260})\) \{", js, re.S))


if __name__ == '__main__':
    unittest.main()

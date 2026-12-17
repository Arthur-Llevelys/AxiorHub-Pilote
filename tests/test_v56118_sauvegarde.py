"""5.6.118 (lot F, F1) : sauvegarde sûre des zones de rédaction.

- S1 brouillon de la messagerie : numéro de commande stable (même clé → même résultat, un seul dépôt IMAP), clé réutilisée pour un autre
  contenu refusée, échec sans effet → clé réessayable, réservation abandonnée → brouillon retrouvé par sa clé, reçus sans contenu ;
- S2 deux onglets : un brouillon précédent disparu n'entraîne jamais la suppression de l'autre version ; dépôt à part, comparaison
  proposée (texte de l'autre onglet) ; réponse perdue de la MÊME rédaction : dépôt intermédiaire remplacé ; précédent absent : dit ;
  clients antérieurs (sans clé ni repère) : comportement inchangé ;
- S3 notes d'Aujourd'hui : même clé → même effet (rejoué), révision attendue → 409 avec le texte en place, jamais d'écrasement ;
- S4 module commun v56118-sauvegarde.js (Node.js) : clés stables, copie locale limitée au compte et au poste, durée de conservation,
  purge à l'ouverture et à la déconnexion, stockage bloqué sans erreur, comparaison ligne à ligne, ligne d'état seulement au reçu ;
- S5 chargement : script servi et déclaré, avant les zones, feuille dans le paquet, textes dans les quatre langues, aucun HTML injecté.
Données fictives (DURAND, MARTIN, DOS-001, example.test), aucun réseau.
"""
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent.common import Stop
import test_v5628 as t5628

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'


def _msg(uid):
    return BytesParser(policy=policy.default).parsebytes(t5628.WebBox.store['Drafts'][int(uid)][1])


def _appends():
    return [x for x in t5628.WebBox.log if x[0] == 'APPEND']


# ---------------------------------------------------------------------------------------------------- S1 numéro de commande
class Brouillon(t5628.Webmail):
    def corps(self, **extra):
        base = {'mode': 'nouveau', 'to': 'durand@example.test', 'subject': 'Rendez-vous DURAND', 'html': '<p>Bonjour Madame DURAND,</p>'}
        base.update(extra)
        return base

    def test_S1_meme_cle_meme_resultat_un_seul_depot(self):
        from agent import webmail5628 as w
        corps = self.corps(cle='b-' + 'a' * 32, redaction='r-' + '1' * 32)
        un = w.save(self.desk, dict(corps))
        deux = w.save(self.desk, dict(corps))                                       # nouvel essai après une réponse perdue
        self.assertEqual(len(_appends()), 1)
        self.assertEqual((deux['uid'], deux['uidvalidity']), (un['uid'], un['uidvalidity']))
        self.assertTrue(deux.get('rejoue'))
        m = _msg(un['uid'])
        self.assertEqual((m['X-AxiorHub-Cle'], m['X-AxiorHub-Redaction']), ('b-' + 'a' * 32, 'r-' + '1' * 32))

    def test_S1_cle_reutilisee_pour_un_autre_contenu_refusee(self):
        from agent import webmail5628 as w
        w.save(self.desk, self.corps(cle='b-' + 'b' * 32))
        with self.assertRaisesRegex(Stop, 'cle_idempotence_deja_utilisee'):
            w.save(self.desk, self.corps(cle='b-' + 'b' * 32, html='<p>Autre texte</p>'))
        self.assertEqual(len(_appends()), 1)
        with self.assertRaisesRegex(Stop, 'cle_idempotence_invalide'):
            w.save(self.desk, self.corps(cle='x'))

    def test_S1_echec_sans_effet_cle_reessayable(self):
        from agent import webmail5628 as w
        corps = self.corps(cle='b-' + 'c' * 32)
        with patch.object(t5628.Conn, 'append', lambda *a: ('NO', [b'plein'])):
            with self.assertRaisesRegex(Stop, 'append_imap_incertain'):
                w.save(self.desk, dict(corps))
        out = w.save(self.desk, dict(corps))                                       # même clé : réservation libérée, dépôt fait
        self.assertIn(int(out['uid']), t5628.WebBox.store['Drafts'])
        self.assertFalse(out.get('rejoue'))

    def test_S1_reservation_abandonnee_brouillon_retrouve_par_sa_cle(self):
        from agent import webmail5628 as w
        from agent import sauvegarde56118 as S
        corps = self.corps(cle='b-' + 'd' * 32)
        out = w.save(self.desk, dict(corps))
        from datetime import timedelta
        self.desk.db.execute("UPDATE sauvegarde56118_recus SET etat='en_cours', reponse='{}', cree=?", (S._iso(S._maintenant() - timedelta(minutes=10)),))
        self.desk.db.commit()
        encore = w.save(self.desk, dict(corps))                                    # coupure simulée après le dépôt : rien n'est redéposé
        self.assertEqual(encore['uid'], out['uid'])
        self.assertEqual(len(_appends()), 1)
        self.desk.db.execute("UPDATE sauvegarde56118_recus SET etat='en_cours', cree=?", (S._iso(),))
        self.desk.db.commit()
        with self.assertRaisesRegex(Stop, 'enregistrement_en_cours'):           # demande encore en cours : jamais deux fois en parallèle
            w.save(self.desk, dict(corps))

    def test_S1_recu_sans_contenu(self):
        from agent import webmail5628 as w
        w.save(self.desk, self.corps(cle='b-' + 'e' * 32, subject='Succession MARTIN', html='<p>Texte confidentiel DURAND</p>',
                                     files=[{'name': 'bordereau MARTIN.txt', 'type': 'text/plain', 'data': 'Tm90ZQ==', 'cle': 'p1'}]))
        lignes = [tuple(r) for r in self.desk.db.execute('SELECT * FROM sauvegarde56118_recus')]
        self.assertEqual(len(lignes), 1)
        brut = re.sub(r'<[^<>]+@example\.test>', '<message-id>', json.dumps(lignes, ensure_ascii=False))   # Message-ID : identifiant
        for interdit in ('MARTIN', 'DURAND', 'confidentiel', 'example.test', 'bordereau'):
            self.assertNotIn(interdit, brut)
        rejoue = w.save(self.desk, self.corps(cle='b-' + 'e' * 32, subject='Succession MARTIN', html='<p>Texte confidentiel DURAND</p>',
                                              files=[{'name': 'bordereau MARTIN.txt', 'type': 'text/plain', 'data': 'Tm90ZQ==', 'cle': 'p1'}]))
        self.assertEqual([p['name'] for p in rejoue['pieces']], ['bordereau MARTIN.txt'])   # nom relu dans le brouillon, pas dans le reçu
        self.assertEqual(rejoue['pieces'][0]['origines'], [{'type': 'local', 'cle': 'p1'}])

    def test_S1_tables_declarees_a_l_export(self):
        from agent import export5688
        self.assertIn('sauvegarde56118', export5688.MODULES_DECLARANTS)
        from agent import sauvegarde56118 as S
        self.assertEqual([t for t, _ in S.EXPORT_EXCLUES], ['sauvegarde56118_recus'])


# ---------------------------------------------------------------------------------------------------- S2 deux onglets
class DeuxOnglets(t5628.Webmail):
    def setUp(self):
        super().setUp()
        t5628.WebBox.store['Drafts'][40] = (set(), t5628._raw('cabinet@example.test', 'durand@example.test', 'Autre brouillon', 'x', '<d40@x>'))   # un UID n'est jamais réattribué

    def ecrire(self, texte, **extra):
        from agent import webmail5628 as w
        base = {'mode': 'nouveau', 'to': 'martin@example.test', 'subject': 'Dossier DOS-001', 'html': '<p>%s</p>' % texte}
        base.update(extra)
        return w.save(self.desk, base)

    def test_S2_autre_onglet_jamais_supprime_comparaison_proposee(self):
        depart = self.ecrire('Version de départ', redaction='r-onglet-a-0001', cle='b-' + '0' * 32)
        a = self.ecrire('Texte de l’onglet A', redaction='r-onglet-a-0001', cle='b-' + '1' * 32,
                        draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertNotIn(int(depart['uid']), t5628.WebBox.store['Drafts'])          # même rédaction : remplacé comme avant
        b = self.ecrire('Texte de l’onglet B', redaction='r-onglet-b-0002', cle='b-' + '2' * 32,
                        draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])   # l'onglet B partait du même brouillon
        self.assertIn(int(a['uid']), t5628.WebBox.store['Drafts'])                  # la version de l'onglet A n'est pas supprimée
        self.assertIn(int(b['uid']), t5628.WebBox.store['Drafts'])                  # celle de B est enregistrée à part
        self.assertEqual(b['conflit'], 'brouillon_modifie_ailleurs')
        self.assertEqual(b['autre']['uid'], a['uid'])
        self.assertIn('Texte de l’onglet A', b['autre']['texte'])
        self.assertEqual(b['autre']['dossier'], 'Drafts')
        self.assertFalse(any(x[:2] == ('UID', 'STORE') and x[2] == a['uid'] for x in t5628.WebBox.log))
        suite = self.ecrire('Texte de l’onglet B, suite', redaction='r-onglet-b-0002', cle='b-' + '3' * 32,
                            draft_uid=b['uid'], draft_uidvalidity=b['uidvalidity'])
        self.assertNotIn('conflit', suite)                                           # B continue sur sa propre version
        self.assertIn(int(a['uid']), t5628.WebBox.store['Drafts'])
        rejoue = self.ecrire('Texte de l’onglet B', redaction='r-onglet-b-0002', cle='b-' + '2' * 32,
                             draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertEqual(rejoue['conflit'], 'brouillon_modifie_ailleurs')            # réponse perdue : la comparaison est rendue de nouveau
        self.assertTrue(rejoue['rejoue'])

    def test_S2_derniere_version_de_l_autre_onglet(self):
        depart = self.ecrire('Départ', redaction='r-onglet-a-0001')
        a1 = self.ecrire('A première', redaction='r-onglet-a-0001', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        a2 = self.ecrire('A deuxième', redaction='r-onglet-a-0001', draft_uid=a1['uid'], draft_uidvalidity=a1['uidvalidity'])
        b = self.ecrire('B', redaction='r-onglet-b-0002', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertEqual(b['autre']['uid'], a2['uid'])
        self.assertIn('A deuxième', b['autre']['texte'])

    def test_S2_reponse_perdue_de_la_meme_redaction_remplacee(self):
        depart = self.ecrire('Départ', redaction='r-onglet-a-0001', cle='b-' + '4' * 32)
        perdu = self.ecrire('Suite dont la réponse s’est perdue', redaction='r-onglet-a-0001', cle='b-' + '5' * 32,
                            draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        # le navigateur n'a pas reçu « perdu » : il renvoie depuis « départ », avec un texte qui a encore changé (nouvelle clé)
        apres = self.ecrire('Suite complétée', redaction='r-onglet-a-0001', cle='b-' + '6' * 32,
                            draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertNotIn('conflit', apres)
        self.assertNotIn(int(perdu['uid']), t5628.WebBox.store['Drafts'])           # dépôt intermédiaire de la même rédaction : remplacé
        self.assertEqual(sorted(t5628.WebBox.store['Drafts']), [40, int(apres['uid'])])

    def test_S2_precedent_absent_dit(self):
        depart = self.ecrire('Départ', redaction='r-onglet-a-0001')
        t5628.WebBox.store['Drafts'].pop(int(depart['uid']))                       # envoyé ou supprimé ailleurs, sans remplaçant
        t5628.WebBox.store['Drafts'][90] = t5628.WebBox.store['Drafts'][40]         # (faux serveur : UID suivant jamais réattribué)
        out = self.ecrire('Encore', redaction='r-onglet-a-0001', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertTrue(out['precedent_absent'])
        self.assertNotIn('conflit', out)
        self.assertIn(int(out['uid']), t5628.WebBox.store['Drafts'])

    def test_S2_marque_supprime_non_efface_vaut_disparu(self):
        depart = self.ecrire('Départ', redaction='r-onglet-a-0001')
        a = self.ecrire('A', redaction='r-onglet-a-0001', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        t5628.WebBox.store['Drafts'][int(depart['uid'])] = ({'\\Deleted'}, t5628.WebBox.store['Drafts'][int(a['uid'])][1])
        b = self.ecrire('B', redaction='r-onglet-b-0002', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertEqual(b.get('conflit'), 'brouillon_modifie_ailleurs')

    def test_S2_client_anterieur_comportement_inchange(self):
        depart = self.ecrire('Départ')
        self.assertNotIn('X-AxiorHub-Redaction', _msg(depart['uid']))
        t5628.WebBox.store['Drafts'].pop(int(depart['uid']))
        t5628.WebBox.store['Drafts'][90] = t5628.WebBox.store['Drafts'][40]
        out = self.ecrire('Encore', draft_uid=depart['uid'], draft_uidvalidity=depart['uidvalidity'])
        self.assertEqual(set(out) - {'uid', 'uidvalidity', 'message_id', 'pieces', 'message'}, set())
        self.assertEqual(_msg(out['uid'])['X-AxiorHub-Remplace'], depart['uid'])

    def test_S2_en_tetes_internes_retires_a_l_envoi(self):
        source = (ROOT / 'agent' / 'send490.py').read_text(encoding='utf-8')
        self.assertIn("lower.startswith('x-axiorhub')", source)                     # Cle, Redaction, Remplace : jamais envoyés

    def test_S2_route_api_transmet_cle_et_repere(self):
        from agent import webmail5628 as w
        vus = []
        with patch.object(w, 'save', lambda desk, data, owner, acteur=None: vus.append(data) or {'uid': '1'}), \
                patch.object(w, '_corps', lambda env, auth: {'cle': 'b-' + '7' * 32, 'redaction': 'r-onglet-a-0001', 'mode': 'nouveau'}), \
                patch('agent.web567.actor', lambda env: ('avocat@example.test', 'avocat')):
            w.api({}, self.desk, {}, '/p', 'm5628/brouillon', {}, 'POST')
        self.assertEqual((vus[0]['cle'], vus[0]['redaction']), ('b-' + '7' * 32, 'r-onglet-a-0001'))


# ---------------------------------------------------------------------------------------------------- S3 notes
import test_v56113_notes as tn   # noqa: E402


class Notes(tn.Application):
    def test_S3_meme_cle_rejoue_revision_attendue_409_sans_ecrasement(self):
        st, n, _ = self.json('m56113/notes/creer', 'POST', {'titre': 'Réunion DURAND', 'texte': 'Point 1', 'dossier': 'DOS-001', 'cle': self.cle('a')})
        self.assertTrue(st.startswith('200'), n)
        corps = {'id': n['id'], 'revision': n['revision'], 'titre': 'Réunion DURAND', 'texte': 'Point 1\nPoint 2', 'cle': self.cle('b')}
        st, un, _ = self.json('m56113/notes/enregistrer', 'POST', dict(corps))
        self.assertTrue(st.startswith('200'), un)
        st2, deux, _ = self.json('m56113/notes/enregistrer', 'POST', dict(corps))   # nouvel essai : même clé, même effet
        self.assertTrue(st2.startswith('200'), deux)
        self.assertEqual(deux['revision'], un['revision'])
        autre = dict(corps, texte='Point 1\nAutre onglet', cle=self.cle('c'))          # autre onglet resté sur la révision lue
        st3, conflit, _ = self.json('m56113/notes/enregistrer', 'POST', autre)
        self.assertTrue(st3.startswith('409'), conflit)
        self.assertEqual(conflit['texte'], 'Point 1\nPoint 2')                       # texte en place rendu pour la comparaison
        st4, relue, _ = self.json('m56113/notes/note', 'GET', None, query='id=%d' % n['id'])
        self.assertEqual(relue['texte'], 'Point 1\nPoint 2')                         # rien n'est écrasé


# ---------------------------------------------------------------------------------------------------- S4 module commun (Node.js)
NOEUD = r'''
const assert = require('assert');
const store = new Map();
let bloque = false;
const ls = {
  get length() { if (bloque) throw new Error('bloque'); return store.size; },
  key(i) { if (bloque) throw new Error('bloque'); return Array.from(store.keys())[i]; },
  getItem(k) { if (bloque) throw new Error('bloque'); return store.has(k) ? store.get(k) : null; },
  setItem(k, v) { if (bloque) throw new Error('bloque'); store.set(k, String(v)); },
  removeItem(k) { if (bloque) throw new Error('bloque'); store.delete(k); }
};
const metas = { 'axiorhub-compte': 'abc123def456', 'axiorhub-prefix': '/p', 'axiorhub-csrf': 'jeton' };
const ecouteurs = {};
function noeud(tag) {
  return { tag, children: [], attrs: {}, textContent: '', className: '', classList: { toggle() {}, add() {}, remove() {} },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; }, appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
    insertBefore(c) { this.children.push(c); c.parentNode = this; return c; }, removeChild(c) { this.children = this.children.filter(x => x !== c); },
    addEventListener() {}, querySelector() { return null; } };
}
global.window = {
  localStorage: ls, crypto: require('crypto').webcrypto, navigator: { onLine: true },
  setTimeout: (f, ms) => setTimeout(f, ms), clearTimeout: (t) => clearTimeout(t),
  addEventListener(n, f) { (ecouteurs[n] = ecouteurs[n] || []).push(f); }, removeEventListener() {}, confirm: () => true,
  document: {
    readyState: 'complete', visibilityState: 'visible', documentElement: { lang: 'fr' },
    querySelector(s) { const m = /meta\[name="([^"]+)"\]/.exec(s); return m && metas[m[1]] !== undefined ? { getAttribute: () => metas[m[1]] } : null; },
    getElementById(id) { return id === 'l5631-msg' ? { textContent: JSON.stringify({ 'js.sauv118.enregistre': 'Saved at {heure}' }) } : null; },
    addEventListener(n, f) { (ecouteurs['doc:' + n] = ecouteurs['doc:' + n] || []).push(f); }, createElement: noeud
  }
};
require(process.argv[2]);
const S = window.axSauvegarde118;
(async () => {
  // clés stables : même signature → même clé ; contenu changé → nouvelle clé ; après un reçu → nouvelle clé
  const k = S.cles('t');
  const a = k.pour({ texte: 'x', revision: 1 });
  assert.strictEqual(k.pour({ texte: 'x', revision: 1 }), a);
  const b = k.pour({ texte: 'y', revision: 1 });
  assert.notStrictEqual(b, a);
  k.acquitter();
  assert.notStrictEqual(k.pour({ texte: 'y', revision: 1 }), b);
  assert.match(a, /^t-[0-9a-f]{32}$/);
  // copie locale : clé du compte et du préfixe, datée, 7 jours
  assert.strictEqual(S.copie.ecrire('n113', 7, { texte: 'Note DURAND' }, 3), true);
  const cle = S.copie.cle('n113', 7);
  assert.strictEqual(cle, 'ax118:/p:abc123def456:n113:7');
  const lu = S.copie.lire('n113', 7);
  assert.strictEqual(lu.contenu.texte, 'Note DURAND');
  assert.strictEqual(lu.base, 3);
  assert.ok(lu.expire - lu.t === 7 * 24 * 3600 * 1000);
  metas['axiorhub-compte'] = 'autrecompte01';
  assert.strictEqual(S.copie.lire('n113', 7), null);                     // autre compte sur le même poste : rien
  metas['axiorhub-compte'] = 'abc123def456';
  // périmée : retirée à la lecture et à la purge d'ouverture ; anciennes copies des notes : durée de conservation
  store.set('ax118:/p:abc123def456:n113:8', JSON.stringify({ v: 1, t: 1, expire: 2, contenu: {} }));
  store.set('n113-brouillon:/p:ancien:9', JSON.stringify({ texte: 'vieux', t: Date.now() - 8 * 24 * 3600 * 1000 }));
  store.set('n113-brouillon:/p:ancien:10', JSON.stringify({ texte: 'récent', t: Date.now() }));
  store.set('autre:cle', 'intacte');
  assert.strictEqual(S.copie.purger(false), 2);
  assert.ok(store.has(cle) && store.has('n113-brouillon:/p:ancien:10') && store.has('autre:cle'));
  // déconnexion : copies du compte courant retirées, celles d'un autre compte gardées
  store.set('ax118:/p:autrecompte01:n113:1', JSON.stringify({ v: 1, t: Date.now(), expire: Date.now() + 1e6, contenu: {} }));
  ecouteurs['doc:submit'][0]({ target: { getAttribute: () => '/p/deconnexion' } });
  assert.ok(!store.has(cle));
  assert.ok(store.has('ax118:/p:autrecompte01:n113:1'));
  // sans repère de compte : aucune copie (jamais une copie partagée entre comptes)
  metas['axiorhub-compte'] = '';
  assert.strictEqual(S.copie.ecrire('n113', 1, { texte: 'x' }), false);
  metas['axiorhub-compte'] = 'abc123def456';
  // stockage bloqué : aucune exception
  bloque = true;
  assert.strictEqual(S.copie.ecrire('n113', 2, { texte: 'x' }), false);
  assert.strictEqual(S.copie.lire('n113', 2), null);
  assert.strictEqual(S.copie.purger(true), 0);
  bloque = false;
  // comparaison ligne à ligne
  const d = S.diff('Point 1\nPoint 2\nPoint 3', 'Point 1\nPoint 2 bis\nPoint 3\nPoint 4');
  assert.deepStrictEqual(d.map(x => x.op), ['egal', 'autre', 'mien', 'egal', 'autre']);
  assert.strictEqual(S.diff('a', 'a').every(x => x.op === 'egal'), true);
  // traduction de la page : catalogue d'abord
  assert.match(S.T('enregistre', { heure: '14 h 32' }), /^Saved at 14 h 32$/);
  assert.strictEqual(S.T('hors'), 'Hors connexion, copie locale conservée');
  // contrôleur : « Enregistré » seulement au reçu ; sans réponse : hors connexion + copie ; même clé au nouvel essai
  const etat = noeud('p');
  const cles = [];
  let mode = 'hors';
  let texte = 'Brouillon MARTIN';
  const z = S.zone({ etat, auto: false, lire: () => ({ id: 5, revision: 2, texte }), copie: { zone: 'test', id: 5, base: () => 2 },
    envoyer: (c, cle) => { cles.push(cle); if (mode === 'hors') return Promise.reject(new TypeError('Failed to fetch'));
                           if (mode === 'conflit') { const e = new Error('revision_perimee'); e.statut = 409; return Promise.reject(e); }
                           return new Promise(r => setTimeout(() => r({ ok: true }), 5)); },
    surConflit: () => { conflitVu = true; } });
  let conflitVu = false;
  z.marquer();
  assert.strictEqual(etat.attrs['data-sv118'], 'copie');
  assert.strictEqual(S.copie.lire('test', 5).contenu.texte, 'Brouillon MARTIN');
  assert.strictEqual(await z.maintenant(), false);
  assert.strictEqual(etat.attrs['data-sv118'], 'hors');
  assert.strictEqual(etat.textContent, 'Hors connexion, copie locale conservée');
  mode = 'ok';
  const p = z.maintenant();
  assert.strictEqual(etat.attrs['data-sv118'], 'encours');                // pas d'« Enregistré » avant le reçu
  assert.strictEqual(await p, true);
  assert.strictEqual(cles[0], cles[1]);                                    // nouvel essai : même numéro de commande
  assert.match(etat.textContent, /^Saved at /);
  assert.strictEqual(S.copie.lire('test', 5), null);                       // reçu : copie retirée
  texte = 'Brouillon MARTIN, suite';
  z.marquer();
  mode = 'conflit';
  assert.strictEqual(await z.maintenant(), false);
  assert.ok(conflitVu && z.enConflit());
  assert.notStrictEqual(cles[2], cles[1]);                                 // contenu changé : nouvelle clé
  assert.strictEqual(S.copie.lire('test', 5).contenu.texte, 'Brouillon MARTIN, suite');   // conflit : la saisie reste gardée
  // reprise : copie identique au texte enregistré → retirée sans bandeau ; différente → bandeau, jamais appliquée d'office
  const conteneur = noeud('div');
  assert.strictEqual(S.reprise({ zone: 'test', id: 5, texte: c => c.texte, identique: c => c.texte === 'Brouillon MARTIN, suite', appliquer: () => { throw new Error('jamais'); }, conteneur }), null);
  assert.strictEqual(S.copie.lire('test', 5), null);
  S.copie.ecrire('test', 6, { texte: 'Saisie DURAND' }, 1);
  let applique = false;
  const bandeau = S.reprise({ zone: 'test', id: 6, base: 1, texte: c => c.texte, identique: () => false, actuel: 'Texte enregistré', appliquer: () => { applique = true; }, conteneur });
  assert.ok(bandeau && !applique);
  assert.ok(S.copie.lire('test', 6));                                      // rien n'est jeté sans action de la personne
  console.log('OK');
})().catch(e => { console.error(e); process.exit(1); });
'''


LECTEUR = r"""
const assert = require('assert');
const { creerLecteur } = require(process.argv[2]);
(async () => {
  const log = [], cmds = [];
  let panne = true, cles = 0, sauverAvant = 0;
  const api = {
    detail: async (id) => ({ id, revision: 'r1', corps: 'Texte ' + id, actions: ['enregistrer', 'retenir'] }),
    commande: async (id, route, cmd) => { cmds.push(cmd); if (panne) throw new TypeError('Failed to fetch'); return { id, revision: 'r2', corps: cmd.corps }; }
  };
  const ui = { attendre() {}, finAttente() {}, rendre: (d, x) => log.push('rendre-' + d.id + (x ? '-x' : '')), annoncer: (c) => log.push('annonce-' + c),
               retirerContenu() {}, bloquerCommandes: (b) => log.push('bloque-' + b), selectionnerOnglet() {}, majModifier() {} };
  const l = creerLecteur({ api, ui, confirmerBrouillon: async () => { log.push('dialogue'); return false; }, nouvelleCle: () => 'cle-' + (++cles),
                           sauverAvant: async () => { sauverAvant++; return (await l.enregistrer({ discret: true })).ok; } });
  await l.ouvrir('A');
  l.saisir('Texte A modifié DURAND');
  log.length = 0;
  const r1 = await l.enregistrer({ discret: true });
  assert.strictEqual(r1.ok, false);
  assert.ok(r1.erreur instanceof TypeError);
  assert.deepStrictEqual(log, []);                                   // discret : ni blocage, ni rendu, ni annonce
  panne = false;
  const r2 = await l.enregistrer({ discret: true });
  assert.strictEqual(r2.ok, true);
  assert.strictEqual(cmds[0].cle, cmds[1].cle);                     // nouvel essai : même numéro de commande
  assert.strictEqual(l.sale(), false);
  l.saisir('Encore');
  assert.strictEqual(await l.ouvrir('B'), true);                    // changement de sélection : enregistré d'abord, sans dialogue
  assert.strictEqual(sauverAvant, 1);
  assert.ok(!log.includes('dialogue'));
  l.saisir('Mon texte');
  const vue = { id: 'B', revision: 'r9', corps: 'Texte de l’autre onglet' };
  assert.strictEqual(l.rebaser(vue), true);                         // « Garder mon texte » : la version vue devient la base
  assert.strictEqual(l.projet().revision, 'r9');
  assert.strictEqual(l.texte(), 'Mon texte');
  const c = l.commandeEnregistrement();
  assert.strictEqual(c.cmd.revision, 'r9');
  assert.strictEqual(l.commandeEnregistrement().cmd.cle, c.cmd.cle);  // fermeture puis nouvel essai : même clé
  assert.strictEqual(l.adopter(vue), true);
  assert.strictEqual(l.sale(), false);
  console.log('OK');
})().catch(e => { console.error(e); process.exit(1); });
"""


class Module(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js indisponible')
    def test_S4_lecteur_enregistrement_discret_meme_cle_et_conflit(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'lecteur.cjs'
            script.write_text(LECTEUR, encoding='utf-8', newline='\n')
            r = subprocess.run([shutil.which('node'), str(script), str(STATIC / 'v56100-lecteur.js')], capture_output=True, text=True,
                               encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn('OK', r.stdout)

    @unittest.skipUnless(shutil.which('node'), 'Node.js indisponible')
    def test_S4_module_commun_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'essai.cjs'
            script.write_text(NOEUD, encoding='utf-8', newline='\n')
            r = subprocess.run([shutil.which('node'), str(script), str(STATIC / 'v56118-sauvegarde.js')], capture_output=True, text=True,
                               encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn('OK', r.stdout)

    def test_S4_module_sans_html_injecte_ni_style_en_ligne(self):
        js = (STATIC / 'v56118-sauvegarde.js').read_text(encoding='utf-8')
        self.assertTrue(js.startswith('/* AxiorHub 5.6.118 (lot F, F1)'))
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r'https?://')
        self.assertNotRegex(js, r"setAttribute\('style'|\.style\.cssText|style=")
        self.assertIn("keepalive: true", js)
        self.assertIn('GARDE_MS = 7 * 24 * 3600 * 1000', js)
        for zone in ('v5628.js', 'v56106-redaction.js', 'v56113-notes.js', 'v56100-lecteur.js', 'v5697-mission.js', 'v5688-crm.js', 'v56108-editeur.js'):
            self.assertIn('axSauvegarde118', (STATIC / zone).read_text(encoding='utf-8'), zone)


# ---------------------------------------------------------------------------------------------------- S5 chargement et langues
class Chargement(unittest.TestCase):
    def test_S5_script_et_feuille_declares(self):
        from agent import shell501, web440
        self.assertEqual(web440.STATIC.get('/static/v56118-sauvegarde.js'), 'text/javascript')
        self.assertEqual(web440.STATIC.get('/static/v56118-sauvegarde.css'), 'text/css')
        self.assertIn('v56118-sauvegarde.css', shell501.BUNDLE)
        self.assertEqual(shell501.BUNDLE[-2:], ('v56113-epure.css', 'v56123-apple.css'))   # 5.6.123 : « Façon Apple » complète « Épuré »
        self.assertIn('/* ==== v56118-sauvegarde.css ==== */', (STATIC / 'app520.css').read_text(encoding='utf-8'))
        helpers = (ROOT / 'agent' / 'ui_helpers.py').read_text(encoding='utf-8')
        self.assertLess(helpers.index('/static/v56118-sauvegarde.js'), helpers.index('/static/v5628.js'))   # avant les zones
        css = re.sub(r'/\*.*?\*/', '', (STATIC / 'v56118-sauvegarde.css').read_text(encoding='utf-8'), flags=re.S)
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(')         # couleurs des jetons seulement

    def test_S5_textes_dans_les_quatre_langues_sans_francais(self):
        from agent import i18n5631 as I
        import test_v56107_langues as tl
        self.assertEqual(I.check(), [])
        cles = [k for k in I.catalog('fr') if k.startswith('js.sauv118.')]
        self.assertGreaterEqual(len(cles), 50)
        for lang in ('en', 'de', 'es'):
            restes = [k for k in cles if tl.reste_francais([I.t(k, lang).replace('{heure}', '').replace('{date}', '')])]
            self.assertEqual(restes, [], lang)
        js = (STATIC / 'v56118-sauvegarde.js').read_text(encoding='utf-8')
        for k in cles:                                                               # repli du module = catalogue français
            court = k[len('js.sauv118.'):]
            self.assertIn(court, js, court)
        messages = I.js_messages(('js.',), 'de')
        self.assertEqual(messages['js.sauv118.hors'], 'Offline, lokale Kopie aufbewahrt')

    def test_S5_pages_des_zones_chargent_le_module(self):
        from agent import ui_helpers
        page = ui_helpers.enhance('<html><head></head><body><main></main></body></html>', '/p', 'jeton', False, [], '/courriels', '')
        self.assertIn('/p/static/v56118-sauvegarde.js', page)                   # en-tête commun : Courriels, À relire, Aujourd'hui, dossier, éditeurs
        self.assertLess(page.index('v56118-sauvegarde.js'), page.index('v5628.js'))


if __name__ == '__main__':
    unittest.main()

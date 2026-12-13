"""5.6.113 (RGPD) : parcours P113d du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P113d — Paramètres › « Données et conservation » (administrateur) :
- une réunion fictive validée il y a plus de deux ans, avec son audio, est posée dans la base du banc ;
- Aujourd'hui : rappel discret « Données à examiner » pour l'administrateur ;
- la rubrique est ouverte depuis le menu des rubriques : tableau des catégories, cases « Purger automatiquement » toutes décochées,
  carte « Réunions : audio : 1 élément(s) » ; « Supprimer » puis « Annuler » : rien n'est effacé ; « Supprimer » puis « OK » : la
  confirmation dit « irréversible », l'audio est effacé, le journal ne garde que le nombre ;
- cocher une purge automatique demande une confirmation, puis la décocher (aucune confirmation) ; documents pour le cabinet
  téléchargeables (Markdown et Word) ;
- Épuré et Classique, 390 px clair et sombre sans défilement horizontal ; aucune erreur JavaScript ni CSP ; captures.
"""
from datetime import datetime, timedelta, timezone
import secrets

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def _poser_reunion(banc):
    from agent import reunions56113 as R
    with banc.desk() as d:
        R.ensure_schema(d)
        rid = secrets.token_hex(12)
        vieux = (datetime.now(timezone.utc) - timedelta(days=800)).isoformat(timespec='seconds')
        d.db.execute("INSERT INTO reunions56113(id,owner,role,matter,titre,source,etat,created,updated,audio_supprime) VALUES(?,?,?,?,?,?,?,?,?,0)",
                     (rid, 'admin', 'administrateur', 'DOS-001', 'Rendez-vous DURAND (banc)', 'micro', 'validee', vieux, vieux))
        d.db.commit()
        dossier = R.racine(d, rid)
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / '000000.wav').write_bytes(b'RIFF' + bytes(40))
        return rid, dossier


def p113d_donnees(banc, s):
    nav = _nav()
    verifier, p, sortie = nav.verifier, s.page, banc.sortie
    rid, dossier = _poser_reunion(banc)
    banc.poser_style('epure')
    s.connecter()
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.aller('/aujourdhui')
    rappel = p.locator('.cons113-rappel')
    verifier(rappel.count() == 1 and 'Données à examiner' in rappel.inner_text(), 'P113d : rappel « Données à examiner » absent d’Aujourd’hui')
    s.propre('Aujourd’hui, rappel discret')
    s.aller('/parametres?rubrique=cabinet')
    lien = p.locator('[data-p5660-nav] a[href$="/parametres?rubrique=donnees"]')
    verifier(lien.count() == 1, 'P113d : rubrique « Données et conservation » absente du menu des rubriques')
    with p.expect_navigation():
        lien.click()
    _nav().attendre_calme(p)
    verifier(p.locator('[data-cons113]').is_visible(), 'P113d : rubrique non affichée')
    verifier(p.locator('.cons113-table tbody tr').count() == 14, 'P113d : %d catégorie(s) au tableau' % p.locator('.cons113-table tbody tr').count())   # 13 avec le journal des envois, 14 avec les recherches ouvertes (5.6.121, lot OS)
    verifier(p.locator('#p113-carte').count() == 1 and p.locator('#s113-sorties').count() == 1, 'P113d : cartes « Données d’une personne » ou « Sous-traitants » absentes de la rubrique')
    cochees = p.evaluate("() => [...document.querySelectorAll('[data-cons113-reglage] input[type=checkbox]')].filter(c => c.checked).length")
    verifier(cochees == 0, 'P113d : %d purge(s) automatique(s) cochée(s) par défaut' % cochees)
    carte = p.locator('.cons113-carte[data-categorie=reunions_audio]')
    verifier(carte.count() == 1 and 'Réunions : audio : 1 élément(s)' in carte.inner_text(), 'P113d : carte « Réunions : audio » absente')
    verifier('Rendez-vous DURAND' not in p.inner_text('[data-cons113]'), 'P113d : contenu (titre) affiché dans l’aperçu')
    verifier(p.locator('[data-cons113-action][data-categorie=dossiers]').count() == 0, 'P113d : suppression proposée pour les dossiers')
    s.capture(sortie / 'P113d-rubrique-epure.png')
    bouton = carte.locator('[data-cons113-action=supprimer]')
    messages = []
    p.once('dialog', lambda dlg: (messages.append(dlg.message), dlg.dismiss()))
    bouton.click()
    p.wait_for_function("() => /Rien n’a été fait/.test(document.querySelector('[data-cons113-statut]').textContent)", timeout=5000)
    verifier(dossier.exists(), 'P113d : audio effacé alors que la confirmation a été refusée')
    verifier(messages and 'irréversible' in messages[0] and 'Réunions : audio : 1 élément(s)' in messages[0], 'P113d : confirmation imprécise : %s' % messages)
    p.once('dialog', lambda dlg: dlg.accept())
    with p.expect_response(lambda r: '/donnees/action' in r.url) as rep:
        bouton.click()
    verifier(rep.value.ok, 'P113d : suppression refusée (HTTP %d)' % rep.value.status)
    p.wait_for_selector('.cons113-fait', timeout=5000)
    verifier(not dossier.exists(), 'P113d : audio toujours présent après confirmation')
    # purge automatique : confirmation en la cochant, aucune en la décochant
    case = p.locator('input[name=auto_reunions_audio]')
    case.check()
    vus = []
    p.once('dialog', lambda dlg: (vus.append(dlg.message), dlg.accept()))
    with p.expect_response(lambda r: '/donnees/reglage' in r.url) as rep:
        p.click('[data-cons113-reglage] button[type=submit]')
    verifier(rep.value.ok and vus and 'irréversible' in vus[0], 'P113d : purge automatique cochée sans avertissement')
    case.uncheck()
    with p.expect_response(lambda r: '/donnees/reglage' in r.url) as rep:
        p.click('[data-cons113-reglage] button[type=submit]')
    verifier(rep.value.ok, 'P113d : décocher la purge automatique refusé')
    with banc.desk() as d:
        from agent import conservation56113 as C
        verifier(not any(C.reglage(d)['auto'].values()), 'P113d : purge automatique restée cochée')
        trace = d.db.execute("SELECT data FROM audit WHERE action='conservation56113_supprimer' ORDER BY id DESC").fetchone()
        verifier(trace and '"nombre": 1' in trace[0] and 'DURAND' not in trace[0], 'P113d : journal inattendu : %s' % (trace and trace[0]))
    for genre in ('registre', 'aipd', 'clause', 'confidentialite'):
        for fmt in ('md', 'docx'):
            href = p.get_attribute('.cons113-documents a[href*="type=%s&format=%s"]' % (genre, fmt), 'href')
            r = p.request.get(banc.origine + href if href.startswith('/') else href)
            verifier(r.ok and len(r.body()) > 500, 'P113d : document %s (%s) non téléchargé (HTTP %d)' % (genre, fmt, r.status))
    s.propre('Données et conservation, Épuré')
    banc.poser_style('classique')
    s.aller('/parametres?rubrique=donnees')
    verifier(p.evaluate("() => document.documentElement.dataset.style") != 'epure', 'P113d : style Classique non appliqué')
    s.capture(sortie / 'P113d-rubrique-classique.png')
    s.propre('Données et conservation, Classique')
    for schema in ('light', 'dark'):
        p.emulate_media(color_scheme=schema)
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=donnees')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P113d : défilement horizontal à 390 px (%s)' % schema)
        s.capture(sortie / ('P113d-390-%s.png' % ('clair' if schema == 'light' else 'sombre')))
        s.propre('Données et conservation, 390 px, %s' % schema)
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 1366, 'height': 900})
    banc.poser_style('epure')


PARCOURS = (('P113d', 'Paramètres › Données et conservation : rappel, données à examiner, suppression confirmée, purge facultative, documents, 390 px', p113d_donnees),)

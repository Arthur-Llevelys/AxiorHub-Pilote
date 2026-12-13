"""5.6.121 (lot OS) : parcours P121k du banc ``scripts/parcours-navigateur.py`` — recherches ouvertes d'un domaine et d'une entreprise,
rattachement au dossier.

Vrai navigateur, données fictives (ZORVAL, DOS-001, example.test), aucun service réel : l'amorce RDAP de l'IANA, le registre RDAP, la
Wayback Machine, crt.sh, l'Annuaire des entreprises, le BODACC et le site visé sont des FAUX serveurs locaux (``tests/faux_osint56121``)
branchés dans le processus du banc ; une adresse autre que celles de ces sources fait échouer le parcours, et le navigateur ne joint que le
banc. Déroulé :
- fiche du dossier DOS-001 › « Plus » › « Recherches ouvertes » : la page s'ouvre sur ce dossier ;
- l'administrateur active « Certificats publics » et « Site visé » (désactivés par défaut) dans les réglages de la page ;
- sans finalité : « Voir ce qui part » refuse (finalité obligatoire) ; la liste ne propose que les finalités autorisées ;
- domaine zorval.example.test, finalité « Contrefaçon », quatre sources : « Voir ce qui part » montre, source par source, l'hôte et le texte
  exact ; RIEN n'est parti ; un champ modifié masque l'aperçu ;
- « Lancer la recherche » : pistes RDAP, archives, certificats et site, chacune avec « Voir à la source » et « Lu le … » ; avertissement
  « Pistes à vérifier » ; une piste cochée est rattachée au dossier comme pièce datée (PDF neuf dans « Recherches ouvertes ») ;
- entreprise ZORVAL, finalité « Vérification d’un cocontractant » : fiche sourcée (Annuaire, BODACC, liens Infogreffe et Pappers sans
  appel) ; rattachement ; journal de la page (qui, quand, dossier, finalité, sources, termes) ;
- pseudonymes : proposés désactivés ; 390 px sans défilement horizontal, thème sombre. Captures : P121k-apercu.png, P121k-pistes.png,
  P121k-390.png.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


class Sources:
    """Faux services des recherches ouvertes branchés dans le processus du banc, puis tout remis en état."""

    def __init__(self, banc):
        sys.path.insert(0, str(ROOT / 'tests'))
        import faux_osint56121 as FO
        from agent import recherches_ouvertes56121 as RO, registres5688 as R
        self.FO, self.RO, self.R, self.banc = FO, RO, R, banc
        self.faux = FO.FauxOsint()
        self.fab = FO.fabrique(self.faux)
        self.transport = FO.transport_site(self.faux)
        self.anciens = (RO.HTTP_FACTORY, R.HTTP_FACTORY, RO.TRANSPORT_SITE, RO.RESOUDRE, RO._adresse_publique)
        RO.HTTP_FACTORY = R.HTTP_FACTORY = self.fab
        RO.TRANSPORT_SITE, RO.RESOUDRE = self.transport, FO.resoudre
        RO._adresse_publique = lambda a: a == FO.ADRESSE_PUBLIQUE_FICTIVE
        from agent import web440
        self.statiques = [k for k in ('/static/v56121-osint.js', '/static/v56121-osint.css') if k not in web440.STATIC]
        web440.STATIC.update({'/static/v56121-osint.js': 'text/javascript', '/static/v56121-osint.css': 'text/css'})   # tant que le raccord n'est pas fait

    def verifier_hotes(self):
        officiels = ('https://data.iana.org/', 'https://%s/' % self.FO.REGISTRE, 'https://archive.org/', 'https://crt.sh/',
                     'https://recherche-entreprises.api.gouv.fr/', 'https://bodacc-datadila.opendatasoft.com/')
        autres = [u for u in self.fab.client.adresses if not u.startswith(officiels)]
        verifier(not autres, 'adresse hors des sources prévues : %r' % autres[:3])
        verifier(all(u.startswith('https://%s/' % self.FO.DOMAINE) for _a, u in self.transport.vus), 'site visé inattendu : %r' % self.transport.vus)

    def remettre(self):
        from agent import web440
        RO, R = self.RO, self.R
        RO.HTTP_FACTORY, R.HTTP_FACTORY, RO.TRANSPORT_SITE, RO.RESOUDRE, RO._adresse_publique = self.anciens
        self.faux.arreter()
        for k in self.statiques:
            web440.STATIC.pop(k, None)
        with self.banc.desk() as d:
            d.db.execute('DELETE FROM settings WHERE key IN (?,?)', (RO.REGLAGES_KEY, RO.AMORCE_KEY))
            d.db.commit()


def apercu(p):
    with p.expect_response(lambda r: '/m56121/osint/apercu' in r.url, timeout=15000 * _facteur()) as rep:
        p.locator('[data-os121="apercu"]').click()
    verifier(rep.value.ok, 'aperçu refusé : %s' % rep.value.text()[:300])
    p.wait_for_selector('[data-os121-apercu]:not([hidden])', timeout=10000 * _facteur())
    if p.locator('[data-os121-sensible]').is_visible():       # nom d'une partie du banc : confirmation expresse
        p.locator('[data-os121-confirmer]').check()
    return p.locator('[data-os121-envois]').inner_text()


def lancer(p):
    with p.expect_response(lambda r: '/m56121/osint/rechercher' in r.url, timeout=30000 * _facteur()) as rep:
        p.locator('[data-os121="lancer"]').click()
    verifier(rep.value.ok, 'recherche refusée : %s' % rep.value.text()[:300])
    p.wait_for_selector('[data-os121-resultats]:not([hidden])', timeout=10000 * _facteur())
    return rep.value.json()


def verifier_pistes(p, n):
    pistes = p.locator('[data-os121-liste] li.os121-piste')
    verifier(pistes.count() == n, '%d piste(s) attendue(s) : %d' % (n, pistes.count()))
    lus = p.locator('[data-os121-lu]')
    verifier(lus.count() == n and all(lus.nth(i).inner_text().startswith('Lu le ') for i in range(n)), 'date de lecture absente')
    liens = p.evaluate("() => Array.from(document.querySelectorAll('[data-os121-lien]')).map(a => [a.href, a.target, a.rel])")
    verifier(liens and all(h.startswith('https://') and t == '_blank' and 'noopener' in r for h, t, r in liens), 'liens vers la source : %r' % liens[:3])
    verifier('Pistes à vérifier' in p.locator('[data-os121-avert]').inner_text(), 'avertissement « Pistes à vérifier » absent')


def rattacher(banc, p, rang=0):
    p.locator('[data-os121-rang="%d"]' % rang).check()
    with p.expect_response(lambda r: '/m56121/osint/rattacher' in r.url, timeout=15000 * _facteur()) as rep:
        p.locator('[data-os121="rattacher"]').click()
    verifier(rep.value.ok, 'rattachement refusé : %s' % rep.value.text()[:300])
    chemin = rep.value.json()['chemin']
    verifier(chemin.startswith(DOSSIER + '/Recherches ouvertes/'), 'pièce hors du dossier : %r' % chemin)
    fichier = Path(banc.config['nextcloud']['local_path']) / chemin.lstrip('/')
    verifier(fichier.is_file() and fichier.read_bytes().startswith(b'%PDF'), 'pièce datée absente du dossier : %s' % chemin)
    p.wait_for_function("() => (document.querySelector('[data-os121-statut-res]').textContent || '').indexOf('Pièce datée rangée') >= 0",
                        timeout=5000 * _facteur())
    return fichier


def p121k_recherches(banc, s):
    o = Sources(banc)
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        # ------------------------------------------------------------ depuis la fiche du dossier
        s.aller('/dossier?id=DOS-001')
        lien = p.locator('a[href*="/recherches-ouvertes?dossier=DOS-001"]')
        verifier(lien.count() == 1, 'lien « Recherches ouvertes » absent de la fiche du dossier')
        p.locator('details.d79-more > summary').first.click()
        with p.expect_navigation(timeout=15000 * _facteur()):
            lien.click()
        p.wait_for_selector('[data-os121-monte]', timeout=15000 * _facteur())
        verifier(p.evaluate("() => getComputedStyle(document.querySelector('.os121')).display === 'grid'"), 'feuille v56121-osint.css non appliquée')
        verifier(p.locator('[data-os121-dossier]').input_value() == 'DOS-001', 'dossier non présélectionné')
        options = p.evaluate("() => Array.from(document.querySelectorAll('[data-os121-finalite] option')).map(o => o.value)")
        verifier(options == ['', 'recouvrement', 'verification_cocontractant', 'conflit_interets', 'contrefacon'], 'finalités proposées : %r' % options)
        verifier(p.evaluate("() => document.querySelector('[data-os121-nature] option[value=\"pseudonyme\"]').disabled"), 'pseudonymes proposés alors qu’ils sont désactivés')
        verifier(p.locator('input[name="options"][value="site"]').is_disabled(), 'site visé activé par défaut')
        s.propre('P121k : ouverture depuis le dossier')
        # ------------------------------------------------------------ réglages de l'administrateur : deux sources activées
        p.locator('[data-os121-reglages] > summary').click()
        for src in ('certificats', 'site'):
            p.locator('[data-os121-form-sources] input[value="%s"]' % src).check()
        with p.expect_response(lambda r: '/m56121/osint/reglages' in r.url, timeout=15000 * _facteur()) as rep:
            with p.expect_navigation(timeout=15000 * _facteur()):
                p.locator('[data-os121="sources"]').click()
        verifier(rep.value.ok, 'réglages refusés : statut %d' % rep.value.status)      # page rechargée : corps de la réponse plus lisible
        p.wait_for_selector('[data-os121-monte]', timeout=15000 * _facteur())
        verifier(p.locator('input[name="options"][value="site"]').is_enabled(), 'site visé toujours désactivé')
        # ------------------------------------------------------------ finalité obligatoire
        p.select_option('[data-os121-nature]', 'domaine')
        p.fill('[data-os121-domaine]', o.FO.DOMAINE)
        p.locator('[data-os121="apercu"]').click()
        p.wait_for_function("() => (document.querySelector('[data-os121-statut]').textContent || '').indexOf('finalité') >= 0", timeout=5000 * _facteur())
        verifier(p.locator('[data-os121-apercu]').is_hidden(), 'aperçu sans finalité')
        # ------------------------------------------------------------ ce qui part : montré, rien d'envoyé
        p.select_option('[data-os121-finalite]', 'contrefacon')
        for src in ('certificats', 'site'):
            p.locator('input[name="options"][value="%s"]' % src).check()
        envois = apercu(p)
        for attendu in ('data.iana.org', 'GET domain/' + o.FO.DOMAINE, 'crt.sh', 'q=%s, output=json' % o.FO.DOMAINE, 'GET https://%s/' % o.FO.DOMAINE,
                        'le site voit l’adresse du cabinet', 'archive.org', 'timestamp=19960101'):
            verifier(attendu in envois, 'ce qui part : %r absent de %r' % (attendu, envois[:400]))
        verifier(not o.faux.requetes and not o.transport.vus, 'une source a été jointe avant « Lancer la recherche » : %r' % o.faux.services())
        verifier('DOS-001' not in envois and 'Contrefaçon' not in envois, 'le dossier ou la finalité part avec la recherche')
        s.capture(sortie / 'P121k-apercu.png')
        p.locator('input[name="options"][value="site"]').uncheck()          # un choix changé : l'aperçu doit être revu
        verifier(p.locator('[data-os121-apercu]').is_hidden(), 'aperçu encore affiché après un changement')
        p.locator('input[name="options"][value="site"]').check()
        apercu(p)
        # ------------------------------------------------------------ recherche : pistes sourcées et datées, rattachement
        r = lancer(p)
        verifier(r['etat'] == 'fait', 'recherche du domaine : %r' % r['erreurs'])
        types = sorted({x['type'] for x in r['pistes']})
        verifier(types == ['archive', 'certificat', 'domaine', 'site'], 'sources des pistes : %r' % types)
        verifier_pistes(p, len(r['pistes']))
        texte = p.locator('[data-os121-liste]').inner_text()
        verifier('Bureau d’enregistrement fictif' in texte and 'WordPress' in texte and 'commissaire de justice' in texte, 'pistes incomplètes : %r' % texte[:300])
        verifier(len(o.transport.vus) == 1, 'site visé lu plus d’une fois : %r' % o.transport.vus)
        s.capture(sortie / 'P121k-pistes.png')
        rattacher(banc, p, 0)
        s.propre('P121k : domaine et rattachement')
        # ------------------------------------------------------------ entreprise : fiche sourcée, rattachement
        p.select_option('[data-os121-nature]', 'entreprise')
        p.select_option('[data-os121-finalite]', 'verification_cocontractant')
        p.fill('[data-os121-terme]', 'ZORVAL')
        envois = apercu(p)
        verifier('recherche-entreprises.api.gouv.fr' in envois and 'q=ZORVAL' in envois and 'BODACC' in envois, 'ce qui part (entreprise) : %r' % envois)
        r = lancer(p)
        verifier(r['etat'] == 'fait' and [x['type'] for x in r['pistes']] == ['entreprise', 'annonce', 'lien', 'lien'], 'fiche entreprise : %r' % r)
        verifier_pistes(p, 4)
        texte = p.locator('[data-os121-liste]').inner_text()
        verifier('SIREN ' + o.FO.SIREN in texte and 'Dirigeant' in texte and 'aucun appel' in texte, 'fiche incomplète : %r' % texte[:300])
        rattacher(banc, p, 0)
        o.verifier_hotes()
        # ------------------------------------------------------------ journal de la page
        s.aller('/recherches-ouvertes?dossier=DOS-001')
        p.wait_for_selector('[data-os121-monte]', timeout=15000 * _facteur())
        journal = p.locator('[data-os121-journal]')
        verifier(journal.count() == 2, 'journal : %d recherche(s)' % journal.count())
        jt = p.locator('.os121-journal').inner_text()
        verifier('Contrefaçon' in jt and 'Vérification d’un cocontractant' in jt and o.FO.DOMAINE in jt and 'ZORVAL' in jt, 'journal incomplet : %r' % jt[:400])
        with banc.desk() as d:
            n = d.db.execute("SELECT COUNT(*) FROM osint56121_journal WHERE dossier='DOS-001'").fetchone()[0]
            pieces = d.db.execute("SELECT COUNT(*) FROM osint56121_pieces WHERE etat='classee'").fetchone()[0]
        verifier(n == 2 and pieces == 2, 'journal ou pièces en base : %d, %d' % (n, pieces))
        s.propre('P121k : entreprise et journal')
        # ------------------------------------------------------------ 390 px, sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        s.capture(sortie / 'P121k-390.png')
        p.emulate_media(color_scheme='dark')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal en sombre')
        p.emulate_media(color_scheme='light')
        s.propre('P121k : 390 px et sombre')
    finally:
        o.remettre()


PARCOURS = (('P121k', 'Recherches ouvertes : depuis le dossier, finalité obligatoire, sources activées par l’administrateur, ce qui part montré avant '
                      'l’envoi (RDAP, archives, certificats, site simulés), pistes sourcées et datées, fiche entreprise (Annuaire, BODACC), rattachement au '
                      'dossier comme pièce datée, journal, 390 px, sombre', p121k_recherches),)

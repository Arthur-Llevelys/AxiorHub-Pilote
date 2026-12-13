"""5.6.121 (lot PI) : parcours P121i du banc ``scripts/parcours-navigateur.py`` — recherche d'antériorités d'une marque et rattachement au dossier.

Vrai navigateur, données fictives (KERVILAC, DOS-001, example.test), aucun service réel : les offices sont des FAUX serveurs locaux
(``tests/faux_pi56121``) branchés par ``connexions5652.HTTP_FACTORY`` dans le processus du banc ; une adresse autre que celles des offices
fait échouer le parcours, et le navigateur ne joint que le banc. Déroulé :
- connexions INPI et EUIPO réglées par l'administrateur (identifiants fictifs rangés au coffre) ; page « Marques, dessins et modèles,
  brevets » ouverte sur le dossier DOS-001 : les deux offices « réglé » ;
- signe KERVILAC, classes 9 et 42 : « Voir ce qui part » montre, par office, l'hôte et le texte exact envoyé ; RIEN n'est parti ; aucun
  identifiant à l'écran ; un champ modifié masque l'aperçu (il faut le revoir) ;
- « Lancer la recherche » : trois pistes (INPI et EUIPO), chacune avec « Voir sur le registre officiel » (adresse https de l'office) et
  « Lu le … » ; avertissement « Pistes à vérifier » ; aucune conclusion de disponibilité ;
- une piste cochée, « Rattacher au dossier comme pièce datée » : un PDF neuf dans « Propriété industrielle » du dossier ;
- suivi d'un titre EUIPO : « Inscrire la fin de protection à l'agenda du dossier » demande l'accord (fenêtre de confirmation) puis
  inscrit l'échéance à la date lue sur le registre ;
- 390 px sans défilement horizontal, thème sombre. Captures : P121i-apercu.png, P121i-pistes.png, P121i-390.png.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


class Offices:
    """Faux offices du lot PI branchés dans le processus du banc, connexions réglées, puis tout remis en état."""

    def __init__(self, banc, providers):
        sys.path.insert(0, str(ROOT / 'tests'))
        import faux_pi56121 as FP
        from agent import connexions5652 as CX, pi56121 as PI
        from dates_relatives import jour
        self.FP, self.CX, self.PI, self.banc = FP, CX, PI, banc
        self.fin = jour(400).isoformat()
        self.faux = FP.FauxPI(fin_protection=self.fin)
        self.ancien = CX.HTTP_FACTORY
        self.fab = FP.fabrique(self.faux)
        CX.HTTP_FACTORY = self.fab
        PI.oublier_jetons()
        champs = {PI.P_INPI: {'identifiant': FP.INPI_ID, 'mot_de_passe': FP.INPI_MDP},
                  PI.P_EUIPO: {'client_id': FP.EUIPO_ID, 'client_secret': FP.EUIPO_SECRET, 'environment': 'production'},
                  PI.P_OEB: {'cle': FP.OEB_CLE, 'secret': FP.OEB_SECRET}}
        with banc.desk() as d:
            for pid in providers:
                CX.save(d, 'cabinet', 'administrateur', {'provider': pid, 'portee': 'cabinet', **champs[pid]})
        from agent import web440
        self.statiques = [k for k in ('/static/v56121-pi.js', '/static/v56121-pi.css') if k not in web440.STATIC]
        web440.STATIC.update({'/static/v56121-pi.js': 'text/javascript', '/static/v56121-pi.css': 'text/css'})   # tant que le raccord n'est pas fait

    def secrets(self):
        FP = self.FP
        return (FP.INPI_MDP, FP.EUIPO_SECRET, FP.OEB_SECRET, FP.OEB_CLE, FP.INPI_ID, FP.EUIPO_ID)

    def verifier_hotes(self):
        officiels = ('https://api-gateway.inpi.fr/', 'https://euipo.europa.eu/cas-server-webapp/', 'https://api.euipo.europa.eu/', 'https://ops.epo.org/')
        autres = [u for u in self.fab.client.adresses if not u.startswith(officiels)]
        verifier(not autres, 'adresse hors des offices officiels : %r' % autres[:3])

    def remettre(self):
        from agent import web440
        self.CX.HTTP_FACTORY = self.ancien
        self.faux.arreter()
        self.PI.oublier_jetons()
        for k in self.statiques:
            web440.STATIC.pop(k, None)
        with self.banc.desk() as d:
            d.db.execute("DELETE FROM connexions5652 WHERE provider IN ('pi_inpi','pi_euipo','pi_oeb')")
            d.db.commit()


def ouvrir(s, dossier='DOS-001'):
    p = s.page
    s.aller('/propriete-industrielle?dossier=' + dossier)
    p.wait_for_selector('[data-pi121-monte]', timeout=15000 * _facteur())
    if not p.evaluate("() => getComputedStyle(document.querySelector('.pi121')).display === 'grid'"):
        verifier(False, 'feuille v56121-pi.css non appliquée')
    return p


def apercu(p):
    with p.expect_response(lambda r: '/m56121/pi/apercu' in r.url, timeout=15000 * _facteur()) as rep:
        p.locator('[data-pi121="apercu"]').click()
    verifier(rep.value.ok, 'aperçu refusé : %s' % rep.value.text()[:300])
    p.wait_for_selector('[data-pi121-apercu]:not([hidden])', timeout=10000 * _facteur())
    return p.locator('[data-pi121-envois]').inner_text()


def lancer(p):
    with p.expect_response(lambda r: '/m56121/pi/rechercher' in r.url, timeout=20000 * _facteur()) as rep:
        p.locator('[data-pi121="lancer"]').click()
    verifier(rep.value.ok, 'recherche refusée : %s' % rep.value.text()[:300])
    p.wait_for_selector('[data-pi121-resultats]:not([hidden])', timeout=10000 * _facteur())
    return rep.value.json()


def verifier_pistes(p, n):
    pistes = p.locator('[data-pi121-liste] li.pi121-piste')
    verifier(pistes.count() == n, '%d piste(s) attendue(s) : %d' % (n, pistes.count()))
    liens = p.evaluate("() => Array.from(document.querySelectorAll('[data-pi121-lien]')).map(a => [a.href, a.target, a.rel])")
    verifier(len(liens) == n and all(h.startswith('https://') and t == '_blank' and 'noopener' in r for h, t, r in liens), 'liens officiels : %r' % liens)
    lus = p.locator('[data-pi121-lu]')
    verifier(lus.count() == n and all(lus.nth(i).inner_text().startswith('Lu le ') for i in range(n)), 'date de lecture absente')
    texte = p.locator('[data-pi121-liste]').inner_text()
    verifier(not re.search(r'(?i)\bdisponible\b|contrefa', texte), 'conclusion écrite comme un fait : %r' % texte[:300])
    verifier('Pistes à vérifier' in p.locator('[data-pi121-avert]').inner_text(), 'avertissement « Pistes à vérifier » absent')


def rattacher(banc, p, dossier_chemin):
    p.locator('[data-pi121-rang="0"]').check()
    with p.expect_response(lambda r: '/m56121/pi/rattacher' in r.url, timeout=15000 * _facteur()) as rep:
        p.locator('[data-pi121="rattacher"]').click()
    verifier(rep.value.ok, 'rattachement refusé : %s' % rep.value.text()[:300])
    chemin = rep.value.json()['chemin']
    verifier(chemin.startswith(dossier_chemin + '/Propriété industrielle/'), 'pièce hors du dossier : %r' % chemin)
    fichier = Path(banc.config['nextcloud']['local_path']) / chemin.lstrip('/')
    verifier(fichier.is_file() and fichier.read_bytes().startswith(b'%PDF'), 'pièce datée absente du dossier : %s' % chemin)
    p.wait_for_function("() => (document.querySelector('[data-pi121-statut-res]').textContent || '').indexOf('Pièce datée rangée') >= 0",
                        timeout=5000 * _facteur())
    return fichier


def p121i_marque(banc, s):
    o = Offices(banc, ('pi_inpi', 'pi_euipo'))
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        ouvrir(s)
        regles = p.evaluate("() => Array.from(document.querySelectorAll('[data-pi121-office]')).map(n => [n.getAttribute('data-pi121-office'), n.getAttribute('data-regle')])")
        verifier(dict(regles) == {'pi_inpi': '1', 'pi_euipo': '1', 'pi_oeb': '0'}, 'offices réglés : %r' % regles)
        verifier(p.locator('[data-pi121-dossier]').input_value() == 'DOS-001', 'dossier non présélectionné')
        # ------------------------------------------------------------ ce qui part : montré, rien d'envoyé
        p.fill('[data-pi121-signe]', 'KERVILAC')
        p.fill('input[name="classes"]', '9, 42')
        envois = apercu(p)
        if p.locator('[data-pi121-sensible]').is_visible():    # KERVILAC est une partie adverse du banc (DOS-003) : confirmation expresse
            p.locator('[data-pi121-confirmer]').check()
        for attendu in ('INPI', 'api-gateway.inpi.fr', '[Mark_Exp=KERVILAC] ET [ClassNumber=(9 OU 42)]', 'EUIPO', 'api.euipo.europa.eu',
                        'wordMarkSpecification.verbalElement=="KERVILAC" and niceClasses=in=(9,42)'):
            verifier(attendu in envois, 'ce qui part : %r absent de %r' % (attendu, envois))
        verifier(not o.faux.requetes, 'un office a été joint avant « Lancer la recherche » : %r' % o.faux.offices())
        html = p.content()
        verifier(not any(x in html for x in o.secrets()), 'identifiant visible dans la page')
        verifier('DOS-001' not in envois, 'le dossier part avec la recherche')
        s.capture(sortie / 'P121i-apercu.png')
        p.fill('input[name="classes"]', '9')                       # un terme changé : l'aperçu doit être revu
        verifier(p.locator('[data-pi121-apercu]').is_hidden(), 'aperçu encore affiché après un changement')
        p.fill('input[name="classes"]', '9, 42')
        apercu(p)
        if p.locator('[data-pi121-sensible]').is_visible():
            p.locator('[data-pi121-confirmer]').check()
        # ------------------------------------------------------------ recherche : pistes sourcées et datées
        r = lancer(p)
        verifier(r['etat'] == 'fait' and len(r['pistes']) == 3, 'recherche : %r' % {k: r[k] for k in ('etat', 'erreurs')})
        verifier(set(o.faux.offices()) == {'inpi', 'euipo'}, 'offices joints : %r' % o.faux.offices())
        verifier_pistes(p, 3)
        texte = p.locator('[data-pi121-liste]').inner_text()
        verifier('https://data.inpi.fr/marques/FR4900001' in p.content() and 'ZORVAL GmbH' in texte, 'pistes incomplètes : %r' % texte[:300])
        s.capture(sortie / 'P121i-pistes.png')
        # ------------------------------------------------------------ rattachement au dossier comme pièce datée
        rattacher(banc, p, '/Dossiers/DOS-001 - DURAND c. MARTIN')
        s.propre('P121i : recherche et rattachement')
        # ------------------------------------------------------------ suivi d'un titre : échéance après accord
        p.select_option('[data-pi121-nature]', 'titre')
        p.select_option('select[name="office"]', 'pi_euipo')
        p.fill('input[name="numero"]', '018900001')
        envois = apercu(p)
        verifier('Numéro 018900001' in envois, 'ce qui part (titre) : %r' % envois)
        lancer(p)
        verifier_pistes(p, 1)
        dialogues = []

        def accepter(d):
            dialogues.append(d.message)
            d.accept()
        p.once('dialog', accepter)
        with p.expect_response(lambda r: '/m56121/pi/echeance' in r.url and r.request.post_data and '"accord":true' in r.request.post_data,
                               timeout=15000 * _facteur()) as rep:
            p.locator('[data-pi121="echeance"]').click()
        verifier(rep.value.ok and rep.value.json().get('ok'), 'échéance refusée : %s' % rep.value.text()[:300])
        verifier(dialogues and o.fin in dialogues[0] and 'lue sur le registre' in dialogues[0], 'accord demandé sans la date ni la source : %r' % dialogues)
        with banc.desk() as d:
            ev = d.db.execute("SELECT kind, matter, starts FROM agenda5634 WHERE source='pi56121'").fetchall()
        verifier(len(ev) == 1 and ev[0][0] == 'echeance' and ev[0][1] == 'DOS-001', 'échéance absente de l’agenda du dossier : %r' % ev)
        o.verifier_hotes()
        s.propre('P121i : suivi du titre')
        # ------------------------------------------------------------ 390 px, sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        s.capture(sortie / 'P121i-390.png')
        p.emulate_media(color_scheme='dark')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal en sombre')
        p.emulate_media(color_scheme='light')
        s.propre('P121i : 390 px et sombre')
    finally:
        o.remettre()


PARCOURS = (('P121i', 'Propriété industrielle : antériorités d’une marque (INPI, EUIPO simulés) — ce qui part montré avant l’envoi, pistes avec lien '
                      'officiel et date de lecture, rattachement au dossier comme pièce datée, fin de protection inscrite à l’agenda après accord, 390 px, sombre',
             p121i_marque),)

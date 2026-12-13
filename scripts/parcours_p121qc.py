"""5.6.121 (lot QC) : parcours P121qc du banc ``scripts/parcours-navigateur.py`` — cabinet de droit québécois et canadien.

Vrai navigateur, données fictives (DOS-001), aucun service réel. Le droit du cabinet passe au droit québécois par le service
(``juridiction56120.enregistrer_droit_cabinet``, comme après l'écran « ce qui change »), puis revient au droit d'avant à la fin du parcours.
1. page « Signature électronique » du dossier : aucune voie « Acte d'avocat électronique », aucune carte « Dépôts e-Barreau (avis du RPVA) »,
   mention du cadre (Loi concernant le cadre juridique des technologies de l'information, RLRQ, c. C-1.1 ; partie 2 de la LPRPDE), pas de
   renvoi à eIDAS ; la page fonctionne sans le formulaire de l'acte (choisir une voie ne provoque aucune erreur JavaScript) ;
2. Paramètres › Cabinet › Barème des diligences : montants en dollars, « avant taxes », taxes du profil (TPS et TVQ) ; aucun « € » ;
3. onglet « Facturation » du dossier : aucun « € HT », mention « avant taxes » ;
4. 390 px sans défilement horizontal ; aucune requête hors du banc.
Captures : P121qc-signature-1920.png, P121qc-bareme-1920.png, P121qc-signature-390.png.
"""
from pathlib import Path
import uuid

ADMIN = ('cabinet', 'administrateur')
MID = 'DOS-001'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
OUVRIR = """(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _droit_cabinet(banc, code):
    from agent import juridiction56120 as J
    with banc.desk() as d:
        J.ensure_schema(d)
        avant = J.droit_cabinet(d)
        if avant != code:
            J.enregistrer_droit_cabinet(d, ADMIN[0], ADMIN[1], {'droit': code, 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex, 'confirme': True})
    return avant


def p121qc_cabinet_quebecois(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    avant = _droit_cabinet(banc, 'CA-QC')
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. signature électronique
        s.aller('/signature-electronique?dossier=%s' % MID)
        page = p.locator('[data-sg121-page]')
        verifier(page.count() == 1, 'page « Signature électronique » absente')
        texte = page.inner_text()
        for absent in ('Acte d’avocat électronique', 'Actes d’avocat électroniques', 'e-Barreau', 'RPVA', 'eIDAS', 'liste de confiance de l’Union'):
            verifier(absent not in texte, '« %s » affiché pour un cabinet québécois : %r' % (absent, texte[:600]))
        for present in ('Droit québécois et canadien (fédéral)', 'Loi concernant le cadre juridique des technologies de l’information', 'RLRQ, c. C-1.1',
                        'L.C. 2000, ch. 5', 'Voir ce qui part', 'Horodatage (RFC 3161)'):
            verifier(present in texte, '« %s » absent de la page : %r' % (present, texte[:600]))
        verifier(p.locator('input[name=voie][value=eacte]').count() == 0, 'voie « eacte » proposée')
        verifier(p.locator('#sg121-ebarreau').count() == 0, 'carte e-Barreau affichée')
        lien = p.locator('#sg121-cadre a[href*="legisquebec.gouv.qc.ca"]')
        verifier(lien.count() == 1 and lien.get_attribute('rel') == 'noopener noreferrer', 'lien LégisQuébec absent ou mal protégé')
        for radio in p.locator('input[name=voie]:not([disabled])').all():   # choisir une voie : aucune erreur sans le formulaire de l'acte
            radio.check()
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (signature, 1920)')
        s.capture(sortie / 'P121qc-signature-1920.png')
        s.propre('P121qc : signature électronique (cabinet québécois)')
        # ------------------------------------------------------------------ 2. barème des diligences
        s.aller('/parametres?rubrique=cabinet#bareme56121')
        p.evaluate(OUVRIR, 'bareme56121')
        section = p.locator('#bareme56121')
        verifier(section.count() == 1, 'section « Barème des diligences » absente')
        t = section.inner_text()
        verifier('€' not in t, 'montant en euros dans le barème d’un cabinet québécois : %r' % t[:600])
        verifier('$, avant taxes' in t, 'unité « $, avant taxes » absente du barème : %r' % t[:600])
        verifier('TPS 5 % et TVQ 9,975 %' in t, 'taxes du profil absentes du barème')
        section.screenshot(path=str(sortie / 'P121qc-bareme-1920.png'))
        s.propre('P121qc : barème en dollars')
        # ------------------------------------------------------------------ 3. onglet Facturation
        s.aller('/dossier?id=%s&vue=facturation' % MID)
        bloc = p.locator('.fa121')
        if bloc.count():
            t = bloc.inner_text()
            verifier('€ HT' not in t and ' HT' not in t, '« HT » affiché pour un cabinet québécois : %r' % t[:600])
            verifier('avant taxes' in t, 'mention « avant taxes » absente de l’onglet Facturation : %r' % t[:600])
        s.propre('P121qc : onglet Facturation')
        # ------------------------------------------------------------------ 4. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/signature-electronique?dossier=%s' % MID)
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (signature, 390 px)')
        s.capture(sortie / 'P121qc-signature-390.png')
        s.propre('P121qc : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        _droit_cabinet(banc, avant)


PARCOURS = (('P121qc', 'Cabinet de droit québécois et canadien : page « Signature électronique » sans acte d’avocat électronique ni e-Barreau, '
                       'cadre LCCJTI et LPRPDE (partie 2) mentionné, barème et onglet Facturation en dollars « avant taxes » (TPS, TVQ) ; 1920 et 390 px',
             p121qc_cabinet_quebecois),)

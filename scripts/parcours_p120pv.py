"""5.6.120 (lot PV2) : parcours P120pv du banc ``scripts/parcours-navigateur.py`` — plusieurs postes sans serveur Linux, conduits dans un vrai
navigateur sur deux instances AxiorHub locales (deux bancs, deux ports de bouclage, deux dossiers d'état). Données fictives, aucun réseau hors de
127.0.0.1, aucun modèle réel, aucun service réel.

P120pv (1920 × 1080, puis 390 × 844) :
1. poste A : « Créer un espace partagé », « Afficher un code » ; poste B : « Rejoindre le cabinet », adresse saisie à la main, code, « Appairer » ;
   poste A : demande d'adhésion acceptée avec le rôle choisi (liste « Rôle dans l’espace ») ;
2. poste A : « Ne rien perdre » dit que ce poste est seul à détenir un dossier ; un dossier est partagé ;
3. poste A : « Autorité de l’espace » › poste de secours = B ; poste B : « autorité de secours : ce poste » et « Basculer l’autorité vers ce
   poste » proposé ;
4. champs distincts modifiés sur A (n° RG) et sur B (juridiction) : fusion automatique, aucun conflit ; même champ (intitulé) modifié des deux
   côtés : conflit présenté sur B (seul le champ à trancher, « Déjà fusionné automatiquement »), « Retenir cette version » ; A reçoit la
   version retenue ;
5. poste A éteint (liaison arrêtée) ; poste B : bascule (motif, confirmation, ancien poste retiré) : « Poste autorité : ce poste » ;
6. 390 px : rubrique sans défilement horizontal sur les deux postes ; aucune erreur JavaScript ni CSP, aucune requête hors du banc.
Particularités du banc (déclarées) : comme P108s, la liaison de chaque poste tourne dans le processus du banc sur 127.0.0.1 (``boucle=True``),
l'adresse de bouclage est admise pour l'appairage pendant ce parcours seulement, et les échanges sont déclenchés par le parcours.
"""
from pathlib import Path
import tempfile

import parcours_p108s as S108

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
GRAND = {'width': 1920, 'height': 1080}
PETIT = {'width': 390, 'height': 844}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _modifier(banc, ref, champs, cle):
    from agent import dossiers5697 as D
    from agent.acces5697 import Acteur
    a = Acteur('cabinet', 'administrateur')
    with banc.desk() as d:
        lid = d.db.execute('SELECT id FROM dossiers5697 WHERE ref=?', (ref,)).fetchone()
        lid = lid[0] if lid else d.db.execute("SELECT o.local_id FROM sync56108_objets o WHERE o.genre='dossier' AND o.local_id IS NOT NULL").fetchone()[0]
        D.modifier(d, a, lid, D.lire(d, a, lid)['version'], champs, cle)
        return lid


def _lire(banc, ref):
    from agent import dossiers5697 as D
    from agent.acces5697 import Acteur
    a = Acteur('cabinet', 'administrateur')
    with banc.desk() as d:
        row = d.db.execute('SELECT id FROM dossiers5697 WHERE ref=?', (ref,)).fetchone()
        return D.lire(d, a, row[0]) if row else None


def _tailles(sess, nom, sortie, etape):
    pg = S108._section(sess)
    sess.capture(sortie / ('P120pv-%s-%s-1920.png' % (etape, nom)))
    pg.set_viewport_size(PETIT)
    S108._section(sess)
    verifier(sess.page.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal à 390 px (%s)' % (nom, etape))
    sess.capture(sortie / ('P120pv-%s-%s-390.png' % (etape, nom)))
    sess.page.set_viewport_size(GRAND)
    sess.propre('poste %s : tailles (%s)' % (nom, etape))


def p120pv_postes(banc, s):
    nav = _nav()
    from agent import liaison56103 as L
    sortie = Path(getattr(banc, 'sortie', tempfile.gettempdir()))
    verifier_adresse = L.verifier_adresse
    L.verifier_adresse = lambda texte, boucle=False: verifier_adresse(texte, True)   # banc seulement : 127.0.0.1 admis pour l'appairage
    b = nav.Banc(tempfile.mkdtemp(prefix='axh-parcours-pv2-b-'))
    ctx_b = None
    try:
        b.sortie = sortie
        b.preparer()
        b.demarrer()
        s.page.set_viewport_size(GRAND)
        ctx_b = s.context.browser.new_context(viewport=GRAND, locale='fr-FR')
        sb = nav.Session(b, ctx_b)
        for banc_, sess in ((banc, s), (b, sb)):
            S108._poste(banc_, sess)
        # ---------------------------------------------------------------- 1. relier les deux postes, rôle choisi à l'adhésion
        p = S108._section(s)
        form = p.locator('form[data-api="m56108/sync/creer"]')
        form.locator('input[name=nom]').fill('Cabinet Valbrune')
        form.locator('input[name=personne]').fill('Me DURAND')
        S108._envoyer(p, 'm56108/sync/creer', lambda: form.locator('button[type=submit]').click(), 'créer l’espace')
        S108._envoyer(p, 'm56108/sync/code', lambda: p.locator('form[data-api="m56108/sync/code"] button').first.click(), 'afficher un code')
        code = p.locator('.s108-code strong').inner_text().strip()
        S108._liaison(banc)
        pb = S108._section(sb)
        f = pb.locator('form[data-api="m56108/sync/rejoindre"]')
        f.locator('input[name=personne]').fill('Me MARTIN')
        S108._envoyer(pb, 'm56108/sync/rejoindre', lambda: f.locator('button[type=submit]').click(), 'rejoindre le cabinet')
        manuel = pb.locator('form[data-api="m56108/sync/appairer"]').last
        manuel.locator('input[name=adresse]').fill('127.0.0.1')
        manuel.locator('input[name=port]').fill(str(banc.liaison108.port))
        manuel.locator('input[name=code]').fill(code)
        S108._envoyer(pb, 'm56108/sync/appairer', lambda: manuel.locator('button[type=submit]').click(), 'appairer B avec A')
        S108._liaison(b)
        S108._echanger(b)
        p = S108._section(s)
        accepter = p.locator('form[data-api="m56108/sync/adhesion/accepter"]').first
        verifier(accepter.locator('select[name=role]').count() == 1, 'A : le rôle n’est pas proposé à l’adhésion')
        accepter.locator('select[name=role]').select_option('avocat')
        S108._envoyer(p, 'm56108/sync/adhesion/accepter', lambda: accepter.locator('button[type=submit]').click(), 'accepter l’adhésion')
        S108._echanger(b)
        s.capture(sortie / 'P120pv-1-adhesion-A.png')
        s.propre('poste A : espace et adhésion')
        sb.propre('poste B : rejoindre')
        # ---------------------------------------------------------------- 2. ne rien perdre, partage
        from agent import dossiers5697 as D
        from agent.acces5697 import Acteur
        with banc.desk() as d:
            for titre, ref in (('Bail commercial ZORVAL', 'ZOR-991'), ('Dossier gardé sur le poste A', 'ZOR-992')):
                D.creer(d, Acteur('cabinet', 'administrateur'), {'titre': titre, 'reference': ref, 'client': 'ZORVAL'}, 'cle-p120pv-' + ref)
        p = S108._section(s)
        perte = p.locator('[data-s120-perte]')
        verifier(perte.count() == 1 and 'seul à détenir' in perte.inner_text(), 'A : « Ne rien perdre » ne signale pas le dossier détenu par ce seul poste')
        ligne = p.locator('#sync56108 li', has_text='ZOR-991')
        S108._envoyer(p, 'm56108/sync/partager', lambda: ligne.locator('button[type=submit]').click(), 'partager le dossier')
        S108._echanger(b, banc, tours=3)
        verifier(_lire(b, 'ZOR-991') is not None, 'B : le dossier partagé n’est pas arrivé')
        s.capture(sortie / 'P120pv-2-ne-rien-perdre-A.png')
        s.propre('poste A : ne rien perdre et partage')
        # ---------------------------------------------------------------- 3. autorité de secours
        p = S108._section(s)
        sec = p.locator('form[data-api="m56108/sync/secours"]')
        verifier(sec.count() == 1, 'A : « Enregistrer l’autorité de secours » absent')
        sec.locator('select[name=poste]').select_option(index=1)
        S108._envoyer(p, 'm56108/sync/secours', lambda: sec.locator('button[type=submit]').click(), 'désigner le secours')
        S108._echanger(b, banc)
        pb = S108._section(sb)
        verifier('ce poste' in pb.locator('[data-s120-autorite]').inner_text(), 'B : il ne se sait pas autorité de secours')
        verifier(pb.locator('form[data-api="m56108/sync/basculer"]').count() == 1, 'B : la bascule n’est pas proposée au poste de secours')
        sb.capture(sortie / 'P120pv-3-secours-B.png')
        sb.propre('poste B : secours désigné')
        # ---------------------------------------------------------------- 4. fusion des champs distincts, puis conflit sur le même champ
        _modifier(banc, 'ZOR-991', {'rg': '26/09910'}, 'cle-p120pv-rg-01')
        _modifier(b, 'ZOR-991', {'juridiction': 'Tribunal judiciaire de Valbrune'}, 'cle-p120pv-jur-01')
        S108._echanger(b, banc, tours=2)
        for nom, x in (('A', banc), ('B', b)):
            fiche = _lire(x, 'ZOR-991')
            verifier((fiche['rg'], fiche['juridiction']) == ('26/09910', 'Tribunal judiciaire de Valbrune'),
                     '%s : champs distincts non fusionnés (%s, %s)' % (nom, fiche['rg'], fiche['juridiction']))
        pb = S108._section(sb)
        verifier(pb.locator('[data-s120-conflit]').count() == 0, 'B : un conflit est présenté pour des champs distincts')
        _modifier(banc, 'ZOR-991', {'titre': 'Bail ZORVAL — version du poste A'}, 'cle-p120pv-titre-a')
        _modifier(b, 'ZOR-991', {'titre': 'Bail ZORVAL — version du poste B'}, 'cle-p120pv-titre-b')
        S108._echanger(b, banc, tours=2)
        pb = S108._section(sb)
        conflit = pb.locator('[data-s120-conflit]')
        verifier(conflit.count() == 1, 'B : le conflit sur l’intitulé n’est pas présenté')
        verifier('intitulé' in conflit.inner_text().lower(), 'B : le champ à trancher n’est pas montré')   # en-têtes en capitales (feuille de style)
        sb.capture(sortie / 'P120pv-4-conflit-B.png')
        _tailles(sb, 'B', sortie, '4-conflit')
        pb = S108._section(sb)
        conflit = pb.locator('[data-s120-conflit]')
        retenir = conflit.locator('form[data-api="m56108/sync/resoudre"]').last
        S108._envoyer(pb, 'm56108/sync/resoudre', lambda: retenir.locator('button[type=submit]').click(), 'retenir une version')
        S108._echanger(b, banc, tours=2)
        titres = {_lire(banc, 'ZOR-991')['titre'], _lire(b, 'ZOR-991')['titre']}
        verifier(len(titres) == 1, 'A et B n’ont pas la même version retenue : %s' % sorted(titres))
        verifier(_lire(banc, 'ZOR-991')['juridiction'] == 'Tribunal judiciaire de Valbrune', 'A : la résolution a perdu le champ fusionné')
        sb.propre('poste B : conflit tranché')
        _tailles(s, 'A', sortie, '4-apres')
        # ---------------------------------------------------------------- 5. poste A éteint : bascule vers le secours
        banc.liaison108.arreter()
        banc.liaison108 = None
        pb = S108._section(sb)
        bas = pb.locator('form[data-api="m56108/sync/basculer"]')
        bas.locator('input[name=motif]').fill('Poste autorité en panne (essai)')
        bas.locator('input[name=confirme]').check()
        pb.once('dialog', lambda dialog: dialog.accept())
        S108._envoyer(pb, 'm56108/sync/basculer', lambda: bas.locator('button[type=submit]').click(), 'basculer l’autorité')
        pb = S108._section(sb)
        verifier('poste autorité : ce poste' in ' '.join(pb.locator('[data-s120-autorite]').inner_text().lower().split()), 'B : la bascule n’a pas fait de B l’autorité')
        verifier(pb.locator('form[data-api="m56108/sync/secours"]').count() == 1, 'B : la nouvelle autorité ne peut pas désigner un secours')
        with b.desk() as d:
            verifier(d.db.execute("SELECT COUNT(*) FROM sync56120_bascules WHERE sens='emise'").fetchone()[0] == 1, 'B : bascule non journalisée')
        sb.capture(sortie / 'P120pv-5-bascule-B.png')
        sb.propre('poste B : bascule')
        _tailles(sb, 'B', sortie, '5-bascule')
    finally:
        L.verifier_adresse = verifier_adresse
        for x in (banc, b):
            if getattr(x, 'liaison108', None) is not None:
                x.liaison108.arreter()
                x.liaison108 = None
        if ctx_b is not None:
            ctx_b.close()
        b.arreter()


PARCOURS = (('P120pv', 'Plusieurs postes sans serveur : relier, rôle, ne rien perdre, secours, fusion des champs distincts, conflit tranché, '
                       'bascule (1920, 390 px)', p120pv_postes),)

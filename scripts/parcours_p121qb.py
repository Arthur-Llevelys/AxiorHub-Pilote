"""5.6.121 (lots QB et MC) : parcours P121qb et P121mc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel ; faux modèle LOCAL du banc).

- **P121qb — dossier québécois** : DOS-001 passe au droit québécois (fiche du dossier ; cabinet français inchangé), profil territorial saisi
  (Cour supérieure, district de Montréal) et une échéance du registre québécois calculée (art. 173 C.p.c.). Depuis la fiche, « Prendre en
  charge » lance « Faire le point » : l'échéance québécoise apparaît avec sa source (« art. 173 »), le renvoi « Ouvrir les délais » mène à
  l'onglet Juridiction (carte des délais du registre québécois), aucune échéance du moteur français. Puis « Relire ce contrat » : playbook
  québécois annoncé (« à faire relire par un avocat québécois »), aucune mention du droit français dans le tableau.
- **P121mc — Importer vos modèles** : deux modèles Word choisis ensemble (lot), analysés puis présentés UN PAR UN : le premier accepté
  (nature « Consultation », droit français, choisis), le second écarté avec un motif ; aucune validation en masse ; le modèle accepté figure
  dans « Modèles qui servent de cadre ».
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours (``s.propre``). Le banc est rétabli à la fin (droit du
dossier rendu au cabinet, profil vidé par une nouvelle version : rien n'est supprimé). Captures : P121qb-point.png, P121qb-contrat.png,
P121mc-relire.png.
"""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parent.parent
PROFIL = {'droits': ['CA-QC'], 'territoire': 'QC', 'juridiction': 'Cour supérieure', 'district': 'Montréal', 'matiere': 'Civil',
          'type_procedure': 'Demande introductive d’instance', 'langue_actes': 'fr', 'langue_client': 'fr', 'date_introduction': '2026-01-15'}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _chemins():
    for x in (ROOT / 'scripts', ROOT / 'tests'):
        if str(x) not in sys.path:
            sys.path.insert(0, str(x))


def _jour_cabinet(n=0):
    from zoneinfo import ZoneInfo
    return (datetime.now(ZoneInfo('America/Toronto')).date() + timedelta(days=n)).isoformat()


def _poser(banc):
    from agent import delais_qc56120 as Q, juridiction56120 as J, profil56120 as P
    with banc.desk() as d:
        J.ensure_schema(d)
        P.ensure_schema(d)
        etat = J.etat_dossier(d, 'DOS-001')
        J.enregistrer_droit_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'droit': 'CA-QC', 'version': etat['version'], 'cle': uuid.uuid4().hex})
        P.enregistrer_profil_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'version': P.profil_dossier(d, 'DOS-001')['version'],
                                                                                  'cle': uuid.uuid4().hex, **PROFIL})
        e = Q.enregistrer(d, ('cabinet', 'administrateur'), 'DOS-001', {'regle': 'qc_cpc_173_mise_en_etat', 'date_evenement': _jour_cabinet(-10),
                                                                        'cle': 'p121qb-' + uuid.uuid4().hex[:16]})
        return e


def _remettre(banc):
    from agent import juridiction56120 as J, profil56120 as P
    with banc.desk() as d:
        J.ensure_schema(d)
        etat = J.etat_dossier(d, 'DOS-001')
        if etat['droit']:
            J.enregistrer_droit_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'droit': '', 'version': etat['version'], 'cle': uuid.uuid4().hex})
        pd = P.profil_dossier(d, 'DOS-001')
        if pd['version'] and (pd['droits'] or pd['territoire']):
            P.enregistrer_profil_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'version': pd['version'], 'cle': uuid.uuid4().hex})


def p121qb_quebec(banc, s):
    _chemins()
    from parcours_p121pc import _attendre_etat, _faux_modele
    from faux_pec56121 import CLAUSES, docx_paragraphes
    dossier = banc.cloud / 'Dossiers' / 'DOS-001 - DURAND c. MARTIN'
    (dossier / 'Contrat de prestation KERVILAC.docx').write_bytes(docx_paragraphes(CLAUSES))
    f = _facteur()
    try:
        e = _poser(banc)
        verifier(e['statut'] == 'calculee' and e['date_calculee'], 'échéance québécoise non calculée : %r' % e)
        with _faux_modele(banc):
            p = s.page
            p.set_viewport_size({'width': 1366, 'height': 768})
            s.connecter()
            s.aller('/dossier?id=DOS-001')
            bouton = p.locator('[data-pec121-bouton]').first
            bouton.wait_for(state='visible', timeout=15000 * f)
            with p.expect_navigation(timeout=15000 * f):
                bouton.click()
            # ------------------------------------------------------------ Faire le point : échéance québécoise et renvoi vers l'onglet Juridiction
            _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
            ech = p.locator('.pec121-echeances')
            verifier(ech.count() == 1, 'échéances absentes du point')
            texte = ech.inner_text()
            verifier('art. 173' in texte and 'C-25.01' in texte, 'échéance québécoise sans sa source : %r' % texte)
            verifier('fictif' not in texte, 'échéance du moteur français dans un dossier québécois : %r' % texte)
            lien = p.locator('[data-pec121-delais]')
            verifier(lien.count() == 1, 'renvoi « Ouvrir les délais » absent')
            href = lien.get_attribute('href') or ''
            verifier('vue=juridiction' in href and href.endswith('#qb-delais'), 'renvoi vers l’écran québécois attendu : %r' % href)
            s.capture(Path(banc.sortie) / 'P121qb-point.png')
            s.propre('P121qb (point)')
            with p.expect_navigation(timeout=15000 * f):
                lien.click()
            p.wait_for_selector('#qb-delais', timeout=15000 * f)
            verifier('art. 173' in p.locator('#qb-delais').inner_text(), 'carte des délais québécois sans la règle')
            s.propre('P121qb (délais)')
            # ------------------------------------------------------------ Relire ce contrat : playbook québécois
            s.aller('/prendre-en-charge?' + 'dossier=DOS-001&intention=contrat')
            if p.locator('[data-pec121-auto]').count() == 0:
                p.select_option('[data-pec121-document]', label='Contrat de prestation KERVILAC.docx')
                p.locator('[data-pec121-lancer="contrat"]').click()
            _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
            mention = p.locator('.pec121-mention').inner_text()
            verifier('Québec' in mention and 'avocat québécois' in mention, 'playbook québécois non annoncé : %r' % mention)
            tableau = p.locator('.pec121-travail').inner_text()
            verifier('droit français' not in tableau and 'RGPD' not in tableau, 'mention du droit français dans la relecture québécoise')
            s.capture(Path(banc.sortie) / 'P121qb-contrat.png')
            s.propre('P121qb (contrat)')
    finally:
        _remettre(banc)


def _docx(paragraphes, zones=()):
    from agent import trames56117 as T
    corps = [T._p(x) for x in paragraphes] + [T._zone(z, 'Zone %s' % z) for z in zones]
    return T.paquet(T._document(corps))


def p121mc_modeles(banc, s):
    _chemins()
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/modeles-cadre')
    verifier(p.locator('h1', has_text='Importer vos modèles').count() == 1, 'page « Importer vos modèles » absente')
    avant = p.locator('[data-mc121-decision]').count()
    verifier(avant == 0, 'des modèles attendaient déjà une décision')
    consultation = _docx(['NOTE DE CONSULTATION', 'Question posée : [À COMPLÉTER : question]', 'Réponse courte : {{reponse}}',
                          'Nous sommes d’avis que la demande de KERVILAC peut être examinée.'])
    lettre = _docx(['Cabinet ZORVAL', 'Objet : votre dossier', 'Madame, Monsieur,', 'Veuillez agréer nos salutations distinguées.'])
    p.set_input_files('[data-mc121-fichiers]', [
        {'name': 'Consultation type P121mc.docx', 'mimeType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'buffer': consultation},
        {'name': 'Lettre P121mc.docx', 'mimeType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'buffer': lettre}])
    with p.expect_navigation(timeout=60000 * f):
        p.locator('[data-mc121-import] button[type=submit]').click()
    carte = p.locator('[data-mc121-modele]')
    verifier(carte.count() == 1, 'un seul modèle présenté à la fois : %d' % carte.count())
    verifier('Modèle 1 sur 2 à relire' in carte.inner_text(), 'compteur « 1 sur 2 » absent : %r' % carte.inner_text()[:200])
    verifier('Tout accepter' not in p.content(), 'validation en masse proposée')
    verifier('Consultation type P121mc' in carte.inner_text(), 'le premier modèle importé n’est pas présenté en premier')
    s.capture(Path(banc.sortie) / 'P121mc-relire.png')
    form = carte.locator('form[data-mc121-decision]')
    form.locator('select[name=nature]').select_option('consultation')
    form.locator('select[name=type_acte]').select_option('consultation')
    form.locator('select[name=droit]').select_option('FR')
    with p.expect_navigation(timeout=30000 * f):
        form.locator('button[value=accepter]').click()
    carte = p.locator('[data-mc121-modele]')
    verifier(carte.count() == 1 and 'Modèle 1 sur 1 à relire' in carte.inner_text(), 'second modèle non présenté')
    form = carte.locator('form[data-mc121-decision]')
    form.locator('button[value=ecarter]').click()
    p.wait_for_function("() => { const z = document.querySelector('form[data-mc121-decision] .mc121-statut'); return z && z.textContent.trim().length > 0; }",
                        timeout=10000 * f)
    verifier('pourquoi ce modèle est écarté' in form.locator('.mc121-statut').inner_text(), 'écarter sans motif accepté')
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # refus VOULU (écarter sans motif, message lisible) : la console le note
    form.locator('input[name=motif]').fill('doublon du modèle du cabinet')
    with p.expect_navigation(timeout=30000 * f):
        form.locator('button[value=ecarter]').click()
    verifier(p.locator('[data-mc121-vide]').count() == 1, 'il reste des modèles à relire')
    verifier('Consultation type P121mc' in p.locator('.mc121-cadre').inner_text(), 'modèle accepté absent du cadre')
    verifier(p.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), 'barre de défilement horizontale')
    s.propre('P121mc')


PARCOURS = (('P121qb', 'Dossier québécois : « Faire le point » reprend l’échéance du registre québécois (art. 173 C.p.c.) et renvoie à l’onglet Juridiction ; '
                       '« Relire ce contrat » applique le playbook québécois (à faire relire par un avocat québécois)', p121qb_quebec),
            ('P121mc', 'Importer vos modèles : deux modèles Word analysés puis validés un par un (accepté avec corrections, écarté avec motif)', p121mc_modeles))

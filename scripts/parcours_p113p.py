"""5.6.113 (RGPD) : parcours P113p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P113p — « Données d'une personne » (administrateur) :
- une fiche de contact fictive (Jeanne DURAND, jeanne.durand@example.test) ;
- page ouverte depuis l'adresse de la fonction : recherche → module « Contacts et CRM » avec extraits ; aucune case de
  module cochée d'office ;
- « Exporter » : lien de téléchargement d'une archive ZIP (téléchargée par le navigateur, contrôlée : manifeste et module des contacts) ;
- « Aperçu de l'anonymisation » sans module : refus expliqué ; avec « Contacts et CRM » : plan listé, RIEN de modifié tant que la
  confirmation n'est pas donnée (vérifié en base) ; mot de confirmation et case cochés : anonymisation faite, pseudonyme en base ;
- aucune erreur JavaScript ni CSP, aucune requête hors du banc ; captures.
"""
import io
import json
from pathlib import Path
import zipfile

NOM, MEL = 'Jeanne DURAND', 'jeanne.durand@example.test'


def _nav():
    import __main__ as nav
    return nav


def _contact(banc):
    with banc.desk() as d:
        r = d.db.execute("SELECT name, first_name, email FROM contacts5636 WHERE id='p113p-c1'").fetchone()
        return tuple(r) if r else None


def p113p_personne(banc, s):
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    with banc.desk() as d:
        d.db.execute("INSERT OR REPLACE INTO contacts5636(id, kind, category, name, first_name, email, created, updated) "
                     "VALUES('p113p-c1', 'personne', 'client', 'DURAND', 'Jeanne', ?, '2026-11-29', '2026-11-29')", (MEL,))
        d.db.commit()
    s.connecter()
    s.aller('/donnees-personne')
    verifier(p.locator('[data-p113]').count() == 1, 'P113p : page « Données d’une personne » absente')
    p.fill('[data-p113-recherche] textarea[name=termes]', NOM + '\n' + MEL)
    p.click('[data-p113-recherche] button[type=submit]')
    p.wait_for_selector('[data-p113-module="contacts"]', timeout=30000)
    texte = p.inner_text('[data-p113-resultats]')
    verifier('DURAND' in p.inner_text('[data-p113-module="contacts"]'), 'P113p : extrait de la fiche de contact absent')
    coches = p.locator('[data-p113-actions] input[name=modules]:checked').count()
    verifier(coches == 0, 'P113p : %d module(s) coché(s) d’office' % coches)
    s.propre('recherche')
    s.capture(sortie / 'P113p-recherche.png')
    p.click('[data-p113-exporter]')
    lien = p.wait_for_selector('[data-p113-plan] a.ax-btn', timeout=30000)
    with p.expect_download() as attendu:
        lien.click()
    archive = attendu.value.path()
    z = zipfile.ZipFile(io.BytesIO(Path(archive).read_bytes()))
    verifier('manifeste.json' in z.namelist() and 'modules/contacts.json' in z.namelist(), 'P113p : archive incomplète : %s' % z.namelist()[:8])
    verifier(any(l['valeurs'].get('email') == MEL for l in json.loads(z.read('modules/contacts.json'))), 'P113p : fiche absente de l’archive')
    s.propre('export')
    p.click('[data-p113-apercu="anonymiser"]')
    _nav().attendre_calme(p)
    verifier('Choisissez au moins un module' in p.inner_text('[data-p113-statut]'), 'P113p : aperçu sans module accepté')
    p.check('[data-p113-actions] input[name=modules][value=contacts]')
    p.click('[data-p113-apercu="anonymiser"]')
    p.wait_for_selector('[data-p113-plan] form.p113-confirmer', timeout=30000)
    verifier('contacts5636' in p.inner_text('[data-p113-plan]'), 'P113p : plan sans la table des contacts')
    verifier(_contact(banc)[2] == MEL, 'P113p : la fiche a été modifiée par l’aperçu')
    s.capture(sortie / 'P113p-apercu.png')
    p.click('[data-p113-plan] form.p113-confirmer button[type=submit]')     # sans confirmation : refusé
    _nav().attendre_calme(p)
    verifier(_contact(banc)[2] == MEL, 'P113p : anonymisation faite sans confirmation')
    verifier('Confirmation incomplète' in p.inner_text('[data-p113-statut]'), 'P113p : refus sans confirmation non expliqué')
    s.erreurs[:] = [x for x in s.erreurs if '400 (Bad Request)' not in x]   # refus attendu (400) : seule erreur de console admise ici
    p.check('[data-p113-plan] input[name=irreversible]')
    p.fill('[data-p113-plan] input[name=confirmation]', 'ANONYMISER')
    p.click('[data-p113-plan] form.p113-confirmer button[type=submit]')
    p.wait_for_selector('[data-p113-plan] .p113-fait', timeout=30000)
    apres = _contact(banc)
    verifier(apres and MEL not in ''.join(map(str, apres)) and 'Personne-' in ''.join(map(str, apres)), 'P113p : fiche non anonymisée : %s' % (apres,))
    s.propre('anonymisation')
    s.capture(sortie / 'P113p-fait.png')


PARCOURS = (('P113p', 'Données d’une personne : recherche, export, aperçu puis anonymisation confirmée', p113p_personne),)

"""5.6.122 (CJ6, R30) : dans l'export du cabinet, une page hors ligne qui relie chaque acte à ses versions, aux décisions de l'avocat et aux
reçus qui les prouvent.

Recette (fiche R30) : ouvrir l'export dans un dossier vide, sans AxiorHub, et retrouver le dernier acte et sa preuve. Conception propre
(aucun code repris) ; lecture seule dans l'instantané de l'export (même transaction que les tables), dossiers réservés exclus comme partout.

- ``actes/sommaire_des_actes.html`` : page autonome (aucun script, aucune ressource externe) ; en tête, le dernier acte et sa preuve ; puis,
  par dossier, chaque acte et ses versions (numéro, date, état de relecture, dépôt en brouillon, empreinte), les décisions de relecture, et
  les reçus du coffre de preuve dont l'élément a la même empreinte que la version ;
- ``actes/actes_versions_recus.json`` : les mêmes liens, valeurs exactes.
Aucun texte d'acte n'y figure : titres, dates, états et empreintes seulement.
"""
import html
import json
import sqlite3

ETATS_RELECTURE = {'to_review': 'à relire', 'validated': 'validé', 'approved': 'validé', 'rejected': 'écarté', 'changes_requested': 'à reprendre'}


def _table(db, nom):
    try:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    except sqlite3.Error:
        return False


def lire(db, reserves=frozenset()):
    """[{dossier, document, titre, nature, versions: [{numero, le, etat, depot, sha256, decisions, recus}]}] trié par dossier puis date."""
    if not _table(db, 'prepared_items5689'):
        return []
    reserves = {str(x) for x in (reserves or ())}
    decisions, recus = {}, {}
    if _table(db, 'prepared_reviews5689'):
        for r in db.execute('SELECT document_id, version_id, decision, scope, at FROM prepared_reviews5689 ORDER BY at'):
            decisions.setdefault((r[0], r[1]), []).append({'decision': r[2], 'portee': r[3], 'le': r[4]})
    if _table(db, 'coffre_preuve56121') and _table(db, 'coffre_preuve56121_elements'):
        for r in db.execute('SELECT e.sha256, c.titre, c.voie, c.etat, c.maj_le, e.nature, e.nom, c.dossier FROM coffre_preuve56121_elements e '
                            'JOIN coffre_preuve56121 c ON c.id=e.coffre'):
            if str(r[7] or '') in reserves or not r[0]:
                continue
            recus.setdefault(r[0], []).append({'coffre': r[1], 'voie': r[2], 'etat': r[3], 'le': r[4], 'element': r[5], 'nom': r[6]})
    actes = {}
    for r in db.execute('SELECT document_id, version_id, version_number, matter_id, kind, title, sha256, review_state, deposit_state, created '
                        "FROM prepared_items5689 ORDER BY document_id, version_number"):
        if str(r[3] or '') in reserves:
            continue
        a = actes.setdefault(r[0], {'dossier': r[3] or '', 'document': r[0], 'titre': r[5] or '', 'nature': r[4] or '', 'versions': []})
        a['titre'] = r[5] or a['titre']
        a['versions'].append({'numero': r[2], 'version': r[1], 'le': r[9] or '', 'etat': r[7] or '', 'depot': r[8] or '', 'sha256': r[6] or '',
                              'decisions': decisions.get((r[0], r[1]), []), 'recus': recus.get(r[6], []) if r[6] else []})
    return sorted(actes.values(), key=lambda a: (a['dossier'], max((v['le'] for v in a['versions']), default='')))


def dernier(actes):
    """(acte, version) le plus récent ; la version prouvée la plus récente si l'une a un reçu."""
    paires = [(a, v) for a in actes for v in a['versions']]
    if not paires:
        return None, None
    prouvees = [p for p in paires if p[1]['recus']]
    return max(prouvees or paires, key=lambda p: p[1]['le'])


def page(actes, cree=''):
    e = html.escape
    lignes = ['<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
              '<title>Actes, versions et reçus</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:62rem;margin:1rem auto;padding:0 1rem;'
              'color:#1b1b1b;background:#fff}table{border-collapse:collapse;width:100%;margin:.5rem 0 1rem}th,td{border:1px solid #bbb;padding:.25rem .5rem;'
              'text-align:left;vertical-align:top}code{font-size:.85em}.dernier{border-left:4px solid #0b6b3a;padding:.5rem 1rem;background:#eef7f1}'
              '@media (prefers-color-scheme:dark){body{background:#161616;color:#f2f2f2}th,td{border-color:#555}.dernier{background:#13261b}}</style></head><body>',
              '<h1>Actes, versions et reçus</h1>',
              '<p>Export du %s. Chaque acte est relié à ses versions, aux décisions de relecture et aux reçus du coffre de preuve qui portent la même '
              'empreinte SHA-256. Les fichiers eux-mêmes sont dans <code>documents/</code> (si inclus) ; les tables complètes dans les dossiers de l’export. '
              '<a href="../index.html">Sommaire</a> (export de départ).</p>' % e(str(cree or ''))]
    a, v = dernier(actes)
    if a:
        preuve = '; '.join('%s (%s, %s)' % (r['coffre'] or r['nom'], r['voie'] or '—', r['etat'] or '—') for r in v['recus']) or 'aucun reçu au coffre de preuve'
        lignes.append('<div class="dernier" id="dernier"><h2>Dernier acte et sa preuve</h2><p><strong>%s</strong> — dossier %s, version %s du %s, %s.</p>'
                      '<p>Preuve : %s. Empreinte : <code>%s</code>.</p></div>' % (
                          e(a['titre'] or a['document']), e(a['dossier'] or '—'), e(str(v['numero'])), e(v['le'][:10]),
                          e(ETATS_RELECTURE.get(v['etat'], v['etat'] or '—')), e(preuve), e(v['sha256'] or '—')))
    else:
        lignes.append('<p>Aucun acte produit dans cet export.</p>')
    dossier = None
    for a in actes:
        if a['dossier'] != dossier:
            dossier = a['dossier']
            lignes.append('<h2>Dossier %s</h2>' % e(dossier or 'sans dossier'))
        lignes.append('<h3>%s</h3><table><thead><tr><th scope="col">Version</th><th scope="col">Date</th><th scope="col">Relecture</th>'
                      '<th scope="col">Décisions</th><th scope="col">Dépôt</th><th scope="col">Reçus</th><th scope="col">Empreinte</th></tr></thead><tbody>' % e(a['titre'] or a['document']))
        for v in a['versions']:
            lignes.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td><code>%s</code></td></tr>' % (
                e(str(v['numero'])), e(v['le'][:16]), e(ETATS_RELECTURE.get(v['etat'], v['etat'] or '—')),
                e('; '.join('%s le %s' % (d['decision'], d['le'][:10]) for d in v['decisions']) or '—'), e(v['depot'] or '—'),
                e('; '.join('%s (%s)' % (r['coffre'] or r['nom'], r['etat'] or '—') for r in v['recus']) or '—'), e((v['sha256'] or '—')[:16])))
        lignes.append('</tbody></table>')
    lignes.append('<p>Ce fichier n’est pas chiffré : il contient des données couvertes par le secret professionnel.</p></body></html>')
    return '\n'.join(lignes).encode('utf-8')


def json_octets(actes):
    return json.dumps(actes, ensure_ascii=False, indent=1).encode('utf-8')

"""5.6.126 (lot AT) : alerte quand un texte cité dans un acte validé change.

1. **À la validation** d'un document Word du cabinet (``livrables5689``, relu ou validé), travail de fond ``textes_cites56126_noter`` :
   les articles cités (``references56108.extraire``) sont vérifiés au jour de la validation (``textes_verifies56126``) et mémorisés avec
   la version vérifiée (identifiant LEGIARTI) — table ``textes_cites56126``. Sans connecteur (ni JusticeLibre, ni copie locale des codes),
   rien n'est mémorisé et la limite est dite.
2. **Chaque nuit** (fin de la revue nocturne, ``surveiller``) : chaque article mémorisé est relu à la date du jour ; une version nouvelle,
   une abrogation ou un article introuvable devient une ALERTE dans « Cette nuit » (dossier, document, article, version vérifiée et
   version d'aujourd'hui, lien de contrôle) — une seule fois par changement. Rien n'est modifié dans le document.
"""
from datetime import date, datetime, timezone
import uuid

JOB = 'textes_cites56126_noter'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS textes_cites56126(id TEXT PRIMARY KEY, item TEXT NOT NULL, matter TEXT NOT NULL, titre TEXT NOT NULL, code TEXT NOT NULL,
    numero TEXT NOT NULL, version TEXT NOT NULL, verifie_le TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', alerte_version TEXT NOT NULL DEFAULT '',
    UNIQUE(item, code, numero));
CREATE INDEX IF NOT EXISTS textes_cites56126_matter ON textes_cites56126(matter);
'''
EXPORT = (('dossiers', 'textes_cites_dans_les_actes_valides', 'textes_cites56126', 'desk.sqlite3', 'matter'),)


def schema(desk):
    desk.db.executescript(SCHEMA)
    colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(textes_cites56126)')}
    if 'genre' not in colonnes:   # 5.6.128 (P8) : décisions citées aussi (« article » pour les lignes existantes)
        desk.db.execute("ALTER TABLE textes_cites56126 ADD COLUMN genre TEXT NOT NULL DEFAULT 'article'")
    desk.db.commit()


def noter(desk, item, texte, connecteur, aujourdhui=None):
    """Mémorise les articles vérifiés cités par ``texte`` (document ``item`` : dict avec id, matter_id, title). Rend le nombre retenu."""
    from .references56108 import extraire
    from .textes_verifies56126 import verifier
    schema(desk)
    aujourdhui = aujourdhui or date.today()
    refs = [r for r in extraire(texte or '') if (r['type'] == 'article' and r['code']) or r['type'] == 'decision']
    if not refs or connecteur is None:
        return 0
    n = 0
    for ref, res in zip(refs, verifier(refs, aujourdhui, connecteur, aujourdhui=aujourdhui)):
        if res.get('statut') != 'verifie' or not res.get('version'):
            continue
        genre = 'decision' if ref['type'] == 'decision' else 'article'   # 5.6.128 (P8) : une décision garde sa clé (juridiction, numéro)
        desk.db.execute('INSERT OR IGNORE INTO textes_cites56126(id,item,matter,titre,code,numero,version,verifie_le,source,genre) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex, item['id'], item.get('matter_id') or '', str(item.get('title') or '')[:200],
                         ref['cle'] if genre == 'decision' else ref['code'], ref['numero'], res['version'], aujourdhui.isoformat(),
                         str(res.get('source') or '')[:300], genre))
        n += 1
    desk.db.commit()
    return n


def job(desk, args, lire=None, connecteur=None):
    from .textes_verifies56126 import connecteur_du_cabinet
    from .verification5689 import paragraphes
    r = desk.db.execute('SELECT id, matter_id, title, path FROM prepared_items5689 WHERE id=?', (str((args or {}).get('item') or ''),)).fetchone()
    if not r or not str(r['path'] or '').lower().endswith('.docx'):
        return {'articles': 0}
    if lire is None:
        from .office440 import dav_client
        c = dav_client(desk)
        lire = lambda item: c.download(c.stat(item['path']))   # noqa: E731
    connecteur = connecteur or connecteur_du_cabinet(desk)
    if connecteur is None:
        return {'articles': 0, 'limite': 'aucun connecteur (JusticeLibre ou copie locale des codes) : articles non mémorisés'}
    texte = '\n'.join(p for p in paragraphes(lire(dict(r))) if isinstance(p, str))
    return {'articles': noter(desk, dict(r), texte, connecteur)}


def surveiller(desk, connecteur, nuit, aujourdhui=None):
    """Relit chaque article mémorisé ; un changement devient une alerte de la revue nocturne (une seule fois par version nouvelle)."""
    from .textes_verifies56126 import requete
    schema(desk)
    aujourdhui = aujourdhui or date.today()
    if connecteur is None:
        return 0
    from . import revue_nuit56126 as RN
    RN.schema(desk)
    vus, alertes = {}, 0
    for t in [dict(x) for x in desk.db.execute("SELECT * FROM textes_cites56126 WHERE genre='decision'")]:   # 5.6.128 (P8)
        if _surveiller_decision(desk, connecteur, nuit, t, vus, RN):
            alertes += 1
    for t in [dict(x) for x in desk.db.execute("SELECT * FROM textes_cites56126 WHERE genre='article'")]:
        cle = (t['code'], t['numero'])
        if cle not in vus:
            try:
                vus[cle] = connecteur.article(requete({'type': 'article', 'code': t['code'], 'numero': t['numero'], 'cle': ''}, aujourdhui))
            except Exception:   # noqa: BLE001 — source indisponible : on réessaiera la nuit suivante
                vus[cle] = 'indisponible'
        actuel = vus[cle]
        if actuel == 'indisponible':
            continue
        fin = str((actuel or {}).get('date_fin') or '')
        if actuel is None:
            nouveau, quoi = 'introuvable', 'introuvable aujourd’hui (abrogé ou renuméroté ?)'
        elif str(actuel.get('etat') or '').upper().startswith('ABROG') and fin and fin <= aujourdhui.isoformat():
            nouveau, quoi = 'abroge:' + str(actuel.get('legiarti') or ''), 'abrogé le %s' % fin
        elif str(actuel.get('legiarti') or '') != t['version']:
            nouveau, quoi = str(actuel.get('legiarti') or ''), 'nouvelle rédaction en vigueur depuis le %s' % (actuel.get('date_debut') or '?')
        else:
            continue
        if nouveau == t['alerte_version']:
            continue
        c = {'dossier': t['matter'], 'genre': 'texte', 'cle': 'texte:%s:%s:%s:%s' % (t['item'], t['code'], t['numero'], nouveau),
             'constat': 'Article %s du %s cité dans « %s » (vérifié le %s) : %s.' % (t['numero'], t['code'], t['titre'], t['verifie_le'], quoi),
             'preuve': 'Version vérifiée : %s ; aujourd’hui : %s. %s' % (t['version'], (actuel or {}).get('legiarti') or '—', (actuel or {}).get('source_url') or '')}
        RN._noter(desk, nuit, c, 'alerte')
        desk.db.execute('UPDATE textes_cites56126 SET alerte_version=? WHERE id=?', (nouveau, t['id']))
        alertes += 1
    desk.db.commit()
    return alertes


def _surveiller_decision(desk, connecteur, nuit, t, vus, RN):
    """5.6.128 (P8) : une décision citée dans un acte validé est relue par sa référence ; introuvable aujourd'hui (retirée de la base
    publique, renumérotée) → alerte « Cette nuit », une seule fois. Source indisponible : on réessaiera la nuit suivante."""
    from .textes_verifies56126 import requete
    cle = ('decision', t['code'])
    if cle not in vus:
        try:
            vus[cle] = connecteur.decision(requete({'type': 'decision', 'cle': t['code'], 'numero': t['numero'], 'code': ''}))
        except Exception:   # noqa: BLE001
            vus[cle] = 'indisponible'
    actuel = vus[cle]
    if actuel == 'indisponible' or actuel:
        return False
    if t['alerte_version'] == 'retiree':
        return False
    c = {'dossier': t['matter'], 'genre': 'texte', 'cle': 'decision:%s:%s:retiree' % (t['item'], t['code']),
         'constat': 'Décision n° %s citée dans « %s » (vérifiée le %s) : introuvable aujourd’hui dans la source (retirée ou renumérotée ?).'
                    % (t['numero'], t['titre'], t['verifie_le']),
         'preuve': 'Identifiant vérifié : %s. %s' % (t['version'], t['source'] or '')}
    RN._noter(desk, nuit, c, 'alerte')
    desk.db.execute("UPDATE textes_cites56126 SET alerte_version='retiree' WHERE id=?", (t['id'],))
    return True

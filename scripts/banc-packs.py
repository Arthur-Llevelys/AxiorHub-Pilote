#!/usr/bin/env python3
"""5.6.121 (lot PK) : banc d'essai des packs de droit (``agent/data/packs/<DOSSIER>/``).

Vérifie, pour chaque pack : pack.json valide, chaque pièce valide et son empreinte, fonctions propres au droit français masquées hors FR
(et québécoises hors CA-QC), devise et formats cohérents (metier.json, facture, profil.json du lot CJ), sources officielles, délais de
procédure vides hors FR et CA-QC (« à fournir par un relecteur du pays »), aucune pièce vide prétendue relue, jours fériés recalculés et
comparés aux listes publiées (GOV.UK, OPM, BOE, BMI), renvois vers la bibliothèque et les modules existants ; puis des dossiers fictifs par
pays (DURAND, MARTIN, KERVILAC, ZORVAL ; example.test) dans une base en mémoire : fonctions proposées selon le droit du dossier.

Aucun réseau, aucune écriture hors de ``--empreintes``. Sortie lisible ; code de retour 1 en cas d'écart.

    python scripts/banc-packs.py                 # banc complet
    python scripts/banc-packs.py --strict        # une pièce du lot CJ sans empreinte compte comme un écart
    python scripts/banc-packs.py --empreintes    # inscrit dans chaque pack.json les empreintes SHA-256 des pièces présentes
    python scripts/banc-packs.py --distribution DOSSIER   # 5.6.122 (CJ2) : archives et catalogue contrôlés avant signature
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

RACINE_DEPOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE_DEPOT))

from agent import packs56121 as P   # noqa: E402

# Listes publiées, relevées le 2026-12-12 : GOV.UK (bank holidays), OPM (federal holidays, jours chômés), BOE-A-2026-21254 (fêtes nationales
# non remplaçables de 2027), BMI (neuf jours fériés protégés dans tous les Länder ; dates de Pâques calculées).
REFERENCES = {
    ('GB-EAW', 2026): ['2026-01-01', '2026-04-03', '2026-04-06', '2026-05-04', '2026-05-25', '2026-08-31', '2026-12-25', '2026-12-28'],
    ('GB-EAW', 2027): ['2027-01-01', '2027-03-26', '2027-03-29', '2027-05-03', '2027-05-31', '2027-08-30', '2027-12-27', '2027-12-28'],
    ('US', 2026): ['2026-01-01', '2026-01-19', '2026-02-16', '2026-05-25', '2026-06-19', '2026-07-03', '2026-09-07', '2026-10-12', '2026-11-11',
                   '2026-11-26', '2026-12-25'],
    ('US', 2027): ['2027-01-01', '2027-01-18', '2027-02-15', '2027-05-31', '2027-06-18', '2027-07-05', '2027-09-06', '2027-10-11', '2027-11-11',
                   '2027-11-25', '2027-12-24'],
    ('ES', 2027): ['2027-01-01', '2027-03-26', '2027-05-01', '2027-10-12', '2027-11-01', '2027-12-06', '2027-12-08', '2027-12-25'],
    ('DE', 2027): ['2027-01-01', '2027-03-26', '2027-03-29', '2027-05-01', '2027-05-06', '2027-05-17', '2027-10-03', '2027-12-25', '2027-12-26'],
}
DOSSIERS = (('DOS-001', 'DURAND c/ KERVILAC', 'FR'), ('DOS-002', 'KERVILAC c/ MARTIN', 'CA-QC'), ('DOS-003', 'MARTIN GmbH c/ ZORVAL', 'DE'),
            ('DOS-004', 'ZORVAL S.L. c/ DURAND', 'ES'), ('DOS-005', 'DURAND Ltd v ZORVAL', 'GB-EAW'), ('DOS-006', 'MARTIN Inc. v. KERVILAC', 'US'))


class Rapport:
    def __init__(self):
        self.ecarts, self.lignes = 0, []

    def ok(self, texte):
        self.lignes.append('  OK     ' + texte)

    def note(self, texte):
        self.lignes.append('  NOTE   ' + texte)

    def ecart(self, texte):
        self.ecarts += 1
        self.lignes.append('  ÉCART  ' + texte)

    def titre(self, texte):
        self.lignes.append(texte)


class BureauFictif:
    """Base en mémoire : réglages et droit des dossiers fictifs, rien d'autre (aucun fichier, aucun réseau)."""

    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)')
        self.c = {}
        self._schema_key = 'banc-packs-%d' % id(self)

    def settings(self, key, default=None):
        r = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(r[0]) if r else default


def ecrire_empreintes(racine):
    for code in P.codes_livres(racine):
        d = Path(racine) / code
        pj = d / 'pack.json'
        if not pj.is_file():
            continue
        data = json.loads(pj.read_text(encoding='utf-8'))
        fichiers, _ = P._lire_dossier(d)
        data['empreintes'] = {n: P.empreinte_piece(b) for n, b in sorted(fichiers.items()) if n not in ('pack.json', P.SIGNATURE)}
        pj.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
        print('%s : %d empreinte(s) inscrite(s).' % (code, len(data['empreintes'])))


def _hote(url):
    return url.split('/')[2].split(':')[0].lower() if url.startswith('https://') else ''


def _officielle(url):
    h = _hote(url)
    return any(h == s or h.endswith('.' + s) for s in P.SOURCES_OFFICIELLES)


def _sources(metier):
    fe, tx, fa, mo = metier['feries'], metier['taxes'], metier.get('facture') or {}, metier.get('monnaie') or {}
    out = [fe.get('source', ''), fe.get('source_annuelle', ''), tx.get('source', ''), fa.get('reference_controle', ''), mo.get('source', '')]
    out += [r['url'] for r in metier['registres']] + [r['source'] for r in metier['registres']]
    out += [x['source'] for x in tx.get('taux_reduits') or []] + [x['source'] for x in (fe.get('regions') or {}).values()]
    return [u for u in out if u]


def verifier_pack(code, racine, strict, r):
    res = P.charger(code, racine)
    r.titre('Pack %s' % code)
    if not res['valide']:
        r.ecart('pack.json : %s' % ' ; '.join(res['erreurs']))
        return
    r.ok('pack.json valide (version %d, %s, %s)' % (res['version'], res['pack']['niveau'], res['pack']['relecture']['statut']))
    for nom, p in sorted(res['pieces'].items()):
        if p['etat'] == 'valide':
            r.ok('%s valide, empreinte vérifiée' % nom if not p.get('avertissements') else '%s valide' % nom)
            for a in p.get('avertissements') or []:
                (r.ecart if strict else r.note)('%s : %s (scripts/banc-packs.py --empreintes)' % (nom, a))
        elif p['etat'] == 'absente':
            (r.note if nom in P.CJ else r.ecart)('%s : %s' % (nom, p['message']))
        else:
            r.ecart('%s écartée : %s' % (nom, p['message']))
    for nom, motif in res['ignores']:
        r.ecart('%s : %s' % (nom, motif))
    rel = res['pack']['relecture']
    if rel['statut'] == 'relu':
        for nom in rel.get('pieces') or []:
            p = res['pieces'].get(nom) if nom != 'pack.json' else {'etat': 'valide'}
            if not p or p['etat'] != 'valide':
                r.ecart('%s déclarée relue mais absente ou écartée' % nom)
    metier = (res['pieces'].get('metier.json') or {}).get('valeur')
    if not metier:
        r.ecart('metier.json indisponible : fonctions et formats non vérifiables')
        return res
    m = set(metier['fonctions']['masquees'])
    francaises, quebecoises = set(P.FONCTIONS_FRANCAISES), set(P.FONCTIONS_QUEBECOISES)
    if code == 'FR':
        (r.ok if not (m & francaises) else r.ecart)('fonctions françaises proposées pour le droit français')
    else:
        manquantes = sorted(francaises - m)
        (r.ecart if manquantes else r.ok)('fonctions françaises masquées hors FR' + (' (manquent : %s)' % ', '.join(manquantes) if manquantes else ''))
    if code != 'CA-QC':
        manquantes = sorted(quebecoises - m)
        (r.ecart if manquantes else r.ok)('fonctions québécoises masquées hors CA-QC' + (' (manquent : %s)' % ', '.join(manquantes) if manquantes else ''))
    if code not in ('FR', 'CA-QC'):
        d = metier['delais_procedure']
        if res['pack']['niveau'] == 'ouvert':   # 5.6.132 : les délais sont tenus par le calculateur, chacun avec son texte et sa source
            from agent import delais132 as D
            module = D.BASE / (code + '.json')
            try:
                nombre = len(D.module(module)[0]['regles'])
            except Exception as ex:   # noqa: BLE001 - module absent ou invalide : l'écart le dit
                nombre = 0
                r.ecart('module de délais %s : %s' % (module.name, ex))
            (r.ok if not d['regles'] and d['statut'] == 'renvoi' and nombre else r.ecart)('délais de procédure : renvoi au calculateur, %d règle(s)' % nombre)
        else:
            (r.ok if not d['regles'] and d['statut'] == P.A_FOURNIR else r.ecart)('délais de procédure vides, annoncés « %s »' % P.A_FOURNIR)
        for u in _sources(metier):
            if not _officielle(u):
                r.ecart('source non reconnue comme officielle : %s' % u)
        r.ok('%d source(s) officielle(s) citée(s)' % len(_sources(metier)))
        devise = (metier.get('monnaie') or {}).get('code', '')
        fact = (metier.get('facture') or {}).get('monnaie', '')
        (r.ok if devise and devise == fact else r.ecart)('devise %s (facture : %s)' % (devise or '—', fact or '—'))
        profil = (res['pieces'].get('profil.json') or {}).get('valeur')
        if profil:
            (r.ok if profil.get('devise') == devise else r.ecart)('devise du profil (lot CJ) : %s' % profil.get('devise'))
            fmt = profil.get('formats') or {}
            (r.ok if fmt.get('date') else r.ecart)('format de date du profil : %s' % fmt.get('date', '—'))
        else:
            r.note('profil.json (lot CJ) absent : devise et formats vérifiés sur metier.json seulement')
    for (c, annee), attendus in REFERENCES.items():
        if c != code:
            continue
        jours = P.feries(code, annee)
        calcules = sorted(j['observe'] for j in jours if j['observe'] and not j['a_verifier'])
        (r.ok if calcules == attendus else r.ecart)('jours fériés %d conformes à la liste publiée%s' % (
            annee, '' if calcules == attendus else ' (calculés : %s)' % ', '.join(calcules)))
    for annee in (2026, 2027, 2028):
        if not P.feries(code, annee):
            r.ecart('aucun jour férié calculé pour %d' % annee)
    try:
        from agent import bibliotheque5639 as B
        manquants = [t for t in res['pack'].get('renvois_trames') or [] if t not in B.BUILTIN]
        (r.ecart if manquants else r.ok)('trames de la bibliothèque reprises par renvoi : %d%s' % (
            len(res['pack'].get('renvois_trames') or []), (' (introuvables : %s)' % ', '.join(manquants)) if manquants else ''))
    except ImportError:
        r.note('bibliothèque des modèles non chargée : renvois non vérifiés')
    for rv in metier.get('renvois') or []:
        if not (RACINE_DEPOT / 'agent' / (rv['module'] + '.py')).is_file():
            r.ecart('renvoi vers un module absent : %s' % rv['module'])
    pb = (res['pieces'].get('playbook.json') or {}).get('valeur')
    if pb and pb.get('renvoi') and not (RACINE_DEPOT / 'agent' / 'data' / pb['renvoi']).is_file():
        r.note('playbook : renvoi vers %s (fichier d’un autre lot, absent de cette copie)' % pb['renvoi'])
    for nom, meta in sorted((res['pack'].get('trames') or {}).items()):
        if meta['statut_relecture'] != 'non relu' and rel['statut'] != 'relu':
            r.ecart('%s prétendue relue sans relecture du pack' % nom)
    return res


def verifier_dossiers(r):
    from agent import juridiction56120 as J
    r.titre('Dossiers fictifs par pays')
    desk = BureauFictif()
    desk.db.executescript(J.SCHEMA)
    for mid, titre, code in DOSSIERS:
        desk.db.execute('INSERT INTO juridiction56120_dossiers(matter, droit) VALUES(?,?)', (mid, P.CODE_INTERNE.get(code, code)))
    for mid, titre, code in DOSSIERS:
        retenu = P.droit_retenu(desk, mid)
        if retenu != code:
            r.note('%s (%s) : droit %s pas encore pris en charge par juridiction56120 dans cette copie (lot CJ) : vérifié par le code' % (mid, titre, code))
        ok = True
        for fid in ('rpva_ebarreau', 'acte_avocat_electronique', 'controles_siren_tva', 'delais_fr', 'formulaires'):
            dispo = P.fonction_disponible(desk, fid, mid, code=None if retenu == code else code)
            if dispo != (code == 'FR'):
                r.ecart('%s (%s) : « %s » %s' % (mid, titre, fid, 'proposée hors du droit français' if dispo else 'masquée pour le droit français'))
                ok = False
        dispo_qc = P.fonction_disponible(desk, 'fideicommis', mid, code=None if retenu == code else code)
        if dispo_qc != (code == 'CA-QC'):
            r.ecart('%s (%s) : « fideicommis » mal %s' % (mid, titre, 'proposé' if dispo_qc else 'masqué'))
            ok = False
        if ok:
            r.ok('%s (%s, %s) : fonctions proposées selon le droit du dossier' % (mid, titre, code))
        try:
            from agent import cadrage56121
            (r.ok if cadrage56121.lire_piece(P.CODE_INTERNE.get(code, code), 'cadrage') else r.ecart)('%s : cadrage de l’IA du droit %s lu' % (mid, code))
        except ImportError:
            pass


def _scan_confidentialite():
    """Contrôles de ``scripts/privacy-scan.py`` (noms réels, adresses, numéros, liste personnelle ``.privacy-denylist``) appliqués au texte
    des archives : un pack publié ne doit rien contenir de ce que le dépôt refuse."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('privacy_scan_banc', RACINE_DEPOT / 'scripts' / 'privacy-scan.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.scan_text, mod.denylist()


def verifier_distribution(dossier, r, signataires=None):
    """5.6.122 (lot CJ2) : dossier de distribution (``packs-catalogue.json`` et les archives qu'il liste), contrôlé avant signature et
    publication, comme le fera le serveur : forme du catalogue, chaque archive présente avec l'empreinte du catalogue, lisible
    (``lire_archive``), pack valide et complet, code et version conformes au catalogue et au registre de routage (``routage56122.json`` :
    empreintes de ``pack.json`` et de l'archive), aucune archive hors catalogue, confidentialité ; signatures ``.sig`` vérifiées si présentes
    (``--signataires`` : fichier des clés autorisées ; sinon la clé des versions du logiciel). Aucun réseau, aucune écriture."""
    import hashlib
    import re
    from agent import routage56122 as R
    dossier = Path(dossier)
    r.titre('Distribution : %s' % dossier.name)
    chemin = dossier / 'packs-catalogue.json'
    if not chemin.is_file():
        r.ecart('packs-catalogue.json absent')
        return
    corps = chemin.read_bytes()
    try:
        data = json.loads(corps.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        r.ecart('packs-catalogue.json illisible')
        return
    if not isinstance(data, dict) or data.get('format') != 'axiorhub-packs-1' or not isinstance(data.get('revision'), int) \
            or isinstance(data.get('revision'), bool) or not isinstance(data.get('packs'), list) or not data['packs']:
        r.ecart('catalogue mal formé (format axiorhub-packs-1, revision entière, liste packs non vide)')
        return
    r.ok('catalogue : révision %d, %d pack(s)' % (data['revision'], len(data['packs'])))
    registre = R.catalogue()
    scan_text, deny = _scan_confidentialite()
    if deny is None:
        r.note('liste personnelle .privacy-denylist absente : seuls les contrôles génériques de confidentialité sont appliqués')
    listes, codes = set(), set()
    for x in data['packs']:
        if not isinstance(x, dict):
            r.ecart('entrée du catalogue mal formée')
            continue
        code, fichier, version = P.dossier_du_code(x.get('code')), str(x.get('fichier') or ''), x.get('version')
        if not code or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}\.zip', fichier) or not isinstance(version, int) or isinstance(version, bool) \
                or not P.EMPREINTE_RX.fullmatch(str(x.get('empreinte') or '')):
            r.ecart('entrée du catalogue mal formée : %s' % (fichier or code or '?'))
            continue
        if code in codes:
            r.ecart('%s : listé deux fois dans le catalogue' % code)
        codes.add(code)
        listes.add(fichier)
        f = dossier / fichier
        if not f.is_file():
            r.ecart('%s : archive absente' % fichier)
            continue
        octets = f.read_bytes()
        empreinte = 'sha256:' + hashlib.sha256(octets).hexdigest()
        if empreinte != x['empreinte']:
            r.ecart('%s : empreinte différente de celle du catalogue' % fichier)
            continue
        try:
            fichiers = P.lire_archive(octets)
        except Exception as ex:   # noqa: BLE001 — Stop ou erreur de lecture : écart nommé
            r.ecart('%s : archive refusée (%s)' % (fichier, ex))
            continue
        try:
            entete = json.loads(fichiers['pack.json'].decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            r.ecart('%s : pack.json illisible' % fichier)
            continue
        if P.dossier_du_code(entete.get('code')) != code:
            r.ecart('%s : code du pack différent de celui du catalogue' % fichier)
            continue
        res = P.analyser(code, fichiers, 'importe')
        if not P._complet(res):
            r.ecart('%s : pack invalide ou incomplet (%s)' % (fichier, '; '.join(res['erreurs'][:2]) or 'pièce écartée'))
            continue
        if res['version'] != version:
            r.ecart('%s : version %s dans le pack, %s dans le catalogue' % (fichier, res['version'], version))
            continue
        reg = registre.get(code)
        if reg is None:
            r.note('%s : absent du registre de routage (aucune tâche routée vers ce droit)' % code)
        elif reg.get('version') != version or reg.get('archive') != empreinte or reg.get('manifest') != P.empreinte_piece(fichiers['pack.json']):
            r.ecart('%s : version ou empreintes différentes du registre de routage (routage56122.json)' % code)
            continue
        problemes = []
        for nom, contenu in sorted(fichiers.items()):
            texte = re.sub(r'sha256:[0-9a-f]{64}', 'sha256:…', contenu.decode('utf-8', 'replace'))   # empreintes : pas des numéros de téléphone
            problemes += ['%s : %s' % (nom, p) for p in sorted(set(scan_text('packs/%s/%s' % (code, nom), texte, deny)))]
        if problemes:
            r.ecart('%s : confidentialité : %s' % (fichier, ' | '.join(problemes[:3])))
            continue
        sig = f.with_name(f.name + '.sig')
        if sig.is_file():
            try:
                P._signature_valide(octets, sig.read_bytes(), signataires)
            except Exception as ex:   # noqa: BLE001
                r.ecart('%s : signature refusée (%s)' % (fichier, ex))
                continue
            r.ok('%s : v%d, %d pièce(s), signature valide' % (fichier, version, len(fichiers)))
        else:
            r.ok('%s : v%d, %d pièce(s), non signé' % (fichier, version, len(fichiers)))
    for f in sorted(dossier.glob('*.zip')):
        if f.name not in listes:
            r.ecart('%s : archive hors catalogue (ni signée ni publiée)' % f.name)
    sig = dossier / 'packs-catalogue.json.sig'
    if sig.is_file():
        try:
            P.verifier_catalogue(corps, sig.read_bytes(), signataires)
            r.ok('packs-catalogue.json : signature valide')
        except Exception as ex:   # noqa: BLE001
            r.ecart('packs-catalogue.json : signature refusée (%s)' % ex)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Banc d’essai des packs de droit (aucun réseau).')
    ap.add_argument('--racine', default=str(P.RACINE))
    ap.add_argument('--strict', action='store_true', help='une pièce du lot CJ sans empreinte compte comme un écart')
    ap.add_argument('--empreintes', action='store_true', help='inscrit les empreintes des pièces présentes dans chaque pack.json')
    ap.add_argument('--distribution', metavar='DOSSIER', help='5.6.122 (CJ2) : contrôle avant signature d’un dossier de distribution '
                    '(packs-catalogue.json et archives) ; rien n’est écrit')
    ap.add_argument('--signataires', metavar='FICHIER', help='avec --distribution : clés autorisées pour vérifier les .sig (défaut : clé des versions)')
    a = ap.parse_args(argv)
    if a.distribution:
        r = Rapport()
        verifier_distribution(a.distribution, r, a.signataires)
        print('\n'.join(r.lignes))
        print('\n%s : %d écart(s).' % ('Distribution des packs conforme' if not r.ecarts else 'Distribution des packs en échec', r.ecarts))
        return 1 if r.ecarts else 0
    if a.empreintes:
        ecrire_empreintes(a.racine)
        return 0
    r = Rapport()
    for code in P.codes_livres(a.racine):
        verifier_pack(code, a.racine, a.strict, r)
    if Path(a.racine).resolve() == P.RACINE.resolve():
        verifier_dossiers(r)
    print('\n'.join(r.lignes))
    print('\n%s : %d écart(s).' % ('Banc des packs de droit réussi' if not r.ecarts else 'Banc des packs de droit en échec', r.ecarts))
    return 1 if r.ecarts else 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    sys.exit(main())

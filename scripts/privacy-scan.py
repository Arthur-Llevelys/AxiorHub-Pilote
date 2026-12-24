#!/usr/bin/env python3
"""Bloque une publication lorsque le dépôt contient des données personnelles, des dossiers de clients ou des secrets.

  python3 scripts/privacy-scan.py            # tout le dépôt (code, documentation, modèles .docx/.odt et leurs métadonnées)

Contrôles :
- identité de l'auteur hors des fichiers d'attribution autorisés (NOTICE, AUTHORS.md, README.md, page « À propos »…) ;
- domaines, adresses électroniques et numéros de téléphone réels (seuls les domaines d'exemple sont admis) ;
- chemins de serveur, adresses IP écrites en dur ;
- clés privées et clés d'API ;
- liste personnelle facultative ``.privacy-denylist`` (un terme par ligne : noms de clients, adversaires, numéros de dossier),
  jamais publiée (voir .gitignore), pour vérifier qu'aucun dossier réel n'a été copié dans le code.
"""
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {'.git', '__pycache__', '.pytest_cache', 'dist', 'build', '_vendor'}  # _vendor : bibliothèques tierces (auteurs publics)
# Données d'exploitation (jamais publiées) : seulement les dossiers « data » de la racine et du VPS ; agent/data et tests/data sont contrôlés.
EXCLUDED_ROOTS = ('data/', 'deploy/vps/data/')
EXCLUDED_FILES = {'scripts/privacy-scan.py', '.privacy-denylist', 'MANIFEST.sha256', 'SBOM.cdx.json', 'agent/static/carbon5682.js', 'agent/static/pdfjs5682.js', 'agent/static/pdf.worker5682.js'}  # bibliothèques tierces minifiées
EXCLUDED_FILES |= {'agent/static/excalidraw56103.js', 'agent/static/excalidraw56103.css'}   # 5.6.103 (lot T) : tableau blanc (Excalidraw) minifié
EXCLUDED_FILES |= {'LICENSES/Excalidraw-5.6.103-licences.txt'}   # 5.6.103 : textes de licence tiers (avis de droits d'auteur des auteurs, à garder intacts)
EXCLUDED_FILES |= {'LICENSES/GPL-3.0-piper-tts-espeak-ng.txt', 'LICENSES/Apache-2.0-piper-tts-g2pW.txt', 'LICENSES/BSD-3-Clause-numpy.txt',
                   'LICENSES/MIT-onnxruntime.txt', 'LICENSES/onnxruntime-ThirdPartyNotices.txt'}   # 5.6.118 (lot N2) : textes de licence du moteur Piper (intacts)
EXCLUDED_FILES |= {'LICENSES/MIT-markitdown.txt', 'LICENSES/markitdown56118-dependances.txt', 'LICENSES/GPL-2.0-pandoc.txt'}   # 5.6.118 (lot P) : textes de licence de MarkItDown, de ses dépendances et de Pandoc (intacts)
EXCLUDED_FILES |= {'LICENSES/MIT-llama.cpp.txt'}   # 5.6.118 (lot E2) : texte de licence de llama.cpp (llama-server téléchargé à la demande, intact)
EXCLUDED_FILES |= {'.carte-tests.json', '.durees-tests.json'}   # 5.6.118 : fichiers de travail du lanceur de tests (ignorés par git, jamais publiés)
EXCLUDED_FILES |= {'scripts/pyhanko-requirements.txt'}   # 5.6.121 (lot SG) : noms de paquets et empreintes SHA-256 seulement (une empreinte contient une suite prise pour un numéro)
EXCLUDED_ROOTS += ('agent/static/excalidraw56103/',)   # 5.6.103 (lot T) : morceaux et polices d'Excalidraw (empreintes : scripts/build-excalidraw.py --verifier)
EXCLUDED_ROOTS += ('agent/static/wordcraft-0.18.1/',)   # 5.6.108 (lot W) : WordCraft, archive tierce inchangée (empreintes : wordcraft56108.FICHIERS ; noms générés pris pour des numéros)
EXCLUDED_ROOTS += ('agent/static/gridcraft-0.19.1/', 'agent/static/pdfcraft-0.21.1/', 'agent/static/deckcraft-0.18.1/')   # 5.6.110 (lot E) : archives tierces inchangées (empreintes : craft56109.RELEASES)
EXCLUDED_FILES |= {'resources/skills/mike/general/msa-draft/assets/template.docx', 'resources/skills/mike/general/msa-review/assets/template.docx',
                   'resources/skills/mike/general/proofread/SKILL.md'}   # 5.6.126 : textes tiers MikeOSS inchangés (licence MIT) ; adresses d'exemple fictives (company.com, acme.com)
BINARY = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.pdf', '.zip', '.gz', '.tgz', '.woff', '.woff2', '.ttf', '.sqlite3'}
OFFICE = {'.docx', '.xlsx', '.pptx', '.odt', '.ods'}
# L'auteur est nommé volontairement (attribution, licence AGPL §7 b) dans ces fichiers seulement.
AUTHOR_FILES = {'nextcloud-app/axiorhub_pilote/appinfo/info.xml', 'NOTICE', 'AUTHORS.md', 'deploy/debian/copyright', 'scripts/build-deb.py', 'README.md', 'README.en.md', 'README.de.md', 'README.es.md', 'agent/locales/ecrans_en.json', 'agent/locales/ecrans_de.json', 'agent/locales/ecrans_es.json', 'agent/locales/ecrans_fi.json', 'CHANGELOG.md', 'LOGO-LICENSE.md', 'TRADEMARKS.md', 'SECURITY.md', 'CONTRIBUTING.md',
                'agent/about560.py', 'agent/standalone_auth.py', 'tests/test_v560.py', 'docker/Dockerfile'}
AUTHOR = re.compile(r'\b(?:' + '|'.join(['ti' + 'mo', 'rai' + 'nio']) + r')\b', re.I)
PRIVATE_NAMES = re.compile(r'\b(?:' + '|'.join(['lle' + 'velys', 'more' + 'stin', 'resto' + 'group', 'bodi' + 'kian', 'jul' + 'lien', 'bu' + 'vat']) + r')\b', re.I)
PRIVATE_DOMAIN = re.compile('avocats?' + '-' + 'rai' + 'nio', re.I)
EMAIL = re.compile(r'\b[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)\b')
ALLOWED_EMAIL_DOMAINS = re.compile(r'(?:^|\.)(?:example\.(?:test|org|com|fr|net)|example|exemple\.(?:fr|test)|test|invalid|localhost|local|'
                                   r'votre-cabinet\.fr|anthropic\.com|users\.noreply\.github\.com|axiorhub\.(?:test|local)|service|[a-z]\.fr|'
                                   r'justice\.fr|gouv\.fr|urssaf\.fr|ar24\.fr|googleapis\.com)$', re.I)  # exemples et adresses institutionnelles publiques
PHONE = re.compile(r'(?<![\d.])(?:\+33\s?[1-9]|0[1-9])(?:[\s.-]?\d{2}){4}(?!\d)')
ALLOWED_PHONE = re.compile(r'(?:\+33\s?|0)[1-9](?:[\s.-]?00){3}[\s.-]?\d{2}|0123456789|06[\s.]?12[\s.]?34[\s.]?56[\s.]?78')
SERVER_PATH = re.compile(r'/var/www/html/(?:nextcloud|roundcube)\d+|/data/[A-Z][a-z]+/files/|/home/[a-z]+/(?!\.)')
IP = re.compile(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])')
# Réseaux locaux et de documentation, résolveurs publics : sans rapport avec une personne.
ALLOWED_IP = re.compile(r'^(?:127\.|0\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.|255\.|169\.254\.|8\.8\.[48]\.[48]$|1\.1\.1\.1$)')
SECRETS = {
    'clé privée': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
    "clé d'API": re.compile(r'\b(?:sk-(?:ant-)?[A-Za-z0-9_-]{24,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,}|xox[bap]-[A-Za-z0-9-]{20,})\b'),
}


def office_text(path):
    """Texte et métadonnées (auteur, dernier modificateur…) d'un document bureautique."""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith('.xml') or name.endswith('.rels'):
                    out.append(re.sub(r'<[^>]+>', ' ', z.read(name).decode('utf-8', 'replace')))
    except (zipfile.BadZipFile, OSError):
        return ''
    return ' '.join(out)


def image_text(path):
    """5.6.36 : texte des métadonnées d'une image (PNG tEXt/iTXt/zTXt, JPEG COM et EXIF) ; le contenu des pixels n'est pas lu."""
    import struct
    import zlib
    try:
        data = path.read_bytes()
    except OSError:
        return ''
    out = []
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        pos = 8
        while pos + 8 <= len(data):
            length, kind = struct.unpack('>I4s', data[pos:pos + 8])
            body = data[pos + 8:pos + 8 + length]
            if kind == b'tEXt':
                out.append(body.replace(b'\x00', b' ').decode('latin-1', 'replace'))
            elif kind == b'zTXt':
                key, _, rest = body.partition(b'\x00')
                try:
                    out.append(key.decode('latin-1') + ' ' + zlib.decompress(rest[1:]).decode('latin-1', 'replace'))
                except zlib.error:
                    pass
            elif kind == b'iTXt':
                parts = body.split(b'\x00', 5)
                text = parts[-1]
                if len(parts) > 2 and parts[1][:1] == b'\x01':
                    try:
                        text = zlib.decompress(text)
                    except zlib.error:
                        pass
                out.append(parts[0].decode('latin-1') + ' ' + text.decode('utf-8', 'replace'))
            pos += 12 + length
            if kind == b'IEND':
                break
    elif data[:2] == b'\xff\xd8':
        for m in __import__('re').finditer(rb'\xff\xfe(..)', data[:200000]):
            n = int.from_bytes(m.group(1), 'big')
            out.append(data[m.end():m.end() + max(0, n - 2)].decode('latin-1', 'replace'))
        exif = data.find(b'Exif\x00\x00')
        if exif >= 0:
            out.append(' '.join(x.decode('latin-1') for x in __import__('re').findall(rb'[ -~]{6,}', data[exif:exif + 65536])))
    return ' '.join(out)


def denylist(root=ROOT):
    path = root / '.privacy-denylist'
    if not path.exists():
        return None
    terms = [t.strip() for t in path.read_text(encoding='utf-8').splitlines() if t.strip() and not t.startswith('#')]
    return re.compile('|'.join(re.escape(t) for t in terms), re.I) if terms else None


# Adresse publique du dépôt de référence (nom du compte GitHub choisi par l'auteur) : seule exception au contrôle des noms.
PUBLIC_URLS = ('github.com/' + 'Arthur-Lle' + 'velys/AxiorHub-Pilote',
               '101706410+Arthur-Lle' + 'velys@users.noreply.github.com')   # 5.6.18 : adresse d'attribution publique (commits, paquet Debian)


# 5.6.132 : empreinte SHA-256 d'une pièce de pack (64 chiffres hexadécimaux exactement) : une suite de dix chiffres y est un hasard, pas un numéro.
EMPREINTE = re.compile(r'"sha256:[0-9a-f]{64}"')
# 5.6.132 : page officielle suisse (registre IDE) dont l'adresse contient « /home/ » : une adresse web publique, pas un chemin de serveur.
PAGES_PUBLIQUES = ('https://www.bfs.admin.ch/bfs/fr/home/registres/',)


def scan_text(rel, text, deny=None):
    for url in PUBLIC_URLS + PAGES_PUBLIQUES:
        text = text.replace(url, '')
    text = EMPREINTE.sub('""', text)
    found = []
    if AUTHOR.search(text) and rel not in AUTHOR_FILES:
        found.append("nom de l'auteur hors des fichiers d'attribution")
    if PRIVATE_NAMES.search(text):
        found.append('nom de personne ou de client réel')
    if PRIVATE_DOMAIN.search(text):
        found.append('domaine privé')
    for m in EMAIL.finditer(text):
        domain = m.group(1)
        if not ALLOWED_EMAIL_DOMAINS.search(domain) and not re.search(r'\.(?:py|js|css|png|svg|md|json|git)$', domain):
            found.append('adresse électronique ' + m.group(0))
    for m in PHONE.finditer(text):
        if not ALLOWED_PHONE.fullmatch(m.group(0)):
            found.append('numéro de téléphone ' + m.group(0))
    m = SERVER_PATH.search(text)
    if m:
        found.append('chemin de serveur ' + m.group(0))
    for m in IP.finditer(text):
        if max(int(p) for p in m.group(0).split('.')) > 255 or ALLOWED_IP.match(m.group(0)):
            continue
        if re.search(r'(?:version|==|>=|<=|~=|:)\s*v?$', text[max(0, m.start() - 12):m.start()], re.I):
            continue
        # 5.6.122 (lot MT7) : dans les modèles d'actes fournis, « 25.2.7.2 » est un numéro de clause (chaque niveau < 100), pas une adresse
        if rel.startswith('agent/data/modeles_fournis56122/') and all(int(p) < 100 for p in m.group(0).split('.')):
            continue
        found.append('adresse IP ' + m.group(0))
    for label, pattern in SECRETS.items():
        if pattern.search(text):
            found.append(label)
    if deny is not None:
        m = deny.search(text)
        if m:
            found.append('terme de la liste personnelle : ' + m.group(0))
    return found


def scan(root=ROOT):
    deny = denylist(root)
    findings = []
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root).as_posix()
        if not path.is_file() or set(path.relative_to(root).parts) & EXCLUDED_DIRS or rel in EXCLUDED_FILES or rel.startswith(EXCLUDED_ROOTS):
            continue
        if path.name == '.env':
            findings.append(rel + ' : fichier .env (secrets) — ne doit pas être publié')
            continue
        suffix = path.suffix.lower()
        if suffix in ('.log', '.sqlite3', '.db', '.eml') and not rel.startswith(('examples/', 'tests/')):
            findings.append(rel + ' : journal, base de données ou courriel — ne doit pas être publié')
            continue
        if suffix in ('.png', '.jpg', '.jpeg'):
            for problem in sorted(set(scan_text(rel, image_text(path), deny))):
                findings.append(rel + ' (métadonnées de l’image) : ' + problem)
            continue
        if suffix in BINARY:
            continue
        if suffix in OFFICE:
            text = office_text(path)
        else:
            try:
                text = path.read_text(encoding='utf-8')
            except (UnicodeError, OSError):
                continue
        for problem in sorted(set(scan_text(rel, text, deny))):
            findings.append(rel + ' : ' + problem)
    return findings


def main():
    findings = scan()
    if findings:
        print('\n'.join(findings))
        print('\nprivacy scan : %d problème(s) — publication bloquée.' % len(findings))
        return 1
    print('privacy scan: OK' + (' (liste personnelle appliquée)' if denylist() is not None else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())

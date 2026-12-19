"""5.6.126 : importe les compétences de MikeOSS (dépôt public ``open-legal-products/mike-skills``, licence MIT) en paquets fournis.

Usage (poste de construction ; rien n'est exécuté depuis le dépôt source, qui n'est lu que comme données) :

    python scripts/importer-competences-mike.py SOURCE REVISION TRADUCTIONS.json

- SOURCE : copie locale du dépôt mike-skills (archive de la révision REVISION, extraite) ;
- TRADUCTIONS.json : titres et descriptions en français (``{"packs": {clé: {titre, description}}, "skills": {chemin: {titre, description}}}``) ;
  5.6.126 (lot AS) : pour chaque compétence, ``action`` (revue, redaction, autre), ``situations`` (phrases d'emploi en français) et
  ``mots_cles`` (expressions en français et dans la langue d'origine) servent au choix automatique (``packs_competences56126.choisir``).

Écrit ``resources/skills/mike/`` : un dossier par pack (les 10 packs de MikeOSS et un pack « général » pour les compétences hors pack), un
dossier par compétence (``manifest.json`` au format des compétences fournies, ``SKILL.md`` recopié sans modification, ``colonnes.json`` pour
les revues tabulaires, ``assets/`` pour les modèles Word joints), ``INDEX.json`` (packs, titres, droits, dossiers), ``LICENSE-MIT.txt`` et
``PROVENANCE.md``. Les compétences sont installées DÉSACTIVÉES : l'avocat active un pack (page Compétences), chaque compétence passe alors
par l'approbation habituelle (version épinglée). Le script refuse toute entrée qui ne passe pas le lecteur YAML strict d'AxiorHub.
"""
import json
from pathlib import Path
import re
import shutil
import sys

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from agent import yaml5683 as Y   # noqa: E402

DEPOT = 'https://github.com/open-legal-products/mike-skills'
CIBLE = RACINE / 'resources' / 'skills' / 'mike'
# droit déclaré par MikeOSS → codes AxiorHub (packs56121.CODE_RX) ; Union européenne et « General » : compétence générique (aucune exclusion)
DROITS = {'Finland': ['FI'], 'Germany': ['DE'], 'United States': ['US'], 'Australia': ['AU'], 'Singapore': ['SG'],
          "People's Republic of China": ['CN'], 'Poland': ['PL']}
# packs proposés à l'activation (droit de l'Union, méthode générale) ; les droits étrangers s'activent à la demande
SUGGERES = ('general', 'eu-gdpr', 'eu-ai-governance', 'legal-verification')
TYPES_JOINTS = ('.docx',)
ACTIONS = ('revue', 'redaction', 'autre')   # 5.6.126 (lot AS) : ce que fait la compétence ; départage une demande de revue d'une rédaction
MAX_JOINT = 2_000_000


def _slug(texte):
    return re.sub(r'[^a-z0-9]+', '_', texte.lower()).strip('_')


def _cle_pack(src, sk):
    for parent in sk.parents:
        if parent == src:
            return '', None
        if (parent / 'pack.yaml').is_file():
            meta = Y.parse((parent / 'pack.yaml').read_text(encoding='utf-8'))
            cle = str(meta['id'])
            if parent.parent.name == 'tabular-review-workflows' and cle == 'finnish-law':
                cle = 'finnish-law-tabular'          # même identifiant pour deux packs MikeOSS : on les distingue
            return cle, parent
    return '', None


def _codes(juridictions):
    codes = []
    for zone in [z.strip() for z in str(juridictions or '').split(',') if z.strip()]:
        for code in DROITS.get(zone, []):
            if code not in codes:
                codes.append(code)
    return codes


def _action(valeur):
    valeur = str(valeur or 'autre')
    if valeur not in ACTIONS:
        raise ValueError('action inconnue : %s' % valeur)
    return valeur


def _colonnes(fichier):
    data = Y.parse(fichier.read_text(encoding='utf-8'))
    out = []
    for col in sorted(data.get('columns') or [], key=lambda c: int(c.get('index', 0))):
        nom, consigne = str(col.get('name') or '').strip(), ' '.join(str(col.get('prompt') or '').split())
        if not nom or not consigne:
            raise ValueError('colonne incomplète dans %s' % fichier)
        out.append({'libelle': nom[:120], 'consigne': consigne[:1200], 'format': str(col.get('format') or 'text')})
    if not out:
        raise ValueError('aucune colonne dans %s' % fichier)
    return out


def importer(src, revision, traductions):
    src = Path(src)
    fr = json.loads(Path(traductions).read_text(encoding='utf-8'))
    if CIBLE.exists():
        shutil.rmtree(CIBLE)
    CIBLE.mkdir(parents=True)
    packs = {}
    for sk in sorted(src.rglob('SKILL.md')):
        rel = sk.relative_to(src).as_posix()
        if not rel.startswith(('assistant-workflows/', 'tabular-review-workflows/')):
            continue
        texte = sk.read_text(encoding='utf-8')
        meta, _ = Y.frontmatter(texte)
        md = meta.get('metadata') or {}
        cle, dossier_pack = _cle_pack(src, sk)
        cle = cle or 'general'
        nom = str(meta['name'])
        t = fr['skills'][rel]
        dossier = CIBLE / cle / nom
        dossier.mkdir(parents=True)
        (dossier / 'SKILL.md').write_text(texte, encoding='utf-8', newline='\n')
        type_mike = str(md.get('mike-type') or 'assistant')
        manifest = {
            'id': 'builtin.mike.%s.%s' % (_slug(cle), _slug(nom)),
            'name': t['titre'], 'version': '%s+mike.%s' % (md.get('version') or '1.0.0', revision[:12]),
            'origin': 'builtin', 'scope': 'cabinet',
            'author': str(md.get('author') or 'Open Legal Products'), 'license': str(meta.get('license') or 'MIT'),
            'description': t['description'], 'instructions': ['SKILL.md'],
            'jurisdictions': _codes(md.get('jurisdictions')),
            'situations': [str(x) for x in t.get('situations') or []], 'auto_select_tags': [str(x) for x in t.get('mots_cles') or []],
            'enabled_default': False, 'activation_suggeree': cle in SUGGERES,
            'source': '%s/tree/%s/%s' % (DEPOT, revision, Path(rel).parent.as_posix()),
            'source_note': 'MikeOSS (mike-skills, licence MIT), révision %s ; texte d’origine recopié sans modification, titre et description '
                           'traduits en français ; aucun script exécuté.' % revision[:12],
            'pack': {'cle': cle, 'editeur': 'MikeOSS'},
            'mike': {'nom': nom, 'titre_origine': str(md.get('mike-display-name') or nom), 'type': type_mike,
                     'disponibilite': str(md.get('mike-availability') or ''), 'pratique': str(md.get('practice') or ''),
                     'juridictions': str(md.get('jurisdictions') or ''), 'langue': str(md.get('language') or ''),
                     'action': _action(t.get('action'))},
        }
        colonnes = sk.parent / 'table-columns.yaml'
        if type_mike == 'tabular':
            if not colonnes.is_file():
                raise ValueError('revue tabulaire sans colonnes : %s' % rel)
            (dossier / 'colonnes.json').write_text(json.dumps(_colonnes(colonnes), ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
            manifest['revue'] = 'colonnes.json'
        joints = []
        for f in sorted(sk.parent.rglob('*')):
            if f.is_file() and f.suffix.lower() in TYPES_JOINTS:
                if f.stat().st_size > MAX_JOINT:
                    raise ValueError('pièce jointe trop lourde : %s' % f)
                cible = dossier / f.relative_to(sk.parent)
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, cible)
                joints.append(f.relative_to(sk.parent).as_posix())
        if joints:
            manifest['fichiers_joints'] = joints
        (dossier / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        p = packs.setdefault(cle, {'cle': cle, 'dossiers': [], 'codes': [], 'origine': dossier_pack})
        p['dossiers'].append('mike/%s/%s' % (cle, nom))
        for code in manifest['jurisdictions']:
            if code not in p['codes']:
                p['codes'].append(code)
    index = {'format': 'axiorhub-packs-competences/1', 'source': {'depot': DEPOT, 'revision': revision, 'licence': 'MIT'}, 'packs': []}
    for cle in sorted(packs, key=lambda c: (c != 'general', c)):
        p = packs[cle]
        origine = {}
        if p['origine'] is not None:
            origine = Y.parse((p['origine'] / 'pack.yaml').read_text(encoding='utf-8'))
            shutil.copyfile(p['origine'] / 'pack.yaml', CIBLE / cle / 'pack-origine.yaml')
        editeur = (origine.get('publisher') or {}).get('name') if isinstance(origine.get('publisher'), dict) else ''
        index['packs'].append({
            'cle': cle, 'titre': fr['packs'][cle]['titre'], 'description': fr['packs'][cle]['description'],
            'titre_origine': str(origine.get('title') or 'MikeOSS — compétences générales'), 'editeur': str(editeur or 'Open Legal Products'),
            'licence': str(origine.get('license') or 'MIT'), 'juridiction': str(origine.get('jurisdiction') or ''),
            'source_amont': str((origine.get('source') or {}).get('repo') or '') if isinstance(origine.get('source'), dict) else '',
            'codes': p['codes'], 'suggere': cle in SUGGERES, 'dossiers': p['dossiers']})
    (CIBLE / 'INDEX.json').write_text(json.dumps(index, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    shutil.copyfile(src / 'LICENSE', CIBLE / 'LICENSE-MIT.txt')
    lignes = ['# Provenance des compétences MikeOSS', '',
              'Source : %s, révision `%s`, licence MIT (texte complet : `LICENSE-MIT.txt`).' % (DEPOT, revision), '',
              'Chaque `SKILL.md` est recopié sans modification ; `manifest.json` (titre et description en français, droit applicable, état '
              'désactivé à l’installation) et `colonnes.json` (colonnes des revues tabulaires, converties depuis `table-columns.yaml`) sont '
              'produits par `scripts/importer-competences-mike.py`. Les scripts de validation du dépôt (`workflow-schema/`) ne sont pas repris.',
              '', '| Pack | Titre d’origine | Éditeur | Licence | Compétences |', '|---|---|---|---|---|']
    for p in index['packs']:
        lignes.append('| %s | %s | %s | %s | %d |' % (p['titre'], p['titre_origine'], p['editeur'], p['licence'], len(p['dossiers'])))
    lignes += ['', 'Auteurs déclarés par compétence : champ `author` de chaque `manifest.json` (repris du `SKILL.md`).', '']
    (CIBLE / 'PROVENANCE.md').write_text('\n'.join(lignes), encoding='utf-8', newline='\n')
    return index


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    resultat = importer(sys.argv[1], sys.argv[2], sys.argv[3])
    print('%d packs, %d compétences' % (len(resultat['packs']), sum(len(p['dossiers']) for p in resultat['packs'])))

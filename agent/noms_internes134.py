"""5.6.134 : une réponse ne montre jamais le nom d'un champ transmis au modèle (« recent_results »…) : il est remplacé par des mots de l'avocat."""
import re

NOMS = {
    'recent_results': 'l’historique récent', 'historique_non_probant': 'l’historique de la discussion', 'acces_cabinet': 'la consultation du cabinet',
    'contexte_interface': 'la page ouverte', 'page_context': 'la page ouverte', 'question_avocat': 'votre question', 'couverture_documentaire': 'la liste des documents lus',
    'dossier_structure': 'la fiche du dossier', 'preferences_cabinet': 'le réglage du cabinet', 'preferences_assistant': 'votre réglage',
    'corrections_approuvees': 'la liste des corrections approuvées', 'apprentissage_metier': 'l’usage du cabinet', 'liste_courriels': 'la liste des courriels',
    'structured_memory': 'la mémoire du dossier', 'consigne_tri': 'la méthode de tri', 'selected_documents': 'la liste des documents choisis', 'images_jointes': 'la liste des images jointes',
    'courriel_ouvert': 'le courriel ouvert', 'active_mission': 'la mission en cours', 'parent_mission': 'la mission précédente', 'source_ids': 'la liste des sources',
}
_AVANT, _APRES = r'(?:«\s?|["“`*\']{1,3})?', r'(?:\s*[=:]\s*\[\])?(?:\s?»|["”`*\']{1,3})?'
_NOM = re.compile(r'(?:(?:le|la|les|du|des|de|dans|le champ|la variable|la clé|la section|la source)\s+)?' + _AVANT + r'\b(' + '|'.join(NOMS) + r')\b' + _APRES, re.I)
_ENTRE = re.compile(r'\s*\((?:[^()\n]{0,20}\s)?[`"«\s]*(?:' + '|'.join(NOMS) + r')[`"»\s]*\)', re.I)


def nettoyer(texte):
    texte = str(texte or '')
    if '_' not in texte:
        return texte
    texte = _ENTRE.sub('', texte)       # simple précision entre parenthèses : elle disparaît

    def mots(m):
        debut = m.group(0).split(m.group(1))[0].strip(' «"“`*\'').lower()
        article, sens = debut.split(' ')[0] if debut else '', NOMS[m.group(1).lower()]
        if article in ('dans', 'de'):
            return article + ' ' + sens
        if article in ('du', 'des'):
            return 'de ' + sens
        return sens[0].upper() + sens[1:] if m.group(0)[:1].isupper() else sens
    return _NOM.sub(mots, texte)


# ------------------------------------------------------------------------------------------------ 5.6.135 : repères des sources
_NUM = r'(?:[LRDA]\.?\s?\*?)?\d+(?:-\d+)*'


def _article(reference):
    """« Article L221-18, Code de la consommation » → (« L221-18 », « du Code de la consommation ») ; ('', '') si la source n'est pas un article nommé ainsi."""
    m = re.fullmatch(r'article\s+(%s)\s*,\s*(.+)' % _NUM, str(reference or '').strip(), re.I)
    if not m:
        return '', ''
    feminin = re.match(r'(?:loi|constitution|convention|directive|d[ée]claration)\b', m[2], re.I)
    return m[1], ('de la ' if feminin else 'du ') + (m[2] if m[2][:4].lower() == 'code' else m[2][:1].lower() + m[2][1:])


def nommer_sources(texte, sources):
    """L'IA désigne ses sources par nos repères : « (L1) », « [L2, L3] », « source L5 », « (doc-…) ». L'avocat lit l'article, ou le titre de la pièce.

    Un repère n'est repris qu'entre parenthèses ou crochets, ou après « source » : « le lot L1 » d'une pièce n'est pas touché."""
    texte, noms = str(texte or ''), {}
    for s in sources or ():
        ident = str(s.get('id') or '')
        if ident and ident in texte:
            num, code = _article(s.get('reference')) if s.get('kind') == 'droit' else ('', '')
            titre = re.sub(r'\.(?:pdf|docx?|odt|txt|eml|msg|md|xlsx?)$', '', re.split(r'[\\/]', str(s.get('title') or s.get('path') or s.get('subject') or ''))[-1], flags=re.I).strip()
            if re.fullmatch(r'L\d{1,3}', ident) or len(ident) >= 8:
                noms[ident] = (num, code, str(s.get('reference') or '').strip() if s.get('kind') == 'droit' else ('« %s »' % titre if titre else ''))
    if not noms:
        return texte
    un = r'(?:source\s+)?(?:%s)' % '|'.join(re.escape(x) for x in sorted(noms, key=len, reverse=True))
    liste = r'%s(?:\s*(?:,|;|et)\s*%s)*' % (un, un)

    def dire(ident, ligne):
        num, code, autre = noms[ident]
        if not num:
            return autre
        nu = re.escape(re.sub(r'[\s.]', '', num)).replace('L', r'L\.?\s?').replace('R', r'R\.?\s?').replace('D', r'D\.?\s?')
        return '' if re.search(r'\b%s(?![\d-])' % nu, ligne) else 'article %s %s' % (num, code)

    def ligne(x):
        def nomme(m):      # « l'article L221-20 (L2) » : le code manquait, il est dit
            num, code, _ = noms.get(m[3], ('', '', ''))
            return '%s %s' % (m[1], code) if num and re.sub(r'[\s.]', '', num).upper() == re.sub(r'[\s.]', '', m[2]).upper() else m[0]
        x = re.sub(r'(\b(?:articles?|art\.)\s+(%s))\s*[(\[](L\d{1,3})[)\]]' % _NUM, nomme, x, flags=re.I)

        def groupe(m):
            dits = list(dict.fromkeys(d for i in re.findall('|'.join(re.escape(k) for k in sorted(noms, key=len, reverse=True)), m[2]) for d in [dire(i, x)] if d))
            return '%s(%s)' % (m[1], ' ; '.join(dits)) if dits else ''
        x = re.sub(r'(\s*)[(\[]\s*(%s)\s*[)\]]' % liste, groupe, x)
        return re.sub(r',?\s*\bsources?\s+(%s)(?![\w-])' % '|'.join(re.escape(k) for k in noms), lambda m: (', ' + dire(m[1], x)) if dire(m[1], x) else '', x)
    return '\n'.join(ligne(x) for x in texte.split('\n'))

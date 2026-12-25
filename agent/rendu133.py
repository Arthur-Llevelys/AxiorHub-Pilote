"""5.6.133 (lot ACC) : réponse de l'IA mise en forme à l'écran (titres, listes, tableaux, gras) et document rangé ouvert d'un clic.

Tout le texte est échappé ; les seules balises sont écrites ici. Aucun mot n'est perdu : si la mise en forme en oubliait un, le texte simple est
rendu tel quel. Seuls les messages de l'assistant sont mis en forme ; ceux de l'avocat restent comme il les a tapés."""
import re
from html import escape, unescape
from urllib.parse import urlencode

_FICHIER = re.compile(r'(?m)^(.{0,200}?:\s+)(/[^<>|"\n]{3,900}\.(?:docx|pdf|xlsx|odt|txt))\s*$')
MAX_TEXTE = 120_000


def _mots(texte):
    return [x for x in re.findall(r'\w+', texte) if x.strip('_') and not x.isdigit()]


def _runs(runs, matter, prefix):
    texte = ''.join(r[0] for r in runs)
    m = _FICHIER.match(texte) if matter else None
    if m:      # la route contrôle les droits : le lien n'en donne aucun
        lien = prefix + '/dossier/fichier?' + urlencode({'matter': matter, 'path': m[2], 'dl': '1'})
        return '%s<a href="%s">%s</a>' % (escape(m[1]), escape(lien, quote=True), escape(m[2].rsplit('/', 1)[-1]))
    return ''.join(('<strong>%s</strong>' if gras else '%s') % escape(x) for x, gras, _ in runs)


def _gras(cellule):
    return ''.join(('<strong>%s</strong>' if i % 2 else '%s') % escape(x) for i, x in enumerate(re.split(r'\*\*(.+?)\*\*', cellule)))


def html(texte, matter='', prefix=''):
    """HTML sûr, ou '' quand le texte simple convient mieux (pas de mise en forme, texte trop long, mot perdu)."""
    from .navigation133 import blocs_de_texte
    texte = str(texte or '')
    if len(texte) > MAX_TEXTE or not re.search(r'(?m)^\s*(?:#{1,6}\s|[-•*]\s|\d{1,3}[.)]\s|\|.*\|)|\*\*|: /\S.*\.(?:docx|pdf|xlsx|odt|txt)\s*$', texte):
        return ''
    out, listes = [], []

    def fermer(jusqu=0):
        while len(listes) > jusqu:
            out.append('</li></%s>' % listes.pop())
    for b in blocs_de_texte(texte):
        if b['t'] in ('puce', 'num'):
            genre, niveau = ('ul' if b['t'] == 'puce' else 'ol'), min(b['n'], len(listes)) + 1
            if len(listes) >= niveau and listes[niveau - 1] == genre:
                fermer(niveau)
                out.append('</li><li>')
            else:
                fermer(niveau - 1)
                listes.append(genre)
                out.append(('<ol start="%d"><li>' % b['k'] if genre == 'ol' and b.get('k', 1) != 1 else '<%s><li>' % genre))
            out.append(_runs(b['r'], matter, prefix))
            continue
        fermer()
        if b['t'] == 'table':
            tete, corps = b['l'][0], b['l'][1:]
            out.append('<div class="h109-tableau" tabindex="0"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
                ''.join('<th scope="col">%s</th>' % _gras(c) for c in tete), ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % _gras(c) for c in x) for x in corps)))
        elif b['t'] == 'h':
            n = min(6, b['n'] + 3)
            out.append('<h%d>%s</h%d>' % (n, _runs(b['r'], '', ''), n))
        else:
            out.append('<p>%s</p>' % _runs(b['r'], matter, prefix))
    fermer()
    rendu = ''.join(out)
    source = _FICHIER.sub(lambda m: m[1] + m[2].rsplit('/', 1)[-1], texte) if matter else texte
    return rendu if ''.join(_mots(unescape(re.sub(r'<[^>]*>', ' ', rendu)))) == ''.join(_mots(source)) else ''

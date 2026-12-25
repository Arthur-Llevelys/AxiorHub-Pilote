"""5.6.133 (lot COR-02) : deux consignes contraires ; AxiorHub demande laquelle suivre, il n'en choisit aucune.

Repérage par le programme, sans modèle ni réseau, parmi les consignes actives que voit la personne (``preferences56121.retenu``) :
- l'une demande ce que l'autre interdit (« ne pas », « jamais », « sans ») sur le même sujet ;
- deux mots opposés (tutoyer et vouvoyer, court et détaillé…) dans deux consignes de même portée ;
- même demande, avec deux formules ou deux nombres différents entre guillemets.
Une consigne d'un dossier précise celle du cabinet : ce n'est pas une contradiction (la plus précise l'emporte, règle affichée ailleurs)."""
import re
import unicodedata
from html import escape as e

_NON = re.compile(r"\b(?:ne|n|jamais|sans|eviter|evite|evitez|interdit|interdire|exclure|supprimer|pas)\b")
_VIDES = set('toujours jamais avec pour dans cette cet les des une aux par sur que qui est sont doit doivent faire mettre utiliser employer ecrire pas sans'
             ' eviter evite evitez interdit interdire exclure supprimer vous nous leur son ses mes tes notre votre tout tous toute toutes'.split())
OPPOSES = (('tutoyer', 'vouvoyer'), ('tutoiement', 'vouvoiement'), ('court', 'long'), ('bref', 'detaille'), ('concis', 'detaille'), ('succinct', 'detaille'),
           ('formel', 'familier'), ('avant', 'apres'), ('debut', 'fin'), ('numeroter', 'puce'), ('chiffre', 'lettre'))
MAX = 6
CONTRAIRE = 'Enregistré. Cette consigne en contredit une autre : choisissez laquelle suivre, en haut de cette page.'


def _plat(texte):
    texte = unicodedata.normalize('NFKD', str(texte or '').casefold().replace('’', "'"))
    return re.sub(r"[^a-z0-9«»\"%€]+", ' ', ''.join(c for c in texte if not unicodedata.combining(c))).strip()


def _racine(mot):
    return re.sub(r'(?:es|s|e)$', '', mot) if len(mot) > 4 else mot


def _mots(plat):
    return {_racine(m) for m in re.findall(r'[a-z]{3,}', plat) if m not in _VIDES}


def _valeurs(plat):
    cites = {' '.join(x.split()) for x in re.findall(r'[«"]([^«»"]+)[»"]', plat)}
    return cites or set(re.findall(r'\d+', plat))


def contraires(a, b):
    """Motif de la contradiction entre deux textes, ou ''."""
    pa, pb = _plat(a), _plat(b)
    ma, mb = _mots(pa), _mots(pb)
    if not ma or not mb or pa == pb:
        return ''
    commun = len(ma & mb) / min(len(ma), len(mb))
    if bool(_NON.search(pa)) != bool(_NON.search(pb)) and commun >= .6 and len(ma & mb) >= min(2, len(ma), len(mb)):
        return 'L’une demande ce que l’autre interdit.'
    if bool(_NON.search(pa)) == bool(_NON.search(pb)):
        for x, y in OPPOSES:
            x, y = _racine(x), _racine(y)
            for da, db in ((ma, mb), (mb, ma)):
                if x in da and y in db and x not in db and y not in da and ((da - {x}) & (db - {y}) or not (da - {x}) or not (db - {y})):
                    return 'Les deux consignes demandent des choses opposées.'
        va, vb = _valeurs(pa), _valeurs(pb)
        if va and vb and not va & vb:
            hors = lambda p: _mots(re.sub(r'[«"][^«»"]+[»"]', ' ', p))
            ha, hb = hors(pa), hors(pb)
            if ha and hb and len(ha & hb) / max(len(ha), len(hb)) >= .6:
                return 'Même demande, avec deux valeurs différentes.'
    return ''


def _ensemble(a, b):
    """Les deux consignes s'appliquent-elles ensemble sans que l'une précise l'autre ?"""
    if a['portee'] == 'dossier' or b['portee'] == 'dossier':
        return a['portee'] == b['portee'] and a['dossier'] == b['dossier']
    return True                       # cabinet et personne : les deux sont données à l'IA


def conflits(actives):
    out = []
    for i, a in enumerate(actives):
        for b in actives[i + 1:]:
            motif = contraires(a['texte'], b['texte']) if _ensemble(a, b) else ''
            if motif:
                out.append((a, b, motif))
                if len(out) >= MAX:
                    return out
    return out


def avis(desk, owner, role, ident, hidden=frozenset()):
    """Après une consigne ajoutée ou corrigée : phrase à montrer si elle en contredit une autre, sinon ''. Jamais bloquant."""
    try:
        from .preferences56121 import retenu
        for a, b, _ in conflits(retenu(desk, owner, role, hidden)['actives']):
            if ident in (a['id'], b['id']):
                return CONTRAIRE
    except Exception:   # noqa: BLE001 — la consigne est déjà enregistrée
        pass
    return ''


def html(actives, prefix):
    paires = conflits(actives)
    if not paires:
        return ''
    api = e(prefix + '/api440/m5689/preferences/retenu', quote=True)

    def cote(x, autre):
        geste = ''
        if autre['modifiable'] and not autre['id'].startswith('c:'):
            geste = ('<form class="pm121-form" data-pm121-api="%s" data-pm121-recharger><input type="hidden" name="id" value="%s"><input type="hidden" name="action" value="retirer">'
                     '<input type="hidden" name="version" value="%s"><button class="ax-btn ghost" type="submit">Suivre celle-ci</button><p class="pm121-message" role="status"></p></form>') % (
                api, e(autre['id'], quote=True), autre['version'])
        elif autre['modifiable']:     # consignes permanentes d'un dossier : un seul texte, à corriger et non à retirer en entier
            geste = '<p class="ax-muted">Pour suivre celle-ci, corrigez l’autre dans la liste ci-dessous.</p>'
        return '<li><p class="pm121-texte">%s</p><p class="pm121-meta"><span>%s</span></p>%s</li>' % (e(x['texte']), e(x['portee_libelle']), geste)
    blocs = ''.join('<div data-c133-paire><p>%s</p><ul class="pm121-liste">%s%s</ul></div>' % (e(m), cote(a, b), cote(b, a)) for a, b, m in paires)
    return ('<section class="ax-card pm121-carte" id="c133-contraires" aria-labelledby="c133-titre"><h2 id="c133-titre">Laquelle suivre ?</h2>'
            '<p class="ax-muted">Ces consignes se contredisent. L’autre sera retirée ; vous pourrez la rétablir.</p>%s</section>') % blocs

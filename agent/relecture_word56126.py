"""5.6.126 (lot WR, priorité 1) : « Relire ce contrat » rend le fichier Word du client RÉVISÉ et COMMENTÉ, en un geste.

Décision de l'avocat du 18 décembre 2026 (D1) : le fichier révisé, qui s'ouvre dans Word, LibreOffice, OnlyOffice et Collabora sans rien
installer (et, à part, un complément Word installable par un bouton).

Chaque proposition de la revue (proposition du modèle contrôlée par ``playbook5689``) devient, dans une COPIE du contrat (l'original n'est
jamais écrasé) :
- une **révision suivie** quand le paragraphe visé se réécrit proprement : seule la portion qui change est barrée ou insérée, chaque passage
  touché garde sa mise en forme (``docx_suivi56122.revise_paragraph``) ; le motif destiné à l'autre partie l'accompagne en commentaire
  (auteur « AxiorHub (IA) ») ;
- un **commentaire** quand l'écriture ne serait pas propre (paragraphe avec champ, lien, tabulation, image, révision déjà présente, ou
  deuxième proposition sur le même paragraphe) : le texte proposé y est cité, jamais écrit de façon approximative ;
- AUCUNE donnée interne du cabinet : la position du client tirée du playbook, ses replis et ses points de contrôle restent au tableau
  interne des points à négocier (règle du playbook : « aucune note interne n'entre dans le fichier ») ; la position du client n'apparaît
  dans le fichier que sous la forme du motif rédigé pour l'autre partie. « Vérifier avant remise » (``controle_envoi56122``) signale les
  révisions et commentaires restants avant tout envoi.
Un point dont le paragraphe n'est pas retrouvé sans ambiguïté reste au tableau des points à négocier et au récapitulatif.

Le récapitulatif (``recapitulatif``) dit ce qui a été modifié et ce qui reste à décider. Aucun modèle, aucun réseau ici.
"""
import re

from . import docx_suivi56122 as D
from .common import Stop

AUTEUR_MOTIF = 'AxiorHub (IA)'
MAX_COMMENTAIRE = 1500
RAISONS = {'paragraphe': 'mise en forme du paragraphe trop complexe pour une révision propre',
           'deja': 'une autre proposition modifie déjà ce paragraphe',
           'identique': 'texte proposé identique au texte actuel'}


def _norme(texte):
    return re.sub(r'\s+', ' ', str(texte or '')).strip()


def _court(texte, n=MAX_COMMENTAIRE):
    texte = str(texte or '').strip()
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + '…'


def trouver(paras, texte):
    """Paragraphe dont le texte est exactement ``texte`` (espaces normalisés), s'il est UNIQUE ; sinon ``None`` (jamais un autre paragraphe)."""
    cible = _norme(texte)
    if not cible:
        return None
    exacts = [p for p in paras if p['texte'] == texte]
    if len(exacts) == 1:
        return exacts[0]
    proches = [p for p in paras if _norme(p['texte']) == cible]
    return proches[0] if len(proches) == 1 else None


def bilan_vide():
    return {'revisions': [], 'commentaires': [], 'non_reportees': []}


def operations(raw, propositions):
    """(opérations ``docx_suivi56122.appliquer``, bilan). ``propositions`` : ``clause_titre``, ``ancre`` (texte du paragraphe visé),
    ``texte_propose`` (paragraphe complet proposé), ``motif_externe`` (destiné à l'autre partie) ; les autres champs (position du playbook,
    risque) ne sont jamais lus ici."""
    _z, xml = D.lire(raw)
    paras = [p for p in D.paragraphes(xml) if p['texte'].strip()]
    ops, revises = [], set()
    bilan = bilan_vide()

    def commentaire(p, texte, auteur):
        ops.append({'action': 'add_comment', 'block_id': 'b%d' % p['index'], 'expected': p['texte'], 'replacement': _court(texte), 'author': auteur})

    for prop in propositions:
        titre, nouveau, motif = prop.get('clause_titre') or '', str(prop.get('texte_propose') or '').strip(), str(prop.get('motif_externe') or '').strip()
        p = trouver(paras, prop.get('ancre'))
        if p is None or not nouveau:
            bilan['non_reportees'].append({'clause': titre, 'raison': 'passage introuvable ou ambigu dans le document'})
            continue
        raison = ''
        if p['index'] in revises:
            raison = 'deja'
        elif D.ecart(p['texte'], nouveau) is None:
            raison = 'identique'
        elif not D.revisable(p, nouveau):
            raison = 'paragraphe'
        if not raison:
            ops.append({'action': 'revise_paragraph', 'block_id': 'b%d' % p['index'], 'expected': p['texte'], 'replacement': nouveau})
            revises.add(p['index'])
            if motif:
                commentaire(p, 'Motif : %s' % motif, AUTEUR_MOTIF)
            bilan['revisions'].append({'clause': titre, 'paragraphe': p['index']})
        elif raison != 'identique':
            texte = 'Modification proposée, non écrite dans le texte (%s) :\n« %s »' % (RAISONS[raison], nouveau)
            if motif:
                texte += '\nMotif : %s' % motif
            commentaire(p, texte, AUTEUR_MOTIF)
            bilan['commentaires'].append({'clause': titre, 'raison': RAISONS[raison], 'paragraphe': p['index']})
    return ops, bilan


def reviser(raw, propositions):
    """(octets du contrat révisé et commenté, ou ``None`` s'il n'y a rien à écrire ; bilan). Le suivi des modifications est activé dans la
    copie, pour que la frappe suivante de l'avocat soit suivie elle aussi."""
    ops, bilan = operations(raw, propositions)
    if not ops:
        return None, bilan
    try:
        return D.appliquer(raw, ops, auteur=AUTEUR_MOTIF), bilan
    except Stop:
        # filet : une révision refusée à l'écriture (document inattendu) n'empêche pas le reste — tout passe en commentaires
        repli = []
        for op in ops:
            if op['action'] == 'revise_paragraph':
                repli.append(dict(op, action='add_comment', replacement=_court('Modification proposée, non écrite dans le texte :\n« %s »' % op['replacement']),
                                  author=AUTEUR_MOTIF))
            else:
                repli.append(op)
        bilan['commentaires'] += [dict(x, raison='écriture refusée par le document') for x in bilan['revisions']]
        bilan['revisions'] = []
        return D.appliquer(raw, repli, auteur=AUTEUR_MOTIF, suivi=False), bilan


def recapitulatif(bilan, questions=(), manquantes=()):
    """Ce qui a été modifié, ce qui reste à décider (listes de phrases courtes, pour l'écran et le tableau)."""
    modifie = ['%s : révision suivie dans le texte.' % (r['clause'] or 'Clause') for r in bilan['revisions']]
    a_decider = ['%s : proposition en commentaire (%s).' % (c['clause'] or 'Clause', c['raison']) for c in bilan['commentaires']]
    a_decider += ['%s : %s ; voir le tableau.' % (n['clause'] or 'Clause', n['raison']) for n in bilan['non_reportees']]
    a_decider += ['Clause absente : %s — à ajouter ou à demander.' % m for m in manquantes]
    a_decider += ['Question : %s' % q for q in questions]
    return {'modifie': modifie, 'a_decider': a_decider}

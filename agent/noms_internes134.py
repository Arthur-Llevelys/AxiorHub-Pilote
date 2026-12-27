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

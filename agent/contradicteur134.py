"""5.6.134 (J134-23) : le contradicteur. Une dernière lecture prend la place de l'autre partie et cherche ce qu'elle opposera à notre travail.

Elle ne change jamais le texte : une objection va à l'avocat, pas dans l'écrit qui part. Une objection sans passage exact d'une pièce ou d'un texte joint est écartée ; celles auxquelles
le travail répond déjà aussi. Pour un écrit destiné à un tiers, les phrases qui nous nuisent sans nécessité sont montrées. Fonctions pures."""
MAX_OBJECTIONS = 5
SCHEMA = {'type': 'object', 'required': ['objections', 'nuisibles'], 'properties': {
    'objections': {'type': 'array', 'maxItems': 8, 'items': {'type': 'object', 'required': ['objection', 'appui', 'deja_traitee', 'force', 'reponse'], 'properties': {
        'objection': {'type': 'string'}, 'appui': {'type': 'string'}, 'deja_traitee': {'type': 'boolean'}, 'force': {'type': 'string', 'enum': ['forte', 'moyenne', 'faible']}, 'reponse': {'type': 'string'}}}},
    'nuisibles': {'type': 'array', 'maxItems': 5, 'items': {'type': 'object', 'required': ['passage', 'raison'], 'properties': {'passage': {'type': 'string'}, 'raison': {'type': 'string'}}}}}}


def invite(cadre, texte):
    return cadre + (
        '\n\nTRAVAIL RENDU PAR LE CABINET :\n<<<\n%s\n>>>\n\nPrends maintenant la place de l’avocat de l’autre partie. Tu connais toutes les pièces. Cherche ce que tu opposerais de plus solide au client du cabinet :\n'
        '- une condition qu’il ne prouve pas, une pièce qui le dément, une date ou une somme qu’il ne peut pas justifier ;\n- un manquement du client lui-même : retard, défaut, silence, renonciation ;\n'
        '- une règle ou une clause qui joue contre lui : délai, exception, forme, compétence, plafond ;\n- une demande qu’il aurait dû faire et qu’il oublie.\n'
        'Au plus cinq objections, de la plus dangereuse à la moins dangereuse. Pour chacune : l’objection ; la phrase de la pièce ou du texte qui l’appuie, recopiée mot pour mot ; si le travail y répond déjà ; '
        'puis la meilleure réponse honnête du cabinet, ou ce qu’il lui faut pour répondre. S’il n’y a pas d’autre partie, dis-le et arrête-toi.\nEnsuite, relève dans le travail les phrases qui aident l’autre '
        'partie sans nécessité : un aveu, un doute, une faiblesse que rien n’oblige à écrire.' % texte)


def invite_releve(cadre, texte, lecture):
    return cadre + (
        '\n\nTRAVAIL RENDU PAR LE CABINET :\n<<<\n%s\n>>>\n\nLECTURE DE L’ADVERSAIRE :\n<<<\n%s\n>>>\n\nRelève cette lecture. « objection » : en une ou deux phrases ; « appui » : la phrase de la pièce ou du texte, '
        'recopiée mot pour mot ; « deja_traitee » : vrai seulement si le travail y répond déjà ; « force » : forte, moyenne ou faible ; « reponse » : ce que le cabinet peut répondre, en une ou deux phrases, sans '
        'rien inventer. « nuisibles » : « passage », la phrase du travail recopiée mot pour mot, et « raison ». Aucune : liste vide.' % (texte, lecture))


def lire(objet, texte, reference, fondee):
    """{'objections': [{'objection', 'appui', 'force', 'reponse'}], 'nuisibles': [{'passage', 'raison'}]}."""
    def mots(x, cle, n):
        return ' '.join(str(x.get(cle) or '').split())[:n]
    objections, nuisibles = [], []
    for x in objet.get('objections') or []:
        if isinstance(x, dict) and x.get('deja_traitee') is False and x.get('force') in ('forte', 'moyenne'):
            o = {'objection': mots(x, 'objection', 400), 'appui': mots(x, 'appui', 300), 'force': x['force'], 'reponse': mots(x, 'reponse', 400)}
            if len(o['objection']) >= 12 and fondee(o['appui'], reference) and all(o['appui'] != y['appui'] for y in objections):
                objections.append(o)
    for x in objet.get('nuisibles') or []:
        if isinstance(x, dict):
            n = {'passage': mots(x, 'passage', 300), 'raison': mots(x, 'raison', 240)}
            if len(n['passage']) >= 12 and n['raison'] and fondee(n['passage'], texte) and all(n['passage'] != y['passage'] for y in nuisibles):
                nuisibles.append(n)
    return {'objections': sorted(objections, key=lambda x: x['force'] != 'forte')[:MAX_OBJECTIONS], 'nuisibles': nuisibles[:3]}

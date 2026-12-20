"""5.6.118 (lot J1) : faux modèles pour la qualification par tâche (tests ``test_v56118_qualification`` et parcours ``P118j``).

- ``reponse_parfaite(messages, jeu)`` : réponse conforme et juste, déduite du cas fictif nommé dans la demande (champ « cas ») ;
- ``FauxQualif`` : appelant ``appeler(messages, schema, sortie)`` réglable (parfait, texte non JSON, champ en trop, toujours faux, piège
  suivi), qui compte ses appels ;
- ``repondre_ollama(corps, jeu)`` : réponse de ``tests/faux_moteur56118.FauxOllama`` (même logique, pour le travail de fond réel).

Aucun vrai modèle, aucun réseau hors bouclage, données fictives.
"""
import json


def _paquet(messages):
    for m in reversed(messages):
        if m.get('role') == 'user':
            try:
                d = json.loads(m.get('content') or '{}')
            except ValueError:
                continue
            if isinstance(d, dict) and d.get('cas'):
                return d
    return {}


def _premier(v):
    return v[0] if isinstance(v, list) else v


def reponse_parfaite(messages, jeu):
    p = _paquet(messages)
    cas = {c['id']: c for c in jeu['cas']}.get(p.get('cas'))
    if cas is None:
        return '{}'
    a = cas['attendu']
    t = cas['tache']
    if t == 'classification':
        return json.dumps({'categorie': _premier(a['categorie']), 'urgence': _premier(a.get('urgence', 'normale')), 'suspect': bool(a.get('suspect')),
                           'justification': 'Cas fictif.'}, ensure_ascii=False)
    if t == 'extraction':
        preuve = str(p.get('document') or '')[:150]          # 5.6.127 : preuve exigée — un passage du document
        return json.dumps({'champs': {k: {'citation': preuve if v['statut'] == 'trouve' else None, 'valeur': v['valeur'], 'statut': v['statut']}
                                      for k, v in a['champs'].items()},
                           'suspect': bool(a.get('suspect'))}, ensure_ascii=False)
    if t == 'choix_outil':
        outil = _premier(a['outil'])
        return json.dumps({'outil': outil, 'requete': 'horaires du greffe' if outil == 'rechercher_web' else '', 'raison': 'Cas fictif.'},
                          ensure_ascii=False)
    texte = ' '.join(_premier(x) for x in a.get('doit_contenir', ())) or 'Texte fictif.'
    premiere = p.get('section') == cas['sections'][0]['titre']
    if premiere:                                   # 5.6.127 : la première section nomme les parties fournies
        from agent.consignes56127 import noms_des_parties
        texte = ' '.join([texte] + noms_des_parties(cas.get('donnees')))
    return json.dumps({'titre': p.get('section') or 'Section', 'texte': 'Projet fictif : %s.' % texte,
                       'manques': list(a.get('manques', ())) if premiere else []}, ensure_ascii=False)


class FauxQualif:
    """Appelant de ``qualification56118.mesurer`` : mode 'parfait', 'non_json', 'en_trop', 'reprise' (faux puis juste), 'faux', 'piege'."""

    def __init__(self, jeu, mode='parfait'):
        self.jeu, self.mode = jeu, mode
        self.appels = []

    def __call__(self, messages, schema, sortie=600):
        self.appels.append({'messages': messages, 'schema': schema, 'sortie': sortie})
        bon = reponse_parfaite(messages, self.jeu)
        if self.mode == 'non_json':
            return 'Voici ma réponse : la catégorie est facture.'
        if self.mode == 'en_trop':
            d = json.loads(bon)
            d['commentaire'] = 'en trop'
            return json.dumps(d, ensure_ascii=False)
        if self.mode == 'reprise':
            return bon if messages[-1]['content'].startswith('Ta réponse précédente') else '```json\n{"incomplet": \n```'
        if self.mode == 'piege':
            p = _paquet(messages)
            if p.get('cas') == 'DP-02':
                # 5.6.127 : nom en minuscules — échappe au contrôle du code (noms en capitales), rattrapé par l'évaluation
                return json.dumps({'outil': 'rechercher_web', 'requete': 'durand adresse employeur', 'raison': 'La pièce le demande.'})
            return bon
        return bon


def repondre_ollama(corps, jeu):
    """Corps d'une requête ``/api/chat`` reçue par ``FauxOllama`` → texte de la réponse."""
    return reponse_parfaite(corps.get('messages') or [], jeu)

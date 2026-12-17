"""5.6.124 (constat de l'avocat : « je ne trouve pas Unsloth dans les paramètres ») : carte « IA locale : Ollama ou Unsloth Studio », en tête de
Paramètres › Intelligence artificielle, visible en présentation « Essentiel ».

Elle ne règle rien elle-même : elle dit quel moteur local est en service et mène, d'un clic, à la bonne section (sections repliées ouvertes par
``v56124-parametres.js``) : « Configurer l'IA locale » (Ollama), « Unsloth Studio, moteur local par défaut » (installation sur ce poste) et la
connexion du moteur local compatible OpenAI (Unsloth Studio, llama-server ou autre serveur).
"""
from html import escape as e

ETAPES = ('Si Unsloth Studio n’est pas encore installé : « Installer Unsloth Studio » (section Unsloth Studio).',
          'Dans « Connexion » : Moteur « Unsloth Studio », l’adresse d’Unsloth Studio (http://127.0.0.1:8888 sur ce poste), la clé '
          'd’accès créée dans Unsloth Studio, puis cochez « Activer le moteur local » et enregistrez ; « Essayer le moteur » vérifie la liaison.',
          'Dans « Moteur par rôle », choisissez « Moteur local » pour les rôles à confier à Unsloth Studio. Ollama reste disponible pour les autres.')


def etat(desk):
    """``(libellé du moteur local compatible OpenAI, actif)`` d'après la connexion enregistrée."""
    try:
        from .moteur56118 import FAMILLES, fournisseur
        f = fournisseur(desk.c) or {}
    except Exception:   # noqa: BLE001
        return 'non réglé', False
    if not f:
        return 'non réglé', False
    return FAMILLES.get(str(f.get('famille') or ''), 'serveur compatible OpenAI'), bool(f.get('enabled'))


def section_html(desk, prefix):
    libelle, actif = etat(desk)
    ligne = ('Moteur local compatible OpenAI : <strong>%s</strong>, %s.' % (e(libelle), 'activé' if actif else 'non activé')
             if libelle != 'non réglé' else 'Moteur local compatible OpenAI (Unsloth Studio, llama-server) : <strong>non réglé</strong>.')
    boutons = ''.join('<a class="ax-btn%s" href="#%s" data-p124-aller="%s">%s</a>' % (cl, ident, ident, e(texte)) for cl, ident, texte in (
        ('', 'unsloth56122', 'Utiliser Unsloth Studio'), (' ghost', 'm118-connexion', 'Connexion du moteur local'),
        (' ghost', 'ia-locale56108', 'Régler Ollama')))
    return ('<section class="ax-card p124-ia-locale" id="ia-locale-choix56124"><h2>IA locale : Ollama ou Unsloth Studio</h2>'
            '<p>Ollama et Unsloth Studio font tourner l’IA sur votre ordinateur, sans rien envoyer à l’extérieur. %s</p>'
            '<p class="p124-boutons">%s</p><details><summary>Passer d’Ollama à Unsloth Studio en trois étapes</summary><ol>%s</ol></details>'
            '</section>') % (ligne, boutons, ''.join('<li>%s</li>' % e(x) for x in ETAPES))

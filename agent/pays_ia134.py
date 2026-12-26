"""5.6.134 (J134-28) : le pays du fournisseur, écrit à côté du nom de chaque IA externe.

C'est le pays du siège du fournisseur, et lui seul : le lieu où les données sont traitées dépend du contrat et n'est pas deviné. Un fournisseur ajouté à la main est reconnu par
l'adresse de son service ; inconnu, l'écran dit « pays à vérifier ». Une IA du cabinet n'a pas de pays : rien ne sort."""
from urllib.parse import urlsplit

SIEGES = {'openai': 'États-Unis', 'chatgpt': 'États-Unis', 'anthropic': 'États-Unis', 'mistral': 'France', 'openrouter': 'États-Unis'}
HOTES = (('openai.com', 'États-Unis'), ('chatgpt.com', 'États-Unis'), ('anthropic.com', 'États-Unis'), ('mistral.ai', 'France'), ('openrouter.ai', 'États-Unis'), ('googleapis.com', 'États-Unis'), ('x.ai', 'États-Unis'),
         ('groq.com', 'États-Unis'), ('together.xyz', 'États-Unis'), ('azure.com', 'États-Unis'), ('amazonaws.com', 'États-Unis'), ('cohere.com', 'Canada'), ('scaleway.ai', 'France'),
         ('scaleway.com', 'France'), ('ovh.net', 'France'), ('infomaniak.com', 'Suisse'), ('aleph-alpha.com', 'Allemagne'), ('deepseek.com', 'Chine'), ('moonshot.cn', 'Chine'),
         ('moonshot.ai', 'Chine'), ('aliyuncs.com', 'Chine'), ('bigmodel.cn', 'Chine'))
INCONNU = 'pays à vérifier'
EXPLICATION = ('Pays du siège du fournisseur. Le lieu où les données sont traitées dépend de votre contrat avec lui. '
               'OpenRouter confie la demande à d’autres hébergeurs, parfois dans d’autres pays.')


def pays(pid, prov=None):
    """'' pour une IA du cabinet."""
    from .moteur56118 import est_local
    prov = prov if isinstance(prov, dict) else {}
    ptype = str(prov.get('type') or pid or '')
    if pid == 'ollama' or ptype in ('ollama', 'openai_local') and est_local(prov):
        return ''
    hote = (urlsplit(str(prov.get('url') or '')).hostname or '').lower()
    if hote:      # l'adresse l'emporte : un type « openai » peut désigner un autre fournisseur compatible
        return next((p for h, p in HOTES if hote == h or hote.endswith('.' + h)), INCONNU)
    return SIEGES.get(ptype, INCONNU)


def avec_pays(nom, pid, prov=None):
    p = pays(pid, prov)
    return '%s (%s)' % (nom, p) if p else nom

"""Matter-scoped hybrid retrieval: FTS plus local Ollama embeddings."""
from array import array
import json
import math
import time
from .common import HTTP,Stop,digest,fold


_CHECKED={}
CHUNK_LIMIT=2000   # 5.6.11 : 7 Mo de texte environ ; avant, tout document était coupé à 200 fragments sans avertissement


def chunks(text,size=3500,overlap=350,maximum=CHUNK_LIMIT):
    text=text.replace('\x00','').strip();out=[];start=0
    from .lecture132 import frontiere
    while start<len(text) and len(out)<max(1,int(maximum)):
        end=min(len(text),start+size)
        if end<len(text):
            boundary=max(text.rfind('\n',start+size//2,end),text.rfind('. ',start+size//2,end))
            titre=frontiere(text,start+size//2,end)
            if titre is not None and titre>start+overlap:
                end=titre
            elif boundary>start:end=boundary+1
        part=text[start:end].strip()
        if part:out.append(part)
        if end>=len(text):break
        start=max(start+1,end-overlap)
    return out[:max(1,int(maximum))]


DEFAUT_MODELE='qwen3-embedding:0.6b'
# 5.6.132 : ce modèle est entraîné avec une consigne devant la QUESTION (jamais devant les passages : les empreintes déjà rangées restent bonnes).
CONSIGNE='Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:'


def question_pour(modele,texte):
    return CONSIGNE+str(texte or '') if 'qwen3-embedding' in str(modele or '').lower() else texte


def modele_effectif(rag,state_dir=''):
    """5.6.118 : nom du modèle sous lequel les vecteurs de l'index sont calculés, rangés et lus (``knowledge_embeddings.model``, collection
    Qdrant) : ``moteur_local/<modèle>`` quand l'administrateur a confié l'index au moteur local, le modèle d'Ollama (``rag.embedding_model``)
    sinon. Seule source de ce nom : un changement fait recalculer l'index en tâche de fond sans jamais mélanger ni supprimer des vecteurs."""
    if (rag or {}).get('modele134'):return str(rag['modele134'])   # 5.6.134 (ALRE-2) : index préparé à côté de celui qui sert
    try:
        from .moteur56118 import modele_index
        nom=modele_index(state_dir)
    except Exception:   # noqa: BLE001 — réglage illisible : index d'Ollama (local, inchangé)
        nom=''
    if nom:return nom
    from .index134 import generation
    return generation(state_dir,str((rag or {}).get('embedding_model') or DEFAUT_MODELE))


class Embedder:
    def __init__(self,ollama,rag,state_dir=''):
        self.state_dir=state_dir or ollama.get('state_dir','')   # 5.6.89 : chaque calcul d'empreinte passe par la politique commune
        self.model=modele_effectif(rag,self.state_dir)
        self.query_timeout=rag.get('query_timeout_seconds',8)
        self.moteur=None
        from .moteur56118 import PREFIXE_INDEX
        if self.model.startswith(PREFIXE_INDEX):
            # 5.6.118 : index confié au moteur local (API compatible OpenAI) ; adresse locale exigée par ``moteur56118.client``, clé au coffre
            from . import moteur56118
            self.moteur=moteur56118.cfg_embeddings(self.state_dir)
            if not self.moteur.get('enabled'):raise Stop('moteur_local_inactif')
            self.http=moteur56118.client(self.moteur,timeout=rag.get('timeout_seconds',180))
            return
        self.http=HTTP(ollama['url'],local_only=True,timeout=rag.get('timeout_seconds',180))
        self.nom=self.model.split('#')[0]   # 5.6.134 : « modèle#2 » range un index refait ; Ollama ne connaît que le modèle
        key=(ollama['url'],self.nom)   # 5.6.80 : contrôle du modèle une fois par heure, plus à chaque question
        if time.monotonic()-_CHECKED.get(key,-3600)>=3600:
            shown=self.http.json('POST','/api/show',{'model':self.nom})
            if shown.get('remote_host') or shown.get('remote_model'):raise Stop('modele_embedding_distant_refuse')
            _CHECKED[key]=time.monotonic()

    def embed_query(self,text):
        """5.6.80 : empreinte d'une question, délai court : modèle occupé → recherche plein texte, sans faire attendre l'avocat."""
        previous=self.http.timeout;self.http.timeout=self.query_timeout
        try:return self.embed([question_pour(self.model,text)])[0]
        finally:self.http.timeout=previous

    def embed(self,texts):
        if not texts:return []
        from .charge5693 import compter
        compter('embeddings',len(texts))   # 5.6.93 : passages envoyés au calcul d'empreintes
        from .arret5643 import before_model_call
        before_model_call({'state_dir':self.state_dir})
        if self.moteur is not None:return self._moteur_local(texts)
        from .data_policy5689 import exiger   # 5.6.89 : adresse locale imposée par HTTP(local_only=True) ; la politique illisible bloque aussi cet accès
        exiger({'state_dir':self.state_dir},'embeddings','ollama',finalite='index',local=True,journal=False)
        result=self.http.json('POST','/api/embed',{'model':self.nom,'input':texts,'truncate':True,
                                                   'options':{'temperature':0}})
        return _valides(result.get('embeddings'),len(texts))

    def _moteur_local(self,texts):
        """5.6.118 : ``POST /v1/embeddings`` (API OpenAI) sur le moteur local ; rien ne part si son adresse n'est plus locale."""
        from . import moteur56118
        from .data_policy5689 import exiger
        cfg=self.moteur
        if not moteur56118.est_local(cfg):raise Stop('moteur_local_adresse_non_locale')   # seul juge du caractère local ; jamais d'envoi sinon
        exiger({'state_dir':self.state_dir},'embeddings',moteur56118.ID,finalite='index',local=True,journal=False)
        modele=self.model[len(moteur56118.PREFIXE_INDEX):]
        from .repartiteur56127 import reveiller as _reveiller56127
        _reveiller56127(self.state_dir)   # 5.6.127 (lot RP) : index de recherche en veille → relancé avant l'appel
        try:result=self.http.json('POST','/v1/embeddings',{'model':modele,'input':list(texts)})
        except Stop as error:raise moteur56118.traduire(error) from None
        rows=result.get('data') if isinstance(result,dict) else None
        if not isinstance(rows,list) or len(rows)!=len(texts) or not all(isinstance(r,dict) for r in rows):raise Stop('embeddings_invalides')
        try:rows=sorted(rows,key=lambda r:int(r.get('index',0)))
        except (TypeError,ValueError):raise Stop('embeddings_invalides') from None
        return _valides([r.get('embedding') for r in rows],len(texts))


def _valides(vectors,count):
    if not isinstance(vectors,list) or len(vectors)!=count:raise Stop('embeddings_invalides')
    for vector in vectors:
        if not isinstance(vector,list) or not 8<=len(vector)<=16384 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in vector):
            raise Stop('embeddings_invalides')
    return vectors


def cosine(a,b):
    if len(a)!=len(b) or not a:return -1.0
    aa=sum(x*x for x in a);bb=sum(x*x for x in b)
    return sum(x*y for x,y in zip(a,b))/math.sqrt(aa*bb) if aa and bb else -1.0


try:
    produit=math.sumprod   # Python 3.12
except AttributeError:
    from operator import mul as _mul

    def produit(a,b):return sum(map(_mul,a,b))


def norme(vecteur):
    """5.6.133 : empreinte de longueur 1 : la ressemblance de deux empreintes devient un simple produit."""
    v=array('f',vecteur);n=math.sqrt(produit(v,v)) or 1.0
    return array('f',(x/n for x in v))


LUS_MAX=8000   # empreintes gardées en mémoire (32 Mo environ pour 1 024 nombres)
_LUS={}


def lire_vecteur(brut):
    """5.6.133 : empreinte rangée en texte, lue et normée une seule fois. La clé est le contenu lui-même : une empreinte remplacée n'est jamais
    servie à la place de la nouvelle."""
    cle=(hash(brut),len(brut));v=_LUS.get(cle)
    if v is None:
        v=norme(json.loads(brut))
        if len(_LUS)>=LUS_MAX:_LUS.clear()
        _LUS[cle]=v
    return v


def ressemblance(a,b):
    """Produit de deux empreintes normées ; -1 si leurs tailles diffèrent (modèles différents)."""
    return produit(a,b) if len(a)==len(b) and a else -1.0


def lexical_terms(terms):
    return list(dict.fromkeys(t for term in terms for t in __import__('re').findall(r'[a-z0-9]{3,}',fold(term))))[:30]

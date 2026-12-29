"""Source index with matter scoping, FTS ranking and optional local embeddings."""
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import sqlite3
import uuid

from .common import Stop,digest,fold
from .documents import extract
from .rag import Embedder,lexical_terms,lire_vecteur,modele_effectif,norme,ressemblance


def _labelled(text,path,kind):
    name=str(path or '').rsplit('/',1)[-1]
    return ('Pièce : %s — %s\n%s'%(name,kind or 'document',text)) if name else str(text or '')


RERANK_POOL=60        # 5.6.67 (point 3) : candidats retenus par la recherche (mots et sens) avant le second tri
DIVERSITY=0.5        # pénalité d'un passage presque identique à un passage déjà retenu
KEEP_AT_LEAST=4       # nombre minimal de passages gardés quand un seuil relatif est demandé


def _tokens(text):
    """5.6.132 : tous les mots du passage ; ``lexical_terms`` s'arrête à trente mots (longueur d'une question), ce qui faisait juger un long
    passage sur ses seules premières lignes."""
    return set(re.findall(r'[a-z0-9]{3,}',fold(str(text or ''))))


def _etiquette(row):
    """5.6.132 (RE-3) : « [Extrait 3, p. 7, PAR CES MOTIFS] » ; la page n'est dite que si la pièce en a."""
    from .decoupe132 import repere
    r=repere(row[8])
    return '[Extrait '+str(row[6]+1)+(', '+r if r else '')+']'


def _descending(text):
    """Clé de tri : ordre décroissant d'une date ISO."""
    return [-ord(ch) for ch in str(text or '')]


PAR_PIECE=2            # passages d'une même pièce dans une réponse…
PAR_PIECE_LONGUE=2     # … et jusqu'à deux de plus pour une longue pièce,
PASSAGES_LONGUE=12     # un de plus tous les douze passages


SENS=3.0              # poids du sens face aux mots dans la fusion des rangs
PROCHES=20            # passages les plus proches par le sens, comptés comme s'ils reprenaient les mots de la demande


def fuse(lexical,semantic,racines=(),k=60):
    """5.6.80 : fusion par rangs (RRF) de la recherche plein texte et de la recherche sémantique. Les deux scores ne sont pas comparables :
    leur simple somme laissait la similarité écraser les correspondances exactes (nom d'une partie, numéro de rôle, article)."""
    scores={}
    for ranking,poids in ((lexical,1),(semantic,SENS),(racines,1)):   # 5.6.132 : ``racines`` = formes et variantes ; un mot exact figure aussi dans ``lexical``
        for rank,key in enumerate(dict.fromkeys(ranking),1):
            scores[key]=scores.get(key,0)+poids/(k+rank)
    return scores


def rerank(rows,scores,query_tokens,limit=10,kinds=None,min_relative=0.0,racines=None,longueurs=None,proches=()):
    """5.6.67 (point 3) : second tri des passages trouvés. Pertinence = score de recherche (60 %), part des mots de la demande présents
    dans le passage (30 %), nom de la pièce qui reprend la demande (10 %) ; puis sélection diversifiée (un passage presque identique à un
    passage déjà retenu est pénalisé), au plus deux passages par pièce, les plus pertinents d'abord. ``min_relative`` écarte les passages
    nettement moins pertinents que le meilleur (au moins KEEP_AT_LEAST gardés) : moins de passages, mais meilleurs, pour un modèle local."""
    # Le vivier est déjà limité à deux passages par pièce : une grande pièce ne peut pas l'occuper entier et priver les autres pièces.
    # 5.6.132 (RE-3) : une longue pièce (conclusions, expertise) traite de plusieurs questions : elle peut donner plus de passages qu'une lettre.
    plafond=lambda sid:PAR_PIECE+min(PAR_PIECE_LONGUE,(longueurs or {}).get(sid,0)//PASSAGES_LONGUE)
    pool=[];per_source={}
    for k in sorted(scores,key=lambda k:(-scores[k],rows[k][2],k[1])):
        if kinds and rows[k][5] not in kinds:continue
        if per_source.get(rows[k][1],0)>=plafond(rows[k][1]):continue
        per_source[rows[k][1]]=per_source.get(rows[k][1],0)+1;pool.append(k)
        if len(pool)>=RERANK_POOL:break
    if not pool:return []
    query=set(query_tokens or ())
    top=max(scores[k] for k in pool) or 1.0
    info={};sens={k:1-i/PROCHES for i,k in enumerate(list(proches)[:PROCHES])}
    for k in pool:
        row=rows[k];words=_tokens(row[7] or '')
        coverage=len(query & words)/len(query) if query else 0.0
        if racines:   # 5.6.132 (RE-4) : part des mots utiles retrouvés, le mot exact comptant plus que sa forme voisine
            from .decoupe132 import racine
            formes={racine(w,racines[0]) for w in words}
            coverage=0.5*(coverage+len(racines[1] & formes)/len(racines[1]))
        coverage=max(coverage,sens.get(k,0.0))   # 5.6.132 : une question posée avec d'autres mots que la pièce n'est plus pénalisée
        named=1.0 if query & _tokens(str(row[2]).rsplit('/',1)[-1]) else 0.0
        info[k]=(0.6*(scores[k]/top)+0.3*coverage+0.1*named,words)
    selected=[];per_source={};chosen=[]
    remaining=list(pool)
    while remaining and len(selected)<limit:
        def value(k):
            rel,words=info[k]
            similar=max((len(words & w)/len(words | w) if (words or w) else 0.0) for w in chosen) if chosen else 0.0
            return rel-DIVERSITY*similar
        best=max(remaining,key=lambda k:(value(k),-pool.index(k)))
        remaining.remove(best)
        row=rows[best]
        if per_source.get(row[1],0)>=plafond(row[1]):continue
        per_source[row[1]]=per_source.get(row[1],0)+1
        selected.append((row,round(info[best][0],4)));chosen.append(info[best][1])
    if min_relative and selected:
        best_rel=selected[0][1] or 1.0
        selected=[x for i,x in enumerate(selected) if i<KEEP_AT_LEAST or x[1]>=min_relative*best_rel]
    return selected


def _longs132(cfg):
    """5.6.132 (RE-1) : l'index lit aussi les longs documents (conclusions, expertises) dans les limites déjà prévues pour eux ; avant, une
    pièce au-delà de la limite ordinaire n'était pas indexée du tout."""
    cfg=dict(cfg or {})
    for court,long_,defaut in (('max_document_chars','max_document_chars_long',2_000_000),('max_pdf_pages','max_pdf_pages_long',400),
                               ('max_extraction_seconds','max_extraction_seconds_long',600)):
        cfg[court]=max(cfg.get(court) or 0,cfg.get(long_) or defaut)
    return cfg


def _corrige133(*args):
    from .pages133 import appliquer
    return appliquer(*args)


class DocumentIndex:
    def __init__(self,state_dir,rag=None,ollama=None,fichier=None):
        # 5.6.109 (lot Q, G23 et F13) : ``fichier`` = collection distincte du même index (même code FTS5/BM25, mêmes empreintes facultatives) :
        # fonds juridique public (un fichier par lot publié) et fichiers locaux autorisés hors affaire. Stockées à part, ces collections ne
        # sont jamais lues par la recherche du cabinet ni par celle d'un dossier (pièces privées) ; aucun second moteur.
        self.db=sqlite3.connect(Path(fichier) if fichier else Path(state_dir)/'documents.sqlite3',timeout=30)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS docs (matter TEXT,path TEXT,etag TEXT,modified TEXT,text TEXT,error TEXT,PRIMARY KEY(matter,path))')
        self.db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(matter UNINDEXED,path,text,tokenize="unicode61 remove_diacritics 2")')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS knowledge_chunks(
          matter TEXT,source_id TEXT,path TEXT,etag TEXT,modified TEXT,kind TEXT,
          chunk_no INTEGER,text TEXT,meta TEXT,indexed_at TEXT,
          PRIMARY KEY(matter,source_id,chunk_no));
        CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
          matter UNINDEXED,source_id UNINDEXED,chunk_no UNINDEXED,path,text,
          tokenize="unicode61 remove_diacritics 2");
        CREATE TABLE IF NOT EXISTS knowledge_embeddings(
          matter TEXT,source_id TEXT,chunk_no INTEGER,model TEXT,vector TEXT,
          PRIMARY KEY(matter,source_id,chunk_no,model));
        CREATE INDEX IF NOT EXISTS knowledge_path ON knowledge_chunks(matter,path);
        CREATE TABLE IF NOT EXISTS vector_deleted5680(matter TEXT NOT NULL,source_id TEXT NOT NULL,PRIMARY KEY(matter,source_id));
        CREATE TABLE IF NOT EXISTS inventory_scans(
          matter TEXT PRIMARY KEY,generation TEXT NOT NULL,cursor INTEGER NOT NULL,
          started TEXT NOT NULL,updated TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS inventory_seen(
          matter TEXT NOT NULL,generation TEXT NOT NULL,path TEXT NOT NULL,
          PRIMARY KEY(matter,generation,path));
        CREATE INDEX IF NOT EXISTS inventory_seen_generation
          ON inventory_seen(matter,generation);
        ''')
        from .decoupe132 import SCHEMA as SCHEMA132   # 5.6.132 : racines des mots et version du découpage
        from .passages133 import SCHEMA as SCHEMA133   # 5.6.133 : empreintes des petites fenêtres des longues pièces
        from .versions133 import SCHEMA_INDEX as SCHEMA133V   # 5.6.133 : anciens textes des pièces remplacées
        self.db.executescript(SCHEMA132+SCHEMA133+SCHEMA133V)
        self.db.commit();self.rag=rag or {};self.ollama=ollama or {};self._embedder=None;self.state_dir=state_dir
        self.last_page_state={'complete':True,'next_cursor':None,'seen':0}

    def _semantique(self):
        """5.6.82 : pas de modèle local caché dans un mode à fournisseur unique : recherche textuelle, sauf option explicite."""
        from .politique5682 import embeddings_allowed
        return bool(self.rag.get('enabled')) and embeddings_allowed(getattr(self,'state_dir',''))

    def modele_embeddings(self):
        """5.6.118 : modèle effectif des vecteurs (``rag.modele_effectif``), relu à chaque usage : un travailleur suit le réglage sans redémarrer."""
        return modele_effectif(self.rag,getattr(self,'state_dir',''))

    def embedder(self):
        if not self._semantique():return None
        if self._embedder is None:self._embedder=Embedder(self.ollama,self.rag,getattr(self,'state_dir',''))
        return self._embedder

    def remove_knowledge(self,matter,source_id):
        self.db.execute('DELETE FROM knowledge_chunks WHERE matter=? AND source_id=?',(matter,source_id))
        self.db.execute('DELETE FROM knowledge_fts WHERE matter=? AND source_id=?',(matter,source_id))
        if self.rag.get('qdrant_url') and self.db.execute('SELECT 1 FROM knowledge_embeddings WHERE matter=? AND source_id=? LIMIT 1',(matter,source_id)).fetchone():
            # 5.6.80 : retiré aussi de l'index vectoriel au prochain passage (aucun appel réseau ici)
            self.db.execute('INSERT OR IGNORE INTO vector_deleted5680 VALUES(?,?)',(matter,source_id))
        self.db.execute('DELETE FROM knowledge_embeddings WHERE matter=? AND source_id=?',(matter,source_id))
        from .decoupe132 import retirer
        retirer(self.db,matter,source_id)
        self.db.execute('DELETE FROM fenetres133 WHERE matter=? AND source_id=?',(matter,source_id))   # 5.6.133 (lot RAG)
        from .colbert134 import oublier_piece   # 5.6.134 (ALRE-6) : empreintes mot à mot, rangées à part
        oublier_piece(self.state_dir,matter,source_id)

    def query_vector(self,terms):
        """5.6.80 : (empreinte de la question, erreur) ; délai court, jamais d'exception."""
        try:embedder=self.embedder()
        except Stop as ex:return None,str(ex)
        if not embedder:return None,''
        text='\n'.join(terms)[:4000]
        try:
            short=getattr(embedder,'embed_query',None)
            return (short(text) if short else embedder.embed([text])[0]),''
        except Stop as ex:return None,str(ex)

    def put_source(self,matter,path,text,etag,modified='',kind='document',meta=None):
        mid=matter['id'] if isinstance(matter,dict) else matter
        source_id=digest(mid+'|'+kind+'|'+path)
        row=self.db.execute('SELECT etag FROM knowledge_chunks WHERE matter=? AND source_id=? LIMIT 1',(mid,source_id)).fetchone()
        if row and row[0]==etag:return source_id,False
        self.remove_knowledge(mid,source_id)
        stamp=datetime.now(timezone.utc).isoformat()
        meta=dict(meta or {})
        # 5.6.65 (audit 5.6.64, R01) : statut de confidentialité de la SOURCE entière, calculé avant le découpage et hérité par chaque
        # fragment (un passage éloigné de la mention « confidentiel » ne la perd plus).
        from .confidentiel5664 import FLAG,POLICY,source_is_confidential_text
        meta[FLAG]=source_is_confidential_text(path,text,meta.get('subject',''));meta['politique_confidentialite']=POLICY
        from .decoupe132 import decouper
        self.ecrire132(mid,source_id,path,etag,modified,kind,decouper(text),meta,stamp)
        self.db.commit();return source_id,True

    def ecrire132(self,mid,source_id,path,etag,modified,kind,passages,meta,stamp):
        """5.6.132 (RE-3) : passages découpés selon le plan ; chacun garde sa page, sa partie et la mention « lu par reconnaissance »."""
        from .decoupe132 import LIMITE,inscrire,meta_passage
        if len(passages)>=LIMITE:   # 5.6.11 : couverture partielle signalée dans les métadonnées, jamais silencieuse
            meta=dict(meta);meta['coverage']='partial';meta['indexed_chunks']=len(passages)
        for i,p in enumerate(passages):
            values=(mid,source_id,path,etag,modified,kind,i,p['texte'],json.dumps({**meta,**meta_passage(p)},ensure_ascii=False),stamp)
            self.db.execute('INSERT INTO knowledge_chunks VALUES (?,?,?,?,?,?,?,?,?,?)',values)
            self.db.execute('INSERT INTO knowledge_fts VALUES (?,?,?,?,?)',(mid,source_id,i,path,p['texte']))
        inscrire(self.db,mid,source_id,path,[(i,p['texte'],p['partie']) for i,p in enumerate(passages)])

    def source_confidential(self,matter,source_id):
        """5.6.65 (R01) : statut de la source entière ; pour un index antérieur (fichier inchangé, jamais réindexé), il est recalculé
        sur le début du document puis enregistré dans chaque fragment."""
        from .confidentiel5664 import FLAG,POLICY,source_is_confidential_text
        mid=matter['id'] if isinstance(matter,dict) else matter
        rows=self.db.execute('SELECT path,text,meta FROM knowledge_chunks WHERE matter=? AND source_id=? ORDER BY chunk_no LIMIT 2',(mid,source_id)).fetchall()
        if not rows:return False
        try:meta=json.loads(rows[0][2]) if rows[0][2] else {}
        except ValueError:meta={}
        if meta.get('politique_confidentialite')==POLICY and FLAG in meta:return bool(meta[FLAG])
        value=source_is_confidential_text(rows[0][0],''.join(r[1] or '' for r in rows),meta.get('subject',''))
        for chunk_no,raw in self.db.execute('SELECT chunk_no,meta FROM knowledge_chunks WHERE matter=? AND source_id=?',(mid,source_id)).fetchall():
            try:m=json.loads(raw) if raw else {}
            except ValueError:m={}
            m[FLAG]=value;m['politique_confidentialite']=POLICY
            self.db.execute('UPDATE knowledge_chunks SET meta=? WHERE matter=? AND source_id=? AND chunk_no=?',
                            (json.dumps(m,ensure_ascii=False),mid,source_id,chunk_no))
        self.db.commit()
        return value

    def ensure_embeddings(self,matter,budget=None):
        if not self._semantique():return {'created':0,'pending':0,'error':''}
        mid=matter['id'] if isinstance(matter,dict) else matter
        model=self.modele_embeddings()   # 5.6.118 : nom effectif (Ollama ou ``moteur_local/…``) : un changement recalcule, rien n'est supprimé
        limit=budget or self.rag.get('embedding_chunks_per_run',24)
        rows=self.db.execute('''SELECT c.source_id,c.chunk_no,c.text,c.path,c.kind FROM knowledge_chunks c
          LEFT JOIN knowledge_embeddings e ON e.matter=c.matter AND e.source_id=c.source_id
          AND e.chunk_no=c.chunk_no AND e.model=? WHERE c.matter=? AND e.source_id IS NULL
          ORDER BY c.indexed_at,c.source_id,c.chunk_no LIMIT ?''',(model,mid,limit+1)).fetchall()
        selected=rows[:limit]
        if not selected:return {'created':0,'pending':0,'error':''}
        # 5.6.67 (point 3) : chaque passage est étiqueté (nom de la pièce, nature) avant le calcul de son empreinte : un passage « hors
        # contexte » se retrouve par sa pièce (« conclusions adverses », « jugement »…), pas seulement par ses mots.
        try:vectors=self.embedder().embed([_labelled(r[2],r[3],r[4]) for r in selected])
        except Stop as ex:return {'created':0,'pending':len(rows),'error':str(ex)}
        for row,vector in zip(selected,vectors):
            self.db.execute('INSERT OR REPLACE INTO knowledge_embeddings VALUES (?,?,?,?,?)',
                            (mid,row[0],row[1],model,json.dumps(vector,separators=(',',':'))))
        self.db.commit()
        pending=self.db.execute('''SELECT COUNT(*) FROM knowledge_chunks c LEFT JOIN knowledge_embeddings e
          ON e.matter=c.matter AND e.source_id=c.source_id AND e.chunk_no=c.chunk_no AND e.model=?
          WHERE c.matter=? AND e.source_id IS NULL''',(model,mid)).fetchone()[0]
        return {'created':len(selected),'pending':pending,'error':''}

    def sync(self,dav,matter,cfg,budget=10):
        items=dav.inventory(matter['path'])
        known={r[0]:r[1] for r in self.db.execute('SELECT path,etag FROM docs WHERE matter=?',(matter['id'],))}
        active={r['path'] for r in items}
        for path in set(known)-active:self.remove(matter['id'],path)
        changed=[r for r in items if not r['etag'] or known.get(r['path'])!=r['etag']]
        from . import versions133 as V133   # 5.6.133 (lot DIF) : l'ancien texte est gardé pour « Voir les changements »
        from .correspondances5643 import secondary_representation   # 5.6.43 (§ 13.6) : une seule représentation indexée par courriel
        for item in changed[:budget]:
            vieille=V133.ancienne(self.db,matter['id'],item['path']);self.remove(matter['id'],item['path'],versions=False);text=error=''
            if secondary_representation(item['path']):error='representation_secondaire_de_correspondance'
            else:
                try:text=extract(dav.download(item),item['path'],_longs132(cfg))
                except Stop as ex:error=str(ex)
                text=_corrige133(self.state_dir,matter['id'],item['path'],item['etag'],text)   # 5.6.133 (IDX-04) : corrections de l'avocat, même version
            self.db.execute('INSERT INTO docs VALUES (?,?,?,?,?,?)',(matter['id'],item['path'],item['etag'],item['modified'],text,error))
            V133.garder(self.db,matter['id'],item['path'],vieille,text)
            if text:
                self.db.execute('INSERT INTO search VALUES (?,?,?)',(matter['id'],item['path'],text))
                self.put_source(matter,item['path'],text,item['etag'],item['modified'],'document',
                                {'confidentiality':'matter','author':'unknown','source':'nextcloud'})
            self.db.commit()
        stale={x['path'] for x in changed[budget:]}
        self.ensure_embeddings(matter)
        return items,stale

    def sync_page(self,dav,matter,cfg,budget=100,arret=None):
        """Index one restartable DAV page and reconcile only at scan end."""
        if not hasattr(dav,'inventory_page'):
            items,stale=self.sync(dav,matter,cfg,budget)
            self.last_page_state={'complete':True,'next_cursor':None,'seen':len(items),
                                  'page_files':len(items),'changed':len(items)-len(stale)}
            return items,stale
        mid=matter['id'];stamp=datetime.now(timezone.utc).isoformat()
        row=self.db.execute(
            'SELECT generation,cursor FROM inventory_scans WHERE matter=?',(mid,)).fetchone()
        if row:
            generation,cursor=row[0],int(row[1])
        else:
            generation,cursor=uuid.uuid4().hex,0
            self.db.execute('DELETE FROM inventory_seen WHERE matter=?',(mid,))
            self.db.execute('INSERT INTO inventory_scans VALUES (?,?,?,?,?)',
                            (mid,generation,0,stamp,stamp));self.db.commit()
        items,next_cursor,complete=dav.inventory_page(matter['path'],cursor,budget)
        known={r[0]:r[1] for r in self.db.execute(
            'SELECT path,etag FROM docs WHERE matter=?',(mid,))}
        for item in items:
            self.db.execute('INSERT OR IGNORE INTO inventory_seen VALUES (?,?,?)',
                            (mid,generation,item['path']))
        changed=[r for r in items if not r['etag'] or known.get(r['path'])!=r['etag']]
        from . import versions133 as V133
        from .correspondances5643 import secondary_representation
        arrete=False
        for item in changed:
            if arret and arret():arrete=True;break   # 5.6.133 (IDX-05) : pause demandée ; ce qui est lu reste lu, la reprise repart de cette page
            vieille=V133.ancienne(self.db,mid,item['path']);self.remove(mid,item['path'],versions=False);text=error=''
            if secondary_representation(item['path']):error='representation_secondaire_de_correspondance'
            else:
                try:text=extract(dav.download(item),item['path'],_longs132(cfg))
                except Stop as ex:error=str(ex)
                text=_corrige133(self.state_dir,matter['id'],item['path'],item['etag'],text)   # 5.6.133 (IDX-04) : corrections de l'avocat, même version
            self.db.execute('INSERT INTO docs VALUES (?,?,?,?,?,?)',
                            (mid,item['path'],item['etag'],item['modified'],text,error))
            V133.garder(self.db,mid,item['path'],vieille,text)
            if text:
                self.db.execute('INSERT INTO search VALUES (?,?,?)',(mid,item['path'],text))
                self.put_source(matter,item['path'],text,item['etag'],item['modified'],'document',
                                {'confidentiality':'matter','author':'unknown','source':'nextcloud'})
        if arrete:complete,next_cursor=False,cursor
        if complete:
            missing=[r[0] for r in self.db.execute('''SELECT path FROM docs WHERE matter=?
              AND path NOT IN (SELECT path FROM inventory_seen WHERE matter=? AND generation=?)''',
              (mid,mid,generation))]
            for path in missing:self.remove(mid,path)
            self.db.execute('DELETE FROM inventory_scans WHERE matter=?',(mid,))
            self.db.execute('DELETE FROM inventory_seen WHERE matter=?',(mid,))
        else:
            self.db.execute('UPDATE inventory_scans SET cursor=?,updated=? WHERE matter=?',
                            (int(next_cursor),stamp,mid))
        self.db.commit()
        if not arrete:self.ensure_embeddings(matter)
        seen=self.db.execute('SELECT COUNT(*) FROM inventory_seen WHERE matter=? AND generation=?',
                             (mid,generation)).fetchone()[0] if not complete else len(items)+cursor
        self.last_page_state={'complete':complete,'next_cursor':next_cursor,'seen':seen,
                              'page_files':len(items),'changed':len(changed)}
        return items,set()

    def remove(self,matter,path,versions=True):
        if versions:
            from .versions133 import oublier
            oublier(self.db,matter,path)
        ids=[r[0] for r in self.db.execute('SELECT DISTINCT source_id FROM knowledge_chunks WHERE matter=? AND path=?',(matter,path))]
        for source_id in ids:self.remove_knowledge(matter,source_id)
        self.db.execute('DELETE FROM docs WHERE matter=? AND path=?',(matter,path))
        self.db.execute('DELETE FROM search WHERE matter=? AND path=?',(matter,path));self.db.commit()

    def _formes132(self,mid,terms,rows):
        """5.6.132 (RE-4) : passages trouvés par les formes d'un même mot et les variantes juridiques, en complément des mots exacts ; rien si
        cet index n'a pas encore de racines. ``rows`` reçoit les lignes manquantes (clé sans le dossier quand ``mid`` est donné)."""
        from . import decoupe132
        question=' '.join(str(t or '') for t in terms);out=[]
        try:
            for cle in decoupe132.chercher(self.db,mid,question,60 if mid else 240):
                k=cle[1:] if mid else cle
                if k not in rows:
                    row=self.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? AND source_id=? AND chunk_no=?',cle).fetchone()
                    if not row:continue
                    rows[k]=row
                out.append(cle)
        except sqlite3.OperationalError:return [],None
        langue=decoupe132.langue_de(question);utiles=set(decoupe132.racines(question,langue)) if out else set()
        return out,((langue,utiles) if utiles else None)

    def ranked_chunks(self,matter,terms,limit=10,kinds=None,min_relative=0.0,recent=False,pieces=None):
        mid=matter['id'] if isinstance(matter,dict) else matter
        tokens=lexical_terms(terms);scores={};rows={};lexical=[]
        if tokens:
            query=' OR '.join('"'+t+'"' for t in tokens)
            try:
                for row in self.db.execute('''SELECT c.*,bm25(knowledge_fts) FROM knowledge_fts
                  JOIN knowledge_chunks c ON c.matter=knowledge_fts.matter AND c.source_id=knowledge_fts.source_id
                  AND c.chunk_no=knowledge_fts.chunk_no WHERE knowledge_fts MATCH ? AND c.matter=? ORDER BY bm25(knowledge_fts) LIMIT 60''',(query,mid)):
                    key=(row[1],row[6]);rows[key]=row[:-1];lexical.append(key)
            except sqlite3.OperationalError:pass
        q,semantic_error=self.query_vector(terms)
        semantic=[]
        if q is not None:
            from . import vecteurs5680
            hits=vecteurs5680.search(self.rag,q,mid,60,state_dir=self.state_dir)
            if hits is not None:   # 5.6.80 : Qdrant ; chaque passage est relu ici (un passage retiré entre-temps est ignoré)
                for _,source_id,chunk_no,_score in hits:
                    row=self.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? AND source_id=? AND chunk_no=?',(mid,source_id,chunk_no)).fetchone()
                    if row:
                        key=(row[1],row[6]);rows[key]=row;semantic.append(key)
            else:
                model=self.modele_embeddings();found=[];q=norme(q)
                for row in self.db.execute('''SELECT c.*,e.vector FROM knowledge_chunks c JOIN knowledge_embeddings e
                  ON e.matter=c.matter AND e.source_id=c.source_id AND e.chunk_no=c.chunk_no
                  WHERE c.matter=? AND e.model=?''',(mid,model)):
                    key=(row[1],row[6]);rows[key]=row[:-1];found.append((max(0,ressemblance(q,lire_vecteur(row[-1]))),key))
                semantic=[k for _,k in sorted(found,key=lambda x:-x[0])[:60]]
        formes,utiles=self._formes132(mid,terms,rows)
        scores=fuse(lexical,semantic,[k[1:] for k in formes])
        if recent:   # 5.6.83 : « le dernier courrier », « les pièces récentes » : la date compte dans le classement
            from .acces5683 import freshness
            scores={k:v*freshness(rows[k][4],True) for k,v in scores.items()}
        if pieces is not None:   # 5.6.133 (RAG-01) : recherche limitée à certaines pièces ; toutes y sont, même mal classées dans le dossier entier
            for row in self.db.execute('SELECT * FROM knowledge_chunks WHERE matter=?',(mid,)):
                if row[2] in pieces:rows[(row[1],row[6])]=row;scores.setdefault((row[1],row[6]),0)
            scores={k:v for k,v in scores.items() if rows[k][2] in pieces}
            if not scores:return [],semantic_error
        if not scores:
            for row in self.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? ORDER BY modified DESC,indexed_at DESC LIMIT 30',(mid,)):
                key=(row[1],row[6]);rows[key]=row;scores[key]=0
        sources=list({r[1] for r in rows.values()})[:400]
        longueurs=dict(self.db.execute('SELECT source_id,COUNT(*) FROM knowledge_chunks WHERE matter=? AND source_id IN (%s) GROUP BY source_id'%','.join('?'*len(sources)),(mid,*sources))) if sources else {}
        return rerank(rows,scores,tokens,limit,kinds,min_relative,utiles,longueurs,semantic),semantic_error

    def lexical_keys(self,matter,terms,limit=200):
        """5.6.109 (lot Q) : passages (source, extrait) trouvés par le plein texte dans une partition. ``ranked_chunks`` rend, faute de
        correspondance, les passages les plus récents (score nul) : utile pour un aperçu de dossier, mais une collection consultée pour une
        question doit pouvoir dire « non trouvé dans le périmètre consulté » au lieu de rendre des passages sans rapport."""
        tokens=lexical_terms(terms)
        if not tokens:return set()
        query=' OR '.join('"'+t+'"' for t in tokens)
        try:
            return {(r[0],r[1]) for r in self.db.execute('SELECT source_id,chunk_no FROM knowledge_fts WHERE knowledge_fts MATCH ? AND matter=? '
                                                        'ORDER BY bm25(knowledge_fts) LIMIT ?',
                                                        (query,matter['id'] if isinstance(matter,dict) else matter,int(limit)))}
        except sqlite3.OperationalError:
            return set()

    classer5695=None   # 5.6.95 (R01) : posé par l'appelant (``recherche5695.classeur``) ; signatures de ``sources`` et ``fast_sources`` inchangées

    def _classer(self,classer):
        """5.6.95 (R01) : classement du service commun ``recherche5695.classeur`` (droits, pièces écartées), sinon l'actuel."""
        classer=classer or self.classer5695
        if classer is None:return self.ranked_chunks
        return lambda matter,terms,**kw:classer(self,matter,terms,**kw)

    def sources(self,dav,matter,terms,cfg,classer=None):
        inventory,stale=self.sync_page(dav,matter,cfg,max(25,cfg.get('index_updates_per_run',10)))
        embedding=self.ensure_embeddings(matter)
        ranked,semantic_error=self._classer(classer)(matter,terms,limit=max(2,cfg.get('max_documents_per_mail',5)*2))
        grouped={}
        for row,score in ranked:
            if row[2] in stale:continue
            item=grouped.setdefault(row[1],{'id':'doc-'+row[1][:16],'kind':'document','source_kind':row[5],
                'path':row[2],'etag':row[3],'modified':row[4],'excerpts':[],'score':round(score,4),
                'metadata':json.loads(row[8]),'partial':True})
            item['excerpts'].append(_etiquette(row)+'\n'+row[7])
        sources=[]
        for item in grouped.values():
            item['excerpt']='\n\n'.join(item.pop('excerpts'));sources.append(item)
            if len(sources)>=cfg.get('max_documents_per_mail',5):break
        failed=[{'path':p,'reason':e} for p,e in self.db.execute("SELECT path,error FROM docs WHERE matter=? AND error<>''",(matter['id'],))]
        page=self.last_page_state
        return sources,{'total_files':page.get('seen',len(inventory)),'pending_index':len(stale),
          'indexed_files':max(0,page.get('seen',len(inventory))-len(stale)-len(failed)),
          'selected_files':len(sources),'not_exhaustive':True,'failed':failed,'retrieval':'hybrid_fts_embeddings' if self.rag.get('enabled') else 'fts',
          'embedding_model':self.modele_embeddings() if self.rag.get('enabled') else self.rag.get('embedding_model',''),'embedding_pending':embedding.get('pending',0),
          'semantic_error':semantic_error or embedding.get('error',''),'inventory_complete':page.get('complete',True)}

    def fast_sources(self,matter,terms,cfg,classer=None):
        """5.6.80 : sources d'une question, sans synchronisation ni calcul d'empreintes : l'index est tenu à jour par les travaux de fond.
        Retourne None si le dossier n'a encore aucun passage indexé (l'appelant reprend alors ``sources``)."""
        mid=matter['id']
        if not self.db.execute('SELECT 1 FROM knowledge_chunks WHERE matter=? LIMIT 1',(mid,)).fetchone():return None
        ranked,semantic_error=self._classer(classer)(matter,terms,limit=max(2,cfg.get('max_documents_per_mail',5)*2),recent=bool(cfg.get('recent5683')))
        grouped={}
        for row,score in ranked:
            item=grouped.setdefault(row[1],{'id':'doc-'+row[1][:16],'kind':'document','source_kind':row[5],
                'path':row[2],'etag':row[3],'modified':row[4],'excerpts':[],'score':round(score,4),
                'metadata':json.loads(row[8]),'partial':True})
            item['excerpts'].append(_etiquette(row)+'\n'+row[7])
        plafond=cfg.get('max_documents_per_mail',5)
        if cfg.get('toutes134') and len(grouped)<plafond:
            # 5.6.134 (J134-21) : travail complet sur un dossier : une facture qui ne partage aucun mot avec la demande est lue quand même, après les pièces trouvées
            for row in self.db.execute("SELECT * FROM knowledge_chunks WHERE matter=? AND kind='document' AND chunk_no=(SELECT MIN(k.chunk_no) FROM knowledge_chunks k "
                                       "WHERE k.matter=knowledge_chunks.matter AND k.source_id=knowledge_chunks.source_id) ORDER BY path",(mid,)).fetchall():
                if row[1] not in grouped and row[2] not in (cfg.get('ecartees134') or ()) and len(grouped)<plafond:
                    grouped[row[1]]={'id':'doc-'+row[1][:16],'kind':'document','source_kind':row[5],'path':row[2],'etag':row[3],'modified':row[4],
                        'excerpts':[_etiquette(row)+'\n'+row[7]],'score':0.0,'metadata':json.loads(row[8]),'partial':True}
        sources=[]
        for item in grouped.values():
            item['excerpt']='\n\n'.join(item.pop('excerpts'));sources.append(item)
            if len(sources)>=plafond:break
        failed=[{'path':p,'reason':e} for p,e in self.db.execute("SELECT path,error FROM docs WHERE matter=? AND error<>''",(mid,))]
        return sources,{'selected_files':len(sources),'not_exhaustive':True,'failed':failed,'semantic_error':semantic_error,
          'retrieval':'hybrid_fts_embeddings' if self.rag.get('enabled') else 'fts',
          'embedding_model':self.modele_embeddings() if self.rag.get('enabled') else self.rag.get('embedding_model',''),'index_sans_synchronisation':True}

    def lexical_passages(self,matter,terms,limit=4):
        """5.6.80 : passages trouvés par le seul index plein texte (aucun modèle, aucun réseau) ; ``matter`` vide : tout le cabinet."""
        tokens=lexical_terms(terms)
        if not tokens:return []
        query=' OR '.join('"'+t+'"' for t in tokens)
        from .membres5650 import viewer_hidden
        hidden=viewer_hidden();out=[];per_source={}
        sql='''SELECT c.matter,c.source_id,c.path,c.text FROM knowledge_fts JOIN knowledge_chunks c ON c.matter=knowledge_fts.matter
               AND c.source_id=knowledge_fts.source_id AND c.chunk_no=knowledge_fts.chunk_no WHERE knowledge_fts MATCH ?'''
        try:
            rows=self.db.execute(sql+(' AND c.matter=?' if matter else '')+' ORDER BY bm25(knowledge_fts) LIMIT 40',(query,matter) if matter else (query,)).fetchall()
        except sqlite3.OperationalError:return []
        for mid,source,path,text in rows:
            if mid in hidden or per_source.get(source,0)>=1:continue
            per_source[source]=1;out.append({'matter':mid,'path':path,'excerpt':text})
            if len(out)>=limit:break
        return out

    def overview_sources(self,matter,limit=12):
        ranked,_=self.ranked_chunks(matter,[matter.get('client_name',''),matter['id'],'chronologie instruction demande échéance paiement contrat'],limit=limit)
        return [{'id':'knowledge-'+row[1][:16]+'-'+str(row[6]),'path':row[2],'kind':row[5],
                 'modified':row[4],'excerpt':row[7],'score':round(score,4)} for row,score in ranked]

    def global_sources(self,terms,limit=12,weights=None,recent=False,floor=0.35):
        """Bounded cabinet-wide retrieval with explicit matter and source labels.

        Lexical candidates cover the complete indexed corpus. Semantic candidates
        are deliberately capped so a large cabinet cannot monopolise the worker.
        """
        limit=max(1,min(int(limit),30));tokens=lexical_terms(terms);scores={};rows={}
        lexical_count=0;lexical=[]
        if tokens:
            query=' OR '.join('"'+t+'"' for t in tokens)
            try:   # lexical : tout le corpus indexé
                for row in self.db.execute('''SELECT c.*,bm25(knowledge_fts) FROM knowledge_fts
                  JOIN knowledge_chunks c ON c.matter=knowledge_fts.matter
                  AND c.source_id=knowledge_fts.source_id AND c.chunk_no=knowledge_fts.chunk_no
                  WHERE knowledge_fts MATCH ? ORDER BY bm25(knowledge_fts) LIMIT 240''',(query,)):
                    key=(row[0],row[1],row[6]);rows[key]=row[:-1]
                    lexical.append(key);lexical_count+=1
            except sqlite3.OperationalError:pass
        semantic_scanned=0;semantic=[];engine='sqlite'
        q,semantic_error=self.query_vector(terms)
        if q is not None:
            from . import vecteurs5680
            from .membres5650 import viewer_hidden
            hits=vecteurs5680.search(self.rag,q,None,200,viewer_hidden(),state_dir=self.state_dir)
            if hits is not None:   # 5.6.80 : Qdrant parcourt tout le corpus ; SQLite restait limité aux 6 000 passages les plus récents
                engine='qdrant'
                for mid,source_id,chunk_no,score in hits:
                    if score<floor:continue
                    row=self.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? AND source_id=? AND chunk_no=?',(mid,source_id,chunk_no)).fetchone()
                    if row:
                        key=(row[0],row[1],row[6]);rows[key]=row;semantic.append(key);semantic_scanned+=1
            else:
                model=self.modele_embeddings();found=[];q=norme(q)
                # Recent chunks are a bounded semantic complement. Lexical search
                # above remains complete over every indexed chunk.
                for row in self.db.execute('''SELECT c.*,e.vector FROM knowledge_chunks c
                  JOIN knowledge_embeddings e ON e.matter=c.matter AND e.source_id=c.source_id
                  AND e.chunk_no=c.chunk_no WHERE e.model=?
                  ORDER BY c.indexed_at DESC LIMIT 6000''',(model,)):
                    semantic_scanned+=1;score=max(0,ressemblance(q,lire_vecteur(row[-1])))
                    if score<floor:continue
                    key=(row[0],row[1],row[6]);rows[key]=row[:-1];found.append((score,key))
                semantic=[k for _,k in sorted(found,key=lambda x:-x[0])]
        formes,_=self._formes132(None,terms,rows)
        scores=fuse(lexical,semantic,formes)
        if weights is not None:   # 5.6.83 : dossier actif et pièce récente d'abord, à pertinence comparable ; aucun dossier exclu
            from .acces5683 import freshness
            scores={k:v*(weights or {}).get(rows[k][0],1.0)*freshness(rows[k][4],recent) for k,v in scores.items()}
        selected=[];per_matter={};per_source={}
        from .membres5650 import viewer_hidden
        hidden5650=viewer_hidden()
        # 5.6.83 : à score égal, la pièce la plus récente passe d'abord (l'ordre croissant faisait remonter les plus anciennes)
        for key in sorted(scores,key=lambda k:(-scores[k],_descending(rows[k][4]),k[2])):
            row=rows[key];mid=row[0];source=row[1]
            if mid in hidden5650:continue   # 5.6.50 : dossier réservé à d'autres membres
            if per_matter.get(mid,0)>=4 or per_source.get((mid,source),0)>=2:continue
            per_matter[mid]=per_matter.get(mid,0)+1
            per_source[(mid,source)]=per_source.get((mid,source),0)+1
            selected.append({'id':'cabinet-'+digest(mid+'|'+source+'|'+str(row[6]))[:20],
                'matter':mid,'source_id':source,'path':row[2],'modified':row[4],
                'kind':row[5],'excerpt':row[7][:5000],'score':round(scores[key],4),
                'partial':True})
            if len(selected)>=limit:break
        total=self.db.execute('SELECT COUNT(*) FROM knowledge_chunks').fetchone()[0]
        return selected,{'indexed_chunks':total,'lexical_candidates':lexical_count,
            'semantic_chunks_scanned':semantic_scanned,'semantic_cap':0 if engine=='qdrant' else 6000,'vector_engine':engine,
            'not_exhaustive':True,'semantic_error':semantic_error,
            'retrieval':'hybrid_fts_embeddings' if self.rag.get('enabled') else 'fts'}

    def match_evidence(self,sender):
        """Return non-content signals only; no cross-matter excerpt leaves this index."""
        sender=sender.lower();found={}
        if not sender or '@' not in sender:return found
        for mid, in self.db.execute('''SELECT DISTINCT matter FROM docs
          WHERE error='' AND instr(lower(text),?)>0 LIMIT 50''',(sender,)):
            found.setdefault(mid,[]).append({'signal':'adresse_dans_document','weight':10,'value':sender})
        for mid,meta,modified in self.db.execute("SELECT matter,meta,modified FROM knowledge_chunks WHERE chunk_no=0 AND kind IN ('email_received','email_history')"):
            try:data=json.loads(meta)
            except (ValueError,TypeError):continue
            if data.get('sender','').lower()==sender:
                found.setdefault(mid,[]).append({'signal':'correspondant_dans_historique','weight':18,'value':sender})
                try:
                    stamp=datetime.fromisoformat(modified)
                    if (datetime.now(timezone.utc)-stamp.astimezone(timezone.utc)).days<=120:
                        found[mid].append({'signal':'echange_recent','weight':5,'value':modified})
                except (ValueError,TypeError):pass
        return found


def passages_sans_empreinte(state_dir,model):
    """5.6.118 : passages de l'index du cabinet encore sans vecteur pour ``model`` (avancement du recalcul affiché dans Paramètres › IA).
    Lecture seule (base ouverte en ``mode=ro``), aucun appel réseau ; None si l'index est illisible."""
    path=Path(str(state_dir or ''))/'documents.sqlite3'
    if not state_dir or not path.is_file():return 0 if state_dir else None
    try:
        db=sqlite3.connect('file:%s?mode=ro'%path.as_posix(),uri=True,timeout=5)
        try:
            return db.execute('''SELECT COUNT(*) FROM knowledge_chunks c WHERE NOT EXISTS (SELECT 1 FROM knowledge_embeddings e
              WHERE e.matter=c.matter AND e.source_id=c.source_id AND e.chunk_no=c.chunk_no AND e.model=?)''',(str(model),)).fetchone()[0]
        finally:db.close()
    except sqlite3.Error:return None

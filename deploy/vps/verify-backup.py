#!/usr/bin/env python3
"""Vérifie les SQLite réellement extraites du snapshot. N'effectue aucune restauration."""
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import sys
import tarfile
import tempfile


def verify(filename, require_desk=True):
    databases=[];conduites=[];copies={};discussions=[];copies_discussions={}
    with tempfile.TemporaryDirectory(prefix='axiorhub-backup-check-') as temp, tarfile.open(filename,'r:gz') as tar:
        members={m.name:m for m in tar.getmembers()}
        for name,m in members.items():
            p=PurePosixPath(name)
            if p.is_absolute() or '..' in p.parts:raise ValueError('chemin_archive_invalide')
            if not m.isfile() or not name.endswith(('.sqlite3','.sqlite','.db')):continue
            source=tar.extractfile(m)
            if source.read(16)!=b'SQLite format 3\x00':continue
            source.seek(0)
            dest=Path(temp)/name;dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open('wb') as stream:shutil.copyfileobj(source,stream)
            for suffix in ('-wal','-shm'):
                side=members.get(name+suffix)
                if side:
                    if not side.isfile():raise ValueError('journal_sqlite_invalide')
                    with (Path(str(dest)+suffix)).open('wb') as stream:shutil.copyfileobj(tar.extractfile(side),stream)   # lot R : hors service (journal extrait d'une archive vers un dossier temporaire)
            db=sqlite3.connect('file:'+str(dest)+'?mode=ro',uri=True,timeout=5)
            try:
                check=[r[0] for r in db.execute('PRAGMA integrity_check')]
                if check!=['ok']:raise ValueError('sqlite_archive_non_integre')
                tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
                counts={name:db.execute('SELECT COUNT(*) FROM "'+name.replace('"','""')+'"').fetchone()[0]
                        for name in ('missions_v567','jobs','users','settings') if name in tables}
                databases.append({'path':name,'integrity':'ok','rows':counts})
                if p.name=='desk.sqlite3' and 'settings' in tables:   # 5.6.134 : conduite tenue par PostgreSQL ?
                    row=db.execute("SELECT value FROM settings WHERE key='base134:choix'").fetchone()
                    choix=json.loads(row[0]) if row else {}
                    if choix.get('moteur')=='postgresql' and choix.get('etat')=='actif':conduites.append(str(p.parent))
                    row=db.execute("SELECT value FROM settings WHERE key='base134:fils'").fetchone()   # discussions avec l'IA tenues par PostgreSQL ?
                    if row and (json.loads(row[0]) or {}).get('moteur')=='postgresql':discussions.append(str(p.parent))
                if p.name=='conduite134-copie.sqlite3' and 'az134_schema' in tables:
                    row=db.execute("SELECT valeur FROM az134_schema WHERE cle='copie_du'").fetchone()
                    copies[str(p.parent)]={'copie_du':row[0] if row else '','plans':db.execute('SELECT COUNT(*) FROM az134_plan').fetchone()[0]}
                if p.name=='discussions134-copie.sqlite3' and 'az134_schema' in tables:
                    row=db.execute("SELECT valeur FROM az134_schema WHERE cle='copie_du'").fetchone()
                    copies_discussions[str(p.parent)]={'copie_du':row[0] if row else '','discussions':db.execute('SELECT COUNT(*) FROM assistant_threads').fetchone()[0]}
            finally:db.close()
    if require_desk and not any(x['path'].endswith('/desk.sqlite3') for x in databases):
        raise ValueError('snapshot_sans_base_axiorhub')
    if any(not copies.get(x,{}).get('copie_du') for x in conduites):   # PostgreSQL choisi : sans sa copie, les plans manqueraient à la restauration
        raise ValueError('snapshot_sans_copie_de_la_conduite')
    if any(not copies_discussions.get(x,{}).get('copie_du') for x in discussions):
        raise ValueError('snapshot_sans_copie_des_discussions')
    return {'ok':True,'sqlite_read_from_archive':databases,'conduite_postgresql':[copies[x] for x in conduites],'discussions_postgresql':[copies_discussions[x] for x in discussions],'live_services_tested':False,
            'secrets_key_restore_not_executed':True}


if __name__=='__main__':
    try:print(json.dumps(verify(sys.argv[1]),ensure_ascii=False,indent=2))
    except (OSError,ValueError,sqlite3.Error,tarfile.TarError,IndexError) as error:
        print(json.dumps({'ok':False,'error':str(error)}));sys.exit(1)

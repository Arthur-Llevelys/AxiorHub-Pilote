#!/usr/bin/env python3
"""5.6.134 (chantier PG) : les discussions sont-elles vraiment plus rapides dans PostgreSQL ? Mêmes gestes, mêmes données fictives, dans les deux bases.

2 000 discussions et 40 000 messages inventés, dans un dossier temporaire. Aucun modèle, aucun courriel, aucun réseau sauf le serveur donné.
Sans serveur, seule la base intégrée est mesurée, et le résultat le dit.

    AXIORHUB_PG_ESSAI=hote:port:base:utilisateur:mot_de_passe python scripts/mesure-discussions134.py [--discussions 2000] [--messages 40000] [--fois 10] [--sortie mesure.json]
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import statistics
import sys
import time

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / 'tests')]
MOTS = ('bail', 'clause', 'résiliation', 'préavis', 'loyer', 'audience', 'conclusions', 'pièce', 'délai', 'créance', 'indemnité', 'contrat', 'expertise', 'assignation', 'protocole',
        'salarié', 'associé', 'cession', 'garantie', 'prescription', 'tribunal', 'appel', 'provision', 'intérêts', 'notification', 'mandataire', 'locataire', 'bailleur')
GESTES = (('liste', 'Ouvrir la liste des discussions'), ('fil', 'Ouvrir une discussion'), ('mot', 'Chercher un mot rare'), ('courant', 'Chercher un mot courant'),
          ('morceau', 'Chercher un morceau de mot'), ('absent', 'Chercher un mot absent'), ('echange', 'Enregistrer une question et sa réponse'))


def semer(desk, qui, discussions, messages):
    """Tailles réalistes : questions courtes, réponses d'une à deux pages. Suite tirée au sort, toujours la même."""
    hasard, debut = random.Random(134), datetime(2026, 1, 1, tzinfo=timezone.utc)
    phrase = lambda n: ' '.join(hasard.choice(MOTS) for _ in range(n))   # noqa: E731
    fils, lignes = [], []
    for i in range(discussions):
        quand = (debut + timedelta(minutes=30 * i)).isoformat()
        fils.append(('%032x' % (i + 1), 'cabinet', '', '', phrase(6).capitalize(), quand, quand))
    for i in range(messages):
        f = fils[i * discussions // messages]
        lignes.append((f[0], 'user' if i % 2 == 0 else 'assistant', phrase(20 if i % 2 == 0 else 300) + (' zorval%d' % i if i % 997 == 0 else ''), 'done', '[]', f[5], f[5]))
    desk.db.executemany('INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES(?,?,?,?,?,?,?)', fils)
    desk.db.executemany('INSERT INTO assistant_thread_owners109(thread_id,cabinet_id,owner_id,revision) VALUES(?,?,?,1)', [(f[0], 'cabinet', qui[0]) for f in fils])
    desk.db.executemany('INSERT INTO assistant_messages(thread_id,role,content,status,sources,created,updated) VALUES(?,?,?,?,?,?,?)', lignes)
    desk.db.commit()
    return [f[0] for f in fils]


def mesurer(base, ids, fois, rares):
    from agent import fils134 as F, historique56109 as H
    d, qui, hasard = base.d, base.qui, random.Random(5)

    def echange(n):
        r = base.demander(qui, 'Que prévoit la clause %d du bail ?' % n, 'DOS-001')
        F.ajouter_reponse(F.fils(d), r['message_id'], 1, 'thread_id,role,content,status,sources,job_id,created,updated',
                          (r['thread_id'], 'assistant', 'Réponse fictive. ' * 60, 'done', '[]', r['job_id'], d.now(), d.now()))
        F.valider(d)
        d.db.execute("UPDATE jobs SET status='done' WHERE id=?", (r['job_id'],))
        d.db.commit()

    gestes = {'liste': lambda n: H.fils(d, qui, limite=30)['items'], 'fil': lambda n: H.messages(d, qui, hasard.choice(ids))['items'],
              'mot': lambda n: H.recherche(d, qui, 'zorval%d' % (997 * (n % rares + 1)))['items'], 'courant': lambda n: H.recherche(d, qui, 'clause')['items'],
              'morceau': lambda n: H.recherche(d, qui, 'orval%d' % (997 * (n % rares + 1)))['items'], 'absent': lambda n: H.recherche(d, qui, 'introuvable')['items'] == [],
              'echange': lambda n: echange(n) is None}
    out = {}
    for nom, geste in gestes.items():
        durees = []
        with base.requete(qui):
            geste(0)                                     # premier appel : tables et liaison déjà prêtes ensuite, comme dans un cabinet au travail
        for n in range(fois):
            if nom == 'echange':
                debut = time.perf_counter()
                vu = geste(n)
            else:
                with base.requete(qui):
                    debut = time.perf_counter()
                    vu = geste(n)
            durees.append((time.perf_counter() - debut) * 1000)
            if not vu:
                raise SystemExit('Geste sans résultat : %s' % nom)
        durees.sort()
        out[nom] = {'mediane_ms': round(statistics.median(durees), 1), 'lent_ms': round(durees[min(len(durees) - 1, int(len(durees) * .95))], 1)}
    return out


def verdict(sqlite, pg):
    """Ce que disent les chiffres, et rien de plus : un écart de moins de 20 % ou de moins de 2 ms ne se voit pas."""
    out = {}
    for nom, _ in GESTES:
        a, b = sqlite[nom]['mediane_ms'], pg[nom]['mediane_ms']
        out[nom] = 'pareil' if abs(a - b) < 2 or max(a, b) < 1.2 * min(a, b) else 'PostgreSQL plus rapide' if b < a else 'PostgreSQL plus lent'
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--discussions', type=int, default=2000)
    a.add_argument('--messages', type=int, default=40000)
    a.add_argument('--fois', type=int, default=10)
    a.add_argument('--sortie', default='')
    x = a.parse_args()
    import test_v56109_historique as t109
    import faux_pg134 as FP
    from agent import fils134 as F, historique56109 as H, migration_fils134 as MF

    class Banc(t109.Base):
        qui = t109.DURAND

        def runTest(self):
            pass

    depart, banc = time.perf_counter(), Banc()
    out = {'discussions': x.discussions, 'messages': x.messages, 'fois': x.fois}
    try:
        banc.setUp()
        d = banc.d
        H.ensure_schema(d)
        ids = semer(d, banc.qui, x.discussions, x.messages)
        rares = max(1, (x.messages - 1) // 997)
        out['integree'] = mesurer(banc, ids, x.fois, rares)
        if os.environ.get('AXIORHUB_PG_ESSAI'):
            FP.choisir(d, discussions=False)
            debut = time.perf_counter()
            MF.vers_postgresql(d)
            out['changement_s'] = round(time.perf_counter() - debut, 1)
            try:
                db = F.fils(d)
                db.pg_sql('ANALYZE dis134_fil')
                db.pg_sql('ANALYZE dis134_message')      # ce que PostgreSQL fait de lui-même dans la minute qui suit
                out['serveur'] = db.pg_sql("SELECT current_setting('server_version') AS v").fetchone()[0]
                out['postgresql'] = mesurer(banc, ids, x.fois, rares)
                out['verdict'] = verdict(out['integree'], out['postgresql'])
            finally:
                for t in F.TABLES:                       # les seules lignes de ce cabinet inventé
                    F.fils(d).execute('DELETE FROM %s' % t)
                F.valider(d)
    finally:
        F.fermer()
        banc.doCleanups()
    out['duree_s'] = round(time.perf_counter() - depart, 1)
    print('%d discussions, %d messages, %d essais par geste. Temps médian, puis temps des plus lents.' % (x.discussions, x.messages, x.fois))
    for nom, titre in GESTES:
        ligne = '%-42s base intégrée %7.1f ms (%.1f)' % (titre, out['integree'][nom]['mediane_ms'], out['integree'][nom]['lent_ms'])
        if 'postgresql' in out:
            ligne += '   PostgreSQL %7.1f ms (%.1f)   %s' % (out['postgresql'][nom]['mediane_ms'], out['postgresql'][nom]['lent_ms'], out['verdict'][nom])
        print(ligne)
    print('PostgreSQL %s. Changement de base : %s s.' % (out['serveur'], out['changement_s']) if 'postgresql' in out
          else 'PostgreSQL non mesuré : aucun serveur donné (AXIORHUB_PG_ESSAI). Rien ne permet encore de dire qu’il est plus rapide.')
    print('Durée totale : %s s.' % out['duree_s'])
    if x.sortie:
        Path(x.sortie).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()

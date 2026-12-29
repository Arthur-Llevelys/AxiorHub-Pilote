#!/usr/bin/env python3
"""5.6.134 : essai d'INSTALLATION du poste Windows, sur la machine d'essai de GitHub ou ici, sans toucher à une installation réelle.

  python scripts/essai-installation-windows.py --setup AxiorHub-Pilote-Setup-X.exe [--avant AxiorHub-Pilote-Setup-Y.exe] [--complet]
                                               [--postgresql hote:port:utilisateur]   (mot de passe dans AXIORHUB_ESSAI_PG_MDP)

Tout se passe dans un dossier jetable : emplacements redirigés (``AXIORHUB_WIN_*``), ni raccourci, ni registre, ports libres. L'application est
lancée avec un PATH réduit à Windows et sans variable Python : elle ne peut pas se servir d'un Python installé sur la machine.
1. avec ``--avant`` : la version précédente est installée, démarrée, et reçoit des données témoins ;
2. la nouvelle version est installée par-dessus, démarrée, arrêtée ; données témoins, configuration et base sont comparées ;
3. les composants embarqués sont chargés pour de vrai (``--complet`` : lecture des scans et dictée exigées)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PREFIXE = '/agent-courriel/'
OBLIGATOIRES = ('postgresql', 'voix', 'moteur_voix', 'archives', 'pdf', 'horodatage', 'chiffrement')
PAQUET_COMPLET = ('lecture_scans', 'pages_pdf', 'dictee')


def environnement(travail):
    systeme = os.environ.get('SystemRoot', r'C:\Windows')
    garde = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'VIRTUAL', 'CONDA', 'AXIORHUB', 'PIP', 'OLLAMA')) and k.upper() != 'PATH'}
    return {**garde, 'PATH': ';'.join((systeme + r'\System32', systeme, systeme + r'\System32\WindowsPowerShell\v1.0')),
            'AXIORHUB_WIN_LOCALAPPDATA': str(travail / 'local'), 'AXIORHUB_WIN_RACINE': str(travail / 'programme'),
            'AXIORHUB_WIN_MENU': str(travail / 'menu'), 'AXIORHUB_WIN_BUREAU': str(travail / 'bureau'), 'AXIORHUB_WIN_DEMARRAGE': str(travail / 'demarrage')}


def installer(setup, travail, env):
    debut = time.monotonic()
    r = subprocess.run([str(setup), '--silencieux', '--racine', str(travail / 'programme'), '--sans-raccourcis', '--sans-registre', '--sans-bureau'],
                       env=env, timeout=600, stdin=subprocess.DEVNULL)
    apps = sorted((travail / 'programme').glob('app-*'))
    if r.returncode != 0 or len(apps) != 1:
        raise SystemExit('ÉCHEC : installation (code %s, dossiers %s)' % (r.returncode, [a.name for a in apps]))
    print('Installée : %s (%d Mo, %d s)' % (apps[0].name, sum(f.stat().st_size for f in apps[0].rglob('*') if f.is_file()) >> 20, time.monotonic() - debut), flush=True)
    return apps[0]


def port_libre():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def sonde(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, PREFIXE), timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as ex:
        return ex.code
    except (urllib.error.URLError, OSError):
        return None


def demarrer_et_arreter(app, perso, env, delai=180):
    port = port_libre()
    base = [str(app / 'AxiorHub Pilote.exe'), '--home', str(perso), '--port', str(port)]
    p = subprocess.Popen(base + ['--no-window'], env=env, cwd=str(app), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    code, debut = None, time.monotonic()
    try:
        while time.monotonic() - debut < delai and code not in (200, 401) and p.poll() is None:
            time.sleep(1)
            code = sonde(port)
        print('%s : interface HTTP %s en %d s' % (app.name, code, time.monotonic() - debut), flush=True)
        time.sleep(5)                                         # les services finissent de préparer la base
        subprocess.run(base + ['--stop'], env=env, cwd=str(app), timeout=90, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.wait(60)
        except subprocess.TimeoutExpired:
            pass
    finally:
        if p.poll() is None:
            subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if code not in (200, 401):
        for f in sorted(perso.rglob('*.log')):
            print('--- %s\n%s' % (f.name, f.read_text(encoding='utf-8', errors='replace')[-2500:]))
        raise SystemExit('ÉCHEC : %s ne répond pas' % app.name)


def bases(perso):
    return sorted(f for f in perso.rglob('*.sqlite3') if f.name == 'desk.sqlite3')


def deposer_temoins(perso):
    base = bases(perso)
    if not base:
        raise SystemExit('ÉCHEC : la version précédente n’a pas créé sa base')
    with sqlite3.connect(str(base[0])) as cn:
        cn.execute('CREATE TABLE essai_mise_a_jour(id INTEGER PRIMARY KEY, texte TEXT)')
        cn.executemany('INSERT INTO essai_mise_a_jour(texte) VALUES(?)', [('Pièce fictive n° %d — été' % i,) for i in range(500)])
        tables = {t: cn.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] for (t,) in cn.execute("SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchall()}
    cn.close()
    fichier = base[0].parent / 'piece-temoin.txt'
    fichier.write_text('Pièce fictive gardée pendant la mise à jour.', encoding='utf-8')   # garde56109 : base exclue (application arrêtée, dossier jetable)
    conf = next(iter(sorted(perso.rglob('config.json'))), None)
    return {'base': base[0], 'tables': tables, 'fichier': fichier, 'conf': conf, 'cles': json.loads(conf.read_text(encoding='utf-8')) if conf else {}}


def controler_temoins(t):
    erreurs = []
    with sqlite3.connect(str(t['base'])) as cn:
        if cn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            erreurs.append('base abîmée')
        if cn.execute("SELECT COUNT(*),MAX(texte) FROM essai_mise_a_jour WHERE texte LIKE 'Pièce fictive%été'").fetchone()[0] != 500:
            erreurs.append('lignes témoins perdues')
        apres = {n for (n,) in cn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cn.close()
    perdues = sorted(set(t['tables']) - apres)
    if perdues:
        erreurs.append('tables disparues : ' + ', '.join(perdues))
    if not t['fichier'].is_file():
        erreurs.append('fichier témoin perdu')
    if t['conf'] is not None:
        conf = json.loads(t['conf'].read_text(encoding='utf-8'))
        perdues = sorted(set(t['cles']) - set(conf))
        if perdues:
            erreurs.append('réglages disparus : ' + ', '.join(perdues))
    if erreurs:
        raise SystemExit('ÉCHEC : mise à jour : ' + ' ; '.join(erreurs))
    print('Mise à jour : base intègre, %d tables, 500 lignes témoins, fichier et réglages gardés.' % len(apres), flush=True)


def composants(app, env, complet, pg):
    cmd = [str(app / 'axiorhub-service.exe'), 'manage.py', 'composants']
    entree = b''
    if pg:
        hote, port, utilisateur = pg.split(':')
        cmd.append('--postgresql')
        entree = json.dumps({'hote': hote, 'port': port, 'utilisateur': utilisateur, 'mot_de_passe': os.environ.get('AXIORHUB_ESSAI_PG_MDP', '')}).encode('utf-8')
    r = subprocess.run(cmd, env=env, cwd=str(app), input=entree, capture_output=True, timeout=180)
    try:
        vus = json.loads(r.stdout.decode('utf-8'))
    except ValueError:
        raise SystemExit('ÉCHEC : relevé des composants illisible (code %s) : %s' % (r.returncode, r.stderr.decode('utf-8', 'replace')[-1500:])) from None
    for k, v in vus.items():
        print('  %-18s %-3s %s' % (k, 'oui' if v['ok'] else 'NON', v['detail']))
    exiges = OBLIGATOIRES + (PAQUET_COMPLET if complet else ()) + (('serveur_postgresql',) if pg else ())
    manque = [k for k in exiges if not (vus.get(k) or {}).get('ok')]
    if manque:
        raise SystemExit('ÉCHEC : composants absents ou inutilisables : ' + ', '.join(manque))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('--setup', required=True, type=Path)
    a.add_argument('--avant', type=Path)
    a.add_argument('--complet', action='store_true')
    a.add_argument('--postgresql', default='')
    a = a.parse_args(argv)
    if sys.platform != 'win32':
        raise SystemExit('Essai possible seulement sous Windows.')
    travail = Path(tempfile.mkdtemp(prefix='axh-install-'))
    perso, env, temoins = travail / 'perso', environnement(travail), None
    perso.mkdir()
    try:
        if a.avant:
            demarrer_et_arreter(installer(a.avant.resolve(), travail, env), perso, env)
            temoins = deposer_temoins(perso)
        app = installer(a.setup.resolve(), travail, env)
        demarrer_et_arreter(app, perso, env)
        if temoins:
            controler_temoins(temoins)
        composants(app, env, a.complet, a.postgresql)
        print('Installation%s, démarrage, arrêt et composants : réussis.' % (', mise à jour' if temoins else ''))
    finally:
        shutil.rmtree('\\\\?\\' + str(travail), ignore_errors=True)      # dossier créé par cet essai
    return 0


if __name__ == '__main__':
    sys.exit(main())

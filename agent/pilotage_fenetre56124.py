"""5.6.124 (lot 2) : panneau natif du pilotage de l'ordinateur, lancé par ``pilotage56124.ouvrir`` (exécutable de service du poste).

Désigner la cible : la personne place la fenêtre voulue au premier plan, clique « Désigner (3 s) », choisit un contrôle dans la liste
(boutons de navigation reconnus, champs vides) ; puis le panneau de la 5.6.123 (une cible, un geste, une confirmation). Les réglages et
l'arrêt d'urgence sont relus dans la base du poste à chaque geste et toutes les 500 ms : un arrêt ferme le panneau.
Script lancé par chemin (``runpy``) : imports absolus seulement.
"""
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))


def main():
    import tkinter as tk
    from tkinter import ttk
    from agent import panneau56123, pilotage56124 as P, poste56123
    from agent.common import Stop, load_config
    from agent.desk import Desk

    personne = os.environ.get('AXIORHUB_PILOTAGE_PERSONNE', '')
    desk = Desk(load_config(os.environ['AXIORHUB_PILOTAGE_CONFIG']))

    def actif():
        return P.actif(desk, personne)

    racine = tk.Tk()
    racine.title('AxiorHub · Pilotage de l’ordinateur')
    racine.minsize(560, 300)
    cadre = ttk.Frame(racine, padding=18)
    cadre.pack(fill='both', expand=True)
    etat = tk.StringVar(master=racine, value='Mettez la fenêtre à piloter au premier plan, puis cliquez « Désigner (3 s) ».')
    ttk.Label(cadre, text='Désigner la cible', font=('Arial', 14, 'bold')).pack(anchor='w')
    ttk.Label(cadre, textvariable=etat, wraplength=520, justify='left').pack(anchor='w', pady=8)
    liste = tk.Listbox(cadre, height=8, width=70)
    liste.pack(fill='both', expand=True)
    trouvees = []
    dossier = Path(desk.c['state_dir']) / 'pilotage124'
    dossier.mkdir(parents=True, exist_ok=True)
    journal = poste56123.journal_local(dossier / 'journal.jsonl')

    def designer():
        etat.set('Dans 3 secondes : la fenêtre au premier plan est lue (sans image, sans saisie).')
        racine.after(3000, lire)

    def lire():
        if not actif():
            racine.destroy()
            return
        try:
            if P.systeme() != 'windows':
                raise Stop('pilotage124_systeme_a_qualifier')
            trouvees[:] = P.cibles_windows()
        except Stop as ex:
            etat.set({'poste_accessibilite_absente': 'Composant d’accessibilité absent de cette installation.',
                      'pilotage124_systeme_a_qualifier': 'Sur ce système, la désignation de la cible sera qualifiée lors des essais réels.'}
                     .get(str(ex), str(ex)))
            return
        except Exception:   # noqa: BLE001
            etat.set('La fenêtre au premier plan n’a pas pu être lue.')
            return
        liste.delete(0, 'end')
        for libelle, _c in trouvees:
            liste.insert('end', libelle)
        etat.set('%d contrôle(s) utilisable(s). Choisissez-en un, puis « Ouvrir le panneau ».' % len(trouvees) if trouvees else
                 'Aucun contrôle utilisable dans cette fenêtre (boutons Suivant / Précédent / Agrandir / Réduire, champs vides).')

    def panneau():
        choix = liste.curselection()
        if not choix or not actif():
            return
        _libelle, cible = trouvees[choix[0]]
        adaptateur = poste56123.WindowsUIA()
        panneau56123.ouvrir(racine, adaptateur, cible, P.capacites(cible.role), journal, actif, config=desk.c)

    boutons = ttk.Frame(cadre)
    boutons.pack(fill='x', pady=8)
    ttk.Button(boutons, text='Désigner (3 s)', command=designer).pack(side='left')
    ttk.Button(boutons, text='Ouvrir le panneau', command=panneau).pack(side='left')
    tk.Button(boutons, text='ARRÊTER', command=racine.destroy, bg='#a02228', fg='white').pack(side='right')
    racine.bind('<Escape>', lambda *_: racine.destroy())

    def surveiller():
        if not actif():                     # arrêt d'urgence ou réglage retiré : tout se ferme
            racine.destroy()
            return
        racine.after(500, surveiller)

    racine.after(500, surveiller)
    racine.mainloop()


if __name__ == '__main__':
    main()

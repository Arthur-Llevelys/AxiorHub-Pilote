"""5.6.117 (lot M) : fenêtres d'installation et de désinstallation de l'application macOS (Tk, livré avec le Python embarqué).

Pas d'installateur séparé sous macOS : l'image disque contient l'application. Si elle est ouverte directement depuis l'image disque
(ou depuis l'emplacement isolé où macOS lance une application téléchargée), cette fenêtre propose de la copier dans Applications,
de lancer les services à l'ouverture de session (LaunchAgent) et de l'ouvrir. Désinstallation : confirmation, choix de conserver les
données (par défaut), tout ce qui est retiré va à la Corbeille.

Ligne de commande (essais, déploiement) : ``python -m macos.installateur --silencieux [--demarrage] [--cible DOSSIER]``.
"""
import argparse
import sys

from macos import deploiement


def installer_silencieux(demarrage=False, cible=None, runner=None):
    final = deploiement.installer(cible=cible, runner=runner)
    message = ''
    if demarrage:
        message = deploiement.activer_demarrage(final, runner=runner)['message']
    return {'application': str(final), 'demarrage': bool(demarrage), 'message': message}


def fenetre_installation():
    """Rend 0 si l'application a été installée puis rouverte depuis Applications (ce processus s'arrête), None pour continuer
    sans installer (ouverture depuis l'image disque) ou si Tk est indisponible."""
    try:
        import tkinter
        from tkinter import messagebox, ttk
        root = tkinter.Tk()
    except Exception:   # noqa: BLE001 — pas de session graphique ou Tk absent : on continue sans installer
        return None
    cible = deploiement.cible_installation()
    resultat = {'code': None}
    root.title('Installer AxiorHub Pilote')
    root.resizable(False, False)
    cadre = ttk.Frame(root, padding=18)
    cadre.grid()
    ttk.Label(cadre, text='AxiorHub Pilote', font=('Helvetica', 16, 'bold')).grid(sticky='w')
    ttk.Label(cadre, wraplength=440, justify='left',
              text='L’agent de cabinet sur ce Mac : vos données restent sur votre ordinateur. AxiorHub Pilote va être copié dans '
                   + str(cible) + ', pour votre compte, sans mot de passe d’administrateur.').grid(sticky='w', pady=(6, 10))
    demarrage, ouvrir = tkinter.BooleanVar(value=False), tkinter.BooleanVar(value=True)
    ttk.Checkbutton(cadre, text='Lancer les services à l’ouverture de session (veille des courriels, tâches de l’agent)',
                    variable=demarrage).grid(sticky='w')
    ttk.Checkbutton(cadre, text='Ouvrir AxiorHub Pilote à la fin de l’installation', variable=ouvrir).grid(sticky='w')
    etat = ttk.Label(cadre, wraplength=440, text='Prérequis : Ollama pour l’intelligence artificielle locale (ou une adresse Ollama du cabinet).')
    etat.grid(sticky='w', pady=(10, 6))
    boutons = ttk.Frame(cadre)
    boutons.grid(sticky='e')

    def installer():
        bouton.state(['disabled'])
        etat.configure(text='Copie en cours…')
        root.update()
        try:
            fait = installer_silencieux(demarrage.get(), cible)
        except Exception as erreur:   # noqa: BLE001 — message lisible plutôt qu'une trace
            messagebox.showerror('AxiorHub Pilote', 'Installation interrompue : %s' % erreur, parent=root)
            bouton.state(['!disabled'])
            return
        if ouvrir.get():
            from agent import macos56117 as M
            M.lancer([M.OPEN, fait['application']])
        messagebox.showinfo('AxiorHub Pilote', 'AxiorHub Pilote est installé dans ' + str(cible) + '. Vous pouvez éjecter l’image disque.\n'
                            'Au premier lancement, Paramètres › Connexions vous guide en trois étapes.', parent=root)
        resultat['code'] = 0
        root.destroy()
    bouton = ttk.Button(boutons, text='Installer', command=installer)
    bouton.grid(row=0, column=0, padx=4)
    ttk.Button(boutons, text='Ouvrir sans installer', command=root.destroy).grid(row=0, column=1)
    root.mainloop()
    return resultat['code']


def fenetre_desinstallation():
    import tkinter
    from tkinter import messagebox
    fenetre = tkinter.Tk()
    fenetre.withdraw()
    if not messagebox.askyesno(deploiement.APP, 'Désinstaller AxiorHub Pilote de ce Mac ?\n\nLes services seront arrêtés et l’application '
                                                'mise à la Corbeille.', parent=fenetre):
        return 0
    purge = messagebox.askyesno(deploiement.APP, 'Mettre aussi vos données AxiorHub à la Corbeille (configuration, mémoire des dossiers, '
                                                 'journaux) ?\n\nChoisissez « Non » pour les conserver en vue d’une réinstallation. Vos '
                                                 'dossiers de travail et vos courriels ne sont jamais touchés.', default='no', parent=fenetre)
    deploiement.desinstaller(purge_data=purge)
    messagebox.showinfo(deploiement.APP, 'AxiorHub Pilote a été désinstallé.' + ('' if purge else '\nVos données restent dans '
                                                                                  + str(deploiement.dossiers()['base']) + '.'), parent=fenetre)
    fenetre.destroy()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Installation d’AxiorHub Pilote (macOS)')
    parser.add_argument('--silencieux', action='store_true')
    parser.add_argument('--demarrage', action='store_true')
    parser.add_argument('--cible', default=None)
    args = parser.parse_args(argv)
    if args.silencieux:
        print(installer_silencieux(args.demarrage, args.cible)['application'])
        return 0
    code = fenetre_installation()
    return 0 if code is None else code


if __name__ == '__main__':
    sys.exit(main())

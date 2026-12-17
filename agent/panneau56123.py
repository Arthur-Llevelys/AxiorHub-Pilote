"""Fenêtre locale facultative. python -m agent.panneau56123 lance une cible simulée uniquement.
L'hôte de confiance peut appeler ouvrir(...) avec son adaptateur, son journal privé et sa capture WAV.
"""

from threading import Thread
from queue import SimpleQueue
from . import poste56123 as poste, dictee56110
from .common import Stop, fold


def dicter(config, wav):
    """Utiliser uniquement le moteur local déjà installé, jamais de repli réseau."""
    if not dictee56110.active(config):
        raise Stop('dictee_locale_inactive')
    texte = dictee56110.transcrire(config, wav).strip()
    if not texte:
        raise Stop('dictee_vide')
    if fold(texte[:7]) == 'ecrire ':
        return 'Écrire ' + texte[7:]
    return texte.rstrip('.')


def ouvrir(
    parent,
    adaptateur,
    cible,
    capacites,
    journal,
    actif,
    *,
    modele_local=None,
    prise_wav=None,
    config=None,
    instruction_agent='',
):
    """Le texte de l'agent et celui de la voix n'ont aucun pouvoir de confirmation."""
    import tkinter as tk
    from tkinter import ttk

    fen = tk.Toplevel(parent)
    fen.title('AxiorHub · Pilotage supervisé')
    fen.minsize(580, 335)
    cadre = ttk.Frame(fen, padding=18)
    cadre.pack(fill='both', expand=True)
    consentement = tk.BooleanVar(master=fen, value=False)
    ordre = tk.StringVar(master=fen, value=instruction_agent)
    retour = tk.StringVar(master=fen, value='Aucun geste en cours.')
    origine = ['agent' if instruction_agent else 'clavier']
    file = SimpleQueue()
    session = [None]
    courant = [None]
    attente = [False]
    ttk.Label(
        cadre,
        text='Une cible, une action, une confirmation',
        font=('Arial', 14, 'bold'),
    ).pack(anchor='w')
    ttk.Label(
        cadre,
        text=' · '.join(
            [cible.application, cible.fenetre, cible.identifiant, cible.role]
        ),
        wraplength=550,
    ).pack(anchor='w', pady=6)
    ttk.Checkbutton(
        cadre,
        text='J’autorise cette cible pendant deux minutes au maximum',
        variable=consentement,
    ).pack(anchor='w')
    champ = ttk.Entry(cadre, textvariable=ordre, width=65)
    champ.pack(fill='x', pady=8)
    champ.bind('<KeyPress>', lambda e: origine.__setitem__(0, 'clavier'))
    boutons = ttk.Frame(cadre)
    boutons.pack(fill='x')
    ttk.Label(cadre, textvariable=retour, wraplength=550, justify='left').pack(
        anchor='w', pady=12
    )

    def travail(nom, fn, delai=0):
        if attente[0]:
            return
        attente[0] = True

        def fil():
            try:
                file.put((nom, fn(), True))
            except Exception:
                file.put((nom, None, False))

        def demarrer():
            if not consentement.get() or (session[0] and session[0].stop.is_set()):
                file.put((nom, None, False))
                return
            Thread(target=fil, daemon=True).start()

        fen.after(delai, demarrer)

    def etat():
        if not fen.winfo_exists():
            return
        while not file.empty():
            nom, r, ok = file.get()
            attente[0] = False
            if not consentement.get() or (session[0] and session[0].stop.is_set()):
                retour.set('Session interrompue. Vérifier tout geste déjà engagé.')
                continue
            if not ok:
                retour.set(
                    'Opération non confirmée. Vérifier la cible, la dictée et le journal avant toute reprise.'
                )
                courant[0] = None
            elif nom == 'voix':
                ordre.set(r)
                origine[0] = 'voix'
                retour.set('Relire la dictée avant de proposer le geste.')
            elif nom == 'proposer':
                g, j = r
                courant[0] = j
                retour.set(
                    f'Geste proposé · {g.verbe} sur {g.element}\n{g.texte}\nVérifier la cible avant confirmation.'
                )
            else:
                retour.set(
                    'Nouvelle observation disponible. Vérifier le résultat sur le poste.'
                )
            valider.config(state='normal' if courant[0] else 'disabled')
            champ.config(state='disabled' if courant[0] else 'normal')
        fen.after(75, etat)

    def autorise():
        return actif() and not retire.is_set()

    from threading import Event

    retire = Event()

    def proposer():
        if not consentement.get() or retire.is_set() or attente[0] or courant[0]:
            return
        if session[0] is None:
            session[0] = poste.Session(
                adaptateur, cible, capacites, journal, autorise, consentement=True
            )
        s = session[0]
        texte = ordre.get()
        source = origine[0]
        retour.set(
            'Revenir à la cible dans les trois secondes. Lecture de la cible désignée uniquement.'
        )
        travail(
            'proposer',
            lambda: s.proposer(texte, source, modele_local or poste.CommandeLocale()),
            3000,
        )

    def confirmer():
        if not courant[0] or attente[0] or not consentement.get():
            return
        jeton, courant[0] = courant[0], None
        valider.config(state='disabled')
        retour.set(
            'Revenir à la cible dans les trois secondes. Une vue différente annule le geste.'
        )
        travail('confirmer', lambda: session[0].confirmer(jeton, True), 3000)

    def arreter(*_):
        if retire.is_set():
            return
        retire.set()
        courant[0] = None
        valider.config(state='disabled')
        retour.set('Arrêt demandé. Vérifier toute action déjà engagée.')
        if session[0]:
            session[0].stop.set()
            Thread(target=session[0].arreter, daemon=True).start()

    def micro():
        if prise_wav and consentement.get() and not retire.is_set() and not courant[0]:
            travail('voix', lambda: dicter(config, prise_wav()))

    ttk.Button(
        boutons,
        text='Dicter',
        command=micro,
        state='normal' if prise_wav else 'disabled',
    ).pack(side='left')
    ttk.Button(boutons, text='Proposer', command=proposer).pack(side='left')
    valider = ttk.Button(
        boutons, text='Confirmer le geste', command=confirmer, state='disabled'
    )
    valider.pack(side='left')
    tk.Button(boutons, text='ARRÊTER', command=arreter, bg='#a02228', fg='white').pack(
        side='right'
    )
    consentement.trace_add(
        'write', lambda *_: None if consentement.get() else arreter()
    )
    fen.bind('<Escape>', arreter)

    def fermer():
        arreter()
        fen.destroy()

    fen.protocol('WM_DELETE_WINDOW', fermer)
    fen.after(75, etat)
    return fen


if __name__ == '__main__':
    import tkinter as tk

    class Demo:
        def __init__(self):
            self.num = 1

        def observer(self, c):
            return dict(page=self.num)

        def agir(self, c, g):
            if g.verbe == 'suivant':
                self.num += 1

        def stop(self):
            pass

    root = tk.Tk()
    root.withdraw()
    demo = Demo()
    panneau = ouvrir(
        root,
        demo,
        poste.Cible('Démonstration', 'Page simulée', 'Suivant', 'suivant'),
        {'suivant', 'lire'},
        lambda recu: print(recu, flush=True),
        lambda: True,
        instruction_agent='Page suivante',
    )

    def afficher():
        panneau.title(f'AxiorHub · Démonstration · Page simulée {demo.num}')
        panneau.after(200, afficher)

    afficher()
    root.wait_window(panneau)
    root.destroy()

"""5.6.115 (lot L2 « À relire et Courriels ») : parcours P115i à P115o du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données
fictives DURAND / MARTIN / DOS-001, aucun réseau, aucun modèle). La messagerie est la fausse messagerie IMAP du parcours P106r
(``parcours_p106r.preparer``, dans le processus du banc) ; l'envoi est activé avec un serveur SMTP fictif qui n'est jamais contacté : le banc
ne fait tourner aucun travailleur, donc aucun départ réel n'a lieu (et chaque parcours vérifie le journal des envois, vide).

- P115i (C4) : un brouillon de la messagerie qui contient encore « [[VARIANTE 1]] » est refusé dès « Envoyer… » (message en clair) ; rien
  n'entre dans la file d'envoi.
- P115j (D1) : « Envoyer… » depuis À relire, départ « Demain 9 h » : l'envoi est dans « Envois programmés » (Courriels), puis annulé.
- P115k (D2) : « Répondre plus tard » ouvre la réponse avec « Programmer l'envoi » coché et les horaires proposés ; rien ne part.
- P115l (E3) : À relire tient dans 1366 × 768 et 1920 × 1080 : la page ne défile pas, le pied d'actions est visible, trois actions
  principales et « Plus ».
- P115m (E3) : menu « Plus » au clavier (Entrée, flèches, Échap) ; « Reporter › Demain 9 h » choisi au clavier depuis le menu.
- P115n (D3) : « Relancer si pas de réponse… » sur un message envoyé : réglage manquant dit en clair, puis relance programmée.
- P115o (E3) : vue « À traiter avec le Pilote » de Courriels : défilement interne, la page ne défile pas à 1366 × 768.
"""
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _brouillon(objet, corps, mid):
    m = EmailMessage()
    m['From'] = 'Cabinet Valbrune <cabinet@example.test>'
    m['To'] = 'DURAND <durand@example.test>'
    m['Subject'] = objet
    m['Message-ID'] = mid
    m['Date'] = format_datetime(datetime.now(timezone.utc))
    m['X-AxiorHub-Origine'] = 'webmail5628'          # rédigé dans la messagerie : envoi permis sans dossier activé
    m.set_content(corps)
    return m.as_bytes(policy=policy.SMTP)   # en-têtes en ASCII (mots encodés), comme un vrai serveur


def _messagerie(banc, brouillons=()):
    """Fausse messagerie (P106r), envoi activé (SMTP fictif jamais contacté : aucun travailleur dans le banc), brouillons semés."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from parcours_p106r import preparer
    from agent import send490
    from agent.common import private_json
    banc.config['mail']['smtp'] = {'host': 'smtp.example.test', 'port': 587, 'security': 'starttls'}
    private_json(banc.config_path, banc.config)
    serveur = preparer(banc)
    for objet, corps, mid in brouillons:
        serveur.ajouter('Drafts', _brouillon(objet, corps, mid), {'\\Draft', '\\Seen'})
    with banc.desk() as d:
        send490.set_enabled(d, True, 'yes')
    return serveur


def _file_envois(banc):
    with banc.desk() as d:
        try:
            file = [dict(r) for r in d.db.execute('SELECT id,etat,genre FROM envoi_file56106')]
        except Exception:   # noqa: BLE001
            file = []
        try:
            journal = d.db.execute('SELECT COUNT(*) FROM send_log490').fetchone()[0]
        except Exception:   # noqa: BLE001
            journal = 0
    return file, journal


def _ouvrir_brouillon(s, objet):
    p = s.page
    s.aller('/a-relire?source=brouillon')
    ligne = p.locator('[data-ax100-lignes] li[data-review-id] a', has_text=objet).first
    ligne.wait_for(timeout=15000)
    ligne.click()
    p.wait_for_function("(o) => { const h = document.querySelector('[data-ax100-sujet]'); return h && h.textContent.includes(o); }", arg=objet, timeout=15000)
    p.locator('[data-u111-envoyer]').wait_for(state='visible', timeout=15000)


def p115i_variante_bloquee(banc, s):
    from parcours_p106r import restaurer
    _messagerie(banc, [('Réponse DOS-001 (fictif, variante)', 'Cher Confrère,\n\n[[VARIANTE 1]]\n\nBien à vous,', '<p115i@example.test>')])
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        _ouvrir_brouillon(s, 'variante')
        verifier(p.locator('[data-ax115-principales] [data-u111-envoyer]').count() == 1, '« Envoyer… » n’est pas une action principale')
        with p.expect_response(lambda r: '/api440/send/prepare' in r.url) as rep:
            p.locator('[data-u111-envoyer]').click()
        verifier(rep.value.status >= 400, 'aperçu d’envoi accepté malgré « [[VARIANTE 1]] » (HTTP %d)' % rep.value.status)
        annonce = p.locator('[data-u111-envoi-statut]')
        p.wait_for_function("() => /repère|variantes/.test(document.querySelector('[data-u111-envoi-statut]').textContent)", timeout=10000)
        verifier('[[…]]' in annonce.inner_text(), 'motif du refus non dit en clair : %r' % annonce.inner_text())
        verifier(p.locator('[data-u111-confirmer]').is_hidden(), 'le panneau de confirmation s’est ouvert')
        file, journal = _file_envois(banc)
        verifier(not file and journal == 0, 'un envoi est entré dans la file : %r / %d' % (file, journal))
        s.capture(Path(banc.sortie) / 'P115i-variante-bloquee.png')
        s.erreurs[:] = [x for x in s.erreurs if '400' not in x]      # refus attendu (HTTP 400) relevé par la console
        s.propre('P115i')
    finally:
        restaurer(banc)


def p115j_programmer_demain(banc, s):
    from parcours_p106r import restaurer
    _messagerie(banc, [('Convocation DOS-001 (fictif, à programmer)', 'Madame,\n\nVeuillez trouver la date du rendez-vous.\n\nBien à vous,', '<p115j@example.test>')])
    try:
        p = s.page
        p.on('dialog', lambda dialogue: dialogue.accept())
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        _ouvrir_brouillon(s, 'à programmer')
        with p.expect_response(lambda r: '/api440/send/prepare' in r.url) as rep:
            p.locator('[data-u111-envoyer]').click()
        # 5.6.122 (HV7) : « Veuillez trouver … » sans fichier joint = point à confirmer ; vérifier avant remise, puis l'aperçu se refait seul
        verifier(rep.value.status == 400 and rep.value.json().get('error') == 'controle_envoi_a_valider',
                 'aperçu d’envoi non retenu pour vérification (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]   # refus VOULU : contenu à vérifier avant l'envoi
        hote = p.locator('[data-ce122-hote] [data-ce122]')
        hote.locator('.ce122-constat').first.wait_for(timeout=15000)
        verifier('pièce jointe' in hote.inner_text(), 'pièce annoncée absente non signalée : %s' % hote.inner_text()[:300])
        for case in hote.locator('input[type=checkbox]').all():
            case.check()
        with p.expect_response(lambda r: '/api440/send/prepare' in r.url) as rep:
            hote.locator('[data-ce122-valider]').click()
        verifier(rep.value.ok, 'aperçu d’envoi refusé après vérification (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        p.locator('[data-u111-confirmer]').wait_for(state='visible', timeout=10000)
        choix = [x.get_attribute('data-u115-choix') for x in p.locator('[data-u115-quand] input[type=radio]').all()]
        verifier({'maintenant', 'heure', 'demain', 'date'} <= set(choix), 'horaires proposés incomplets : %r' % choix)
        verifier(p.locator('input[data-u115-choix="maintenant"]').is_checked(), '« Maintenant » n’est pas le choix par défaut')
        p.locator('label', has=p.locator('input[data-u115-choix="demain"]')).click()
        bouton = p.locator('[data-u111-confirmer-envoi]')
        verifier(bouton.inner_text().strip() == 'Programmer l’envoi', 'libellé de confirmation : %r' % bouton.inner_text())
        p.wait_for_function("() => !document.querySelector('[data-u111-confirmer-envoi]').disabled", timeout=10000)
        with p.expect_response(lambda r: '/m56106/envoi/confirmer' in r.url) as rep:
            bouton.click()
        verifier(rep.value.ok and rep.value.json().get('genre') == 'programme', 'mise en file refusée : %r' % rep.value.text()[:300])
        verifier('09 h 00' in rep.value.json().get('depart_libelle', ''), 'heure de départ inattendue : %r' % rep.value.json().get('depart_libelle'))
        p.wait_for_function("() => /programmé/.test(document.querySelector('[data-u111-envoi-statut]').textContent)", timeout=10000)
        file, journal = _file_envois(banc)
        verifier(len(file) == 1 and file[0]['etat'] == 'en_attente' and file[0]['genre'] == 'programme' and journal == 0, 'file : %r / %d' % (file, journal))
        s.capture(Path(banc.sortie) / 'P115j-programme.png')
        s.propre('P115j À relire')
        p.locator('[data-u115-envois]').click()
        _nav().attendre_calme(p)
        item = p.locator('#e106-liste .e106-item', has_text='à programmer')
        item.wait_for(timeout=15000)
        verifier('Départ prévu le' in item.inner_text() and '09 h 00' in item.inner_text(), 'trace dans « Envois programmés » : %r' % item.inner_text())
        with p.expect_response(lambda r: '/m56106/envoi/annuler' in r.url) as rep:
            item.locator('button', has_text='Annuler l’envoi').click()
        verifier(rep.value.ok, 'annulation refusée')
        file, journal = _file_envois(banc)
        verifier(file and file[0]['etat'] == 'annule' and journal == 0, 'après annulation : %r / %d' % (file, journal))
        s.propre('P115j Envois programmés')
    finally:
        restaurer(banc)


def p115k_repondre_plus_tard(banc, s):
    from parcours_p106r import restaurer
    _messagerie(banc)
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        s.aller('/courriels')
        p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000)
        p.locator('#bx5625-rows .ax-row[data-uid]').first.click()
        p.wait_for_selector('.bx5628-bar', timeout=15000)
        bouton = p.locator('.bx5628-bar button', has_text='Répondre plus tard')
        verifier(bouton.count() == 1, '« Répondre plus tard » absent de la barre du courriel')
        p.locator('.bx5628-bar [data-q116="repondre-menu"]').click()   # 5.6.116 (E1) : dans le menu « Répondre ▾ »
        bouton.click()
        p.wait_for_selector('form.bx5628-compose .e106-programmer:checked', timeout=15000)
        horaires = [x.inner_text().strip() for x in p.locator('form.bx5628-compose [data-e115-horaire]').all()]
        verifier('Demain 9 h' in horaires and 'Dans 1 h' in horaires, 'horaires proposés : %r' % horaires)
        verifier(p.evaluate("document.activeElement && document.activeElement.hasAttribute('data-e115-horaire')"), 'le focus n’est pas sur les horaires')
        p.locator('form.bx5628-compose [data-e115-horaire]', has_text='Demain 9 h').click()
        valeur = p.input_value('form.bx5628-compose .e106-quand')
        verifier(valeur.endswith('T09:00'), 'horaire non posé : %r' % valeur)
        file, journal = _file_envois(banc)
        verifier(not file and journal == 0, 'un envoi est parti ou attend sans confirmation : %r' % file)
        s.capture(Path(banc.sortie) / 'P115k-plus-tard.png')
        s.propre('P115k')
    finally:
        restaurer(banc)


MESURE = """() => { const b = document.querySelector('[data-ax100-actions]'); if (!b) return null; const r = b.getBoundingClientRect();
  const vis = x => x && !x.hidden && x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
  const p = document.querySelector('[data-ax115-principales]');
  const principales = p ? [...p.children].filter(vis).map(x => x.getAttribute('data-action') || (x.hasAttribute('data-u111-envoi') ? 'envoyer' : '?')) : [];
  return {haut: Math.round(r.top), bas: Math.round(r.bottom), h: innerHeight, defile: document.scrollingElement.scrollHeight - innerHeight,
          principales, plus: vis(document.querySelector('[data-ax115-plus-bouton]')),
          texte: Math.round(document.querySelector('[data-ax100-texte]').getBoundingClientRect().height)}; }"""


def p115l_un_ecran(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p100
    parcours_p100.semer_propositions(banc, 12)
    p = s.page
    s.connecter()
    out = {}
    for l, h in ((1366, 768), (1920, 1080)):
        p.set_viewport_size({'width': l, 'height': h})
        s.aller('/a-relire?source=proposition')
        p.locator('[data-ax100-lignes] li[data-review-id] a').nth(2).click()
        p.wait_for_function("() => { const t = document.querySelector('[data-ax100-texte]'); return t && t.value.length > 20 && !t.readOnly; }", timeout=10000)
        p.wait_for_timeout(300)
        m = out['%dx%d' % (l, h)] = p.evaluate(MESURE)
        print('    P115l %d × %d : %r' % (l, h, m))
        verifier(m['defile'] <= 1, '%d × %d : la page défile (%d px)' % (l, h, m['defile']))
        verifier(m['haut'] >= 0 and m['bas'] <= m['h'] + 1, '%d × %d : pied d’actions hors de la vue : %r' % (l, h, m))
        verifier(m['principales'] == ['retenir', 'enregistrer', 'ecarter'] and m['plus'], '%d × %d : actions principales : %r' % (l, h, m))
        verifier(m['texte'] >= 120, '%d × %d : texte du projet écrasé (%d px)' % (l, h, m['texte']))
        libelles = [p.locator('[data-ax115-principales] [data-action="%s"]' % a).inner_text().strip() for a in ('retenir', 'enregistrer', 'ecarter')]
        verifier(libelles == ['Valider', 'Modifier', 'Écarter'], 'libellés : %r' % libelles)
        s.capture(Path(banc.sortie) / ('P115l-a-relire-%d.png' % l))
    # « Modifier » place le curseur dans le texte ; la première frappe le change en « Enregistrer »
    p.locator('[data-ax115-principales] [data-action="enregistrer"]').click()
    verifier(p.evaluate("document.activeElement === document.querySelector('[data-ax100-texte]')"), '« Modifier » ne place pas le curseur dans le texte')
    p.keyboard.type(' Relu.')
    verifier(p.locator('[data-ax115-principales] [data-action="enregistrer"]').inner_text().strip() == 'Enregistrer', '« Modifier » n’est pas devenu « Enregistrer »')
    verifier(p.evaluate('document.scrollingElement.scrollTop') == 0, 'la page a défilé pendant la saisie')
    s.propre('P115l')


def p115m_plus_clavier(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p100
    parcours_p100.semer_propositions(banc, 4)
    p = s.page
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/a-relire?source=proposition')
    p.locator('[data-ax100-lignes] li[data-review-id] a').first.click()
    p.wait_for_function("() => { const b = document.querySelector('[data-ax115-plus-bouton]'); return b && !b.closest('[hidden]') && "
                        "document.querySelector('[data-ax100-lecteur]').getAttribute('data-id'); }", timeout=10000)
    ident = p.evaluate("document.querySelector('[data-ax100-lecteur]').getAttribute('data-id')")
    plus = p.locator('[data-ax115-plus-bouton]')
    plus.focus()
    p.keyboard.press('Enter')
    verifier(plus.get_attribute('aria-expanded') == 'true' and p.locator('[data-ax115-plus-menu]').is_visible(), 'le menu « Plus » ne s’ouvre pas au clavier')
    dans = "() => document.querySelector('[data-ax115-plus-menu]').contains(document.activeElement)"
    verifier(p.evaluate(dans), 'le focus n’entre pas dans le menu')
    actions = [x.get_attribute('data-action') for x in p.locator('[data-ax115-plus-menu] [data-action]').all() if x.is_visible()]
    verifier({'reporter', 'deposer'} <= set(actions), 'actions du menu « Plus » : %r' % actions)
    premier = p.evaluate("document.activeElement.textContent")
    p.keyboard.press('ArrowDown')
    verifier(p.evaluate(dans) and p.evaluate("document.activeElement.textContent") != premier, 'flèche bas sans effet dans le menu')
    p.keyboard.press('Escape')
    verifier(p.locator('[data-ax115-plus-menu]').is_hidden() and p.evaluate("document.activeElement && document.activeElement.hasAttribute('data-ax115-plus-bouton')"),
             'Échap ne referme pas le menu ou ne rend pas le focus à « Plus »')
    # Reporter › Demain 9 h, au clavier, depuis le menu
    p.keyboard.press('Enter')
    for _ in range(8):
        if p.evaluate("document.activeElement && document.activeElement.getAttribute('data-action')") == 'reporter':
            break
        p.keyboard.press('ArrowDown')
    verifier(p.evaluate("document.activeElement.getAttribute('data-action')") == 'reporter', '« Reporter » introuvable au clavier dans le menu')
    p.keyboard.press('Enter')
    p.wait_for_function("() => document.activeElement && document.activeElement.hasAttribute('data-report')", timeout=5000)
    while p.evaluate("document.activeElement.getAttribute('data-report')") != 'demain':
        p.keyboard.press('Tab')
    with p.expect_response(lambda r: '/m56100/relecture/' in r.url and r.request.method == 'POST') as rep:
        p.keyboard.press('Enter')
    verifier(rep.value.ok, 'report refusé (HTTP %d)' % rep.value.status)
    p.wait_for_function("(id) => !document.querySelector('[data-ax100-lignes] li[data-review-id=\"' + id + '\"]')", arg=ident, timeout=10000)
    verifier(p.locator('[data-ax115-plus-menu]').is_hidden(), 'le menu « Plus » reste ouvert après le choix')
    verifier(p.evaluate('document.scrollingElement.scrollTop') == 0, 'la page a défilé')
    s.capture(Path(banc.sortie) / 'P115m-plus-clavier.png')
    s.propre('P115m')


def p115n_relance(banc, s):
    from parcours_p106r import restaurer
    serveur = _messagerie(banc)
    m = EmailMessage()
    m['From'], m['To'] = 'Cabinet Valbrune <cabinet@example.test>', 'DURAND <durand@example.test>'
    m['Subject'], m['Message-ID'] = 'Pièces DOS-001 (fictif, envoyé)', '<p115n@example.test>'
    m['Date'] = format_datetime(datetime.now(timezone.utc) - timedelta(days=2))
    m.set_content('Madame,\n\nPourriez-vous nous transmettre les pièces ?\n\nBien à vous,')
    serveur.ajouter('Sent', m.as_bytes(policy=policy.SMTP), {'\\Seen'})
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        s.aller('/courriels')
        p.locator('.bx5625-folder[data-role="sent"]').first.click()
        ligne = p.locator('#bx5625-rows .ax-row[data-uid]', has_text='envoyé')
        ligne.first.wait_for(timeout=15000)
        ligne.first.click()
        p.wait_for_selector('.bx5628-bar', timeout=15000)
        bouton = p.locator('.bx5628-bar button', has_text='Relancer si pas de réponse')
        verifier(bouton.count() == 1, '« Relancer si pas de réponse… » absent sur un message envoyé')
        plus = p.locator('.bx5628-bar [data-q116="plus"]')   # 5.6.116 (E1) : la commande est dans le menu « Plus ▾ »
        plus.click()
        bouton.click()
        p.locator('.r115-impossible').first.wait_for(timeout=10000)
        texte = p.locator('.r115-relance').inner_text()
        verifier('suivi des réponses' in texte and 'Ouvrir le réglage' in texte, 'réglage manquant non dit en clair : %r' % texte)
        s.propre('P115n réglage manquant')
        with banc.desk() as d:
            d.setting('proactive568:profile:cabinet', {'enabled': True, 'roles': ['A1']})
        plus.click()
        bouton.click()      # referme
        plus.click()
        bouton.click()      # rouvre : état relu
        p.locator('.r115-relance input[type=date]').wait_for(timeout=10000)
        p.locator('.r115-relance button', has_text='Dans 1 semaine').click()
        with p.expect_response(lambda r: '/m56106/envoi/relance' in r.url and r.request.method == 'POST') as rep:
            p.locator('.r115-relance button', has_text='Programmer la relance').click()
        verifier(rep.value.ok and rep.value.json().get('etat') == 'programmee', 'relance refusée : %r' % rep.value.text()[:300])
        p.locator('.r115-relance', has_text='Relance prévue le').wait_for(timeout=10000)
        with banc.desk() as d:
            rows = [dict(r) for r in d.db.execute('SELECT etat, objet FROM relance56115')]
        verifier(rows == [{'etat': 'programmee', 'objet': 'Pièces DOS-001 (fictif, envoyé)'}], 'relance en base : %r' % rows)
        file, journal = _file_envois(banc)
        verifier(not file and journal == 0, 'un envoi a été créé : %r' % file)
        s.capture(Path(banc.sortie) / 'P115n-relance.png')
        s.propre('P115n')
    finally:
        restaurer(banc)


def p115o_assistee(banc, s):
    nav = _nav()
    nav._semer_courriels96(banc)
    p = s.page
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/courriels?vue=assistante')
    p.locator('.cx96-ligne').first.click()
    nav.attendre_calme(p)
    m = p.evaluate("""() => { const l = document.querySelector('.cx96-lignes'), d = document.querySelector('.cx96-detail'), c = document.getElementById('cx96');
      return {defile: document.scrollingElement.scrollHeight - innerHeight, liste: getComputedStyle(l).overflowY, detail: getComputedStyle(d).overflowY,
              bas: Math.round(c.getBoundingClientRect().bottom), h: innerHeight, haut: c.style.getPropertyValue('--cx96-haut')}; }""")
    print('    P115o : %r' % m)
    verifier(m['defile'] <= 1 and m['bas'] <= m['h'] + 1, 'la vue assistée fait défiler la page : %r' % m)
    verifier(m['liste'] == 'auto' and m['detail'] == 'auto' and m['haut'], 'défilement interne absent : %r' % m)
    s.capture(Path(banc.sortie) / 'P115o-assistee.png')
    s.propre('P115o')


PARCOURS = (('P115i', 'À relire : brouillon avec « [[VARIANTE 1]] » refusé dès « Envoyer… », rien en file', p115i_variante_bloquee),
            ('P115j', 'À relire : « Envoyer… » programmé demain 9 h, visible dans Envois programmés puis annulé', p115j_programmer_demain),
            ('P115k', 'Courriels : « Répondre plus tard » ouvre la réponse avec les horaires proposés, rien ne part', p115k_repondre_plus_tard),
            ('P115l', 'À relire tient dans 1366 × 768 et 1920 × 1080 : pied visible, trois actions et « Plus »', p115l_un_ecran),
            ('P115m', 'À relire : menu « Plus » au clavier, Reporter › Demain 9 h', p115m_plus_clavier),
            ('P115n', 'Courriels : « Relancer si pas de réponse » (réglage manquant dit, puis relance programmée)', p115n_relance),
            ('P115o', 'Courriels, vue assistée : défilement interne, la page ne défile pas', p115o_assistee))

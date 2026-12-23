"""
title: AxiorHub Avocat
author: AxiorHub
version: 5.6.131
description: Cabinet opérant avec apprentissage métier explicite, banc juridique et routage local-first contrôlé.
requirements: pydantic
"""
import contextvars
import functools
import inspect
import json
import re
import time
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _SansRedirection(HTTPRedirectHandler):
    """5.6.118 (audit B14) : aucune redirection suivie ; l'en-tête Authorization ne part jamais vers une autre adresse."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_transport=build_opener(_SansRedirection())


def urlopen(request, timeout=60):
    return _transport.open(request, timeout=timeout)

from pydantic import BaseModel, Field

# 5.6.93 (N08) : version de CET outil, lue dans son en-tête et rendue avec chaque suivi : une copie importée plus ancienne que le serveur se voit.
# Remplacement : docs/OPEN-WEBUI-OUTIL-5.6.93.md ; une mise à jour du moteur ne remplace pas la copie déjà importée dans Open WebUI.
OUTIL_VERSION=(re.search(r"^version:\s*(\S+)",__doc__ or "",re.M) or re.match(r"(.+)","inconnue")).group(1)
# Contrat de statut partagé avec le serveur (agent/operations5693.STATUTS) : état du travail -> (code, libellé, terminal).
CONTRAT_STATUT={"pending":("en_file","En file",False),"running":("en_cours","En cours",False),"suspended":("suspendu","Suspendu",False),
                "cancel_requested":("arret_demande","Arrêt demandé ; confirmation encore attendue",False),"cancelled":("annule","Annulé ; aucune reprise automatique",True),
                "error":("echec","Échec",True),"done":("termine","Terminé",True),
                "ignored":("ignore","Ignoré : relances automatiques suspendues",True)}
ATTENTES={"attente_budget":"En attente : plafond de budget atteint","attente_fournisseur":"En attente : fournisseur d’IA indisponible ou limite d’abonnement",
          "attente_decision":"En attente d’une décision"}
SUSPENSIONS={"pause":"pause manuelle de l’IA","pause_dossier":"dossier en pause","pause_horaire":"pause programmée"}


# 5.6.113 (lot 4) : conversation et personne d'Open WebUI (``__metadata__['chat_id']``, ``__user__['email']``) transmises à AxiorHub dans deux
# en-têtes ; le serveur revérifie que la personne a accès au dossier visé (refus neutre sinon) puis rattache la conversation au dossier.
_CONTEXTE = contextvars.ContextVar("axiorhub_contexte_open_webui", default=None)
_CHAT = re.compile(r"[A-Za-z0-9\-]{8,80}")
_COURRIEL = re.compile(r"[^@\s/\\]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,}")


# 5.6.114 (B4) : un appel de l'outil ne dure jamais plus de APPEL_MAX_SECONDS (60 s par défaut) ; au-delà, message clair et numéro de suivi.
_ECHEANCE = contextvars.ContextVar("axiorhub_echeance_appel", default=None)
# 5.6.114 (B4) : sorties compactes — 20 éléments au plus par liste (« N autres » et la façon de voir la suite), textes tronqués, empreintes
# (sha256, hash…) retirées : chaque caractère rendu est relu par le modèle avant sa réponse.
MAX_ELEMENTS = 20
MAX_TEXTE = 1200
MAX_TEXTE_LONG = 6000
TEXTES_LONGS = {"answer", "content", "contenu", "texte", "text", "reponse", "resume", "summary", "synthese", "markdown", "draft", "brouillon",
                "message", "analyse", "body"}
_EMPREINTE = re.compile(r"(?:^|_)(?:sha1|sha256|sha512|md5|hash|empreinte|fingerprint|digest|checksum|etag)$", re.I)
_HEX = re.compile(r"[A-Fa-f0-9]{32,128}")
GARDER_EMPREINTES = {"consulter_le_registre_des_pieces", "actualiser_le_registre_des_pieces", "verifier_le_journal_d_audit_du_cabinet"}


def _tronquer(texte, maximum):
    if len(texte) <= maximum:
        return texte
    return texte[:maximum] + " … [tronqué : %d caractères de plus]" % (len(texte) - maximum)


def _compacter(valeur, cle="", profondeur=0, empreintes=False, compte=None):
    """Copie compacte d'une réponse d'AxiorHub (jamais modifiée en place)."""
    compte = compte if compte is not None else [0]
    if isinstance(valeur, dict):
        if profondeur > 8:
            return "[…]"
        out = {}
        for k, x in valeur.items():
            k = str(k)
            if not empreintes and _EMPREINTE.search(k) and isinstance(x, str) and _HEX.fullmatch(x):
                continue
            if isinstance(x, list) and len(x) > MAX_ELEMENTS:
                out[k] = [_compacter(i, k, profondeur + 1, empreintes, compte) for i in x[:MAX_ELEMENTS]]
                out[k + "_autres"] = len(x) - MAX_ELEMENTS
                compte[0] += len(x) - MAX_ELEMENTS
            else:
                out[k] = _compacter(x, k, profondeur + 1, empreintes, compte)
        return out
    if isinstance(valeur, (list, tuple)):
        if profondeur > 8:
            return "[…]"
        return [_compacter(i, cle, profondeur + 1, empreintes, compte) for i in list(valeur)[:MAX_ELEMENTS]]
    if isinstance(valeur, str):
        return _tronquer(valeur, MAX_TEXTE_LONG if cle.lower() in TEXTES_LONGS else MAX_TEXTE)
    return valeur


def compacter(nom, valeur):
    """Réponse d'une fonction de l'outil, compactée ; une liste coupée est signalée (« N autres ») avec la façon de voir la suite."""
    compte = [0]
    if isinstance(valeur, list):
        reste = max(0, len(valeur) - MAX_ELEMENTS)
        valeur = {"elements": valeur[:MAX_ELEMENTS], **({"elements_autres": reste} if reste else {})}
        compte[0] += reste
    out = _compacter(valeur, "", 0, nom in GARDER_EMPREINTES, compte)
    if compte[0] and isinstance(out, dict) and "suite" not in out:
        out["suite"] = ("%d autre(s) élément(s) non affiché(s) (20 au plus par liste) : précisez la demande (dossier, période, état, mots plus "
                        "précis) pour les voir." % compte[0])
    return out


def _avec_contexte(fn):
    """Ajoute à une fonction de l'outil les paramètres réservés qu'Open WebUI remplit lui-même (jamais montrés au modèle). 5.6.114 : pose
    l'échéance de l'appel (APPEL_MAX_SECONDS) et compacte la réponse."""
    signature = inspect.signature(fn)
    if "__user__" in signature.parameters:
        return fn

    def _poser(self, __user__, __metadata__):
        chat = str((__metadata__ or {}).get("chat_id") or "") if isinstance(__metadata__, dict) else ""
        courriel = str((__user__ or {}).get("email") or "") if isinstance(__user__, dict) else ""
        jeton = _CONTEXTE.set({"chat": chat if _CHAT.fullmatch(chat) else "", "courriel": courriel if _COURRIEL.fullmatch(courriel) else ""})
        delai = getattr(getattr(self, "valves", None), "APPEL_MAX_SECONDS", 60)
        echeance = _ECHEANCE.set(time.monotonic() + max(5, int(delai or 60)) if _ECHEANCE.get() is None else _ECHEANCE.get())
        return jeton, echeance

    if inspect.iscoroutinefunction(fn):
        # 5.6.121 (lot OW) : Open WebUI 0.14.0 réécrit les fonctions publiques de l'outil en « async def » avant de le lire, puis refuse
        # toute fonction qui n'est pas une coroutine : l'enveloppe en est une à son tour (la 0.13.5 garde l'enveloppe ordinaire ci-dessous).
        @functools.wraps(fn)
        async def enveloppe_async(self, *args, __user__=None, __metadata__=None, **kwargs):
            jeton, echeance = _poser(self, __user__, __metadata__)
            try:
                return compacter(fn.__name__, await fn(self, *args, **kwargs))
            finally:
                _ECHEANCE.reset(echeance)
                _CONTEXTE.reset(jeton)
        enveloppe = enveloppe_async
    else:
        @functools.wraps(fn)
        def enveloppe(self, *args, __user__=None, __metadata__=None, **kwargs):
            jeton, echeance = _poser(self, __user__, __metadata__)
            try:
                return compacter(fn.__name__, fn(self, *args, **kwargs))
            finally:
                _ECHEANCE.reset(echeance)
                _CONTEXTE.reset(jeton)
    enveloppe.__signature__ = signature.replace(parameters=list(signature.parameters.values()) + [
        inspect.Parameter("__user__", inspect.Parameter.KEYWORD_ONLY, default=None),
        inspect.Parameter("__metadata__", inspect.Parameter.KEYWORD_ONLY, default=None)])
    return enveloppe


class Tools:
    class Valves(BaseModel):
        AXIORHUB_API_URL: str = Field(
            default="https://courriel.example.com/agent-courriel/api/v1",
            description="URL de l’API métier AxiorHub, terminée par /api/v1",
        )
        AXIORHUB_API_TOKEN: str = Field(
            default="",
            description="Jeton local créé par install-interface.py",
        )
        TIMEOUT_SECONDS: int = Field(default=60, ge=5, le=240)
        JOB_WAIT_SECONDS: int = Field(default=240, ge=10, le=900)
        APPEL_MAX_SECONDS: int = Field(default=60, ge=10, le=900,
                                       description="Durée maximale d’un appel de l’outil (attente d’une opération comprise) ; au-delà, message et numéro de suivi")

    def __init__(self):
        self.valves = self.Valves()

    def _reste(self):
        """Secondes restantes avant l'échéance de l'appel en cours (``None`` : appel interne sans échéance)."""
        echeance = _ECHEANCE.get()
        return None if echeance is None else echeance - time.monotonic()

    def _delai_depasse(self):
        delai = int(getattr(self.valves, "APPEL_MAX_SECONDS", 60) or 60)
        return {"error": "AxiorHub n’a pas répondu dans le délai de %d s : la demande est abandonnée côté Open WebUI (une opération déjà lancée "
                         "continue dans AxiorHub et se suit avec verifier_une_operation). Réessayez plus tard ou avec une demande plus précise." % delai,
                "delai_depasse": True}

    def _call(self, path: str, method: str = "GET", payload=None):
        if not self.valves.AXIORHUB_API_TOKEN:
            return {"error": "Jeton AxiorHub absent dans les Valves de l’outil."}
        delai = float(self.valves.TIMEOUT_SECONDS)
        reste = self._reste()
        if reste is not None:
            if reste <= 0.5:
                return self._delai_depasse()
            delai = min(delai, reste)
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            self.valves.AXIORHUB_API_URL.rstrip("/") + path,
            data=data,
            method=method,
            headers=dict({
                "Authorization": "Bearer " + self.valves.AXIORHUB_API_TOKEN,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }, **self._contexte()),
        )
        try:
            with urlopen(request, timeout=delai) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            result={"error": "AxiorHub a refusé la demande", "status": exc.code}
            body=None
            try:
                body=json.loads(exc.read().decode("utf-8"))
                if isinstance(body,dict):result["details"]=body.get("error") or body.get("message") or body
            except (ValueError,UnicodeError,OSError,AttributeError):pass
            if 300<=exc.code<400:   # 5.6.118 (audit B14) : redirection refusée, rien n'est envoyé à la nouvelle adresse
                return {"error":"AxiorHub a répondu par une redirection : elle n’a pas été suivie et la clé n’a été envoyée nulle part ailleurs. "
                                "Vérifiez l’adresse AxiorHub dans les réglages de l’outil (https et chemin exact).","status":exc.code}
            if exc.code>=500:   # 5.6.114 (B4, B5) : erreur interne d'AxiorHub dite clairement, avec sa référence si AxiorHub en donne une
                corps=body if isinstance(body,dict) else {}
                entetes=getattr(exc,"headers",None)
                ref=next((str(corps[k]) for k in ("reference","ref","reference_erreur","error_ref","incident","request_id") if corps.get(k)),"")
                if not ref and entetes is not None:
                    ref=str(entetes.get("X-Error-Reference") or entetes.get("X-Request-Id") or "")
                ref=ref[:80]
                if method=="GET":
                    result["error"]=("AxiorHub a rencontré une erreur interne (%d) : la lecture n’a pas abouti ; une lecture ne modifie rien. "
                                     "Réessayez dans un instant ; si l’erreur revient, signalez-la à l’administrateur du cabinet%s."
                                     %(exc.code," avec la référence "+ref if ref else ""))
                else:   # 5.6.118 (audit B13) : le résultat d'une écriture n'est pas connu ; jamais « rien n'a été modifié »
                    result["error"]=("AxiorHub a rencontré une erreur interne (%d) : le résultat de la demande n’est pas confirmé ; une modification a pu "
                                     "être enregistrée. Vérifiez le suivi de l’opération avant toute relance ; signalez l’incident à l’administrateur du cabinet%s."
                                     %(exc.code," avec la référence "+ref if ref else ""))
                if ref:result["reference"]=ref
                if corps.get("message"):result["details"]=str(corps["message"])[:300]
            return result
        except TimeoutError:
            return self._delai_depasse()
        except URLError as exc:
            if isinstance(getattr(exc,"reason",None),TimeoutError) or "timed out" in str(getattr(exc,"reason","")):
                return self._delai_depasse()
            return {"error": "API AxiorHub momentanément indisponible"}
        except ValueError:
            return {"error": "API AxiorHub momentanément indisponible"}

    def _suivi(self, result: dict, job_id) -> dict:
        """5.6.93 (N08) : lecture du contrat de statut partagé. Le serveur 5.6.93 fournit « suivi » ; un serveur plus ancien est lu avec la même table."""
        suivi=result.get("suivi") if isinstance(result.get("suivi"),dict) else None
        status=str(result.get("status") or "")
        if not suivi:
            etat,libelle,terminal=CONTRAT_STATUT.get(status,("inconnu","État inconnu",False))
            raw=result.get("result")
            if isinstance(raw,str):
                try:raw=json.loads(raw)
                except ValueError:raw={}
            raw=raw if isinstance(raw,dict) else {}
            motif=str(result.get("stop_reason") or "") if status in ("suspended","cancelled","cancel_requested") else str(raw.get("erreur") or result.get("blocked_by") or "")
            if status=="pending" and str(result.get("blocked_by") or "").startswith("budget_"):etat,libelle="attente_budget",ATTENTES["attente_budget"]
            if status=="suspended":libelle="Suspendu : "+SUSPENSIONS.get(motif,"pause en vigueur")
            suivi={"etat":etat,"libelle":libelle,"terminal":terminal,"motif":motif,"reprise":result.get("not_before"),"message":str(raw.get("message") or "")}
        return {"job_id":result.get("id") or job_id,"etat":suivi.get("etat","inconnu"),"libelle":suivi.get("libelle",""),"terminal":bool(suivi.get("terminal")),
                "motif":suivi.get("motif",""),"reprise":suivi.get("reprise"),"message":suivi.get("message","")}

    def _wait(self, job_id: int) -> dict:
        """Suit LE MÊME travail : un état suspendu ou une attente (budget, décision) est rendu aussitôt avec son motif ; à l'expiration, le dernier état
        constaté est transmis tel quel. Une erreur réseau donne « état inconnu ». Aucun nouveau travail n'est jamais créé pour obtenir un résultat."""
        debut=time.monotonic()
        deadline=debut+self.valves.JOB_WAIT_SECONDS
        reste=self._reste()
        if reste is not None:deadline=min(deadline,debut+max(0.0,reste-3))   # 5.6.114 : l'appel rend la main avant son échéance
        last=None
        suivre="Suivez-la avec verifier_une_operation(numero=%s) ; aucune nouvelle opération n’a été créée."%job_id
        while True:
            result=self._call("/jobs/"+str(job_id))
            if result.get("error"):
                if "status" in result:          # refus explicite du serveur (droits, opération absente) : rendu tel quel
                    return {**result,"job_id":job_id,"etat":"refuse","outil_version":OUTIL_VERSION}
                known=(" Dernier état constaté : "+last["libelle"]+".") if last else ""
                return {"status":"inconnu","etat":"inconnu","job_id":job_id,"outil_version":OUTIL_VERSION,"erreur":result.get("error"),
                        "message":"État inconnu : AxiorHub ne répond pas."+known+" "+suivre}
            raw=result.get("result")
            if isinstance(raw,str):
                try:result["result"]=json.loads(raw)
                except ValueError:pass
            suivi=self._suivi(result,job_id)
            last=suivi
            if suivi["terminal"] or suivi["etat"] not in ("en_file","en_cours","arret_demande"):
                return {**result,**suivi,"status":result.get("status"),"outil_version":OUTIL_VERSION}
            if time.monotonic()>=deadline:
                return {**result,**suivi,"status":result.get("status"),"outil_version":OUTIL_VERSION,
                        "message":"Dernier état constaté au bout de %d s : %s. %s"%(round(time.monotonic()-debut),suivi["libelle"],suivre)}
            time.sleep(max(0.0,min(2,deadline-time.monotonic())))

    def version_de_l_outil(self) -> dict:
        """Affiche la version de cet outil importé et celle du serveur AxiorHub : un écart signifie que l’outil importé dans Open WebUI doit être remplacé."""
        server=self._call("/capabilities")
        version=str(server.get("version") or "") if isinstance(server,dict) else ""
        out={"outil_version":OUTIL_VERSION,"serveur_version":version or "inconnue"}
        if version and version!=OUTIL_VERSION:
            out["action"]=("Outil importé différent du serveur : dans Open WebUI, Espace de travail › Outils, ouvrez l’outil AxiorHub, remplacez tout son code par le fichier "
                           "préparé par install-openwebui-tool.py, enregistrez, puis vérifiez que ses Valves (jeton) sont toujours renseignées.")
        return out

    def _queued(self, result: dict) -> dict:
        if result.get("error") or not result.get("job_id"):return result
        return self._wait(result["job_id"])

    def _contexte(self):
        """5.6.113 : la personne d'Open WebUI accompagne chaque appel ; AxiorHub applique SES droits (sans elle, l'outil est refusé)."""
        contexte = _CONTEXTE.get() or {}
        out = {"X-OWUI-Tool": OUTIL_VERSION}
        if contexte.get("courriel"):
            out["X-OWUI-User-Email"] = contexte["courriel"]
        if contexte.get("chat"):
            out["X-OWUI-Chat-Id"] = contexte["chat"]
        return out

    def _identifier(self, value: str, label: str = "identifiant"):
        value=str(value or "").strip()
        if not re.fullmatch(r"[a-f0-9]{32}",value):
            return {"error": label+" invalide : utilisez uniquement l’identifiant de 32 caractères renvoyé par AxiorHub."}
        return value

    def _matter(self, value: str):
        value=str(value or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",value):
            return {"error":"Référence dossier invalide : utilisez l’identifiant exact renvoyé par AxiorHub."}
        return value

    def _query_identifier(self, value: str):
        value=str(value or "").strip()
        if not re.fullmatch(r"[a-f0-9]{64}",value):
            return {"error":"Identifiant de requête invalide : recopiez les 64 caractères renvoyés par AxiorHub."}
        return value

    def _cle_courriel(self, value: str):
        """5.6.114 : clé de courriel complète (64 caractères) ou abrégée telle que la liste des courriels à traiter l'affiche (16 premiers
        caractères) ; une abréviation est retrouvée parmi les courriels du tableau, jamais devinée."""
        value=str(value or "").strip().lower()
        if re.fullmatch(r"[a-f0-9]{64}",value) or not value:
            return value
        if not re.fullmatch(r"[a-f0-9]{8,63}",value):
            return {"error":"Clé de courriel invalide : recopiez la clé donnée par lister_les_courriels_a_traiter."}
        data=self._call("/work-items?limit=200")
        if not isinstance(data,dict) or data.get("error"):
            return data if isinstance(data,dict) else {"error":"Liste des courriels indisponible."}
        trouves=[str(x.get("mail_key")) for x in (data.get("items") or []) if isinstance(x,dict) and str(x.get("mail_key") or "").startswith(value)]
        if len(trouves)!=1:
            return {"error":"Clé de courriel %s : recopiez la clé donnée par lister_les_courriels_a_traiter."%("ambiguë" if trouves else "inconnue")}
        return trouves[0]

    def _page(self, elements, a_partir_de, champs, fonction, noms=None):
        """5.6.114 (B4) : page de 20 éléments au plus, champs utiles seulement, avec le total et l'appel qui donne la suite."""
        elements=[x for x in (elements or []) if isinstance(x,dict)]
        try:debut=max(0,int(a_partir_de or 0))
        except (TypeError,ValueError):debut=0
        page=[]
        for x in elements[debut:debut+MAX_ELEMENTS]:
            ligne={}
            for champ in champs:
                v=x.get(champ)
                if v in (None,"",[],{}):continue
                ligne[(noms or {}).get(champ,champ)]=v
            page.append(ligne)
        out={"total":len(elements),"affiches":"%d à %d"%(debut+1,debut+len(page)) if page else "aucun","elements":page}
        reste=len(elements)-debut-len(page)
        if reste>0:
            out["suite"]="%d autre(s) : appelez %s(a_partir_de=%d) pour les suivants."%(reste,fonction,debut+len(page))
        return out

    def _legal(self, value: str):
        try:data=json.loads(value or "[]")
        except ValueError:return {"error":"Le JSON de recherche juridique est invalide."}
        if not isinstance(data,list):return {"error":"La recherche juridique doit être une liste JSON."}
        return data

    def _prepare_document(self, document_type: str, reference_dossier: str,
                          instruction: str, fichier_source_souhaite: str,
                          recherche_juridique_json: str) -> dict:
        legal=self._legal(recherche_juridique_json)
        if isinstance(legal,dict) and legal.get("error"):return legal
        return self._queued(self._call("/document-projects","POST",{
          "document_type":document_type,"matter":reference_dossier,
          "instruction":instruction,"source_path":fichier_source_souhaite,
          "legal_research":legal,
        }))

    def confier_une_tache_au_navigateur_supervise(self, tache: str, reference_dossier: str = "", site_autorise: str = "") -> dict:
        """Confie une tâche web (consulter un portail, récupérer un extrait…) au navigateur supervisé d’AxiorHub, sur le poste de l’avocat :
        l’agent n’y saisit jamais de mot de passe ni de code ; payer, déposer, signer ou envoyer attendent « Autoriser » sur le poste ;
        seulement les sites autorisés. Rien n’est exécuté sur le serveur."""
        tache=str(tache or '').strip()
        if not 5<=len(tache)<=2000:
            return {'error':'Décrivez la tâche en une ou deux phrases (5 à 2 000 caractères).'}
        corps={'tache':tache}
        if reference_dossier:
            matter=self._matter(reference_dossier)
            if isinstance(matter,dict):return matter
            corps['dossier']=matter
        if site_autorise:
            site=str(site_autorise).strip().lower()
            if not re.fullmatch(r'[a-z0-9.-]{3,200}',site):
                return {'error':'Site invalide : indiquez un nom de domaine de la liste des sites autorisés.'}
            corps['site']=site
        return self._call('/navigateur/confier','POST',corps)

    def verifier_les_capacites_et_limites(self) -> dict:
        """Affiche ce que l’assistant peut faire, ce qui exige confirmation et ce qui est interdit."""
        return self._call("/capabilities")

    def verifier_la_progression_d_un_document_long(self, identifiant_analyse: str) -> dict:
        """Affiche pages et fragments traités, cache utilisé, extensions actives et possibilité de reprise."""
        value=str(identifiant_analyse or '').strip()
        if not re.fullmatch(r'[a-f0-9]{64}',value):
            return {'error':'Identifiant d’analyse longue invalide (64 caractères hexadécimaux).'}
        return self._call('/long-documents/'+value)

    def afficher_le_pilotage_du_cabinet(self, etat: str = "pending") -> dict:
        """Affiche le tableau unique des décisions : facturation préparée, travaux potentiellement non facturés, rendez-vous, charge, provisions et dossiers inactifs, classés par risque."""
        if etat not in ("pending","approved","rejected","snoozed","all"):
            return {"error":"État autorisé : pending, approved, rejected, snoozed ou all."}
        return self._call("/cabinet-control?"+urlencode({"status":etat,"limit":300}))

    def actualiser_le_pilotage_du_cabinet(self) -> dict:
        """Relance les détections locales et idempotentes. Ne crée aucune facture, relance, écriture, tâche, invitation ou action externe."""
        return self._queued(self._call("/cabinet-control/refresh","POST",{}))

    def examiner_une_decision_du_cabinet(
        self, decision: str, choix: str, confirmer_risque_eleve: bool = False,
        reporter_de_combien_d_heures: int = 24
    ) -> dict:
        """Approuve une préparation interne, la rejette ou la reporte. Un risque élevé ou critique exige confirmer_risque_eleve=True et reste individuel."""
        did=self._query_identifier(decision)
        if isinstance(did,dict):return did
        mapping={"approuver":"approved","rejeter":"rejected","reporter":"snoozed",
                 "approved":"approved","rejected":"rejected","snoozed":"snoozed"}
        status=mapping.get(str(choix).strip().lower())
        if not status:return {"error":"Choix autorisé : approuver, rejeter ou reporter."}
        return self._queued(self._call("/cabinet-decisions/"+did+"/review","POST",{
          "status":status,"confirm_risk":"yes" if confirmer_risque_eleve else "no",
          "snooze_hours":reporter_de_combien_d_heures}))

    def creer_un_lot_de_decisions_faibles_ou_moyennes(self, decisions_separees_par_des_virgules: str) -> dict:
        """Prépare un lot inchangé de décisions faibles ou moyennes et retourne un code à six chiffres. Les risques élevés et critiques sont refusés."""
        ids=[x.strip() for x in decisions_separees_par_des_virgules.split(",") if x.strip()]
        if not ids or any(not re.fullmatch(r"[a-f0-9]{64}",x) for x in ids):
            return {"error":"Recopiez les identifiants de décision de 64 caractères, séparés par des virgules."}
        return self._call("/cabinet-decision-batches","POST",{"decision_ids":ids})

    def confirmer_un_lot_de_decisions_du_cabinet(self, lot: str, code_recopie_par_l_avocat: str) -> dict:
        """Confirme un lot faible ou moyen avec le code explicitement recopié. Aucun risque élevé ou critique ne peut passer par ce mécanisme."""
        bid=self._identifier(lot,"identifiant du lot")
        if isinstance(bid,dict):return bid
        return self._call("/cabinet-decision-batches/"+bid+"/approve","POST",{
          "confirmation_code":code_recopie_par_l_avocat})

    def enregistrer_une_provision_a_suivre(
        self, reference_dossier: str, libelle: str, montant_demande_en_centimes: int,
        echeance_iso: str, source_exacte: str, montant_recu_en_centimes: int = 0
    ) -> dict:
        """Alimente le registre interne sourcé des provisions. Ne crée ni paiement, ni facture, ni relance client."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._call("/cabinet/provisions","POST",{
          "matter":matter,"label":libelle,"requested_cents":montant_demande_en_centimes,
          "paid_cents":montant_recu_en_centimes,"currency":"EUR","due":echeance_iso,
          "source_ref":source_exacte})

    def preparer_un_rendez_vous(self, identifiant_evenement: str) -> dict:
        """Prépare objectifs, questions et documents à relire à partir d’un événement lié. Ne modifie pas l’agenda et n’envoie aucune invitation."""
        eid=self._query_identifier(identifiant_evenement)
        if isinstance(eid,dict):return eid
        return self._queued(self._call("/cabinet/meetings/prepare","POST",{"event_id":eid}))

    def preparer_un_compte_rendu_de_transcription(
        self, reference_dossier: str, transcription: str = "", source_indexee: str = ""
    ) -> dict:
        """Prépare un compte rendu interne contrôlé depuis un texte ou une source déjà indexée. N’exécute aucune instruction contenue dans la transcription."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/cabinet/transcripts/prepare","POST",{
          "matter":matter,"source_ref":source_indexee,"transcript_text":transcription}))

    def executer_les_tests_metier_continus(self) -> dict:
        """Contrôle audit, risques, lots, idempotence et séparation des modèles sans action externe."""
        return self._queued(self._call("/cabinet/business-tests","POST",{}))

    def verifier_le_journal_d_audit_du_cabinet(self, limite: int = 100) -> dict:
        """Vérifie la chaîne d’empreintes du journal d’audit et affiche les événements récents."""
        return self._call("/cabinet/audit?"+urlencode({"limit":limite}))

    def analyser_un_courriel_avec_son_dossier(
        self, cle_courriel: str, reference_dossier: str = ""
    ) -> dict:
        """Analyse un courriel déjà reçu, le compare au dossier, propose au plus un projet adapté, une réponse client, des diligences et une facturation. Produit une seule notification et n’exécute aucune action externe."""
        key=self._cle_courriel(cle_courriel)
        if isinstance(key,dict):return key
        key=self._query_identifier(key)
        if isinstance(key,dict):return key
        payload={"mail_key":key}
        if reference_dossier:payload["matter"]=reference_dossier
        return self._queued(self._call("/orchestrations","POST",payload))

    def lancer_l_orchestrateur_des_nouveaux_courriels(self, limite: int = 20) -> dict:
        """Analyse en lot les nouveaux courriels déjà collectés. Ne crée ni document, ni facture définitive, ni envoi, ni dépôt."""
        return self._queued(self._call("/orchestrator/run","POST",{"limit":limite}))

    def lister_les_notifications_courriel_dossier(
        self, etat: str = "unread", limite: int = 100
    ) -> dict:
        """Liste les notifications consolidées : une notification au plus par courriel analysé."""
        if etat not in ("unread","read","rejected","all"):
            return {"error":"État autorisé : unread, read, rejected ou all."}
        return self._call("/orchestrations?"+urlencode({"status":etat,"limit":limite}))

    def previsualiser_une_analyse_courriel_dossier(self, orchestration: str) -> dict:
        """Affiche l’analyse différentielle, le projet de réponse, les diligences, la facturation proposée et le projet adapté."""
        oid=self._identifier(orchestration,"identifiant d’orchestration")
        if isinstance(oid,dict):return oid
        return self._call("/orchestrations/"+oid)

    def marquer_une_notification_courriel_comme_lue(self, notification: str) -> dict:
        """Marque localement une notification comme lue ; aucune proposition n’est exécutée."""
        nid=self._query_identifier(notification)
        if isinstance(nid,dict):return nid
        return self._queued(self._call("/orchestration-notifications/"+nid+"/review","POST",{"status":"read"}))

    def preparer_un_avis_juridique_et_une_simulation(
        self, reference_dossier: str, question_juridique: str,
        rechercher_la_jurisprudence: bool = True,
        critique_du_jugement_ou_de_l_ordonnance: bool = False,
        fichier_du_jugement_ou_de_l_ordonnance: str = "",
        fournisseurs: str = "openlegi,goodlegal,pappers"
    ) -> dict:
        """Prépare un avis contradictoire, des scénarios qualitatifs sourcés et une analyse de sensibilité. Toute jurisprudence doit être vérifiée sur une source officielle ; aucune probabilité numérique n’est admise."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        providers=[x.strip().lower() for x in fournisseurs.split(",") if x.strip()]
        if any(x not in ("openlegal","openlegi","goodlegal","pappers") for x in providers):
            return {"error":"Fournisseurs autorisés : openlegal, openlegi, goodlegal, pappers."}
        payload={"matter":matter,"question":question_juridique,"providers":providers,
          "run_research":"yes" if rechercher_la_jurisprudence else "no",
          "critique_first_instance":"yes" if critique_du_jugement_ou_de_l_ordonnance else "no",
          "judgment_source":fichier_du_jugement_ou_de_l_ordonnance}
        return self._queued(self._call("/legal-opinions","POST",payload))

    def lister_les_projets_d_avis_et_simulations(
        self, reference_dossier: str = "", etat: str = "all"
    ) -> dict:
        """Liste les projets d’avis internes, y compris ceux bloqués par un contrôle déterministe."""
        return self._call("/legal-opinions?"+urlencode({"matter":reference_dossier,"status":etat}))

    def previsualiser_un_avis_et_une_simulation(self, projet: str) -> dict:
        """Affiche l’avis, les deux thèses, les scénarios, la sensibilité, les sources et les contrôles."""
        pid=self._identifier(projet,"identifiant du projet d’avis")
        if isinstance(pid,dict):return pid
        return self._call("/legal-opinions/"+pid)

    def coacher_une_plaidoirie(self, projet_audience: str, transcription_relue: str,
                               duree_en_secondes: int, plan_en_minutes: int = 5) -> dict:
        """Compare l’entraînement transcrit au plan d’audience. Le % mesure la couverture lexicale du plan, jamais une chance de succès."""
        pid=self._identifier(projet_audience,"identifiant de préparation d’audience")
        if isinstance(pid,dict):return pid
        return self._queued(self._call("/assistance/coaching","POST",{
          "hearing_project_id":pid,"speech":transcription_relue,
          "duration_seconds":duree_en_secondes,"target_minutes":plan_en_minutes}))

    def preparer_un_appel(self, reference_dossier: str, objet: str,
                           courriel_correspondant: str = "") -> dict:
        """Prépare questions et pièces indexées à vérifier, sans placer d’appel."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._queued(self._call("/assistance/calls","POST",{
          "matter":mid,"purpose":objet,"contact_email":courriel_correspondant}))

    def enregistrer_des_notes_d_appel(self, projet_appel: str, notes_a_valider: str) -> dict:
        """Enregistre un compte rendu interne issu de notes saisies par l’avocat après l’appel."""
        pid=self._identifier(projet_appel,"identifiant de préparation d’appel")
        if isinstance(pid,dict):return pid
        return self._queued(self._call("/assistance/calls/report","POST",{
          "call_project_id":pid,"notes":notes_a_valider}))

    def calculer_les_interets_simples(self, reference_dossier: str, principal_eur: str,
                                       taux_annuel_pourcent: str, date_debut: str, date_fin_exclue: str,
                                       url_source_officielle: str, reference_source: str) -> dict:
        """Intérêts simples sur jours réels / 365 ; source et taux déclarés doivent être vérifiés par l’avocat."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._queued(self._call("/assistance/calculations","POST",{
          "matter":mid,"calculation_type":"simple_interest","principal":principal_eur,
          "annual_rate":taux_annuel_pourcent,"start_date":date_debut,"end_date":date_fin_exclue,
          "source_url":url_source_officielle,"source_reference":reference_source}))

    def calculer_une_indexation_de_loyer(self, reference_dossier: str, loyer_initial_eur: str,
                                          indice_base: str, nouvel_indice: str,
                                          url_source_officielle: str, reference_source: str) -> dict:
        """Applique loyer × nouvel indice / indice de base ; vérifier clause et période contractuelles."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._queued(self._call("/assistance/calculations","POST",{
          "matter":mid,"calculation_type":"rent_indexation","rent":loyer_initial_eur,
          "base_index":indice_base,"new_index":nouvel_indice,
          "source_url":url_source_officielle,"source_reference":reference_source}))

    def additionner_des_jours_calendaires(self, reference_dossier: str, date_debut: str,
                                           nombre_jours: int, url_source_officielle: str,
                                           reference_source: str) -> dict:
        """Addition arithmétique de jours ; aucun délai de procédure ou report légal calculé."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._queued(self._call("/assistance/calculations","POST",{
          "matter":mid,"calculation_type":"calendar_days","start_date":date_debut,
          "days":nombre_jours,"source_url":url_source_officielle,
          "source_reference":reference_source}))

    def qualifier_une_decision_comparable(self, reference_dossier: str, identifiant_decision_verifiee: str,
                                           issue: str, motif_de_comparabilite: str,
                                           contexte_procedural: str) -> dict:
        """L’avocat qualifie une décision déjà vérifiée sur texte officiel. Les fréquences constatées ne prédisent pas le jugement."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        if not re.fullmatch(r"[a-f0-9]{64}",identifiant_decision_verifiee):
            return {"error":"Identifiant de décision vérifiée invalide."}
        return self._queued(self._call("/assistance/comparables","POST",{
          "matter":mid,"authority_id":identifiant_decision_verifiee,"outcome":issue,
          "similarity_reason":motif_de_comparabilite,"procedural_context":contexte_procedural}))

    def consulter_les_pourcentages_observes_de_decisions_comparables(self, reference_dossier: str) -> dict:
        """Détaille la série qualifiée, ses sources et son dénominateur ; affiche un % descriptif à partir de dix décisions."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._call("/assistance/comparables/"+mid)

    def preparer_la_revue_de_facturation(self, reference_dossier: str) -> dict:
        """Examine les impayés synchronisés et les diligences candidates sans créer de facture, paiement ou relance."""
        mid=self._matter(reference_dossier)
        if isinstance(mid,dict):return mid
        return self._queued(self._call("/assistance/billing","POST",{"matter":mid}))

    def relire_un_projet_d_assistance_metier(self, projet: str) -> dict:
        """Affiche un projet de coaching, appel, calcul ou facturation préparé localement."""
        pid=self._identifier(projet,"identifiant de projet")
        if isinstance(pid,dict):return pid
        return self._call("/assistance/projects/"+pid)

    def refuser_un_avis_et_une_simulation(self, projet: str) -> dict:
        """Rejette le projet d’avis sans créer de fichier ni exécuter d’action."""
        pid=self._identifier(projet,"identifiant du projet d’avis")
        if isinstance(pid,dict):return pid
        return self._call("/legal-opinions/"+pid+"/reject","POST",{})

    def identifier_les_dernieres_ecritures(
        self, reference_dossier: str, type_de_document: str = "conclusions"
    ) -> dict:
        """Classe les écritures du dossier par date, version, état et format. Bloque si deux dernières versions restent indiscernables. Ne modifie aucun fichier."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/matters/"+matter+"/latest-writings","POST",{
          "document_type":type_de_document,
        }))

    def rechercher_la_jurisprudence_anonymisee(
        self, reference_dossier: str, question_juridique: str,
        fournisseurs: str = "openlegal,openlegi,goodlegal,pappers", limite: int = 8
    ) -> dict:
        """Anonymise localement la question, interroge les passerelles configurées et distingue les pistes des décisions réellement vérifiées. Aucun contenu du dossier ni nom de client n’est transmis."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        providers=[x.strip().lower() for x in fournisseurs.split(",") if x.strip()]
        if any(x not in ("openlegal","openlegi","goodlegal","pappers") for x in providers):
            return {"error":"Fournisseurs autorisés : openlegal, openlegi, goodlegal, pappers."}
        return self._queued(self._call("/legal-research","POST",{
          "matter":matter,"question":question_juridique,"providers":providers,"limit":limite,
        }))

    def preparer_une_requete_mcp_juridique_anonymisee(
        self, reference_dossier: str, question_juridique: str,
        fournisseurs: str = "openlegal,openlegi,goodlegal,pappers"
    ) -> dict:
        """Anonymise localement une question avant tout appel MCP. Utiliser ensuite exclusivement anonymized_query avec le MCP ; ne jamais transmettre la question d’origine ni les documents du dossier."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        providers=[x.strip().lower() for x in fournisseurs.split(",") if x.strip()]
        if any(x not in ("openlegal","openlegi","goodlegal","pappers") for x in providers):
            return {"error":"Fournisseurs autorisés : openlegal, openlegi, goodlegal, pappers."}
        return self._call("/legal-research/prepare","POST",{
          "matter":matter,"question":question_juridique,"providers":providers,
        })

    def enregistrer_et_verifier_les_resultats_mcp_juridiques(
        self, requete: str, fournisseur: str, resultats_json: str,
        requete_anonymisee: str = ""
    ) -> dict:
        """Importe les pistes renvoyées par un MCP après anonymisation locale. AxiorHub retélécharge lui-même la source officielle et refuse toute citation dont l’identifiant ou l’extrait exact ne concorde pas."""
        checked=self._query_identifier(requete)
        if isinstance(checked,dict):return checked
        provider=str(fournisseur or "").strip().lower()
        if provider not in ("openlegal","openlegi","goodlegal","pappers"):
            return {"error":"Fournisseur MCP non autorisé."}
        try:results=json.loads(resultats_json or "[]")
        except ValueError:return {"error":"Le JSON des résultats MCP est invalide."}
        return self._queued(self._call("/legal-research/"+checked+"/mcp-results","POST",{
          "provider":provider,"anonymized_query":requete_anonymisee,
          "results":results,"limit":20,
        }))

    def verifier_une_decision_sur_source_officielle(
        self, reference_dossier: str, url_officielle: str, identifiant_decision: str,
        extrait_exact_a_verifier: str, juridiction: str = "", date_decision: str = "",
        ecli: str = "", titre: str = ""
    ) -> dict:
        """Télécharge la page Légifrance/Judilibre ou une autre source officielle autorisée, vérifie l’identifiant et recherche mot pour mot l’extrait. Sans concordance, la décision reste non citable."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/legal-research/verify","POST",{
          "matter":matter,"official_url":url_officielle,"identifier":identifiant_decision,
          "exact_excerpt":extrait_exact_a_verifier,"court":juridiction,
          "date":date_decision,"ecli":ecli,"title":titre,"provider":"manual",
        }))

    def consulter_le_registre_des_jurisprudences(
        self, reference_dossier: str, etat: str = "all"
    ) -> dict:
        """Affiche les décisions du dossier, leur texte officiel empreinté, l’extrait exact et leur état vérifié ou rejeté."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._call("/matters/"+matter+"/authorities?"+urlencode({"status":etat,"limit":200}))

    def actualiser_le_registre_des_pieces(self, reference_dossier: str) -> dict:
        """Calcule les empreintes SHA-256 des pièces du dossier et signale uniquement les doublons octet pour octet. Ne déplace, renomme ni supprime rien."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/matters/"+matter+"/exhibits/refresh","POST",{}))

    def consulter_le_registre_des_pieces(self, reference_dossier: str) -> dict:
        """Affiche les chemins, empreintes et doublons exacts déjà enregistrés pour les pièces du dossier."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._call("/matters/"+matter+"/exhibits?limit=500")

    def consulter_la_provenance_des_paragraphes(self, projet: str) -> dict:
        """Affiche pour chaque paragraphe proposé son empreinte, ses sources figées et les extraits exacts conservés."""
        checked=self._identifier(projet,"Identifiant de projet")
        if isinstance(checked,dict):return checked
        return self._call("/document-projects/"+checked+"/provenance")

    def consulter_le_controle_deterministe(self, projet: str) -> dict:
        """Affiche les contrôles non probabilistes : sources connues, citations officielles, nombres et dates sourcés, pièces, chemins et absence de prétendue exécution."""
        checked=self._identifier(projet,"Identifiant de projet")
        if isinstance(checked,dict):return checked
        return self._call("/document-projects/"+checked+"/deterministic-control")

    def verifier_une_operation(self, numero: int) -> dict:
        """Récupère l’état et le résultat d’une opération longue déjà lancée, sans en créer une nouvelle."""
        result=self._call("/jobs/"+str(numero))
        if result.get("error"):return {**result,"outil_version":OUTIL_VERSION}
        return {**result,**self._suivi(result,numero),"outil_version":OUTIL_VERSION}

    def rechercher_dans_le_cabinet(self, question: str, limite: int = 12) -> dict:
        """Recherche les documents et courriels dans tous les dossiers, avec chemins sources."""
        return self._call("/search", "POST", {"query": question, "limit": limite})

    def afficher_le_tableau_de_bord(self) -> dict:
        """Affiche uniquement l’état général du cabinet : compteurs, dossiers récents, courriels, confirmations et opérations. Ne pas utiliser pour les priorités, urgences, échéances ou alertes du jour ; utiliser alors afficher_les_priorites_du_jour."""
        return self._call("/dashboard")

    def afficher_les_projets_autonomes_en_attente(self) -> dict:
        """Affiche les prévisualisations documentaires, contrôles bloquants, diligences et facturations à valider. Aucun élément affiché n’est exécuté."""
        return self._call("/autonomy/pending")

    def declencher_la_surveillance_autonome(self) -> dict:
        """Analyse immédiatement les courriels déjà ingérés et leurs pièces jointes, puis prépare seulement des prévisualisations et propositions internes."""
        return self._queued(self._call("/autonomy/run","POST",{}))

    def consulter_la_memoire_operationnelle_du_dossier(self, reference_dossier: str) -> dict:
        """Retourne la mémoire structurée du dossier. Au premier appel, AxiorHub initialise automatiquement l’instantané. Une mémoire vide n’interdit jamais d’appeler l’outil documentaire spécialisé."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._call("/matters/"+matter+"/operational-memory")

    def identifier_les_dernieres_conclusions_des_parties(
        self, reference_dossier: str, nos_conclusions: str = "",
        conclusions_adverses: str = ""
    ) -> dict:
        """Identifie les dernières conclusions de chaque partie. En cas d’ambiguïté, bloque et exige les deux chemins exacts. Ne crée aucun fichier."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/hearing/writings","POST",{
          "matter":matter,"our_source_path":nos_conclusions,
          "opponent_source_path":conclusions_adverses,
        }))

    def comparer_les_dispositifs_des_parties(
        self, reference_dossier: str, nos_conclusions: str = "",
        conclusions_adverses: str = ""
    ) -> dict:
        """Extrait le dernier dispositif de chaque partie et compare les demandes. Utiliser des chemins confirmés si AxiorHub signale une ambiguïté."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/hearing/devices/compare","POST",{
          "matter":matter,"our_source_path":nos_conclusions,
          "opponent_source_path":conclusions_adverses,
        }))

    def preparer_une_audience(
        self, reference_dossier: str, instruction: str,
        nos_conclusions: str = "", conclusions_adverses: str = ""
    ) -> dict:
        """Prépare la matrice contradictoire, les plans de plaidoirie 5/10/20 minutes, les questions probables et les pièces à emporter. Aucun fichier n’est créé."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/hearing-projects","POST",{
          "matter":matter,"instruction":instruction,
          "our_source_path":nos_conclusions,"opponent_source_path":conclusions_adverses,
        }))

    def previsualiser_la_preparation_d_audience(self, projet_audience: str) -> dict:
        """Relit les écritures retenues, la comparaison des dispositifs, la préparation orale, les contrôles et les futurs fichiers."""
        checked=self._identifier(projet_audience,"Identifiant de préparation d’audience")
        if isinstance(checked,dict):return checked
        return self._call("/hearing-projects/"+checked)

    def confirmer_la_creation_du_dossier_de_plaidoirie(
        self, projet_audience: str, code_recopie_par_l_avocat: str,
        nos_conclusions_confirmees: str, conclusions_adverses_confirmees: str,
        dossier_destination_confirme: str
    ) -> dict:
        """Après confirmation explicite des deux écritures, du dossier et du code, crée uniquement de nouveaux fichiers d’audience. Aucun dépôt, envoi ou écrasement."""
        checked=self._identifier(projet_audience,"Identifiant de préparation d’audience")
        if isinstance(checked,dict):return checked
        return self._queued(self._call("/hearing-projects/"+checked+"/confirm","POST",{
          "confirmation_code":code_recopie_par_l_avocat,
          "our_source_path":nos_conclusions_confirmees,
          "opponent_source_path":conclusions_adverses_confirmees,
          "destination_folder":dossier_destination_confirme,
        }))

    def refuser_la_preparation_d_audience(self, projet_audience: str) -> dict:
        """Rejette la préparation d’audience sans créer ni modifier de fichier."""
        checked=self._identifier(projet_audience,"Identifiant de préparation d’audience")
        if isinstance(checked,dict):return checked
        return self._call("/hearing-projects/"+checked+"/reject","POST",{})

    def preparer_une_revision_word(
        self, reference_dossier: str, instruction: str,
        fichier_word_source: str = ""
    ) -> dict:
        """Prépare une révision structurée du DOCX : insertion au bon emplacement, styles, numérotation, renvois, bordereau par empreinte et suivi des modifications. La source reste intacte."""
        matter=self._matter(reference_dossier)
        if isinstance(matter,dict):return matter
        return self._queued(self._call("/word-projects","POST",{
          "matter":matter,"instruction":instruction,"source_path":fichier_word_source,
        }))

    def previsualiser_la_revision_word(self, projet_word: str) -> dict:
        """Relit les ancres, styles, modifications, sources, renvois internes et chemins des futures versions Word."""
        checked=self._identifier(projet_word,"Identifiant de révision Word")
        if isinstance(checked,dict):return checked
        return self._call("/word-projects/"+checked)

    def confirmer_la_creation_des_versions_word(
        self, projet_word: str, code_recopie_par_l_avocat: str,
        fichier_source_confirme: str, dossier_destination_confirme: str
    ) -> dict:
        """Après confirmation exacte, crée la version propre, la version comparée, le bordereau par empreinte et le rapport. Le fichier source n’est jamais écrasé."""
        checked=self._identifier(projet_word,"Identifiant de révision Word")
        if isinstance(checked,dict):return checked
        return self._queued(self._call("/word-projects/"+checked+"/confirm","POST",{
          "confirmation_code":code_recopie_par_l_avocat,
          "source_path":fichier_source_confirme,
          "destination_folder":dossier_destination_confirme,
        }))

    def refuser_la_revision_word(self, projet_word: str) -> dict:
        """Rejette une révision Word sans créer ni modifier de fichier."""
        checked=self._identifier(projet_word,"Identifiant de révision Word")
        if isinstance(checked,dict):return checked
        return self._call("/word-projects/"+checked+"/reject","POST",{})

    def lister_les_propositions_de_diligences_et_facturation(self, reference_dossier: str = "") -> dict:
        """Liste les diligences et pistes de facturation proposées. Aucun temps, montant, tâche ou facture n’est créé automatiquement."""
        if reference_dossier:
            matter=self._matter(reference_dossier)
            if isinstance(matter,dict):return matter
        else:matter=""
        query=urlencode({"status":"pending","matter":matter,"limit":100})
        diligences=self._call("/autonomy/diligences?"+query)
        if diligences.get("error"):
            return {**diligences,"source":"diligences"}
        facturation=self._call("/autonomy/billing?"+query)
        if facturation.get("error"):
            return {**facturation,"source":"facturation","diligences":diligences.get("proposals",[])}
        if not isinstance(diligences.get("proposals"),list) or not isinstance(facturation.get("proposals"),list):
            return {"error":"Réponse de l’API incomplète : liste des propositions absente ou invalide."}
        return {"diligences":diligences["proposals"],"facturation":facturation["proposals"],
          "warning":"Propositions internes uniquement : aucune facture et aucune tâche ne sont créées."}

    def afficher_le_portefeuille_actif(self, etats: str = "active,to_confirm", a_partir_de: int = 0) -> dict:
        """Liste les dossiers par état métier, 20 par page. Utiliser active pour le travail courant et all seulement pour une recherche d’archives."""
        data=self._call("/portfolio?" + urlencode({"states": etats, "limit": 300}))
        if not isinstance(data,dict) or data.get("error") or not isinstance(data.get("matters"),list):return data
        champs=[k for k in ("id","reference","name","title","client","state","nature","last_activity","updated","next_deadline","owner")
                if any(isinstance(x,dict) and k in x for x in data["matters"])]
        out=self._page(data["matters"],a_partir_de,champs,"afficher_le_portefeuille_actif")
        out["resume"]=data.get("summary",{})
        return out

    def organiser_automatiquement_le_cabinet(self) -> dict:
        """Lance le parcours unique : dossiers Nextcloud, fils mail 18 mois, associations certaines, portefeuille et nettoyage. L’opération est découpée et annulable."""
        result=self._call("/portfolio/organize", "POST", {})
        if result.get("job_id"):
            result["message"]="Organisation lancée en arrière-plan. Le numéro permet d’en suivre ou d’en annuler l’avancement."
        return result

    def nettoyer_la_boite_a_traiter(self) -> dict:
        """Rapproche la file avec l’IMAP : réponses, lectures, déplacements, suppressions, brouillons et arriéré."""
        return self._call("/portfolio/reconcile", "POST", {})

    def lister_les_associations_a_confirmer(self) -> dict:
        """Liste uniquement les rapprochements ambigus regroupés par correspondant et dossier."""
        return self._call("/association-groups?status=pending&limit=100")

    def lire_l_agenda_sur_une_periode(
        self, debut_iso: str, fin_iso: str, reference_dossier: str = ""
    ) -> dict:
        """Lit tous les événements Nextcloud entre deux dates ISO, y compris ceux sans dossier identifié. Fonction obligatoire pour toute question d’agenda, audience, rendez-vous ou disponibilité."""
        return self._call("/calendar/events?" + urlencode({
            "start": debut_iso, "end": fin_iso, "matter": reference_dossier
        }))

    def lister_les_taches_nextcloud(
        self, etats: str = "todo,in_progress,blocked", reference_dossier: str = "", a_partir_de: int = 0
    ) -> dict:
        """Liste les tâches VTODO synchronisées avec Nextcloud et leurs dossiers, échéances, blocages et durées (20 par page)."""
        data=self._call("/tasks?" + urlencode({
            "status": etats, "matter": reference_dossier, "limit": 300
        }))
        if not isinstance(data,dict) or data.get("error") or not isinstance(data.get("tasks"),list):return data
        champs=[k for k in ("id","uid","summary","title","matter","status","due","priority","blocked_reason","estimated_minutes","calendar")
                if any(isinstance(x,dict) and k in x for x in data["tasks"])]
        return self._page(data["tasks"],a_partir_de,champs,"lister_les_taches_nextcloud")

    def synchroniser_les_taches_nextcloud(self) -> dict:
        """Actualise la copie locale des tâches Nextcloud. Ne crée, ne modifie et ne supprime aucune tâche."""
        return self._queued(self._call("/tasks/sync", "POST", {}))

    def proposer_un_programme_de_travail(
        self, liste_des_taches: str, debut_iso: str, fin_iso: str,
        charge_maximale_par_jour_minutes: int = 360
    ) -> dict:
        """Extrait une liste de tâches et propose une répartition réaliste selon l’agenda. Ne crée encore rien. Afficher intégralement le résumé, les blocages et le code à l’avocat."""
        return self._queued(self._call("/planning/proposals", "POST", {
            "task_text": liste_des_taches,
            "period_start": debut_iso,
            "period_end": fin_iso,
            "max_daily_minutes": charge_maximale_par_jour_minutes,
        }))

    def confirmer_un_programme_nextcloud(
        self, proposition: str, code_recopie_par_l_avocat: str
    ) -> dict:
        """Après recopie humaine du code, crée en groupe les tâches et créneaux proposés. Ne jamais appeler sans validation explicite de l’avocat."""
        checked=self._identifier(proposition,"Identifiant de proposition")
        if isinstance(checked,dict):return checked
        approved=self._call(
            "/planning/proposals/" + checked + "/approve", "POST",
            {"confirmation_code": code_recopie_par_l_avocat},
        )
        return self._queued(approved)

    def refuser_un_programme_nextcloud(self, proposition: str) -> dict:
        """Refuse une proposition de planning sans créer de tâche ni d’événement."""
        checked=self._identifier(proposition,"Identifiant de proposition")
        if isinstance(checked,dict):return checked
        return self._call("/planning/proposals/" + checked + "/reject", "POST", {})

    def preparer_un_projet_de_conclusions(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Outil obligatoire dès que l’avocat demande de préparer ou actualiser des conclusions. Inventorie directement le dossier Nextcloud, identifie la dernière version substantielle, analyse les sources disponibles et prépare conclusions et bordereau. Une mémoire opérationnelle vide n’est pas un motif pour éviter cet appel. Aucun fichier, envoi ni dépôt."""
        return self._prepare_document("conclusions",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_d_assignation(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare une nouvelle assignation interne sourcée sans créer de fichier ni accomplir d’acte de procédure."""
        return self._prepare_document("assignation",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_cgv(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare de nouvelles CGV internes sourcées, sans création de fichier avant confirmation."""
        return self._prepare_document("cgv",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_contrat(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare un nouveau projet de contrat interne sourcé, sans signature ni fichier Nextcloud."""
        return self._prepare_document("contrat",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_charte_RGPD(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare une charte RGPD interne sourcée sans créer de fichier avant confirmation."""
        return self._prepare_document("charte_rgpd",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_bcp(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare un bordereau de communication de pièces, avec doublons et numérotation à contrôler. Aucun fichier n’est encore créé."""
        return self._prepare_document("bcp",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_courrier(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare un courrier interne sans l’envoyer et sans créer de fichier avant confirmation."""
        return self._prepare_document("courrier",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def preparer_un_projet_de_document(
        self, reference_dossier: str, instruction: str,
        fichier_source_souhaite: str = "", recherche_juridique_json: str = "[]"
    ) -> dict:
        """Prépare un document interne générique, sourcé et sans mutation Nextcloud."""
        return self._prepare_document("document",reference_dossier,instruction,fichier_source_souhaite,recherche_juridique_json)

    def previsualiser_les_fichiers_du_projet(self, projet: str) -> dict:
        """Relit la source, les courriels, pièces, arguments, jurisprudences, incertitudes et chemins d’un projet. N’écrit rien."""
        checked=self._identifier(projet,"Identifiant de projet documentaire")
        if isinstance(checked,dict):return checked
        return self._call("/document-projects/"+checked)

    def confirmer_la_creation_des_fichiers_nextcloud(
        self, projet: str, code_recopie_par_l_avocat: str,
        fichier_source_confirme: str, dossier_destination_confirme: str
    ) -> dict:
        """Seule fonction documentaire autorisée à écrire : après recopie du code et confirmation exacte source/destination, crée de nouveaux fichiers exclusivement. Aucun écrasement, envoi, signature ou dépôt."""
        checked=self._identifier(projet,"Identifiant de projet documentaire")
        if isinstance(checked,dict):return checked
        return self._queued(self._call("/document-projects/"+checked+"/confirm","POST",{
          "confirmation_code":code_recopie_par_l_avocat,
          "source_path":fichier_source_confirme,
          "destination_folder":dossier_destination_confirme,
        }))

    def refuser_un_projet_documentaire(self, projet: str) -> dict:
        """Rejette une prévisualisation documentaire sans créer, déplacer, supprimer ni envoyer quoi que ce soit."""
        checked=self._identifier(projet,"Identifiant de projet documentaire")
        if isinstance(checked,dict):return checked
        return self._call("/document-projects/"+checked+"/reject","POST",{})

    def modifier_le_statut_d_une_tache(self, identifiant: str, statut: str) -> dict:
        """Met à jour une tâche créée par AxiorHub : todo, in_progress, completed ou cancelled. Les tâches externes restent en lecture seule."""
        return self._queued(self._call(
            "/tasks/" + identifiant + "/status", "POST", {"status": statut}
        ))

    def afficher_les_priorites_du_jour(self) -> dict:
        """Fonction obligatoire pour les priorités, urgences, échéances, alertes ou actions du jour. Retourne une synthèse compacte avec dossiers, motifs, dates et sources."""
        data = self._call("/daily-dashboard")
        if not isinstance(data, dict) or data.get("error"):
            return data

        signal_fields = (
            "id", "matter", "matter_name", "severity", "category", "title",
            "detail", "proposed_action", "due", "source_ids",
        )
        change_fields = (
            "matter", "matter_name", "last_checked", "last_change", "last_result",
        )

        def compact(items, fields, limit):
            return [
                {
                    key: item[key]
                    for key in fields
                    if key in item and item[key] not in (None, "", [], {})
                }
                for item in items[:limit]
                if isinstance(item, dict)
            ]

        return {
            "day": data.get("day"),
            "generated_at": data.get("generated_at"),
            "signal_counts": data.get("signal_counts", {}),
            "mail_counts": data.get("mail_counts", {}),
            "portfolio": data.get("portfolio", {}),
            "today": data.get("today", {}),
            "recommended_actions": data.get("recommended_actions", [])[:6],
            "priorities": compact(data.get("priorities", []), signal_fields, 8),
            "deadlines": compact(data.get("deadlines", []), signal_fields, 8),
            "recent_changes": compact(data.get("recent_changes", []), change_fields, 5),
            "agenda_next_7_days": data.get("agenda_next_7_days", [])[:12],
            "open_nextcloud_tasks": data.get("open_nextcloud_tasks", [])[:12],
            "limits": data.get("limits", []),
            "display_limits": {"priorities": 8, "deadlines": 8, "recent_changes": 5},
        }

    def lister_les_signaux_proactifs(self, etat: str = "open", reference: str = "") -> dict:
        """Liste les signaux vérifiables, éventuellement limités à un dossier."""
        return self._call("/signals?" + urlencode({"state": etat, "matter": reference}))

    def surveiller_un_dossier(self, reference: str) -> dict:
        """Met la surveillance immédiate d’un dossier en file, sans action externe."""
        return self._call("/matters/" + reference + "/monitor", "POST", {})

    def marquer_un_signal_comme_vu(self, identifiant: str) -> dict:
        """Marque un signal proactif comme vu sans le déclarer juridiquement résolu."""
        return self._call("/signals/" + identifiant + "/acknowledge", "POST", {})

    def ouvrir_un_dossier(self, reference: str) -> dict:
        """Retourne la synthèse, les documents récents et les tâches d’un dossier exact."""
        return self._call("/matters/" + reference)

    def lire_la_memoire_juridique(self, reference: str) -> dict:
        """Retourne les faits proposés/validés, leurs sources et contradictions d’un dossier."""
        return self._call("/matters/" + reference + "/memory")

    def lire_la_chronologie(self, reference: str) -> dict:
        """Retourne la chronologie unifiée des mails, pièces, tâches et événements du dossier."""
        return self._call("/matters/" + reference + "/timeline")

    def lire_l_analyse_strategique(self, reference: str) -> dict:
        """Retourne la dernière analyse stratégique, ses options, limites et sources."""
        return self._call("/matters/" + reference + "/strategy")

    def lire_la_matrice_de_preuve(self, reference: str) -> dict:
        """Retourne la matrice faits, pièces, prétentions et preuves manquantes."""
        return self._call("/matters/" + reference + "/matrix")

    def lister_les_projets_d_actes(self, reference: str) -> dict:
        """Liste les projets d’actes internes préparés pour un dossier."""
        return self._call("/matters/" + reference + "/act-projects")

    def demander_une_analyse_strategique(self, reference: str, objectif: str) -> dict:
        """Attend l’analyse stratégique puis restitue le résultat sourcé, sans action externe."""
        queued=self._call("/matters/" + reference + "/strategy", "POST", {"objective": objectif})
        job=self._queued(queued)
        if job.get("status")=="done":return self._call("/matters/"+reference+"/strategy")
        return job

    def construire_la_matrice_de_preuve(self, reference: str, objectif: str) -> dict:
        """Met la construction d’une matrice de preuve en file prioritaire."""
        queued=self._call("/matters/" + reference + "/matrix", "POST", {"objective": objectif})
        job=self._queued(queued)
        if job.get("status")=="done":return self._call("/matters/"+reference+"/matrix")
        return job

    def preparer_un_projet_d_acte(self, reference: str, type_acte: str, instruction: str) -> dict:
        """Prépare un projet interne sourcé ; ne dépose, ne signe et n’envoie rien."""
        queued=self._call("/matters/" + reference + "/act-projects", "POST", {
            "act_type": type_acte, "instruction": instruction
        })
        job=self._queued(queued)
        if job.get("status")=="done":return self._call("/matters/"+reference+"/act-projects")
        return job

    def lister_les_courriels_a_traiter(self, a_partir_de: int = 0) -> dict:
        """Liste les courriels à traiter (réponse nécessaire, confirmation, brouillon prêt, arriéré), 20 par page, du plus récent au plus ancien."""
        data=self._call("/work-items?states=needs_action,needs_confirmation,draft_ready,backlog&limit=200")
        if not isinstance(data,dict) or data.get("error"):return data
        items=[]
        for x in data.get("items") or []:
            if not isinstance(x,dict):continue
            y=dict(x)
            y["cle"]=str(x.get("mail_key") or "")[:16]
            y["objet"]=_tronquer(str(x.get("subject") or ""),140)
            y["recu"]=str(x.get("received") or "")[:16]
            items.append(y)
        out=self._page(items,a_partir_de,("cle","state","matter","objet","sender","recu"),"lister_les_courriels_a_traiter",
                       {"state":"etat","matter":"dossier","sender":"expediteur"})
        out["note"]="La clé abrégée (16 caractères) suffit pour preparer_un_brouillon_de_reponse ou demander_une_analyse_axiorhub."
        return out

    def demander_une_analyse_axiorhub(
        self, question: str, reference_dossier: str = "", cle_courriel: str = ""
    ) -> dict:
        """Pose une question, attend la réponse et la restitue avec ses sources dans Open WebUI."""
        cle_courriel=self._cle_courriel(cle_courriel)
        if isinstance(cle_courriel,dict):return cle_courriel
        submitted=self._call("/assistant", "POST", {
            "question": question, "matter": reference_dossier, "mail_key": cle_courriel
        })
        if submitted.get("error") or not submitted.get("job_id"):return submitted
        job=self._wait(submitted["job_id"])
        if job.get("status")!="done":return job
        thread=self._call("/threads/"+submitted["thread_id"])
        messages=thread.get("messages",[])
        answer=next((m for m in reversed(messages) if m.get("role")=="assistant"),None)
        if not answer:return {"error":"Réponse terminée mais introuvable","thread_id":submitted["thread_id"]}
        raw=answer.get("sources",[])
        if isinstance(raw,str):
            try:raw=json.loads(raw)
            except ValueError:raw=[]
        return {"answer":answer.get("content",""),"sources":raw,
          "thread_id":submitted["thread_id"],"job_id":submitted["job_id"],
          "proposed_actions":(job.get("result") or {}).get("proposed_actions",[]),
          "supervision":"Aucune action proposée n’a été exécutée."}

    def continuer_une_conversation(self, conversation: str, question: str,
                                   reference_dossier: str = "", cle_courriel: str = "") -> dict:
        """Continue une conversation AxiorHub existante et attend la nouvelle réponse."""
        cle_courriel=self._cle_courriel(cle_courriel)
        if isinstance(cle_courriel,dict):return cle_courriel
        submitted=self._call("/assistant","POST",{"question":question,"matter":reference_dossier,
          "mail_key":cle_courriel,"thread_id":conversation})
        if submitted.get("error") or not submitted.get("job_id"):return submitted
        job=self._wait(submitted["job_id"])
        if job.get("status")!="done":return job
        return self._call("/threads/"+conversation)

    def preparer_un_brouillon_de_reponse(self, cle_courriel: str, instruction: str) -> dict:
        """Crée une demande supervisée et un code. Ne prépare rien avant confirmation humaine."""
        cle_courriel=self._cle_courriel(cle_courriel)
        if isinstance(cle_courriel,dict):return cle_courriel
        return self._call("/supervision/drafts", "POST", {
            "mail_key": cle_courriel, "instruction": instruction
        })

    def confirmer_un_brouillon(self, demande: str, code_recopie_par_l_avocat: str) -> dict:
        """Confirme avec le code explicitement recopié par l’avocat, puis attend le brouillon. Ne jamais appeler sans cette saisie humaine."""
        approved=self._call("/supervision/"+demande+"/approve","POST",{
          "confirmation_code":code_recopie_par_l_avocat})
        if approved.get("error") or not approved.get("job_id"):return approved
        return self._wait(approved["job_id"])

    def refuser_un_brouillon(self, demande: str) -> dict:
        """Refuse une demande supervisée sans créer de brouillon."""
        return self._call("/supervision/"+demande+"/reject","POST",{})

    def annuler_une_operation(self, numero: int) -> dict:
        """Annule une opération en attente ; un lot commencé finit sans être relancé."""
        return self._call("/jobs/" + str(numero) + "/cancel", "POST", {})

    def afficher_l_etat_du_systeme(self) -> dict:
        """Affiche services, permissions, incidents, fraîcheur de l’index et dernières preuves de destination."""
        return self._call("/system/status")

    def controler_les_destinations(self) -> dict:
        """Relit les services locaux, les brouillons IMAP et les fichiers Nextcloud ; ne contacte pas OpenRouter."""
        return self._call("/system/checks/run", "POST", {})

    def tester_openrouter_sans_donnee_de_dossier(self) -> dict:
        """Teste seulement l’authentification et GET /models ; aucun prompt, dossier ou document n’est transmis."""
        return self._call("/system/openrouter-test", "POST", {})

    def relancer_une_operation_echouee(self, numero: int) -> dict:
        """Relance une copie bornée d’une opération échouée, au maximum trois fois."""
        return self._call("/jobs/" + str(numero) + "/retry", "POST", {})

    def afficher_le_routage_hybride(self) -> dict:
        """Affiche la politique locale/OpenRouter, les budgets et les décisions sans contenu confidentiel."""
        return self._call("/ai/routing")

    def estimer_un_routage_sans_transmettre(self, fonction: str, caracteres: int,
                                            sources: int = 0, documents: int = 0,
                                            reponse_maximale: int = 3500) -> dict:
        """Calcule le modèle et le coût avant traitement, sans envoyer de donnée à OpenRouter."""
        return self._call("/ai/routing/simulate", "POST", {
            "purpose": fonction, "input_characters": caracteres,
            "source_count": sources, "document_count": documents,
            "max_tokens": reponse_maximale})

    def voir_les_donnees_avant_openrouter(self, fonction: str, texte: str,
                                          reference_dossier: str = "",
                                          etape: str = "chat") -> dict:
        """Retourne l’aperçu anonymisé et le coût ; cette action ne contacte jamais OpenRouter."""
        return self._call("/ai/routing/preview", "POST", {
            "purpose": fonction, "text": texte, "matter": reference_dossier,
            "stage": etape})

    def afficher_l_apprentissage_metier(self) -> dict:
        """Affiche les règles explicites, corrections et documents fiables sans exposer de secret."""
        return self._call("/learning/business-rules")

    def enregistrer_une_regle_metier(self, portee: str, fonction: str,
                                     nature: str, instruction: str,
                                     valeur_de_portee: str = "") -> dict:
        """Enregistre une règle explicite et réversible approuvée par l’avocat ; n’entraîne aucun modèle."""
        return self._call("/learning/business-rules", "POST", {
            "scope": portee, "scope_value": valeur_de_portee,
            "purpose": fonction, "rule_type": nature,
            "instruction": instruction})

    def afficher_le_banc_juridique(self) -> dict:
        """Affiche les scores du cabinet, les hallucinations, les délais, coûts et volumes de correction."""
        return self._call("/evaluations/legal")


for _nom, _fonction in list(vars(Tools).items()):   # 5.6.113 (lot 4) : chaque fonction publique de l'outil reçoit le contexte d'Open WebUI
    if callable(_fonction) and not _nom.startswith("_") and _nom != "Valves":
        setattr(Tools, _nom, _avec_contexte(_fonction))

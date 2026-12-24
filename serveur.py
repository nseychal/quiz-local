#!/usr/bin/env python3
"""quiz-local : quiz multijoueur, sans aucune dépendance (bibliothèque standard).

Lancement :  python3 serveur.py
Réglages par variables d'environnement :
  QUIZ_HOTE              adresse d'écoute (défaut 0.0.0.0 ; « * » = IPv4 + IPv6)
  QUIZ_PORT              port d'écoute (défaut 8000 ; à défaut, PORT est lu aussi)
  QUIZ_CODE_ANIMATEUR    code de l'animateur (généré au démarrage si absent)
  QUIZ_ADRESSE_PUBLIQUE  adresse publique affichée (ex. https://quiz.exemple.fr)
                         (sur Render, RENDER_EXTERNAL_URL est repris tout seul)
  QUIZ_QUESTIONS         chemin du fichier de questions (défaut questions.json)
"""
import hmac
import json
import os
import secrets
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

VERSION = "1.0.0"
RACINE = os.path.dirname(os.path.abspath(__file__))
DOSSIER_WEB = os.path.join(RACINE, "web")

DUREE_DEFAUT = 20          # secondes par question
JOUEURS_MAX = 300
PSEUDO_MAX = 20
CORPS_MAX = 2048           # taille maximale d'une requête POST, en octets
DELAI_CONNECTE = 15        # un joueur muet plus longtemps est « déconnecté »
ALPHABET_CODE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

STATIQUES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/animateur": ("animateur.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/commun.js": ("commun.js", "text/javascript; charset=utf-8"),
    "/joueur.js": ("joueur.js", "text/javascript; charset=utf-8"),
    "/animateur.js": ("animateur.js", "text/javascript; charset=utf-8"),
}


class Erreur(Exception):
    """Erreur renvoyée telle quelle au navigateur."""

    def __init__(self, statut, message):
        super().__init__(message)
        self.statut = statut
        self.message = message


def charger_questions(chemin):
    with open(chemin, encoding="utf-8") as f:
        brut = json.load(f)
    if not isinstance(brut, list) or not brut:
        raise ValueError("le fichier doit contenir une liste de questions non vide")
    questions = []
    for n, q in enumerate(brut, 1):
        try:
            texte = str(q["question"]).strip()
            choix = [str(c).strip() for c in q["choix"]]
            bonne = int(q["bonne"]) - 1          # dans le fichier : 1 = premier choix
            duree = int(q.get("duree", DUREE_DEFAUT))
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError("question n°%d invalide (%s)" % (n, e))
        if not texte or not 2 <= len(choix) <= 6 or not all(choix):
            raise ValueError("question n°%d : il faut un énoncé et 2 à 6 choix" % n)
        if not 0 <= bonne < len(choix):
            raise ValueError("question n°%d : « bonne » doit valoir de 1 à %d" % (n, len(choix)))
        questions.append({
            "texte": texte,
            "choix": choix,
            "bonne": bonne,
            "duree": max(5, min(duree, 120)),
        })
    return questions


class Partie:
    """État du jeu, gardé en mémoire et protégé par un verrou."""

    def __init__(self, chemin_questions):
        self.verrou = threading.Lock()
        self.chemin = chemin_questions
        self.questions = charger_questions(chemin_questions)
        self.joueurs = {}            # jeton -> joueur
        self.prochain_id = 1
        self.phase = "attente"       # attente | question | reponse | fin
        self.index = -1
        self.debut = 0.0
        self.echeance = 0.0

    # -- outils internes (verrou déjà pris) ---------------------------------

    def _lancer_question(self, index, maintenant):
        self.index = index
        self.phase = "question"
        self.debut = maintenant
        self.echeance = maintenant + self.questions[index]["duree"]

    def _reveler(self):
        q = self.questions[self.index]
        for j in self.joueurs.values():
            rep = j["reponses"].get(self.index)
            gain = 0
            if rep is not None and rep[0] == q["bonne"]:
                rapidite = max(0.0, 1.0 - rep[1] / q["duree"])
                gain = 500 + int(round(500 * rapidite))
            j["gain"] = gain
            j["score"] += gain
        self.phase = "reponse"

    def _maj(self, maintenant):
        """Révèle la réponse quand le temps est écoulé ou que tout le monde a répondu."""
        if self.phase != "question":
            return
        if maintenant >= self.echeance:
            self._reveler()
            return
        actifs = [j for j in self.joueurs.values() if maintenant - j["vu"] < DELAI_CONNECTE]
        if actifs and all(self.index in j["reponses"] for j in actifs):
            self._reveler()

    def _classement(self):
        return sorted(self.joueurs.values(), key=lambda j: (-j["score"], j["pseudo"].lower()))

    def _question_publique(self, maintenant):
        if self.phase not in ("question", "reponse"):
            return None
        q = self.questions[self.index]
        restant = max(0.0, self.echeance - maintenant) if self.phase == "question" else 0.0
        return {
            "texte": q["texte"],
            "choix": q["choix"],
            "duree": q["duree"],
            "restant": round(restant, 2),
        }

    # -- joueurs ------------------------------------------------------------

    def rejoindre(self, pseudo):
        if not isinstance(pseudo, str):
            raise Erreur(400, "Pseudo invalide.")
        pseudo = "".join(c for c in pseudo if c.isprintable())
        pseudo = " ".join(pseudo.split())[:PSEUDO_MAX].strip()
        if not pseudo:
            raise Erreur(400, "Choisis un pseudo.")
        with self.verrou:
            if len(self.joueurs) >= JOUEURS_MAX:
                raise Erreur(403, "La partie est complète.")
            pris = {j["pseudo"].lower() for j in self.joueurs.values()}
            base, n = pseudo, 2
            while pseudo.lower() in pris:
                pseudo = "%s (%d)" % (base, n)
                n += 1
            jeton = secrets.token_urlsafe(18)
            self.joueurs[jeton] = {
                "id": self.prochain_id,
                "pseudo": pseudo,
                "score": 0,
                "gain": 0,
                "reponses": {},      # index de question -> (choix, délai en s)
                "vu": time.monotonic(),
            }
            self.prochain_id += 1
            return {"jeton": jeton, "pseudo": pseudo}

    def repondre(self, jeton, choix):
        maintenant = time.monotonic()
        with self.verrou:
            j = self.joueurs.get(jeton)
            if j is None:
                raise Erreur(401, "Joueur inconnu.")
            j["vu"] = maintenant
            self._maj(maintenant)
            if self.phase != "question":
                raise Erreur(409, "Trop tard pour répondre.")
            q = self.questions[self.index]
            if isinstance(choix, bool) or not isinstance(choix, int) or not 0 <= choix < len(q["choix"]):
                raise Erreur(400, "Choix invalide.")
            if self.index in j["reponses"]:
                raise Erreur(409, "Tu as déjà répondu.")
            j["reponses"][self.index] = (choix, maintenant - self.debut)
            self._maj(maintenant)
            return {"ok": True}

    def etat_joueur(self, jeton):
        maintenant = time.monotonic()
        with self.verrou:
            j = self.joueurs.get(jeton)
            if j is None:
                raise Erreur(401, "Joueur inconnu.")
            j["vu"] = maintenant
            self._maj(maintenant)
            classement = self._classement()
            etat = {
                "phase": self.phase,
                "joueurs": len(self.joueurs),
                "total": len(self.questions),
                "numero": self.index + 1,
                "moi": {
                    "pseudo": j["pseudo"],
                    "score": j["score"],
                    "rang": classement.index(j) + 1,
                },
                "question": self._question_publique(maintenant),
                "ma_reponse": None,
            }
            if self.phase in ("question", "reponse"):
                rep = j["reponses"].get(self.index)
                etat["ma_reponse"] = rep[0] if rep is not None else None
            if self.phase == "reponse":
                etat["bonne"] = self.questions[self.index]["bonne"]
                etat["gain"] = j["gain"]
            if self.phase in ("reponse", "fin"):
                etat["classement"] = [
                    {"pseudo": c["pseudo"], "score": c["score"]} for c in classement[:10]
                ]
            return etat

    # -- animateur ----------------------------------------------------------

    def etat_animateur(self):
        maintenant = time.monotonic()
        with self.verrou:
            self._maj(maintenant)
            en_jeu = self.phase in ("question", "reponse")
            etat = {
                "phase": self.phase,
                "total": len(self.questions),
                "numero": self.index + 1,
                "question": self._question_publique(maintenant),
                "reponses": sum(1 for j in self.joueurs.values() if self.index in j["reponses"])
                if en_jeu else 0,
                "joueurs": [
                    {
                        "id": j["id"],
                        "pseudo": j["pseudo"],
                        "score": j["score"],
                        "connecte": maintenant - j["vu"] < DELAI_CONNECTE,
                        "a_repondu": en_jeu and self.index in j["reponses"],
                    }
                    for j in self._classement()
                ],
            }
            if self.phase == "reponse":
                q = self.questions[self.index]
                repartition = [0] * len(q["choix"])
                for j in self.joueurs.values():
                    rep = j["reponses"].get(self.index)
                    if rep is not None:
                        repartition[rep[0]] += 1
                etat["bonne"] = q["bonne"]
                etat["repartition"] = repartition
            return etat

    def action(self, nom, donnees):
        maintenant = time.monotonic()
        with self.verrou:
            self._maj(maintenant)
            if nom == "demarrer":
                if self.phase != "attente":
                    raise Erreur(409, "La partie a déjà commencé.")
                self._lancer_question(0, maintenant)
            elif nom == "reveler":
                if self.phase == "question":
                    self._reveler()
            elif nom == "suivante":
                if self.phase != "reponse":
                    raise Erreur(409, "Aucune question à enchaîner pour l'instant.")
                if self.index + 1 < len(self.questions):
                    self._lancer_question(self.index + 1, maintenant)
                else:
                    self.phase = "fin"
            elif nom == "reinitialiser":
                try:
                    self.questions = charger_questions(self.chemin)
                except (OSError, ValueError) as e:
                    raise Erreur(500, "Questions illisibles : %s" % e)
                self.phase, self.index = "attente", -1
                for j in self.joueurs.values():
                    j["score"], j["gain"], j["reponses"] = 0, 0, {}
            elif nom == "expulser":
                cible = donnees.get("id")
                for jeton, j in list(self.joueurs.items()):
                    if j["id"] == cible:
                        del self.joueurs[jeton]
            else:
                raise Erreur(400, "Action inconnue.")
            return {"ok": True}

    def infos(self, adresse):
        with self.verrou:
            return {
                "nom": "quiz-local",
                "version": VERSION,
                "phase": self.phase,
                "joueurs": len(self.joueurs),
                "questions": len(self.questions),
                "adresse": adresse,
            }


class Gestionnaire(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "quiz-local/" + VERSION
    sys_version = ""
    timeout = 30

    def log_message(self, fmt, *args):      # pas de journal à chaque requête
        pass

    # -- réponses -----------------------------------------------------------

    def _envoyer(self, statut, corps, type_contenu, fermer=False):
        self.send_response(statut)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        if fermer:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def _json(self, statut, objet, fermer=False):
        corps = json.dumps(objet, ensure_ascii=False).encode("utf-8")
        self._envoyer(statut, corps, "application/json; charset=utf-8", fermer)

    def _exiger_animateur(self):
        recu = self.headers.get("X-Code-Animateur", "").strip().upper()
        attendu = self.server.code_animateur
        if not hmac.compare_digest(recu.encode("utf-8"), attendu.encode("utf-8")):
            time.sleep(0.4)                 # freine les essais en série
            raise Erreur(401, "Code animateur incorrect.")

    def _lire_json(self):
        try:
            taille = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Erreur(411, "Requête sans longueur.")
        if taille < 0 or taille > CORPS_MAX:
            self.close_connection = True
            raise Erreur(413, "Requête trop volumineuse.")
        try:
            donnees = json.loads(self.rfile.read(taille).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Erreur(400, "JSON invalide.")
        if not isinstance(donnees, dict):
            raise Erreur(400, "JSON invalide.")
        return donnees

    # -- routes -------------------------------------------------------------

    def _traiter(self, methode):
        partie = self.server.partie
        chemin = urlparse(self.path).path
        try:
            if methode == "GET":
                if chemin in STATIQUES:
                    nom, type_contenu = STATIQUES[chemin]
                    with open(os.path.join(DOSSIER_WEB, nom), "rb") as f:
                        self._envoyer(200, f.read(), type_contenu)
                elif chemin == "/api/infos":
                    self._json(200, partie.infos(self.server.adresse_publique))
                elif chemin == "/api/etat":
                    self._json(200, partie.etat_joueur(self.headers.get("X-Jeton", "")))
                elif chemin == "/api/animateur/etat":
                    self._exiger_animateur()
                    self._json(200, partie.etat_animateur())
                else:
                    raise Erreur(404, "Page introuvable.")
            else:
                donnees = self._lire_json()
                if chemin == "/api/rejoindre":
                    self._json(200, partie.rejoindre(donnees.get("pseudo")))
                elif chemin == "/api/repondre":
                    self._json(200, partie.repondre(donnees.get("jeton", ""), donnees.get("choix")))
                elif chemin == "/api/animateur/action":
                    self._exiger_animateur()
                    self._json(200, partie.action(donnees.get("action"), donnees))
                else:
                    raise Erreur(404, "Page introuvable.")
        except Erreur as e:
            self._json(e.statut, {"erreur": e.message}, fermer=self.close_connection)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:              # ne jamais laisser tomber le serveur
            print("Erreur interne sur %s : %r" % (chemin, e), file=sys.stderr, flush=True)
            try:
                self._json(500, {"erreur": "Erreur interne."}, fermer=True)
            except OSError:
                self.close_connection = True

    def do_GET(self):
        self._traiter("GET")

    def do_HEAD(self):
        self._traiter("GET")

    def do_POST(self):
        self._traiter("POST")


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            try:                            # accepte aussi l'IPv4 sur la même prise
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except OSError:
                pass
        super().server_bind()


def creer_serveur(hote, port):
    if hote == "*":
        try:
            Serveur.address_family = socket.AF_INET6
            return Serveur(("::", port), Gestionnaire)
        except OSError:
            hote = "0.0.0.0"                # pas d'IPv6 sur cette machine
    Serveur.address_family = socket.AF_INET6 if ":" in hote else socket.AF_INET
    return Serveur((hote, port), Gestionnaire)


def adresse_locale():
    """Adresse de cette machine sur le réseau local (sans rien envoyer)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def generer_code():
    return "".join(secrets.choice(ALPHABET_CODE) for _ in range(8))


def main():
    hote = os.environ.get("QUIZ_HOTE", "0.0.0.0")
    try:
        port = int(os.environ.get("QUIZ_PORT") or os.environ.get("PORT") or "8000")
    except ValueError:
        sys.exit("QUIZ_PORT doit être un nombre.")
    chemin_questions = os.environ.get("QUIZ_QUESTIONS", os.path.join(RACINE, "questions.json"))
    code = os.environ.get("QUIZ_CODE_ANIMATEUR", "").strip().upper()
    code_genere = not code
    if code_genere:
        code = generer_code()

    try:
        partie = Partie(chemin_questions)
    except (OSError, ValueError) as e:
        sys.exit("Impossible de lire %s : %s" % (chemin_questions, e))

    try:
        serveur = creer_serveur(hote, port)
    except OSError as e:
        sys.exit("Impossible d'écouter sur %s:%d : %s" % (hote, port, e))

    adresse = (os.environ.get("QUIZ_ADRESSE_PUBLIQUE")
               or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not adresse:
        visible = adresse_locale() if hote in ("0.0.0.0", "*", "::") else hote
        adresse = "http://%s:%d" % (visible, port)
    serveur.partie = partie
    serveur.code_animateur = code
    serveur.adresse_publique = adresse

    print("quiz-local %s : %d questions chargées" % (VERSION, len(partie.questions)))
    print("  Joueurs   : %s/" % adresse)
    print("  Animateur : %s/animateur" % adresse)
    if code_genere:
        print("  Code animateur : %s" % code)
    else:
        print("  Code animateur : celui de QUIZ_CODE_ANIMATEUR")
    sys.stdout.flush()

    def arreter(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, arreter)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()

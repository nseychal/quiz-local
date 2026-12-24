# quiz-local

Quiz multijoueur façon « buzzer » : l'animateur projette les questions, chaque
joueur répond depuis son téléphone. Écrit en Python, **sans aucune dépendance**
(bibliothèque standard uniquement, Python 3.7 ou plus récent).

## Contenu

| Fichier | Rôle |
|---|---|
| `serveur.py` | Le serveur (pages web + API). |
| `questions.json` | Les questions, à modifier librement. |
| `web/` | Pages du joueur et de l'animateur. |
| `installer-vps.sh` | Installation sur un VPS Debian/Ubuntu (service systemd). |
| `desinstaller-vps.sh` | Retire tout ce que l'installateur a créé. |
| `render.yaml` | Déploiement sur Render. |

## Essayer sur son ordinateur

```
python3 serveur.py
```

Le terminal affiche l'adresse des joueurs, celle de l'animateur et le **code
animateur** (un nouveau code à chaque démarrage, sauf si `QUIZ_CODE_ANIMATEUR`
est défini). Les appareils du même réseau Wi-Fi peuvent rejoindre la partie.

## Installer sur un VPS

```
sudo bash quiz-local/installer-vps.sh mon-domaine.exemple.fr
```

Le script :

1. copie l'application dans `/opt/quiz-local` ;
2. crée le service systemd `quiz-local`, actif et lancé au démarrage, sous un
   utilisateur sans privilèges ;
3. choisit le mode d'accès :
   - **ports 80 et 443 libres, Caddy absent** : installe Caddy et sert le quiz
     en **HTTPS** sur `https://mon-domaine.exemple.fr` ;
   - **sinon** : ne touche à aucun site ni service existant et sert le quiz en
     **HTTP sur le port 8000** (`http://mon-domaine.exemple.fr:8000`). Si le
     pare-feu `ufw` est actif, il y ouvre ce port ; les autres pare-feu ne sont
     pas modifiés (un avertissement s'affiche) ;
4. affiche l'adresse des joueurs, celle de l'animateur et le code animateur.

Si le HTTPS ne répond pas, le script affiche le journal de Caddy et s'arrête
sans rien changer d'autre.

Le script peut être relancé : le code animateur et le `questions.json` déjà
installés sont conservés. Réglages facultatifs : `QUIZ_PORT=8001`,
`QUIZ_MODE=http` ou `QUIZ_MODE=https`.

Commandes utiles :

```
systemctl status quiz-local          # état du service
journalctl -u quiz-local -e          # journal
sudo cat /etc/quiz-local/quiz-local.env   # retrouver le code animateur
sudo bash quiz-local/desinstaller-vps.sh  # tout retirer
```

## Héberger sur Render (sans serveur à soi)

Le dépôt contient un fichier `render.yaml`. Sur https://dashboard.render.com :
**New > Blueprint**, choisir ce dépôt, puis saisir le code animateur voulu dans
le champ `QUIZ_CODE_ANIMATEUR`. Render donne ensuite une adresse en
`https://….onrender.com` : les joueurs l'ouvrent telle quelle, l'animateur y
ajoute `/animateur`.

Avec l'offre gratuite, le service s'endort après 15 minutes sans visite : le
premier accès suivant prend environ une minute, et la partie en cours est
perdue. Ouvrir la page animateur quelques minutes avant la soirée suffit.

## Déroulement d'une partie

- **Joueurs** : ouvrir l'adresse, choisir un pseudo.
- **Animateur** : ouvrir `/animateur`, saisir le code, puis « Démarrer la partie ».
- Chaque question est chronométrée. La réponse s'affiche à la fin du temps, dès
  que tous les joueurs connectés ont répondu, ou quand l'animateur clique sur
  « Révéler la réponse ».
- Une bonne réponse rapporte de 500 à 1000 points selon la rapidité.
- « Nouvelle partie » remet les scores à zéro et relit `questions.json`.

## Modifier les questions

`questions.json` est une liste. Pour chaque question :

```json
{
  "question": "Combien font 7 × 8 ?",
  "choix": ["54", "56", "58", "64"],
  "bonne": 2,
  "duree": 10
}
```

- `choix` : de 2 à 6 propositions ;
- `bonne` : numéro de la bonne proposition (1 = la première) ;
- `duree` : temps en secondes (facultatif, 20 par défaut, de 5 à 120).

Sur le VPS, le fichier se trouve dans `/opt/quiz-local/questions.json`. Après
modification, cliquer sur « Nouvelle partie » côté animateur.

## À savoir

- La partie est gardée en mémoire : un redémarrage du service l'efface.
- `GET /api/infos` renvoie l'état du serveur (sans le code animateur) ; pratique
  pour vérifier que le quiz répond.
- En mode HTTP (port 8000), les échanges ne sont pas chiffrés, code animateur
  compris. C'est suffisant pour une soirée quiz, pas pour des données sensibles.

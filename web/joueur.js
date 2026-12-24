"use strict";

const app = document.getElementById("app");
const CLE = "quiz-local-jeton";
let jeton = localStorage.getItem(CLE);
let cleAffichee = null;     // évite de redessiner l'écran à chaque seconde
let zones = {};             // éléments mis à jour sans redessiner
let envoi = false;

function accueil(message) {
  cleAffichee = "accueil";
  const champ = el("input", {
    type: "text", id: "pseudo", maxlength: "20", autocomplete: "nickname",
    placeholder: "Ton pseudo", required: true,
  });
  const erreur = el("p", { class: "erreur", role: "alert" }, message || "");
  const formulaire = el("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      erreur.textContent = "";
      try {
        const r = await api("POST", "/api/rejoindre", { pseudo: champ.value });
        jeton = r.jeton;
        localStorage.setItem(CLE, jeton);
        boucle();
      } catch (err) {
        erreur.textContent = err.statut ? err.message : "Serveur injoignable.";
      }
    },
  }, el("label", { for: "pseudo" }, "Choisis un pseudo pour jouer"), champ,
     el("button", { type: "submit", class: "principal" }, "Rejoindre"), erreur);
  app.replaceChildren(el("h1", {}, "Quiz"), formulaire);
  champ.focus();
}

function entete(e) {
  return el("header", { class: "bandeau" },
    el("span", { class: "pseudo" }, e.moi.pseudo),
    el("span", { class: "score" }, e.moi.score + " pts"));
}

async function repondre(choix) {
  if (envoi) return;
  envoi = true;
  try {
    await api("POST", "/api/repondre", { jeton, choix });
  } catch (err) { /* l'état suivant dira ce qu'il en est */ }
  envoi = false;
  await rafraichir();
}

function afficher(e) {
  if (e.question) minuteur.regler(e.question.restant, e.question.duree);
  const cle = [e.phase, e.numero, e.ma_reponse].join(":");
  if (cle !== cleAffichee) {
    cleAffichee = cle;
    zones = {};
    if (e.phase === "attente") {
      zones.joueurs = el("strong", {});
      app.replaceChildren(entete(e),
        el("h1", {}, "Tu es dans la partie !"),
        el("p", { class: "attente" }, "La partie va bientôt commencer."),
        el("p", { class: "discret" }, zones.joueurs, " joueur(s) connecté(s)"));
    } else if (e.phase === "question") {
      const q = e.question;
      const repondu = e.ma_reponse !== null;
      app.replaceChildren(entete(e),
        el("p", { class: "discret" }, "Question " + e.numero + " / " + e.total),
        minuteur.creer(),
        el("h2", { class: "enonce" }, q.texte),
        el("div", { class: "choix" }, q.choix.map((texte, i) =>
          el("button", {
            type: "button", disabled: repondu,
            class: "choix-bouton c" + i + (e.ma_reponse === i ? " choisi" : ""),
            onclick: () => repondre(i),
          }, el("span", { class: "lettre" }, LETTRES[i]), el("span", {}, texte)))),
        repondu ? el("p", { class: "attente" }, "Réponse enregistrée. On attend les autres…") : "");
    } else if (e.phase === "reponse") {
      const q = e.question;
      const juste = e.ma_reponse === e.bonne;
      const verdict = e.ma_reponse === null ? "Pas de réponse"
        : juste ? "Bonne réponse ! +" + e.gain + " pts" : "Raté…";
      app.replaceChildren(entete(e),
        el("p", { class: "discret" }, "Question " + e.numero + " / " + e.total),
        el("h2", { class: "enonce" }, q.texte),
        el("p", { class: "verdict " + (juste ? "juste" : "faux") }, verdict),
        el("div", { class: "choix" }, q.choix.map((texte, i) =>
          el("div", {
            class: "choix-bouton c" + i + (i === e.bonne ? " bonne" : " eteint")
              + (e.ma_reponse === i ? " choisi" : ""),
          }, el("span", { class: "lettre" }, LETTRES[i]), el("span", {}, texte)))),
        el("p", { class: "discret" }, "Tu es " + e.moi.rang + (e.moi.rang === 1 ? "er" : "e")
          + " sur " + e.joueurs),
        podium(e.classement.slice(0, 5), e.moi.pseudo));
    } else {
      app.replaceChildren(entete(e),
        el("h1", {}, "Partie terminée"),
        el("p", { class: "verdict juste" }, "Tu finis " + e.moi.rang
          + (e.moi.rang === 1 ? "er" : "e") + " avec " + e.moi.score + " pts"),
        podium(e.classement, e.moi.pseudo));
    }
  }
  if (zones.joueurs) zones.joueurs.textContent = e.joueurs;
  minuteur.dessiner();
}

async function rafraichir() {
  try {
    afficher(await api("GET", "/api/etat", null, { "X-Jeton": jeton }));
    reseau(false);
  } catch (err) {
    if (err.statut === 401) {
      jeton = null;
      localStorage.removeItem(CLE);
      accueil("Ta session n'existe plus : rejoins à nouveau la partie.");
      return false;
    }
    reseau(true);
  }
  return true;
}

let enBoucle = false;
async function boucle() {
  if (enBoucle) return;
  enBoucle = true;
  while (jeton && await rafraichir()) {
    await new Promise((r) => setTimeout(r, 1000));
  }
  enBoucle = false;
}

if (jeton) boucle(); else accueil();

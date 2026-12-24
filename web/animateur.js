"use strict";

const app = document.getElementById("app");
const CLE = "quiz-local-code";
let code = sessionStorage.getItem(CLE);
let cleAffichee = null;
let zones = {};

function connexion(message) {
  cleAffichee = "connexion";
  const champ = el("input", {
    type: "password", id: "code", autocomplete: "off", required: true,
    placeholder: "Code animateur",
  });
  const erreur = el("p", { class: "erreur", role: "alert" }, message || "");
  const formulaire = el("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      code = champ.value.trim();
      erreur.textContent = "";
      if (await rafraichir()) {
        sessionStorage.setItem(CLE, code);
        boucle();
      }
    },
  }, el("label", { for: "code" }, "Code animateur"), champ,
     el("button", { type: "submit", class: "principal" }, "Entrer"), erreur);
  app.replaceChildren(el("main", { class: "carte" }, el("h1", {}, "Quiz : animateur"), formulaire));
  champ.focus();
}

async function action(nom, extra) {
  try {
    await api("POST", "/api/animateur/action", Object.assign({ action: nom }, extra),
      { "X-Code-Animateur": code });
  } catch (err) {
    if (err.statut !== 401) alert(err.message);
  }
  await rafraichir();
}

function bouton(texte, nom, classe) {
  return el("button", { type: "button", class: classe || "principal", onclick: () => action(nom) }, texte);
}

function listeJoueurs(e) {
  if (!e.joueurs.length) return el("p", { class: "discret" }, "Personne pour l'instant.");
  return el("ul", { class: "joueurs" }, e.joueurs.map((j) =>
    el("li", { class: j.connecte ? "" : "absent" },
      el("span", { class: "pastille" + (j.a_repondu ? " ok" : "") }),
      el("span", { class: "pseudo" }, j.pseudo),
      el("span", { class: "score" }, j.score + " pts"),
      el("button", {
        type: "button", class: "petit", title: "Retirer " + j.pseudo + " de la partie",
        onclick: () => { if (confirm("Retirer " + j.pseudo + " de la partie ?")) action("expulser", { id: j.id }); },
      }, "×"))));
}

function scene(e) {
  if (e.phase === "attente") {
    return [
      el("h1", {}, "Rejoignez la partie"),
      el("p", { class: "adresse" }, location.origin + "/"),
      el("p", { class: "discret" }, e.total + " questions prêtes"),
      el("div", { class: "actions" },
        el("button", {
          type: "button", class: "principal", disabled: !e.joueurs.length,
          onclick: () => action("demarrer"),
        }, "Démarrer la partie")),
    ];
  }
  if (e.phase === "question") {
    const q = e.question;
    zones.reponses = el("strong", {});
    return [
      el("p", { class: "discret" }, "Question " + e.numero + " / " + e.total),
      minuteur.creer(),
      el("h2", { class: "enonce" }, q.texte),
      el("div", { class: "choix" }, q.choix.map((texte, i) =>
        el("div", { class: "choix-bouton c" + i },
          el("span", { class: "lettre" }, LETTRES[i]), el("span", {}, texte)))),
      el("p", { class: "discret" }, zones.reponses, " réponse(s) sur " + e.joueurs.length),
      el("div", { class: "actions" }, bouton("Révéler la réponse", "reveler", "secondaire")),
    ];
  }
  if (e.phase === "reponse") {
    const q = e.question;
    const total = e.repartition.reduce((a, b) => a + b, 0);
    const derniere = e.numero === e.total;
    return [
      el("p", { class: "discret" }, "Question " + e.numero + " / " + e.total),
      el("h2", { class: "enonce" }, q.texte),
      el("div", { class: "choix" }, q.choix.map((texte, i) =>
        el("div", { class: "choix-bouton c" + i + (i === e.bonne ? " bonne" : " eteint") },
          el("span", { class: "lettre" }, LETTRES[i]), el("span", {}, texte),
          el("span", { class: "compte" }, e.repartition[i] + (total ? " (" + Math.round(100 * e.repartition[i] / total) + " %)" : ""))))),
      el("div", { class: "actions" },
        bouton(derniere ? "Voir le classement final" : "Question suivante", "suivante")),
      el("h3", {}, "Classement"),
      podium(e.joueurs.slice(0, 5)),
    ];
  }
  return [
    el("h1", {}, "Classement final"),
    podium(e.joueurs.slice(0, 10)),
  ];
}

function afficher(e) {
  if (e.question) minuteur.regler(e.question.restant, e.question.duree);
  const empreinte = e.joueurs.map((j) => [j.id, j.score, j.connecte, j.a_repondu].join("/")).join(",");
  const cle = [e.phase, e.numero, e.phase === "attente" ? e.joueurs.length > 0 : ""].join(":");
  if (cle !== cleAffichee) {
    cleAffichee = cle;
    zones = { empreinte: null };
    const principale = el("main", { class: "carte scene" }, scene(e));
    zones.liste = el("div", {});
    zones.nombre = el("span", {});
    const cote = el("aside", { class: "carte cote" },
      el("h3", {}, "Joueurs (", zones.nombre, ")"), zones.liste,
      el("button", {
        type: "button", class: "discret-bouton",
        onclick: () => { if (confirm("Remettre la partie à zéro ? Les scores seront effacés.")) action("reinitialiser"); },
      }, "Nouvelle partie"));
    app.replaceChildren(el("div", { class: "plateau" }, principale, cote));
  }
  if (zones.empreinte !== empreinte) {
    zones.empreinte = empreinte;
    zones.liste.replaceChildren(listeJoueurs(e));
    zones.nombre.textContent = e.joueurs.length;
  }
  if (zones.reponses) zones.reponses.textContent = e.reponses;
  minuteur.dessiner();
}

async function rafraichir() {
  try {
    afficher(await api("GET", "/api/animateur/etat", null, { "X-Code-Animateur": code }));
    reseau(false);
  } catch (err) {
    if (err.statut === 401) {
      code = null;
      sessionStorage.removeItem(CLE);
      connexion("Code animateur incorrect.");
      return false;
    }
    reseau(true);
    if (cleAffichee === "connexion") return false;
  }
  return true;
}

let enBoucle = false;
async function boucle() {
  if (enBoucle) return;
  enBoucle = true;
  while (code && await rafraichir()) {
    await new Promise((r) => setTimeout(r, 1000));
  }
  enBoucle = false;
}

if (code) boucle(); else connexion();

"use strict";

// Crée un élément : el("p", {class: "x"}, "texte", autreElement…)
function el(balise, attributs, ...enfants) {
  const e = document.createElement(balise);
  for (const [cle, valeur] of Object.entries(attributs || {})) {
    if (cle === "class") e.className = valeur;
    else if (cle.startsWith("on")) e.addEventListener(cle.slice(2), valeur);
    else if (valeur === true) e.setAttribute(cle, "");
    else if (valeur !== false && valeur != null) e.setAttribute(cle, valeur);
  }
  for (const enfant of enfants.flat()) {
    if (enfant == null || enfant === false) continue;
    e.append(enfant instanceof Node ? enfant : String(enfant));
  }
  return e;
}

async function api(methode, chemin, corps, entetes) {
  const options = { method: methode, headers: Object.assign({}, entetes), cache: "no-store" };
  if (corps) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(corps);
  }
  const reponse = await fetch(chemin, options);
  let donnees = {};
  try { donnees = await reponse.json(); } catch (e) { /* réponse vide */ }
  if (!reponse.ok) {
    const erreur = new Error(donnees.erreur || "Erreur " + reponse.status);
    erreur.statut = reponse.status;
    throw erreur;
  }
  return donnees;
}

const LETTRES = ["A", "B", "C", "D", "E", "F"];

// Barre de temps : se met à jour toute seule jusqu'à l'échéance.
const minuteur = {
  echeance: 0, duree: 1, barre: null, texte: null,
  regler(restant, duree) {
    this.echeance = performance.now() + restant * 1000;
    this.duree = duree;
  },
  creer() {
    this.barre = el("div", { class: "minuteur-barre" });
    this.texte = el("span", { class: "minuteur-texte" });
    return el("div", { class: "minuteur" }, el("div", { class: "minuteur-fond" }, this.barre), this.texte);
  },
  dessiner() {
    if (!this.barre || !this.barre.isConnected) return;
    const restant = Math.max(0, (this.echeance - performance.now()) / 1000);
    this.barre.style.width = Math.min(100, (restant / this.duree) * 100) + "%";
    this.barre.classList.toggle("presse", restant <= 5);
    this.texte.textContent = Math.ceil(restant) + " s";
  },
};
setInterval(() => minuteur.dessiner(), 100);

function podium(classement, moi) {
  return el("ol", { class: "classement" }, classement.map((j, i) =>
    el("li", { class: moi && j.pseudo === moi ? "moi" : "" },
      el("span", { class: "rang" }, i + 1),
      el("span", { class: "pseudo" }, j.pseudo),
      el("span", { class: "score" }, j.score + " pts"))));
}

function reseau(horsLigne) {
  document.getElementById("reseau").hidden = !horsLigne;
}

/* Eticalsearch — interface. Aucune dépendance, aucune ressource tierce.
   Tout le texte venant des données passe par textContent (jamais innerHTML). */
"use strict";

const GENRES = {
  media: "média", organisation: "organisation", personne: "personne",
  marque: "marque", produit: "produit",
};
const NATURES = {
  capital: "capital", controle: "contrôle", participation: "participation", marque: "marque",
};
// bases collaboratives des produits (Open Food Facts et ses bases sœurs)
const BASES_PRODUITS = {
  openfoodfacts: "Open Food Facts", openbeautyfacts: "Open Beauty Facts",
  openproductsfacts: "Open Products Facts", openpetfoodfacts: "Open Pet Food Facts",
};
const SOURCES_COURTES = {
  mdiplo: "mdiplo", carte2025: "carte 2025", sirene: "Sirene", bodacc: "BODACC",
  inpi: "registre (INPI)", wikidata: "Wikidata", ...BASES_PRODUITS,
};
const MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août",
  "sept.", "oct.", "nov.", "déc."];

/* h("p", {class: "x"}, "texte", autreNoeud) */
function h(tag, attrs, ...enfants) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    // largeur en % : par le DOM (CSSOM), permis par la politique de sécurité,
    // contrairement à un attribut style
    else if (k === "largeur") el.style.width = `${Number(v)}%`;
    else el.setAttribute(k, v);
  }
  for (const e of enfants.flat(Infinity)) {
    if (e === null || e === undefined || e === false) continue;
    el.append(e instanceof Node ? e : document.createTextNode(String(e)));
  }
  return el;
}

async function api(chemin, methode = "GET", corps) {
  const options = { method: methode, headers: { Accept: "application/json" } };
  if (corps !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(corps);
  }
  const r = await fetch(chemin, options);
  const reponse = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(reponse.erreur || `erreur ${r.status}`);
  return reponse;
}

const lienFiche = (ref) => h("a", { href: `fiche.html?id=${encodeURIComponent(ref.id)}` }, ref.nom);
const badgeGenre = (g) => h("span", { class: "genre" }, GENRES[g] || g || "?");
const nomSource = (id) => SOURCES_COURTES[id] || id;
function dateCourte(iso) {
  const [a, m] = iso.split("-");
  return `${MOIS_COURTS[Number(m) - 1]} ${a}`;
}
function part(p) {
  return h("span", { class: p.min === null ? "part non-chiffree" : "part" }, p.texte);
}

/* ---------- page de recherche ---------- */

function pageRecherche() {
  const champ = document.getElementById("q");
  const etat = document.getElementById("etat");
  const liste = document.getElementById("resultats");
  const repli = document.getElementById("repli");
  let minuteur = null;
  let derniere = 0;

  async function lancer(q) {
    const numero = ++derniere;
    const url = new URL(location.href);
    if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
    history.replaceState(null, "", url);
    document.body.classList.toggle("en-recherche", !!q.trim());
    repli.replaceChildren();
    if (!q.trim()) { liste.replaceChildren(); etat.textContent = ""; return; }
    if (ressembleIsbn(q)) { await chercherLivre(q, numero); return; }
    etat.textContent = "Recherche…";
    try {
      const d = await api(`/api/recherche?q=${encodeURIComponent(q)}`);
      if (numero !== derniere) return; // une frappe plus récente a pris le relais
      const ligne = (r) => h("li", { class: r.dossier ? "dossier" : null },
        h("a", { href: `fiche.html?id=${encodeURIComponent(r.id)}` },
          h("span", { class: "nom" }, r.nom),
          badgeGenre(r.genre),
          r.approximatif ? h("span", { class: "note" }, "nom approchant") : null,
          r.dossier ? h("span", { class: "badge badge-dossier" }, "Dossier documenté") : null,
          r.detail ? h("span", { class: "detail" }, r.detail) : null));
      const principaux = d.resultats.filter((r) => !r.secondaire);
      const autres = d.resultats.filter((r) => r.secondaire);
      const e = d.enseigne;
      const blocEnseigne = !e ? "" : (() => {
        const sous = h("ul", { class: "resultats" });
        const det = h("details", {},
          h("summary", {}, `${e.societes} sociétés exploitent un magasin sous l'enseigne `
            + e.formes.map((f) => `« ${f} »`).join(", ") + (e.formes.length > 1 ? " ou voisine" : "")),
          h("p", { class: "note" }, "Ce sont des sociétés distinctes, souvent des commerçants indépendants associés ou franchisés : "
            + "chacune a son propre nom légal et ses propres propriétaires. La tête du réseau n'en fait pas partie."),
          sous);
        det.addEventListener("toggle", async () => {
          if (!det.open || sous.childElementCount) return;
          sous.append(h("li", { class: "note" }, "Chargement…"));
          try {
            const r = await api(`/api/recherche?q=${encodeURIComponent(q)}&enseigne=true&taille=50`);
            sous.replaceChildren(...r.resultats.map(ligne),
              e.societes > r.resultats.length ? h("li", { class: "note" }, `… et ${e.societes - r.resultats.length} autres.`) : "");
          } catch (err) { sous.replaceChildren(h("li", { class: "note" }, `Impossible : ${err.message}`)); }
        });
        // tête du réseau selon Wikidata (lu dans notre index, jamais en direct)
        const fiche = (x) => h("a", { href: `fiche.html?id=${encodeURIComponent(x.id)}` }, x.nom);
        const reseaux = (e.reseau || []).map((r) => r.source === "relu" ? h("div", { class: "reseau" },
          h("p", {}, "Réseau : ", h("strong", {}, r.enseigne.nom), " → ",
            r.chaine[0].map((d, i) => [i ? ", " : "", fiche(d), d.qualificatif ? h("span", { class: "note" }, ` (${d.qualificatif})`) : ""])),
          r.structure ? h("p", { class: "note" }, r.structure, " Forme coopérative établie par Sirene ; réseau relu à la main.") : null)
          : h("p", { class: "reseau" },
          "Réseau : ", fiche(r.enseigne),
          r.chaine.map((niveau) => [" → ", niveau.map((d, i) => [i ? ", " : "", fiche(d),
            d.qualificatif ? h("span", { class: "note" }, ` (${d.qualificatif})`) : ""])]),
          h("span", { class: "note" }, " (Wikidata" + (r.enseigne.qid ? `, ${r.enseigne.qid}` : "") + ")")));
        if (reseaux.length > 1) reseaux.unshift(h("p", { class: "note" },
          "Wikidata a plusieurs éléments à ce nom ; chacun est donné tel quel :"));
        return h("li", { class: "autres" }, reseaux, det);
      })();
      // le groupe des magasins juste après le meilleur résultat, pas en bas de page
      const lignes = principaux.map(ligne);
      liste.replaceChildren(...lignes.slice(0, 1), blocEnseigne, ...lignes.slice(1),
        autres.length ? h("li", { class: "autres" }, h("details", { open: principaux.length ? null : "" },
          h("summary", {}, `Autres sociétés au nom proche : holdings, sociétés familiales ou patrimoniales (${autres.length})`),
          h("p", { class: "note" }, "Elles détiennent souvent d'autres sociétés sans rien vendre elles-mêmes. "
            + "Utiles pour remonter une chaîne, rarement ce qu'on cherche en premier."),
          h("ul", { class: "resultats" }, autres.map(ligne)))) : "");
      etat.textContent = d.message || (!principaux.length && !autres.length && e ? "" : `${principaux.length || autres.length} résultat${(principaux.length || autres.length) > 1 ? "s" : ""}`
        + (principaux.length && autres.length ? `, et ${autres.length} holding${autres.length > 1 ? "s" : ""} ou société${autres.length > 1 ? "s" : ""} patrimoniale${autres.length > 1 ? "s" : ""}` : ""));
      if (!d.resultats.length && !e) {
        const r = await api(`/api/repli?nom=${encodeURIComponent(q)}`);
        if (numero === derniere) repli.replaceChildren(...blocRepli(r, "Chercher sur le web"));
      }
    } catch (e) {
      if (numero === derniere) etat.textContent = `Recherche impossible : ${e.message}`;
    }
  }

  async function chercherLivre(q, numero) {
    etat.textContent = "Recherche du livre…";
    let d;
    try {
      d = await api(`/api/isbn/${encodeURIComponent(q.replace(/[\s-]/g, ""))}`);
    } catch (e) {
      if (numero === derniere) { liste.replaceChildren(); etat.textContent = e.message; }
      return;
    }
    if (numero !== derniere) return;
    etat.textContent = "";
    const l = d.livre;
    const carte = h("li", { class: "livre" },
      h("p", { class: "livre-isbn" }, `ISBN ${d.isbn_affiche}`),
      l ? [h("p", { class: "livre-titre" }, l.titre || "Titre non renseigné",
             l.auteurs.length ? h("span", { class: "note" }, ` · ${l.auteurs.join(", ")}`) : null),
           h("p", { class: "note" }, `Éditeur : ${l.editeur || "non renseigné"}${l.date ? ` · ${l.date}` : ""} · `,
             l.url ? h("a", { href: l.url, target: "_blank", rel: "noopener" }, "notice de la Bibliothèque nationale de France")
                   : "notice de la Bibliothèque nationale de France",
             `, consultée le ${dateFr(d.consulte_le)}.`)]
        : h("p", { class: "note" }, "Ce livre n'a pas été trouvé au catalogue de la Bibliothèque nationale de France."),
      d.editeur ? h("p", { class: "livre-editeur" }, "Éditeur dans nos sources : ", lienFiche(d.editeur),
        h("span", { class: "note" }, ` (préfixe ISBN ${d.editeur.prefixe}, ${d.editeur.par}).`)) : null,
      !d.editeur && d.candidats.length ? [h("p", {}, d.livre ? "Éditeurs au nom proche, à vérifier :" : "Éditeurs possibles, à vérifier :"),
        h("ul", { class: "resultats" }, d.candidats.map((c) => h("li", {},
          h("a", { href: `fiche.html?id=${encodeURIComponent(c.id)}` }, h("span", { class: "nom" }, c.nom),
            c.detail ? h("span", { class: "detail" }, c.detail) : null))))] : null,
      !d.editeur && !d.candidats.length ? h("p", {}, "Éditeur non retrouvé dans nos sources.") : null,
      !d.editeur && l?.editeur_nom ? h("p", {}, h("a", { href: `./?q=${encodeURIComponent(l.editeur_nom)}` },
        `Chercher « ${l.editeur_nom} » parmi les sociétés`)) : null,
      h("p", { class: "note" }, "Le numéro est transmis à la BnF par notre serveur, sans rien qui vous identifie, et n'est pas gardé."));
    liste.replaceChildren(carte);
    if (!d.editeur) return;
    try {
      const f = await api(`/api/entite/${encodeURIComponent(d.editeur.id)}`);
      if (numero !== derniere) return;
      carte.append(f.en_bref ? blocReponse(f) : h("p", { class: "etat" }, "Aucun détenteur connu de cet éditeur dans nos sources. ",
        "La fiche peut en chercher au registre."),
        h("p", {}, h("a", { href: `fiche.html?id=${encodeURIComponent(d.editeur.id)}` }, "Fiche complète de l'éditeur →")));
    } catch (e) { /* la carte du livre suffit */ }
  }

  // Scan du code-barres : détecteur du navigateur seulement (aucune bibliothèque tierce)
  if ("BarcodeDetector" in window && navigator.mediaDevices?.getUserMedia) {
    const bouton = h("button", { type: "button", class: "scanner secondaire" }, "Scanner le code-barres d'un livre");
    document.querySelector("#formulaire .champ").after(bouton);
    bouton.addEventListener("click", () => scanner((code) => { champ.value = code; lancer(code); }));
  }

  champ.addEventListener("input", () => {
    clearTimeout(minuteur);
    minuteur = setTimeout(() => lancer(champ.value), 200);
  });
  document.getElementById("formulaire").addEventListener("submit", (ev) => {
    ev.preventDefault();
    clearTimeout(minuteur);
    lancer(champ.value);
  });
  const q = new URLSearchParams(location.search).get("q");
  if (q) { champ.value = q; lancer(q); }
  vitrineDossiers();
}

/* Accueil : les dossiers documentés, en cartes */
async function vitrineDossiers() {
  const zone = document.getElementById("liste-dossiers");
  if (!zone) return;
  let liste;
  try { liste = await api("/api/dossiers"); } catch (e) { zone.replaceChildren(h("p", { class: "etat" }, `Dossiers indisponibles : ${e.message}`)); return; }
  zone.replaceChildren(...liste.map((d) => h("a", { class: "carte-dossier", href: `fiche.html?id=${encodeURIComponent(d.sujet.id)}#reproches` },
    h("span", { class: "sujet" }, d.sujet.nom),
    h("p", { class: "titre" }, d.titre),
    spectre(d.preuves),
    comptePreuves(d.preuves, d.contestes),
    h("span", { class: "pied-carte" }, h("span", {}, `${d.points} point${d.points > 1 ? "s" : ""}`), h("span", {}, `relu le ${dateSouple(d.relu_le)}`)))),
  h("div", { class: "carte-dossier vide" },
    h("p", {}, h("strong", {}, "D'autres dossiers suivront."), " Chacun est relu par une seconde personne, liens ouverts, avant publication."),
    h("p", { class: "note" }, "En attendant, chaque fiche propose des recherches préparées « Que reproche-t-on à… ? ».")));
}

const ressembleIsbn = (q) => /^(97[89]\d{10}|\d{9}[\dXx])$/.test(q.replace(/[\s-]/g, ""));

async function scanner(trouve) {
  let flux;
  try {
    flux = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
  } catch (e) {
    alert("Caméra indisponible. Tapez les chiffres sous le code-barres.");
    return;
  }
  const video = h("video", { playsinline: "", muted: "", class: "scan-video" });
  const fermer = h("button", { type: "button" }, "Fermer");
  const fond = h("div", { class: "scan", role: "dialog", "aria-label": "Scanner le code-barres d'un livre" },
    video, h("p", {}, "Visez le code-barres au dos du livre."), fermer);
  document.body.append(fond);
  video.srcObject = flux;
  await video.play();
  const detecteur = new BarcodeDetector({ formats: ["ean_13"] });
  let actif = true;
  const arreter = () => { actif = false; flux.getTracks().forEach((t) => t.stop()); fond.remove(); };
  fermer.addEventListener("click", arreter);
  while (actif) {
    try {
      const codes = await detecteur.detect(video);
      const livre = codes.find((c) => /^97[89]\d{10}$/.test(c.rawValue));
      if (livre) { arreter(); trouve(livre.rawValue); return; }
    } catch (e) { /* image pas encore prête */ }
    await new Promise((r) => setTimeout(r, 250));
  }
}

/* ---------- repli web ---------- */

const TYPES_REQUETE = {
  generale: "Recherche générale",
  sources_choisies: "Dans des sources choisies",
  simplifiee: "Version simplifiée (moteurs qui ne comprennent pas « OR »)",
};

function blocRepli(r, titre, niveau = "h2") {
  const intention = (i, ouverte) => h("details", { class: "carte", open: ouverte ? "" : null },
    h("summary", {}, i.titre),
    i.requetes.map((q) => h("div", { class: "requete" },
      h("p", { class: "note" }, `${TYPES_REQUETE[q.type] || q.type} : `, h("code", {}, q.texte)),
      h("p", { class: "moteurs" }, q.liens.map((l) =>
        h("a", { class: "bouton-lien", href: l.url, rel: "noopener noreferrer", target: "_blank" }, l.nom))))));
  return [
    h(niveau, {}, titre),
    h("p", { class: "note" },
      "Ces liens ouvrent un moteur de recherche externe dans votre navigateur. Eticalsearch ne lui ",
      "transmet rien ; le moteur reçoit seulement la requête affichée. Les résultats ne sont ni ",
      "vérifiés ni classés par Eticalsearch."),
    ...r.intentions.map((i, n) => intention(i, n === 0)),
  ];
}

/* ---------- dossiers : ce qui est reproché, par qui, avec quelle preuve ---------- */

// dates partielles : « 2026 », « avr. 2026 », « 28/05/2025 »
const dateSouple = (d) => (d.length === 10 ? dateFr(d) : d.length === 7 ? dateCourte(d) : d);
const LECTURES = { partielle: "lu en partie", indirecte: "connu par un autre média" };

const lienSource = (s) => [h("a", { href: s.url, rel: "noopener noreferrer", target: "_blank" }, s.nom),
  ` (${s.auteur}, ${dateSouple(s.date)}${LECTURES[s.lecture] ? ` ; ${LECTURES[s.lecture]}` : ""})`];

const lignesSources = (sources) => h("ul", { class: "liste-simple source" }, sources.map((s) => h("li", {}, lienSource(s))));

const ORDRE_PREUVES = ["reconnu", "officiel", "presse", "denonce"];
const PREUVES_COURTES = {
  reconnu: (n) => `${n} reconnu${n > 1 ? "s" : ""} par l'entreprise`,
  officiel: (n) => `${n} établi${n > 1 ? "s" : ""} par une institution`,
  presse: (n) => `${n} rapporté${n > 1 ? "s" : ""} par la presse`,
  denonce: (n) => `${n} dénoncé${n > 1 ? "s" : ""} par des organisations`,
};
const VISES_COURTS = {
  groupe: "Vise l'entreprise elle-même",
  partenaire: "Vise un partenaire",
  actionnaire_partenaire: "Vise l'actionnaire d'un partenaire",
};

const comptesPreuves = (points) => Object.fromEntries(ORDRE_PREUVES
  .map((k) => [k, points.filter((p) => p.preuve === k).length]).filter(([, n]) => n));

/* barre des points par type de preuve : une répartition, pas une note */
const spectre = (preuves) => h("div", { class: "spectre", role: "img",
  "aria-label": ORDRE_PREUVES.filter((k) => preuves[k]).map((k) => PREUVES_COURTES[k](preuves[k])).join(", ") },
ORDRE_PREUVES.filter((k) => preuves[k]).map((k) => h("span", { class: `s-${k}`, largeur: (100 * preuves[k]) / Object.values(preuves).reduce((a, b) => a + b, 0) })));

const comptePreuves = (preuves, contestes) => h("ul", { class: "compte-preuves" },
  ORDRE_PREUVES.filter((k) => preuves[k]).map((k) => h("li", { class: `c-${k}` }, PREUVES_COURTES[k](preuves[k]))),
  contestes ? h("li", { class: "c-conteste" }, `${contestes} contesté${contestes > 1 ? "s" : ""} par l'entreprise`) : null);

function blocPoint(p) {
  return h("li", { class: `point p-${p.preuve}`, "data-vise": p.vise },
    h("p", { class: "point-badges" },
      h("span", { class: `badge badge-p-${p.preuve}` }, p.preuve_libelle),
      p.conteste ? h("span", { class: "badge badge-conteste" }, "Contesté") : null,
      h("span", { class: `badge badge-vise vise-${p.vise}`, title: p.vise_libelle }, VISES_COURTS[p.vise] || p.vise_libelle),
      p.date ? h("span", { class: "date" }, dateSouple(p.date)) : null),
    h("p", { class: "point-texte" }, p.texte),
    h("p", { class: "qui" }, "Qui a agi : ", h("strong", {}, p.acteur), `. ${p.vise_libelle}.`),
    p.reponses.map((r) => h("div", { class: "reponse-visee" },
      h("p", { class: "qui-repond" }, `Réponse · ${r.par} · ${dateSouple(r.date)}`),
      h("p", {}, r.texte),
      h("p", { class: "source" }, lienSource(r.source)))),
    p.reserve ? h("p", { class: "reserve" }, h("strong", {}, "À savoir : "), p.reserve) : null,
    h("details", {}, h("summary", {}, `Source${p.sources.length > 1 ? "s" : ""} (${p.sources.length})`), lignesSources(p.sources)));
}

/* Filtre des points selon qui est visé : l'entreprise, ou ses partenaires */
function filtresVises(points, liste) {
  const groupe = points.filter((p) => p.vise === "groupe").length;
  const autres = points.length - groupe;
  if (!groupe || !autres) return null;
  const choix = [["tous", "Tous", points.length], ["groupe", "L'entreprise elle-même", groupe], ["partenaires", "Ses partenaires", autres]];
  const boutons = choix.map(([cle, texte, n]) => {
    const b = h("button", { type: "button", "aria-pressed": cle === "tous" ? "true" : "false" }, texte, h("span", { class: "compte" }, ` ${n}`));
    b.addEventListener("click", () => {
      boutons.forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
      for (const li of liste.children) {
        const v = li.dataset.vise;
        li.hidden = cle === "groupe" ? v !== "groupe" : cle === "partenaires" ? v === "groupe" : false;
      }
    });
    return b;
  });
  return h("div", { class: "filtres", role: "group", "aria-label": "Filtrer les points selon qui est visé" }, boutons);
}

function blocDossier(d) {
  const preuves = comptesPreuves(d.points);
  const contestes = d.points.filter((p) => p.conteste).length;
  const liste = h("ol", { class: "points" }, d.points.map(blocPoint));
  return h("article", { class: "dossier" },
    h("header", { class: "dossier-tete" },
      h("h3", {}, d.titre),
      d.via ? h("p", { class: "note" }, "Ce dossier concerne ", lienFiche(d.via), ", présent dans la chaîne de détention.") : null,
      spectre(preuves), comptePreuves(preuves, contestes)),
    d.appels.map((a) => h("div", { class: "appel" },
      h("p", { class: "surtitre" }, `Appel au boycott depuis le ${dateSouple(a.date)}`),
      h("p", {}, h("strong", {}, a.par), `. Demande : ${a.demande}.`),
      h("p", { class: "source" }, "Sources : ", a.sources.map((s, i) => [i ? ", " : "", h("a", { href: s.url, rel: "noopener noreferrer", target: "_blank" }, s.auteur)])))),
    d.chaine.length ? [h("h4", { class: "surtitre" }, "Qui est relié à qui"),
      h("ul", { class: "reliee" }, d.chaine.map((m) => h("li", {},
        h("span", { class: "noeud" }, m.de), h("span", { class: "relation" }, m.relation), h("span", { class: "noeud" }, m.vers),
        h("a", { class: "source", href: m.source.url, rel: "noopener noreferrer", target: "_blank" }, "source"))))] : null,
    h("h4", { class: "surtitre" }, "Ce qui est dénoncé, point par point"),
    filtresVises(d.points, liste),
    liste,
    d.non_etabli.length ? h("div", { class: "non-etabli" }, h("h3", {}, "Ce que les sources n'établissent pas"),
      h("ul", {}, d.non_etabli.map((t) => h("li", {}, t)))) : null,
    h("p", { class: "note" }, `Dossier relu le ${dateSouple(d.relu_le)}. Il rapporte des accusations et des réponses, sans verdict.`));
}

/* Articles de notre index : titre et chapô repris avec l'accord ou la licence du site */
function blocArticles(f) {
  const groupes = f.articles || [];
  if (!groupes.length) return [];
  const ligne = (a) => h("li", {},
    h("a", { class: "nom", href: a.url, rel: "noopener", target: "_blank" }, a.titre),
    a.resume ? h("p", {}, a.resume) : null,
    h("p", { class: "source" }, `${a.mention}, ${a.date ? dateFr(a.date) : "date non indiquée par le site"}`,
      a.mots.length ? ` · mots repérés : ${a.mots.join(", ")}` : ""));
  return [
    h("h3", {}, "Dans la presse"),
    h("p", { class: "note" }, "Articles où le nom apparaît, retrouvés automatiquement. Être cité ne veut pas dire être mis en cause : ",
      "lisez l'article. Peu de sites sont lus pour l'instant ; une absence ne veut rien dire."),
    ...groupes.map((g) => h("div", { class: "carte" },
      h("p", {}, "Articles qui citent ", h("strong", {}, g.entite.id === f.entite.id ? g.entite.nom : lienFiche(g.entite)),
        g.entite.id === f.entite.id ? "" : " (détenteur)"),
      h("ul", { class: "articles" }, g.articles.map(ligne)))),
  ];
}

/* Recherche préréglée « Que reproche-t-on à… ? » : l'entité, puis ses détenteurs.
   Un bouton par moteur ; le texte exact envoyé au moteur reste consultable. */
function blocControverses(f) {
  const de = (r) => (r ? r.intentions.filter((i) => i.intention === "controverses") : []);
  const liste = [...de(f.repli), ...(f.repli_detenteurs || []).flatMap(de)];
  if (!liste.length) return [];
  const boutons = (q) => h("span", { class: "moteurs" }, q.liens.map((l) =>
    h("a", { class: "bouton-lien", href: l.url, rel: "noopener noreferrer", target: "_blank" }, l.nom)));
  const ligne = (i, n) => {
    const q = (t) => i.requetes.find((x) => x.type === t);
    return h("li", {},
      h("div", { class: "cible-tete" }, h("strong", {}, i.titre), n ? h("span", { class: "note" }, "détenteur") : null),
      q("generale") ? h("div", { class: "cible-ligne" }, h("span", { class: "note" }, "Tout le web"), boutons(q("generale"))) : null,
      q("sources_choisies") ? h("div", { class: "cible-ligne" }, h("span", { class: "note" }, "Presse d'enquête, ONG"), boutons(q("sources_choisies"))) : null,
      h("details", {}, h("summary", {}, "Voir la recherche envoyée"),
        i.requetes.map((x) => h("div", { class: "requete" },
          h("p", { class: "note" }, `${TYPES_REQUETE[x.type] || x.type} : `, h("code", {}, x.texte)),
          x.type === "simplifiee" ? boutons(x) : null))));
  };
  return [
    (f.dossiers || []).length ? h("h3", {}, "Chercher d'autres reproches") : null,
    h("p", { class: "note" }, "Recherches préparées, à ouvrir dans un moteur externe. Eticalsearch ne lui transmet rien d'autre "
      + "que la requête ; les résultats ne sont pas vérifiés."),
    h("ul", { class: "cibles" }, ligne(liste[0], 0)),
    liste.length > 1 ? h("details", { class: "autres-cibles" },
      h("summary", {}, `Chercher aussi chez ${liste.length > 2 ? `ses ${liste.length - 1} détenteurs` : "son détenteur"} : `,
        liste.slice(1).map((i) => i.titre.replace(/^Que reproche-t-on à (.*) \?$/, "$1")).join(", ")),
      h("ul", { class: "cibles" }, liste.slice(1).map((i, n) => ligne(i, n + 1)))) : null,
  ].filter(Boolean);
}

/* ---------- fiche ---------- */

function messagesAnciennete(f) {
  // un seul encadré par source, même si beaucoup de maillons la citent
  const parSource = new Map();
  const noter = (source, anc) => {
    if (anc && anc.message && !parSource.has(source)) parSource.set(source, anc);
  };
  for (const t of f.detention.tetes)
    for (const c of t.chemins) for (const m of c.maillons) noter(m.source, m.anciennete);
  for (const m of f.detient) noter(m.source, m.anciennete);
  for (const c of f.comparaisons) noter(c.source, c.anciennete);
  return [...parSource].map(([source, anc]) => h("div", { class: "encadre" },
    h("p", {}, h("strong", {}, `${nomSource(source)} : `), anc.texte),
    h("p", {}, anc.message)));
}

function blocChaine(c) {
  // c.entites va de la tête à l'entité ; c.maillons[i] relie entites[i] à entites[i+1]
  return h("ol", { class: "chaine" }, c.entites.map((e, i) => {
    const m = c.maillons[i];
    return h("li", {},
      lienFiche(e),
      m ? h("div", { class: "maillon" },
        m.part.min === null
          ? [`${NATURES[m.nature] || m.nature} sur ${m.vers.nom}, `, part(m.part)]
          : ["détient ", part(m.part), ` de ${m.vers.nom}`],
        h("div", { class: "anciennete" },
          `${nomSource(m.source)}, données de ${dateCourte(m.date)}`,
          m.qualificatif ? ` — « ${m.qualificatif}${m.valeur_brute ? " " + m.valeur_brute : ""} »` : ""))
        : null);
  }));
}

function blocTete(t) {
  const parts = t.chemins.map((c) => c.part);
  return h("div", { class: "carte" },
    h("div", { class: "tete" },
      h("span", { class: "nom" }, lienFiche(t.entite), " ", badgeGenre(t.entite.genre)),
      parts.length === 1 ? part(parts[0]) : h("span", { class: "note" }, `${parts.length} chemins`)),
    parts.length > 1 ? h("p", { class: "note" },
      "Plusieurs chemins mènent à ce détenteur ; leurs parts ne sont pas additionnées, ",
      "car rien ne garantit qu'ils sont distincts.") : null,
    t.chemins.map((c, i) => h("details", { open: t.chemins.length === 1 ? "" : null },
      h("summary", {},
        t.chemins.length > 1 ? `Chemin ${i + 1} : ` : "Chaîne maillon par maillon",
        t.chemins.length > 1 ? part(c.part) : null),
      blocChaine(c))),
    parts.some((p) => p.min === null) ? h("p", { class: "note" },
      `Part non chiffrée : au moins un maillon est un « contrôle » ou une « participation » `,
      `sans pourcentage connu. Ce n'est pas 100 %.`) : null);
}

function blocComparaison(c) {
  const classe = c.statut === "desaccord" ? "encadre desaccord"
    : c.statut === "concordant" ? "encadre concordant" : "encadre";
  return h("div", { class: classe },
    h("p", {}, h("strong", {}, c.explication)),
    h("p", {}, `Selon la ${nomSource(c.source)} : « ${c.texte} »`),
    h("p", { class: "source" }, c.anciennete.texte),
    c.tetes.length ? h("p", {}, "Têtes de la chaîne de détention : ",
      c.tetes.map((t, i) => [i ? ", " : "", lienFiche(t)])) : null,
    c.non_rapproches.length ? h("p", { class: "note" },
      `Non rapproché d'une entité connue : ${c.non_rapproches.join(" ; ")}`) : null);
}

const dateFr = (iso) => iso.slice(0, 10).split("-").reverse().join("/");

function blocIdentite(s, source) {
  const ligne = (titre, valeur) => valeur ? [h("dt", {}, titre), h("dd", {}, valeur)] : null;
  return h("div", { class: "carte" },
    h("dl", { class: "identite" },
      ligne("SIREN", s.siren.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3")),
      ligne("Activité", `${s.activite_libelle} (${s.activite})`),
      ligne("Forme", s.categorie_juridique_libelle),
      ligne("Créée le", s.date_creation ? dateFr(s.date_creation) : null),
      ligne("Effectif", s.effectif + (s.annee_effectif ? ` (${s.annee_effectif})` : "")),
      ligne("Catégorie", s.categorie_entreprise),
      ligne("Économie sociale et solidaire", s.ess ? "oui" : null),
      ligne("Société à mission", s.societe_mission ? "oui" : null)),
    h("p", { class: "source" },
      source ? `Sirene (Insee), données du ${dateFr(source.date_donnees)}. ` : "Sirene (Insee). ",
      h("a", { href: `https://annuaire-entreprises.data.gouv.fr/entreprise/${encodeURIComponent(s.siren)}`,
        rel: "noopener noreferrer" }, "Fiche officielle")));
}

function blocRegistreIdentite(r, siren, avecSiren) {
  const ligne = (titre, valeur) => valeur ? [h("dt", {}, titre), h("dd", {}, valeur)] : null;
  const montant = (x) => x.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
  return h("div", { class: "carte" },
    h("dl", { class: "identite" },
      avecSiren ? ligne("SIREN", siren.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3")) : null,
      ligne("Capital", r.capital !== null && r.capital !== undefined
        ? `${montant(r.capital)} ${r.devise || ""}`.trim() : null),
      ligne("Associé unique", r.associe_unique === true ? "oui"
        : r.associe_unique === false ? "non (plusieurs associés)" : null)),
    h("p", { class: "source" },
      `Registre national des entreprises (INPI)${r.mis_a_jour ? `, mis à jour le ${dateFr(r.mis_a_jour)}` : ""}. `,
      h("a", { href: `https://data.inpi.fr/entreprises/${encodeURIComponent(siren)}`,
        rel: "noopener noreferrer", target: "_blank" }, "Voir sur data.inpi.fr")));
}

function blocFait(f) {
  return h("div", { class: "carte" },
    f.preuve ? h("p", { class: "fait-tete" }, badgePreuve(f.preuve),
      f.libelle ? h("span", { class: "fait-libelle" }, ` ${f.libelle}`) : null) : null,
    h("p", {}, f.texte),
    f.via ? h("p", { class: "note" }, f.rubrique ? "Chez le détenteur " : "Hérité de ", lienFiche(f.via)) : null,
    f.sur ? h("p", { class: "note" }, f.sur.genre === "produit" ? "Sur son produit " : "Sur sa marque ", lienFiche(f.sur)) : null,
    f.source === "bodacc" && f.references.length ? h("p", { class: "note" }, "Société citée : ",
      f.references.flatMap((r) => r.entites).map((x, i) => [i ? ", " : "", lienFiche(x)])) : null,
    f.source === "inpi" && f.nature === "rne_role" && f.references.length ? h("p", { class: "note" },
      "Société : ", f.references.flatMap((r) => r.entites).map((x, i) => [i ? ", " : "", lienFiche(x)])) : null,
    f.source === "inpi" && f.nature === "rne_dirigeants" ? h("p", { class: "note" },
      "Fiches : ", f.references.flatMap((r) => r.entites).map((x, i) => [i ? ", " : "", lienFiche(x)])) : null,
    h("p", { class: "source" }, sourceFait(f),
      f.nature === "proprietaire_final" ? " Propriétaire final déclaré." : "",
      f.url ? h("a", f.source === "inpi"
        // CGU de data.inpi.fr, art. 8.1 : source citée, nouvelle fenêtre
        ? { href: f.url, rel: "noopener noreferrer", target: "_blank" }
        : { href: f.url, rel: "noopener noreferrer" },
      f.source === "inpi" ? "Voir sur data.inpi.fr" : "Voir l'annonce") : null));
}

function sourceFait(f) {
  if (f.source === "bodacc") return `BODACC, publié le ${dateFr(f.date)}. `;
  if (f.source === "inpi") {
    if (f.nature === "rne_acte" || f.nature === "rne_comptes")
      return `Registre national des entreprises (INPI), déposé le ${dateFr(f.date)}. `;
    if (f.nature === "rne_observation")
      return `Registre national des entreprises (INPI), mention du ${dateFr(f.date)}. `;
    return `Registre national des entreprises (INPI), mis à jour le ${dateFr(f.date)}. `;
  }
  return `${nomSource(f.source)}, ${f.anciennete.texte}`;
}

const VISIBLES = 5;

function groupe(liste, titre, note, plusAnciens) {
  if (!liste.length) return [];
  const sortie = [h("h3", {}, `${titre} : ${liste.length}`), h("p", { class: "note" }, note),
    ...liste.slice(0, VISIBLES).map(blocFait)];
  if (liste.length > VISIBLES) {
    sortie.push(h("details", {},
      h("summary", {}, liste.length - VISIBLES === 1
        ? `Voir ${plusAnciens[0]}` : `Voir les ${liste.length - VISIBLES} ${plusAnciens[1]}`),
      liste.slice(VISIBLES).map(blocFait)));
  }
  return sortie;
}

const DEPOTS = new Set(["rne_acte", "rne_comptes"]);

function blocFaits(faits) {
  // les annonces et les dépôts, nombreux, sont regroupés ; les autres faits d'abord
  const bodacc = faits.filter((f) => f.source === "bodacc");
  const depots = faits.filter((f) => f.source === "inpi" && DEPOTS.has(f.nature));
  const mentions = faits.filter((f) => f.nature === "rne_observation");
  const autres = faits.filter((f) => f.source !== "bodacc" && !DEPOTS.has(f.nature)
    && f.nature !== "rne_observation");
  return [
    ...autres.map(blocFait),
    ...groupe(mentions, "Mentions inscrites par le greffe (registre INPI)",
      "Recopiées telles quelles. Certaines concernent un établissement secondaire et non la "
      + "société entière (par exemple une « radiation » d'établissement).", ["la mention plus ancienne", "mentions plus anciennes"]),
    ...groupe(depots, "Actes et comptes déposés au greffe (registre INPI)",
      "Liste des documents officiels déposés. Leur contenu n'est pas recopié ici : il peut "
      + "contenir des données personnelles. Il se consulte sur data.inpi.fr (compte gratuit).",
      ["le dépôt plus ancien", "dépôts plus anciens"]),
    ...groupe(bodacc, "Annonces légales (BODACC)",
      "Événements légaux publiés au BODACC : création, capital, administration, ventes, "
      + "procédures. Le BODACC ne publie pas les actionnaires.", ["l'annonce plus ancienne", "annonces plus anciennes"]),
  ];
}

/* ---------- fiche : réponse d'abord, répartition, faits par thème ---------- */

// morceaux de phrase : texte ou référence d'entité (lien vers sa fiche)
const phrase = (morceaux) => morceaux.map((m) => (typeof m === "string" ? m : lienFiche(m)));

function enTete(e) {
  const s = (e.attributs || {}).sirene;
  const morceaux = s ? [s.activite_libelle, s.effectif, s.categorie_entreprise,
    s.date_creation ? `créée en ${s.date_creation.slice(0, 4)}` : null].filter(Boolean) : [];
  return h("header", { class: "fiche-tete" },
    h("p", { class: "surtitre" }, badgeGenre(e.genre), morceaux.join(" · ")),
    h("h1", {}, e.nom),
    e.alias.length ? h("p", { class: "alias" }, `Aussi : ${e.alias.join(", ")}`) : null);
}

/* L'essentiel en quelques cases : qui possède, ce qui est reproché, la presse, les sources */
function blocEssentiel(f, cherche) {
  const tetes = f.detention.tetes;
  const cases = [];
  if (tetes.length) {
    const seul = tetes.length === 1 && tetes[0].chemins.length === 1 ? tetes[0].chemins[0].part : null;
    cases.push(h("a", { class: "case", href: "#propriete" },
      h("p", { class: "surtitre" }, tetes.length > 1 ? "Têtes de chaîne" : "Tête de chaîne"),
      h("span", { class: "valeur" }, tetes.slice(0, 2).map((t) => t.entite.nom).join(", "),
        tetes.length > 2 ? ` et ${tetes.length - 2} autre${tetes.length > 3 ? "s" : ""}` : "",
        seul && seul.min !== null ? [" ", h("span", { class: "part" }, seul.texte)] : null),
      h("p", { class: "note" }, "Chaîne de détention et parts →")));
  } else {
    cases.push(h("a", { class: "case", href: "#propriete" },
      h("p", { class: "surtitre" }, "Qui possède"),
      h("span", { class: "valeur calme" }, cherche ? "Recherche en cours au registre…" : "Aucun détenteur recensé"),
      h("p", { class: "note" }, cherche ? "La réponse s'affichera dès qu'un lien sera prouvé." : "Ce n'est pas « sans propriétaire ». Voir pourquoi →")));
  }
  const dossiers = f.dossiers || [];
  const rub = rubriques(f);
  if (!dossiers.length && rub.reproche.length) {
    cases.push(h("a", { class: "case forte", href: "#reproches" },
      h("p", { class: "surtitre" }, "Ce qui est reproché"),
      h("span", { class: "valeur" }, `${rub.reproche.length} fait${rub.reproche.length > 1 ? "s" : ""} sourcé${rub.reproche.length > 1 ? "s" : ""}`),
      h("p", { class: "note" }, "Décisions, rappels, sanctions : chacun daté →")));
  } else if (dossiers.length) {
    const points = dossiers.flatMap((d) => d.points);
    const contestes = points.filter((p) => p.conteste).length;
    cases.push(h("a", { class: "case forte", href: "#reproches" },
      h("p", { class: "surtitre" }, dossiers.some((d) => d.via) && !dossiers.some((d) => !d.via) ? "Reproché à un détenteur" : "Ce qui est reproché"),
      h("span", { class: "valeur" }, `${points.length} point${points.length > 1 ? "s" : ""} documenté${points.length > 1 ? "s" : ""}`),
      spectre(comptesPreuves(points)), comptePreuves(comptesPreuves(points), contestes)));
  } else {
    cases.push(h("a", { class: "case", href: "#reproches" },
      h("p", { class: "surtitre" }, "Ce qui est reproché"),
      h("span", { class: "valeur calme" }, "Pas encore de dossier vérifié"),
      h("p", { class: "note" }, "Ce n'est pas « rien à signaler ». Recherches préparées →")));
  }
  cases.push(h("a", { class: "case", href: "#engagements" },
    h("p", { class: "surtitre" }, "Engagements et reconnaissances"),
    rub.engagement.length
      ? h("span", { class: "valeur" }, `${rub.engagement.length} fait${rub.engagement.length > 1 ? "s" : ""} sourcé${rub.engagement.length > 1 ? "s" : ""}`)
      : h("span", { class: "valeur calme" }, "Aucun recensé"),
    h("p", { class: "note" }, rub.engagement.length ? "Labels, statuts, démarches vérifiables →" : "Ce n'est pas « aucun engagement ».")));
  const articles = (f.articles || []).reduce((n, g) => n + g.articles.length, 0);
  if (articles) {
    cases.push(h("a", { class: "case", href: "#presse" },
      h("p", { class: "surtitre" }, "Dans la presse"),
      h("span", { class: "valeur" }, `${articles} article${articles > 1 ? "s" : ""}`),
      h("p", { class: "note" }, "Qui citent le nom : être cité n'est pas être mis en cause.")));
  }
  const dates = f.sources.map((x) => x.date_donnees).filter(Boolean).sort();
  cases.push(h("a", { class: "case", href: "#sources-fiche" },
    h("p", { class: "surtitre" }, "Sources"),
    h("span", { class: "valeur" }, `${f.sources.length} source${f.sources.length > 1 ? "s" : ""}`),
    h("p", { class: "note" }, dates.length ? `Données de ${dateCourte(dates[0])}${dates.length > 1 && dateCourte(dates.at(-1)) !== dateCourte(dates[0]) ? ` à ${dateCourte(dates.at(-1))}` : ""}` : "Dates sur chaque information")));
  return h("div", { class: "essentiel" }, cases);
}

function blocReponse(f) {
  const b = f.en_bref;
  const sourcesChaine = [...new Set(f.repartition.flatMap((r) => r.segments.map((s) => s.source)))];
  const siren = f.repartition.some((r) => r.entite.genre === "organisation");
  return h("section", { class: "reponse", "aria-labelledby": "t-reponse" },
    h("h2", { id: "t-reponse", class: "discret" }, "En bref"),
    h("p", { class: "reponse-texte" }, b.phrases.map((p, i) => [i ? " " : "", phrase(p)]),
      b.autres_tetes.length ? [" ", h("span", {}, `Autre${b.autres_tetes.length > 1 ? "s" : ""} détenteur${b.autres_tetes.length > 1 ? "s" : ""} en tête de chaîne : `,
        b.autres_tetes.map((x, i) => [i ? ", " : "", lienFiche(x)]), " (détail plus bas).")] : null),
    b.inconnus.length ? h("div", { class: "reponse-inconnu" },
      b.inconnus.map((p) => h("p", {}, phrase(p))),
      siren ? h("p", { class: "note" },
        "La liste des actionnaires d'une société non cotée n'est pas publique en France.") : null) : null,
    b.reperes.length ? h("dl", { class: "reperes" }, b.reperes.map((r) =>
      [h("dt", {}, r.titre), h("dd", {}, r.texte)])) : null,
    h("p", { class: "source" }, "D'après : ", sourcesChaine.map(nomSourceLongue).join(", "), "."));
}

const SOURCES_LONGUES = {
  inpi: "registre national des entreprises (INPI) et actes déposés au greffe",
  mdiplo: "Le Monde diplomatique et Acrimed (déc. 2024)",
  carte2025: "carte 2025 recopiée sur data.gouv.fr",
  wikidata: "Wikidata (encyclopédie collaborative)",
};
const nomSourceLongue = (id) => SOURCES_LONGUES[id] || nomSource(id);

const COULEURS = 4; // segments colorés par rang, puis cycle

function blocRepartition(r) {
  const segments = r.segments.filter((s) => s.largeur > 0 || s.largeur_possible > 0);
  // détenteurs connus mais aucune part chiffrée : ce n'est pas « inconnu »
  const sansChiffre = r.non_chiffre && !segments.length;
  const barre = h("div", { class: "barre", role: "img",
    "aria-label": r.segments.map((s) => `${s.de.nom} : ${s.part_lien}`).join(" ; ")
      + (r.inconnu > 0 ? ` ; détenteurs inconnus : jusqu'à ${String(r.inconnu).replace(".", ",")} %` : "") },
  segments.map((s, i) => [
    h("span", { class: `seg seg-${i % COULEURS}`, largeur: s.largeur },
      s.largeur >= 25 ? `${s.de.nom} · ${s.part_lien}` : ""),
    s.largeur_possible ? h("span", { class: `seg seg-${i % COULEURS} possible`, largeur: s.largeur_possible }) : null,
  ]),
  r.inconnu > 0 ? h("span", { class: "seg seg-inconnu", largeur: Math.max(0, r.inconnu - segments.reduce((t, s) => t + s.largeur_possible, 0)) },
    r.inconnu >= 30 ? (sansChiffre ? "parts non chiffrées" : "détenteurs inconnus") : "") : null);
  return h("div", { class: "carte societe" },
    h("p", { class: "societe-nom" }, lienFiche(r.entite)),
    segments.length || r.inconnu > 0 ? barre : null,
    h("ul", { class: "legende" },
      r.segments.map((s, i) => h("li", {},
        h("span", { class: `pastille seg-${i % COULEURS}${s.largeur > 0 ? "" : " vide"}` }),
        lienFiche(s.de), " : ", h("strong", {}, s.part_lien),
        s.valeur_brute && s.preuve.type === "acte" ? ` (${s.valeur_brute.split(",")[0]})` : "",
        s.part_possible ? h("div", { class: "note" }, `Jusqu'à ${String(s.part_possible).replace(".", ",")} % si aucun titre reçu n'a été cédé depuis.`) : null,
        h("div", { class: "preuve" }, badgePreuve(s.preuve), detailPreuve(s)),
        s.remarque ? h("div", { class: "encadre desaccord petit" }, h("p", {}, s.remarque)) : null)),
      r.inconnu > 0 ? h("li", {}, h("span", { class: "pastille seg-inconnu" }), sansChiffre
        ? "Parts non chiffrées : d'autres détenteurs peuvent exister."
        : `Le reste (jusqu'à ${String(r.inconnu).replace(".", ",")} %) : détenteurs inconnus`) : null));
}

const badgePreuve = (p) => h("span", { class: `badge badge-${p.type}` }, p.libelle);

function detailPreuve(s) {
  const morceaux = [];
  if (s.qualificatif && !["au moins", "égal à"].includes(s.qualificatif)) morceaux.push(s.qualificatif);
  morceaux.push(`${nomSource(s.source)}, données de ${dateCourte(s.date)}`);
  return " " + morceaux.join(" · ");
}

function legendePreuves(types) {
  const textes = {
    registre: "la société l'a déclaré elle-même au registre officiel.",
    acte: "lu automatiquement dans un document déposé au greffe ; à vérifier sur data.inpi.fr.",
    enquete: "d'après la base « Médias français : qui possède quoi ? » du Monde diplomatique et d'Acrimed.",
    wikidata: "encyclopédie collaborative, modifiable par tous ; sa source est citée sur la page de l'élément.",
    openfoodfacts: "base collaborative des produits ; la société citée est celle qui publie les fiches de la marque, parfois son distributeur en France.",
    openbeautyfacts: "base collaborative des cosmétiques, sœur d'Open Food Facts ; la société citée est celle qui publie les fiches de la marque, souvent une enseigne pour ses marques de distributeur.",
    openproductsfacts: "base collaborative des autres produits (entretien, hygiène…), sœur d'Open Food Facts ; la société citée est celle qui publie les fiches de la marque, souvent une enseigne.",
    openpetfoodfacts: "base collaborative de l'alimentation animale, sœur d'Open Food Facts ; la société citée est celle qui publie les fiches de la marque, souvent une enseigne.",
  };
  return h("div", { class: "legende-preuves note" }, [...types].filter((t) => textes[t]).map((t) =>
    h("p", {}, badgePreuve({ type: t, libelle: { registre: "Déclaré au registre", acte: "Lu dans des actes", enquete: "Enquête journalistique", wikidata: "Wikidata", ...BASES_PRODUITS }[t] }), " ", textes[t])));
}

function theme(titre, compte, contenu, ouvert) {
  return h("details", { class: "theme", open: ouvert ? "" : null },
    h("summary", {}, titre, " ", h("span", { class: compte ? "compte" : "compte vide" }, compte || "aucun fait recensé")),
    contenu);
}

const THEMES_SOCIETE = new Set(["social", "environnement", "sanitaire", "origine"]);
const DIRECTION = new Set(["rne_dirigeants", "rne_role"]);

function blocDetention(f) {
  // détail complet (chemins, parts indirectes, boucles, incohérences)
  const s = [];
  s.push(...messagesAnciennete(f));
  for (const b of f.detention.boucles) {
    s.push(h("div", { class: "encadre" },
      h("p", {}, h("strong", {}, "Détention circulaire : "),
        b.entites.map((x, i) => [i ? " ← " : "", lienFiche(x)])),
      h("p", { class: "note" }, "La chaîne revient sur elle-même ; elle n'a pas de tête.")));
  }
  for (const i of f.detention.incoherences) {
    s.push(h("div", { class: "encadre" },
      h("p", {}, h("strong", {}, "Incohérence de la source : "),
        "les détenteurs directs de ", lienFiche(i.entite),
        ` totalisent au moins ${String(i.total_min).replace(".", ",")} %.`),
      h("p", { class: "note" }, "Les données sont affichées telles quelles, sans correction.")));
  }
  if (f.detention.tronque) s.push(h("p", { class: "encadre" },
    "Liste incomplète : trop de chemins de détention pour tout afficher."));
  if (f.detention.tetes.length) {
    s.push(h("details", {}, h("summary", {}, "Parts indirectes, chemin par chemin"),
      h("p", { class: "note" }, "La part indirecte d'un chemin est le produit des parts de ses maillons."),
      f.detention.tetes.map(blocTete)));
  }
  return s;
}

/* Faits rangés par rubrique (config/faits.yaml) : les siens, puis ceux de ses
   détenteurs ; un même texte n'est montré qu'une fois. */
function rubriques(f) {
  const sortie = { reproche: [], engagement: [] };
  const vus = new Set();
  for (const x of [...f.faits.propres, ...f.faits.herites, ...(f.faits.des_marques || [])]) {
    if (!x.rubrique || vus.has(x.texte)) continue;
    vus.add(x.texte);
    sortie[x.rubrique].push(x);
  }
  return sortie;
}

function rendreFiche(f, conteneur) {
  const e = f.entite;
  document.title = `${e.nom} — Eticalsearch`;
  const cherche = enRecherche(f.registre);
  const nbPoints = (f.dossiers || []).reduce((n, d) => n + d.points.length, 0);
  const rub = rubriques(f);

  // en tête : l'entité, l'essentiel, le sommaire
  const tete = [enTete(e), blocEssentiel(f, cherche),
    h("nav", { class: "sommaire", "aria-label": "Sur cette fiche" },
      h("a", { href: "#reproches" }, "Reproches", nbPoints + rub.reproche.length ? h("span", { class: "compte" }, ` ${nbPoints + rub.reproche.length}`) : null),
      h("a", { href: "#engagements" }, "Engagements", rub.engagement.length ? h("span", { class: "compte" }, ` ${rub.engagement.length}`) : null),
      h("a", { href: "#propriete" }, "Propriété"),
      h("a", { href: "#autres" }, "Registre et vie juridique"),
      h("a", { href: "#sources-fiche" }, "Sources"))];

  // 1. ce qui est reproché à l'entité ou à ses détenteurs
  const reproches = [h("h2", {}, (f.dossiers || []).length ? `Ce qu'on reproche à ${e.nom}` : `Que reproche-t-on à ${e.nom} ?`)];
  if (!(f.dossiers || []).length && !rub.reproche.length) {
    reproches.push(h("div", { class: "rien" },
      h("p", {}, h("strong", {}, "Pas encore de dossier vérifié.")),
      h("p", { class: "note" }, "Cela ne veut pas dire qu'il n'y a rien à signaler : personne n'a encore relu les sources sur cette entité.")));
  }
  const presse = blocArticles(f);
  if (rub.reproche.length) {
    reproches.push(h("h3", {}, "Faits établis par des sources publiques"),
      h("p", { class: "note" }, "Décisions, rappels et sanctions visant la société elle-même ou un de ses détenteurs, "
        + "chacun avec sa source et sa date. Jamais une personne."),
      ...rub.reproche.slice(0, 8).map(blocFait),
      rub.reproche.length > 8 ? h("details", {}, h("summary", {}, `Voir les ${rub.reproche.length - 8} autres`),
        rub.reproche.slice(8).map(blocFait)) : null);
  }
  reproches.push(...(f.dossiers || []).map(blocDossier),
    presse.length ? h("div", { id: "presse" }, presse) : null, ...blocControverses(f));

  // 1 bis. ce que l'entreprise a fait d'éthique, au même niveau que les reproches
  const engagements = [h("h2", {}, `Engagements et reconnaissances de ${e.nom}`),
    h("p", { class: "note" }, "Labels, statuts et démarches vérifiables, établis par une institution publique "
      + "ou publiés par l'entreprise. Ce n'est pas une note : un engagement n'efface pas un reproche, et inversement.")];
  if (rub.engagement.length) engagements.push(...rub.engagement.map(blocFait));
  else engagements.push(h("div", { class: "rien" },
    h("p", {}, h("strong", {}, "Aucun engagement recensé.")),
    h("p", { class: "note" }, "Cela ne veut pas dire qu'il n'y en a pas : nos sources ne couvrent pas tous les labels.")));

  // 2. qui possède
  const sections = [h("h2", {}, `Qui possède ${e.nom} ?`)];
  if (f.registre) sections.push(h("div", { id: "registre" }, blocRegistre(f.registre)));
  if (f.en_bref) sections.push(blocReponse(f));
  else if (cherche) sections.push(h("div", { class: "reponse reponse-attente" },
    h("p", { class: "reponse-texte" }, `Qui détient ${e.nom} ? Recherche en cours au registre…`),
    h("p", { class: "note" }, "La réponse s'affichera ici dès qu'une société de la chaîne sera prouvée.")));
  else sections.push(h("div", { class: "encadre" },
    h("p", {}, h("strong", {}, `Qui détient ${e.nom} ? `), f.detention.message),
    f.detention.precision ? h("p", {}, f.detention.precision) : null));

  // désaccords entre sources : à ne pas manquer
  const graves = f.comparaisons.filter((c) => c.statut !== "concordant");
  if (graves.length) sections.push(...graves.map(blocComparaison));

  // sans détenteur connu, les recherches sur le web viennent tout de suite
  if (!f.detention.detenue && f.repli) {
    const web = blocRepli({ intentions: f.repli.intentions.filter((i) => i.intention === "propriete") },
      "Chercher le propriétaire sur le web", "h3");
    // pendant la recherche au registre, le web attend, replié
    if (cherche) sections.push(h("details", { class: "theme" },
      h("summary", {}, "Chercher aussi sur le web, sans attendre"), web));
    else sections.push(...web);
  }

  // qui détient quoi
  if (f.repartition.length) {
    sections.push(h("h3", {}, "Qui détient quoi"), ...f.repartition.map(blocRepartition),
      legendePreuves(new Set(f.repartition.flatMap((r) => r.segments.map((s) => s.preuve.type)))));
  }
  sections.push(...blocDetention(f));

  if (f.detient.length) {
    sections.push(h("h3", {}, `${e.nom} détient directement`),
      h("ul", { class: "liste-simple" }, f.detient.map((m) => h("li", {},
        lienFiche(m.vers), " — ", h("strong", {}, m.part_lien),
        m.part.min === null ? ` (${NATURES[m.nature] || m.nature})` : "",
        " ", badgePreuve(m.preuve),
        h("span", { class: "source" }, ` ${nomSource(m.source)}, ${dateCourte(m.date)}`)))));
  }
  const portefeuilles = f.portefeuille.filter((p) => p.total > 0);
  if (portefeuilles.length) {
    sections.push(h("h3", {}, "Même propriétaire"));
    for (const p of portefeuilles) {
      sections.push(h("details", {},
        h("summary", {}, `${p.tete.nom} détient aussi ${p.total} autre${p.total > 1 ? "s" : ""} entité${p.total > 1 ? "s" : ""}`),
        h("ul", { class: "liste-simple" }, p.entites.map((x) => h("li", {}, lienFiche(x), " ", badgeGenre(x.genre)))),
        p.total > p.entites.length ? h("p", { class: "note" }, `… et ${p.total - p.entites.length} autres.`) : null));
    }
  }

  // 3. le reste, rangé par thème
  const propres = f.faits.propres.filter((x) => !x.rubrique);
  const capital = propres.filter((x) => x.theme === "capital");
  const direction = propres.filter((x) => DIRECTION.has(x.nature));
  const societe = propres.filter((x) => THEMES_SOCIETE.has(x.theme));
  const juridique = propres.filter((x) => x.theme === "juridique" && !DIRECTION.has(x.nature));
  const concordants = f.comparaisons.filter((c) => c.statut === "concordant");
  const intentions = f.repli ? f.repli.intentions : [];
  const repliDe = (noms) => intentions.filter((i) => noms.includes(i.intention));

  const autres = [h("h2", {}, "Ce qu'on sait d'autre")];
  // un même fait peut venir de deux détenteurs (ex. apport cité chez les deux sociétés)
  const vus = new Set(capital.map((x) => x.texte));
  const herites = f.faits.herites.filter((x) => !x.rubrique && !vus.has(x.texte) && vus.add(x.texte));
  const nbCapital = capital.length + herites.length + concordants.length;
  autres.push(theme("Propriété et capital", nbCapital ? String(nbCapital) : null, [
    ...concordants.map(blocComparaison),
    ...capital.map(blocFait),
    herites.length ? h("h3", {}, "Chez les détenteurs") : null,
    ...herites.map(blocFait),
    !nbCapital ? h("p", { class: "note" }, AUCUN_FAIT) : null,
  ], true));
  // un seul fait liste tous les dirigeants : pas de compte trompeur
  if (direction.length) autres.push(theme("Dirigeants", " ", direction.map(blocFait)));
  const compter = (n, mot) => (n ? `${n} ${mot}${n > 1 ? "s" : ""}` : null);
  const compteJuridique = [
    compter(juridique.filter((x) => DEPOTS.has(x.nature)).length, "dépôt"),
    compter(juridique.filter((x) => x.source === "bodacc").length, "annonce"),
    compter(juridique.filter((x) => x.nature === "rne_observation").length, "mention"),
  ].filter(Boolean).join(" · ");
  autres.push(theme("Vie juridique", compteJuridique || (juridique.length ? String(juridique.length) : null),
    juridique.length ? blocFaits(juridique) : [h("p", { class: "note" }, AUCUN_FAIT)]));
  autres.push(theme("Social, environnement, sanctions, origine", societe.length ? String(societe.length) : null, [
    ...societe.map(blocFait),
    !societe.length ? h("p", { class: "note" }, AUCUN_FAIT) : null,
    ...(repliDe(["social", "environnement", "sanctions", "origine"]).length
      ? blocRepli({ intentions: repliDe(["social", "environnement", "sanctions", "origine"]) }, "Chercher sur le web") : []),
  ]));
  const sir = (e.attributs || {}).sirene;
  const rne = (e.attributs || {}).inpi;
  if (sir || rne) {
    autres.push(theme("Identité", " ", [
      sir ? blocIdentite(sir, f.sources.find((s) => s.id === "sirene")) : null,
      rne ? blocRegistreIdentite(rne, e.identifiants.siren, !sir) : null]));
  }
  if (f.detention.detenue && repliDe(["propriete"]).length) {
    autres.push(theme("Chercher la propriété sur le web", " ", blocRepli({ intentions: repliDe(["propriete"]) }, "Recherches préparées")));
  }

  const section = (id, contenu) => h("section", { id, class: "section-fiche" }, contenu.filter(Boolean));
  conteneur.replaceChildren(...tete,
    section("reproches", reproches.flat()),
    section("engagements", engagements),
    section("propriete", sections.flat()),
    section("autres", autres),
    section("sources-fiche", [h("h2", {}, "Sources de cette fiche"), listeSources(f.sources)]));
  // ancre demandée (#reproches…) : la fiche est rendue après le chargement
  if (location.hash && !rendreFiche.vu) {
    rendreFiche.vu = true;
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }
}

const AUCUN_FAIT = "Aucun fait recensé dans nos sources. Cela ne veut pas dire qu'il n'y a rien à signaler.";

function listeSources(sources) {
  return h("dl", { class: "sources-liste" }, sources.map((s) => [
    h("dt", {}, h("a", { href: s.url, rel: "noopener noreferrer" }, s.nom)),
    h("dd", {}, s.producteur),
    h("dd", { class: "source" },
      `Données du ${s.date_donnees.split("-").reverse().join("/")}, `,
      `téléchargées le ${s.date_consultation.slice(0, 10).split("-").reverse().join("/")}. Licence `,
      h("a", { href: s.licence_url, rel: "noopener noreferrer" }, s.licence), "."),
    s.note ? h("dd", { class: "note" }, s.note) : null,
  ]));
}

/* ---------- registre (INPI), consulté à la demande ---------- */

const heureFr = (iso) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });

// ouvrir une fiche n'interroge jamais le registre : seule une demande le fait
const EN_COURS = ["en_attente", "en_cours"];
const enRecherche = (r) => !!r && (EN_COURS.includes(r.etat) || r.remontee > 0);
const TERMINE = new Set(["fait", "deja", "inconnu", "erreur"]);
const SECONDES_PAR_SOCIETE = 42; // fiche, documents, 5 actes, à 10 requêtes par minute

/* Contexte de la fiche ouverte, pour les boutons de demande. `admin` : une
   session administrateur est ouverte (le serveur la revérifie à chaque action). */
const ficheOuverte = { f: null, id: null, conteneur: null, admin: false };

/* Sociétés déjà demandées depuis cet onglet : gardé dans l'onglet seulement
   (effacé à sa fermeture), jamais envoyé ; évite de compter deux fois. */
const DEMANDEES = "eticalsearch-demandees";
const dejaDemandee = (siren) => (JSON.parse(sessionStorage.getItem(DEMANDEES) || "[]")).includes(siren);
function noterDemandee(siren) {
  const l = JSON.parse(sessionStorage.getItem(DEMANDEES) || "[]");
  if (!l.includes(siren)) sessionStorage.setItem(DEMANDEES, JSON.stringify([...l, siren]));
}

async function demanderSociete(r, bouton, admin = false) {
  bouton.disabled = true;
  try {
    const nouveau = admin ? await api(`/api/admin/registre/${r.siren}`, "POST")
      : await api(`/api/registre/${r.siren}`, "POST");
    if (!admin && !nouveau.refus) noterDemandee(r.siren);
    const { f, id, conteneur } = ficheOuverte;
    document.getElementById("registre")?.replaceChildren(...[blocRegistre(nouveau)].flat().filter(Boolean));
    if (enRecherche(nouveau)) suivreRegistre({ ...f, registre: nouveau }, id, conteneur);
  } catch (e) {
    bouton.disabled = false;
    bouton.after(h("p", { class: "encadre" }, `Demande impossible : ${e.message}`));
  }
}

/* Remplissage de la liste et requêtes du jour, montrés à tous. */
function compteursListe(r) {
  const l = r.liste || {}, pj = r.plafond_jour || {}, c = r.compteur;
  const morceaux = [];
  if (l.demandes !== undefined) {
    morceaux.push(`${l.demandes} société${l.demandes > 1 ? "s" : ""} demandée${l.demandes > 1 ? "s" : ""} en attente`
      + (l.max ? ` (${l.max} places)` : ""));
  }
  if (c && pj.max) morceaux.push(`${c.aujourd_hui}/${pj.max} requêtes au registre aujourd'hui`);
  return morceaux.length ? h("p", { class: "note" }, morceaux.join(" · ")) : null;
}

function boutonAdmin(r) {
  if (!ficheOuverte.admin || r.priorite === "admin" || r.etat === "en_cours") return null;
  const b = h("button", { type: "button", class: "secondaire" }, "Consulter maintenant (administrateur)");
  b.addEventListener("click", () => demanderSociete(r, b, true));
  return b;
}

function blocDemande(r) {
  const consulte = r.consulte_le ? ` Dernière consultation le ${dateFr(r.consulte_le)}.` : "";
  const bouton = h("button", { type: "button" }, "Demander cette société");
  bouton.addEventListener("click", () => demanderSociete(r, bouton));
  return h("section", { class: "encadre demande" },
    h("p", {}, h("strong", {}, r.consulte_le ? "Consultation du registre à renouveler." : "Pas encore consultée au registre national des entreprises."), consulte),
    h("p", { class: "note" }, "Ouvrir une fiche n'interroge pas le registre : l'INPI limite le nombre de requêtes pour tout le site. ",
      "Demandez cette société : elle sera consultée à son tour, dans l'ordre d'arrivée des demandes. Rien n'est enregistré sur qui demande."),
    r.refus === "liste_pleine"
      ? h("p", { class: "encadre attente" }, h("strong", {}, "La liste d'attente est pleine. "),
        "Réessayez plus tard : rien n'a été enregistré.")
      : null,
    h("p", { class: "actions" }, bouton, " ", boutonAdmin(r)),
    compteursListe(r));
}

function blocRegistre(r) {
  if (!r) return null;
  const consulte = r.consulte_le ? ` le ${dateFr(r.consulte_le)}` : "";
  if (r.etat === "indisponible") return null; // consultation non configurée sur ce serveur
  if (r.etat === "a_demander") return blocDemande(r);
  if (r.pause_jusqua && r.etat === "en_attente") {
    return h("p", { class: "encadre attente" },
      h("strong", {}, "Registre en pause. "),
      `Le quota quotidien de l'INPI est atteint : reprise vers ${heureFr(r.pause_jusqua)}.`);
  }
  const suivi = r.suivi || [];
  if (!suivi.length) {
    // pas de déroulé en mémoire (consultation ancienne, serveur redémarré)
    if (r.etat === "fait") return h("p", { class: "source" }, `Registre national des entreprises (INPI) consulté${consulte}.`, " ", boutonAdmin(r));
    if (r.etat === "inconnu") return h("p", { class: "encadre" }, `Société introuvable au registre national des entreprises (consulté${consulte}).`);
    if (r.etat === "erreur") return h("p", { class: "encadre" }, `Le registre n'a pas pu être consulté${consulte}. Un nouvel essai sera fait plus tard.`);
    if (EN_COURS.includes(r.etat)) return blocSuivi(r, [{ siren: r.siren, nom: null, motif: "société ouverte", etat: r.etat, profondeur: 0 }]);
    return null;
  }
  return blocSuivi(r, suivi);
}

function blocSuivi(r, suivi) {
  const actif = enRecherche(r);
  const restantes = suivi.filter((p) => !TERMINE.has(p.etat)).length;
  const avant = r.etat === "en_attente" ? r.position || 0 : 0;
  const minutes = Math.max(1, Math.round(((restantes + avant) * SECONDES_PAR_SOCIETE) / 60));
  const bloque = r.etat === "en_attente" && r.bloque;
  const titre = actif
    ? [h("span", { class: "rond-actif", "aria-hidden": "true" }), r.etat === "en_attente" ? "En attente de consultation au registre" : "Recherche au registre en cours",
      h("span", { class: "compte" }, `${suivi.length - restantes}/${suivi.length} société${suivi.length > 1 ? "s" : ""}`
        + (bloque ? "" : ` · encore ${minutes} min environ`))]
    : ["Comment on a cherché", h("span", { class: "compte" },
      `${suivi.length} société${suivi.length > 1 ? "s" : ""} consultée${suivi.length > 1 ? "s" : ""} au registre`)];
  const liste = h("ol", { class: "etapes" }, suivi.map((p) => etapeSuivi(p, suivi)));
  const c = r.compteur;
  const compteur = c ? h("p", { class: "compteur" },
    h("span", { class: "jauge", "aria-hidden": "true" },
      Array.from({ length: c.max_par_minute }, (_, i) => h("span", { class: i < c.derniere_minute ? "plein" : "" }))),
    ` ${c.derniere_minute}/${c.max_par_minute} requêtes au registre dans la dernière minute`,
    ` · ${c.aujourd_hui} aujourd'hui`,
    c.refus_aujourd_hui ? ` · ${c.refus_aujourd_hui} refus de l'INPI (quota)` : "") : null;
  const note = h("p", { class: "note" },
    "Registre national des entreprises (INPI), interrogé au plus 10 fois par minute pour tout le site. ",
    "Les sociétés liées ne sont que des pistes : rien n'est affiché sans preuve au registre ou dans un acte.",
    avant > 0 ? ` ${avant} société${avant > 1 ? "s" : ""} avant celle-ci.` : "");
  const attente = r.etat === "en_attente" ? blocEnAttente(r) : null;
  if (actif) return h("section", { class: "suivi actif", "aria-live": "polite" }, h("h2", { class: "suivi-titre" }, titre), attente, liste, compteur, note);
  return h("details", { class: "suivi" }, h("summary", {}, titre), liste, compteur, note);
}

/* Société en liste d'attente : nombre de demandes, blocage éventuel, « moi aussi ». */
function blocEnAttente(r) {
  const deja = dejaDemandee(r.siren);
  let aussi = null;
  if (!deja && r.priorite !== "admin") {
    aussi = h("button", { type: "button", class: "secondaire" }, r.priorite === "nuit" ? "Demander cette société" : "Je la demande aussi");
    aussi.addEventListener("click", () => demanderSociete(r, aussi));
  }
  const pj = r.plafond_jour || {};
  return h("div", {},
    r.bloque === "plafond" ? h("p", { class: "encadre attente" }, h("strong", {}, "Plafond du jour atteint. "),
      `La liste d'attente reprendra demain (au plus ${pj.max} requêtes au registre par jour, tant que l'INPI n'a pas précisé ses limites).`) : null,
    r.bloque === "suspendu" ? h("p", { class: "encadre attente" }, h("strong", {}, "Traitement suspendu. "),
      "La liste d'attente reprendra quand l'administrateur la relancera.") : null,
    r.priorite === "nuit" ? h("p", { class: "note" }, "Prévue dans la file de nuit (les sociétés les plus utiles de la base, ",
      "consultées la nuit avec ce qui reste du plafond du jour). La demander la fait passer avant.") : null,
    h("p", {}, r.priorite === "admin" ? "Consultation demandée par l'administrateur."
      : r.priorite === "nuit" ? ""
      : `Demandée ${r.demandes || 1} fois${deja ? ", dont une fois depuis cet onglet" : ""}.`, " ", aussi, " ", boutonAdmin(r)),
    compteursListe(r));
}

const MARQUES = { fait: "✓", deja: "✓", inconnu: "✕", erreur: "!", en_cours: "", en_attente: "·", a_demander: "·" };

function etapeSuivi(p, suivi) {
  const parent = suivi.find((x) => x.siren === p.depuis);
  const nom = p.nom || `SIREN ${p.siren.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3")}`;
  const lienNom = TERMINE.has(p.etat) && p.etat !== "inconnu"
    ? h("a", { href: `fiche.html?id=${encodeURIComponent(`organisation:siren-${p.siren}`)}` }, nom) : h("span", {}, nom);
  const pourquoi = p.motif === "société ouverte" ? "société ouverte"
    : `${p.motif}${parent ? ` (piste venue de ${parent.nom || parent.siren})` : ""}`;
  let etat;
  if (p.etat === "en_cours") etat = p.etape || "consultation en cours";
  else if (p.etat === "en_attente" || p.etat === "a_demander") etat = "en attente";
  else etat = [p.etat === "deja" ? "déjà consultée : " : "", p.constat || ""];
  return h("li", { class: `etape etape-${p.etat}${p.lien ? " etape-lien" : ""} niveau-${Math.min(p.profondeur || 0, 3)}` },
    h("span", { class: "marque", "aria-hidden": "true" }, MARQUES[p.etat] ?? "·"),
    h("span", { class: "etape-corps" }, h("strong", {}, lienNom), h("span", { class: "note" }, ` — ${pourquoi}`),
      h("span", { class: "etape-etat" }, etat)));
}

let suiviEnCours = 0; // une seule boucle de suivi à la fois

async function suivreRegistre(f, id, conteneur) {
  // ouvrir la fiche ne demande rien au registre : on suit seulement une
  // consultation déjà en liste (demandée par quelqu'un)
  let r = f.registre;
  if (!r || !enRecherche(r)) return;
  const moi = ++suiviEnCours;
  const termines = (x) => (x.suivi || []).filter((p) => TERMINE.has(p.etat)).length + (EN_COURS.includes(x.etat) ? 0 : 1);
  try {
    let vu = termines(r);
    while (enRecherche(r)) {
      await new Promise((ok) => setTimeout(ok, r.etat === "en_attente" && (r.position > 3 || r.bloque) ? 15000 : 3000));
      if (moi !== suiviEnCours) return; // une autre boucle a pris le relais
      r = await api(`/api/registre/${r.siren}`);
      if (termines(r) > vu || !enRecherche(r)) {
        // une société de plus a été lue : la fiche se complète
        vu = termines(r);
        f = await api(`/api/entite/${encodeURIComponent(id)}`);
        rendreFiche(f, conteneur);
      } else {
        document.getElementById("registre")?.replaceChildren(...[blocRegistre(r)].flat().filter(Boolean));
      }
    }
  } catch (e) {
    document.getElementById("registre")?.replaceChildren(
      h("p", { class: "encadre" }, `Suivi de la consultation du registre interrompu : ${e.message}`));
  }
}

async function pageFiche() {
  const conteneur = document.getElementById("fiche");
  const id = new URLSearchParams(location.search).get("id");
  if (!id) { conteneur.replaceChildren(h("p", { class: "etat" }, "Aucune entité demandée.")); return; }
  let f;
  try {
    const [fiche, session] = await Promise.all([
      api(`/api/entite/${encodeURIComponent(id)}`),
      api("/api/admin/session").catch(() => ({})),
    ]);
    f = fiche;
    Object.assign(ficheOuverte, { f, id, conteneur, admin: !!session.connecte });
    rendreFiche(f, conteneur);
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Fiche indisponible : ${e.message}`));
    return;
  }
  suivreRegistre(f, id, conteneur);
}

/* ---------- administration ---------- */

async function pageAdmin() {
  const conteneur = document.getElementById("admin");
  let session;
  try {
    session = await api("/api/admin/session");
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Administration indisponible : ${e.message}`));
    return;
  }
  if (!session.ouverte) {
    conteneur.replaceChildren(h("p", { class: "encadre" }, "Administration fermée sur ce serveur : ",
      "aucune empreinte de mot de passe (ADMIN_EMPREINTE) dans la configuration."));
    return;
  }
  if (!session.connecte) { formulaireConnexion(conteneur); return; }
  await vueAdmin(conteneur);
}

function formulaireConnexion(conteneur) {
  const champ = h("input", { id: "mdp", type: "password", autocomplete: "current-password", required: "required" });
  const message = h("p", { class: "note", "aria-live": "polite" });
  const form = h("form", { class: "connexion" },
    h("label", { for: "mdp" }, "Mot de passe administrateur"), champ,
    h("button", { type: "submit" }, "Se connecter"), message);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    message.textContent = "";
    try {
      await api("/api/admin/connexion", "POST", { mot_de_passe: champ.value });
      champ.value = "";
      await vueAdmin(conteneur);
    } catch (e) {
      message.textContent = e.message;
    }
  });
  conteneur.replaceChildren(h("h1", {}, "Administration"), form);
  champ.focus();
}

let rafraichir = null;
let aideOuverte = false;

const PRIORITES = { admin: "vous (administrateur)", demande: "un visiteur", piste: "la remontée de la chaîne", nuit: "la file de nuit" };
const RESULTATS = {
  fait: "consultée", inconnu: "introuvable au registre", erreur: "le registre n'a pas répondu",
  quota: "interrompue (quota de l'INPI), remise en tête",
};
const sirenLisible = (s) => s.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3");
const lienSociete = (siren, nom) =>
  h("a", { href: `fiche.html?id=${encodeURIComponent(`organisation:siren-${siren}`)}` }, nom || `SIREN ${sirenLisible(siren)}`);
const quand = (iso) => `${dateFr(iso)} ${heureFr(iso)}`;
function duree(a, b) {
  const s = Math.round((new Date(b) - new Date(a)) / 1000);
  return s < 90 ? `${s} s` : `${Math.round(s / 60)} min`;
}
const tableau = (titres, lignes) => h("table", { class: "liste-admin" },
  h("thead", {}, h("tr", {}, titres.map((t) => h("th", {}, t)))), h("tbody", {}, lignes));

async function vueAdmin(conteneur) {
  clearTimeout(rafraichir);
  let d, mesure;
  try {
    [d, mesure] = await Promise.all([api("/api/admin/registre"), api("/api/admin/mesure").catch(() => null)]);
  } catch (e) {
    if (/connexion/.test(e.message)) { formulaireConnexion(conteneur); return; }
    conteneur.replaceChildren(h("p", { class: "etat" }, `Erreur : ${e.message}`));
    return;
  }
  const message = h("p", { class: "note", "aria-live": "polite" });
  const action = async (fn) => {
    try { await fn(); await vueAdmin(conteneur); } catch (e) { message.textContent = `Impossible : ${e.message}`; }
  };
  const bouton = (texte, fn, secondaire = true) => {
    const b = h("button", { type: "button", class: secondaire ? "secondaire" : null }, texte);
    b.addEventListener("click", () => { b.disabled = true; action(fn); });
    return b;
  };
  const c = d.compteur, rg = d.reglages, par = 2 + (rg.actes_lus_max || 0);

  // aide
  const aide = h("details", { class: "aide" }, h("summary", {}, "Comment ça marche"),
    h("ul", {},
      h("li", {}, "Ouvrir une fiche ne coûte aucune requête. Un visiteur qui clique sur « Demander cette société » l'ajoute à la liste d'attente."),
      h("li", {}, "La liste est traitée dans l'ordre : vos consultations d'abord, puis les demandes des visiteurs, puis la remontée de la chaîne ",
        "(les sociétés qui pourraient détenir celles déjà consultées : dirigeantes, citées dans un acte, holdings de même nom)."),
      h("li", {}, `Une société coûte au plus ${par} requêtes (sa fiche, la liste de ses documents, ${rg.actes_lus_max} actes). `,
        `Le registre est interrogé au plus ${rg.requetes_par_minute} fois par minute, et ${rg.requetes_par_jour} fois par jour pour la liste. `,
        "Vos consultations immédiates ne sont pas comptées dans ce plafond, mais respectent la limite par minute."),
      h("li", {}, "« Bloquer les requêtes » arrête la liste après la société en cours ; elle reprend quand vous le décidez, même après un redémarrage."),
      h("li", {}, `Une société consultée n'est redemandée qu'après ${rg.redemander_apres_jours} jours.`),
      h("li", {}, "La file de nuit passe en dernier : pendant la plage horaire, elle consulte les sociétés les plus utiles jamais consultées ",
        "(têtes de réseau d'enseignes, sociétés de marques, grandes entreprises puis ETI), avec ce qui reste du plafond du jour moins une réserve ",
        "laissée aux visiteurs du matin. Réglages : config/inpi.yaml, section nuit.")));
  if (aideOuverte) aide.open = true;
  const lienBanc = h("p", {}, h("a", { href: "banc.html" }, "Banc d'essai du repli web"),
    " : grille à remplir pour choisir le moteur et la requête par défaut.");
  aide.addEventListener("toggle", () => { aideOuverte = aide.open; });

  // en ce moment
  const ec = d.en_cours;
  const maintenant = h("section", { class: d.suspendu ? "encadre attente" : "encadre" },
    h("h2", {}, "En ce moment"),
    d.actif ? null : h("p", {}, h("strong", {}, "Registre non configuré sur ce serveur (identifiants INPI absents) : rien ne sera consulté.")),
    h("p", { class: "actions" }, d.suspendu
      ? [h("strong", {}, "Requêtes bloquées."), " La liste attend que vous la repreniez.",
        bouton("Reprendre les requêtes", () => api("/api/admin/pause", "POST", { suspendu: false }), false)]
      : ["Requêtes autorisées : la liste avance seule.",
        bouton("Bloquer les requêtes", () => api("/api/admin/pause", "POST", { suspendu: true }))]),
    h("p", {}, ec
      ? [h("strong", {}, "En cours : "), lienSociete(ec.siren, ec.nom), ` — ${ec.etape || "consultation"}`,
        ec.debut ? `, depuis ${heureFr(ec.debut)}` : "", h("span", { class: "note" }, ` (pour ${PRIORITES[ec.priorite] || "?"})`)]
      : "Aucune consultation en cours."),
    c ? h("p", {}, `${c.derniere_minute} requête${c.derniere_minute > 1 ? "s" : ""} dans la dernière minute (au plus ${c.max_par_minute}) · `,
      `${c.aujourd_hui} aujourd'hui (plafond de la liste : ${rg.requetes_par_jour})`,
      c.refus_aujourd_hui ? ` · ${c.refus_aujourd_hui} refus de l'INPI` : "") : null,
    message);

  // en attente, groupé par entreprise demandée
  const t = d.totaux;
  const groupes = new Map();
  for (const l of d.liste) {
    if (!groupes.has(l.origine)) groupes.set(l.origine, []);
    groupes.get(l.origine).push(l);
  }
  const r = rg.remontee || {};
  const pistesMax = Array.from({ length: r.profondeur_max || 0 }, (_, i) => (r.pistes_max || 0) ** (i + 1)).reduce((a, b) => a + b, 0);
  const position = new Map(d.liste.map((l, i) => [l.siren, i + 1]));
  const prevision = (l) => l.prevu === "bloque" ? "bloquée"
    : l.prevu === "apres_plafond" ? "après le plafond du jour (demain)"
      : `vers ${heureFr(l.debut_estime)}`;
  const nApres = d.liste.filter((l) => l.prevu === "apres_plafond").length;
  const cartes = [...groupes.entries()].map(([origine, membres]) => {
    const racine = membres.find((m) => m.siren === origine);
    const tete = racine
      ? [lienSociete(origine, racine.nom), h("span", { class: "note" },
        ` — demandée par ${PRIORITES[racine.priorite]}${racine.demandes > 1 ? ` (${racine.demandes} demandes)` : ""}`
        + (racine.demande_le ? ` le ${quand(racine.demande_le)}` : ""))]
      : [lienSociete(origine, membres[0].origine_nom), h("span", { class: "note" }, " — déjà consultée ; sa chaîne est en cours de remontée")];
    const lignes = membres.map((m) => h("tr", {},
      h("td", {}, `n° ${position.get(m.siren)}`),
      h("td", {}, lienSociete(m.siren, m.nom)),
      h("td", {}, m.siren === origine ? "entreprise demandée" : `piste niveau ${m.profondeur}${m.motif ? ` : ${m.motif}` : ""}`),
      h("td", {}, prevision(m)),
      h("td", {}, `${m.requetes_max} requêtes au plus`),
      h("td", {}, bouton("Retirer", () => api(`/api/admin/registre/${m.siren}`, "DELETE")))));
    return h("div", { class: "carte" },
      h("h3", {}, tete),
      tableau(["Ordre", "Société", "Rôle", "Prévu", "Coût", ""], lignes),
      racine && racine.priorite !== "piste" && racine.remonter === false
        ? h("p", { class: "note" }, racine.mesure ? "Mesure : pas de remontée de la chaîne après sa consultation."
          : "Pas de remontée de la chaîne après sa consultation.")
        : racine && racine.priorite !== "piste" && pistesMax
          ? h("p", { class: "note" }, `Après sa consultation, la remontée pourra ajouter jusqu'à ${pistesMax} sociétés `,
            `(${pistesMax * par} requêtes au plus), selon ce que le registre révèle.`) : null);
  });
  const attente = [
    h("h2", {}, `En attente (${t.societes} société${t.societes > 1 ? "s" : ""})`),
    t.societes
      ? h("p", {}, `${t.societes} société${t.societes > 1 ? "s" : ""} à consulter, ${t.requetes_max} requêtes au plus.`,
        t.fin_estimee ? ` Fin prévue vers ${heureFr(t.fin_estimee)}.` : "",
        nApres ? ` ${nApres} passeront après le plafond du jour, donc demain.` : "",
        d.suspendu ? " Requêtes bloquées : rien n'avance tant que vous ne reprenez pas." : "")
      : h("p", { class: "etat" }, "Rien en attente."),
    ...cartes,
  ];

  // file de nuit
  const nu = d.nuit;
  const nuit = !nu ? [] : [
    h("h2", {}, `File de nuit (${nu.file} société${nu.file > 1 ? "s" : ""})`),
    !nu.actif ? h("p", { class: "etat" }, "File de nuit désactivée (config/inpi.yaml : nuit.actif).") : null,
    nu.actif ? h("p", {}, nu.en_plage
      ? `Plage en cours (${nu.plage}, ${nu.fuseau}) jusqu'à ${heureFr(nu.fin)}. `
      : `Prochaine plage : le ${dateFr(nu.debut)} de ${heureFr(nu.debut)} à ${heureFr(nu.fin)} (${nu.fuseau}). `,
      nu.limite != null ? `La nuit ne commence plus de société au-delà de ${nu.limite} requêtes dans le jour `
        + `(plafond ${rg.requetes_par_jour}, réserve de ${nu.reserve} pour les visiteurs)`
        + (nu.restant != null ? ` ; reste ${nu.restant} aujourd'hui.` : ".") : "",
      nu.en_plage && !nu.ouverte && !nu.suspendue && !d.suspendu ? " Budget de la nuit épuisé." : "") : null,
    nu.actif ? h("p", { class: "actions" }, nu.suspendue
      ? [h("strong", {}, "File de nuit suspendue."), " ", bouton("Reprendre la file de nuit", () => api("/api/admin/nuit", "POST", { suspendue: false }), false)]
      : ["File de nuit active. ", bouton("Suspendre la file de nuit", () => api("/api/admin/nuit", "POST", { suspendue: true }))],
      " ", bouton("Remplir maintenant", () => api("/api/admin/nuit/remplir", "POST")),
      nu.file ? [" ", bouton("Vider la file de nuit", () => api("/api/admin/nuit", "DELETE"))] : null) : null,
    nu.file ? h("p", { class: "note" }, Object.entries(nu.motifs).map(([m, k]) => `${k} : ${m}`).join(" · "),
      nu.rempli_le ? ` — remplie le ${quand(nu.rempli_le)}` : "") : null,
    nu.premieres.length ? tableau(["Ordre", "Société", "Pourquoi"], nu.premieres.map((m, i) => h("tr", {},
      h("td", {}, `n° ${i + 1}`), h("td", {}, lienSociete(m.siren, m.nom)),
      h("td", {}, m.profondeur ? [`piste niveau ${m.profondeur} depuis `, lienSociete(m.origine, null), m.motif ? ` (${m.motif})` : ""] : m.motif || "")))) : null,
    nu.file > nu.premieres.length ? h("p", { class: "note" }, `… et ${nu.file - nu.premieres.length} autres.`) : null,
  ];

  // mesure sur l'échantillon
  const ETATS_MESURE = { a_faire: "à faire", en_attente: "en attente", en_cours: "en cours", fait: "mesurée",
    inconnu: "introuvable au registre", erreur: "erreur du registre", quota: "interrompue (quota)" };
  const resumeMesure = (m) => {
    if (!m || m.etat !== "fait") return "";
    const lus = (m.comptes.lus || []).map((c) => c.erreur ? "comptes : erreur"
      : c.scanne ? `comptes ${(c.date_cloture || "").slice(0, 4)} scannés`
        : `comptes ${(c.date_cloture || "").slice(0, 4)}${c.type === "K" ? " consolidés" : ""} : `
          + ((c.meres || []).length
            ? "mère : " + c.meres.map((r) => `${r.nom} (${r.siren || "SIREN non écrit"})`).join(", ")
            : (["filiales", "dispense", "confidentialite"].filter((k) => c.trouve[k]).join(", ") || "aucune mère nommée")));
    return [`actes ${m.actes.publics} publics, ${m.actes.confidentiels} confidentiels, ${m.actes.scannes}/${m.actes.lus} lus scannés`,
      `comptes ${m.comptes.publics} publics, ${m.comptes.confidentiels} confidentiels`, ...lus].join(" · ");
  };
  const blocMesure = !mesure ? [] : (() => {
    const n = mesure.lignes.length;
    const compte = (etats) => mesure.lignes.filter((l) => etats.includes(l.etat)).length;
    const restantes = compte(["a_faire", "erreur", "quota"]);
    const syn = mesure.synthese;
    return [
      h("h2", {}, `Mesure sur ${n} sociétés`),
      h("p", { class: "note" }, "Ce que le registre et les comptes déposés permettent de savoir sur la détention : documents confidentiels, ",
        "scannés, société mère nommée dans les comptes, filiales, apports de titres. Règles fixes, aucune IA. ",
        mesure.actes ? "" : "Actes non relus : leurs chiffres viennent de la mesure précédente. ",
        `Au plus ${mesure.cout_max} requêtes, environ ${mesure.duree_max_min} min à 10 par minute, `,
        mesure.remontee ? "avec remontée de la chaîne." : "sans remontée de la chaîne. ",
        "Passe comme vos consultations : hors plafond du jour. L'échantillon est dans config/mesure.yaml."),
      h("p", { class: "actions" },
        `${compte(["fait", "inconnu"])}/${n} mesurées · ${compte(["en_cours"])} en cours · ${compte(["en_attente"])} en attente`,
        restantes ? bouton(`Lancer la mesure (${restantes} société${restantes > 1 ? "s" : ""})`, () => api("/api/admin/mesure", "POST"), false)
          : !compte(["en_cours", "en_attente"]) ? bouton(`Relancer la mesure (${n} sociétés)`, () => {
            if (confirm(`Relancer la mesure sur les ${n} sociétés ? Au plus ${mesure.cout_max} requêtes.`)) return api("/api/admin/mesure", "POST");
          }, false) : null,
        syn.mesurees ? h("a", { href: "/api/admin/mesure/rapport.md" }, "Télécharger le rapport (Markdown)") : null),
      syn.trouvees ? h("details", { class: "aide" }, h("summary", {}, "Premiers chiffres"),
        tableau(["Constat", "Sociétés"], Object.entries(syn.societes).map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, v)))),
        tableau(["Constat", "Nombre"], Object.entries(syn.documents).map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, v))))) : null,
      tableau(["Groupe", "Société", "État", "Ce qu'on a vu"], mesure.lignes.map((l) => h("tr", {},
        h("td", {}, l.groupe || ""),
        h("td", {}, lienSociete(l.siren, l.nom)),
        h("td", {}, ETATS_MESURE[l.etat] || l.etat),
        h("td", { class: "note" }, resumeMesure(l.mesure))))),
    ];
  })();

  // consultation immédiate
  const champ = h("input", { id: "siren", inputmode: "numeric", placeholder: "SIREN (9 chiffres)", required: "required" });
  const consulter = h("form", { class: "connexion" },
    h("label", { for: "siren" }, "Consulter une société tout de suite"), champ,
    h("button", { type: "submit" }, "Consulter maintenant"));
  consulter.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const siren = champ.value.replace(/\s/g, "");
    champ.value = "";  // sinon le rafraîchissement croit une saisie en cours
    champ.blur();
    action(() => api(`/api/admin/registre/${siren}`, "POST"));
  });

  // à reconsulter
  const jours = (iso) => Math.round((new Date(iso) - new Date()) / 86400000);
  const echeances = [
    h("h2", {}, `À reconsulter (délai de ${rg.redemander_apres_jours} jours)`),
    h("p", { class: "note" }, `Sociétés dont la dernière consultation a dépassé ${rg.redemander_apres_jours} jours, ou les dépassera dans moins de ${rg.bientot_jours} jours.`),
    d.echeances.length
      ? tableau(["Société", "Consultée le", "Délai", ""], d.echeances.map((e) => h("tr", {},
        h("td", {}, lienSociete(e.siren, e.nom)),
        h("td", {}, dateFr(e.consulte_le)),
        h("td", {}, e.depasse ? h("strong", {}, `dépassé depuis le ${dateFr(e.echeance)}`) : `dans ${jours(e.echeance)} jours (${dateFr(e.echeance)})`),
        h("td", {}, e.en_liste ? "déjà en liste" : bouton("Reconsulter maintenant", () => api(`/api/admin/registre/${e.siren}`, "POST"))))))
      : h("p", { class: "etat" }, "Aucune société n'approche du délai."),
  ];

  // historique
  const pour = (x) => x.priorite === "piste"
    ? [`la remontée depuis `, lienSociete(x.origine, x.origine_nom), x.motif ? ` (${x.motif})` : ""]
    : PRIORITES[x.priorite] || "?";
  const historique = [
    h("h2", {}, "Historique"),
    d.historique.length
      ? tableau(["Quand", "Société", "Pour", "Résultat", "Requêtes", "Durée"], d.historique.map((x) => h("tr", {},
        h("td", {}, quand(x.debut)),
        h("td", {}, lienSociete(x.siren, x.nom)),
        h("td", {}, pour(x)),
        h("td", {}, RESULTATS[x.etat] || x.etat, x.constat ? h("span", { class: "note" }, ` — ${x.constat}`) : null),
        h("td", {}, x.requetes ?? "?"),
        h("td", {}, x.fin ? duree(x.debut, x.fin) : ""))))
      : h("p", { class: "etat" }, "Aucune consultation enregistrée pour l'instant."),
    h("p", { class: "note" }, "Les 100 dernières consultations. Rien n'y dit qui a demandé."),
  ];

  const sortir = h("button", { type: "button", class: "secondaire" }, "Se déconnecter");
  sortir.addEventListener("click", async () => { await api("/api/admin/deconnexion", "POST"); formulaireConnexion(conteneur); });

  // la saisie en cours n'est pas effacée par le rafraîchissement
  const saisie = document.getElementById("siren");
  if (saisie && (saisie.value || document.activeElement === saisie)) {
    rafraichir = setTimeout(() => vueAdmin(conteneur), 10000);
    return;
  }
  conteneur.replaceChildren(...[
    h("h1", {}, "Administration"), aide, lienBanc, maintenant, ...attente, ...nuit, consulter, ...blocMesure, ...echeances, ...historique,
    h("p", {}, sortir),
  ].filter(Boolean));
  rafraichir = setTimeout(() => vueAdmin(conteneur), 10000);
}

async function pageSources() {
  const conteneur = document.getElementById("sources");
  try {
    conteneur.replaceChildren(listeSources(await api("/api/sources")));
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Sources indisponibles : ${e.message}`));
  }
}

/* ---------- banc d'essai du repli web (administration) ---------- */

const TYPES_BANC = { generale: "générale", sources_choisies: "sources choisies", simplifiee: "simplifiée" };
const pctBanc = (k) => (k.taux === null || k.taux === undefined ? "—" : `${Math.round(k.taux * 100)} %`);

async function pageBanc() {
  const conteneur = document.getElementById("banc");
  let session;
  try {
    session = await api("/api/admin/session");
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Indisponible : ${e.message}`));
    return;
  }
  if (!session.ouverte) {
    conteneur.replaceChildren(h("p", { class: "encadre" }, "Administration fermée sur ce serveur."));
    return;
  }
  if (!session.connecte) {
    conteneur.replaceChildren(h("p", { class: "encadre" }, "Connectez-vous d'abord sur la page ",
      h("a", { href: "admin.html" }, "Administration"), ", puis revenez ici."));
    return;
  }
  let d;
  try {
    d = await api("/api/admin/banc");
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Erreur : ${e.message}`));
    return;
  }
  const resume = h("section", { class: "encadre", "aria-live": "polite" });
  const dessinerResume = (s) => {
    const r = s.recommande;
    resume.replaceChildren(...[
      h("h2", {}, "Où en est la grille"),
      h("p", {}, `${s.cases} ${s.cases > 1 ? "cases notées" : "case notée"} sur ${s.cases_total}.`),
      h("table", { class: "tableau" },
        h("thead", {}, h("tr", {}, h("th", {}, "Requête"), h("th", {}, "Moteur"), h("th", {}, "Trouvé"), h("th", {}, "Notées"), h("th", {}, "Taux"))),
        h("tbody", {}, s.colonnes.map((k) => h("tr", {},
          h("td", {}, TYPES_BANC[k.type] || k.type), h("td", {}, k.nom_moteur),
          h("td", {}, String(k.oui)), h("td", {}, String(k.notees)), h("td", {}, pctBanc(k)))))),
      h("p", {}, r ? ["Recommandation actuelle : ", h("strong", {}, `${r.nom_moteur}, requête ${TYPES_BANC[r.type] || r.type}`), ` (${pctBanc(r)}).`]
        : "Recommandation : quand un couple aura été noté pour les trois quarts des entités."),
      s.sites.length ? h("p", { class: "note" }, "Sites qui ont donné la réponse : ",
        s.sites.map(([site, n]) => `${site} (${n})`).join(", ")) : null,
      h("p", {}, h("a", { href: "/api/admin/banc/resultats.md" }, "Télécharger les résultats (Markdown)"))].filter(Boolean));
  };
  dessinerResume(d.synthese);

  // mesure automatique par l'API de Brave
  const a = d.auto || {};
  const auto = h("section", { class: "encadre" }, h("h2", {}, "Mesure automatique"),
    !a.brave_disponible
      ? h("p", {}, "Aucune clé d'API Brave sur ce serveur (BRAVE_API_CLE) : seules les notes à la main sont possibles.")
      : a.actif
        ? h("p", {}, `En cours : ${a.faites || 0} cases mesurées${a.erreurs ? `, ${a.erreurs} erreurs` : ""}`,
          a.en_cours ? ` (${a.en_cours})` : "", ". La page se met à jour seule.")
        : [h("p", {}, "Brave est interrogé par son API officielle (≈ 1 requête par seconde, ≈ 1 minute). ",
          "Règle : « oui » si le nom du propriétaire attendu figure dans le titre, l'extrait ou la page d'un des ",
          `${d.nombre_resultats} premiers résultats. Les cases notées à la main ne sont pas remplacées.`),
          a.faites !== undefined ? h("p", { class: "note" }, `Dernière mesure : ${a.faites} cases, ${a.erreurs || 0} erreurs.`,
            a.derniere_erreur ? ` Dernière erreur : ${a.derniere_erreur}` : "") : null,
          (() => {
            const b = h("button", { type: "button" }, "Mesurer Brave automatiquement");
            b.addEventListener("click", async () => {
              b.disabled = true;
              try { await api("/api/admin/banc/auto", "POST"); pageBanc(); } catch (e) { b.after(h("p", { class: "note" }, e.message)); }
            });
            return h("p", {}, b);
          })()]);
  if (a.actif) setTimeout(pageBanc, 3000);

  const filtre = h("input", { type: "checkbox", id: "reste" });
  const entites = d.entites.map((e) => {
    const cases = e.cellules.map((c) => caseBanc(e, c, dessinerResume));
    const bloc = h("section", { class: "banc-entite" },
      h("h2", {}, e.nom, " ", badgeGenre(e.genre)),
      h("p", {}, "Propriétaire attendu : ", h("strong", {}, e.attendu.join(" ou ")), ". ",
        h("a", { href: e.reference, target: "_blank", rel: "noopener noreferrer" }, "Page de référence"), " · ",
        h("a", { href: `./?q=${encodeURIComponent(e.nom)}`, target: "_blank" }, "Ce que dit Eticalsearch")),
      h("ul", { class: "banc-cases" }, cases.map((x) => x.li)));
    return { bloc, cases };
  });
  const appliquerFiltre = () => {
    for (const { bloc, cases } of entites) {
      let visibles = 0;
      for (const c of cases) {
        const cacher = filtre.checked && c.notee();
        c.li.hidden = cacher;
        if (!cacher) visibles += 1;
      }
      bloc.hidden = visibles === 0;
    }
  };
  filtre.addEventListener("change", appliquerFiltre);
  conteneur.replaceChildren(
    h("h1", {}, "Banc d'essai du repli web"),
    h("details", { class: "aide", open: "open" }, h("summary", {}, "Comment remplir"),
      h("ol", {},
        h("li", {}, "Pour chaque ligne, ouvrez la recherche (nouvel onglet)."),
        h("li", {}, `Regardez les ${d.nombre_resultats} premiers résultats seulement, sans publicité ni réponse rédigée par une IA.`),
        h("li", {}, "« Oui » si l'un d'eux donne le propriétaire attendu (dans le titre, l'extrait ou la page). Notez alors le site qui l'a donné : vous pouvez coller son adresse."),
        h("li", {}, "« Non » sinon. Chaque clic est enregistré tout de suite ; vous pouvez vous arrêter et reprendre plus tard."))),
    auto,
    resume,
    h("p", {}, filtre, h("label", { for: "reste" }, " Ne montrer que ce qui reste à noter")),
    ...entites.map((x) => x.bloc));
}

function caseBanc(e, c, dessinerResume) {
  let reponse = c.reponse;
  const site = h("input", { type: "text", placeholder: "site qui a répondu (ex. lesechos.fr)", "aria-label": `Site qui a répondu, ${c.nom_moteur}`, value: reponse?.site || "" });
  const etat = h("span", { class: "note", "aria-live": "polite" });
  const oui = h("button", { type: "button", class: "secondaire" }, "Oui");
  const non = h("button", { type: "button", class: "secondaire" }, "Non");
  const effacer = h("button", { type: "button", class: "secondaire" }, "Effacer");
  const dessiner = () => {
    oui.setAttribute("aria-pressed", reponse?.reponse === "oui" ? "true" : "false");
    non.setAttribute("aria-pressed", reponse?.reponse === "non" ? "true" : "false");
    site.hidden = reponse?.reponse !== "oui";
    effacer.hidden = !reponse;
  };
  const envoyer = async (valeur) => {
    etat.textContent = "…";
    try {
      const r = await api("/api/admin/banc", "POST", { entite: e.id, cellule: c.id, reponse: valeur, site: valeur === "oui" ? site.value : "" });
      reponse = r.cellule || null;
      if (reponse?.site) site.value = reponse.site;
      etat.textContent = reponse ? "enregistré" : "effacé";
      dessinerResume(r.synthese);
    } catch (ex) {
      etat.textContent = `non enregistré : ${ex.message}`;
    }
    dessiner();
  };
  oui.addEventListener("click", () => envoyer("oui"));
  non.addEventListener("click", () => envoyer("non"));
  effacer.addEventListener("click", () => envoyer(null));
  site.addEventListener("change", () => { if (reponse?.reponse === "oui") envoyer("oui"); });
  dessiner();
  const li = h("li", { class: "banc-case" },
    h("p", {}, h("a", { href: c.url, target: "_blank", rel: "noopener noreferrer" }, `${c.nom_moteur} — requête ${TYPES_BANC[c.type] || c.type}`)),
    h("p", { class: "note banc-texte" }, c.texte),
    h("p", { class: "actions" }, oui, non, effacer, etat), site,
    c.reponse?.auto ? h("p", { class: "note" }, "Mesuré automatiquement : ", c.reponse.note || "") : null,
    c.reponse?.releve ? h("p", { class: "note" }, "Relevé dicté dans la conversation",
      c.reponse.sites?.length ? ` : ${c.reponse.sites.join(", ")}` : "", c.reponse.note ? ` — ${c.reponse.note}` : "") : null);
  return { li, notee: () => Boolean(reponse) };
}

({ recherche: pageRecherche, fiche: pageFiche, sources: pageSources, admin: pageAdmin, banc: pageBanc })[document.body.dataset.page]?.();

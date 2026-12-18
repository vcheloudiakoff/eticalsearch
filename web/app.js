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
const SOURCES_COURTES = {
  mdiplo: "mdiplo", carte2025: "carte 2025", sirene: "Sirene", bodacc: "BODACC",
  inpi: "registre (INPI)",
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

async function api(chemin, methode = "GET") {
  const r = await fetch(chemin, { method: methode, headers: { Accept: "application/json" } });
  const corps = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(corps.erreur || `erreur ${r.status}`);
  return corps;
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
    repli.replaceChildren();
    if (!q.trim()) { liste.replaceChildren(); etat.textContent = ""; return; }
    etat.textContent = "Recherche…";
    try {
      const d = await api(`/api/recherche?q=${encodeURIComponent(q)}`);
      if (numero !== derniere) return; // une frappe plus récente a pris le relais
      liste.replaceChildren(...d.resultats.map((r) => h("li", {},
        h("a", { href: `fiche.html?id=${encodeURIComponent(r.id)}` },
          h("span", { class: "nom" }, r.nom),
          badgeGenre(r.genre),
          r.approximatif ? h("span", { class: "note" }, "nom approchant") : null,
          r.detail ? h("span", { class: "detail" }, r.detail) : null))));
      etat.textContent = d.message || `${d.resultats.length} résultat${d.resultats.length > 1 ? "s" : ""}`;
      if (!d.resultats.length) {
        const r = await api(`/api/repli?nom=${encodeURIComponent(q)}`);
        if (numero === derniere) repli.replaceChildren(...blocRepli(r, "Chercher sur le web"));
      }
    } catch (e) {
      if (numero === derniere) etat.textContent = `Recherche impossible : ${e.message}`;
    }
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
}

/* ---------- repli web ---------- */

const TYPES_REQUETE = {
  generale: "Recherche générale",
  sources_choisies: "Dans des sources choisies",
  simplifiee: "Version simplifiée (moteurs qui ne comprennent pas « OR »)",
};

function blocRepli(r, titre) {
  const intention = (i, ouverte) => h("details", { class: "carte", open: ouverte ? "" : null },
    h("summary", {}, i.titre),
    i.requetes.map((q) => h("div", { class: "requete" },
      h("p", { class: "note" }, `${TYPES_REQUETE[q.type] || q.type} : `, h("code", {}, q.texte)),
      h("p", { class: "moteurs" }, q.liens.map((l) =>
        h("a", { class: "bouton-lien", href: l.url, rel: "noopener noreferrer", target: "_blank" }, l.nom))))));
  return [
    h("h2", {}, titre),
    h("p", { class: "note" },
      "Ces liens ouvrent un moteur de recherche externe dans votre navigateur. Eticalsearch ne lui ",
      "transmet rien ; le moteur reçoit seulement la requête affichée. Les résultats ne sont ni ",
      "vérifiés ni classés par Eticalsearch."),
    ...r.intentions.map((i, n) => intention(i, n === 0)),
  ];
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
      ligne("Économie sociale et solidaire", s.ess ? "oui" : null)),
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
    h("p", {}, f.texte),
    f.via ? h("p", { class: "note" }, "Hérité de ", lienFiche(f.via)) : null,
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

function sousTitre(e) {
  const s = (e.attributs || {}).sirene;
  const morceaux = s ? [s.activite_libelle, s.effectif, s.categorie_entreprise,
    s.date_creation ? `créée en ${s.date_creation.slice(0, 4)}` : null].filter(Boolean) : [];
  return h("p", { class: "sous-titre" }, badgeGenre(e.genre), " ", morceaux.join(" · "),
    e.alias.length ? h("span", { class: "note" }, ` · aussi : ${e.alias.join(", ")}`) : null);
}

function blocReponse(f) {
  const b = f.en_bref;
  const sourcesChaine = [...new Set(f.repartition.flatMap((r) => r.segments.map((s) => s.source)))];
  const siren = f.repartition.some((r) => r.entite.genre === "organisation");
  return h("section", { class: "reponse", "aria-labelledby": "t-reponse" },
    h("h2", { id: "t-reponse", class: "discret" }, "En bref"),
    h("p", { class: "reponse-texte" }, b.phrases.map((p, i) => [i ? " " : "", phrase(p)]),
      b.plus ? h("span", { class: "note" }, ` … et ${b.plus} autre${b.plus > 1 ? "s" : ""} maillon${b.plus > 1 ? "s" : ""}, détaillés plus bas.`) : null),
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
};
const nomSourceLongue = (id) => SOURCES_LONGUES[id] || nomSource(id);

const COULEURS = 4; // segments colorés par rang, puis cycle

function blocRepartition(r) {
  const segments = r.segments.filter((s) => s.largeur > 0 || s.largeur_possible > 0);
  const barre = h("div", { class: "barre", role: "img",
    "aria-label": r.segments.map((s) => `${s.de.nom} : ${s.part_lien}`).join(" ; ")
      + (r.inconnu > 0 ? ` ; détenteurs inconnus : jusqu'à ${String(r.inconnu).replace(".", ",")} %` : "") },
  segments.map((s, i) => [
    h("span", { class: `seg seg-${i % COULEURS}`, largeur: s.largeur },
      s.largeur >= 25 ? `${s.de.nom} · ${s.part_lien}` : ""),
    s.largeur_possible ? h("span", { class: `seg seg-${i % COULEURS} possible`, largeur: s.largeur_possible }) : null,
  ]),
  r.inconnu > 0 ? h("span", { class: "seg seg-inconnu", largeur: Math.max(0, r.inconnu - segments.reduce((t, s) => t + s.largeur_possible, 0)) },
    r.inconnu >= 30 ? "détenteurs inconnus" : "") : null);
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
      r.inconnu > 0 ? h("li", {}, h("span", { class: "pastille seg-inconnu" }),
        `Le reste (jusqu'à ${String(r.inconnu).replace(".", ",")} %) : détenteurs inconnus`) : null));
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
  };
  return h("div", { class: "legende-preuves note" }, [...types].filter((t) => textes[t]).map((t) =>
    h("p", {}, badgePreuve({ type: t, libelle: { registre: "Déclaré au registre", acte: "Lu dans des actes", enquete: "Enquête journalistique" }[t] }), " ", textes[t])));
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

function rendreFiche(f, conteneur) {
  const e = f.entite;
  document.title = `${e.nom} — Eticalsearch`;
  const sections = [h("h1", {}, e.nom), sousTitre(e)];

  // 1. la réponse
  if (f.registre) sections.push(h("div", { id: "registre" }, blocRegistre(f.registre)));
  if (f.en_bref) sections.push(blocReponse(f));
  else sections.push(h("div", { class: "encadre" },
    h("p", {}, h("strong", {}, `Qui détient ${e.nom} ? `), f.detention.message),
    f.detention.precision ? h("p", {}, f.detention.precision) : null));

  // désaccords entre sources : à ne pas manquer
  const graves = f.comparaisons.filter((c) => c.statut !== "concordant");
  if (graves.length) sections.push(...graves.map(blocComparaison));

  // sans détenteur connu, les recherches sur le web viennent tout de suite
  if (!f.detention.detenue && f.repli) {
    sections.push(...blocRepli({ intentions: f.repli.intentions.filter((i) => i.intention === "propriete") },
      "Chercher le propriétaire sur le web"));
  }

  // 2. qui détient quoi
  if (f.repartition.length) {
    sections.push(h("h2", {}, "Qui détient quoi"), ...f.repartition.map(blocRepartition),
      legendePreuves(new Set(f.repartition.flatMap((r) => r.segments.map((s) => s.preuve.type)))));
  }
  sections.push(...blocDetention(f));

  if (f.detient.length) {
    sections.push(h("h2", {}, `${e.nom} détient directement`),
      h("ul", { class: "liste-simple" }, f.detient.map((m) => h("li", {},
        lienFiche(m.vers), " — ", h("strong", {}, m.part_lien),
        m.part.min === null ? ` (${NATURES[m.nature] || m.nature})` : "",
        " ", badgePreuve(m.preuve),
        h("span", { class: "source" }, ` ${nomSource(m.source)}, ${dateCourte(m.date)}`)))));
  }
  const portefeuilles = f.portefeuille.filter((p) => p.total > 0);
  if (portefeuilles.length) {
    sections.push(h("h2", {}, "Même propriétaire"));
    for (const p of portefeuilles) {
      sections.push(h("details", {},
        h("summary", {}, `${p.tete.nom} détient aussi ${p.total} autre${p.total > 1 ? "s" : ""} entité${p.total > 1 ? "s" : ""}`),
        h("ul", { class: "liste-simple" }, p.entites.map((x) => h("li", {}, lienFiche(x), " ", badgeGenre(x.genre)))),
        p.total > p.entites.length ? h("p", { class: "note" }, `… et ${p.total - p.entites.length} autres.`) : null));
    }
  }

  // 3. le reste, rangé par thème
  const propres = f.faits.propres;
  const capital = propres.filter((x) => x.theme === "capital");
  const direction = propres.filter((x) => DIRECTION.has(x.nature));
  const societe = propres.filter((x) => THEMES_SOCIETE.has(x.theme));
  const juridique = propres.filter((x) => x.theme === "juridique" && !DIRECTION.has(x.nature));
  const concordants = f.comparaisons.filter((c) => c.statut === "concordant");
  const intentions = f.repli ? f.repli.intentions : [];
  const repliDe = (noms) => intentions.filter((i) => noms.includes(i.intention));

  sections.push(h("h2", {}, "Ce qu'on sait d'autre"));
  // un même fait peut venir de deux détenteurs (ex. apport cité chez les deux sociétés)
  const vus = new Set(capital.map((x) => x.texte));
  const herites = f.faits.herites.filter((x) => !vus.has(x.texte) && vus.add(x.texte));
  const nbCapital = capital.length + herites.length + concordants.length;
  sections.push(theme("Propriété et capital", nbCapital ? String(nbCapital) : null, [
    ...concordants.map(blocComparaison),
    ...capital.map(blocFait),
    herites.length ? h("h3", {}, "Chez les détenteurs") : null,
    ...herites.map(blocFait),
    !nbCapital ? h("p", { class: "note" }, AUCUN_FAIT) : null,
  ], true));
  // un seul fait liste tous les dirigeants : pas de compte trompeur
  if (direction.length) sections.push(theme("Dirigeants", " ", direction.map(blocFait)));
  const compter = (n, mot) => (n ? `${n} ${mot}${n > 1 ? "s" : ""}` : null);
  const compteJuridique = [
    compter(juridique.filter((x) => DEPOTS.has(x.nature)).length, "dépôt"),
    compter(juridique.filter((x) => x.source === "bodacc").length, "annonce"),
    compter(juridique.filter((x) => x.nature === "rne_observation").length, "mention"),
  ].filter(Boolean).join(" · ");
  sections.push(theme("Vie juridique", compteJuridique || (juridique.length ? String(juridique.length) : null),
    juridique.length ? blocFaits(juridique) : [h("p", { class: "note" }, AUCUN_FAIT)]));
  sections.push(theme("Social, environnement, sanctions, origine", societe.length ? String(societe.length) : null, [
    ...societe.map(blocFait),
    !societe.length ? h("p", { class: "note" }, AUCUN_FAIT) : null,
    ...(repliDe(["social", "environnement", "sanctions", "origine"]).length
      ? blocRepli({ intentions: repliDe(["social", "environnement", "sanctions", "origine"]) }, "Chercher sur le web") : []),
  ]));
  const sir = (e.attributs || {}).sirene;
  const rne = (e.attributs || {}).inpi;
  if (sir || rne) {
    sections.push(theme("Identité", " ", [
      sir ? blocIdentite(sir, f.sources.find((s) => s.id === "sirene")) : null,
      rne ? blocRegistreIdentite(rne, e.identifiants.siren, !sir) : null]));
  }
  if (f.detention.detenue && repliDe(["propriete"]).length) {
    sections.push(theme("Chercher la propriété sur le web", " ", blocRepli({ intentions: repliDe(["propriete"]) }, "Recherches préparées")));
  }

  sections.push(h("h2", {}, "Sources de cette fiche"), listeSources(f.sources));
  conteneur.replaceChildren(...sections);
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

function blocRegistre(r) {
  const consulte = r.consulte_le ? ` le ${dateFr(r.consulte_le)}` : "";
  switch (r.etat) {
    case "a_demander":
    case "en_attente":
    case "en_cours": {
      const attente = r.pause_jusqua
        ? `Le quota quotidien de l'INPI est atteint : reprise vers ${heureFr(r.pause_jusqua)}.`
        : r.position > 0 ? `${r.position} société${r.position > 1 ? "s" : ""} avant celle-ci, `
          + `environ ${Math.max(1, Math.round(r.attente_estimee_s / 60))} min.`
          : "Quelques secondes.";
      return h("p", { class: "encadre attente" },
        h("strong", {}, "Consultation du registre national des entreprises (INPI) en cours… "),
        attente, " La fiche se complétera d'elle-même. Le registre est interrogé au plus ",
        "10 fois par minute pour tout le site ; le résultat est ensuite gardé pour tous.");
    }
    case "fait":
      return [h("p", { class: "source" }, `Registre national des entreprises (INPI) consulté${consulte}.`),
        r.remontee > 0 ? h("p", { class: "encadre attente" },
          h("strong", {}, "Remontée de la chaîne en cours… "),
          `${r.remontee} société${r.remontee > 1 ? "s" : ""} liée${r.remontee > 1 ? "s" : ""} `,
          "(dirigeantes, citées dans une opération d'apport ou de fusion, holdings de même nom) ",
          `${r.remontee > 1 ? "sont" : "est"} consultée${r.remontee > 1 ? "s" : ""} à ${r.remontee > 1 ? "leur" : "son"} tour. `,
          "Ce ne sont que des pistes : rien n'est affiché sans preuve au registre ou dans un acte.") : null];
    case "inconnu":
      return h("p", { class: "encadre" },
        `Société introuvable au registre national des entreprises (consulté${consulte}).`);
    case "erreur":
      return h("p", { class: "encadre" },
        `Le registre national des entreprises n'a pas pu être consulté${consulte}. `,
        "Un nouvel essai sera fait plus tard.");
    default:
      return null; // consultation non configurée sur ce serveur
  }
}

async function suivreRegistre(f, id, conteneur) {
  // ouvrir la fiche vaut demande de consultation ; rien d'autre n'est envoyé
  let r = f.registre;
  const attend = (x) => ["a_demander", "en_attente", "en_cours"].includes(x.etat);
  if (!r || !(attend(r) || r.remontee > 0)) return;
  try {
    if (r.etat === "a_demander") r = await api(`/api/registre/${r.siren}`, "POST");
    while (attend(r)) {
      document.getElementById("registre")?.replaceChildren(blocRegistre(r));
      await new Promise((ok) => setTimeout(ok, r.position > 3 ? 15000 : 3000));
      r = await api(`/api/registre/${r.siren}`);
    }
    f = await api(`/api/entite/${encodeURIComponent(id)}`);
    rendreFiche(f, conteneur);
    // puis la remontée : la fiche se redessine à chaque société consultée
    let reste = f.registre?.remontee || 0;
    while (reste > 0) {
      await new Promise((ok) => setTimeout(ok, 10000));
      r = await api(`/api/registre/${r.siren}`);
      if ((r.remontee || 0) < reste) {
        f = await api(`/api/entite/${encodeURIComponent(id)}`);
        rendreFiche(f, conteneur);
      }
      reste = r.remontee || 0;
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
    f = await api(`/api/entite/${encodeURIComponent(id)}`);
    rendreFiche(f, conteneur);
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Fiche indisponible : ${e.message}`));
    return;
  }
  suivreRegistre(f, id, conteneur);
}

async function pageSources() {
  const conteneur = document.getElementById("sources");
  try {
    conteneur.replaceChildren(listeSources(await api("/api/sources")));
  } catch (e) {
    conteneur.replaceChildren(h("p", { class: "etat" }, `Sources indisponibles : ${e.message}`));
  }
}

({ recherche: pageRecherche, fiche: pageFiche, sources: pageSources })[document.body.dataset.page]?.();

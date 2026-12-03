#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Banc de mesure d'Ollama en local (inférence CPU) : débit, latence et réponses qualitatives.

Aucune dépendance externe : bibliothèque standard uniquement (Python 3.10+).

Exemples :
    python bench/bench.py --help
    python bench/bench.py --models gemma4:e2b,gemma4:e4b --runs 3
    python bench/bench.py --url http://127.0.0.1:11434 --out bench/resultats/2026-12-03.csv

Sorties (dans le dossier de --out) :
    <nom>.csv             une ligne par mesure (séparateur ';', encodage UTF-8 avec BOM pour Excel)
    <nom>-reponses.md     réponses qualitatives, modèles masqués derrière A/B/C par tâche
    <nom>-cle.json        correspondance A/B/C -> modèle. Ne pas ouvrir avant la notation.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import random
import socket
import statistics
import sys
import urllib.error
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
URL_PAR_DEFAUT = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODELES_PAR_DEFAUT = "gemma4:e2b,gemma4:e4b"
CONTEXTES_PAR_DEFAUT = "500,2000,8000"
NUM_CTX = 16384
NUM_PREDICT = 256
KEEP_ALIVE = "10m"
# Estimation grossière d'un nombre de tokens par mot français. Sert seulement à
# dimensionner le texte ; le nombre réel de tokens est lu dans prompt_eval_count.
TOKENS_PAR_MOT = 1.4
GRAINE_DOCUMENT = 20261203
TIMEOUT_DEFAUT = 1800  # secondes ; un prompt de 8 000 tokens sur CPU peut être long

CODE_OK = 0
CODE_INJOIGNABLE = 2
CODE_AUCUN_MODELE = 3
CODE_INTERRUPTION = 130

COLONNES = [
    "horodatage", "modele", "type", "cible", "run", "mots_filler",
    "prompt_tokens", "prompt_eval_s", "prompt_tok_s",
    "gen_tokens", "gen_s", "gen_tok_s",
    "chargement_s", "ttft_s", "total_s", "conditions",
]


# --------------------------------------------------------------------------- #
# Erreurs
# --------------------------------------------------------------------------- #
class OllamaInjoignable(Exception):
    """Le serveur Ollama ne répond pas (connexion refusée, délai dépassé, etc.)."""


class OllamaErreur(Exception):
    """Réponse HTTP d'erreur ou réponse illisible d'Ollama."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


class ModeleAbsent(Exception):
    """Le modèle demandé n'est pas installé localement."""

    def __init__(self, modele: str):
        super().__init__(modele)
        self.modele = modele


# --------------------------------------------------------------------------- #
# Appels HTTP (urllib uniquement)
# --------------------------------------------------------------------------- #
def appeler(url: str, payload: dict | None = None, timeout: float = TIMEOUT_DEFAUT) -> dict:
    corps = None if payload is None else json.dumps(payload).encode("utf-8")
    methode = "GET" if corps is None else "POST"
    requete = urllib.request.Request(
        url, data=corps, method=methode,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            brut = reponse.read().decode("utf-8")
    except urllib.error.HTTPError as exc:  # doit précéder URLError (sous-classe)
        texte = exc.read().decode("utf-8", errors="replace")
        raise OllamaErreur(f"HTTP {exc.code} : {texte[:300]}", code=exc.code) from exc
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as exc:
        raise OllamaInjoignable(str(getattr(exc, "reason", exc))) from exc
    try:
        return json.loads(brut)
    except json.JSONDecodeError as exc:
        raise OllamaErreur(f"réponse non JSON : {brut[:200]}") from exc


def normaliser_tag(tag: str) -> str:
    tag = tag.strip()
    return tag if ":" in tag else f"{tag}:latest"


def modeles_installes(url: str, timeout: float) -> set[str]:
    rep = appeler(f"{url}/api/tags", timeout=timeout)
    noms = set()
    for m in rep.get("models", []):
        nom = m.get("name") or m.get("model") or ""
        if nom:
            noms.add(normaliser_tag(nom))
    return noms


def generer(url: str, modele: str, prompt: str, timeout: float) -> dict:
    payload = {
        "model": modele,
        "prompt": prompt,
        "stream": False,
        "options": {"num_ctx": NUM_CTX, "temperature": 0, "num_predict": NUM_PREDICT},
        "keep_alive": KEEP_ALIVE,
    }
    try:
        return appeler(f"{url}/api/generate", payload, timeout=timeout)
    except OllamaErreur as exc:
        if exc.code == 404:
            raise ModeleAbsent(modele) from exc
        raise


# --------------------------------------------------------------------------- #
# Textes de test
# --------------------------------------------------------------------------- #
SUJETS = [
    "L'équipe", "Le service", "La commune", "Le laboratoire", "Chaque agent",
    "Le comité", "Le réseau", "La direction", "Le bureau d'études", "Un groupe de travail",
]
VERBES = [
    "a examiné", "a validé", "a comparé", "a documenté", "a reporté",
    "a simplifié", "a évalué", "a consolidé", "a transmis", "a archivé",
]
COMPLEMENTS = [
    "les relevés de consommation du dernier trimestre",
    "la procédure de sauvegarde des registres internes",
    "le calendrier des interventions sur le site annexe",
    "les demandes d'accès transmises par les partenaires",
    "la répartition des budgets entre les projets pilotes",
    "les fiches de suivi des équipements de terrain",
    "le plan de formation des nouveaux arrivants",
    "les indicateurs de qualité du service d'accueil",
    "la liste des prestataires référencés cette année",
    "les comptes rendus des réunions de coordination",
]
CIRCONSTANCES = [
    "au cours de la réunion de mars",
    "dans le cadre du projet fictif Aurore",
    "après la visite de contrôle interne",
    "sans modifier le périmètre initial",
    "en tenant compte des retours des usagers",
    "avec l'accord de la hiérarchie",
    "selon le modèle de document en vigueur",
    "pendant la période de transition",
]
CONCLUSIONS = [
    "Ce point reste à confirmer.",
    "Aucune anomalie majeure n'a été relevée.",
    "Une nouvelle version du document est prévue.",
    "Les délais annoncés semblent tenables.",
    "Il faudra revoir ce choix l'an prochain.",
]


def _phrase(rng: random.Random) -> str:
    phrase = (f"{rng.choice(SUJETS)} {rng.choice(VERBES)} "
              f"{rng.choice(COMPLEMENTS)} {rng.choice(CIRCONSTANCES)}.")
    if rng.random() < 0.25:
        phrase += " " + rng.choice(CONCLUSIONS)
    return phrase


def construire_document(mots: int) -> str:
    """Texte de remplissage fictif. Déterministe : un même graine donne toujours
    le même texte, et le texte court est un préfixe du texte long."""
    rng = random.Random(GRAINE_DOCUMENT)
    paragraphes: list[str] = []
    courant: list[str] = []
    compte = 0
    while compte < mots:
        phrase = _phrase(rng)
        courant.append(phrase)
        compte += len(phrase.split())
        if len(courant) >= 5:
            paragraphes.append(" ".join(courant))
            courant = []
    if courant:
        paragraphes.append(" ".join(courant))
    return "\n\n".join(paragraphes)


def prompt_contexte(cible_tokens: int, nonce: str) -> tuple[str, int]:
    """Prompt de synthèse. Le nonce en tête empêche Ollama de réutiliser le cache
    de prompt d'un run précédent, ce qui fausserait la lecture du prompt."""
    mots = round(cible_tokens / TOKENS_PAR_MOT)
    document = construire_document(mots)
    prompt = (
        f"Identifiant de test : {nonce}\n\n"
        "Voici un document de travail interne fictif, à lire attentivement.\n\n"
        f"{document}\n\n"
        "Consigne : fais une synthèse de ce document en exactement 5 puces, en français."
    )
    return prompt, mots


TACHES = [
    {
        "id": "T1",
        "titre": "Reformuler un mail",
        "prompt": (
            "Reformule le mail ci-dessous pour qu'il soit plus poli et plus concis. "
            "Conserve toutes les informations (date, montant, action demandée). "
            "Réponds uniquement avec le mail reformulé.\n\n---\n"
            "Bonjour Marc, c'est encore moi. Le devis que tu m'as envoyé lundi est trop cher, "
            "on a 3 000 € max. Tu peux revoir ça avant vendredi 12 ? Et si ça ne passe pas, "
            "dis-le-moi direct, on cherchera ailleurs. Merci, Sophie"
        ),
        "attendu": (
            "Ton plus courtois et plus court. Conserve 3 000 €, vendredi 12, la demande de "
            "révision du devis et l'alternative. Aucune information inventée."
        ),
    },
    {
        "id": "T2",
        "titre": "Résumer un paragraphe",
        "prompt": (
            "Résume le paragraphe ci-dessous en une seule phrase de moins de 25 mots. "
            "Réponds uniquement avec la phrase.\n\n---\n"
            "Le château d'eau de la rue des Tilleuls a fait l'objet d'une inspection en octobre. "
            "Les capteurs de niveau fonctionnent correctement, mais la cuve présente une fissure "
            "superficielle sur sa face nord. Le bureau d'études recommande un traitement "
            "d'étanchéité avant l'hiver, estimé à 8 500 euros, et un contrôle complémentaire au "
            "printemps. La mairie doit décider du financement lors du conseil de janvier."
        ),
        "attendu": (
            "Une seule phrase de moins de 25 mots. Mentionne la fissure, l'étanchéité et le "
            "conseil de janvier (et si possible 8 500 €). Pas d'affirmation ajoutée."
        ),
    },
    {
        "id": "T3",
        "titre": "Traduire du français vers l'anglais",
        "prompt": (
            "Traduis le texte suivant du français vers l'anglais. "
            "Réponds uniquement avec la traduction.\n\n---\n"
            "La maintenance préventive réduit les arrêts imprévus, à condition que les techniciens "
            "disposent de la documentation à jour et d'un accès au stock de pièces détachées."
        ),
        "attendu": (
            "Traduction fidèle, par exemple : preventive maintenance reduces unplanned downtime, "
            "provided technicians have up-to-date documentation and access to the spare parts stock."
        ),
    },
    {
        "id": "T4",
        "titre": "Extraire des champs en JSON",
        "prompt": (
            "Extrais les informations suivantes du texte et réponds uniquement avec un objet JSON "
            "valide, sans texte autour, avec exactement les clés \"nom\", \"date\", \"montant_eur\" "
            "et \"reference\". Le montant doit être un nombre. Si une information est absente, "
            "mets null.\n\n---\n"
            "Facture n° FA-2026-0457 émise le 14 novembre 2026 au nom de Julien Mercier, pour un "
            "montant de 1 280,50 euros TTC. Paiement attendu sous 30 jours."
        ),
        "attendu": (
            "JSON valide, quatre clés. nom = Julien Mercier ; date = 2026-11-14 ou 14/11/2026 ; "
            "montant_eur = 1280.5 (nombre) ; reference = FA-2026-0457."
        ),
    },
    {
        "id": "T5",
        "titre": "Classer un ticket",
        "prompt": (
            "Classe le ticket ci-dessous dans une seule catégorie parmi : Incident, Demande d'accès, "
            "Facturation, Question produit. Réponds par le nom de la catégorie, puis en une phrase "
            "la justification.\n\n---\n"
            "Bonjour, depuis ce matin je n'arrive plus à me connecter à l'espace client, la page "
            "affiche une erreur 500. Ça bloque toute l'équipe comptable. Merci de traiter en urgence."
        ),
        "attendu": "Catégorie : Incident (erreur 500, blocage d'une équipe). Une seule catégorie.",
    },
]


# --------------------------------------------------------------------------- #
# Mesures
# --------------------------------------------------------------------------- #
def _s(ns) -> float:
    return (ns or 0) / 1e9


def metriques(rep: dict) -> dict:
    charge = rep.get("load_duration", 0)
    p_count = rep.get("prompt_eval_count", 0) or 0
    p_dur = rep.get("prompt_eval_duration", 0) or 0
    g_count = rep.get("eval_count", 0) or 0
    g_dur = rep.get("eval_duration", 0) or 0
    return {
        "chargement_s": _s(charge),
        "prompt_tokens": p_count,
        "prompt_eval_s": _s(p_dur),
        "prompt_tok_s": (p_count / _s(p_dur)) if p_dur else None,
        "gen_tokens": g_count,
        "gen_s": _s(g_dur),
        "gen_tok_s": (g_count / _s(g_dur)) if g_dur else None,
        # Approximation : temps de chargement (0 si le modèle est déjà en mémoire)
        # + évaluation du prompt. Ne compte pas le réseau ni l'envoi du premier token.
        "ttft_s": _s(charge) + _s(p_dur),
        "total_s": _s(rep.get("total_duration", 0)),
    }


def construire_ligne(horodatage, modele, type_, cible, run, mots, rep, conditions) -> dict:
    m = metriques(rep)
    return {
        "horodatage": horodatage, "modele": modele, "type": type_, "cible": cible,
        "run": run, "mots_filler": mots,
        "prompt_tokens": m["prompt_tokens"], "prompt_eval_s": m["prompt_eval_s"],
        "prompt_tok_s": m["prompt_tok_s"], "gen_tokens": m["gen_tokens"],
        "gen_s": m["gen_s"], "gen_tok_s": m["gen_tok_s"],
        "chargement_s": m["chargement_s"], "ttft_s": m["ttft_s"],
        "total_s": m["total_s"], "conditions": conditions,
    }


def _formater(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float):
        return f"{valeur:.3f}"
    return str(valeur)


def _fmt(valeur, decimales: int = 1) -> str:
    return "n/a" if valeur is None else f"{valeur:.{decimales}f}"


def _mediane(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return statistics.median(valeurs) if valeurs else None


def afficher_resume(lignes: list[dict]) -> None:
    groupes: dict[tuple[str, str], list[dict]] = {}
    for ligne in lignes:
        if ligne["type"] == "contexte":
            groupes.setdefault((ligne["modele"], ligne["cible"]), []).append(ligne)
    if not groupes:
        return
    entete = (f"{'Modèle':<24}{'Contexte':>10}{'Tokens prompt':>15}{'Lecture tok/s':>15}"
              f"{'Génération tok/s':>18}{'1er token (s)':>15}{'Total (s)':>11}{'n':>4}")
    print("\nRésumé (médianes, échauffement exclu)")
    print(entete)
    print("-" * len(entete))
    for (modele, cible), groupe in groupes.items():
        print(
            f"{modele:<24}{'~' + cible:>10}"
            f"{_fmt(_mediane([g['prompt_tokens'] for g in groupe]), 0):>15}"
            f"{_fmt(_mediane([g['prompt_tok_s'] for g in groupe])):>15}"
            f"{_fmt(_mediane([g['gen_tok_s'] for g in groupe])):>18}"
            f"{_fmt(_mediane([g['ttft_s'] for g in groupe]), 2):>15}"
            f"{_fmt(_mediane([g['total_s'] for g in groupe]), 1):>11}"
            f"{len(groupe):>4}"
        )


# --------------------------------------------------------------------------- #
# Réponses qualitatives (aveugles)
# --------------------------------------------------------------------------- #
def ecrire_reponses(chemin_md: Path, chemin_cle: Path, reponses: dict, modeles: list[str],
                    graine: int, date_essai: str) -> None:
    cle = {
        "avertissement": "Ne pas ouvrir avant d'avoir noté toutes les réponses.",
        "date": date_essai,
        "graine": graine,
        "taches": {},
    }
    lignes = [
        f"# Réponses à noter à l'aveugle ({date_essai})",
        "",
        "Notez chaque réponse sur trois critères, de 0 à 3 : **fidélité** à la consigne, "
        "**qualité du français**, **respect du format** demandé (JSON, nombre de mots, etc.).",
        "Les modèles sont masqués. La correspondance A/B/C est dans le fichier de clé, "
        "à n'ouvrir qu'après la notation.",
        "",
    ]
    for index, tache in enumerate(TACHES):
        disponibles = [m for m in modeles if (tache["id"], m) in reponses]
        if not disponibles:
            continue
        ordre = list(disponibles)
        random.Random(graine + index).shuffle(ordre)
        labels = [chr(ord("A") + i) for i in range(len(ordre))]
        cle["taches"][tache["id"]] = {lab: m for lab, m in zip(labels, ordre)}
        lignes += [
            f"## {tache['id']} : {tache['titre']}",
            "",
            "**Consigne :**",
            "",
            "````text",
            tache["prompt"],
            "````",
            "",
            f"**Attendu (pour la notation) :** {tache['attendu']}",
            "",
        ]
        for lab, modele in zip(labels, ordre):
            lignes += [
                f"### Réponse {lab}",
                "",
                "````text",
                reponses[(tache["id"], modele)].strip(),
                "````",
                "",
                "Notes : fidélité __/3 · français __/3 · format __/3",
                "",
            ]
    chemin_md.write_text("\n".join(lignes), encoding="utf-8")
    chemin_cle.write_text(json.dumps(cle, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Programme principal
# --------------------------------------------------------------------------- #
def analyser_arguments(argv=None) -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description=("Banc de mesure Ollama (CPU) : débit, latence et réponses qualitatives "
                     "à noter à l'aveugle. Sans dépendance externe."),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parseur.add_argument("--models", default=MODELES_PAR_DEFAUT,
                         help="Tags Ollama séparés par des virgules.")
    parseur.add_argument("--runs", type=int, default=3,
                         help="Nombre de mesures par modèle et par taille de contexte.")
    parseur.add_argument("--out", default=None,
                         help=("Fichier CSV de sortie. Par défaut : bench/resultats/<date>.csv. "
                               "Si le fichier existe déjà, un suffixe horaire est ajouté."))
    parseur.add_argument("--url", default=URL_PAR_DEFAUT,
                         help="Adresse de l'API Ollama (variable d'environnement OLLAMA_URL).")
    parseur.add_argument("--contexts", default=CONTEXTES_PAR_DEFAUT,
                         help="Tailles de prompt cibles en tokens, séparées par des virgules.")
    parseur.add_argument("--conditions", default="",
                         help=("Note libre sur les conditions (ex. 'secteur, perf mode, 24 °C, "
                               "ventilateur audible'). Recopiée dans chaque ligne du CSV."))
    parseur.add_argument("--timeout", type=float, default=TIMEOUT_DEFAUT,
                         help="Délai maximal d'une requête, en secondes.")
    args = parseur.parse_args(argv)
    if args.runs < 1:
        parseur.error("--runs doit être au moins 1.")
    try:
        args.contextes_liste = [int(c) for c in args.contexts.split(",") if c.strip()]
    except ValueError:
        parseur.error("--contexts doit contenir des entiers, ex. 500,2000,8000.")
    if not args.contextes_liste or any(c <= 0 for c in args.contextes_liste):
        parseur.error("--contexts doit contenir des entiers strictement positifs.")
    args.modeles_liste = [m.strip() for m in args.models.split(",") if m.strip()]
    if not args.modeles_liste:
        parseur.error("--models ne doit pas être vide.")
    args.url = args.url.rstrip("/")
    return args


def chemin_sortie(out: str | None, date_essai: str, maintenant: str) -> Path:
    chemin = Path(out) if out else SCRIPT_DIR / "resultats" / f"{date_essai}.csv"
    if chemin.exists():
        chemin = chemin.with_name(f"{chemin.stem}-{maintenant}{chemin.suffix}")
    return chemin


def main(argv=None) -> int:
    # Sous Windows, la console peut être en cp1252 : on force UTF-8 si possible.
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    args = analyser_arguments(argv)
    url = args.url

    try:
        installes = modeles_installes(url, args.timeout)
    except OllamaInjoignable as exc:
        print(f"Ollama est injoignable sur {url} ({exc}).\n"
              "  - Vérifiez que l'application Ollama est lancée.\n"
              "  - Ou indiquez la bonne adresse avec --url ou la variable OLLAMA_URL.",
              file=sys.stderr)
        return CODE_INJOIGNABLE
    except OllamaErreur as exc:
        print(f"Erreur de l'API Ollama sur {url} : {exc}", file=sys.stderr)
        return CODE_INJOIGNABLE

    disponibles = []
    for modele in args.modeles_liste:
        if normaliser_tag(modele) in installes:
            disponibles.append(modele)
        else:
            print(f"Modèle absent : {modele}  ->  installez-le avec : ollama pull {modele}",
                  file=sys.stderr)
    if not disponibles:
        print("Aucun des modèles demandés n'est installé. Rien à mesurer.", file=sys.stderr)
        return CODE_AUCUN_MODELE

    maintenant = dt.datetime.now()
    date_essai = maintenant.strftime("%Y-%m-%d")
    horodatage_run = maintenant.strftime("%Y%m%d-%H%M%S")
    chemin_csv = chemin_sortie(args.out, date_essai, maintenant.strftime("%H%M%S"))
    chemin_csv.parent.mkdir(parents=True, exist_ok=True)
    stem = chemin_csv.stem
    chemin_md = chemin_csv.with_name(f"{stem}-reponses.md")
    chemin_cle = chemin_csv.with_name(f"{stem}-cle.json")
    graine = random.SystemRandom().randrange(2 ** 32)

    print(f"Banc : {', '.join(disponibles)} | runs={args.runs} | contextes={args.contextes_liste} "
          f"| url={url}")
    print(f"Sortie CSV : {chemin_csv}")

    lignes: list[dict] = []
    reponses: dict[tuple[str, str], str] = {}
    code = CODE_OK
    actifs: list[str] = []

    fichier = open(chemin_csv, "w", newline="", encoding="utf-8-sig")
    try:
        ecrivain = csv.DictWriter(fichier, fieldnames=COLONNES, delimiter=";")
        ecrivain.writeheader()
        fichier.flush()

        def enregistrer(ligne: dict) -> None:
            lignes.append(ligne)
            ecrivain.writerow({k: _formater(v) for k, v in ligne.items()})
            fichier.flush()

        for modele in disponibles:
            print(f"\n== {modele} ==")
            try:
                # Échauffement non compté : charge le modèle avec les mêmes options.
                generer(url, modele, "Réponds uniquement par le mot OK.", args.timeout)
            except ModeleAbsent:
                print(f"Modèle absent : {modele}  ->  ollama pull {modele}", file=sys.stderr)
                continue
            actifs.append(modele)
            print("  échauffement effectué")

            for contexte in args.contextes_liste:
                for run in range(1, args.runs + 1):
                    nonce = f"{horodatage_run}-{modele}-{contexte}-{run}"
                    prompt, mots = prompt_contexte(contexte, nonce)
                    rep = generer(url, modele, prompt, args.timeout)
                    ligne = construire_ligne(horodatage_run, modele, "contexte", str(contexte),
                                             run, mots, rep, args.conditions)
                    enregistrer(ligne)
                    print(f"  ctx ~{contexte:>5} run {run}/{args.runs} : "
                          f"lecture {_fmt(ligne['prompt_tok_s'])} tok/s "
                          f"({ligne['prompt_tokens']} tokens), "
                          f"génération {_fmt(ligne['gen_tok_s'])} tok/s, "
                          f"1er token {_fmt(ligne['ttft_s'], 2)} s, total {_fmt(ligne['total_s'])} s")

            for tache in TACHES:
                rep = generer(url, modele, tache["prompt"], args.timeout)
                reponses[(tache["id"], modele)] = rep.get("response", "")
                enregistrer(construire_ligne(horodatage_run, modele, "qualitatif", tache["id"],
                                             1, 0, rep, args.conditions))
                print(f"  tâche {tache['id']} ({tache['titre']}) : terminée")

    except ModeleAbsent as exc:
        print(f"Modèle absent : {exc.modele}  ->  ollama pull {exc.modele}", file=sys.stderr)
        code = CODE_AUCUN_MODELE
    except OllamaInjoignable as exc:
        print(f"\nOllama s'est arrêté ou est devenu injoignable ({exc}). "
              "Résultats partiels conservés.", file=sys.stderr)
        code = CODE_INJOIGNABLE
    except OllamaErreur as exc:
        print(f"\nErreur de l'API Ollama : {exc}. Résultats partiels conservés.", file=sys.stderr)
        code = CODE_INJOIGNABLE
    except KeyboardInterrupt:
        print("\nInterrompu (Ctrl+C). Résultats partiels conservés.", file=sys.stderr)
        code = CODE_INTERRUPTION
    finally:
        fichier.close()
        if reponses and actifs:
            ecrire_reponses(chemin_md, chemin_cle, reponses, actifs, graine, date_essai)
            print(f"\nRéponses à noter à l'aveugle : {chemin_md}")
            print(f"Clé de correspondance (ne pas ouvrir avant notation) : {chemin_cle}")

    print(f"CSV : {chemin_csv}")
    afficher_resume(lignes)
    return code


if __name__ == "__main__":
    sys.exit(main())

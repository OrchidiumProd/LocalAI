# Banc de mesure local (Ollama, CPU)

Le banc mesure, sur le poste de référence, le débit et la latence des modèles Gemma 4
servis par Ollama, puis produit des réponses qualitatives à noter à l'aveugle.
Il n'utilise que la bibliothèque standard Python (3.10 ou plus récent), sans installation.

## Lancer

Pré-requis : Ollama lancé, modèles déjà téléchargés (`ollama pull gemma4:e2b`, `ollama pull gemma4:e4b`).

```powershell
# Aide
python bench\bench.py --help

# Run standard : 2 modèles, 3 mesures par taille de contexte
python bench\bench.py --models gemma4:e2b,gemma4:e4b --runs 3 --conditions "secteur, perf optimales, 22 C, ventilo calme"
```

Options utiles :

| Option | Défaut | Rôle |
|---|---|---|
| `--models` | `gemma4:e2b,gemma4:e4b` | Tags Ollama, séparés par des virgules |
| `--runs` | `3` | Mesures par modèle et par contexte (l'échauffement n'est pas compté) |
| `--out` | `bench/resultats/<date>.csv` | Fichier CSV de sortie (créé si besoin) |
| `--url` | `http://localhost:11434` ou `OLLAMA_URL` | Adresse de l'API Ollama |
| `--contexts` | `500,2000,8000` | Tailles de prompt cibles, en tokens environ |
| `--conditions` | vide | Note libre recopiée dans chaque ligne (température, bruit, etc.) |
| `--timeout` | `1800` | Délai maximal d'une requête, en secondes |

Si Ollama ne répond pas, le script l'indique et s'arrête (code 2).
Si un modèle n'est pas installé, il affiche `ollama pull <tag>` et passe au suivant.
Ctrl+C conserve les lignes déjà écrites dans le CSV.

## Ce que fait le banc

1. Vérifie que Ollama répond et que les modèles sont installés (`/api/tags`).
2. Pour chaque modèle, fait un appel d'échauffement non compté (charge le modèle en mémoire).
3. Pour chaque taille de contexte et chaque run, appelle `/api/generate` avec
   `stream: false`, `num_ctx: 16384`, `temperature: 0`, `num_predict: 256`, `keep_alive: 10m`.
   Le prompt demande une synthèse en 5 puces d'un texte de remplissage fictif, déterministe.
4. Lance les 5 tâches qualitatives (une fois par modèle) et écrit les réponses à noter.
5. Affiche un tableau de médianes par modèle et par contexte.

## Colonnes du CSV

Séparateur `;`, encodage UTF-8 avec BOM (import direct dans Excel).
Les nombres utilisent le point décimal.

| Colonne | Signification |
|---|---|
| `horodatage` | Début du run (sert aussi à rendre chaque prompt unique) |
| `modele` | Tag Ollama |
| `type` | `contexte` (mesure de débit) ou `qualitatif` (tâche de notation) |
| `cible` | Taille de contexte visée, ou identifiant de tâche (T1 à T5) |
| `run` | Numéro de la mesure |
| `mots_filler` | Nombre de mots du texte de remplissage (indicatif) |
| `prompt_tokens` | **Nombre réel de tokens du prompt**, lu dans `prompt_eval_count`. C'est la valeur à retenir, pas la cible |
| `prompt_eval_s` | Durée d'évaluation du prompt, en secondes |
| `prompt_tok_s` | **Débit de lecture du prompt** = `prompt_tokens / prompt_eval_s` |
| `gen_tokens` | Tokens générés (`eval_count`) |
| `gen_s` | Durée de génération, en secondes |
| `gen_tok_s` | **Débit de génération** = `gen_tokens / gen_s` |
| `chargement_s` | Temps de chargement du modèle (`load_duration`). Proche de 0 si le modèle est déjà en mémoire |
| `ttft_s` | **Temps avant le premier token, approximé** = `chargement_s + prompt_eval_s`. Ne compte ni le réseau ni le premier décodage |
| `total_s` | Durée totale de la requête (`total_duration`) |
| `conditions` | Valeur de `--conditions` |

Le tableau récapitulatif affiche les médianes par modèle et par contexte, sur les runs `contexte`.

## Notation à l'aveugle

Le run produit deux fichiers à côté du CSV :

- `<date>-reponses.md` : les réponses des 5 tâches, avec les modèles masqués derrière A, B, C.
  Chaque tâche a son propre tirage, donc A n'est pas toujours le même modèle.
- `<date>-cle.json` : la correspondance A/B/C -> modèle, par tâche.

Procédure :

1. Ouvrez uniquement le `-reponses.md`. Ne lisez pas le `-cle.json`.
2. Pour chaque réponse, notez de 0 à 3 : **fidélité** à la consigne, **qualité du français**,
   **respect du format** (JSON valide, phrase unique, moins de 25 mots, etc.). La ligne « Attendu » sert de repère.
3. Une fois toutes les notes saisies, ouvrez le `-cle.json` et reportez les notes par modèle.

Limites à garder en tête :

- Un modèle peut se désigner lui-même dans sa réponse (« en tant que Gemma… »). Si c'est le cas, notez
  quand même la réponse sur le fond. Ne la « corrigez » pas en la comparant à l'autre.
- Une seule réponse par tâche et par modèle (température 0). Avec 5 tâches, l'écart doit être net pour être retenu.
- La mesure de débit ne mesure que la machine du moment. Comparez deux runs faits dans les mêmes conditions.

## Conditions de mesure

Avant chaque run :

- Fermez les applications lourdes : navigateur, Teams ou Outlook, IDE, jeux, synchronisations cloud.
  Vérifiez le gestionnaire des tâches (CPU et RAM au repos).
- Branchez le secteur. Une batterie réduit les fréquences et fausse les débits.
- Réglez le mode d'alimentation sur « Performances optimales » (Windows : Paramètres > Système > Alimentation, ou
  Panneau de configuration > Options d'alimentation). Le mode silencieux bride le CPU.
- Notez dans `--conditions` la température ambiante, la température de surface si elle est connue,
  et si le ventilateur est audible ou non. Un portable qui chauffe peut passer en limitation thermique
  et faire chuter le débit au fil des runs.
- Laissez le portable refroidir entre deux séries si la machine est chaude.

Les runs d'un même contexte se suivent. Si le débit baisse nettement d'un run à l'autre, c'est
souvent la température ou un processus de fond qui s'est lancé. Notez-le dans les conditions.

## Fichiers

- `bench/bench.py` : le banc.
- `bench/resultats/` : CSV, réponses et clés, un jeu par date (dossier créé au premier run).

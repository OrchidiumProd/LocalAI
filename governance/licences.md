# Registre des licences des briques logicielles

Ce registre liste les licences des briques du POC. Il ne remplace pas une analyse juridique.
Les points marqués **juridique** doivent être validés par le service juridique avant toute mise en production.

| Brique | Licence | Ce qui est permis | Point d'attention |
|---|---|---|---|
| Ollama | MIT | Usage, copie, modification, redistribution, y compris commerciale, avec mention du copyright et de la licence. | Aucun blocage connu. Désactiver les fonctions cloud (`OLLAMA_NO_CLOUD=1`) pour rester 100 % local, voir `isolement.md`. |
| n8n | Sustainable Use License (« fair-code ») | Usage interne de l'entreprise, développement de workflows pour son propre compte. | **Juridique.** Revente, hébergement de n8n pour des tiers, ou offre de service géré basée sur n8n sont interdits. Ce n'est pas une licence open source au sens OSI. Les fonctions Enterprise relèvent d'une licence séparée. |
| Gemma 4 (e2b, e4b, 26b-a4b-it-qat) | Apache 2.0 ([annonce Google, 2 avril 2026](https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/)) | Usage, modification, redistribution, y compris commerciale, avec notice et mention des modifications. | Changement notable : les générations Gemma précédentes avaient des conditions d'utilisation propres à Google ; Gemma 4 passe en Apache 2.0. **Juridique.** Vérifier aussi la licence du tag Ollama réellement téléchargé. |
| Docker Engine et Docker Compose | Apache 2.0 (moteur et plugin Compose) | Usage et redistribution libres, avec mention de la licence. | Aucun blocage connu. |
| Docker Desktop (Windows 11) | Licence propriétaire | Usage gratuit pour les particuliers, petites entreprises, éducation et projets open source, sous seuils. | **Juridique.** Un usage professionnel au-delà des seuils de l'offre gratuite (taille de l'entreprise ou chiffre d'affaires) impose une souscription payante. À confirmer pour la structure concernée. |

## Détail par brique

### Ollama

- Licence : MIT.
- Permis : tout usage, y compris commercial.
- À faire : fixer la version déployée, et conserver le fichier de licence avec la version installée.

### n8n

- Licence : Sustainable Use License, « fair-code ».
- Permis : usage interne, automatisations pour l'entreprise elle-même.
- Interdit : revente, sous-licence, hébergement ou gestion de n8n pour des tiers.
- À faire : **juridique** doit confirmer que le POC reste dans l'usage interne, et qu'aucune
  démonstration ou prestation client ne sort de ce cadre.

### Gemma 4

- Licence annoncée : Apache 2.0.
- À faire : relever la licence sur la fiche officielle, noter la date de relevé et l'URL exacte,
  puis mettre à jour `modeles.yaml`. Si la licence réelle diffère, passer le modèle en `a_tester`
  et signaler au juridique.

### Docker

- Moteur et Compose : Apache 2.0.
- Docker Desktop : vérifier l'éligibilité à l'offre gratuite pour la structure, avant d'installer
  sur le poste de référence en contexte professionnel.

## Mise à jour

| Date | Modification | Par |
|---|---|---|
| 2026-12-03 | Création du registre (version initiale). | à compléter |

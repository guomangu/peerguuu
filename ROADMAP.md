# Roadmap — peerguuu

_Dernière mise à jour : 2026-12-16_

Cette page contient les objectifs ouverts du module GUUU Media Center. Le cahier des charges complet et la maquette sont dans ce dépôt. Le jalon Architecture & stockage privé est intégré; sa preuve est dans Git.

- [ ] **Retirer les modules tiers (`IN_PROGRESS`)** — Le nettoyage local, l’outil ponctuel en aperçu par défaut et ses tests sont intégrés. Avant toute suppression réelle, le coordinateur doit refaire l’aperçu live et comparer les IDs visibles; aucun worker n’a lancé `--apply`. L’outil ne cible que les IDs directs non-GUUU et non vides sous `/{username}/.apps`, compare le snapshot récursif visible (chemins, types, taille affichée, mtime à la minute), reconnecte après chaque `rm`, puis vérifie l’absence exacte du chemin. Limites: `ls -l` omet les fichiers masqués, les métadonnées sont arrondies, et les répertoires imbriqués avec espaces arrêtent le traitement car le parseur CLI Peergos sépare sur whitespace. Ne pas toucher à `peergos-data/` ni exécuter au démarrage du service.
- [ ] **Outils locaux facultatifs (`PENDING`)** — Préparer des fiches publiques avec aperçu, consentement et attributions; étudier le compagnon SLC séparé sans contourner le bac à sable. En pause jusqu’à la fin du nettoyage.
- [ ] **Application Peergos complète (`PENDING`)** — Galerie récursive, vues galerie/liste, fiches, lecteur natif et commandes GUUU responsive/accessibles.
- [ ] **Intégration, QA et distribution (`PENDING`)** — Tests automatisés et exploratoires, paquet et procédure de mise à jour/retrait, matrice d’essais avec preuves et appareils indisponibles explicitement marqués.

`swarm_tools` n’étant pas exposé dans la session, ces jalons sont consignés dans ce fichier; aucun enregistrement équivalent dans `state/swarm.db` n’a pu être créé.

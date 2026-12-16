# Roadmap — peerguuu

_Dernière mise à jour : 2026-12-16_

Cette page contient les objectifs ouverts du module GUUU Media Center. Le cahier des charges complet et la maquette sont dans ce dépôt. Le jalon Architecture & stockage privé est intégré; sa preuve est dans Git.

- [ ] **Retirer les modules tiers (`IN_PROGRESS`)** — Supprimer du dépôt et du staging local les applications amont et leurs imports/correctifs; garder seulement les sources créées par GUUU. Ajouter un utilitaire ponctuel, en aperçu par défaut, pour inventorier puis retirer les apps non-GUU présentes dans `/{username}/.apps`; le compte actif ne sera modifié qu’après revue de l’inventaire par le coordinateur. Ne pas toucher à `peergos-data/`.
- [ ] **Outils locaux facultatifs (`PENDING`)** — Préparer des fiches publiques avec aperçu, consentement et attributions; étudier le compagnon SLC séparé sans contourner le bac à sable. En pause jusqu’à la fin du nettoyage.
- [ ] **Application Peergos complète (`PENDING`)** — Galerie récursive, vues galerie/liste, fiches, lecteur natif et commandes GUUU responsive/accessibles.
- [ ] **Intégration, QA et distribution (`PENDING`)** — Tests automatisés et exploratoires, paquet et procédure de mise à jour/retrait, matrice d’essais avec preuves et appareils indisponibles explicitement marqués.

`swarm_tools` n’étant pas exposé dans la session, ces jalons sont consignés dans ce fichier; aucun enregistrement équivalent dans `state/swarm.db` n’a pu être créé.

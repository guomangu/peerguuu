# Roadmap — peerguuu

_Dernière mise à jour : 2026-12-16_

Cette page contient les objectifs ouverts du module GUUU Media Center. Le cahier des charges complet et la maquette sont dans ce dépôt. Le jalon Architecture & stockage privé et le retrait des modules tiers sont terminés.

- [ ] **Lot A — paquet Peergos et parcours minimum (`IN_PROGRESS`)** — Créer `apps/guuu-media-center/` avec manifeste et assets, intégration au provisionneur, sélection d’une racine accordée, listing réel, ouverture d’un média et lecture native HTML5. Garder l’application autonome, sans requêtes externes ni copie complète des médias. Tester sur mocks et navigateur local; ne pas installer sur l’instance publique pendant ce jalon.
- [ ] **Lot B — bibliothèque et navigation (`PENDING`)** — Construire les vues Galerie/Liste, les rangées mixtes par dossier, la recherche, les fiches et le retour accessible, selon la maquette et le cahier.
- [ ] **Lot C — progression et robustesse média (`PENDING`)** — Persister préférences/progression dans les données privées GUUU; gérer révocation, erreurs, plages natives, pistes disponibles et reprise sans perdre l’état de pause.
- [ ] **Outil local facultatif (`PENDING`)** — Préparer les métadonnées avec consentement avant réseau, attribution et import sans modifier les originaux.
- [ ] **Diffusion facultative (`PENDING`)** — Prototyper le compagnon/adaptateur SLC séparément; laisser l’action désactivée jusqu’à validation de l’échange autorisé et d’un récepteur réel.
- [ ] **QA et distribution (`PENDING`)** — Automatiser les contrats et parcours; faire la revue BrowserOS responsive/accessibilité; fournir la matrice, le paquet reproductible et les limites non testées.

Jalons terminés : 2 (architecture/stockage privé, retrait des modules tiers). `swarm_tools` n’étant pas exposé dans la session, aucun état équivalent dans `state/swarm.db` n’a pu être créé.

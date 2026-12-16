# Roadmap — peerguuu

_Dernière mise à jour : 2026-12-16_

Cette page contient les objectifs ouverts du module GUUU Media Center. Le cahier des charges complet et la maquette sont dans ce dépôt. Le jalon Architecture & stockage privé et le retrait des modules tiers sont terminés.

- [ ] **Lot B — bibliothèque et navigation (`BLOCKED`)** — Le code est intégré, 66 tests passent; les sources v0.2.0 sont copiées sous `/.apps/guuumediacenter`, mais le Launcher confirme qu’aucune app n’est installée. Le ZIP reproductible est prêt. Reprise : ajouter le ZIP via l’interface « Application personnalisée », vérifier le Launcher, puis obtenir l’accord de l’utilisateur avant la revue BrowserOS, car `initialize()` lit `/peergos-api/v0/grants/`. Aucun grant ni média privé n’a été consulté.
- [ ] **Lot C — progression et robustesse média (`PENDING`)** — Persister préférences/progression dans les données privées GUUU; valider les plages natives, pistes disponibles et reprise sans perdre l’état de pause. Le contrôle unique de révocation et le nettoyage du lecteur sont déjà livrés.
- [ ] **Outil local facultatif (`PENDING`)** — Préparer les métadonnées avec consentement avant réseau, attribution et import sans modifier les originaux.
- [ ] **Diffusion facultative (`PENDING`)** — Prototyper le compagnon/adaptateur SLC séparément; laisser l’action désactivée jusqu’à validation de l’échange autorisé et d’un récepteur réel.
- [ ] **QA et distribution (`PENDING`)** — Automatiser les contrats et parcours; faire la revue BrowserOS responsive/accessibilité; fournir la matrice, le paquet reproductible et les limites non testées.

Jalons terminés : 3 (architecture/stockage privé, retrait des modules tiers, Lot A). Lot A est validé par 53 tests automatisés et une revue BrowserOS sur données synthétiques locales; l’instance Peergos publique et les médias privés n’ont pas été utilisés. `swarm_tools` n’étant pas exposé dans la session, aucun état équivalent dans `state/swarm.db` n’a pu être créé.

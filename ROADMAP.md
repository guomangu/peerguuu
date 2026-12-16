# Roadmap — peerguuu

_Dernière mise à jour : 2026-12-16_

Cette page contient les objectifs ouverts du module GUUU Media Center. Le cahier des charges complet et la maquette sont dans ce dépôt. Le jalon Architecture & stockage privé et le retrait des modules tiers sont terminés.

- [ ] **Lot B — bibliothèque et navigation (`IN_PROGRESS`)** — Développer les rangées mixtes par dossier, les fiches, la navigation et la recherche selon la maquette. Élargir la tentative de lecture native aux extensions vidéo/audio courantes non encore reconnues (AVI, MKV, MOV, M4B, Opus, etc.) et conserver un retour honnête si le codec manque.
- [ ] **Lot C — progression et robustesse média (`PENDING`)** — Persister préférences/progression dans les données privées GUUU; valider les plages natives, pistes disponibles et reprise sans perdre l’état de pause. Le contrôle unique de révocation et le nettoyage du lecteur sont déjà livrés.
- [ ] **Outil local facultatif (`PENDING`)** — Préparer les métadonnées avec consentement avant réseau, attribution et import sans modifier les originaux.
- [ ] **Diffusion facultative (`PENDING`)** — Prototyper le compagnon/adaptateur SLC séparément; laisser l’action désactivée jusqu’à validation de l’échange autorisé et d’un récepteur réel.
- [ ] **QA et distribution (`PENDING`)** — Automatiser les contrats et parcours; faire la revue BrowserOS responsive/accessibilité; fournir la matrice, le paquet reproductible et les limites non testées.

Jalons terminés : 3 (architecture/stockage privé, retrait des modules tiers, Lot A). Lot A est validé par 53 tests automatisés et une revue BrowserOS sur données synthétiques locales; l’instance Peergos publique et les médias privés n’ont pas été utilisés. `swarm_tools` n’étant pas exposé dans la session, aucun état équivalent dans `state/swarm.db` n’a pu être créé.

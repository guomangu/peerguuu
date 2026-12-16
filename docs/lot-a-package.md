# Lot A — manifeste, autorisations et distribution

## Identité et format installable

La source du paquet appartient au dépôt sous `apps/guuu-media-center/`. Peergos attend un `peergos-app.json` à la racine du paquet et son point d’entrée `assets/index.html`. Le manifeste de Lot A garde le format Peergos `schemaVersion: 1`, présente `GUUU Media Center` dans le Launcher et utilise la version initiale `0.1.0`. Le provisionneur dérive l’identifiant `guuumediacenter` depuis `displayName`; le paquet n’introduit pas de champ d’identité supplémentaire non documenté dans le manifeste Peergos.

Le provisionneur prépare localement une copie de `peergos-app.json` et `assets/**` dans le staging ignoré `peergos-apps/`, puis importe uniquement la source déclarée par `LOCAL_APP_SOURCES`. Il monte le staging en lecture seule sous `/opt/peergos/community-apps`. Les changements livrés aux assets doivent incrémenter `version`: le provisionneur saute les transferts lorsque la version distante égale la version locale. Le dossier `data/` de l’application reste privé et hors du paquet.

## Parcours d’accès de Lot A

Au lancement, l’application demande `GET /peergos-api/v0/grants/`, conserve les grants persistants non périmés et utilise leur `grantId` pour demander la racine via `GET /peergos-api/v0/folder/{grantId}/`. Si aucune racine utilisable n’existe, ou lorsque l’utilisateur choisit d’ajouter une bibliothèque, elle ouvre `GET /peergos-api/v0/folders/?persist=true`. Peergos demande alors à l’utilisateur d’autoriser la lecture persistante; une annulation retourne une liste vide. Le texte `path` du grant sert seulement à nommer la bibliothèque dans l’interface et ne forme jamais une URL.

Lot A n’écrit ni dans les bibliothèques ni dans les données applicatives. Le manifeste ne déclare donc aucune permission additionnelle : en particulier, `READ_CHOSEN_FOLDER` n’est pas requis pour les grants persistants sélectionnés à l’exécution. Peergos documente qu’il n’existe pas de permission manifest pour les dossiers accordés; cette permission concerne le dossier transmis au lancement ou le picker de dossier non persistant. `STORE_APP_DATA` n’est pas déclaré tant que Lot A ne conserve pas de préférences ou de progression.

Les listes sont lues par URL relative au grant. Les fichiers vidéo/audio originaux sont remis directement à `src` d’un `HTMLVideoElement` ou `HTMLAudioElement`; le module ne télécharge pas le média via `fetch` pour créer un Blob. Le streaming et les plages restent sous le contrôle du service worker Peergos. Lot A ne charge aucun HLS, CDN, cast ou domaine externe.

## Erreurs et limites du lecteur

Après une réponse 404 pendant le listing, le module relit les grants une seule fois. Si le grant courant a disparu ou est périmé, il arrête le lecteur, retire sa source, invalide les callbacks, vide les listes/breadcrumbs/recherche et revient au choix d’un dossier. Si le grant est toujours présent, il signale que le dossier a pu être déplacé et laisse un retry manuel. Une erreur de média déclenche le même contrôle unique; si le grant est toujours actif, le lecteur propose une reprise manuelle sans relancer la requête automatiquement.

Les extensions reconnues dans cette première tranche sont volontairement limitées. Les autres fichiers restent visibles, mais ne peuvent pas encore être ouverts depuis la liste. Les associations de fichiers du manifeste ne sont pas déclarées : le parcours de lancement par `?path=` n’est pas implémenté ni testé.

## Vérification et limites

Les tests automatisés utilisent des réponses simulées et valident le manifeste, l’identité attendue, les fichiers de paquet, l’idempotence du staging, le trajet des grants, les URLs natives et le nettoyage du lecteur révoqué. La revue BrowserOS sur localhost a parcouru le listing et l’ouverture d’un WAV synthétique; elle a aussi vérifié Galerie/Liste, les noms accessibles mobile et la fermeture clavier du tiroir. Ces preuves ne valident pas une installation ou un accès au compte Peergos réel.

Aucun compte de test, média privé ou instance Peergos isolée n’est disponible dans le checkout. L’installation sur `peerguuu.service`, l’approbation d’un vrai grant, le streaming/Range d’un média réel et la lecture sur une TV restent hors de Lot A et ne sont pas déclarés validés.

## Sources primaires consultées le 2026-12-16

- [Peergos — Custom Apps](https://book.peergos.org/features/apps.html) — structure du paquet, manifeste, permissions, autorisation persistante via `/folders/?persist=true`, `/grants/`, lecture relative via `/folder/{grantId}/` et streaming de médias par URL directe.
- [Peergos — Streaming](https://book.peergos.org/features/streaming.html) — lecture directe des grands fichiers avec un élément vidéo HTML5 et faible usage mémoire.
- [Peergos web-ui v1.46.0](https://github.com/Peergos/web-ui/releases/tag/v1.46.0), release publiée le 2026-12-15 — version installée par ce projet; confirme notamment le durcissement d’isolation des applications.

La documentation Custom Apps décrit les endpoints sans numéro de version distinct; leur comportement exact doit encore être confirmé sur une instance de test v1.46.0 avant une validation de compte réel.

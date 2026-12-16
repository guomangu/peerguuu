# Lot B — navigation, aperçus et lecture native

## Parcours et navigation

La bibliothèque affiche les sous-dossiers directs sous forme de rangées repliables indépendantes. Une rangée ouverte contient seulement les enfants directs du dossier; les fichiers directs sont regroupés dans la rangée virtuelle « Fichiers de ce dossier ». Si la racine ne contient que des fichiers, cette rangée porte le nom de la bibliothèque. Galerie et Liste affichent les mêmes entrées. Le premier affichage ouvre le premier sous-dossier non vide après des listings séquentiels, limités aux enfants directs. L’application ne parcourt pas le Drive récursivement.

Chaque ouverture de rangée charge son listing à la demande. La recherche filtre localement les noms déjà reçus. La navigation conserve en mémoire pendant la session le filtre, la vue, les rangées ouvertes, le défilement horizontal/vertical et le focus. Les segments de chemin restent relatifs au grant et sont encodés une fois chacun. Les métadonnées visibles sont limitées aux informations que l’API de listing fournit; l’application n’invente ni taille, date, codec, HDR ni résolution.

## Aperçus et lecture

Les miniatures utilisent uniquement la route documentée `GET /peergos-api/v0/folder/{grantId}/{segments}?preview=true`. La réponse attendue est le Base64 brut indiqué par la documentation Peergos, puis le client valide le Base64 et reconnaît le type d’image depuis sa signature avant de former une URI `data:`. Les cartes n’assignent jamais l’URL complète du média à une image. Les demandes d’aperçu sont paresseuses (IntersectionObserver), limitées à deux en parallèle et gardées seulement en mémoire dans un cache LRU plafonné à 8 MiB d’URI, 120 entrées et 1,5 MB par aperçu. Le client refuse un corps Base64 supérieur à 1 MiB. Ces limites bornent les chaînes conservées; elles ne constituent pas une mesure de la mémoire totale du navigateur.

Vidéo et audio utilisent directement le chemin du grant comme source d’un élément HTML5 après l’action explicite « Ouvrir ». Le JavaScript de l’application ne télécharge pas le média pour fabriquer un Blob. Les extensions usuelles, y compris MKV, AVI, MOV, FLAC, M4B et Opus, restent visibles et peuvent être tentées nativement; le navigateur décide du codec et son erreur est présentée sans attribuer de compatibilité. Aucun HLS, cast, CDN, domaine externe ou source distante n’est activé. Une image plein format n’est chargée dans le lecteur qu’après activation explicite de son entrée.

## Révocation et limites d’annulation

À la révocation ou à la disparition du grant, GUUU invalide sa génération, purge les listes, états dérivés et URI d’aperçu de ce grant, ferme le lecteur et interrompt les jobs fetch d’aperçu et de listing avec `AbortController`. Les gardes de génération empêchent ensuite le cache ou le rendu d’une réponse tardive. Un retour 404 déclenche au plus une relecture des grants pour distinguer un chemin absent d’un grant obsolète; un grant encore présent donne un message et une reprise manuelle.

La documentation Peergos décrit les routes et réponses, mais ne précise pas une enveloppe/version serveur distincte ici. Dans le bridge vérifié de Peergos web-ui v1.46.0, les appels d’app passent par un message au service worker et l’attente de sa réponse ne reçoit pas de signal d’annulation. Le code GUUU arrête donc ses propres fetch/lectures et interdit tout effet tardif, mais ne revendique pas l’annulation de la lecture déjà relayée côté hôte. Aucun changement n’est apporté au runtime Peergos.

## Paquet et permissions

Le manifeste Peergos reste à `schemaVersion: 1` et à la version `0.2.0`. Il ne déclare pas de permission supplémentaire: les grants persistants sont obtenus lors du choix explicite de bibliothèque, sans permission d’écriture. `READ_CHOSEN_FOLDER` reste inutile au parcours présent, qui n’utilise ni fichier de lancement `?path=` ni picker temporaire. Aucune préférence ou progression n’est persistée dans ce lot; aucun schéma de données n’est ajouté.

Le provisionneur local est versionné à part du paquet et prépare les assets avant connexion. Sous SELinux actif, il relabellise uniquement les assets copiés et le manifeste dans le staging, après chaque copie, avant le login; il ne relabellise ni le symlink d’import ni `data/`. Si `chcon` manque ou échoue, il s’arrête clairement avant connexion. Les changements d’assets exigent une hausse de version, car une version distante égale saute les transferts.

## Vérification et limites

Les tests automatisés couvrent le manifeste et le paquet, l’archive ZIP reproductible, les routes Peergos simulées, l’encodage des chemins accentués/avec espaces/`#`/`%`, les listings mixtes et racine fichiers-seuls, l’absence de scan récursif, les accordéons, recherche, retour et focus, le cache LRU, les aperçus paresseux, la révocation, l’ouverture native et la préparation SELinux avec conservation de `data/`. La suite complète a passé **66 tests**; `py_compile`, `node --check` et `git diff --check` passent aussi. Les scénarios automatisés utilisent des doubles locaux.

Le 16 décembre 2026, le provisionneur a synchronisé les ressources v0.2.0 dans le seul dossier source Peergos `/{username}/.apps/guuumediacenter`. Une vérification CLI en lecture seule a confirmé le manifeste v0.2.0 et `assets/index.html`, `styles.css`, `app-ui.js`, `peergos-client.js`. Le Launcher indique encore qu’aucune app n’est installée; cette synchronisation ne l’a donc pas intégrée au Launcher. L’archive ZIP est préparée à part pour l’interface d’ajout personnalisé. Aucun fichier sous `data/` n’a été listé ou lu; aucun autre paquet n’a été touché et le service n’a pas été redémarré.

La revue interactive dans BrowserOS reste à effectuer après ajout de l’archive et lancement de l’application. Son initialisation lit automatiquement `/peergos-api/v0/grants/`; aucun grant réel ni média privé n’a été consulté dans ce jalon. Pour reprendre, ajouter le ZIP dans l’interface Peergos, vérifier sa présence dans le Launcher, puis obtenir l’accord de l’utilisateur avant d’observer l’app active. Aucune lecture de média réel, de téléviseur ni de compatibilité de codec réelle n’est déclarée. Une réponse de preview Base64 documentée n’est pas à elle seule une preuve d’exécution sur la version serveur de l’instance.

## Sources primaires consultées le 2026-12-16

- [Peergos — Custom Apps](https://book.peergos.org/features/apps.html) — grants persistants, API de dossier et contrat Base64 de `?preview=true`.
- [Peergos web-ui v1.46.0 — `sw-sandbox.js`](https://github.com/Peergos/web-ui/blob/v1.46.0/assets/apps/sandbox/sw-sandbox.js) — relais des requêtes d’application et limite d’annulation côté hôte.
- [MDN — Using Fetch](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch) — annulation locale de Fetch et de la lecture du corps avec `AbortSignal`.
- [Podman — `podman run`](https://docs.podman.io/en/stable/markdown/podman-run.1.html) — relabellisation SELinux de fichiers ajoutés après montage.

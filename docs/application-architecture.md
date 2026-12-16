# Architecture de l’application GUUU Media Center

## État du dépôt et objectif

Le dépôt gère l’installation Peergos et le provisionnement du seul paquet dont GUUU possède le code : `apps/guuu-media-center/`. Ne pas intégrer, redistribuer ni dépendre d’applications communautaires amont. Le staging local généré et ignoré par Git est `peergos-apps/`; le conteneur le monte en lecture seule au chemin Peergos attendu `/opt/peergos/community-apps`. Ce chemin interne ne désigne pas le répertoire source local. La source du paquet contient `assets/index.html` comme point d’entrée et `peergos-app.json` comme manifeste.

L’application sert d’interface privée au Drive Peergos. Elle n’héberge ni ne copie les originaux. Les données de bibliothèque et les métadonnées sont lues dans les racines approuvées; préférences et progressions sont écrites dans l’espace privé de l’application. Le provisionneur ne met en place et à jour que ce paquet GUUU; le nettoyage d’applications déjà présentes dans le compte est une opération séparée et explicite.

## Contrat Peergos à employer

- **Droits du manifeste** — Demander `STORE_APP_DATA` pour les préférences et la progression. Ajouter `READ_CHOSEN_FOLDER` uniquement si le lancement par un fichier/dossier ou le sélecteur temporaire l’exige. Un accès persistant à une bibliothèque s’obtient par le dialogue de dossiers `?persist=true`; ne pas demander l’écriture. Éviter `CSP_UNSAFE_EVAL`, les permissions de contacts/messagerie et tout accès non utilisé.
- **Bibliothèques** — Au démarrage, lire `GET /peergos-api/v0/grants/`, ignorer les grants `stale`, puis appeler `GET /peergos-api/v0/folder/{grantId}/{chemin-relatif}`. S’il n’y a aucune racine valide, proposer « Choisir un dossier » via `/peergos-api/v0/folders/?persist=true`. Respecter le `write`/`persist` réellement accordé. Un sélecteur simple sans `persist=true` ne donne qu’un chemin utilisable pendant l’exécution.
- **Chemins** — Construire chaque URL à partir du grant courant et de segments relatifs; encoder chaque segment exactement une fois. Ne jamais fabriquer une URL de grant à partir du chemin absolu affiché dans l’interface. Ne pas écrire de grant, URL signée ou URL de média dans les journaux. Les chemins relatifs contenant `..`, un segment caché ou une entrée hors racine sont refusés.
- **État privé** — Lire et écrire sous `/peergos-api/v0/data/`. Envoyer `If-Match` avec l’ETag lu lorsque l’API de l’hôte le fournit; traiter `412` comme un conflit entre appareils en relisant avant de fusionner. Les noms de chemins et contenu importé sont des données, jamais du HTML exécutable. Les tailles maximales de fiche et d’image viennent du cahier des charges.
- **Listing** — L’API documentée renvoie les noms des `files` et `subFolders`, et exclut les entrées cachées. Charger les dossiers à la demande plutôt que parcourir tout le Drive au lancement. Vérifier sur l’instance v1.46.0 quelles métadonnées de taille, type, date et ETag sont réellement disponibles avant d’afficher ces valeurs.

La documentation Peergos indique que les applications sont isolées, limitées par CSP et que les appels à leur API sont relayés par le Service Worker et le client Peergos. Les dossiers persistants sont révocables par l’utilisateur. Les requêtes d’accès à un grant utilisent le grant ID et un chemin relatif. Les retours de taille/type mentionnés ici doivent être vérifiés sur la version déployée; ne pas les supposer.

## Bibliothèque et navigation

Le shell comporte un en-tête GUUU avec recherche, bascule Galerie/Liste et actions de compte disponibles uniquement si Peergos les expose. Sur grand écran, une barre latérale montre les racines accordées, Favoris et Récents; sur petit écran, elle devient un tiroir qui rend le focus à son bouton d’ouverture à la fermeture. Le panneau principal montre le fil d’Ariane et le répertoire courant.

Dans chaque répertoire courant, les sous-dossiers directs deviennent des bannières repliables indépendantes. La rangée de chaque bannière ne contient que ses enfants directs, dossiers et fichiers mélangés. Les fichiers directement présents dans le répertoire courant vont dans une rangée virtuelle « Fichiers de ce dossier »; elle n’apparaît que si elle n’est pas vide. Une racine contenant uniquement des fichiers affiche cette rangée directement. Aucune entrée n’est déplacée ou dupliquée.

La première ouverture déplie le premier dossier non vide; par la suite l’état choisi prévaut. « Ouvrir » change de répertoire; le chevron ne fait que déplier/replier. Le bouton Informations ouvre une fiche. Les cartes de fichier conduisent à la fiche ou au lecteur adapté au type. La vue Liste expose les mêmes entrées et permissions avec nom, type, taille/date si connues et caractéristiques vérifiées.

La navigation conserve par racine le chemin actif, le filtre, le tri, la vue, les bannières dépliées, l’ancre de défilement et l’élément focalisé. Pour les rangées horizontales, garder l’identifiant de la première carte visible et son décalage. Après retour, restaurer l’ancre une fois les cartes rendues; si un élément manque, choisir son voisin, et si le grant est périmé, revenir au sélecteur.

## Composants et présentation

1. **Shell** — en-tête, navigation latérale/tiroir et zone de statut accessible.
2. **Bibliothèque** — fil d’Ariane, recherche, tri et boutons Galerie/Liste.
3. **Bannière de dossier** — visuel local validé, nom, agrégats avec portée et statut complet/partiel, « Ouvrir », Informations et contrôle `aria-expanded`/`aria-controls`.
4. **Rangée et carte** — défilement horizontal isolé, aperçu de la carte suivante, type annoncé, titre limité visuellement à deux lignes et caractéristique toujours visible. Le nom complet apparaît dans la fiche. Une fiche ou une miniature n’utilise que des fichiers autorisés; aucune URL d’image distante.
5. **Fiche de média** — panneau latéral sur grand écran, pleine page sur téléphone; champs éditoriaux, techniques, sources et crédits séparés. Importer ou corriger des données exige une confirmation et ne modifie pas l’original.
6. **Lecteur** — la même surface vidéo/audio porte le lecteur natif et ses contrôles. Les variantes sont proposées uniquement si elles sont explicitement associées et contrôlées.

La palette suit la maquette : fond `#080F1C`, surfaces `#101C2C`, texte `#F5F8FC`, texte secondaire `#B6C2D3`, accent `#69F5CA`. Utiliser une police système locale, des dégradés derrière le texte des photos, des cibles tactiles d’au moins 44 px, un focus visible, un contraste vérifié, et le respect de `prefers-reduced-motion`. À 320–599 px, la rangée laisse voir la carte suivante; au-delà, augmenter progressivement le nombre de cartes et conserver une largeur maximale. Seule la rangée de cartes peut déborder horizontalement.

Tous les contrôles sont de vrais boutons avec des libellés, un état annoncé et un ordre de focus prévisible. `Échap` revient d’abord de la fiche ou du lecteur, puis d’un niveau. Flèches gauche/droite naviguent dans une rangée; haut/bas choisissent l’élément spatialement le plus proche de la rangée voisine. Ne pas intercepter ces touches dans les champs, sélecteurs natifs ou commandes média. La navigation clavier normale reste disponible.

## Lecture et état de session

La source directe d’un média autorisé est passée telle quelle à un seul `<video>` ou `<audio>`; ne pas faire `fetch().blob()`, `arrayBuffer()`, Base64 ni copie applicative d’une vidéo complète. Garder `preload="metadata"` au plus pour les cartes et laisser le lecteur natif Peergos gérer les plages et le déchiffrement côté client. Les contrôles natifs restent disponibles tant que leurs remplaçants accessibles ne sont pas validés.

Le contrôleur de lecture observe `loadedmetadata`, `playing`, `pause`, `waiting`, `seeking`, `seeked`, `progress`, `resize`, `ended` et `error`. À chaque changement de média/source, augmenter une génération de session; les événements d’une génération précédente ne peuvent pas modifier l’interface ou la progression. Capturer position, pause, volume, vitesse et sélection de sous-titres avant un changement. Restaurer la position uniquement après les métadonnées et une plage lisible; ne jamais relancer un élément qui était en pause.

La progression est privée à l’application, indexée par identité de racine, chemin relatif et identifiant de contenu fiable si l’hôte le fournit. Si aucun identifiant de version stable n’est disponible, revalider le fichier avant de reprendre. Enregistrer environ toutes les 15 secondes pendant une lecture active, à la pause et à la fermeture lorsque possible; ignorer l’ouverture d’un aperçu. « Recommencer » efface uniquement la progression de l’entrée. Séparer la progression audio et vidéo des données descriptives.

Les plages `buffered`/`seekable`, l’état de lecture et les dimensions décodées viennent de l’élément média. Afficher « Original » lorsqu’il n’existe qu’un fichier; ne pas inventer de qualité, HDR ou codec. Le HDR n’est indiqué que si des métadonnées fiables le confirment. Si `play()` est refusé, proposer le geste utilisateur et conserver les contrôles natifs.

La liste `audioTracks` est limitée à certains navigateurs; détecter sa présence, puis afficher les pistes réellement exposées et testées. Si l’API manque, garder le son natif et ne pas afficher de choix inutilisable. `textTracks` fournit les pistes textuelles exposées par la source. Pour un sous-titre externe, n’accepter qu’une référence relative validée dans un dossier autorisé; lire les petits fichiers avec une limite, convertir le SRT en texte WebVTT local si cette fonction est validée, ne jamais injecter de HTML et révoquer toute URL Blob à la fermeture. Une préférence de langue s’applique seulement si une piste correspondante existe.

## Cycle d’accès et nettoyage

- Rafraîchir `GET /peergos-api/v0/grants/` au lancement, au retour au premier plan et après une erreur d’accès. Si un grant devient `stale` ou disparaît, arrêter la lecture immédiatement, annuler les chargements, libérer les URL Blob, retirer les miniatures/résultats dérivés de cette racine et demander au besoin une nouvelle sélection. Un `404` ponctuel ne prouve pas une révocation: distinguer une entrée absente d’un grant invalide sans boucle de tentatives.
- Garder les tâches de métadonnées à deux analyses simultanées au plus; annuler celles hors contexte et borner le cache. Traiter les erreurs de listing comme « Partiel », pas comme zéro.
- Des données descriptives externes ne donnent jamais un droit d’accès aux octets d’un média. Les API d’enrichissement sont appelées par l’outil local facultatif, jamais par l’application Peergos.

## Retrait ponctuel des applications tierces

Le retrait n’est ni une étape du démarrage du service, ni une action de `provision_apps.py`. Un utilitaire séparé, `remove_third_party_apps.py`, doit présenter par défaut un aperçu sans supprimer. Son périmètre est limité aux sous-répertoires d’application non vides sous `/{username}/.apps`, avec l’ID explicitement configuré pour chaque paquet issu d’une source locale GUUU exclu de la liste de retrait. Les répertoires vides et les chemins frères hors `.apps` ne sont pas ciblés. Les applications intégrées à Peergos hors de `.apps` restent intactes.

Une suppression n’est possible qu’après un `--apply` explicite et une revue de l’inventaire par le coordinateur. L’utilitaire ne doit jamais être appelé par le provisionneur ou par `start.sh`. Le 16 décembre 2026, sur demande explicite de l’utilisateur, le coordinateur a retiré les 19 dossiers tiers du nouvel aperçu du compte actif (l’app `album` avait été supprimée lors d’un essai direct préalable), puis a vérifié que le listing brut de `/{username}/.apps` était vide. Le service `peerguuu.service` est resté actif et son point d’accès local a répondu HTTP 200. Aucun fichier hors de `.apps`, aucun volume `peergos-data/` et aucun service n’a été supprimé ou modifié par ce nettoyage. La source du paquet GUUU Media Center 0.2.0 a ensuite été synchronisée sous `.apps/guuumediacenter`; le Launcher confirme qu’aucune application n’est installée. L’archive doit encore être ajoutée via l’interface d’application personnalisée. Aucun grant ni média privé n’a été consulté.

## Fonctions derrière des jalons/portes

- **Socle** — galerie, fiche et lecture directe. Pas de bibliothèque HLS chargée lors d’une lecture originale.
- **HLS.js** — désactivé tant que la version épinglée, CSP/workers, références de segments, audio/sous-titres, plages et destruction sur erreur ne sont pas testés sur le Peergos et les navigateurs ciblés. Garder le repli vers l’original.
- **Cast** — facultatif et désactivé tant qu’un échange autorisé avec le compagnon et SLC, la session et son arrêt ne sont pas démontrés. Le bac à sable ne permet pas de supposer qu’une requête à `localhost` ou à un service externe fonctionne; aucun jeton SLC dans le paquet. Ne pas contourner l’isolation ou demander une permission CSP élargie.
- **Caractéristiques du fichier** — afficher seulement les valeurs fournies par Peergos ou réellement mesurées; confirmer sur médias synthétiques avant de les généraliser. Aucun scan récursif ni téléchargement complet pour remplir les cartes.

## Inventaire de validation

| Fonction existante | Code constaté | Décision | Preuve à fournir |
|---|---|---|---|
| Installation serveur et montage des apps | `peerguuu.py`, notamment `container_command()`; source locale `apps/guuu-media-center/`, staging généré `peergos-apps/`, point de montage conteneur `/opt/peergos/community-apps:ro` | Posséder et distribuer le seul paquet GUUU; laisser les applications intégrées de Peergos hors de ce montage inchangées | Test de préparation dans un arbre temporaire; mise à jour du seul paquet GUUU autorisée sur le compte actif, sans écriture de média ni redémarrage |
| Source et installation du paquet GUUU | `provision_apps.py` synchronise les sources sous `/{username}/.apps/guuumediacenter`; `build_custom_app_zip.py` génère le ZIP | Préserver `data/`; installer séparément via l’interface personnalisée; ne présenter l’app comme installée que si le Launcher la confirme | Test de staging et archive; vérification visuelle de l’installation |
| Retrait ponctuel d’autres apps | Utilitaire séparé `remove_third_party_apps.py`, aperçu par défaut; non lancé par le provisionneur | `--apply` après revue seulement; viser les dossiers non vides sous `/{username}/.apps` sauf IDs de sources locales; ne pas toucher aux apps intégrées hors `.apps` | Tests simulés d’inventaire, périmètre et mode aperçu; aucun accès compte/service dans ce jalon |
| Lecteur vidéo/audio GUUU | Aucun | Créer une interface qui utilise l’élément média natif sur une racine accordée | Test Peergos de plages, recherche temporelle et reprise comparé au Drive |
| Métadonnées et progression GUUU | Aucun; les contrats d’autres modules tels que `watch-progress.json` sont mentionnés au cahier mais pas implémentés ici | Ajouter un schéma versionné; préserver les propriétés inconnues des anciens JSON | Fixtures legacy/v2 et conflit ETag sur deux appareils |
| APIs Peergos de dossier, fichiers, grants, app-data | Documentées mais non appelées par le code actuel | Utiliser uniquement les routes same-origin `peergos-api` ci-dessus | Valider méthodes, réponses, encodage, ETag, révocation sur le build v1.46.0 |

## Références techniques consultées

Sources primaires consultées le 16 décembre 2026, en cohérence avec Peergos web-ui v1.46.0 :

- [Peergos — Custom Apps](https://book.peergos.org/features/apps.html) — manifeste, sandbox, permissions, API Drive/grants/app-data et limites d’accès. Les réponses exactes de l’instance restent à confirmer en test.
- [Peergos — Streaming](https://book.peergos.org/features/streaming.html) — lecture de grands fichiers dans un élément vidéo avec faible usage mémoire et déchiffrement côté client.
- [Peergos — version web-ui v1.46.0](https://github.com/Peergos/web-ui/releases/tag/v1.46.0) — version épinglée et renforcement de l’isolation des applications.
- [MDN — `audioTracks`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/audioTracks) — API indiquée à disponibilité limitée; détection d’exécution requise.
- [MDN — `textTracks`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/textTracks) — liste vivante des pistes texte et événements de piste.

## Limites de validation actuelles

Cette note est l’architecture, pas une preuve d’exécution. Aucune instance Peergos de test, aucun compte de démonstration ni aucun média synthétique n’est fourni dans le checkout. Les endpoints, grants, ETag, formats de listing, plages vidéo, télécommande/TV et compatibilité réelle des pistes restent à valider sur une instance isolée avant de les revendiquer.

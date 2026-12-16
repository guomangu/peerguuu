# Contrat de données GUUU Media Center

## Sources et compatibilité

Les schémas sont écrits en JSON Schema Draft 2020-12, publié le 16 juin 2022. La version officielle consultée le 16 décembre 2026 est indiquée dans [la documentation JSON Schema](https://json-schema.org/draft/2020-12/). Les clés inconnues sont permises (`additionalProperties: true`) afin qu’une lecture ou correction ne supprime pas les champs ajoutés par d’anciennes ou futures versions. Le validateur ne réécrit jamais une fiche entière à partir des seuls champs qu’il connaît.

Peergos expose dans sa documentation des apps un stockage privé sous `/peergos-api/v0/data/`, des grants persistants consultables via `/peergos-api/v0/grants/`, et des fichiers de grant adressés par un identifiant opaque et un chemin relatif. Les URLs construites avec un grant prennent en charge le streaming et les plages HTTP. Voir la [documentation Apps Peergos](https://book.peergos.org/features/apps.html), consultée le 16 décembre 2026. Les tests automatisés de ce dépôt simulent ces interfaces. La revue prévue sur `guuu.fr` se limite au Launcher tant que l’utilisateur n’a pas installé et ouvert l’app; elle ne consulte aucun grant ni média privé. Les contrats de données et de lecture restent à valider sur un compte et des fichiers de test.

### Lecture d’une fiche

Choisir le validateur selon la version :

1. Sans `schemaVersion`, traiter l’objet comme une fiche versionless et le valider avec `metadata-v1-legacy.schema.json`. Ce schéma est volontairement permissif : les valeurs anciennes de `year`, `rating`, `cast` ou `subtitles` ne sont pas normalisées à la lecture.
2. Avec `schemaVersion: 2`, valider avec `metadata-v2.schema.json`.
3. Avec toute autre valeur de version, refuser l’import avec une explication et préserver le fichier précédent.

La validation JSON Schema est suivie de contrôles applicatifs : taille UTF-8 maximale de **1 Mio**, JSON valide, structure bornée, date ISO 8601 réelle, types/rôles supportés par l’interface et existence des fichiers locaux liés. Le mot-clé JSON Schema `format` peut être une annotation selon le validateur choisi; ne pas le considérer comme une validation suffisante.

Un ancien `metadata.json` au niveau d’un dossier peut être une fiche de ce seul dossier. Le champ historique `videoFile`, quand il désigne un nom de fichier physique exact, permet d’associer l’ancienne fiche à ce fichier unique. S’il manque ou ne correspond pas sans ambiguïté, ne pas appliquer la fiche à tous les films voisins. En v2, utiliser le nom physique complet suivi de `.guuu.json` pour une fiche de fichier (ex. `Kyoto.mp4.guuu.json`) ou `metadata.json` pour une fiche de dossier. Toute fiche doit porter un `target` explicite : `{ "kind": "file" | "folder", "name": "nom physique unique" }`.

Le type éditorial (`movie`, `series`, `episode`, `album`, `audio`, `photo`, `collection`, `other`) ne détermine pas les propriétés du fichier. Garder séparés :

- les champs éditoriaux à la racine (`title`, `year`, `overview`, `genres`, `credits`), qui peuvent venir d’une édition manuelle ou d’une source publique;
- `embeddedTags`, lus dans les tags du fichier;
- `technical`, mesuré sur la copie actuelle par le lecteur ou l’outil local;
- `aggregate`, calculé à partir des entrées réellement accessibles du dossier.

Une source publique ne peut donc pas déclarer la résolution, le HDR, le codec, la profondeur audio ou les autres mesures d’une copie privée. Elle ne modifie aucune mesure dans `technical`.

## Identité et associations

- `target.name` est un seul nom visible du Drive, pas un chemin. Il ne contient pas `/`, `\\`, un segment relatif, une valeur vide, un nom caché commençant par `.` ou un caractère de contrôle.
- Les références `artwork.*.file`, `subtitles[].file`, `playback.original` et `playback.alternatives[].file` sont des noms de fichiers voisins seulement. L’application encode chaque segment URL une fois, vérifie qu’il reste sous le grant de la cible et confirme que le fichier est lisible avant de l’associer.
- Refuser URL, URL de partage, chemin absolu, chemin relatif (`.`/`..`), préfixe de schéma (`https:`) ou référence hors de la racine comme ressource de média. L’import ne procure pas un droit d’accès.
- Associer `playback.original` à la cible exacte. N’offrir une variante, une playlist ou un sous-titre qu’après vérification du fichier, du droit actif, du format et de la correspondance temporelle. Les manifestes HLS restent désactivés tant que leur résolveur sécurisé n’est pas validé.
- Les profils d’album peuvent viser un dossier; les tags de chaque morceau demeurent propres à son fichier et ne sont pas remplacés par des champs de l’album.

## Sources, crédits et visuels

Chaque source distante fournit `provider`, `externalId`, `url` HTTPS, `retrievedAt`, les chemins de champs concernés et `reuseTerms`. Ces termes déclarent `reviewStatus` (`verified` ou `unverified`); seuls les termes vérifiés ont une licence, l’obligation d’attribution et la règle de partage équivalent. Des conditions non vérifiées n’autorisent aucune redistribution. Les identifiants externes ne valent pas preuve d’homonymie résolue : les résultats ambigus exigent un choix explicite. Une source `manual` peut omettre les champs propres à un fournisseur.

Un crédit porte un nom, un métier libre (pour ne pas perdre de nouveaux rôles), sa portée (œuvre, saison, épisode, album ou piste), le personnage éventuel et au moins un identifiant de source (`sourceIds`). Les contributions générales d’une série ne sont pas copiées sur chacun de ses épisodes.

Les images importées sont des fichiers locaux référencés par nom. Une URL distante de média n’est jamais chargée par le module. Chaque visuel porte sa propre attribution : auteur et licence sont requis; une image publique ajoute son titre, sa page de source, la page de licence et les modifications réalisées. Avant import, limiter chaque image à **10 Mio** et à **24 mégapixels décodés**, vérifier le format réellement décodé et garder le visuel précédent si le nouveau n’est pas valide.

Les métadonnées importées sont non fiables, même si elles viennent d’un JSON valide. Insérer les titres, résumés, crédits et descriptions comme du texte (`textContent`), jamais comme du HTML exécutable. N’importer aucun script, balisage actif, adresse distante de ressource ou instruction contenue dans une valeur.

`lockedFields` ne constitue pas un consentement. Les champs verrouillés présents dans un fichier importé restent inactifs jusqu’à ce que l’utilisateur choisisse les champs dans un écran de comparaison et confirme explicitement l’action. L’application écrit ensuite sa propre preuve `lockApproval`; elle n’accepte pas `lockApproval` fourni dans le JSON importé comme approbation.

## Persistance privée

Stocker les préférences et la progression exclusivement dans l’espace privé de GUUU via `/peergos-api/v0/data/guuu-library-state-v1.json` et `/peergos-api/v0/data/guuu-progress-v1.json`, avec les schémas `library-state-v1.schema.json` et `progress-v1.schema.json`. La fiche descriptive d’un tiers reste séparée de la progression personnelle. Un refus d’accès, une suppression ou une erreur d’écriture ne doit pas faire disparaître la fiche précédente ni créer une progression à zéro.

Les historiques `watch-progress.json` et `comics-progress.json` d’autres modules restent sous le contrôle de ces modules : GUUU ne les lit pas, ne les écrit pas, ne les migre pas et ne les efface pas. Aucune progression GUUU n’est fusionnée avec ces fichiers; la mise à jour et la désinstallation de GUUU restent ainsi indépendantes.

À chaque ouverture, consulter les grants actifs, ignorer ceux marqués `stale` et demander une nouvelle sélection si nécessaire. Pour séparer deux bibliothèques homonymes sans conserver le secret opérationnel, calculer en mémoire `rootKey = hex(SHA-256(UTF-8(grantId)))`. Ne persister que ce digest et un libellé choisi/affiché; ne persister ni le grant ID brut, ni son URL, ni le chemin absolu du compte. Le `rootKey` est une clé d’application et ne donne aucun droit Peergos. Le grant frais reste en mémoire uniquement pour l’appel Peergos courant.

Une entrée de progression s’identifie par `rootKey` + tableau ordonné de segments relatifs; les segments sont vérifiés séparément avant d’être encodés dans une URL API. `etag`, lorsqu’il existe, sert uniquement à détecter localement un remplacement de fichier et ne part jamais vers un fournisseur de métadonnées. Sans ETag ou version stable, revalider la fiche et le média avant de réutiliser une donnée dérivée. Limiter la sauvegarde de progression à une écriture toutes les 15 secondes, ainsi qu’à la pause/fin/fermeture quand possible; protéger les mises à jour concurrentes avec `ETag`/`If-Match` si l’API cible le permet.

Les schémas d’état ne contiennent ni grant ID, ni URL/capacité, ni URL privée de média. Les journaux n’incluent pas de chemin, grant, URL ou nom de compte. Les droits peuvent être révoqués : sur un grant périmé, arrêter les requêtes, nettoyer les visuels/données dérivées de cette racine et demander une nouvelle autorisation au lieu de retenter en boucle.

## Préparation et import des métadonnées externes

L’application Peergos ne contacte aucun service externe : son CSP isole les apps et l’enrichissement est fait par l’outil local facultatif, sur le poste de confiance. La recherche doit être explicitement démarrée et précédée d’un aperçu des champs publics qui seront envoyés, du fournisseur et de son attribution. Sans confirmation, aucun appel réseau. Ne transmettre ni fichier privé, nom de fichier, chemin, grant, compte Peergos, historique, GPS, empreinte ou extrait de média. Un nom de dossier privé ressemblant à un titre n’est pas une requête publique autorisée.

Comparer au plus cinq candidats et faire confirmer une association lorsqu’il existe plusieurs homonymes. Avant écriture, montrer les champs qui changent. Les valeurs verrouillées ou corrections personnelles ont priorité sur les fiches validées, puis tags incorporés, suggestions externes et nom physique. Ne pas remplacer un champ renseigné par une absence. Conserver l’ancienne fiche si la nouvelle est invalide, incomplète ou refusée.

Les données structurées d’une API n’accordent pas les droits de réutilisation des visuels. Ne pas importer automatiquement une illustration dont la licence/attribution n’est pas vérifiée. Le mode de base reste utilisable sans internet, fournisseur, API key ou dépendance de lecture distante.

## Fichiers

- `schemas/metadata-v2.schema.json` : fiche descriptive versionnée.
- `schemas/metadata-v1-legacy.schema.json` : enveloppe de lecture versionless, permissive et non migrante.
- `schemas/progress-v1.schema.json` : progression audio/vidéo privée.
- `schemas/library-state-v1.schema.json` : racines logiques, préférences, favoris/récents.
- `schemas/examples/` : exemples fictifs pour film, dossier, épisode, album et fiche historique.

# Paquet Peergos GUUU Media Center

## Source, identité et staging

La seule application gérée par le provisionneur est la source versionnée `apps/guuu-media-center/` :

```text
apps/guuu-media-center/
├── peergos-app.json
└── assets/
    └── index.html
```

Le manifeste Peergos doit rester launchable et produire l’identifiant `guuumediacenter`. Sa version suit `Major.Minor.Patch` avec suffixe facultatif. Toute modification d’un asset livré doit s’accompagner d’une nouvelle version afin que le provisionneur distingue une ressource déjà installée d’une mise à jour.

Avant la connexion Peergos, `prepare_local_app_sources()` valide l’identité et les chemins, puis copie uniquement `peergos-app.json` et `assets/**` dans le checkout local ignoré `peergos-apps/guuu-media-center/`. Il crée le lien `peergos-apps/import/guuumediacenter` attendu par le parcours d’import. Cette préparation est locale, n’ouvre pas de connexion et n’appelle aucun service. Le checkout hôte est monté en lecture seule dans le conteneur à `/opt/peergos/community-apps`; le chemin du conteneur reste ainsi compatible avec le provisionneur.

Le script `peerguuu.py` crée le répertoire hôte `peergos-apps/` s’il manque et le monte même lorsqu’il est vide. Le provisionneur `provision_apps.py` termine avec succès avant de lire `.env` ou de se connecter si aucune source locale n’est présente. Aucun répertoire hôte `community-apps/` n’est requis.

## Import et mises à jour

`provision_apps.py` synchronise les fichiers source des seules applications déclarées dans `LOCAL_APP_SOURCES` sous `/.apps`. Cette copie sert de source Peergos et ne suffit pas à installer l’application dans le Launcher. L’ajout/install de l’app se fait par l’interface Peergos d’application personnalisée. Une mise à jour source envoie les nouveaux assets puis le manifeste; l’identifiant/version distante est contrôlé et la version n’est écrite qu’après les assets. Les fichiers d’asset anciens qui ne sont plus référencés ne sont pas supprimés. Aucun chemin de suppression ou de remplacement récursif n’est utilisé par le provisionneur.

Le miroir et l’import excluent toujours `data/`, fichiers cachés, liens symboliques, chemins non pris en charge et contenus hors de `assets/` et du manifeste. Le dossier privé `data/` est conservé; le provisionneur ne le crée que s’il manque après le premier import. Une version locale identique à la version distante rend l’import idempotent et évite les écritures. En cas d’interruption avant la mise à jour du manifeste, un nouveau passage retente l’envoi. Une mise à jour de la source sans augmentation de version ne sera pas propagée.

## Archive d’installation

`build_custom_app_zip.py <sortie.zip>` crée une archive Peergos reproductible depuis `apps/guuu-media-center/`. Le manifeste et `assets/**` sont à la racine du ZIP. Le script ne lit ni n’inclut `data/`, refuse les chemins cachés ou les liens symboliques et ignore les fichiers hors du paquet; il vérifie l’archive avant remplacement atomique de la sortie. Fournir ce ZIP à l’interface Peergos « Applications personnalisées » / « Nouvelle application », puis vérifier l’installation dans le Launcher. Synchroniser les sources dans `/.apps` ne remplace pas cette étape.

## Nettoyage ponctuel des dossiers non possédés

`remove_third_party_apps.py` est un outil autonome et n’est appelé ni par le provisionneur ni au démarrage. Sans option, il ouvre une session CLI Peergos en lecture seule et affiche l’inventaire complet sous `/{username}/.apps`, sans rien supprimer. Il conserve tous les identifiants configurés dans `LOCAL_APP_SOURCES`, puis cible seulement les enfants directs qui sont des répertoires non vides. Les fichiers, les dossiers vides et les applications intégrées qui ne se trouvent pas sous `.apps` sont ignorés. Les identifiants inconnus et `addressbook` sont ciblés s’ils correspondent à un dossier non vide. Les noms mal formés, les sorties CLI inconnues et les listes modifiées depuis l’aperçu font arrêter l’opération sans commencer la suppression.

Après l’audit de la liste complète, l’invocation ponctuelle demande une confirmation littérale :

```sh
python3 remove_third_party_apps.py --apply
```

Le script n’exécute `rm <chemin>` qu’après la saisie de `DELETE`, sans option `-r`, et uniquement sur le lot exactement révalidé depuis l’aperçu. Il exige le prompt Peergos indiquant qu’il s’agit d’un répertoire, confirme la réponse, puis relit `.apps` pour vérifier que chaque dossier a disparu. Le contenu des dossiers ciblés, y compris leurs éventuelles données, est supprimé récursivement par Peergos; aucune préservation de ces données n’est promise. Ne pas lancer cette commande avant l’audit manuel du lot affiché et de la version Peergos réellement déployée.

La source officielle `Peergos/Peergos` au commit `c35faa8adc177c5c82555aca5ccc0369c9842341` décrit `rm` sans drapeau récursif: `CLI.rm()` demande une confirmation pour un dossier (« and all contents ») puis appelle `PeergosFileSystem.delete`. Le code consulté n’est pas relié à une empreinte vérifiée de l’image serveur de production. Il faut donc vérifier cette sémantique pour la révision serveur effectivement utilisée avant toute invocation `--apply`; le code et les tests locaux ne constituent pas une autorisation de nettoyage d’un compte.

## Usage et limites

Le code source versionné reste séparé du staging `peergos-apps/` ignoré par Git. Le ZIP de distribution est régénérable depuis le code avec `build_custom_app_zip.py`; il n’est pas nécessaire de modifier manuellement le staging. Les métadonnées d’ingestion et le compagnon de diffusion éventuels restent des outils séparés; ils ne sont pas inclus dans le paquet Peergos.

Le 16 décembre 2026, le coordinateur a synchronisé la source 0.2.0 dans `/.apps/guuumediacenter`; une vérification CLI en lecture seule a confirmé son manifeste et ses quatre assets. Le Launcher affiche encore « Aucune application installée pour l’instant » : l’installation via l’interface d’application personnalisée reste à faire. Le ZIP prêt à ajouter est `/home/gamo/drive/GUUU_Media_Center-0.2.0.zip`, généré à partir de `peergos-app.json` et `assets/`, sans `data/`. Le dossier privé `data/` n’a pas été inspecté. Aucune autre app ni aucun service n’a été touché; aucun grant ni média privé n’a été ouvert. La revue interactive après installation est documentée dans [la note Lot B](lot-b-directory-library.md).

## Références techniques

- Documentation Peergos Custom Apps, vérifiée le 16 décembre 2026 : [manifestes, installation, sandbox, permissions et dossier `data/`](https://book.peergos.org/features/apps.html).
- Peergos web-ui v1.46.0, publiée le 15 décembre 2026 : [release officielle](https://github.com/Peergos/web-ui/releases/tag/v1.46.0).
- Source Java Peergos, commit observé le 16 décembre 2026 : [`CLI.rm()`](https://github.com/Peergos/Peergos/blob/c35faa8adc177c5c82555aca5ccc0369c9842341/src/peergos/server/cli/CLI.java#L700-L725). La révision serveur déployée n’a pas été rapprochée de ce commit.

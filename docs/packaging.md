# Paquet Peergos GUUU Media Center

## Source et identité

La source versionnée du module se trouve dans `apps/guuu-media-center/` :

```text
apps/guuu-media-center/
├── peergos-app.json
└── assets/
    └── index.html
```

Le manifeste Peergos doit rester launchable et produire l’identifiant `guuumediacenter`. Sa version suit `Major.Minor.Patch` avec suffixe facultatif. Toute modification d’un asset livré doit s’accompagner d’une nouvelle version afin que le provisionneur distingue une ressource déjà installée d’une mise à jour.

## Préparation et import

Avant la connexion Peergos, `prepare_local_app_sources()` valide l’identité et les chemins, puis copie uniquement `peergos-app.json` et `assets/**` dans le checkout ignoré `community-apps/guuu-media-center/`. Il crée le lien `community-apps/import/guuumediacenter` attendu par le parcours d’import existant. Cette fonction est locale et peut être appelée avec un arbre temporaire pour les tests; elle n’ouvre pas de connexion et n’appelle aucun service.

L’application déclarée dans `install_apps()` est ensuite importée dans le dossier `.apps` du compte de provisionnement, comme les applications communautaires existantes. L’utilisateur doit encore l’installer depuis le manifeste dans l’interface Peergos, selon la procédure officielle. Le provisionneur ne lance pas l’application et ne change aucune permission du Drive.

Le miroir et l’import excluent toujours `data/`, fichiers cachés, liens symboliques, chemins non ASCII-safe et contenus hors de `assets/` et du manifeste. Lors d’une mise à jour, les nouveaux assets puis le manifeste sont envoyés individuellement; la version n’est écrite qu’après les assets. Les fichiers d’asset anciens qui ne sont plus référencés ne sont pas supprimés. Aucun chemin de suppression ou de remplacement récursif n’est utilisé. Le dossier privé `data/` est conservé; le provisionneur ne le crée que s’il manque après le premier import.

La version locale identique à la version distante rend l’import idempotent et évite les écritures. En cas d’interruption avant la mise à jour du manifeste, un nouveau passage retente l’envoi. Une mise à jour de la source sans augmentation de version ne sera pas propagée.

## Usage et limites

Le code source est séparé du checkout `community-apps/` ignoré par Git. Il n’est donc pas nécessaire de conserver une archive ou une modification manuelle de ce répertoire pour reconstruire le paquet. Les métadonnées d’ingestion et le compagnon de diffusion éventuels restent des outils séparés; ils ne sont pas inclus dans le paquet Peergos.

Ce changement de provisionneur n’autorise pas un déploiement en production. La recette d’import et de mise à jour doit utiliser une instance Peergos de test. L’installation active peut nécessiter un rafraîchissement explicite depuis le Launcher après l’import des nouvelles ressources.

## Références techniques

- Documentation Peergos Custom Apps, vérifiée le 16 décembre 2026 : [manifestes, installation, sandbox, permissions et dossier `data/`](https://book.peergos.org/features/apps.html).
- Peergos web-ui v1.46.0, publiée le 15 décembre 2026 : [release officielle](https://github.com/Peergos/web-ui/releases/tag/v1.46.0).

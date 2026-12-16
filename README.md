# Peergos portable — peerguuu

Cette installation utilise Peergos web-ui **v1.46.0** (image officielle épinglée), ses données dans `peergos-data/` et un service systemd utilisateur. Le seul paquet applicatif maintenu ici est GUUU Media Center, dont la source est `apps/guuu-media-center/`.

## Démarrer

Depuis ce dossier, lancer `./start.sh`. Le script installe ou actualise `~/.config/systemd/user/peerguuu.service`, l'active au démarrage puis le redémarre. Le service lance le conteneur Podman nommé `peergos` avec `Restart=always`.

Au démarrage, l'image épinglée est vérifiée dans Podman et téléchargée avec `podman pull` si elle est absente. Le provisionneur prépare `peergos-apps/` à partir de la source suivie `apps/guuu-media-center/`, puis monte ce staging généré et ignoré par Git en lecture seule au chemin d'applications attendu par Peergos dans le conteneur (`/opt/peergos/community-apps`). Il peut synchroniser les fichiers sources sous `/.apps/guuumediacenter`; cette copie ne constitue pas l’installation au Launcher.

Les accès configurés sont `http://10.8.0.4:8888` et [https://guuu.fr](https://guuu.fr). Le port Peergos secondaire `3333` et le port P2P TCP `4001` conservent les liaisons de l'instance remplacée.

Le compte `peerguuu` déjà créé se connecte au provisionneur pour synchroniser la source GUUU sous `/.apps`. Son mot de passe est conservé uniquement dans `.env` en mode `0600`; ce fichier et les données ne sont pas suivis par Git. L'option `-admin-usernames` de Peergos autorise ce compte à approuver les demandes locales d'espace de stockage. Elle ne donne pas un accès global à tous les comptes.

## GUUU Media Center

Le paquet installable Peergos est construit depuis `apps/guuu-media-center/`. `peergos-apps/` est un répertoire de staging généré, ignoré par Git et monté en lecture seule dans le conteneur sous le chemin d'applications attendu par Peergos. Il ne constitue pas une source de code à modifier. Pour installer le module, créez un ZIP contenant `peergos-app.json` et `assets/` à sa racine, puis utilisez l’ajout d’application personnalisée Peergos; l’application doit apparaître dans le Launcher. La copie source sous `/.apps` n’est pas une preuve d’installation.

Le provisionneur synchronise uniquement les fichiers source GUUU et ne désinstalle aucune application. Pour préparer le ZIP à ajouter depuis l’interface Peergos :

```bash
python3 build_custom_app_zip.py /chemin/GUUU_Media_Center-0.2.0.zip
```

L’archive contient `peergos-app.json` et `assets/` à sa racine; elle exclut `data/` et les fichiers du dépôt. Ajoutez-la via « Applications personnalisées » / « Nouvelle application » et confirmez que GUUU apparaît au Launcher.

Pour retirer ponctuellement les applications tierces installées dans le compte Peergos, utiliser l'utilitaire séparé `remove_third_party_apps.py` :

```bash
python3 remove_third_party_apps.py
python3 remove_third_party_apps.py --apply
```

Sans option, il affiche l'inventaire et l'aperçu des suppressions sans mutation. La suppression récursive ne s'exécute qu'avec `--apply`, puis après confirmation interactive. Ce script n'est jamais appelé par le service ni par le provisionneur. Inspecter l'inventaire avant d'autoriser l'opération. `peergos-data/` reste inchangé et hors périmètre de cet utilitaire.

Le paquet utilise l'isolation et les autorisations Peergos; la bibliothèque média n'est accessible qu'après sélection/approbation d'un dossier par l'utilisateur. Voir [la documentation Peergos sur les applications](https://book.peergos.org/features/apps.html).

## Exploitation

```bash
systemctl --user status peerguuu.service
podman ps --filter name=peergos
podman logs --tail 100 peergos
systemctl --user restart peerguuu.service
systemctl --user stop peerguuu.service
```

Le volume de l'instance Peergos précédente est copié dans `peergos-data/` afin de préserver ses comptes et son état. L'ancien service est désactivé et son volume d'origine est laissé intact comme retour arrière.

Sources de déploiement: [notes officielles d'auto-hébergement et d'inscription](https://github.com/Peergos/Peergos#usage---self-hosting-with-docker), [versions de Peergos web-ui](https://github.com/Peergos/web-ui/releases), [installation des applications](https://book.peergos.org/features/apps.html).

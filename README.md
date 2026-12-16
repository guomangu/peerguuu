# Peergos portable — peerguuu

Cette installation utilise Peergos web-ui **v1.46.0** (image officielle épinglée), ses données locales dans `peergos-data/`, les archives communautaires extraites dans `community-apps/` et un service systemd utilisateur.

## Démarrer

Depuis ce dossier, lancer `./start.sh`. Le script installe ou actualise `~/.config/systemd/user/peerguuu.service`, l'active au démarrage puis le redémarre. Le service lance le conteneur Podman nommé `peergos` avec `Restart=always`.

Au démarrage, l'image épinglée est vérifiée dans Podman et téléchargée avec `podman pull` si elle est absente. Après le démarrage du serveur, le provisionneur vérifie les applications du compte et n'importe que celles qui manquent.

Les accès configurés sont `http://10.8.0.4:8888` et [https://guuu.fr](https://guuu.fr). Le port Peergos secondaire `3333` et le port P2P TCP `4001` conservent les liaisons de l'instance remplacée.

Le compte `peerguuu` déjà créé se connecte au provisionneur pour importer les applications manquantes. Son mot de passe est conservé uniquement dans `.env` en mode `0600`; ce fichier et les données ne sont pas suivis par Git. L'option `-admin-usernames` de Peergos autorise ce compte à approuver les demandes locales d'espace de stockage. Elle ne donne pas un accès global à tous les comptes.

## Applications communautaires

Les 26 dossiers indiqués sont fournis dans `community-apps/` depuis [`Peergos/example-apps`](https://github.com/Peergos/example-apps/tree/0d56b6ed6db535e9095492c0e0a5ef5726a1c2b7), révision épinglée. Le service importe les applications manquantes sous le compte `peerguuu` à chaque démarrage. Peergos v1.46.0 intègre déjà Address Book; ce dossier est conservé comme source mais la copie personnalisée est ignorée. Chat est réservé par Peergos à sa galerie d'applications; le script le récupère uniquement depuis `/peergos/recommended-apps/chat` s'il est disponible.

Le provisionneur applique aussi des corrections locales versionnées à VLC.js, Album, Document Viewer et Forum et les synchronise quand la version installée est plus ancienne. Forum et Album sont des modèles de conversation : pour les ouvrir, utiliser **Partager** sur leur icône du Launcher afin de créer ou choisir une conversation. Album affiche maintenant une explication si aucune conversation n'est transmise ou si son initialisation n'aboutit pas. Peergos demandera les permissions déclarées par chaque app; Album demande aussi de choisir le dossier photo auquel il doit accéder.

Document Viewer peut être lancé depuis le Launcher et propose alors le sélecteur Peergos pour ouvrir un fichier DOCX ou ODT; il reste aussi accessible depuis le menu d'un fichier associé. Device Capture utilise le sélecteur de capture fourni par l'appareil. L'avertissement de console `focus-without-user-activation` provient de la sandbox Peergos et n'est pas, à lui seul, une erreur de capture.

L'import ne donne aucune autorisation d'accès aux fichiers, contacts, messages ou à la boîte mail. Peergos demande les autorisations nécessaires lors de l'utilisation de chaque application. Les applications personnalisées fonctionnent dans l'isolation prévue par [la documentation Peergos](https://book.peergos.org/features/apps.html).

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

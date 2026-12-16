# GUUU Media Center pour Peergos
**Cahier des charges unique pour l’agent de développement autonome · Version 3.0 · 16 décembre 2026**

## Directive utilisateur postérieure au présent cahier

Le 16 décembre 2026, l’utilisateur a demandé de supprimer tous les modules communautaires tiers du projet et du compte Peergos actif, sans conserver leurs données; seuls les modules dont GUUU possède le code sont à garder. Cette instruction directe remplace, pour ces applications sous `/{username}/.apps`, la phrase ci-dessous demandant de ne pas supprimer les applications personnelles installées. Elle ne s’étend pas aux fichiers situés hors de ces dossiers ni au volume serveur `peergos-data/`. Le nettoyage autorisé du compte actif est terminé; voir `Mémoire.md` pour sa preuve et ses limites.

Le même jour, l’utilisateur a demandé que le développement soit visible sur `guuu.fr` (Peergos actif, port 8888). Il autorise la préparation du paquet GUUU Media Center et son ajout via l’interface d’application personnalisée. Une copie source sous `/{username}/.apps/guuumediacenter` ne vaut pas installation; le Launcher doit confirmer l’application installée. Cette portée remplace la restriction de l’instance de test au §1.5 pour l’installation de cette seule application. Préserver `data/`; aucun autre paquet, grant ni média privé ne peut être lu, modifié ou redémarré dans ce cadre. Les tests de données restent synthétiques; l’installation ne vaut pas validation d’un vrai grant ou média.

## Mission de développement

Développe, teste et livre **un seul module communautaire Peergos nommé GUUU Media Center**. L’utilisateur choisit un média dans sa bibliothèque, le lit dans GUUU avec le lecteur HTML5 natif de Peergos et les commandes personnalisées GUUU et peut transférer la lecture vers une télévision avec Streaming LAN Cast (SLC). Il retrouve ensuite sa position et sa bibliothèque. Conserve une identité d’application, un manifeste, une interface responsive et un modèle de progression commun.

Ce document remplace les versions précédentes pour cette mission. Il décrit le produit à construire. Les versions et comportements relevés dans le code amont doivent être revérifiés sur les révisions utilisées. La chaîne complète reste à démontrer.

| Axe | Ce que tu dois développer | Preuve attendue |
|---|---|---|
| 1 · Médiathèque | Arborescence Drive, galerie, carrousels mixtes, fiches et enrichissement facultatif | Retrouver la même entrée dans les deux vues, sans copie du média |
| 2 · Lecture | Préserver le moteur natif Peergos, les Service Workers, HTTP Range et le déchiffrement E2EE côté client. Ajouter les contrôles de pistes, langues, sous-titres et qualités, puis HLS.js progressivement | Lecture directe 4K comparée au Drive, sélection effective des pistes disponibles et retour à l’original après une erreur HLS |
| 3 · Diffusion | Ajouter au même lecteur le transfert vers Streaming LAN Cast, le suivi et l’arrêt de la bonne session | Démontrer image, son et arrêt sur une TV réelle depuis la sélection GUUU |

**Périmètre d’installation.** Chaque axe fait partie de la mission. L’utilisateur peut se servir du module sans configurer le cast ou l’enrichissement. Le compagnon local de diffusion fonctionne sur le poste de confiance et n’ajoute aucune application Peergos. L’outil de préparation des métadonnées reste indépendant. Si un axe est bloqué, livrer les parties validées et qualifier la livraison de partielle.

**Ordre impératif.** Établir la référence 4K du Drive avant de toucher au lecteur. Préserver la lecture directe, y compris si HLS.js est désactivé ou indisponible. Retirer du paquet les dépendances, permissions et chemins d’exécution propres à l’ancien lecteur de substitution. Ne pas supprimer les applications personnelles installées dans Peergos.

**Guide de lecture.** Les chapitres 1 à 3 décrivent l’expérience utilisateur, 4 à 8 les données et le paquet Peergos, 9 le lecteur, 10 la diffusion, 11 le contrat commun et 12 la recette finale. Commencer par le lot A du chapitre 12.

![Référence visuelle GUUU sur ordinateur et smartphone](GUUU_Interface.png)

La maquette est fournie dans l’archive, à côté de ce fichier. Elle fixe la hiérarchie visuelle. Les noms, chiffres, photos et numéros de dossiers sont illustratifs. Construire de vrais composants accessibles. Ne pas utiliser la capture comme fond d’écran. Les règles ci-dessous priment en cas d’écart.

La maquette illustre la galerie. Ajouter aux cartes vidéo l’action « Diffuser sur une TV » et construire les commandes du lecteur et du bandeau de session selon les chapitres 9 à 11.

## 1. Intégration dans le projet existant

1. Lire les consignes du dépôt, relever les versions Peergos et web-ui, inventorier le lecteur, le catalogue, les autorisations, les schémas et le script d’ingestion existants. Établir une table « fonction, code existant, modification, test ». Réutiliser les fonctionnalités validées et conserver les données existantes.
2. Prendre pour références la spécification technique Drive + Media Center (§6.2), GUUU_AUDIT_DRIVE_MEDIA_CENTER.md et GUUU_Integration_Peergos_26_modules.md. Vérifier les risques de l’audit dans le code avant de conclure à un défaut.
3. Cette demande donne priorité aux dossiers réels sur la bannière aléatoire et aux cinq sources sans clé sur TMDb. Préserver la lecture des anciennes fiches. Ne demander aucune clé TMDb. « Reprendre la lecture » peut rester une rangée personnelle distincte, désactivable. Intégrer la commande de diffusion au lecteur GUUU selon le chapitre 10. Les autres modules restent indépendants.
4. Livrer le paquet GUUU et deux outils facultatifs. Le compagnon de diffusion est facultatif et indépendant de l’enrichissement. Le paquet Peergos fonctionne seul. L’outil d’enrichissement, exécutable sur un poste de confiance, prépare des fichiers importables. Aucun fork, serveur GUUU, montage de disque, accès S3, proxy, CDN, installation Python ou FFmpeg ne doit être requis pour utiliser le paquet de base.
5. Travailler sur des données de démonstration et une instance autorisée. Préserver les originaux. Pour le périmètre réduit de la directive utilisateur ci-dessus, fournir le paquet GUUU à l’interface d’ajout d’application personnalisée de Peergos afin de rendre l’interface visible; les essais de grants, médias privés et streaming réel demandent toujours un environnement de test autorisé.

## 2. Parcours de référence

À la première ouverture, afficher « Choisir un dossier ». L’utilisateur accorde la lecture d’une ou plusieurs racines. Aucune exploration en dehors de ces racines. Montrer les noms immédiatement, puis compléter les cartes à mesure que les informations arrivent.

| Niveau | Présentation | Action |
|---|---|---|
| Répertoire actif | Fil d’Ariane, recherche, Galerie / Liste, tri | Remonter d’un niveau ou changer la représentation |
| Dossier 1 • Voyages | Bannière, nom, statistiques, Ouvrir, Informations, chevron | Le chevron déplie la rangée sur place |
| 1.1 • Islande | Carte dossier avec couverture et résumé | Ouvrir Islande, qui devient le répertoire actif |
| 1.2 • Kyoto.mp4 | Carte vidéo, miniature et qualité | Lire ou reprendre la vidéo |
| 1.3 • Amalfi.jpg | Carte image, miniature et dimensions | Ouvrir la visionneuse |
| 1.4 • Aurore.flac | Carte audio avec pochette et caractéristiques | Lire le morceau et afficher l’artiste |
| Dossiers 2 et 3 | Bannières Films et Concerts | Déplier indépendamment sans fermer Voyages |

**Règle récursive.** Chaque sous-dossier direct du répertoire actif devient une bannière. Sa rangée contient uniquement ses enfants directs, dossiers et fichiers mélangés. Pour éviter qu’un fichier disparaisse lorsqu’on entre dans Voyages, regrouper les fichiers directement présents dans le répertoire actif sous « Fichiers de ce dossier ». Omettre cette rangée si elle est vide. Elle est virtuelle et ne déplace rien. Aucun doublon dans un même niveau. Si la racine contient uniquement des fichiers, afficher directement cette rangée avec le nom de la racine.

**Retour.** Conserver par racine, chemin, filtre et mode les bannières dépliées, l’ancre verticale, l’identifiant de la première carte visible de chaque rangée, son décalage et le focus. Restaurer après rendu. Si l’élément a disparu, choisir son voisin. Si l’accès a disparu, revenir au sélecteur. Le bouton Retour ferme d’abord la fiche ou le lecteur, puis remonte l’arborescence.

**Mode Liste.** Afficher les mêmes entrées et permissions avec nom, type, qualité, taille et date. Sur mobile, regrouper ces informations sur deux ou trois lignes. Conserver sélection, recherche et tri au changement de vue. Proposer les actions de gestion uniquement lorsqu’elles sont réellement disponibles et autorisées. En lecture seule, privilégier « Ouvrir dans le Drive » si l’hôte le permet. Ne jamais demander l’écriture pour parcourir.

## 3. Spécification visuelle et responsive

Fond bleu nuit #080F1C, surfaces #101C2C, texte #F5F8FC, texte secondaire #B6C2D3, accent menthe #69F5CA avec texte sombre. Police système locale. Cartes arrondies de 12 px, bannières de 16 px. Vérifier le contraste sur les images claires et sombres. Utiliser un dégradé derrière les textes et un fond uni si nécessaire.

- **En-tête** — Marque GUUU, titre, recherche, changement de vue. Sur ordinateur, barre latérale avec racines accordées, favoris et récents. Sur mobile, tiroir refermable avec retour du focus au bouton de menu. Ne montrer un quota que si l’hôte fournit cette donnée.
- **Bannière** — Couverture panoramique, nom du dossier, résumé lisible, bouton Ouvrir, bouton Informations et chevron. Le chevron change seulement l’état déplié. Au premier affichage, ouvrir le premier dossier non vide, puis respecter les choix mémorisés. Une bannière repliée reste informative.
- **Carte** — Visuel 16:9, pictogramme de type avec libellé accessible, titre sur deux lignes au maximum, ligne technique toujours visible. Adapter le cadrage aux pochettes carrées et affiches verticales avec fond neutre. Conserver le nom complet et toutes les mesures dans Informations. Afficher la progression sur le bord inférieur du visuel, sans couvrir le texte.
- **Fiche** — Panneau latéral sur grand écran, pleine page sur téléphone. Afficher titre, nom physique, résumé, année, genres, artistes ou équipe par métier, mesures techniques, sources, date d’enrichissement et crédits. Actions « Corriger », « Retirer l’association » et « Importer une fiche ». Les corrections restent privées dans le module.
- **Gestes** — Défilement vertical de la page, horizontal indépendant par rangée. Laisser entrevoir la carte suivante. Aucun défilement automatique. Ne pas convertir la molette verticale en déplacement horizontal. Prévoir flèches accessibles sur ordinateur, glissement tactile et pavé tactile. Éviter qu’un glissement ouvre une carte.

| Largeur disponible dans l’application | Cartes indicatives | Adaptation |
|---|---|---|
| 320–599 px | 1 à 2 et fraction suivante | Marges 12 px, menu compact, titre de carte 16 px |
| 600–959 px | 2 à 4 | Marges 16 px, tiroir, commandes tactiles |
| 960–1439 px | 3 à 5 | Marges 20 px, barre latérale rétractable |
| 1440 px et plus | 4 à 7 ou davantage | Marges 24 px, largeur de carte plafonnée |
| Mode TV explicite | 5 à 7 si possible | Agrandir textes et focus, navigation directionnelle, vérifier sur appareil |

Base CSS à ajuster aux dimensions du conteneur Peergos. Seule la rangée déborde horizontalement.

~~~css
.guuu, .guuu-main, .collection { min-inline-size: 0; max-inline-size: 100%; }
.collection { container-type: inline-size; }
.rail {
  display: flex;
  gap: 12px;
  overflow-x: auto;
  scroll-snap-type: x proximity;
  scroll-padding-inline: 8px;
  padding: 6px 8px 12px;
  overscroll-behavior-x: contain;
}
.card { flex: 0 0 min(72%, 260px); min-width: 0; scroll-snap-align: start; }
.card img { display: block; width: 100%; aspect-ratio: 16/9; object-fit: cover; }
.card-title, .card-quality { overflow-wrap: anywhere; }
@container (min-width: 600px) {
  .card { flex-basis: clamp(208px, 23cqi, 286px); }
}
.guuu :focus-visible { outline: 3px solid #69F5CA; outline-offset: 3px; }
~~~

Utiliser des boutons distincts pour ouvrir, afficher la fiche et déplier. Associer aria-expanded et aria-controls au chevron. Cibles tactiles de 44 × 44 px minimum. Clavier et télécommande : gauche/droite dans une rangée, haut/bas vers la carte la plus proche de la rangée voisine, Entrée pour ouvrir, Échap pour revenir. Respecter Tab, les champs de saisie et la réduction des animations. Tester le zoom à 200 %.

## 4. Métadonnées calculées et intégrées aux fichiers

Séparer les mesures du fichier, les tags incorporés, les agrégats du dossier et les informations éditoriales. Une API de cinéma ne connaît pas la résolution de la copie privée. Les badges décrivent des propriétés vérifiées du fichier, sans prétendre mesurer sa qualité perceptuelle.

| Type | Ligne de carte possible | Détail et méthode |
|---|---|---|
| Vidéo | 4K UHD · HDR10 · 59,94 i/s | Lire dimensions, rotation, durée, codec, cadence, transfert colorimétrique, pistes audio et sous-titres. Réserver 4K UHD à 3840 × 2160 ou orientation inverse. Pour un format atypique, afficher les dimensions exactes. Confirmer le HDR par les métadonnées du flux. |
| Photo | 24 Mpx · JPEG | Largeur × hauteur divisée par 1 000 000, arrondie à une décimale. Afficher les dimensions orientées. Lire le format réel. Ne pas indexer les coordonnées GPS par défaut. |
| Audio sans perte | FLAC · 24 bits · 96 kHz | Utiliser la profondeur et la fréquence du flux source. Conserver canaux, durée, album, piste, artiste et compositeur. |
| Audio compressé | MP3 · 320 kb/s · stéréo | Indiquer le débit moyen si variable et connu. Ne pas déduire la profondeur originale du décodage. |
| Dossier | 12 vidéos · dont 8 en 4K UHD | Compter les contenus accessibles. Si le relevé est incomplet, afficher « 8 en 4K sur 10 analysées » et le total connu. |
| Dossier mixte | 3 dossiers · 42 vidéos · 186 photos | Prioriser les deux types dominants et proposer le détail par type, la durée audio/vidéo séparée et la taille. |
| Autre fichier | PDF · 8,2 Mo | Afficher type et taille si connus. Ne jamais traiter un fichier inconnu comme une vidéo. |

**Agrégation.** Le nombre de sous-dossiers est direct. Pour les fichiers, commencer avec les enfants directs en indiquant « Niveau actuel ». Un total récursif demandé ou déjà indexé porte la mention « Sous-dossiers inclus ». Ne jamais additionner simultanément les feuilles et les totaux de leurs parents. Ignorer les fichiers techniques reconnus comme annexes, conserver leur accès en Liste. Compter une fois chaque entrée accessible. Prévenir les cycles. En cas d’erreur afficher « Partiel », jamais un faux zéro. Invalider les ascendants après ajout, suppression, remplacement ou changement de droits.

**Ordre de lecture.** Charger d’abord le nom, le type et les données de l’hôte. Lire ensuite les en-têtes et tags nécessaires des cartes proches de l’écran. Utiliser les capacités du navigateur et, si nécessaire, un analyseur embarqué compatible avec la politique de sécurité. Un outil local peut compléter l’analyse avec ffprobe. Ne pas télécharger intégralement un gros fichier pour une miniature. Si l’analyse échoue, garder le nom, l’icône et les mesures connues. Distinguer « Analyse en cours », « Non renseigné » et « Format non lisible ici ».

**Visuels.** Priorité à la couverture choisie, puis au visuel local associé, à la pochette intégrée ou à la miniature calculée, enfin au pictogramme. Pour un dossier, accepter backdrop.jpg et poster.jpg, puis une mosaïque d’enfants autorisés. Pour une vidéo, capturer une image uniquement si le navigateur sait la décoder. Pour une musique, utiliser la pochette de l’édition correspondante. Ne jamais charger directement une URL externe dans une carte.

## 5. Cinq sources gratuites sans clé pour les lectures publiques

Ces services sont retenus pour un usage personnel ou communautaire non commercial à faible volume. La gratuité d’accès ne donne pas un droit général de redistribution. Vérifier les conditions au moment de publier, notamment si l’usage devient commercial. Les chemins ci-dessous sont destinés exclusivement à l’outil local facultatif. Encoder chaque paramètre avec une bibliothèque URL.

### 1 · Wikidata — cinéma, artistes et métiers du tournage

- Rechercher sur https://www.wikidata.org/w/api.php avec action=wbsearchentities, search, language=fr, format=json, limit=5. Proposer l’anglais en second choix. Charger ensuite l’entité retenue via https://www.wikidata.org/wiki/Special:EntityData/Q123.json en remplaçant Q123 par son identifiant.
- Contrôler la nature de l’œuvre (P31), la date (P577) et les homonymes. Extraire réalisation P57, scénario P58, interprètes P161, musique P86, direction de la photographie P344, montage P1040 et production P162. Résoudre les noms par lots avec wbgetentities. Conserver les identifiants et les rôles distincts. Ignorer les déclarations dépréciées.
- Les données structurées sont sous CC0. Les médias associés ont leurs propres droits. Les génériques peuvent être incomplets. Ne pas inventer les métiers manquants.
- [Accès aux données](https://www.wikidata.org/wiki/Wikidata:Data_access) · [Droits](https://www.wikidata.org/wiki/Wikidata:Licensing)

### 2 · TVmaze — séries, épisodes, distribution et équipe

- Base https://api.tvmaze.com. Chercher /search/shows?q={titre}, sélectionner la série par année, pays et langue. Lire /shows/{id}/cast et /shows/{id}/crew. Identifier un épisode par /shows/{id}/episodebynumber?season=1&number=2 puis utiliser /episodes/{id}/guestcast et /episodes/{id}/guestcrew pour les contributions ponctuelles.
- Séparer crédits généraux et crédits d’épisode. Ne pas attribuer automatiquement un réalisateur à toutes les saisons. Convertir les résumés HTML en texte. Conserver le lien de la fiche TVmaze et l’attribution CC BY-SA, respecter le partage dans les mêmes conditions pour les données concernées. Ne pas supposer que les affiches sont libres.
- [Documentation, quotas et licence](https://www.tvmaze.com/api) · Le service annonce au moins 20 requêtes par tranche de 10 secondes par IP. Rester sous ce seuil.

### 3 · MusicBrainz — artistes, albums, pistes et crédits musicaux

- Base https://musicbrainz.org/ws/2/. Utiliser d’abord un identifiant MusicBrainz intégré aux tags. Sinon chercher /recording?query={requête}&fmt=json&limit=5 avec titre et artiste échappés pour la syntaxe de recherche. Comparer durée, album et numéro de piste. Charger /recording/{mbid}?inc=artist-credits+releases+artist-rels+work-rels&fmt=json puis l’œuvre liée pour les compositeurs si nécessaire.
- Distinguer artiste de piste, artiste d’album, interprète et compositeur. Ne pas confondre enregistrement, édition et groupe d’éditions. La pochette exacte demande l’identifiant de l’édition.
- Usage non commercial gratuit, sans clé pour les lectures publiques. User-Agent descriptif avec version et contact de projet valide. Au maximum une requête par seconde par application, toutes tâches confondues. Respecter les licences propres aux champs.
- [FAQ](https://musicbrainz.org/doc/MusicBrainz_API/FAQ) · [API](https://musicbrainz.org/doc/MusicBrainz_API) · [Licences](https://musicbrainz.org/doc/About/Data_License)

### 4 · Cover Art Archive — pochettes musicales

- Lire https://coverartarchive.org/release/{release-mbid}/ pour connaître les images disponibles. Sélectionner la face avant et sa miniature de 500 px si présente. À défaut essayer /release/{release-mbid}/front-500. Une couverture de groupe d’éditions doit être signalée comme générique.
- Accepter l’absence de pochette. Vérifier le domaine à chaque redirection, la taille et le format avant décodage. Une pochette accessible peut rester protégée. Ne pas l’inclure dans les ressources distribuées avec GUUU. Si l’usage n’est pas autorisé, conserver le visuel personnel ou le pictogramme.
- [Documentation](https://musicbrainz.org/doc/Cover_Art_Archive/API) · [Présentation du service](https://coverartarchive.org/)

### 5 · Wikimedia Commons — portraits et illustrations documentaires

- Partir de l’image P18 d’une personne ou d’un sujet identifié dans Wikidata. Sur https://commons.wikimedia.org/w/api.php utiliser action=query, titles=File:{nom}, prop=imageinfo, iiprop=url|extmetadata, iiurlwidth=500, format=json.
- Conserver l’auteur, le titre, la page du fichier, la licence, son URL et les modifications réalisées. Vérifier les obligations de chaque fichier. Si les droits sont indéterminés, ne pas importer le visuel automatiquement. Afficher les crédits dans la fiche et dans tout export incluant cette image.
- Un portrait illustre la personne associée. Ne pas le substituer à une affiche officielle ou à une photo personnelle. Aucune reconnaissance faciale.
- [API Imageinfo](https://www.mediawiki.org/wiki/API:Imageinfo) · [Conditions de réutilisation](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia)

## 6. Enrichissement facultatif et confidentialité

**Contrainte Peergos.** Le bac à sable interdit les requêtes externes du module. Le consentement ne lève pas cette restriction. Les ressources et bibliothèques sont embarquées. Ne pas ajouter de proxy, de pont réseau implicite ou de dérogation CSP. Référence officielle : [Custom Apps](https://book.peergos.org/features/apps.html).

### Parcours de bout en bout

1. **Avant l’import dans Peergos** — Sur le poste de confiance, étendre l’outil d’ingestion existant si disponible. Proposer un mode local par défaut et une commande d’enrichissement explicite. Afficher un aperçu des requêtes, des destinataires et des champs transmis. Sans validation, ne faire aucun appel.
2. **Pour des médias déjà dans Peergos** — Permettre de saisir dans l’outil indépendant un titre public, une année, un artiste ou un identifiant. Le fichier privé reste dans Peergos. L’outil produit une fiche et, si permis, ses illustrations. L’utilisateur les place dans Peergos via le Drive puis choisit « Importer une fiche » et confirme la cible. Aucune obligation de télécharger la bibliothèque.
3. **Minimisation** — N’envoyer que les champs publics validés. Exclure chemins, noms de compte, identifiants Peergos, liens de partage, GPS, empreintes, historiques et octets de médias privés. Ne jamais rechercher par défaut les dossiers personnels, même si leur nom ressemble à un titre de film. Informer que le fournisseur voit l’adresse IP et les termes recherchés.
4. **Résolution** — Associer automatiquement uniquement un identifiant exact déjà approuvé et cohérent avec le type. Sinon présenter au maximum cinq résultats avec titre, date, artiste ou réalisateur et source. Exemple : pour deux films homonymes, demander l’année. Proposer « Aucun de ces résultats ». Une association à un dossier de série ne remplace jamais les titres de ses épisodes.
5. **Application** — Montrer les différences avant import. Permettre de sélectionner les champs et de verrouiller une correction. Conserver les informations validées en cas de panne. Autoriser la dissociation, la suppression des données externes et la restauration des valeurs précédentes.
6. **Réseau de l’outil** — Utiliser HTTPS, une liste de domaines autorisés, un contact de projet réel et un débit initial de 1 requête/s par service ou inférieur si requis. Mutualiser la limite Wikimedia. Respecter Retry-After, différer les erreurs 429 et 503, limiter à deux nouvelles tentatives avec délai croissant. Ne pas relancer un 404 en boucle. Cache local par fournisseur, identifiant et langue, durée indicative de 30 jours pour les fiches et 24 h pour les absences, sous réserve des règles du service. Pas de journal des recherches privées par défaut.

## 7. Contrat de données et rétrocompatibilité

Lire les anciens metadata.json sans version, notamment type, title, originalTitle, year, overview, genres, rating, durationMinutes, cast, videoFile et subtitles. Conserver les champs inconnus lors d’une migration. Un ancien videoFile identifie un fichier précis. Ne jamais appliquer la même fiche à tous les films d’un répertoire.

**Convention proposée v2.** metadata.json décrit le dossier lorsque target.kind vaut folder. Pour un fichier, utiliser le nom physique complet suivi de .guuu.json, par exemple Kyoto.mp4.guuu.json. Dans le mode import privé, rattacher la fiche à la cible choisie et la stocker dans les données de l’application. Utiliser uniquement des noms de fichiers voisins validés pour les illustrations. Exemple fictif de fiche descriptive, sans données techniques inventées par une API :

~~~json
{
  "schemaVersion": 2,
  "target": {"kind": "file", "name": "Kyoto.mp4"},
  "type": "movie",
  "title": "Kyoto au printemps",
  "year": 2025,
  "genres": ["Documentaire"],
  "credits": [{"name": "Camille Exemple", "role": "director"}],
  "artwork": {"backdrop": "Kyoto.backdrop.jpg"},
  "sources": [{"id": "local-1", "provider": "manual", "fields": ["title", "year", "genres", "credits"]}],
  "lockedFields": ["title"]
}
~~~

- Livrer le JSON Schema et des exemples valides pour fichier, dossier, épisode et album. Pour chaque source distante exiger provider, externalId, url, retrievedAt ISO 8601, fields et conditions de réutilisation. Pour les crédits conserver métier, personne, personnage éventuel, portée et source. Pour chaque illustration conserver sa propre attribution. Un import ne peut pas imposer des verrouillages sans confirmation.
- **Priorité éditoriale** — Correction personnelle verrouillée, fiche explicitement validée, tags intégrés, suggestion externe, nom physique. Ne pas remplacer un champ renseigné par une valeur absente. Pour les mesures, privilégier l’analyse du fichier actuel, puis une analyse locale antérieure de la même version. Conserver les durées éditoriales séparément.
- **Validation** — Limiter initialement chaque JSON à 1 Mio, chaque illustration à 10 Mio et 24 Mpx décodés. Refuser les chemins absolus, les traversées de répertoires, les références distantes comme ressources, le contenu actif et les versions inconnues. Afficher les données importées en texte. En cas d’échec, garder la fiche précédente. Un fichier arbitraire nommé metadata.json reste visible si son format n’est pas reconnu.

## 8. Paquet Peergos, lecture et persistance

- Produire peergos-app.json et les ressources HTML, JS, CSS, polices et workers nécessaires dans la structure attendue par la version testée. Vérifier le manifeste contre les [exemples officiels](https://github.com/Peergos/example-apps). Fournir le dossier installable et sa procédure d’installation, de mise à jour et de retrait. Ne pas supposer qu’une archive ZIP est directement installable.
- Utiliser STORE_APP_DATA pour les préférences et la progression. Pour une sélection temporaire, vérifier READ_CHOSEN_FOLDER. Pour une bibliothèque persistante, solliciter une autorisation de lecture à l’exécution selon le protocole de l’hôte. Lister les autorisations avec GET /peergos-api/v0/grants/ et utiliser /peergos-api/v0/folder/{grantId}/{chemin} pour les entrées autorisées. Encoder chaque segment exactement une fois. Tester accents, espaces, # et %. Ne jamais utiliser un chemin absolu comme substitut à une autorisation persistante.
- Réexaminer les autorisations au lancement, au retour au premier plan et après erreur d’accès. Si une autorisation est révoquée ou périmée, arrêter les lectures, retirer résultats, miniatures, favoris et données dérivées concernés, puis proposer une nouvelle sélection. Ne pas boucler sur un accès périmé. Un 404 isolé nécessite de distinguer fichier absent et racine invalide.
- Stocker l’état privé via /peergos-api/v0/data/. Isoler les racines homonymes. Utiliser un identifiant stable si disponible, sinon une clé composée de la racine, du chemin relatif et d’une version vérifiable. À défaut de version fiable, revalider avant réemploi. Ne pas conserver d’URL de capacité dans les journaux. Prévoir des écritures conditionnelles si la cible les prend en charge et tester les conflits entre appareils.
- Préserver watch-progress.json et comics-progress.json. Sauvegarder la position audio/vidéo toutes les 15 secondes pendant la lecture, à la pause et à la fermeture lorsque possible. Prévoir une action « Recommencer ». Ne pas enregistrer un aperçu comme lecture. Vérifier les requêtes Range, la reprise et la recherche temporelle sur un gros fichier. Utiliser le lecteur existant et gérer les codecs indisponibles avec une explication.
- Rendre les rangées visibles en premier. Charger progressivement les cartes voisines. Limiter initialement à deux analyses techniques simultanées, annuler les tâches hors contexte, révoquer les URL Blob devenues inutiles et borner le cache. Éviter les scans récursifs bloquants. Mesurer séparément le coût du listing Peergos et celui du rendu. Le fonctionnement sans fournisseur externe ne garantit pas l’accès hors connexion au Drive.

## 9. Lecteur HTML5 natif de Peergos et commandes GUUU

### 9.1 Invariants et première étape

**Conserver impérativement le chemin de lecture qui fonctionne dans Peergos.** Le seul élément de rendu vidéo actif est un HTMLVideoElement. La lecture audio seule peut conserver HTMLAudioElement. Les contrôles personnalisés pilotent ces éléments. HLS.js intervient exclusivement pour acheminer des flux HLS compatibles au même élément vidéo via Media Source Extensions (MSE). Aucune dépendance à un lecteur tiers de bureau ou à un décodeur vidéo logiciel supplémentaire.

1. Avant modification, retrouver le code qui lance la vidéo dans la version cible. Documenter la source remise à video.src, la façon dont les autorisations sont résolues, le ou les Service Workers impliqués, les réponses aux requêtes Range et l’endroit du déchiffrement E2EE côté client. Ne consigner ni noms privés ni URL d’accès. Si le lecteur du Drive est inaccessible depuis le module, utiliser le chemin documenté de lecture autorisée de l’application et démontrer la parité avec le Drive.
2. Mesurer une lecture directe de référence sur le même appareil et le même média que les essais finaux. Créer une première version avec les contrôles HTML natifs. Elle doit démarrer, chercher une position et reprendre sans avoir besoin du code HLS.
3. Conserver les Service Workers et permissions de l’hôte. Ne pas enregistrer un Service Worker concurrent, modifier les en-têtes du serveur, exposer un lien public ou transférer des clés au lecteur. Le navigateur doit continuer à demander les portions du fichier par le chemin Peergos autorisé. Vérifier les réponses partielles 206 et Content-Range quand une plage est demandée et satisfaite.
4. Mettre à niveau les contrôles par étapes. Installer d’abord les commandes essentielles. Retirer les contrôles HTML intégrés uniquement lorsque les commandes GUUU sont opérationnelles et accessibles. Les rétablir en cas d’échec de l’interface ou via « Contrôles du navigateur », sans recharger la source.

### 9.2 Choix de la source

| Situation | Comportement |
|---|---|
| Ouverture ordinaire, original disponible | Priorité systématique au fichier original dans video.src. Aucune requête de segment HLS ni import de la bibliothèque HLS.js au démarrage direct |
| Original lisible, une seule résolution | Indiquer la résolution constatée et « Original ». Aucun sélecteur de qualité fictif |
| Autres fichiers préencodés, explicitement associés | Proposer les variantes vérifiées de la même édition. Conserver la position si les chronologies concordent |
| L’utilisateur choisit une variante HLS ou « Auto » | Contrôler les droits et les capacités, puis ouvrir le manifeste associé dans le même élément vidéo |
| Original indécodable, flux HLS associé et compatible | Proposer « Essayer la version compatible ». Ne pas réessayer indéfiniment une source défaillante |
| HLS échoue ou est désactivé | Restaurer l’original accessible et lisible. Si l’original a déjà échoué, indiquer les alternatives réelles et éviter toute boucle |
| Seul un manifeste est disponible | Tenter HLS uniquement si validé. Afficher l’absence d’original sans en inventer un |
| Droit révoqué | Arrêter tous les chargements concernés et nettoyer l’état. Interdire toute bascule qui contournerait la décision d’accès |

La qualité affichée dans la galerie décrit le fichier. Le panneau de lecture distingue la source choisie, la qualité demandée et la résolution réellement décodée, obtenue notamment via videoWidth et videoHeight. Une résolution inférieure d’affichage CSS ne change ni le débit ni la source. HLS.js ne fabrique pas de variantes et ne convertit pas un MKV en flux HLS.

### 9.3 Interface responsive et état réel

- **Barre basse** — Lecture ou pause, temps écoulé et durée, recherche, plages chargées, volume selon les capacités de l’appareil, menu « Audio et sous-titres », qualité, Cast et plein écran. Prévoir vitesse et incrustation vidéo si prises en charge. Regrouper les actions secondaires dans « Plus » sur écran étroit.
- **Panneau des pistes** — Sur ordinateur, menu ancré au bouton. Sur mobile, panneau inférieur défilable. Organiser en Audio, Sous-titres et Qualité. Afficher le choix effectif, la langue, le rôle et la provenance si connus. Prévoir « Désactivés » et « Ajouter un fichier de sous-titres ». Ne jamais afficher une piste détectée comme sélectionnable sans chemin de lecture validé.
- **Accessibilité** — Boutons nommés, état sélectionné annoncé, clavier, focus visible, retour au bouton après fermeture et cibles de 44 px. Suspendre le masquage automatique pendant l’utilisation d’un menu ou du clavier. Garder les sous-titres lisibles en paysage, en plein écran et lorsque la barre apparaît.
- **Événements** — Synchroniser l’interface avec loadedmetadata, playing, pause, waiting, seeking, seeked, progress, resize, ended et error. Traiter les refus de play() et proposer un geste utilisateur. Afficher les plages réelles de buffered et seekable, y compris si elles sont discontinues. Ne pas présenter « lecture » avant le démarrage effectif.
- **État** — Maintenir un identifiant de session et une génération de source. Avant un changement, relever la position validée, l’état de pause, la vitesse, le volume, la langue et le sous-titre. Invalider les événements tardifs. Attendre les métadonnées et une plage accessible avant de restaurer la position. Éviter qu’un timeupdate initial à zéro écrase la progression. Ne jamais relancer une vidéo qui était en pause.

### 9.4 Pistes audio, langues et sous-titres

| Origine | Détection et commande | Vérification avant activation |
|---|---|---|
| Audio intégré à l’original | Détecter video.audioTracks si exposé. Lire language, label et kind. Basculer enabled sur la piste voulue et désactiver les pistes alternatives concurrentes | Contrôler l’état après changement et écouter un fichier témoin avec voix FR et EN distinctes. Si l’API manque, conserver le son natif et expliquer la limite |
| Sous-titres internes | Observer video.textTracks, addtrack, removetrack et change. Proposer subtitles et captions. Piloter le mode showing ou disabled des pistes concernées | Contrôler la présence de répliques connues et la synchronisation après avance. Ne pas désactiver les pistes techniques de métadonnées |
| Sous-titres externes | Associer les références de metadata.json ou un fichier sélectionné avec autorisation. Charger un WebVTT par élément track avec srclang et label. Prévoir un import SRT texte borné converti localement en WebVTT si validé | Tester UTF-8, accents, horodatage, mauvais format, droits refusés, doublons et nettoyage. Ne pas injecter de HTML arbitraire. Révoquer les URL Blob de petits sous-titres à la fermeture |
| Audio et sous-titres HLS | Avec HLS.js, utiliser audioTracks, audioTrack, subtitleTracks et subtitleTrack selon la version épinglée. Pour du HLS natif, utiliser les seules pistes exposées par le navigateur | Actualiser les listes après changement de groupe ou de variante. Éviter deux rendus simultanés du même sous-titre. Valider le changement audible ou visible |
| Langue préférée | Conserver par utilisateur un code BCP 47, un rôle et une préférence de sous-titrage. Priorité au choix explicite de la session, puis langue exacte, langue principale et piste par défaut | Ne jamais réutiliser l’index numérique d’une piste d’un autre fichier. Distinguer version originale, audiodescription, sous-titres forcés et malentendants si la source le précise |

Les informations du catalogue peuvent indiquer une piste présente que le navigateur ne sait pas exposer. Dans ce cas, indiquer la limite dans Informations et proposer une variante compatible si elle existe. Pour une langue indéterminée, afficher « Piste 2 » par exemple. Une préférence de langue ne traduit aucun contenu.

### 9.5 Intégration progressive de HLS.js

**Palier 1 — Lecture directe seule.** Valider le socle et les contrôles avec HLS désactivé. Préserver la lecture directe si la bibliothèque est absente ou si la politique de sécurité bloque son chargement.

**Palier 2 — HLS sur demande.** Commencer par des flux vidéo à la demande déjà préparés, stockés avec les médias dans Peergos. Utiliser une version stable épinglée de HLS.js incluant les fonctions audio alternatives et sous-titres. Embarquer les ressources dans le paquet, charger le composant à la demande, conserver les notices. Vérifier la compatibilité des workers avec la politique de sécurité de l’hôte sans l’assouplir.

- Détecter Hls.isSupported() pour MSE et vérifier les codecs. Si ce chemin est indisponible, évaluer la lecture HLS native via canPlayType et un essai réel du manifeste autorisé. Un résultat « maybe » ne suffit pas. Si le navigateur ne sait pas lire les segments par le chemin sécurisé Peergos, désactiver le mode concerné.
- Pour MSE, associer une seule instance Hls à la vidéo, utiliser attachMedia et loadSource selon la version épinglée. Observer le manifeste, les listes de pistes, les changements de niveau et les erreurs. Tester un manifeste simple avant les variantes multiples.
- Résoudre chaque URI par rapport à la liste qui la contient. Limiter les listes enfants, segments, initialisations, sous-titres et éventuelles clés au périmètre explicitement autorisé. Rejeter les références externes ou hors racine. Refuser les schémas de chiffrement HLS non pris en charge. Distinguer le chiffrement propre au format HLS du déchiffrement E2EE assuré par Peergos. Ne jamais transmettre les clés Peergos à HLS.js.
- Préserver les requêtes de plages pour les segments BYTERANGE. Pour les manifestes, appliquer une lecture bornée et un contrôle des références avant chargement. Si le chemin HLS natif ne permet pas de garantir ces restrictions, le garder désactivé pour ce flux.

**Palier 3 — Qualité adaptative et pistes.** N’activer « Auto » qu’avec plusieurs niveaux compatibles et une adaptation vérifiée. Alimenter le menu depuis les niveaux réellement proposés. Distinguer les niveaux de même hauteur par débit ou codec. Réserver la sélection manuelle aux modes qui la permettent. Avec HLS.js, vérifier levels, currentLevel, les événements de changement de niveau et le retour au mode automatique prévu par la version retenue. Un changement n’est confirmé qu’après lecture du nouveau niveau. Conserver l’action « Revenir à l’original ».

**Palier 4 — Repli et nettoyage.** Limiter les nouvelles tentatives sur erreur transitoire. En cas d’erreur fatale, invalider la génération, débrancher les écouteurs, détruire l’instance via destroy(), arrêter ses requêtes et restaurer la source directe autorisée. Conserver la position si les chronologies correspondent. En cas de perte réseau générale, afficher une action de reprise. Après fermeture, vérifier qu’aucun segment ne continue à être demandé.

### 9.6 Association des variantes

Exemple de champ facultatif à ajouter au schéma v2 du chapitre 7 pour une fiche vidéo. Conserver les anciennes fiches. Ces noms sont des fichiers voisins de la fiche. Les chemins relatifs internes aux manifestes relèvent des contrôles du chapitre 9.5.

~~~json
{
  "playback": {
    "original": "Voyage.mp4",
    "alternatives": [
      {"kind": "file", "file": "Voyage-1080.mp4", "height": 1080},
      {"kind": "hls", "file": "Voyage.m3u8"}
    ],
    "subtitles": [
      {"file": "Voyage.fr.vtt", "lang": "fr", "label": "Français"}
    ]
  }
}
~~~

Vérifier l’identité de l’original par rapport à la cible de la fiche. Dédupliquer les sous-titres déjà associés par le champ historique subtitles. Contrôler la disponibilité, les autorisations et la correspondance temporelle des variantes. Une fiche descriptive importée ne peut pas, à elle seule, autoriser un accès. N’associer automatiquement aucune vidéo sur la seule ressemblance du nom. Si les montages diffèrent, garder des progressions séparées.

### 9.7 Performance 4K et mémoire

- Pour l’original, confier la lecture au navigateur. Interdire la récupération complète du média par fetch().blob(), arrayBuffer(), FileReader, une chaîne Base64 ou un tampon de la taille du fichier. Ne pas recopier le flux vidéo dans un canevas en continu. Ne pas dupliquer le fichier dans le cache applicatif. Une lecture complète au fil du temps reste normale.
- Charger les métadonnées à la demande, éviter le préchargement vidéo sur les rangées hors écran et réduire l’analyse des miniatures pendant la lecture 4K. Limiter les rafraîchissements de l’interface. Les opérations sur les catalogues ne doivent pas bloquer le fil principal.
- Pour HLS, borner le tampon avant et arrière en fonction du débit, de la taille des segments et de l’appareil. Vérifier les paramètres réellement efficaces de la version retenue. Surveiller les erreurs de quota MSE et la mémoire hors du tas JavaScript. Ne pas doubler les flux pendant un changement de qualité.
- Comparer sur chaque appareil le Drive natif, GUUU en lecture directe avec commandes personnalisées et, séparément, HLS. Utiliser le même original 4K de plusieurs Go pour les deux premiers, sur la même connexion. Effectuer trois essais à froid et trois à chaud, puis une lecture de dix minutes et des sauts à 75 %, 10 % et près de la fin.
- Relever la médiane du délai jusqu’à la première image, le temps de reprise après saut, les interruptions, les images perdues avec getVideoPlaybackQuality si disponible, le pic mémoire du processus, les octets demandés et les ressources après fermeture. Signaler les métriques indisponibles. Conserver une trace expurgée des plages reçues.
- **Décision d’activation** — Maintenir la résolution et la fluidité de la référence sur les appareils où elle fonctionne. En cas de régression reproductible de la lecture directe, isoler la fonction responsable et la désactiver sur le profil concerné jusqu’à correction. Aucun téléchargement complet préalable, aucune allocation proportionnelle au fichier ni accumulation après dix ouvertures. Tester sur matériel réel avant toute revendication de compatibilité 4K.

### 9.8 Sources techniques à vérifier sur la version déployée

- [Peergos — Streaming](https://book.peergos.org/features/streaming.html) et [applications, Service Workers et autorisations](https://book.peergos.org/features/apps.html)
- [MDN — HTMLVideoElement](https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement), [audioTracks](https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/audioTracks), [textTracks](https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/textTracks) et [WebVTT](https://developer.mozilla.org/en-US/docs/Web/API/WebVTT_API)
- [HLS.js — plateformes et installation](https://github.com/video-dev/hls.js) et [API de la classe Hls](https://hlsjs.video-dev.org/api-docs/hls.js.hls)

## 10. Diffuser sur une TV depuis GUUU

**Décision de produit.** Ajouter une fonction facultative au lecteur existant. Conserver un seul module Peergos et une seule bibliothèque. Si le lecteur est encore en construction, tester l’adaptateur dans une vue de développement du même module. Ne pas distribuer un second lecteur GUUU Cast.

### 10.1 Parcours sur ordinateur et smartphone

1. Dans la galerie, ouvrir le menu ⋯ de la carte vidéo ou sa fiche. Placer « Diffuser sur une TV » à côté de « Lire ici ». Dans le lecteur plein écran, placer le pictogramme de diffusion près des commandes de sortie vidéo. Sur mobile, conserver une cible de 44 px et déplacer les commandes secondaires dans le menu si la largeur manque. Ni ouverture de dossier ni survol ne déclenche la diffusion.
2. Afficher une boîte de dialogue sur ordinateur et un panneau inférieur sur mobile. Montrer le nom du fichier, la miniature, la qualité de la source et le poste associé. Ne pas présenter « 4K » comme la résolution de sortie sans mesure du flux réellement transmis.
3. Sans association, afficher « Configurer la diffusion » et « Continuer ici ». Expliquer la nécessité du poste allumé, du client Peergos, du compagnon et de SLC. Le montage éventuel est une exigence de ce parcours uniquement. N’ouvrir le sélecteur d’écriture du dossier de commandes qu’après activation explicite de la fonction.
4. Pour le prototype, afficher « Choisir la TV sur l’ordinateur ». Le compagnon montre le vrai média et les appareils détectés, puis demande confirmation. N’afficher une liste de téléviseurs sur le téléphone qu’après validation d’un protocole de sélection distinct utilisant des identifiants opaques. Le message v1 du chapitre 10.7 ne transporte aucune cible.
5. Conserver la lecture locale pendant la préparation. À la confirmation du transfert par l’utilisateur, mémoriser la position locale et suspendre la vidéo locale. Avertir si la TV démarre au début. Si la demande échoue, proposer « Reprendre ici » à la dernière position locale connue. Ne jamais prétendre avoir transféré la position sans confirmation du récepteur.
6. Pendant la session, conserver un bandeau compact au-dessus du bas de l’écran, même en naviguant dans d’autres dossiers. Afficher le titre, l’état et l’action d’arrêt disponible. Réserver sa hauteur pour ne masquer aucune carte ni commande. Un appui rouvre la fiche de session. Fermer cette fiche ne coupe pas la diffusion.
7. À l’arrêt, revenir au bon média et proposer « Lire ici ». Utiliser la dernière position distante uniquement si elle est fiable et correspond à cette session. Une estimation par temps écoulé ne modifie jamais watch-progress.json.

### 10.2 États et commandes à implémenter

| Événement | Affichage | Comportement |
|---|---|---|
| Fonction désactivée | Configurer la diffusion | Aucun échange ni balayage du réseau |
| requested | Demande envoyée | Désactiver les doubles clics |
| awaiting_confirmation | Confirmez sur l’ordinateur | Afficher l’expiration, ne pas annoncer un démarrage |
| starting | Connexion en cours | Ne pas relancer une demande incertaine |
| active | Session active | Distinguer cet état de la confirmation image et son |
| stopping | Arrêt demandé | Attendre la confirmation et conserver l’accès à l’arrêt sur le poste |
| stopped | Diffusion terminée | Libérer la session et proposer la reprise locale |
| expired ou failed | Demande expirée ou diffusion impossible | Afficher le motif et permettre une nouvelle demande explicite |
| Canal perdu | État inconnu | Orienter vers l’arrêt sur le poste, sans conclure que la TV est arrêtée |

Garder les commandes pause, volume, avance, choix des pistes et sous-titres masquées tant qu’elles ne sont pas validées séparément. Prévoir un retour du focus, une annonce accessible des changements d’état et une indication textuelle en plus de la couleur. La fermeture de GUUU ne garantit pas l’arrêt sur la TV.

### 10.3 Ordre de réalisation et validation

Commencer les prototypes P1 à P3 du chapitre 10.5 après le lot A. Ne pas bloquer les lots B à F si un téléviseur manque. Le compagnon de diffusion ne reçoit ni les données d’enrichissement ni l’accès général au Drive. Si un dossier privé de commandes est nécessaire, le distinguer strictement de la médiathèque en lecture seule et du stockage privé interne de l’application. Si le canal n’est pas viable, livrer le lecteur local et laisser la fonction expérimentale désactivée.

- **Version initiale** — Une vidéo MP4 H.264/AAC, un poste associé, une session et une TV choisie explicitement. Valider Google Cast et DLNA séparément. Ne pas promettre la diffusion autonome depuis Android.
- **Extensions ultérieures** — Après preuve du fonctionnement vidéo, étudier musique, diaporama et file d’attente. Une validation vidéo ne démontre pas la prise en charge de ces formats.
- **Tests supplémentaires** — À 320 px et 390 px, vérifier que le panneau et le bandeau restent utilisables. Pendant une demande, changer de dossier puis revenir et contrôler que le média ciblé est inchangé. Simuler une perte du canal et une réponse tardive. Vérifier la progression locale et l’absence de seconde lecture involontaire. Tester le module sans compagnon et avec enrichissement désactivé.
- **Livraison** — Ajouter au rapport les résultats T01 à T16, les captures du panneau mobile et ordinateur, les délais de commande et les appareils réellement testés. Un prototype simulé ne valide pas la diffusion réelle.

### 10.4 Responsabilités et prérequis

**Réussite minimale** — Le choix d’un fichier dans Peergos identifie sans ambiguïté le média diffusé. Une confirmation dans le compagnon est admise. Une sélection manuelle du même fichier dans deux logiciels prouve seulement que le moteur fonctionne. Elle ne suffit pas pour déclarer l’intégration terminée.

| Partie | Responsabilité | Limite |
|---|---|---|
| Application Peergos | Sélection, demande, affichage de l’état, arrêt | Aucun jeton SLC ni accès réseau externe |
| Client Peergos local | Rendre accessibles les fichiers autorisés sur le poste | Vérifier les capacités de chaque plateforme |
| Compagnon GUUU | Associer les médias, confirmer la cible, servir les octets, surveiller la session | Accès limité aux emplacements choisis |
| Service SLC | Découvrir les récepteurs et piloter la diffusion | API locale dépendante de la version |
| Téléviseur | Lire le flux fourni par SLC | Reçoit un contenu déchiffré |

**Cible initiale proposée** — Windows avec lecteur Peergos monté, vidéo MP4 H.264/AAC de test, une session, un récepteur Google Cast puis un DLNA. Inverser les deux si seul un téléviseur DLNA est disponible. Tester ensuite Linux selon les capacités du client. Sur macOS, vérifier la disponibilité effective du montage avant de le proposer. Une synchronisation locale crée potentiellement une copie en clair et requiert un choix explicite. Android peut devenir une télécommande si le canal de commande fonctionne. Aucun moteur Android autonome n’est présumé.

### Contrôles préalables du compagnon

1. Lire les consignes du dépôt, relever les modifications en cours, trouver le manifeste, le lecteur, les tests et les fonctions existantes de sélection, reprise et partage. Préserver le travail local. Documenter ce qui sera réutilisé.
2. Inscrire dans un rapport les versions de Peergos serveur et client, navigateur, système, SLC, FFmpeg et récepteurs. Distinguer appareil réel, simulation et matériel absent.
3. Vérifier la révision SLC étudiée, `8f43b865f1dfe51468ae6578384f1e075c4edb50`. Le moteur indique 0.6.4 et le manifeste de l’extension 0.6.2. Comparer les routes, les réponses et la licence avec la version réellement installée. Ne pas déduire la compatibilité des seuls numéros de version.
4. Lire la licence PolyForm Noncommercial 1.0.0 et les notices des dépendances. Pour le prototype non commercial, privilégier une installation séparée par l’utilisateur. Ne pas incorporer automatiquement les sources, binaires, logos ou récepteur de SLC. En cas de redistribution autorisée, conserver les mentions obligatoires et les conditions. Pour un usage commercial, clarifier les droits avant exploitation. Un processus séparé ne vaut pas autorisation commerciale.
5. Travailler avec un compte d’essai, des médias de démonstration et des appareils autorisés. Ne rien publier ni installer au démarrage du système par défaut. Ne pas modifier le pare-feu, la CSP ou le serveur Peergos pour faire réussir le prototype.

### 10.5 Prototypes à exécuter dans l’ordre

#### P1 — Valider SLC sans Peergos

- Démarrer le service local dans un environnement de test. Utiliser le mode documenté `python helper/streaming-lan-cast-helper.py --serve` depuis une révision vérifiée avec ses dépendances, ou une installation existante compatible.
- Relever la version via le service, effectuer la découverte et choisir explicitement une TV. Tester une vidéo de référence accessible par HTTP(S) et autorisée. Observer image, son et arrêt.
- Refaire le test avec une source HTTP limitée à la boucle locale du poste, fournie par le futur compagnon. Vérifier que SLC récupère lui-même les octets et que la TV reçoit une adresse accessible depuis le réseau local.
- Tester chacun des protocoles séparément. Si SLC transmet directement une adresse de boucle locale à la TV, ce chemin est incompatible. Ne pas exposer le lecteur Peergos pour résoudre ce problème.

**Preuve** — Conserver une trace expurgée des requêtes, du protocole et de la lecture effective. Un retour HTTP positif du moteur n’établit pas que le téléviseur décode la vidéo.

#### P2 — Lire le média Peergos depuis le poste

Monter le Drive dans le client officiel si disponible. Faire choisir à l’utilisateur un dossier de démonstration restreint. Le compagnon ouvre un seul fichier en lecture seule et le sert à SLC à la demande. Comparer le début, le milieu et la fin à la vidéo de référence. Mesurer les octets lus avant la première image sur un fichier volumineux.

En cas d’échec, évaluer WebDAV sur la boucle locale avec les mêmes restrictions. Vérifier la prise en charge des lectures partielles. Ne jamais transmettre les identifiants WebDAV à SLC. Si les deux options échouent, proposer une copie locale explicitement choisie pour le diagnostic et signaler la limite de confidentialité.

**Preuve** — Démarrage, saut à 75 %, retour à 10 %, fin et arrêt anticipé. Distinguer une lecture progressive d’un téléchargement intégral en arrière-plan.

#### P3 — Valider la communication avec le module

Les applications Peergos sont isolées. Les requêtes directes vers le service local ne constituent pas une interface prise en charge dans la documentation examinée. Vérifier en premier si la version cible propose désormais une intégration officielle et restreinte avec le client hôte. Si elle existe, la tester et documenter les autorisations.

**À défaut, expérimenter un échange de petits fichiers dans un dossier Peergos privé dédié.** Ce mécanisme est une proposition GUUU. Il exige que le même dossier soit visible depuis le module et le compagnon. Il peut être trop lent pour une télécommande.

1. Créer un dossier privé vide réservé aux commandes, distinct de la vidéothèque. Le sélectionner dans le module avec le sélecteur Peergos et dans le compagnon via le lecteur monté. Refuser un emplacement partagé ou dont le caractère privé n’a pas pu être établi pour ce prototype.
2. Écrire une demande de test sans média. Le compagnon renvoie un accusé portant le même identifiant. Vérifier la visibilité dans les deux sens, y compris après redémarrage. Évaluer les délais sur 20 échanges et relever médiane, 95e percentile et pertes.
3. Pour identifier le média, faire choisir la même racine vidéo en lecture seule des deux côtés. Le compagnon crée un catalogue minimal avec des identifiants aléatoires et des chemins relatifs dans le dossier privé. Il garde la correspondance avec ses fichiers locaux. Informer l’utilisateur que ce catalogue contient des métadonnées. Limiter le prototype à quelques fichiers sélectionnés.
4. Le module compare la sélection Peergos à cette racine et au catalogue. Si le chemin de lancement ne permet pas une correspondance fiable, faire choisir le média depuis la liste liée au dossier autorisé. Refuser toute ambiguïté. Ne jamais associer deux vidéos sur le seul nom de fichier.
5. Le compagnon affiche le fichier réel et le téléviseur avant confirmation. Il refuse toute demande expirée, inconnue ou déjà traitée. Aucune lecture automatique déclenchée par la seule présence d’un fichier.
6. Si le 95e percentile dépasse 5 secondes, seuil de conception proposé, conserver le canal pour une demande différée et déplacer les commandes immédiates dans le compagnon. Toujours prévoir un arrêt local indépendant du Drive.

**Décision** — Si aucun canal autorisé ne fonctionne, livrer les résultats P1 et P2 et une interface désactivée expliquant la limite. Décrire le besoin d’évolution du client hôte dans une proposition séparée. Ne pas déclarer une intégration native et ne pas contourner l’isolation avec une extension privilégiée.

### 10.6 Accès aux fichiers depuis le module unique

Réutiliser le manifeste, les sélecteurs et le gestionnaire d’autorisations de GUUU. Ne pas créer de manifeste Cast supplémentaire. Si une permission temporaire est utilisée, vérifier quel chemin l’hôte renvoie et sa durée de validité. Ne pas supposer qu’elle fournit un identifiant persistant.

Importer le dossier de l’application dans Peergos, ouvrir le menu du manifeste et choisir l’installation de l’application. Tester le lanceur et le menu d’un MP4 sur une instance propre. Charger les scripts locaux sans CDN. Respecter les paramètres de thème et de langue.

| Interface Peergos documentée | Utilisation |
|---|---|
| Paramètre de lancement `path` | Lire la sélection du Drive, gérer son absence au lancement |
| `GET /peergos-api/v0/folders?multiple=false&write=true` | Demander l’écriture temporaire sur le dossier de commande uniquement |
| `GET /peergos-api/v0/folders?multiple=false&persist=true` | Pour une racine vidéo conservée avec accord, vérifier que l’accès reste en lecture seule |
| `GET /peergos-api/v0/grants/` | Vérifier les autorisations encore valides selon la version |
| `GET /peergos-api/v0/folder/{grantId}/` | Lister le dossier autorisé |
| `PUT /peergos-api/v0/folder/{grantId}/{nom}` | Créer un message unique, vérifier le résultat |
| `GET /peergos-api/v0/folder/{grantId}/{nom}` | Lire un message ou un média autorisé |

Contrôler les valeurs réelles de `write`, `persist` et `stale`. Respecter une annulation ou une autorisation réduite. Utiliser le chemin affiché du dossier uniquement pour l’information de l’utilisateur. Construire les requêtes à partir du `grantId` et de segments validés. Ne jamais transférer ce droit au compagnon. L’accès à un fichier dans l’application ne vaut pas accès au même fichier sur le poste.

### 10.7 Contrat de messages proposé pour GUUU

Pour le premier essai, associer un seul poste et une seule télévision choisie dans le compagnon. La demande contient un identifiant opaque de média. L’exemple ci-dessous illustre le format. Générer les identifiants, les dates UTC et l’expiration à chaque demande réelle.

```json
{
  "schema": 1,
  "requestId": "f7fe7831-5e39-44c8-8136-621315af6639",
  "action": "cast",
  "mediaId": "17ed9674-862c-4bd8-b618-62b8c5c44961",
  "createdAt": "2026-12-16T10:00:00Z",
  "expiresAt": "2026-12-16T10:02:00Z"
}
```

- Écrire un fichier par demande, par exemple `req-{requestId}.json`. Réponses immuables `evt-{requestId}-{sequence}.json`. N’accepter que les champs et actions connus, limiter chaque message à 8 Kio et ignorer les écritures incomplètes. Le catalogue est séparé et borné.
- États GUUU proposés — `requested`, `awaiting_confirmation`, `starting`, `active`, `stopping`, `stopped`, `expired`, `failed`. Inclure `requestId`, `sequence`, `state`, `observedAt` et éventuellement `sessionId` et `errorCode`. Un événement tardif ne peut pas réactiver une session close.
- Pour `stop`, générer un nouveau `requestId` et référencer le `sessionId` attribué par le compagnon à la place du `mediaId`. Refuser tout arrêt étranger ou ancien. Une seconde demande d’arrêt de la même session est sans effet.
- Conserver localement les identifiants traités au-delà de leur expiration pour éviter les doublons après redémarrage. Rejeter les dates incohérentes et les demandes de plus de deux minutes. Aucune URL, commande système, adresse TV, clé ou donnée d’authentification dans ces messages.
- Le dossier peut être synchronisé et versionné. Supprimer uniquement les messages produits par GUUU après traitement et selon une rétention documentée. Ne pas promettre l’effacement des versions historiques. Si la confidentialité du catalogue est insuffisante, désactiver ce mode.

### 10.8 Adaptateur local Streaming LAN Cast

**Référence vérifiée dans le code Python** — Base par défaut `http://127.0.0.1:9988`. En-tête `X-LanCast-Token` sur les appels, y compris le diagnostic. Le jeton d’installation est géré localement par SLC dans `~/.streaming-lan-cast/token`. Le lire uniquement depuis le compagnon autorisé, sans le recopier dans le module, le dépôt ou les journaux.

| Méthode et route observées | Rôle | Précaution |
|---|---|---|
| `GET /ping` | Détecter le service et sa version | Distinguer service absent et authentification refusée |
| `GET /devices` | Obtenir les appareils connus | Présenter le choix dans le compagnon |
| `GET /devices?fresh=1` | Actualiser la découverte | Déclencher à la demande |
| `GET /status` | Observer l’état du service | Vérifier si une autre diffusion existe |
| `POST /cast` | Demander une diffusion | Corps de formulaire encodé, vérifier le résultat applicatif |
| `GET /stop` | Arrêter la diffusion courante | Action globale à effet de bord, jamais de préchargement |

Le gestionnaire Python décode le corps avec `parse_qs`. Préparer un formulaire `application/x-www-form-urlencoded`. Comparer la requête à celle de l’extension de la même révision. Les champs suivants sont des candidats de test, pas une garantie d’acceptation d’une source locale.

| Champ | Valeur proposée |
|---|---|
| `url` | URL HTTP temporaire émise par le compagnon sur la boucle locale |
| `media` | Même source directe si le chemin testé l’exige |
| `device` | Hôte/IP issu de la découverte et confirmé localement |
| `name`, `title` | Libellés neutres, sans chemin privé |
| `quality` | Omettre au premier essai, vérifier les valeurs avant extension |

Ne pas rejouer les cookies ou en-têtes Peergos. Écarter les fonctions de détection de pages, enregistrement et mise à jour. Ne pas supposer que le service expose volume, pause ou recherche arbitraire. Tester séparément les contrôles de la télécommande.

**Gestion des sessions** — Le service peut être utilisé par l’extension d’origine. Refuser de démarrer si une diffusion est déjà active. Sérialiser les actions du compagnon. Avant un arrêt, vérifier que l’état observé correspond toujours à la session lancée. Si la propriété est incertaine, couper seulement la source GUUU et inviter à vérifier la TV. Ne jamais envoyer un arrêt global à l’aveugle. Après un délai dépassé sur `/cast`, interroger l’état avant toute nouvelle tentative.

### 10.9 Transport des octets et confidentialité

1. Ouvrir le fichier depuis le catalogue approuvé. Vérifier que le fichier résolu reste dans la racine autorisée et qu’il n’a pas été remplacé. Rejeter les liens sortants et les formats non prévus.
2. Créer une source temporaire sur `127.0.0.1` avec un port disponible et un identifiant aléatoire par session. Implémenter `HEAD`, `GET`, `Content-Type`, `Content-Length`, `Accept-Ranges: bytes`, réponse `206` et `Content-Range` pour une plage valide, `416` pour une plage impossible. Tester la lecture par blocs avec une mémoire bornée.
3. Laisser SLC gérer le flux vers la télévision. Vérifier les fichiers d’état, les journaux et caches des deux processus, car une URL temporaire peut y être enregistrée. Éviter les traces détaillées contenant des secrets. Invalider la source après arrêt, erreur, expiration ou fermeture du compagnon.
4. Privilégier la lecture directe, puis le remuxage si nécessaire. Mesurer la consommation avant d’activer le transcodage. Documenter les éventuelles copies temporaires, leur taille et leur nettoyage après interruption.
5. Afficher avant la première diffusion **« La télévision recevra la vidéo déchiffrée. Le flux peut circuler en clair sur votre réseau local. Utilisez un réseau de confiance. »** Le service de commande et le flux TV ont des protections différentes.
6. Vérifier les dépendances réseau du récepteur Google Cast et du service. Tester hors Internet sur un réseau de laboratoire si possible. Ne pas promettre une disponibilité entièrement hors ligne.
7. Si le client se déconnecte ou si le dossier n’est plus accessible, interrompre les nouvelles lectures dès détection. Mesurer le délai réel et la durée du tampon restant sur la TV. Un droit révoqué dans le module ne révoque pas automatiquement l’accès du poste au Drive. Prévoir une déconnexion explicite dans le compagnon et une durée maximale de session.

### 10.10 Gestion des incidents

| Situation | Comportement attendu |
|---|---|
| Aucune configuration | Conserver « Lire ici » et proposer « Configurer la diffusion » |
| Compagnon sans réponse | Indiquer le délai dépassé et proposer une vérification sur le poste |
| Accès au dossier refusé | Revenir au lecteur sans relancer le sélecteur en boucle |
| Deux vidéos de même nom | Exiger une correspondance certaine, afficher la sélection avant confirmation |
| Télévision indisponible | Proposer une actualisation sans choisir une autre TV automatiquement |
| Session SLC occupée | Afficher « Une autre diffusion est en cours » |
| Demande envoyée | Afficher « En attente de confirmation sur l’ordinateur » |
| Service actif sans preuve de lecture | Afficher « Session active » et permettre de signaler un écran noir |
| Perte du canal de commande | Afficher « État inconnu » et indiquer comment arrêter localement |
| Arrêt confirmé | Restaurer le lecteur sans démarrer une seconde lecture automatiquement |

Prévoir navigation clavier, libellés accessibles, écran étroit, thème sombre et messages français. Masquer les commandes que le récepteur ou le moteur ne sait pas exécuter. Ne pas modifier la progression GUUU à partir d’une position estimée sans donnée fiable.

## 11. Contrat commun entre la galerie, le lecteur HTML5 et le cast

### 11.1 Une sélection, une session, une progression

Le catalogue résout le fichier au moment du clic. Le contrôleur de lecture conserve cette sélection indépendamment du dossier actuellement affiché. Il reste actif lors du passage en Liste, d’un changement de filtre ou de la fermeture de la fiche. L’interface lit les événements du contrôleur. Elle ne pilote jamais SLC directement.

| Donnée interne proposée | Responsable | Règle |
|---|---|---|
| mediaKey et version | Catalogue GUUU | Identité privée stable de la copie dans sa racine. Deux fichiers homonymes ne partagent jamais leur progression |
| playbackId | Contrôleur GUUU | Nouveau à chaque changement de média. Ignorer les retours des anciennes lectures |
| sourceMode | Lecteur HTMLVideoElement | original, alternate-file, hls-js ou hls-native. Distinguer la source du média logique et conserver une seule progression pour les variantes synchronisées |
| positionSeconds et origine | Gestionnaire de reprise | Dernière mesure fiable pour la version courante. Origine locale ou distante confirmée |
| mediaId | Catalogue associé au compagnon | Identifiant opaque distinct de mediaKey. Vérifier la correspondance avant chaque transfert |
| requestId et sessionId | Adaptateur SLC | Lier la demande puis la session distante à playbackId. Ne jamais arrêter une diffusion étrangère |

Seul le message minimal du chapitre 10.7 quitte le contrôleur vers le compagnon. Les identifiants de droits, chemins privés, URLs internes et données de progression restent hors de ce message. Un identifiant public d’œuvre peut enrichir plusieurs copies et ne doit jamais servir à sélectionner le fichier diffusé.

### 11.2 Passage du lecteur local au téléviseur et retour

1. **Sélection.** Depuis la galerie ou la liste, ouvrir la vidéo et vérifier son droit de lecture. Afficher la progression de cette copie. Lors d’une diffusion directe depuis une carte, ne pas démarrer le décodeur local.
2. **Lecture locale.** Conserver une commande Cast commune, y compris si le décodage local échoue. Pour la première version, le compagnon ouvre l’original autorisé et associé à mediaId. Ne transmettre ni URL interne, ni URL Blob, ni segment HLS déchiffré. Prévenir avant confirmation si la qualité, la piste audio ou les sous-titres choisis localement ne peuvent pas être reproduits sur TV. Sans original compatible, laisser la diffusion indisponible pour ce média.
3. **Préparation.** Figer la sélection de la demande, conserver le point de reprise et laisser la navigation libre. Si l’utilisateur choisit une seconde vidéo, proposer de conserver la session ou de la terminer avant d’en ouvrir une autre. Empêcher les démarrages concurrents.
4. **Transfert.** Le compagnon confirme le média et la TV. Suspendre la lecture locale selon le chapitre 10.1. Si le transfert échoue avant activation, proposer la reprise locale. Ne pas afficher un succès au seul envoi de la commande.
5. **Session distante.** Suspendre les sauvegardes périodiques du lecteur local. Le protocole v1 ne fournit pas de position TV garantie. Conserver le dernier point local fiable, sans le faire avancer avec une horloge. Une future extension de progression distante devra être versionnée et testée séparément.
6. **Retour.** Attendre l’arrêt confirmé avant de proposer la reprise. Une dernière position distante validée prime si elle concerne le même média et la même session. À défaut, indiquer « Dernière position sur cet appareil ». Ne pas relancer le son sans action de l’utilisateur. Restaurer la carte, le focus et les défilements.
7. **Révocation.** Couper la lecture locale, effacer l’état dérivé de la racine et demander l’arrêt de la session associée si elle est encore contrôlable. Si sa fermeture est incertaine, indiquer l’arrêt à effectuer sur le poste. La révocation dans le navigateur ne garantit pas la fermeture immédiate de la source sur le poste.

### 11.3 Scénarios de recette transversaux

| ID | Parcours | Résultat à démontrer |
|---|---|---|
| GUUU-01 | Depuis Galerie, lire un original MP4 à 60 s puis diffuser. Répéter depuis une variante HLS validée du même original | Bonne vidéo sur la TV, un seul son, position locale conservée, aucun téléchargement HLS résiduel après transfert. Au retour, rouvrir l’original en priorité et restaurer les choix encore compatibles |
| GUUU-02 | Pendant la diffusion, naviguer dans un autre dossier contenant une vidéo homonyme puis arrêter depuis le bandeau | Seule la session initiale s’arrête. Le second fichier et sa progression restent intacts |
| GUUU-03 | Arrêter sans télémétrie de la TV, revenir dans la Liste puis reprendre | Le point local vérifié est proposé et identifié comme tel. Aucun temps fictif |
| GUUU-04 | Couper le compagnon pendant une demande puis recevoir un ancien événement après changement de média | État honnête, aucune commande appliquée à la nouvelle lecture |
| GUUU-05 | Désactiver l’enrichissement et le cast, relancer le module, tester sur smartphone | Galerie et lecture locales fonctionnelles. Aucun appel externe ni demande d’écriture de commandes |
| GUUU-06 | Révoquer les accès pendant une diffusion et fermer la fiche | Plus de lecture locale ni d’aperçu. Consigner séparément l’arrêt effectif du poste et le tampon restant à la TV |

## 12. Plan de réalisation et recette unique

| Lot | Livrable attendu | Preuve de sortie |
|---|---|---|
| A | Inventaire et paquet minimum | Installation propre, choix d’une racine et lecture d’un fichier sur Peergos standard |
| B | Bannières, rangées, Liste et retour | Captures ordinateur et mobile, tests de navigation récursive |
| C | Miniatures, mesures, agrégats, lecture et progression | Comparaison avec fichiers témoins connus et tests de reprise |
| D | Import v1/v2, corrections, droits et cache | Tests de migration, conflit, révocation et suppression |
| E | Outil facultatif et cinq connecteurs | Jeux de réponses simulées, puis essais publics autorisés sur titres de démonstration |
| V | D’abord lecture native de référence dès A, puis commandes audio, texte et qualité. Enfin validation progressive de HLS.js | VID-01 à VID-10 et HLS-01 à HLS-07. Livrer la matrice de compatibilité et le comparatif 4K |
| S | Compagnon, adaptateur SLC et commandes GUUU, prototypes dès le lot A | P1 à P3 et T01 à T16 renseignés |
| I | Réunion des trois axes dans le même paquet | GUUU-01 à GUUU-06 avec preuves, appareils et limites |
| F | Distribution et vérification sur une seconde instance propre | Paquet reproductible et rapport unique de compatibilité |

### 12.1 Médiathèque, données et distribution

- [ ] **UI-01** À 320, 390, 768, 1024, 1440 et 1920 px, vérifier que la page n’a aucun débordement horizontal. Une rangée de 30 éléments défile seule. Une carte unique ne déclenche pas de fausse flèche.
- [ ] **UI-02** Déplier deux dossiers, faire défiler chacun différemment, entrer au troisième niveau, revenir. Les deux positions, le focus et les états sont conservés.
- [ ] **UI-03** Vérifier dossier vide, fichiers seuls, mélange, noms longs, accents, rotation mobile et zoom 200 %. Tester tactile, clavier et télécommande si disponible. Déclarer les appareils non testés.
- [ ] **MED-01** Tester vidéo UHD SDR, vidéo HDR confirmée, vidéo verticale, fréquence variable, JPEG orienté, FLAC 24 bits, MP3 variable, média corrompu et codec indisponible. Aucun badge fictif.
- [ ] **MED-02** Dans un dossier de 12 vidéos dont 10 analysées et 8 UHD, vérifier le dénominateur affiché. Remplacer une vidéo, supprimer une autre et vérifier les agrégats parents.
- [ ] **MED-03** Lire, avancer, fermer puis reprendre un média volumineux. Vérifier qu’aucune miniature ne provoque son téléchargement complet.
- [ ] **API-01** Pour chacun des cinq services, tester résultat valide, absence, réponse incomplète, délai dépassé, 429 et cache. Séparer résultats simulés et appels réels. Aucun secret requis.
- [ ] **API-02** Tester homonymes, album réédité et épisode spécial. Une correction verrouillée survit au rafraîchissement. Les crédits et licences restent visibles après import.
- [ ] **PRIV-01** Inspecter le trafic propre au module au lancement, en navigation, en lecture et après import. Zéro appel à un domaine tiers. Vérifier séparément que l’outil local sans consentement ne contacte aucun fournisseur.
- [ ] **PRIV-02** Importer une fiche invalide, une référence hors dossier et un résumé HTML. Aucun accès hors périmètre, aucune exécution, aucune perte de la fiche valide.
- [ ] **PRIV-03** Révoquer une racine pendant une lecture puis rouvrir le module. Aucune fuite par les suggestions, vignettes ou historiques. Vérifier une seconde racine homonyme.
- [ ] **PERF-01** Tester 1 000 puis 10 000 entrées synthétiques. Relever délai du premier affichage, mémoire, nombre de cartes montées, requêtes et octets. Vérifier après dix allers-retours que les ressources sont libérées. Expliquer les limitations de l’hôte.
- [ ] **PKG-01** Installer sans les autres modules GUUU, sans clé, sans outil d’ingestion et sans modification de l’hôte. Vérifier mise à jour depuis une ancienne fiche et conservation des progressions. Refaire sur une autre instance avant de revendiquer la portabilité.

### 12.2 Recette du lecteur natif et de HLS.js

Réaliser les essais directs avant toute activation HLS. Tenir une matrice par navigateur, version, appareil, contexte Peergos, conteneur et codecs. Inclure les navigateurs de bureau ciblés, Chrome sur Android et le client Peergos Android séparément. Évaluer Safari et Firefox sur les plateformes visées. Les résultats d’un navigateur ne valident pas ceux de sa WebView.

| ID | Essai | Preuve exigée |
|---|---|---|
| VID-01 | Fichier original MP4 H.264/AAC et bibliothèque HLS indisponible | Démarrage natif par HTMLVideoElement, aucun import HLS ni requête de manifeste |
| VID-02 | Flux E2EE de plusieurs Go avec sauts | Service Worker Peergos conservé, plages demandées et satisfaites, reprise sans transfert préalable complet |
| VID-03 | Même original 4K dans le Drive et GUUU | Rapport comparatif selon le chapitre 9.7 et absence de régression reproductible |
| VID-04 | Dix ouvertures et fermetures, navigation concurrente dans la galerie | Un seul son, pas de requête résiduelle, mémoire stabilisée et aucun tampon à la taille du fichier |
| VID-05 | Pistes FR et EN avec rôles différents puis navigateur sans audioTracks | Changement audible si validé. Sinon commande indisponible et son initial préservé |
| VID-06 | Sous-titres internes, forcés et sous-titres désactivés | Répliques attendues aux bons instants, y compris après saut, aucun doublon |
| VID-07 | WebVTT externe, SRT valide et invalide, accès refusé | Association contrôlée, accents, synchronisation et nettoyage, erreur isolée sans coupure vidéo |
| VID-08 | Original seul puis deux fichiers de la même édition | Aucun faux choix de qualité. Changement de fichier avec conservation de la pause et du temps |
| VID-09 | Changement de piste ou de source pendant une sauvegarde | Préférences cohérentes et progression conservée malgré un événement tardif |
| VID-10 | Interface à 320 px, clavier, lecteur d’écran, plein écran et échec du panneau | Contrôles accessibles, sous-titres visibles et retour possible aux contrôles HTML natifs |
| HLS-01 | Manifeste VOD simple, MSE disponible ou absent | Tester séparément HLS.js et HLS natif. Attester image, son et accès autorisé aux segments |
| HLS-02 | Manifeste multidébit et variation de bande passante | Vérifier Auto, niveau manuel, niveau effectivement lu et retour à Auto |
| HLS-03 | Groupes audio et sous-titres alternatifs, changement de niveau | Piste réellement entendue, texte visible, préférences réappliquées ou limite signalée |
| HLS-04 | Segment manquant ou échec de chargement de la bibliothèque | Retour à l’original lisible à la position validée, aucune boucle, état de pause conservé |
| HLS-05 | Manifeste hors périmètre, segment interdit, autorisation révoquée | Aucun appel externe, arrêt des accès interdits et aucun repli contournant la révocation |
| HLS-06 | Segments BYTERANGE, flux 4K, retour manuel à l’original puis fermeture | Plages correctes, tampon borné, instance détruite et arrêt des requêtes |
| HLS-07 | HLS seul sans original, manifeste incompatible et codec non pris en charge | Diagnostic exact, absence de choix fictif et contrôle de retour à la galerie |

Pour chaque fonction, exiger un test de compatibilité à l’exécution et un résultat de recette sur le profil ciblé. Une API présente ou un nom de format dans le manifeste ne prouvent pas le fonctionnement. Conserver les fonctions non validées derrière des options désactivées par défaut. Documenter les incompatibilités et les moyens de reproduire chaque essai.

### 12.3 Diffusion et appareils

Pour chaque ligne, consigner **réussi**, **échoué**, **bloqué** ou **non testé**, avec la version, les étapes, le résultat et une preuve expurgée. Un test simulé ne remplace pas un essai sur TV.

| ID | Essai | Résultat requis |
|---|---|---|
| T01 | Installer sur Peergos standard sans compagnon | Lancement et accès au fichier sans changement serveur |
| T02 | Ouvrir un MP4 depuis le Drive puis depuis le lanceur | Sélection correcte et annulation propre |
| T03 | Dossier privé et échange aller-retour | 20 mesures, aucune commande exécutée deux fois |
| T04 | Jeton absent, invalide ou version inconnue | Erreur explicite, aucune divulgation |
| T05 | Deux vidéos homonymes, espaces, accents, caractères spéciaux | Aucune confusion de média |
| T06 | Fichier témoin sur Chromecast | Image, son, arrêt et résultat de la recherche temporelle consignés |
| T07 | Même témoin sur DLNA | Résultats séparés par modèle et protocole |
| T08 | Vidéo volumineuse et sauts de lecture | Mesures du délai, des octets lus, de la RAM et du CPU |
| T09 | Message périmé, répété ou livré dans le désordre | Aucun démarrage involontaire |
| T10 | Arrêt depuis la télécommande, puis nouvelle session | État réconcilié, ancienne commande sans effet |
| T11 | Autre session SLC avant ou pendant le test | Aucune interruption étrangère |
| T12 | Coupure du réseau, fermeture du module, redémarrage du compagnon | Comportement documenté, aucune reprise automatique injustifiée |
| T13 | Révocation des droits, déconnexion du Drive | Mesurer ce qui reste lisible et le signaler |
| T14 | Fin normale, échec et arrêt forcé | Source fermée, temporaires contrôlés, journaux expurgés |
| T15 | Désinstaller le module et désassocier le poste | Fichiers utilisateur, lecteur GUUU et service SLC tiers préservés |
| T16 | Demande depuis Android avec poste actif puis éteint | Statut réel affiché, aucune promesse de cast autonome |

Automatiser au minimum les tests du schéma, de l’expiration, des doublons, des transitions, de la correspondance des fichiers et des plages HTTP. Simuler les réponses SLC à partir d’exemples expurgés. Séparer ces tests de ceux qui requièrent un réseau domestique.

### 12.4 Livrables et décision finale

Fournir le paquet, les sources, les commandes de construction reproductibles, l’outil facultatif, le schéma, les exemples et les notices de licences. Joindre les versions testées, les captures comparées à la maquette, les résultats de chaque test et les limites observées. Distinguer « réussi », « échoué », « non testé » et « bloqué ». Documenter le retour à la version précédente. Ne jamais déclarer une compatibilité universelle sur la seule base de tests simulés.

- [ ] Inventaire de l’existant, versions testées, licence et décisions consignées.
- [ ] Module installable ou modification ciblée du Media Center, manifeste validé.
- [ ] Compagnon séparé et adaptateur SLC avec versions prises en charge.
- [ ] Instructions reproductibles de construction, installation, association, arrêt et désinstallation.
- [ ] Tests automatisés, commandes exactes, rapport des prototypes et tableau T01 à T16 renseigné.
- [ ] Documentation indiquant les données déchiffrées, les traces persistantes et les dépendances réseau.
- [ ] Option de désactivation et retour à la lecture locale sans perte des données.
- [ ] Rapport final distinguant les fonctions vérifiées, les simulations, les incompatibilités et les travaux restants.

**Critère de clôture du cast** — Démontrer sur au moins une télévision réelle la chaîne complète depuis le choix Peergos jusqu’à l’arrêt du bon média, sans modification du serveur ni réduction des protections. Nommer exactement le protocole et les versions validés. Si le matériel manque, terminer les tests indépendants et livrer la procédure de recette en indiquant « validation matérielle en attente ». Si seul le lancement manuel fonctionne, conclure « moteur validé, intégration Peergos non démontrée ».

**Reprise après interruption** — À chaque prototype, mettre à jour un journal court avec la révision, le dernier test réussi, les fichiers modifiés, le blocage éventuel et la prochaine action vérifiable. À la reprise, lire ce journal et contrôler l’état du dépôt avant de poursuivre.

**Clôture du module complet.** Livrer un seul paquet Peergos GUUU, les outils facultatifs dans des dossiers séparés et la matrice des 52 essais. Démontrer le parcours GUUU-01 avec la lecture native de l’original et le cast réel. Fournir séparément les résultats HLS, les langues, les sous-titres et les qualités disponibles par plateforme. Une fonction désactivée pour incompatibilité doit être identifiée explicitement. Signaler toute réalisation partielle et conserver la lecture directe opérationnelle.

### 12.5 Sources complémentaires Peergos et Streaming LAN Cast

- [Peergos — applications personnalisées, isolation, manifeste et API des dossiers](https://book.peergos.org/features/apps.html)
- [Peergos — streaming et déchiffrement côté client](https://book.peergos.org/features/streaming.html)
- [Peergos — capacités des clients par système](https://peergos.org/download)
- [Peergos — exemples d’applications et installation](https://github.com/Peergos/example-apps)
- [Streaming LAN Cast — documentation de la révision étudiée](https://github.com/fabriziosantidev/streaming-lan-cast/blob/8f43b865f1dfe51468ae6578384f1e075c4edb50/README.md)
- [Moteur Python — routes, authentification, flux et état](https://github.com/fabriziosantidev/streaming-lan-cast/blob/8f43b865f1dfe51468ae6578384f1e075c4edb50/helper/streaming-lan-cast-helper.py)
- [Extension — manifeste et permissions](https://github.com/fabriziosantidev/streaming-lan-cast/blob/8f43b865f1dfe51468ae6578384f1e075c4edb50/extension/manifest.json)
- [Licence et mentions obligatoires du projet](https://github.com/fabriziosantidev/streaming-lan-cast/blob/8f43b865f1dfe51468ae6578384f1e075c4edb50/LICENSE)
- [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)

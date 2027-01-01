# BornageFlow

**Du fichier DAT au téléphone sur le terrain, dans une seule fenêtre de QGIS.**

BornageFlow prépare, suit et met à jour les opérations de bornage au Maroc : parcelles, bornes, propriétaires, plan DXF, saisie sur téléphone avec QField, puis livraisons suivantes sans rien perdre.

![QGIS avec les parcelles colorées selon leur statut et la fenêtre BornageFlow](bornage_flow/aide/img/apercu.jpg)

*Données fictives, fournies avec le plugin. Le fond uni remplace ici l'image satellite.*

## Ce qu'il fait pour vous

| | |
|---|---|
| **Importer** | Un DAT devient des parcelles et des bornes, en un clic. Les préfixes (`P774`) sont retirés. |
| **Relier** | Les Excel « légible » et « état juridique » se joignent par numéro. Les doublons sont supprimés. |
| **Voir** | Couleurs par statut, décompte dans la légende, étiquette complète sur chaque parcelle. |
| **Enrichir** | Le plan DXF dit ce que contient chaque parcelle : `1 PUITS + 1 SENTIER`. |
| **Partir sur le terrain** | Un clic crée un ZIP léger pour QField : formulaire dans le bon ordre, recherche par numéro, bilan du jour et du mois, lien Apple Maps. |
| **Tracer** | Chaque changement de statut est daté tout seul, avec l'historique. |
| **Continuer** | La livraison suivante s'ajoute au travail existant. Statuts, observations et téléphones sont conservés. |

## La suite

| Plugin | Rôle |
|---|---|
| [CalageFlow](https://github.com/CliveGIS/calage_flow) | Plan scanné ou PDF → plan géoréférencé |
| **BornageFlow** | DAT → parcelles, bornes, terrain avec QField, suivi |
| [GeoParcelle](https://github.com/CliveGIS/GeoParcelle) | Recherche, contrôle des limites, mappe de repérage, export DAT |

Chaque plugin fonctionne seul.

## Essayer en 5 minutes

1. Installez BornageFlow depuis *Extensions → Installer/Gérer les extensions*.
2. Dans un projet vide, ouvrez le plugin, puis **Aide → Essayer avec un exemple…**
3. Cliquez sur **Importer et convertir**, puis suivez les onglets de gauche à droite.

Installation manuelle : téléchargez `bornage_flow-<version>.zip`, puis *Extensions → Installer depuis un ZIP*.

**Compatibilité :** QGIS 3.10 à 4.x (Qt5 et Qt6), sans dépendance à installer. Coordonnées en Lambert Nord Maroc (EPSG:26191).

## Ce qu'il vous faut

| Fichier | Étape | Structure |
|---|---|---|
| **DAT / TXT** | 1 | Par parcelle : titref, mappe, opération, consistance, nombre de bornes, puis une ligne `Nom X Y` par borne |
| **Excel « légible »** | 2 | Une colonne avec les numéros de parcelles |
| **Excel « état juridique »** | 3, facultatif | `titref`, puis vos colonnes : nom, prénom, téléphone… |
| **DXF** | 5, facultatif | Plan parcellaire |
| **SHP de l'existant** | 7, facultatif | Titres (polygones, champ `titref`) et bornes (points, champ `name`) |
| **Excel des borneurs** | 9, facultatif | Trois colonnes : `titref`, borneur, date de bornage |

La seule règle : le même numéro, le **titref**, dans tous les fichiers.

## Les 9 étapes

| | Étape | Résultat |
|---|---|---|
| 1 | Import DAT | Couches Parcelles et Bornes, ou mise à jour d'un projet existant |
| 2 | Bornage légible | Parcelles à borner, couleurs, avancement par tranche |
| 3 | État juridique | Nom, prénom, téléphone… dans chaque parcelle |
| 4 | Étiquette | Les champs affichés sur la carte |
| 5 | DXF | Plan nettoyé et contenu de chaque parcelle |
| 6 | Détails | Trois couches pour dessiner les découvertes du terrain |
| 7 | Existant et fonds | Titres et bornes des riverains, images satellite Google, Bing et Esri |
| 8 | QField | Projet enregistré et ZIP prêt pour les téléphones |
| 9 | Borneurs | Borneur et date de bornage des parcelles positives et négatives, mis à jour depuis un Excel |

Tout est expliqué dans le **guide d'utilisation** : options, structure des fichiers, téléphone, livraison suivante, problèmes fréquents. Il se lit [en ligne](https://clivegis.github.io/bornage_flow/guide/guide.html), ou sans Internet depuis **Aide → Guide d'utilisation**.

## Contribuer

Vous êtes géomètre ? Une idée ou un problème concret nous aide autant que du code : [ouvrez une discussion](https://github.com/CliveGIS/bornage_flow/issues).

Vous êtes développeur ? Ajouter une étape demande un fichier dans `core/` et un onglet. Le [guide développeur](CONTRIBUTING.md) donne l'architecture, un exemple complet à copier, les tests et la liste des outils que nous aimerions voir naître.

```
bornage_flow/      le plugin
  core/            le métier : un module par sujet, sans fenêtre
  ui/              la fenêtre ; un fichier par onglet dans ui/steps/
  styles/          les styles QGIS (QML), modifiables sans coder
  qfield/          les boutons « N° » et « Bilan » sur téléphone
  aide/            le guide d'utilisation
  exemple/         les données fictives
tests/             le parcours complet, rejoué automatiquement
scripts/           création du ZIP, de la page web et des données d'exemple
docs/              la page web
```

## In English

BornageFlow is a QGIS plugin for land demarcation surveys in Morocco. It turns a DAT file into parcels and boundary points, joins Excel data, reads DXF plans, packages the project for QField, timestamps every status change and merges later deliveries without losing field results. The interface is in French; contributions are welcome in French or English.

## Licence

GNU GPL v2 ou ultérieure, voir [LICENSE](LICENSE). Les fonds de carte appartiennent à Google, Microsoft et Esri, et Apple Maps à Apple : vérifiez leurs conditions d'utilisation.

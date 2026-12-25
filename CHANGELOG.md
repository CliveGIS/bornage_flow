# Changelog

## 1.21.0
- Étape 8 : ZIP allégé. Il contient seulement le projet, ses couches et les boutons de terrain, avec une compression maximale ; les fichiers d'origine (DAT, Excel, DXF, SHP) restent sur l'ordinateur. QField : bouton « Jour » pour le rapport du jour, à copier dans un message. Barre d'avancement : QGIS reste fluide pendant les traitements longs. Code réorganisé : un fichier par étape.

## 1.20.0
- Étape 7 : groupe des titres et bornes existants (SHP) pour consulter les riverains, sur ordinateur et dans QField.

## 1.19.1
- Textes de l'interface raccourcis et unifiés (« titref » partout). Étape 8 : rappel de récupérer d'abord les saisies des téléphones.

## 1.19.0
- Menu « Aide » : guide d'utilisation hors ligne et exemple prêt à essayer. Légende : « RETOUR TERRAIN » n'affiche plus [N/A] quand une étape est relancée.

## 1.18.1
- Étape 2 : la tranche contient le jour (jj/mm/aaaa), date du jour proposée automatiquement.

## 1.18.0
- Traçabilité : le champ « Date Bornage » note automatiquement la date et l'heure de chaque changement de statut (QGIS et QField), avec l'historique.

## 1.17.1
- Étape 3 : une case vide de l'Excel n'efface plus une valeur existante, et le téléphone saisi sur le terrain est conservé.

## 1.17.0
- Livraisons mensuelles : un nouveau DAT met à jour la couche Parcelles en conservant les résultats (copie de sécurité automatique), l'étape 2 garde les parcelles déjà légibles et note la tranche, avancement affiché. Recherche « N° » toujours sur la bonne couche.

## 1.16.4
- Recherche « N° » dans QField : le libellé ne chevauche plus le numéro saisi.

## 1.16.3
- Import DXF : plus d'alerte « Le SCR n'est pas défini ». Décompte de la règle « RETOUR TERRAIN » recalculé.

## 1.16.2
- Un seul bouton Apple Maps : zoom maximal avec marqueur.

## 1.16.1
- Recherche « N° » dans QField : couleurs du thème de QField, modes clair et sombre.

## 1.16.0
- Recherche directe d'une parcelle dans QField : bouton « N° » ajouté automatiquement au projet, titref utilisé comme nom d'affichage.

## 1.15.3
- Bouton Apple Maps « Avec épingle » : épingle affichée au zoom maximal.

## 1.15.2
- Qualité du code : 0 remarque Flake8.

## 1.15.1
- Compatibilité Qt6 / QGIS 4 : corrections signalées par le contrôle du dépôt officiel.

## 1.15.0
- Nouveau statut « Retour Terrain » (valeur « Retour ») dans le formulaire et règle de symbologie « RETOUR TERRAIN » en jaune.

## 1.14.0
- Deux boutons Apple Maps : « Zoom maximal » et « Avec épingle ». Formulaire des Parcelles : Statut, Observation, Téléphone, boutons Apple Maps, titref, puis les autres champs.

## 1.13.1
- Bouton Apple Maps : ouverture directe au zoom maximal.

## 1.13.0
- Bouton « Voir dans Apple Maps » dans les formulaires (Parcelles, Bornes, Détails) : ouvre la position de l'objet, convertie en WGS 84, dans QGIS et QField.

## 1.11.0
- Formulaire des Parcelles réordonné pour la saisie terrain (QGIS et QField) : Statut, Observation, titref, Téléphone, puis les autres champs. Champ Téléphone créé à l'étape 8 s'il manque.

## 1.10.1
- Étape 8 simplifiée : un seul clic enregistre le projet et compresse tout le dossier de travail.

## 1.10.0
- Étape 8 : projet QGIS enregistré dans le dossier du DAT et archive ZIP prête pour QField (chemins relatifs, couches externes copiées, GeoPackage sauvegardés avec les dernières saisies).

## 1.9.1
- Menu Extensions : BornageFlow s'ouvre directement, sans sous-menu. Durcissement sécurité (erreurs non bloquantes journalisées, lecture XML des styles sécurisée).

## 1.9.0
- Étape 7 : fonds de carte (Google, Bing, Esri) et zoom illimité par sur-zoom lissé. Esri limité au zoom natif 17.

## 1.8.4
- Onglets : texte rogné sous QGIS 3.x corrigé.

## 1.8.0
- Étape 7 : groupe BASEMAPS toujours placé en bas de la légende.

## 1.7.1
- Champ fid masqué sur toutes les couches.

## 1.7.0
- Étape 6 : groupe DETAILS_BORNAGE (Polygones, Lignes, Points, champ Name) avec styles personnalisés.

## 1.6.0
- Compatibilité QGIS 3.10 à 4.x (Qt5 et Qt6), Python 3.6 et plus, styles QML normalisés.

## 1.5.0
- Étape 5 DXF et champ Consistance_DXF.

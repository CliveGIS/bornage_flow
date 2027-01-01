# Changelog

## 1.37.1
- QGIS 3.10 et anciennes versions : la question en anglais sur le style « BornageFlow » à remplacer ne s'affiche plus à chaque étape. Guide consultable en ligne.

## 1.37.0
- Étape 5 : un poteau (PE, POTEAU, PYLONE) compte une seule fois, dans la parcelle où se trouve son centre. Si le centre est hors de toute parcelle, il compte dans la parcelle qu'il touche.

## 1.36.0
- Étape 5 : un objet seulement limitrophe, qui dépasse de 20 cm ou moins dans une parcelle, n'y est plus compté. Un objet posé exactement sur la limite reste compté dans une seule parcelle.

## 1.35.0
- Étape 5 : les lignes électriques du même layer (LEBT, LEMT, LEHT) raccordées entre elles dans la parcelle comptent 1, comme un seul réseau. Deux lignes qui se croisent sans raccord comptent 2.

## 1.34.0
- Étape 5 : un ancien tronçon (ligne électrique levée en partie) est retiré quand une ligne plus longue du même layer refait tout son tracé. Deux lignes confondues à l'intérieur d'une parcelle comptent 1, même si elles se séparent plus loin.

## 1.33.0
- Étape 5 : la consistance compte les objets et non plus les lignes du dessin. Un puits (cercle et trait), un poteau PE (carré et diagonales, même en deux tailles) ou un mur double compte 1. Un sentier, un chemin, une piste ou une saguia dessinés par leurs deux bords comptent 1, même si la parcelle ne touche qu'un bord. Les parcelles déjà bornées dont seul le comptage change ne déclenchent pas d'alerte.

## 1.32.0
- Étape 5 : les entités superposées (même layer, même tracé au même endroit, à 5 cm près) sont retirées à l'import et comptées une seule fois à la détection. Le message donne leur nombre par layer. Le layer LIMT est coché d'avance pour la suppression, comme PLLE. Un layer renommé en minuscules ou majuscules (PUIT, puit) ne déclenche plus d'alerte.

## 1.31.1
- Étape 8 : le ZIP porte la date et l'heure de l'export, et cette date s'affiche sous « N° » et « Bilan », pour ne pas rouvrir une ancienne copie sur le téléphone. Bouton « N° » : le pavé numérique s'ouvre toujours, même si un titref contient une lettre.

## 1.31.0
- QField, bouton « N° » : pavé numérique intégré (0 à 9, effacer), identique sur Android et iOS. Le clavier complet du téléphone ne s'ouvre plus quand tous les titref sont des chiffres.

## 1.30.0
- Étape 5 : quand un nouveau DXF change le contenu d'une parcelle déjà positive ou négative, le plugin prévient avant d'écrire, montre la consistance avant et après, et demande s'il faut la garder ou la mettre à jour. Le statut ne change jamais. Les parcelles à vérifier sont sélectionnées sur la carte.

## 1.29.0
- QField : le bouton « Jour » devient « Bilan », avec deux vues, Jour et Mois. Le mois montre les totaux par statut, les jours de terrain, la moyenne et une barre par jour ; toucher une barre ouvre ce jour. Bilan du mois à copier dans un message. Le contenu défile quand le téléphone est couché.

## 1.28.2
- Étape 9 : le message donne le nombre de parcelles positives et négatives de chaque borneur.

## 1.28.1
- Étape 9 : seules les parcelles positives et négatives sont mises à jour. Le message donne le nombre par statut, et la liste des parcelles non concernées (Retour Terrain, Sans Résultat), qui ne sont pas modifiées.

## 1.28.0
- Étape 9 remplacée : un Excel (titref, borneur, date de bornage) met à jour les parcelles existantes, dans les champs Parcelle_Affectee et Date_PV. Numéros absents, dates illisibles et doublons contradictoires sont signalés ; copie de sécurité avant tout remplacement. Le planning automatique (période, jours fériés, partage entre borneurs, Excel) est retiré.

## 1.27.1
- État juridique : une parcelle avec plusieurs téléphones dans la même cellule ne reçoit plus les mêmes numéros en double à chaque mise à jour.

## 1.27.0
- Nouveau mois : quand le DAT change les limites d'une parcelle déjà positive ou négative, le plugin demande s'il faut garder les anciennes limites ou les remplacer.

## 1.26.0
- Nouveau mois : les parcelles déjà positives ou négatives gardent leurs limites et leurs bornes, même si le nouveau DAT les change. Une alerte avant la mise à jour donne la liste des parcelles dont les limites changent, avec l'écart en mètres.

## 1.25.3
- Nouveau mois : quand le DAT change les numéros de bornes, les anciens numéros ne restent plus sur la carte si des parcelles sont absentes du DAT.

## 1.25.2
- Excel de planning : colonnes « Date de sortie terrain » et « Observation » retirées de la feuille Planning.

## 1.25.1
- Étape 9 : quand il y a assez de jours ouvrés, une seule parcelle par jour, borneurs à tour de rôle. Case « Recalculer le planning à venir » plus claire.

## 1.25.0
- Étape 9 : planning de signature des PV. Chaque parcelle positive ou négative reçoit un borneur et une date de bornage (champ Date_PV) sur les jours ouvrés à venir ; un jour = un seul statut, tous les borneurs chaque jour. Date_Bornage s'affiche « Date de sortie terrain ».

## 1.24.0
- Étape 9 : choix de la période (Du / Au) à la place de la livraison, calcul des jours ouvrés, fêtes nationales détectées, ajout ou retrait d'un jour férié. Un Excel par période. Un seul champ ajouté : Parcelle_Affectee (« Parcelle affectée à »). Champ Date_Affectation retiré.

## 1.23.0
- Étape 9 simplifiée : seules les parcelles avec un résultat sont affectées, et chaque jour de terrain est partagé entre tous les borneurs. Feuille « Synthèse » dans l'Excel (période, jours fériés, statuts, borneurs). Programme des parcelles restantes retiré.

## 1.22.0
- Nouvelle étape 9 « Affectation » : partage des dossiers entre borneurs par numéros consécutifs, Excel de validation avec les dates du terrain, programme des parcelles restantes sur les jours ouvrés à venir.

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

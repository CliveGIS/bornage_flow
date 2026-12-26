# -*- coding: utf-8 -*-
CRS = "EPSG:26191"
GROUP = "BornageFlow"
F_TITREF = "titref"
F_STATUT = "Statut_Bornage"
F_OBS = "Observation_Bornage"
F_LEGIBLE = "Bornage_Legible"
F_DXF = "Consistance_DXF"
F_TEL = "Telephone"
F_TRANCHE = "Tranche"
F_DATE = "Date_Bornage"
F_AFFECTEE = "Parcelle_Affectee"
F_PV = "Date_PV"
BACKUP_DIR = "SAUVEGARDES"
DXF_NAME = "DXF"
S_POSITIF = "Positif"
S_NEGATIF = "Négatif"
S_RETOUR = "Retour"
# (description affichée dans le formulaire, valeur enregistrée)
STATUTS = [("Positif", S_POSITIF), ("Négatif", S_NEGATIF), ("Retour Terrain", S_RETOUR),
           ("Sans Résultat", "Sans Résultat")]
DEFAULT_STATUT = "Sans Résultat"
STATUT_COLORS = {S_POSITIF: "#28DC28", S_NEGATIF: "#F01414", S_RETOUR: "#F2E600"}      # rapport du jour (QField)
DETAILS_GROUP = "DETAILS_BORNAGE"
DETAILS_GPKG = "DETAILS_BORNAGE.gpkg"
F_NAME = "Name"
BASEMAPS_GROUP = "BASEMAPS"
EXISTANT_GROUP = "Existant Cadastral"

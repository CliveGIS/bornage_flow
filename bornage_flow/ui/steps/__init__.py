# -*- coding: utf-8 -*-
"""Un fichier par onglet. Pour ajouter une étape : écrire sa classe ici, puis l'ajouter à ALL."""
from .step1_import import ImportStep
from .step2_legible import LegibleStep
from .step3_juridique import JuridiqueStep
from .step4_etiquette import EtiquetteStep
from .step5_dxf import DxfStep
from .step6_details import DetailsStep
from .step7_existant import ExistantStep
from .step8_qfield import QFieldStep
from .step9_borneurs import BorneursStep

ALL = (
    ImportStep,
    LegibleStep,
    JuridiqueStep,
    EtiquetteStep,
    DxfStep,
    DetailsStep,
    ExistantStep,
    QFieldStep,
    BorneursStep,
)

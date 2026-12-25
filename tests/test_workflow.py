# -*- coding: utf-8 -*-
"""Parcours complet sur l'exemple fourni, sans fenêtre QGIS.

Lancer depuis la racine du dépôt, avec le Python de QGIS :
    QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
Sous Windows : « OSGeo4W Shell », puis  python-qgis -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgis.core import NULL, QgsApplication, QgsFeatureRequest, QgsProject  # noqa: E402

APP = QgsApplication([], True)
APP.initQgis()

from bornage_flow.core import (  # noqa: E402
    basemaps, details, dxf, existant, guide, joiner, layers, monthly, progress, qfield, styles, tracking,
)
from bornage_flow.core.dat_parser import DatError, parse_dat, scan_prefixes  # noqa: E402
from bornage_flow.core.tables import list_sheets, read_table  # noqa: E402


def table(path):
    return read_table(path, list_sheets(path)[0])


class Workflow(unittest.TestCase):
    """Les méthodes suivent l'ordre des étapes : unittest les exécute par ordre alphabétique."""

    @classmethod
    def setUpClass(cls):
        QgsProject.instance().clear()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) \
            else tempfile.TemporaryDirectory()
        cls.dat = guide.copy_example(cls.tmp.name)
        cls.m1 = os.path.dirname(cls.dat)
        cls.m2 = os.path.join(os.path.dirname(cls.m1), "mois_2")

    @classmethod
    def tearDownClass(cls):
        QgsProject.instance().clear()

    @property
    def parcelles(self):
        return layers.find_parcelles()[0]

    def row(self, titref):
        return next(self.parcelles.getFeatures(QgsFeatureRequest().setFilterExpression(f"\"titref\" = '{titref}'")))

    def saisir(self, titref, **values):
        lyr = self.parcelles
        lyr.startEditing()
        for name, value in values.items():
            lyr.changeAttributeValue(self.row(titref).id(), lyr.fields().indexOf(name), value)
        self.assertTrue(lyr.commitChanges())

    def test_1_import_dat(self):
        self.assertEqual(scan_prefixes(self.dat), [("P", 24)])
        layers.prepare_project_crs()
        res = layers.export(parse_dat(self.dat, ["P"]), self.m1, "SZ1")
        styles.apply_bornes_style(res.bornes)
        layers.add_to_project(res.parcelles)
        layers.add_to_project(res.bornes, visible=False)
        self.assertEqual((res.n_parcelles, res.n_bornes, res.skipped), (24, 36, []))
        self.assertEqual(self.parcelles.crs().authid(), "EPSG:26191")

    def test_2_legible(self):
        rec = joiner.join_legible(self.parcelles, table(os.path.join(self.m1, "legible_1.xlsx")), 0, True, "28/11/2026")
        tracking.ensure_date_field(self.parcelles)
        styles.apply_parcelles_style(self.parcelles)
        self.assertEqual((rec.merged, rec.only_layer, rec.only_table), (18, 6, 0))
        self.assertEqual(self.parcelles.renderer().type(), "RuleRenderer")

    def test_3_juridique(self):
        rec = joiner.join_etat_juridique(
            self.parcelles, table(os.path.join(self.m1, "etat_juridique_1.xlsx")), 0, [1, 2, 3, 4])
        self.assertEqual((rec.merged, rec.multi), (18, 1))
        self.assertEqual(self.row("2003")["Prénom (F)"], "Omar | Said")

    def test_4_etiquette(self):
        self.assertEqual(styles.apply_parcelles_style(self.parcelles)[:4],
                         ["titref", "Prénom (F)", "Nom (F)", "Nom Plle (F)"])

    def test_5_dxf(self):
        res = dxf.import_lines(os.path.join(self.m1, "plan.dxf"))
        styles.apply_dxf_style(res.layer)
        layers.add_to_project(res.layer, bottom=True)
        self.assertEqual(res.n_ignored, 54)
        self.assertEqual(dxf.delete_layers(res.layer, ["PLLE"]), 40)
        rec = dxf.compute_consistance(self.parcelles, res.layer)
        self.assertGreater(rec.with_dxf, 0)
        self.assertEqual(set(rec.by_layer), {"CLOTURE", "OUED", "PUITS", "SENTIER"})

    def test_6_details(self):
        self.assertTrue(details.setup(self.m1).created)
        self.assertFalse(details.setup(self.m1).created)        # rechargé, jamais écrasé

    def test_7_existant(self):
        folder = os.path.join(os.path.dirname(self.m1), "existant")
        res = existant.setup([os.path.join(folder, n + ".shp") for n in ("titres", "bornes")], self.m1, self.parcelles)
        self.assertEqual((res.counts, res.warnings), ({existant.TITRES: 8, existant.BORNES: 30}, []))
        root = QgsProject.instance().layerTreeRoot()
        names = [n.name() for n in root.children()]
        self.assertEqual(names.index("Existant Cadastral"), names.index("BornageFlow") + 1)
        group = root.findGroup("Existant Cadastral")
        self.assertFalse(group.itemVisibilityChecked())
        self.assertEqual([(n.name(), n.itemVisibilityChecked()) for n in group.findLayers()],
                         [(existant.BORNES, False), (existant.TITRES, True)])
        self.assertEqual([lyr.name() for lyr in layers.find_parcelles()], ["Parcelles"])    # malgré leur titref

    def test_7_fonds(self):
        self.assertEqual(len(basemaps.add_basemaps().added), 3)

    def test_8_qfield(self):
        res = qfield.build(self.m1, "SZ1.qgz")
        with zipfile.ZipFile(res.zip_path) as z:
            names = z.namelist()
        self.assertEqual(names[0], "SZ1.qgz")
        self.assertIn("SZ1.qml", names)                         # recherche « N° »
        self.assertEqual(sorted(names), sorted([                # ZIP léger : ni DAT, ni Excel, ni DXF, ni SHP
            "SZ1.qgz", "SZ1.qml", "SZ1_parcelles.gpkg", "SZ1_bornes.csv", "plan_lignes.gpkg",
            "DETAILS_BORNAGE.gpkg", "EXISTANT_titres.gpkg", "EXISTANT_bornes.gpkg"]))
        self.assertIn("plan.dxf", res.left_out)
        self.assertTrue(res.search_button)
        with open(os.path.join(self.m1, "SZ1.qml"), encoding="utf-8") as fh:
            code = fh.read()
        self.assertNotIn("@CONFIG@", code)
        self.assertIn('"dateField": "Date_Bornage"', code)      # rapport « Jour »

    def test_9_livraison_suivante(self):
        self.saisir("2001", Statut_Bornage="Positif", Observation_Bornage="RAS")
        date_saisie = self.row("2001")["Date_Bornage"]
        self.assertTrue(date_saisie.endswith(" Positif"))
        res = monthly.update(self.parcelles, parse_dat(os.path.join(self.m2, "SZ1_mois2.dat"), ["P"]))
        self.assertEqual((res.n_kept, res.n_added, res.n_absent), (24, 16, 0))
        self.assertTrue(os.path.isfile(res.backup))
        joiner.join_legible(self.parcelles, table(os.path.join(self.m2, "legible_2.xlsx")), 0, True, "24/12/2026")
        joiner.join_etat_juridique(
            self.parcelles, table(os.path.join(self.m2, "etat_juridique_2.xlsx")), 0, [1, 2, 3, 4])
        f = self.row("2001")
        self.assertEqual([f[n] for n in ("Statut_Bornage", "Observation_Bornage", "Date_Bornage", "Tranche")],
                         ["Positif", "RAS", date_saisie, "28/11/2026"])
        self.assertEqual(self.row("2020")["Tranche"], "24/12/2026")
        self.assertIn(self.row("2040")["Bornage_Legible"], (None, NULL))
        total, overall, by_tranche = monthly.progress(self.parcelles)
        self.assertEqual((total, sum(overall.values()), list(by_tranche)), (40, 36, ["28/11/2026", "24/12/2026"]))


class Dat(unittest.TestCase):
    def test_bloc_incomplet(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.dat")
            with open(path, "w") as fh:
                fh.write("P1\nM\nO\nC\n4\nB1 1 2\n")
            with self.assertRaises(DatError):
                parse_dat(path)


class Avancement(unittest.TestCase):
    def test_annonces(self):
        seen = []
        with progress.listening(lambda text, percent: seen.append((text, percent))):
            for part in progress.chunks(range(2500), "Envoi"):
                progress.phase("Envoi")
                self.assertLessEqual(len(part), 1000)
        self.assertEqual({text for text, _percent in seen}, {"Envoi"})
        self.assertEqual(list(progress.track([1, 2], "Sans fenêtre")), [1, 2])      # personne n'écoute


class Aide(unittest.TestCase):
    def test_guide_et_exemple(self):
        self.assertTrue(os.path.isfile(guide.GUIDE))
        with tempfile.TemporaryDirectory() as d:
            first, second = guide.copy_example(d), guide.copy_example(d)
            self.assertNotEqual(first, second)

    def test_fenetre(self):
        from qgis.gui import QgsMapCanvas
        from bornage_flow.ui.main_dialog import BornageFlowDialog

        class Iface(object):
            canvas = QgsMapCanvas()

            def mapCanvas(self):
                return self.canvas

        dlg = BornageFlowDialog(Iface())
        self.assertEqual(dlg.tabs.count(), 8)
        self.assertEqual(len(dlg.help_button.menu().actions()), 2)
        dlg.close()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (Workflow, Dat, Avancement, Aide))


if __name__ == "__main__":
    unittest.main()

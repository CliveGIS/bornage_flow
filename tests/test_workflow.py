# -*- coding: utf-8 -*-
"""Parcours complet sur l'exemple fourni, sans fenêtre QGIS.

Lancer depuis la racine du dépôt, avec le Python de QGIS :
    QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
Sous Windows : « OSGeo4W Shell », puis  python-qgis -m unittest discover -s tests -v
"""
import os
import re
import sys
import tempfile
import unittest
import zipfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgis.core import (  # noqa: E402
    NULL, QgsApplication, QgsFeature, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject,
)

APP = QgsApplication([], True)
APP.initQgis()

from bornage_flow.core import (  # noqa: E402
    basemaps, borneurs, details, dxf, existant, guide, joiner, layers, monthly, progress, qfield, styles, tracking,
)
from bornage_flow.core.dat_parser import DatError, parse_dat, scan_prefixes  # noqa: E402
from bornage_flow.core.tables import Table, list_sheets, read_table  # noqa: E402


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
        rec = dxf.detect(self.parcelles, res.layer)
        self.assertEqual(rec.changes, [])                       # première détection : rien à comparer
        dxf.apply(self.parcelles, rec)
        self.assertGreater(rec.with_dxf, 0)
        self.assertEqual(set(rec.by_layer), {"CLOTURE", "OUED", "PUITS", "SENTIER"})

    def test_5b_dxf_doublons(self):
        """Ancien plan collé sous le nouveau : chaque entité compte une seule fois."""
        def line(wkt):
            return QgsGeometry.fromWkt(f"LINESTRING({wkt})")

        puits = line("0 0, 1 0, 1 1, 0 1, 0 0")
        items = [(puits, "PUITS"), (puits, "PUITS"),
                 (line("1 1, 1 0, 0 0, 0 1, 1 1"), "PUITS"),            # dessiné dans l'autre sens
                 (line("0.02 0, 1.02 0, 1.02 1, 0.02 1, 0.02 0"), "PUITS"),      # décalé de 2 cm
                 (puits, "puits"),                                      # PUITS et puits : même layer
                 (puits, "BASSIN"),                                     # autre layer : gardé
                 (line("0 5, 50 5"), "MUR"), (line("0 5.3, 50 5.3"), "MUR"),     # mur double : deux objets
                 (line("0 5, 25 5, 50 5"), "MUR"),                      # sommet en plus, même tracé
                 (line("0 5, 25 5"), "MUR")]                            # une moitié seulement : gardée
        self.assertEqual(dxf.split_duplicates(items), ([0, 5, 6, 7, 9], {"PUITS": 3, "puits": 1, "MUR": 1}))

        with open(os.path.join(self.m1, "plan.dxf"), encoding="utf-8") as fh:
            head, body, tail = re.match(r"(.*?ENTITIES\n)(.*?)( *0\nENDSEC.*)", fh.read(), re.S).groups()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            res = []
            for n in (1, 2):
                path = os.path.join(folder, f"plan{n}.dxf")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(head + body * n + tail)
                res.append(dxf.import_lines(path))
            self.assertEqual(res[1].n_lines, res[0].n_lines)
            self.assertEqual((res[0].duplicates, sum(res[1].duplicates.values())), ({}, res[0].n_lines))
            values = [dxf.detect(self.parcelles, r.layer).values for r in res]
            self.assertEqual(values[0], values[1])

    def test_5c_dxf_objets(self):
        """Un puits, un poteau ou un sentier compte 1, quel que soit le nombre de traits."""
        def circle(x, y, r):
            return QgsGeometry.fromPolylineXY(QgsGeometry.fromPointXY(QgsPointXY(x, y)).buffer(r, 12).asPolygon()[0])

        def line(wkt):
            return QgsGeometry.fromWkt(f"LINESTRING({wkt})")

        def count(*items):
            return len(set(dxf.group_objects(list(items))))

        well, dash = circle(0, 0, 3), line("-0.4 0, 0.4 0")
        self.assertGreater(well.distance(dash), dxf.SYMBOL_GAP)                 # le trait ne touche pas le cercle
        self.assertEqual(count((well, "PUIT"), (dash, "PUIT")), 1)
        self.assertEqual(count((dash, "puits"), (well, "puits")), 1)            # ordre du dessin sans effet
        self.assertEqual(count((well, "PUIT"), (line("0 0, 9 0"), "PUIT")), 1)  # trait qui sort du cercle
        self.assertEqual(count((well, "PUIT"), (circle(0, 0, 1), "PUIT")), 1)   # deux cercles, même centre
        self.assertEqual(count((well, "PUIT"), (circle(8, 0, 3), "PUIT")), 2)   # deux puits à 2 m l'un de l'autre
        self.assertEqual(count((well, "PUIT"), (dash, "BASSIN")), 2)

        def pole(d):
            return [(line(f"{-d} {-d}, {d} {-d}, {d} {d}, {-d} {d}, {-d} {-d}"), "PE"),
                    (line(f"{-d} {-d}, {d} {d}"), "PE"), (line(f"{-d} {d}, {d} {-d}"), "PE")]

        self.assertEqual(count(*pole(0.36)), 1)
        self.assertEqual(count(*pole(0.36), *pole(0.72)), 1)                    # deux tailles, même endroit

        left, right = line("0 0, 100 0"), line("0 1.5, 100 1.5")
        self.assertEqual(count((left, "SENTIER"), (right, "SENTIER")), 1)
        self.assertEqual(count((left, "SENTIER"), (line("0 1.5, 40 1.5"), "SENTIER"),
                               (line("40 1.5, 100 1.5"), "SENTIER")), 1)        # un bord en deux morceaux
        self.assertEqual(count((left, "SENTIER"), (line("50 -40, 50 40"), "SENTIER")), 2)       # croisement
        self.assertEqual(count((left, "SENTIER"), (line("0 9, 100 9"), "SENTIER")), 2)          # deux sentiers
        self.assertEqual(count((left, "LEBT"), (right, "LEBT")), 2)             # deux lignes électriques

    def test_5d_dxf_troncons(self):
        """Ligne levée en partie, puis complétée : seule la ligne complète compte."""
        def line(wkt, name="LEBT"):
            return QgsGeometry.fromWkt(f"LINESTRING({wkt})"), name

        full, part = line("0 0, 40 0, 100 30"), line("0 0, 40 0")
        self.assertEqual(dxf.old_parts([full, part]), {1})
        self.assertEqual(dxf.old_parts([part, full]), {0})
        self.assertEqual(dxf.old_parts([full, line("0 0, 38 0, 41 1.5")]), {1})             # bout redessiné à côté
        self.assertEqual(dxf.old_parts([full, line("0 0, 40 0", "LEMT")]), set())           # autre layer
        self.assertEqual(dxf.old_parts([full, line("40 0, 40 -30")]), set())                # branche
        self.assertEqual(dxf.old_parts([full, line("0 3, 40 3")]), set())                   # autre ligne, à 3 m

        def count(area, *items):
            items = list(items)
            return dxf.count_objects(QgsGeometry.fromWkt(f"POLYGON(({area}))"), list(range(len(items))), items,
                                     dxf.group_objects(items))["LEBT"]

        # tronc commun jusqu'à x = 40, puis deux lignes différentes
        up, down = line("0 0, 40 0, 100 60"), line("0 0, 40 0, 100 -60")
        self.assertEqual(dxf.old_parts([up, down]), set())
        self.assertEqual(count("10 -9, 30 -9, 30 9, 10 9, 10 -9", up, down), 1)             # tronc commun
        self.assertEqual(count("60 -90, 90 -90, 90 90, 60 90, 60 -90", up, down), 2)        # après la séparation
        self.assertEqual(count("10 -9, 30 -9, 30 9, 10 9, 10 -9", up, line("20 -50, 20 50")), 2)        # croisement
        # réseau : une branche posée sur la ligne compte avec elle, si le raccord est dans la parcelle
        branch = line("20 0.4, 20 50")
        self.assertEqual(count("10 -9, 30 -9, 30 9, 10 9, 10 -9", up, branch), 1)
        others = line("20 -40, 20 0"), line("30 0, 35 -20")
        self.assertEqual(count("0 -9, 38 -9, 38 9, 0 9, 0 -9", up, branch, *others), 1)
        self.assertEqual(count("10 20, 90 20, 90 45, 10 45, 10 20", up, branch), 2)         # raccord hors parcelle

    def test_5e_dxf_limitrophe(self):
        """Un bâtiment posé sur la limite ne compte que dans la parcelle où il se trouve."""
        def shape(x1, y1, x2, y2, kind="LINESTRING({})"):
            return QgsGeometry.fromWkt(kind.format(f"{x1} {y1}, {x2} {y1}, {x2} {y2}, {x1} {y2}, {x1} {y1}"))

        areas = {1: shape(0, 0, 50, 50, "POLYGON(({}))"), 2: shape(50, 0, 100, 50, "POLYGON(({}))")}

        def inside(geom):
            items = [(geom, "RDC")]
            touching = {fid: [0] if geom.intersects(area) else [] for fid, area in areas.items()}
            return [fid for fid, found in dxf._objects_inside(touching, areas, items, {0: 0}).items() if found]

        self.assertEqual(inside(shape(38, 10, 50, 20)), [1])                    # mur commun, à 0 cm
        self.assertEqual(inside(shape(38, 10, 50.1, 20)), [1])                  # dépasse de 10 cm
        self.assertEqual(inside(shape(38, 10, 51, 20)), [1, 2])                 # vrai chevauchement
        self.assertEqual(inside(QgsGeometry.fromWkt("LINESTRING(49.95 5, 49.95 45)")), [1])     # mur sur la limite
        self.assertEqual(inside(QgsGeometry.fromWkt("LINESTRING(100.05 5, 99.95 6, 140 6)")), [])       # objet dehors
        thin = QgsGeometry.fromWkt("POLYGON((0 0, 0.3 0, 0.3 50, 0 50, 0 0))")
        self.assertTrue(dxf._inner(thin).equals(thin))

    def test_5f_dxf_poteaux(self):
        """Un poteau compte dans la parcelle de son centre, une seule fois."""
        areas = {n: QgsGeometry.fromWkt(f"POLYGON(({x} 0, {x + 50} 0, {x + 50} 50, {x} 50, {x} 0))")
                 for n, x in ((1, 0), (2, 50))}

        def place(x, name="PE"):
            square = QgsGeometry.fromWkt(f"LINESTRING({x - 0.7} 9.3, {x + 0.7} 9.3, {x + 0.7} 10.7, {x - 0.7} 10.7, "
                                         f"{x - 0.7} 9.3)")
            args = {n: [0] if square.intersects(a) else [] for n, a in areas.items()}, areas, [(square, name)], {0: 0}
            return [n for n, found in dxf._place_poles(dxf._objects_inside(*args), *args).items() if found]

        self.assertEqual((place(49.7), place(50.3)), ([1], [2]))        # à cheval : le centre décide
        self.assertEqual(place(49.7, "PUIT"), [1, 2])                   # un puits a sa vraie taille
        self.assertEqual(place(100.4), [2])                             # centre hors parcelle, au bord : gardé
        self.assertEqual(place(100.65), [])                             # à peine en contact : limitrophe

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
        self.assertIn('"dateField": "Date_Bornage"', code)      # bouton « Bilan »
        self.assertIn("bornageFlowKeypad", code)
        self.assertRegex(os.path.basename(res.zip_path), r"^SZ1_QField_\d{4}-\d\d-\d\d_\d\dh\d\d\.zip$")
        for name in ("SZ1_QField.zip", os.path.basename(res.zip_path)):     # ancien et nouveau noms : jamais inclus
            open(os.path.join(self.m1, name), "ab").close()
        self.assertFalse([n for n in qfield.folder_files(self.m1) if n.endswith(".zip")])

    def test_9a_livraison_suivante(self):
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

    def test_9c_limites_changees(self):
        """2001 est positive : limites gardées. 2012 est sans résultat : elle suit le DAT."""
        before = {t: self.row(t).geometry().asWkt() for t in ("2001", "2012")}
        result = parse_dat(os.path.join(self.m2, "SZ1_mois2.dat"), ["P"])
        for p in result.parcelles:
            for b in p.bornes:
                b.name = "N" + b.name
            if p.titref in before:
                b = p.bornes[0]
                b.x, b.xs = b.x + 3, f"{b.x + 3:.2f}"
        plan = monthly.make_plan(self.parcelles, result)                          # alerte avant la mise à jour
        res = monthly.update(self.parcelles, result)
        for changes in (plan.changes, res.changes):
            self.assertEqual([(c.titref, c.done, round(c.gap, 2)) for c in changes],
                             [("2001", True, 3.0), ("2012", False, 3.0)])
        self.assertEqual(self.row("2001").geometry().asWkt(), before["2001"])
        self.assertNotEqual(self.row("2012").geometry().asWkt(), before["2012"])
        self.assertEqual(self.row("2001")["Statut_Bornage"], "Positif")
        spots = {monthly._spot(x, y): name for name, x, y in layers.read_bornes(monthly._bornes_path(
            qfield.layer_file(self.parcelles)))}
        corners = [spots.get(s) for s in monthly._spots(self.row("2001").geometry())]
        self.assertNotIn(None, corners)                                           # chaque coin garde sa borne
        self.assertEqual(sum(n.startswith("B") for n in corners), 1)  # seul le coin déplacé
        monthly.update(self.parcelles, result, keep_limits=False)                 # l'utilisateur accepte les nouvelles
        self.assertNotEqual(self.row("2001").geometry().asWkt(), before["2001"])
        self.assertEqual(self.row("2001")["Statut_Bornage"], "Positif")
        names = [r[0] for r in layers.read_bornes(monthly._bornes_path(qfield.layer_file(self.parcelles)))]
        self.assertFalse([n for n in names if n.startswith("B")])

    def test_9b_borneurs(self):
        def update(*rows):
            return borneurs.update(self.parcelles, Table(["titref", "Borneur", "Date"], list(rows)), 0, 1, 2)

        self.saisir("2002", Statut_Bornage="Négatif", Observation_Bornage="Absent")
        self.saisir("2003", Statut_Bornage="Retour")
        for n in (2004, 2005, 2018, 2019):
            self.saisir(str(n), Statut_Bornage="Positif")
        names = [f.name() for f in self.parcelles.fields()]
        before = {f["titref"]: [f[n] for n in names] for f in self.parcelles.getFeatures()}
        with self.assertRaises(layers.LayerError):                                # mauvais fichier : rien n'est touché
            update(["9999", "Ahmed", "01/12/2026"])
        self.assertEqual([f.name() for f in self.parcelles.fields()], names)

        excel = table(os.path.join(self.m1, "borneurs_1.xlsx"))
        self.assertEqual((borneurs.guess_borneur(excel.fields), borneurs.guess_date(excel.fields)), (1, 2))
        res = borneurs.update(self.parcelles, excel, 0, 1, 2)
        self.assertEqual((res.updated, res.same, res.replaced, res.missing, res.backup), (5, 0, 0, [], ""))
        self.assertEqual(res.shares, [("Ahmed", {"Positif": 1, "Négatif": 1}), ("Said", {"Positif": 3})])
        self.assertEqual(dict(res.by_statut), {"Positif": 4, "Négatif": 1})
        self.assertEqual({s: len(keys) for s, keys in res.skipped.items()}, {"Retour": 1, "Sans Résultat": 12})
        self.assertEqual(self.pv("2003", "2010"), [("", "")] * 2)                 # non concernées : jamais modifiées
        self.assertEqual(self.pv("2001", "2004", "2018", "2019"), [
            ("Ahmed", "14/12/2026"), ("Said", "14/12/2026"), ("Said", "16/12/2026"), ("", "")])
        self.assertEqual({f["titref"]: [f[n] for n in names] for f in self.parcelles.getFeatures()}, before)
        self.assertEqual(borneurs.update(self.parcelles, excel, 0, 1, 2).updated, 0)      # rejouable

        res = update(["2001", "Omar", ""], ["2002", "", "2026/12/20 00:00:00"], ["2003", "Omar", "32/12/2026"],
                     ["2018", "Omar", "32/12/2026"],
                     ["2004", "Omar", "20/12/2026"], ["2004", "Said", "20/12/2026"], ["2005.0", "", ""],
                     ["2019", "Omar", "21-12-26"], ["9999", "Omar", "21/12/2026"])
        self.assertEqual((res.updated, res.replaced, res.empty), (3, 2, ["2005"]))
        self.assertEqual(res.skipped, {"Retour": ["2003"]})
        self.assertEqual((res.missing, res.conflicts, res.bad_dates), (["9999"], ["2004"], [("2018", "32/12/2026")]))
        self.assertTrue(os.path.isfile(res.backup))
        self.assertEqual(self.pv("2001", "2002", "2003", "2004", "2005", "2019"), [
            ("Omar", "14/12/2026"), ("Ahmed", "20/12/2026"), ("", ""), ("Said", "14/12/2026"),
            ("Said", "14/12/2026"), ("Omar", "21/12/2026")])
        with self.assertRaises(layers.LayerError):
            borneurs.update(self.parcelles, excel, 0, 1, -1)
        with self.assertRaises(layers.LayerError):
            borneurs.update(self.parcelles, excel, 0, 1, 1)

    def test_9d_dxf_change(self):
        """Nouveau plan : un puits de plus dans 2001 (positive) et dans 2010 (sans résultat)."""
        plan = QgsProject.instance().mapLayersByName("DXF")[0]
        before = {t: layers.getter(self.parcelles, "Consistance_DXF")(self.row(t)) for t in ("2001", "2010")}
        # les nouvelles parcelles du mois 2, sans résultat, ne donnent pas d'alerte
        self.assertEqual(dxf.detect(self.parcelles, plan).changes, [])
        added = []
        self.assertTrue(dxf.repeats_parcels("limt") and not dxf.repeats_parcels("PUITS"))
        for t in ("2001", "2010"):
            x, y = self.row(t).geometry().centroid().asPoint()
            f = QgsFeature(plan.fields())
            f["Layer"] = "FORAGE"
            f.setGeometry(QgsGeometry.fromWkt(f"MULTILINESTRING(({x} {y}, {x + 1} {y + 1}))"))
            added.append(f)
        self.assertTrue(plan.dataProvider().addFeatures(added)[0])

        def values():
            return [layers.getter(self.parcelles, "Consistance_DXF")(self.row(t)) for t in ("2001", "2010")]

        rec = dxf.detect(self.parcelles, plan)
        self.assertEqual([(c.titref, c.statut, c.old) for c in rec.changes], [("2001", "Positif", before["2001"])])
        self.assertIn("1 FORAGE", rec.changes[0].new)
        self.assertEqual(values(), list(before.values()))       # detect() n'écrit rien
        dxf.apply(self.parcelles, rec, keep=True)
        self.assertEqual((values()[0], rec.backup), (before["2001"], ""))
        self.assertIn("1 FORAGE", values()[1])
        rec = dxf.detect(self.parcelles, plan)                  # toujours différente : l'alerte revient
        self.assertEqual(len(rec.changes), 1)
        dxf.apply(self.parcelles, rec)
        self.assertIn("1 FORAGE", values()[0])
        self.assertTrue(os.path.isfile(rec.backup))
        self.assertEqual(self.row("2001")["Statut_Bornage"], "Positif")
        self.assertEqual(dxf.detect(self.parcelles, plan).changes, [])

    def pv(self, *titrefs):
        rows = [self.row(t) for t in titrefs]
        return [tuple("" if r[n] in (None, NULL) else r[n] for n in ("Parcelle_Affectee", "Date_PV")) for r in rows]


class Outils(unittest.TestCase):
    def test_telephones_multiples(self):
        """Une cellule Excel avec plusieurs numéros, déjà dans la couche, n'est pas ajoutée une seconde fois."""
        merge = joiner.merge_phones
        self.assertEqual(merge(["0611111111", "0722222222"], ["611111111 | 0722222222"]), ["0611111111", "0722222222"])
        self.assertEqual(merge(["0611111111"], ["0722222222 | 0633333333"]), ["0611111111", "0722222222", "0633333333"])

    def test_bornes_renumerotees(self):
        old = [("B1", "0", "0"), ("B2", "10", "0"), ("B3", "20", "0"), ("B9", "99", "0")]
        new = [("333", "0.00", "0.00"), ("334", "10.00", "0")]
        absent = [QgsGeometry.fromWkt("POLYGON((10 0, 20 0, 20 5, 10 0))")]
        self.assertEqual(monthly._kept_bornes(old, new, absent), [("B3", "20", "0")])

    def test_dates_excel(self):
        for text in ("05/12/2026", "5/12/26", "05.12.2026", "5-12-2026", "2026-12-05", "2026/12/05",
                     "2026/12/05 00:00:00", "46361"):
            self.assertEqual(borneurs.parse_day(text), date(2026, 12, 5), text)
        for text in ("", "12/25/2026", "05/12/0206", "décembre", "2026", "46361.5"):
            with self.assertRaises(ValueError, msg=text):
                borneurs.parse_day(text)

    def test_colonnes_proposees(self):
        fields = ["titref", "date Naissance", "Statut Bornage", "Date de sortie terrain", "Date Bornage", "Nom borneur"]
        self.assertEqual((borneurs.guess_borneur(fields), borneurs.guess_date(fields)), (5, 4))
        fields = ["Numéro de parcelle", "Statut de bornage", "Parcelle affectée à", "Date de bornage (PV)"]
        self.assertEqual((borneurs.guess_borneur(fields), borneurs.guess_date(fields)), (2, 3))
        self.assertEqual((borneurs.guess_borneur(["A"]), borneurs.guess_date(["A"])), (-1, -1))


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
        self.assertEqual(dlg.tabs.count(), 9)
        self.assertEqual(len(dlg.help_button.menu().actions()), 2)
        dlg.close()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (Workflow, Outils, Dat, Avancement, Aide))


if __name__ == "__main__":
    unittest.main()

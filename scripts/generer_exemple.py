#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Régénère bornage_flow/exemple : données FICTIVES pour essayer le plugin (nécessite openpyxl).

Usage : python3 scripts/generer_exemple.py
"""
import math
import os
import random

from openpyxl import Workbook
from openpyxl.styles import Font

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bornage_flow", "exemple")
COLS, ROWS, FIRST = 8, 5, 2001
X0, Y0, W, H = 500200.0, 349700.0, 92.0, 118.0
NOMS = ["ALAMI", "BENNANI", "CHRAIBI", "DOUKKALI", "EL FASSI", "FILALI", "GUESSOUS", "HAJJI", "IDRISSI", "JABRI"]
PRENOMS = ["Ahmed", "Fatima", "Hassan", "Khadija", "Mohamed", "Naima", "Omar", "Rachida", "Said", "Zineb"]
LIEUX = ["Ain Zitoun", "Bled Lkbir", "Dhar Lhajra", "Feddan Jnane", "Hait Lwad"]
HEADERS = ["titref", "Nom (F)", "Prénom (F)", "Nom Plle (F)", "Tele"]


def nodes(rnd):
    """Sommets partagés par les parcelles voisines : une borne = un point unique."""
    out, n = {}, 1
    for r in range(ROWS + 1):
        for c in range(COLS + 1):
            x = X0 + c * W + rnd.uniform(-13, 13) + r * 9
            y = Y0 - r * H + rnd.uniform(-15, 15) + 22 * math.sin(c / 2.3)
            out[r, c] = (f"B{n}", round(x, 2), round(y, 2))
            n += 1
    return out


def corners(pts, i):
    r, c = divmod(i, COLS)
    return [pts[r, c], pts[r, c + 1], pts[r + 1, c + 1], pts[r + 1, c]]


def write_dat(path, pts, count):
    with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
        for i in range(count):
            ring = corners(pts, i)
            fh.write(f"P{FIRST + i}\nMappe 12\nOpération 1\nTerrain de culture\n{len(ring)}\n")
            fh.writelines(f"{n} {x:.2f} {y:.2f}\n" for n, x, y in ring)


def write_xlsx(path, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Feuil1"
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        ws.append(r)
    for letter in "ABCDE"[:len(headers)]:
        ws.column_dimensions[letter].width = 18
    wb.save(path)


def owners(rnd, count):
    """État juridique : une ligne par requérant ; la parcelle 2003 a deux frères (deux lignes)."""
    rows = []
    for i in range(count):
        lieu, nom = rnd.choice(LIEUX), rnd.choice(NOMS)
        rows.append([FIRST + i, nom, rnd.choice(PRENOMS), lieu, f"06000{FIRST + i:05d}" if i % 4 else None])
        if i == 2:
            rows[-1][2] = "Omar"
            rows.append([FIRST + i, nom, "Said", lieu, rows[-1][4]])
    return rows


def dxf(path, pts, rnd):
    out = ["0", "SECTION", "2", "ENTITIES"]

    def line(layer, coords, closed=False):
        out.extend(["0", "POLYLINE", "8", layer, "66", "1", "70", "1" if closed else "0"])
        for x, y in coords:
            out.extend(["0", "VERTEX", "8", layer, "10", f"{x:.2f}", "20", f"{y:.2f}"])
        out.extend(["0", "SEQEND"])

    for i in range(COLS * ROWS):
        line("PLLE", [(x, y) for _n, x, y in corners(pts, i)], True)
    xmax, ymin = X0 + COLS * W, Y0 - ROWS * H
    for k in range(2):
        y = Y0 - 170 - k * 235
        line("SENTIER", [(X0 - 40 + t * 85, y + 24 * math.sin(t / 1.6 + k)) for t in range(11)])
    line("OUED", [(X0 + 250 + 34 * math.sin(t / 1.4) + t * 26, Y0 + 40 - t * 62) for t in range(11)])
    for _ in range(9):
        x, y = rnd.uniform(X0 + 30, xmax), rnd.uniform(ymin + 40, Y0 - 30)
        line("PUITS", [(x + 4 * math.cos(a * math.pi / 4), y + 4 * math.sin(a * math.pi / 4)) for a in range(8)], True)
    for _ in range(6):
        x, y = rnd.uniform(X0 + 40, xmax - 40), rnd.uniform(ymin + 60, Y0 - 60)
        line("CLOTURE", [(x, y), (x + 38, y + 6), (x + 42, y - 30)])
    for _n, x, y in pts.values():
        out.extend(["0", "POINT", "8", "BORNES", "10", f"{x:.2f}", "20", f"{y:.2f}"])
    out.extend(["0", "ENDSEC", "0", "EOF"])
    with open(path, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("\n".join(out) + "\n")


def main():
    rnd = random.Random(12)
    pts = nodes(rnd)
    m1, m2 = (os.path.join(OUT, d) for d in ("mois_1", "mois_2"))
    for d in (m1, m2):
        os.makedirs(d, exist_ok=True)
    rows = owners(rnd, COLS * ROWS)
    write_dat(os.path.join(m1, "SZ1.dat"), pts, 24)
    write_dat(os.path.join(m2, "SZ1_mois2.dat"), pts, 40)
    write_xlsx(os.path.join(m1, "legible_1.xlsx"), ["titref"], [[FIRST + i] for i in range(18)])
    write_xlsx(os.path.join(m2, "legible_2.xlsx"), ["titref"], [[FIRST + i] for i in range(18, 36)])
    write_xlsx(os.path.join(m1, "etat_juridique_1.xlsx"), HEADERS, [r for r in rows if r[0] < FIRST + 18])
    write_xlsx(os.path.join(m2, "etat_juridique_2.xlsx"), HEADERS, [r for r in rows if r[0] < FIRST + 36])
    dxf(os.path.join(m1, "plan.dxf"), pts, rnd)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Lance tous les tests : python3 tests/lancer.py

Le résultat est rendu dès la fin des tests, sans attendre la fermeture de QGIS. Hors de son application, QGIS 3 peut
planter en se fermant, même sans extension, et ferait passer des tests réussis pour un échec.
"""
import os
import sys
import unittest

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(os.path.dirname(os.path.abspath(__file__)))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if result.wasSuccessful() and result.testsRun else 1)

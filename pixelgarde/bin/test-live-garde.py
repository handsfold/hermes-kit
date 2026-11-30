#!/usr/bin/env python3
"""Pendant une session live (port 8726), lecture_auto ne lance rien."""
import importlib.machinery, importlib.util, os, socket, unittest
R = os.path.dirname(os.path.abspath(__file__))
l = importlib.machinery.SourceFileLoader("garde", os.path.join(R, "pixel-garde"))
g = importlib.util.module_from_spec(importlib.util.spec_from_loader("garde", l)); l.exec_module(g)

class T(unittest.TestCase):
    def test_connexion_etablie_detectee(self):
        srv = socket.socket(); srv.bind(("127.0.0.1", 8726)) if not g.session_live_active() else self.skipTest("session reelle ouverte")
        srv.listen(1); self.assertFalse(g.session_live_active())
        c = socket.create_connection(("127.0.0.1", 8726)); a, _ = srv.accept()
        self.assertTrue(g.session_live_active())
        c.close(); a.close(); srv.close()

    def test_lecture_auto_muette(self):
        appels = []
        g.executer = lambda *a, **k: appels.append(a)
        g.session_live_active = lambda: True
        g.qg_lecture.lire = lambda: {"etat": "LIBRE"}
        g.STOP = "/nonexistent"
        g.lecture_auto("x"); self.assertEqual(appels, [])

if __name__ == "__main__": unittest.main()

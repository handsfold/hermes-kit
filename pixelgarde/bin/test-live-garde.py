#!/usr/bin/env python3
"""Pendant une session live (port 8726), lecture_auto ne lance rien."""
import importlib.machinery, importlib.util, json, os, socket, sys, tempfile, unittest
R = os.path.dirname(os.path.abspath(__file__))
l = importlib.machinery.SourceFileLoader("garde", os.path.join(R, "pixel-garde"))
g = importlib.util.module_from_spec(importlib.util.spec_from_loader("garde", l)); l.exec_module(g)
EXECUTER = g.executer  # un autre test remplace g.executer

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

    def test_menu_cerveau_dit_la_version(self):
        for modele, nom in g.STANDARDS:
            famille, maj, mineur = modele.split("-")[1:4]
            self.assertTrue(nom.lower().startswith("{} {}.{}".format(famille, maj, mineur)), nom)
            self.assertLessEqual(len(nom), 22)

    def test_navigation_cerveau(self):
        with tempfile.TemporaryDirectory() as d:
            g.VUE = os.path.join(d, "vue"); g.CREEPER_REGLAGES = os.path.join(d, "r.json")
            open(g.CREEPER_REGLAGES, "w").write('{"fournisseur": "openai", "voix": "eve"}')
            g.peindre = g.marquer_vu = lambda *a, **k: None
            for ident, vue in (("voixstandard", "cerveau"), ("voixcreeper", "creeper"), ("stdlive1", "creeper"),
                               ("stdfermer", "cerveau"), ("voixdictee", "standard"), ("stdfermer", "cerveau"),
                               ("stdfermer", "reglages")):
                EXECUTER("x", ident); self.assertEqual(g.vue_courante(), vue, ident)
            self.assertEqual(json.load(open(g.CREEPER_REGLAGES)), {"fournisseur": "tiers", "voix": "eve", "modele": "deepseek-v4.1-flash-abliterated-fast"})
            self.assertIn("stdlive1:Sinfano DeepSeek 4.1~en cours", g.menu_creeper())
            self.assertEqual(g.menu_standard(), ["stdlive1:Sinfano DeepSeek 4.1~en cours", "stdlive2:Sinfano GLM 5.3", "stdfermer:Retour"])
            self.assertIn("voixdictee:Dictée~Sinfano", g.menu_cerveau())
            # La dictee (qg-standard, qg-conseil) suit le direct, et revient a Claude avec GPT.
            sys.path.insert(0, os.path.join(R, "../qg")); import sinfano
            sinfano.REGLAGES = g.CREEPER_REGLAGES
            for i, attendu in ((1, "deepseek-v4.1-flash-abliterated-fast"), (2, "glm-5.3-flash-abliterated"), (0, "claude-x")):
                g.choisir_creeper(i); self.assertEqual(sinfano.accorder("claude-x"), attendu)
            self.assertEqual(sinfano.accorder("tiers-glm"), "tiers-glm")  # GPT Live : la fiche du mode garde son modele
            g.choisir_creeper(1); self.assertEqual(sinfano.accorder("tiers-glm"), "deepseek-v4.1-flash-abliterated-fast"); g.choisir_creeper(0)
            self.assertIn("std0:Opus 5.6 bas", "|".join(g.menu_standard()))

if __name__ == "__main__": unittest.main()

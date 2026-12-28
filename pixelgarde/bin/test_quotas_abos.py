"""python3 -m unittest bin/pixel/test_quotas_abos.py"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import quotas_abos as q

J, RAZ = 86400, 10_000_200


class Quotas(unittest.TestCase):
    def vue(self, pct, reste_j, **k):
        t = RAZ - int(reste_j * J)
        c = {"points": [[t, pct]], "raz": RAZ, "t": t, "h5": 4, "h5_raz": None, **k}
        return q.vue(t, {"claude-moi": c})["comptes"][2]

    def test_projection(self):
        c = self.vue(30, 4)             # 10 % par jour pendant 3 jours
        self.assertEqual((c["fin"], c["plein"], c["par_jour"]), (70, None, 17.5))

    def test_depassement_date(self):
        c = self.vue(60, 4)             # 20 % par jour : plein dans 2 jours
        self.assertEqual((c["fin"], c["plein"]), (140, RAZ - 2 * J))

    def test_debut_de_semaine_sans_estimation(self):
        self.assertIsNone(self.vue(1, 6.9)["fin"])

    def test_quota_epuise(self):
        c = self.vue(100, 2)
        self.assertEqual((c["par_jour"], c["plein"]), (0, None))

    def test_semaine_finie_et_5h_perimees(self):
        c = {"points": [[RAZ - J, 80]], "raz": RAZ, "t": RAZ - J, "h5": 50, "h5_raz": None}
        o = q.vue(RAZ + 1, {"claude-moi": c})["comptes"][2]
        self.assertEqual((o["pct"], o["h5"], o["courbe"]), (0, 0, []))

    def test_compte_jamais_mesure(self):
        self.assertNotIn("pct", q.vue(RAZ, {})["comptes"][0])

    def test_nouvelle_semaine_et_palier(self):
        c, m = {}, {"raz": 1, "h5": None, "h5_raz": None}
        for t, p in ((1, 5), (2, 5), (3, 5), (3, 5), (4, 6)):
            q.ajouter(c, {**m, "t": t, "pct": p})
        self.assertEqual(c["points"], [[1, 5], [3, 5], [4, 6]])
        q.ajouter(c, {**m, "raz": 2, "t": 5, "pct": 0})
        self.assertEqual(c["points"], [[5, 0]])

    def test_amorce_ne_melange_pas_les_comptes(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "h"
            f.write_text("\n".join(json.dumps(x) for x in (
                {"t": 1, "p7": 9, "r7": "2026-12-28T12:00:00.2+00:00"},
                {"t": 2, "p7": 70, "r7": "2026-12-31T16:00:00+00:00"})) + "\nabîmé\n")
            avant, q.HISTO = q.HISTO, f
            try:
                self.assertEqual(q.amorcer(q._ts("2026-12-28T12:00:00+00:00")), [[1, 9]])
            finally:
                q.HISTO = avant


if __name__ == "__main__":
    unittest.main()

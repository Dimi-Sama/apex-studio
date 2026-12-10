import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apex_studio.core import catalogue, steam
from tests.unit import fixtures


class SteamDiscovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        patcher = mock.patch.object(steam, "default_roots", lambda: [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_vdf_and_secondary_libraries(self):
        main, other = self.root / "main", self.root / "other"
        (other / "steamapps").mkdir(parents=True)
        (main / "steamapps").mkdir(parents=True)
        (main / "steamapps" / "libraryfolders.vdf").write_text(
            f'"libraryfolders" {{ "0" {{ "path" "{main}" }} "1" {{ "path" "{other}" }} }}')
        self.assertEqual({p.name for p in steam.libraries([str(main)])}, {"main", "other"})
        self.assertEqual(steam.libraries([str(main / "steamapps" / "common")])[0], main)

    def test_states(self):
        self.assertEqual(steam.detect("AC", [str(self.root)]).state, "NOT_DETECTED")
        game = fixtures.steam_library(self.root, "244210", "assettocorsa", cars="content/cars")
        status = steam.detect("AC", [str(self.root)])
        self.assertEqual(status.state, "PARTIAL")
        (game / "content/cars/one").mkdir()
        self.assertEqual(steam.detect("AC", [str(self.root)]).state, "SUPPORTED")
        self.assertEqual(steam.detect("AC", [str(self.root)], validated=True).state, "VALIDATED")

    def test_installing_is_not_supported(self):
        fixtures.steam_library(self.root, "2483190", "ForzaHorizon6", flags=1026)
        (self.root / "steamapps/downloading/2483190").mkdir(parents=True)
        self.assertEqual(steam.detect("FH6", [str(self.root)]).state, "INSTALLING")

    def test_manual_location(self):
        game = fixtures.steam_library(self.root, "244210", "assettocorsa", cars="content/cars")
        self.assertEqual(steam.locate_manual("AC", game / "content/cars"), str(game))
        self.assertEqual(steam.locate_manual("AC", self.root / "nowhere"), "")


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cars = Path(self.tmp.name) / "cars"
        fixtures.ac_car_folder(self.cars, "ks_test")
        fixtures.ac_car_folder(self.cars, "drift_mod", name="Slider", brand="Modco", year=2010)
        self.cache = catalogue.load(Path(self.tmp.name) / "missing.json")

    def scan(self):
        return list(catalogue.scan(self.cache, "AC", self.cars))

    def test_scan_query_and_filters(self):
        self.assertEqual(self.scan()[-1], (2, 2))
        entry = catalogue.query(self.cache, "AC", "roadster")[0]
        self.assertEqual((entry["brand"], entry["year"], entry["skins"]), ("Testa", 1999, ["blue", "red"]))
        self.assertEqual([e["id"] for e in catalogue.query(self.cache, "AC", kind="MOD")], ["drift_mod"])
        self.assertEqual(len(catalogue.query(self.cache, "AC", year_from=2000)), 1)
        catalogue.toggle_favorite(self.cache, "AC", "ks_test")
        self.assertEqual(catalogue.query(self.cache, "AC", kind="FAVORITE")[0]["id"], "ks_test")
        catalogue.add_recent(self.cache, "AC", "drift_mod")
        self.assertEqual(catalogue.query(self.cache, "AC", kind="RECENT")[0]["id"], "drift_mod")

    def test_cache_reuse_and_invalidation(self):
        self.scan()
        self.scan()
        self.assertEqual(self.cache["games"]["AC"]["reused"], 2)
        (self.cars / "ks_test/ui/ui_car.json").write_text('{"name": "Testa Renamed", "brand": "Testa"}')
        self.scan()
        self.assertEqual(self.cache["games"]["AC"]["reused"], 1)
        self.assertEqual(catalogue.query(self.cache, "AC", "renamed")[0]["id"], "ks_test")

    def test_cancelled_scan_keeps_previous_list(self):
        self.scan()
        fixtures.ac_car_folder(self.cars, "later")
        next(catalogue.scan(self.cache, "AC", self.cars))
        self.assertEqual(len(self.cache["games"]["AC"]["entries"]), 2)

    def test_save_load_and_corrupt_cache(self):
        path = Path(self.tmp.name) / "cache.json"
        self.scan()
        catalogue.save(path, self.cache)
        self.assertEqual(len(catalogue.load(path)["games"]["AC"]["entries"]), 2)
        path.write_text("{broken")
        self.assertEqual(catalogue.load(path)["games"], {})


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from apex_studio.importers import common
from apex_studio.importers.assetto_corsa import ac_data, importer, kn5
from apex_studio.importers.forza_horizon_6 import archive, bundle, carbin, modelbin
from apex_studio.importers.forza_horizon_6.importer import _convert, parse_car_id
from apex_studio.importers.forza_horizon_6.material import snorm_to_unorm
from tests.unit import fixtures


class ForzaParts(unittest.TestCase):
    def test_a_wheel_kept_in_the_column_file_is_still_the_wheel(self):
        from apex_studio.importers.forza_horizon_6.importer import _classify

        column = r"scene\interior\dash\steeringcolumn_a.modelbin"
        self.assertEqual(_classify(column, "", "Interior", "steeringWheel_a_LODS0")[2], "steering_wheel")
        self.assertEqual(_classify(column, "", "Interior", "steeringColumn_a_LODS0")[2], "")


class AssettoCorsa(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.car = fixtures.ac_car_folder(self.tmp.name)

    def test_the_wheel_node_decides_the_corner_not_the_part_name(self):
        rubber = kn5.Kn5Material("rubber", "ksTyres", 0, False)
        for chain, corner in ((["Tyre_RF_off", "WHEEL_LR", "car"], "RL"), (["DISC_RF", "DISC_LF", "car"], "FL"),
                              (["TYRE_RR", "car"], "RR")):
            self.assertEqual(importer._classify(chain, rubber)[1], corner, chain)

    def test_import_normalises_axes_wheels_and_roles(self):
        asset = importer.load(self.car)
        self.assertEqual(asset.validate(), [])
        fl, fr, rl = asset.wheels["FL"], asset.wheels["FR"], asset.wheels["RL"]
        self.assertGreater(fl.center[0], 0)  # left is +X
        self.assertLess(fr.center[0], 0)
        self.assertLess(fl.center[1], rl.center[1])  # forward is -Y
        self.assertAlmostEqual(fl.radius, 0.31, places=3)
        self.assertAlmostEqual(fl.center[2], 0.31, places=3)

    def test_conversion_is_a_rotation(self):
        self.assertAlmostEqual(float(np.linalg.det(importer.convert(np.eye(3)))), 1.0)

    def test_protected_or_truncated_model_is_refused(self):
        data = (self.car / "ks_test.kn5").read_bytes()
        for broken in (b"garbage", data[:40], data[:len(data) // 2]):
            with self.assertRaises(kn5.Kn5Error):
                kn5.parse(broken)

    def test_lenient_json(self):
        path = Path(self.tmp.name) / "x.json"
        path.write_bytes(b'\xef\xbb\xbf{"name": "A\nB", "year": 1990,}')
        self.assertEqual(ac_data.read_json(path)["year"], 1990)


class ForzaHorizon(unittest.TestCase):
    def test_car_ids(self):
        self.assertEqual(parse_car_id("MAZ_Miata_94"), ("Mazda", "Miata", 1994))
        self.assertEqual(parse_car_id("ACU_Integra_23")[2], 2023)

    def test_conversion_mirrors(self):
        self.assertAlmostEqual(float(np.linalg.det(_convert(np.eye(3)))), -1.0)

    def test_malformed_bundles_raise_cleanly(self):
        for data in (b"", b"Grub", b"burG" + b"\xff" * 64, bytes(200)):
            for parse in (bundle.Bundle, modelbin.parse, carbin.parse):
                with self.assertRaises(bundle.FormatError):
                    parse(data)

    def test_archive_reads_zip_as_folder_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "Cars").mkdir()
            with zipfile.ZipFile(Path(tmp) / "Cars" / "ABC_X_99.zip", "w") as z:
                z.writestr("Scene/a.txt", "hi")
            with zipfile.ZipFile(Path(tmp) / "Cars" / "bad.zip", "w") as z:
                z.writestr("a", "b")
            (Path(tmp) / "Cars" / "bad.zip").write_bytes(b"not a zip")
            with archive.GameFiles(tmp) as files:
                self.assertEqual(files.read("game:\\media\\cars\\abc_x_99\\scene\\a.txt"), b"hi")
                self.assertIsNone(files.read("game:\\media\\cars\\abc_x_99\\missing"))
                self.assertIsNone(files.read("game:\\media\\cars\\bad\\a"))
                self.assertTrue(files.unreadable)
                with self.assertRaises(archive.ArchiveError):
                    files.read("game:\\media\\..\\..\\etc\\passwd")


class SignedBlocks(unittest.TestCase):
    def test_endpoints_shift_and_indices_survive(self):
        block = bytes([0x81, 0x7F, 1, 2, 3, 4, 5, 6])  # -127, +127
        self.assertEqual(snorm_to_unorm(block), bytes([0x01, 0xFF, 1, 2, 3, 4, 5, 6]))


class Classification(unittest.TestCase):
    def test_categories(self):
        for name, expected in (("ext_carbon_fiber", "carbon"), ("tyre_wall", "tyre"), ("car_paint", "paint"),
                               ("int_leather_seat", "leather"), ("paint_metal", "metal")):
            self.assertEqual(common.category_from_name(name), expected, name)

    def test_light_groups_use_side_and_end(self):
        self.assertEqual(common.light_group("indicator", (0.6, -2, 0.6)), "indicator_l")
        self.assertEqual(common.light_group("indicator", (-0.6, -2, 0.6)), "indicator_r")
        self.assertEqual(common.light_group("lamp_glass", (0.6, 2, 0.6)), "tail")
        self.assertEqual(common.light_group("headlight", (0.6, -2, 0.6)), "head")


class FinerLodTest(unittest.TestCase):
    def test_never_falls_back_to_coarser_levels(self):
        from types import SimpleNamespace as NS

        from apex_studio.importers.forza_horizon_6.importer import _finer_lod

        proxies = NS(meshes=[NS(lod_flags=1 << n) for n in range(2, 7)])  # LOD1..LOD5
        self.assertEqual(_finer_lod(proxies, 1 << 1), 0)  # asking for LOD0: draw nothing
        self.assertEqual(_finer_lod(proxies, 1 << 4), 1 << 3)  # LOD3 present or not: next finer
        self.assertEqual(_finer_lod(NS(meshes=[NS(lod_flags=0b1)]), 1 << 1), 0b1)  # LODS


class ScrambledModelTest(unittest.TestCase):
    def test_scrambled_positions_are_detected(self):
        from apex_studio.core.vehicle import MeshData
        from apex_studio.importers.assetto_corsa.importer import normal_agreement

        side = 30
        x, y = np.meshgrid(np.arange(side, dtype=float), np.arange(side, dtype=float))
        points = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
        corner = (np.arange(side - 1)[None, :] + side * np.arange(side - 1)[:, None]).ravel()
        triangles = np.vstack((np.column_stack((corner, corner + 1, corner + side)),
                               np.column_stack((corner + 1, corner + side + 1, corner + side))))
        normals = np.tile((0.0, 0.0, 1.0), (len(points), 1))
        good = MeshData("plane", points, triangles, "", normals=normals)
        self.assertGreater(normal_agreement([good]), 0.99)
        noise = np.random.default_rng(1).normal(0, 0.8, points.shape)
        bad = MeshData("noise", points + noise, triangles, "", normals=normals)
        self.assertLess(normal_agreement([bad]), 0.6)

if __name__ == "__main__":
    unittest.main()

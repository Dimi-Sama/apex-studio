"""World Studio parsing, selection and road projection (no bpy)."""
import math
import struct
import tempfile
import unittest

from apex_studio.world_studio import ai_line, classify, index, roadline, textures, tracks
from tests import world_fixtures as fixtures


class Library(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = fixtures.track(cls.tmp.name)
        cls.track = tracks.scan(cls.root)[0]
        cls.index = index.build(cls.track.layout("full"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_layouts_and_metadata(self):
        self.assertEqual([la.id for la in self.track.layouts], ["full", "short"])
        self.assertEqual(self.track.name, "Test Hill")
        full = self.track.layout("full")
        self.assertTrue(full.preview.endswith("preview.png"))
        self.assertEqual(full.ui["country"], "Nowhere")  # tolerant JSON
        self.assertEqual(len(full.models), 2)
        self.assertIsNotNone(full.ai_file())
        self.assertIsNone(full.ai_file("pit_lane.ai"))

    def test_categories_say_how_they_were_found(self):
        got = {m.name: (m.category, m.evidence, m.surface) for m in self.index.meshes}
        self.assertEqual(got["1ROAD_main"], ("Collision", "physics", "road"))
        self.assertEqual(got["2GRASS_left"], ("Terrain", "physics", "terrain"))
        self.assertEqual(got["road_visual"], ("Road", "name", ""))
        self.assertEqual(got["tree_01"], ("Vegetation", "shader", ""))
        self.assertEqual(got["streetlamp_A"][:2], ("Lights", "name"))
        self.assertEqual(got["building_far"][:2], ("Buildings", "name"))
        self.assertEqual(classify.surface_key("1TRM-BRC_01", ["TRM-BRC"]), "TRM-BRC")
        self.assertEqual(classify.surface_key("road_1"), "")

    def test_selection_leaves_out_what_is_not_wanted(self):
        def names(opts):
            return {m.name for m in index.select(self.index, opts)[0]}

        full = names(index.Options())
        self.assertIn("1ROAD_main", full)  # invisible road kept for snapping
        for gone in ("3WALL_right", "tree_far_lod", "AC_START_1"):
            self.assertNotIn(gone, full)
        self.assertIn("3WALL_right", names(index.Options(collision=True)))
        road = names(index.Options(categories=frozenset({"Road"})))
        self.assertNotIn("tree_01", road)
        near = names(index.Options(center=(0.0, 0.0), radius=45.0))
        self.assertNotIn("building_far", near)
        self.assertIn("road_visual", near)
        self.assertEqual({m.model for m in index.select(self.index, index.Options(
            files=frozenset({"overhead.kn5"})))[0]}, {1})
        _chosen, skipped = index.select(self.index, index.Options())
        self.assertEqual(skipped["distant level of detail"], 1)

    def test_geometry_is_in_vehicle_space(self):
        mesh = next(m for m in self.index.meshes if m.name == "road_visual")
        data = index.open_map(self.index.files[mesh.model].path)
        positions, normals, uvs, triangles, matrix = index.geometry(mesh, data)
        self.assertAlmostEqual(positions[:, 1].min(), -fixtures.LENGTH, 3)  # AC +Z becomes -Y
        self.assertAlmostEqual(positions[:, 2].max(), 4.0 + math.tan(fixtures.BANK) * 6, 2)
        self.assertAlmostEqual(float(normals[0, 2]), 1.0, 5)
        self.assertEqual(triangles.shape[1], 3)
        self.assertTrue((abs(matrix - __import__("numpy").eye(4)) < 1e-9).all())

    def test_spawns(self):
        grid = next(s for s in self.index.spawns if s[0] == "START" and s[1] == 0)
        self.assertEqual(tuple(round(v, 3) for v in grid[3]), (0.0, -6.0, 0.0))
        self.assertEqual(tuple(round(v, 3) for v in grid[4]), (0.0, -1.0, 0.0))

    def test_estimate_counts_each_texture_once(self):
        chosen, _ = index.select(self.index, index.Options())
        est = index.estimate(self.index, chosen, 0)
        self.assertEqual(est["textures"], 3)
        self.assertEqual(est["texture_bytes"], textures.memory(8, 8) * 2 + textures.memory(64, 64))
        self.assertEqual(est["objects"], len(chosen))


class Protection(unittest.TestCase):
    def test_encrypted_files_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            track = tracks.scan(fixtures.track(tmp, protected=True))[0]
            with self.assertRaises(index.Protected):
                index.build(track.layout("short"))

    def test_minor_encrypted_file_is_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            track = tracks.scan(fixtures.track(tmp))[0]
            folder = track.path
            fixtures.write_kn5(folder / "overhead.kn5", *fixtures.overhead_nodes(), protected=True)
            found = index.build(track.layout("full"))
            self.assertEqual(len(found.files), 1)
            self.assertTrue(any("protected" in n for n in found.notes))


class Textures(unittest.TestCase):
    def test_dds_drops_top_mips(self):
        data = fixtures.dds(64, 7)
        small = textures.shrink_dds(data, 16)
        self.assertEqual(textures.dimensions(small), (16, 16))
        self.assertEqual(struct.unpack_from("<I", small, 28)[0], 5)
        self.assertEqual(len(small), 128 + (16 + 4 + 1 + 1 + 1) * 8)
        self.assertIsNone(textures.shrink_dds(data, 0))
        self.assertIsNone(textures.shrink_dds(data, 128))
        self.assertIsNone(textures.shrink_dds(fixtures.png(), 4))

    def test_dimensions(self):
        self.assertEqual(textures.dimensions(fixtures.png(8)), (8, 8))
        self.assertEqual(textures.memory(4096, 4096, 1024), textures.memory(1024, 1024))


class AiLines(unittest.TestCase):
    def test_parse_portion_simplify(self):
        line = ai_line.parse(fixtures.ai_bytes())
        self.assertEqual(len(line.points), 101)
        self.assertAlmostEqual(line.speed[0], 30.0)
        self.assertAlmostEqual(line.length(), 200.4, 0)
        part = ai_line.portion(line.points, 0.25, 0.5)
        self.assertTrue(20 < len(part) < 30)
        wrap = ai_line.portion(line.points, 0.9, 0.1)
        self.assertEqual(wrap[-1], line.points[10])
        keep = ai_line.simplify(line.points, tolerance=0.1, spacing=20.0)
        self.assertLess(len(keep), 25)
        self.assertEqual((keep[0], keep[-1]), (0, 100))

    def test_bad_files(self):
        for data in (b"", b"\x00" * 12, struct.pack("<4i", 9, 10, 0, 0) + b"\x00" * 300,
                     struct.pack("<4i", 7, 100, 0, 0)):
            with self.assertRaises(ai_line.AiError):
                ai_line.parse(data)


def decks(x, y):
    """The fixture road in vehicle space, with a bridge and a roof over it."""
    s = -y
    out = []
    if 0 <= s <= fixtures.LENGTH and abs(x) <= fixtures.HALF_WIDTH:
        out.append((fixtures.height(s) + math.tan(fixtures.bank(s)) * x, 1.0))
    if 96 <= s <= 104:
        out.append((10.0, 1.0))
    if 20 <= s <= 36:
        out.append((fixtures.height(s) + 5.0, 1.0))
    return out


class RoadLine(unittest.TestCase):
    def test_follows_the_road_under_a_bridge_and_a_roof(self):
        points, banks, report = roadline.project([(0, 0, 0), (0, -190, 0)], decks, roadline.Settings(offset=0.1))
        self.assertEqual(report["missed"], 0)
        for _x, y, z in points:
            self.assertAlmostEqual(z - 0.1, fixtures.height(-y), delta=0.25, msg=f"at {-y:.0f} m")
        at = {round(-p[1]): b for p, b in zip(points, banks)}
        self.assertAlmostEqual(at[150], fixtures.BANK, delta=0.01)
        self.assertAlmostEqual(at[60], 0.0, delta=0.01)

    def test_start_height_chooses_the_level(self):
        points, _b, _r = roadline.project([(0, -98, 0), (0, -102, 0)], decks, roadline.Settings(), start_z=10.0)
        self.assertAlmostEqual(points[0][2], 10.0)

    def test_gaps_are_filled_and_reported(self):
        def holes(x, y):
            return [] if 60 <= -y <= 66 else decks(x, y)

        points, _b, report = roadline.project([(0, 0, 0), (0, -100, 0)], holes, roadline.Settings())
        self.assertGreater(report["missed"], 0)
        self.assertAlmostEqual(next(p[2] for p in points if -p[1] >= 63), fixtures.height(63), delta=0.4)

    def test_flat_stays_flat(self):
        def flat(_x, _y):
            return [(0.0, 1.0)]

        points, banks, _r = roadline.project([(0, 0, 0), (30, -40, 0)], flat, roadline.Settings())
        self.assertEqual({p[2] for p in points}, {0.0})
        self.assertEqual(set(banks), {0.0})
        self.assertAlmostEqual(math.dist(points[-1][:2], (30, -40)), 0.0, 6)


if __name__ == "__main__":
    unittest.main()

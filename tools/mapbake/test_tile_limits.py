"""A preview must fit the existing native decoder before publication."""
import struct
import unittest

from bake import check_tile_limits


def payload(pages=1, vertices=4, triangles=2, *, batches=1, spans=1):
    return struct.pack("<3f5I", 0., 0., 0., pages, vertices, triangles, batches, spans)


class TileLimitsTest(unittest.TestCase):
    def test_decoder_element_boundaries(self):
        check_tile_limits(payload() + bytes(99), "overview")
        for raw in [payload(21815, 4_873_018, 2_818_303, batches=2, spans=1434),
                    payload(pages=65_537), payload(triangles=4_000_001),
                    payload(batches=2, spans=1), payload(spans=100_001),
                    payload(vertices=0), b"bad"]:
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "rondo"):
                check_tile_limits(raw, "rondo")

    def test_exact_positions_contribute_to_the_byte_limit(self):
        raw = payload() + bytes(99)
        check_tile_limits(raw, "detail", extra=(128 << 20)-len(raw))
        with self.assertRaisesRegex(ValueError, "detail"):
            check_tile_limits(raw, "detail", extra=(128 << 20)-len(raw)+1)

    def test_truncated_geometry_is_not_masked_by_exact_residuals(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            check_tile_limits(payload() + bytes(98), "overview", extra=100)

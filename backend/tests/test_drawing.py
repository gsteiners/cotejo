"""Drawing the pages: heavy pictures read at a smaller size, and the processes that draw."""

import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

from app.services import drawing, pdf

SIZE = (2106, 3049)  # its half and its quarter are not whole numbers


def scan(folder: str) -> Path:
    """A page that is one large JPEG 2000, as those of the scans of some libraries."""
    picture = Image.new("RGB", SIZE, (235, 230, 215))
    pen = ImageDraw.Draw(picture)
    for n in range(40):
        pen.rectangle((200, 200 + 65 * n, 1200 + 17 * n, 225 + 65 * n), fill=(40, 30, 6 * n))
    data = io.BytesIO()
    picture.save(data, "JPEG2000")
    file = Path(folder) / "ensaio.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=SIZE[0] / 4, height=SIZE[1] / 4)
        page.insert_image(page.rect, stream=data.getvalue())
        doc.save(file)
    return file


def points(jpeg: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)


class TestHeavyPages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = scan(folder.name)

    def test_a_smaller_reading_draws_the_same_page(self):
        with mock.patch.object(pdf, "_lighten"):
            whole = points(pdf.draw_page(self.file, 1, 500))
        with mock.patch.object(pdf, "_smaller", wraps=pdf._smaller) as smaller:
            light = points(pdf.draw_page(self.file, 1, 500))
        self.assertEqual([c.args[1] for c in smaller.call_args_list], [2])
        self.assertEqual(whole.shape, light.shape)
        # The edges of what is printed may be a little sharper or softer, but they are in the same place.
        self.assertLess(abs(whole.mean((0, 1)) - light.mean((0, 1))).max(), 0.5)
        apart = [abs(whole - np.roll(light, by, 0))[2:-2].mean() for by in (-1, 0, 1)]
        self.assertLess(apart[1], min(apart[0], apart[2]) / 2)

    def test_it_never_has_fewer_points_than_what_is_drawn(self):
        for width, halves in ((500, [2]), (1000, [1]), (1100, [])):
            with mock.patch.object(pdf, "_smaller", wraps=pdf._smaller) as smaller:
                pdf.draw_page(self.file, 1, width)
            self.assertEqual([c.args[1] for c in smaller.call_args_list], halves, width)

    def test_the_size_is_rounded_up_as_in_the_file(self):
        with pymupdf.open(self.file) as doc:
            data = doc.xref_stream_raw(doc[0].get_images()[0][0])
        self.assertEqual([pdf._smaller(data, n).size for n in (1, 2, 3)], [(1053, 1525), (527, 763), (264, 382)])

    def test_what_cannot_be_read_smaller_is_read_whole(self):
        with mock.patch.object(pdf, "_smaller", side_effect=OSError("broken data stream")):
            self.assertEqual(points(pdf.draw_page(self.file, 1, 500)).shape[1], 500)


class TestApart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(drawing.stop)
        self.addCleanup(drawing._kept.clear)
        self.file = scan(folder.name)

    def test_it_draws_in_another_process_and_keeps_the_picture(self):
        first = drawing.apart(pdf.draw_page, self.file, 1, 300)
        self.assertEqual(first, pdf.draw_page(self.file, 1, 300))
        drawing.stop()
        with mock.patch("multiprocessing.get_context", side_effect=AssertionError("drawn again")):
            self.assertIs(drawing.apart(pdf.draw_page, self.file, 1, 300), first)
            os.utime(self.file, (time.time() + 9, time.time() + 9))  # the file is another now
            with self.assertRaises(AssertionError):
                drawing.apart(pdf.draw_page, self.file, 1, 300)

    def test_it_says_what_was_wrong(self):
        with self.assertRaisesRegex(ValueError, "não tem essa página"):
            drawing.apart(pdf.draw_page, self.file, 9, 300)

    def test_it_keeps_only_so_much(self):
        with mock.patch.object(drawing, "KEPT", 1):
            drawing.apart(pdf.draw_page, self.file, 1, 300)
        self.assertFalse(drawing._kept)


if __name__ == "__main__":
    unittest.main()

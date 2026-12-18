import unittest

from app.parser import parse_recap_output


SAMPLE_NON_PIPE = """
Bagian B: Naskah VO
B1:\u200b Baru tadi ngamuk nolak ramen, bocah ini mendadak jinak lihat siapa yang keluar.
B2: Ibunya sampai heran, padahal dari tadi sudah dibujuk habis-habisan.
B3: Ternyata si pemilik kedai punya cara unik buat nenangin anak kecil.
B4: Langsung dikasih porsi spesial dengan topping favoritnya.
B5: Ekspresinya berubah total dari cemberut jadi berbinar.
B6: Baru suapan pertama, dia langsung lupa sama amarahnya tadi.
B7: Bahkan nambah kuah sambil senyum-senyum sendiri.
B8: Pelanggan lain di kedai ikut ketawa lihat tingkahnya.
B9: Momen hangat ini bikin suasana kedai jadi makin ramai.
B10: Akhirnya mereka pulang dengan perut kenyang dan hati senang.
B11: Kalau jadi ibunya, masih sanggup sabar atau langsung ajak pulang?

Bagian C: Timeline
Beat Timestamp Durasi Aksi Naskah Catatan
B1 01:36–01:42 ~6 dtk Shin-chan duduk merengek\u200b di kursi kedai
B2 01:42–01:50 ~8 dtk Ibu mencoba membujuk dengan sabar
B3 01:50–02:00 ~10 dtk Pemilik kedai keluar dari dapur
B4 02:00–02:12 ~12 dtk Semangkuk ramen spesial disajikan
B5 02:12–02:20 ~8 dtk Mata Shin-chan berbinar
B6 02:20–02:35 ~15 dtk Suapan pertama penuh semangat
B7 02:35–02:50 ~15 dtk Menyeruput kuah ramen
B8 02:50–07:14 ~20 dtk Pelanggan lain tertawa melihatnya
B9 07:14–07:37 ~23 dtk Suasana kedai menjadi hangat
B10 07:37–08:04 ~27 dtk Berjalan pulang bersama ibu
B11 08:04–08:08 ~4 dtk Layar penutup dengan ekspresi lucu

Bagian D: Hook
H1: Bocah ngamuk mendadak jinak gara-gara semangkuk ramen!
H2: Cara jitu pemilik kedai menenangkan anak rewel!
"""


SAMPLE_PIPE_TABLE = """
| Beat | Timestamp | Durasi | Aksi | Naskah | Catatan |
| --- | --- | --- | --- | --- | --- |
| B1 | 01:36-01:42 | ~6 dtk | Shin-chan merengek | Baru tadi ngamuk nolak ramen | Cut cepat |
| B2 | 01:42–01:50 | ~8 dtk | Ibu membujuk | Ibunya sampai heran | Zoom in |
"""


class TestParser(unittest.TestCase):
    def test_non_pipe_11_beats(self):
        beats, hooks = parse_recap_output(SAMPLE_NON_PIPE)
        self.assertEqual(len(beats), 11)
        self.assertEqual(len(hooks), 2)

        self.assertEqual(beats[0].code, "B1")
        self.assertEqual(beats[0].start, 96.0)
        self.assertEqual(beats[0].end, 102.0)
        self.assertNotIn("\u200b", beats[0].vo_text)
        self.assertIn("Baru tadi ngamuk", beats[0].vo_text)

        self.assertEqual(beats[8].code, "B9")
        self.assertEqual(beats[8].start, 434.0)
        self.assertEqual(beats[8].end, 457.0)

        self.assertEqual(beats[10].code, "B11")
        self.assertEqual(beats[10].start, 484.0)
        self.assertEqual(beats[10].end, 488.0)

    def test_pipe_table_and_hyphen(self):
        beats, _ = parse_recap_output(SAMPLE_PIPE_TABLE)
        self.assertEqual(len(beats), 2)
        self.assertEqual(beats[0].start, 96.0)
        self.assertEqual(beats[0].end, 102.0)
        self.assertEqual(beats[0].vo_text, "Baru tadi ngamuk nolak ramen")
        self.assertEqual(beats[0].edit_note, "Cut cepat")
        self.assertEqual(beats[1].start, 102.0)
        self.assertEqual(beats[1].end, 110.0)


if __name__ == "__main__":
    unittest.main()

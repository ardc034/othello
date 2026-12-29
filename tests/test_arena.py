import random
import unittest
from unittest.mock import patch

import torch

from bots import az_bot
from bots.alphaflip import Net
from arena import play, play_batch, random_bot


class PlayBatchTest(unittest.TestCase):
    def test_batch_matches_one_at_a_time(self):
        torch.manual_seed(0)
        a, b = az_bot(Net(), sims=8), az_bot(Net(), sims=8)
        jobs = [(a, b, True), (a, b, False), (b, a, True)]
        # No random opening moves: AlphaFlip against AlphaFlip is then deterministic.
        with patch("bots.alphaflip.solve_endgame", side_effect=lambda game: game.legal_moves()[0]):
            one_at_a_time = [play(x, y, black, openings=0) for x, y, black in jobs]
            self.assertEqual(play_batch(jobs, openings=0), one_at_a_time)

    def test_mixed_bots(self):
        random.seed(0)
        net_bot = az_bot(Net(), sims=4)
        with patch("bots.alphaflip.solve_endgame", side_effect=lambda game: game.legal_moves()[0]):
            results = play_batch([(net_bot, random_bot, i % 2 == 0) for i in range(4)])
        self.assertEqual(len(results), 4)
        self.assertTrue(set(results) <= {"A", "B", "draw"})


if __name__ == "__main__":
    unittest.main()

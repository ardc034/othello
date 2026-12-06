import unittest

from bots import az_bot, mcts, minimax, minimax_positional
from bots.alphaflip import Net, encode, search, visit_policy
from engine import OthelloGame


class BotsReturnLegalMovesTest(unittest.TestCase):
    def setUp(self):
        self.game = OthelloGame()
        self.legal = set(self.game.legal_moves())

    def test_minimax(self):
        self.assertIn(minimax(self.game, self.game.current_player, 2)[1], self.legal)
        self.assertIn(minimax_positional(self.game, self.game.current_player, 2)[1], self.legal)

    def test_mcts(self):
        self.assertIn(mcts(self.game, 20), self.legal)

    def test_alphaflip_untrained(self):
        net = Net()
        self.assertEqual(encode(self.game).shape, (3, 8, 8))
        self.assertIn(az_bot(net, sims=8)(self.game), self.legal)

        root = search(self.game, net, 16, dirichlet=(0.25, 0.3))
        pi = visit_policy(root, 1.0)
        self.assertAlmostEqual(pi.sum(), 1.0)
        for idx in pi.nonzero()[0]:
            self.assertIn(divmod(int(idx), 8), self.legal)


if __name__ == "__main__":
    unittest.main()

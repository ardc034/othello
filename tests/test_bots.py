import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from bots import az_bot, mcts, minimax, minimax_positional
from bots.alphaflip import ENDGAME_EMPTY_THRESHOLD, Net, encode, search, solve_endgame, visit_policy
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

    def test_alphaflip_uses_exact_solver_in_endgame(self):
        board = [[1] * 8 for _ in range(8)]
        board[0][0], board[0][1], board[0][2] = 0, -1, 1
        board[7] = [0] * 8
        board[6][0] = 0
        game = OthelloGame(board, cur_player=1)
        self.assertEqual(sum(cell == 0 for row in board for cell in row), ENDGAME_EMPTY_THRESHOLD)

        completed = CompletedProcess([], 0, "0\n", "")
        with patch("bots.alphaflip.subprocess.run", return_value=completed) as run_solver:
            move = az_bot(Net(), sims=1)(game)

        self.assertEqual(move, (0, 0))
        args = run_solver.call_args.args[0]
        me = sum(1 << (r * 8 + c) for r in range(8) for c in range(8) if board[r][c] == 1)
        opp = sum(1 << (r * 8 + c) for r in range(8) for c in range(8) if board[r][c] == -1)
        self.assertEqual(args[1:3], [f"{me:016x}", f"{opp:016x}"])
        self.assertEqual(args[3], str(ENDGAME_EMPTY_THRESHOLD))

    def test_endgame_solver_rejects_illegal_output(self):
        board = [[1] * 8 for _ in range(8)]
        board[0][0], board[0][1], board[0][2] = 0, -1, 1
        board[7] = [0] * 8
        board[6][0] = 0
        game = OthelloGame(board, cur_player=1)

        with patch("bots.alphaflip.subprocess.run", return_value=CompletedProcess([], 0, "1\n", "")):
            with self.assertRaisesRegex(RuntimeError, "illegal move"):
                solve_endgame(game)


if __name__ == "__main__":
    unittest.main()

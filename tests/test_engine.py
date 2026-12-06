import unittest

from engine import BLACK, EMPTY, WHITE, OthelloGame


def perft(game, depth):
    """Count the move sequences of length `depth` (a forced pass is not counted as a move)."""
    if depth == 0 or game.game_over():
        return 1
    total = 0
    for move in game.legal_moves():
        child = game.copy()
        child.play_move(*move)
        total += perft(child, depth - 1)
    return total


class EngineTest(unittest.TestCase):
    def test_start_position(self):
        game = OthelloGame()
        self.assertEqual(game.current_player, BLACK)
        self.assertEqual(game.score(BLACK), 2)
        self.assertEqual(game.score(WHITE), 2)
        self.assertEqual(game.legal_moves(), [(2, 4), (3, 5), (4, 2), (5, 3)])

    def test_move_flips_and_switches_player(self):
        game = OthelloGame()
        game.play_move(4, 2)
        self.assertEqual(game.board[4][2], BLACK)
        self.assertEqual(game.board[4][3], BLACK)
        self.assertEqual((game.score(BLACK), game.score(WHITE)), (4, 1))
        self.assertEqual(game.current_player, WHITE)

    def test_illegal_move_raises(self):
        game = OthelloGame()
        with self.assertRaises(ValueError):
            game.play_move(0, 0)
        with self.assertRaises(ValueError):
            game.play_move(3, 3)  # occupied

    def test_perft(self):
        # Known Othello perft counts; mirroring the start position does not change them.
        game = OthelloGame()
        self.assertEqual([perft(game, d) for d in range(1, 6)], [4, 12, 56, 244, 1396])

    def test_pass_and_game_over(self):
        board = [[EMPTY] * 8 for _ in range(8)]
        board[0][0], board[0][1] = BLACK, WHITE
        board[7][0], board[7][1] = BLACK, WHITE
        game = OthelloGame(board, BLACK)

        game.play_move(0, 2)                    # white is left with no move, so black goes again
        self.assertEqual(game.current_player, BLACK)
        self.assertFalse(game.has_move(WHITE))

        game.play_move(7, 2)                    # no white discs left: neither side can move
        self.assertTrue(game.game_over())
        self.assertEqual(game.current_player, EMPTY)
        self.assertEqual(game.winner(), BLACK)

    def test_copy_is_independent(self):
        game = OthelloGame()
        clone = game.copy()
        clone.play_move(4, 2)
        self.assertEqual(game.score(BLACK), 2)
        self.assertEqual(game.current_player, BLACK)


if __name__ == "__main__":
    unittest.main()

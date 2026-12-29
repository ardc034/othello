import unittest
from unittest.mock import patch

from tools.az_engine import choose, to_index


class AzEngineEndgameTest(unittest.TestCase):
    def test_endgame_solver_move_is_mapped_back_from_mirrored_board(self):
        game_board = [[1] * 8 for _ in range(8)]
        game_board[0][0], game_board[0][1], game_board[0][2] = 0, 2, 1
        game_board[0][5], game_board[0][6], game_board[0][7] = 1, 2, 0
        game_board[7] = [1, 2, 0, 0, 0, 0, 0, 0]
        game_board[6][0] = 0
        board = [0] * 64
        values = {0: 0, 1: 1, 2: 2}
        for row in range(8):
            for col in range(8):
                board[row * 8 + (7 - col)] = values[game_board[row][col]]

        request = {'board': board, 'color': 1}
        with patch('tools.az_engine.solve_endgame', return_value=(0, 0)) as solver:
            answer = choose(request, None, None)

        solver.assert_called_once()
        self.assertEqual(answer['move'], to_index((0, 0)))


if __name__ == '__main__':
    unittest.main()

import asyncio
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from engine import OthelloGame

_bots_path = str(Path(__file__).resolve().parents[1] / "bots")
sys.path.insert(0, _bots_path)
pyodide = types.ModuleType("pyodide")
pyodide_ffi = types.ModuleType("pyodide.ffi")
pyodide_ffi.to_js = lambda value: value
pyodide.ffi = pyodide_ffi
with patch.dict(sys.modules, {"pyodide": pyodide, "pyodide.ffi": pyodide_ffi}):
    from web.pages import browser
sys.path.remove(_bots_path)


class BrowserEndgameSolverTest(unittest.TestCase):
    def test_solver_variant_is_listed_for_the_webpage(self):
        bot = browser.BOTS["alphaflip-solver"]
        self.assertEqual(bot["name"], "AlphaFlip + endgame solver")

    def test_alphaflip_solver_uses_full_remaining_depth_at_endgame(self):
        board = [[1] * 8 for _ in range(8)]
        board[0][0], board[0][1], board[0][2] = 0, -1, 1
        board[7] = [0] * 8
        board[6][0] = 0
        game = OthelloGame(board, cur_player=1)

        with patch.object(browser, "minimax", return_value=(0, (0, 0))) as search:
            move = asyncio.run(browser.choose("alphaflip-solver", game, 400))

        self.assertEqual(move, (0, 0))
        search.assert_called_once_with(game, game.current_player, 10)

    def test_solver_variant_uses_puct_before_endgame(self):
        game = OthelloGame()

        with patch.object(browser, "alphaflip", new_callable=AsyncMock, return_value=(2, 3)) as search:
            move = asyncio.run(browser.choose("alphaflip-solver", game, 400))

        self.assertEqual(move, (2, 3))
        search.assert_awaited_once_with(game, 400)


if __name__ == "__main__":
    unittest.main()

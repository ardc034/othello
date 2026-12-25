"""What the FastAPI server (app.py) and the browser build (pages/browser.py) have in common."""
from engine import BLACK, WHITE

# "strength" is simulations, iterations or search depth, depending on the bot.
BOTS = {
    "alphaflip": {"name": "AlphaFlip", "strength": "Simulations", "default": 400, "max": 2000},
    "mcts": {"name": "MCTS", "strength": "Iterations", "default": 1000, "max": 10000},
    "minimax-positional": {
        "name": "Minimax (positional)", "strength": "Search depth", "default": 4, "max": 7},
    "minimax": {"name": "Minimax (disc count)", "strength": "Search depth", "default": 4, "max": 7},
}


def to_json(game, last_move=None):
    over = game.game_over()
    return {
        "board": game.board,
        "player": game.current_player,
        "legal_moves": [] if over else game.legal_moves(),
        "score": {"black": game.score(BLACK), "white": game.score(WHITE)},
        "winner": game.winner() if over else None,
        "last_move": last_move,
    }

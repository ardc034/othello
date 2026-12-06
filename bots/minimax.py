"""Alpha-beta minimax with a disc-count or a positional evaluation."""
from engine import OthelloGame

# Classic square weights: corners are worth most, and the squares next to them are bad
# because they give the corner away.
POSITION_WEIGHTS = (
    (100, -20, 10,  5,  5, 10, -20, 100),
    (-20, -50, -2, -2, -2, -2, -50, -20),
    ( 10,  -2,  1,  1,  1,  1,  -2,  10),
    (  5,  -2,  1,  0,  0,  1,  -2,   5),
    (  5,  -2,  1,  0,  0,  1,  -2,   5),
    ( 10,  -2,  1,  1,  1,  1,  -2,  10),
    (-20, -50, -2, -2, -2, -2, -50, -20),
    (100, -20, 10,  5,  5, 10, -20, 100),
)


def _terminal_score(game, my_color, win_bonus):
    diff = game.score(my_color) - game.score(-my_color)
    if diff > 0:
        return win_bonus + diff
    if diff < 0:
        return -win_bonus + diff
    return 0


def evaluate(game, my_color):
    if game.game_over():
        return _terminal_score(game, my_color, 10_000)
    return game.score(my_color) - game.score(-my_color)


def evaluate_positional(game, my_color):
    if game.game_over():
        return _terminal_score(game, my_color, 1_000_000)
    return sum(
        POSITION_WEIGHTS[r][c] * game.board[r][c] * my_color
        for r in range(8)
        for c in range(8)
    )


def _alphabeta(game: OthelloGame, my_color, depth, alpha, beta, evaluate_fn):
    if depth <= 0 or game.game_over():
        return evaluate_fn(game, my_color), None

    maximizing = game.current_player == my_color
    best_move = None
    best_val = float('-inf') if maximizing else float('inf')

    for move in game.legal_moves():
        child = game.copy()
        child.play_move(*move)
        val, _ = _alphabeta(child, my_color, depth - 1, alpha, beta, evaluate_fn)

        if maximizing and val > best_val:
            best_val, best_move = val, move
            alpha = max(alpha, best_val)
        elif not maximizing and val < best_val:
            best_val, best_move = val, move
            beta = min(beta, best_val)

        if beta <= alpha:
            break

    return best_val, best_move


def minimax(game: OthelloGame, my_color, depth=4, alpha=float('-inf'), beta=float('inf')):
    """Alpha-beta search on disc difference. Returns (value, move)."""
    return _alphabeta(game, my_color, depth, alpha, beta, evaluate)


def minimax_positional(game: OthelloGame, my_color, depth=4, alpha=float('-inf'), beta=float('inf')):
    """Alpha-beta search on the positional weight table. Returns (value, move)."""
    return _alphabeta(game, my_color, depth, alpha, beta, evaluate_positional)

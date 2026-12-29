"""The game API behind the web page: worker.js calls handle() through Pyodide.

The build puts this next to engine.py and the bot modules, so it imports them by
their bare names.
"""
import json

import numpy as np
from pyodide.ffi import to_js

from engine import BLACK, WHITE, OthelloGame
from mcts import mcts
from minimax import minimax, minimax_positional
from puct import encode, search_gen

ENDGAME_EMPTY_THRESHOLD = 20

# "strength" is simulations, iterations or search depth, depending on the bot.
BOTS = {
    "alphaflip": {"name": "AlphaFlip", "strength": "Simulations", "default": 400, "max": 2000},
    "alphaflip-solver": {
        "name": "AlphaFlip + endgame solver", "strength": "Simulations", "default": 400, "max": 2000},
    "mcts": {"name": "MCTS", "strength": "Iterations", "default": 1000, "max": 10000},
    "minimax-positional": {
        "name": "Minimax (positional)", "strength": "Search depth", "default": 4, "max": 7},
    "minimax": {"name": "Minimax (disc count)", "strength": "Search depth", "default": 4, "max": 7},
}

CACHE_SIZE = 50_000
cache = {}          # encoded position -> (logits, value)
network = None      # async JS function: Float32Array(192) -> [logits, value]


def set_network(fn):
    global network
    network = fn


async def evaluate(game):
    x = encode(game)
    key = x.tobytes()
    if key not in cache:
        logits, value = await network(to_js(x.ravel()))
        if len(cache) >= CACHE_SIZE:
            cache.clear()
        cache[key] = np.asarray(logits.to_py()), value
    return cache[key]


async def alphaflip(game, sims):
    """AZBot's search, awaiting the network whenever the search generator asks for it."""
    gen = search_gen(game, None, sims)
    answer = None
    while True:
        try:
            _, position = gen.send(answer)
        except StopIteration as stop:
            return max(stop.value.children, key=lambda c: c.N).move
        answer = await evaluate(position)


async def choose(bot, game, n):
    if bot == "alphaflip":
        return await alphaflip(game, n)
    if bot == "alphaflip-solver":
        empty_count = sum(cell == 0 for row in game.board for cell in row)
        if empty_count <= ENDGAME_EMPTY_THRESHOLD:
            return minimax(game, game.current_player, empty_count)[1]
        return await alphaflip(game, n)
    if bot == "mcts":
        return mcts(game, n)
    search = {"minimax": minimax, "minimax-positional": minimax_positional}[bot]
    return search(game, game.current_player, n)[1]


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


async def handle(path, body):
    """Answer one request; `body` and the result are JSON strings."""
    req = json.loads(body)
    if path == "/api/bots":
        return json.dumps(BOTS)
    if path == "/api/new":
        return json.dumps(to_json(OthelloGame()))
    game = OthelloGame(req["board"], req["player"])
    if path == "/api/play":
        move = req["row"], req["col"]
    elif path == "/api/bot":
        move = await choose(req["bot"], game, req["strength"])
    else:
        raise ValueError(f"unknown path {path}")
    game.play_move(*move)
    return json.dumps(to_json(game, move))

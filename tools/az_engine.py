#!/usr/bin/env python3
"""FlipSight JSON-lines engine wrapping the AlphaZero bot (bots/alphaflip.py).

Run through the connector:
    python tools/bot_match_client.py --engine "python tools/az_engine.py" --threads-total 1

Options:
    --model PATH      weights to load (default: checkpoints/az_latest.pt, else newest .pt in checkpoints/ or the project root)
    --sims N          max PUCT simulations per move (default 400)
    --move-time S     max seconds per move (default 3.0); also scaled down as the game clock runs low

Board mapping: FlipSight sends a flat 64-list, row-major from a1, 0 empty / 1 black / 2 white,
with the standard start (d4 white, e4 black). engine.py starts with d4 black, so columns are
mirrored on the way in and out to keep positions in the network's training distribution.
"""
import argparse
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import torch  # noqa: E402

from engine import BLACK, WHITE, EMPTY, OthelloGame  # noqa: E402
from bots.alphaflip import (  # noqa: E402
    ENDGAME_EMPTY_THRESHOLD,
    Net,
    AFNode,
    as_evaluator,
    expand,
    simulate,
    solve_endgame,
)

torch.set_num_threads(1)


def default_model():
    """checkpoints/az_latest.pt, else the newest .pt in checkpoints/ or the project root"""
    latest = os.path.join(ROOT, 'checkpoints', 'az_latest.pt')
    if os.path.isfile(latest):
        return latest
    paths = glob.glob(os.path.join(ROOT, 'checkpoints', '*.pt')) + glob.glob(os.path.join(ROOT, '*.pt'))
    if not paths:
        raise FileNotFoundError('no .pt files found')
    return max(paths, key=os.path.getmtime)


def to_game(board, color):
    """FlipSight board to OthelloGame, mirroring columns"""
    val = {0: EMPTY, 1: BLACK, 2: WHITE}
    grid = [[val[board[r * 8 + (7 - c)]] for c in range(8)] for r in range(8)]
    return OthelloGame(grid, BLACK if color == 1 else WHITE)


def to_index(move):
    r, c = move
    return r * 8 + (7 - c)


def timed_search(game, ev, max_sims, deadline, c_puct=1.5):
    """bots.alphaflip.search without root noise, stopping at max_sims or the deadline (min 8 sims)."""
    ev = as_evaluator(ev)
    root = AFNode(1.0, state=game.copy())
    expand(root, ev)
    sims = 0
    while sims < max_sims and (sims < 8 or time.monotonic() < deadline):
        simulate(root, ev, c_puct)
        sims += 1
    return root, sims


def choose(req, net, args):
    if req.get('game_mode', 'std') != 'std' or req.get('board_size', 8) != 8:
        raise ValueError('only standard 8x8 is supported')
    board, color = req['board'], req['color']
    legal = req.get('legal_moves')
    game = to_game(board, color)
    mine = {to_index(m) for m in game.legal_moves()}
    if isinstance(legal, list) and set(legal) != mine:
        print(f'warning: legal moves differ (server {sorted(legal)} vs local {sorted(mine)})', file=sys.stderr, flush=True)
    if not mine:
        return {'move': -1}
    if len(mine) == 1:
        return {'move': next(iter(mine))}

    start = time.monotonic()
    if sum(v == EMPTY for v in board) <= ENDGAME_EMPTY_THRESHOLD:
        move = solve_endgame(game)
        used = int((time.monotonic() - start) * 1000)
        print(f'endgame solver in {used} ms', file=sys.stderr, flush=True)
        return {'move': to_index(move), 'used_ms': used}

    remaining = req.get('remaining_ms')
    budget = args.move_time
    if type(remaining) is int:
        empties = sum(v == 0 for v in board)
        my_moves_left = max(4, (empties + 1) // 2)
        budget = min(budget, max(0.05, (remaining / 1000 - 1.5) / my_moves_left))
    root, sims = timed_search(game, net, args.sims, start + budget)
    best = max(root.children, key=lambda ch: ch.N)
    q = best.W / best.N if best.N else 0.0
    used = int((time.monotonic() - start) * 1000)
    print(f'az: {sims} sims in {used} ms, q={q:+.3f}', file=sys.stderr, flush=True)
    return {'move': to_index(best.move), 'used_ms': used}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default=None)
    ap.add_argument('--sims', type=int, default=400)
    ap.add_argument('--move-time', type=float, default=3.0)
    args = ap.parse_args()

    path = args.model or default_model()
    net = Net()
    net.load_state_dict(torch.load(path, map_location='cpu', weights_only=True))
    net = as_evaluator(net)     # built once, so its position cache lasts the whole game
    print(f'az_engine: loaded {path}', file=sys.stderr, flush=True)

    # One request line in, one answer line out, for the whole game. Never read to EOF.
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            answer = choose(json.loads(line), net, args)
        except Exception as e:  # report and pass rather than crash the game process
            print(f'az_engine error: {e!r}', file=sys.stderr, flush=True)
            answer = {'move': -1}
        print(json.dumps(answer), flush=True)


if __name__ == '__main__':
    main()

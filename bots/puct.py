"""AlphaFlip's board encoding and PUCT search. No PyTorch here, so it also runs in the browser
(see web/pages). alphaflip.py describes how the generators work."""
import math

import numpy as np

from engine import BLACK, WHITE, OthelloGame


def encode(game: OthelloGame, b=None) -> np.ndarray:
    """The position as a 3x8x8 float array, from the mover's side: my discs, their discs, legal moves.
    `b` is game.board as an int8 array, if the caller already has it."""
    if b is None:
        b = np.array(game.board, dtype=np.int8)
    me = game.current_player
    legal = np.zeros((8, 8), np.float32)
    for r, c in game.legal_moves():
        legal[r, c] = 1.0
    return np.stack([b == me, b == -me, legal]).astype(np.float32)


class AFNode:
    __slots__ = ("state", "parent", "move", "mover", "P", "N", "W", "children")

    def __init__(self, P, parent=None, move=None, mover=0, state=None):
        self.state = state      # created lazily for children
        self.parent = parent
        self.move = move
        self.mover = mover      # colour that played `move` to reach this node
        self.P = P              # prior from the net
        self.N = 0
        self.W = 0.0            # total value from `mover`'s point of view
        self.children = []


def run(gen):
    """Drive a search generator to the end, evaluating each request as it comes; return its result."""
    try:
        req = next(gen)
        while True:
            ev, game = req
            req = gen.send(ev(game))
    except StopIteration as stop:
        return stop.value


def run_batch(gens):
    """Run several search generators side by side; return their results in order.

    Each generator runs until it needs a position its evaluator has not cached. Then all
    waiting positions go through the network together, one batch per evaluator.
    """
    gens = list(gens)
    results = [None] * len(gens)
    waiting = {}        # generator index -> (evaluator, cache key, board array, position)

    def advance(i, answer):
        gen = gens[i]
        try:
            req = gen.send(answer)
            while True:
                ev, pos = req
                key, b = ev.key(pos)
                hit = ev.cache.get(key)
                if hit is None:
                    waiting[i] = (ev, key, b, pos)
                    return
                req = gen.send(hit)
        except StopIteration as stop:
            results[i] = stop.value
            waiting.pop(i, None)

    for i in range(len(gens)):
        advance(i, None)
    while waiting:
        groups = {}
        for i, (ev, *_) in waiting.items():
            groups.setdefault(ev, []).append(i)
        for ev, idxs in groups.items():
            answers = ev.evaluate_many([waiting[i][1:] for i in idxs])
            for i, answer in zip(idxs, answers):
                advance(i, answer)
    return results


def expand_gen(node, ev):
    """Create node's children with softmax priors over its legal moves; return the net's value."""
    state = node.state
    logits, v = yield ev, state
    moves = state.legal_moves()
    z = logits[[r * 8 + c for r, c in moves]].astype(np.float64)
    p = np.exp(z - z.max())
    p /= p.sum()
    mover = state.current_player
    node.children = [AFNode(pi, node, m, mover) for m, pi in zip(moves, p.tolist())]
    return v


def select(node: AFNode, c_puct):
    sqrt_n = math.sqrt(node.N + 1)
    best, best_score = None, -1e9
    for ch in node.children:
        q = ch.W / ch.N if ch.N else 0.0
        score = q + (c_puct * ch.P * sqrt_n / (1 + ch.N))
        if score > best_score:
            best, best_score = ch, score
    return best


def search_gen(game, ev, sims, c_puct=1.5, dirichlet=None, rng=None):
    """Run `sims` PUCT simulations from `game`; return the root. `dirichlet=(eps, alpha)` adds root
    noise, drawn from `rng` (a numpy Generator; default: the global numpy random state)."""
    root = AFNode(1.0, state=game.copy())
    yield from expand_gen(root, ev)
    if dirichlet:
        eps, alpha = dirichlet
        noise = (rng or np.random).dirichlet([alpha] * len(root.children))
        for ch, n in zip(root.children, noise.tolist()):
            ch.P = ((1 - eps) * ch.P) + (eps * n)

    for _ in range(sims):
        yield from simulate_gen(root, ev, c_puct)
    return root


def simulate_gen(root, ev, c_puct=1.5):
    """One PUCT simulation: descend to a leaf, evaluate it, back the value up."""
    node, path = root, []
    while node.children:
        node = select(node, c_puct)
        if node.state is None:
            s = node.parent.state.copy()
            s.play_move(*node.move)
            node.state = s
        path.append(node)

    s = node.state
    if s.game_over():
        w = s.winner()
        color, v = BLACK, (1.0 if w == BLACK else -1.0 if w == WHITE else 0.0)
    else:
        color = s.current_player
        v = yield from expand_gen(node, ev)

    root.N += 1
    for n in path:
        n.N += 1
        n.W += v if n.mover == color else -v

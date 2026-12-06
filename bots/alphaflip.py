"""AlphaFlip: an AlphaZero-style bot. Board encoding, the policy/value network and PUCT search.

The search functions take an Evaluator (fast inference for a Net), or a Net, which they wrap.

The search is written as generators (expand_gen, simulate_gen, search_gen, AZBot.think) that
yield an (evaluator, position) request whenever they need the network and expect its
(logits, value) back. `run` answers each request at once, which gives the plain functions
(expand, simulate, search, calling an AZBot). `run_batch` instead runs many such generators
side by side and evaluates their requests together (Evaluator.evaluate_many), which is about
twice as fast per position.
"""
import math

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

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


# ---------------------------------------------------------------- network
class ResBlock(nn.Module):
    def __init__(self, ch):
        super().__init__()
        self.c1 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b1 = nn.BatchNorm2d(ch)
        self.c2 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b2 = nn.BatchNorm2d(ch)

    def forward(self, x):
        y = F.relu(self.b1(self.c1(x)))
        y = self.b2(self.c2(y))
        return F.relu(x + y)


class Net(nn.Module):
    def __init__(self, ch=64, blocks=6):
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(3, ch, 3, padding=1, bias=False), nn.BatchNorm2d(ch), nn.ReLU())
        self.body = nn.Sequential(*[ResBlock(ch) for _ in range(blocks)])
        self.p_conv = nn.Sequential(nn.Conv2d(ch, 2, 1, bias=False), nn.BatchNorm2d(2), nn.ReLU())
        self.p_fc = nn.Linear(2 * 64, 64)
        self.v_conv = nn.Sequential(nn.Conv2d(ch, 1, 1, bias=False), nn.BatchNorm2d(1), nn.ReLU())
        self.v_fc1 = nn.Linear(64, 64)
        self.v_fc2 = nn.Linear(64, 1)

    def forward(self, x):
        h = self.body(self.stem(x))
        logits = self.p_fc(self.p_conv(h).flatten(1))
        v = torch.tanh(self.v_fc2(F.relu(self.v_fc1(self.v_conv(h).flatten(1)))))
        return logits, v.squeeze(-1)


def _fold(conv, bn):
    """Conv weight and bias with an eval-mode BatchNorm folded in."""
    scale = bn.weight / torch.sqrt(bn.running_var + bn.eps)
    return (conv.weight * scale[:, None, None, None]).contiguous(), bn.bias - bn.running_mean * scale


class Evaluator:
    """Fast single-position inference for a Net, for search.

    It folds batch norm into the convolutions, skips autograd and module overhead, and caches
    results by position: a search revisits many of the positions the previous move's search
    evaluated. It copies the weights when created, so make a new one after they change.
    """

    def __init__(self, net, cache_size=50_000):
        net.eval()
        with torch.no_grad():
            self.stem = _fold(net.stem[0], net.stem[1])
            self.blocks = [(_fold(b.c1, b.b1), _fold(b.c2, b.b2)) for b in net.body]
            self.p_conv = _fold(net.p_conv[0], net.p_conv[1])
            self.v_conv = _fold(net.v_conv[0], net.v_conv[1])
            self.p_fc = (net.p_fc.weight.clone(), net.p_fc.bias.clone())
            self.v_fc1 = (net.v_fc1.weight.clone(), net.v_fc1.bias.clone())
            self.v_fc2 = (net.v_fc2.weight.clone(), net.v_fc2.bias.clone())
        self.cache = {}
        self.cache_size = cache_size

    @torch.inference_mode()
    def forward(self, x):
        """Policy logits and values for a batch of encoded positions (N, 3, 8, 8)."""
        h = F.relu(F.conv2d(x, *self.stem, padding=1))
        for (w1, b1), (w2, b2) in self.blocks:
            y = F.relu(F.conv2d(h, w1, b1, padding=1))
            h = F.relu(h + F.conv2d(y, w2, b2, padding=1))
        logits = F.linear(F.relu(F.conv2d(h, *self.p_conv)).flatten(1), *self.p_fc)
        v = F.relu(F.linear(F.relu(F.conv2d(h, *self.v_conv)).flatten(1), *self.v_fc1))
        return logits, torch.tanh(F.linear(v, *self.v_fc2)).squeeze(-1)

    @staticmethod
    def key(game):
        """(cache key, board as an int8 array) for a position."""
        b = np.array(game.board, dtype=np.int8)
        return b.tobytes() + (b"b" if game.current_player > 0 else b"w"), b

    def __call__(self, game):
        """Policy logits (64,) and value in [-1, 1] for the player to move."""
        key, b = self.key(game)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        return self.evaluate_many([(key, b, game)])[0]

    def evaluate_many(self, requests):
        """Evaluate (key, board array, game) requests, from Evaluator.key, as one batch."""
        out, todo, rows = [None] * len(requests), {}, []
        for i, (key, b, game) in enumerate(requests):
            hit = self.cache.get(key)
            if hit is not None:
                out[i] = hit
            elif key in todo:
                todo[key].append(i)
            else:
                todo[key] = [i]
                rows.append(encode(game, b))
        if rows:
            logits, v = self.forward(torch.from_numpy(np.stack(rows)))
            logits, v = logits.numpy(), v.tolist()
            if len(self.cache) + len(rows) > self.cache_size:
                self.cache.clear()
            for j, (key, idxs) in enumerate(todo.items()):
                res = self.cache[key] = (logits[j], v[j])
                for i in idxs:
                    out[i] = res
        return out


def as_evaluator(net):
    return net if isinstance(net, Evaluator) else Evaluator(net)


def predict(net, game):
    """Policy logits (64,) and value in [-1, 1] for the player to move."""
    return as_evaluator(net)(game)


# ----------------------------------------------------------------- search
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


def expand(node, ev):
    return run(expand_gen(node, as_evaluator(ev)))


def search(game, ev, sims, c_puct=1.5, dirichlet=None, rng=None):
    return run(search_gen(game, as_evaluator(ev), sims, c_puct, dirichlet, rng))


def simulate(root, ev, c_puct=1.5):
    return run(simulate_gen(root, as_evaluator(ev), c_puct))


expand.__doc__, search.__doc__, simulate.__doc__ = expand_gen.__doc__, search_gen.__doc__, simulate_gen.__doc__


def visit_policy(root, temp):
    """Root visit counts as a 64-long distribution, sharpened by temperature (0 = argmax)."""
    pi = np.zeros(64, np.float64)
    for ch in root.children:
        pi[ch.move[0] * 8 + ch.move[1]] = ch.N

    if temp < 1e-3:
        out = np.zeros(64)
        out[pi.argmax()] = 1.0
        return out

    pi = pi ** (1.0 / temp)
    return pi / pi.sum()


class AZBot:
    """bot(game) -> (row, col): the most-visited move after `sims` simulations.
    `think(game)` is the same search as a generator, for batched play."""

    def __init__(self, net, sims=100):
        self.ev = as_evaluator(net)
        self.sims = sims

    def think(self, game):
        root = yield from search_gen(game, self.ev, self.sims)
        return max(root.children, key=lambda c: c.N).move

    def __call__(self, game):
        return run(self.think(game))


def az_bot(net, sims=100):
    """An AZBot: a bot(game) -> (row, col) that plays the most-visited move after `sims` simulations."""
    return AZBot(net, sims)

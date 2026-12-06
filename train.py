"""Self-play training loop for the AlphaZero-style Othello bot.

Run:  python train.py
Resume: python train.py --resume checkpoints/az_latest.pt
Into another folder: python train.py --out runs/my_run

Self-play and the benchmark run in a pool of worker processes. Each worker plays a chunk of
games side by side and evaluates their network positions in batches (bots.alphaflip.run_batch).
"""
import argparse
import glob
import os
import random
import re
from collections import deque
from multiprocessing import Pool
from time import perf_counter

import numpy as np
import torch
import torch.nn.functional as F

from engine import EMPTY, OthelloGame
from bots.alphaflip import Evaluator, Net, encode, run_batch, search_gen, visit_policy, az_bot

CHECKPOINT_DIR = "checkpoints"
TEMP_MOVES = 12             # plies sampled at temperature 1 before playing the most-visited move
BUFFER_SIZE = 100_000
BATCH_GAMES = 16            # most games a worker plays side by side
BENCH_OPPONENTS = ("minimax-positional-4", "mcts-100")


def _chunks(items, n):
    """Split items into n nearly equal contiguous chunks (fewer if there are fewer items)."""
    size = -(-len(items) // n)
    return [items[i:i + size] for i in range(0, len(items), size)]


def _load(state_dict):
    net = Net()
    net.load_state_dict(state_dict)
    return net


# ---------------------------------------------------------------- self-play
def _init_worker():
    torch.set_num_threads(1)


def self_play_gen(ev, sims, rng, temp_moves):
    """One self-play game as a search generator; returns its (position, policy, result) examples."""
    g, hist, ply = OthelloGame(), [], 0
    while not g.game_over():
        root = yield from search_gen(g, ev, sims, dirichlet=(0.25, 0.3), rng=rng)
        pi_target = visit_policy(root, 1.0)                                # train on visit counts
        pi_move = visit_policy(root, 1.0 if ply < temp_moves else 0.0)     # temperature only picks the move
        hist.append((encode(g), pi_target.astype(np.float32), g.current_player))
        move = divmod(int(rng.choice(64, p=pi_move)), 8)
        g.play_move(*move)
        ply += 1

    w = g.winner()
    return [(x, pi, 0.0 if w == EMPTY else (1.0 if w == p else -1.0)) for x, pi, p in hist]


def self_play_batch(args):
    """Worker task: play one self-play game per seed, side by side. Each game has its own RNG."""
    state_dict, sims, seeds, temp_moves = args
    ev = Evaluator(_load(state_dict))
    games = run_batch(self_play_gen(ev, sims, np.random.default_rng(seed), temp_moves) for seed in seeds)
    return [ex for game in games for ex in game]


# ----------------------------------------------------------------- training
def augment(x, pi):
    """Random one of the 8 board symmetries (the rules are fully symmetric)."""
    k = random.randrange(4)
    x, p = np.rot90(x, k, axes=(1, 2)), np.rot90(pi.reshape(8, 8), k)
    if random.random() < 0.5:
        x, p = x[:, :, ::-1], p[:, ::-1]
    return np.ascontiguousarray(x), np.ascontiguousarray(p).reshape(64)


def train_steps(net, opt, buf, steps, bs=256):
    net.train()
    tot_p = tot_v = 0.0
    for _ in range(steps):
        batch = random.sample(buf, min(bs, len(buf)))
        xs, ps, zs = [], [], []
        for x, pi, z in batch:
            x, pi = augment(x, pi)
            xs.append(x); ps.append(pi); zs.append(z)
        x = torch.from_numpy(np.stack(xs))
        pi = torch.from_numpy(np.stack(ps))
        z = torch.tensor(zs, dtype=torch.float32)

        logits, v = net(x)
        loss_p = -(pi * F.log_softmax(logits, dim=1)).sum(1).mean()
        loss_v = F.mse_loss(v, z)
        opt.zero_grad()
        (loss_p + loss_v).backward()
        opt.step()
        tot_p += loss_p.item(); tot_v += loss_v.item()
    return tot_p / steps, tot_v / steps


# --------------------------------------------------------------- benchmark
def bench_batch(args):
    """Worker task: play the net against one opponent, with A_black taken from `flags`."""
    state_dict, sims, opponent, flags, seed = args
    from arena import play_batch, get_bot
    random.seed(seed)                       # the random opening moves
    me = az_bot(_load(state_dict), sims)
    return opponent, play_batch([(me, get_bot(opponent), black) for black in flags])


def benchmark(net, pool, workers, sims=100, games=40):
    """Play the net against each of BENCH_OPPONENTS, `games` games each, on the worker pool.
    Returns (net wins, opponent wins, draws) per opponent."""
    sd = {k: v.detach().cpu() for k, v in net.state_dict().items()}
    flags = [i % 2 == 0 for i in range(games)]
    per_opp = max(1, workers // len(BENCH_OPPONENTS))
    jobs = [(sd, sims, opp, chunk, random.randrange(2**31))
            for opp in BENCH_OPPONENTS for chunk in _chunks(flags, per_opp)]
    res = {opp: [] for opp in BENCH_OPPONENTS}
    for opp, results in pool.imap_unordered(bench_batch, jobs):
        res[opp] += results
    return {opp: (r.count("A"), r.count("B"), r.count("draw")) for opp, r in res.items()}


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iters", type=int, default=100, help="iterations to run")
    ap.add_argument("--games", type=int, default=128, help="self-play games per iteration")
    ap.add_argument("--sims", type=int, default=100, help="PUCT simulations per move in self-play")
    ap.add_argument("--steps", type=int, default=200, help="gradient steps per iteration")
    ap.add_argument("--workers", type=int, default=None, help="self-play processes (default: all CPUs)")
    ap.add_argument("--bench-every", type=int, default=10,
                    help="benchmark against minimax-positional-4 and mcts-100 every N iterations")
    ap.add_argument("--save-every", type=int, default=5,
                    help="save a numbered checkpoint az_iterN.pt every N iterations")
    ap.add_argument("--out", default=CHECKPOINT_DIR, metavar="DIR",
                    help=f"folder for checkpoints (default: {CHECKPOINT_DIR})")
    ap.add_argument("--resume", default=None, metavar="PATH", help="weights to continue training from")
    args = ap.parse_args()
    workers = args.workers or os.cpu_count() or 1
    out = args.out
    torch.set_num_threads(os.cpu_count() or 1)     # gradient steps run while the workers are idle

    net = Net()
    if args.resume:
        net.load_state_dict(torch.load(args.resume, map_location="cpu", weights_only=True))
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-4)
    buf = deque(maxlen=BUFFER_SIZE)

    # Number new checkpoints after the highest existing az_iterN.pt, so a resumed run never overwrites old ones.
    os.makedirs(out, exist_ok=True)
    done = [int(m.group(1)) for p in glob.glob(os.path.join(out, "az_iter*.pt"))
            if (m := re.fullmatch(r"az_iter(\d+)\.pt", os.path.basename(p)))]
    start = max(done, default=0) if args.resume else 0
    if not args.resume and done:
        print(f"warning: fresh run will overwrite {out}/az_iter*.pt (highest is {max(done)}); "
              "pass --resume to continue numbering", flush=True)
    if start:
        print(f"resuming: new checkpoints start at az_iter{start + 1}.pt", flush=True)

    # Chunks of at most BATCH_GAMES, and at least one per worker.
    n_chunks = max(workers, -(-args.games // BATCH_GAMES))
    run_start = perf_counter()
    with Pool(workers, initializer=_init_worker) as pool:
        for it in range(start + 1, start + args.iters + 1):
            t0 = perf_counter()
            sd = {k: v.detach().cpu() for k, v in net.state_dict().items()}
            seeds = [random.randrange(2**31) for _ in range(args.games)]
            jobs = [(sd, args.sims, chunk, TEMP_MOVES) for chunk in _chunks(seeds, n_chunks)]
            for examples in pool.imap_unordered(self_play_batch, jobs):
                buf.extend(examples)
            t_sp = perf_counter() - t0

            t1 = perf_counter()
            lp, lv = train_steps(net, opt, buf, args.steps)
            t_train = perf_counter() - t1
            torch.save(net.state_dict(), os.path.join(out, "az_latest.pt"))
            print(f"iter {it}: buffer={len(buf)} selfplay={t_sp:.0f}s train={t_train:.0f}s "
                  f"policy_loss={lp:.3f} value_loss={lv:.3f} elapsed={(perf_counter() - run_start) / 60:.0f}m",
                  flush=True)

            if it % args.save_every == 0:
                torch.save(net.state_dict(), os.path.join(out, f"az_iter{it}.pt"))
            if it % args.bench_every == 0:
                t2 = perf_counter()
                result = benchmark(net, pool, workers)
                print(f"  benchmark (net wins, opp wins, draws): {result} in {perf_counter() - t2:.0f}s",
                      flush=True)


if __name__ == "__main__":
    main()

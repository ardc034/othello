"""Bot-vs-bot tournaments and checkpoint head-to-head comparisons.

Games run in parallel worker processes, one per CPU. Each worker plays a chunk of games side by
side and evaluates the positions their AlphaFlip searches need as one batch (see play_batch).

    python arena.py                        # run the pairings in `to_play` at the bottom
    python arena.py --compare NEW.pt OLD.pt --sims 100 --games 100
    python arena.py --curve --games 40     # learning curve over checkpoints/az_iterN.pt
"""
import argparse
import csv
import glob
import os
import re
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
from itertools import combinations, product
from math import log10
from random import choice
from time import perf_counter

import torch

from engine import BLACK, EMPTY, OthelloGame
from bots import minimax, minimax_positional, mcts, az_bot
from bots.alphaflip import Net, run, run_batch


DATA_DIR = "data"
CHECKPOINT_DIR = "checkpoints"
# Default AlphaFlip weights: the latest training checkpoint, else the tracked az_final.pt.
_LATEST = os.path.join(CHECKPOINT_DIR, "az_latest.pt")
AZ_MODEL = _LATEST if os.path.isfile(_LATEST) else "az_final.pt"


# A bot is a function bot(game) -> (row, col), called only when the game is not over. AlphaFlip
# bots (bots.alphaflip.AZBot) also have think(game), the same search as a generator.
def random_bot(game: OthelloGame):
    return choice(game.legal_moves())


def minimax_bot(game):
    return minimax(game, game.current_player, 4)[1]


def minimax_positional_bot(game):
    return minimax_positional(game, game.current_player, 4)[1]


def mcts_stager(n):
    return lambda game: mcts(game, n)


@lru_cache(maxsize=None)
def load_net(path):
    """Load a Net from a .pt state dict; cached so each process reads a file once."""
    net = Net()
    net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    net.eval()
    return net


def play_gen(botA, botB, A_black, openings=4):
    """play() as a generator that passes on the network requests of AlphaFlip bots."""
    game = OthelloGame()

    for _ in range(openings):
        if game.game_over():
            break
        game.play_move(*choice(game.legal_moves()))

    black, white = (botA, botB) if A_black else (botB, botA)

    while not game.game_over():
        bot = black if game.current_player == BLACK else white
        think = getattr(bot, "think", None)
        move = (yield from think(game)) if think else bot(game)
        game.play_move(*move)

    winner = game.winner()
    if winner == EMPTY:
        return "draw"
    win_bot = black if winner == BLACK else white
    return "A" if win_bot is botA else "B"


def play(botA, botB, A_black, openings=4):
    """Play one game after `openings` random moves. Returns "A", "B" or "draw"."""
    return run(play_gen(botA, botB, A_black, openings))


def play_batch(jobs, openings=4):
    """Play several games side by side; each job is (botA, botB, A_black). Returns their results.
    AlphaFlip positions from all the games are evaluated together (bots.alphaflip.run_batch)."""
    return run_batch(play_gen(a, b, black, openings) for a, b, black in jobs)


def match(botA, botB, n=200):
    return [play(botA, botB, i % 2) for i in range(n)]


def record_match_result(result: list, botA: str, botB: str, elapsed: float, label="elapsed"):
    line = "---------------"
    return (
        f"{line}\n{botA}: {result.count('A')}\n"
        f"{botB}: {result.count('B')}\n"
        f"draw: {result.count('draw')}\n"
        f"{label}: {elapsed:.2f} seconds\n"
    )


str_to_bot = {
    "random": random_bot,
    "minimax-4": minimax_bot,
    "minimax-positional-4": minimax_positional_bot,
    "mcts-10": mcts_stager(10),
    "mcts-50": mcts_stager(50),
    "mcts-100": mcts_stager(100),
}


def get_bot(name):
    """Look up a bot by name. Besides the names in str_to_bot this accepts:
      "az-N"                  AlphaFlip (AZ_MODEL) at N simulations
      "path/to/file.pt@sims"  any checkpoint (sims defaults to 100)
    Network bots are built on first use and cached."""
    if name not in str_to_bot:
        prefix, _, n = name.partition("-")
        if prefix == "az" and n.isdigit():
            str_to_bot[name] = az_bot(load_net(AZ_MODEL), int(n))
        else:
            path, _, sims = name.partition("@")
            str_to_bot[name] = az_bot(load_net(path), int(sims) if sims else 100)
    return str_to_bot[name]


def _init_worker():
    torch.set_num_threads(1)    # one process per CPU, so one thread each


def play_named_batch(jobs):
    """Worker task: play_batch over (bot name, bot name, A_black) jobs.
    Returns (name A, name B, result, seconds) per game, the chunk's time split evenly."""
    start = perf_counter()
    results = play_batch([(get_bot(a), get_bot(b), black) for a, b, black in jobs])
    each = (perf_counter() - start) / len(jobs)
    return [(a, b, result, each) for (a, b, _), result in zip(jobs, results)]


def run_tournament(pairs, out, games=200, workers=None, batch=16, out_dir=DATA_DIR):
    """Play each (bot name, bot name) pairing `games` times; append each record to <out_dir>/<out>.

    Games go to `workers` processes (default: one per CPU) in chunks of up to `batch` games
    played side by side; chunks shrink when there are too few games to keep every worker busy."""
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, out)

    results = {pair: [] for pair in pairs}
    game_time = {pair: 0.0 for pair in pairs}

    tournament_start = perf_counter()
    print(f"start: {len(pairs)} pairings x {games} games", flush=True)

    workers = workers or os.cpu_count() or 1
    jobs = [(str_a, str_b, i % 2 == 0) for str_a, str_b in pairs for i in range(games)]
    size = max(1, min(batch, -(-len(jobs) // (2 * workers))))
    chunks = [jobs[i:i + size] for i in range(0, len(jobs), size)]

    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as ex:
        futures = [ex.submit(play_named_batch, chunk) for chunk in chunks]
        for fut in as_completed(futures):
            for str_a, str_b, result, elapsed in fut.result():
                pair = (str_a, str_b)
                results[pair].append(result)
                game_time[pair] += elapsed

                if len(results[pair]) == games:
                    wall = perf_counter() - tournament_start
                    print(f"{str_a} vs {str_b} finished at {wall:.2f}s "
                          f"(game time {game_time[pair]:.2f}s)", flush=True)
                    with open(out, "a", encoding="utf-8") as f:
                        f.write(record_match_result(results[pair], str_a, str_b, game_time[pair],
                                                    label="game time (parallel, summed)"))

    print(f"done in {perf_counter() - tournament_start:.2f} seconds", flush=True)
    return results


def compare(new, old, sims=100, games=100, workers=None, out="checkpoint_compare.txt"):
    """Head-to-head between two checkpoints at the same search size; prints the new one's score."""
    a, b = f"{new}@{sims}", f"{old}@{sims}"
    res = run_tournament([(a, b)], out, games, workers)[(a, b)]
    w, l, d = res.count("A"), res.count("B"), res.count("draw")
    score, ci = _score(w, l, d)
    elo = 400 * log10(score / (1 - score)) if 0 < score < 1 else float("inf") if score else float("-inf")
    print(f"\n{new} vs {old} at {sims} sims: {w}W {l}L {d}D  score {score:.1%} "
          f"(+/- {ci:.1%})  ~{elo:+.0f} Elo")
    if score - ci > 0.5:
        verdict = "new is clearly stronger: keep training"
    elif score + ci < 0.5:
        verdict = "new is weaker: check training settings"
    else:
        verdict = "no clear difference: play more games, or training has stalled"
    print(verdict)
    return score


def _score(w, l, d):
    """Score (wins + half the draws) / games, and the half-width of its 95% interval."""
    n = w + l + d
    score = (w + 0.5 * d) / n
    return score, 1.96 * (score * (1 - score) / n) ** 0.5


def learning_curve(every=5, sims=100, games=40, opponents=("minimax-positional-4", "mcts-100"),
                   workers=None, name="learning_curve", ckpt_dir=CHECKPOINT_DIR, out_dir=DATA_DIR):
    """Play every <ckpt_dir>/az_iterN.pt with N divisible by `every` (at `sims` simulations)
    against each opponent, then save <out_dir>/<name>.csv and plot <out_dir>/<name>.png.

    Each checkpoint/opponent pairing is `games` games with colors alternating. Match records are
    also appended to <out_dir>/<name>.txt. Returns the path of the plot."""
    ckpts = []
    for path in glob.glob(os.path.join(ckpt_dir, "az_iter*.pt")):
        m = re.fullmatch(r"az_iter(\d+)\.pt", os.path.basename(path))
        if m and int(m.group(1)) % every == 0:
            ckpts.append((int(m.group(1)), path))
    if not ckpts:
        raise FileNotFoundError(f"no {ckpt_dir}/az_iterN.pt with N divisible by {every}")
    ckpts.sort()
    print("checkpoints:", ", ".join(str(it) for it, _ in ckpts), flush=True)

    pairs = [(f"{path}@{sims}", opp) for _, path in ckpts for opp in opponents]
    results = run_tournament(pairs, f"{name}.txt", games, workers, out_dir=out_dir)

    csv_path = os.path.join(out_dir, f"{name}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["iteration", "opponent", "sims", "wins", "losses", "draws", "score", "ci95"])
        for it, path in ckpts:
            for opp in opponents:
                res = results[(f"{path}@{sims}", opp)]
                w, l, d = res.count("A"), res.count("B"), res.count("draw")
                score, ci = _score(w, l, d)
                writer.writerow([it, opp, sims, w, l, d, f"{score:.4f}", f"{ci:.4f}"])
    print(f"wrote {csv_path}", flush=True)
    return plot_learning_curve(csv_path)


def plot_learning_curve(csv_path=os.path.join(DATA_DIR, "learning_curve.csv"), png_path=None):
    """Plot a CSV written by learning_curve: score against each opponent by training iteration,
    with a shaded 95% interval. Saves next to the CSV by default; returns the PNG path."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    series = {}
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            s = series.setdefault(row["opponent"], {"it": [], "score": [], "ci": [], "sims": row["sims"]})
            s["it"].append(int(row["iteration"]))
            s["score"].append(float(row["score"]))
            s["ci"].append(float(row["ci95"]))

    text, muted, grid, surface = "#191919", "#666666", "#e5e5e5", "#ffffff"
    colors = ["#257de0", "#f47230", "#00b894"]     # categorical slots 1-3, in fixed order
    markers = ["o", "s", "D"]                      # shape as a second cue besides color

    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    fig.patch.set_facecolor(surface)
    ax.set_facecolor(surface)
    ax.axhline(0.5, color=muted, linewidth=1)
    ax.text(0.003, 0.5, "even", color=muted, fontsize=9, va="bottom", transform=ax.get_yaxis_transform())

    last_x = max(max(s["it"]) for s in series.values())
    lowest = min(max(0.0, v - c) for s in series.values() for v, c in zip(s["score"], s["ci"]))
    y_min = max(0.0, min(0.45, lowest - 0.05))      # keep the 50% line in view
    y_max = 1.02

    # End labels: spread them apart where lines finish close together, with a leader line
    # back to each line's last point.
    ends = sorted(((s["score"][-1], opp) for opp, s in series.items()), reverse=True)
    gap = 0.06 * (y_max - y_min)
    label_y, prev = {}, None
    for y, opp in ends:
        y = min(y, y_max - gap / 2) if prev is None else min(y, prev - gap)
        label_y[opp] = prev = y

    for i, (opp, s) in enumerate(series.items()):
        color = colors[i % len(colors)]
        lo = [max(0.0, v - c) for v, c in zip(s["score"], s["ci"])]
        hi = [min(1.0, v + c) for v, c in zip(s["score"], s["ci"])]
        ax.fill_between(s["it"], lo, hi, color=color, alpha=0.12, linewidth=0)
        ax.plot(s["it"], s["score"], color=color, linewidth=2, solid_joinstyle="round",
                solid_capstyle="round", marker=markers[i % len(markers)], markersize=7,
                markeredgecolor=surface, markeredgewidth=2, label=f"vs {opp}")
        ax.annotate(f"vs {opp}  {s['score'][-1]:.0%}", (s["it"][-1], s["score"][-1]),
                    xytext=(s["it"][-1] + 0.04 * last_x, label_y[opp]), textcoords="data",
                    va="center", fontsize=9, color=text,
                    arrowprops=dict(arrowstyle="-", color=muted, linewidth=1, shrinkA=2, shrinkB=5))

    sims = next(iter(series.values()))["sims"]
    ax.set_title(f"AlphaFlip learning curve ({sims} simulations per move)", loc="left",
                 color=text, fontsize=13, pad=12)
    ax.set_xlabel("Training iteration", color=muted)
    ax.set_ylabel("Score (wins + ½ draws)", color=muted)
    ax.set_ylim(y_min, y_max)
    ax.set_xlim(0, last_x * 1.32)
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.grid(axis="y", color=grid, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(grid)
    ax.tick_params(colors=muted, length=0)
    ax.legend(loc="lower right", frameon=False, labelcolor=text)
    fig.text(0.01, 0.01, "Shaded band: 95% interval. Each game opens with 4 random moves; colors alternate.",
             color=muted, fontsize=8)
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    png_path = png_path or os.path.splitext(csv_path)[0] + ".png"
    fig.savefig(png_path, facecolor=surface)
    plt.close(fig)
    print(f"wrote {png_path}", flush=True)
    return png_path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--compare", nargs=2, metavar=("NEW", "OLD"), help="two .pt checkpoints to play head-to-head")
    ap.add_argument("--curve", action="store_true",
                    help="learning curve: every --every-th az_iterN.pt vs minimax-positional-4 and mcts-100")
    ap.add_argument("--every", type=int, default=5, help="checkpoint spacing with --curve")
    ap.add_argument("--dir", default=None, metavar="DIR",
                    help=f"with --curve: read checkpoints from DIR and write the results there "
                         f"(default: read {CHECKPOINT_DIR}/, write {DATA_DIR}/)")
    ap.add_argument("--sims", type=int, default=100, help="AlphaFlip simulations per move (--compare, --curve)")
    ap.add_argument("--games", type=int, default=None,
                    help="games per pairing (default 100 with --compare, 40 with --curve)")
    ap.add_argument("--workers", type=int, default=None,
                    help="worker processes (default: one per CPU)")
    cli = ap.parse_args()
    if cli.compare:
        compare(*cli.compare, sims=cli.sims, games=cli.games or 100, workers=cli.workers)
        raise SystemExit
    if cli.curve:
        dirs = {"ckpt_dir": cli.dir, "out_dir": cli.dir} if cli.dir else {}
        learning_curve(cli.every, cli.sims, cli.games or 40, workers=cli.workers, **dirs)
        raise SystemExit

    field = ["az-100", "mcts-100", "minimax-positional-4", "minimax-4", "random"]
    to_play = list(combinations(field, 2))
    to_play += list(product(["az-400"], ["minimax-positional-4", "mcts-100", "az-100"]))
    run_tournament(to_play, "results_final.txt", 200)

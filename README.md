# Othello

Othello with minimax, MCTS, and **AlphaFlip**, an AlphaZero-style bot (residual network + PUCT) trained by self-play. Includes a web app, a bot arena, and a FlipSight online-match connector.

| Path | Contents |
| --- | --- |
| `engine.py` | Rules (`OthelloGame`) |
| `bots/` | `minimax.py`, `mcts.py`, `alphaflip.py` (network, `az_bot`), `puct.py` (PUCT search) |
| `train.py` | Self-play training |
| `arena.py` | Tournaments, checkpoint comparisons, learning curves |
| `web/` | Web app, which runs entirely in the browser; `pages/build.py` builds it |
| `tools/` | FlipSight connector and AlphaFlip engine |
| `az_final.pt` | Tracked trained weights (iteration 150) |
| `checkpoints/` | Training output, untracked |
| `data/` | Results and learning curve |

## Setup

```bash
pip install -r requirements.txt    # Python 3.9+; run everything from the project root
```

**Default model:** `checkpoints/az_latest.pt` if it exists, else `az_final.pt`. Pass a path explicitly to use another.

**Board:** `game.board[row][col]` holds `BLACK = 1`, `WHITE = -1` or `EMPTY = 0`. Row 0 is rank 1 and column 0 is file a. Games start from the standard position: d4 and e5 black, e4 and d5 white.

## Play

Online at https://ardc034.github.io/othello/, or locally:

```bash
python web/pages/build.py
python -m http.server -d _site    # then open http://127.0.0.1:8000
```

There is no game server: Pyodide runs the Python code in a web worker, and ONNX Runtime Web runs the network, exported from `az_final.pt`.

Choose the bot, its strength, and whether you go first (black) or second (white). Changing the bot or strength applies from its next move; changing the order starts a new game.

| Bot | Strength setting | Default | Max |
| --- | --- | --- | --- |
| AlphaFlip (`az_final.pt`) | Simulations | 400 | 2000 |
| AlphaFlip + endgame solver | Simulations | 400 | 2000 |
| MCTS | Iterations | 1000 | 10000 |
| Minimax (positional) | Search depth | 4 | 7 |
| Minimax (disc count) | Search depth | 4 | 7 |

Bots and limits are defined in `BOTS` in `web/pages/browser.py`. AlphaFlip + endgame solver switches to full-depth disc-count minimax with 10 or fewer empty squares. The webpage runs in Pyodide, so this bot uses the Python solver instead of launching the native C++ executable.

`.github/workflows/pages.yml` builds and deploys the site to GitHub Pages on every push to `main` (needs Settings > Pages > Source: GitHub Actions).

## Train

Input: own discs, opponent discs, legal moves (3×8×8). Network: 64-channel stem, 6 residual blocks, policy + value heads. Each iteration plays self-play games in parallel workers (Dirichlet root noise, temperature 1 for 12 plies), trains with AdamW on symmetry-augmented samples from a 100k replay buffer, and saves `az_latest.pt` (plus `az_iterN.pt` every `--save-every`).

```bash
python train.py                                     # fresh run (overwrites az_iter*.pt)
python train.py --resume checkpoints/az_latest.pt   # continue numbering
```

Flags: `--iters` (100), `--games` (128), `--sims` (100), `--steps` (200), `--workers` (all CPUs), `--save-every` (5), `--bench-every` (10), `--out` (`checkpoints`), `--resume`. About 2.5 min per iteration on a 4-core laptop.
Note: `--resume` _does not_ save the buffer of games; instead it only loads the weights from the most recent checkpoint.

## Arena

```bash
python arena.py --compare A.pt B.pt --sims 100 --games 100   # record, Elo, verdict
python arena.py --curve                                      # learning curve -> data/learning_curve.*
python arena.py                                              # tournament: edit to_play at the bottom
```

Bot names: `random`, `minimax-4`, `minimax-positional-4`, `mcts-N`, `az-N` (default model, N sims), `path.pt@sims`.

Native Python bots, including `az_bot` and the FlipSight `az_engine`, search with PUCT until 10 or fewer empty squares remain, then use the exact C++ solver. Build it once from the project root:

```bash
# Windows (g++ with C++20)
g++ -std=c++20 -O2 .\cpp_solver\solver.cpp -o .\cpp_solver\solver.exe

# Linux/macOS
g++ -std=c++20 -O2 cpp_solver/solver.cpp -o cpp_solver/solver
```

The browser's AlphaFlip + endgame solver option uses Python full-depth minimax instead, because it runs in Pyodide.

## Tests

```bash
python -m unittest
```

## Results

![AlphaFlip learning curve](data/learning_curve.png)

200-game matches with `az_final.pt` (`data/results_final.txt`; wins–draws-losses (draws)):

| Match | Result |
| --- | --- |
| `az-100` vs `mcts-100` | 198–1-1 |
| `az-100` vs `minimax-positional-4` | 186–3-11 |
| `az-100` vs `minimax-4` | 192–0-8 |
| `az-400` vs `minimax-positional-4` | 196–0-4 |
| `az-400` vs `az-100` | 162–9-29 |
| `mcts-100` vs `minimax-positional-4` | 109–6-85 |
| `minimax-positional-4` vs `minimax-4` | 171–2-27 |

AlphaFlip wins over 93% against all classical bots tested against with 100 sims.

Also, when ran on [OthelloClub's](https://othelloclub.com/en) [FlipLab](https://othelloclub.com/en/flipsight/lab) under the name _othell0_, AlphaFlip (using az_latest.pt) peaked at a rating of 2096 (Glicko-2) on 12/5/2026.

## FlipSight

```bash
export FS_BOT_TOKEN=...    # PowerShell: $env:FS_BOT_TOKEN = "..."  (never commit it)
python tools/bot_match_client.py --engine "python tools/az_engine.py" --threads-total 1 --engine-name AlphaFlip
```

`az_engine.py` options: `--model PATH`, `--sims N` (400), `--move-time S` (3.0).
The v1.7 connector uses one engine process for both games in a bot match; AlphaFlip answers the two games one at a time and uses one thread total.
It accepts only standard matches with a 60-second clock and rejects other incoming matches.
If a non-matching game is already running, the connector skips its moves.

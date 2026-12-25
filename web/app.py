from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

import torch
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from bots import az_bot, mcts, minimax, minimax_positional
from bots.alphaflip import Evaluator, Net
from engine import BLACK, WHITE, OthelloGame

ROOT = Path(__file__).resolve().parent.parent
latest = ROOT / "checkpoints" / "az_latest.pt"
model_path = latest if latest.is_file() else ROOT / "az_final.pt"

net = Net()
net.load_state_dict(torch.load(model_path, map_location="cpu", weights_only=True))
evaluator = Evaluator(net)
search_lock = Lock()

# "strength" is simulations, iterations or search depth, depending on the bot.
# choose(game, strength) -> (row, col)
BOTS = {
    "alphaflip": {
        "name": "AlphaFlip", "strength": "Simulations", "default": 400, "max": 2000,
        "choose": lambda game, n: az_bot(evaluator, n)(game),
    },
    "mcts": {
        "name": "MCTS", "strength": "Iterations", "default": 1000, "max": 10000,
        "choose": mcts,
    },
    "minimax-positional": {
        "name": "Minimax (positional)", "strength": "Search depth", "default": 4, "max": 7,
        "choose": lambda game, n: minimax_positional(game, game.current_player, n)[1],
    },
    "minimax": {
        "name": "Minimax (disc count)", "strength": "Search depth", "default": 4, "max": 7,
        "choose": lambda game, n: minimax(game, game.current_player, n)[1],
    },
}

app = FastAPI(title="Othello")

Row = Annotated[list[Literal[-1, 0, 1]], Field(min_length=8, max_length=8)]


class Position(BaseModel):
    board: Annotated[list[Row], Field(min_length=8, max_length=8)]
    player: Literal[-1, 1]


class PlayRequest(Position):
    row: int = Field(ge=0, le=7)
    col: int = Field(ge=0, le=7)


class BotRequest(Position):
    bot: str = "alphaflip"
    strength: int = Field(default=400, ge=1)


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


@app.get("/api/bots")
def list_bots():
    return {
        key: {k: v for k, v in bot.items() if k != "choose"}
        for key, bot in BOTS.items()
    }


@app.get("/api/new")
def new_game():
    return to_json(OthelloGame())

@app.post("/api/play")
def play(req: PlayRequest):
    game = OthelloGame(req.board, req.player)
    try:
        game.play_move(req.row, req.col)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return to_json(game, (req.row, req.col))


@app.post("/api/bot")
def bot_move(req: BotRequest):
    bot = BOTS.get(req.bot)
    if bot is None:
        raise HTTPException(400, "unknown bot")
    if req.strength > bot["max"]:
        raise HTTPException(400, f"{bot['strength'].lower()} must be at most {bot['max']}")
    game = OthelloGame(req.board, req.player)
    if not game.has_move(req.player):
        raise HTTPException(400, "no legal moves")
    with search_lock:
        move = bot["choose"](game, req.strength)
    game.play_move(*move)
    return to_json(game, move)

app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
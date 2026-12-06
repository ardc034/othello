"""Pygame board for playing Othello against a bot, or two players on one board.

    python visualizer.py        # play AlphaFlip (checkpoints/az_latest.pt, else az_final.pt) at 400 simulations
"""
import os

import pygame
import torch

from engine import BLACK, WHITE, EMPTY, OthelloGame
from bots import mcts, minimax_positional, az_bot
from bots.alphaflip import Net

WIDTH, HEIGHT = 500, 500
FPS = 20

BLACK_RGB = (10, 10, 12)
WHITE_RGB = (240, 240, 240)
GREEN_RGB = (64, 83, 54)

# board geometry: 8x8 squares of CELL px, offset MARGIN px from the window edge
MARGIN, CELL = 50, 50
BOARD_RECT = pygame.Rect(MARGIN, MARGIN, 8 * CELL, 8 * CELL)
PIECE_RADIUS = 20
PIECE_COLORS = {BLACK: BLACK_RGB, WHITE: WHITE_RGB}


class GameBoard:
    def __init__(self, game: OthelloGame = None):
        self.game = game if game is not None else OthelloGame()

    def draw_board(self, surf: pygame.Surface):
        surf.fill(WHITE_RGB)
        pygame.draw.rect(surf, GREEN_RGB, BOARD_RECT)

        for i in range(MARGIN, BOARD_RECT.right + 1, CELL):
            pygame.draw.line(surf, BLACK_RGB, (i, BOARD_RECT.top), (i, BOARD_RECT.bottom), 2)
            pygame.draw.line(surf, BLACK_RGB, (BOARD_RECT.left, i), (BOARD_RECT.right, i), 2)

        # board[i][j] is drawn at screen column 7 - i, row j. The mirror makes engine.py's
        # opening (d4 black) show as the standard one (d4 white), as tools/az_engine.py does.
        for i, row in enumerate(self.game.board):
            for j, piece in enumerate(row):
                if piece:
                    center = (MARGIN + CELL * (7 - i + 0.5), MARGIN + CELL * (j + 0.5))
                    pygame.draw.circle(surf, PIECE_COLORS[piece], center, PIECE_RADIUS)

    def get_move(self, pos):
        """Play the move under a click, if it is on the board and legal."""
        if not BOARD_RECT.collidepoint(pos) or self.game.game_over():
            return
        x, y = pos
        try:
            self.game.play_move(7 - (x - MARGIN) // CELL, (y - MARGIN) // CELL)
        except ValueError:
            pass


def draw_result(surf: pygame.Surface, game: OthelloGame):
    """Overlay the final result and score."""
    panel = pygame.Rect(50, 190, 400, 120)
    pygame.draw.rect(surf, (181, 230, 29), panel)
    pygame.draw.rect(surf, BLACK_RGB, panel, 2)

    black_score = game.score(BLACK)
    white_score = game.score(WHITE)
    winner = game.winner()

    if winner == EMPTY:
        result = "tie"
    else:
        result = f"{'Black' if winner == BLACK else 'White'} wins"

    title_font = pygame.font.Font(None, 40)
    score_font = pygame.font.Font(None, 30)

    title = title_font.render(result, True, BLACK_RGB)
    score = score_font.render(f"Black {black_score} - White {white_score}", True, BLACK_RGB)

    surf.blit(title, title.get_rect(center=(panel.centerx, panel.centery - 20)))
    surf.blit(score, score.get_rect(center=(panel.centerx, panel.centery + 20)))


class Button:
    def __init__(self, rect: pygame.Rect):
        self.rect = rect

    def draw(self, surf: pygame.Surface, label: str):
        hovered = self.rect.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surf, (200, 200, 200) if hovered else (225, 225, 225), self.rect, border_radius=6)
        pygame.draw.rect(surf, BLACK_RGB, self.rect, 2, border_radius=6)
        font = pygame.font.Font(None, 26)
        text = font.render(label, True, BLACK_RGB)
        surf.blit(text, text.get_rect(center=self.rect.center))

    def clicked(self, pos) -> bool:
        return self.rect.collidepoint(pos)


class Visualizer:
    """Window + game loop. `bot(game, color)` returns a move; None means two humans."""

    def __init__(self, bot=None):
        self.bot = bot
        self.human_color = BLACK
        self.human_first = True
        self.color_btn = Button(pygame.Rect(50, 458, 195, 34))
        self.order_btn = Button(pygame.Rect(255, 458, 195, 34))
        self.board = self.new_game()
        self.running = True

    @property
    def ai_color(self):
        return -self.human_color

    def new_game(self) -> GameBoard:
        first = self.human_color if self.human_first else -self.human_color
        return GameBoard(OthelloGame(cur_player=first))

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_q:
            self.running = False
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.handle_click(event.pos)

    def handle_click(self, pos):
        if self.bot is not None and self.color_btn.clicked(pos):
            self.human_color = -self.human_color
            self.board = self.new_game()
        elif self.bot is not None and self.order_btn.clicked(pos):
            self.human_first = not self.human_first
            self.board = self.new_game()
        elif self.bot is None or self.board.game.current_player == self.human_color:
            self.board.get_move(pos)

    def draw(self, screen: pygame.Surface):
        screen.fill((0, 0, 0))
        self.board.draw_board(screen)

        if self.bot is not None:
            self.color_btn.draw(screen, f"You: {'Black' if self.human_color == BLACK else 'White'}")
            self.order_btn.draw(screen, f"You move: {'First' if self.human_first else 'Second'}")

        if self.board.game.game_over():
            draw_result(screen, self.board.game)

        pygame.display.flip()

    def bot_turn(self):
        if self.bot is None or self.board.game.current_player != self.ai_color:
            return
        move = self.bot(self.board.game, self.ai_color)
        if move is None:
            raise ValueError("No moves left")
        pygame.time.wait(200)
        self.board.game.play_move(*move)

    def run(self):
        pygame.init()
        screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Othello")
        clock = pygame.time.Clock()

        while self.running:
            clock.tick(FPS)
            for event in pygame.event.get():
                self.handle_event(event)
            self.draw(screen)
            # bot moves after the frame is drawn so the human's move shows first
            if self.running:
                self.bot_turn()

        pygame.quit()


def play():
    """Two humans on one board."""
    Visualizer().run()


def play_minimax(depth=3):
    """Play minimax with the positional evaluation."""
    Visualizer(lambda game, color: minimax_positional(game, color, depth)[1]).run()


def play_mcts(iters=100):
    """Play UCT MCTS with `iters` iterations per move."""
    Visualizer(lambda game, _: mcts(game, iters)).run()


def play_az(sims=400, save_path=None):
    """Play AlphaFlip with the weights at `save_path` (default: checkpoints/az_latest.pt, else az_final.pt)."""
    if save_path is None:
        latest = os.path.join("checkpoints", "az_latest.pt")
        save_path = latest if os.path.isfile(latest) else "az_final.pt"
    net = Net()
    net.load_state_dict(torch.load(save_path, map_location="cpu", weights_only=True))
    net.eval()
    bot = az_bot(net, sims)
    Visualizer(lambda game, _: bot(game)).run()


if __name__ == "__main__":
    play_az()

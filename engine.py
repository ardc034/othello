"""Othello rules: legal moves, playing a move, passing, scoring and the winner.

The starting position is the mirror image of the standard one (d4 is black). See the
README's "Board and colors" section for why, and where columns are mirrored back.
"""

BLACK, WHITE, EMPTY = 1, -1, 0
BOARD_SIZE = 8

DIRECTIONS = (
    (-1, -1), (-1, 0), (-1, 1),
    (0, -1),           (0, 1),
    (1, -1), (1, 0), (1, 1)
)


def make_init_board():
    board = [[EMPTY] * BOARD_SIZE for _ in range(BOARD_SIZE)]
    board[3][3], board[3][4] = BLACK, WHITE
    board[4][3], board[4][4] = WHITE, BLACK
    return board


# _RAYS[r][c]: the rays leaving (r, c) in each direction, as (first_row, first_col, rest)
# where rest is a tuple of the squares beyond the first. Rays shorter than 2 squares are
# dropped, because a move needs at least one disc to flip plus its own disc beyond it.
_RAYS = [[None] * BOARD_SIZE for _ in range(BOARD_SIZE)]
for _r in range(BOARD_SIZE):
    for _c in range(BOARD_SIZE):
        rays = []
        for dr, dc in DIRECTIONS:
            ray = []
            r, c = _r + dr, _c + dc
            while 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                ray.append((r, c))
                r += dr
                c += dc
            if len(ray) >= 2:
                rays.append((ray[0][0], ray[0][1], tuple(ray[1:])))
        _RAYS[_r][_c] = tuple(rays)

_SQUARES = [(r, c) for r in range(BOARD_SIZE) for c in range(BOARD_SIZE)]


class OthelloGame:
    """A game in progress. `current_player` is BLACK or WHITE, or EMPTY once the game is over.

    Passes are automatic: after a move, if the opponent has no legal move the same player
    moves again, and if neither side can move the game is over.
    """

    def __init__(self, board=None, cur_player=None):
        self.board = make_init_board() if board is None else board
        self.current_player = BLACK if cur_player is None else cur_player
        # current_player's legal moves as a tuple, or None until they are first asked for.
        # Code that edits `board` directly must reset both of these.
        self._moves = None
        # index into _SQUARES of current_player's first legal move: play_move finds it to
        # detect a pass, and the full move list can start scanning from there
        self._scan_start = 0

    def _tiles_to_flip(self, row, col, color):
        if not (0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE):
            return []
        board = self.board
        if board[row][col] != EMPTY:
            return []

        opp = -color
        flips = []
        for r0, c0, rest in _RAYS[row][col]:
            if board[r0][c0] != opp:
                continue
            line = [(r0, c0)]
            for r, c in rest:
                v = board[r][c]
                if v == opp:
                    line.append((r, c))
                else:
                    if v == color:
                        flips.extend(line)
                    break
        return flips

    def _scan(self, color, start=0, first_only=False):
        """Legal moves for `color` from _SQUARES[start:], in row-major order. With first_only,
        return the _SQUARES index of the first one instead (-1 if there is none)."""
        board = self.board
        opp = -color
        moves = []
        for i in range(start, 64):
            row, col = _SQUARES[i]
            if board[row][col]:
                continue
            for r0, c0, rest in _RAYS[row][col]:
                if board[r0][c0] != opp:
                    continue
                for r, c in rest:
                    v = board[r][c]
                    if v != opp:
                        break
                if v == color:
                    if first_only:
                        return i
                    moves.append((row, col))
                    break
        return -1 if first_only else tuple(moves)

    def _legal(self, color):
        if color != self.current_player:
            return self._scan(color)
        if self._moves is None:
            self._moves = self._scan(color, self._scan_start)
        return self._moves

    def has_move(self, color):
        if color == self.current_player and self._moves is not None:
            return bool(self._moves)
        return self._scan(color, first_only=True) >= 0

    def legal_moves(self, color=None):
        """The (row, col) moves open to `color` (default: the player to move), in row-major order."""
        if color is None:
            color = self.current_player
        if color not in (BLACK, WHITE):
            raise ValueError("color must be BLACK or WHITE")
        return list(self._legal(color))

    def play_move(self, row, col):
        """Play (row, col) for the player to move; raises ValueError if the move is illegal."""
        me = self.current_player
        flips = self._tiles_to_flip(row, col, me)
        if not flips:
            raise ValueError("illegal move")

        board = self.board
        board[row][col] = me
        for r, c in flips:
            board[r][c] = me

        first = self._scan(-me, first_only=True)
        if first >= 0:
            self.current_player = -me
        else:
            first = self._scan(me, first_only=True)    # opponent passes
            if first < 0:
                self.current_player = EMPTY
                first = 0
        self._scan_start = first
        self._moves = None if self.current_player else ()

    def copy(self):
        new_game = OthelloGame([row[:] for row in self.board], self.current_player)
        new_game._moves = self._moves          # a tuple, so safe to share
        new_game._scan_start = self._scan_start
        return new_game

    def game_over(self):
        return self.current_player == EMPTY

    def score(self, color):
        if color not in (BLACK, WHITE):
            raise ValueError("color must be BLACK or WHITE")
        return sum(
            tile == color
            for row in self.board
            for tile in row
        )

    def winner(self):
        """BLACK or WHITE for whoever has more discs, EMPTY for a tie."""
        black_score = self.score(BLACK)
        white_score = self.score(WHITE)

        if black_score > white_score:
            return BLACK
        if white_score > black_score:
            return WHITE
        return EMPTY


if __name__ == "__main__":
    game = OthelloGame()
    game.play_move(4, 2)

    print(game.board)
    print(game.current_player)
    print(game.legal_moves())
    print(game.game_over())
    print(game.score(BLACK), game.score(WHITE))

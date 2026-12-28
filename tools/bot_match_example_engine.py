#!/usr/bin/env python3
"""Protocol-only example: choose the lowest-index legal move, not a strong bot.

The connector (1.7.0) runs this one process for both games of a match. Every answer returns the "id" of its request with
"protocol": 2, so the requests of both games come at once. Without those two keys they come one at a time.
"""
import json
import sys


def legal_moves(board, color):
    result = []
    for square, cell in enumerate(board):
        if cell:
            continue
        row, col = divmod(square, 8)
        for dr, dc in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
            r, c, captured = row + dr, col + dc, 0
            while 0 <= r < 8 and 0 <= c < 8 and board[r * 8 + c] == 3 - color:
                captured += 1
                r, c = r + dr, c + dc
            if captured and 0 <= r < 8 and 0 <= c < 8 and board[r * 8 + c] == color:
                result.append(square)
                break
    return result


def choose(request):
    board, color = request.get('board'), request.get('color')
    n=request.get('board_size',8)
    if n not in (8,10) or not isinstance(board, list) or len(board) != n*n or any(type(v) is not int or v not in (0, 1, 2) for v in board):
        raise ValueError('board must match board_size and contain integers in 0..2')
    if type(color) is not int or color not in (1, 2):
        raise ValueError('color must be 1 or 2')
    # The connector sends legal_moves (2026-11-12); computing them here keeps older connectors working.
    moves = request.get('legal_moves')
    if not isinstance(moves, list) or any(type(v) is not int or not 0 <= v < n*n for v in moves):
        if request.get('game_mode','std')!='std':raise ValueError('variant requires server legal moves')
        moves = legal_moves(board, color)
    return moves[0] if moves else -1


def answer(request):
    try:
        move = choose(request)
    except (ValueError, TypeError, AttributeError):
        print('Invalid engine request', file=sys.stderr, flush=True)
        move = -1
    reply = {'move': move, 'protocol': 2}
    if isinstance(request, dict) and 'id' in request:   # connectors before 1.7.0 send no id
        reply['id'] = request['id']
    return reply


def main():
    # The connector keeps this process for both games of a match and may use it again for the next match: read one line,
    # answer one line, repeat until the end of input. Do not exit when a game ends.
    # Do not read until end of input first (sys.stdin.read() would wait forever). Flush after every answer.
    #
    # A real engine reads this input in one thread and searches in others, because lines also come during a search:
    #   a request    "match_id" and "leg" (0 or 1) tell which game it is; keep each game's own state under that pair and
    #                share the rest (evaluation, hash table). Use at most "threads_total" threads for both games together,
    #                split as you like. Answers may go out in any order.
    #   "cancel"     stop the search of request "id" and answer it at once with the best move so far. That answer is
    #                dropped, but it shows that the engine is alive.
    #   "end"        the game "match_id"/"leg" is over: its state can go.
    # This example answers at once and remembers nothing, so it has nothing to stop or to clear.
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line[:16385])
        except ValueError:
            request = None
        if isinstance(request, dict) and 'type' in request:
            continue   # "cancel", "end", or a line of a later connector
        print(json.dumps(answer(request)), flush=True)


if __name__ == '__main__':
    main()

"""Plain UCT Monte Carlo tree search with random rollouts."""
import math
from random import choice

from engine import OthelloGame

UCT_C = math.sqrt(2)


class MCTSNode:
    def __init__(self, state: OthelloGame, parent=None, move=None):
        self.data = state
        self.children = []
        self.parent = parent
        self.move = move
        self.untried_moves = [] if state.game_over() else state.legal_moves()
        self.visits = 0
        self.value_sum = 0.0


def uct(node: MCTSNode, root_player):
    if node.visits == 0:
        return float('inf')
    if node.parent is None:
        raise ValueError("uct called on a non-child node")

    avg_reward = node.value_sum / node.visits
    if node.parent.data.current_player != root_player:
        avg_reward = -avg_reward

    explore = UCT_C * math.sqrt(math.log(node.parent.visits) / node.visits)
    return avg_reward + explore


def mcts(game: OthelloGame, n: int):
    """UCT search with random rollouts; returns the most-visited move, or None if the game is over."""
    if game.game_over():
        return None
    if n <= 0:
        raise ValueError("n must be positive")

    root_player = game.current_player
    root = MCTSNode(game.copy())

    for _ in range(n):
        node = root

        # selection
        while not node.untried_moves and node.children and not node.data.game_over():
            node = max(node.children, key=lambda child: uct(child, root_player))

        # expansion
        if node.untried_moves and not node.data.game_over():
            move = choice(node.untried_moves)
            node.untried_moves.remove(move)
            child_state = node.data.copy()
            child_state.play_move(*move)
            child = MCTSNode(child_state, parent=node, move=move)
            node.children.append(child)
            node = child

        # rollout
        result_state = node.data.copy()
        while not result_state.game_over():
            result_state.play_move(*choice(result_state.legal_moves()))

        winner = result_state.winner()
        reward = 1 if winner == root_player else -1 if winner == -root_player else 0

        # backpropagation
        while node is not None:
            node.visits += 1
            node.value_sum += reward
            node = node.parent

    return max(root.children, key=lambda child: child.visits).move

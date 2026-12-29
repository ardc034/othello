#include <bit>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>

using U64 = std::uint64_t;

constexpr U64 NOT_A = 0xfefefefefefefefeULL;
constexpr U64 NOT_H = 0x7f7f7f7f7f7f7f7fULL;

U64 east(U64 b)      { return (b & NOT_H) << 1; }
U64 west(U64 b)      { return (b & NOT_A) >> 1; }
U64 south(U64 b)     { return b << 8; }
U64 north(U64 b)     { return b >> 8; }
U64 southEast(U64 b) { return (b & NOT_H) << 9; }
U64 southWest(U64 b) { return (b & NOT_A) << 7; }
U64 northEast(U64 b) { return (b & NOT_H) >> 7; }
U64 northWest(U64 b) { return (b & NOT_A) >> 9; }

using Shift = U64 (*)(U64);
constexpr Shift shifts[] = {
    east, west, south, north,
    southEast, southWest, northEast, northWest
};

U64 legalMoves(U64 me, U64 opp) {
    const U64 empty = ~(me | opp);
    U64 moves = 0;

    for (Shift shift : shifts) {
        U64 run = shift(me) & opp;
        // Move can surround max 6 enemy discs
        for (int i = 0; i < 5; ++i) {
            run |= shift(run) & opp;
        }
        moves |= shift(run) & empty;
    }
    return moves;
}

U64 flipsFor(U64 move, U64 me, U64 opp) {
    U64 flips = 0;

    for (Shift shift : shifts) {
        U64 captured = 0;
        U64 square = shift(move);

        while (square & opp) {
            captured |= square;
            square = shift(square);
        }

        if (square & me)
            flips |= captured;
    }
    return flips;
}


int negamax(U64 me, U64 opp, int depth, int alpha, int beta) {
    U64 moves = legalMoves(me, opp);

    if (!moves) {
        if (!legalMoves(opp, me))
            return std::popcount(me) - std::popcount(opp); // game over

        // Pass: swap sides without consuming a move of search depth.
        return -negamax(opp, me, depth, -beta, -alpha);
    }

    if (depth == 0)
        return std::popcount(me) - std::popcount(opp); // replace with a stronger evaluation

    int best = std::numeric_limits<int>::min();

    while (moves) {
        U64 move = moves & -moves;
        moves &= moves - 1;

        U64 flips = flipsFor(move, me, opp);
        U64 nextMe = opp & ~flips;
        U64 nextOpp = me | move | flips;

        int score = -negamax(nextMe, nextOpp, depth - 1, -beta, -alpha);
        if (score > best) best = score;
        if (score > alpha) alpha = score;
        if (alpha >= beta) break;
    }

    return best;
}

int bestMove(U64 me, U64 opp, int depth) {
    U64 moves = legalMoves(me, opp);
    if (!moves)
        return -1;

    constexpr int INF = 1'000'000;
    int bestScore = std::numeric_limits<int>::min();
    int alpha = -INF;
    int bestSquare = -1;

    while (moves) {
        U64 move = moves & -moves;
        moves &= moves - 1;

        U64 flips = flipsFor(move, me, opp);
        U64 nextMe = opp & ~flips;
        U64 nextOpp = me | move | flips;
        int score = -negamax(nextMe, nextOpp, depth - 1, -INF, -alpha);

        if (score > bestScore) {
            bestScore = score;
            bestSquare = static_cast<int>(std::countr_zero(move));
        }
        if (bestScore > alpha)
            alpha = bestScore;
    }

    return bestSquare;
}

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "usage: solver <me-hex> <opp-hex> <depth>\n";
        return 2;
    }

    try {
        const U64 me = std::stoull(argv[1], nullptr, 16);
        const U64 opp = std::stoull(argv[2], nullptr, 16);
        const int depth = std::stoi(argv[3]);
        if ((me & opp) != 0 || depth < 1 || depth > 64)
            throw std::invalid_argument("invalid bitboards or depth");

        std::cout << bestMove(me, opp, depth) << '\n';
    } catch (const std::exception& error) {
        std::cerr << "solver: " << error.what() << '\n';
        return 2;
    }
}
# Standard Alquerque: p1=0..11, empty=12, p2=13..24
INIT_BOARD = ["p1"] * 12 + [None] + ["p2"] * 12


def neighbors(idx):
    """Valid (neighbor_idx, dr, dc) on 5x5 Alquerque grid (diagonals on even indices)."""
    r, c = divmod(idx, 5)
    dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    if idx % 2 == 0:
        dirs.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])
    result = []
    for dr, dc in dirs:
        nr, nc = r + dr, c + dc
        if 0 <= nr < 5 and 0 <= nc < 5:
            result.append((nr * 5 + nc, dr, dc))
    return result


def get_moves(board, idx, chain_idx=None):
    """Valid moves for piece at idx. chain_idx restricts to that piece if set."""
    piece = board[idx]
    if not piece:
        return []
    if chain_idx is not None and chain_idx != idx:
        return []
    opp = "p2" if piece == "p1" else "p1"
    moves = []
    for nidx, dr, dc in neighbors(idx):
        if board[nidx] is None and chain_idx is None:
            moves.append({"type": "slide", "from": idx, "to": nidx, "cap": None})
        elif board[nidx] == opp:
            er, ec = nidx // 5 + dr, nidx % 5 + dc
            if 0 <= er < 5 and 0 <= ec < 5:
                land = er * 5 + ec
                if board[land] is None:
                    moves.append({"type": "capture", "from": idx, "to": land, "cap": nidx})
    return moves


def all_player_moves(board, player, chain_idx=None):
    moves = []
    for i in range(25):
        if board[i] == player:
            moves.extend(get_moves(board, i, chain_idx))
    return moves


def check_winner(board, next_player=None):
    if not any(x == "p1" for x in board):
        return "p2"
    if not any(x == "p2" for x in board):
        return "p1"
    if next_player and not all_player_moves(board, next_player):
        return "p2" if next_player == "p1" else "p1"
    return None

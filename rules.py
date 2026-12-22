"""Shared Texas Hold'em input rules."""
import re

RANKS = "AKQJT98765432"
SUITS = "shdc"
MIN_OPPONENTS = 1
MAX_OPPONENTS = 8
VALID_BOARD_COUNTS = (0, 3, 4, 5)
CARD_PATTERN = re.compile(r"(?:[2-9TJQKA][SHDC])*")


def normalize_cards(text: str) -> list[str]:
    """Return canonical card strings; reject the entire input on invalid text."""
    if not isinstance(text, str):
        raise ValueError("牌面必須使用文字輸入。")
    compact = "".join(text.split()).upper().replace("10", "T")
    if not CARD_PATTERN.fullmatch(compact):
        raise ValueError("無法辨識的牌面，請使用 Ah、Kd、Ts 等格式。")
    return [compact[i] + compact[i + 1].lower() for i in range(0, len(compact), 2)]


def valid_opponents(value: int) -> bool:
    return type(value) is int and MIN_OPPONENTS <= value <= MAX_OPPONENTS


def parse_manual_input(text: str) -> tuple[str, str, int]:
    parts = text.split()
    if len(parts) == 2:
        hero, opponents = parts
        board = ""
    elif len(parts) == 3:
        hero, board, opponents = parts
    else:
        raise ValueError("輸入格式：AhKd 3 或 AhKd 2s3s4h 3")
    if not opponents.isascii() or not opponents.isdecimal():
        raise ValueError("對手人數必須是整數。")
    # Check the full strings, not just substrings found by a regex.
    hero = "".join(normalize_cards(hero))
    board = "".join(normalize_cards(board))
    count = int(opponents)
    if not valid_opponents(count):
        raise ValueError(f"對手人數必須在 {MIN_OPPONENTS} 到 {MAX_OPPONENTS} 人之間。")
    return hero, board, count

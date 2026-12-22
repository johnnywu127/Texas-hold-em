"""A Telegram-independent, versioned selection state machine."""
from dataclasses import dataclass, field
from secrets import token_hex
from time import monotonic
from typing import Callable

from rules import MAX_OPPONENTS, MIN_OPPONENTS, RANKS, SUITS, VALID_BOARD_COUNTS


class InvalidAction(ValueError):
    """An invalid, stale or out-of-order selection."""


@dataclass(frozen=True)
class Calculation:
    hero: str
    board: str
    opponents: int


@dataclass
class Session:
    token: str = field(default_factory=lambda: token_hex(8))
    revision: int = 0
    message_id: int | None = None
    stage: str = "hero_rank"
    hero: list[str] = field(default_factory=list)
    board: list[str] = field(default_factory=list)
    current_rank: str | None = None
    last_active: float = field(default_factory=monotonic)
    clock: Callable[[], float] = field(default=monotonic, repr=False, compare=False)

    def callback(self, action: str) -> str:
        return f"p:{self.token}:{self.revision}:{action}"

    def accepts(self, token, revision, message_id):
        return (token == self.token and revision == str(self.revision)
                and message_id == self.message_id)

    def advance(self):
        self.revision += 1
        self.last_active = self.clock()

    def apply(self, action: str) -> Calculation | None:
        """Validate before mutating. Return a snapshot when starting a calculation."""
        kind, _, value = action.partition(":")
        if kind == "rank" and self.stage in ("hero_rank", "board_rank"):
            if len(value) != 1 or value not in RANKS:
                raise InvalidAction("無效的牌面點數。")
            self.current_rank = value
            self.stage = "hero_suit" if self.stage == "hero_rank" else "board_suit"
        elif kind == "suit" and self.stage in ("hero_suit", "board_suit"):
            if len(value) != 1 or value not in SUITS or not self.current_rank:
                raise InvalidAction("請先選擇正確的點數與花色。")
            card = self.current_rank + value
            if card in self.hero + self.board:
                raise InvalidAction("這張牌已經選過了。")
            if self.stage == "hero_suit":
                if len(self.hero) >= 2:
                    raise InvalidAction("底牌已達上限。")
                self.hero.append(card)
                self.stage = "hero_rank" if len(self.hero) < 2 else "choose_next"
            else:
                if len(self.hero) != 2 or len(self.board) >= 5:
                    raise InvalidAction("公牌選擇順序或數量不正確。")
                self.board.append(card)
                # The flop must be entered in full before calculating.
                self.stage = "board_rank" if len(self.board) < 3 else "choose_next"
            self.current_rank = None
        elif action == "board" and self.stage in ("choose_next", "result"):
            if len(self.hero) != 2 or len(self.board) >= 5:
                raise InvalidAction("無法再新增公牌。")
            self.stage = "board_rank"
        elif action == "opponents" and self.stage in ("choose_next", "result"):
            if len(self.hero) != 2 or len(self.board) not in VALID_BOARD_COUNTS:
                raise InvalidAction("請先選擇完整的底牌與公牌。")
            self.stage = "opponents"
        elif kind == "opp" and self.stage == "opponents":
            if value not in [str(i) for i in range(MIN_OPPONENTS, MAX_OPPONENTS + 1)]:
                raise InvalidAction("無效的對手人數。")
            if len(self.hero) != 2 or len(self.board) not in VALID_BOARD_COUNTS:
                raise InvalidAction("牌面尚未選擇完成。")
            self.stage = "calculating"
            self.advance()
            return Calculation("".join(self.hero), "".join(self.board), int(value))
        elif action == "back" and self.stage in ("hero_suit", "board_suit", "opponents"):
            self.stage = {"hero_suit": "hero_rank", "board_suit": "board_rank",
                          "opponents": "choose_next"}[self.stage]
            self.current_rank = None
        else:
            raise InvalidAction("此按鈕已失效，請使用目前的選單。")
        self.advance()
        return None

    def finish(self, success: bool):
        if self.stage != "calculating":
            raise InvalidAction("目前沒有正在計算的牌局。")
        self.stage = "result" if success else "opponents"
        self.advance()


class SessionStore:
    """Call within a lock when shared by Telegram callback worker threads."""
    def __init__(self, ttl=1800, clock=monotonic):
        self.sessions = {}
        self.ttl = ttl
        self.clock = clock

    def prune(self):
        now = self.clock()
        for key, session in list(self.sessions.items()):
            if session.stage != "calculating" and now - session.last_active >= self.ttl:
                del self.sessions[key]

    def get(self, key):
        self.prune()
        return self.sessions.get(key)

    def start(self, key):
        self.prune()
        session = Session(last_active=self.clock(), clock=self.clock)
        self.sessions[key] = session
        return session


def session_key(chat_id: int, user_id: int) -> tuple[int, int]:
    return chat_id, user_id

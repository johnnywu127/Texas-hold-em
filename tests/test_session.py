import unittest

from session import Calculation, InvalidAction, Session, SessionStore, session_key


def choose(session, card):
    session.apply("rank:" + card[0])
    session.apply("suit:" + card[1])


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.s.message_id = 42

    def hero(self):
        choose(self.s, "Ah")
        choose(self.s, "Kd")

    def test_stale_callback_and_wrong_message(self):
        old = str(self.s.revision)
        token = self.s.token
        self.assertTrue(self.s.accepts(token, old, 42))
        self.s.apply("rank:A")
        self.assertFalse(self.s.accepts(token, old, 42))
        self.assertFalse(self.s.accepts(token, str(self.s.revision), 43))
        self.assertFalse(self.s.accepts("wrong", str(self.s.revision), 42))

    def test_out_of_order_actions_do_not_mutate(self):
        for action in ("suit:h", "board", "opponents", "opp:1", "rank:Z"):
            with self.subTest(action=action), self.assertRaises(InvalidAction):
                self.s.apply(action)
        self.assertEqual(self.s.revision, 0)
        self.assertEqual(self.s.hero, [])

    def test_duplicate_cards_do_not_mutate(self):
        choose(self.s, "Ah")
        self.s.apply("rank:A")
        revision = self.s.revision
        with self.assertRaises(InvalidAction):
            self.s.apply("suit:h")
        self.assertEqual(self.s.revision, revision)
        self.assertEqual(self.s.hero, ["Ah"])
        self.s.apply("suit:s")
        self.assertEqual(self.s.hero, ["Ah", "As"])
        self.s.apply("board")
        self.s.apply("rank:A")
        with self.assertRaises(InvalidAction):
            self.s.apply("suit:h")

    def test_flop_must_be_complete(self):
        self.hero()
        self.s.apply("board")
        for card in ("2s", "3s"):
            choose(self.s, card)
            self.assertEqual(self.s.stage, "board_rank")
            with self.assertRaises(InvalidAction):
                self.s.apply("opponents")
        choose(self.s, "4h")
        self.s.apply("opponents")
        self.assertEqual(self.s.apply("opp:8"), Calculation("AhKd", "2s3s4h", 8))

    def test_opponent_range_and_error_recovery(self):
        self.hero()
        self.s.apply("opponents")
        for action in ("opp:0", "opp:9", "opp:abc"):
            with self.assertRaises(InvalidAction):
                self.s.apply(action)
        self.s.apply("opp:1")
        self.s.finish(False)
        self.assertEqual(self.s.stage, "opponents")
        self.s.apply("opp:8")
        self.s.finish(True)
        self.assertEqual(self.s.stage, "result")

    def test_add_turn_river_and_stop_at_five(self):
        self.hero()
        self.s.apply("opponents")
        self.s.apply("opp:3")
        self.s.finish(True)
        self.s.apply("board")
        for card in ("2s", "3s", "4h"):
            choose(self.s, card)
        self.s.apply("board")
        choose(self.s, "5d")
        self.s.apply("board")
        choose(self.s, "6c")
        with self.assertRaises(InvalidAction):
            self.s.apply("board")
        self.s.apply("opponents")
        self.assertEqual(self.s.apply("opp:1").board, "2s3s4h5d6c")

    def test_back_from_suit(self):
        self.s.apply("rank:K")
        self.s.apply("back")
        self.assertEqual(self.s.stage, "hero_rank")
        self.assertIsNone(self.s.current_rank)

    def test_activity_extends_ttl(self):
        clock = [0.0]
        store = SessionStore(ttl=30, clock=lambda: clock[0])
        key = session_key(1, 1)
        session = store.start(key)
        clock[0] = 20
        session.apply("rank:A")
        clock[0] = 31
        self.assertIs(store.get(key), session)
        clock[0] = 50
        self.assertIsNone(store.get(key))

    def test_group_sessions_isolated_and_expiry(self):
        clock = [0.0]
        store = SessionStore(ttl=30, clock=lambda: clock[0])
        a = session_key(-100, 1)
        b = session_key(-100, 2)
        first = store.start(a)
        second = store.start(b)
        self.assertNotEqual(first.token, second.token)
        self.assertIs(store.get(a), first)
        self.assertIs(store.get(b), second)
        self.assertIsNot(store.start(a), first)
        clock[0] = 30
        self.assertIsNone(store.get(a))
        self.assertIsNone(store.get(b))


if __name__ == "__main__":
    unittest.main()

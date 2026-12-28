import unittest

from tools.bot_match_client import current_turns, incoming_challenge


class IncomingChallengeTest(unittest.TestCase):
    def challenge(self, game_mode='std', time_limit_sec=60):
        match = {
            'id': 123,
            'bot_a': 2,
            'bot_b': 1,
            'status': 'pending',
            'game_mode': game_mode,
            'time_limit_sec': time_limit_sec,
        }
        return {
            'bot': {'id': 1, 'games_now': 0, 'max_games': 2},
            'matches': [match],
        }

    def test_accepts_standard_one_minute_match(self):
        self.assertEqual(incoming_challenge(self.challenge(), 1), ('accept', 123))

    def test_rejects_other_modes_and_time_controls(self):
        cases = (
            self.challenge(game_mode='anti'),
            self.challenge(time_limit_sec=180),
            self.challenge(time_limit_sec=None),
        )
        for payload in cases:
            with self.subTest(match=payload['matches'][0]):
                self.assertEqual(incoming_challenge(payload, 1), ('reject', 123))

    def test_only_rejects_pending_incoming_matches(self):
        payload = self.challenge(time_limit_sec=180)
        payload['matches'][0]['status'] = 'running'
        self.assertIsNone(incoming_challenge(payload, 1))

    def test_does_not_play_a_running_three_minute_match(self):
        match = self.challenge(time_limit_sec=180)['matches'][0]
        match['bot_a'] = 1
        match['status'] = 'running'
        match['state'] = {
            'version': 1,
            'status': 'running',
            'game_mode': 'std',
            'time_limit_sec': 180,
        }
        payload = {'matches': [match]}
        self.assertEqual(current_turns(payload, 1, set()), {})

    def test_keeps_playing_a_running_standard_one_minute_match(self):
        match = self.challenge()['matches'][0]
        match['bot_a'] = 1
        match['status'] = 'running'
        match['state'] = {
            'version': 1,
            'status': 'running',
            'game_mode': 'std',
            'time_limit_sec': 60,
            'board_size': 8,
            'legs': [{
                'status': 'running',
                'turn': 1,
                'board': [0] * 64,
                'clocks_ms': [60000, 60000],
                'revision': 0,
                'legal_moves': [],
            }],
        }
        self.assertEqual(len(current_turns({'matches': [match]}, 1)), 1)


if __name__ == '__main__':
    unittest.main()

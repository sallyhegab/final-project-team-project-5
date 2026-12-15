"""Check Digital Descent rules and the authenticated round API."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock, patch

from flask import Flask

from backend.game_engine import QUESTIONS, evaluate, progress
from backend.game_routes import create_game_blueprint
from backend.game_sessions import Turn, create_session
from backend.session_repository import SessionConflict


class EngineTests(TestCase):
    """Exercise all award levels and outcome boundaries."""

    def test_answers(self):
        """Preserve punctuation, normalize case and spacing, reject substrings."""
        for answer, expected in zip(
            ["Python", "C", " C# ", "go", "LUA", "Ada", "Pythonic"],
            [10, 15, 30, 60, 85, 100, 0],
            strict=True,
        ):
            self.assertEqual(evaluate(1, answer, expired=False).points, expected)
        self.assertEqual(QUESTIONS[5].score("  Binary   Search TREE "), 85)
        self.assertEqual(evaluate(1, "Ada", expired=True).points, 0)

    def test_bad_inputs(self):
        """Malformed submissions do not generate awards."""
        for value in [None, False, " ", "x" * 121, []]:
            with self.assertRaises(ValueError):
                evaluate(1, value, expired=False)
        for number in (True, 0, 8, "1"):
            with self.assertRaises(ValueError):
                evaluate(number, "Ada", expired=False)

    def test_progress(self):
        """Unlock gold permanently and settle the game only after seven rounds."""
        state = create_session("a")
        self.assertEqual(progress(state)["layer"], "Hardware")
        for index, question in enumerate(QUESTIONS, 1):
            self.assertEqual(question.seconds, (30, 30, 25, 25, 25, 20, 20)[index - 1])
            turn = evaluate(index, question.groups[-1].split("|")[0], expired=False)
            state = replace(state, turns=state.turns + (turn,))
            self.assertTrue(progress(state)["golden_cursor"])
            self.assertEqual(
                progress(state)["outcome"], "won" if index == 7 else "playing"
            )
            self.assertEqual(
                progress(state)["layer"],
                (
                    "Memory",
                    "Memory",
                    "Network",
                    "Network",
                    "Computer Core",
                    "Computer Core",
                    "Computer Core",
                )[index - 1],
            )
        self.assertEqual(progress(state)["depth"], 7000)
        for wins in (4, 5):
            turns = tuple(
                replace(turn, points=100 if i < wins else 0)
                for i, turn in enumerate(state.turns)
            )
            result = progress(replace(state, turns=turns))
            self.assertEqual(result["outcome"], "won" if wins == 5 else "lost")
            self.assertTrue(result["golden_cursor"])


class RoundTests(TestCase):
    """Use a controlled clock and repository double for the HTTP boundary."""

    def setUp(self):
        self.state = create_session("a")
        self.collection = Mock()
        self.collection.find_one_and_update.return_value = {"deadline_1": 30}
        self.collection.find_one.return_value = {"deadline_1": 30}
        self.clock = Mock(return_value=0)
        self.identity = Mock(return_value="a")
        app = Flask(__name__)
        with patch("backend.game_routes.SessionRepository") as factory:
            self.repo = factory.return_value
            self.repo.get_session.return_value = self.state
            app.register_blueprint(
                create_game_blueprint(self.collection, self.identity, self.clock)
            )
        self.client = app.test_client()
        self.url = f"/api/sessions/{self.state.session_id}/round"

    def post(self, **body):
        """Submit a JSON round action."""
        return self.client.post(self.url, json=body)

    def test_guards(self):
        """Reject identity spoofing, fake points and skipped rounds."""
        self.identity.return_value = None
        self.assertEqual(self.post(round=1).status_code, 401)
        self.identity.return_value = "a"
        for body in (
            {},
            {"round": True},
            {"round": 1, "points": 100},
            {"round": 1, "answer": " "},
        ):
            self.assertEqual(self.post(**body).status_code, 400)
        self.assertEqual(self.post(round=2).status_code, 409)
        self.collection.find_one.return_value = {}
        self.assertEqual(self.post(round=1, answer="ada").status_code, 409)
        self.repo.get_session.return_value = None
        self.assertEqual(self.post(round=1).status_code, 404)
        self.repo.get_session.assert_called_with(self.state.session_id, owner_id="a")
        self.repo.record_points.assert_not_called()

    def test_timeout(self):
        """A refresh cannot extend the original deadline."""
        self.clock.return_value = 12
        result = self.post(round=1).json
        self.assertEqual(result["seconds_left"], 18)
        self.assertNotIn("groups", result)
        self.assertEqual(
            self.collection.find_one_and_update.call_args.args[1],
            {"$min": {"deadline_1": 42}},
        )
        self.clock.return_value = 30
        turn = Turn("1", "language", 0)
        self.repo.get_session.side_effect = [
            self.state,
            replace(self.state, turns=(turn,)),
        ]
        result = self.post(round=1, answer="ada").json
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["completed_turns"], 1)
        self.repo.record_points.assert_called_once_with(self.state.session_id, turn)
        self.repo.complete_session.assert_not_called()

    def test_last_turn_and_retry(self):
        """Complete once and reject an answer after completion."""
        turns = tuple(Turn(str(i), q.key, 100) for i, q in enumerate(QUESTIONS, 1))
        active = replace(self.state, turns=turns)
        done = replace(active, completed_at=self.state.started_at)
        self.collection.find_one.return_value = {"deadline_7": 20}
        self.repo.get_session.side_effect = [
            replace(active, turns=turns[:-1]),
            active,
            done,
        ]
        result = self.post(round=7, answer="timsort").json
        self.assertEqual(result["outcome"], "won")
        self.assertEqual(result["points"], 100)
        self.assertEqual(self.post(round=7, answer="timsort").status_code, 409)
        self.repo.complete_session.assert_called_once_with(self.state.session_id)
        self.repo.record_points.assert_called_once_with(
            self.state.session_id, turns[-1]
        )

    def test_recover_completion(self):
        """Two workers may both find seven turns before completion."""
        active = replace(
            self.state,
            turns=tuple(Turn(str(i), q.key, 0) for i, q in enumerate(QUESTIONS, 1)),
        )
        self.repo.get_session.side_effect = [
            active,
            replace(active, completed_at=active.started_at),
        ]
        self.repo.complete_session.side_effect = SessionConflict
        self.assertEqual(self.post(round=7).json["outcome"], "lost")
        self.repo.record_points.assert_not_called()

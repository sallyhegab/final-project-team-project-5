"""Authenticated round actions for the existing game session collection."""

from time import time

from flask import Blueprint, g, request
from pymongo import ReturnDocument

from .game_engine import QUESTIONS, evaluate, progress
from .session_repository import SessionConflict, SessionRepository


def create_game_blueprint(collection, current_user_id, clock=time):
    """Share the sessions collection and trusted identity callback with Flask."""
    routes = Blueprint("game", __name__, url_prefix="/api/sessions")
    repository = SessionRepository(collection)

    def finish(state):
        """Recover if the last turn was saved but completion was interrupted."""
        if state.status == "active":
            try:
                repository.complete_session(state.session_id)
            except SessionConflict:
                latest = repository.get_session(
                    state.session_id, owner_id=state.user_id
                )
                if not latest or latest.status != "completed":
                    raise
        return progress(state)

    @routes.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @routes.errorhandler(SessionConflict)
    def conflict(_error):
        return {"error": "Round changed, reload the session"}, 409

    @routes.before_request
    def authenticate():
        owner = current_user_id()
        if not isinstance(owner, str) or not owner.strip():
            return {"error": "Authentication required"}, 401
        g.game_owner = owner
        return None

    @routes.post("/<uuid:session_id>/round")
    def play(session_id):
        """Open or poll a round, or submit one answer to the displayed round."""
        owner = g.game_owner
        body = request.get_json(silent=True)
        if (
            request.args
            or not isinstance(body, dict)
            or set(body) not in ({"round"}, {"round", "answer"})
            or not isinstance(body["round"], int)
            or isinstance(body["round"], bool)
        ):
            return {"error": "Expected round and optional answer"}, 400

        key = str(session_id)
        state = repository.get_session(key, owner_id=owner)
        if not state:
            return {"error": "Game not found"}, 404
        if state.completed_turns >= len(QUESTIONS):
            result = finish(state)
            return result, 409 if "answer" in body else 200
        number = state.completed_turns + 1
        if state.status != "active" or body["round"] != number:
            raise SessionConflict

        question = QUESTIONS[number - 1]
        field = f"deadline_{number}"
        selector = {
            "_id": key,
            "user_id": owner,
            "status": "active",
            "completed_turns": number - 1,
        }
        if "answer" in body:
            document = collection.find_one(selector, {field: 1})
        else:
            # Atomic minimum keeps the first deadline across tabs and workers.
            document = collection.find_one_and_update(
                selector,
                {"$min": {field: clock() + question.seconds}},
                projection={field: 1},
                return_document=ReturnDocument.AFTER,
            )
        if not document or field not in document:
            raise SessionConflict

        remaining = document[field] - clock()
        if remaining > 0 and "answer" not in body:
            return {
                **progress(state),
                "round": number,
                "prompt": question.prompt,
                "difficulty": question.difficulty,
                "seconds_left": remaining,
            }
        try:
            turn = evaluate(number, body.get("answer"), expired=remaining <= 0)
        except ValueError as error:
            return {"error": str(error)}, 400
        repository.record_points(key, turn)
        updated = repository.get_session(key, owner_id=owner)
        if not updated:
            raise SessionConflict
        result = (
            finish(updated)
            if updated.completed_turns >= len(QUESTIONS)
            else progress(updated)
        )
        return {
            **result,
            "round": number,
            "points": turn.points,
            "timed_out": remaining <= 0,
        }

    return routes

# Digital Descent game engine

Register the engine alongside the existing [session routes](README.md) in
the Flask host, using the same MongoDB collection and trusted identity callback.

```python
from backend.game_routes import create_game_blueprint

app.register_blueprint(create_game_blueprint(collection, current_user_id))
```

## Frontend flow

1. Create a game with `POST /api/sessions`. Use the returned session ID.
2. POST JSON to `/api/sessions/<session_id>/round` with `{"round": 1}`.
   Render `prompt`, `difficulty` and a countdown from `seconds_left`.
   Repeating the request reads the same deadline. It cannot restart the timer.
3. Submit `{"round": 1, "answer": "Python"}` to the same URL, or repeat
   the round-only request when the countdown reaches zero. The server settles
   timeouts on the next request. If time remains, resume the countdown.
4. When the response includes `points`, pass that single award to
   `showAward(points)`, including zero. Use `golden_cursor` for the persistent
   bonus. After the animation, if `outcome` is `playing`, open the next
   round using `completed_turns + 1`. Otherwise display `won` or `lost`,
   `total_score`, `depth` in meters and `layer`.

A malformed answer returns 400 before expiry. Unknown nonempty answers
score zero. Missing authentication returns 401 and an inaccessible game
returns 404. On 409 or an interrupted submission, reload the session and
resume from its completed turn count. For seven saved turns, a round-only
request returns the final result and retries any interrupted completion.

## Proposed rules

The seven fixed questions have curated rarity tiers, not live frequency
counts. Only listed answers and aliases score. Matches ignore case and
extra whitespace. Each round allows one submission. Easy rounds allow
30 seconds, medium 25 and hard 20. Each timer starts when its prompt is
requested, so animations between questions do not cost time.

Awards are 0, 10, 15, 30, 60, 85 or 100 points. Every point adds 10 meters.
A single 100 unlocks the golden cursor. Finish seven rounds at or beyond
the Computer Core (5,000 meters) to win. A perfect game reaches 7,000 meters.

Run `python -m unittest discover -s tests` from the repository root after
installing backend requirements. The unit tests need no running database.

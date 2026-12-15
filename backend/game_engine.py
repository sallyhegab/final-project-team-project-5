"""Digital Descent rules. Keep the answer bank on the server."""

from dataclasses import dataclass

from .game_sessions import SessionState, Turn

AWARDS = (10, 15, 30, 60, 85, 100)
LAYERS = ((0, "Hardware"), (1000, "Memory"), (3000, "Network"), (5000, "Computer Core"))


@dataclass(frozen=True)
class Question:
    """Groups run from common to rare. Separate accepted spellings with pipes."""

    key: str
    prompt: str
    difficulty: str
    seconds: int
    groups: tuple[str, ...]

    def score(self, answer: str) -> int:
        """Match a complete normalized answer, preserving punctuation like C++."""
        if not isinstance(answer, str) or len(answer) > 120 or not answer.strip():
            raise ValueError("Enter an answer of 1 to 120 characters")
        normalized = " ".join(answer.casefold().split())
        for points, group in zip(AWARDS, self.groups, strict=True):
            if normalized in group.split("|"):
                return points
        return 0


QUESTIONS = (
    Question(
        "language",
        "Name a programming language.",
        "easy",
        30,
        (
            "python|javascript|js",
            "java|c|c++|cpp",
            "c#|c sharp|csharp|typescript|php|swift",
            "ruby|go|golang|kotlin|r|rust",
            "scala|haskell|lua|dart|perl",
            "ada|fortran|cobol|elixir|lisp",
        ),
    ),
    Question(
        "browser",
        "Name a web browser.",
        "easy",
        30,
        (
            "chrome|google chrome",
            "safari|apple safari",
            "firefox|mozilla firefox|edge|microsoft edge",
            "opera|brave|internet explorer|ie",
            "vivaldi|tor|tor browser|arc",
            "lynx|netscape|netscape navigator|mosaic",
        ),
    ),
    Question(
        "os",
        "Name an operating system.",
        "medium",
        25,
        (
            "windows|microsoft windows",
            "macos|mac os|os x|mac os x",
            "android|ios|linux",
            "ubuntu|debian|chrome os|chromeos|fedora",
            "unix|freebsd|ms-dos|dos|arch linux",
            "openbsd|haiku|solaris|minix",
        ),
    ),
    Question(
        "database",
        "Name a database management system.",
        "medium",
        25,
        (
            "mysql",
            "mongodb|mongo",
            "postgresql|postgres|sqlite",
            "oracle|oracle database|sql server|microsoft sql server|redis",
            "mariadb|cassandra|apache cassandra|dynamodb",
            "neo4j|couchdb|duckdb|cockroachdb",
        ),
    ),
    Question(
        "protocol",
        "Name a network protocol.",
        "medium",
        25,
        (
            "http|https",
            "tcp|ip|tcp/ip",
            "udp|ftp|dns",
            "ssh|smtp|dhcp|tls",
            "icmp|imap|arp|sftp|websocket",
            "bgp|ospf|ntp|mqtt|snmp",
        ),
    ),
    Question(
        "structure",
        "Name a data structure.",
        "hard",
        20,
        (
            "array|list",
            "stack|queue",
            "linked list|tree|graph",
            "heap|hash table|hashtable|hash map|hashmap|binary tree",
            "binary search tree|bst|trie|deque|priority queue",
            "avl tree|red-black tree|red black tree|b-tree|segment tree|skip list",
        ),
    ),
    Question(
        "sort",
        "Name a sorting algorithm.",
        "hard",
        20,
        (
            "bubble sort|bubblesort",
            "selection sort|insertion sort",
            "merge sort|mergesort|quick sort|quicksort",
            "heap sort|heapsort|counting sort",
            "radix sort|bucket sort|shell sort|shellsort",
            "timsort|tim sort|introsort|cocktail shaker sort",
        ),
    ),
)


def progress(state: SessionState) -> dict:
    """Compute display values exclusively from persisted engine awards."""
    depth = state.total_score * 10
    layer = next(name for start, name in reversed(LAYERS) if depth >= start)
    finished = state.completed_turns >= len(QUESTIONS)
    outcome = "won" if depth >= LAYERS[-1][0] else "lost"
    return {
        "completed_turns": state.completed_turns,
        "total_score": state.total_score,
        "depth": depth,
        "layer": layer,
        "golden_cursor": any(t.points == 100 for t in state.turns),
        "outcome": outcome if finished else "playing",
    }


def evaluate(number: int, answer: str, *, expired: bool) -> Turn:
    """Use a stable ID so a retried submission cannot earn a second award."""
    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or not 1 <= number <= len(QUESTIONS)
    ):
        raise ValueError("Invalid round")
    question = QUESTIONS[number - 1]
    return Turn(str(number), question.key, 0 if expired else question.score(answer))

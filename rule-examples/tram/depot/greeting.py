"""Pick the greeting that the board shows in the morning."""

import random

# Six greetings, so that a week brings few repeats.
GREETINGS = [
    "Good morning",
    "Welcome aboard",
    "Mind the step",
    "Have a good day",
    "Nice to see you",
    "Hold on tight",
    "Off we go",
]


def greeting() -> str:
    return random.choice(GREETINGS)

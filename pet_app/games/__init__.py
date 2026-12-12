"""Mini-game registry. Add a QDialog subclass here to make it available in the menu."""

from pet_app.games.catch_carrots import CatchCarrotsGame
from pet_app.games.find_bunny import FindBunnyGame

GAMES = (
    CatchCarrotsGame,
    FindBunnyGame,
)


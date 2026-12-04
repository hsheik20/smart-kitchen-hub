"""Recipe providers behind one registry (M4.1a ADR-040; TheMealDB M4.3 ADR-041)."""
from .base import RecipeProvider, SourceUnavailable
from .registry import LEGACY_PROVIDER, RecipeRegistry, parse_recipe_id
from .seed import SeedProvider
from .themealdb import TheMealDBProvider
from .tinyplates import TinyPlatesProvider

__all__ = ["LEGACY_PROVIDER", "RecipeProvider", "RecipeRegistry", "SeedProvider", "SourceUnavailable",
           "TheMealDBProvider", "TinyPlatesProvider", "parse_recipe_id"]

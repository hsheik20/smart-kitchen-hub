"""Gordon, the minimal cooking assistant (ADR-049).

Scope: cooking questions, ingredient substitutions, measurements and timers. Numbers that matter are
produced by this app's own code, never by the model:
- `convert_units` runs `units.convert` (same-dimension only: no weight<->volume guesses);
- `set_timer` doesn't run anything here; it returns a timer for the device's local timer, which keeps
  counting during navigation and without a network.

Privacy and limits:
- Off unless SKH_ASSISTANT=on (or claude) and ANTHROPIC_API_KEY are set in the environment. The key
  never leaves the server; this module never reads or logs it.
- Kitchen sharing is off by default: the `my_kitchen` tool only exists for a request that carries
  kitchen names, which the app sends only when the user turns sharing on. Names only, no amounts.
- Gordon has NOT seen external recipe websites. `recipe_context` returns details only for recipes the
  app is permitted to display (steps shown in the app); for anything else it says so.
- Chat history lives in the device's memory for the session; nothing is stored here. Logs hold counts
  and timings only, never message text.
- Rate limits per device (client address): 20 requests per 10 minutes, 100 per day. 15 s timeout.
- Simulated mode (always available, clearly labelled): canned, deterministic replies for testing
  without a key; it can still set timers and convert units with the real local code.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import Recipe
from .quantities import clean
from .units import UNITS, IncompatibleUnitsError, are_compatible, convert, dimension

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"        # model id verified in the installed anthropic SDK (2.14.0)
TIMEOUT_S = 15.0
MAX_TOKENS = 500
MAX_TOOL_ROUNDS = 3
MAX_TIMER_MINUTES = 240
RATE_WINDOW_S, RATE_WINDOW_MAX = 600, 20
RATE_DAY_MAX = 100
LABEL = "Gordon is an AI assistant. Answers can be wrong, and he hasn't seen recipe websites."
SIMULATED_LABEL = "Simulated Gordon: canned demo replies, not AI. Timers and unit conversions are real."

SYSTEM_PROMPT = """You are Gordon, a friendly, practical cooking assistant on a kitchen touchscreen \
(Smart Kitchen Hub). Help with cooking techniques, ingredient substitutions, measurements and timers.

How to answer:
- Keep answers short and plain: at most about 80 words, no tables, no markdown headings.
- For any unit conversion, including weight to volume, call convert_units and use its result; never \
calculate conversions yourself.
- Weight and volume (for example grams and cups) can't be converted here: the app has no verified \
ingredient densities. When convert_units refuses, say the app can't convert it and suggest weighing the \
ingredient or using the recipe's own measurement. Never give approximate weight-to-volume equivalents, \
typical densities or "about N grams per cup" figures, not even as a rough guide.
- When the user wants a timer, call set_timer. Never pretend a timer is running without calling it.
- You have NOT seen any recipe website or external page the user may have open. Never claim to know \
what it says. If you need its details, ask the user to tell you.
- Only call recipe_context to learn about the recipe open in the app. If it says the recipe isn't \
available to you, ask the user for the details instead.
- Never invent a recipe's quantities, cooking times or temperatures. General guidance is fine when \
you say it is general.
- Food safety: poultry is safe at 165°F (74°C) in the thickest part, checked with a food \
thermometer; colour and clear juices aren't reliable. When unsure about safety, say so and suggest \
official food-safety guidance.
- If you are not sure, say so. Politely decline topics unrelated to cooking and food."""

TOOLS_BASE: list[dict[str, Any]] = [
    {"name": "convert_units",
     "description": "Convert an amount between units of the same kind (weight to weight, volume to volume). "
                    f"Units: {', '.join(sorted(UNITS))}. Fails for weight<->volume (needs density) and count units.",
     "input_schema": {"type": "object", "properties": {
         "amount": {"type": "number", "description": "The amount to convert, greater than zero."},
         "from_unit": {"type": "string"}, "to_unit": {"type": "string"}},
         "required": ["amount", "from_unit", "to_unit"], "additionalProperties": False}},
    {"name": "set_timer",
     "description": f"Start a countdown timer on the kitchen device (1 to {MAX_TIMER_MINUTES} minutes).",
     "input_schema": {"type": "object", "properties": {
         "minutes": {"type": "number", "description": "Duration in minutes; fractions allowed (0.5 = 30 seconds)."},
         "label": {"type": "string", "description": "Short label, e.g. 'rice'."}},
         "required": ["minutes", "label"], "additionalProperties": False}},
    {"name": "recipe_context",
     "description": "Title, ingredients and current step of the recipe open in the app, if the app is permitted "
                    "to show it. Returns 'not available' for external recipes you haven't seen.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
]
TOOL_MY_KITCHEN: dict[str, Any] = {
    "name": "my_kitchen",
    "description": "Names of the ingredients the user has in their kitchen (shared by the user; no amounts).",
    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}}


# ---------------------------------------------------------------- API models
class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=500)


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatTurn] = Field(min_length=1, max_length=8)
    recipe_id: Optional[str] = Field(default=None, max_length=120)
    step: Optional[int] = Field(default=None, ge=1, le=100)
    kitchen: Optional[list[str]] = Field(default=None, max_length=60)   # only sent when the user shares it
    mode: Literal["auto", "simulated"] = "auto"

    @field_validator("messages")
    @classmethod
    def _ends_with_user(cls, v: list[ChatTurn]) -> list[ChatTurn]:
        if v[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return v

    @field_validator("kitchen")
    @classmethod
    def _short_names(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is not None and any(len(n) > 60 or not n.strip() for n in v):
            raise ValueError("kitchen names must be short and non-empty")
        return v


class TimerAction(BaseModel):
    seconds: int = Field(ge=1, le=MAX_TIMER_MINUTES * 60)
    label: str = Field(max_length=40)


class Conversion(BaseModel):
    amount: str
    from_unit: str
    to_unit: str
    result: Optional[str]
    error: Optional[str]


class AssistantReply(BaseModel):
    reply: str
    mode: Literal["claude", "simulated"]
    model: Optional[str]
    timers: list[TimerAction] = []
    conversions: list[Conversion] = []
    notice: str


class AssistantStatus(BaseModel):
    real_available: bool
    model: Optional[str]
    message: str


class AssistantError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ---------------------------------------------------------------- deterministic tools
def convert_tool(amount: Any, from_unit: Any, to_unit: Any) -> Conversion:
    f, t = str(from_unit or "").strip().lower(), str(to_unit or "").strip().lower()
    f, t = _UNIT_ALIASES.get(f, f), _UNIT_ALIASES.get(t, t)
    try:
        a = Decimal(str(amount))
    except (InvalidOperation, ValueError):
        return Conversion(amount=str(amount), from_unit=f, to_unit=t, result=None, error="That amount isn't a number.")
    base = dict(amount=format(a.normalize(), "f"), from_unit=f, to_unit=t)
    if not a.is_finite() or a <= 0 or a > 1_000_000:
        return Conversion(**base, result=None, error="The amount must be a positive number.")
    if f not in UNITS or t not in UNITS:
        return Conversion(**base, result=None, error=f"Unknown unit. Known units: {', '.join(sorted(UNITS))}.")
    if not are_compatible(f, t):
        kinds = f"{dimension(f).value} to {dimension(t).value}"
        why = ("it depends on the ingredient's density" if {dimension(f).value, dimension(t).value} == {"mass", "volume"}
               else "count units only match themselves")
        return Conversion(**base, result=None, error=f"Can't convert {kinds}: {why}.")
    try:
        out = clean(convert(a, f, t))
    except IncompatibleUnitsError as exc:
        return Conversion(**base, result=None, error=str(exc))
    return Conversion(**base, result=f"{format(out.normalize(), 'f')} {t}", error=None)


_UNIT_ALIASES = {"gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg", "millilitre": "ml", "milliliter": "ml",
                 "millilitres": "ml", "milliliters": "ml", "litre": "l", "liter": "l", "litres": "l", "liters": "l",
                 "teaspoon": "tsp", "teaspoons": "tsp", "tablespoon": "tbsp", "tablespoons": "tbsp", "cups": "cup",
                 "ounce": "oz", "ounces": "oz", "pound": "lb", "pounds": "lb", "lbs": "lb", "fl oz": "fl_oz"}


def timer_tool(minutes: Any, label: Any) -> Optional[TimerAction]:
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return None
    if not (0 < m <= MAX_TIMER_MINUTES):
        return None
    return TimerAction(seconds=max(1, round(m * 60)), label=(str(label or "Timer").strip() or "Timer")[:40])


def recipe_context_text(recipe: Optional[Recipe], step: Optional[int]) -> str:
    """What Gordon may know about the open recipe: only recipes whose steps the app is allowed to show."""
    if recipe is None:
        return "not available: no recipe is open in the app."
    if not recipe.source.instruction_display_allowed or not recipe.steps:
        return ("not available: this recipe is on an external website you have not seen. "
                "Ask the user for the details you need.")
    lines = [f"Title: {recipe.title}", "Ingredients:"]
    for i in recipe.ingredients:
        amt = i.quantity.display_text or (f"{i.quantity.amount} {i.quantity.unit}" if i.quantity.amount is not None else "amount not stated")
        lines.append(f"- {amt} {i.display_name}" + (" (optional)" if i.optional else ""))
    if step and 1 <= step <= len(recipe.steps):
        lines.append(f"Current step {step} of {len(recipe.steps)}: {recipe.steps[step - 1].text}")
    return "\n".join(lines)


# ---------------------------------------------------------------- rate limits
class RateLimiter:
    def __init__(self, now: Callable[[], float] = time.time):
        self._now = now
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> Optional[str]:
        """None when allowed (and counted); otherwise a user-facing message."""
        with self._lock:
            now = self._now()
            q = self._hits[key]
            while q and q[0] < now - 86400:
                q.popleft()
            if sum(1 for t in q if t >= now - RATE_WINDOW_S) >= RATE_WINDOW_MAX:
                return "Gordon needs a short break: too many questions in the last few minutes. Timers still work."
            if len(q) >= RATE_DAY_MAX:
                return "Gordon has answered today's maximum number of questions on this device. Timers still work."
            q.append(now)
            return None


# ---------------------------------------------------------------- simulated mode
_TIMER_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|seconds?|secs?|hours?|hrs?)\b", re.I)
_CONVERT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z ]+?)\s+(?:to|in|into)\s+([a-z ]+?)\s*\??$", re.I)
_SUBS = {"buttermilk": "milk with a little lemon juice or vinegar stirred in, left for a few minutes",
         "egg": "for binding in baking, a tablespoon of ground flaxseed mixed with water and left to thicken",
         "butter": "oil in most savoury cooking; in baking it changes the texture",
         "sour cream": "plain yogurt", "breadcrumbs": "crushed crackers or rolled oats"}


def simulated_reply(req: AssistantRequest) -> AssistantReply:
    text = req.messages[-1].content.strip()
    low = text.lower()
    reply = AssistantReply(reply="", mode="simulated", model=None, notice=SIMULATED_LABEL)
    if "timer" in low and (m := _TIMER_RE.search(low)):
        n, unit = float(m.group(1)), m.group(2).lower()
        minutes = n / 60 if unit.startswith("s") else n * 60 if unit.startswith("h") else n
        t = timer_tool(minutes, "Timer")
        if t:
            reply.timers.append(t)
            reply.reply = f"(Simulated) Timer started for {m.group(1)} {m.group(2)}."
            return reply
    if (m := _CONVERT_RE.search(low)) and ("convert" in low or "how many" in low or " to " in low):
        c = convert_tool(m.group(1), m.group(2).strip(), m.group(3).strip())
        reply.conversions.append(c)
        reply.reply = f"(Simulated) {c.amount} {c.from_unit} = {c.result}." if c.result else f"(Simulated) {c.error}"
        return reply
    for item, sub in _SUBS.items():
        if item in low and ("substitut" in low or "instead" in low or "replace" in low or "don't have" in low):
            reply.reply = f"(Simulated) Instead of {item}, a common swap is {sub}."
            return reply
    reply.reply = ("(Simulated) I'm the demo version of Gordon. Try “set a timer for 10 minutes”, "
                   "“convert 2 cups to ml” or “what can I use instead of buttermilk?”. "
                   "Real cooking answers need the AI to be turned on.")
    return reply


# ---------------------------------------------------------------- real assistant
class Gordon:
    """Claude-backed assistant. `client` is injectable for tests; the real client reads the key from env."""

    def __init__(self, client: Any = None, model: Optional[str] = None):
        self.model = model or DEFAULT_MODEL
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(timeout=anthropic.Timeout(TIMEOUT_S, connect=5.0), max_retries=1)
        return self._client

    def reply(self, req: AssistantRequest, recipe: Optional[Recipe]) -> AssistantReply:
        import anthropic

        tools = list(TOOLS_BASE) + ([TOOL_MY_KITCHEN] if req.kitchen else [])
        messages: list[dict[str, Any]] = [{"role": t.role, "content": t.content} for t in req.messages]
        out = AssistantReply(reply="", mode="claude", model=self.model, notice=LABEL)
        started = time.monotonic()
        for _ in range(MAX_TOOL_ROUNDS + 1):
            try:
                resp = self._get_client().messages.create(model=self.model, max_tokens=MAX_TOKENS, system=SYSTEM_PROMPT,
                                                          tools=tools, messages=messages)
            except anthropic.APITimeoutError:
                raise AssistantError(504, "Gordon took too long to answer. Try again; timers still work.") from None
            except anthropic.APIConnectionError:
                raise AssistantError(503, "Gordon needs internet and can't reach the AI service. Timers and the "
                                          "unit converter still work.") from None
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
                raise AssistantError(502, "The AI service didn't accept this device's API key (see device/README.md).") from None
            except anthropic.NotFoundError:
                raise AssistantError(502, f"The AI model '{self.model}' isn't available to this API key. "
                                          "Set SKH_ASSISTANT_MODEL to another model.") from None
            except anthropic.RateLimitError:
                raise AssistantError(503, "The AI service is busy or a usage limit was reached. Try again shortly.") from None
            except anthropic.APIStatusError as exc:
                # Error type and request id only: never the question text or the key.
                err = getattr(exc, "body", None)
                err_type = err.get("error", {}).get("type") if isinstance(err, dict) else None
                log.warning("gordon api error: status=%s type=%s request_id=%s", exc.status_code, err_type,
                            getattr(exc, "request_id", None))
                raise AssistantError(502, f"The AI service returned an error ({exc.status_code}). Try again.") from None
            out.model = getattr(resp, "model", None) or self.model
            blocks = getattr(resp, "content", []) or []
            stop = getattr(resp, "stop_reason", None)
            if stop == "refusal":
                out.reply = "Sorry, I can't help with that one. Ask me about cooking, substitutions, measurements or timers."
                break
            if stop != "tool_use":
                text = " ".join(b.text for b in blocks if getattr(b, "type", None) == "text").strip()
                out.reply = text or "Sorry, I didn't get an answer. Please try again."
                if stop == "max_tokens":
                    out.reply += " (answer cut short)"
                break
            results = []
            for b in blocks:
                if getattr(b, "type", None) != "tool_use":
                    continue
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": self._run_tool(b.name, b.input or {}, req, recipe, out)})
            # Send the model's turn back exactly as received. Rebuilding it turned a "thinking" block into an
            # empty text block, which the API rejects with 400 (confirmed on the Pi, Dec 5).
            messages.append({"role": "assistant", "content": blocks})
            messages.append({"role": "user", "content": results})
        else:
            out.reply = out.reply or "Sorry, that took too many steps. Please ask again more simply."
        log.info("gordon reply: turns=%d tools=%d timers=%d secs=%.2f", len(req.messages), len(out.conversions) + len(out.timers),
                 len(out.timers), time.monotonic() - started)
        return out

    def _run_tool(self, name: str, args: dict[str, Any], req: AssistantRequest, recipe: Optional[Recipe], out: AssistantReply) -> str:
        if name == "convert_units":
            c = convert_tool(args.get("amount"), args.get("from_unit"), args.get("to_unit"))
            out.conversions.append(c)
            if c.result:
                return f"{c.amount} {c.from_unit} = {c.result}"
            if "density" in (c.error or ""):
                return (f"error: {c.error} The app has no verified density data, so do not estimate one or give an "
                        "approximate equivalent; suggest weighing the ingredient or using the recipe's own measurement.")
            return f"error: {c.error}"
        if name == "set_timer":
            t = timer_tool(args.get("minutes"), args.get("label"))
            if t is None:
                return f"error: timers must be between 1 second and {MAX_TIMER_MINUTES} minutes."
            out.timers.append(t)
            return f"Timer '{t.label}' started on the device for {t.seconds} seconds."
        if name == "recipe_context":
            return recipe_context_text(recipe, req.step)
        if name == "my_kitchen" and req.kitchen:
            return "The user's kitchen has: " + ", ".join(n.strip() for n in req.kitchen)
        return "error: that tool isn't available."


def gordon_from_env() -> Optional[Gordon]:
    if os.environ.get("SKH_ASSISTANT", "").strip().lower() not in ("on", "claude"):
        return None
    return Gordon(model=os.environ.get("SKH_ASSISTANT_MODEL", "").strip() or None)


def assistant_status(g: Optional[Gordon]) -> AssistantStatus:
    if g is None:
        return AssistantStatus(real_available=False, model=None,
                               message="AI Gordon isn't turned on on this device. Simulated Gordon (demo replies) is available.")
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip() and g._client is None:
        return AssistantStatus(real_available=False, model=g.model,
                               message="Gordon is turned on but no API key is set on this device. Simulated Gordon only.")
    return AssistantStatus(real_available=True, model=g.model,
                           message=f"Questions are sent to Anthropic's Claude API ({g.model}). {LABEL}")

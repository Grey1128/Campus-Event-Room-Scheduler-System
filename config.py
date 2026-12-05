
import sys
from exceptions import ValidationError


#Constants
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
DAY_START = 9            # first slot index (09:00)
DAY_END = 18             # day ends at 18:00 -> last slot index is 17
BLOCK_LENGTH = 3         # hours per block
BLOCK_STARTS = tuple(range(DAY_START, DAY_END, BLOCK_LENGTH))   # (9, 12, 15)
MAX_BLOCK_EVENTS = 2     # per organiser per week
BLOCK = "Block"
REGULAR = "Regular"

# Display symbols. Other modules use them as config.TICK etc. (not
# "from config import TICK") so use_safe_symbols() can swap them at start-up.
TICK, DASH, ARROW = "\u2713", "\u2013", "\u2192"




def use_safe_symbols():
    """Make sure the console can print the tick/dash/arrow symbols;
    fall back to plain ASCII if it cannot."""
    global TICK, DASH, ARROW
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        TICK, DASH, ARROW = "OK", "-", "->"


#Helper

def slot_label(slot):
    """9 -> '09:00'"""
    return f"{slot:02d}:00"


def time_range(start, duration):
    """(9, 3) -> '09:00-12:00'"""
    return f"{slot_label(start)}-{slot_label(start + duration)}"


def day_index(day):
    """'Tue' -> 1 (used to compare positions in the week)."""
    return WEEKDAYS.index(day)


def normalise_weekday(text):
    """Accept 'tue', 'Tuesday', 'TUE' ... and return 'Tue'."""
    short = text.strip()[:3].capitalize()
    if short not in WEEKDAYS:
        raise ValidationError(f"'{text}' is not a weekday (Mon-Fri)")
    return short


def normalise_mode(text):
    """Accept 'b', 'block', 'Regular', 'r' ... and return 'Block'/'Regular'."""
    value = text.strip().lower()
    if value in ("b", "block"):
        return BLOCK
    if value in ("r", "regular"):
        return REGULAR
    raise ValidationError(f"mode must be Block or Regular (got '{text}')")


def parse_list(text, upper=False):
    """'lab, Projector,,lab' -> ['lab', 'projector'] (trimmed, no duplicates)."""
    result = []
    for part in text.split(","):
        item = part.strip()
        item = item.upper() if upper else item.lower()
        if item and item not in result:
            result.append(item)
    return result


def format_list(items):
    return "[" + ", ".join(items) + "]"


def require_text(value, field):
    value = str(value).strip()
    if not value:
        raise ValidationError(f"{field} cannot be empty")
    return value


def require_positive_int(value, field):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a whole number (got '{value}')")
    if number <= 0:
        raise ValidationError(f"{field} must be greater than 0")
    return number


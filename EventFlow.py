import json
import os
import sys
from collections import namedtuple

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
DAY_START = 9            # first slot index (09:00)
DAY_END = 18             # day ends at 18:00 -> last slot index is 17
BLOCK_LENGTH = 3         # hours per block
BLOCK_STARTS = tuple(range(DAY_START, DAY_END, BLOCK_LENGTH))   # (9, 12, 15)
MAX_BLOCK_EVENTS = 2     # per organiser per week
BLOCK = "Block"
REGULAR = "Regular"


# Display symbols (fall back to ASCII if the console cannot print Unicode)
TICK, DASH, ARROW = "✓", "–", "→"

# A scheduled event's position in the week
Placement = namedtuple("Placement", "day room_code start end")


#Custom exceptions

class EventFlowError(Exception):
    """Base class for every error raised by EventFlow."""


class ValidationError(EventFlowError):
    """Bad input data (empty name, negative capacity, bad mode ...)."""


class NotFoundError(EventFlowError):
    """A room, event or organiser code does not exist."""


class DuplicateError(EventFlowError):
    """A code that must be unique already exists."""


class SchedulingError(EventFlowError):
    """Base class for rule violations while booking an event.

    `retryable` tells the menu whether choosing another day/slot/room
    could fix the problem.
    """
    retryable = True


class CapacityError(SchedulingError):
    """Room is too small for the expected attendees."""


class FeatureError(SchedulingError):
    """Room lacks one or more required features."""


class ModeMismatchError(SchedulingError):
    """Block event in a Regular room or vice versa."""


class TimeSlotError(SchedulingError):
    """Outside teaching hours or not aligned to a 3-hour block."""


class ClashError(SchedulingError):
    """One or more required slots are already taken."""


class DependencyError(SchedulingError):
    """A dependency is missing or not scheduled earlier."""


class BlockLimitError(SchedulingError):
    """Organiser already has the maximum number of Block events."""
    retryable = False


class DuplicateBookingError(SchedulingError):
    """The organiser has already scheduled this event this week."""
    retryable = False


class OwnershipError(SchedulingError):
    """The event belongs to a different organiser."""
    retryable = False


#Helper functions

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


#Sorting algo

#Searching algo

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

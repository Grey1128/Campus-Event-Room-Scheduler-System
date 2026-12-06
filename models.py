from collections import namedtuple

import config
from config import (WEEKDAYS, DAY_START, DAY_END, BLOCK_LENGTH, BLOCK_STARTS,
                    BLOCK, day_index, normalise_weekday, normalise_mode,
                    format_list, require_text, require_positive_int)
from exceptions import ValidationError

# where an event sits in the week: day, room and start/end slot
Placement = namedtuple("Placement", "day room_code start end")


#Room

class Room:
    def __init__(self, room_code, building, capacity, features, mode,
                 available_slots=None):
        self.room_code = require_text(room_code, "Room code").upper()
        self.building = require_text(building, "Building").upper()
        self.capacity = require_positive_int(capacity, "Capacity")
        self.features = list(features)
        self.mode = normalise_mode(mode)
        # default: free Mon-Fri, slots 9-17
        if available_slots is None:
            available_slots = {day: list(range(DAY_START, DAY_END))
                               for day in WEEKDAYS}
        self.available_slots = {day: sorted(slots)
                                for day, slots in available_slots.items()}

    def possible_starts(self, duration):
        """Block rooms: 09, 12, 15 only. Regular rooms: any hour that fits."""
        if self.mode == BLOCK:
            return [s for s in BLOCK_STARTS if s + duration <= DAY_END]
        return list(range(DAY_START, DAY_END - duration + 1))

    def is_free(self, day, start, duration):
        free = self.available_slots.get(day, [])
        return all(slot in free for slot in range(start, start + duration))

    def free_windows(self, duration):
        """Every (day, start) where the event still fits this week."""
        return [(day, start) for day in WEEKDAYS
                for start in self.possible_starts(duration)
                if self.is_free(day, start, duration)]

    def reserve(self, day, start, duration):
        """Remove the booked slots so they are no longer free."""
        for slot in range(start, start + duration):
            self.available_slots[day].remove(slot)

    def missing_features(self, required):
        return [f for f in required if f not in self.features]

    def fits(self, event):
        """Same mode, enough seats and every required feature."""
        return (self.mode == event.mode
                and self.capacity >= event.expected_attendees
                and not self.missing_features(event.required_features))

    # for saving to JSON
    def to_dict(self):
        return {"room_code": self.room_code, "building": self.building,
                "capacity": self.capacity, "features": self.features,
                "mode": self.mode, "available_slots": self.available_slots}

    @classmethod
    def from_dict(cls, data):
        return cls(data["room_code"], data["building"], data["capacity"],
                   data["features"], data["mode"], data.get("available_slots"))

    def __str__(self):
        return (f"{self.room_code} {config.DASH} {self.mode} {config.DASH} cap={self.capacity}"
                f" {config.DASH} features={format_list(self.features)}")


#Event

class Event:
    def __init__(self, event_code, name, organiser_id, expected_attendees,
                 required_features, duration_hours, mode, dependencies=None):
        self.event_code = require_text(event_code, "Event code").upper()
        self.name = require_text(name, "Event name")
        self.organiser_id = require_text(organiser_id, "Organiser ID").upper()
        self.expected_attendees = require_positive_int(expected_attendees,
                                                       "Expected attendees")
        self.required_features = list(required_features)
        self.duration_hours = require_positive_int(duration_hours, "Duration")
        self.mode = normalise_mode(mode)
        self.dependencies = list(dependencies or [])

        # extra checks that need more than one field
        if self.duration_hours > DAY_END - DAY_START:
            raise ValidationError(
                f"duration cannot exceed {DAY_END - DAY_START} hours (one day)")
        if self.mode == BLOCK and self.duration_hours % BLOCK_LENGTH != 0:
            raise ValidationError(
                "Block events must last a multiple of 3 hours")
        if self.event_code in self.dependencies:
            raise ValidationError("an event cannot depend on itself")

    def to_dict(self):
        return {"event_code": self.event_code, "name": self.name,
                "organiser_id": self.organiser_id,
                "expected_attendees": self.expected_attendees,
                "required_features": self.required_features,
                "duration_hours": self.duration_hours, "mode": self.mode,
                "dependencies": self.dependencies}

    @classmethod
    def from_dict(cls, data):
        return cls(data["event_code"], data["name"], data["organiser_id"],
                   data["expected_attendees"], data["required_features"],
                   data["duration_hours"], data["mode"],
                   data.get("dependencies", []))

    def __str__(self):
        return (f"{self.event_code} {config.DASH} {self.name} ({self.organiser_id})"
                f" {config.DASH} dur={self.duration_hours}h {config.DASH} mode={self.mode}"
                f" {config.DASH} req={format_list(self.required_features)}")


#Organiser

class Organiser:
    STATUSES = ("completed", "cancelled", "scheduled")

    def __init__(self, name, organiser_id, events_scheduled=None, record=None):
        self.name = require_text(name, "Name")
        self.organiser_id = require_text(organiser_id, "Organiser ID").upper()
        if " " in self.organiser_id:
            raise ValidationError("Organiser ID cannot contain spaces")
        self.events_scheduled = list(events_scheduled or [])
        self.record = dict(record or {})   # event code -> status

    def mark_scheduled(self, event_code):
        self.events_scheduled.append(event_code)
        self.record[event_code] = "scheduled"

    def codes_with_status(self, status):
        return [code for code, s in self.record.items() if s == status]

    def to_dict(self):
        return {"name": self.name, "organiser_id": self.organiser_id,
                "events_scheduled": self.events_scheduled,
                "record": self.record}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], data["organiser_id"],
                   data.get("events_scheduled"), data.get("record"))


#Schedule

class Schedule:
    def __init__(self):
        self.bookings = {}   # (day, room_code, slot) -> event_code

    def book(self, day, room_code, start, duration, event_code):
        for slot in range(start, start + duration):
            self.bookings[(day, room_code, slot)] = event_code

    def is_free(self, day, room_code, start, duration):
        return all((day, room_code, slot) not in self.bookings
                   for slot in range(start, start + duration))

    def placement(self, event_code):
        """Where an event is booked, or None if not scheduled yet."""
        keys = [k for k, code in self.bookings.items() if code == event_code]
        if not keys:
            return None
        day, room_code, _ = keys[0]
        slots = [slot for _, _, slot in keys]
        return Placement(day, room_code, min(slots), max(slots) + 1)

    def scheduled_codes(self):
        codes = []
        for code in self.bookings.values():
            if code not in codes:
                codes.append(code)
        return codes

    def __len__(self):
        return len(self.bookings)

    # JSON can't use tuple keys, so each booked slot is saved as one record
    def to_list(self):
        return [{"weekday": d, "room_code": r, "slot_index": s, "event_code": e}
                for (d, r, s), e in sorted(self.bookings.items(),
                                           key=lambda kv: (day_index(kv[0][0]),
                                                           kv[0][1], kv[0][2]))]

    @classmethod
    def from_list(cls, rows):
        schedule = cls()
        for row in rows:
            key = (normalise_weekday(row["weekday"]), row["room_code"].upper(),
                   int(row["slot_index"]))
            schedule.bookings[key] = row["event_code"].upper()
        return schedulefrom collections import namedtuple

import config
from config import (WEEKDAYS, DAY_START, DAY_END, BLOCK_LENGTH, BLOCK_STARTS,
                    BLOCK, day_index, normalise_weekday, normalise_mode,
                    format_list, require_text, require_positive_int)
from exceptions import ValidationError

Placement = namedtuple("Placement", "day room_code start end")


class Room:
    def __init__(self, room_code, building, capacity, features, mode,
                 available_slots=None):
        self.room_code = require_text(room_code, "Room code").upper()
        self.building = require_text(building, "Building").upper()
        self.capacity = require_positive_int(capacity, "Capacity")
        self.features = list(features)
        self.mode = normalise_mode(mode)
        if available_slots is None:
            available_slots = {day: list(range(DAY_START, DAY_END))
                               for day in WEEKDAYS}
        self.available_slots = {day: sorted(slots)
                                for day, slots in available_slots.items()}

    def possible_starts(self, duration):
        if self.mode == BLOCK:
            return [s for s in BLOCK_STARTS if s + duration <= DAY_END]
        return list(range(DAY_START, DAY_END - duration + 1))

    def is_free(self, day, start, duration):
        free = self.available_slots.get(day, [])
        return all(slot in free for slot in range(start, start + duration))

    def free_windows(self, duration):
        return [(day, start) for day in WEEKDAYS
                for start in self.possible_starts(duration)
                if self.is_free(day, start, duration)]

    def reserve(self, day, start, duration):
        for slot in range(start, start + duration):
            self.available_slots[day].remove(slot)

    def missing_features(self, required):
        return [f for f in required if f not in self.features]

    def fits(self, event):
        return (self.mode == event.mode
                and self.capacity >= event.expected_attendees
                and not self.missing_features(event.required_features))

    def to_dict(self):
        return {"room_code": self.room_code, "building": self.building,
                "capacity": self.capacity, "features": self.features,
                "mode": self.mode, "available_slots": self.available_slots}

    @classmethod
    def from_dict(cls, data):
        return cls(data["room_code"], data["building"], data["capacity"],
                   data["features"], data["mode"], data.get("available_slots"))

    def __str__(self):
        return (f"{self.room_code} {config.DASH} {self.mode} {config.DASH} cap={self.capacity}"
                f" {config.DASH} features={format_list(self.features)}")


class Event:
    def __init__(self, event_code, name, organiser_id, expected_attendees,
                 required_features, duration_hours, mode, dependencies=None):
        self.event_code = require_text(event_code, "Event code").upper()
        self.name = require_text(name, "Event name")
        self.organiser_id = require_text(organiser_id, "Organiser ID").upper()
        self.expected_attendees = require_positive_int(expected_attendees,
                                                       "Expected attendees")
        self.required_features = list(required_features)
        self.duration_hours = require_positive_int(duration_hours, "Duration")
        self.mode = normalise_mode(mode)
        self.dependencies = list(dependencies or [])

        if self.duration_hours > DAY_END - DAY_START:
            raise ValidationError(
                f"duration cannot exceed {DAY_END - DAY_START} hours (one day)")
        if self.mode == BLOCK and self.duration_hours % BLOCK_LENGTH != 0:
            raise ValidationError(
                "Block events must last a multiple of 3 hours")
        if self.event_code in self.dependencies:
            raise ValidationError("an event cannot depend on itself")

    def to_dict(self):
        return {"event_code": self.event_code, "name": self.name,
                "organiser_id": self.organiser_id,
                "expected_attendees": self.expected_attendees,
                "required_features": self.required_features,
                "duration_hours": self.duration_hours, "mode": self.mode,
                "dependencies": self.dependencies}

    @classmethod
    def from_dict(cls, data):
        return cls(data["event_code"], data["name"], data["organiser_id"],
                   data["expected_attendees"], data["required_features"],
                   data["duration_hours"], data["mode"],
                   data.get("dependencies", []))

    def __str__(self):
        return (f"{self.event_code} {config.DASH} {self.name} ({self.organiser_id})"
                f" {config.DASH} dur={self.duration_hours}h {config.DASH} mode={self.mode}"
                f" {config.DASH} req={format_list(self.required_features)}")


class Organiser:
    STATUSES = ("completed", "cancelled", "scheduled")

    def __init__(self, name, organiser_id, events_scheduled=None, record=None):
        self.name = require_text(name, "Name")
        self.organiser_id = require_text(organiser_id, "Organiser ID").upper()
        if " " in self.organiser_id:
            raise ValidationError("Organiser ID cannot contain spaces")
        self.events_scheduled = list(events_scheduled or [])
        self.record = dict(record or {})

    def mark_scheduled(self, event_code):
        self.events_scheduled.append(event_code)
        self.record[event_code] = "scheduled"

    def codes_with_status(self, status):
        return [code for code, s in self.record.items() if s == status]

    def to_dict(self):
        return {"name": self.name, "organiser_id": self.organiser_id,
                "events_scheduled": self.events_scheduled,
                "record": self.record}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], data["organiser_id"],
                   data.get("events_scheduled"), data.get("record"))


class Schedule:

    def __init__(self):
        self.bookings = {}

    def book(self, day, room_code, start, duration, event_code):
        for slot in range(start, start + duration):
            self.bookings[(day, room_code, slot)] = event_code

    def is_free(self, day, room_code, start, duration):
        return all((day, room_code, slot) not in self.bookings
                   for slot in range(start, start + duration))

    def placement(self, event_code):
        keys = [k for k, code in self.bookings.items() if code == event_code]
        if not keys:
            return None
        day, room_code, _ = keys[0]
        slots = [slot for _, _, slot in keys]
        return Placement(day, room_code, min(slots), max(slots) + 1)

    def scheduled_codes(self):
        codes = []
        for code in self.bookings.values():
            if code not in codes:
                codes.append(code)
        return codes

    def __len__(self):
        return len(self.bookings)

    def to_list(self):
        return [{"weekday": d, "room_code": r, "slot_index": s, "event_code": e}
                for (d, r, s), e in sorted(self.bookings.items(),
                                           key=lambda kv: (day_index(kv[0][0]),
                                                           kv[0][1], kv[0][2]))]

    @classmethod
    def from_list(cls, rows):
        schedule = cls()
        for row in rows:
            key = (normalise_weekday(row["weekday"]), row["room_code"].upper(),
                   int(row["slot_index"]))
            schedule.bookings[key] = row["event_code"].upper()
        return schedule

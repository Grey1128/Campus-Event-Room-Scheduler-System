import json

import config
from algorithms import merge_sort, linear_search, binary_search
from config import (WEEKDAYS, DAY_START, DAY_END, BLOCK_STARTS,
                    MAX_BLOCK_EVENTS, BLOCK, slot_label, time_range,
                    day_index, normalise_weekday, format_list)
from exceptions import (ValidationError, NotFoundError, DuplicateError,
                        CapacityError, FeatureError, ModeMismatchError,
                        TimeSlotError, ClashError, DependencyError,
                        BlockLimitError, DuplicateBookingError, OwnershipError)
from models import Room, Event, Organiser, Schedule, Placement


#Scheduling system

class EventFlow:
    def __init__(self):
        self.organisers = {}   # organiser_id -> Organiser
        self.rooms = {}        # room_code -> Room
        self.events = {}       # event_code -> Event (templates)
        self.schedule = Schedule()

    # Master data

    def register_organiser(self, name, organiser_id):
        organiser = Organiser(name, organiser_id)
        if organiser.organiser_id in self.organisers:
            raise DuplicateError(
                f"organiser ID {organiser.organiser_id} is already registered")
        self.organisers[organiser.organiser_id] = organiser
        return organiser

    def add_room(self, room_code, building, capacity, features, mode):
        room = Room(room_code, building, capacity, features, mode)
        if room.room_code in self.rooms:
            raise DuplicateError(f"room {room.room_code} already exists")
        self.rooms[room.room_code] = room
        return room

    def add_event(self, event_code, name, organiser_id, attendees, features,
                  duration, mode, dependencies):
        event = Event(event_code, name, organiser_id, attendees, features,
                      duration, mode, dependencies)
        if event.event_code in self.events:
            raise DuplicateError(f"event {event.event_code} already exists")
        if event.organiser_id not in self.organisers:
            raise NotFoundError(
                f"organiser {event.organiser_id} is not registered")
        # dependencies must be added before the event that needs them
        for dep in event.dependencies:
            if dep not in self.events:
                raise NotFoundError(f"dependency {dep} is not a known event")
        self.events[event.event_code] = event
        return event

    def get_organiser(self, organiser_id):
        organiser = self.organisers.get(organiser_id.strip().upper())
        if organiser is None:
            raise NotFoundError(f"organiser {organiser_id.strip().upper()} not found")
        return organiser

    # Search

    def find_event(self, code):
        """Linear search through the event templates."""
        return linear_search(list(self.events.values()), code.strip().upper(),
                             key=lambda e: e.event_code)

    def find_room(self, code):
        """Binary search - rooms are merge sorted by code first."""
        rooms_by_code = merge_sort(list(self.rooms.values()),
                                   key=lambda r: r.room_code)
        return binary_search(rooms_by_code, code.strip().upper(),
                             key=lambda r: r.room_code)

    # Recursion

    def dependency_chain(self, event_code, _seen=None):
        """EV106 -> EV103 -> EV102 gives ['EV103', 'EV102']."""
        seen = _seen if _seen is not None else []
        event = self.events.get(event_code)
        if event is None:
            return seen
        for dep in event.dependencies:
            if dep not in seen:
                seen.append(dep)
                self.dependency_chain(dep, seen)       # recursive call
        return seen

    def verify_dependencies(self, event, day=None, start=None, _path=None):
        """Every dependency must be scheduled and finish before this event."""
        path = (_path or []) + [event.event_code]
        verified = []
        for dep_code in event.dependencies:
            if dep_code in path:                      # A needs B, B needs A
                raise DependencyError(
                    "circular dependency " + f" {config.ARROW} ".join(path + [dep_code]))
            dep_event = self.events.get(dep_code)
            if dep_event is None:
                raise DependencyError(
                    f"dependency {dep_code} (needed by {event.event_code}) "
                    "does not exist")
            where = self.schedule.placement(dep_code)
            if where is None:
                raise DependencyError(
                    f"dependency {dep_code} (needed by {event.event_code}) "
                    "is not scheduled yet")
            if day is not None:
                # compare (day, slot) so Mon 12:00 comes before Wed 10:00
                dep_finish = (day_index(where.day), where.end)
                this_start = (day_index(day), start)
                if dep_finish > this_start:
                    raise DependencyError(
                        f"dependency {dep_code} ({where.day} "
                        f"{time_range(where.start, where.end - where.start)}) "
                        f"does not finish before {event.event_code} "
                        f"({day} {slot_label(start)})")
            # recursive call: the dependency's own chain must also be valid
            self.verify_dependencies(dep_event, where.day, where.start, path)
            verified.append((dep_code, where))
        return verified

    # Scheduling rules

    def block_count(self, organiser_id):
        """How many Block events this organiser has booked this week."""
        count = 0
        for code in self.schedule.scheduled_codes():
            event = self.events.get(code)
            if event and event.organiser_id == organiser_id and event.mode == BLOCK:
                count += 1
        return count

    def precheck(self, organiser, event):
        """Rules that don't need the day, slot or room."""
        if event.organiser_id != organiser.organiser_id:
            raise OwnershipError(
                f"{event.event_code} belongs to organiser {event.organiser_id}")
        if (event.event_code in organiser.events_scheduled
                or self.schedule.placement(event.event_code)):
            raise DuplicateBookingError(
                f"{event.event_code} is already scheduled this week")
        if event.mode == BLOCK and \
                self.block_count(organiser.organiser_id) >= MAX_BLOCK_EVENTS:
            raise BlockLimitError(
                f"organiser {organiser.organiser_id} exceeds weekly Block "
                f"limit ({MAX_BLOCK_EVENTS})")

    def candidate_rooms(self, event):
        """Rooms that fit the event and still have a free window."""
        return [room for room in self.rooms.values()
                if room.fits(event) and room.free_windows(event.duration_hours)]

    def validate_booking(self, organiser, event, room, day, start):
        """Raise the error for the first rule that fails."""
        self.precheck(organiser, event)
        duration = event.duration_hours

        if room.mode != event.mode:
            raise ModeMismatchError(
                f"{event.mode} event cannot use {room.mode} room {room.room_code}")
        if room.capacity < event.expected_attendees:
            raise CapacityError(
                f"room {room.room_code} holds {room.capacity} but "
                f"{event.expected_attendees} attendees are expected")
        missing = room.missing_features(event.required_features)
        if missing:
            raise FeatureError(
                f"room {room.room_code} is missing {format_list(missing)}")
        if start < DAY_START or start + duration > DAY_END:
            raise TimeSlotError(
                f"{time_range(start, duration)} is outside "
                f"{slot_label(DAY_START)}-{slot_label(DAY_END)}")
        if event.mode == BLOCK and start not in BLOCK_STARTS:
            raise TimeSlotError(
                "Block events must start at "
                + ", ".join(f"{s:02d}" for s in BLOCK_STARTS))
        # slot must be free in the room and in the schedule
        if not room.is_free(day, start, duration) or \
                not self.schedule.is_free(day, room.room_code, start, duration):
            raise ClashError(
                f"room {room.room_code} is not free {day} "
                f"{time_range(start, duration)}")
        return self.verify_dependencies(event, day, start)

    def schedule_event(self, organiser_id, event_code, day, start, room_code):
        organiser = self.get_organiser(organiser_id)
        event = self.events.get(event_code.strip().upper())
        if event is None:
            raise NotFoundError(f"event {event_code.strip().upper()} not found")
        room = self.rooms.get(room_code.strip().upper())
        if room is None:
            raise NotFoundError(f"room {room_code.strip().upper()} not found")
        day = normalise_weekday(day)
        start = int(start)

        self.validate_booking(organiser, event, room, day, start)

        # every rule passed, so reserve the slots
        room.reserve(day, start, event.duration_hours)
        self.schedule.book(day, room.room_code, start, event.duration_hours,
                           event.event_code)
        organiser.mark_scheduled(event.event_code)
        return Placement(day, room.room_code, start, start + event.duration_hours)

    # Sorting

    def start_key(self, event):
        where = self.schedule.placement(event.event_code)
        if where is None:
            return (len(WEEKDAYS), DAY_END)   # unscheduled go last
        return (day_index(where.day), where.start)

    def start_label(self, event):
        where = self.schedule.placement(event.event_code)
        return f"{where.day} {slot_label(where.start)}" if where else "unscheduled"

    # File I/O

    def save(self, filename):
        data = {
            "organisers": [o.to_dict() for o in self.organisers.values()],
            "rooms": [r.to_dict() for r in self.rooms.values()],
            "events": [e.to_dict() for e in self.events.values()],
            "bookings": self.schedule.to_list(),
        }
        with open(filename, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)

    def load(self, filename):
        """Build everything first, then swap it in, so a bad file changes nothing."""
        with open(filename, "r", encoding="utf-8") as file:
            data = json.load(file)
        try:
            organisers = {o.organiser_id: o for o in
                          map(Organiser.from_dict, data["organisers"])}
            rooms = {r.room_code: r for r in map(Room.from_dict, data["rooms"])}
            events = {e.event_code: e for e in map(Event.from_dict, data["events"])}
            schedule = Schedule.from_list(data["bookings"])
        except (KeyError, TypeError, AttributeError) as error:
            raise ValidationError(f"file is missing or has bad data ({error})")
        # every booking must point to a room and event that exist
        for (_, room_code, _), code in schedule.bookings.items():
            if room_code not in rooms or code not in events:
                raise ValidationError(
                    f"booking refers to unknown room/event ({room_code}, {code})")
        self.organisers, self.rooms = organisers, rooms
        self.events, self.schedule = events, schedule
        return len(schedule)

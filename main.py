import json
import os
import config
from algorithms import SORT_ALGORITHMS
from config import (BLOCK, REGULAR, slot_label, time_range, normalise_weekday,normalise_mode, parse_list, format_list,require_positive_int)
from exceptions import (EventFlowError, ValidationError,NotFoundError, SchedulingError)

from models import Organiser
from schedular import EventFlow

#Sample data
def load_sample_data(app):
    for name, oid in [("Ava Thompson", "O2001"), ("Noah Patel", "O2002"),
                      ("Mia Nguyen", "O2003")]:
        app.register_organiser(name, oid)
    # past-week history so View Organiser Record has something to show
    app.organisers["O2001"].record.update({"EV090": "completed",
                                           "EV045": "cancelled"})

    app.add_room("B1.201", "B1", 60, ["projector", "accessible"], REGULAR)
    app.add_room("B1.310", "B1", 28, ["lab", "projector"], BLOCK)
    app.add_room("C2.105", "C2", 120, ["projector", "stage", "accessible"], REGULAR)

    app.add_event("EV101", "Welcome Briefing", "O2001", 80, ["projector"], 2, REGULAR, [])
    app.add_event("EV102", "Robotics Lab Intro", "O2001", 25, ["lab", "projector"], 3, BLOCK, [])
    app.add_event("EV103", "Robotics Showcase", "O2001", 100, ["projector", "stage"], 2, REGULAR, ["EV102"])
    app.add_event("EV201", "Entrepreneurship 101", "O2002", 50, ["projector"], 1, REGULAR, [])



# Input helpers (all user input goes through these)

class QuitProgram(Exception):
    """Raised when input ends (Ctrl+D / Ctrl+Z) so the program exits cleanly."""


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        raise QuitProgram


def ask_yes_no(prompt):
    while True:
        answer = ask(prompt).lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("  Please enter y or n.")


def ask_choice(prompt, options):
    """Case-insensitive; accepts a unique prefix ('ex' -> 'ExpectedAttendees')."""
    while True:
        answer = ask(prompt).lower()
        matches = [o for o in options if o.lower().startswith(answer)] if answer else []
        exact = [o for o in options if o.lower() == answer]
        if exact:
            return exact[0]
        if len(matches) == 1:
            return matches[0]
        print(f"  Please choose one of: {', '.join(options)}")


def ask_valid(prompt, convert):
    """Keep asking until `convert(text)` succeeds (it raises ValidationError)."""
    while True:
        try:
            return convert(ask(prompt))
        except ValidationError as error:
            print(f"  Invalid input: {error}.")


# Menu actions

def menu_register_organiser(app):
    name = ask("Name: ")
    organiser_id = ask("Organiser ID: ")
    organiser = app.register_organiser(name, organiser_id)
    print(f"Organiser profile created: {organiser.name} (ID: {organiser.organiser_id}).")


def menu_add_room(app):
    code = ask("Room Code: ")
    building = ask("Building: ")
    capacity = ask_valid("Capacity: ", lambda t: require_positive_int(t, "Capacity"))
    features = parse_list(ask("Features (comma-separated): "))
    mode = ask_valid("Mode (Block/Regular): ", normalise_mode)
    room = app.add_room(code, building, capacity, features, mode)
    print(f"Room '{room.room_code}' added ({room.mode}, cap={room.capacity}, "
          f"features={format_list(room.features)}).")


def menu_add_event(app):
    code = ask("Event Code: ")
    name = ask("Name: ")
    organiser_id = ask("Organiser ID: ")
    attendees = ask_valid("Expected Attendees: ",
                          lambda t: require_positive_int(t, "Expected attendees"))
    features = parse_list(ask("Required Features: "))
    duration = ask_valid("Duration (hours): ",
                         lambda t: require_positive_int(t, "Duration"))
    mode = ask_valid("Mode (Block/Regular): ", normalise_mode)
    dependencies = parse_list(ask("Dependencies (codes, comma-separated): "), upper=True)
    event = app.add_event(code, name, organiser_id, attendees, features,
                          duration, mode, dependencies)
    print(f"Event '{event.event_code} - {event.name}' created for organiser "
          f"{event.organiser_id}.")


def menu_view_rooms(app):
    if not app.rooms:
        print("No rooms added yet.")
        return
    print("Rooms:")
    for number, room in enumerate(app.rooms.values(), start=1):
        print(f"{number}) {room}")


def menu_search(app):
    target = ask_choice("Search type (Event/Room): ", ["Event", "Room"])
    code = ask("Code: ")
    if target == "Event":
        event = app.find_event(code)                       # linear search
        if event is None:
            print(f"No event with code '{code.upper()}' (linear search).")
            return
        print(f"Found Event: {event}")
        chain = app.dependency_chain(event.event_code)
        if chain:
            print(f"  Dependency chain: {f' {config.ARROW} '.join(chain)}")
        where = app.schedule.placement(event.event_code)
        if where:
            print(f"  Scheduled: {where.day} @"
                  f"{time_range(where.start, where.end - where.start)}, "
                  f"room {where.room_code}")
    else:
        room = app.find_room(code)                         # binary search
        if room is None:
            print(f"No room with code '{code.upper()}' (binary search).")
            return
        print(f"Found Room: {room}")
        free = sum(len(slots) for slots in room.available_slots.values())
        print(f"  Free 1-hour slots this week: {free}")


def menu_sort(app):
    target = ask_choice("Sort target (Events/Rooms): ", ["Events", "Rooms"])
    if target == "Events":
        keys = {
            "StartTime": (app.start_key, app.start_label),
            "Duration": (lambda e: e.duration_hours, lambda e: f"{e.duration_hours}h"),
            "ExpectedAttendees": (lambda e: e.expected_attendees,
                                  lambda e: str(e.expected_attendees)),
        }
        items = list(app.events.values())
    else:
        keys = {
            "Capacity": (lambda r: r.capacity, lambda r: str(r.capacity)),
            "RoomCode": (lambda r: r.room_code, lambda r: r.room_code),
        }
        items = list(app.rooms.values())

    sort_by = ask_choice(f"Sort by ({'/'.join(keys)}): ", list(keys))
    algorithm = ask_choice(f"Algorithm ({'/'.join(SORT_ALGORITHMS)}): ",
                           list(SORT_ALGORITHMS))
    key_func, label_func = keys[sort_by]
    algo_name, algo_func = SORT_ALGORITHMS[algorithm]

    result = algo_func(items, key_func)
    print(f"{target} sorted by {sort_by} ({algo_name}):")
    if not result:
        print("  (nothing to sort)")
    for number, item in enumerate(result, start=1):
        if target == "Events":
            print(f"{number}) {item.event_code} {config.DASH} {item.name} {config.DASH} {label_func(item)}")
        else:
            print(f"{number}) {item.room_code} {config.DASH} {item.mode} {config.DASH} cap={item.capacity}")


def menu_plan_schedule(app):
    organiser = app.get_organiser(ask("Organiser ID: "))
    print(f"Organiser {organiser.organiser_id} {config.DASH} Block events scheduled "
          f"this week: {app.block_count(organiser.organiser_id)}")
    scheduled = organiser.codes_with_status("scheduled")
    print(f"Already scheduled: {', '.join(scheduled) if scheduled else 'none'}")

    codes = parse_list(ask("Select events to schedule: "), upper=True)
    if not codes:
        print("No events selected.")
        return
    for code in codes:
        print()
        schedule_one_event(app, organiser, code)


def schedule_one_event(app, organiser, code):
    """Interactive flow for a single event inside Menu 7."""
    event = app.events.get(code)
    if event is None:
        print(f"Cannot schedule {code}: event not found.")
        return
    print(f"{event.event_code} ({event.mode}, {event.duration_hours}h):")
    try:
        app.precheck(organiser, event)
        verified = app.verify_dependencies(event)          # recursive
    except SchedulingError as error:
        print(f"Cannot schedule {code}: {error}.")
        return

    if verified:
        for dep_code, where in verified:
            print(f"- Dependencies: {dep_code} {config.ARROW} scheduled {where.day} "
                  f"{time_range(where.start, where.end - where.start)} {config.TICK}")
    else:
        print("- Dependencies: none")

    candidates = app.candidate_rooms(event)
    if not candidates:
        print(f"Cannot schedule {code}: no room meets the features, capacity "
              "and free-slot requirements.")
        return
    print(f"- Candidate rooms (features & capacity): "
          f"{', '.join(r.room_code for r in candidates)}")

    while True:
        day = ask_valid(f"Preferred weekday for {code}: ", normalise_weekday)
        hint = " (Block: 09, 12 or 15)" if event.mode == BLOCK else ""
        start = ask_valid(f"Start slot (24h){hint}: ",
                          lambda t: require_positive_int(t, "Start slot"))
        default = candidates[0].room_code
        room_code = ask(f"Preferred room [{default}]: ") or default
        if not ask_yes_no("Confirm? (y/n) "):
            print(f"Skipped {code}.")
            return
        try:
            where = app.schedule_event(organiser.organiser_id, code, day, start,
                                       room_code)
        except (SchedulingError, NotFoundError) as error:
            print(f"Cannot schedule {code}: {error}.")
            if getattr(error, "retryable", True) and \
                    ask_yes_no("Try a different day/slot/room? (y/n) "):
                continue
            return
        break

    for dep_code, dep_where in verified:
        same_day = dep_where.day == where.day
        print(f"- Order check: {dep_code} ends {dep_where.day} "
              f"{slot_label(dep_where.end)}, before {code} "
              f"{'(same day, earlier slot)' if same_day else '(earlier in week)'} {config.TICK}")
    print(f"- Assigned: {where.day} @{time_range(where.start, where.end - where.start)}, "
          f"room {where.room_code} {config.TICK}")
    if event.mode == BLOCK:
        print(f"- Block events for {organiser.organiser_id} this week: "
              f"{app.block_count(organiser.organiser_id)}")


def ask_filename():
    filename = ask("Filename: ")
    if not filename:
        raise ValidationError("filename cannot be empty")
    if not filename.lower().endswith(".json"):
        filename += ".json"
    return filename


def menu_save(app):
    filename = ask_filename()
    try:
        app.save(filename)
    except OSError as error:
        print(f"Could not save '{filename}': {error.strerror}.")
        return
    print(f"Schedule saved to '{filename}'.")


def menu_load(app):
    filename = ask_filename()
    if not os.path.exists(filename):
        print(f"File '{filename}' not found.")
        return
    try:
        count = app.load(filename)
    except json.JSONDecodeError:
        print(f"'{filename}' is not valid JSON - nothing loaded.")
        return
    except OSError as error:
        print(f"Could not read '{filename}': {error.strerror}.")
        return
    print(f"Schedule loaded. {count} bookings restored.")

def menu_view_record(app):
    organiser = app.get_organiser(ask("Organiser ID: "))
    print(f"Record for {organiser.name} ({organiser.organiser_id})")
    for status in Organiser.STATUSES:
        codes = organiser.codes_with_status(status)
        print(f"- {status.capitalize()}: {', '.join(codes) if codes else 'none'}")
    print(f"Block events this week: {app.block_count(organiser.organiser_id)}")


# Main menu

MENU_ACTIONS = {
    "1": menu_register_organiser,
    "2": menu_add_room,
    "3": menu_add_event,
    "4": menu_view_rooms,
    "5": menu_search,
    "6": menu_sort,
    "7": menu_plan_schedule,
    "8": menu_save,
    "9": menu_load,
    "10": menu_view_record
}

MENU_TEXT = """
========== EventFlow {dash} Campus Scheduler ==========
1. Register Organiser
2. Add a Room
3. Add an Event Template
4. View All Rooms
5. Search (Event or Room)
6. Sort (Events or Rooms)
7. Plan Weekly Schedule (assign events to rooms & slots)
8. Save Schedule to File
9. Load Schedule from File
10. View menu record
11. Exit
=================================================="""



def main():
    config.use_safe_symbols()
    app = EventFlow()
    try:
        if ask_yes_no("Load the course sample data? (y/n) "):
            load_sample_data(app)
            print("Sample organisers, rooms and events loaded.")

        while True:
            print(MENU_TEXT.format(dash=config.DASH))
            choice = ask("Enter your choice (1-11): ")
            if choice == "11":
                break
            action = MENU_ACTIONS.get(choice)
            if action is None:
                print("Invalid choice - please enter a number from 1 to 11.")
                continue
            try:
                action(app)
            except EventFlowError as error:     # every custom error lands here
                print(f"Error: {error}.")
    except (QuitProgram, KeyboardInterrupt):
        print()
    print("Exiting EventFlow. Goodbye!")




if __name__ == "__main__":
    main()

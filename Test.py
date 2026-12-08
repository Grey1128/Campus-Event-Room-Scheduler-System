"""Automated tests for EventFlow.  Run with:  python -m unittest test_eventflow"""
import json
import os
import tempfile
import unittest

import config
from algorithms import (merge_sort, quick_sort, selection_sort, binary_search,
                        linear_search)
from config import BLOCK
from exceptions import (BlockLimitError, CapacityError, ClashError,
                        DependencyError, DuplicateBookingError, DuplicateError,
                        FeatureError, ModeMismatchError, NotFoundError,
                        OwnershipError, TimeSlotError, ValidationError)
from main import load_sample_data
from models import Room
from schedular import EventFlow


class AlgorithmTests(unittest.TestCase):
    data = [5, 3, 9, 1, 5, 7, 2]

    def test_sorts_agree_with_sorted(self):
        for sort in (merge_sort, quick_sort, selection_sort):
            self.assertEqual(sort(self.data, key=lambda x: x), sorted(self.data))

    def test_sort_empty_and_single(self):
        for sort in (merge_sort, quick_sort, selection_sort):
            self.assertEqual(sort([], key=lambda x: x), [])
            self.assertEqual(sort([4], key=lambda x: x), [4])

    def test_searches(self):
        ordered = sorted(self.data)
        for target in ordered:
            self.assertEqual(binary_search(ordered, target, key=lambda x: x), target)
        self.assertIsNone(binary_search(ordered, 42, key=lambda x: x))
        self.assertEqual(linear_search(self.data, 7, key=lambda x: x), 7)
        self.assertIsNone(linear_search(self.data, 42, key=lambda x: x))


class SymbolTests(unittest.TestCase):
    def test_ascii_fallback_reaches_other_modules(self):
        """Symbols swapped in config must show up in output from models.py."""
        saved = (config.TICK, config.DASH, config.ARROW)
        try:
            config.TICK, config.DASH, config.ARROW = "OK", "-", "->"
            room = Room("B1.201", "B1", 60, ["projector"], "Regular")
            self.assertEqual(str(room), "B1.201 - Regular - cap=60 - features=[projector]")
        finally:
            config.TICK, config.DASH, config.ARROW = saved


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.app = EventFlow()
        load_sample_data(self.app)

    def test_sample_flow_from_brief(self):
        self.app.schedule_event("O2001", "EV102", "Tue", 9, "B1.310")
        self.app.schedule_event("O2001", "EV103", "Wed", 10, "C2.105")
        self.assertEqual(self.app.block_count("O2001"), 1)
        self.assertEqual(len(self.app.schedule), 5)       # 3 + 2 slots

    def test_capacity(self):
        with self.assertRaises(CapacityError):            # 80 people, cap 60
            self.app.schedule_event("O2001", "EV101", "Mon", 9, "B1.201")

    def test_features(self):
        self.app.add_room("D1.001", "D1", 200, ["projector"], "Regular")
        self.app.schedule_event("O2001", "EV102", "Mon", 9, "B1.310")
        with self.assertRaises(FeatureError):             # needs stage
            self.app.schedule_event("O2001", "EV103", "Tue", 9, "D1.001")

    def test_mode_mismatch(self):
        with self.assertRaises(ModeMismatchError):
            self.app.schedule_event("O2001", "EV102", "Mon", 9, "C2.105")

    def test_block_alignment_and_hours(self):
        with self.assertRaises(TimeSlotError):
            self.app.schedule_event("O2001", "EV102", "Mon", 10, "B1.310")
        with self.assertRaises(TimeSlotError):
            self.app.schedule_event("O2002", "EV201", "Mon", 18, "B1.201")

    def test_clash(self):
        self.app.schedule_event("O2002", "EV201", "Mon", 10, "C2.105")
        with self.assertRaises(ClashError):               # 09-11 overlaps 10-11
            self.app.schedule_event("O2001", "EV101", "Mon", 9, "C2.105")

    def test_dependency_missing(self):
        with self.assertRaises(DependencyError):
            self.app.schedule_event("O2001", "EV103", "Wed", 10, "C2.105")

    def test_dependency_order(self):
        self.app.schedule_event("O2001", "EV102", "Wed", 9, "B1.310")
        with self.assertRaises(DependencyError):          # earlier day
            self.app.schedule_event("O2001", "EV103", "Tue", 10, "C2.105")
        with self.assertRaises(DependencyError):          # same day, overlaps
            self.app.schedule_event("O2001", "EV103", "Wed", 11, "C2.105")
        # same day, after EV102 ends at 12:00 -> allowed
        self.app.schedule_event("O2001", "EV103", "Wed", 12, "C2.105")

    def test_recursive_chain(self):
        self.app.add_event("EV104", "Robotics Awards", "O2001", 90,
                           ["projector"], 1, "Regular", ["EV103"])
        self.assertEqual(self.app.dependency_chain("EV104"), ["EV103", "EV102"])
        self.app.schedule_event("O2001", "EV102", "Mon", 9, "B1.310")
        self.app.schedule_event("O2001", "EV103", "Tue", 9, "C2.105")
        self.app.schedule_event("O2001", "EV104", "Wed", 9, "C2.105")

    def test_circular_dependency_detected(self):
        # cycles can only arrive via a hand-edited file; simulate one
        self.app.events["EV102"].dependencies = ["EV103"]
        with self.assertRaises(DependencyError):
            self.app.verify_dependencies(self.app.events["EV103"])

    def test_block_limit(self):
        for code in ("EV301", "EV302", "EV303"):
            self.app.add_event(code, "Lab " + code, "O2003", 10, ["lab"], 3, BLOCK, [])
        self.app.schedule_event("O2003", "EV301", "Mon", 9, "B1.310")
        self.app.schedule_event("O2003", "EV302", "Mon", 12, "B1.310")
        with self.assertRaises(BlockLimitError):
            self.app.schedule_event("O2003", "EV303", "Mon", 15, "B1.310")

    def test_no_duplicates_and_ownership(self):
        self.app.schedule_event("O2002", "EV201", "Mon", 9, "B1.201")
        with self.assertRaises(DuplicateBookingError):
            self.app.schedule_event("O2002", "EV201", "Tue", 9, "B1.201")
        with self.assertRaises(OwnershipError):
            self.app.schedule_event("O2003", "EV101", "Mon", 9, "C2.105")

    def test_master_data_validation(self):
        with self.assertRaises(DuplicateError):
            self.app.register_organiser("Someone", "o2001")
        with self.assertRaises(ValidationError):
            self.app.add_room("X1", "X", -5, [], "Regular")
        with self.assertRaises(ValidationError):           # 4h Block event
            self.app.add_event("EV900", "Bad", "O2001", 5, [], 4, BLOCK, [])
        with self.assertRaises(NotFoundError):
            self.app.add_event("EV900", "Bad", "O9999", 5, [], 1, "Regular", [])
        with self.assertRaises(NotFoundError):
            self.app.add_event("EV900", "Bad", "O2001", 5, [], 1, "Regular", ["EV999"])

    def test_search(self):
        self.assertEqual(self.app.find_event("ev102").name, "Robotics Lab Intro")
        self.assertEqual(self.app.find_room("b1.310").capacity, 28)
        self.assertIsNone(self.app.find_room("Z9.999"))

    def test_save_and_load_round_trip(self):
        self.app.schedule_event("O2001", "EV102", "Tue", 9, "B1.310")
        path = os.path.join(tempfile.mkdtemp(), "week.json")
        self.app.save(path)

        fresh = EventFlow()
        self.assertEqual(fresh.load(path), 3)
        self.assertEqual(fresh.schedule.placement("EV102").day, "Tue")
        self.assertNotIn(9, fresh.rooms["B1.310"].available_slots["Tue"])
        self.assertEqual(fresh.block_count("O2001"), 1)
        # rules still apply after loading
        fresh.schedule_event("O2002", "EV201", "Tue", 9, "C2.105")
        with self.assertRaises(ClashError):
            fresh.schedule_event("O2001", "EV101", "Tue", 9, "C2.105")
        with self.assertRaises(DuplicateBookingError):
            fresh.schedule_event("O2001", "EV102", "Wed", 9, "B1.310")

    def test_load_rejects_bad_file(self):
        path = os.path.join(tempfile.mkdtemp(), "bad.json")
        with open(path, "w") as f:
            json.dump({"rooms": []}, f)
        with self.assertRaises(ValidationError):
            self.app.load(path)
        self.assertIn("EV102", self.app.events)          # old data untouched


if __name__ == "__main__":
    unittest.main()

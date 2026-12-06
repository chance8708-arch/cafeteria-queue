"""Cafeteria Queue: shared Python rules for the website and Flask application.

class_order is a list. current_index is the position being served.
The loop in queue_view gives every class its status. A position equal to
len(class_order) means the queue has finished.
"""

import copy
import json
import re
from datetime import date

# These are the 15 groups in this school. A lunch queue may use any subset.
SCHOOL_CLASSES = []
for grade in range(7, 12):
    for section in ["A", "B", "C"]:
        SCHOOL_CLASSES.append(str(grade) + section)


def initial_state():
    """Example order for all 15 groups, not the real school timetable."""
    return {
        "class_order": list(SCHOOL_CLASSES),
        "current_index": 3,
        "mode": "demo",
        "demo_version": 2,
        "menu": [],
        "announcements": [],
    }


def upgrade_demo(state):
    """Expand only the old six-class example. Keep school queues unchanged."""
    old_order = SCHOOL_CLASSES[:6]
    if state.get("mode") != "demo" or state.get("demo_version") == 2 or state.get("class_order") != old_order:
        return state
    updated = copy.deepcopy(state)
    updated["class_order"] = list(SCHOOL_CLASSES)
    updated["demo_version"] = 2
    if state["current_index"] == len(old_order):
        updated["current_index"] = len(SCHOOL_CLASSES)
    return updated


def validate_order(values):
    """Reject invalid or repeated class names before changing the queue."""
    if not isinstance(values, list) or len(values) > len(SCHOOL_CLASSES):
        raise ValueError("Use a list of up to 15 school classes.")
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Each class name must be text.")
        name = value.strip().upper()
        if name not in SCHOOL_CLASSES:
            raise ValueError("Use Grades 7 to 11, with A, B or C in each grade.")
        if name in result:
            raise ValueError("A class cannot appear twice in the queue.")
        result.append(name)
    return result


def validate_state(state):
    if not isinstance(state, dict):
        raise ValueError("Queue data is not valid.")
    order = validate_order(state.get("class_order"))
    index = state.get("current_index")
    if type(index) is not int or not 0 <= index <= len(order):
        raise ValueError("The current class position is not valid.")
    if state.get("mode") not in ("demo", "school"):
        raise ValueError("Choose demo data or school data.")
    for field in ("menu", "announcements"):
        if not isinstance(state.get(field), list) or len(state[field]) > 20:
            raise ValueError("Use up to 20 menu items or announcements.")
    for item in state["menu"]:
        if not isinstance(item, dict):
            raise ValueError("Menu information is not valid.")
        for field, limit in (("title", 80), ("description", 300)):
            if not isinstance(item.get(field), str) or len(item[field]) > limit:
                raise ValueError("A menu title or description is too long.")
        if not item["title"].strip():
            raise ValueError("Enter a menu title.")
    for item in state["announcements"]:
        if not isinstance(item, dict):
            raise ValueError("Announcement information is not valid.")
        for field, limit in (("title", 80), ("date", 10), ("message", 1000)):
            if not isinstance(item.get(field), str) or len(item[field]) > limit:
                raise ValueError("An announcement field is not valid.")
        if not item["title"].strip() or not item["message"].strip():
            raise ValueError("Enter an announcement title and message.")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["date"]):
            raise ValueError("Use a date in YYYY-MM-DD format.")
        try:
            date.fromisoformat(item["date"])
        except ValueError:
            raise ValueError("Enter a real calendar date.") from None
    return state


def queue_view(state, selected_class=""):
    """Build the complete queue using a list, a loop and if/elif/else."""
    validate_state(state)
    order = state["class_order"]
    index = state["current_index"]
    rows = []
    finished = []
    for position, class_name in enumerate(order):
        if position < index:
            status = "Finished"
            finished.append(class_name)
        elif position == index:
            status = "Current"
        elif position == index + 1:
            status = "Next"
        else:
            status = "Waiting"
        rows.append({"class_name": class_name, "status": status})

    selected = selected_class.strip().upper()
    if selected and selected not in order:
        raise ValueError("This class is not in the queue. Check the class name and try again.")
    selected_status = None
    for row in rows:
        if row["class_name"] == selected:
            selected_status = row["status"]

    return {
        "rows": rows,
        "current": order[index] if index < len(order) else None,
        "next": order[index + 1] if index + 1 < len(order) else None,
        "finished": finished,
        "selected": selected,
        "selected_status": selected_status,
        "complete": bool(order) and index == len(order),
        "empty": not order,
        "served": index,
        "total": len(order),
    }


def lunch_view(state, period, selected_class=""):
    """Show one lunch period without changing the supervisor's class order."""
    if period not in ("junior", "senior"):
        raise ValueError("Choose a lunch period.")
    view = queue_view(state, selected_class)
    rows = []
    for row in view["rows"]:
        grade = int(row["class_name"][:-1])
        if (period == "junior" and grade <= 8) or (period == "senior" and grade >= 9):
            rows.append(row)

    current = None
    next_class = None
    finished = []
    for row in rows:
        if row["status"] == "Finished":
            finished.append(row["class_name"])
        elif row["status"] == "Current":
            current = row["class_name"]
        elif next_class is None:
            next_class = row["class_name"]

    # The next class belongs to the selected lunch, even before that lunch starts.
    for row in rows:
        if row["status"] not in ("Current", "Finished"):
            row["status"] = "Next" if row["class_name"] == next_class else "Waiting"
    view.update({
        "rows": rows, "current": current, "next": next_class,
        "finished": finished, "served": len(finished), "total": len(rows),
        "complete": bool(rows) and len(finished) == len(rows), "empty": not rows,
        "start_time": "12:00" if period == "junior" else "12:45",
        "selected_status": None,
    })
    for row in rows:
        if row["class_name"] == view["selected"]:
            view["selected_status"] = row["status"]
    return view


def transition(state, action, payload=None):
    """Return new data; a bad action never mutates the original state."""
    validate_state(state)
    data = copy.deepcopy(state)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("The update information is not valid.")
    if action == "next":
        data["current_index"] = min(data["current_index"] + 1, len(data["class_order"]))
    elif action == "previous":
        data["current_index"] = max(0, data["current_index"] - 1)
    elif action == "restart":
        data["current_index"] = 0
    elif action == "set_current":
        name = str(payload.get("class_name", "")).strip().upper()
        if name not in data["class_order"]:
            raise ValueError("This class is not in the queue.")
        data["current_index"] = data["class_order"].index(name)
    elif action == "save_order":
        data["class_order"] = validate_order(payload.get("class_order"))
        data["current_index"] = 0
        data["mode"] = payload.get("mode", "demo")
    elif action == "save_info":
        data["menu"] = payload.get("menu", [])
        data["announcements"] = payload.get("announcements", [])
    elif action == "reset_demo":
        data = initial_state()
    else:
        raise ValueError("That option is not available. Choose a menu option and try again.")
    validate_state(data)
    return data


def browser_view(state_json, selected_class="", period=""):
    """JSON bridge called by the hosted website's Python runtime."""
    if period:
        return json.dumps(lunch_view(json.loads(state_json), period, selected_class))
    return json.dumps(queue_view(json.loads(state_json), selected_class))


def browser_transition(state_json, action, payload_json="{}"):
    return json.dumps(transition(json.loads(state_json), action, json.loads(payload_json)))


def main():
    """Small text version for reading and practising the Python rules."""
    state = initial_state()
    while True:
        print("\n1 Current queue | 2 Check a class | 3 Next class (local demo) | 4 Exit")
        choice = input("Choose an option: ").strip()
        try:
            if choice == "1":
                for row in queue_view(state)["rows"]:
                    print(row["class_name"], row["status"])
            elif choice == "2":
                result = queue_view(state, input("Your class: "))
                print(result["selected"], result["selected_status"])
            elif choice == "3":
                state = transition(state, "next")
                print("Queue updated. This text version uses local sample data only.")
            elif choice == "4":
                break
            else:
                raise ValueError("Invalid menu choice. Try 1, 2, 3 or 4.")
        except ValueError as error:
            print(error)


if __name__ == "__main__":
    main()

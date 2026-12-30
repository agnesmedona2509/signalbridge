"""Create and list SignalBridge users (Version 4).

  python manage_users.py list
  python manage_users.py add <name> <viewer|approver|sender>

A token is shown ONCE when a user is created. Only a fingerprint (hash) is stored,
so nobody can read a token back later, not even from the database file.
"""
import re
import sqlite3
import sys

import store


def main(argv):
    if len(argv) >= 2 and argv[1] == "list":
        conn = store.open_db()
        for u in store.list_users(conn):
            print("%-20s %-9s created %s" % (u["name"], u["role"], u["created_at"]))
        return 0
    if len(argv) == 4 and argv[1] == "add":
        name, role = argv[2], argv[3]
        if not re.match(r"^[A-Za-z0-9_-]{3,30}$", name):
            print("Name: 3 to 30 letters, numbers, - or _ only.")
            return 1
        if role not in store.ROLES:
            print("Role must be one of: " + ", ".join(store.ROLES))
            return 1
        conn = store.open_db()
        try:
            token = store.create_user(conn, name, role)
        except sqlite3.IntegrityError:
            print("A user called %s already exists." % name)
            return 1
        print("Created %s (%s). Token, shown only once:\n  %s" % (name, role, token))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
import sqlite3

from backend.poll import database


def connect():
    db = database()
    db.row_factory = sqlite3.Row
    return db

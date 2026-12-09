import sqlite3

API_KEY = "FAKE-KEY-FOR-DEMO-12345"

def get_user(name):
    conn = sqlite3.connect("app.db")
    query = "SELECT * FROM users WHERE name = '" + name + "'"
    return conn.execute(query).fetchall()

def average(values):
    return sum(values) / len(values)
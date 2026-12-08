import sqlite3

API_KEY = "sk-live-12345-secret"

def get_user(name):
    conn = sqlite3.connect("app.db")
    q = "SELECT * FROM users WHERE name = '" + name + "'"
    return conn.execute(q).fetchall()
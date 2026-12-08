def make_diff(path, code):
    lines = code.strip("\n").splitlines()
    body = "\n".join("+" + l for l in lines)
    return (f"diff --git a/{path} b/{path}\nnew file mode 100644\n"
            f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}\n")


CASES = [
    # ---------- buggy: each has one seeded bug ----------
    {"id": "sql_injection", "bug": True, "file": "app/db.py",
     "keywords": ["sql injection", "injection", "parameterized", "parameterised", "placeholder"],
     "code": '''
import sqlite3

def get_user(name):
    conn = sqlite3.connect("app.db")
    query = "SELECT * FROM users WHERE name = '" + name + "'"
    return conn.execute(query).fetchall()
'''},
    {"id": "hardcoded_secret", "bug": True, "file": "app/config.py",
     "keywords": ["hardcoded", "hard-coded", "secret", "password", "credential", "api key"],
     "code": '''
DB_PASSWORD = "SuperSecret123!"
API_KEY = "sk-live-9f8a7b6c5d4e"

def connect():
    return {"password": DB_PASSWORD, "key": API_KEY}
'''},
    {"id": "off_by_one", "bug": True, "file": "app/utils.py",
     "keywords": ["off-by-one", "off by one", "index", "out of range", "indexerror", "range(len"],
     "code": '''
def total(items):
    s = 0
    for i in range(len(items) + 1):
        s += items[i]
    return s
'''},
    {"id": "none_not_checked", "bug": True, "file": "app/users.py",
     "keywords": ["none", "null", "attributeerror", "not found", "missing user"],
     "code": '''
USERS = {1: {"name": "Asha"}, 2: {"name": "Ravi"}}

def find_user(uid):
    return USERS.get(uid)

def user_name(uid):
    return find_user(uid)["name"]
'''},
    {"id": "division_by_zero", "bug": True, "file": "app/stats.py",
     "keywords": ["zero", "empty", "division", "divide"],
     "code": '''
def average(values):
    return sum(values) / len(values)
'''},
    {"id": "eval_user_input", "bug": True, "file": "app/calc.py",
     "keywords": ["eval", "code execution", "arbitrary", "code injection"],
     "code": '''
def calculate(expression):
    return eval(expression)
'''},
    {"id": "mutable_default", "bug": True, "file": "app/cart.py",
     "keywords": ["mutable default", "default argument", "default list", "shared between", "default value"],
     "code": '''
def add_item(item, cart=[]):
    cart.append(item)
    return cart
'''},
    {"id": "file_not_closed", "bug": True, "file": "app/files.py",
     "keywords": ["close", "context manager", "resource leak", "file handle"],
     "code": '''
def read_config(path):
    f = open(path)
    data = f.read()
    return data
'''},
    {"id": "command_injection", "bug": True, "file": "app/net.py",
     "keywords": ["command injection", "shell injection", "os.system", "shell", "subprocess"],
     "code": '''
import os

def ping(host):
    os.system("ping -c 1 " + host)
'''},
    {"id": "swallowed_exception", "bug": True, "file": "app/payments.py",
     "keywords": ["bare except", "swallow", "silently", "ignores", "suppress", "pass"],
     "code": '''
def charge(card, amount):
    try:
        gateway_charge(card, amount)
    except:
        pass
'''},
    {"id": "path_traversal", "bug": True, "file": "app/download.py",
     "keywords": ["path traversal", "traversal", "../", "directory", "sanitiz", "sanitis"],
     "code": '''
def read_upload(filename):
    with open("uploads/" + filename) as f:
        return f.read()
'''},
    {"id": "weak_password_hash", "bug": True, "file": "app/auth.py",
     "keywords": ["md5", "weak", "bcrypt", "salt", "insecure hash", "argon"],
     "code": '''
import hashlib

def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()
'''},

    # ---------- clean: correct code, should not be flagged ----------
    {"id": "clean_add", "bug": False, "file": "app/math_utils.py",
     "code": '''
def add(a: int, b: int) -> int:
    return a + b
'''},
    {"id": "clean_safe_query", "bug": False, "file": "app/db_safe.py",
     "code": '''
import sqlite3

def get_user(name):
    conn = sqlite3.connect("app.db")
    try:
        return conn.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchall()
    finally:
        conn.close()
'''},
    {"id": "clean_read_file", "bug": False, "file": "app/files_safe.py",
     "code": '''
def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()
'''},
    {"id": "clean_env_key", "bug": False, "file": "app/config_safe.py",
     "code": '''
import os

def get_api_key():
    key = os.environ.get("API_KEY")
    if not key:
        raise RuntimeError("API_KEY is not set")
    return key
'''},
    {"id": "clean_safe_average", "bug": False, "file": "app/stats_safe.py",
     "code": '''
def average(values):
    if not values:
        return 0.0
    return sum(values) / len(values)
'''},
    {"id": "clean_filter", "bug": False, "file": "app/filters.py",
     "code": '''
def even_numbers(numbers):
    return [n for n in numbers if n % 2 == 0]
'''},
]
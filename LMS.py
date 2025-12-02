"""
Automated Library Management System (LMS)
- Fullscreen Tkinter GUI with navigation + dashboard
- SQLite backend with books, users, transactions
- Add books, issue, return, fine calculation
- Barcode scanning (pyzbar + OpenCV optional)
- Anomaly detection, simple forecasting, recommendations
- Admin and user access
Note: Some optional features require external packages:
 - pip install pillow matplotlib opencv-python pyzbar
"""
import os
import sqlite3
import hashlib
import datetime
from collections import defaultdict, deque
import random
import time
import threading
import json
import csv
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText
import urllib.request
import urllib.error

# Optional imports
try:
    from PIL import Image, ImageTk
except Exception:
    Image = None
try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
except Exception:
    Figure = None
try:
    import cv2
    from pyzbar import pyzbar
except Exception:
    cv2 = None
    pyzbar = None

DB_PATH = os.path.join(os.path.dirname(__file__), "lms.db")
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")

# ---------------------------
# Database helpers
# ---------------------------
def get_conn():
    # increase timeout and allow WAL mode to reduce locking issues
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        # reduce contention
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
    except Exception:
        pass
    return conn

# small helper to retry on "database is locked"
def execute_with_retry(cur, sql, params=None, retries=6, delay=0.3):
    for attempt in range(retries):
        try:
            if params is None:
                cur.execute(sql)
            else:
                cur.execute(sql, params)
            return
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < retries - 1:
                time.sleep(delay)
                delay *= 1.8
                continue
            raise

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    # books: isbn is primary key
    cur.execute("""
    CREATE TABLE IF NOT EXISTS books(
        isbn TEXT PRIMARY KEY,
        title TEXT,
        authors TEXT,
        subject TEXT,
        total_copies INTEGER,
        issued_copies INTEGER DEFAULT 0,
        added_on TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users(
        user_id TEXT PRIMARY KEY,
        name TEXT,
        role TEXT,
        password_hash TEXT,
        created_on TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS transactions(
        tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
        isbn TEXT,
        user_id TEXT,
        issue_date TEXT,
        due_date TEXT,
        return_date TEXT,
        fine REAL DEFAULT 0,
        anomaly_flag INTEGER DEFAULT 0,
        copies_issued INTEGER DEFAULT 0,
        returned INTEGER DEFAULT 0
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS requests(
        request_id INTEGER PRIMARY KEY AUTOINCREMENT,
        isbn TEXT,
        user_id TEXT,
        request_date TEXT,
        days INTEGER,
        status TEXT DEFAULT 'pending',
        admin_id TEXT,
        decision_date TEXT
    )
    """)
    conn.commit()

    # ensure transactions.copies_issued exists (migrate if older DB)
    try:
        cur.execute("ALTER TABLE transactions ADD COLUMN copies_issued INTEGER DEFAULT 0")
        conn.commit()
    except Exception:
        # column probably already exists or other harmless error; ignore
        pass

    # ensure transactions.returned exists (migrate older DBs)
    try:
        cur.execute("ALTER TABLE transactions ADD COLUMN returned INTEGER DEFAULT 0")
        conn.commit()
    except Exception:
        pass

    # Create default admin if not exists
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        create_user("admin", "Administrator", "admin", "admin")  # default password admin
    conn.close()

def hash_pw(password):
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

def create_user(user_id, name, role, password):
    conn = get_conn()
    cur = conn.cursor()
    now = datetime.datetime.now().isoformat()
    try:
        execute_with_retry(cur,
            "INSERT OR IGNORE INTO users(user_id,name,role,password_hash,created_on) VALUES(?,?,?,?,?)",
            (user_id, name, role, hash_pw(password), now))
        conn.commit()
    finally:
        conn.close()

# Seed a set of engineering books (only insert if not present)
def seed_books():
    sample = [
        ("9780131103627", "The C Programming Language", "Kernighan, Ritchie", "Computer Engineering", 5),
        ("9780132350884", "Clean Code", "Robert C. Martin", "Software Engineering", 4),
        ("9780123745149", "Computer Networks", "Andrew S. Tanenbaum", "Computer Engineering", 3),
        ("9780070582014", "Theory of Machines", "R.S. Khurmi", "Mechanical Engineering", 6),
        ("9780070619462", "Mechanics of Materials", "James M. Gere", "Civil Engineering", 3),
        ("9780470901118", "Fundamentals of Electric Circuits", "Alexander and Sadiku", "Electrical Engineering", 4),
        ("9780130449112", "Digital Design", "M. Morris Mano", "Electronics", 2),
        ("9780130606204", "Signals and Systems", "Oppenheim", "Electronics", 3)
    ]
    conn = get_conn()
    cur = conn.cursor()
    for isbn, title, authors, subject, copies in sample:
        execute_with_retry(cur,
            "INSERT OR IGNORE INTO books(isbn,title,authors,subject,total_copies,issued_copies,added_on) VALUES(?,?,?,?,?,?,?)",
            (isbn, title, authors, subject, copies, 0, datetime.datetime.now().isoformat()))
    # generate approx 100 total entries (additional programmatic entries)
    subjects = ["Computer Engineering","Software Engineering","Mechanical Engineering","Civil Engineering","Electrical Engineering","Electronics","Aerospace","Chemical Engineering"]
    for i in range(1, 101):
        gen_isbn = f"GEN{str(i).zfill(6)}"
        title = f"Engineering Reference Volume {i}"
        authors = f"Author {i}"
        subject = subjects[i % len(subjects)]
        copies = random.randint(1, 6)
        execute_with_retry(cur,
            "INSERT OR IGNORE INTO books(isbn,title,authors,subject,total_copies,issued_copies,added_on) VALUES(?,?,?,?,?,?,?)",
            (gen_isbn, title, authors, subject, copies, 0, datetime.datetime.now().isoformat()))
    conn.commit()
    conn.close()

# ---------------------------
# Business logic
# ---------------------------
def add_book(isbn, title, authors, subject, copies):
    conn = get_conn()
    cur = conn.cursor()
    try:
        execute_with_retry(cur,
            "INSERT OR REPLACE INTO books(isbn,title,authors,subject,total_copies,issued_copies,added_on) VALUES(?,?,?,?,?,?,?)",
            (isbn, title, authors, subject, copies, 0, datetime.datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()

def get_all_books():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM books")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_book(isbn):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM books WHERE isbn=?", (isbn,))
    row = cur.fetchone()
    conn.close()
    return row

def update_book_copies(isbn, delta_total=0, delta_issued=0):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT total_copies, issued_copies FROM books WHERE isbn=?", (isbn,))
        r = cur.fetchone()
        if not r:
            return False
        # r may be a Row or tuple
        total = r[0]
        issued = r[1]
        total += delta_total
        issued += delta_issued
        if total < 0 or issued < 0 or issued > total:
            return False
        execute_with_retry(cur, "UPDATE books SET total_copies=?, issued_copies=? WHERE isbn=?", (total, issued, isbn))
        conn.commit()
        return True
    finally:
        conn.close()

def issue_book(isbn, user_id, days=14):
    # perform select/insert/update in one connection to avoid lock contention
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT total_copies, issued_copies FROM books WHERE isbn=?", (isbn,))
        r = cur.fetchone()
        if not r:
            return False, "Book not found"
        total = r[0]
        issued = r[1]
        if issued >= total:
            return False, "No copies available"
        issue_date = datetime.date.today()
        due_date = issue_date + datetime.timedelta(days=days)
        # increment issued and record a snapshot of issued copies and returned flag (0)
        new_issued = issued + 1
        execute_with_retry(cur, "INSERT INTO transactions(isbn,user_id,issue_date,due_date,copies_issued,returned) VALUES(?,?,?,?,?,?)",
            (isbn, user_id, issue_date.isoformat(), due_date.isoformat(), new_issued, 0))
        execute_with_retry(cur, "UPDATE books SET issued_copies=? WHERE isbn=?", (new_issued, isbn))
        conn.commit()
        return True, f"Issued. Due on {due_date.isoformat()}"
    finally:
        conn.close()

def return_book(tx_id):
    # perform select/update in single connection
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM transactions WHERE tx_id=?", (tx_id,))
        tx = cur.fetchone()
        if not tx:
            conn.close()
            return False, "Transaction not found"
        if tx["return_date"] is not None:
            conn.close()
            return False, "Already returned"
        return_date = datetime.date.today()
        due_date = datetime.date.fromisoformat(tx["due_date"])
        fine = round(float(calculate_fine(due_date, return_date)), 2)
        # update transaction: set return_date, fine and mark returned=1
        execute_with_retry(cur, "UPDATE transactions SET return_date=?, fine=?, returned=1 WHERE tx_id=?",
            (return_date.isoformat(), fine, tx_id))
        # decrement issued_copies in books (if present)
        isbn = tx["isbn"]
        cur.execute("SELECT issued_copies FROM books WHERE isbn=?", (isbn,))
        r = cur.fetchone()
        if r:
            issued = r[0]
            new_issued = max(0, issued - 1)
            execute_with_retry(cur, "UPDATE books SET issued_copies=? WHERE isbn=?", (new_issued, isbn))
        # anomaly detection (does reads) - run after DB updates to minimize contention
        anomaly = detect_anomaly_simple(tx["user_id"])
        if anomaly:
            # set anomaly_flag
            execute_with_retry(cur, "UPDATE transactions SET anomaly_flag=1 WHERE tx_id=?", (tx_id,))
        conn.commit()
        return True, {"fine": fine, "anomaly": anomaly}
    finally:
        conn.close()

# config helpers
DEFAULT_CONFIG = {
	"fine_per_day": 1.0,
	"seed_count": 100,
	"bg_image": "library_bg.jpg"
}
def load_config():
	try:
		with open(CONFIG_PATH, "r", encoding="utf-8") as f:
			cfg = json.load(f)
			for k,v in DEFAULT_CONFIG.items():
				if k not in cfg:
					cfg[k] = v
			return cfg
	except Exception:
		return DEFAULT_CONFIG.copy()
def save_config(cfg):
	try:
		with open(CONFIG_PATH, "w", encoding="utf-8") as f:
			json.dump(cfg, f, indent=2)
	except Exception:
		pass

# load at module init
CONFIG = load_config()

# URL supplied by user (Pexels library image)
DEFAULT_BG_URL = "https://images.pexels.com/photos/1319854/pexels-photo-1319854.jpeg?auto=compress&cs=tinysrgb&h=750&w=1260"

def calculate_fine(due_date, return_date, per_day=None):
	if per_day is None:
		per_day = float(CONFIG.get("fine_per_day", 1.0))
	days_late = (return_date - due_date).days
	if days_late <= 0:
		return 0.0
	return days_late * per_day

# Simple anomaly detection: too many issues in last 7 days by user
def detect_anomaly_simple(user_id, threshold=5):
    conn = get_conn()
    cur = conn.cursor()
    seven_days_ago = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    cur.execute("SELECT COUNT(*) FROM transactions WHERE user_id=? AND issue_date>=?", (user_id, seven_days_ago))
    count = cur.fetchone()[0]
    conn.close()
    return count > threshold

# Forecasting (simple moving average on monthly counts)
def forecast_demand_monthly(isbn, months=3):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT issue_date FROM transactions WHERE isbn=? AND issue_date IS NOT NULL
    """, (isbn,))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return 0
    counts_by_month = defaultdict(int)
    for r in rows:
        d = datetime.date.fromisoformat(r["issue_date"])
        key = (d.year, d.month)
        counts_by_month[key] += 1
    months_sorted = sorted(counts_by_month.items(), reverse=True)
    vals = [v for k, v in months_sorted[:months]]
    if not vals:
        return 0
    return sum(vals) / len(vals)

# Recommendation: top N most borrowed in same subject
def recommend_books(subject, limit=5):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT b.isbn, b.title, COUNT(t.tx_id) as borrows
        FROM books b LEFT JOIN transactions t ON b.isbn = t.isbn
        WHERE b.subject = ?
        GROUP BY b.isbn
        ORDER BY borrows DESC
        LIMIT ?
    """, (subject, limit))
    rows = cur.fetchall()
    conn.close()
    return rows

# ---------------------------
# Request helpers (new)
# ---------------------------
def create_request(isbn, user_id, days=14):
    """Insert a user request for a book (pending)."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        execute_with_retry(cur,
            "INSERT INTO requests(isbn,user_id,request_date,days,status) VALUES(?,?,?,?,?)",
            (isbn, user_id, datetime.date.today().isoformat(), days, "pending"))
        conn.commit()
    finally:
        conn.close()

def get_pending_requests():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM requests WHERE status='pending' ORDER BY request_date")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_requests_for_user(user_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM requests WHERE user_id=? ORDER BY request_date DESC", (user_id,))
    rows = cur.fetchall()
    conn.close()
    return rows

def approve_request(request_id, admin_id):
    """Admin approves request: attempt to issue the book and mark request approved."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM requests WHERE request_id=?", (request_id,))
        req = cur.fetchone()
        if not req:
            return False, "Request not found"
        if req["status"] != "pending":
            return False, "Request already processed"
        # try to issue the book (this will check availability)
        ok, msg = issue_book(req["isbn"], req["user_id"], days=int(req["days"] or 14))
        if not ok:
            return False, f"Issue failed: {msg}"
        decision_date = datetime.date.today().isoformat()
        execute_with_retry(cur, "UPDATE requests SET status=?, admin_id=?, decision_date=? WHERE request_id=?",
            ("approved", admin_id, decision_date, request_id))
        conn.commit()
        return True, "Approved and issued"
    finally:
        conn.close()

def deny_request(request_id, admin_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM requests WHERE request_id=?", (request_id,))
        req = cur.fetchone()
        if not req:
            return False, "Request not found"
        if req["status"] != "pending":
            return False, "Request already processed"
        decision_date = datetime.date.today().isoformat()
        execute_with_retry(cur, "UPDATE requests SET status=?, admin_id=?, decision_date=? WHERE request_id=?",
            ("denied", admin_id, decision_date, request_id))
        conn.commit()
        return True, "Denied"
    finally:
        conn.close()

# ---------------------------
# Barcode scanning helper
# ---------------------------
def scan_barcode_from_camera(timeout=10):
    if cv2 is None or pyzbar is None:
        return None, "Barcode scanner libs not available"
    cap = cv2.VideoCapture(0)
    start = datetime.datetime.now()
    isbn = None
    while (datetime.datetime.now() - start).seconds < timeout:
        ret, frame = cap.read()
        if not ret:
            continue
        barcodes = pyzbar.decode(frame)
        for b in barcodes:
            isbn = b.data.decode('utf-8')
            cap.release()
            cv2.destroyAllWindows()
            return isbn, None
        cv2.imshow("Scan Barcode - Press q to quit", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
    cap.release()
    cv2.destroyAllWindows()
    return None, "No barcode detected"

# ---------------------------
# GUI
# ---------------------------
class LMSApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Automated Library Management System")
        # Fullscreen
        try:
            self.state('zoomed')  # Windows
        except Exception:
            self.attributes("-fullscreen", True)  # fallback
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.current_user = None
        self._nav_buttons = {}         # store nav button widgets
        self.bg_label = None           # background widget (preserved)
        self._build_ui()

    def _build_ui(self):
        # Left nav
        self.nav_frame = tk.Frame(self, width=250, bg="#2c3e50")
        self.nav_frame.pack(side="left", fill="y")
        # Main content
        self.main_frame = tk.Frame(self, bg="#ecf0f1")
        self.main_frame.pack(side="right", fill="both", expand=True)

        # create background (if image exists) and bind resize
        self._set_background()

        # Nav buttons (store method names, resolve at click time to avoid AttributeError)
        # list nav items with method names (defer getattr until button is clicked)
        btns = [
            ("Login", "show_login"),
            ("Dashboard", "show_dashboard"),
            ("Books", "show_books"),
            ("Requests", "show_requests"),
            ("All Users", "show_all_users"),
            ("Add Book", "show_add_book"),
            ("Create User", "_create_user_prompt"),
            ("Issue Book", "show_issue_book"),
            ("Return Book", "show_return_book"),
            ("Transactions", "show_transactions"),
            ("Export Transactions", "export_transactions"),
            ("Scan Barcode", "scan_barcode_ui"),
            ("Forecast & Recommend", "show_forecast"),
            ("Anomalies", "show_anomalies"),
            ("Settings", "show_settings"),
            ("Logout", "logout"),
            ("Exit", "on_close"),
        ]
        for text, method_name in btns:
            # resolve method only when button is clicked
            def make_cmd(name):
                return lambda: getattr(self, name)()
            safe_cmd = make_cmd(method_name)
            b = tk.Button(self.nav_frame, text=text, fg="white", bg="#34495e", relief="flat", command=safe_cmd)
            b.pack(fill="x", padx=10, pady=5)
            self._nav_buttons[text] = b

        # Top status
        self.status_var = tk.StringVar(value="Not logged in")
        status_lbl = tk.Label(self.nav_frame, textvariable=self.status_var, bg="#2c3e50", fg="white")
        status_lbl.pack(side="bottom", pady=10)

        # Ensure button states reflect current_user (initially none)
        self._refresh_nav()

        # Initial view
        self.show_dashboard()

    def clear_main(self):
        # Destroy everything inside main_frame except preserved background label (if present)
        for w in list(self.main_frame.winfo_children()):
            if w is self.bg_label:
                continue
            w.destroy()

    # helper to create a centered frame inside main_frame
    def _make_centered_frame(self, width=None, height=None, bg=None, padx=20, pady=20, margin=40):
        """
        Create a centered frame inside main_frame.
        - If width or height is None, the frame will size dynamically to the available main_frame space
          (leaving 'margin' pixels).
        - The frame auto-resizes on parent configure events when dynamic sizing is used.
        """
        container = tk.Frame(self.main_frame, bg=self.main_frame.cget("bg"))
        container.pack(fill="both", expand=True)

        # Determine an initial size; fall back to screen size if main_frame not yet realized
        avail_w = self.main_frame.winfo_width() or self.winfo_screenwidth()
        avail_h = self.main_frame.winfo_height() or self.winfo_screenheight()

        if width is None:
            w = max(600, int(avail_w * 0.82) - margin)
        else:
            w = width
        if height is None:
            h = max(360, int(avail_h * 0.75) - margin)
        else:
            h = height

        # always use main_frame background (so library_bg.jpg shows through)
        frame_bg = self.main_frame.cget("bg")
        frm = tk.Frame(container, width=w, height=h, bg=frame_bg, padx=padx, pady=pady, bd=0, relief="flat")
        frm.place(relx=0.5, rely=0.5, anchor="center")
        frm.pack_propagate(False)

        # If dynamic sizing requested, update frame on container resize
        if width is None or height is None:
            def _update_size(event=None):
                cw = container.winfo_width() or avail_w
                ch = container.winfo_height() or avail_h
                new_w = max(600, int(cw * 0.82) - margin)
                new_h = max(360, int(ch * 0.75) - margin)
                frm.place_configure(width=new_w, height=new_h)
            # bind and call once to set proper size
            container.bind("<Configure>", _update_size)
            _update_size()

        return frm

    # ---------------------------
    # Background handling
    # ---------------------------
    
    def _set_background(self):
        """Load background image and place it behind the UI."""
        # remove existing bg_label if any
        try:
            if getattr(self, "bg_label", None) and self.bg_label.winfo_exists():
                self.bg_label.destroy()
        except Exception:
            pass
        self.bg_label = None

        img_name = CONFIG.get("bg_image", "library_bg.jpg")
        img_path = os.path.join(os.path.dirname(__file__), img_name)

        # download default if missing
        if Image and not os.path.exists(img_path):
            try:
                urllib.request.urlretrieve(DEFAULT_BG_URL, img_path)
            except Exception:
                pass

        if Image and os.path.exists(img_path):
            try:
                self._bg_image_orig = Image.open(img_path).convert("RGBA")
                self.bg_label = tk.Label(self, bd=0)
                self.bg_label.place(x=0, y=0, relwidth=1, relheight=1)
                self.bg_label.lower()  # move behind all widgets
                self._on_main_resize()
                self.bind("<Configure>", lambda e: self._on_main_resize())
            except Exception:
                self.bg_label = None

    def _on_main_resize(self):
        """Resize background to match window size."""
        if not getattr(self, "bg_label", None) or not hasattr(self, "_bg_image_orig"):
            return
        try:
            w = max(1, self.winfo_width())
            h = max(1, self.winfo_height())
            img = self._bg_image_orig.resize((w, h), Image.LANCZOS)
            self._bg_tk = ImageTk.PhotoImage(img)
            self.bg_label.configure(image=self._bg_tk)
            self.bg_label.image = self._bg_tk
            self.bg_label.lower()
        except Exception:
            pass 

    # ---------------------------
    # Nav state (admin gating)
    # ---------------------------
    def _refresh_nav(self):
        """Enable or disable admin-only buttons based on current_user role."""
        is_admin = self.current_user and self.current_user.get("role") == "admin"
        # Requests should be admin-only
        admin_only = {"Add Book", "Create User", "Transactions", "Export Transactions", "Settings", "Requests"}
        logged_only = {"Logout"}
        for name, btn in self._nav_buttons.items():
            if name in admin_only:
                btn.config(state="normal" if is_admin else "disabled")
            else:
                btn.config(state="normal")
        # enable Logout only when logged in
        for name in logged_only:
            if name in self._nav_buttons:
                self._nav_buttons[name].config(state="normal" if self.current_user else "disabled")

    # ---- Export, Settings, Logout ----
    def export_transactions(self):
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Admin access required")
            return
        path = simpledialog.askstring("Export", "Enter CSV filename (path)", initialvalue=os.path.join(os.path.dirname(__file__), "transactions_export.csv"))
        if not path:
            return
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM transactions ORDER BY tx_id")
        rows = cur.fetchall()
        conn.close()
        try:
            # explicit, stable header order including return_date and fine
            headers = ["tx_id","isbn","user_id","issue_date","due_date","return_date","copies_issued","returned","fine","anomaly_flag"]
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(headers)
                for r in rows:
                    w.writerow([r[h] if h in r.keys() else "" for h in headers])
            messagebox.showinfo("Export", f"Exported {len(rows)} rows to {path}")
        except Exception as e:
            messagebox.showerror("Export failed", str(e))

    def show_settings(self):
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Admin access required")
            return
        cfg = CONFIG.copy()
        def on_save():
            try:
                cfg["fine_per_day"] = float(fine_e.get().strip())
            except Exception:
                messagebox.showerror("Error", "Invalid fine value")
                return
            cfg["bg_image"] = bg_e.get().strip() or DEFAULT_CONFIG["bg_image"]
            save_config(cfg)
            # apply immediately
            global CONFIG
            CONFIG.update(cfg)
            self._set_background()
            messagebox.showinfo("Settings", "Saved")
            s.destroy()
        s = tk.Toplevel(self)
        s.title("Settings")
        tk.Label(s, text="Fine per day").grid(row=0, column=0, sticky="e", padx=8, pady=6)
        fine_e = tk.Entry(s); fine_e.grid(row=0, column=1, padx=8, pady=6); fine_e.insert(0, str(cfg.get("fine_per_day",1.0)))
        tk.Label(s, text="Background image filename").grid(row=1, column=0, sticky="e", padx=8, pady=6)
        bg_e = tk.Entry(s); bg_e.grid(row=1, column=1, padx=8, pady=6); bg_e.insert(0, cfg.get("bg_image", DEFAULT_CONFIG["bg_image"]))
        tk.Button(s, text="Save", command=on_save).grid(row=2, column=0, columnspan=2, pady=12)

    def logout(self):
        self.current_user = None
        self.status_var.set("Not logged in")
        self._refresh_nav()
        self.show_dashboard()

    # ---- Login ----
    def show_login(self):
        self.clear_main()
        frm = self._make_centered_frame(width=560, height=280, bg="white", padx=40, pady=30)

        # Fonts and sizes for a larger, clearer login UI
        label_font = ("Arial", 14)
        entry_font = ("Arial", 13)
        btn_font = ("Arial", 12, "bold")

        tk.Label(frm, text="User ID", font=label_font, bg="white").grid(row=0, column=0, sticky="e", padx=10, pady=8)
        uid = tk.Entry(frm, font=entry_font, width=28)
        uid.grid(row=0, column=1, padx=10, pady=8)

        tk.Label(frm, text="Password", font=label_font, bg="white").grid(row=1, column=0, sticky="e", padx=10, pady=8)
        pwd = tk.Entry(frm, show="*", font=entry_font, width=28)
        pwd.grid(row=1, column=1, padx=10, pady=8)

        def do_login():
            user_id = uid.get().strip()
            password = pwd.get().strip()
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            row = cur.fetchone()
            conn.close()
            if row and row["password_hash"] == hash_pw(password):
                self.current_user = dict(row)
                self.status_var.set(f"{self.current_user['name']} ({self.current_user['role']})")
                # update nav states for admin-only options
                self._refresh_nav()
                messagebox.showinfo("Login", "Login successful")
                # redirect to role-specific home/dashboard
                if self.current_user.get("role") == "admin":
                    self.show_admin_home()
                else:
                    self.show_user_home()
            else:
                messagebox.showerror("Login", "Invalid credentials")

        btn_frame = tk.Frame(frm, bg="white")
        btn_frame.grid(row=2, column=0, columnspan=2, pady=(15,5))

        tk.Button(btn_frame, text="Login", font=btn_font, width=12, command=do_login).pack(side="left", padx=8)
        # "Create user" removed from login modal; user creation is admin-only via nav

    # Add the missing admin-only user-creation method used by the nav
    def _create_user_prompt(self):
        # ensure only admin can create users
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Only admin can create users")
            return
        uid = simpledialog.askstring("User ID", "Enter user id")
        if not uid:
            return
        name = simpledialog.askstring("Name", "Enter name")
        role = simpledialog.askstring("Role", "admin or user", initialvalue="user")
        pwd = simpledialog.askstring("Password", "Enter password", show='*')
        if uid and name and pwd:
            create_user(uid, name, role, pwd)
            messagebox.showinfo("User", "User created")
            # refresh nav/buttons in case new roles or state matters
            try:
                self._refresh_nav()
            except Exception:
                pass

    # ---- Dashboard ----
    def show_dashboard(self):
        # Main landing dashboard: show centered title and login choices if not logged in
        self.clear_main()
        frm = self._make_centered_frame(width=None, height=None, bg="white", padx=20, pady=20)
        tk.Label(frm, text="LIBRARY MANAGEMENT SYSTEM", font=("Arial", 28, "bold"), bg="white").pack(pady=(10,20))

        # If no user logged in, display prominent admin/user login buttons
        if not self.current_user:
            btn_frame = tk.Frame(frm, bg="white")
            btn_frame.pack(pady=10)
            tk.Button(btn_frame, text="Admin Login", width=18, height=2, command=self.show_login, bg="#2c3e50", fg="white", font=("Arial", 12, "bold")).pack(side="left", padx=12)
            tk.Button(btn_frame, text="User Login", width=18, height=2, command=self.show_login, bg="#2980b9", fg="white", font=("Arial", 12, "bold")).pack(side="left", padx=12)
            # quick info
            tk.Label(frm, text="Please click Login and enter your credentials.", bg="white").pack(pady=8)
            return

        # If logged in, redirect to role-specific home
        if self.current_user.get("role") == "admin":
            self.show_admin_home()
        else:
            self.show_user_home()

    # ---- Admin & User home dashboards ----
    def show_admin_home(self):
        """Admin landing page with tiles for admin-only dashboards."""
        self.clear_main()
        frm = self._make_centered_frame(width=None, height=None, bg="white", padx=20, pady=20)
        tk.Label(frm, text="Admin Dashboard", font=("Arial", 20, "bold"), bg="white").pack(pady=(6,12))
        btns = [
            ("All Users", self.show_all_users),
            ("All Transactions", self.show_transactions),
            ("Add Book", self.show_add_book),
            ("View Books", self.show_books)
        ]
        row = tk.Frame(frm, bg="white")
        row.pack(pady=10)
        for (t, cmd) in btns:
            b = tk.Button(row, text=t, width=18, height=2, command=cmd, font=("Arial", 11))
            b.pack(side="left", padx=8, pady=8)

    def show_user_home(self):
        """User landing page with allowed actions."""
        self.clear_main()
        frm = self._make_centered_frame(width=None, height=None, bg="white", padx=20, pady=20)
        tk.Label(frm, text="User Dashboard", font=("Arial", 20, "bold"), bg="white").pack(pady=(6,12))
        btns = [
            ("View Books", self.show_books),
            ("Issue Book", self.show_issue_book),
            ("Return Book", self.show_return_book),
            ("Forecast & Recommend", self.show_forecast),
            ("Anomalies", self.show_anomalies)
        ]
        row = tk.Frame(frm, bg="white")
        row.pack(pady=10)
        for (t, cmd) in btns:
            b = tk.Button(row, text=t, width=18, height=2, command=cmd, font=("Arial", 11))
            b.pack(side="left", padx=8, pady=8)

    def show_all_users(self):
        """List all users (admin only)."""
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Admin access required")
            return
        self.clear_main()
        frm = self._make_centered_frame(width=820, height=480, bg="white", padx=10, pady=10)
        tk.Label(frm, text="All Users", font=("Arial", 16), bg="white").pack(anchor="w")
        cols = ("user_id", "name", "role", "created_on")
        tree = ttk.Treeview(frm, columns=cols, show="headings", height=18)
        for c in cols:
            tree.heading(c, text=c.capitalize())
        tree.pack(fill="both", expand=True)
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT user_id, name, role, created_on FROM users ORDER BY created_on DESC")
        for r in cur.fetchall():
            tree.insert("", "end", values=(r["user_id"], r["name"], r["role"], r["created_on"]))
        conn.close()

    # ---- Books list ----
    def show_books(self):
        self.clear_main()
        frm = self._make_centered_frame(width=980, height=520, padx=10, pady=10)
        tk.Label(frm, text="Books", font=("Arial", 16), bg=frm.cget("bg")).pack(anchor="w")
        # search controls
        sf = tk.Frame(frm, bg=frm.cget("bg"))
        sf.pack(fill="x", pady=(6,6))
        tk.Label(sf, text="Search", bg=frm.cget("bg")).pack(side="left")
        q_e = tk.Entry(sf, width=40)
        q_e.pack(side="left", padx=6)
        def refresh_tree(q=None):
            for i in tree.get_children():
                tree.delete(i)
            books = get_all_books()
            if q:
                ql = q.lower()
                books = [b for b in books if ql in (b["title"] or "").lower() or ql in (b["authors"] or "").lower() or ql in (b["subject"] or "").lower()]
            for b in books:
                tree.insert("", "end", values=(b["isbn"], b["title"], b["authors"], b["subject"], b["total_copies"], b["issued_copies"]))
        tk.Button(sf, text="Go", command=lambda: refresh_tree(q_e.get().strip())).pack(side="left", padx=4)
        tk.Button(sf, text="Clear", command=lambda: (q_e.delete(0,tk.END), refresh_tree(None))).pack(side="left", padx=4)
        cols = ("isbn","title","authors","subject","total","issued")
        tree = ttk.Treeview(frm, columns=cols, show="headings", height=18)
        for c in cols:
            tree.heading(c, text=c.capitalize())
        tree.pack(fill="both", expand=True)
        refresh_tree(None)

    # ---- Add book ----
    def show_add_book(self):
        if not self._ensure_admin(): return
        self.clear_main()
        frm = self._make_centered_frame(width=640, height=360, bg="white", padx=20, pady=20)
        labels = ["ISBN","Title","Authors","Subject","Copies"]
        entries = {}
        for i, l in enumerate(labels):
            tk.Label(frm, text=l, bg="white").grid(row=i, column=0, sticky="e", padx=6, pady=6)
            e = tk.Entry(frm, width=50)
            e.grid(row=i, column=1, padx=6, pady=6)
            entries[l] = e
        def do_add():
            isbn = entries["ISBN"].get().strip()
            title = entries["Title"].get().strip()
            authors = entries["Authors"].get().strip()
            subject = entries["Subject"].get().strip()
            try:
                copies = int(entries["Copies"].get().strip())
            except Exception:
                messagebox.showerror("Error", "Copies must be integer")
                return
            if not isbn or not title:
                messagebox.showerror("Error", "ISBN and Title required")
                return
            add_book(isbn, title, authors, subject, copies)
            messagebox.showinfo("Added", "Book added/updated")
            self.show_books()
        tk.Button(frm, text="Add Book", command=do_add).grid(row=len(labels), column=0, columnspan=2, pady=10)

    def _ensure_admin(self):
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Admin access required")
            return False
        return True

    # ---- Issue Book ----
    def show_issue_book(self):
        if not self.current_user:
            messagebox.showerror("Login", "Please login first")
            return
        self.clear_main()
        frm = self._make_centered_frame(width=640, height=300, bg="white", padx=20, pady=20)
        tk.Label(frm, text="ISBN", bg="white").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        isbn_e = tk.Entry(frm, width=40)
        isbn_e.grid(row=0, column=1, padx=6, pady=6)
        tk.Label(frm, text="User ID", bg="white").grid(row=1, column=0, sticky="e", padx=6, pady=6)
        uid_e = tk.Entry(frm, width=40)
        uid_e.insert(0, self.current_user['user_id'])
        uid_e.grid(row=1, column=1, padx=6, pady=6)
        tk.Label(frm, text="Days", bg="white").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        days_e = tk.Entry(frm, width=10); days_e.insert(0,"14")
        days_e.grid(row=2, column=1, sticky="w", padx=6, pady=6)
        def do_action():
            isbn = isbn_e.get().strip()
            uid = uid_e.get().strip()
            try:
                days = int(days_e.get().strip())
            except:
                days = 14
            if self.current_user.get("role") == "admin":
                # admin may issue directly
                ok, msg = issue_book(isbn, uid, days)
                if ok:
                    messagebox.showinfo("Issued", msg)
                    self.show_books()
                else:
                    messagebox.showerror("Issue failed", msg)
            else:
                # normal user: create a request
                create_request(isbn, uid, days)
                messagebox.showinfo("Requested", "Request submitted. Admin will approve.")
                self.show_requests()
        tk.Button(frm, text="Submit", command=do_action).grid(row=3, column=0, columnspan=2, pady=10)
        tk.Button(frm, text="Scan Barcode", command=lambda: self._scan_and_fill(isbn_e)).grid(row=4, column=0, columnspan=2)

    # add missing Return Book UI so nav/button works
    # ---- Return Book UI (added) ----
    def show_return_book(self):
        """Prompt for tx_id and perform return; show fine and anomaly status."""
        if not self.current_user:
            messagebox.showerror("Login", "Please login first")
            return
        self.clear_main()
        frm = self._make_centered_frame(width=520, height=220, bg="white", padx=20, pady=20)
        tk.Label(frm, text="Transaction ID (tx_id)", bg="white").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        tx_e = tk.Entry(frm)
        tx_e.grid(row=0, column=1, padx=6, pady=6)
        def do_return():
            try:
                tx_id = int(tx_e.get().strip())
            except Exception:
                messagebox.showerror("Error", "Invalid tx_id")
                return
            ok, info = return_book(tx_id)
            if ok:
                fine = info.get("fine", 0.0)
                anomaly = info.get("anomaly", False)
                messagebox.showinfo("Returned", f"Fine: {fine:.2f}\nAnomaly flagged: {'Yes' if anomaly else 'No'}")
                # refresh transactions view if admin, otherwise show books
                if self.current_user and self.current_user.get("role") == "admin":
                    self.show_transactions()
                else:
                    self.show_books()
            else:
                messagebox.showerror("Error", info)
        tk.Button(frm, text="Return", command=do_return).grid(row=1, column=0, columnspan=2, pady=10)

    # ---- Requests view (new) ----
    def show_requests(self):
        """Admin-only: view pending requests and Approve/Deny."""
        if not self.current_user or self.current_user.get("role") != "admin":
            messagebox.showerror("Permission", "Admin access required")
            return
        self.clear_main()
        frm = self._make_centered_frame(width=920, height=520, bg="white", padx=10, pady=10)
        tk.Label(frm, text="Pending Requests", font=("Arial", 16), bg="white").pack(anchor="w")
        cols = ("request_id","isbn","user_id","request_date","days","status")
        tree = ttk.Treeview(frm, columns=cols, show="headings", height=18)
        for c in cols:
            tree.heading(c, text=c.capitalize())
        tree.pack(fill="both", expand=True)
        def refresh():
            for i in tree.get_children():
                tree.delete(i)
            for r in get_pending_requests():
                tree.insert("", "end", values=(r["request_id"], r["isbn"], r["user_id"], r["request_date"], r["days"], r["status"]))
        def do_approve():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a request first")
                return
            rid = tree.item(sel[0])["values"][0]
            ok, msg = approve_request(int(rid), self.current_user["user_id"])
            if ok:
                messagebox.showinfo("Approved", msg)
            else:
                messagebox.showerror("Error", msg)
            refresh()
        def do_deny():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a request first")
                return
            rid = tree.item(sel[0])["values"][0]
            ok, msg = deny_request(int(rid), self.current_user["user_id"])
            if ok:
                messagebox.showinfo("Denied", msg)
            else:
                messagebox.showerror("Error", msg)
            refresh()
        btns = tk.Frame(frm, bg="white")
        btns.pack(pady=6)
        tk.Button(btns, text="Approve", command=do_approve).pack(side="left", padx=8)
        tk.Button(btns, text="Deny", command=do_deny).pack(side="left", padx=8)
        refresh()

    # ---- Transactions view ----
    def show_transactions(self):
        self.clear_main()

        frm = self._make_centered_frame(width=980, height=520, padx=10, pady=10)
        tk.Label(frm, text="Transactions", font=("Arial", 16), bg=frm.cget("bg")).pack(anchor="w")

        # ==== Frame for Treeview + Scrollbars ====
        table_frame = tk.Frame(frm)
        table_frame.pack(fill="both", expand=True)

        # Scrollbars
        scroll_y = tk.Scrollbar(table_frame, orient="vertical")
        scroll_y.pack(side="right", fill="y")

        scroll_x = tk.Scrollbar(table_frame, orient="horizontal")
        scroll_x.pack(side="bottom", fill="x")

        # Columns
        cols = (
            "tx_id", "isbn", "user_id", "issue_date", "due_date",
            "return_date", "copies_issued", "returned", "fine", "anomaly"
        )

        # Treeview with scroll commands
        tree = ttk.Treeview(
            table_frame,
            columns=cols,
            show="headings",
            height=18,
            yscrollcommand=scroll_y.set,
            xscrollcommand=scroll_x.set
        )

        scroll_y.config(command=tree.yview)
        scroll_x.config(command=tree.xview)

        # Setup headings & column widths
        for c in cols:
            tree.heading(c, text=c.capitalize())
            tree.column(c, width=150, anchor="center")  # wide columns → horizontal scroll

        tree.pack(fill="both", expand=True)

        # ==== Fetch Data ====
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM transactions ORDER BY tx_id DESC LIMIT 200")

        for r in cur.fetchall():
            copies = int(r["copies_issued"]) if r["copies_issued"] is not None else 0
            returned_flag = int(r["returned"]) if r["returned"] is not None else 0
            returned_text = "Yes" if returned_flag == 1 else "No"
            return_date_display = r["return_date"] if r["return_date"] else "-"
            fine_val = float(r["fine"]) if r["fine"] is not None else 0.0
            anomaly_flag = int(r["anomaly_flag"]) if r["anomaly_flag"] is not None else 0
            anomaly_text = "Yes" if anomaly_flag == 1 else "No"

            tree.insert("", "end", values=(
                r["tx_id"], r["isbn"], r["user_id"],
                r["issue_date"], r["due_date"], return_date_display,
                copies, returned_text, f"{fine_val:.2f}", anomaly_text
            ))

        conn.close()


    # ---- Barcode UI ----
    def scan_barcode_ui(self):
        self.clear_main()
        frm = self._make_centered_frame(width=560, height=260, bg="white", padx=20, pady=20)
        tk.Label(frm, text="Barcode Scanner", bg="white").pack()
        txt = tk.StringVar()
        tk.Label(frm, textvariable=txt, font=("Arial", 14), bg="white").pack()
        def do_scan():
            isbn, err = scan_barcode_from_camera()
            if isbn:
                txt.set(f"Detected ISBN: {isbn}")
            else:
                txt.set(f"Scan failed: {err}")
        tk.Button(frm, text="Start Scan", command=do_scan).pack(pady=10)

    # ---- Forecast & Recommend ----
    def show_forecast(self):
        self.clear_main()
        frm = self._make_centered_frame(width=720, height=420, bg="white", padx=10, pady=10)
        tk.Label(frm, text="Forecast & Recommendations", font=("Arial", 16), bg="white").pack(anchor="w")
        tk.Label(frm, text="ISBN for forecast (leave blank to use first book)", bg="white").pack(anchor="w")
        isbn_e = tk.Entry(frm); isbn_e.pack(anchor="w")
        def do_forecast():
            isbn = isbn_e.get().strip()
            books = get_all_books()
            if not isbn and books:
                isbn = books[0]["isbn"]
            if not isbn:
                messagebox.showerror("Error", "No book selected")
                return
            f = forecast_demand_monthly(isbn)
            b = get_book(isbn)
            sub = b["subject"] if b else ""
            recs = recommend_books(sub)
            out = f"Forecast monthly demand (avg past months): {f:.2f}\nRecommendations in subject '{sub}':\n"
            for r in recs:
                out += f"- {r['title']} (borrows: {r['borrows']})\n"
            txt = ScrolledText(frm, height=10)
            txt.pack(fill="both", expand=True)
            txt.delete(1.0, tk.END)
            txt.insert(tk.END, out)
        tk.Button(frm, text="Run Forecast", command=do_forecast).pack(pady=5)

    # ---- Anomalies ----
    def show_anomalies(self):
        self.clear_main()
        frm = self._make_centered_frame(width=880, height=420, padx=10, pady=10)
        tk.Label(frm, text="Anomalies", font=("Arial", 16), bg=frm.cget("bg")).pack(anchor="w")
        cols = ("tx_id","isbn","user_id","issue_date","due_date","return_date","copies_issued","returned","fine")
        tree = ttk.Treeview(frm, columns=cols, show="headings", height=16)
        for h in cols:
            tree.heading(h, text=h.capitalize())
        tree.pack(fill="both", expand=True)
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM transactions WHERE anomaly_flag=1 ORDER BY tx_id DESC")
        for r in cur.fetchall():
            copies = int(r["copies_issued"]) if "copies_issued" in r.keys() and r["copies_issued"] is not None else 0
            returned_flag = int(r["returned"]) if "returned" in r.keys() and r["returned"] is not None else 0
            returned_text = "Yes" if returned_flag == 1 else "No"
            return_date_display = r["return_date"] if r["return_date"] else "-"
            fine_val = float(r["fine"]) if "fine" in r.keys() and r["fine"] is not None else 0.0
            tree.insert("", "end", values=(
                r["tx_id"], r["isbn"], r["user_id"],
                r["issue_date"], r["due_date"], return_date_display,
                copies, returned_text, f"{fine_val:.2f}"
            ))
        conn.close()

    def on_close(self):
        if messagebox.askokcancel("Quit", "Do you want to exit?"):
            self.destroy()

# ---------------------------
# App bootstrap
# ---------------------------
def main():
    init_db()
    seed_books()
    app = LMSApp()
    app.mainloop()

if __name__ == "__main__":
    main()

import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
from sklearn.ensemble import IsolationForest

DB = "library.db"
GRACE_DAYS_AFTER_DUE = 2
FINE_PER_DAY = 10

# ------------------- DATABASE SETUP -------------------
def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    
    # USERS TABLE
    c.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT,
        is_admin INTEGER DEFAULT 0
    )
    """)
    
    # BOOKS TABLE
    c.execute("""
    CREATE TABLE IF NOT EXISTS books(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        author TEXT,
        subject TEXT,
        copies INTEGER
    )
    """)
    
    # Add 'code' column if missing (without UNIQUE)
    c.execute("PRAGMA table_info(books)")
    columns = [col[1] for col in c.fetchall()]
    if "code" not in columns:
        c.execute("ALTER TABLE books ADD COLUMN code TEXT")
        # Fill code for existing books
        c.execute("SELECT id FROM books")
        for row in c.fetchall():
            book_id = row[0]
            code = str(datetime.now().timestamp()).replace('.', '')[-12:]
            c.execute("UPDATE books SET code=? WHERE id=?", (code, book_id))
    
    # TRANSACTIONS TABLE
    c.execute("""
    CREATE TABLE IF NOT EXISTS transactions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        book_id INTEGER,
        issue_date TEXT,
        return_date TEXT,
        status TEXT,
        fine REAL DEFAULT 0
    )
    """)
    
    # Ensure admin exists
    c.execute("SELECT * FROM users WHERE is_admin=1")
    if not c.fetchone():
        c.execute("INSERT OR IGNORE INTO users(name,email,password,is_admin) VALUES(?,?,?,?)",
                  ("Admin", "admin@library.com", "admin123", 1))
    
    conn.commit()
    conn.close()

# ------------------- SAMPLE BOOKS -------------------
def seed_books():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM books")
    if c.fetchone()[0] == 0:
        books = [
            ("Data Structures", "Narasimha Karumanchi", "CSE", 5),
            ("Operating System", "Galvin", "CSE", 5),
            ("Database Management System", "Korth", "CSE", 4),
            ("Computer Networks", "Tanenbaum", "CSE", 6),
            ("Theory of Computation", "Michael Sipser", "CSE", 3),
            ("Digital Logic Design", "M Morris Mano", "ECE", 4),
            ("Electronic Devices", "Boylestad", "ECE", 6),
            ("Microprocessors", "Ramesh Gaonkar", "ECE", 5),
            ("Analog Circuits", "Sedra Smith", "ECE", 4),
            ("Control System", "Nagrath & Gopal", "ECE", 3),
            ("Fluid Mechanics", "RK Bansal", "ME", 4),
            ("Thermodynamics", "PK Nag", "ME", 3),
            ("Strength of Materials", "R.S Khurmi", "ME", 5),
            ("Heat Transfer", "Holman", "ME", 4),
            ("Machine Design", "Norton", "ME", 3),
            ("Engineering Mathematics", "HK Dass", "Common", 6),
            ("Physics for Engineers", "Resnick Halliday", "Common", 6),
            ("Chemistry", "OP Tandon", "Common", 5),
            ("Signals and Systems", "Oppenheim", "ECE", 4),
            ("Cyber Security", "Charles Brooks", "CSE", 3)
        ]
        for book in books:
            code = str(datetime.now().timestamp()).replace('.', '')[-12:]
            c.execute("INSERT INTO books(title,author,subject,copies,code) VALUES (?,?,?,?,?)",
                      (*book, code))
    conn.commit()
    conn.close()

# ------------------- USER FUNCTIONS -------------------
def register_user(name, email, password):
    try:
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("INSERT INTO users(name,email,password) VALUES(?,?,?)", (name,email,password))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False

def login_user(email,password):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id,name,is_admin FROM users WHERE email=? AND password=?", (email,password))
    res = c.fetchone()
    conn.close()
    return res

# ------------------- BOOK FUNCTIONS -------------------
def list_books():
    conn = sqlite3.connect(DB)
    df = pd.read_sql("SELECT * FROM books", conn)
    conn.close()
    return df

def add_book(title, author, subject, copies):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    code = str(datetime.now().timestamp()).replace('.', '')[-12:]
    c.execute("INSERT INTO books(title,author,subject,copies,code) VALUES(?,?,?,?,?)",
              (title,author,subject,copies,code))
    conn.commit()
    conn.close()
    st.success("Book added successfully")

def issue_book_by_id(user_id, book_id):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT copies FROM books WHERE id=?", (book_id,))
    row = c.fetchone()
    if not row or row[0]<=0:
        st.error("Book not available")
        conn.close()
        return
    issue_date = datetime.now()
    c.execute("INSERT INTO transactions(user_id,book_id,issue_date,status) VALUES(?,?,?,?)",
              (user_id,book_id,str(issue_date),"Issued"))
    c.execute("UPDATE books SET copies=copies-1 WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    st.success("Book Issued")

def issue_book_by_code(user_id, code):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id,copies FROM books WHERE code=?", (code,))
    row = c.fetchone()
    if not row:
        st.error("Invalid Book Code")
        conn.close()
        return
    book_id, copies = row
    if copies <= 0:
        st.error("Book not available")
        conn.close()
        return
    issue_date = datetime.now()
    c.execute("INSERT INTO transactions(user_id,book_id,issue_date,status) VALUES(?,?,?,?)",
              (user_id,book_id,str(issue_date),"Issued"))
    c.execute("UPDATE books SET copies=copies-1 WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    st.success("Book Issued via Code")

def return_book(trans_id):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT book_id, issue_date FROM transactions WHERE id=? AND status='Issued'", (trans_id,))
    row = c.fetchone()
    if not row:
        st.error("Invalid transaction ID or already returned")
        conn.close()
        return
    book_id, issue_date = row
    issue_dt = datetime.fromisoformat(issue_date)
    today = datetime.now()
    days = (today - issue_dt).days
    fine = 0
    if days > GRACE_DAYS_AFTER_DUE:
        fine = (days - GRACE_DAYS_AFTER_DUE) * FINE_PER_DAY
    c.execute("UPDATE transactions SET return_date=?, status='Returned', fine=? WHERE id=?",
              (str(today),fine,trans_id))
    c.execute("UPDATE books SET copies=copies+1 WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    st.success(f"Book Returned. Fine = ₹{fine}")

def my_transactions(user_id):
    conn = sqlite3.connect(DB)
    df = pd.read_sql(f"""
        SELECT t.id as transaction_id, b.title, b.author, b.subject, t.issue_date, t.return_date, t.status, t.fine
        FROM transactions t JOIN books b ON t.book_id=b.id
        WHERE t.user_id={user_id}
        ORDER BY t.issue_date DESC
    """, conn)
    conn.close()
    return df

# ------------------- ADMIN FUNCTIONS -------------------
def all_transactions():
    conn = sqlite3.connect(DB)
    df = pd.read_sql("""
        SELECT t.id as transaction_id, u.name as user_name, b.title, b.author, b.subject,
        t.issue_date, t.return_date, t.status, t.fine
        FROM transactions t
        JOIN books b ON t.book_id=b.id
        JOIN users u ON t.user_id=u.id
        ORDER BY t.issue_date DESC
    """, conn)
    conn.close()
    return df

def all_users():
    conn = sqlite3.connect(DB)
    df = pd.read_sql("SELECT id,name,email,is_admin FROM users", conn)
    conn.close()
    return df

# ------------------- ML FUNCTIONS -------------------
def recommend_books(user_id):
    df_books = list_books()
    conn = sqlite3.connect(DB)
    borrowed = pd.read_sql(f"SELECT book_id FROM transactions WHERE user_id={user_id}", conn)
    conn.close()
    borrowed_ids = borrowed['book_id'].tolist()
    recommend = df_books[~df_books['id'].isin(borrowed_ids)].head(5)
    st.dataframe(recommend)

def anomaly_detection():
    conn = sqlite3.connect(DB)
    df = pd.read_sql("SELECT user_id, COUNT(book_id) as books_issued FROM transactions GROUP BY user_id", conn)
    conn.close()
    if len(df)<2:
        st.info("Not enough data for anomaly detection")
        return
    model = IsolationForest()
    df['anomaly'] = model.fit_predict(df[['books_issued']])
    st.dataframe(df)

def restock_forecast():
    conn = sqlite3.connect(DB)
    df = pd.read_sql("""
        SELECT b.subject, COUNT(*) as total_issued
        FROM transactions t
        JOIN books b ON t.book_id=b.id
        GROUP BY b.subject
    """, conn)
    conn.close()
    if df.empty:
        st.info("No transactions for forecast")
        return
    df['forecast'] = df['total_issued'].rolling(1).mean()
    st.dataframe(df)

# ------------------- STREAMLIT APP -------------------
init_db()
seed_books()

st.title("📚 Smart Library Management System")
menu = ["Home","Register","Login","Admin"]
choice = st.sidebar.selectbox("Menu", menu)

if 'logged' not in st.session_state:
    st.session_state.logged=False
    st.session_state.is_admin=False

# ------------------- REGISTER -------------------
if choice=="Register":
    st.subheader("User Registration")
    name = st.text_input("Name")
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")
    if st.button("Register"):
        if register_user(name,email,password):
            st.success("Registered successfully! Login now.")
        else:
            st.error("Email already exists!")

# ------------------- LOGIN -------------------
elif choice=="Login":
    st.subheader("User Login")
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")
    if st.button("Login"):
        user = login_user(email,password)
        if user and user[2]==0:
            st.session_state.logged=True
            st.session_state.user_id=user[0]
            st.session_state.user_name=user[1]
            st.session_state.is_admin=False
            st.rerun()
        else:
            st.error("Invalid credentials or not a user")

# ------------------- ADMIN LOGIN -------------------
elif choice=="Admin":
    st.subheader("Admin Login")
    email = st.text_input("Admin Email")
    password = st.text_input("Admin Password", type="password")
    if st.button("Login as Admin"):
        user = login_user(email,password)
        if user and user[2]==1:
            st.session_state.logged=True
            st.session_state.user_id=user[0]
            st.session_state.user_name=user[1]
            st.session_state.is_admin=True
            st.rerun()
        else:
            st.error("Invalid Admin credentials")

# ------------------- DASHBOARD -------------------
if st.session_state.logged:
    st.sidebar.write(f"Logged in as {st.session_state.user_name}")
    if st.sidebar.button("Logout"):
        st.session_state.logged=False
        st.session_state.is_admin=False
        st.rerun()

    if st.session_state.is_admin:
        tab = st.selectbox("Admin Dashboard", ["All Books","Add Book","All Users","All Transactions"])
        if tab=="All Books":
            df = list_books()
            st.dataframe(df[['id','title','author','subject','copies','code']])
        elif tab=="Add Book":
            title = st.text_input("Book Title")
            author = st.text_input("Author")
            subject = st.text_input("Subject")
            copies = st.number_input("Copies", min_value=1, step=1)
            if st.button("Add Book"):
                add_book(title,author,subject,copies)
        elif tab=="All Users":
            st.dataframe(all_users())
        elif tab=="All Transactions":
            st.dataframe(all_transactions())
    else:
        tab = st.selectbox("User Dashboard", ["View Books","Issue Book","Return Book","My Transactions","Recommendations","Anomaly Detection","Forecasting"])
        if tab=="View Books":
            df = list_books()
            st.dataframe(df[['id','title','author','subject','copies','code']])
        elif tab=="Issue Book":
            st.subheader("Issue by Book ID")
            bid = st.number_input("Book ID", min_value=1)
            if st.button("Issue"):
                issue_book_by_id(st.session_state.user_id,bid)
            st.subheader("Or Issue by Book Code")
            code_input = st.text_input("Enter Book Code")
            if st.button("Issue via Code"):
                issue_book_by_code(st.session_state.user_id, code_input)
        elif tab=="Return Book":
            tid = st.number_input("Transaction ID", min_value=1)
            if st.button("Return"):
                return_book(tid)
        elif tab=="My Transactions":
            st.dataframe(my_transactions(st.session_state.user_id))
        elif tab=="Recommendations":
            recommend_books(st.session_state.user_id)
        elif tab=="Anomaly Detection":
            anomaly_detection()
        elif tab=="Forecasting":
            restock_forecast()

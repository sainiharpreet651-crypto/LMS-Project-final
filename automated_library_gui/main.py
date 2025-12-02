import sys
import threading
from PyQt5 import QtWidgets, QtCore
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
import matplotlib.dates as mdates
from models import init_db, Session, User, Book, BorrowRecord, AuditLog
import ml
import argparse
import pprint

DB_SESSION = Session
pp = pprint.PrettyPrinter(indent=2)

class LoginDialog(QtWidgets.QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Library Login")
        self.resize(350,120)
        layout = QtWidgets.QVBoxLayout()
        form = QtWidgets.QFormLayout()
        self.username = QtWidgets.QLineEdit()
        self.password = QtWidgets.QLineEdit()
        self.password.setEchoMode(QtWidgets.QLineEdit.Password)
        form.addRow("Username:", self.username)
        form.addRow("Password:", self.password)
        layout.addLayout(form)
        btns = QtWidgets.QHBoxLayout()
        login_btn = QtWidgets.QPushButton("Login")
        login_btn.clicked.connect(self.handle_login)
        btns.addWidget(login_btn)
        layout.addLayout(btns)
        self.setLayout(layout)
        self.user = None

    def handle_login(self):
        s = DB_SESSION()
        u = s.query(User).filter_by(username=self.username.text()).first()
        if u and u.check_password(self.password.text()):
            self.user = u
            a = AuditLog(user_id=u.id, action='login')
            s.add(a); s.commit()
            self.accept()
        else:
            QtWidgets.QMessageBox.warning(self, "Error", "Invalid credentials")
        s.close()

class ChartWidget(FigureCanvas):
    """Simple matplotlib chart embedded in Qt to plot time series, forecast and anomalies."""
    def __init__(self, parent=None, width=5, height=3, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        super().__init__(fig)
        self.setParent(parent)
        self.fig = fig
        self.ax = self.fig.add_subplot(111)
        self.fig.tight_layout()

    def plot_time_series(self, ts, forecast=None, anomalies=None):
        """
        ts: pandas Series indexed by datetime (observed)
        forecast: dict of 'YYYY-MM-DD' -> value (predicted)
        anomalies: dict of 'YYYY-MM-DD' -> value (anomalous points)
        """
        self.ax.clear()
        if ts is not None and not ts.empty:
            x = ts.index.to_pydatetime()
            y = ts.values
            self.ax.plot(x, y, label='Observed', marker='o')
        # plot forecast if provided
        if forecast:
            import pandas as pd
            fc_idx = pd.to_datetime(list(forecast.keys()))
            fc_vals = list(forecast.values())
            self.ax.plot(fc_idx.to_pydatetime(), fc_vals, label='Forecast', linestyle='--', marker='x', color='orange')
        # highlight anomalies
        if anomalies:
            import pandas as pd
            an_idx = pd.to_datetime(list(anomalies.keys()))
            an_vals = list(anomalies.values())
            self.ax.scatter(an_idx.to_pydatetime(), an_vals, color='red', s=80, label='Anomaly', zorder=5)
        self.ax.set_title('Borrowing Time Series')
        self.ax.set_xlabel('Date')
        self.ax.set_ylabel('Borrows')
        self.ax.legend()
        self.ax.grid(alpha=0.3)
        # nicer date formatting
        self.ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
        self.fig.autofmt_xdate(rotation=30)
        self.draw()

class Dashboard(QtWidgets.QMainWindow):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.setWindowTitle(f"Library Dashboard - {user.username}")
        self.resize(1000,700)
        self.session = DB_SESSION()
        self.init_ui()
        # start maximized (full-window). User can toggle fullscreen with F11.
        self.showMaximized()
 
    def init_ui(self):
        # Header + tabs in a vertical layout to use full window area
        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self.books_tab(), "Books")
        tabs.addTab(self.users_tab(), "Users")
        tabs.addTab(self.history_tab(), "Borrow History")
        tabs.addTab(self.analytics_tab(), "Analytics")
        tabs.addTab(self.profile_tab(), "Profile")

        container = QtWidgets.QWidget()
        v_layout = QtWidgets.QVBoxLayout(container)

        # top header: title + spacer + quick logout
        header = QtWidgets.QHBoxLayout()
        title_lbl = QtWidgets.QLabel("Automated Library Dashboard")
        title_lbl.setStyleSheet("font-size:16pt; font-weight:bold; padding:6px;")
        header.addWidget(title_lbl)
        header.addStretch()
        logout_quick = QtWidgets.QPushButton("Logout")
        logout_quick.clicked.connect(self.logout)
        header.addWidget(logout_quick)
        v_layout.addLayout(header)

        # add the main tabs area (fills remaining space)
        v_layout.addWidget(tabs)
        v_layout.setContentsMargins(6,6,6,6)
        v_layout.setSpacing(8)

        self.setCentralWidget(container)

        # Menu: View -> Toggle Fullscreen (F11)
        menubar = self.menuBar()
        view_menu = menubar.addMenu("&View")
        fs_action = QtWidgets.QAction("Toggle Fullscreen", self)
        fs_action.setShortcut("F11")
        fs_action.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(fs_action)
        # Help/About
        help_menu = menubar.addMenu("&Help")
        about_action = QtWidgets.QAction("About", self)
        about_action.triggered.connect(lambda: QtWidgets.QMessageBox.information(self, "About", "Automated Library v1.0"))
        help_menu.addAction(about_action)

        # Status bar shows current user and mode
        self.statusBar().showMessage(f"Logged in as: {self.user.username} ({self.user.role}) — Press F11 to toggle fullscreen")
 
    # Books tab: list, add, issue via barcode
    def books_tab(self):
        w = QtWidgets.QWidget(); layout = QtWidgets.QVBoxLayout()
        hl = QtWidgets.QHBoxLayout()
        self.search = QtWidgets.QLineEdit(); self.search.setPlaceholderText("Search title/author/isbn")
        search_btn = QtWidgets.QPushButton("Search"); search_btn.clicked.connect(self.load_books)
        add_btn = QtWidgets.QPushButton("Add Book"); add_btn.clicked.connect(self.add_book_dialog)
        barcode_btn = QtWidgets.QPushButton("Scan Barcode & Issue/Return"); barcode_btn.clicked.connect(self.scan_and_process)
        hl.addWidget(self.search); hl.addWidget(search_btn); hl.addWidget(add_btn); hl.addWidget(barcode_btn)
        layout.addLayout(hl)
        self.table = QtWidgets.QTableWidget(); self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["ID","Title","Author","ISBN","Available","Action"])
        layout.addWidget(self.table)
        w.setLayout(layout)
        self.load_books()
        return w

    def load_books(self):
        q = self.search.text()
        s = self.session
        if q:
            books = s.query(Book).filter(
                (Book.title.ilike(f"%{q}%")) | (Book.author.ilike(f"%{q}%")) | (Book.isbn.ilike(f"%{q}%"))
            ).all()
        else:
            books = s.query(Book).all()
        self.table.setRowCount(len(books))
        for i,b in enumerate(books):
            self.table.setItem(i,0, QtWidgets.QTableWidgetItem(str(b.id)))
            self.table.setItem(i,1, QtWidgets.QTableWidgetItem(b.title))
            self.table.setItem(i,2, QtWidgets.QTableWidgetItem(b.author or ""))
            self.table.setItem(i,3, QtWidgets.QTableWidgetItem(b.isbn or ""))
            self.table.setItem(i,4, QtWidgets.QTableWidgetItem("Yes" if b.is_available else "No"))
            btn = QtWidgets.QPushButton("Checkout" if b.is_available else "Return")
            btn.clicked.connect(lambda _,book_id=b.id: self.toggle_issue(book_id))
            self.table.setCellWidget(i,5, btn)

    def add_book_dialog(self):
        dlg = QtWidgets.QDialog(self); dlg.setWindowTitle("Add Book")
        form = QtWidgets.QFormLayout(dlg)
        title = QtWidgets.QLineEdit(); author = QtWidgets.QLineEdit(); isbn = QtWidgets.QLineEdit()
        form.addRow("Title", title); form.addRow("Author", author); form.addRow("ISBN", isbn)
        btn = QtWidgets.QPushButton("Add"); btn.clicked.connect(lambda: self.add_book(title.text(), author.text(), isbn.text(), dlg))
        form.addWidget(btn)
        dlg.exec_()

    def add_book(self, title, author, isbn, dlg):
        if not title.strip():
            QtWidgets.QMessageBox.warning(self, "Validation", "Title required")
            return
        b = Book(title=title.strip(), author=author.strip(), isbn=isbn.strip(), is_available=True)
        s = self.session; s.add(b); s.commit()
        s.add(AuditLog(user_id=self.user.id, action=f"add_book:{b.id}")); s.commit()
        dlg.accept(); self.load_books()

    def toggle_issue(self, book_id):
        s = self.session
        b = s.query(Book).get(book_id)
        if not b: return
        if b.is_available:
            # issue
            b.is_available = False
            br = BorrowRecord(user_id=self.user.id, book_id=b.id)
            s.add(br)
            s.add(AuditLog(user_id=self.user.id, action=f"issue:{b.id}"))
        else:
            # return
            b.is_available = True
            last = s.query(BorrowRecord).filter_by(book_id=b.id, returned_on=None).order_by(BorrowRecord.borrowed_on.desc()).first()
            if last:
                last.returned_on = QtCore.QDateTime.currentDateTime().toPyDateTime()
            s.add(AuditLog(user_id=self.user.id, action=f"return:{b.id}"))
        s.commit(); self.load_books()

    def scan_and_process(self):
        # open camera scanner in thread to avoid blocking UI
        def worker():
            # import scanner lazily to avoid import-time failures (libzbar/CDLL issues)
            try:
                from scanner import scan_barcode_from_camera
            except Exception as e:
                # schedule manual ISBN entry on the main thread with the error message
                QtCore.QTimer.singleShot(0, lambda err=str(e): self.show_manual_isbn_dialog(err))
                return
            try:
                code = scan_barcode_from_camera()
            except Exception as e:
                QtCore.QTimer.singleShot(0, lambda err=str(e): self.show_manual_isbn_dialog(err))
                return
            if not code:
                QtCore.QTimer.singleShot(0, lambda err="No barcode found": self.show_manual_isbn_dialog(err))
                return
            s = self.session
            book = s.query(Book).filter_by(isbn=code).first()
            if not book:
                QtCore.QTimer.singleShot(0, lambda err=f"No book with ISBN {code}": self.show_manual_isbn_dialog(err))
                return
            # schedule processing of the scanned book on the main thread
            QtCore.QTimer.singleShot(0, lambda bid=book.id: self.process_scanned_book(bid))
        threading.Thread(target=worker, daemon=True).start()

    @QtCore.pyqtSlot(str)
    def show_manual_isbn_dialog(self, message):
        """
        Runs on main thread. Shows an input dialog so user can enter ISBN manually
        if scanning/importing scanner failed (libzbar / cdll issues).
        """
        hint = "Scanner not available or error occurred.\n\nError: " + str(message) + "\n\nEnter ISBN manually:"
        text, ok = QtWidgets.QInputDialog.getText(self, "Manual ISBN", hint)
        if not ok or not text.strip():
            # user cancelled or empty
            return
        isbn = text.strip()
        s = self.session
        book = s.query(Book).filter_by(isbn=isbn).first()
        if not book:
            QtWidgets.QMessageBox.information(self, "Scan", f"No book with ISBN {isbn}")
            return
        # process scanned ISBN as if scanned
        self.process_scanned_book(book.id)

    @QtCore.pyqtSlot(int)
    def process_scanned_book(self, book_id):
        self.toggle_issue(book_id)

    # Users tab (admin-only): list users
    def users_tab(self):
        w = QtWidgets.QWidget(); layout = QtWidgets.QVBoxLayout()
        self.user_table = QtWidgets.QTableWidget(); self.user_table.setColumnCount(4); self.user_table.setHorizontalHeaderLabels(["ID","Username","Role","Created"])
        layout.addWidget(self.user_table)
        w.setLayout(layout)
        self.load_users()
        return w

    def load_users(self):
        users = self.session.query(User).all()
        self.user_table.setRowCount(len(users))
        for i,u in enumerate(users):
            self.user_table.setItem(i,0, QtWidgets.QTableWidgetItem(str(u.id)))
            self.user_table.setItem(i,1, QtWidgets.QTableWidgetItem(u.username))
            self.user_table.setItem(i,2, QtWidgets.QTableWidgetItem(u.role))
            self.user_table.setItem(i,3, QtWidgets.QTableWidgetItem(str(u.created_on)))

    # Borrow history tab
    def history_tab(self):
        w = QtWidgets.QWidget(); layout = QtWidgets.QVBoxLayout()
        self.hist_table = QtWidgets.QTableWidget(); self.hist_table.setColumnCount(6)
        self.hist_table.setHorizontalHeaderLabels(["ID","User","Book","Borrowed On","Returned On","Notes"])
        layout.addWidget(self.hist_table)
        w.setLayout(layout)
        self.load_history()
        return w

    def load_history(self):
        recs = self.session.query(BorrowRecord).order_by(BorrowRecord.borrowed_on.desc()).limit(200).all()
        self.hist_table.setRowCount(len(recs))
        for i,r in enumerate(recs):
            self.hist_table.setItem(i,0, QtWidgets.QTableWidgetItem(str(r.id)))
            self.hist_table.setItem(i,1, QtWidgets.QTableWidgetItem(r.user.username))
            self.hist_table.setItem(i,2, QtWidgets.QTableWidgetItem(r.book.title))
            self.hist_table.setItem(i,3, QtWidgets.QTableWidgetItem(str(r.borrowed_on)))
            self.hist_table.setItem(i,4, QtWidgets.QTableWidgetItem(str(r.returned_on) if r.returned_on else ""))
            self.hist_table.setItem(i,5, QtWidgets.QTableWidgetItem(r.notes or ""))

    # Analytics tab: call ml functions
    def analytics_tab(self):
        w = QtWidgets.QWidget(); layout = QtWidgets.QVBoxLayout()
        hl = QtWidgets.QHBoxLayout()
        fb = QtWidgets.QPushButton("Forecast Borrowing (next 7 days)")
        fb.clicked.connect(self.run_forecast)
        rec = QtWidgets.QPushButton("Recommend Books for You")
        rec.clicked.connect(self.run_recommend)
        anomaly = QtWidgets.QPushButton("Detect Anomalies in Borrowing")
        anomaly.clicked.connect(self.run_anomaly)
        hl.addWidget(fb); hl.addWidget(rec); hl.addWidget(anomaly)
        layout.addLayout(hl)

        # add ChartWidget and textual output
        self.chart = ChartWidget(self, width=8, height=4, dpi=100)
        layout.addWidget(self.chart)
        self.anal_output = QtWidgets.QTextEdit(); self.anal_output.setReadOnly(True)
        layout.addWidget(self.anal_output)
        w.setLayout(layout)
        return w

    def run_forecast(self):
        self.anal_output.clear()
        data = ml.get_borrow_time_series(self.session)
        preds = ml.forecast_borrowing(data, days=7)
        self.anal_output.append("Forecast (next 7 days):")
        for d,v in preds.items():
            self.anal_output.append(f"{d}: {v:.1f}")
        # update chart with forecast overlay
        self.chart.plot_time_series(data, forecast=preds, anomalies=None)

    def run_recommend(self):
        recs = ml.recommend_books(self.session, self.user.id, topn=5)
        self.anal_output.append("Recommendations:")
        for r in recs:
            self.anal_output.append(f"{r.id} - {r.title} by {r.author}")

    def run_anomaly(self):
        self.anal_output.clear()
        data = ml.get_borrow_time_series(self.session)
        anomalies = ml.detect_anomalies(data)
        self.anal_output.append("Anomalies detected:")
        for d,val in anomalies.items():
            self.anal_output.append(f"{d}: {val}")
        # update chart highlighting anomalies
        self.chart.plot_time_series(data, forecast=None, anomalies=anomalies)

    # Profile tab: logout
    def profile_tab(self):
        w = QtWidgets.QWidget(); layout = QtWidgets.QVBoxLayout()
        lbl = QtWidgets.QLabel(f"Logged in as: {self.user.username} ({self.user.role})")
        logout_btn = QtWidgets.QPushButton("Logout"); logout_btn.clicked.connect(self.logout)
        layout.addWidget(lbl); layout.addWidget(logout_btn)
        w.setLayout(layout); return w

    def logout(self):
        s = self.session
        s.add(AuditLog(user_id=self.user.id, action='logout')); s.commit()
        QtWidgets.qApp.quit()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            # ensure window fills screen after leaving fullscreen
            self.showMaximized()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        # allow Esc to exit fullscreen
        if event.key() == QtCore.Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
            self.showMaximized()
            return
        # default handling
        super().keyPressEvent(event)

def ensure_default_users():
    """Create default admin and a sample user if they don't exist."""
    s = DB_SESSION()
    try:
        from models import User
        if s.query(User).filter_by(username='admin').first() is None:
            s.add(User.create('admin', 'adminpass', 'admin'))
        if s.query(User).filter_by(username='alice').first() is None:
            s.add(User.create('alice', 'alicepass', 'user'))
        s.commit()
    finally:
        s.close()

def console_mode(args):
    """
    Run a headless summary: show borrow time series, forecast, anomalies and recommendations.
    """
    init_db()
    s = DB_SESSION()
    try:
        print("Using DB at:", getattr(s.bind, 'url', 'sqlite file'))
        # time series
        ts = ml.get_borrow_time_series(s)
        print("\nBorrow time series (date -> count):")
        if ts.empty:
            print("  (no borrow records)")
        else:
            for idx, val in ts.items():
                print(f"  {idx.date().isoformat()} -> {int(val)}")
        # forecast
        preds = ml.forecast_borrowing(ts, days=7)
        print("\nForecast (next 7 days):")
        if not preds:
            print("  (no forecast available)")
        else:
            for d, v in preds.items():
                print(f"  {d} -> {v:.1f}")
        # anomalies
        anomalies = ml.detect_anomalies(ts)
        print("\nAnomalies detected:")
        if not anomalies:
            print("  (no anomalies detected)")
        else:
            pp.pprint(anomalies)
        # recommendations for a user (admin if present, else first user)
        user = s.query(User).filter_by(username='admin').first() or s.query(User).first()
        if user:
            recs = ml.recommend_books(s, user.id, topn=5)
            print(f"\nRecommendations for user '{user.username}':")
            if not recs:
                print("  (no recommendations)")
            else:
                for r in recs:
                    print(f"  {r.id} - {r.title} by {r.author}")
        else:
            print("\nNo users found to generate recommendations.")
    finally:
        s.close()

def main():
    parser = argparse.ArgumentParser(description="Library GUI app")
    parser.add_argument('--console', action='store_true', help='Run console summary (no GUI)')
    args, remaining = parser.parse_known_args()
    if args.console:
        console_mode(args)
        return
    # GUI mode
    init_db()  # create DB if missing
    ensure_default_users()  # create admin/alice if missing
    # load QSS stylesheet if present
    import os
    style_path = os.path.join(os.path.dirname(__file__), 'assets', 'style.qss')
    app = QtWidgets.QApplication(sys.argv)
    if os.path.exists(style_path):
        try:
            with open(style_path, 'r', encoding='utf-8') as f:
                app.setStyleSheet(f.read())
        except Exception:
            pass
    login = LoginDialog()
    if login.exec_() == QtWidgets.QDialog.Accepted:
        dash = Dashboard(login.user)
        dash.show()
        sys.exit(app.exec_())

if __name__ == "__main__":
    main()

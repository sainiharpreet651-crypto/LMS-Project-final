from models import init_db, Session, User, Book

def seed():
    init_db()
    s = Session()
    if not s.query(User).filter_by(username='admin').first():
        s.add(User.create('admin','adminpass','admin'))
    if not s.query(User).filter_by(username='alice').first():
        s.add(User.create('alice','alicepass','user'))
    if s.query(Book).count() == 0:
        s.add_all([
            Book(title="1984", author="George Orwell", isbn="9780451524935"),
            Book(title="Brave New World", author="Aldous Huxley", isbn="9780060850524"),
            Book(title="Clean Code", author="Robert C. Martin", isbn="9780132350884"),
        ])
    s.commit(); s.close()

if __name__ == "__main__":
    seed()
    print("DB initialized and seeded. Default credentials: admin/adminpass, alice/alicepass")

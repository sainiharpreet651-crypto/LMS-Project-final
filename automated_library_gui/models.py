import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
import hashlib

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data.db')
ENGINE = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
Session = sessionmaker(bind=ENGINE)
Base = declarative_base()

def hash_pw(pw):
    return hashlib.sha256(pw.encode('utf-8')).hexdigest()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    pw_hash = Column(String, nullable=False)
    role = Column(String, default='user')
    created_on = Column(DateTime, default=datetime.utcnow)

    def check_password(self, pw):
        return self.pw_hash == hash_pw(pw)

    @classmethod
    def create(cls, username, pw, role='user'):
        return cls(username=username, pw_hash=hash_pw(pw), role=role)

class Book(Base):
    __tablename__ = 'books'
    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)
    author = Column(String)
    isbn = Column(String, index=True)
    is_available = Column(Boolean, default=True)
    added_on = Column(DateTime, default=datetime.utcnow)

class BorrowRecord(Base):
    __tablename__ = 'borrow_records'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    book_id = Column(Integer, ForeignKey('books.id'))
    borrowed_on = Column(DateTime, default=datetime.utcnow)
    returned_on = Column(DateTime, nullable=True)
    notes = Column(Text)

    user = relationship("User")
    book = relationship("Book")

class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    action = Column(String)
    ts = Column(DateTime, default=datetime.utcnow)
    user = relationship("User")

def init_db():
    if not os.path.exists(DB_PATH):
        Base.metadata.create_all(ENGINE)

import pandas as pd
from sklearn.linear_model import LinearRegression
import numpy as np
from datetime import timedelta, date
from models import BorrowRecord, Book

def get_borrow_time_series(session):
    rows = session.query(BorrowRecord).all()
    if not rows:
        return pd.Series(dtype=float)
    df = pd.DataFrame([{'date': r.borrowed_on.date()} for r in rows])
    ts = df.groupby('date').size().sort_index()
    ts.index = pd.to_datetime(ts.index)
    return ts

def forecast_borrowing(ts, days=7):
    if ts.empty:
        return {}
    df = ts.reset_index()
    df.columns = ['date','count']
    df['x'] = np.arange(len(df))
    X = df[['x']].values; y = df['count'].values
    m = LinearRegression().fit(X, y)
    preds = {}
    last_x = df['x'].iloc[-1]
    last_date = df['date'].iloc[-1].date()
    for i in range(1, days+1):
        val = m.predict([[last_x + i]])[0]
        day = (last_date + timedelta(days=i)).isoformat()
        preds[day] = max(0, float(val))
    return preds

def recommend_books(session, user_id, topn=5):
    borrowed = {r.book_id for r in session.query(BorrowRecord).filter_by(user_id=user_id).all()}
    counts = {}
    for r in session.query(BorrowRecord).all():
        counts[r.book_id] = counts.get(r.book_id,0)+1
    sorted_ids = sorted(counts.keys(), key=lambda k: counts[k], reverse=True)
    recs = []
    for bid in sorted_ids:
        if bid in borrowed: continue
        b = session.query(Book).get(bid)
        if b: recs.append(b)
        if len(recs) >= topn: break
    if len(recs) < topn:
        extras = session.query(Book).order_by(Book.added_on.desc()).limit(topn).all()
        for e in extras:
            if e.id not in [r.id for r in recs] and e.id not in borrowed:
                recs.append(e)
                if len(recs) >= topn: break
    return recs

def detect_anomalies(ts, z_thresh=3.0):
    if ts.empty:
        return {}
    vals = ts.values
    mu = vals.mean(); sd = vals.std(ddof=0) if vals.std(ddof=0) > 0 else 1.0
    z = (vals - mu) / sd
    anomalies = {}
    for i,zi in enumerate(z):
        if abs(zi) > z_thresh:
            anomalies[str(ts.index[i].date())] = float(vals[i])
    return anomalies

import streamlit as st
import sqlite3
import os
from datetime import datetime, timedelta
import hashlib
import pandas as pd
import altair as alt

# ---------- Configuration ----------
DB_PATH = "lostfound.db"
IMAGES_DIR = "images"
AUTO_ARCHIVE_DAYS = 30

# ---------- Helpers ----------
def ensure_dirs():
    os.makedirs(IMAGES_DIR, exist_ok=True)

def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS teachers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL
    );
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        description TEXT,
        found_location TEXT,
        collect_location TEXT,
        image_path TEXT,
        uploaded_at TEXT,
        status TEXT,
        collected_at TEXT
    );
    """)
    conn.commit()
    conn.close()

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def check_teacher_exists():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM teachers;")
    c = cur.fetchone()[0]
    conn.close()
    return c > 0

def create_teacher(username, password):
    conn = get_conn()
    cur = conn.cursor()
    ph = hash_password(password)
    try:
        cur.execute("INSERT INTO teachers (username, password_hash) VALUES (?, ?)", (username, ph))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return False, "Username already exists"
    conn.close()
    return True, "Created"

def verify_teacher(username, password):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT password_hash FROM teachers WHERE username = ?", (username,))
    r = cur.fetchone()
    conn.close()
    if not r:
        return False
    return hash_password(password) == r[0]

def save_image(uploaded_file):
    ts = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    filename = f"{ts}_{uploaded_file.name}"
    path = os.path.join(IMAGES_DIR, filename)
    with open(path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    return path

def add_item(description, found_location, collect_location, image_path):
    conn = get_conn()
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()
    cur.execute(
        "INSERT INTO items (description, found_location, collect_location, image_path, uploaded_at, status, collected_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (description, found_location, collect_location, image_path, now, "lost", None)
    )
    conn.commit()
    conn.close()

def get_items(status_filter=None, start_date=None, end_date=None):
    conn = get_conn()
    cur = conn.cursor()
    q = "SELECT id, description, found_location, collect_location, image_path, uploaded_at, status, collected_at FROM items"
    params, clauses = [], []
    if status_filter:
        clauses.append("status = ?")
        params.append(status_filter)
    if start_date:
        clauses.append("date(uploaded_at) >= date(?)")
        params.append(start_date.isoformat())
    if end_date:
        clauses.append("date(uploaded_at) <= date(?)")
        params.append(end_date.isoformat())
    if clauses:
        q += " WHERE " + " AND ".join(clauses)
    q += " ORDER BY uploaded_at DESC"
    cur.execute(q, tuple(params))
    rows = cur.fetchall()
    conn.close()
    return pd.DataFrame(rows, columns=["id","description","found_location","collect_location","image_path","uploaded_at","status","collected_at"])

def mark_collected(item_id):
    conn = get_conn()
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()
    cur.execute("UPDATE items SET status = 'collected', collected_at = ? WHERE id = ?", (now, item_id))
    conn.commit()
    conn.close()

def archive_item(item_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE items SET status = 'archived' WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()

def auto_archive():
    cutoff = datetime.utcnow() - timedelta(days=AUTO_ARCHIVE_DAYS)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, uploaded_at FROM items WHERE status = 'lost'")
    rows = cur.fetchall()
    for r in rows:
        item_id, uploaded_at = r
        try:
            up = datetime.fromisoformat(uploaded_at)
        except Exception:
            continue
        if up < cutoff:
            cur.execute("UPDATE items SET status = 'archived' WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()

# ---------- UI ----------
st.set_page_config(page_title="Lost & Found Portal", layout="wide")
ensure_dirs()
init_db()
auto_archive()

# --- Custom CSS ---
st.markdown("""
    <style>
        .main {background-color: #f8f9fa;}
        h1 {color: #2C3E50; text-align:center;}
        h2 {color: #1A5276;}
        .stButton>button {
            background: linear-gradient(90deg, #1A5276, #3498DB);
            color: white;
            border-radius: 12px;
            padding: 0.6em 1.2em;
            font-weight: bold;
        }
        .stButton>button:hover {background: #154360;}
        .card {
            padding: 15px;
            border-radius: 12px;
            background: white;
            box-shadow: 0px 4px 8px rgba(0,0,0,0.1);
            margin-bottom: 15px;
        }
    </style>
""", unsafe_allow_html=True)

# College Name Banner
st.markdown(
    "<h2 style='text-align: center; color: white;'>🏫 ANANTRAO PAWAR COLLEGE OF ENGINEERING AND RESEARCH, PUNE</h2>",
    unsafe_allow_html=True
)

st.title("🏷️ College Lost & Found Portal")

# Sidebar
mode = st.sidebar.radio("👥 Select View Mode", ["Student (Browse)", "Teacher (Admin)"])

# ---------------- Student View ----------------
if mode == "Student (Browse)":
    st.header("🔎 Browse Lost Items")
    col1, col2, col3 = st.columns([1,1,1])
    with col1:
        status_view = st.selectbox("Filter by Status", ["All current lost items", "History (collected)", "Archived"])
    with col2:
        date_filter = st.checkbox("📅 Filter by upload date")
    with col3:
        if date_filter:
            start_date = st.date_input("From", value=datetime.utcnow().date() - timedelta(days=90))
            end_date = st.date_input("To", value=datetime.utcnow().date())
        else:
            start_date = end_date = None

    status_map = {
        "All current lost items": ("lost",),
        "History (collected)": ("collected",),
        "Archived": ("archived",)
    }
    dfs = [get_items(status_filter=s, start_date=start_date, end_date=end_date) for s in status_map[status_view]]
    df_all = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

    if df_all.empty:
        st.info("No items found.")
    else:
        for _, row in df_all.iterrows():
            with st.container():
                st.markdown('<div class="card">', unsafe_allow_html=True)
                c1, c2, c3 = st.columns([2,2,1])
                with c1:
                    st.subheader(row['description'])
                    st.write(f"📍 Found at: {row['found_location']}")
                    st.write(f"🏢 Collect at: {row['collect_location']}")
                with c2:
                    st.write(f"📅 Uploaded: {row['uploaded_at'].split('T')[0]}")
                    if row['status'] == 'collected':
                        st.success("✅ Collected")
                        st.write(f"📅 Collected: {row['collected_at'].split('T')[0] if row['collected_at'] else ''}")
                    elif row['status'] == 'archived':
                        st.warning("📦 Archived")
                    else:
                        st.info("🔴 Currently available")
                with c3:
                    if row['image_path'] and os.path.exists(row['image_path']):
                        st.image(row['image_path'], use_column_width=True)
                st.markdown('</div>', unsafe_allow_html=True)

    st.subheader("📊 Monthly Lost Items Trend")
    all_items = get_items()
    if not all_items.empty:
        all_items['uploaded_at_date'] = pd.to_datetime(all_items['uploaded_at']).dt.to_period("M").astype(str)
        monthly = all_items.groupby('uploaded_at_date').size().reset_index(name='count')
        chart = alt.Chart(monthly).mark_bar(color="#3498DB").encode(
            x=alt.X('uploaded_at_date:N', title='Month'),
            y=alt.Y('count:Q', title='Items')
        ).properties(width=800, height=300)
        st.altair_chart(chart)
    else:
        st.write("No data for chart.")

# ---------------- Teacher View ----------------
else:
    st.header("🔐 Teacher (Admin) Portal")

    if "logged_in" not in st.session_state:
        st.session_state.logged_in = False
        st.session_state.username = None

    if not check_teacher_exists():
        st.warning("No teacher account found. Create the first teacher account.")
        with st.form("create_admin"):
            u = st.text_input("👤 Username")
            p = st.text_input("🔑 Password", type="password")
            p2 = st.text_input("Confirm Password", type="password")
            if st.form_submit_button("Create Admin"):
                if p != p2:
                    st.error("Passwords do not match.")
                elif not u or not p:
                    st.error("Provide username and password.")
                else:
                    ok, msg = create_teacher(u, p)
                    st.success("Teacher created. Please login below.") if ok else st.error(msg)

    if not st.session_state.logged_in:
        with st.form("login_form"):
            st.write("Teacher Login")
            username = st.text_input("👤 Username")
            password = st.text_input("🔑 Password", type="password")
            if st.form_submit_button("Login"):
                if verify_teacher(username, password):
                    st.session_state.logged_in, st.session_state.username = True, username
                    st.success(f"✅ Logged in as {username}")
                else:
                    st.error("Invalid credentials.")
        st.stop()

    st.success(f"Welcome, **{st.session_state.username}** 🎉")
    t1, t2, t3, t4 = st.tabs(["➕ Add Item", "🛠 Manage Items", "📚 History / Archive", "⚙️ Account"])

    with t1:
        st.subheader("➕ Add Lost Item")
        with st.form("add_item_form", clear_on_submit=True):
            desc = st.text_input("Item Description")
            found_loc = st.text_input("Where it was found")
            collect_loc = st.text_input("Where to collect")
            image_file = st.file_uploader("📷 Upload Photo", type=["png","jpg","jpeg"])
            if st.form_submit_button("Add Item"):
                if not desc or not found_loc or not collect_loc:
                    st.error("Please fill all fields.")
                else:
                    image_path = save_image(image_file) if image_file else None
                    add_item(desc, found_loc, collect_loc, image_path)
                    st.success("Item added successfully ✅")

    with t2:
        st.subheader("🛠 Manage Current Lost Items")
        df_lost = get_items(status_filter="lost")
        if df_lost.empty:
            st.info("No current lost items.")
        else:
            for _, row in df_lost.iterrows():
                st.markdown('<div class="card">', unsafe_allow_html=True)
                c1, c2, c3 = st.columns([3,2,1])
                with c1:
                    st.markdown(f"**{row['description']}**")
                    st.write(f"📍 {row['found_location']}")
                    st.write(f"🏢 {row['collect_location']}")
                with c2:
                    st.write(f"📅 Uploaded: {row['uploaded_at'].split('T')[0]}")
                    if row['image_path'] and os.path.exists(row['image_path']):
                        st.image(row['image_path'], width=200)
                with c3:
                    if st.button(f"✅ Mark Collected (ID {int(row['id'])})", key=f"collect_{int(row['id'])}"):
                        mark_collected(int(row['id']))
                        st.success("Marked as collected.")
                        st.rerun()
                st.markdown('</div>', unsafe_allow_html=True)

    with t3:
        st.subheader("📚 History and Archived Items")
        tab_choice = st.radio("Choose", ["Collected History", "Archived"])
        df = get_items(status_filter="collected" if tab_choice == "Collected History" else "archived")
        if df.empty:
            st.info("No items.")
        else:
            st.dataframe(df[['id','description','found_location','collect_location','uploaded_at','status','collected_at']])

    with t4:
        st.subheader("⚙️ Account")
        st.write(f"Logged in as **{st.session_state.username}**")
        if st.button("🚪 Logout"):
            st.session_state.logged_in, st.session_state.username = False, None
            st.experimental_rerun()

        st.markdown("---")
        st.write("Create additional teacher account")
        with st.form("create_extra_teacher"):
            new_user = st.text_input("👤 New username")
            new_pass = st.text_input("🔑 Password", type="password")
            if st.form_submit_button("Create Teacher"):
                if not new_user or not new_pass:
                    st.error("Fill both fields.")
                else:
                    ok, msg = create_teacher(new_user, new_pass)
                    st.success("Teacher created.") if ok else st.error(msg)



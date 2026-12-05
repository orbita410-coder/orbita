import os
import re
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, session, render_template_string
import psycopg2
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "orbita_super_secret_key_2026")

# NEON POSTGRESQL BAĞLANTISI
DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db():
    if not DATABASE_URL:
        raise Exception("DATABASE_URL mühit dəyişəni tapılmadı! Railway-də əlavə etdiyinizdən əmin olun.")
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    return conn

def init_db():
    if not DATABASE_URL:
        return
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(100) UNIQUE NOT NULL,
                password TEXT NOT NULL,
                avatar TEXT,
                bio TEXT DEFAULT 'Orbita istifadəçisi',
                won INTEGER DEFAULT 50,
                is_banned BOOLEAN DEFAULT FALSE,
                ban_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS videos (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                video_data TEXT NOT NULL,
                likes_count INTEGER DEFAULT 0,
                allow_comments BOOLEAN DEFAULT TRUE,
                allow_download BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS video_interactions (
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                video_id INTEGER REFERENCES videos(id) ON DELETE CASCADE,
                is_liked BOOLEAN DEFAULT FALSE,
                is_saved BOOLEAN DEFAULT FALSE,
                PRIMARY KEY (user_id, video_id)
            );
            CREATE TABLE IF NOT EXISTS comments (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                video_id INTEGER REFERENCES videos(id) ON DELETE CASCADE,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS follows (
                follower_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                following_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                PRIMARY KEY (follower_id, following_id)
            );
            CREATE TABLE IF NOT EXISTS watch_history (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                video_id INTEGER REFERENCES videos(id) ON DELETE CASCADE,
                watched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                sender_name TEXT,
                message TEXT,
                target_type TEXT,
                target_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS direct_messages (
                id SERIAL PRIMARY KEY,
                sender_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                receiver_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS user_inventory (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                item_name TEXT NOT NULL,
                purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS live_streams (
                id SERIAL PRIMARY KEY,
                host_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                is_active BOOLEAN DEFAULT TRUE,
                is_paused BOOLEAN DEFAULT FALSE,
                comments_enabled BOOLEAN DEFAULT TRUE,
                likes_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print("DB Init Xətası:", e)

# Tətbiq işə düşərkən cədvəlləri yarat
init_db()

# ==========================================
# 18+ VƏ TƏHLÜKƏSİZLİK MODERASİYA SİSTEMİ
# ==========================================
BANNED_KEYWORDS = [
    "18+", "porno", "porn", "sex", "seks", "çılpaq", "cilpaq", "nude", "xxx",
    "şantaj", "santaj", "blackmail", "irqçi", "irqcilik", "racism", "nazi",
    "təhqir", "tehqi", "söyüş", "soyus", "terror", "intihar", "suicide", "ero", "erotik"
]

def check_content_safety(text, user_id=None):
    if not text:
        return True
    lower_text = text.lower()
    for word in BANNED_KEYWORDS:
        if re.search(r'\b' + re.escape(word) + r'\b', lower_text) or word in lower_text:
            if user_id:
                try:
                    conn = get_db()
                    cur = conn.cursor()
                    cur.execute(
                        "UPDATE users SET is_banned = TRUE, ban_reason = %s WHERE id = %s",
                        (f"18+, təhqir, irqçilik və ya şantaj qaydalarının pozulması ({word})", user_id)
                    )
                    conn.commit()
                    cur.close()
                    conn.close()
                except Exception:
                    pass
            return False
    return True

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"status": "error", "message": "Giriş tələb olunur"}), 401
        try:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT is_banned, ban_reason FROM users WHERE id = %s", (session["user_id"],))
            u = cur.fetchone()
            cur.close()
            conn.close()
            if not u or u["is_banned"]:
                session.clear()
                return jsonify({"status": "banned", "message": f"Hesabınız bloklanıb! Səbəb: {u['ban_reason'] if u else 'Qayda pozuntusu'}"}), 403
        except Exception:
            pass
        return f(*args, **kwargs)
    return decorated

# ==========================================
# AUTH (QEYDİYYAT VƏ GİRİŞ)
# ==========================================
@app.route("/api/auth", methods=["POST"])
def auth():
    try:
        data = request.json or {}
        action = data.get("action")
        username = data.get("username", "").strip()
        password = data.get("password", "").strip()

        if not username or not password:
            return jsonify({"status": "error", "message": "Nik adı və parol boş ola bilməz!"})

        if not check_content_safety(username):
            return jsonify({"status": "error", "message": "Bu nik adı təhlükəsizlik qaydalarına ziddir!"})

        init_db()
        conn = get_db()
        cur = conn.cursor()

        if action == "register":
            cur.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(%s)", (username,))
            if cur.fetchone():
                cur.close()
                conn.close()
                return jsonify({"status": "error", "message": "Bu nik adı artıq istifadə olunub! Başqa ad seçin."})

            hashed_pw = generate_password_hash(password)
            avatar = f"https://api.dicebear.com/7.x/bottts/svg?seed={username}"
            cur.execute(
                "INSERT INTO users (username, password, avatar, won) VALUES (%s, %s, %s, 50) RETURNING id, username, won, avatar, bio",
                (username, hashed_pw, avatar)
            )
            user = cur.fetchone()
            conn.commit()
            session["user_id"] = user["id"]
            cur.close()
            conn.close()
            return jsonify({"status": "ok", "user": user})

        elif action == "login":
            cur.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(%s)", (username,))
            user = cur.fetchone()
            cur.close()
            conn.close()

            if not user or not check_password_hash(user["password"], password):
                return jsonify({"status": "error", "message": "Nik adı və ya parol yanlışdır!"})
            if user["is_banned"]:
                return jsonify({"status": "error", "message": f"HESABINIZ BLOKLANIB! Səbəb: {user['ban_reason']}"})

            session["user_id"] = user["id"]
            return jsonify({"status": "ok", "user": {
                "id": user["id"], "username": user["username"], "won": user["won"],
                "avatar": user["avatar"], "bio": user["bio"]
            }})
        return jsonify({"status": "error", "message": "Yanlış sorğu!"})
    except Exception as e:
        return jsonify({"status": "error", "message": f"Sistem xətası: {str(e)}"})

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"status": "ok"})

@app.route("/api/delete_account", methods=["POST"])
@login_required
def delete_account():
    uid = session["user_id"]
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE id = %s", (uid,))
    conn.commit()
    cur.close()
    conn.close()
    session.clear()
    return jsonify({"status": "ok"})

# ==========================================
# VİDEO LENTİ, AXTARIŞ, YÜKLƏMƏ VƏ ETKİNLİKLƏR
# ==========================================
@app.route("/api/videos", methods=["GET"])
@login_required
def get_videos():
    q = request.args.get("q", "").strip()
    uid = session["user_id"]
    conn = get_db()
    cur = conn.cursor()

    sql = """
        SELECT v.*, u.username, u.avatar,
               COALESCE(vi.is_liked, FALSE) as user_liked,
               COALESCE(vi.is_saved, FALSE) as user_saved,
               EXISTS(SELECT 1 FROM follows WHERE follower_id = %s AND following_id = v.user_id) as is_following
        FROM videos v
        JOIN users u ON v.user_id = u.id
        LEFT JOIN video_interactions vi ON vi.video_id = v.id AND vi.user_id = %s
        WHERE u.is_banned = FALSE
    """
    params = [uid, uid]
    if q:
        sql += " AND (LOWER(v.title) LIKE LOWER(%s) OR LOWER(u.username) LIKE LOWER(%s))"
        params.extend([f"%{q}%", f"%{q}%"])
    sql += " ORDER BY v.created_at DESC"

    cur.execute(sql, tuple(params))
    videos = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "videos": videos})

@app.route("/api/upload_video", methods=["POST"])
@login_required
def upload_video():
    uid = session["user_id"]
    data = request.json or {}
    title = data.get("title", "").strip()
    video_data = data.get("video_data", "")
    allow_comments = bool(data.get("allow_comments", True))
    allow_download = bool(data.get("allow_download", True))

    if not title or not video_data:
        return jsonify({"status": "error", "message": "Başlıq və video mütləqdir!"})

    if not check_content_safety(title, uid):
        session.clear()
        return jsonify({"status": "banned", "message": "18+, təhqir, irqçilik və ya şantaj məzmunu aşkarlandı! Hesabınız həmişəlik bloklandı."})

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO videos (user_id, title, video_data, allow_comments, allow_download) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (uid, title, video_data, allow_comments, allow_download)
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "message": "Video uğurla paylaşıldı!"})

@app.route("/api/video_action", methods=["POST"])
@login_required
def video_action():
    uid = session["user_id"]
    data = request.json or {}
    vid = data.get("video_id")
    action = data.get("action")

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT user_id, title FROM videos WHERE id = %s", (vid,))
    video = cur.fetchone()
    if not video:
        cur.close()
        conn.close()
        return jsonify({"status": "error"})

    cur.execute("SELECT username FROM users WHERE id = %s", (uid,))
    me = cur.fetchone()["username"]

    if action == "watch":
        cur.execute("INSERT INTO watch_history (user_id, video_id) VALUES (%s, %s)", (uid, vid))

    elif action == "like":
        cur.execute("""
            INSERT INTO video_interactions (user_id, video_id, is_liked) VALUES (%s, %s, TRUE)
            ON CONFLICT (user_id, video_id) DO UPDATE SET is_liked = NOT video_interactions.is_liked
            RETURNING is_liked
        """, (uid, vid))
        liked = cur.fetchone()["is_liked"]
        diff = 1 if liked else -1
        cur.execute("UPDATE videos SET likes_count = GREATEST(0, likes_count + %s) WHERE id = %s", (diff, vid))
        if liked and video["user_id"] != uid:
            cur.execute(
                "INSERT INTO notifications (user_id, sender_name, message, target_type, target_id) VALUES (%s, %s, %s, 'video', %s)",
                (video["user_id"], me, f"{me} sizin '{video['title']}' videonuzu bəyəndi ❤️", vid)
            )

    elif action == "save":
        cur.execute("""
            INSERT INTO video_interactions (user_id, video_id, is_saved) VALUES (%s, %s, TRUE)
            ON CONFLICT (user_id, video_id) DO UPDATE SET is_saved = NOT video_interactions.is_saved
        """, (uid, vid))

    elif action == "comment":
        text = data.get("text", "").strip()
        if not check_content_safety(text, uid):
            conn.commit()
            session.clear()
            return jsonify({"status": "banned", "message": "Qadağan olunmuş sözlər səbəbilə hesabınız bloklandı!"})
        if text:
            cur.execute("INSERT INTO comments (user_id, video_id, content) VALUES (%s, %s, %s)", (uid, vid, text))
            if video["user_id"] != uid:
                cur.execute(
                    "INSERT INTO notifications (user_id, sender_name, message, target_type, target_id) VALUES (%s, %s, %s, 'video', %s)",
                    (video["user_id"], me, f"{me} videonuza şərh yazdı: '{text}'", vid)
                )

    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok"})

@app.route("/api/comments/<int:vid>", methods=["GET"])
@login_required
def get_comments(vid):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.*, u.username, u.avatar FROM comments c
        JOIN users u ON c.user_id = u.id
        WHERE c.video_id = %s ORDER BY c.created_at DESC
    """, (vid,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "comments": rows})

@app.route("/api/delete_comment/<int:cid>", methods=["POST"])
@login_required
def delete_comment(cid):
    uid = session["user_id"]
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM comments WHERE id = %s AND user_id = %s", (cid, uid))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok"})

# ==========================================
# OYUNLAR VƏ MAĞAZA
# ==========================================

# =====================================================================
# YENİ OYUN MODULU (15 OYUN) - KÖHNƏ OYUN KODLARININ YERİNƏ QOYULacaq
# =====================================================================

COMMON_STYLE = """
<style>
    body { background-color: #09090b; color: #f4f4f5; font-family: sans-serif; }
</style>
"""

GAMES_CATALOG = [
    {"slug": "soz-ovcusu", "name": "Söz Ovçusu (WOW)", "icon": "🔤", "bg": "linear-gradient(135deg, #ea580c, #9a3412)", "desc": "Sözdə gizlənmiş hərfi tap və bal qazan."},
    {"slug": "zeka-yarisi", "name": "Zəka Yarışı", "icon": "🧠", "bg": "linear-gradient(135deg, #2563eb, #1e3a8a)", "desc": "25 saniyəlik vaxt bitmədən suala düzgün cavab ver."},
    {"slug": "mina-sahesi", "name": "Mina Sahəsi", "icon": "💣", "bg": "linear-gradient(135deg, #dc2626, #7f1d1d)", "desc": "Minalara toxunmadan 5 almaz xanasını aç."},
    {"slug": "gizli-kod", "name": "Gizli Kod (1-100)", "icon": "🔢", "bg": "linear-gradient(135deg, #7c3aed, #4c1d95)", "desc": "6 cəhd ərzində gizli rəqəmi düzgün təxmin et."},
    {"slug": "das-kagiz-qayci", "name": "Daş, Kağız, Qayçı", "icon": "✊", "bg": "linear-gradient(135deg, #059669, #064e3b)", "desc": "Süni intellektə qarşı klassik əl dueli."},
    {"slug": "ildir-riyaziyyat", "name": "İldırım Riyaziyyat", "icon": "⚡", "bg": "linear-gradient(135deg, #d97706, #78350f)", "desc": "15 saniyə içində misalı sürətlə həll et."},
    {"slug": "reng-telesi", "name": "Rəng Tələsi", "icon": "🎨", "bg": "linear-gradient(135deg, #db2777, #831843)", "desc": "Sözün mənasını yox, yazıldığı rəngi 12 saniyəyə tap."},
    {"slug": "qizil-sikke", "name": "Qızıl Sikkə", "icon": "🪙", "bg": "linear-gradient(135deg, #ca8a04, #713f12)", "desc": "Yazı yoxsa Tura? Şansını sına."},
    {"slug": "yaddas-matrisi", "name": "Yaddaş Matrisi", "icon": "🧩", "bg": "linear-gradient(135deg, #0284c7, #0c4a6e)", "desc": "2 saniyəlik yanan 4 xananı yadda saxla və tap."},
    {"slug": "kosmik-refleks", "name": "Kosmik Refleks", "icon": "🚀", "bg": "linear-gradient(135deg, #4f46e5, #1e1b4b)", "desc": "Hədəf yaşıl olan kimi 0.65 saniyədən tez kliklə."},
    {"slug": "qac-qazan", "name": "QAÇ QAZAN", "icon": "🏃", "bg": "linear-gradient(135deg, #f97316, #1d4ed8)", "desc": "WİN_WİD köynəkli qaçışçı ilə manelərdən qaç, 12 qızıl 🪙 yığ!"},
    {"slug": "hedef-vuran", "name": "Hədəf Vuran", "icon": "🎯", "bg": "linear-gradient(135deg, #16a34a, #14532d)", "desc": "16 saniyə ərzində hərəkət edən 7 hədəfi vur."},
    {"slug": "reqem-sirasi", "name": "Rəqəm Sırası", "icon": "🔢", "bg": "linear-gradient(135deg, #9333ea, #3b0764)", "desc": "1-dən 12-yə qədər rəqəmləri ardıcıl və sürətli seç."},
    {"slug": "kasa-qifli", "name": "Kasa Qıfılı", "icon": "🔐", "bg": "linear-gradient(135deg, #b45309, #451a03)", "desc": "5 cəhdə ipuçları ilə 3 rəqəmli kasa kodunu tap."},
    {"slug": "meteor-yagisi", "name": "Meteor Yağışı", "icon": "☄️", "bg": "linear-gradient(135deg, #e11d48, #4c0519)", "desc": "Saniyəsiz sağ qal; hər 15 saniyədə +1 WON qazan!"}
]

OYUN_MENU_TEMPLATE = '''
<!DOCTYPE html>
<html lang="az">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WİN_WİD - Oyunlar Bölməsi</title>
    ''' + COMMON_STYLE + '''
    <style>
        .games-wrapper {
            flex: 1;
            display: flex;
            flex-direction: column;
            align-items: center;
            padding: 15px;
            box-sizing: border-box;
        }
        .top-score-bar {
            width: 100%;
            max-width: 900px;
            background: rgba(24, 24, 27, 0.92);
            border: 1px solid rgba(249, 115, 22, 0.4);
            border-radius: 18px;
            padding: 14px 20px;
            margin-bottom: 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
            box-sizing: border-box;
        }
        .won-pill {
            background: #f97316;
            color: #000;
            padding: 6px 14px;
            border-radius: 12px;
            font-weight: 800;
            font-size: 15px;
        }
        .rules-pill {
            font-size: 13px;
            font-weight: 700;
            color: #d4d4d8;
        }
        .games-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
            gap: 18px;
            width: 100%;
            max-width: 900px;
        }
        .game-card {
            background: rgba(24, 24, 27, 0.92);
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 22px;
            overflow: hidden;
            box-shadow: 0 15px 35px rgba(0,0,0,0.6);
            transition: transform 0.2s, border-color 0.2s;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }
        .game-card:hover {
            transform: translateY(-5px);
            border-color: #f97316;
        }
        .game-cover {
            height: 115px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 52px;
            position: relative;
        }
        .game-number-badge {
            position: absolute;
            top: 10px;
            left: 12px;
            background: rgba(0, 0, 0, 0.65);
            color: #fff;
            font-size: 12px;
            font-weight: 800;
            padding: 4px 10px;
            border-radius: 10px;
            border: 1px solid rgba(255,255,255,0.15);
        }
        .game-body {
            padding: 18px;
            display: flex;
            flex-direction: column;
            gap: 10px;
            text-align: center;
            flex: 1;
            justify-content: space-between;
        }
        .game-title {
            font-size: 18px;
            font-weight: 800;
            color: #f97316;
            margin: 0;
        }
        .game-desc {
            font-size: 13px;
            color: #a1a1aa;
            margin: 0;
            line-height: 1.4;
        }
        .play-btn {
            background: linear-gradient(135deg, #f97316, #ea580c);
            color: white;
            border: none;
            padding: 12px;
            border-radius: 12px;
            font-weight: 700;
            font-size: 14px;
            cursor: pointer;
            text-decoration: none;
            box-shadow: 0 4px 15px rgba(249, 115, 22, 0.35);
            display: block;
            margin-top: 6px;
        }
        .play-btn:hover { opacity: 0.92; }
    </style>
</head>
<body>
    {{ header|safe }}

    <div class="games-wrapper">
        <div class="top-score-bar">
            <div class="won-pill">💰 Balans: {{ user_points }} WON</div>
            <div class="rules-pill">🏆 Qələbə: +3 Bal &nbsp;|&nbsp; 💥 Məğlubiyyət: -1 Bal</div>
        </div>

        <h2 style="color: #f97316; margin: 0 0 22px 0; font-size: 24px; text-align: center;">🎮 WİN_WİD OYUN ARENASI (15 OYUN)</h2>
        
        <div class="games-grid">
            {% for g in games %}
                <div class="game-card">
                    <div class="game-cover" style="background: {{ g.bg }};">
                        <span class="game-number-badge">#{{ loop.index }}</span>
                        <span>{{ g.icon }}</span>
                    </div>
                    <div class="game-body">
                        <div>
                            <h3 class="game-title">{{ g.name }}</h3>
                            <p class="game-desc" style="margin-top:6px;">{{ g.desc }}</p>
                        </div>
                        <a href="/oyun/oyna/{{ g.slug }}" class="play-btn">Oyna 🚀</a>
                    </div>
                </div>
            {% endfor %}
        </div>
    </div>
</body>
</html>
'''

GAME_PLAY_TEMPLATE = '''
<!DOCTYPE html>
<html lang="az">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WİN_WİD - {{ game.name }}</title>
    ''' + COMMON_STYLE + '''
    <style>
        .arena-wrapper {
            flex: 1;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 15px;
            box-sizing: border-box;
        }
        .arena-card {
            background: rgba(24, 24, 27, 0.95);
            border: 1px solid rgba(249, 115, 22, 0.45);
            border-radius: 24px;
            padding: 24px;
            width: 100%;
            max-width: 540px;
            box-shadow: 0 20px 45px rgba(0,0,0,0.8);
            text-align: center;
            box-sizing: border-box;
        }
        .arena-card.wide-panel {
            max-width: 640px;
            padding: 28px;
        }
        .arena-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
            padding-bottom: 12px;
            border-bottom: 1px solid rgba(255,255,255,0.1);
        }
        .bal-badge {
            background: #f97316;
            color: #000;
            font-weight: 800;
            padding: 5px 12px;
            border-radius: 10px;
            font-size: 14px;
        }
        .arena-btn {
            background: linear-gradient(135deg, #f97316, #ea580c);
            color: #fff;
            border: none;
            padding: 13px 20px;
            border-radius: 14px;
            font-weight: 700;
            font-size: 15px;
            cursor: pointer;
            width: 100%;
            margin-top: 10px;
            box-shadow: 0 4px 12px rgba(249, 115, 22, 0.35);
        }
        .arena-btn:disabled { opacity: 0.5; cursor: not-allowed; }
        .arena-input {
            width: 100%;
            padding: 14px;
            background: #09090b;
            border: 1.5px solid #f97316;
            border-radius: 14px;
            color: #fff;
            font-size: 18px;
            text-align: center;
            box-sizing: border-box;
            margin: 12px 0;
        }
        .result-banner {
            display: none;
            margin-top: 16px;
            padding: 14px;
            border-radius: 14px;
            font-weight: 800;
            font-size: 16px;
        }
        .res-win { background: rgba(34, 197, 94, 0.18); border: 1px solid #4ade80; color: #4ade80; }
        .res-lose { background: rgba(239, 68, 68, 0.18); border: 1px solid #f87171; color: #f87171; }
        .mine-grid {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 8px;
            margin: 16px auto;
            max-width: 310px;
        }
        .mine-cell {
            aspect-ratio: 1;
            background: #27272a;
            border: 1px solid rgba(255,255,255,0.15);
            border-radius: 12px;
            font-size: 20px;
            color: #fff;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 800;
        }
        .choice-row {
            display: flex;
            gap: 10px;
            justify-content: center;
            margin: 16px 0;
        }
        .choice-btn {
            flex: 1;
            background: #27272a;
            border: 1.5px solid #f97316;
            color: #fff;
            padding: 16px 10px;
            border-radius: 16px;
            font-size: 16px;
            font-weight: 700;
            cursor: pointer;
        }
        .choice-btn:hover { background: rgba(249, 115, 22, 0.25); }
        #runnerCanvas {
            width: 100%;
            max-width: 360px;
            height: 430px;
            background: #111318;
            border: 2px solid #f97316;
            border-radius: 18px;
            display: block;
            margin: 10px auto;
            touch-action: none;
        }
        #meteorCanvas {
            width: 100%;
            max-width: 460px;
            height: 440px;
            background: #09090b;
            border: 2px solid #f97316;
            border-radius: 18px;
            display: block;
            margin: 10px auto;
            touch-action: none;
        }
        .steer-controls {
            display: flex;
            gap: 12px;
            max-width: 460px;
            margin: 10px auto 0 auto;
        }
        .steer-btn {
            flex: 1;
            padding: 15px;
            border-radius: 14px;
            border: 1.5px solid #f97316;
            background: #27272a;
            color: #fff;
            font-size: 18px;
            font-weight: 800;
            cursor: pointer;
        }
        .steer-btn:active { background: #f97316; color: #000; }
        .back-link {
            display: inline-block;
            margin-top: 18px;
            color: #a1a1aa;
            text-decoration: none;
            font-size: 14px;
            font-weight: 700;
        }
        .back-link:hover { color: #fff; }
    </style>
</head>
<body>
    {{ header|safe }}

    <div class="arena-wrapper">
        <div class="arena-card {% if game.slug == 'meteor-yagisi' %}wide-panel{% endif %}">
            <div class="arena-header">
                <span style="font-size:18px; font-weight:800; color:#f97316;">{{ game.icon }} {{ game.name }}</span>
                <span class="bal-badge">💰 <span id="liveWonDisplay">{{ user_points }}</span> WON</span>
            </div>

            <div id="gameStage"></div>

            <div id="resultBanner" class="result-banner"></div>
            <button id="restartBtn" class="arena-btn" style="display:none; background:#27272a; border:1px solid #f97316;" onclick="initCurrentGame()">🔄 Yenidən Oyna</button>

            <a href="/oyun" class="back-link">← Bütün Oyunlara Qayıt</a>
        </div>
    </div>

    <script>
        const GAME_SLUG = "{{ game.slug }}";
        let roundFinished = false;
        let activeCleanup = null;

        function submitGameOutcome(isWin, customText) {
            if (roundFinished) return;
            roundFinished = true;
            if (typeof activeCleanup === 'function') {
                activeCleanup();
                activeCleanup = null;
            }

            fetch('/api/oyun/netice', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ win: isWin })
            })
            .then(r => r.json())
            .then(data => {
                if (data.success) {
                    document.getElementById('liveWonDisplay').innerText = data.new_points;
                }
                const banner = document.getElementById('resultBanner');
                banner.style.display = 'block';
                banner.className = 'result-banner ' + (isWin ? 'res-win' : 'res-lose');
                banner.innerHTML = isWin
                    ? `🎉 QƏLƏBƏ! (+3 WON)<br><span style="font-size:14px; font-weight:600;">${customText || ''}</span>`
                    : `💥 UDUZDUN! (-1 WON)<br><span style="font-size:14px; font-weight:600;">${customText || ''}</span>`;
                document.getElementById('restartBtn').style.display = 'block';
            });
        }

        function initCurrentGame() {
            if (typeof activeCleanup === 'function') {
                activeCleanup();
                activeCleanup = null;
            }
            roundFinished = false;
            document.getElementById('resultBanner').style.display = 'none';
            document.getElementById('restartBtn').style.display = 'none';
            const stage = document.getElementById('gameStage');
            stage.innerHTML = '';

            if (GAME_SLUG === 'soz-ovcusu') {
                const words = ["AZƏRBAYCAN", "KOMPÜTER", "PROQRAM", "İNFORMASİYA", "QƏLƏBƏ", "KODLAŞMA", "TEXNOLOGİYA", "KAİNAT", "İLDİRIM", "İMPERİYA"];
                const word = words[Math.floor(Math.random() * words.length)];
                const idx = Math.floor(Math.random() * word.length);
                const hidden = word[idx];
                const masked = word.slice(0, idx) + "_" + word.slice(idx + 1);

                stage.innerHTML = `
                    <p style="color:#d4d4d8;">Sözdə çatışmayan 1 hərfi tap:</p>
                    <div style="font-size:30px; font-weight:800; letter-spacing:6px; color:#f97316; background:#09090b; padding:14px; border-radius:14px; margin:14px 0;">${masked}</div>
                    <input type="text" id="wowIn" class="arena-input" maxlength="1" placeholder="Hərf...">
                    <button class="arena-btn" id="wowBtn">Yoxla 🎯</button>
                `;
                document.getElementById('wowBtn').onclick = () => {
                    const val = document.getElementById('wowIn').value.trim().toLocaleUpperCase('az-AZ');
                    if (!val) return;
                    if (val === hidden) submitGameOutcome(true, `Tam söz: ${word}`);
                    else submitGameOutcome(false, `Düzgün hərf '${hidden}' idi (${word})`);
                };
            }
            else if (GAME_SLUG === 'zeka-yarisi') {
                const qs = [
                    {q: "Azərbaycanın paytaxtı haradır?", a: "bakı"},
                    {q: "Günəş sisteminin ən böyük planeti hansıdır?", a: "yupiter"},
                    {q: "Dünyanın ən uzun çayı hansıdır?", a: "nil"},
                    {q: "Suyun kimyəvi formulu nədir?", a: "h2o"},
                    {q: "Şahmat taxtasında neçə xana var?", a: "64"},
                    {q: "Dünyanın ən hündür dağı hansıdır?", a: "everest"},
                    {q: "Futbolda bir komandada meydanda neçə oyunçu olur?", a: "11"},
                    {q: "Azərbaycan Xalq Cümhuriyyəti neçənci ildə qurulub?", a: "1918"}
                ];
                const item = qs[Math.floor(Math.random() * qs.length)];
                let sec = 25;
                stage.innerHTML = `
                    <div id="qTimer" style="font-size:22px; font-weight:800; color:#ef4444; margin-bottom:10px;">⏱️ ${sec} san</div>
                    <p style="font-size:18px; font-weight:700; color:#fff;">${item.q}</p>
                    <input type="text" id="qIn" class="arena-input" placeholder="Cavabınız...">
                    <button class="arena-btn" id="qBtn">Cavabı Təsdiqlə</button>
                `;
                const iv = setInterval(() => {
                    if (roundFinished) { clearInterval(iv); return; }
                    sec--;
                    document.getElementById('qTimer').innerText = `⏱️ ${sec} san`;
                    if (sec <= 0) {
                        clearInterval(iv);
                        submitGameOutcome(false, `Vaxt bitdi! Cavab: ${item.a}`);
                    }
                }, 1000);
                activeCleanup = () => clearInterval(iv);
                document.getElementById('qBtn').onclick = () => {
                    clearInterval(iv);
                    const val = document.getElementById('qIn').value.trim().toLowerCase();
                    if (!val) return;
                    if (val === item.a) submitGameOutcome(true, `Düzgün cavab: ${item.a}`);
                    else submitGameOutcome(false, `Səhv! Düzgün cavab: ${item.a}`);
                };
            }
            else if (GAME_SLUG === 'mina-sahesi') {
                const total = 25;
                let mines = new Set();
                while (mines.size < 5) mines.add(Math.floor(Math.random() * total));
                let safeOpened = 0;

                stage.innerHTML = `<p style="color:#d4d4d8; margin:0;">25 xanadan 5-i minadır! <b>5 təhlükəsiz xana</b> aç və qazan (<span id="safeCnt">0</span>/5)</p><div class="mine-grid" id="mineGrid"></div>`;
                const grid = document.getElementById('mineGrid');
                for (let i = 0; i < total; i++) {
                    const cell = document.createElement('button');
                    cell.className = 'mine-cell';
                    cell.innerText = '❓';
                    cell.onclick = () => {
                        if (roundFinished || cell.dataset.opened) return;
                        cell.dataset.opened = "1";
                        if (mines.has(i)) {
                            cell.style.background = '#dc2626';
                            cell.innerText = '💣';
                            submitGameOutcome(false, "Minaya düşdün!");
                        } else {
                            cell.style.background = '#16a34a';
                            cell.innerText = '💎';
                            safeOpened++;
                            document.getElementById('safeCnt').innerText = safeOpened;
                            if (safeOpened >= 5) {
                                submitGameOutcome(true, "5 almaz tapdın və minalardan yayındın!");
                            }
                        }
                    };
                    grid.appendChild(cell);
                }
            }
            else if (GAME_SLUG === 'gizli-kod') {
                const secret = Math.floor(Math.random() * 100) + 1;
                let tries = 6;
                stage.innerHTML = `
                    <p style="color:#d4d4d8;">1 ilə 100 arasında gizli rəqəmi <b>6 cəhdə</b> tap!</p>
                    <p id="hintTxt" style="color:#fb923c; font-weight:700;">Qalan cəhd: ${tries}</p>
                    <input type="number" id="numIn" class="arena-input" min="1" max="100" placeholder="1 - 100">
                    <button class="arena-btn" id="numBtn">Təxmin Et 🔢</button>
                `;
                document.getElementById('numBtn').onclick = () => {
                    const g = parseInt(document.getElementById('numIn').value);
                    if (isNaN(g)) return;
                    tries--;
                    if (g === secret) {
                        submitGameOutcome(true, `Gizli rəqəm ${secret} idi!`);
                    } else if (tries <= 0) {
                        submitGameOutcome(false, `Cəhdlər bitdi! Gizli rəqəm ${secret} idi.`);
                    } else {
                        const dir = g < secret ? "⬆️ Daha BÖYÜK rəqəm yaz!" : "⬇️ Daha KİÇİK rəqəm yaz!";
                        document.getElementById('hintTxt').innerText = `${dir} (Qalan cəhd: ${tries})`;
                        document.getElementById('numIn').value = '';
                    }
                };
            }
            else if (GAME_SLUG === 'das-kagiz-qayci') {
                const opts = [
                    {id: 'das', label: '✊ Daş'},
                    {id: 'kagiz', label: '✋ Kağız'},
                    {id: 'qayci', label: '✌️ Qayçı'}
                ];
                stage.innerHTML = `<p style="color:#d4d4d8;">Həmləni seç və rəqibi məğlub et:</p><div class="choice-row" id="rpsRow"></div>`;
                const row = document.getElementById('rpsRow');
                opts.forEach(o => {
                    const b = document.createElement('button');
                    b.className = 'choice-btn';
                    b.innerText = o.label;
                    b.onclick = () => {
                        const bot = opts[Math.floor(Math.random() * 3)];
                        if (o.id === bot.id) {
                            alert(`Heç-heçə! İkiniz də ${bot.label} seçdiniz. Yenidən seç!`);
                            return;
                        }
                        const win = (o.id === 'das' && bot.id === 'qayci') ||
                                    (o.id === 'kagiz' && bot.id === 'das') ||
                                    (o.id === 'qayci' && bot.id === 'kagiz');
                        submitGameOutcome(win, `Sən: ${o.label} | Rəqib: ${bot.label}`);
                    };
                    row.appendChild(b);
                });
            }
            else if (GAME_SLUG === 'ildir-riyaziyyat') {
                const a = Math.floor(Math.random() * 25) + 10;
                const b = Math.floor(Math.random() * 20) + 5;
                const c = Math.floor(Math.random() * 10) + 2;
                const ans = (a + b) - c;
                let sec = 15;
                stage.innerHTML = `
                    <div id="mTimer" style="font-size:22px; font-weight:800; color:#ef4444;">⏱️ ${sec} san</div>
                    <div style="font-size:32px; font-weight:800; color:#f97316; margin:16px 0;">(${a} + ${b}) - ${c} = ?</div>
                    <input type="number" id="mIn" class="arena-input" placeholder="Cavab...">
                    <button class="arena-btn" id="mBtn">Hesabla ⚡</button>
                `;
                const iv = setInterval(() => {
                    if (roundFinished) { clearInterval(iv); return; }
                    sec--;
                    document.getElementById('mTimer').innerText = `⏱️ ${sec} san`;
                    if (sec <= 0) {
                        clearInterval(iv);
                        submitGameOutcome(false, `Vaxt bitdi! Cavab: ${ans}`);
                    }
                }, 1000);
                activeCleanup = () => clearInterval(iv);
                document.getElementById('mBtn').onclick = () => {
                    clearInterval(iv);
                    const val = parseInt(document.getElementById('mIn').value);
                    if (val === ans) submitGameOutcome(true, `Düzgün cavab: ${ans}`);
                    else submitGameOutcome(false, `Səhv! Düzgün cavab: ${ans}`);
                };
            }
            else if (GAME_SLUG === 'reng-telesi') {
                const colors = [
                    {name: "QIRMIZI", hex: "#ef4444"},
                    {name: "YAŞIL", hex: "#22c55e"},
                    {name: "GÖY", hex: "#3b82f6"},
                    {name: "SARI", hex: "#eab308"}
                ];
                const wordObj = colors[Math.floor(Math.random() * colors.length)];
                const inkObj = colors[Math.floor(Math.random() * colors.length)];
                let sec = 12;

                stage.innerHTML = `
                    <div id="cTimer" style="font-size:20px; font-weight:800; color:#ef4444;">⏱️ ${sec} san</div>
                    <p style="color:#d4d4d8; font-size:14px;">Sözün mənasını yox, <b>HANSİ RƏNGDƏ YAZILDIĞINI</b> seç!</p>
                    <div style="font-size:38px; font-weight:900; color:${inkObj.hex}; margin:16px 0;">${wordObj.name}</div>
                    <div class="choice-row" id="cRow" style="flex-wrap:wrap;"></div>
                `;
                const iv = setInterval(() => {
                    if (roundFinished) { clearInterval(iv); return; }
                    sec--;
                    document.getElementById('cTimer').innerText = `⏱️ ${sec} san`;
                    if (sec <= 0) {
                        clearInterval(iv);
                        submitGameOutcome(false, `Vaxt bitdi! Rəng ${inkObj.name} idi.`);
                    }
                }, 1000);
                activeCleanup = () => clearInterval(iv);
                const row = document.getElementById('cRow');
                colors.forEach(c => {
                    const b = document.createElement('button');
                    b.className = 'choice-btn';
                    b.style.minWidth = '42%';
                    b.innerText = c.name;
                    b.onclick = () => {
                        clearInterval(iv);
                        if (c.name === inkObj.name) submitGameOutcome(true, `Əla diqqət! Rəng ${inkObj.name} idi.`);
                        else submitGameOutcome(false, `Tələyə düşdün! Yazı ${inkObj.name} rəngdə idi.`);
                    };
                    row.appendChild(b);
                });
            }
            else if (GAME_SLUG === 'qizil-sikke') {
                stage.innerHTML = `
                    <div style="font-size:64px; margin:12px 0;">🪙</div>
                    <p style="color:#d4d4d8;">Qızıl sikkə havaya atılır! Hansı üzü düşəcək?</p>
                    <div class="choice-row">
                        <button class="choice-btn" id="coinYazi">👑 YAZI</button>
                        <button class="choice-btn" id="coinTura">🦅 TURA</button>
                    </div>
                `;
                const flip = (pick) => {
                    const res = Math.random() < 0.5 ? 'YAZI' : 'TURA';
                    submitGameOutcome(pick === res, `Sikkə ${res} düşdü!`);
                };
                document.getElementById('coinYazi').onclick = () => flip('YAZI');
                document.getElementById('coinTura').onclick = () => flip('TURA');
            }
            else if (GAME_SLUG === 'yaddas-matrisi') {
                const total = 16;
                let targets = new Set();
                while (targets.size < 4) targets.add(Math.floor(Math.random() * total));
                let found = 0;
                let canClick = false;

                stage.innerHTML = `<p id="memInfo" style="color:#fb923c; font-weight:700;">Yanan 4 yaşıl xananı yadda saxla! (2 saniyə)</p><div class="mine-grid" style="grid-template-columns: repeat(4, 1fr); max-width:260px;" id="memGrid"></div>`;
                const grid = document.getElementById('memGrid');
                const cells = [];

                for (let i = 0; i < total; i++) {
                    const c = document.createElement('button');
                    c.className = 'mine-cell';
                    c.style.background = targets.has(i) ? '#22c55e' : '#27272a';
                    c.onclick = () => {
                        if (!canClick || roundFinished || c.dataset.done) return;
                        c.dataset.done = "1";
                        if (targets.has(i)) {
                            c.style.background = '#22c55e';
                            c.innerText = '✓';
                            found++;
                            if (found === 4) submitGameOutcome(true, "Bütün xanaları dəqiq yadda saxladın!");
                        } else {
                            c.style.background = '#dc2626';
                            c.innerText = '✕';
                            submitGameOutcome(false, "Yanlış xanaya basdın!");
                        }
                    };
                    grid.appendChild(c);
                    cells.push(c);
                }

                const tm = setTimeout(() => {
                    cells.forEach(c => c.style.background = '#27272a');
                    canClick = true;
                    const info = document.getElementById('memInfo');
                    if (info) info.innerText = "İndi həmin 4 xananı tap!";
                }, 2000);
                activeCleanup = () => clearTimeout(tm);
            }
            else if (GAME_SLUG === 'kosmik-refleks') {
                stage.innerHTML = `
                    <p style="color:#d4d4d8;">Qırmızı hədəf <b>YAŞILA</b> çevrilən kimi <b>0.65 saniyədən tez</b> bas!</p>
                    <button id="reflexPad" style="width:100%; height:150px; border-radius:20px; border:none; background:#dc2626; color:#fff; font-size:22px; font-weight:800; cursor:pointer; margin:12px 0;">GÖZLƏ...</button>
                `;
                const pad = document.getElementById('reflexPad');
                let readyTime = 0;
                const delay = Math.floor(Math.random() * 2500) + 1500;

                const t = setTimeout(() => {
                    if (roundFinished) return;
                    pad.style.background = '#16a34a';
                    pad.innerText = 'İNDİ BAS! ⚡';
                    readyTime = performance.now();
                }, delay);
                activeCleanup = () => clearTimeout(t);

                pad.onclick = () => {
                    if (roundFinished) return;
                    if (!readyTime) {
                        clearTimeout(t);
                        submitGameOutcome(false, "Çox tez basdın! Yaşıl olmasını gözləməli idin.");
                    } else {
                        const diff = Math.round(performance.now() - readyTime);
                        if (diff <= 650) submitGameOutcome(true, `Reaksiya sürətin: ${diff} ms (Əla!)`);
                        else submitGameOutcome(false, `Gecikdin! Sürətin: ${diff} ms (Limit: 650 ms)`);
                    }
                };
            }
            else if (GAME_SLUG === 'qac-qazan') {
                const targetCoins = 12;
                stage.innerHTML = `
                    <div style="display:flex; justify-content:space-between; font-size:14px; font-weight:800; color:#fbbf24; margin-bottom:6px;">
                        <span>🪙 Qızıl: <span id="runCoins">0</span> / ${targetCoins}</span>
                        <span id="shieldStatus" style="color:#38bdf8;">🛡️ Qalxan: Yoxdur</span>
                    </div>
                    <canvas id="runnerCanvas" width="360" height="430"></canvas>
                    <div class="steer-controls">
                        <button type="button" class="steer-btn" id="btnLeft">⬅️ SOLA</button>
                        <button type="button" class="steer-btn" id="btnRight">SAĞA ➡️</button>
                    </div>
                `;

                const canvas = document.getElementById('runnerCanvas');
                const ctx = canvas.getContext('2d');
                const lanes = [60, 180, 300];
                let lane = 1;
                let playerX = lanes[lane];
                const playerY = 345;
                let coinsCollected = 0;
                let hasShield = false;
                let speed = 4.2;
                let frame = 0;
                let stripeOffset = 0;
                let items = [];

                function moveLane(delta) {
                    if (roundFinished) return;
                    lane = Math.max(0, Math.min(2, lane + delta));
                }

                function onKey(e) {
                    if (e.key === 'ArrowLeft' || e.key.toLowerCase() === 'a') moveLane(-1);
                    if (e.key === 'ArrowRight' || e.key.toLowerCase() === 'd') moveLane(1);
                }
                window.addEventListener('keydown', onKey);
                document.getElementById('btnLeft').onclick = () => moveLane(-1);
                document.getElementById('btnRight').onclick = () => moveLane(1);

                let touchStartX = 0;
                canvas.addEventListener('touchstart', e => { touchStartX = e.touches[0].clientX; });
                canvas.addEventListener('touchend', e => {
                    const diff = e.changedTouches[0].clientX - touchStartX;
                    if (diff < -25) moveLane(-1);
                    if (diff > 25) moveLane(1);
                });

                function drawRoad() {
                    ctx.fillStyle = '#18181b';
                    ctx.fillRect(0, 0, canvas.width, canvas.height);

                    ctx.fillStyle = '#ea580c';
                    ctx.fillRect(0, 0, 10, canvas.height);
                    ctx.fillRect(canvas.width - 10, 0, 10, canvas.height);

                    stripeOffset = (stripeOffset + speed) % 40;
                    ctx.strokeStyle = 'rgba(255,255,255,0.28)';
                    ctx.lineWidth = 3;
                    ctx.setLineDash([20, 20]);
                    ctx.lineDashOffset = -stripeOffset;
                    [120, 240].forEach(x => {
                        ctx.beginPath();
                        ctx.moveTo(x, 0);
                        ctx.lineTo(x, canvas.height);
                        ctx.stroke();
                    });
                    ctx.setLineDash([]);
                }

                function drawRunner(x, y, step) {
                    const legSwing = Math.sin(step * 0.35) * 8;

                    ctx.fillStyle = 'rgba(0,0,0,0.45)';
                    ctx.beginPath();
                    ctx.ellipse(x, y + 34, 18, 6, 0, 0, Math.PI * 2);
                    ctx.fill();

                    if (hasShield) {
                        ctx.strokeStyle = '#38bdf8';
                        ctx.lineWidth = 3;
                        ctx.beginPath();
                        ctx.arc(x, y, 34, 0, Math.PI * 2);
                        ctx.stroke();
                    }

                    ctx.strokeStyle = '#09090b';
                    ctx.lineWidth = 8;
                    ctx.lineCap = 'round';
                    ctx.beginPath();
                    ctx.moveTo(x - 7, y + 10);
                    ctx.lineTo(x - 7 + legSwing, y + 30);
                    ctx.moveTo(x + 7, y + 10);
                    ctx.lineTo(x + 7 - legSwing, y + 30);
                    ctx.stroke();

                    ctx.fillStyle = '#2563eb';
                    ctx.beginPath();
                    ctx.roundRect(x - 16, y - 16, 32, 28, 7);
                    ctx.fill();

                    ctx.fillStyle = '#1d4ed8';
                    ctx.fillRect(x - 23, y - 14, 8, 12);
                    ctx.fillRect(x + 15, y - 14, 8, 12);

                    ctx.fillStyle = '#f97316';
                    ctx.beginPath();
                    ctx.arc(x, y - 7, 6.5, 0, Math.PI * 2);
                    ctx.fill();
                    ctx.fillStyle = '#ffffff';
                    ctx.font = 'bold 7px sans-serif';
                    ctx.textAlign = 'center';
                    ctx.fillText('W', x, y - 4.5);

                    ctx.fillStyle = '#ffffff';
                    ctx.font = '900 7px sans-serif';
                    ctx.fillText('WİN_WİD', x, y + 6);

                    ctx.fillStyle = '#eab308';
                    ctx.beginPath();
                    ctx.arc(x, y - 26, 11, 0, Math.PI * 2);
                    ctx.fill();
                }

                function spawnWave() {
                    const obsLane = Math.floor(Math.random() * 3);
                    items.push({ lane: obsLane, y: -25, type: 'obstacle', icon: '🚧' });

                    const freeLanes = [0, 1, 2].filter(l => l !== obsLane);
                    const coinLane = freeLanes[Math.floor(Math.random() * freeLanes.length)];
                    items.push({ lane: coinLane, y: -25, type: 'coin', icon: '🪙' });

                    if (frame % 320 === 0 && freeLanes.length > 1) {
                        const shLane = freeLanes.find(l => l !== coinLane);
                        if (shLane !== undefined) {
                            items.push({ lane: shLane, y: -65, type: 'shield', icon: '🛡️' });
                        }
                    }
                }

                let animId = null;
                function loop() {
                    if (roundFinished) return;
                    frame++;
                    speed = Math.min(8.5, 4.2 + frame * 0.002);

                    const targetX = lanes[lane];
                    playerX += (targetX - playerX) * 0.25;

                    if (frame % 52 === 1) spawnWave();

                    drawRoad();

                    for (let i = items.length - 1; i >= 0; i--) {
                        const it = items[i];
                        it.y += speed;
                        const ix = lanes[it.lane];

                        ctx.font = '28px sans-serif';
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';
                        ctx.fillText(it.icon, ix, it.y);

                        if (Math.abs(it.y - playerY) < 28 && Math.abs(ix - playerX) < 26) {
                            if (it.type === 'coin') {
                                coinsCollected++;
                                document.getElementById('runCoins').innerText = coinsCollected;
                                items.splice(i, 1);
                                if (coinsCollected >= targetCoins) {
                                    submitGameOutcome(true, `${targetCoins} qızıl toplayaraq qalib gəldin!`);
                                    return;
                                }
                            } else if (it.type === 'shield') {
                                hasShield = true;
                                document.getElementById('shieldStatus').innerText = '🛡️ Qalxan: AKTİV';
                                items.splice(i, 1);
                            } else if (it.type === 'obstacle') {
                                items.splice(i, 1);
                                if (hasShield) {
                                    hasShield = false;
                                    document.getElementById('shieldStatus').innerText = '🛡️ Qalxan: İstifadə olundu';
                                } else {
                                    drawRunner(playerX, playerY, frame);
                                    submitGameOutcome(false, `Maniyəyə dəydin! Toplanan qızıl: ${coinsCollected}/${targetCoins}`);
                                    return;
                                }
                            }
                        } else if (it.y > canvas.height + 30) {
                            items.splice(i, 1);
                        }
                    }

                    drawRunner(playerX, playerY, frame);
                    animId = requestAnimationFrame(loop);
                }

                activeCleanup = () => {
                    window.removeEventListener('keydown', onKey);
                    if (animId) cancelAnimationFrame(animId);
                };
                animId = requestAnimationFrame(loop);
            }
            else if (GAME_SLUG === 'hedef-vuran') {
                let hits = 0;
                const goal = 7;
                let sec = 16;
                stage.innerHTML = `
                    <div style="display:flex; justify-content:space-between; font-weight:800; margin-bottom:8px;">
                        <span style="color:#4ade80;">🎯 Vurulan: <span id="hitCnt">0</span>/${goal}</span>
                        <span id="tSec" style="color:#ef4444;">⏱️ ${sec} san</span>
                    </div>
                    <div id="shootBox" style="position:relative; width:100%; height:240px; background:#09090b; border:1.5px solid #f97316; border-radius:16px; overflow:hidden;"></div>
                `;
                const box = document.getElementById('shootBox');
                const target = document.createElement('button');
                target.innerText = '🎯';
                target.style.cssText = 'position:absolute; width:46px; height:46px; border-radius:50%; border:none; background:#f97316; font-size:24px; cursor:pointer; transition:all 0.15s;';
                box.appendChild(target);

                function moveTarget() {
                    const maxX = box.clientWidth - 52;
                    const maxY = box.clientHeight - 52;
                    target.style.left = Math.max(4, Math.floor(Math.random() * maxX)) + 'px';
                    target.style.top = Math.max(4, Math.floor(Math.random() * maxY)) + 'px';
                }
                moveTarget();

                target.onclick = () => {
                    if (roundFinished) return;
                    hits++;
                    document.getElementById('hitCnt').innerText = hits;
                    if (hits >= goal) {
                        submitGameOutcome(true, `${goal} hədəfi vaxtında vurdun!`);
                    } else {
                        moveTarget();
                    }
                };

                const hopIv = setInterval(() => { if (!roundFinished) moveTarget(); }, 1100);
                const secIv = setInterval(() => {
                    if (roundFinished) return;
                    sec--;
                    document.getElementById('tSec').innerText = `⏱️ ${sec} san`;
                    if (sec <= 0) {
                        submitGameOutcome(false, `Vaxt bitdi! ${hits}/${goal} hədəf vuruldu.`);
                    }
                }, 1000);
                activeCleanup = () => { clearInterval(hopIv); clearInterval(secIv); };
            }
            else if (GAME_SLUG === 'reqem-sirasi') {
                let nextNum = 1;
                let sec = 18;
                const nums = Array.from({length: 12}, (_, i) => i + 1).sort(() => Math.random() - 0.5);

                stage.innerHTML = `
                    <div style="display:flex; justify-content:space-between; font-weight:800; margin-bottom:8px;">
                        <span style="color:#fb923c;">Növbəti rəqəm: <span id="nextNumLbl">1</span></span>
                        <span id="seqSec" style="color:#ef4444;">⏱️ ${sec} san</span>
                    </div>
                    <div class="mine-grid" style="grid-template-columns: repeat(4, 1fr); max-width:290px;" id="seqGrid"></div>
                `;
                const grid = document.getElementById('seqGrid');
                nums.forEach(n => {
                    const b = document.createElement('button');
                    b.className = 'mine-cell';
                    b.innerText = n;
                    b.onclick = () => {
                        if (roundFinished || b.disabled) return;
                        if (n === nextNum) {
                            b.disabled = true;
                            b.style.background = '#16a34a';
                            nextNum++;
                            if (nextNum > 12) {
                                submitGameOutcome(true, "1-dən 12-yə qədər ardıcıllığı tamamladın!");
                            } else {
                                document.getElementById('nextNumLbl').innerText = nextNum;
                            }
                        } else {
                            b.style.background = '#dc2626';
                            submitGameOutcome(false, `Səhv sıra! ${nextNum} rəqəminə basmalı idin.`);
                        }
                    };
                    grid.appendChild(b);
                });

                const iv = setInterval(() => {
                    if (roundFinished) return;
                    sec--;
                    document.getElementById('seqSec').innerText = `⏱️ ${sec} san`;
                    if (sec <= 0) submitGameOutcome(false, `Vaxt bitdi! ${nextNum - 1}/12 rəqəm tapıldı.`);
                }, 1000);
                activeCleanup = () => clearInterval(iv);
            }
            else if (GAME_SLUG === 'kasa-qifli') {
                const code = [
                    Math.floor(Math.random() * 9) + 1,
                    Math.floor(Math.random() * 9) + 1,
                    Math.floor(Math.random() * 9) + 1
                ];
                let attempts = 5;
                stage.innerHTML = `
                    <p style="color:#d4d4d8; font-size:14px;">3 rəqəmli gizli kodu <b>5 cəhdə</b> tap (rəqəmlər 1-9 arasıdır).</p>
                    <p id="lockTries" style="color:#fb923c; font-weight:800;">Qalan cəhd: ${attempts}</p>
                    <input type="text" id="lockIn" class="arena-input" maxlength="3" placeholder="Məs: 372">
                    <button class="arena-btn" id="lockBtn">Qıfılı Yoxla 🔐</button>
                    <div id="lockLogs" style="margin-top:12px; font-size:13px; text-align:left; color:#d4d4d8;"></div>
                `;
                document.getElementById('lockBtn').onclick = () => {
                    const raw = document.getElementById('lockIn').value.trim();
                    if (!/^[1-9]{3}$/.test(raw)) {
                        alert("1-9 arası 3 rəqəm daxil et (məs: 482)");
                        return;
                    }
                    const guess = raw.split('').map(Number);
                    attempts--;

                    let exact = 0;
                    for (let i = 0; i < 3; i++) {
                        if (guess[i] === code[i]) exact++;
                    }

                    if (exact === 3) {
                        submitGameOutcome(true, `Kasa açıldı! Kod: ${code.join('')}`);
                        return;
                    }

                    let clues = [];
                    for (let i = 0; i < 3; i++) {
                        if (guess[i] === code[i]) clues.push(`${guess[i]}: ✅ Düz yerdədir`);
                        else if (code.includes(guess[i])) clues.push(`${guess[i]}: 🟡 Kodda var, yeri səhvdir`);
                        else clues.push(`${guess[i]}: ❌ Kodda yoxdur`);
                    }

                    document.getElementById('lockLogs').innerHTML += `<div style="padding:6px; background:#09090b; border-radius:8px; margin-bottom:6px;"><b>${raw}</b> → ${clues.join(' | ')}</div>`;
                    document.getElementById('lockIn').value = '';

                    if (attempts <= 0) {
                        submitGameOutcome(false, `Cəhdlər bitdi! Gizli kod: ${code.join('')}`);
                    } else {
                        document.getElementById('lockTries').innerText = `Qalan cəhd: ${attempts}`;
                    }
                };
            }
            else if (GAME_SLUG === 'meteor-yagisi') {
                let survivedSec = 0;
                let earnedWon = 0;
                let gameOver = false;

                stage.innerHTML = `
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; font-size:15px; font-weight:800; margin-bottom:8px;">
                        <span style="color:#38bdf8;">⏱️ Vaxt: <span id="metSec">0</span> san</span>
                        <span style="color:#fbbf24;">🪙 Qazanılan: +<span id="metWon">0</span> WON (hər 15 san = +1 WON)</span>
                    </div>
                    <canvas id="meteorCanvas" width="420" height="440"></canvas>
                    <div class="steer-controls">
                        <button type="button" class="steer-btn" id="mLeft">⬅️ SOLA</button>
                        <button type="button" class="steer-btn" id="mRight">SAĞA ➡️</button>
                    </div>
                `;

                const canvas = document.getElementById('meteorCanvas');
                const ctx = canvas.getContext('2d');
                let px = canvas.width / 2;
                const py = canvas.height - 42;
                let dir = 0;
                let meteors = [];
                let f = 0;

                function awardOneWon() {
                    fetch('/api/oyun/netice', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ delta: 1 })
                    })
                    .then(r => r.json())
                    .then(data => {
                        if (data.success) {
                            document.getElementById('liveWonDisplay').innerText = data.new_points;
                        }
                    });
                }

                const setDir = d => dir = d;
                document.getElementById('mLeft').onmousedown = () => setDir(-1);
                document.getElementById('mLeft').onmouseup = () => setDir(0);
                document.getElementById('mLeft').ontouchstart = e => { e.preventDefault(); setDir(-1); };
                document.getElementById('mLeft').ontouchend = () => setDir(0);

                document.getElementById('mRight').onmousedown = () => setDir(1);
                document.getElementById('mRight').onmouseup = () => setDir(0);
                document.getElementById('mRight').ontouchstart = e => { e.preventDefault(); setDir(1); };
                document.getElementById('mRight').ontouchend = () => setDir(0);

                const onK = e => {
                    if (e.key === 'ArrowLeft' || e.key.toLowerCase() === 'a') setDir(-1);
                    if (e.key === 'ArrowRight' || e.key.toLowerCase() === 'd') setDir(1);
                };
                const onKup = () => setDir(0);
                window.addEventListener('keydown', onK);
                window.addEventListener('keyup', onKup);

                const secIv = setInterval(() => {
                    if (roundFinished || gameOver) return;
                    survivedSec++;
                    const secEl = document.getElementById('metSec');
                    if (secEl) secEl.innerText = survivedSec;

                    if (survivedSec % 15 === 0) {
                        earnedWon++;
                        const wonEl = document.getElementById('metWon');
                        if (wonEl) wonEl.innerText = earnedWon;
                        awardOneWon();
                    }
                }, 1000);

                let raf = null;
                function mLoop() {
                    if (roundFinished || gameOver) return;
                    f++;
                    px = Math.max(26, Math.min(canvas.width - 26, px + dir * 6));

                    const spawnRate = Math.max(11, 22 - Math.floor(survivedSec / 12));
                    if (f % spawnRate === 0) {
                        meteors.push({
                            x: Math.random() * (canvas.width - 40) + 20,
                            y: -22,
                            spd: 3.4 + Math.min(4.5, survivedSec * 0.06) + Math.random() * 1.8
                        });
                    }

                    ctx.fillStyle = '#09090b';
                    ctx.fillRect(0, 0, canvas.width, canvas.height);

                    ctx.font = '32px sans-serif';
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'middle';
                    ctx.fillText('🚀', px, py);

                    for (let i = meteors.length - 1; i >= 0; i--) {
                        const m = meteors[i];
                        m.y += m.spd;
                        ctx.font = '28px sans-serif';
                        ctx.fillText('☄️', m.x, m.y);

                        if (Math.hypot(m.x - px, m.y - py) < 28) {
                            gameOver = true;
                            submitGameOutcome(false, `Meteor raketinə dəydi! Sağ qalma: ${survivedSec} san | Qazanılan: +${earnedWon} WON`);
                            return;
                        }
                        if (m.y > canvas.height + 25) meteors.splice(i, 1);
                    }
                    raf = requestAnimationFrame(mLoop);
                }

                activeCleanup = () => {
                    clearInterval(secIv);
                    window.removeEventListener('keydown', onK);
                    window.removeEventListener('keyup', onKup);
                    if (raf) cancelAnimationFrame(raf);
                };
                raf = requestAnimationFrame(mLoop);
            }
        }

        initCurrentGame();
    </script>
</body>
</html>
'''

@app.route('/oyun')
def oyun():
    if 'user' not in session:
        return redirect(url_for('index'))
    current_user = session['user']
    has_unread_notifs = False
    user_points = 0
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM notifications WHERE username = %s AND is_read = 0", (current_user,))
        has_unread_notifs = cursor.fetchone() is not None
        cursor.execute("SELECT points FROM users WHERE nickname = %s", (current_user,))
        res = cursor.fetchone()
        user_points = res[0] if res and res[0] is not None else 0
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Oyun route DB error: {e}")

    header_html = get_header_template(has_unread_notifs)
    return render_template_string(OYUN_MENU_TEMPLATE, header=header_html, games=GAMES_CATALOG, user_points=user_points)

@app.route('/oyun/oyna/<slug>')
def oyun_oyna(slug):
    if 'user' not in session:
        return redirect(url_for('index'))
    game = next((g for g in GAMES_CATALOG if g['slug'] == slug), None)
    if not game:
        return redirect(url_for('oyun'))

    current_user = session['user']
    has_unread_notifs = False
    user_points = 0
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM notifications WHERE username = %s AND is_read = 0", (current_user,))
        has_unread_notifs = cursor.fetchone() is not None
        cursor.execute("SELECT points FROM users WHERE nickname = %s", (current_user,))
        res = cursor.fetchone()
        user_points = res[0] if res and res[0] is not None else 0
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Oyun oyna DB error: {e}")

    header_html = get_header_template(has_unread_notifs)
    return render_template_string(GAME_PLAY_TEMPLATE, header=header_html, game=game, user_points=user_points)

@app.route('/api/oyun/netice', methods=['POST'])
def api_oyun_netice():
    if 'user_id' not in session and 'user' not in session:
        return jsonify({'success': False, 'error': 'Giriş edilməyib'}), 401

    uid = session.get('user_id')
    data = request.get_json(silent=True) or {}

    conn = get_db()
    cur = conn.cursor()
    
    # Köhnə bazada istifadəçinin xallarını 'won' sütunundan oxuyuruq
    if uid:
        cur.execute("SELECT won FROM users WHERE id = %s", (uid,))
    else:
        current_user = session.get('user')
        cur.execute("SELECT won FROM users WHERE nickname = %s", (current_user,))
        
    row = cur.fetchone()
    current_points = (row[0] if row and row[0] is not None else 0)

    if 'delta' in data:
        delta = int(data.get('delta', 0))
        new_points = max(0, current_points + delta)
    else:
        is_win = bool(data.get('win'))
        if is_win:
            new_points = current_points + 3
        else:
            new_points = max(0, current_points - 1)

    # Yenilənmiş balı birbaşa 'won' sütununa yazırıq
    if uid:
        cur.execute("UPDATE users SET won = %s WHERE id = %s", (new_points, uid))
    else:
        current_user = session.get('user')
        cur.execute("UPDATE users SET won = %s WHERE nickname = %s", (new_points, current_user))
        
    conn.commit()
    cur.close()
    conn.close()

    return jsonify({'success': True, 'new_points': new_points})

@app.route("/api/buy_item", methods=["POST"])
@login_required
def buy_item():
    uid = session["user_id"]
    data = request.json or {}
    item_name = data.get("name")
    price = int(data.get("price", 0))

    if price > 300 or price <= 0:
        return jsonify({"status": "error", "message": "Yanlış qiymət!"})

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT won FROM users WHERE id = %s", (uid,))
    current_won = cur.fetchone()["won"]

    if current_won < price:
        cur.close()
        conn.close()
        return jsonify({"status": "error", "message": "Kifayət qədər Won balansınız yoxdur!"})

    cur.execute("UPDATE users SET won = won - %s WHERE id = %s RETURNING won", (price, uid))
    new_won = cur.fetchone()["won"]
    cur.execute("INSERT INTO user_inventory (user_id, item_name) VALUES (%s, %s)", (uid, item_name))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "won": new_won, "message": f"'{item_name}' uğurla alındı!"})

# ==========================================
# CANLI YAYIM SİSTEMİ
# ==========================================
@app.route("/api/lives", methods=["GET"])
@login_required
def get_lives():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT l.*, u.username, u.avatar FROM live_streams l
        JOIN users u ON l.host_id = u.id
        WHERE l.is_active = TRUE ORDER BY l.created_at DESC
    """)
    lives = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "lives": lives})

@app.route("/api/live_control", methods=["POST"])
@login_required
def live_control():
    uid = session["user_id"]
    data = request.json or {}
    action = data.get("action")
    conn = get_db()
    cur = conn.cursor()

    if action == "start":
        title = data.get("title", "Orbita Canlı Yayım")
        if not check_content_safety(title, uid):
            conn.commit()
            session.clear()
            return jsonify({"status": "banned", "message": "Qadağan olunmuş başlıq! Hesabınız bloklandı."})
        cur.execute("UPDATE live_streams SET is_active = FALSE WHERE host_id = %s", (uid,))
        cur.execute("INSERT INTO live_streams (host_id, title) VALUES (%s, %s) RETURNING id", (uid, title))
        lid = cur.fetchone()["id"]
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"status": "ok", "live_id": lid})

    elif action == "toggle_pause":
        lid = data.get("live_id")
        cur.execute("UPDATE live_streams SET is_paused = NOT is_paused WHERE id = %s AND host_id = %s RETURNING is_paused", (lid, uid))
        res = cur.fetchone()
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"status": "ok", "is_paused": res["is_paused"] if res else False})

    elif action == "toggle_comments":
        lid = data.get("live_id")
        cur.execute("UPDATE live_streams SET comments_enabled = NOT comments_enabled WHERE id = %s AND host_id = %s RETURNING comments_enabled", (lid, uid))
        res = cur.fetchone()
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"status": "ok", "comments_enabled": res["comments_enabled"] if res else True})

    elif action == "end":
        lid = data.get("live_id")
        cur.execute("UPDATE live_streams SET is_active = FALSE WHERE id = %s AND host_id = %s", (lid, uid))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"status": "ok"})

    elif action == "like_tap":
        lid = data.get("live_id")
        cur.execute("UPDATE live_streams SET likes_count = likes_count + 1 WHERE id = %s RETURNING likes_count, host_id", (lid,))
        row = cur.fetchone()
        if row and row["likes_count"] % 100 == 0:
            cur.execute("UPDATE users SET won = won + 10 WHERE id = %s", (row["host_id"],))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"status": "ok", "likes_count": row["likes_count"] if row else 0})

    elif action == "gift":
        lid = data.get("live_id")
        price = int(data.get("price", 0))
        gift_name = data.get("gift_name", "Hədiyyə")
        if price > 500 or price <= 0:
            return jsonify({"status": "error", "message": "Hədiyyə maksimum 500 Won ola bilər!"})
        cur.execute("SELECT won, username FROM users WHERE id = %s", (uid,))
        sender = cur.fetchone()
        if sender["won"] < price:
            cur.close()
            conn.close()
            return jsonify({"status": "error", "message": "Balansınızda kifayət qədər Won yoxdur!"})
        cur.execute("SELECT host_id FROM live_streams WHERE id = %s", (lid,))
        host = cur.fetchone()
        if host:
            cur.execute("UPDATE users SET won = won - %s WHERE id = %s RETURNING won", (price, uid))
            new_won = cur.fetchone()["won"]
            cur.execute("UPDATE users SET won = won + %s WHERE id = %s", (price, host["host_id"]))
            conn.commit()
            cur.close()
            conn.close()
            return jsonify({"status": "ok", "won": new_won, "sender": sender["username"], "gift": gift_name})

# ==========================================
# PROFİL VƏ DİGƏR FUNKSİYALAR
# ==========================================
@app.route("/api/profile_data", methods=["GET"])
@login_required
def profile_data():
    uid = session["user_id"]
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT id, username, bio, avatar, won FROM users WHERE id = %s", (uid,))
    user = cur.fetchone()

    cur.execute("SELECT COUNT(*) as c FROM follows WHERE following_id = %s", (uid,))
    followers = cur.fetchone()["c"]

    cur.execute("SELECT COUNT(*) as c FROM follows WHERE follower_id = %s", (uid,))
    following = cur.fetchone()["c"]

    cur.execute("SELECT * FROM videos WHERE user_id = %s ORDER BY created_at DESC", (uid,))
    my_videos = cur.fetchall()

    cur.execute("""
        SELECT v.*, u.username FROM videos v
        JOIN video_interactions vi ON v.id = vi.video_id
        JOIN users u ON v.user_id = u.id
        WHERE vi.user_id = %s AND vi.is_liked = TRUE
    """, (uid,))
    liked_videos = cur.fetchall()

    cur.execute("""
        SELECT c.id, c.content, c.created_at, v.title as video_title FROM comments c
        JOIN videos v ON c.video_id = v.id
        WHERE c.user_id = %s ORDER BY c.created_at DESC
    """, (uid,))
    comment_history = cur.fetchall()

    cur.execute("""
        SELECT w.watched_at, v.title, u.username FROM watch_history w
        JOIN videos v ON w.video_id = v.id
        JOIN users u ON v.user_id = u.id
        WHERE w.user_id = %s ORDER BY w.watched_at DESC LIMIT 50
    """, (uid,))
    watch_history = cur.fetchall()

    cur.execute("SELECT item_name, purchased_at FROM user_inventory WHERE user_id = %s ORDER BY purchased_at DESC", (uid,))
    inventory = cur.fetchall()

    cur.close()
    conn.close()
    return jsonify({
        "status": "ok", "user": user, "followers": followers, "following": following,
        "my_videos": my_videos, "liked_videos": liked_videos,
        "comment_history": comment_history, "watch_history": watch_history, "inventory": inventory
    })

@app.route("/api/update_profile", methods=["POST"])
@login_required
def update_profile():
    uid = session["user_id"]
    data = request.json or {}
    username = data.get("username", "").strip()
    bio = data.get("bio", "").strip()
    avatar = data.get("avatar", "").strip()

    if not check_content_safety(username + " " + bio, uid):
        session.clear()
        return jsonify({"status": "banned", "message": "Qadağan olunmuş məzmun! Hesabınız bloklandı."})

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET username = %s, bio = %s, avatar = %s WHERE id = %s", (username, bio, avatar, uid))
        conn.commit()
    except Exception:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"status": "error", "message": "Bu nik adı artıq tutulub!"})
    cur.close()
    conn.close()
    return jsonify({"status": "ok"})

@app.route("/api/follow", methods=["POST"])
@login_required
def follow():
    uid = session["user_id"]
    target_id = (request.json or {}).get("target_id")
    if uid == target_id:
        return jsonify({"status": "error"})
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM follows WHERE follower_id = %s AND following_id = %s", (uid, target_id))
    if cur.fetchone():
        cur.execute("DELETE FROM follows WHERE follower_id = %s AND following_id = %s", (uid, target_id))
        following = False
    else:
        cur.execute("INSERT INTO follows (follower_id, following_id) VALUES (%s, %s)", (uid, target_id))
        following = True
        cur.execute("SELECT username FROM users WHERE id = %s", (uid,))
        me = cur.fetchone()["username"]
        cur.execute("INSERT INTO notifications (user_id, sender_name, message, target_type, target_id) VALUES (%s, %s, %s, 'user', %s)",
                    (target_id, me, f"{me} sizi izləməyə başladı 👤", uid))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "following": following})

@app.route("/api/notifications", methods=["GET"])
@login_required
def get_notifications():
    uid = session["user_id"]
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC LIMIT 40", (uid,))
    notifs = cur.fetchall()
    cur.execute("""
        SELECT dm.*, u.username as sender_name FROM direct_messages dm
        JOIN users u ON dm.sender_id = u.id
        WHERE dm.receiver_id = %s ORDER BY dm.created_at DESC LIMIT 30
    """, (uid,))
    dms = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "notifications": notifs, "messages": dms})

@app.route("/api/send_dm", methods=["POST"])
@login_required
def send_dm():
    uid = session["user_id"]
    data = request.json or {}
    receiver_name = data.get("receiver_name", "").strip()
    text = data.get("message", "").strip()

    if not check_content_safety(text, uid):
        session.clear()
        return jsonify({"status": "banned", "message": "Qadağan olunmuş mesaj! Hesabınız bloklandı."})

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(%s)", (receiver_name,))
    rec = cur.fetchone()
    if not rec:
        cur.close()
        conn.close()
        return jsonify({"status": "error", "message": "İstifadəçi tapılmadı!"})

    cur.execute("SELECT username FROM users WHERE id = %s", (uid,))
    me = cur.fetchone()["username"]
    cur.execute("INSERT INTO direct_messages (sender_id, receiver_id, message) VALUES (%s, %s, %s)", (uid, rec["id"], text))
    cur.execute("INSERT INTO notifications (user_id, sender_name, message, target_type, target_id) VALUES (%s, %s, %s, 'dm', %s)",
                (rec["id"], me, f"{me} sizə şəxsi mesaj göndərdi: '{text}'", uid))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "message": "Mesaj göndərildi!"})

# ==========================================
# HTML FRONTEND TEMPLATE
# ==========================================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="az">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ORBITA - Sosial Media, Oyun və Canlı Yayım</title>
    <style>
        :root {
            --bg: #0b0d17; --card: #15192b; --accent: #7b2cbf; --accent2: #00f5d4;
            --text: #ffffff; --muted: #94a3b8; --danger: #ef4444;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', sans-serif; }
        body { background: var(--bg); color: var(--text); overflow-x: hidden; padding-bottom: 80px; }
        #auth-screen {
            position: fixed; inset: 0; background: radial-gradient(circle at top, #240046, #0b0d17);
            display: flex; align-items: center; justify-content: center; z-index: 9999;
        }
        .auth-box {
            background: var(--card); padding: 35px; border-radius: 20px; width: 90%; max-width: 400px;
            box-shadow: 0 0 40px rgba(123, 44, 191, 0.5); text-align: center; border: 1px solid #3c096c;
        }
        .auth-box h1 { font-size: 36px; background: linear-gradient(45deg, var(--accent2), #c77dff); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 10px; }
        input, textarea, select {
            width: 100%; padding: 12px; margin: 8px 0; border-radius: 10px; border: 1px solid #334155;
            background: #0f172a; color: white; outline: none;
        }
        button {
            padding: 12px 18px; border: none; border-radius: 10px; cursor: pointer; font-weight: bold;
            background: linear-gradient(45deg, var(--accent), #9d4edd); color: white; transition: 0.2s;
        }
        button:hover { transform: scale(1.03); opacity: 0.95; }
        .btn-sec { background: #334155; }
        .btn-danger { background: var(--danger); }
        .btn-cyan { background: linear-gradient(45deg, #00bbf9, #00f5d4); color: #000; }
        header {
            position: sticky; top: 0; background: rgba(11, 13, 23, 0.95); backdrop-filter: blur(10px);
            padding: 12px 20px; display: flex; justify-content: space-between; align-items: center;
            border-bottom: 1px solid #1e293b; z-index: 100;
        }
        .logo { font-size: 24px; font-weight: 900; color: var(--accent2); letter-spacing: 2px; }
        .won-badge { background: linear-gradient(45deg, #f59e0b, #fbbf24); color: #000; padding: 6px 14px; border-radius: 20px; font-weight: 800; }
        nav {
            position: fixed; bottom: 0; left: 0; right: 0; background: #111526;
            display: flex; justify-content: space-around; padding: 10px 5px;
            border-top: 1px solid #1e293b; z-index: 100;
        }
        nav button { background: transparent; font-size: 12px; display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 5px; color: var(--muted); }
        nav button.active { color: var(--accent2); }
        .panel { display: none; max-width: 700px; margin: 20px auto; padding: 0 15px; }
        .panel.active { display: block; }
        .video-card { background: var(--card); border-radius: 16px; padding: 15px; margin-bottom: 20px; border: 1px solid #1e293b; }
        .v-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
        .v-user { display: flex; align-items: center; gap: 10px; }
        .v-user img { width: 40px; height: 40px; border-radius: 50%; background: #333; }
        video { width: 100%; border-radius: 12px; max-height: 450px; background: #000; }
        .v-actions { display: flex; gap: 10px; margin-top: 12px; flex-wrap: wrap; }
        .v-actions button { flex: 1; font-size: 13px; padding: 8px; background: #1e293b; }
        .games-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(145px, 1fr)); gap: 12px; }
        .game-card { background: var(--card); padding: 15px; border-radius: 14px; text-align: center; border: 1px solid #334155; cursor: pointer; }
        .game-card:hover { border-color: var(--accent2); }
        #fullscreen-game {
            position: fixed; inset: 0; background: #05070e; z-index: 5000; display: none;
            flex-direction: column; align-items: center; justify-content: center; padding: 20px;
        }
        canvas#gameCanvas { background: #111827; border: 2px solid var(--accent2); border-radius: 12px; max-width: 100%; }
        .shop-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 15px; }
        .shop-item { background: var(--card); padding: 15px; border-radius: 15px; text-align: center; border: 1px solid #3c096c; }
        .modal {
            position: fixed; inset: 0; background: rgba(0,0,0,0.85); display: none;
            align-items: center; justify-content: center; z-index: 3000; padding: 15px;
        }
        .modal-content { background: var(--card); padding: 25px; border-radius: 18px; width: 100%; max-width: 450px; max-height: 90vh; overflow-y: auto; }
        #live-room { position: fixed; inset: 0; background: #000; z-index: 4000; display: none; flex-direction: column; }
        #live-video-el { width: 100%; height: 100%; object-fit: cover; }
        .live-overlay { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: space-between; padding: 20px; pointer-events: none; }
        .live-overlay * { pointer-events: auto; }
        .live-chat { max-height: 180px; overflow-y: auto; background: rgba(0,0,0,0.45); padding: 10px; border-radius: 12px; margin-bottom: 10px; }
        .profile-top { display: flex; justify-content: space-between; align-items: flex-start; background: var(--card); padding: 20px; border-radius: 16px; position: relative; }
        .hamburger { font-size: 26px; cursor: pointer; padding: 5px 10px; }
        .dropdown-menu {
            position: absolute; right: 20px; top: 55px; background: #1e293b; border-radius: 12px;
            padding: 10px; display: none; flex-direction: column; gap: 8px; z-index: 200; box-shadow: 0 10px 25px rgba(0,0,0,0.5);
        }
    </style>
</head>
<body>

<div id="auth-screen">
    <div class="auth-box">
        <h1>🪐 ORBITA</h1>
        <p style="color:var(--muted); margin-bottom:15px;">Yeni nəsil sosial kainata xoş gəldiniz</p>
        <input type="text" id="auth-user" placeholder="Nik adınız (Unikal olmalıdır)">
        <input type="password" id="auth-pass" placeholder="Parolunuz">
        <div style="display:flex; gap:10px; margin-top:10px;">
            <button style="flex:1" onclick="submitAuth('login')">Daxil Ol</button>
            <button style="flex:1" class="btn-cyan" onclick="submitAuth('register')">Qeydiyyat</button>
        </div>
        <p id="auth-msg" style="color:var(--danger); margin-top:10px; font-size:13px; font-weight:bold;"></p>
        <p style="color:#64748b; font-size:11px; margin-top:15px;">⚠️ 18+, təhqir, irqçilik və şantaj qəti qadağandır.</p>
    </div>
</div>

<header>
    <div class="logo">🪐 ORBITA</div>
    <div class="won-badge">💰 <span id="header-won">0</span> WON</div>
</header>

<div id="panel-feed" class="panel active">
    <div style="display:flex; gap:8px; margin-bottom:15px;">
        <input type="text" id="search-input" placeholder="🔍 İstifadəçi adı və ya video axtar..." oninput="loadVideos()">
    </div>
    <div id="video-feed-list"></div>
</div>

<div id="panel-games" class="panel">
    <h2 style="margin-bottom:5px;">🎮 Orbita Oyun Zalı (20 Oyun)</h2>
    <p style="color:var(--muted); font-size:13px; margin-bottom:15px;">Qalib gəl: <b>+3 WON</b> | Məğlub ol: <b>-1 WON</b></p>
    <div class="games-grid" id="games-list"></div>
</div>

<div id="panel-shop" class="panel">
    <h2 style="margin-bottom:5px;">🛒 Orbita Mağazası</h2>
    <p style="color:var(--muted); font-size:13px; margin-bottom:15px;">Maksimum 300 Won qiymətində əşyalar</p>
    <div class="shop-grid" id="shop-list"></div>
</div>

<div id="panel-upload" class="panel">
    <div class="video-card">
        <h2>📤 Yeni Video Yüklə</h2>
        <p style="color:var(--muted); font-size:13px; margin:8px 0;">Qalereyadan video seçin:</p>
        <input type="file" id="video-file-input" accept="video/*">
        <button class="btn-cyan" style="width:100%; margin-top:10px;" onclick="openUploadSettings()">Yükləməyə Davam Et</button>
    </div>
</div>

<div id="panel-live" class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:15px;">
        <h2>📡 Canlı Yayımlar</h2>
        <button class="btn-danger" onclick="openStartLiveModal()">🔴 Canlı Aç</button>
    </div>
    <div id="live-streams-list"></div>
</div>

<div id="panel-notifs" class="panel">
    <h2>🔔 Bildirişlər və Şəxsi Mesajlar</h2>
    <div class="video-card" style="margin-top:10px;">
        <h4>✉️ Şəxsi Mesaj Göndər</h4>
        <input type="text" id="dm-target" placeholder="İstifadəçinin nik adı">
        <input type="text" id="dm-text" placeholder="Mesajınız...">
        <button onclick="sendDM()">Göndər</button>
    </div>
    <div id="notif-list"></div>
</div>

<div id="panel-profile" class="panel">
    <div class="profile-top">
        <div style="display:flex; gap:15px; align-items:center;">
            <img id="prof-avatar" src="" style="width:70px; height:70px; border-radius:50%; border:2px solid var(--accent2);">
            <div>
                <h3 id="prof-name">@istifadeci</h3>
                <p id="prof-bio" style="color:var(--muted); font-size:13px; margin:4px 0;"></p>
                <div style="font-size:13px; color:var(--accent2);">
                    İzləyici: <b id="prof-followers">0</b> | İzlənilən: <b id="prof-following">0</b>
                </div>
            </div>
        </div>
        <div class="hamburger" onclick="toggleProfMenu()">☰</div>
        <div class="dropdown-menu" id="prof-dropdown">
            <button class="btn-sec" onclick="showHistoryModal('comments')">💬 Yorum Tarixçəsi</button>
            <button class="btn-sec" onclick="showHistoryModal('watch')">👁️ Baxış Tarixçəsi</button>
        </div>
    </div>

    <div style="display:flex; gap:8px; margin:12px 0;">
        <button style="flex:1" class="btn-sec" onclick="openEditProfile()">✏️ Redaktə Et</button>
        <button style="flex:1" class="btn-sec" onclick="logoutUser()">🚪 Çıxış</button>
        <button style="flex:1" class="btn-danger" onclick="deleteAccount()">🗑️ Hesabı Sil</button>
    </div>

    <div style="display:flex; gap:10px; margin:15px 0;">
        <button style="flex:1" onclick="switchProfTab('my')">🎬 Videolarım</button>
        <button style="flex:1" class="btn-sec" onclick="switchProfTab('liked')">❤️ Bəyəndiklərim</button>
    </div>
    <div id="prof-videos-grid"></div>
</div>

<nav>
    <button class="active" onclick="switchPanel('feed', this)">🏠<span>Lent</span></button>
    <button onclick="switchPanel('games', this)">🎮<span>Oyun</span></button>
    <button onclick="switchPanel('shop', this)">🛒<span>Mağaza</span></button>
    <button onclick="switchPanel('upload', this)">➕<span>Yüklə</span></button>
    <button onclick="switchPanel('live', this)">📡<span>Canlı</span></button>
    <button onclick="switchPanel('notifs', this)">🔔<span>Bildiriş</span></button>
    <button onclick="switchPanel('profile', this)">👤<span>Profil</span></button>
</nav>

<div id="upload-modal" class="modal">
    <div class="modal-content">
        <h3>⚙️ Video Ayarları</h3>
        <input type="text" id="vid-title" placeholder="Başlıq yazın...">
        <label style="display:flex; align-items:center; gap:10px; margin:10px 0;">
            <input type="checkbox" id="vid-allow-comments" checked style="width:auto;"> Şərhə icazə ver
        </label>
        <label style="display:flex; align-items:center; gap:10px; margin:10px 0;">
            <input type="checkbox" id="vid-allow-download" checked style="width:auto;"> Endirməyə icazə ver
        </label>
        <div style="display:flex; gap:10px; margin-top:15px;">
            <button style="flex:1" class="btn-cyan" onclick="confirmUploadVideo()">Paylaş</button>
            <button style="flex:1" class="btn-sec" onclick="closeModal('upload-modal')">Ləğv et</button>
        </div>
    </div>
</div>

<div id="full-video-modal" class="modal">
    <div class="modal-content" style="max-width:600px;">
        <video id="full-video-player" controls autoplay></video>
        <button style="width:100%; margin-top:10px;" class="btn-danger" onclick="closeFullVideo()">Bağla</button>
    </div>
</div>

<div id="comments-modal" class="modal">
    <div class="modal-content">
        <h3>💬 Şərhlər</h3>
        <div id="comments-list" style="max-height:250px; overflow-y:auto; margin:10px 0;"></div>
        <div id="comment-input-area">
            <input type="text" id="new-comment-text" placeholder="Şərh yazın...">
            <button style="width:100%" onclick="postComment()">Göndər</button>
        </div>
        <button style="width:100%; margin-top:8px;" class="btn-sec" onclick="closeModal('comments-modal')">Bağla</button>
    </div>
</div>

<div id="edit-prof-modal" class="modal">
    <div class="modal-content">
        <h3>✏️ Profili Yenilə</h3>
        <input type="text" id="edit-username" placeholder="Yeni nik">
        <input type="text" id="edit-avatar" placeholder="Avatar URL">
        <textarea id="edit-bio" placeholder="Bio..."></textarea>
        <button style="width:100%" class="btn-cyan" onclick="saveProfile()">Yadda Saxla</button>
        <button style="width:100%; margin-top:8px;" class="btn-sec" onclick="closeModal('edit-prof-modal')">Bağla</button>
    </div>
</div>

<div id="history-modal" class="modal">
    <div class="modal-content">
        <h3 id="history-title">Tarixçə</h3>
        <div id="history-content" style="max-height:350px; overflow-y:auto; margin:12px 0;"></div>
        <button style="width:100%" class="btn-sec" onclick="closeModal('history-modal')">Bağla</button>
    </div>
</div>

<div id="start-live-modal" class="modal">
    <div class="modal-content">
        <h3>🔴 Canlı Yayım Başlat</h3>
        <input type="text" id="live-title-input" placeholder="Yayım mövzusu...">
        <button style="width:100%" class="btn-danger" onclick="startLiveBroadcast()">Yayıma Başla</button>
        <button style="width:100%; margin-top:8px;" class="btn-sec" onclick="closeModal('start-live-modal')">Ləğv et</button>
    </div>
</div>

<div id="live-room" onclick="tapLiveLike()">
    <video id="live-video-el" autoplay playsinline></video>
    <div class="live-overlay">
        <div style="display:flex; justify-content:space-between; align-items:center;">
            <div style="background:rgba(0,0,0,0.6); padding:8px 14px; border-radius:20px;">
                🔴 <b id="live-room-title">Canlı</b> | ❤️ <span id="live-likes-count">0</span>
            </div>
            <button class="btn-danger" onclick="event.stopPropagation(); leaveOrEndLive()">Çıx / Bitir</button>
        </div>
        <div id="host-controls" style="display:none; gap:8px; flex-wrap:wrap; background:rgba(0,0,0,0.6); padding:10px; border-radius:12px;" onclick="event.stopPropagation()">
            <button class="btn-sec" onclick="hostTogglePause()">⏸️ Fasilə</button>
            <button class="btn-sec" onclick="hostToggleComments()">💬 Yorumlar</button>
            <input type="text" id="block-user-input" placeholder="Bloklanacaq nik" style="width:130px; margin:0; padding:6px;">
            <button class="btn-danger" onclick="hostBlockUser()">🚫 Blokla</button>
        </div>
        <div onclick="event.stopPropagation()">
            <div class="live-chat" id="live-chat-box"></div>
            <div style="display:flex; gap:6px; margin-bottom:8px; overflow-x:auto;">
                <button class="btn-cyan" onclick="sendLiveGift('🌹 Qızılgül', 10)">🌹 10W</button>
                <button class="btn-cyan" onclick="sendLiveGift('🚀 Raket', 100)">🚀 100W</button>
                <button class="btn-cyan" onclick="sendLiveGift('💎 Almaz', 250)">💎 250W</button>
                <button class="btn-cyan" onclick="sendLiveGift('👑 Tac', 500)">👑 500W</button>
            </div>
            <div style="display:flex; gap:8px;">
                <input type="text" id="live-msg-input" placeholder="Yaz...">
                <button onclick="sendLiveMsg()">Göndər</button>
            </div>
        </div>
    </div>
</div>

<div id="fullscreen-game">
    <div style="display:flex; justify-content:space-between; width:100%; max-width:500px; margin-bottom:10px;">
        <h3 id="active-game-title">Oyun</h3>
        <button class="btn-danger" onclick="closeGame()">Çıx</button>
    </div>
    <canvas id="gameCanvas" width="360" height="480"></canvas>
    <p id="game-instruction" style="margin-top:10px; color:var(--accent2); text-align:center;"></p>
</div>

<script>
let currentUser = null, selectedVideoBase64 = "", activeCommentVideoId = null, profDataCache = null;

async function submitAuth(action) {
    const msgEl = document.getElementById("auth-msg");
    const username = document.getElementById("auth-user").value.trim();
    const password = document.getElementById("auth-pass").value.trim();
    if (!username || !password) {
        msgEl.innerText = "Nik adı və parol boş ola bilməz!";
        return;
    }
    msgEl.style.color = "#00f5d4";
    msgEl.innerText = "Gözləyin...";
    try {
        const res = await fetch("/api/auth", {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action, username, password})
        });
        const data = await res.json();
        if (data.status === "ok") {
            currentUser = data.user;
            document.getElementById("auth-screen").style.display = "none";
            updateWonUI(currentUser.won);
            loadVideos(); initGames(); initShop();
        } else {
            msgEl.style.color = "#ef4444";
            msgEl.innerText = data.message;
        }
    } catch (err) {
        msgEl.style.color = "#ef4444";
        msgEl.innerText = "Sistem xətası baş verdi!";
    }
}
function updateWonUI(val) { document.getElementById("header-won").innerText = val; }
function switchPanel(name, btn) {
    document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
    document.querySelectorAll("nav button").forEach(b => b.classList.remove("active"));
    document.getElementById("panel-" + name).classList.add("active");
    if (btn) btn.classList.add("active");
    if (name === "feed") loadVideos();
    if (name === "live") loadLives();
    if (name === "notifs") loadNotifications();
    if (name === "profile") loadProfile();
}

async function loadVideos() {
    const q = document.getElementById("search-input").value;
    const res = await fetch(`/api/videos?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    const container = document.getElementById("video-feed-list");
    container.innerHTML = "";
    data.videos.forEach(v => {
        const followBtn = v.user_id !== currentUser.id ? `<button class="btn-sec" style="padding:5px 10px; font-size:12px;" onclick="toggleFollow(${v.user_id})">${v.is_following ? '✓ İzlənilir' : '+ İzlə'}</button>` : "";
        const dlBtn = v.allow_download ? `<a href="${v.video_data}" download="${v.title}.mp4" style="text-decoration:none; flex:1;"><button style="width:100%;">⬇️ Endir</button></a>` : "";
        container.innerHTML += `
            <div class="video-card">
                <div class="v-header">
                    <div class="v-user">
                        <img src="${v.avatar}">
                        <div><b>@${v.username}</b><br><small style="color:var(--muted)">${v.title}</small></div>
                    </div>
                    ${followBtn}
                </div>
                <video src="${v.video_data}" controls onplay="recordWatch(${v.id})"></video>
                <div class="v-actions">
                    <button onclick="videoAction(${v.id}, 'like')">${v.user_liked ? '❤️' : '🤍'} ${v.likes_count}</button>
                    <button onclick="openComments(${v.id}, ${v.allow_comments})">💬 Şərh</button>
                    <button onclick="videoAction(${v.id}, 'save')">${v.user_saved ? '🔖 Saxlanılıb' : '📑 Saxla'}</button>
                    <button onclick="shareVideo('${v.title}', '${v.username}')">🔗 Paylaş</button>
                    ${dlBtn}
                </div>
            </div>
        `;
    });
}
async function recordWatch(vid) {
    await fetch("/api/video_action", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({video_id: vid, action: "watch"}) });
}
async function videoAction(vid, action) {
    const res = await fetch("/api/video_action", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({video_id: vid, action}) });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); }
    loadVideos();
}
function shareVideo(title, user) {
    navigator.clipboard?.writeText(`Orbita-da @${user} adlı istifadəçinin "${title}" videosuna bax!`);
    alert("Link kopyalandı!");
}
async function openComments(vid, allowed) {
    activeCommentVideoId = vid;
    document.getElementById("comments-modal").style.display = "flex";
    document.getElementById("comment-input-area").style.display = allowed ? "block" : "none";
    const res = await fetch(`/api/comments/${vid}`);
    const data = await res.json();
    const list = document.getElementById("comments-list");
    list.innerHTML = data.comments.length ? "" : "<p style='color:gray'>Şərh yoxdur.</p>";
    data.comments.forEach(c => { list.innerHTML += `<div style="padding:8px; border-bottom:1px solid #1e293b;"><b>@${c.username}:</b> ${c.content}</div>`; });
}
async function postComment() {
    const text = document.getElementById("new-comment-text").value;
    if (!text) return;
    const res = await fetch("/api/video_action", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({video_id: activeCommentVideoId, action: "comment", text}) });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); return; }
    document.getElementById("new-comment-text").value = "";
    openComments(activeCommentVideoId, true);
}

const GAMES_LIST = [
    "1. Meteor Qaçışı", "2. Kosmik Atıcı", "3. Neon Pong", "4. Qızıl Ovçusu",
    "5. Lazer Labirint", "6. Orbit Topu", "7. Sürət Testi", "8. Riyaziyyat Dueli",
    "9. Yaddaş Kartları", "10. Blok Qıran", "11. İlan Oyunu", "12. Asteroid Mədənçisi",
    "13. Kiber Tullanış", "14. Rəng Tapmacası", "15. Planet Müdafiəsi", "16. Tank Döyüşü",
    "17. Ulduz Toplama", "18. Səma Yarışı", "19. Dəqiq Hədəf", "20. Orbita Boss"
];
let gameInterval = null;
function initGames() {
    const grid = document.getElementById("games-list");
    grid.innerHTML = "";
    GAMES_LIST.forEach((g, idx) => {
        grid.innerHTML += `
            <div class="game-card" onclick="launchGame(${idx}, '${g}')">
                <div style="font-size:30px; margin-bottom:8px;">🕹️</div>
                <b>${g}</b>
                <p style="font-size:11px; color:var(--accent2); margin-top:5px;">Oyna</p>
            </div>
        `;
    });
}
function launchGame(idx, title) {
    document.getElementById("fullscreen-game").style.display = "flex";
    document.getElementById("active-game-title").innerText = title;
    const canvas = document.getElementById("gameCanvas");
    const ctx = canvas.getContext("2d");
    clearInterval(gameInterval);
    let playerX = 150, score = 0, targetScore = 5 + (idx % 5);
    let enemyX = Math.random() * 320, enemyY = 0, speed = 4 + (idx % 6);
    document.getElementById("game-instruction").innerText = `Hədəf: ${targetScore} xal (+3 WON)`;

    canvas.onmousemove = (e) => { playerX = e.clientX - canvas.getBoundingClientRect().left - 25; };
    canvas.ontouchmove = (e) => { playerX = e.touches[0].clientX - canvas.getBoundingClientRect().left - 25; };

    gameInterval = setInterval(async () => {
        ctx.fillStyle = "#0b0d17"; ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#00f5d4"; ctx.fillRect(playerX, 430, 50, 20);
        enemyY += speed;
        ctx.fillStyle = idx % 2 === 0 ? "#fbbf24" : "#f43f5e";
        ctx.beginPath(); ctx.arc(enemyX, enemyY, 15, 0, Math.PI * 2); ctx.fill();

        if (enemyY > 420 && enemyY < 455 && enemyX > playerX - 15 && enemyX < playerX + 65) {
            score++; enemyY = 0; enemyX = Math.random() * 330;
            if (score >= targetScore) { clearInterval(gameInterval); await finishGame(true); }
        } else if (enemyY > 480) { clearInterval(gameInterval); await finishGame(false); }
        ctx.fillStyle = "#fff"; ctx.font = "18px sans-serif";
        ctx.fillText(`Xal: ${score} / ${targetScore}`, 15, 30);
    }, 30);
}
async function finishGame(win) {
    const res = await fetch("/api/game_result", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({win}) });
    const data = await res.json();
    updateWonUI(data.won);
    alert(win ? "🎉 Qalib gəldiniz! +3 WON" : "💥 Uduzdunuz! -1 WON");
    closeGame();
}
function closeGame() { clearInterval(gameInterval); document.getElementById("fullscreen-game").style.display = "none"; }

const SHOP_ITEMS = [
    {name: "⚡ Neon Çərçivə", price: 50}, {name: "👑 VIP Nişan", price: 120},
    {name: "🚀 Raket Paketi", price: 180}, {name: "🐉 Əjdaha Avatar", price: 240},
    {name: "🌌 Qalaktika Kralı", price: 300}
];
function initShop() {
    const grid = document.getElementById("shop-list");
    grid.innerHTML = "";
    SHOP_ITEMS.forEach(item => {
        grid.innerHTML += `
            <div class="shop-item">
                <h4>${item.name}</h4>
                <p style="color:#fbbf24; font-weight:bold; margin:10px 0;">${item.price} WON</p>
                <button class="btn-cyan" onclick="buyShopItem('${item.name}', ${item.price})">Al</button>
            </div>
        `;
    });
}
async function buyShopItem(name, price) {
    const res = await fetch("/api/buy_item", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({name, price}) });
    const data = await res.json();
    alert(data.message);
    if (data.status === "ok") updateWonUI(data.won);
}

function openUploadSettings() {
    const fileInput = document.getElementById("video-file-input");
    if (!fileInput.files.length) return alert("Video seçin!");
    const reader = new FileReader();
    reader.onload = function(e) {
        selectedVideoBase64 = e.target.result;
        document.getElementById("upload-modal").style.display = "flex";
    };
    reader.readAsDataURL(fileInput.files[0]);
}
async function confirmUploadVideo() {
    const title = document.getElementById("vid-title").value;
    const allow_comments = document.getElementById("vid-allow-comments").checked;
    const allow_download = document.getElementById("vid-allow-download").checked;
    const res = await fetch("/api/upload_video", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({title, video_data: selectedVideoBase64, allow_comments, allow_download})
    });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); return; }
    alert(data.message);
    if (data.status === "ok") { closeModal("upload-modal"); switchPanel("feed"); }
}

let activeLiveId = null, isLiveHost = false, localMediaStream = null, blockedUsersInLive = new Set(), liveCommentsAllowed = true;
async function loadLives() {
    const res = await fetch("/api/lives");
    const data = await res.json();
    const list = document.getElementById("live-streams-list");
    list.innerHTML = data.lives.length ? "" : "<p style='color:var(--muted)'>Aktiv canlı yoxdur.</p>";
    data.lives.forEach(l => {
        list.innerHTML += `
            <div class="video-card" style="cursor:pointer; border-color:#ef4444;" onclick="joinLive(${l.id}, '${l.title}', ${l.likes_count})">
                <div style="display:flex; justify-content:space-between;">
                    <b>🔴 ${l.title} (@${l.username})</b>
                    <span>❤️ ${l.likes_count}</span>
                </div>
            </div>
        `;
    });
}
function openStartLiveModal() { document.getElementById("start-live-modal").style.display = "flex"; }
async function startLiveBroadcast() {
    const title = document.getElementById("live-title-input").value || "Canlı Yayım";
    const res = await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "start", title}) });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); return; }
    activeLiveId = data.live_id; isLiveHost = true;
    closeModal("start-live-modal");
    document.getElementById("live-room").style.display = "flex";
    document.getElementById("host-controls").style.display = "flex";
    document.getElementById("live-room-title").innerText = title;
    try {
        localMediaStream = await navigator.mediaDevices.getUserMedia({video: true, audio: true});
        document.getElementById("live-video-el").srcObject = localMediaStream;
    } catch(e) {}
}
function joinLive(lid, title, likes) {
    activeLiveId = lid; isLiveHost = false;
    document.getElementById("live-room").style.display = "flex";
    document.getElementById("host-controls").style.display = "none";
    document.getElementById("live-room-title").innerText = title;
    document.getElementById("live-likes-count").innerText = likes;
}
async function tapLiveLike() {
    if (!activeLiveId) return;
    const res = await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "like_tap", live_id: activeLiveId}) });
    const data = await res.json();
    document.getElementById("live-likes-count").innerText = data.likes_count;
}
async function sendLiveGift(gift_name, price) {
    const res = await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "gift", live_id: activeLiveId, gift_name, price}) });
    const data = await res.json();
    if (data.status === "ok") {
        updateWonUI(data.won);
        appendLiveChat(`🎁 <b>${data.sender}</b> ${data.gift} göndərdi!`);
    } else { alert(data.message); }
}
function sendLiveMsg() {
    if (!liveCommentsAllowed) return alert("Şərhlər bağlıdır!");
    if (blockedUsersInLive.has(currentUser.username)) return alert("Bloklanmısınız!");
    const txt = document.getElementById("live-msg-input").value;
    if (!txt) return;
    appendLiveChat(`<b>@${currentUser.username}:</b> ${txt}`);
    document.getElementById("live-msg-input").value = "";
}
function appendLiveChat(html) {
    const box = document.getElementById("live-chat-box");
    box.innerHTML += `<div style="margin-bottom:4px; font-size:13px;">${html}</div>`;
    box.scrollTop = box.scrollHeight;
}
async function hostTogglePause() {
    const res = await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "toggle_pause", live_id: activeLiveId}) });
    const data = await res.json();
    if (localMediaStream) localMediaStream.getTracks().forEach(t => t.enabled = !data.is_paused);
}
async function hostToggleComments() {
    const res = await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "toggle_comments", live_id: activeLiveId}) });
    const data = await res.json();
    liveCommentsAllowed = data.comments_enabled;
}
function hostBlockUser() {
    const u = document.getElementById("block-user-input").value.trim();
    if (u) { blockedUsersInLive.add(u); appendLiveChat(`🚫 @${u} bloklandı.`); document.getElementById("block-user-input").value = ""; }
}
async function leaveOrEndLive() {
    if (isLiveHost) {
        await fetch("/api/live_control", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "end", live_id: activeLiveId}) });
        if (localMediaStream) localMediaStream.getTracks().forEach(t => t.stop());
    }
    document.getElementById("live-room").style.display = "none";
    loadLives();
}

async function loadNotifications() {
    const res = await fetch("/api/notifications");
    const data = await res.json();
    const list = document.getElementById("notif-list");
    list.innerHTML = "";
    data.notifications.forEach(n => {
        list.innerHTML += `<div class="video-card" style="padding:12px;" onclick="switchPanel('feed')"><p>${n.message}</p></div>`;
    });
}
async function sendDM() {
    const receiver_name = document.getElementById("dm-target").value;
    const message = document.getElementById("dm-text").value;
    const res = await fetch("/api/send_dm", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({receiver_name, message}) });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); return; }
    alert(data.message);
    document.getElementById("dm-text").value = "";
}

async function loadProfile() {
    const res = await fetch("/api/profile_data");
    const data = await res.json();
    profDataCache = data;
    document.getElementById("prof-avatar").src = data.user.avatar;
    document.getElementById("prof-name").innerText = "@" + data.user.username;
    document.getElementById("prof-bio").innerText = data.user.bio;
    document.getElementById("prof-followers").innerText = data.followers;
    document.getElementById("prof-following").innerText = data.following;
    updateWonUI(data.user.won);
    switchProfTab("my");
}
function switchProfTab(tab) {
    if (!profDataCache) return;
    const grid = document.getElementById("prof-videos-grid");
    const vids = tab === "my" ? profDataCache.my_videos : profDataCache.liked_videos;
    grid.innerHTML = vids.length ? "" : "<p style='color:var(--muted)'>Video yoxdur.</p>";
    vids.forEach(v => {
        grid.innerHTML += `<div class="video-card" style="cursor:pointer;" onclick="openFullVideo('${v.video_data}')"><b>🎬 ${v.title}</b></div>`;
    });
}
function openFullVideo(src) {
    document.getElementById("full-video-player").src = src;
    document.getElementById("full-video-modal").style.display = "flex";
}
function closeFullVideo() {
    document.getElementById("full-video-player").pause();
    closeModal("full-video-modal");
}
function toggleProfMenu() {
    const m = document.getElementById("prof-dropdown");
    m.style.display = m.style.display === "flex" ? "none" : "flex";
}
function showHistoryModal(type) {
    toggleProfMenu();
    document.getElementById("history-modal").style.display = "flex";
    const box = document.getElementById("history-content");
    box.innerHTML = "";
    if (type === "comments") {
        document.getElementById("history-title").innerText = "💬 Yorum Tarixçəsi";
        profDataCache.comment_history.forEach(c => {
            box.innerHTML += `<div style="padding:8px; border-bottom:1px solid #334155; display:flex; justify-content:space-between;"><div><b>${c.video_title}</b>: ${c.content}</div><button class="btn-danger" style="padding:4px;" onclick="deleteMyComment(${c.id})">Sil</button></div>`;
        });
    } else {
        document.getElementById("history-title").innerText = "👁️ Baxış Tarixçəsi";
        profDataCache.watch_history.forEach(w => {
            box.innerHTML += `<div style="padding:8px; border-bottom:1px solid #334155;"><b>${w.title}</b><br><small>${new Date(w.watched_at).toLocaleString()}</small></div>`;
        });
    }
}
async function deleteMyComment(cid) {
    await fetch(`/api/delete_comment/${cid}`, {method: "POST"});
    loadProfile(); showHistoryModal("comments");
}
function openEditProfile() {
    document.getElementById("edit-username").value = profDataCache.user.username;
    document.getElementById("edit-avatar").value = profDataCache.user.avatar;
    document.getElementById("edit-bio").value = profDataCache.user.bio;
    document.getElementById("edit-prof-modal").style.display = "flex";
}
async function saveProfile() {
    const username = document.getElementById("edit-username").value;
    const avatar = document.getElementById("edit-avatar").value;
    const bio = document.getElementById("edit-bio").value;
    const res = await fetch("/api/update_profile", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({username, avatar, bio}) });
    const data = await res.json();
    if (data.status === "banned") { alert(data.message); location.reload(); return; }
    if (data.status === "ok") { closeModal("edit-prof-modal"); loadProfile(); }
    else alert(data.message);
}
async function toggleFollow(target_id) {
    await fetch("/api/follow", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({target_id}) });
    loadVideos();
}
async function logoutUser() { await fetch("/api/logout", {method: "POST"}); location.reload(); }
async function deleteAccount() {
    if (confirm("Hesab silinsin?")) { await fetch("/api/delete_account", {method: "POST"}); location.reload(); }
}
function closeModal(id) { document.getElementById(id).style.display = "none"; }
</script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)

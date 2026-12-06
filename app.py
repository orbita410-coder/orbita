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

init_db()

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
# HTML FRONTEND TEMPLATE VƏ BÖLMƏLƏR (FRONTEND)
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
        .games-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; }
        .game-card { background: var(--card); padding: 15px; border-radius: 14px; text-align: center; border: 1px solid #334155; cursor: pointer; transition: 0.2s; }
        .game-card:hover { border-color: var(--accent2); transform: translateY(-3px); }
        #fullscreen-game {
            position: fixed; inset: 0; background: #05070e; z-index: 5000; display: none;
            flex-direction: column; align-items: center; justify-content: center; padding: 20px;
        }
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
        .arena-card { background: rgba(24, 24, 27, 0.95); border: 1px solid rgba(249, 115, 22, 0.45); border-radius: 20px; padding: 20px; width: 100%; max-width: 420px; text-align: center; }
        .arena-input { width: 100%; padding: 12px; background: #09090b; border: 1.5px solid var(--accent2); border-radius: 12px; color: #fff; font-size: 16px; text-align: center; margin: 10px 0; }
        .mine-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin: 12px auto; max-width: 260px; }
        .mine-cell { aspect-ratio: 1; background: #27272a; border: 1px solid rgba(255,255,255,0.15); border-radius: 10px; font-size: 18px; color: #fff; cursor: pointer; display: flex; align-items: center; justify-content: center; font-weight: bold; }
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

<!-- 1. LENT BÖLMƏSİ -->
<div id="panel-feed" class="panel active">
    <div style="display:flex; gap:8px; margin-bottom:15px;">
        <input type="text" id="search-input" placeholder="🔍 İstifadəçi adı və ya video axtar..." oninput="loadVideos()">
    </div>
    <div id="video-feed-list"></div>
</div>

<!-- 2. OYUNLAR BÖLMƏSİ -->
<div id="panel-games" class="panel">
    <h2 style="margin-bottom:5px;">🎮 Orbita Oyun Arenası (15 Oyun)</h2>
    <p style="color:var(--muted); font-size:13px; margin-bottom:15px;">Qalib gəl: <b>+3 WON</b> | Məğlub ol: <b>-1 WON</b></p>
    <div class="games-grid" id="games-list"></div>
</div>

<!-- 3. MAĞAZA BÖLMƏSİ -->
<div id="panel-shop" class="panel">
    <h2 style="margin-bottom:5px;">🛒 Orbita Mağazası</h2>
    <p style="color:var(--muted); font-size:13px; margin-bottom:15px;">Maksimum 300 Won qiymətində əşyalar</p>
    <div class="shop-grid" id="shop-list"></div>
</div>

<!-- 4. VİDEO YÜKLƏMƏ BÖLMƏSİ -->
<div id="panel-upload" class="panel">
    <div class="video-card">
        <h2>📤 Yeni Video Yüklə</h2>
        <p style="color:var(--muted); font-size:13px; margin:8px 0;">Qalereyadan video seçin:</p>
        <input type="file" id="video-file-input" accept="video/*">
        <button class="btn-cyan" style="width:100%; margin-top:10px;" onclick="openUploadSettings()">Yükləməyə Davam Et</button>
    </div>
</div>

<!-- 5. CANLI YAYIM BÖLMƏSİ -->
<div id="panel-live" class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:15px;">
        <h2>📡 Canlı Yayımlar</h2>
        <button class="btn-danger" onclick="openStartLiveModal()">🔴 Canlı Aç</button>
    </div>
    <div id="live-streams-list"></div>
</div>

<!-- 6. BİLDİRİŞLƏR VƏ MESAJLAR BÖLMƏSİ -->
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

<!-- 7. PROFİL BÖLMƏSİ -->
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
    <div class="arena-card">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; border-bottom:1px solid rgba(255,255,255,0.1); padding-bottom:8px;">
            <span id="active-game-title" style="font-weight:bold; color:var(--accent2);">Oyun</span>
            <button class="btn-danger" style="padding:4px 10px; font-size:12px;" onclick="closeGame()">Çıx</button>
        </div>
        <div id="gameStage"></div>
        <button id="restartBtn" class="btn-cyan" style="display:none; width:100%; margin-top:12px;" onclick="restartActiveGame()">🔄 Yenidən Oyna</button>
    </div>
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

// OYUNLAR (FRONTEND)
const GAMES_CATALOG = [
    {slug: "soz-ovcusu", name: "Söz Ovçusu (WOW)", icon: "🔤", desc: "Sözdə gizlənmiş hərfi tap."},
    {slug: "zeka-yarisi", name: "Zəka Yarışı", icon: "🧠", desc: "25 san. ərzində suala cavab ver."},
    {slug: "mina-sahesi", name: "Mina Sahəsi", icon: "💣", desc: "Minalardan qaç, 5 almaz aç."},
    {slug: "gizli-kod", name: "Gizli Kod", icon: "🔢", desc: "6 cəhdə rəqəmi tap."},
    {slug: "das-kagiz-qayci", name: "Daş, Kağız, Qayçı", icon: "✊", desc: "Süni intellektlə duel."},
    {slug: "ildir-riyaziyyat", name: "İldırım Riyaziyyat", icon: "⚡", desc: "15 saniyəyə misal həll et."},
    {slug: "reng-telesi", name: "Rəng Tələsi", icon: "🎨", desc: "Yazının rəngini tap."},
    {slug: "qizil-sikke", name: "Qızıl Sikkə", icon: "🪙", desc: "Yazı yoxsa Tura?"},
    {slug: "yaddas-matrisi", name: "Yaddaş Matrisi", icon: "🧩", desc: "Xanaları yadda saxla."},
    {slug: "kosmik-refleks", name: "Kosmik Refleks", icon: "🚀", desc: "Yaşıl olanda bas."},
    {slug: "qac-qazan", name: "QAÇ QAZAN", icon: "🏃", desc: "Manelərdən qaç, qızıl yığ."},
    {slug: "hedef-vuran", name: "Hədəf Vuran", icon: "🎯", desc: "Hədəfləri vur."},
    {slug: "reqem-sirasi", name: "Rəqəm Sırası", icon: "🔢", desc: "1-dən 12-yə ardıcıl seç."},
    {slug: "kasa-qifli", name: "Kasa Qıfılı", icon: "🔐", desc: "3 rəqəmli kodu tap."},
    {slug: "meteor-yagisi", name: "Meteor Yağışı", icon: "☄️", desc: "Sağ qal, Won qazan."}
];

let activeGameSlug = null, roundFinished = false, activeTimer = null;

function initGames() {
    const grid = document.getElementById("games-list");
    grid.innerHTML = "";
    GAMES_CATALOG.forEach(g => {
        grid.innerHTML += `
            <div class="game-card" onclick="launchGame('${g.slug}', '${g.name}')">
                <div style="font-size:32px; margin-bottom:8px;">${g.icon}</div>
                <b>${g.name}</b>
                <p style="font-size:11px; color:var(--accent2); margin-top:5px;">Oyna 🚀</p>
            </div>
        `;
    });
}

function launchGame(slug, name) {
    activeGameSlug = slug;
    roundFinished = false;
    document.getElementById("fullscreen-game").style.display = "flex";
    document.getElementById("active-game-title").innerText = name;
    document.getElementById("restartBtn").style.display = "none";
    renderGameStage();
}

function restartActiveGame() {
    if (activeGameSlug) launchGame(activeGameSlug, document.getElementById("active-game-title").innerText);
}

async function submitGameOutcome(isWin) {
    if (roundFinished) return;
    roundFinished = true;
    if (activeTimer) clearInterval(activeTimer);

    const res = await fetch("/api/game_result", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({win: isWin})
    });
    const data = await res.json();
    updateWonUI(data.won);

    const stage = document.getElementById("gameStage");
    stage.innerHTML = isWin 
        ? `<h3 style="color:#4ade80; margin:10px 0;">🎉 QƏLƏBƏ! (+3 WON)</h3>` 
        : `<h3 style="color:#f87171; margin:10px 0;">💥 UDUZDUN! (-1 WON)</h3>`;
    document.getElementById("restartBtn").style.display = "block";
}

function renderGameStage() {
    if (activeTimer) clearInterval(activeTimer);
    const stage = document.getElementById("gameStage");
    stage.innerHTML = "";

    if (activeGameSlug === 'soz-ovcusu') {
        const words = ["AZƏRBAYCAN", "KOMPÜTER", "PROQRAM", "İNFORMASİYA", "QƏLƏBƏ", "KODLAŞMA"];
        const word = words[Math.floor(Math.random() * words.length)];
        const idx = Math.floor(Math.random() * word.length);
        const hidden = word[idx];
        const masked = word.slice(0, idx) + "_" + word.slice(idx + 1);

        stage.innerHTML = `
            <p style="color:var(--muted); font-size:14px;">Çatışmayan hərfi tap:</p>
            <div style="font-size:24px; font-weight:bold; letter-spacing:4px; color:var(--accent2); margin:12px 0;">${masked}</div>
            <input type="text" id="gIn" class="arena-input" maxlength="1" placeholder="Hərf...">
            <button class="btn-cyan" style="width:100%" onclick="checkWord('${hidden}', '${word}')">Yoxla</button>
        `;
    }
    else if (activeGameSlug === 'zeka-yarisi') {
        const qs = [
            {q: "Azərbaycanın paytaxtı?", a: "bakı"},
            {q: "Günəş sisteminin ən böyük planeti?", a: "yupiter"},
            {q: "Dünyanın ən uzun çayı?", a: "nil"},
            {q: "Suyun kimyəvi formulu?", a: "h2o"}
        ];
        const item = qs[Math.floor(Math.random() * qs.length)];
        let sec = 20;
        stage.innerHTML = `
            <div id="qTimer" style="color:#ef4444; font-weight:bold; margin-bottom:8px;">⏱️ ${sec} san</div>
            <p style="font-weight:bold; margin-bottom:10px;">${item.q}</p>
            <input type="text" id="qIn" class="arena-input" placeholder="Cavab...">
            <button class="btn-cyan" style="width:100%" onclick="checkTrivia('${item.a}')">Təsdiq Et</button>
        `;
        activeTimer = setInterval(() => {
            sec--;
            const tEl = document.getElementById("qTimer");
            if (tEl) tEl.innerText = `⏱️ ${sec} san`;
            if (sec <= 0 && !roundFinished) submitGameOutcome(false);
        }, 1000);
    }
    else if (activeGameSlug === 'mina-sahesi') {
        let mines = new Set();
        while (mines.size < 4) mines.add(Math.floor(Math.random() * 25));
        let opened = 0;
        let html = `<p style="font-size:13px; color:var(--muted);">4 mina var, 4 təhlükəsiz xana aç (<span id="mCnt">0</span>/4)</p><div class="mine-grid">`;
        for(let i=0; i<25; i++) {
            html += `<button class="mine-cell" id="mc_${i}" onclick="clickMine(${i}, ${[...mines].includes(i)})">❓</button>`;
        }
        html += `</div>`;
        stage.innerHTML = html;
        window.mineData = {mines, opened};
    }
    else if (activeGameSlug === 'gizli-kod') {
        const secret = Math.floor(Math.random() * 50) + 1;
        window.secretNum = secret;
        window.triesLeft = 5;
        stage.innerHTML = `
            <p style="font-size:13px;">1 ilə 50 arasında rəqəm (5 cəhd)</p>
            <p id="gHint" style="color:var(--accent2); font-weight:bold; margin:6px 0;">Qalan cəhd: 5</p>
            <input type="number" id="secretIn" class="arena-input" placeholder="1-50">
            <button class="btn-cyan" style="width:100%" onclick="checkSecret()">Təxmin Et</button>
        `;
    }
    else if (activeGameSlug === 'das-kagiz-qayci') {
        stage.innerHTML = `
            <p style="margin-bottom:12px;">Həmləni seç:</p>
            <div style="display:flex; gap:8px;">
                <button class="btn-sec" style="flex:1" onclick="playRPS('das')">✊ Daş</button>
                <button class="btn-sec" style="flex:1" onclick="playRPS('kagiz')">✋ Kağız</button>
                <button class="btn-sec" style="flex:1" onclick="playRPS('qayci')">✌️ Qayçı</button>
            </div>
        `;
    }
    else {
        let sec = 5;
        stage.innerHTML = `
            <p style="font-size:14px; margin-bottom:10px;">Düyməyə dərhal bas!</p>
            <div id="rTimer" style="font-size:22px; color:#ef4444; font-weight:bold; margin-bottom:10px;">${sec}</div>
            <button class="btn-cyan" style="width:100%; padding:18px;" onclick="submitGameOutcome(true)">İNDİ BAS! ⚡</button>
        `;
        activeTimer = setInterval(() => {
            sec--;
            const el = document.getElementById("rTimer");
            if(el) el.innerText = sec;
            if(sec <= 0 && !roundFinished) submitGameOutcome(false);
        }, 1000);
    }
}

function checkWord(hidden, word) {
    const v = document.getElementById("gIn").value.trim().toLocaleUpperCase('az-AZ');
    submitGameOutcome(v === hidden);
}
function checkTrivia(ans) {
    const v = document.getElementById("qIn").value.trim().toLowerCase();
    submitGameOutcome(v === ans);
}
function clickMine(idx, isMine) {
    if (roundFinished) return;
    const btn = document.getElementById(`mc_${idx}`);
    if (btn.disabled) return;
    btn.disabled = true;
    if (isMine) {
        btn.style.background = "#ef4444";
        btn.innerText = "💣";
        submitGameOutcome(false);
    } else {
        btn.style.background = "#22c55e";
        btn.innerText = "💎";
        window.mineData.opened++;
        document.getElementById("mCnt").innerText = window.mineData.opened;
        if (window.mineData.opened >= 4) submitGameOutcome(true);
    }
}
function checkSecret() {
    const val = parseInt(document.getElementById("secretIn").value);
    if (isNaN(val)) return;
    window.triesLeft--;
    if (val === window.secretNum) {
        submitGameOutcome(true);
    } else if (window.triesLeft <= 0) {
        submitGameOutcome(false);
    } else {
        const hint = val < window.secretNum ? "⬆️ Daha böyük!" : "⬇️ Daha kiçik!";
        document.getElementById("gHint").innerText = `${hint} (Qalan: ${window.triesLeft})`;
    }
}
function playRPS(userChoice) {
    const opts = ['das', 'kagiz', 'qayci'];
    const bot = opts[Math.floor(Math.random() * 3)];
    if (userChoice === bot) { alert("Heç-heçə! Yenidən yoxla."); return; }
    const win = (userChoice === 'das' && bot === 'qayci') || (userChoice === 'kagiz' && bot === 'das') || (userChoice === 'qayci' && bot === 'kagiz');
    submitGameOutcome(win);
}

function closeGame() {
    if (activeTimer) clearInterval(activeTimer);
    document.getElementById("fullscreen-game").style.display = "none";
}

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


# =====================================================================
# BÜTÜN @app.route FUNKSİYALARI (Faylın ən sonundadır)
# =====================================================================

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

# 1. AUTH (QEYDİYYAT VƏ GİRİŞ) ROUTES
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


# 2. VİDEO LENTİ VƏ ŞƏRH ROUTES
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


# 3. OYUNLAR VƏ MAĞAZA ROUTES
@app.route("/api/game_result", methods=["POST"])
@login_required
def game_result():
    uid = session["user_id"]
    win = (request.json or {}).get("win", False)
    change = 3 if win else -1

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE users SET won = GREATEST(0, won + %s) WHERE id = %s RETURNING won", (change, uid))
    new_won = cur.fetchone()["won"]
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"status": "ok", "won": new_won})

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


# 4. CANLI YAYIM SİSTEMİ ROUTES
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


# 5. PROFİL VƏ DİGƏR FUNKSİYALAR ROUTES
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

# ================= BANK ORBİTA ƏLAQƏ KODU =================
import sqlite3
from flask import request, jsonify

ORBITA_DB_CANDIDATES = [
    "orbita.db",
    "database.db",
    "app.db",
    "instance/orbita.db",
    "instance/database.db",
]


def _get_orbita_db():
    for path in ORBITA_DB_CANDIDATES:
        if os.path.exists(path):
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            return conn
    conn = sqlite3.connect("orbita.db")
    conn.row_factory = sqlite3.Row
    return conn


def _find_user_table_and_cols(cur):
    tables = [
        r["name"]
        for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    ]
    user_table = None
    for candidate in ["users", "user", "accounts", "members"]:
        if candidate in tables:
            user_table = candidate
            break
    if not user_table and tables:
        user_table = tables[0]
    if not user_table:
        return None, {}

    cols = [r["name"] for r in cur.execute(f"PRAGMA table_info({user_table})").fetchall()]
    col_map = {}

    for c in cols:
        lc = c.lower()
        if "username" in lc or lc in ("user", "name", "nick", "login"):
            col_map.setdefault("username", c)
        if "pin" in lc or "code" in lc or "pass" in lc:
            col_map.setdefault("code", c)
        if "won" in lc or "balance" in lc or "point" in lc or "coin" in lc:
            col_map.setdefault("won", c)
        if "loan" in lc or "debt" in lc or "kredit" in lc:
            col_map.setdefault("loan", c)

    return user_table, col_map


@app.route("/api/bank/sync", methods=["POST"])
def orbita_bank_sync():
    data = request.get_json(force=True) or {}
    username = (data.get("username") or "").strip()
    code_pin = (data.get("code_pin") or "").strip()
    action = (data.get("action") or "check").strip()
    amount = float(data.get("amount") or 0)

    if not username:
        return jsonify({"ok": False, "message": "İstifadəçi adı boş ola bilməz."}), 400

    conn = _get_orbita_db()
    cur = conn.cursor()
    table, cols = _find_user_table_and_cols(cur)

    if not table or "username" not in cols:
        conn.close()
        return jsonify({"ok": False, "message": "ORBİTA istifadəçi bazası tapılmadı."}), 404

    u_col = cols["username"]
    row = cur.execute(
        f"SELECT * FROM {table} WHERE LOWER({u_col}) = LOWER(?)",
        (username,),
    ).fetchone()

    # ORBİTA-da belə ad yoxdursa, bankda açılmasına icazə verilmir
    if not row:
        conn.close()
        return jsonify({
            "ok": False,
            "message": "Bu ad ORBİTA-da yoxdur! Əvvəlcə ORBİTA-da hesab açın."
        }), 404

    # Kod/PIN varsa yoxla
    if "code" in cols and code_pin:
        db_code = str(row[cols["code"]] or "").strip()
        if db_code and db_code != code_pin:
            conn.close()
            return jsonify({"ok": False, "message": "Kod yanlışdır!"}), 401

    w_col = cols.get("won")
    current_won = float(row[w_col] or 0) if w_col else 0.0

    if action == "add_won" and amount > 0:
        current_won = round(current_won + amount, 2)
        if w_col:
            cur.execute(
                f"UPDATE {table} SET {w_col} = ? WHERE rowid = ?",
                (current_won, row["rowid"]),
            )
            conn.commit()
    elif action == "sub_won" and amount > 0:
        if current_won < amount:
            conn.close()
            return jsonify({"ok": False, "message": "ORBİTA-da kifayət qədər WON yoxdur."}), 400
        current_won = round(current_won - amount, 2)
        if w_col:
            cur.execute(
                f"UPDATE {table} SET {w_col} = ? WHERE rowid = ?",
                (current_won, row["rowid"]),
            )
            conn.commit()
    elif action == "set_won" and amount >= 0:
        current_won = round(amount, 2)
        if w_col:
            cur.execute(
                f"UPDATE {table} SET {w_col} = ? WHERE rowid = ?",
                (current_won, row["rowid"]),
            )
            conn.commit()

    real_name = row[u_col]
    conn.close()

    return jsonify({
        "ok": True,
        "username": real_name,
        "won_balance": current_won,
        "orbita_points": current_won,
    })
# ===========================================================
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)

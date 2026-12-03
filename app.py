import os
import uuid
from datetime import datetime
from flask import Flask, render_template_string, request, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room

app = Flask(__name__)
app.config['SECRET_KEY'] = 'orbita_super_secret_key_2026'
socketio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=50 * 1024 * 1024)

# Yaddaş bazası (Real layihədə SQLite/PostgreSQL istifadə edilə bilər)
users = {}  # {username: {pin, avatar, points, won, name_color, msg_color, online, sid, blocked: []}}
videos = []  # [{id, author, title, data_url, likes: [], comments: []}]
private_messages = {}  # {"user1_user2": [{sender, text, color, time}]}
active_streams = {}  # {stream_id: {host, host_avatar, likes, views, frozen, chat_enabled, cam_on, mic_on}}

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="az">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>ORBİTA</title>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.js"></script>
    <style>
        :root {
            --bg-dark: #0b0e14;
            --bg-card: #151a24;
            --bg-panel: #1c2331;
            --primary: #00d2ff;
            --secondary: #7b2cbf;
            --text-main: #ffffff;
            --text-muted: #8b9bb4;
            --danger: #ff4757;
            --success: #2ed573;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; user-select: none; }
        body { background-color: var(--bg-dark); color: var(--text-main); height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
        
        /* Üst Başlıq */
        header {
            background: linear-gradient(90deg, #101520, #1c2538);
            padding: 12px 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid #2a3447;
            z-index: 10;
        }
        header h1 { font-size: 16px; letter-spacing: 1px; color: var(--primary); font-weight: 800; }
        .wallet-info { display: flex; gap: 10px; font-size: 12px; font-weight: bold; }
        .badge-bal { background: rgba(0, 210, 255, 0.15); color: var(--primary); padding: 4px 8px; border-radius: 12px; border: 1px solid var(--primary); }
        .badge-won { background: rgba(255, 193, 7, 0.15); color: #ffc107; padding: 4px 8px; border-radius: 12px; border: 1px solid #ffc107; }

        /* Qeydiyyat Ekranı */
        #auth-screen {
            position: fixed; inset: 0; background: var(--bg-dark); z-index: 1000;
            display: flex; flex-direction: column; justify-content: center; align-items: center; padding: 20px;
        }
        .auth-box {
            background: var(--bg-card); padding: 30px 24px; border-radius: 20px; width: 100%; max-width: 360px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.6); border: 1px solid #2a3447; text-align: center;
        }
        .auth-box h2 { color: var(--primary); margin-bottom: 8px; font-size: 22px; }
        .auth-box p { color: var(--text-muted); font-size: 13px; margin-bottom: 20px; }
        input, select {
            width: 100%; padding: 12px 14px; margin-bottom: 14px; border-radius: 10px;
            border: 1px solid #2e384d; background: #0f131a; color: white; font-size: 15px; outline: none;
        }
        input:focus { border-color: var(--primary); }
        button {
            width: 100%; padding: 12px; border: none; border-radius: 10px; font-weight: bold;
            font-size: 15px; cursor: pointer; transition: 0.2s;
        }
        .btn-primary { background: linear-gradient(135deg, var(--primary), #0077ff); color: #000; }
        .btn-primary:active { transform: scale(0.98); }
        .btn-danger { background: var(--danger); color: white; }
        .btn-secondary { background: #2a3447; color: white; }

        /* Əsas Panellər */
        main { flex: 1; overflow-y: auto; padding: 15px; padding-bottom: 80px; }
        .panel { display: none; animation: fadeIn 0.25s ease; }
        .panel.active { display: block; }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(5px); } to { opacity: 1; transform: translateY(0); } }

        /* Alt Naviqasiya */
        nav {
            position: fixed; bottom: 0; left: 0; right: 0; height: 65px;
            background: #121722; border-top: 1px solid #2a3447;
            display: flex; justify-content: space-around; align-items: center; z-index: 50;
        }
        .nav-btn {
            background: none; border: none; color: var(--text-muted); font-size: 11px;
            display: flex; flex-direction: column; align-items: center; gap: 4px; width: auto; padding: 5px;
        }
        .nav-btn span.icon { font-size: 20px; }
        .nav-btn.active { color: var(--primary); font-weight: bold; }

        /* Kartlar və Elementlər */
        .card { background: var(--bg-card); border-radius: 14px; padding: 14px; margin-bottom: 14px; border: 1px solid #252e40; }
        .section-title { font-size: 18px; margin-bottom: 12px; color: var(--primary); display: flex; justify-content: space-between; align-items: center; }

        /* Video Bölməsi */
        video { width: 100%; border-radius: 10px; background: #000; max-height: 360px; object-fit: cover; }
        .video-actions { display: flex; gap: 10px; margin-top: 10px; }
        .video-actions button { padding: 8px; font-size: 13px; }
        .comment-list { margin-top: 10px; max-height: 120px; overflow-y: auto; font-size: 13px; background: #0f131a; padding: 8px; border-radius: 8px; }

        /* Mağaza */
        .color-grid { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
        .color-btn { width: auto; padding: 8px 12px; font-size: 12px; border-radius: 8px; color: #fff; text-shadow: 0 1px 2px #000; }
        .gift-grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin-top: 10px; }
        .gift-item { background: #0f131a; border: 1px solid #2a3447; border-radius: 10px; padding: 8px 2px; text-align: center; font-size: 20px; cursor: pointer; }
        .gift-item small { display: block; font-size: 10px; color: #ffc107; }

        /* Oyunlar */
        .game-tabs { display: flex; gap: 10px; margin-bottom: 15px; }
        .word-box { font-size: 32px; letter-spacing: 8px; text-align: center; font-weight: bold; margin: 20px 0; color: var(--primary); }

        /* İstifadəçilər & Şəxsi SMS */
        .user-row { display: flex; align-items: center; justify-content: space-between; padding: 10px; background: var(--bg-card); border-radius: 12px; margin-bottom: 8px; cursor: pointer; }
        .user-info { display: flex; align-items: center; gap: 10px; }
        .avatar { width: 42px; height: 42px; border-radius: 50%; object-fit: cover; background: #2a3447; display: flex; align-items: center; justify-content: center; font-weight: bold; }
        .status-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
        .online { background: var(--success); box-shadow: 0 0 6px var(--success); }
        .offline { background: #666; }

        /* Modal / Alt Panel */
        .modal {
            display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.8); z-index: 200;
            justify-content: center; align-items: center; padding: 15px;
        }
        .modal.active { display: flex; }
        .modal-content { background: var(--bg-panel); width: 100%; max-width: 400px; border-radius: 16px; padding: 18px; border: 1px solid #34415a; }

        /* CANLI YAYIM EKRANI */
        #live-room-overlay {
            display: none; position: fixed; inset: 0; background: #000; z-index: 500;
            flex-direction: column; justify-content: space-between;
        }
        #live-room-overlay.active { display: flex; }
        #live-video-stream, #live-remote-canvas {
            position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; z-index: 1;
        }
        #frozen-banner {
            display: none; position: absolute; inset: 0; background: rgba(0,0,0,0.85); z-index: 3;
            justify-content: center; align-items: center; font-size: 20px; font-weight: bold; color: #ffc107;
        }
        .live-top-bar {
            position: relative; z-index: 10; display: flex; justify-content: space-between; align-items: center;
            padding: 15px; background: linear-gradient(180deg, rgba(0,0,0,0.7), transparent);
        }
        .host-pill { display: flex; align-items: center; gap: 8px; background: rgba(0,0,0,0.5); padding: 5px 12px; border-radius: 20px; }
        .three-dots-btn {
            background: rgba(0,0,0,0.6); color: white; border: 1px solid rgba(255,255,255,0.2);
            width: 40px; height: 40px; border-radius: 10px; font-size: 22px; display: flex; align-items: center; justify-content: center; cursor: pointer;
        }

        /* Sağdan açılan Canlı İdarəetmə Paneli */
        #live-right-menu {
            position: fixed; top: 65px; right: -260px; width: 230px; background: rgba(20, 25, 35, 0.96);
            border: 1px solid #34415a; border-radius: 14px 0 0 14px; padding: 12px; z-index: 600;
            transition: right 0.3s ease; display: flex; flex-direction: column; gap: 8px;
        }
        #live-right-menu.open { right: 0; }
        #live-right-menu button { text-align: left; font-size: 13px; padding: 10px; background: #1e2636; color: white; border-radius: 8px; }
        #live-right-menu button.danger-opt { background: rgba(255, 71, 87, 0.2); color: #ff6b81; border: 1px solid #ff4757; }

        /* Canlı Çat və Alt Hissə */
        .live-bottom-area {
            position: relative; z-index: 10; padding: 12px;
            background: linear-gradient(0deg, rgba(0,0,0,0.85), transparent);
        }
        #live-chat-box {
            height: 180px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; margin-bottom: 10px;
        }
        .live-msg {
            background: rgba(0,0,0,0.5); padding: 6px 10px; border-radius: 12px; font-size: 13px;
            max-width: 85%; word-wrap: break-word; cursor: pointer;
        }
        .live-controls-bar { display: flex; gap: 8px; align-items: center; }
        .live-controls-bar input { margin-bottom: 0; flex: 1; background: rgba(255,255,255,0.15); border: none; color: white; }
        .icon-circle-btn { width: 42px; height: 42px; border-radius: 50%; padding: 0; font-size: 18px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }

        /* Altda açılan İstifadəçi Seçim Paneli (Long Press) */
        #user-action-sheet {
            position: fixed; bottom: -250px; left: 0; right: 0; background: #181f2c;
            border-top: 2px solid var(--primary); border-radius: 20px 20px 0 0; padding: 18px;
            z-index: 700; transition: bottom 0.25s ease;
        }
        #user-action-sheet.open { bottom: 0; }
        #user-action-sheet h4 { margin-bottom: 12px; color: var(--primary); text-align: center; }
        #user-action-sheet button { margin-bottom: 8px; }

        /* Stiker Animasiyası */
        .floating-sticker {
            position: fixed; bottom: 100px; right: 30px; font-size: 50px; z-index: 550;
            animation: floatUp 2.5s ease-out forwards; pointer-events: none;
        }
        @keyframes floatUp {
            0% { transform: translateY(0) scale(0.5); opacity: 1; }
            100% { transform: translateY(-300px) scale(1.4); opacity: 0; }
        }
    </style>
</head>
<body>

    <!-- QEYDİYYAT / GİRİŞ EKRANI -->
    <div id="auth-screen">
        <div class="auth-box">
            <h2>ORBİTA"YA XOŞ GƏLMİSİZ</h2>
            <p>Daxil olmaq üçün Nik name (max 6 hərf) və Kod (max 4 rəqəm) yazın</p>
            <input type="text" id="login-nick" maxlength="6" placeholder="Nik name (max 6 hərf)" oninput="this.value=this.value.replace(/[^a-zA-ZəöüğışçƏÖÜĞİŞÇ]/g,'')">
            <input type="password" id="login-pin" maxlength="4" inputmode="numeric" placeholder="Kod (max 4 rəqəm)" oninput="this.value=this.value.replace(/[^0-9]/g,'')">
            <button class="btn-primary" onclick="loginUser()">DAXİL OL</button>
            <p id="auth-error" style="color: #ff4757; margin-top: 10px; font-size: 13px;"></p>
        </div>
    </div>

    <!-- ÜST BAŞLIQ -->
    <header>
        <h1>ORBİTA"YA XOŞ GƏLMİSİZ</h1>
        <div class="wallet-info">
            <span class="badge-bal" id="hdr-points">0 BAL</span>
            <span class="badge-won" id="hdr-won">0 WON</span>
        </div>
    </header>

    <!-- ƏSAS BÖLMƏLƏR -->
    <main>
        <!-- 1. VİDEO BÖLMƏSİ -->
        <div id="panel-video" class="panel active">
            <div class="section-title">
                <span>🎬 Videolar</span>
                <button class="btn-primary" style="width:auto; padding:6px 12px; font-size:12px;" onclick="openModal('modal-upload-video')">+ Video Paylaş</button>
            </div>
            <div id="video-feed"></div>
        </div>

        <!-- 2. OYUN BÖLMƏSİ -->
        <div id="panel-game" class="panel">
            <div class="section-title">🎮 Oyun Mərkəzi</div>
            <div class="game-tabs">
                <button class="btn-primary" onclick="switchGame('wow')">WOW Söz Oyunu</button>
                <button class="btn-secondary" onclick="switchGame('quiz')">Sual-Cavab</button>
            </div>

            <!-- WOW Oyunu -->
            <div id="game-wow" class="card">
                <h3>WOW Söz Oyunu (+3 BAL)</h3>
                <p style="font-size:12px; color:var(--text-muted);">Çatışmayan 1 hərfi tapın:</p>
                <div class="word-box" id="wow-word-display">K _ T A B</div>
                <input type="text" id="wow-input" maxlength="1" placeholder="Hərfi yazın..." style="text-align:center; font-size:20px; text-transform:uppercase;">
                <button class="btn-primary" onclick="checkWow()">TƏSDİQLƏ</button>
            </div>

            <!-- Sual-Cavab Oyunu -->
            <div id="game-quiz" class="card" style="display:none;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <h3>Sual-Cavab (+5 BAL)</h3>
                    <span id="quiz-timer" style="color:#ff4757; font-weight:bold;">60 san</span>
                </div>
                <p id="quiz-question" style="margin:12px 0; font-size:15px; font-weight:bold;"></p>
                <p id="quiz-hint" style="font-size:12px; color:#ffc107; margin-bottom:10px;"></p>
                <input type="text" id="quiz-input" placeholder="Cavabınızı yazın...">
                <button class="btn-primary" onclick="checkQuiz()">CAVABLA</button>
            </div>
        </div>

        <!-- 3. MAĞAZA BÖLMƏSİ -->
        <div id="panel-shop" class="panel">
            <div class="section-title">🛒 Mağaza</div>
            
            <div class="card">
                <h4>A) Rəngli Nik (30 BAL)</h4>
                <div class="color-grid">
                    <button class="color-btn" style="background:#f1c40f; color:#000;" onclick="buyColor('name', '#f1c40f')">Sarı</button>
                    <button class="color-btn" style="background:#e74c3c;" onclick="buyColor('name', '#e74c3c')">Qırmızı</button>
                    <button class="color-btn" style="background:#3498db;" onclick="buyColor('name', '#3498db')">Göy</button>
                    <button class="color-btn" style="background:#9b59b6;" onclick="buyColor('name', '#9b59b6')">Bənövşəyi</button>
                    <button class="color-btn" style="background:#2ecc71;" onclick="buyColor('name', '#2ecc71')">Yaşıl</button>
                </div>
            </div>

            <div class="card">
                <h4>B) Rəngli Mesaj (30 BAL)</h4>
                <div class="color-grid">
                    <button class="color-btn" style="background:#f1c40f; color:#000;" onclick="buyColor('msg', '#f1c40f')">Sarı</button>
                    <button class="color-btn" style="background:#e74c3c;" onclick="buyColor('msg', '#e74c3c')">Qırmızı</button>
                    <button class="color-btn" style="background:#3498db;" onclick="buyColor('msg', '#3498db')">Göy</button>
                    <button class="color-btn" style="background:#9b59b6;" onclick="buyColor('msg', '#9b59b6')">Bənövşəyi</button>
                    <button class="color-btn" style="background:#2ecc71;" onclick="buyColor('msg', '#2ecc71')">Yaşıl</button>
                </div>
            </div>

            <div class="card">
                <h4>C) Hədiyyələr Kataloqu (Canlıda 10 WON)</h4>
                <p style="font-size:12px; color:var(--text-muted);">Bu hədiyyələri canlı yayımda sahibinə ata bilərsiniz:</p>
                <div class="gift-grid" id="shop-gifts-list"></div>
            </div>
        </div>

        <!-- 4. CANLI YAYIM SİYAHISI BÖLMƏSİ -->
        <div id="panel-live" class="panel">
            <div class="section-title">📡 Canlı Yayımlar</div>
            <button class="btn-danger" style="margin-bottom:15px; font-size:16px;" onclick="startLiveStream()">🔴 CANLI AÇ</button>
            <h4 style="margin-bottom:10px; color:var(--text-muted);">Aktiv Canlı Yayımlar</h4>
            <div id="active-streams-list"></div>
        </div>

        <!-- 5. PROFİL VƏ İSTİFADƏÇİLƏR BÖLMƏSİ -->
        <div id="panel-profile" class="panel">
            <div class="section-title">👤 Mənim Profilim</div>
            <div class="card" style="text-align:center;">
                <img id="my-avatar-img" src="https://via.placeholder.com/80/2a3447/ffffff?text=ORB" style="width:80px; height:80px; border-radius:50%; object-fit:cover; margin-bottom:10px;">
                <h3 id="my-profile-name">İstifadəçi</h3>
                <p style="font-size:12px; color:var(--text-muted); margin-bottom:12px;" id="my-profile-stats">0 BAL | 0 WON</p>
                
                <label class="btn-secondary" style="display:block; padding:10px; border-radius:10px; margin-bottom:8px; cursor:pointer; font-size:13px;">
                    📷 Profil Şəklini Dəyiş
                    <input type="file" accept="image/*" style="display:none;" onchange="changeAvatar(event)">
                </label>
                
                <div style="display:flex; gap:8px; margin-bottom:8px;">
                    <input type="text" id="new-nick-input" maxlength="6" placeholder="Yeni Nik (max 6)" style="margin-bottom:0;" oninput="this.value=this.value.replace(/[^a-zA-ZəöüğışçƏÖÜĞİŞÇ]/g,'')">
                    <button class="btn-primary" style="width:auto;" onclick="changeNick()">Dəyiş</button>
                </div>

                <div style="display:flex; gap:8px;">
                    <button class="btn-secondary" onclick="logoutUser()">Hesabdan Çıx</button>
                    <button class="btn-danger" onclick="deleteAccount()">Profili Sil</button>
                </div>
            </div>

            <div class="section-title" style="margin-top:20px;">👥 Bütün İstifadəçilər</div>
            <div id="all-users-list"></div>
        </div>
    </main>

    <!-- ALT NAVİQASİYA DÜYMƏLƏRİ -->
    <nav>
        <button class="nav-btn active" onclick="switchPanel('video', this)"><span class="icon">🎬</span>VİDEO</button>
        <button class="nav-btn" onclick="switchPanel('game', this)"><span class="icon">🎮</span>OYUN</button>
        <button class="nav-btn" onclick="switchPanel('shop', this)"><span class="icon">🛒</span>MAĞAZİN</button>
        <button class="nav-btn" onclick="switchPanel('live', this)"><span class="icon">📡</span>CANLI</button>
        <button class="nav-btn" onclick="switchPanel('profile', this)"><span class="icon">👤</span>PROFİL</button>
    </nav>

    <!-- VİDEO PAYLAŞMA MODALI -->
    <div id="modal-upload-video" class="modal">
        <div class="modal-content">
            <h3 style="margin-bottom:10px;">Yeni Video Paylaş</h3>
            <input type="text" id="video-title" placeholder="Video başlığı yazın...">
            <input type="file" id="video-file" accept="video/*">
            <button class="btn-primary" onclick="uploadVideo()">PAYLAŞ</button>
            <button class="btn-secondary" style="margin-top:8px;" onclick="closeModal('modal-upload-video')">Bağla</button>
        </div>
    </div>

    <!-- VİDEO GÖNDƏR (SHARE TO USER) MODALI -->
    <div id="modal-share-video" class="modal">
        <div class="modal-content">
            <h3 style="margin-bottom:10px;">Videonu İstifadəçiyə At</h3>
            <div id="share-users-list" style="max-height:200px; overflow-y:auto;"></div>
            <button class="btn-secondary" style="margin-top:10px;" onclick="closeModal('modal-share-video')">Bağla</button>
        </div>
    </div>

    <!-- ŞƏXSİ SMS VƏ İSTİFADƏÇİ PROFİLİ MODALI -->
    <div id="modal-pm" class="modal">
        <div class="modal-content" style="display:flex; flex-direction:column; height:75vh;">
            <div style="display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid #2a3447; padding-bottom:10px;">
                <div style="display:flex; align-items:center; gap:10px;">
                    <img id="pm-target-avatar" src="" style="width:40px; height:40px; border-radius:50%; object-fit:cover;">
                    <div>
                        <h4 id="pm-target-name">İstifadəçi</h4>
                        <small id="pm-target-status" style="color:var(--text-muted);"></small>
                    </div>
                </div>
                <button class="btn-danger" style="width:auto; padding:5px 10px;" onclick="closeModal('modal-pm')">X</button>
            </div>
            <div id="pm-messages" style="flex:1; overflow-y:auto; padding:10px 0; display:flex; flex-direction:column; gap:8px;"></div>
            <div style="display:flex; gap:8px;">
                <input type="text" id="pm-input" placeholder="Şəxsi SMS yazın..." style="margin-bottom:0;">
                <button class="btn-primary" style="width:auto;" onclick="sendPM()">Göndər</button>
            </div>
        </div>
    </div>

    <!-- CANLI YAYIM TAM EKRAN OTAĞI -->
    <div id="live-room-overlay">
        <video id="live-video-stream" autoplay playsinline muted></video>
        <img id="live-remote-canvas" style="display:none;">
        <div id="frozen-banner">⏸ CANLI YAYIM MÜVƏQQƏTİ DONDURULUB</div>

        <!-- Üst Bar -->
        <div class="live-top-bar">
            <div class="host-pill">
                <img id="live-host-avatar" src="" style="width:32px; height:32px; border-radius:50%; object-fit:cover;">
                <div>
                    <div id="live-host-name" style="font-weight:bold; font-size:13px;">Host</div>
                    <div style="font-size:11px; color:#ffc107;">❤️ <span id="live-likes-count">0</span> | 👁 <span id="live-views-count">1</span></div>
                </div>
            </div>
            <!-- Sağ üst küncdə alt-alta 3 düz xətt -->
            <button class="three-dots-btn" onclick="toggleLiveRightMenu()">☰</button>
        </div>

        <!-- Sağdan açılan balaca panel -->
        <div id="live-right-menu">
            <button class="danger-opt" onclick="closeOrLeaveLive()">Canlını bağla</button>
            <button id="btn-toggle-cam" class="host-only" onclick="toggleCamera()">Görüntünü bağla</button>
            <button id="btn-toggle-mic" class="host-only" onclick="toggleMic()">SƏSİ bağla</button>
            <button id="btn-toggle-chat" class="host-only" onclick="toggleLiveChat()">MESAJ YERİN bağla</button>
            <button id="btn-freeze-live" class="host-only" onclick="toggleFreezeLive()">Canlını MÜVƏQQƏTİ dondur</button>
            <button id="btn-switch-cam" class="host-only" onclick="switchCamera()">KAMERANI ÇEVİR</button>
        </div>

        <!-- Alt Çat və Hədiyyə/Bəyəni -->
        <div class="live-bottom-area">
            <div id="live-chat-box"></div>
            <div class="live-controls-bar" id="live-input-bar">
                <input type="text" id="live-chat-input" placeholder="Canlıya mesaj yaz...">
                <button class="btn-primary icon-circle-btn" onclick="sendLiveChat()">➤</button>
                <button class="btn-secondary icon-circle-btn" onclick="openModal('modal-live-stickers')">🎁</button>
                <button class="btn-danger icon-circle-btn" onclick="sendLiveLike()">❤️</button>
            </div>
        </div>
    </div>

    <!-- CANLI STİKER SEÇİM MODALI -->
    <div id="modal-live-stickers" class="modal">
        <div class="modal-content">
            <h4>Stiker At (Hər biri 10 WON)</h4>
            <div class="gift-grid" id="live-stickers-grid" style="max-height:250px; overflow-y:auto;"></div>
            <button class="btn-secondary" style="margin-top:10px;" onclick="closeModal('modal-live-stickers')">Bağla</button>
        </div>
    </div>

    <!-- MESAJ YAZAN İSTİFADƏÇİNİN ÜSTÜNƏ BASIB SAXLAYANDA ALTDA AÇILAN PANEL -->
    <div id="user-action-sheet">
        <h4 id="action-sheet-title">İstifadəçi Seçimləri</h4>
        <button class="btn-danger" onclick="actionBlockUser()">İSDİFADƏÇİNİN BLOKLA</button>
        <button class="btn-secondary" style="color:#ffc107;" onclick="actionReportUser()">İSDİFADƏÇİNIN ŞIKAYƏT ET</button>
        <button class="btn-primary" onclick="actionCopyMessage()">+1 MESAJI KOPYALA</button>
        <button class="btn-secondary" onclick="closeActionSheet()">Ləğv et</button>
    </div>

    <script>
        const socket = io();
        let currentUser = null;
        let activePmTarget = null;
        let shareVideoId = null;

        // Hədiyyə / Stiker siyahısı
        const STICKERS = [
            "😇","🤣","🫠","🤩","🤗","🤭","😜","🤔","🤤","🤠","🤒","🤕","😎","😱","🥺","🥳",
            "🫪","☠️","👻","😸","😹","🙀","🙊","🙈","💌","❤️‍🔥","💬","👋","🤘","🫶","🙏","🫰",
            "🐻","🐹","🐼","🐸","🌹","🍻","🗽","✈️","✨","🧨","🎉","🎖️","💰"
        ];

        // WOW Sözlər bazası
        const WOW_WORDS = [
            { full: "ORBİTA", masked: "O R B _ T A", ans: "İ" },
            { full: "GÜNƏŞ", masked: "G Ü N _ Ş", ans: "Ə" },
            { full: "ULDUZ", masked: "U L _ U Z", ans: "D" },
            { full: "DƏNİZ", masked: "D Ə N _ Z", ans: "İ" },
            { full: "VƏTƏN", masked: "V _ T Ə N", ans: "Ə" },
            { full: "KİTAB", masked: "K İ T _ B", ans: "A" }
        ];
        let wowIndex = 0;

        // Sual-Cavab bazası
        const QUIZ_DATA = [
            { q: "Azərbaycanın paytaxtı hansı şəhərdir?", h: "Xəzər dənizi sahilində yerləşir (B...)", a: "bakı" },
            { q: "Günəş sistemində ən böyük planet hansıdır?", h: "Adı 'Y' hərfi ilə başlayır", a: "yupiter" },
            { q: "Suyun kimyəvi formulu nədir?", h: "İki hidrogen və bir oksigen", a: "h2o" },
            { q: "1 dəqiqə neçə saniyədir?", h: "50-dən çox, 70-dən azdır", a: "60" }
        ];
        let quizIndex = 0;
        let quizTimerVal = 60;
        let quizInterval = null;

        // Canlı yayım dəyişənləri
        let currentStreamId = null;
        let isStreamHost = false;
        let localMediaStream = null;
        let facingMode = "user";
        let camEnabled = true;
        let micEnabled = true;
        let frameInterval = null;

        // Long Press dəyişənləri
        let selectedMsgUser = null;
        let selectedMsgText = "";
        let pressTimer = null;

        // Səhifə yüklənəndə stikerləri doldur
        window.onload = () => {
            const shopGrid = document.getElementById('shop-gifts-list');
            const liveGrid = document.getElementById('live-stickers-grid');
            STICKERS.forEach(s => {
                shopGrid.innerHTML += `<div class="gift-item">${s}<small>10 WON</small></div>`;
                liveGrid.innerHTML += `<div class="gift-item" onclick="sendLiveSticker('${s}')">${s}<small>10 WON</small></div>`;
            });
            loadWow();
        };

        // QEYDİYYAT VƏ GİRİŞ
        function loginUser() {
            const nick = document.getElementById('login-nick').value.trim();
            const pin = document.getElementById('login-pin').value.trim();
            const err = document.getElementById('auth-error');

            if (!nick || nick.length > 6) {
                err.innerText = "Nik name 1-6 hərf arası olmalıdır!";
                return;
            }
            if (!pin || pin.length > 4) {
                err.innerText = "Kod 1-4 rəqəm arası olmalıdır!";
                return;
            }
            socket.emit('auth_login', { nick, pin });
        }

        socket.on('auth_response', (res) => {
            if (!res.success) {
                document.getElementById('auth-error').innerText = res.message;
                return;
            }
            currentUser = res.user;
            document.getElementById('auth-screen').style.display = 'none';
            updateHeaderUI();
            startQuizTimer();
        });

        socket.on('user_updated', (user) => {
            if (currentUser && user.nick === currentUser.nick) {
                currentUser = user;
                updateHeaderUI();
            }
        });

        function updateHeaderUI() {
            if (!currentUser) return;
            document.getElementById('hdr-points').innerText = `${currentUser.points} BAL`;
            document.getElementById('hdr-won').innerText = `${currentUser.won} WON`;
            document.getElementById('my-profile-name').innerText = currentUser.nick;
            document.getElementById('my-profile-name').style.color = currentUser.name_color || '#ffffff';
            document.getElementById('my-profile-stats').innerText = `${currentUser.points} BAL | ${currentUser.won} WON`;
            if (currentUser.avatar) {
                document.getElementById('my-avatar-img').src = currentUser.avatar;
            }
        }

        // NAVİQASİYA
        function switchPanel(name, btn) {
            document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
            document.getElementById('panel-' + name).classList.add('active');
            document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
        }

        function openModal(id) { document.getElementById(id).classList.add('active'); }
        function closeModal(id) { document.getElementById(id).classList.remove('active'); }

        // 1. VİDEO BÖLMƏSİ
        function uploadVideo() {
            const title = document.getElementById('video-title').value.trim() || "Yeni Video";
            const file = document.getElementById('video-file').files[0];
            if (!file) return alert("Zəhmət olmasa video seçin!");

            const reader = new FileReader();
            reader.onload = function(e) {
                socket.emit('upload_video', {
                    author: currentUser.nick,
                    title: title,
                    data_url: e.target.result
                });
                closeModal('modal-upload-video');
                document.getElementById('video-title').value = "";
            };
            reader.readAsDataURL(file);
        }

        socket.on('videos_list', (list) => {
            const feed = document.getElementById('video-feed');
            feed.innerHTML = list.length ? "" : "<p style='color:gray; text-align:center;'>Hələ video paylaşılmayıb.</p>";
            list.slice().reverse().forEach(v => {
                const commentsHtml = v.comments.map(c => `<div><b>${c.user}:</b> ${c.text}</div>`).join('');
                feed.innerHTML += `
                    <div class="card">
                        <div style="font-weight:bold; margin-bottom:6px; color:var(--primary);">@${v.author} - ${v.title}</div>
                        <video src="${v.data_url}" controls></video>
                        <div class="video-actions">
                            <button class="btn-secondary" onclick="likeVideo('${v.id}')">❤️ Bəyən (${v.likes.length})</button>
                            <button class="btn-secondary" onclick="openShareVideo('${v.id}')">📤 İstifadəçiyə At</button>
                        </div>
                        <div class="comment-list">${commentsHtml || '<small style="color:gray;">Yorum yoxdur</small>'}</div>
                        <div style="display:flex; gap:6px; margin-top:8px;">
                            <input type="text" id="comm-${v.id}" placeholder="Yorum yaz..." style="margin-bottom:0; padding:8px;">
                            <button class="btn-primary" style="width:auto; padding:8px 12px;" onclick="commentVideo('${v.id}')">Yaz</button>
                        </div>
                    </div>
                `;
            });
        });

        function likeVideo(vid) { socket.emit('like_video', { vid, user: currentUser.nick }); }
        function commentVideo(vid) {
            const inp = document.getElementById('comm-' + vid);
            if (!inp.value.trim()) return;
            socket.emit('comment_video', { vid, user: currentUser.nick, text: inp.value.trim() });
            inp.value = "";
        }

        function openShareVideo(vid) {
            shareVideoId = vid;
            openModal('modal-share-video');
        }

        // 2. OYUNLAR (WOW & SUAL-CAVAB)
        function switchGame(type) {
            document.getElementById('game-wow').style.display = type === 'wow' ? 'block' : 'none';
            document.getElementById('game-quiz').style.display = type === 'quiz' ? 'block' : 'none';
        }

        function loadWow() {
            const item = WOW_WORDS[wowIndex % WOW_WORDS.length];
            document.getElementById('wow-word-display').innerText = item.masked;
            document.getElementById('wow-input').value = "";
        }

        function checkWow() {
            const val = document.getElementById('wow-input').value.trim().toUpperCase();
            const item = WOW_WORDS[wowIndex % WOW_WORDS.length];
            if (val === item.ans) {
                alert(`Təbriklər! Söz: ${item.full}. +3 BAL qazandınız!`);
                socket.emit('add_points', { nick: currentUser.nick, points: 3 });
                wowIndex++;
                loadWow();
            } else {
                alert("Səhv hərfdir, yenidən yoxlayın!");
            }
        }

        function startQuizTimer() {
            loadQuiz();
            clearInterval(quizInterval);
            quizInterval = setInterval(() => {
                quizTimerVal--;
                document.getElementById('quiz-timer').innerText = quizTimerVal + " san";
                if (quizTimerVal <= 0) {
                    quizIndex++;
                    loadQuiz();
                }
            }, 1000);
        }

        function loadQuiz() {
            quizTimerVal = 60;
            const q = QUIZ_DATA[quizIndex % QUIZ_DATA.length];
            document.getElementById('quiz-question').innerText = q.q;
            document.getElementById('quiz-hint').innerText = "İpucu: " + q.h;
            document.getElementById('quiz-input').value = "";
        }

        function checkQuiz() {
            const val = document.getElementById('quiz-input').value.trim().toLowerCase();
            const q = QUIZ_DATA[quizIndex % QUIZ_DATA.length];
            if (val === q.a) {
                alert("Düzgün cavab! +5 BAL qazandınız!");
                socket.emit('add_points', { nick: currentUser.nick, points: 5 });
                quizIndex++;
                loadQuiz();
            } else {
                alert("Cavab yanlışdır!");
            }
        }

        // 3. MAĞAZA
        function buyColor(type, color) {
            if (currentUser.points < 30) {
                alert("Kifayət qədər BAL yoxdur (30 BAL lazımdır)!");
                return;
            }
            socket.emit('buy_color', { nick: currentUser.nick, type, color });
            alert("Rəng uğurla alındı və aktivləşdirildi!");
        }

        // 4. PROFİL VƏ İSTİFADƏÇİLƏR & ŞƏXSİ SMS
        function changeAvatar(e) {
            const file = e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = (ev) => {
                socket.emit('update_profile', { nick: currentUser.nick, avatar: ev.target.result });
            };
            reader.readAsDataURL(file);
        }

        function changeNick() {
            const newNick = document.getElementById('new-nick-input').value.trim();
            if (!newNick || newNick.length > 6) return alert("Yeni ad 1-6 hərf olmalıdır!");
            socket.emit('change_nick', { oldNick: currentUser.nick, newNick });
        }

        socket.on('nick_changed', (res) => {
            if (!res.success) return alert(res.message);
            currentUser.nick = res.newNick;
            updateHeaderUI();
            alert("Adınız dəyişdirildi!");
        });

        function logoutUser() { location.reload(); }
        function deleteAccount() {
            if (confirm("Profilinizi birdəfəlik silmək istədiyinizə əminsiniz?")) {
                socket.emit('delete_account', { nick: currentUser.nick });
                location.reload();
            }
        }

        socket.on('all_users', (list) => {
            const container = document.getElementById('all-users-list');
            const shareList = document.getElementById('share-users-list');
            container.innerHTML = "";
            shareList.innerHTML = "";

            list.forEach(u => {
                const statusBadge = u.online ? '<span class="status-dot online"></span> Aktiv' : '<span class="status-dot offline"></span> Deaktiv';
                const av = u.avatar || 'https://via.placeholder.com/42/2a3447/ffffff?text=' + u.nick[0];
                
                container.innerHTML += `
                    <div class="user-row" onclick="openPM('${u.nick}', '${av}', ${u.online})">
                        <div class="user-info">
                            <img src="${av}" class="avatar">
                            <div>
                                <div style="font-weight:bold; color:${u.name_color || '#fff'}">${u.nick}</div>
                                <small style="color:var(--text-muted);">${statusBadge}</small>
                            </div>
                        </div>
                        <button class="btn-primary" style="width:auto; padding:6px 12px; font-size:12px;">SMS Yaz</button>
                    </div>
                `;

                if (currentUser && u.nick !== currentUser.nick) {
                    shareList.innerHTML += `
                        <div class="user-row" onclick="sendVideoToUser('${u.nick}')">
                            <span>${u.nick}</span>
                            <button class="btn-primary" style="width:auto; padding:4px 10px; font-size:12px;">Göndər</button>
                        </div>
                    `;
                }
            });
        });

        function sendVideoToUser(targetNick) {
            socket.emit('send_pm', {
                sender: currentUser.nick,
                receiver: targetNick,
                text: `🎬 Sizə video göndərdi (Video ID: ${shareVideoId.slice(0,5)})`,
                color: currentUser.msg_color || '#00d2ff'
            });
            closeModal('modal-share-video');
            alert(`Video ${targetNick} adlı istifadəçiyə göndərildi!`);
        }

        function openPM(targetNick, avatar, isOnline) {
            if (targetNick === currentUser.nick) return;
            activePmTarget = targetNick;
            document.getElementById('pm-target-name').innerText = targetNick;
            document.getElementById('pm-target-avatar').src = avatar;
            document.getElementById('pm-target-status').innerText = isOnline ? "🟢 Onlayn" : "⚪ Oflayn";
            openModal('modal-pm');
            socket.emit('get_pm_history', { user1: currentUser.nick, user2: targetNick });
        }

        function sendPM() {
            const inp = document.getElementById('pm-input');
            if (!inp.value.trim() || !activePmTarget) return;
            socket.emit('send_pm', {
                sender: currentUser.nick,
                receiver: activePmTarget,
                text: inp.value.trim(),
                color: currentUser.msg_color || '#ffffff'
            });
            inp.value = "";
        }

        socket.on('pm_history', (data) => {
            if (data.partner !== activePmTarget) return;
            const box = document.getElementById('pm-messages');
            box.innerHTML = "";
            data.messages.forEach(m => {
                const isMe = m.sender === currentUser.nick;
                box.innerHTML += `
                    <div style="align-self:${isMe ? 'flex-end' : 'flex-start'}; background:${isMe ? '#1f3a52' : '#252e40'}; padding:8px 12px; border-radius:12px; max-width:80%;">
                        <small style="color:var(--primary); display:block;">${m.sender}</small>
                        <span style="color:${m.color}">${m.text}</span>
                    </div>
                `;
            });
            box.scrollTop = box.scrollHeight;
        });

        // ==========================================
        // 5. CANLI YAYIM SİSTEMİ (TAM FUNKSİONAL)
        // ==========================================
        socket.on('streams_list', (streams) => {
            const list = document.getElementById('active-streams-list');
            const keys = Object.keys(streams);
            list.innerHTML = keys.length ? "" : "<p style='color:gray;'>Hazırda aktiv canlı yayım yoxdur.</p>";
            keys.forEach(id => {
                const s = streams[id];
                list.innerHTML += `
                    <div class="card" style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <div style="font-weight:bold; color:#ff4757;">🔴 ${s.host} Canlıdadır</div>
                            <small style="color:var(--text-muted);">👁 ${s.views} izləyici | ❤️ ${s.likes} bəyəni</small>
                        </div>
                        <button class="btn-primary" style="width:auto; padding:8px 14px;" onclick="joinLiveStream('${id}')">İzlə</button>
                    </div>
                `;
            });
        });

        async function startLiveStream() {
            try {
                localMediaStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facingMode }, audio: true });
                const videoEl = document.getElementById('live-video-stream');
                videoEl.srcObject = localMediaStream;
                videoEl.style.display = 'block';
                document.getElementById('live-remote-canvas').style.display = 'none';

                isStreamHost = true;
                currentStreamId = currentUser.nick;
                camEnabled = true;
                micEnabled = true;

                document.querySelectorAll('.host-only').forEach(el => el.style.display = 'block');
                document.getElementById('live-host-name').innerText = currentUser.nick;
                document.getElementById('live-host-avatar').src = currentUser.avatar || 'https://via.placeholder.com/32';
                document.getElementById('live-chat-box').innerHTML = "";
                document.getElementById('live-room-overlay').classList.add('active');

                socket.emit('start_stream', {
                    stream_id: currentStreamId,
                    host: currentUser.nick,
                    host_avatar: currentUser.avatar || 'https://via.placeholder.com/32'
                });

                // Video kadrlarını və səsi digər istifadəçilərə ötürmək üçün yayım dövrü
                startBroadcastingFrames();
            } catch (err) {
                alert("Kamera və ya mikrofona icazə verilmədi: " + err.message);
            }
        }

        function startBroadcastingFrames() {
            const videoEl = document.getElementById('live-video-stream');
            const canvas = document.createElement('canvas');
            const ctx = canvas.getContext('2d');

            clearInterval(frameInterval);
            frameInterval = setInterval(() => {
                if (!isStreamHost || !camEnabled || videoEl.readyState < 2) return;
                canvas.width = 320;
                canvas.height = 480;
                ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
                const frameData = canvas.toDataURL('image/jpeg', 0.45);
                socket.emit('stream_frame', { stream_id: currentStreamId, frame: frameData });
            }, 150);

            // Real-time səs ötürülməsi (MediaRecorder ilə kiçik audio paketlər)
            if (localMediaStream.getAudioTracks().length > 0) {
                const audioStream = new MediaStream(localMediaStream.getAudioTracks());
                const mediaRecorder = new MediaRecorder(audioStream);
                mediaRecorder.ondataavailable = (e) => {
                    if (e.data.size > 0 && isStreamHost && micEnabled) {
                        const reader = new FileReader();
                        reader.onloadend = () => {
                            socket.emit('stream_audio', { stream_id: currentStreamId, audio: reader.result });
                        };
                        reader.readAsDataURL(e.data);
                    }
                };
                mediaRecorder.start(500);
            }
        }

        function joinLiveStream(streamId) {
            isStreamHost = false;
            currentStreamId = streamId;
            document.getElementById('live-video-stream').style.display = 'none';
            document.getElementById('live-remote-canvas').style.display = 'block';
            document.querySelectorAll('.host-only').forEach(el => el.style.display = 'none');
            document.getElementById('live-chat-box').innerHTML = "";
            document.getElementById('live-room-overlay').classList.add('active');

            socket.emit('join_stream', { stream_id: streamId, user: currentUser.nick });
        }

        socket.on('stream_state', (data) => {
            if (data.stream_id !== currentStreamId) return;
            document.getElementById('live-host-name').innerText = data.host;
            document.getElementById('live-host-avatar').src = data.host_avatar;
            document.getElementById('live-likes-count').innerText = data.likes;
            document.getElementById('live-views-count').innerText = data.views;
            document.getElementById('frozen-banner').style.display = data.frozen ? 'flex' : 'none';
            document.getElementById('live-input-bar').style.display = data.chat_enabled ? 'flex' : 'none';
        });

        socket.on('receive_frame', (data) => {
            if (!isStreamHost && data.stream_id === currentStreamId) {
                document.getElementById('live-remote-canvas').src = data.frame;
            }
        });

        socket.on('receive_audio', (data) => {
            if (!isStreamHost && data.stream_id === currentStreamId) {
                const audio = new Audio(data.audio);
                audio.play().catch(() => {});
            }
        });

        // Sağ üst 3 xətt menyusu və düymələri
        function toggleLiveRightMenu() {
            document.getElementById('live-right-menu').classList.toggle('open');
        }

        function closeOrLeaveLive() {
            toggleLiveRightMenu();
            if (isStreamHost) {
                clearInterval(frameInterval);
                if (localMediaStream) localMediaStream.getTracks().forEach(t => t.stop());
                socket.emit('end_stream', { stream_id: currentStreamId });
            } else {
                socket.emit('leave_stream', { stream_id: currentStreamId, user: currentUser.nick });
            }
            document.getElementById('live-room-overlay').classList.remove('active');
            currentStreamId = null;
        }

        socket.on('stream_ended', (data) => {
            if (data.stream_id === currentStreamId) {
                alert("Canlı yayım başa çatdı!");
                document.getElementById('live-room-overlay').classList.remove('active');
                currentStreamId = null;
            }
        });

        function toggleCamera() {
            camEnabled = !camEnabled;
            if (localMediaStream) localMediaStream.getVideoTracks().forEach(t => t.enabled = camEnabled);
            document.getElementById('btn-toggle-cam').innerText = camEnabled ? "Görüntünü bağla" : "Görüntünü aç";
            toggleLiveRightMenu();
        }

        function toggleMic() {
            micEnabled = !micEnabled;
            if (localMediaStream) localMediaStream.getAudioTracks().forEach(t => t.enabled = micEnabled);
            document.getElementById('btn-toggle-mic').innerText = micEnabled ? "SƏSİ bağla" : "SƏSİ aç";
            toggleLiveRightMenu();
        }

        function toggleLiveChat() {
            socket.emit('toggle_stream_chat', { stream_id: currentStreamId });
            toggleLiveRightMenu();
        }

        function toggleFreezeLive() {
            socket.emit('toggle_stream_freeze', { stream_id: currentStreamId });
            toggleLiveRightMenu();
        }

        async function switchCamera() {
            facingMode = facingMode === "user" ? "environment" : "user";
            if (localMediaStream) localMediaStream.getTracks().forEach(t => t.stop());
            localMediaStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facingMode }, audio: true });
            document.getElementById('live-video-stream').srcObject = localMediaStream;
            toggleLiveRightMenu();
        }

        // Canlı Mesajlaşma və Long Press (Basıb saxlama)
        function sendLiveChat() {
            const inp = document.getElementById('live-chat-input');
            if (!inp.value.trim()) return;
            socket.emit('live_chat_msg', {
                stream_id: currentStreamId,
                user: currentUser.nick,
                name_color: currentUser.name_color || '#00d2ff',
                msg_color: currentUser.msg_color || '#ffffff',
                text: inp.value.trim()
            });
            inp.value = "";
        }

        socket.on('new_live_msg', (data) => {
            if (data.stream_id !== currentStreamId) return;
            if (currentUser.blocked && currentUser.blocked.includes(data.user)) return;

            const box = document.getElementById('live-chat-box');
            const msgDiv = document.createElement('div');
            msgDiv.className = 'live-msg';
            msgDiv.innerHTML = `<b style="color:${data.name_color}">${data.user}:</b> <span style="color:${data.msg_color}">${data.text}</span>`;

            // Basıb saxlama (Touch və Mouse dəstəyi)
            const startPress = () => {
                pressTimer = setTimeout(() => {
                    openUserActionSheet(data.user, data.text);
                }, 600);
            };
            const cancelPress = () => clearTimeout(pressTimer);

            msgDiv.addEventListener('touchstart', startPress);
            msgDiv.addEventListener('touchend', cancelPress);
            msgDiv.addEventListener('mousedown', startPress);
            msgDiv.addEventListener('mouseup', cancelPress);

            box.appendChild(msgDiv);
            box.scrollTop = box.scrollHeight;
        });

        function openUserActionSheet(user, text) {
            selectedMsgUser = user;
            selectedMsgText = text;
            document.getElementById('action-sheet-title').innerText = `@${user} - Seçimlər`;
            document.getElementById('user-action-sheet').classList.add('open');
        }

        function closeActionSheet() {
            document.getElementById('user-action-sheet').classList.remove('open');
        }

        function actionBlockUser() {
            if (!currentUser.blocked) currentUser.blocked = [];
            currentUser.blocked.push(selectedMsgUser);
            alert(`${selectedMsgUser} bloklandı! Artıq onun mesajlarını görməyəcəksiniz.`);
            closeActionSheet();
        }

        function actionReportUser() {
            alert(`${selectedMsgUser} adlı istifadəçi şikayət edildi. Administrasiya yoxlayacaq.`);
            closeActionSheet();
        }

        function actionCopyMessage() {
            navigator.clipboard.writeText(selectedMsgText);
            alert("Mesaj kopyalandı: " + selectedMsgText);
            closeActionSheet();
        }

        // Canlı Bəyəni (Hər 100 bəyəni = 10 WON) və Stiker (10 WON)
        function sendLiveLike() {
            socket.emit('live_like', { stream_id: currentStreamId });
            spawnFloatingEmoji("❤️");
        }

        function sendLiveSticker(sticker) {
            if (currentUser.won < 10) {
                alert("Stiker atmaq üçün balansınızda ən azı 10 WON olmalıdır!");
                return;
            }
            socket.emit('send_live_sticker', {
                stream_id: currentStreamId,
                sender: currentUser.nick,
                sticker: sticker
            });
            closeModal('modal-live-stickers');
        }

        socket.on('live_sticker_received', (data) => {
            if (data.stream_id !== currentStreamId) return;
            spawnFloatingEmoji(data.sticker);
            const box = document.getElementById('live-chat-box');
            box.innerHTML += `<div class="live-msg" style="background:rgba(255,193,7,0.25); border:1px solid #ffc107;">🎁 <b>${data.sender}</b> canlı sahibinə ${data.sticker} göndərdi! (+10 WON)</div>`;
            box.scrollTop = box.scrollHeight;
        });

        function spawnFloatingEmoji(emoji) {
            const el = document.createElement('div');
            el.className = 'floating-sticker';
            el.innerText = emoji;
            document.body.appendChild(el);
            setTimeout(() => el.remove(), 2500);
        }
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

def broadcast_users():
    user_list = []
    for nick, data in users.items():
        user_list.append({
            'nick': nick,
            'avatar': data['avatar'],
            'online': data['online'],
            'name_color': data['name_color']
        })
    socketio.emit('all_users', user_list)

@socketio.on('auth_login')
def handle_login(data):
    nick = data.get('nick', '').strip()
    pin = data.get('pin', '').strip()

    if len(nick) == 0 or len(nick) > 6 or not nick.isalpha():
        emit('auth_response', {'success': False, 'message': 'Nik name maksimum 6 hərf olmalıdır!'})
        return
    if len(pin) == 0 or len(pin) > 4 or not pin.isdigit():
        emit('auth_response', {'success': False, 'message': 'Kod maksimum 4 rəqəm olmalıdır!'})
        return

    if nick in users:
        if users[nick]['pin'] == pin:
            users[nick]['online'] = True
            users[nick]['sid'] = request.sid
            emit('auth_response', {'success': True, 'user': {**users[nick], 'nick': nick}})
        else:
            emit('auth_response', {'success': False, 'message': 'Bu Nik name artıq tutulub və ya kod səhvdir!'})
    else:
        # Yeni qeydiyyat (Test üçün başlanğıc 50 WON və 30 BAL verilir ki, mağaza və stikerlər yoxlanıla bilsin)
        users[nick] = {
            'pin': pin,
            'avatar': '',
            'points': 30,
            'won': 50,
            'name_color': '#ffffff',
            'msg_color': '#ffffff',
            'online': True,
            'sid': request.sid
        }
        emit('auth_response', {'success': True, 'user': {**users[nick], 'nick': nick}})

    broadcast_users()
    emit('videos_list', videos)
    emit('streams_list', active_streams)

@socketio.on('disconnect')
def handle_disconnect():
    for nick, data in users.items():
        if data.get('sid') == request.sid:
            data['online'] = False
            break
    broadcast_users()

# Video əməliyyatları
@socketio.on('upload_video')
def handle_upload_video(data):
    videos.append({
        'id': str(uuid.uuid4()),
        'author': data['author'],
        'title': data['title'],
        'data_url': data['data_url'],
        'likes': [],
        'comments': []
    })
    socketio.emit('videos_list', videos)

@socketio.on('like_video')
def handle_like_video(data):
    for v in videos:
        if v['id'] == data['vid']:
            if data['user'] not in v['likes']:
                v['likes'].append(data['user'])
            break
    socketio.emit('videos_list', videos)

@socketio.on('comment_video')
def handle_comment_video(data):
    for v in videos:
        if v['id'] == data['vid']:
            v['comments'].append({'user': data['user'], 'text': data['text']})
            break
    socketio.emit('videos_list', videos)

# Oyun və Mağaza
@socketio.on('add_points')
def handle_add_points(data):
    nick = data['nick']
    if nick in users:
        users[nick]['points'] += data['points']
        emit('user_updated', {**users[nick], 'nick': nick})

@socketio.on('buy_color')
def handle_buy_color(data):
    nick = data['nick']
    if nick in users and users[nick]['points'] >= 30:
        users[nick]['points'] -= 30
        if data['type'] == 'name':
            users[nick]['name_color'] = data['color']
        else:
            users[nick]['msg_color'] = data['color']
        emit('user_updated', {**users[nick], 'nick': nick})
        broadcast_users()

# Profil
@socketio.on('update_profile')
def handle_update_profile(data):
    nick = data['nick']
    if nick in users:
        users[nick]['avatar'] = data['avatar']
        emit('user_updated', {**users[nick], 'nick': nick})
        broadcast_users()

@socketio.on('change_nick')
def handle_change_nick(data):
    old_nick = data['oldNick']
    new_nick = data['newNick']
    if new_nick in users:
        emit('nick_changed', {'success': False, 'message': 'Bu ad artıq istifadə olunur!'})
        return
    if old_nick in users:
        users[new_nick] = users.pop(old_nick)
        emit('nick_changed', {'success': True, 'newNick': new_nick})
        broadcast_users()

@socketio.on('delete_account')
def handle_delete_account(data):
    nick = data['nick']
    if nick in users:
        del users[nick]
        broadcast_users()

# Şəxsi SMS
@socketio.on('get_pm_history')
def handle_get_pm(data):
    key = "_".join(sorted([data['user1'], data['user2']]))
    emit('pm_history', {'partner': data['user2'], 'messages': private_messages.get(key, [])})

@socketio.on('send_pm')
def handle_send_pm(data):
    key = "_".join(sorted([data['sender'], data['receiver']]))
    if key not in private_messages:
        private_messages[key] = []
    private_messages[key].append({
        'sender': data['sender'],
        'text': data['text'],
        'color': data['color'],
        'time': datetime.now().strftime("%H:%M")
    })
    # Hər iki tərəfə yenilənmə göndər
    for u in [data['sender'], data['receiver']]:
        if u in users and users[u].get('sid'):
            partner = data['receiver'] if u == data['sender'] else data['sender']
            socketio.emit('pm_history', {'partner': partner, 'messages': private_messages[key]}, room=users[u]['sid'])

# CANLI YAYIM SOCKET HADİSƏLƏRİ
@socketio.on('start_stream')
def handle_start_stream(data):
    sid = data['stream_id']
    join_room(sid)
    active_streams[sid] = {
        'stream_id': sid,
        'host': data['host'],
        'host_avatar': data['host_avatar'],
        'likes': 0,
        'views': 1,
        'frozen': False,
        'chat_enabled': True
    }
    socketio.emit('streams_list', active_streams)
    socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('join_stream')
def handle_join_stream(data):
    sid = data['stream_id']
    if sid in active_streams:
        join_room(sid)
        active_streams[sid]['views'] += 1
        socketio.emit('streams_list', active_streams)
        socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('leave_stream')
def handle_leave_stream(data):
    sid = data['stream_id']
    if sid in active_streams:
        leave_room(sid)
        active_streams[sid]['views'] = max(1, active_streams[sid]['views'] - 1)
        socketio.emit('streams_list', active_streams)
        socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('end_stream')
def handle_end_stream(data):
    sid = data['stream_id']
    if sid in active_streams:
        del active_streams[sid]
        socketio.emit('stream_ended', {'stream_id': sid}, room=sid)
        socketio.emit('streams_list', active_streams)

@socketio.on('stream_frame')
def handle_stream_frame(data):
    sid = data['stream_id']
    if sid in active_streams and not active_streams[sid]['frozen']:
        emit('receive_frame', data, room=sid, include_self=False)

@socketio.on('stream_audio')
def handle_stream_audio(data):
    sid = data['stream_id']
    if sid in active_streams and not active_streams[sid]['frozen']:
        emit('receive_audio', data, room=sid, include_self=False)

@socketio.on('toggle_stream_chat')
def handle_toggle_chat(data):
    sid = data['stream_id']
    if sid in active_streams:
        active_streams[sid]['chat_enabled'] = not active_streams[sid]['chat_enabled']
        socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('toggle_stream_freeze')
def handle_toggle_freeze(data):
    sid = data['stream_id']
    if sid in active_streams:
        active_streams[sid]['frozen'] = not active_streams[sid]['frozen']
        socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('live_chat_msg')
def handle_live_chat_msg(data):
    sid = data['stream_id']
    if sid in active_streams and active_streams[sid]['chat_enabled']:
        socketio.emit('new_live_msg', data, room=sid)

@socketio.on('live_like')
def handle_live_like(data):
    sid = data['stream_id']
    if sid in active_streams:
        active_streams[sid]['likes'] += 1
        # Hər 100 bəyəni gələndə canlı sahibi 10 Won qazanır
        if active_streams[sid]['likes'] % 100 == 0:
            host = active_streams[sid]['host']
            if host in users:
                users[host]['won'] += 10
                if users[host].get('sid'):
                    socketio.emit('user_updated', {**users[host], 'nick': host}, room=users[host]['sid'])
        socketio.emit('stream_state', active_streams[sid], room=sid)

@socketio.on('send_live_sticker')
def handle_send_sticker(data):
    sid = data['stream_id']
    sender = data['sender']
    if sid in active_streams and sender in users and users[sender]['won'] >= 10:
        users[sender]['won'] -= 10
        host = active_streams[sid]['host']
        if host in users:
            users[host]['won'] += 10
            if users[host].get('sid'):
                socketio.emit('user_updated', {**users[host], 'nick': host}, room=users[host]['sid'])
        emit('user_updated', {**users[sender], 'nick': sender})
        socketio.emit('live_sticker_received', data, room=sid)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    socketio.run(app, host='0.0.0.0', port=port, debug=True)

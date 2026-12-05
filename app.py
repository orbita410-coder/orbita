import os
import random
from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify
import psycopg2
import psycopg2.extras
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "orbita-super-secret-key-12345")

def get_db_connection():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is not set!")
    conn = psycopg2.connect(database_url, sslmode='require')
    return conn

# ---- COMMON STYLES AND TEMPLATES ----
COMMON_STYLE = """
<style>
    body {
        margin: 0;
        background-color: #09090b;
        color: #f4f4f5;
        font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
        display: flex;
        flex-direction: column;
        min-height: 100vh;
    }
    .main-header {
        background: rgba(24, 24, 27, 0.95);
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        padding: 12px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        box-sizing: border-box;
    }
    .brand-logo {
        font-size: 20px;
        font-weight: 900;
        color: #f97316;
        text-decoration: none;
        letter-spacing: 0.5px;
    }
    .nav-links {
        display: flex;
        gap: 16px;
        align-items: center;
    }
    .nav-link {
        color: #d4d4d8;
        text-decoration: none;
        font-size: 14px;
        font-weight: 600;
        transition: color 0.2s;
    }
    .nav-link:hover { color: #f97316; }
</style>
"""

def get_header_template(has_unread_notifs=False):
    notif_badge = ' <span style="color:#ef4444;">●</span>' if has_unread_notifs else ''
    return f'''
    <header class="main-header">
        <a href="/" class="brand-logo">WİN_WİD</a>
        <nav class="nav-links">
            <a href="/" class="nav-link">Əsas Səhifə</a>
            <a href="/oyun" class="nav-link">Oyunlar 🎮</a>
            <a href="/bildirisler" class="nav-link">Bildirişlər{notif_badge}</a>
            <a href="/profil" class="nav-link">Profil</a>
            <a href="/logout" class="nav-link" style="color:#ef4444;">Çıxış</a>
        </nav>
    </header>
    '''

@app.route('/')
def index():
    if 'user' not in session:
        return render_template_string('''
        <!DOCTYPE html>
        <html lang="az">
        <head>
            <meta charset="UTF-8">
            <title>WİN_WİD - Giriş</title>
            ''' + COMMON_STYLE + '''
            <style>
                .login-wrapper {
                    flex: 1;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    padding: 20px;
                }
                .login-card {
                    background: rgba(24, 24, 27, 0.95);
                    border: 1px solid rgba(249, 115, 22, 0.4);
                    border-radius: 20px;
                    padding: 30px;
                    width: 100%;
                    max-width: 380px;
                    box-shadow: 0 20px 40px rgba(0,0,0,0.8);
                    text-align: center;
                }
                .login-input {
                    width: 100%;
                    padding: 12px;
                    background: #09090b;
                    border: 1px solid #f97316;
                    border-radius: 12px;
                    color: #fff;
                    font-size: 16px;
                    margin: 15px 0;
                    box-sizing: border-box;
                    text-align: center;
                }
                .login-btn {
                    width: 100%;
                    padding: 12px;
                    background: linear-gradient(135deg, #f97316, #ea580c);
                    color: #fff;
                    border: none;
                    border-radius: 12px;
                    font-weight: 700;
                    font-size: 16px;
                    cursor: pointer;
                }
            </style>
        </head>
        <body>
            <div class="login-wrapper">
                <div class="login-card">
                    <h2 style="color: #f97316; margin-top:0;">WİN_WİD-ə Xoş Gəlmisiniz</h2>
                    <form method="POST">
                        <input type="text" name="nickname" class="login-input" placeholder="Ləqəbinizi daxil edin" required>
                        <button type="submit" class="login-btn">Daxil Ol 🚀</button>
                    </form>
                </div>
            </div>
        </body>
        </html>
        ''')
    return redirect(url_for('oyun'))

@app.route('/', methods=['POST'])
def index_post():
    nickname = request.form.get('nickname', '').strip()
    if nickname:
        session['user'] = nickname
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("CREATE TABLE IF NOT EXISTS users (id SERIAL PRIMARY KEY, nickname VARCHAR(100) UNIQUE, points INT DEFAULT 0)")
            cursor.execute("CREATE TABLE IF NOT EXISTS notifications (id SERIAL PRIMARY KEY, username VARCHAR(100), message TEXT, is_read INT DEFAULT 0)")
            cursor.execute("INSERT INTO users (nickname, points) VALUES (%s, 0) ON CONFLICT (nickname) DO NOTHING", (nickname,))
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"DB Error: {e}")
    return redirect(url_for('oyun'))

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('index'))

@app.route('/profil')
def profil():
    if 'user' not in session:
        return redirect(url_for('index'))
    current_user = session['user']
    user_points = 0
    has_unread_notifs = False
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT points FROM users WHERE nickname = %s", (current_user,))
        res = cursor.fetchone()
        user_points = res[0] if res and res[0] is not None else 0
        cursor.execute("SELECT id FROM notifications WHERE username = %s AND is_read = 0", (current_user,))
        has_unread_notifs = cursor.fetchone() is not None
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Profil DB error: {e}")

    header_html = get_header_template(has_unread_notifs)
    return render_template_string('''
    <!DOCTYPE html>
    <html lang="az">
    <head>
        <meta charset="UTF-8">
        <title>Profil - WİN_WİD</title>
        ''' + COMMON_STYLE + '''
    </head>
    <body>
        {{ header|safe }}
        <div style="flex:1; display:flex; justify-content:center; align-items:center; padding:20px;">
            <div style="background:rgba(24,24,27,0.95); border:1px solid rgba(249,115,22,0.4); border-radius:20px; padding:30px; width:100%; max-width:400px; text-align:center;">
                <h2 style="color:#f97316; margin-top:0;">👤 İstifadəçi Profili</h2>
                <p style="font-size:18px; color:#d4d4d8;">Ləqəb: <b>{{ user }}</b></p>
                <div style="background:#09090b; border:1px solid #f97316; border-radius:14px; padding:15px; margin:20px 0;">
                    <span style="font-size:20px; font-weight:800; color:#fbbf24;">💰 Balans: {{ points }} WON</span>
                </div>
            </div>
        </div>
    </body>
    </html>
    ''', header=header_html, user=current_user, points=user_points)

@app.route('/bildirisler')
def bildirisler():
    if 'user' not in session:
        return redirect(url_for('index'))
    current_user = session['user']
    notifs = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, message, is_read FROM notifications WHERE username = %s ORDER BY id DESC", (current_user,))
        notifs = cursor.fetchall()
        cursor.execute("UPDATE notifications SET is_read = 1 WHERE username = %s", (current_user,))
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Bildirişlər DB error: {e}")

    header_html = get_header_template(False)
    notifs_html = "".join([f'<div style="background:#09090b; border:1px solid rgba(255,255,255,0.1); padding:12px; border-radius:10px; margin-bottom:10px; color:#d4d4d8;">{n[1]}</div>' for n in notifs]) if notifs else '<p style="color:#a1a1aa; text-align:center;">Heç bir bildirişiniz yoxdur.</p>'

    return render_template_string('''
    <!DOCTYPE html>
    <html lang="az">
    <head>
        <meta charset="UTF-8">
        <title>Bildirişlər - WİN_WİD</title>
        ''' + COMMON_STYLE + '''
    </head>
    <body>
        {{ header|safe }}
        <div style="flex:1; display:flex; justify-content:center; padding:20px;">
            <div style="background:rgba(24,24,27,0.95); border:1px solid rgba(249,115,22,0.4); border-radius:20px; padding:25px; width:100%; max-width:600px;">
                <h2 style="color:#f97316; margin-top:0; text-align:center;">🔔 Bildirişlər</h2>
                <div style="margin-top:20px;">{{ notifs_html|safe }}</div>
            </div>
        </div>
    </body>
    </html>
    ''', header=header_html, notifs_html=notifs_html)


# =====================================================================
# YENİ OYUN MODULU (15 OYUN)
# =====================================================================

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

            // 1. SÖZ OVÇUSU (WOW)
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

            // 2. ZƏKA YARIŞI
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

            // 3. MİNA SAHƏSİ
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

            // 4. GİZLİ KOD (1-100)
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

            // 5. DAŞ, KAĞIZ, QAYÇI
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

            // 6. İLDİRIM RİYAZİYYAT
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

            // 7. RƏNG TƏLƏSİ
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

            // 8. QIZIL SİKKƏ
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

            // 9. YADDAŞ MATRİSİ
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

            // 10. KOSMİK REFLEKS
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

            // 11. QAÇ QAZAN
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

            // 12. HƏDƏF VURAN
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

            // 13. RƏQƏM SIRASI (1-12)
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

            // 14. KASA QIFILI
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

            // 15. METEOR YAĞIŞI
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
    if 'user' not in session:
        return jsonify({'success': False, 'error': 'Giriş edilməyib'}), 401

    current_user = session['user']
    data = request.get_json(silent=True) or {}

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT points FROM users WHERE nickname = %s", (current_user,))
    row = cursor.fetchone()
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

    cursor.execute("UPDATE users SET points = %s WHERE nickname = %s", (new_points, current_user))
    conn.commit()
    cursor.close()
    conn.close()

    return jsonify({'success': True, 'new_points': new_points})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)

#-----create by siam ---#
#------TG: @SIAMKHANXD--#
import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton
import json
import re
import uuid
import random
import time
import os
import hashlib
import string
import threading
import csv
import datetime
import requests
import io
import openpyxl
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request, jsonify, send_file, render_template_string, session, redirect, url_for
from flask_cors import CORS
from supabase import create_client, Client

try:
    from curl_cffi import requests as cureq
except ImportError:
    print("\033[91m[!] curl_cffi not found!\033[0m")
    exit()

# ══════════════════════════════════════════════════════════
# CONFIG
# ══════════════════════════════════════════════════════════
BOT_TOKEN_1 = "9050767452:AAHto41auReAVjqJnzOeGKjbEW2Zue67oWQ"
BOT_TOKEN_2 = "9141516064:AAEB9HzrjlTY0WVu3DLSw87ncOVfWRBKejg"
ADMIN_ID = "6408202140"
WEB_PASSWORD = "SOHAV_ADMIN"

SUPABASE_URL = "https://plojfqqvqnddxibaxrqr.supabase.co"
SUPABASE_KEY = "sb_publishable_TkViojZqhR4ViRLfwEZpqg_TgKTE3Ps"

try:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
except Exception as e:
    print(f"Supabase Connection Error: {e}")

bot1 = telebot.TeleBot(BOT_TOKEN_1)
bot2 = telebot.TeleBot(BOT_TOKEN_2)

# ══════════════════════════════════════════════════════════
# GLOBALS (MULTI-TENANT & MULTI-THREADED)
# ══════════════════════════════════════════════════════════
IS_RUNNING = {}
CANCEL_EVENTS = {}  # NEW: Per-user cancel event
CURRENT_BATCH_ID = {}
CURRENT_BATCH_NUMBER = {}
WEB_LOGS = {}
WEB_STATE = {}

PROXY_COUNTRY = "fr"
CHECKPOINT_RETRY_POOL = {}
LAST_BATCH_CONFIG = {}

# ══════════════════════════════════════════════════════════
# AUTO MODE DEFAULTS
# ══════════════════════════════════════════════════════════
AUTO_BATCH_SIZE = 5
AUTO_DELAY_MINUTES = 5

def add_web_log(user_id, msg, color="white"):
    global WEB_LOGS
    if user_id not in WEB_LOGS: WEB_LOGS[user_id] = []
    t = datetime.datetime.now().strftime("%H:%M:%S")
    WEB_LOGS[user_id].append({"time": t, "msg": msg, "color": color})
    if len(WEB_LOGS[user_id]) > 100: WEB_LOGS[user_id].pop(0)

def load_proxies(user_id):
    try:
        res = supabase.table("proxies").select("proxy_str").eq("user_id", str(user_id)).execute()
        return [item['proxy_str'] for item in res.data]
    except Exception as e:
        print(f"Proxy Load Error: {e}")
        return []

def parse_proxy(proxy_str):
    try:
        p = proxy_str.split(':')
        if len(p) == 4:
            ip, port, user, pwd = p
            if PROXY_COUNTRY and '_cr.' in user:
                user = re.sub(r'_cr\.[a-zA-Z]+', f'_cr.{PROXY_COUNTRY}', user)
            return {'http': f'http://{user}:{pwd}@{ip}:{port}', 'https': f'http://{user}:{pwd}@{ip}:{port}'}
        elif len(p) == 3:
            ip, port, user = p
            if PROXY_COUNTRY and '_cr.' in user:
                user = re.sub(r'_cr\.[a-zA-Z]+', f'_cr.{PROXY_COUNTRY}', user)
            return {'http': f'http://{user}@{ip}:{port}', 'https': f'http://{user}@{ip}:{port}'}
        elif len(p) == 2:
            return {'http': f'http://{p[0]}:{p[1]}', 'https': f'http://{p[0]}:{p[1]}'}
    except:
        pass
    return None

def get_next_batch_number(user_id):
    max_b = 0
    for tbl in ("accounts", "failed_accounts"):
        try:
            res = supabase.table(tbl).select("batch_id").eq("user_id", str(user_id)).order("batch_id", desc=True).limit(1).execute()
            if res.data and res.data[0].get('batch_id') is not None:
                max_b = max(max_b, res.data[0]['batch_id'])
        except Exception as e:
            print(f"Batch fetch error ({tbl}): {e}")
    if max_b > 0:
        return max_b + 1
    return int(time.time()) % 100000

def fetch_all_rows(table, columns, user_id):
    out = []
    offset = 0
    while True:
        try:
            r = supabase.table(table).select(columns).eq("user_id", str(user_id)).range(offset, offset + 999).execute()
        except Exception as e:
            print(f"Pagination error ({table}): {e}")
            break
        if not r.data: break
        out.extend(r.data)
        if len(r.data) < 1000: break
        offset += 1000
    return out

def fetch_today_rows(table, columns, user_id):
    out = []
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    t_start = f"{today_str}T00:00:00"
    t_end = f"{today_str}T23:59:59"
    offset = 0
    while True:
        try:
            r = supabase.table(table).select(columns).eq("user_id", str(user_id)) \
                .gte("created_at", t_start).lte("created_at", t_end) \
                .range(offset, offset + 999).execute()
        except Exception as e:
            print(f"Today fetch error ({table}): {e}")
            break
        if not r.data: break
        out.extend(r.data)
        if len(r.data) < 1000: break
        offset += 1000
    return out

# ══════════════════════════════════════════════════════════
# USER AGENTS & FINGERPRINT SETTINGS
# ══════════════════════════════════════════════════════════
ANDROID_USER_AGENTS = [
    "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.6422.147 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.6367.113 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 11; Redmi Note 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 14; 23127PN0CC) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Mobile Safari/537.36"
]
IOS_USER_AGENTS = [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 15_7_9 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.6.7 Mobile/15E148 Safari/604.1"
]

SCREEN_PROFILES = [
    (390, 844, 3.0), (393, 852, 3.0), (428, 926, 3.0), (430, 932, 3.0), (375, 812, 3.0),
    (414, 896, 2.0), (360, 800, 3.0), (412, 915, 2.625), (360, 780, 3.0), (384, 854, 2.8125),
    (412, 892, 2.625), (360, 740, 3.0)
]

# ══════════════════════════════════════════════════════════
# FLASK SETUP
# ══════════════════════════════════════════════════════════
app = Flask('')
CORS(app)
app.secret_key = "SOHAV_SECRET_KEY_123"

FB_REG_BASE = "https://limited.facebook.com"
GRAPHQL_URL = "https://web.facebook.com/api/graphql/"
AUTH_FILE = "authorized_users.txt"

def load_auth_users():
    if os.path.exists(AUTH_FILE):
        with open(AUTH_FILE, 'r') as f:
            return [line.strip() for line in f if line.strip()]
    return []

def save_auth_user(user_id):
    users = load_auth_users()
    if str(user_id) not in users:
        with open(AUTH_FILE, 'a') as f: f.write(f"{user_id}\n")

def remove_auth_user(user_id):
    users = load_auth_users()
    if str(user_id) in users:
        users.remove(str(user_id))
        with open(AUTH_FILE, 'w') as f:
            for u in users: f.write(f"{u}\n")

def is_authorized(chat_id):
    if str(chat_id) == ADMIN_ID: return True
    return str(chat_id) in load_auth_users()

# ══════════════════════════════════════════════════════════
# HOTMAIL READER API
# ══════════════════════════════════════════════════════════
def get_code_via_api(combo, code_type="facebook"):
    try:
        parts = combo.split('|')
        if len(parts) < 4:
            return None, "Invalid combo (need 4 parts)"
        payload = {
            "email": parts[0].strip(),
            "refresh_token": parts[2].strip(),
            "client_id": parts[3].strip(),
            "type": code_type
        }
        headers = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
        res = requests.post("https://tools.dongvanfb.net/api/get_code_oauth2", json=payload, headers=headers, timeout=15)
        if res.status_code == 200:
            rj = res.json()
            if rj.get("status") is True and "code" in rj:
                return rj["code"], None
            return None, str(rj.get("message", rj.get("content", "No code found")))
        return None, f"API Error: {res.status_code}"
    except Exception as e:
        return None, str(e)

# ══════════════════════════════════════════════════════════
# AUTO OTP FETCHER
# ══════════════════════════════════════════════════════════
def fetch_otp_from_hotmail(email_addr, full_combo, user_id, cancel_ev):
    deadline = time.time() + (2 * 60 * 60)
    while time.time() < deadline:
        if cancel_ev.wait(timeout=5):
            return
        code, error = get_code_via_api(full_combo, code_type="facebook")
        if code:
            try:
                supabase.table("otps").insert({"email": email_addr, "code": code, "user_id": str(user_id)}).execute()
            except Exception as e:
                print(f"Supabase OTP Error: {e}")
            try:
                bot1.send_message(user_id, f"📩 **AUTO OTP for `{email_addr}`**\n\n🔑 `{code}`", parse_mode='Markdown')
            except: pass
            return

LANG_MAP = {
    'us': ('en-US,en;q=0.9', 'America/New_York'), 'gb': ('en-GB,en;q=0.9', 'Europe/London'),
    'de': ('de-DE,de;q=0.9,en;q=0.8', 'Europe/Berlin'), 'bd': ('bn-BD,bn;q=0.9,en;q=0.8', 'Asia/Dhaka'),
    'id': ('id-ID,id;q=0.9,en;q=0.8', 'Asia/Jakarta'), 'fr': ('fr-FR,fr;q=0.9,en;q=0.8', 'Europe/Paris'),
    'jp': ('ja-JP,ja;q=0.9,en;q=0.8', 'Asia/Tokyo'), 'th': ('th-TH,th;q=0.9,en;q=0.8', 'Asia/Bangkok'),
    'in': ('hi-IN,hi;q=0.9,en-IN;q=0.8,en;q=0.7', 'Asia/Kolkata'), 'il': ('he-IL,he;q=0.9,en;q=0.8', 'Asia/Jerusalem'),
    'cz': ('cs-CZ,cs;q=0.9,en;q=0.8', 'Europe/Prague'), 'kr': ('ko-KR,ko;q=0.9,en;q=0.8', 'Asia/Seoul'),
    'sk': ('sk-SK,sk;q=0.9,en;q=0.8', 'Europe/Bratislava'),
    'ar': ('ar-SA,ar;q=0.9,en;q=0.8', 'Asia/Riyadh'),
}

DEFAULT_FIRST_NAMES = ['Arafat', 'Rakib', 'Sabbir', 'Nayeem', 'Rifat', 'Tanvir', 'Shakib', 'Sajid', 'John', 'David', 'Michael', 'James']
DEFAULT_LAST_NAMES = ['Hossain', 'Ahmed', 'Khan', 'Islam', 'Rahman', 'Sarker', 'Smith', 'Johnson', 'Williams', 'Brown']

GERMAN_FIRST_NAMES = ["Alexander", "Andreas", "Anna", "Anja", "Anke", "Anton", "Armin", "Axel", "Barbara", "Bastian", "Benedikt", "Benjamin", "Bernd", "Birgit", "Björn", "Brigitte", "Bruno", "Carina", "Carla", "Charlotte", "Christian", "Christina", "Christof", "Claudia", "Claus", "Cornelia", "Daniel", "Daniela", "David", "Dennis"]
GERMAN_LAST_NAMES = ["Albrecht", "Arnold", "Bachmann", "Bauer", "Baumann", "Becker", "Beckmann", "Berger", "Bergmann", "Böhm", "Brandt", "Braun", "Brinker", "Brunner", "Busch", "Dietrich", "Dörfler", "Dreher", "Ebert", "Eckert", "Engel", "Esser", "Falk", "Faust", "Fischer", "Fleischer", "Frank", "Franz", "Frey", "Fuchs"]

PORTUGUESE_FIRST_NAMES = ["Miguel", "Arthur", "Gael", "Théo", "Heitor", "Ravi", "Davi", "Bernardo", "Noah", "Gabriel", "Samuel", "Pedro", "Anthony", "Lucas", "Benjamin", "Matheus", "Joaquim", "Nicolas", "Lorenzo", "Henrique", "João", "Rafael", "Enzo", "Murilo", "Benício", "Gustavo", "Guilherme", "Emanuel", "Felipe", "Bryan", "Daniel", "Vitor", "Leonardo", "Bruno", "Thiago", "Vicente", "Carlos", "Eduardo", "André", "Fernando"]
PORTUGUESE_LAST_NAMES = ["Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Alves", "Pereira", "Lima", "Gomes", "Costa", "Ribeiro", "Martins", "Carvalho", "Almeida", "Lopes", "Soares", "Fernandes", "Vieira", "Barbosa", "Rocha", "Dias", "Nascimento", "Andrade", "Moreira", "Nunes", "Marques", "Machado", "Mendes", "Freitas"]

FRENCH_FIRST_NAMES = ["Jean", "Pierre", "Michel", "André", "Philippe", "Louis", "Nicolas", "François", "Alain", "Julien", "Bernard", "Marcel", "Daniel", "Paul", "Gérard", "Robert", "Patrick", "Henri", "Jacques", "Claude", "Éric", "Christian", "Georges", "René", "Pascal", "David", "Olivier", "Laurent", "Stéphane", "Thierry", "Thomas", "Sébastien", "Alexandre", "Vincent", "Christophe", "Maxime", "Jérôme", "Frédéric", "Xavier", "Fabrice", "Mathieu", "Antoine", "Romain", "Benjamin", "Guillaume", "Damien", "Yves", "Hugo", "Lucas", "Jules", "Léo", "Gabriel", "Raphaël", "Arthur", "Nathan", "Ethan", "Enzo", "Mathis", "Noah", "Tom"]
FRENCH_LAST_NAMES = ["Martin", "Bernard", "Thomas", "Petit", "Robert", "Richard", "Durand", "Dubois", "Moreau", "Laurent", "Simon", "Michel", "Lefebvre", "Leroy", "Roux", "David", "Bertrand", "Morel", "Fournier", "Girard", "Bonnet", "Dupont", "Lambert", "Fontaine", "Rousseau", "Vincent", "Muller", "Lefevre", "Faure", "Andre", "Mercier", "Blanc", "Guerin", "Boyer", "Garnier", "Chevalier", "Francois", "Legrand", "Gauthier", "Garcia", "Perrin", "Robin", "Clement", "Morin", "Nicolas", "Henry", "Roussel", "Mathieu", "Gautier", "Masson", "Marchand", "Duval", "Denis", "Dumont", "Marie", "Lemaire", "Noel", "Meyer", "Dufour", "Meunier"]

JAPANESE_FIRST_NAMES = ["陽翔", "悠真", "颯太", "結翔", "湊", "樹", "大和", "朝陽", "蒼", "律", "陽葵", "凛", "詩", "芽依", "結菜", "咲良", "葵", "琴葉", "澪", "莉子"]
JAPANESE_LAST_NAMES = ["佐藤", "鈴木", "高橋", "田中", "渡辺", "伊藤", "山本", "中村", "小林", "加藤", "吉田", "山田", "佐々木", "山口", "松本", "井上", "木村", "林", "清水", "森"]

THAI_FIRST_NAMES = ["สมชาย", "สมศักดิ์", "สมพร", "ณัฐพงษ์", "พงศกร", "กิตติพงษ์", "ธนวัฒน์", "วิชัย", "อนันต์", "ชัยวัฒน์", "สุภาพร", "ณัฐยา", "พรทิพย์", "ศิริพร", "กรรณิการ์", "พัชรี", "วิไลวรรณ", "จินตนา", "ธิดารัตน์", "ชนก"]
THAI_LAST_NAMES = ["แซ่ตั้ง", "แซ่ลี้", "แซ่เฉิน", "เจริญ", "ประเสริฐ", "วัฒนา", "ศรีใส", "บุญมี", "คำไพ", "พรหมมา", "ธงชัย", "รัตนพร", "จันทบุรี", "สุขุม", "แก้วตา", "นันทชัย", "ไชยพร", "เพชรรัตน์", "สุวรรณชัย", "บุญญวัฒน์"]

INDIAN_FIRST_NAMES = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan", "Ananya", "Diya", "Aadhya", "Kavya", "Anvi", "Riya", "Prisha", "Siya", "Myra", "Neha"]
INDIAN_LAST_NAMES = ["Sharma", "Verma", "Patel", "Reddy", "Nair", "Kumar", "Singh", "Gupta", "Mehta", "Joshi", "Rao", "Iyer", "Das", "Chatterjee", "Kulkarni", "Desai", "Malhotra", "Kapoor", "Bhat", "Pillai"]

ISRAELI_FIRST_NAMES = ["נועם", "אורי", "דוד", "אריאל", "איתן", "יונתן", "עומר", "איתי", "ליאור", "דניאל", "מאיה", "תמר", "נועה", "יעל", "שירה", "טליה", "אלה", "עדי", "רוני", "מיכל"]
ISRAELI_LAST_NAMES = ["כהן", "לוי", "מזרחי", "ביטון", "פרץ", "דהן", "אברהם", "פרידמן", "מלכה", "אזולאי", "כץ", "יוסף", "עמר", "גבאי", "שפירא", "בן-דוד", "גולדשטיין", "רוזן", "הראל", "טל"]

CZECH_FIRST_NAMES = ["Jakub", "Jan", "Tomáš", "Lukáš", "Matěj", "David", "Filip", "Vojtěch", "Ondřej", "Adam", "Tereza", "Eliška", "Anna", "Adéla", "Karolína", "Kristýna", "Natálie", "Kateřina", "Veronika", "Barbora"]
CZECH_LAST_NAMES = ["Novák", "Svoboda", "Novotný", "Dvořák", "Černý", "Procházka", "Kučera", "Veselý", "Horák", "Němec", "Marek", "Pokorný", "Pospíšil", "Hájek", "Jelínek", "Král", "Růžička", "Beneš", "Fiala", "Sedláček"]

KOREAN_FIRST_NAMES = [
    "민준", "서준", "도윤", "예준", "시우", "주원", "하준", "지호", "지후", "준서", "준우", "현우", "도현", "지훈", "우진", "건우", "민재", "서진", "유준", "은우",
    "이준", "시윤", "정우", "승우", "승현", "지환", "준혁", "지안", "수호", "연우", "재윤", "태윤", "시원", "태민", "민성", "재원", "민규", "진우", "재민", "윤호",
    "승민", "지우", "도연", "태양", "시후", "은호", "다온", "로운", "하율", "건율", "서연", "서윤", "민서", "하은", "하윤", "지유", "윤서", "채원", "수아", "지아",
    "지윤", "예은", "유진", "시은", "예린", "서아", "하린", "수빈", "예원", "지민", "나윤", "나은", "예진", "소율", "다은", "수민", "시아", "유나", "소은", "서영",
    "민지", "예나", "혜원", "다인", "채영", "지현", "지영", "유빈", "규리", "나연", "예서", "다연", "은서", "서현", "하영", "지수", "소연", "수지", "민아", "혜진",
]
KOREAN_LAST_NAMES = [
    "김", "이", "박", "최", "정", "강", "조", "윤", "장", "임", "한", "오", "서", "신", "권", "황", "안", "송", "전", "홍",
    "유", "고", "문", "양", "손", "배", "백", "허", "남", "심", "노", "하", "곽", "성", "차", "주", "우", "구", "민", "류",
    "나", "진", "지", "엄", "채", "원", "천", "방", "공", "현", "함", "변", "염", "여", "추", "도", "석", "선", "설", "마",
    "길", "연", "위", "표", "명", "기", "반", "왕", "금", "옥", "육", "인", "맹", "제", "모", "탁", "국", "어", "은", "편",
    "용", "예", "경", "봉", "사", "부", "황보", "제갈", "선우", "독고", "동방", "남궁", "서문", "사공", "소봉", "강전", "장곡", "어금", "망절", "순",
]

SLOVAK_FIRST_NAMES = ["Jakub", "Samuel", "Tomáš", "Adam", "Oliver", "Michal", "Lukáš", "Filip", "Matej", "Martin", "Sofia", "Nela", "Nina", "Ema", "Natália", "Eliška", "Viktor", "Richard", "Dominik", "Karolína"]
SLOVAK_LAST_NAMES = ["Horváth", "Kováč", "Varga", "Tóth", "Nagy", "Molnár", "Baláž", "Szabó", "Kováčik", "Lukáč", "Kráľ", "Urban", "Kolár", "Šimko", "Polák", "Németh", "Sedlák", "Bárta", "Hudák", "Gajdoš"]

ARABIC_FIRST_NAMES = ["محمد", "أحمد", "علي", "عمر", "يوسف", "إبراهيم", "خالد", "عبدالله", "سعد", "فهد", "طارق", "كريم", "حسن", "مصطفى", "زيد", "فاطمة", "عائشة", "مريم", "سارة", "نور"]
ARABIC_LAST_NAMES = ["العلي", "الأحمد", "المحمد", "الحسن", "الخالدي", "السعيد", "العمر", "الزهراني", "القحطاني", "العتيبي", "الشمري", "الدوسري", "الغامدي", "المطيري", "الحربي", "المنصور", "السالم", "الناصر", "الشريف", "الراشد"]

# ══════════════════════════════════════════════════════════
# ADVANCED FINGERPRINT GENERATOR
# ══════════════════════════════════════════════════════════
def build_fingerprint(os_type="ios", lang_code="us"):
    if os_type == "android":
        ua = random.choice(ANDROID_USER_AGENTS)
        imp = "chrome120"
        platform = '"Android"'
        mobile = "?1"
        chrome_ver = ua.split('Chrome/')[1].split('.')[0] if 'Chrome/' in ua else "120"
        sec_ch_ua = f'"Not_A Brand";v="8", "Chromium";v="{chrome_ver}", "Google Chrome";v="{chrome_ver}"'
    else:
        ua = random.choice(IOS_USER_AGENTS)
        imp = "safari15_5"
        platform = '"iOS"'
        mobile = "?1"
        sec_ch_ua = "" 

    sw, sh, pr = random.choice(SCREEN_PROFILES)
    lang_header = LANG_MAP.get(lang_code, LANG_MAP['us'])[0]
    
    headers = {
        "User-Agent": ua, "Accept-Language": lang_header,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "sec-fetch-site": "same-origin", "sec-fetch-mode": "navigate", "sec-fetch-user": "?1",
        "sec-fetch-dest": "document", "upgrade-insecure-requests": "1"
    }
    
    if os_type == "android":
        headers.update({
            "sec-ch-ua": sec_ch_ua, "sec-ch-ua-mobile": mobile, "sec-ch-ua-platform": platform,
            "sec-ch-ua-platform-version": f'"{random.randint(10, 14)}.0.0"',
            "sec-ch-ua-model": f'"{random.choice(["SM-S918B", "Pixel 7", "SM-G991B", "Redmi Note 10", "23127PN0CC", "SM-A536B"])}"'
        })

    return {"impersonate": imp, "headers": headers, "screen": f"{sw}x{sh}", "pixel_ratio": str(pr)}

def build_cookie_header(cookies):
    order = ['datr', 'sb', 'm_pixel_ratio', 'wd', 'c_user', 'fr', 'xs']
    parts = [f"{k}={cookies[k]}" for k in order if k in cookies]
    parts.extend(f"{k}={v}" for k, v in cookies.items() if k not in order)
    return '; '.join(parts)

def warmup_session(session, fp, proxy, cancel_ev):
    if cancel_ev.is_set(): return {}, ""
    steps = ["https://www.facebook.com/", f"{FB_REG_BASE}/reg/?cid=103"]
    collected, last_lsd = {}, "AdS-QY2mYrCcHP7sVf7ynTA6vTc"
    for url in steps:
        if cancel_ev.is_set(): return {}, ""
        try:
            r = session.get(url, headers=fp["headers"], impersonate=fp["impersonate"], proxies=proxy, timeout=10)
            if cancel_ev.wait(timeout=random.uniform(1.5, 3.5)): return {}, ""
            collected.update(session.cookies.get_dict())
            m = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', r.text)
            if m: last_lsd = m.group(1)
        except:
            if cancel_ev.wait(timeout=1): return {}, ""
    return collected, last_lsd

def generate_jazoest(lsd):
    total = sum(ord(c) for c in lsd)
    return f"2{total}"

# ══════════════════════════════════════════════════════════
# COOKIE EXTRACTOR LOGIC
# ══════════════════════════════════════════════════════════
def fb_login_extract_cookie(email, password, proxy_dict, os_type, cancel_ev):
    session = cureq.Session()
    fp = build_fingerprint(os_type, "us")
    
    try:
        session.get("https://www.facebook.com/", headers=fp["headers"], impersonate=fp["impersonate"], proxies=proxy_dict, timeout=10)
        r = session.get("https://www.facebook.com/login/", headers=fp["headers"], impersonate=fp["impersonate"], proxies=proxy_dict, timeout=10)
        
        lsd_match = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', r.text)
        lsd = lsd_match.group(1) if lsd_match else ""
        
        jazoest_match = re.search(r'name="jazoest" value="([^"]+)"', r.text)
        jazoest = jazoest_match.group(1) if jazoest_match else generate_jazoest(lsd)
        
        lgnrnd_match = re.search(r'name="lgnrnd" value="([^"]+)"', r.text)
        lgnrnd = lgnrnd_match.group(1) if lgnrnd_match else ""
        
        data = {
            'lsd': lsd, 'jazoest': jazoest, 'lgnrnd': lgnrnd,
            'email': email, 'pass': password, 'login': 'Log in',
            'timezone': '360', 'lgndim': '{"w":1920,"h":1080}', 'lgnjs': 'n'
        }
        
        headers = dict(fp["headers"])
        headers.update({
            'Content-Type': 'application/x-www-form-urlencoded', 'x-response-format': 'JSONStream',
            'x-requested-with': 'XMLHttpRequest', 'origin': 'https://www.facebook.com', 'referer': 'https://www.facebook.com/login/',
        })
        
        if cancel_ev.wait(timeout=random.uniform(2.0, 5.0)): return None, "CANCELLED"
            
        res = session.post("https://www.facebook.com/login/device-based/regular/login/?login_attempt=1", 
                           headers=headers, data=data, impersonate=fp["impersonate"], proxies=proxy_dict, timeout=15)
                           
        cookies = session.cookies.get_dict()
        uid = cookies.get('c_user')
        
        if uid:
            return {"cookie": build_cookie_header(cookies), "uid": uid}, None
        else:
            if 'checkpoint' in res.text.lower() or 'checkpoint' in res.url: return None, "CHECKPOINT"
            elif 'two-factor' in res.text.lower() or '2fa' in res.text.lower(): return None, "2FA ENABLED"
            elif 'password' in res.text.lower() and 'incorrect' in res.text.lower(): return None, "WRONG_PASSWORD"
            return None, "LOGIN_FAILED"
    except Exception as e:
        return None, f"ERROR: {str(e)}"

# ══════════════════════════════════════════════════════════
# ACCOUNT CREATOR LOGIC
# ══════════════════════════════════════════════════════════
def fb_create_account(email, password, lang_code, custom_fname, custom_lname, proxy_dict, os_type, cancel_ev, extract_cookie=True):
    if cancel_ev.is_set(): return (None, 'CANCELLED')
    session = cureq.Session()
    
    fp = build_fingerprint(os_type, lang_code)
    cookies_warm, lsd_token = warmup_session(session, fp, proxy_dict, cancel_ev)
    if cancel_ev.is_set(): return (None, 'CANCELLED')
    
    if cancel_ev.wait(timeout=random.uniform(15.0, 30.0)): return (None, 'CANCELLED')

    reg_fp = build_fingerprint(os_type, lang_code)
    try:
        r = session.get(f"{FB_REG_BASE}/reg/?cid=103", headers=reg_fp["headers"], impersonate=reg_fp["impersonate"], proxies=proxy_dict, timeout=10)
        m = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', r.text)
        lsd = m.group(1) if m else lsd_token

        if custom_fname and custom_lname: firstname, lastname = custom_fname, custom_lname
        elif lang_code == 'de': firstname, lastname = random.choice(GERMAN_FIRST_NAMES), random.choice(GERMAN_LAST_NAMES)
        elif lang_code == 'br': firstname, lastname = random.choice(PORTUGUESE_FIRST_NAMES), random.choice(PORTUGUESE_LAST_NAMES)
        elif lang_code == 'fr': firstname, lastname = random.choice(FRENCH_FIRST_NAMES), random.choice(FRENCH_LAST_NAMES)
        elif lang_code == 'jp': firstname, lastname = random.choice(JAPANESE_FIRST_NAMES), random.choice(JAPANESE_LAST_NAMES)
        elif lang_code == 'th': firstname, lastname = random.choice(THAI_FIRST_NAMES), random.choice(THAI_LAST_NAMES)
        elif lang_code == 'in': firstname, lastname = random.choice(INDIAN_FIRST_NAMES), random.choice(INDIAN_LAST_NAMES)
        elif lang_code == 'il': firstname, lastname = random.choice(ISRAELI_FIRST_NAMES), random.choice(ISRAELI_LAST_NAMES)
        elif lang_code == 'cz': firstname, lastname = random.choice(CZECH_FIRST_NAMES), random.choice(CZECH_LAST_NAMES)
        elif lang_code == 'kr': firstname, lastname = random.choice(KOREAN_FIRST_NAMES), random.choice(KOREAN_LAST_NAMES)
        elif lang_code == 'sk': firstname, lastname = random.choice(SLOVAK_FIRST_NAMES), random.choice(SLOVAK_LAST_NAMES)
        elif lang_code == 'ar': firstname, lastname = random.choice(ARABIC_FIRST_NAMES), random.choice(ARABIC_LAST_NAMES)
        else: firstname, lastname = random.choice(DEFAULT_FIRST_NAMES), random.choice(DEFAULT_LAST_NAMES)

        dynamic_jazoest = generate_jazoest(lsd)

        data = {
            'ccp': '2', 'reg_instance': str(uuid.uuid4()).replace('-', '')[:24],
            'submission_request': 'true', 'reg_impression_id': str(uuid.uuid4()),
            'field_names[0]': 'firstname', 'firstname': firstname, 'lastname': lastname,
            'field_names[1]': 'birthday_wrapper',
            'birthday_day': str(random.randint(1, 28)), 
            'birthday_month': str(random.randint(1, 12)), 
            'birthday_year': str(random.randint(1995, 2005)),
            'field_names[2]': 'reg_email__', 'reg_email__': email,
            'field_names[3]': 'sex', 'sex': str(random.choice(['1', '2'])),
            'field_names[4]': 'reg_passwd__', 'reg_passwd__': password,
            'submit': 'Sign up', 'lsd': lsd, 'jazoest': dynamic_jazoest, 
            '__req': '7', '__fmt': '1',
        }
        headers = dict(reg_fp["headers"])
        headers.update({
            'Content-Type': 'application/x-www-form-urlencoded', 'x-response-format': 'JSONStream',
            'x-asbd-id': '359341', 'x-requested-with': 'XMLHttpRequest', 'origin': FB_REG_BASE,
            'referer': f"{FB_REG_BASE}/reg/?cid=103", 'x-fb-lsd': lsd,
            "Cookie": build_cookie_header(cookies_warm)
        })
        
        if cancel_ev.wait(timeout=random.uniform(3.0, 6.0)): return (None, 'CANCELLED')
            
        r = session.post(f"{FB_REG_BASE}/reg/submit/?app_id=103&multi_step_form=1",
                         headers=headers, data=data, impersonate=reg_fp["impersonate"], proxies=proxy_dict, timeout=30)
    except:
        return (None, 'POST_FAIL')

    cookies = session.cookies.get_dict()
    uid = cookies.get('c_user')
    if uid:
        if extract_cookie:
            merged = dict(cookies_warm); merged.update(cookies)
            cookie_val = build_cookie_header(merged)
        else:
            cookie_val = ""
        return ({
            'firstname': firstname, 'lastname': lastname, 'email': email,
            'password': password, 'uid': uid,
            'cookie': cookie_val, 'session': session, 'proxy': proxy_dict
        }, None)
    body = r.text.lower()
    if 'checkpoint' in body: return (None, 'CHECKPOINT')
    if 'already' in body: return (None, 'TAKEN')
    return (None, 'FAILED')

def resend_otp(session, uid, proxy):
    try:
        r = session.get("https://web.facebook.com/confirmemail.php?next=undefined", proxies=proxy, timeout=10)
        lsd = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', r.text)
        lsd = lsd.group(1) if lsd else ""
        dtsg = re.search(r'"DTSGInitialData",\[\],\{"token":"([^"]+)"', r.text) or re.search(r'name="fb_dtsg"\s+value="([^"]+)"', r.text)
        fb_dtsg = dtsg.group(1) if dtsg else ""
        if not lsd or not fb_dtsg: return False
        headers = {'host': 'web.facebook.com', 'content-type': 'application/x-www-form-urlencoded', 'x-fb-lsd': lsd, 'origin': 'https://web.facebook.com'}
        variables = json.dumps({"input": {"actor_id": str(uid), "client_mutation_id": str(uuid.uuid4()), "machine_id": ""}}, separators=(',', ':'))
        data = {'av': str(uid), '__user': str(uid), 'fb_dtsg': fb_dtsg, 'lsd': lsd, 'variables': variables, 'doc_id': '9554972464608847'}
        res = session.post(GRAPHQL_URL, headers=headers, data=data, proxies=proxy, timeout=15)
        return (res.status_code == 200 and "errors" not in res.text)
    except: return False

def extract_name_from_email(email):
    local_part = email.split('@')[0]
    matches = re.findall(r'[A-Z][a-z]+', local_part)
    if len(matches) >= 2: return matches[0], matches[1]
    elif len(matches) == 1: return matches[0], "User"
    if '.' in local_part:
        parts = local_part.split('.')
        if len(parts) >= 2: return parts[0].capitalize(), parts[1].capitalize()
    if '_' in local_part:
        parts = local_part.split('_')
        if len(parts) >= 2: return parts[0].capitalize(), parts[1].capitalize()
    alpha_part = re.sub(r'[^a-zA-Z]', '', local_part)
    if len(alpha_part) > 6: return alpha_part[:len(alpha_part)//2].capitalize(), alpha_part[len(alpha_part)//2:].capitalize()
    return alpha_part.capitalize() if alpha_part else "User", "Name"

# ══════════════════════════════════════════════════════════
# BATCH EXECUTION
# ══════════════════════════════════════════════════════════
def execute_batch(owner_id, email_data_list, password, lang, custom_name, hotmail_name, use_proxy, os_type, is_web=False, auto_mode=False, auto_batch_size=5, auto_delay_minutes=5, name_mode="auto", save_cookie=True):
    global IS_RUNNING, WEB_STATE, CURRENT_BATCH_ID, CURRENT_BATCH_NUMBER, CANCEL_EVENTS

    if owner_id not in CURRENT_BATCH_ID: CURRENT_BATCH_ID[owner_id] = 0
    if owner_id not in WEB_STATE: WEB_STATE[owner_id] = {}
    if owner_id not in WEB_LOGS: WEB_LOGS[owner_id] = []
    
    # Initialize a NEW cancel event for this specific user to avoid interfering with others
    CANCEL_EVENTS[owner_id] = threading.Event()
    cancel_ev = CANCEL_EVENTS[owner_id]

    CURRENT_BATCH_ID[owner_id] += 1
    my_batch_id = CURRENT_BATCH_ID[owner_id]
    my_batch_number = get_next_batch_number(owner_id)
    CURRENT_BATCH_NUMBER[owner_id] = my_batch_number

    IS_RUNNING[owner_id] = True
    success_count = 0; fail_count = 0
    total_count = len(email_data_list)
    WEB_STATE[owner_id]["total"] = total_count
    WEB_STATE[owner_id]["success"] = 0
    WEB_STATE[owner_id]["batch_number"] = my_batch_number

    proxies = load_proxies(owner_id) if use_proxy else []
    proxy_dicts = []
    if use_proxy:
        if not proxies:
            if not is_web: bot1.send_message(owner_id, "⚠️ Proxies selected but database is empty!")
            IS_RUNNING[owner_id] = False
            return
        random.shuffle(proxies)
        for i in range(total_count):
            proxy_dicts.append(parse_proxy(proxies[i % len(proxies)]))
    else:
        proxy_dicts = [None] * total_count

    def process_one(item, idx, total):
        nonlocal success_count, fail_count
        if cancel_ev.is_set() or my_batch_id != CURRENT_BATCH_ID[owner_id]: return
        WEB_STATE[owner_id]["current"] = idx
        email = item['email']; full_combo = item['full_combo']

        is_hotmail = any(d in email.lower() for d in ["@hotmail.", "@outlook.", "@live.", "@msn."])
        c_fname, c_lname = None, None
        
        if name_mode == 'email': c_fname, c_lname = extract_name_from_email(email)
        elif is_hotmail and hotmail_name:
            p = hotmail_name.split(' ', 1); c_fname = p[0]; c_lname = p[1] if len(p) > 1 else "User"
        elif not is_hotmail and custom_name:
            p = custom_name.split(' ', 1); c_fname = p[0]; c_lname = p[1] if len(p) > 1 else "User"

        assigned_proxy = proxy_dicts[idx - 1]
        proxy_ip = list(assigned_proxy.values())[0].split('@')[-1] if assigned_proxy else "Direct IP"

        status_msg = None
        if not is_web:
            status_msg = bot1.send_message(owner_id, f"⏳ [{idx}/{total}] B#{my_batch_number}: `{email}`\n🔌 `{proxy_ip}`", parse_mode='Markdown')
        else:
            add_web_log(owner_id, f"[B{my_batch_number}][{idx}/{total}] {email} (Proxy: {proxy_ip})", "cyan")

        res, err = fb_create_account(email, password, lang, c_fname, c_lname, assigned_proxy, os_type, cancel_ev, extract_cookie=save_cookie)
        if cancel_ev.is_set() or my_batch_id != CURRENT_BATCH_ID[owner_id]: return

        if res:
            success_count += 1; WEB_STATE[owner_id]["success"] = success_count
            try:
                supabase.table("accounts").insert({
                    "user_id": str(owner_id), "email": email, "password": password, "uid": res['uid'],
                    "cookie": res['cookie'], "full_combo": full_combo, "batch_id": my_batch_number
                }).execute()
            except Exception as e: print(f"Supabase Save Error: {e}")

            msg_text = f"✅ **SUCCESS** (B#{my_batch_number})\n📧 `{email}`\n🔌 `{proxy_ip}`"
            if not is_web:
                bot1.edit_message_text(msg_text, chat_id=owner_id, message_id=status_msg.message_id, parse_mode='Markdown')
            else:
                add_web_log(owner_id, f"[+] B{my_batch_number} SUCCESS: {email}", "green")

            resend_otp(res['session'], res['uid'], res['proxy'])
            threading.Thread(target=fetch_otp_from_hotmail, args=(email, full_combo, owner_id, cancel_ev)).start()
        else:
            if err == 'CANCELLED': return
            fail_count += 1
            try:
                supabase.table("failed_accounts").insert({
                    "user_id": str(owner_id), "full_combo": full_combo, "reason": err, "batch_id": my_batch_number
                }).execute()
            except Exception as e: print(f"Supabase Error: {e}")

            fail_text = f"❌ `{email}` Failed: {err} (B#{my_batch_number})\n🔌 `{proxy_ip}`"
            if not is_web:
                bot1.edit_message_text(fail_text, chat_id=owner_id, message_id=status_msg.message_id, parse_mode='Markdown')
                if err == 'CHECKPOINT':
                    rid = str(uuid.uuid4())[:8]
                    CHECKPOINT_RETRY_POOL[rid] = {"email": email, "full_combo": full_combo, "owner_id": owner_id}
                    mk = InlineKeyboardMarkup()
                    mk.add(InlineKeyboardButton("🔄 Try Again", callback_data=f"retry_chk_{rid}"))
                    bot1.send_message(owner_id, f"⚠️ **CHECKPOINT DETECTED**\n📧 `{email}`\n\nClick below to retry.", reply_markup=mk, parse_mode='Markdown')
            else:
                add_web_log(owner_id, fail_text, "red")

    if auto_mode and total_count > auto_batch_size:
        chunks = [list(range(i, min(i + auto_batch_size, total_count))) for i in range(0, total_count, auto_batch_size)]
    else:
        chunks = [list(range(total_count))]

    for chunk_idx, chunk_indices in enumerate(chunks):
        if cancel_ev.is_set() or my_batch_id != CURRENT_BATCH_ID[owner_id]: break

        if chunk_idx > 0:
            wait_msg = f"⏳ **Auto Mode:** Waiting {auto_delay_minutes} min before chunk {chunk_idx+1}/{len(chunks)} ({len(chunk_indices)} accounts)..."
            if not is_web:
                try: bot1.send_message(owner_id, wait_msg, parse_mode='Markdown')
                except: pass
            else: add_web_log(owner_id, wait_msg, "yellow")

            remaining = auto_delay_minutes * 60
            while remaining > 0:
                if cancel_ev.wait(timeout=1): break
                remaining -= 1
            if cancel_ev.is_set() or my_batch_id != CURRENT_BATCH_ID[owner_id]: break

        workers = min(len(chunk_indices), 20)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(process_one, email_data_list[item_idx], item_idx + 1, total_count) for item_idx in chunk_indices]
            for future in futures: future.result()

    if my_batch_id != CURRENT_BATCH_ID[owner_id]: return

    IS_RUNNING[owner_id] = False
    if cancel_ev.is_set():
        finish_msg = f"🛑 **Batch #{my_batch_number} Cancelled!**\n✅ Success: {success_count}\n❌ Failed: {fail_count}"
    else:
        finish_msg = f"🎉 **Batch #{my_batch_number} Finished!**\n✅ Success: {success_count}\n❌ Failed: {fail_count}\n\n👉 _/start to open menu_"

    if not is_web:
        try: bot1.send_message(owner_id, finish_msg, parse_mode='Markdown', reply_markup=get_main_menu_1(owner_id))
        except: pass
    else:
        add_web_log(owner_id, f"Finished! B#{my_batch_number} — Success: {success_count}, Failed: {fail_count}", "yellow")

# ══════════════════════════════════════════════════════════
# CSV HELPERS
# ══════════════════════════════════════════════════════════
def _write_csv(header, rows):
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(header)
    for row in rows: writer.writerow(row)
    mem = io.BytesIO()
    mem.write(output.getvalue().encode('utf-8'))
    mem.seek(0)
    return mem

# ══════════════════════════════════════════════════════════
# WEB TEMPLATES
# ══════════════════════════════════════════════════════════
LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Login</title>
<style>
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: linear-gradient(135deg, #ffffff 0%, #f1f5f9 100%); color: #0f172a; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; padding: 20px; box-sizing: border-box; }
.card { background: #ffffff; padding: 34px 24px; border-radius: 20px; width: 100%; max-width: 360px; text-align: center; box-shadow: 0 12px 35px rgba(15, 23, 42, 0.08); border: 1px solid #e2e8f0; }
h2 { margin-top: 0; margin-bottom: 20px; color: #1e293b; font-size: 22px; }
input { width: 100%; padding: 13px 14px; margin: 8px 0; background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 12px; color: #0f172a; font-size: 15px; box-sizing: border-box; outline: none; transition: all 0.2s ease; }
input:focus { background: #ffffff; border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14); }
button { width: 100%; padding: 14px; margin-top: 14px; background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #ffffff; border: none; border-radius: 12px; font-weight: 700; font-size: 15px; cursor: pointer; box-shadow: 0 6px 18px rgba(37, 99, 235, 0.28); transition: transform 0.15s ease, box-shadow 0.2s ease; }
button:hover { transform: translateY(-1px); box-shadow: 0 8px 22px rgba(37, 99, 235, 0.35); }
button:active { transform: scale(0.98); }
.error { color: #dc2626; margin-top: 12px; font-size: 13px; font-weight: 600; background: #fef2f2; padding: 8px 12px; border-radius: 8px; border: 1px solid #fecaca; }
</style></head><body>
<div class="card"><h2>🔒 Creator Login</h2>
<form method="POST">
    <input type="text" name="user_id" placeholder="Telegram ID" required>
    <input type="password" name="password" placeholder="Password" required>
    <button>Unlock Dashboard</button>
</form>
{% if error %}<p class="error">{{ error }}</p>{% endif %}</div>
</body></html>
"""

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>SOHAV Creator App</title>
    <style>
        * { box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background: #ffffff; color: #0f172a; margin: 0; padding-bottom: 88px; }
        .header { background: rgba(255, 255, 255, 0.94); backdrop-filter: blur(12px); padding: 14px 20px; position: sticky; top: 0; z-index: 100; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #e2e8f0; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04); }
        .header h1 { font-size: 18px; margin: 0; color: #0f172a; font-weight: 800; letter-spacing: -0.3px; }
        .header button { background: #f1f5f9; border: 1px solid #e2e8f0; color: #2563eb; font-size: 16px; width: 38px; height: 38px; border-radius: 10px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: all 0.2s ease; }
        .header button:hover { background: #e2e8f0; transform: rotate(30deg); }
        .status-bar { padding: 10px 20px; font-size: 13px; font-weight: 700; text-align: center; background: #f1f5f9; color: #334155; border-bottom: 1px solid #e2e8f0; transition: all 0.25s ease; }
        .content { padding: 18px; max-width: 680px; margin: 0 auto; }
        .card { background: #ffffff; padding: 18px; border-radius: 16px; margin-bottom: 16px; border: 1px solid #e2e8f0; box-shadow: 0 4px 18px rgba(15, 23, 42, 0.05); }
        label { display: block; font-size: 13px; color: #475569; margin-bottom: 6px; font-weight: 700; }
        textarea, select, input { width: 100%; padding: 12px 14px; background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 11px; color: #0f172a; font-size: 14px; margin-bottom: 14px; outline: none; transition: all 0.2s ease; }
        textarea:focus, select:focus, input:focus { background: #ffffff; border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12); }
        textarea { resize: vertical; min-height: 96px; }
        .btn { width: 100%; padding: 13px 16px; background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #ffffff; border: none; border-radius: 12px; font-weight: 700; font-size: 15px; cursor: pointer; box-shadow: 0 6px 16px rgba(37, 99, 235, 0.25); transition: transform 0.15s ease, box-shadow 0.2s ease, opacity 0.2s ease; display: inline-flex; align-items: center; justify-content: center; gap: 6px; }
        .btn:hover { transform: translateY(-1px); box-shadow: 0 8px 20px rgba(37, 99, 235, 0.32); }
        .btn:active { transform: scale(0.98); opacity: 0.92; }
        .btn.stop { background: linear-gradient(135deg, #ef4444, #dc2626); box-shadow: 0 6px 16px rgba(239, 68, 68, 0.28); display: none; }
        .btn-row { display: flex; gap: 10px; margin-top: 10px; }
        .btn-row .btn { flex: 1; font-size: 13px; padding: 11px 12px; border-radius: 11px; }
        .btn-row .btn.success { background: linear-gradient(135deg, #10b981, #059669); box-shadow: 0 4px 12px rgba(16, 185, 129, 0.25); }
        .btn-row .btn.failed { background: linear-gradient(135deg, #ef4444, #dc2626); box-shadow: 0 4px 12px rgba(239, 68, 68, 0.25); }
        .otp-list-item { display: flex; justify-content: space-between; align-items: center; background: #f8fafc; padding: 12px; border-radius: 12px; margin-bottom: 8px; border: 1px solid #e2e8f0; border-left: 4px solid #10b981; }
        .otp-code { font-family: monospace; font-size: 18px; font-weight: 800; color: #059669; letter-spacing: 2px; }
        .otp-email { font-size: 12px; color: #64748b; display: block; margin-bottom: 3px; }
        .copy-btn { background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #ffffff; border: none; border-radius: 8px; padding: 7px 14px; font-size: 12px; font-weight: 700; cursor: pointer; box-shadow: 0 3px 8px rgba(37, 99, 235, 0.22); transition: transform 0.15s ease; }
        .copy-btn:active { transform: scale(0.96); }
        .del-btn { background: linear-gradient(135deg, #ef4444, #dc2626); color: #ffffff; border: none; border-radius: 8px; padding: 7px 14px; font-size: 12px; font-weight: 700; cursor: pointer; box-shadow: 0 3px 8px rgba(239, 68, 68, 0.22); transition: transform 0.15s ease; }
        .del-btn:active { transform: scale(0.96); }
        #logs { background: #0f172a; height: 210px; overflow-y: auto; padding: 12px; border-radius: 14px; font-family: monospace; font-size: 12px; border: 1px solid #cbd5e1; margin-top: 15px; color: #e2e8f0; box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.25); }
        .cyan { color: #22d3ee; } .green { color: #4ade80; } .red { color: #f87171; } .yellow { color: #fbbf24; } .white { color: #e2e8f0; }
        .batch-item { background: #f8fafc; padding: 12px; border-radius: 12px; margin-bottom: 10px; border: 1px solid #e2e8f0; border-left: 4px solid #2563eb; }
        .batch-item.old { border-left-color: #f59e0b; }
        .batch-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
        .batch-num { font-weight: 800; color: #1d4ed8; font-size: 14px; }
        .batch-num.old { color: #d97706; }
        .batch-counts { font-size: 12px; color: #64748b; font-weight: 600; }
        .bottom-nav { position: fixed; bottom: 0; width: 100%; background: rgba(255, 255, 255, 0.96); backdrop-filter: blur(12px); display: flex; border-top: 1px solid #e2e8f0; box-shadow: 0 -4px 16px rgba(15, 23, 42, 0.05); z-index: 100; padding: 6px 8px; gap: 4px; }
        .nav-item { flex: 1; text-align: center; padding: 10px 4px; color: #64748b; font-size: 11px; text-decoration: none; font-weight: 700; border-radius: 10px; transition: all 0.2s ease; }
        .nav-item.active { color: #2563eb; background: #eff6ff; }
        .hidden { display: none !important; }
        .auto-config { background: #f8fafc; padding: 14px; border-radius: 14px; margin-bottom: 14px; border: 1.5px dashed #cbd5e1; }
        .result-box { background: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #8b5cf6; padding: 12px; margin-bottom: 10px; border-radius: 10px; font-size: 12px; word-break: break-all; color: #0f172a; }
    </style>
</head>
<body>
    <div class="header"><h1>🚀 Creator App</h1><button onclick="window.location.reload()">🔄</button></div>
    <div class="status-bar" id="status">Status: Idle</div>
    
    <div class="content">
        <!-- MAIN FORM -->
        <div id="mainForm">
            <div class="card" style="border-left: 4px solid #8b5cf6;">
                <label>📥 Email Pool (Add Combos)</label>
                <textarea id="poolCombos" placeholder="email|password|refresh_token|client_id&#10;(Paste 1 or 1000 combos here)"></textarea>
                <div class="btn-row">
                    <button class="btn" onclick="addToPool()" style="background:#8b5cf6;">📥 Add to Pool</button>
                    <button class="btn" onclick="deleteFromPool()" style="background:#ef4444;">🗑 Delete</button>
                </div>
                <div id="poolResult" style="margin-top:10px; font-size:14px; font-weight:bold; color:#4ade80; word-wrap:break-word;"></div>
            </div>

            <div class="card">
                <label>Emails / Combos</label>
                <textarea id="emails" placeholder="email|password|refresh_token|client_id"></textarea>
                <label>OS Mode</label>
                <select id="osMode"><option value="ios">iOS (Safari)</option><option value="android">Android (Chrome)</option></select>
                <label>Password Mode</label>
                <select id="passMode" onchange="togglePass()"><option value="fix">Fix Password (SOHAVdd)</option><option value="custom">Custom Password</option></select>
                <input type="text" id="customPass" placeholder="Custom Password" style="display:none;">
                <label>Proxy Mode</label>
                <select id="proxyMode"><option value="no">No Proxy</option><option value="yes">Use Proxy</option></select>
                <label>Name Mode (.com)</label>
                <select id="nameMode" onchange="toggleName()">
                    <option value="auto">Auto Name</option>
                    <option value="custom">Custom Name</option>
                    <option value="email">Email Name (Auto Detect)</option>
                </select>
                <input type="text" id="customName" placeholder="Firstname Lastname" style="display:none;">
                <label>Hotmail Reader Name</label>
                <input type="text" id="hotmailName" placeholder="Firstname Lastname (optional)">
                <label>Language</label>
                <select id="lang">
                    <option value="de">German (DE)</option><option value="fr">French (FR)</option><option value="br">Portuguese (BR)</option>
                    <option value="us">English (US)</option><option value="jp">Japanese (JP)</option><option value="th">Thai (TH)</option>
                    <option value="in">Indian (IN)</option><option value="il">Hebrew / Israel (IL)</option><option value="cz">Czech (CZ)</option>
                    <option value="kr">Korean (KR)</option><option value="sk">Slovak (SK)</option><option value="ar">Arabic (AR)</option>
                </select>

                <label>⚡ Process Mode</label>
                <select id="autoMode" onchange="toggleAuto()">
                    <option value="normal">🚀 Normal (all at once)</option>
                    <option value="auto">⚡ Auto Mode (batch + delay)</option>
                </select>
                <div id="autoConfig" class="auto-config" style="display:none;">
                    <label>Batch Size (accounts per round)</label>
                    <input type="number" id="autoBatchSize" value="5" min="1" max="50">
                    <label>Delay between batches (minutes)</label>
                    <input type="number" id="autoDelay" value="5" min="1" max="120">
                </div>

                <button class="btn" id="startBtn" onclick="startBatch()">▶ START</button>
                <button class="btn stop" id="stopBtn" onclick="stopBatch()">🛑 STOP</button>
            </div>
            
            <div class="card">
                <label>📥 Download ALL</label>
                <div class="btn-row">
                    <a href="/download/success" class="btn success" style="text-decoration:none; text-align:center;">✅ All Success</a>
                    <a href="/download/failed"  class="btn failed"  style="text-decoration:none; text-align:center;">❌ All Failed</a>
                </div>
                <div class="btn-row">
                    <a href="/download/today/success" class="btn success" style="text-decoration:none; text-align:center; background:#059669;">📥 Today Success</a>
                    <a href="/download/today/failed"  class="btn failed"  style="text-decoration:none; text-align:center; background:#dc2626;">📥 Today Failed</a>
                </div>
            </div>
            <div id="logs"></div>
            <div class="card" style="margin-top:15px;">
                <label>📩 Bulk Hotmail Reader</label>
                <select id="readerType">
                    <option value="facebook">Facebook</option><option value="all">All</option><option value="instagram">Instagram</option>
                    <option value="twitter">Twitter</option><option value="tiktok">TikTok</option><option value="google">Google</option>
                </select>
                <textarea id="readerCombo" placeholder="email|pass|refresh_token|client_id (one per line)"></textarea>
                <button class="btn" onclick="readHotmail()" style="background:#8b5cf6;">🔍 Read Inboxes</button>
                <div id="readerResult" style="margin-top:12px; font-size:12px; max-height:300px; overflow-y:auto; background:#f8fafc; padding:12px; border-radius:12px; display:none; border:1px solid #e2e8f0;"></div>
            </div>
        </div>

        <!-- OTP CONTAINER -->
        <div id="otp-container" class="hidden">
            <div class="card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                    <label style="color:#4ade80; margin-bottom:0;">📩 Recent OTPs</label>
                    <button class="del-btn" onclick="deleteOTPs()">🗑 Delete All</button>
                </div>
                <div id="otp-list"></div>
            </div>
        </div>

        <!-- COOKIE EXTRACTOR CONTAINER -->
        <div id="cookie-container" class="hidden">
            <div class="card">
                <label>🍪 Cookie Extractor</label>
                <p style="font-size:12px; color:#94a3b8; margin-bottom:10px;">Enter email and password to login and extract cookies.</p>
                <textarea id="cookieCombos" placeholder="email|password&#10;(One per line)"></textarea>
                <label>Proxy Mode</label>
                <select id="cookieProxyMode"><option value="no">No Proxy</option><option value="yes">Use Proxy</option></select>
                <button class="btn" onclick="extractCookies()" style="background:#f59e0b;">🍪 Extract Cookies</button>
                <div id="cookieResults" style="margin-top:12px; font-size:12px; max-height:400px; overflow-y:auto; display:none; border:1px solid #e2e8f0; padding:12px; border-radius:12px; background:#f8fafc;">
                </div>
            </div>
        </div>

        <!-- BATCH CONTAINER -->
        <div id="batch-container" class="hidden">
            <div class="card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:15px;">
                    <label style="color:#38bdf8; margin-bottom:0; font-size:16px;">📦 Batch Downloads</label>
                </div>
                <div id="batchList" style="max-height: 600px; overflow-y: auto;">
                    <p style="color:#94a3b8; font-size:12px;">Loading...</p>
                </div>
            </div>
        </div>

        <!-- PROXY CONTAINER -->
        <div id="proxy-container" class="hidden">
            <div class="card">
                <label>🔌 Add Proxies</label>
                <textarea id="proxyInput" placeholder="ip:port&#10;ip:port:user:pass&#10;(One per line)"></textarea>
                <button class="btn" onclick="addProxies()" style="background:#0ea5e9;">➕ Add Proxies</button>
                <div id="proxyResult" style="margin-top:10px; font-size:14px; font-weight:bold; color:#4ade80;"></div>
            </div>
            
            <div class="card">
                <label>🌍 Proxy Country</label>
                <select id="proxyCountrySelect">
                    <option value="us">US</option><option value="bd">BD</option><option value="in">IN</option>
                    <option value="fr">FR</option><option value="de">DE</option><option value="br">BR</option>
                    <option value="id">ID</option><option value="ru">RU</option><option value="gb">GB</option><option value="ca">CA</option>
                    <option value="jp">JP</option><option value="th">TH</option><option value="il">IL</option><option value="cz">CZ</option>
                    <option value="kr">KR</option><option value="sk">SK</option>
                </select>
                <button class="btn" onclick="setProxyCountry()" style="background:#8b5cf6;">Update Country</button>
            </div>

            <div class="card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                    <label style="color:#ef4444; margin-bottom:0;">Current Proxies (<span id="proxyCount">0</span>)</label>
                    <button class="del-btn" onclick="clearProxies()">🗑 Clear All</button>
                </div>
                <div id="proxyList" style="max-height:300px; overflow-y:auto; font-family:monospace; font-size:12px;"></div>
            </div>
        </div>
    </div>

    <div class="bottom-nav">
        <a href="#" class="nav-item active" id="nav-home" onclick="showHome(event)">🏠 Home</a>
        <a href="#" class="nav-item" id="nav-cookie" onclick="showCookie(event)">🍪 Cookie</a>
        <a href="#" class="nav-item" id="nav-batch" onclick="showBatches(event)">📦 Batches</a>
        <a href="#" class="nav-item" id="nav-proxy" onclick="showProxies(event)">🔌 Proxies</a>
        <a href="#" class="nav-item" id="nav-otp" onclick="showOTP(event)">📩 OTP</a>
        <a href="/logout" class="nav-item" style="color:#ef4444;">🚪 Logout</a>
    </div>
<script>
    function togglePass() { document.getElementById('customPass').style.display = document.getElementById('passMode').value === 'custom' ? 'block' : 'none'; }
    function toggleName() { document.getElementById('customName').style.display = document.getElementById('nameMode').value === 'custom' ? 'block' : 'none'; }
    function toggleAuto() { document.getElementById('autoConfig').style.display = document.getElementById('autoMode').value === 'auto' ? 'block' : 'none'; }
    
    function hideAll() {
        document.getElementById('mainForm').classList.add('hidden');
        document.getElementById('otp-container').classList.add('hidden');
        document.getElementById('batch-container').classList.add('hidden');
        document.getElementById('proxy-container').classList.add('hidden');
        document.getElementById('cookie-container').classList.add('hidden');
        
        document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    }
    
    function showHome(e) { if(e) e.preventDefault(); hideAll(); document.getElementById('mainForm').classList.remove('hidden'); document.getElementById('nav-home').classList.add('active'); }
    function showOTP(e) { if(e) e.preventDefault(); hideAll(); document.getElementById('otp-container').classList.remove('hidden'); document.getElementById('nav-otp').classList.add('active'); fetchOTPs(); }
    function showBatches(e) { if(e) e.preventDefault(); hideAll(); document.getElementById('batch-container').classList.remove('hidden'); document.getElementById('nav-batch').classList.add('active'); loadBatches(); }
    function showProxies(e) { if(e) e.preventDefault(); hideAll(); document.getElementById('proxy-container').classList.remove('hidden'); document.getElementById('nav-proxy').classList.add('active'); loadProxies(); }
    function showCookie(e) { if(e) e.preventDefault(); hideAll(); document.getElementById('cookie-container').classList.remove('hidden'); document.getElementById('nav-cookie').classList.add('active'); }

    function copyCode(code) { navigator.clipboard.writeText(code).then(() => alert("Copied: " + code)); }
    async function deleteOTPs() { if(!confirm("Delete all OTPs?")) return; await fetch('/api/delete_otps', { method: 'POST' }); fetchOTPs(); }

    async function fetchOTPs() {
        const res = await fetch('/api/otps');
        const otps = await res.json();
        const list = document.getElementById('otp-list');
        if (otps.length > 0) {
            list.innerHTML = otps.map(o => `<div class="otp-list-item"><div><span class="otp-email">${o.email}</span><span class="otp-code">${o.code}</span></div><button class="copy-btn" onclick="copyCode('${o.code}')">Copy</button></div>`).join('');
        } else { list.innerHTML = `<p style="color:#94a3b8; font-size:12px; text-align:center;">No OTPs.</p>`; }
    }

    async function extractCookies() {
        const raw = document.getElementById('cookieCombos').value.trim();
        if(!raw) return alert("Enter email|password combos");
        const proxyMode = document.getElementById('cookieProxyMode').value;
        const combos = raw.split('\\n').map(c => c.trim()).filter(c => c);
        const div = document.getElementById('cookieResults');
        div.style.display = 'block';
        div.innerHTML = `<p style="color:#fbbf24;">⏳ Extracting cookies for ${combos.length} account(s)...</p>`;
        const res = await fetch('/api/extract_cookie', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ combos, proxy_mode: proxyMode }) });
        const rd = await res.json();
        if(rd.status === 'success') {
            div.innerHTML = rd.results.map(acc => {
                let h = `<div class="result-box"><div style="color:#6d28d9; font-weight:700; margin-bottom:4px;">${acc.email}</div>`;
                if (acc.status === 'success') {
                    h += `<div style="color:#059669; font-weight:600; margin-bottom:4px;">✅ Success (UID: ${acc.uid})</div>
                          <div style="font-family:monospace; color:#0f172a; background:#ffffff; border:1px solid #cbd5e1; padding:8px; border-radius:8px; margin-bottom:8px; word-break:break-all;">${acc.cookie}</div>
                          <button class="copy-btn" onclick="copyCode('${acc.cookie}')">Copy Cookie</button>`;
                } else h += `<div style="color:#ef4444;">❌ ${acc.msg}</div>`;
                return h + `</div>`;
            }).join('');
        } else div.innerHTML = `<p style="color:#ef4444;">❌ ${rd.msg}</p>`;
    }

    async function loadBatches() {
        const res = await fetch('/api/batches');
        const batches = await res.json();
        const c = document.getElementById('batchList');
        if (!batches || batches.length === 0) { c.innerHTML = `<p style="color:#94a3b8; font-size:12px;">No batches yet.</p>`; return; }
        c.innerHTML = batches.map(b => {
            const isOld = b.batch_id === 0;
            const label = isOld ? '📜 Old (Batch #0)' : `Batch #${b.batch_id}`;
            return `
            <div class="batch-item ${isOld ? 'old' : ''}">
                <div class="batch-header">
                    <span class="batch-num ${isOld ? 'old' : ''}">${label}</span>
                    <span class="batch-counts">✅ ${b.success} &nbsp; ❌ ${b.failed}</span>
                </div>
                <div class="btn-row" style="margin-top:0;">
                    <a href="/download/success/${b.batch_id}" class="btn success" style="padding:8px; font-size:12px; text-decoration:none; text-align:center;">✅ CSV</a>
                    <a href="/download/failed/${b.batch_id}" class="btn failed" style="padding:8px; font-size:12px; text-decoration:none; text-align:center;">❌ CSV</a>
                    <button onclick="deleteBatch(${b.batch_id})" class="btn" style="padding:8px; font-size:12px; background:#dc2626; border:none;">🗑 Del</button>
                </div>
            </div>`;
        }).join('');
    }

    async function deleteBatch(bid) {
        if(!confirm(`Are you sure you want to DELETE ALL accounts from Batch #${bid}?`)) return;
        const res = await fetch(`/api/batch/delete/${bid}`, { method: 'POST' });
        const data = await res.json();
        if(data.status === 'success') { alert("Batch deleted!"); loadBatches(); }
        else alert("Error: " + data.msg);
    }

    async function loadProxies() {
        const res = await fetch('/api/proxies');
        const data = await res.json();
        document.getElementById('proxyCount').innerText = data.count;
        document.getElementById('proxyCountrySelect').value = data.country;
        
        const list = document.getElementById('proxyList');
        if (data.proxies.length > 0) {
            list.innerHTML = data.proxies.map(p => `<div style="padding:4px; border-bottom:1px solid #334155;">${p}</div>`).join('');
        } else { list.innerHTML = `<p style="color:#94a3b8;">No proxies in database.</p>`; }
    }

    async function addProxies() {
        const raw = document.getElementById('proxyInput').value.trim();
        if (!raw) return alert("Paste proxies first!");
        const lines = raw.split('\\n').map(l => l.trim()).filter(l => l);
        
        document.getElementById('proxyResult').innerText = "⏳ Adding...";
        const res = await fetch('/api/proxies/add', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ proxies: lines })
        });
        const data = await res.json();
        document.getElementById('proxyResult').innerText = data.status === 'success' ? `✅ Added ${data.added} proxies.` : "❌ Error: " + data.msg;
        document.getElementById('proxyInput').value = '';
        loadProxies();
    }

    async function clearProxies() {
        if (!confirm("Are you sure you want to DELETE ALL proxies?")) return;
        await fetch('/api/proxies/clear', { method: 'POST' });
        loadProxies();
    }

    async function setProxyCountry() {
        const country = document.getElementById('proxyCountrySelect').value;
        await fetch('/api/proxies/country', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ country: country })
        });
        alert("Proxy country updated to: " + country.toUpperCase());
    }
   async function addToPool() {
    const raw = document.getElementById('poolCombos').value.trim();
    if (!raw) return alert("Paste combos first!");
    const combos = raw.split('\n').map(c => c.trim()).filter(c => c);
    const div = document.getElementById('poolResult');
    div.innerText = "⏳ Adding...";
    try {
        const res = await fetch('/api/pool/add', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ combos })
        });
        const data = await res.json();
        if (data.status === 'success') {
            div.style.color = '#4ade80';
            div.innerText = `✅ Added! Serials: ${data.serials.join(', ')}`;
            document.getElementById('poolCombos').value = '';
        } else {
            div.style.color = '#ef4444';
            div.innerText = `❌ ${data.msg}`;
        }
    } catch(e) {
        div.style.color = '#ef4444';
        div.innerText = `❌ Error: ${e}`;
    }
}

async function deleteFromPool() {
    const raw = prompt("Enter serials to delete (comma-separated)\nOR type 'all' to delete all unused combos:");
    if (!raw) return;
    const div = document.getElementById('poolResult');
    try {
        if (raw.toLowerCase().trim() === 'all') {
            if (!confirm("Delete ALL unused combos from pool?")) return;
            const res = await fetch('/api/pool/delete', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ delete_all: true })
            });
            const data = await res.json();
            div.style.color = '#4ade80';
            div.innerText = `✅ Deleted ${data.deleted_count} combos`;
            return;
        }
        const serials = raw.split(',').map(s => s.trim()).filter(Boolean);
        if (!serials.length) return alert("No valid serials");
        const res = await fetch('/api/pool/delete', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ serials })
        });
        const data = await res.json();
        if (data.status === 'success') {
            div.style.color = '#4ade80';
            div.innerText = `✅ Deleted ${data.deleted_count} combos`;
        } else {
            div.style.color = '#ef4444';
            div.innerText = `❌ ${data.msg}`;
        }
    } catch(e) {
        div.style.color = '#ef4444';
        div.innerText = `❌ Error: ${e}`;
    }
}

    async function startBatch() {
        const rawEmails = document.getElementById('emails').value.trim();
        if (!rawEmails) return alert("Enter emails!");
        document.getElementById('logs').innerHTML = '';
        document.getElementById('startBtn').style.display = 'none';
        document.getElementById('stopBtn').style.display = 'block';
        await fetch('/api/start', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                emails: rawEmails.split('\\n').map(e => e.trim()).filter(e => e),
                os_mode: document.getElementById('osMode').value,
                pass_mode: document.getElementById('passMode').value,
                custom_pass: document.getElementById('customPass').value,
                proxy_mode: document.getElementById('proxyMode').value,
                name_mode: document.getElementById('nameMode').value,
                custom_name: document.getElementById('customName').value,
                hotmail_name: document.getElementById('hotmailName').value,
                lang: document.getElementById('lang').value,
                auto_mode: document.getElementById('autoMode').value,
                auto_batch_size: parseInt(document.getElementById('autoBatchSize').value) || 5,
                auto_delay_minutes: parseInt(document.getElementById('autoDelay').value) || 5
            })
        });
    }
    async function stopBatch() { if (!confirm("Stop process?")) return; await fetch('/api/stop', { method: 'POST' }); document.getElementById('stopBtn').style.display = 'none'; }
    
    async function readHotmail() {
        const raw = document.getElementById('readerCombo').value.trim();
        if(!raw) return alert("Enter combos");
        const codeType = document.getElementById('readerType').value;
        const combos = raw.split('\\n').map(c => c.trim()).filter(c => c);
        const div = document.getElementById('readerResult');
        div.style.display = 'block';
        div.innerHTML = `<p style="color:#fbbf24;">⏳ Fetching ${codeType.toUpperCase()} for ${combos.length}...</p>`;
        const res = await fetch('/api/hotmail_reader', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ combos, type: codeType }) });
        const rd = await res.json();
        if(rd.status === 'success') {
            div.innerHTML = rd.results.map(acc => {
                let h = `<div style="margin-bottom:12px; border-left:3px solid #8b5cf6; padding-left:10px;"><div style="color:#6d28d9; font-weight:700; font-size:13px;">${acc.email}</div>`;
                if (acc.status === 'success') {
                    h += acc.data.length === 0 ? `<div style="color:#64748b; font-size:11px; font-style:italic;">No code.</div>` :
                        acc.data.map(m => `<div style="display:flex; justify-content:space-between; margin-top:4px; background:#ffffff; border:1px solid #e2e8f0; padding:8px 10px; border-radius:8px; align-items:center;"><span style="color:#059669; font-weight:bold; letter-spacing:2px;">${m.otp}</span><button class="copy-btn" onclick="copyCode('${m.otp}')">Copy</button></div>`).join('');
                } else h += `<div style="color:#ef4444; font-size:11px;">❌ ${acc.msg}</div>`;
                return h + `</div>`;
            }).join('');
        } else div.innerHTML = `<p style="color:#ef4444;">❌ ${rd.msg}</p>`;
    }

    setInterval(async () => {
        const res = await fetch('/api/status');
        const data = await res.json();
        if (data.is_running) {
            document.getElementById('status').innerText = `⚙️ Running B#${data.batch_number} (${data.success}/${data.total})`;
            document.getElementById('status').style.background = '#2563eb';
            document.getElementById('status').style.color = '#ffffff';
            document.getElementById('startBtn').style.display = 'none';
            document.getElementById('stopBtn').style.display = 'inline-flex';
        } else {
            document.getElementById('status').innerText = "🟢 Status: Idle";
            document.getElementById('status').style.background = '#f1f5f9';
            document.getElementById('status').style.color = '#334155';
            document.getElementById('startBtn').style.display = 'inline-flex';
            document.getElementById('stopBtn').style.display = 'none';
        }
        const logs = document.getElementById('logs');
        if (data.logs.length > 0) {
            logs.innerHTML = data.logs.map(l => `<div class="${l.color}">[${l.time}] ${l.msg}</div>`).join('');
            logs.scrollTop = logs.scrollHeight;
        }
        if (!document.getElementById('otp-container').classList.contains('hidden')) fetchOTPs();
    }, 3000);
</script>
</body></html>
"""

# ══════════════════════════════════════════════════════════
# WEB ROUTES
# ══════════════════════════════════════════════════════════
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        uid = request.form.get('user_id', '').strip()
        pwd = request.form.get('password', '')
        if pwd == WEB_PASSWORD and (uid == ADMIN_ID or is_authorized(uid)):
            session['logged_in'] = True
            session['user_id'] = uid
            return redirect(url_for('home'))
        return render_template_string(LOGIN_TEMPLATE, error="Wrong ID or Password")
    return render_template_string(LOGIN_TEMPLATE)

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    session.pop('user_id', None)
    return redirect(url_for('login'))

@app.route('/')
def home():
    if not session.get('logged_in'): return redirect(url_for('login'))
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/status')
def get_status():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    
    state = WEB_STATE.get(uid, {"success": 0, "total": 0, "batch_number": None})
    logs = WEB_LOGS.get(uid, [])
    return jsonify({"is_running": IS_RUNNING.get(uid, False), "success": state.get("success", 0), "total": state.get("total", 0),
                    "batch_number": state.get("batch_number"), "logs": logs})

@app.route('/api/batch/delete/<int:batch_id>', methods=['POST'])
def api_batch_delete(batch_id):
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    try:
        supabase.table("accounts").delete().eq("user_id", str(uid)).eq("batch_id", batch_id).execute()
        supabase.table("failed_accounts").delete().eq("user_id", str(uid)).eq("batch_id", batch_id).execute()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api/pool/add', methods=['POST'])
def api_pool_add():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    combos = data.get('combos', [])
    added_serials = []
    
    for c in combos:
        parts = c.split('|')
        if len(parts) < 4: continue
        email = parts[0].strip()
        if '@' not in email: continue
        
        try:
            res = supabase.table("email_pool").insert({
                "user_id": str(uid), "email": email, "password": parts[1].strip(), 
                "refresh_token": parts[2].strip(), "client_id": parts[3].strip(), 
                "full_combo": c
            }).execute()
            if res.data: added_serials.append(str(res.data[0]['id']))
        except Exception as e: print(f"Pool insert error: {e}")
            
    if not added_serials:
        return jsonify({"status": "error", "msg": "No valid combos found (need email|pass|token|id)"})
    return jsonify({"status": "success", "serials": added_serials})

@app.route('/api/pool/delete', methods=['POST'])
def api_pool_delete():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    try:
        if data.get('delete_all'):
            res = supabase.table("email_pool").delete().eq("user_id", str(uid)).eq("is_used", False).execute()
            return jsonify({"status": "success", "deleted_count": len(res.data)})
        serials = data.get('serials', [])
        if not serials: return jsonify({"status": "error", "msg": "No serials provided"})
        res = supabase.table("email_pool").delete().eq("user_id", str(uid)).in_("id", serials).execute()
        return jsonify({"status": "success", "deleted_count": len(res.data)})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api/otps')
def get_otps():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    try:
        r = supabase.table("otps").select("email, code").eq("user_id", str(uid)).order("created_at", desc=True).limit(50).execute()
        return jsonify(r.data)
    except: return jsonify([])

@app.route('/api/delete_otps', methods=['POST'])
def api_delete_otps():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    try:
        supabase.table("otps").delete().eq("user_id", str(uid)).neq("id", 0).execute()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api/batches')
def api_batches():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    try:
        acc = fetch_all_rows("accounts", "batch_id", uid)
        fail = fetch_all_rows("failed_accounts", "batch_id", uid)
        counts = {}
        for row in acc:
            b = row.get('batch_id')
            if b is None: continue
            counts.setdefault(b, {"success": 0, "failed": 0})["success"] += 1
        for row in fail:
            b = row.get('batch_id')
            if b is None: continue
            counts.setdefault(b, {"success": 0, "failed": 0})["failed"] += 1
        result = [{"batch_id": k, "success": v["success"], "failed": v["failed"]} for k, v in sorted(counts.items(), reverse=True)]
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/proxies')
def api_get_proxies():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    proxies = load_proxies(uid)
    return jsonify({"proxies": proxies, "count": len(proxies), "country": PROXY_COUNTRY})

@app.route('/api/proxies/add', methods=['POST'])
def api_add_proxies():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    proxies = data.get('proxies', [])
    added = 0
    for p in proxies:
        if ':' not in p: continue
        try:
            supabase.table("proxies").insert({"user_id": str(uid), "proxy_str": p}).execute()
            added += 1
        except: pass
    return jsonify({"status": "success", "added": added})

@app.route('/api/proxies/clear', methods=['POST'])
def api_clear_proxies():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    try:
        supabase.table("proxies").delete().eq("user_id", str(uid)).neq("proxy_str", "___SOMETHING_IMPOSSIBLE___").execute()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api/proxies/country', methods=['POST'])
def api_proxy_country():
    global PROXY_COUNTRY
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    PROXY_COUNTRY = data.get('country', 'fr')
    return jsonify({"status": "success", "country": PROXY_COUNTRY})

@app.route('/api/start', methods=['POST'])
def api_start():
    global IS_RUNNING, WEB_LOGS
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    if IS_RUNNING.get(uid, False): return jsonify({"error": "Already running"}), 400
    
    data = request.json
    raw = data.get('emails', [])
    if not raw: return jsonify({"error": "No emails"}), 400
    edl = []
    for line in raw:
        e = line.split('|')[0].strip()
        if '@' in e: edl.append({"email": e, "full_combo": line})
    if not edl: return jsonify({"error": "No valid emails"}), 400
    if data['pass_mode'] == 'fix':
        tz = datetime.timezone(datetime.timedelta(hours=6))
        password = f"SOHAV{datetime.datetime.now(tz).day}"
    else:
        password = data.get('custom_pass', '')
        if not password: return jsonify({"error": "Password required"}), 400
    
    WEB_LOGS[uid] = []
    add_web_log(uid, f"Starting {len(edl)} accounts...", "cyan")
    
    lang = data.get('lang', 'us')
    auto_mode = data.get('auto_mode', 'normal') == 'auto'
    auto_bs = int(data.get('auto_batch_size', 5))
    auto_dm = int(data.get('auto_delay_minutes', 5))
    name_mode = data.get('name_mode', 'auto')
    custom_name = data.get('custom_name', '') if name_mode == 'custom' else ''
    
    if auto_mode:
        add_web_log(uid, f"⚡ AUTO MODE: {auto_bs} accounts per round, {auto_dm}min delay", "yellow")
    
    threading.Thread(target=execute_batch, args=(
        uid, edl, password, lang,
        custom_name, data.get('hotmail_name', '').strip(),
        data['proxy_mode'] == 'yes', data.get('os_mode', 'ios'), True,
        auto_mode, auto_bs, auto_dm, name_mode
    )).start()
    return jsonify({"status": "started"})

@app.route('/api/stop', methods=['POST'])
def api_stop():
    global IS_RUNNING, CURRENT_BATCH_ID, CANCEL_EVENTS
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    
    if uid in CANCEL_EVENTS:
        CANCEL_EVENTS[uid].set()  # Stop specific user's process
    IS_RUNNING[uid] = False
    if uid in CURRENT_BATCH_ID: CURRENT_BATCH_ID[uid] += 1
    add_web_log(uid, "🛑 Stop requested...", "red")
    return jsonify({"status": "stopping"})

@app.route('/api/extract_cookie', methods=['POST'])
def api_extract_cookie():
    uid = session.get('user_id')
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    combos = data.get('combos', [])
    proxy_mode = data.get('proxy_mode', 'no') == 'yes'
    if not combos: return jsonify({"status": "error", "msg": "No combos"})
    
    proxies = load_proxies(uid) if proxy_mode else []
    if proxy_mode and not proxies:
        return jsonify({"status": "error", "msg": "Proxies selected but DB is empty"})
    
    cancel_ev = CANCEL_EVENTS.get(uid, threading.Event())
    results = []
    def process_combo(combo):
        parts = combo.split('|')
        email = parts[0].strip()
        password = parts[1].strip() if len(parts) > 1 else ""
        
        if not password:
            return {"email": email, "status": "error", "msg": "Password missing"}
            
        assigned_proxy = parse_proxy(random.choice(proxies)) if proxy_mode else None
        res, err = fb_login_extract_cookie(email, password, assigned_proxy, random.choice(['ios', 'android']), cancel_ev)
        
        if res:
            return {"email": email, "status": "success", "uid": res['uid'], "cookie": res['cookie']}
        return {"email": email, "status": "error", "msg": err}

    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(process_combo, c) for c in combos]
        for f in futures: results.append(f.result())
        
    return jsonify({"status": "success", "results": results})

@app.route('/api/hotmail_reader', methods=['POST'])
def api_hotmail_reader():
    uid = get_authenticated_user()
    if not uid: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    combos = data.get('combos', [])
    code_type = data.get('type', 'facebook')
    if not combos: return jsonify({"status": "error", "msg": "No combos"})
    results = []
    def process_combo(combo):
        email_addr = combo.split('|')[0] if len(combo.split('|')) > 0 else combo
        code, error = get_code_via_api(combo, code_type=code_type)
        if error: return {"email": email_addr, "status": "error", "msg": error}
        msgs = [{"otp": code}] if code else []
        return {"email": email_addr, "status": "success", "data": msgs}
    with ThreadPoolExecutor(max_workers=5) as ex:
        futures = [ex.submit(process_combo, c) for c in combos]
        for f in futures: results.append(f.result())
    return jsonify({"status": "success", "results": results})

# ─── DOWNLOADS ───────────────────────────────────────────
@app.route('/download/success')
def download_success():
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = fetch_all_rows("accounts", "uid, password, cookie, full_combo", uid)
        if not rows: return "No Data", 404
        out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
        mem = _write_csv(['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], out)
        return send_file(mem, as_attachment=True, download_name="all_success.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

@app.route('/download/failed')
def download_failed():
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = fetch_all_rows("failed_accounts", "full_combo, reason", uid)
        if not rows: return "No Data", 404
        out = [[x.get('full_combo'), x.get('reason')] for x in rows]
        mem = _write_csv(['FULL_MAIL', 'REASON'], out)
        return send_file(mem, as_attachment=True, download_name="all_failed.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

@app.route('/download/today/success')
def download_today_success():
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = fetch_today_rows("accounts", "uid, password, cookie, full_combo", uid)
        if not rows: return "No data today", 404
        out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
        mem = _write_csv(['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], out)
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        return send_file(mem, as_attachment=True, download_name=f"today_success_{today_str}.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

@app.route('/download/today/failed')
def download_today_failed():
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = fetch_today_rows("failed_accounts", "full_combo, reason", uid)
        if not rows: return "No data today", 404
        out = [[x.get('full_combo'), x.get('reason')] for x in rows]
        mem = _write_csv(['FULL_MAIL', 'REASON'], out)
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        return send_file(mem, as_attachment=True, download_name=f"today_failed_{today_str}.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

@app.route('/download/success/<int:batch_id>')
def download_success_batch(batch_id):
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = []
        offset = 0
        while True:
            r = supabase.table("accounts").select("uid, password, cookie, full_combo") \
                .eq("user_id", str(uid)).eq("batch_id", batch_id).range(offset, offset + 999).execute()
            if not r.data: break
            rows.extend(r.data)
            if len(r.data) < 1000: break
            offset += 1000
        if not rows: return "No data for this batch", 404
        out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
        mem = _write_csv(['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], out)
        return send_file(mem, as_attachment=True, download_name=f"batch_{batch_id}_success.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

@app.route('/download/failed/<int:batch_id>')
def download_failed_batch(batch_id):
    uid = session.get('user_id')
    if not uid: return redirect(url_for('login'))
    try:
        rows = []
        offset = 0
        while True:
            r = supabase.table("failed_accounts").select("full_combo, reason") \
                .eq("user_id", str(uid)).eq("batch_id", batch_id).range(offset, offset + 999).execute()
            if not r.data: break
            rows.extend(r.data)
            if len(r.data) < 1000: break
            offset += 1000
        if not rows: return "No data for this batch", 404
        out = [[x.get('full_combo'), x.get('reason')] for x in rows]
        mem = _write_csv(['FULL_MAIL', 'REASON'], out)
        return send_file(mem, as_attachment=True, download_name=f"batch_{batch_id}_failed.csv", mimetype='text/csv')
    except Exception as e: return f"Error: {e}", 500

# ══════════════════════════════════════════════════════════
# BOT 1 (CREATOR)
# ══════════════════════════════════════════════════════════
user_states = {}

def get_main_menu_1(chat_id):
    m = ReplyKeyboardMarkup(resize_keyboard=True)
    m.add(KeyboardButton('🚀 Create Account'))
    m.add(KeyboardButton('🔢 Create from Serial'))
    m.add(KeyboardButton('📩 Hotmail Reader'), KeyboardButton('🔄 Retry Checkpoints'))
    m.add(KeyboardButton('🍪 Extract Cookie'))
    if IS_RUNNING.get(chat_id, False): m.add(KeyboardButton('🛑 Stop Process'))
    if str(chat_id) == ADMIN_ID:
        m.add(KeyboardButton('⚙️ Admin Panel'), KeyboardButton('🔌 Proxies'))
    return m

@bot1.message_handler(commands=['start'])
def send_welcome_1(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return bot1.reply_to(message, "⛔ Access Denied!")
    bot1.reply_to(message, f"Welcome!\n🆔 `{chat_id}`", reply_markup=get_main_menu_1(chat_id), parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '🛑 Stop Process')
def stop_process(message):
    uid = message.chat.id
    if uid in CANCEL_EVENTS: CANCEL_EVENTS[uid].set()  # Stop specific user's process
    IS_RUNNING[uid] = False
    if uid in CURRENT_BATCH_ID: CURRENT_BATCH_ID[uid] += 1
    user_states[uid] = {}
    bot1.send_message(uid, "🛑 Stopping...", reply_markup=get_main_menu_1(uid))

@bot1.message_handler(func=lambda m: m.text == '🔌 Proxies')
def proxy_menu(message):
    if str(message.chat.id) != ADMIN_ID: return
    m = ReplyKeyboardMarkup(resize_keyboard=True)
    m.add(KeyboardButton('➕ Add Proxy'), KeyboardButton('👀 View Proxies'))
    m.add(KeyboardButton('🗑 Clear Proxies'), KeyboardButton('🌍 Proxy Country'))
    m.add(KeyboardButton('🔙 Back to Menu'))
    bot1.send_message(message.chat.id, f"🔌 **Proxy Manager**\nTotal: `{len(load_proxies(message.chat.id))}`\nCurrent Country: `{PROXY_COUNTRY}`", reply_markup=m, parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '🌍 Proxy Country')
def proxy_country_menu(message):
    if str(message.chat.id) != ADMIN_ID: return
    countries = ['us', 'bd', 'in', 'fr', 'de', 'br', 'id', 'ru', 'gb', 'ca', 'jp', 'th', 'il', 'cz', 'kr', 'sk']
    mk = InlineKeyboardMarkup()
    row = []
    for c in countries:
        row.append(InlineKeyboardButton(c.upper(), callback_data=f"set_pc_{c}"))
    for i in range(0, len(row), 3):
        mk.row(*row[i:i+3])
    bot1.send_message(message.chat.id, f"Select Proxy Country (Current: {PROXY_COUNTRY}):", reply_markup=mk)

@bot1.callback_query_handler(func=lambda call: call.data.startswith('set_pc_'))
def set_proxy_country_cb(call):
    global PROXY_COUNTRY
    PROXY_COUNTRY = call.data.split('_')[2]
    bot1.answer_callback_query(call.id, f"Country set to {PROXY_COUNTRY.upper()}")
    bot1.edit_message_text(f"✅ Proxy Country updated to: `{PROXY_COUNTRY.upper()}`", call.message.chat.id, call.message.message_id, parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '➕ Add Proxy')
def add_proxy(message):
    if str(message.chat.id) != ADMIN_ID: return
    user_states[message.chat.id] = {'step': 'adding_proxy'}
    bot1.send_message(message.chat.id, "Paste proxies (ip:port or ip:port:user:pass)", reply_markup=ReplyKeyboardRemove())

@bot1.message_handler(func=lambda m: user_states.get(m.chat.id, {}).get('step') == 'adding_proxy')
def save_proxy(message):
    chat_id = message.chat.id
    lines = [l.strip() for l in message.text.split('\n') if ':' in l]
    if not lines: return bot1.send_message(chat_id, "❌ No valid proxy")
    added = 0
    for line in lines:
        try:
            supabase.table("proxies").insert({"user_id": str(chat_id), "proxy_str": line}).execute()
            added += 1
        except: pass
    user_states[chat_id] = {}
    bot1.send_message(chat_id, f"✅ Added {added}", reply_markup=get_main_menu_1(chat_id))

@bot1.message_handler(func=lambda m: m.text == '👀 View Proxies')
def view_proxies(message):
    if str(message.chat.id) != ADMIN_ID: return
    p = load_proxies(message.chat.id)
    if not p: return bot1.send_message(message.chat.id, "❌ None")
    t = "🔌 **Proxies:**\n\n" + "\n".join([f"`{x}`" for x in p[:20]])
    if len(p) > 20: t += f"\n...and {len(p)-20} more."
    bot1.send_message(message.chat.id, t, parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '🗑 Clear Proxies')
def clear_proxies(message):
    if str(message.chat.id) != ADMIN_ID: return
    try:
        supabase.table("proxies").delete().eq("user_id", str(message.chat.id)).neq("proxy_str", "___SOMETHING_IMPOSSIBLE___").execute()
        bot1.send_message(message.chat.id, "✅ All proxies deleted.", reply_markup=get_main_menu_1(message.chat.id))
    except Exception as e: 
        bot1.send_message(message.chat.id, f"Err: {e}", reply_markup=get_main_menu_1(message.chat.id))

@bot1.message_handler(func=lambda m: m.text == '🔙 Back to Menu')
def back_to_menu(message):
    user_states[message.chat.id] = {}
    bot1.send_message(message.chat.id, "Main Menu:", reply_markup=get_main_menu_1(message.chat.id))

@bot1.message_handler(func=lambda m: m.text == '⚙️ Admin Panel')
def admin_panel(message):
    if str(message.chat.id) != ADMIN_ID: return
    user_states[message.chat.id] = {'step': 'admin_panel'}
    m = ReplyKeyboardMarkup(resize_keyboard=True)
    m.add(KeyboardButton('➕ Add User'), KeyboardButton('➖ Remove User'))
    m.add(KeyboardButton('👥 List Users'), KeyboardButton('🔙 Back to Menu'))
    bot1.send_message(message.chat.id, "⚙️ **Admin Panel**", reply_markup=m, parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '📩 Hotmail Reader')
def hotmail_reader_menu(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    user_states[chat_id] = {'step': 'reader_type'}
    m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
    m.add('Facebook', 'All (Any Code)'); m.add('Instagram', 'Google'); m.add('🔙 Cancel')
    bot1.send_message(chat_id, "📩 Code Type:", reply_markup=m)

@bot1.message_handler(func=lambda m: m.text == '🍪 Extract Cookie')
def extract_cookie_menu(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    if IS_RUNNING.get(chat_id, False): return bot1.send_message(chat_id, "⚠️ Creator is running! Please wait or stop it first.")
    user_states[chat_id] = {'step': 'extract_cookie_combos'}
    bot1.send_message(chat_id, "🍪 **Cookie Extractor**\n\nPlease paste `email|password` combos (one per line):", reply_markup=ReplyKeyboardRemove(), parse_mode='Markdown')

@bot1.message_handler(func=lambda m: user_states.get(m.chat.id, {}).get('step') == 'extract_cookie_combos')
def process_extract_cookie(message):
    chat_id = message.chat.id
    lines = [l.strip() for l in message.text.split('\n') if l.strip()]
    user_states[chat_id] = {}
    bot1.send_message(chat_id, f"⏳ Extracting cookies for {len(lines)} accounts...", reply_markup=get_main_menu_1(chat_id))
    
    cancel_ev = CANCEL_EVENTS.get(chat_id, threading.Event())
    
    def run_extraction(combos):
        for combo in combos:
            parts = combo.split('|')
            email = parts[0].strip()
            password = parts[1].strip() if len(parts) > 1 else ""
            
            if not password:
                bot1.send_message(chat_id, f"❌ `{email}` — Password missing", parse_mode='Markdown')
                continue
                
            assigned_proxy = parse_proxy(random.choice(load_proxies(chat_id))) if len(load_proxies(chat_id)) > 0 else None
            res, err = fb_login_extract_cookie(email, password, assigned_proxy, random.choice(['ios', 'android']), cancel_ev)
            
            if res:
                msg = f"✅ **SUCCESS**\n📧 `{email}`\n🆔 `{res['uid']}`\n\n🍪 **Cookie:**\n`{res['cookie']}`"
                bot1.send_message(chat_id, msg, parse_mode='Markdown')
            else:
                bot1.send_message(chat_id, f"❌ **FAILED**\n📧 `{email}`\n📝 Reason: `{err}`", parse_mode='Markdown')

    threading.Thread(target=run_extraction, args=(lines,)).start()

@bot1.message_handler(commands=['create'])
@bot1.message_handler(func=lambda m: m.text == '🚀 Create Account')
def start_creation(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    if IS_RUNNING.get(chat_id, False): return bot1.send_message(chat_id, "⚠️ Running!")
    user_states[chat_id] = {'step': 'emails'}
    bot1.send_message(chat_id, "📧 **Paste emails** OR **Send a .xlsx / .txt / .csv file** containing combos:", reply_markup=ReplyKeyboardRemove(), parse_mode='Markdown')

@bot1.message_handler(func=lambda m: m.text == '🔢 Create from Serial')
def start_serial_creation(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    if IS_RUNNING.get(chat_id, False): return bot1.send_message(chat_id, "⚠️ Running!")
    user_states[chat_id] = {'step': 'serial_input'}
    bot1.send_message(chat_id, "🔢 **Paste Serial Numbers:**\n\n(Ex: `1, 2, 5` or `1-5` or one per line)", parse_mode='Markdown', reply_markup=ReplyKeyboardRemove())

@bot1.message_handler(func=lambda m: m.text == '🔄 Retry Checkpoints')
def retry_checkpoints_menu(message):
    chat_id = message.chat.id
    try:
        res = supabase.table("failed_accounts").select("full_combo").eq("user_id", str(chat_id)).eq("reason", "CHECKPOINT").limit(10).execute()
        if not res.data: return bot1.send_message(chat_id, "✅ No checkpoint accounts in database!")
        
        mk = InlineKeyboardMarkup()
        for row in res.data:
            full_combo = row['full_combo']
            email = full_combo.split('|')[0]
            rid = str(uuid.uuid4())[:8]
            CHECKPOINT_RETRY_POOL[rid] = {"email": email, "full_combo": full_combo, "owner_id": chat_id}
            mk.add(InlineKeyboardButton(f"🔄 {email}", callback_data=f"retry_chk_{rid}"))
        bot1.send_message(chat_id, "🔄 **Checkpoint Retry List:**", reply_markup=mk, parse_mode='Markdown')
    except Exception as e:
        bot1.send_message(chat_id, f"Err: {e}")

@bot1.callback_query_handler(func=lambda call: call.data.startswith('retry_chk_'))
def retry_checkpoint_cb(call):
    rid = call.data.split('_')[2]
    if rid in CHECKPOINT_RETRY_POOL:
        mk = InlineKeyboardMarkup()
        mk.row(InlineKeyboardButton("📱 iOS", callback_data=f"retry_os_{rid}_ios"), InlineKeyboardButton("🤖 Android", callback_data=f"retry_os_{rid}_android"))
        bot1.edit_message_text("📱 **Select OS for Retry:**", call.message.chat.id, call.message.message_id, reply_markup=mk, parse_mode='Markdown')
    else:
        bot1.answer_callback_query(call.id, "Expired.", show_alert=True)

@bot1.callback_query_handler(func=lambda call: call.data.startswith('retry_os_'))
def retry_os_cb(call):
    parts = call.data.split('_')
    rid = parts[2]
    os_type = parts[3]
    if rid not in CHECKPOINT_RETRY_POOL:
        return bot1.answer_callback_query(call.id, "Expired.", show_alert=True)
    
    CHECKPOINT_RETRY_POOL[rid]['os_type'] = os_type
    
    mk = InlineKeyboardMarkup()
    langs = ['us', 'bd', 'de', 'fr', 'br', 'id', 'jp', 'th', 'in', 'il', 'cz', 'kr', 'sk', 'ar']
    row = []
    for l in langs:
        row.append(InlineKeyboardButton(l.upper(), callback_data=f"retry_lang_{rid}_{l}"))
    for i in range(0, len(row), 3):
        mk.row(*row[i:i+3])
        
    bot1.edit_message_text(f"🌍 **Select Language for Retry ({os_type.upper()}):**", call.message.chat.id, call.message.message_id, reply_markup=mk, parse_mode='Markdown')

@bot1.callback_query_handler(func=lambda call: call.data.startswith('retry_lang_'))
def retry_lang_cb(call):
    parts = call.data.split('_')
    rid = parts[2]
    lang = parts[3]
    
    if rid not in CHECKPOINT_RETRY_POOL:
        return bot1.answer_callback_query(call.id, "Expired.", show_alert=True)
        
    item = CHECKPOINT_RETRY_POOL.pop(rid)
    chat_id = call.message.chat.id
    owner_id = item.get('owner_id', chat_id)
    
    cfg = LAST_BATCH_CONFIG.get(owner_id, {
        'password': 'SOHAV17', 'custom_name': '', 'use_proxy': True, 'os_type': 'ios'
    })
    
    os_type = item.get('os_type', cfg['os_type'])
    
    bot1.edit_message_text(f"🔄 Retrying `{item['email']}` with {os_type.upper()} | {lang.upper()}...", chat_id, call.message.message_id, parse_mode='Markdown')
    threading.Thread(target=execute_batch, args=(
        owner_id, [{"email": item['email'], "full_combo": item['full_combo']}],
        cfg['password'], lang, cfg['custom_name'], "",
        cfg['use_proxy'], os_type, False, False, 5, 5, 'auto'
    )).start()

def process_extracted_emails(chat_id, edl):
    if not edl:
        user_states[chat_id] = {}
        return bot1.send_message(chat_id, "❌ No valid emails found. Please try again.", reply_markup=get_main_menu_1(chat_id))
    st = user_states[chat_id]
    st['email_data_list'] = edl
    st['step'] = 'os_mode'
    m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
    m.add('iOS', 'Android'); m.add('🔙 Cancel')
    bot1.send_message(chat_id, f"✅ {len(edl)} emails found.\n📱 OS:", reply_markup=m)

@bot1.message_handler(content_types=['document'])
def handle_document(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    if chat_id not in user_states or user_states[chat_id].get('step') != 'emails': 
        return bot1.reply_to(message, "⚠️ Please click '🚀 Create Account' first.")
        
    file_info = bot1.get_file(message.document.file_id)
    downloaded_file = bot1.download_file(file_info.file_path)
    
    file_name = message.document.file_name.lower()
    edl = []
    
    try:
        if file_name.endswith('.xlsx'):
            wb = openpyxl.load_workbook(io.BytesIO(downloaded_file), read_only=True, data_only=True)
            ws = wb.active
            for row in ws.iter_rows(values_only=True):
                row_data = [str(cell).strip() for cell in row if cell is not None]
                if not row_data: continue
                
                if len(row_data) >= 4:
                    combo = "|".join(row_data[:4])
                elif len(row_data) == 1:
                    combo = row_data[0]
                else:
                    combo = "|".join(row_data)
                    
                if '@' in combo:
                    email = combo.split('|')[0].strip() if '|' in combo else combo.strip()
                    if '@' in email:
                        edl.append({"email": email, "full_combo": combo})
        elif file_name.endswith('.txt') or file_name.endswith('.csv'):
            text = downloaded_file.decode('utf-8', errors='ignore')
            lines = [l.strip() for l in text.split('\n') if l.strip()]
            for l in lines:
                e = l.split('|')[0].strip() if '|' in l else l.split(',')[0].strip()
                if '@' in e:
                    combo = l.replace(',', '|') if ',' in l and '|' not in l else l
                    edl.append({"email": e, "full_combo": combo})
        else:
            return bot1.reply_to(message, "❌ Unsupported file format. Send .xlsx, .txt, or .csv")
            
        process_extracted_emails(chat_id, edl)
    except Exception as e:
        bot1.send_message(chat_id, f"❌ Error reading file: {e}")
        user_states[chat_id] = {}

@bot1.message_handler(func=lambda m: True)
def handle_inputs(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    if chat_id not in user_states: return
    st = user_states[chat_id]

    if st['step'] == 'admin_panel':
        if message.text == '➕ Add User':
            st['step'] = 'admin_add_user'
            bot1.send_message(chat_id, "✍️ Enter User ID to authorize:", reply_markup=ReplyKeyboardRemove())
        elif message.text == '➖ Remove User':
            st['step'] = 'admin_remove_user'
            bot1.send_message(chat_id, "✍️ Enter User ID to remove:", reply_markup=ReplyKeyboardRemove())
        elif message.text == '👥 List Users':
            users = load_auth_users()
            bot1.send_message(chat_id, "👥 **Authorized Users:**\n\n" + "\n".join([f"`{u}`" for u in users]), parse_mode='Markdown', reply_markup=get_main_menu_1(chat_id))
            user_states[chat_id] = {}
        else:
            bot1.send_message(chat_id, "❌ Invalid choice.", reply_markup=get_main_menu_1(chat_id))
            user_states[chat_id] = {}

    elif st['step'] == 'admin_add_user':
        try:
            save_auth_user(message.text.strip())
            bot1.send_message(chat_id, f"✅ User `{message.text.strip()}` added!", parse_mode='Markdown', reply_markup=get_main_menu_1(chat_id))
        except Exception as e:
            bot1.send_message(chat_id, f"❌ Error: {e}", reply_markup=get_main_menu_1(chat_id))
        user_states[chat_id] = {}

    elif st['step'] == 'admin_remove_user':
        try:
            remove_auth_user(message.text.strip())
            bot1.send_message(chat_id, f"✅ User `{message.text.strip()}` removed!", parse_mode='Markdown', reply_markup=get_main_menu_1(chat_id))
        except Exception as e:
            bot1.send_message(chat_id, f"❌ Error: {e}", reply_markup=get_main_menu_1(chat_id))
        user_states[chat_id] = {}

    elif st['step'] == 'reader_type':
        t = message.text.lower()
        if 'facebook' in t: st['reader_type'] = 'facebook'
        elif 'all' in t: st['reader_type'] = 'all'
        elif 'instagram' in t: st['reader_type'] = 'instagram'
        elif 'google' in t: st['reader_type'] = 'google'
        elif 'cancel' in t:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else: return bot1.send_message(chat_id, "❌ From buttons.")
        st['step'] = 'hotmail_reader'
        bot1.send_message(chat_id, f"✅ {st['reader_type'].upper()}.\nPaste combos:", reply_markup=ReplyKeyboardRemove())

    elif st['step'] == 'emails':
        lines = [l.strip() for l in message.text.split('\n') if l.strip()]
        edl = []
        for l in lines:
            e = l.split('|')[0].strip()
            if '@' in e: edl.append({"email": e, "full_combo": l})
        process_extracted_emails(chat_id, edl)

    elif st['step'] == 'serial_input':
        text = message.text.strip()
        serial_set = set()
        tokens = re.split(r'[,\s\n]+', text)
        for t in tokens:
            if not t: continue
            if '-' in t:
                try:
                    s, e = map(int, t.split('-'))
                    serial_set.update(range(s, e+1))
                except: pass
            else:
                try: serial_set.add(int(t))
                except: pass
                
        if not serial_set:
            return bot1.send_message(chat_id, "❌ No valid serials found. Try again (ex: 1, 2, 3).")
            
        try:
            serials_list = list(serial_set)
            res = supabase.table("email_pool").select("*").eq("user_id", str(chat_id)).in_("id", serials_list).eq("is_used", False).execute()
            
            if not res.data:
                return bot1.send_message(chat_id, "❌ Serial(s) not found or already used in database.")
                
            edl = []
            fetched_ids = []
            for row in res.data:
                edl.append({"email": row['email'], "full_combo": row['full_combo']})
                fetched_ids.append(row['id'])
                
            supabase.table("email_pool").update({"is_used": True}).in_("id", fetched_ids).execute()
            
            st['email_data_list'] = edl
            st['step'] = 'os_mode'
            m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
            m.add('iOS', 'Android'); m.add('🔙 Cancel')
            bot1.send_message(chat_id, f"✅ Found {len(edl)} emails from serials.\n📱 OS:", reply_markup=m)
            
        except Exception as e:
            return bot1.send_message(chat_id, f"❌ DB Error: {e}")

    elif st['step'] == 'hotmail_reader':
        lines = [l.strip() for l in message.text.split('\n') if l.strip()]
        ct = st.get('reader_type', 'facebook')
        bot1.send_message(chat_id, f"⏳ Fetching {ct.upper()} for {len(lines)}...", reply_markup=get_main_menu_1(chat_id))
        cancel_ev = CANCEL_EVENTS.get(chat_id, threading.Event())
        def bulk(combos):
            res = []
            for c in combos:
                if cancel_ev.is_set(): res.append("🛑 Cancelled."); break
                ea = c.split('|')[0] if len(c.split('|')) > 0 else c
                code, err = get_code_via_api(c, code_type=ct)
                if code: res.append(f"✅ `{ea}` — `{code}`")
                elif err: res.append(f"❌ `{ea}` — {err}")
                else: res.append(f"⚠️ `{ea}` — No Code")
            out = f"📩 **{ct.upper()}:**\n\n" + "\n".join(res)
            for i in range(0, len(out), 4000):
                bot1.send_message(chat_id, out[i:i+4000], parse_mode='Markdown')
        threading.Thread(target=bulk, args=(lines,)).start()

    elif st['step'] == 'os_mode':
        t = message.text.lower()
        if 'ios' in t: st['os_type'] = 'ios'
        elif 'android' in t: st['os_type'] = 'android'
        elif 'cancel' in t:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else: return bot1.send_message(chat_id, "❌ From buttons.")
        st['step'] = 'password_mode'
        m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
        m.add('Fix Password (SOHAVdd)', 'Custom Password'); m.add('🔙 Cancel')
        bot1.send_message(chat_id, "🔐 Password:", reply_markup=m)

    elif st['step'] == 'password_mode':
        if 'Fix Password' in message.text:
            tz = datetime.timezone(datetime.timedelta(hours=6))
            st['password'] = f"SOHAV{datetime.datetime.now(tz).day}"
            st['step'] = 'proxy_mode'
            bot1.send_message(chat_id, f"✅ `{st['password']}`", parse_mode='Markdown', reply_markup=ReplyKeyboardRemove())
            show_proxy_menu(chat_id)
        elif 'Custom Password' in message.text:
            st['step'] = 'custom_password'
            bot1.send_message(chat_id, "✍️ Enter Password:", reply_markup=ReplyKeyboardRemove())
        elif 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else: bot1.send_message(chat_id, "❌ From buttons.")

    elif st['step'] == 'custom_password':
        st['password'] = message.text.strip()
        st['step'] = 'proxy_mode'
        bot1.send_message(chat_id, "✅ Set.", reply_markup=ReplyKeyboardRemove())
        show_proxy_menu(chat_id)

    elif st['step'] == 'proxy_mode':
        if 'No Proxy' in message.text: st['use_proxy'] = False; go = True
        elif 'Use Proxy' in message.text:
            if len(load_proxies(chat_id)) == 0: return bot1.send_message(chat_id, "⚠️ No proxies!")
            st['use_proxy'] = True; go = True
        elif 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else: go = False; bot1.send_message(chat_id, "❌ From buttons.")
        if go:
            st['step'] = 'name_mode_com'
            m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
            m.add('Auto Name', 'Custom Name')
            m.add('Email Name')
            m.add('🔙 Cancel')
            bot1.send_message(chat_id, "👤 Name Mode (.com):", reply_markup=m)

    elif st['step'] == 'name_mode_com':
        if message.text == 'Custom Name':
            st['step'] = 'custom_name_com'
            st['name_mode'] = 'custom'
            bot1.send_message(chat_id, "✍️ .com Name: First Last", reply_markup=ReplyKeyboardRemove())
        elif message.text == 'Email Name':
            st['name_mode'] = 'email'
            st['custom_name'] = ''
            st['step'] = 'language'
            show_languages(chat_id)
        elif 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else: # Auto Name
            st['name_mode'] = 'auto'
            st['custom_name'] = ''
            st['step'] = 'language'
            show_languages(chat_id)

    elif st['step'] == 'custom_name_com':
        st['custom_name'] = message.text.strip()
        st['step'] = 'language'
        show_languages(chat_id)

    elif st['step'] == 'language':
        if 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        st['lang'] = message.text.strip().lower()[:2]
        st['step'] = 'auto_mode'
        m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
        m.add('⚡ Auto Mode (5/5min)', '🚀 Normal (all at once)')
        m.add('⏱ Timer Set', '🔙 Cancel')
        bot1.send_message(chat_id, "⚡ **Process Mode?**\n\nAuto = 5 accounts → 5 min wait → 5 accounts → ...\n⏱ Timer Set = 5 accounts → custom min wait → 5 accounts → ...", reply_markup=m, parse_mode='Markdown')

    elif st['step'] == 'auto_mode':
        if 'Auto Mode' in message.text:
            st['auto_mode'] = True
            st['auto_delay_minutes'] = AUTO_DELAY_MINUTES
            show_cookie_mode(chat_id, st)
        elif 'Timer Set' in message.text:
            st['step'] = 'custom_timer_minutes'
            bot1.send_message(chat_id, "⏱ **Timer Set:**\n\nEnter delay in minutes (5 accounts per round, e.g. `10`):", reply_markup=ReplyKeyboardRemove(), parse_mode='Markdown')
        elif 'Normal' in message.text:
            st['auto_mode'] = False
            show_cookie_mode(chat_id, st)
        elif 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else:
            return bot1.send_message(chat_id, "❌ From buttons.")

    elif st['step'] == 'custom_timer_minutes':
        txt = message.text.strip()
        if not txt.isdigit() or int(txt) <= 0:
            return bot1.send_message(chat_id, "❌ Please enter a valid positive number of minutes (e.g. `10`).", parse_mode='Markdown')
        st['auto_mode'] = True
        st['auto_delay_minutes'] = int(txt)
        show_cookie_mode(chat_id, st)

    elif st['step'] == 'cookie_mode':
        if 'With Cookie' in message.text:
            st['save_cookie'] = True
            start_batch_from_state(chat_id, st)
        elif 'Without Cookie' in message.text:
            st['save_cookie'] = False
            start_batch_from_state(chat_id, st)
        elif 'Cancel' in message.text:
            del user_states[chat_id]
            return bot1.send_message(chat_id, "Cancelled.", reply_markup=get_main_menu_1(chat_id))
        else:
            return bot1.send_message(chat_id, "❌ From buttons.")

def show_cookie_mode(chat_id, st):
    st['step'] = 'cookie_mode'
    m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
    m.add('🍪 With Cookie', '🚫 Without Cookie')
    m.add('🔙 Cancel')
    bot1.send_message(chat_id, "🍪 **Cookie Mode?**", reply_markup=m, parse_mode='Markdown')

def show_proxy_menu(chat_id):
    n = len(load_proxies(chat_id))
    m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True)
    m.add('No Proxy (Direct)', f"Use Proxy ({n} Loaded)"); m.add('🔙 Cancel')
    bot1.send_message(chat_id, "🌐 Proxy:", reply_markup=m)

def show_languages(chat_id):
    m = ReplyKeyboardMarkup(one_time_keyboard=True, resize_keyboard=True, row_width=4)
    m.add(*[KeyboardButton(c) for c in LANG_MAP.keys()]); m.add(KeyboardButton('🔙 Cancel'))
    bot1.send_message(chat_id, "🌍 Language:", reply_markup=m)

def start_batch_from_state(chat_id, st):
    global LAST_BATCH_CONFIG
    lang = st['lang']
    st['step'] = None
    auto_mode = st.get('auto_mode', False)
    auto_delay = st.get('auto_delay_minutes', AUTO_DELAY_MINUTES)
    name_mode = st.get('name_mode', 'auto')
    save_cookie = st.get('save_cookie', True)
    
    LAST_BATCH_CONFIG[chat_id] = {
        'password': st['password'], 'lang': lang, 'custom_name': st['custom_name'],
        'hotmail_name': "", 'use_proxy': st['use_proxy'], 'os_type': st['os_type']
    }
    
    mode_str = f"⚡ AUTO ({AUTO_BATCH_SIZE}/{auto_delay}min)" if auto_mode else "🚀 NORMAL"
    cookie_str = "🍪 With Cookie" if save_cookie else "🚫 Without Cookie"
    bot1.send_message(chat_id, f"⚙️ {len(st['email_data_list'])} accounts | Lang: {lang.upper()} | OS: {st['os_type'].upper()} | {mode_str} | {cookie_str}...", reply_markup=ReplyKeyboardRemove())
    threading.Thread(target=execute_batch, args=(
        chat_id, st['email_data_list'], st['password'], lang,
        st['custom_name'], "", st['use_proxy'], st['os_type'], False,
        auto_mode, AUTO_BATCH_SIZE, auto_delay, name_mode, save_cookie
    )).start()

# ══════════════════════════════════════════════════════════
# BOT 2 (DOWNLOAD + BATCH)
# ══════════════════════════════════════════════════════════
def get_main_menu_2(chat_id):
    m = ReplyKeyboardMarkup(resize_keyboard=True)
    m.add(KeyboardButton('📩 OTP List'))
    m.add(KeyboardButton('🗑 Delete OTPs'))
    m.add(KeyboardButton('📦 Batch Downloads'))
    m.add(KeyboardButton('📧 Download Success Batch Email'))
    m.add(KeyboardButton('📁 Download ALL Success'), KeyboardButton('❌ Download ALL Failed'))
    m.add(KeyboardButton('📥 Today Success'), KeyboardButton('📥 Today Failed'))
    return m

@bot2.message_handler(commands=['start'])
def send_welcome_2(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return bot2.reply_to(message, "⛔ Access Denied!")
    bot2.reply_to(message, "Download Bot 📁", reply_markup=get_main_menu_2(chat_id))

@bot2.message_handler(func=lambda m: m.text == '📩 OTP List')
def show_otps(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    try:
        r = supabase.table("otps").select("email, code").eq("user_id", str(chat_id)).order("created_at", desc=True).limit(50).execute()
        if not r.data: return bot2.send_message(chat_id, "❌ No OTPs.")
        msg = "📩 **Recent OTPs:**\n\n"
        for o in r.data: msg += f"`{o['email']}` — `{o['code']}`\n"
        bot2.send_message(chat_id, msg, parse_mode='Markdown')
    except Exception as e: bot2.send_message(chat_id, f"Err: {e}")

@bot2.message_handler(func=lambda m: m.text == '🗑 Delete OTPs')
def delete_otps_bot(message):
    if not is_authorized(message.chat.id): return
    try:
        supabase.table("otps").delete().eq("user_id", str(message.chat.id)).neq("id", 0).execute()
        bot2.send_message(message.chat.id, "✅ All OTPs deleted.")
    except Exception as e: bot2.send_message(message.chat.id, f"Err: {e}")

@bot2.message_handler(commands=['getcsv'])
@bot2.message_handler(func=lambda m: m.text == '📁 Download ALL Success')
def send_csv_all(message):
    if not is_authorized(message.chat.id): return
    try:
        rows = fetch_all_rows("accounts", "uid, password, cookie, full_combo", message.chat.id)
        if not rows: return bot2.send_message(message.chat.id, "❌ No Data.")
        out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
        mem = _write_csv(['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], out)
        bot2.send_document(message.chat.id, mem, visible_file_name="all_success.csv", caption="All Success")
    except Exception as e: bot2.send_message(message.chat.id, f"Err: {e}")

@bot2.message_handler(commands=['getfailed'])
@bot2.message_handler(func=lambda m: m.text == '❌ Download ALL Failed')
def send_failed_all(message):
    if not is_authorized(message.chat.id): return
    try:
        rows = fetch_all_rows("failed_accounts", "full_combo, reason", message.chat.id)
        if not rows: return bot2.send_message(message.chat.id, "❌ No Data.")
        out = [[x.get('full_combo'), x.get('reason')] for x in rows]
        mem = _write_csv(['FULL_MAIL', 'REASON'], out)
        bot2.send_document(message.chat.id, mem, visible_file_name="all_failed.csv", caption="All Failed")
    except Exception as e: bot2.send_message(message.chat.id, f"Err: {e}")

@bot2.message_handler(func=lambda m: m.text == '📥 Today Success')
def send_today_success(message):
    if not is_authorized(message.chat.id): return
    chat_id = message.chat.id
    try:
        rows = fetch_today_rows("accounts", "uid, password, cookie, full_combo", chat_id)
        if not rows: return bot2.send_message(chat_id, "❌ No success today.")
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
        mem = _write_csv(['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], out)
        bot2.send_document(chat_id, mem, visible_file_name=f"today_success_{today_str}.csv", caption=f"📥 Today's Success ({today_str}) — {len(rows)} accounts")
    except Exception as e: bot2.send_message(chat_id, f"Err: {e}")

@bot2.message_handler(func=lambda m: m.text == '📥 Today Failed')
def send_today_failed(message):
    if not is_authorized(message.chat.id): return
    chat_id = message.chat.id
    try:
        rows = fetch_today_rows("failed_accounts", "full_combo, reason", chat_id)
        if not rows: return bot2.send_message(chat_id, "❌ No failures today.")
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        out = [[x.get('full_combo'), x.get('reason')] for x in rows]
        mem = _write_csv(['FULL_MAIL', 'REASON'], out)
        bot2.send_document(chat_id, mem, visible_file_name=f"today_failed_{today_str}.csv", caption=f"📥 Today's Failed ({today_str}) — {len(rows)} accounts")
    except Exception as e: bot2.send_message(chat_id, f"Err: {e}")

@bot2.message_handler(func=lambda m: m.text == '📦 Batch Downloads')
def batch_menu_bot(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    try:
        acc = fetch_all_rows("accounts", "batch_id, created_at", chat_id)
        fail = fetch_all_rows("failed_accounts", "batch_id, created_at", chat_id)
        counts = {}
        dates = {}
        
        for row in acc:
            b = row.get('batch_id')
            if b is None: continue
            counts.setdefault(b, {"s": 0, "f": 0})["s"] += 1
            if b not in dates and row.get('created_at'): dates[b] = row['created_at'][:10]
                
        for row in fail:
            b = row.get('batch_id')
            if b is None: continue
            counts.setdefault(b, {"s": 0, "f": 0})["f"] += 1
            if b not in dates and row.get('created_at'): dates[b] = row['created_at'][:10]
        
        mk = InlineKeyboardMarkup()
        mk.row(
            InlineKeyboardButton("📥 Today's Success", callback_data="td_s"),
            InlineKeyboardButton("📥 Today's Failed",  callback_data="td_f")
        )
        
        if not counts:
            mk.add(InlineKeyboardButton("No batches yet.", callback_data="none"))
            return bot2.send_message(chat_id, "📦 **Batch Downloads:**", reply_markup=mk, parse_mode='Markdown')
        
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        has_today = False
        for bn in sorted(counts.keys(), reverse=True):
            b_date = dates.get(bn, "Unknown")
            if b_date == today_str:
                c = counts[bn]
                label = f"Batch #{bn} — ✅{c['s']} ❌{c['f']}"
                mk.add(InlineKeyboardButton(label, callback_data=f"bi_{bn}"))
                has_today = True
                
        if not has_today:
            mk.add(InlineKeyboardButton("No batches today.", callback_data="none"))
            
        mk.add(InlineKeyboardButton("📅 Previous Days", callback_data="b_days"))
        bot2.send_message(chat_id, "📦 **Today's Batches:**", reply_markup=mk, parse_mode='Markdown')
    except Exception as e: bot2.send_message(chat_id, f"Err: {e}")

@bot2.callback_query_handler(func=lambda c: c.data in ["td_s", "td_f"])
def today_download_cb(call):
    is_s = call.data == "td_s"
    chat_id = call.message.chat.id
    bot2.answer_callback_query(call.id, "⏳ Fetching...")
    try:
        if is_s: rows = fetch_today_rows("accounts", "uid, password, cookie, full_combo", chat_id)
        else: rows = fetch_today_rows("failed_accounts", "full_combo, reason", chat_id)
        if not rows: return bot2.send_message(chat_id, "❌ No data today.")
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        if is_s:
            out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
            hdr, fn = ['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL'], f"today_success_{today_str}.csv"
            cap = f"📥 Today's Success ({today_str}) — {len(rows)} accounts"
        else:
            out = [[x.get('full_combo'), x.get('reason')] for x in rows]
            hdr, fn = ['FULL_MAIL', 'REASON'], f"today_failed_{today_str}.csv"
            cap = f"📥 Today's Failed ({today_str}) — {len(rows)} accounts"
        mem = _write_csv(hdr, out)
        bot2.send_document(chat_id, mem, visible_file_name=fn, caption=cap)
    except Exception as e: bot2.send_message(chat_id, f"Err: {e}")

@bot2.callback_query_handler(func=lambda c: c.data == "b_days")
def batch_days_cb(call):
    try:
        chat_id = call.message.chat.id
        acc = fetch_all_rows("accounts", "batch_id, created_at", chat_id)
        dates = set()
        for row in acc:
            if row.get('created_at'): dates.add(row['created_at'][:10])
            
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        prev_dates = sorted([d for d in dates if d < today_str], reverse=True)[:14]
        
        if not prev_dates:
            return bot2.answer_callback_query(call.id, "No previous days found.", show_alert=True)
            
        mk = InlineKeyboardMarkup()
        for d in prev_dates:
            mk.add(InlineKeyboardButton(f"📅 {d}", callback_data=f"b_date_{d}"))
        mk.add(InlineKeyboardButton("🔙 Back", callback_data="b_today"))
        
        bot2.edit_message_text("📅 **Select Previous Day:**", call.message.chat.id, call.message.message_id, reply_markup=mk)
    except Exception as e:
        bot2.answer_callback_query(call.id, f"Err: {e}", show_alert=True)

@bot2.callback_query_handler(func=lambda c: c.data == "b_today")
def batch_today_cb(call):
    call.message.text = "📦 Batch Downloads"
    batch_menu_bot(call.message)

@bot2.callback_query_handler(func=lambda c: c.data.startswith("b_date_"))
def batch_date_cb(call):
    d_str = call.data.replace("b_date_", "")
    try:
        chat_id = call.message.chat.id
        acc = fetch_all_rows("accounts", "batch_id, created_at", chat_id)
        fail = fetch_all_rows("failed_accounts", "batch_id, created_at", chat_id)
        counts = {}
        
        for row in acc:
            if row.get('created_at', '').startswith(d_str):
                b = row.get('batch_id')
                if b: counts.setdefault(b, {"s": 0, "f": 0})["s"] += 1
                
        for row in fail:
            if row.get('created_at', '').startswith(d_str):
                b = row.get('batch_id')
                if b: counts.setdefault(b, {"s": 0, "f": 0})["f"] += 1
                
        if not counts:
            return bot2.answer_callback_query(call.id, "No batches on this day.", show_alert=True)
            
        mk = InlineKeyboardMarkup()
        for bn in sorted(counts.keys(), reverse=True):
            c = counts[bn]
            label = f"Batch #{bn} — ✅{c['s']} ❌{c['f']}"
            mk.add(InlineKeyboardButton(label, callback_data=f"bi_{bn}"))
        mk.add(InlineKeyboardButton("🔙 Back", callback_data="b_days"))
        
        bot2.edit_message_text(f"📦 **Batches for {d_str}:**", call.message.chat.id, call.message.message_id, reply_markup=mk)
    except Exception as e:
        bot2.answer_callback_query(call.id, f"Err: {e}", show_alert=True)

@bot2.callback_query_handler(func=lambda c: c.data.startswith("bi_"))
def batch_info_cb(call):
    bn = int(call.data.split("_")[1])
    mk = InlineKeyboardMarkup()
    mk.add(InlineKeyboardButton("✅ Success CSV", callback_data=f"bs_{bn}"), InlineKeyboardButton("❌ Failed CSV", callback_data=f"bf_{bn}"))
    mk.add(InlineKeyboardButton("📧 Success Emails", callback_data=f"bse_{bn}"))
    mk.add(InlineKeyboardButton("🗑 Delete Batch", callback_data=f"bd_{bn}"))
    mk.add(InlineKeyboardButton("🔙 Back", callback_data="b_today"))
    label = f"Batch #{bn}"
    bot2.edit_message_text(f"📦 **{label}** — choose download:", call.message.chat.id, call.message.message_id, reply_markup=mk, parse_mode='Markdown')

@bot2.callback_query_handler(func=lambda c: c.data.startswith("bs_") or c.data.startswith("bf_"))
def batch_dl_cb(call):
    parts = call.data.split("_")
    is_s = parts[0] == "bs"
    bn = int(parts[1])
    chat_id = call.message.chat.id
    try:
        rows = []
        offset = 0
        tbl = "accounts" if is_s else "failed_accounts"
        cols = "uid, password, cookie, full_combo" if is_s else "full_combo, reason"
        while True:
            r = supabase.table(tbl).select(cols).eq("user_id", str(chat_id)).eq("batch_id", bn).range(offset, offset + 999).execute()
            if not r.data: break
            rows.extend(r.data)
            if len(r.data) < 1000: break
            offset += 1000
        if not rows: return bot2.answer_callback_query(call.id, "No data.", show_alert=True)

        if is_s:
            out = [[x.get('uid'), x.get('password'), x.get('cookie'), x.get('full_combo')] for x in rows]
            hdr = ['UID', 'PASSWORD', 'COOKIE', 'FULL_MAIL']; fn = f"batch_{bn}_success.csv"; cap = f"Batch #{bn} — Success"
        else:
            out = [[x.get('full_combo'), x.get('reason')] for x in rows]
            hdr = ['FULL_MAIL', 'REASON']; fn = f"batch_{bn}_failed.csv"; cap = f"Batch #{bn} — Failed"
        mem = _write_csv(hdr, out)
        bot2.send_document(chat_id, mem, visible_file_name=fn, caption=cap)
        bot2.answer_callback_query(call.id, "Sent!")
    except Exception as e:
        bot2.answer_callback_query(call.id, f"Err: {e}", show_alert=True)

@bot2.callback_query_handler(func=lambda c: c.data.startswith("bd_"))
def batch_del_cb(call):
    bn = int(call.data.split("_")[1])
    chat_id = call.message.chat.id
    try:
        supabase.table("accounts").delete().eq("user_id", str(chat_id)).eq("batch_id", bn).execute()
        supabase.table("failed_accounts").delete().eq("user_id", str(chat_id)).eq("batch_id", bn).execute()
        bot2.answer_callback_query(call.id, f"Batch #{bn} Deleted Successfully!", show_alert=True)
        bot2.delete_message(call.message.chat.id, call.message.message_id)
    except Exception as e:
        bot2.answer_callback_query(call.id, f"Err: {e}", show_alert=True)

@bot2.callback_query_handler(func=lambda c: c.data == "bb")
def batch_back_cb(call):
    call.message.text = '📦 Batch Downloads'
    batch_menu_bot(call.message)

@bot2.message_handler(func=lambda m: m.text == '📧 Download Success Batch Email')
def success_batch_email_menu(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id): return
    try:
        acc = fetch_all_rows("accounts", "batch_id", chat_id)
        counts = {}
        for row in acc:
            b = row.get('batch_id')
            if b is None: continue
            counts[b] = counts.get(b, 0) + 1

        if not counts:
            return bot2.send_message(chat_id, "❌ No successful batches found.")

        mk = InlineKeyboardMarkup()
        for bn in sorted(counts.keys(), reverse=True)[:20]:
            mk.add(InlineKeyboardButton(f"Batch #{bn} — ✅ {counts[bn]} Emails", callback_data=f"bse_{bn}"))

        bot2.send_message(chat_id, "📧 **Select Batch for Success Emails:**", reply_markup=mk, parse_mode='Markdown')
    except Exception as e:
        bot2.send_message(chat_id, f"Err: {e}")

@bot2.callback_query_handler(func=lambda c: c.data.startswith("bse_"))
def batch_success_email_dl_cb(call):
    bn = int(call.data.split("_")[1])
    chat_id = call.message.chat.id
    try:
        rows = []
        offset = 0
        while True:
            r = supabase.table("accounts").select("email, full_combo") \
                .eq("user_id", str(chat_id)).eq("batch_id", bn) \
                .order("id", desc=False).range(offset, offset + 999).execute()
            if not r.data: break
            rows.extend(r.data)
            if len(r.data) < 1000: break
            offset += 1000

        if not rows:
            return bot2.answer_callback_query(call.id, "No success accounts in this batch.", show_alert=True)

        emails = []
        for x in rows:
            em = x.get('email')
            if not em and x.get('full_combo'):
                em = x['full_combo'].split('|')[0].strip()
            if em:
                emails.append(em.strip())

        if not emails:
            return bot2.answer_callback_query(call.id, "No emails found.", show_alert=True)

        mem = io.BytesIO("\n".join(emails).encode('utf-8'))
        mem.seek(0)
        bot2.send_document(
            chat_id, mem,
            visible_file_name=f"batch_{bn}_success_emails.txt",
            caption=f"📧 Batch #{bn} — {len(emails)} Success Emails"
        )
        bot2.answer_callback_query(call.id, "Sent!")
    except Exception as e:
        bot2.answer_callback_query(call.id, f"Err: {e}", show_alert=True)

# ══════════════════════════════════════════════════════════
# START
# ══════════════════════════════════════════════════════════
if __name__ == '__main__':
    t1 = threading.Thread(target=lambda: app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8080))))
    t1.daemon = True
    t1.start()
    t2 = threading.Thread(target=bot2.infinity_polling)
    t2.daemon = True
    t2.start()
    print("Running...")
    bot1.infinity_polling()

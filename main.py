import os, io, json, re, threading, time
import telebot
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import pandas as pd
import requests
from google import genai
from PIL import Image
from flask import Flask

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

# کش ساده: دیتا رو هر 2 دقیقه یه بار بگیر، نه هر بار
_cache = {"df": None, "time": 0}

def get_data():
    # اگه کمتر از 2 دقیقه پیش دیتا گرفتیم، همونو بده
    if _cache["df"] is not None and (time.time() - _cache["time"] < 120):
        return _cache["df"].copy()

    df = None
    # 1. تلاش با Stooq - بدون بلاک
    try:
        url = "https://stooq.com/q/d/l/?s=xauusd&i=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, headers=headers, timeout=15)
        if r.status_code == 200 and "Date" in r.text:
            df_stooq = pd.read_csv(io.StringIO(r.text))
            # ستون‌ها: Date, Time, Open, High, Low, Close, Volume
            df_stooq['Datetime'] = pd.to_datetime(df_stooq['Date'] + ' ' + df_stooq['Time'], errors='coerce')
            df_stooq = df_stooq.dropna(subset=['Datetime'])
            df_stooq = df_stooq.set_index('Datetime').sort_index()
            df = df_stooq[['Open','High','Low','Close']].copy()
            df = df.tail(200)
            print(f"Stooq OK, rows: {len(df)}")
    except Exception as e:
        print(f"Stooq failed: {e}")
        df = None

    # 2. اگه Stooq نشد، برگرد به یاهو
    if df is None or len(df) < 50:
        try:
            import yfinance as yf
            df_y = yf.download("GC=F", period="5d", interval="5m", progress=False)
            if isinstance(df_y.columns, pd.MultiIndex):
                df_y.columns = df_y.columns.get_level_values(0)
            df = df_y.dropna()
            print(f"Yahoo fallback OK, rows: {len(df)}")
        except Exception as e:
            print(f"Yahoo failed: {e}")
            if _cache["df"] is not None:
                return _cache["df"].copy()
            raise Exception("دیتا از هیچ منبعی نیومد، 2 دقیقه دیگه دوباره بزن")

    _cache["df"] = df.copy()
    _cache["time"] = time.time()
    return df.copy()

def draw_chart(df, zones=None):
    df_plot = df.tail(120).copy().reset_index(drop=True)
    last_price = float(df_plot['Close'].iloc[-1])
    fig, ax = plt.subplots(figsize=(12, 6))
    fig.patch.set_facecolor('black')
    ax.set_facecolor('black')
    for i, row in df_plot.iterrows():
        color = '#26a69a' if row['Close'] >= row['Open'] else '#ef5350'
        ax.plot([i, i], [row['Low'], row['High']], color=color, linewidth=1)
        bottom = min(row['Open'], row['Close'])
        height = abs(row['Close'] - row['Open']) or 0.5
        ax.add_patch(patches.Rectangle((i-0.4, bottom), 0.8, height, facecolor=color, edgecolor=color))
    if zones:
        for z in zones:
            try:
                price = float(z['price'])
                start_idx = int(z.get('from_index', 0))
                start_idx = max(0, min(start_idx, len(df_plot)-1))
            except:
                continue
            h = last_price * 0.0015
            color = 'green' if z['type'] == 'support' else 'red'
            rect = patches.Rectangle((start_idx - 0.5, price - h), (len(df_plot) + 20 - start_idx), h*2, facecolor=color, edgecolor=color, alpha=0.28, linewidth=0, zorder=1)
            ax.add_patch(rect)
            ax.plot([start_idx, len(df_plot)+20], [price, price], color=color, linewidth=1.2, linestyle='--', alpha=0.9)
            ax.text(len(df_plot)+20.5, price, f" {price:.1f}", color=color, va='center', fontsize=10, fontweight='bold')
    ax.set_xlim(-2, len(df_plot) + 28)
    ax.set_title(f'XAU/USD 5m - {last_price:.1f}', color='white')
    ax.tick_params(colors='white')
    ax.grid(alpha=0.2)
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png', facecolor='black')
    plt.close()
    buf.seek(0)
    return buf, last_price

def get_ai_all_in_one(df, chart_buf, last_price):
    df_tail = df.tail(120).reset_index(drop=True)
    data_text = ""
    for i in range(70, 120):
        row = df_tail.iloc[i]
        data_text += f"idx:{i} O:{row['Open']:.1f} H:{row['High']:.1f} L:{row['Low']:.1f} C:{row['Close']:.1f}\n"
    data_text_20 = ""
    for idx, row in df.tail(20).iterrows():
        try:
            t = idx.strftime('%H:%M')
        except:
            t = str(idx)
        data_text_20 += f"{t} O:{row['Open']:.1f} H:{row['High']:.1f} L:{row['Low']:.1f} C:{row['Close']:.1f}\n"
    prompt = f"""
    تو یک تحلیلگر حرفه‌ای طلا هستی. قیمت دقیق الان: {last_price:.1f}
    دیتای 50 کندل آخر:
    {data_text}
    دیتای 20 کندل آخر:
    {data_text_20}
    اول فقط این JSON را بنویس:
    {{"zones": [{{"type": "support", "price": 3642.0, "from_index": 80}}, {{"type": "support", "price": 3635.0, "from_index": 90}}, {{"type": "resistance", "price": 3652.0, "from_index": 75}}, {{"type": "resistance", "price": 3660.0, "from_index": 85}}]}}
    بعد در یک خط جدا بنویس:
    ---ANALYSIS---
    بعدش تحلیل کامل فارسی را به صورت متن معمولی بنویس: روند، الگو، حمایت/مقاومت، سناریو صعودی و نزولی، کندل تایید.
    قیمت‌ها را فقط از جدول بردار.
    در آخر بنویس: این تحلیل مالی نیست.
    """
    chart_buf.seek(0)
    img = Image.open(chart_buf)
    for model in ["gemini-3.8-flash", "gemini-2.5-flash"]:
        try:
            res = client.models.generate_content(model=model, contents=[prompt, img])
            txt = res.text
            print("AI RAW:", txt[:800])
            if "---ANALYSIS---" in txt:
                json_part, analysis = txt.split("---ANALYSIS---", 1)
            else:
                json_part, analysis = txt, ""
            m = re.search(r'\{{.*\}}', json_part, re.DOTALL)
            if m:
                data = json.loads(m.group(0))
                zones = data.get("zones", [])
                if zones and analysis.strip():
                    return zones, analysis.strip()
            print(f"AI parse failed for {model}")
        except Exception as e:
            print(f"AI error {model}: {e}")
            continue
    return None, None

@bot.message_handler(commands=['start'])
def start(m):
    bot.reply_to(m, "سلام 👋\nبنویس: طلا\nبرای تحلیل بنویس: هوش مصنوعی")

@bot.message_handler(func=lambda m: m.text and "طلا" in m.text)
def gold(m):
    try:
        df = get_data()
        buf, last = draw_chart(df)
        bot.send_photo(m.chat.id, buf, caption=f"💰 قیمت الان: {last:.1f} $\nبرای تحلیل AI بنویس: هوش مصنوعی")
    except Exception as e:
        bot.reply_to(m, f"خطا: {e}")

@bot.message_handler(func=lambda m: m.text and "هوش مصنوعی" in m.text)
def ai_handler(m):
    try:
        bot.reply_to(m, "🤖 دارم با یه نگاه، هم محدوده رو پیدا می‌کنم هم تحلیل می‌کنم... 1 دقیقه صبر کن")
        df = get_data()
        buf1, last = draw_chart(df)
        zones, analysis = get_ai_all_in_one(df, io.BytesIO(buf1.getvalue()), last)
        if not zones:
            df_tail = df.tail(120)
            zones = [
                {"type": "support", "price": float(df_tail['Low'].tail(50).min()), "from_index": 70},
                {"type": "resistance", "price": float(df_tail['High'].tail(50).max()), "from_index": 70},
            ]
            analysis = "⚠️ AI این بار جواب کامل نداد. لاگ Render رو چک کن (AI RAW). 2 دقیقه دیگه دوباره بزن.\nاین تحلیل مالی نیست."
        buf2, _ = draw_chart(df, zones)
        sup = [f"{z['price']:.1f}" for z in zones if z['type']=='support']
        res = [f"{z['price']:.1f}" for z in zones if z['type']=='resistance']
        lvl_txt = f"\n🟢 حمایت: {', '.join(sup)}\n🔴 مقاومت: {', '.join(res)}"
        bot.send_photo(m.chat.id, buf2, caption=f"🤖 چارت با محدوده حمایت/مقاومت{lvl_txt}")
        bot.send_message(m.chat.id, analysis)
    except Exception as e:
        bot.reply_to(m, f"خطا: {e}")

app = Flask(__name__)
@app.route('/')
def home(): return "Bot is alive!"
def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
threading.Thread(target=run_flask, daemon=True).start()
bot.infinity_polling()

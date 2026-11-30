#!/usr/bin/env python3
"""
Fetch the SGD -> LKR rate and append one reading to data/rates.json.

Sources (each optional; the script uses whatever is configured):
  SAMPATH_URL            Sampath Bank's own JSON endpoint, if you found one in DevTools
  ALLRATESTODAY_API_KEY  Sampath T/T buying/selling via AllRatesToday
  (always)               Mid-market reference rate from open.er-api.com (free, no key)

Optional Telegram alert when the buying rate reaches TARGET_RATE:
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TARGET_RATE, AMOUNT

Standard library only, so no pip install is needed.
"""
import datetime as dt
import json
import os
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "rates.json")
STATE_FILE = os.path.join(ROOT, "data", "alert_state.json")
CCY = os.environ.get("CCY", "SGD").strip().upper() or "SGD"
SKIP_WORDS = ("od", "cash", "note", "draft", "currency_notes")


def env(name):
    v = os.environ.get(name, "").strip()
    return v or None


def get_json(url, headers=None, timeout=20):
    h = {"User-Agent": "sgd-lkr-tracker/1.0", "Accept": "application/json"}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def pick(d, *words, avoid=()):
    for k, v in d.items():
        kl = str(k).lower()
        if all(w in kl for w in words) and not any(a in kl for a in avoid):
            n = num(v)
            if n is not None and n > 0:
                return n
    return None


def names_ccy(d, code):
    return any(isinstance(v, str) and v.strip().upper() == code for v in d.values())


def names_other_ccy(d):
    for k, v in d.items():
        kl = str(k).lower()
        if any(w in kl for w in ("cur", "ccy", "code", "symbol")) and isinstance(v, str):
            s = v.strip().upper()
            if len(s) == 3 and s.isalpha() and s != CCY:
                return True
    return False


def extract_bank_rate(payload, mid=None):
    """Find buy/sell numbers for CCY in a JSON response whose exact shape we don't know."""
    dicts = list(walk(payload))
    keyed = []  # e.g. {"SGD": {...}}
    for d in dicts:
        for k, v in d.items():
            if str(k).upper() == CCY and isinstance(v, (dict, list)):
                keyed.extend(walk(v))
    ordered = keyed + [d for d in dicts if names_ccy(d, CCY)] + [d for d in dicts if not names_other_ccy(d)]

    for d in ordered:
        buy = pick(d, "tt", "buy") or pick(d, "buy", avoid=SKIP_WORDS) or pick(d, "buy")
        if buy is None:
            continue
        # Sanity check against the mid-market rate so we never store the wrong currency.
        if mid and abs(buy - mid) / mid > 0.15:
            continue
        sell = pick(d, "tt", "sell") or pick(d, "sell", avoid=SKIP_WORDS) or pick(d, "sell")
        result = {"buy": buy, "sell": sell}
        for src in [d] + dicts:
            cbsl = pick(src, "cbsl") or pick(src, "official") or pick(src, "indicative")
            if cbsl and (not mid or abs(cbsl - mid) / mid < 0.15):
                result["cbsl"] = cbsl
                break
        return result
    return None


def fetch_mid():
    try:
        r = get_json(f"https://open.er-api.com/v6/latest/{CCY}")
        if r.get("result") == "success":
            return num(r["rates"].get("LKR"))
        print(f"[mid-market] unexpected response: {json.dumps(r)[:300]}")
    except Exception as e:  # noqa: BLE001
        print(f"[mid-market] request failed: {e}")
    return None


def fetch_sampath(mid):
    attempts = []
    if env("SAMPATH_URL"):
        attempts.append(("sampath-direct", env("SAMPATH_URL"), {}))
    if env("ALLRATESTODAY_API_KEY"):
        url = "https://allratestoday.com/api/v1/bank-rates/lk/sampath?" + urllib.parse.urlencode(
            {"ccy": CCY, "api_key": env("ALLRATESTODAY_API_KEY")}
        )
        attempts.append(("allratestoday", url, {"Authorization": "Bearer " + env("ALLRATESTODAY_API_KEY")}))
    if not attempts:
        print("No Sampath source configured (set ALLRATESTODAY_API_KEY or SAMPATH_URL). Saving mid-market only.")

    for name, url, headers in attempts:
        try:
            payload = get_json(url, headers)
        except Exception as e:  # noqa: BLE001
            print(f"[{name}] request failed: {e}")
            continue
        print(f"[{name}] raw response (first 800 chars): {json.dumps(payload)[:800]}")
        rate = extract_bank_rate(payload, mid)
        if rate:
            rate["src"] = name
            return rate
        print(f"[{name}] no plausible {CCY} buying rate found in the response")
    return None


def load_rows():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_rows(rows):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    rows.sort(key=lambda r: r["t"])
    body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        f.write("[\n" + body + "\n]\n" if rows else "[]\n")


def maybe_alert(buy):
    target = num(env("TARGET_RATE"))
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not (target and token and chat) or buy < target:
        return
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    now = dt.datetime.now(dt.timezone.utc)
    last = state.get("last_alert")
    if last and now - dt.datetime.fromisoformat(last) < dt.timedelta(hours=20):
        print("Target reached, but an alert was already sent in the last 20 hours.")
        return
    amount = num(env("AMOUNT")) or 850
    text = (
        f"Sampath {CCY} T/T buying is Rs {buy:,.2f} (your target: Rs {target:,.2f}).\n"
        f"{amount:,.0f} {CCY} = Rs {amount * buy:,.2f}"
    )
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        urllib.request.urlopen(
            urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data), timeout=20
        )
        state["last_alert"] = now.isoformat()
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f)
        print("Telegram alert sent.")
    except Exception as e:  # noqa: BLE001
        print(f"Telegram alert failed: {e}")


def main():
    mid = fetch_mid()
    bank = fetch_sampath(mid)
    if mid is None and bank is None:
        print("No source returned a rate; nothing saved.")
        return 1

    row = {"t": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if bank:
        row["buy"] = round(bank["buy"], 4)
        if bank.get("sell"):
            row["sell"] = round(bank["sell"], 4)
        if bank.get("cbsl"):
            row["cbsl"] = round(bank["cbsl"], 4)
        row["src"] = bank["src"]
    if mid is not None:
        row["mid"] = round(mid, 4)

    rows = load_rows()
    rows.append(row)
    save_rows(rows)
    print(f"Saved reading: {row}")

    if bank:
        maybe_alert(bank["buy"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

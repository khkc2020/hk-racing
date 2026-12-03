import os
import re
import time
import requests
import pandas as pd
from bs4 import BeautifulSoup
from datetime import datetime

# ==============================================================================
# 🏇 2026年12月6日 (星期日) 沙田日賽 - 全場馬匹排位及近15場往績 Excel 導出工具
# ==============================================================================
# 支援兩種數據來源：
# 1. 優先從你的 Supabase (race_results) 讀取每匹馬近 15 場詳細往績（含競賽事件報告、末段400米秒速）
# 2. 若未設定 SUPABASE_KEY，自動直接從馬會官網馬匹頁面抓取最新往績！

TARGET_DATE_DASH = "2026-12-06"
TARGET_DATE_SLASH = "2026/12/06"
VENUE = "ST"
MAX_RUNS_PER_HORSE = 15
OUTPUT_XLSX = "2026-12-06_沙田賽事_馬匹往績大全.xlsx"

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://rxmkohhgznfcnhdqegwq.supabase.co")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://racing.hkjc.com/"
}


def fetch_race_card(date_slash, venue, race_no):
    url = f"https://racing.hkjc.com/racing/information/Chinese/Racing/RaceCard.aspx?RaceDate={date_slash}&Racecourse={venue}&RaceNo={race_no}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None, []
        r.encoding = "utf-8"
    except Exception as e:
        print(f"R{race_no} 連線失敗: {e}")
        return None, []

    soup = BeautifulSoup(r.text, "html.parser")
    txt = soup.get_text()
    if "沒有相關賽事" in txt or (f"第 {race_no} 場" not in txt and f"第{race_no}場" not in txt):
        return None, []

    dist_m = re.search(r"(\d{3,4})\s*米", txt)
    distance = int(dist_m.group(1)) if dist_m else 1200
    track = "全天候跑道" if "全天候" in txt else "草地"
    course_m = re.search(r'\"([A-C\+3]+)\"\s*賽道', txt)
    course = course_m.group(1) if course_m else "C+3"
    race_class = "第四班"
    for c in ("第一班", "第二班", "第三班", "第四班", "第五班", "一級賽", "二級賽", "三級賽"):
        if c in txt:
            race_class = c
            break

    runners = []
    for tb in soup.find_all("table"):
        tr0 = tb.find("tr")
        if not tr0:
            continue
        headers = [re.sub(r"\s+", "", th.get_text()) for th in tr0.find_all(["th", "td"])]
        if not any("馬匹編號" in h or "馬號" in h for h in headers):
            continue
        if not any("馬名" in h for h in headers):
            continue

        idx = {}
        for i, h in enumerate(headers):
            if ("馬匹編號" in h or "馬號" in h) and "no" not in idx:
                idx["no"] = i
            elif "馬名" in h and "綵衣" not in h and "name" not in idx:
                idx["name"] = i
            elif "烙號" in h and "code" not in idx:
                idx["code"] = i
            elif ("負磅" in h or "讓磅" in h) and "+/-" not in h and "wt" not in idx:
                idx["wt"] = i
            elif "騎師" in h and "jockey" not in idx:
                idx["jockey"] = i
            elif "檔位" in h and "draw" not in idx:
                idx["draw"] = i
            elif "練馬師" in h and "trainer" not in idx:
                idx["trainer"] = i
            elif "評分" in h and "國際" not in h and "+/-" not in h and "rating" not in idx:
                idx["rating"] = i
            elif "配備" in h and "gear" not in idx:
                idx["gear"] = i
            elif "近績" in h and "form" not in idx:
                idx["form"] = i

        for tr in tb.find_all("tr")[1:]:
            tds = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            if len(tds) <= idx.get("no", 0) or not tds[idx["no"]].isdigit():
                continue
            if any(k in " ".join(tds) for k in ("退出", "Withdrawn", "SCR")):
                continue

            raw_name = tds[idx["name"]] if "name" in idx and len(tds) > idx["name"] else ""
            h_name = re.sub(r"\s*\(.*?\)", "", raw_name).strip()
            h_code = ""
            m_c = re.search(r"\(([A-Z0-9]+)\)", raw_name)
            if m_c:
                h_code = m_c.group(1)
            elif "code" in idx and len(tds) > idx["code"]:
                h_code = tds[idx["code"]].replace("(", "").replace(")", "").strip()

            runners.append({
                "場次": f"第{race_no}場",
                "race_no": race_no,
                "馬號": int(tds[idx["no"]]),
                "馬名": h_name,
                "烙號": h_code,
                "檔位": tds[idx["draw"]] if "draw" in idx and len(tds) > idx["draw"] else "",
                "負磅": tds[idx["wt"]] if "wt" in idx and len(tds) > idx["wt"] else "",
                "評分": tds[idx["rating"]] if "rating" in idx and len(tds) > idx["rating"] else "",
                "騎師": tds[idx["jockey"]] if "jockey" in idx and len(tds) > idx["jockey"] else "",
                "練馬師": tds[idx["trainer"]] if "trainer" in idx and len(tds) > idx["trainer"] else "",
                "配備": tds[idx["gear"]] if "gear" in idx and len(tds) > idx["gear"] else "-",
                "6次近績": tds[idx["form"]] if "form" in idx and len(tds) > idx["form"] else "-"
            })
        if runners:
            break

    meta = {
        "場次": f"第{race_no}場",
        "race_no": race_no,
        "班次": race_class,
        "途程": f"{distance}米",
        "跑道": f"{track} ({course})",
        "出賽馬數": len(runners)
    }
    return meta, runners


def fetch_horse_history_hkjc(horse_code, limit=15):
    """直接從馬會馬匹往績專頁抓取近 15 場賽績（當無 Supabase Key 時自動啟用）"""
    if not horse_code:
        return []
    url = f"https://racing.hkjc.com/racing/information/Chinese/Horse/Horse.aspx?HorseId=HK_{datetime.now().year}_{horse_code}&Option=1"
    # 通用馬匹查詢網址（不限年份前綴）
    search_url = f"https://racing.hkjc.com/racing/information/Chinese/Horse/SelectHorse.aspx?HorseName={horse_code}"
    records = []
    try:
        r = requests.get(search_url, headers=HEADERS, timeout=12)
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for tb in soup.find_all("table"):
            txt = tb.get_text()
            if "場次" in txt and "名次" in txt and "日期" in txt and "途程" in txt:
                headers = [re.sub(r"\s+", "", th.get_text()) for th in tb.find("tr").find_all(["th", "td"])]
                for tr in tb.find_all("tr")[1:]:
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                    if len(tds) < 10 or not tds[0].isdigit():
                        continue
                    row_dict = {headers[i]: tds[i] for i in range(min(len(headers), len(tds)))}
                    records.append({
                        "賽事日期": row_dict.get("日期", ""),
                        "場地/跑道": row_dict.get("馬場/跑道/賽道", ""),
                        "途程": row_dict.get("途程", ""),
                        "場地狀況": row_dict.get("場地狀況", ""),
                        "賽事班次": row_dict.get("賽事班次", ""),
                        "名次": row_dict.get("名次", ""),
                        "檔位": row_dict.get("檔位", ""),
                        "實際負磅": row_dict.get("實際負磅", ""),
                        "騎師": row_dict.get("騎師", ""),
                        "沿途走位": row_dict.get("沿途走位", ""),
                        "完成時間": row_dict.get("完成時間", ""),
                        "獨贏賠率": row_dict.get("獨贏賠率", ""),
                        "配備": row_dict.get("配備", ""),
                        "競賽事件摘要": ""
                    })
                    if len(records) >= limit:
                        break
                if records:
                    break
    except Exception:
        pass
    return records


def main():
    print(f"=== 🏇 開始抓取 {TARGET_DATE_DASH} ({VENUE}) 排位及每匹馬近 {MAX_RUNS_PER_HORSE} 場往績 ===")
    race_summaries = []
    all_runners = []
    horse_codes = []

    for r_no in range(1, 13):
        meta, runners = fetch_race_card(TARGET_DATE_SLASH, VENUE, r_no)
        if not meta or not runners:
            continue
        print(f"  ✓ 第 {r_no} 場 ({meta['班次']} {meta['途程']} {meta['跑道']}): {len(runners)} 匹馬")
        race_summaries.append(meta)
        for h in runners:
            h_row = {**meta, **h}
            del h_row["race_no"]
            del h_row["出賽馬數"]
            all_runners.append(h_row)
            if h["烙號"]:
                horse_codes.append(h["烙號"])

    if not all_runners:
        print("❌ 未能讀取 2026-12-06 排位表，請檢查網絡連線。")
        return

    history_rows = []
    use_supabase = False
    if SUPABASE_KEY:
        try:
            from supabase import create_client
            sb = create_client(SUPABASE_URL, SUPABASE_KEY)
            races_res = sb.table("races").select("race_id, race_date, venue, distance, track_type, course, race_class").limit(3000).execute()
            r_meta_map = {x["race_id"]: x for x in (races_res.data or [])}

            res = sb.table("race_results").select("*").in_("horse_code", list(set(horse_codes))).order("race_id", desc=True).limit(len(horse_codes) * MAX_RUNS_PER_HORSE).execute()
            by_code = {}
            for row in (res.data or []):
                hc = row.get("horse_code")
                rid = str(row.get("race_id") or "")
                if not hc or rid >= TARGET_DATE_DASH.replace("-", ""):
                    continue
                lst = by_code.setdefault(hc, [])
                if len(lst) < MAX_RUNS_PER_HORSE:
                    rm = r_meta_map.get(rid, {})
                    row["_meta"] = rm
                    lst.append(row)

            if by_code:
                use_supabase = True
                print(f"  ✅ 已從 Supabase 讀取 {len(by_code)} 匹馬的歷史數據！")
                for h in all_runners:
                    hc = h["烙號"]
                    runs = by_code.get(hc, [])
                    for idx, rec in enumerate(runs, 1):
                        rm = rec.get("_meta", {})
                        rid = str(rec.get("race_id") or "")
                        r_date = rec.get("race_date") or rm.get("race_date") or (f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}" if len(rid) >= 8 else "")
                        history_rows.append({
                            "今仗場次": h["場次"],
                            "今仗馬號": h["馬號"],
                            "馬名": h["馬名"],
                            "烙號": hc,
                            "往績序號": f"近第{idx}仗",
                            "賽事日期": r_date,
                            "場地": rec.get("venue") or rm.get("venue") or "",
                            "途程": rec.get("distance") or rm.get("distance") or "",
                            "跑道/賽道": f"{rec.get('track_type') or rm.get('track_type') or ''} {rm.get('course') or ''}".strip(),
                            "班次": rec.get("race_class") or rm.get("race_class") or "",
                            "名次": rec.get("placing") or rec.get("place_num") or "",
                            "檔位": rec.get("draw") or "",
                            "實際負磅": rec.get("actual_weight") or "",
                            "騎師": rec.get("jockey") or "",
                            "沿途走位": rec.get("running_position") or "",
                            "完成時間": rec.get("finish_time_str") or "",
                            "末段400米(秒)": rec.get("last_400m_sec") or "",
                            "獨贏賠率": rec.get("win_odds") or "",
                            "競賽事件摘要": rec.get("incident_report") or ""
                        })
        except Exception as e:
            print(f"  [提示] Supabase 讀取失敗 ({e})，改用馬會官網直接抓取...")

    if not use_supabase:
        print("  🌐 正在從香港賽馬會官網逐匹抓取近 15 場往績...")
        for i, h in enumerate(all_runners, 1):
            hc = h["烙號"]
            runs = fetch_horse_history_hkjc(hc, limit=MAX_RUNS_PER_HORSE)
            print(f"    [{i}/{len(all_runners)}] {h['場次']} {h['馬號']}號 {h['馬名']} ({hc}): 抓到 {len(runs)} 場往績")
            for idx, rec in enumerate(runs, 1):
                history_rows.append({
                    "今仗場次": h["場次"],
                    "今仗馬號": h["馬號"],
                    "馬名": h["馬名"],
                    "烙號": hc,
                    "往績序號": f"近第{idx}仗",
                    **rec
                })
            time.sleep(0.25)

    # 輸出多工作表美化 Excel
    df_races = pd.DataFrame(race_summaries).drop(columns=["race_no"], errors="ignore")
    df_runners = pd.DataFrame(all_runners)
    df_history = pd.DataFrame(history_rows)

    with pd.ExcelWriter(OUTPUT_XLSX, engine="openpyxl") as writer:
        df_races.to_excel(writer, sheet_name="賽事總覽", index=False)
        df_runners.to_excel(writer, sheet_name="12月6日出賽排位表", index=False)
        df_history.to_excel(writer, sheet_name="每匹馬近15場往績明細", index=False)

        from openpyxl.styles import Font, PatternFill, Alignment
        header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        for sheet_name in writer.sheets:
            ws = writer.sheets[sheet_name]
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            for col in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col), default=10)
                ws.column_dimensions[col[0].column_letter].width = min(48, max(12, max_len + 4))

    print(f"\n🎉 完成！已導出 Excel：{OUTPUT_XLSX}（共 {len(all_runners)} 匹出賽馬，{len(history_rows)} 條往績紀錄）")


if __name__ == "__main__":
    main()

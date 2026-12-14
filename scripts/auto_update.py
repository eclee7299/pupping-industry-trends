import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
TODAY = NOW_KST.strftime("%Y-%m-%d")
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: GEMINI_API_KEY is missing.", file=sys.stderr)
    sys.exit(1)

MODELS = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}

EXCLUDED_FOOD_KEYWORDS = ("사료", "간식", "영양제", "처방식", "유산균", "덴탈껌", "트릿")


def get_current_week_meta(dt: datetime) -> dict:
    iso_year, iso_week, _ = dt.isocalendar()
    week_id = f"{iso_year}-W{iso_week:02d}"
    monday = dt - timedelta(days=dt.weekday())
    sunday = monday + timedelta(days=6)
    thursday = monday + timedelta(days=3)
    week_of_month = (thursday.day - 1) // 7 + 1
    period = f"{monday.month}/{monday.day} ~ {sunday.month}/{sunday.day}"
    month_str = f"{thursday.year}년 {thursday.month}월"
    label = f"{month_str} {week_of_month}주 ({period})"
    return {
        "id": week_id,
        "label": label,
        "period": period,
        "month": month_str,
    }


def strip_tags(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def contains_excluded_food(text: str) -> bool:
    return any(kw in (text or "") for kw in EXCLUDED_FOOD_KEYWORDS)


def parse_rss_pubdate(pub_date_str: str):
    if not pub_date_str:
        return None
    try:
        dt = parsedate_to_datetime(pub_date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except Exception:
        return None


def _query_google_news_rss_once(query: str, days: int, max_age_days: int) -> list:
    dated_query = f"{query} when:{days}d"
    encoded = urllib.parse.quote(dated_query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko"
    items = []
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for item in root.findall(".//item"):
            title = strip_tags(item.findtext("title", ""))
            if not title or contains_excluded_food(title):
                continue
            pub_raw = (item.findtext("pubDate", "") or "").strip()
            dt_kst = parse_rss_pubdate(pub_raw)
            if not dt_kst:
                continue
            age_days = (NOW_KST - dt_kst).total_seconds() / 86400.0
            if age_days < -1 or age_days > max_age_days:
                continue
            link = (item.findtext("link", "") or "").strip()
            source = strip_tags(item.findtext("source", ""))
            items.append({
                "_ts": dt_kst.timestamp(),
                "publishedAt": dt_kst.strftime("%Y-%m-%d %H:%M KST"),
                "publishedDate": dt_kst.strftime("%Y-%m-%d"),
                "title": title,
                "url": link,
                "source": source or "Google 뉴스",
            })
    except Exception as e:
        print(f"Google RSS warning ({dated_query}): {e}", file=sys.stderr)

    items.sort(key=lambda x: x["_ts"], reverse=True)
    return items


def fetch_google_news_rss(query: str, max_items: int = 7) -> list:
    # 1차: 최근 7일(when:7d) 기사 최신순 조회
    items = _query_google_news_rss_once(query, days=7, max_age_days=7)
    # 2차: 7일 내 기사가 3건 미만이면 최근 14일(when:14d)까지 확장
    if len(items) < 3:
        items = _query_google_news_rss_once(query, days=14, max_age_days=14)

    deduped = []
    seen_titles = set()
    for it in items:
        norm_title = re.sub(r"\W+", "", it["title"])[:30]
        if norm_title in seen_titles:
            continue
        seen_titles.add(norm_title)
        clean_it = {k: v for k, v in it.items() if k != "_ts"}
        deduped.append(clean_it)
        if len(deduped) >= max_items:
            break
    return deduped


def fetch_bing_news_rss(query: str, max_age_days: int = 14, max_items: int = 6) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://www.bing.com/news/search?q={encoded}&format=rss&mkt=ko-KR&qft=sortbydate%3d%221%22"
    items = []
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for item in root.findall(".//item"):
            title = strip_tags(item.findtext("title", ""))
            desc = strip_tags(item.findtext("description", ""))
            if not title or contains_excluded_food(title) or contains_excluded_food(desc):
                continue
            pub_raw = (item.findtext("pubDate", "") or "").strip()
            dt_kst = parse_rss_pubdate(pub_raw)
            if not dt_kst:
                continue
            age_days = (NOW_KST - dt_kst).total_seconds() / 86400.0
            if age_days < -1 or age_days > max_age_days:
                continue
            link = (item.findtext("link", "") or "").strip()
            items.append({
                "_ts": dt_kst.timestamp(),
                "publishedAt": dt_kst.strftime("%Y-%m-%d %H:%M KST"),
                "publishedDate": dt_kst.strftime("%Y-%m-%d"),
                "title": title,
                "snippet": desc,
                "url": link,
                "source": "Bing 뉴스",
            })
    except Exception as e:
        print(f"Bing RSS warning ({query}): {e}", file=sys.stderr)

    items.sort(key=lambda x: x["_ts"], reverse=True)
    return [{k: v for k, v in it.items() if k != "_ts"} for it in items[:max_items]]


def fetch_ddg_web(query: str, freshness: str = "m", max_items: int = 3) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://html.duckduckgo.com/html/?q={encoded}&df={freshness}"
    results = []
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=12) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
        blocks = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>[\s\S]*?<a[^>]+class="result__snippet"[^>]*>([\s\S]*?)</a>',
            page,
        )
        for href, raw_title, raw_snip in blocks[:max_items]:
            title = strip_tags(raw_title)
            snippet = strip_tags(raw_snip)
            if not title or contains_excluded_food(title):
                continue
            clean_url = href
            if "uddg=" in href:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                if "uddg" in parsed:
                    clean_url = parsed["uddg"][0]
            results.append({
                "title": title,
                "snippet": snippet,
                "url": clean_url,
            })
    except Exception as e:
        print(f"DDG warning ({query}): {e}", file=sys.stderr)
    return results


def gather_live_evidence() -> dict:
    return {
        "google_news_new_products_latest": fetch_google_news_rss(
            "강아지 OR 반려견 용품 출시 OR 신제품 -사료 -간식 -영양제", 7
        ),
        "google_news_walk_apparel_latest": fetch_google_news_rss(
            "강아지 하네스 OR 패딩 OR 유모차 OR 이동가방 -사료 -간식", 6
        ),
        "google_news_living_hygiene_latest": fetch_google_news_rss(
            "강아지 샴푸 OR 배변패드 OR 하우스 OR 계단 용품 -사료 -영양제", 6
        ),
        "google_news_fairs_promos_latest": fetch_google_news_rss(
            "케이펫페어 OR 메가주 OR 반려동물 용품 할인 OR 기획전 -사료", 6
        ),
        "google_news_mat_brands_latest": fetch_google_news_rss(
            "디팡 OR 피오르 OR 리포소펫 OR 실리어스 OR 휘슬펫 OR 휴팡 OR 텍미홈 강아지 매트", 6
        ),
        "bing_news_pet_goods_latest": fetch_bing_news_rss("반려견 용품 신제품 OR 프로모션", 14, 6),
        "bing_news_pet_mats_latest": fetch_bing_news_rss("강아지 미끄럼방지 매트 신제품 OR 할인", 14, 5),
        "brand_official_recent": {
            "바잇미": fetch_ddg_web("site:biteme.co.kr 신상품 OR 기획전", "m", 3),
            "리카리카": fetch_ddg_web("site:likalika.com 하네스 OR 유모차", "m", 3),
            "페스룸": fetch_ddg_web("site:pethroom.com 신상품 OR 샴푸", "m", 3),
            "아르르": fetch_ddg_web("site:arrr.kr 신상품 OR 리빙", "m", 3),
        },
        "mat_brands_recent": {
            "디팡": fetch_ddg_web("site:dfang.co.kr 폴딩매트 OR 러그매트", "m", 2),
            "피오르": fetch_ddg_web("피오르 강아지 미끄럼방지 매트", "m", 2),
            "리포소펫": fetch_ddg_web("site:riposopet.com 매트", "m", 2),
            "올웨이즈올펫": fetch_ddg_web("site:allwaysallpet.com 매트", "m", 2),
            "이리로 매트": fetch_ddg_web("site:ililo.co.kr 애완매트", "m", 2),
            "실리어스": fetch_ddg_web("site:silius.co.kr 실리콘 매트", "m", 2),
            "휘슬펫": fetch_ddg_web("휘슬펫 강아지 매트", "m", 2),
            "휴팡": fetch_ddg_web("site:hupang.co.kr 강아지매트", "m", 2),
            "텍미홈": fetch_ddg_web("텍미홈 라운 펫 롤매트", "m", 2),
            "BARKY": fetch_ddg_web("site:barky.kr 매트", "m", 2),
        },
    }


def call_gemini_text(model_name: str, prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": API_KEY,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip()
    except urllib.error.HTTPError as e:
        err_detail = e.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"HTTP {e.code} ({e.reason}): {err_detail}")


def extract_json(raw_text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("JSON object not found in Gemini response")
    return json.loads(cleaned[start : end + 1])


def load_existing_state() -> dict:
    if os.path.exists("trends-data.json"):
        with open("trends-data.json", "r", encoding="utf-8") as f:
            return json.load(f)
    if os.path.exists("index.html"):
        with open("index.html", "r", encoding="utf-8") as f:
            html_text = f.read()
        m = re.search(r"/\*__INITIAL_DATA_START__\*/([\s\S]*?)/\*__INITIAL_DATA_END__\*/", html_text)
        if m:
            return json.loads(m.group(1))
    raise FileNotFoundError("Neither trends-data.json nor index.html INITIAL_DATA found.")


def main():
    print(f"[{TODAY}] Gathering strictly latest (7d~14d sorted newest-first) Korean pet industry & mat brand news...")
    live_data = gather_live_evidence()
    state = load_existing_state()

    week_meta = get_current_week_meta(NOW_KST)
    weeks = state.get("weeks", [])
    prev_week = weeks[0] if weeks else {}

    existing_titles = {
        "trends": [x.get("title", "") for x in prev_week.get("trends", [])],
        "products": [x.get("title", "") for x in prev_week.get("products", [])],
        "promos": [x.get("title", "") for x in prev_week.get("promos", [])],
        "instagrams": [x.get("title", "") for x in prev_week.get("instagrams", [])],
    }

    prompt = f"""오늘 날짜는 {TODAY} (한국 시간, {week_meta['label']})입니다.
아래 [최신순 정렬 실시간 뉴스·웹 검색 결과]는 이미 발행일(publishedAt) 기준 최근 7~14일 이내 기사만 필터링해 **최신순(내림차순)**으로 정렬한 데이터입니다.

[절대 준수 원칙 - 최신순 정렬 및 과거 기사 차단]
1. 반드시 `publishedAt`이 가장 최신인 기사부터 우선순위로 선택해 배열 맨 위(1번 카드)부터 최신순으로 배치하세요.
2. 14일 이상 지난 과거 기사나 옛날 이슈는 절대 포함하지 마세요.
3. 각 카드의 `"date"` 필드에는 기사의 실제 발행일(`publishedDate`, 예: "{TODAY}")을 기록하고, `"sourceLabel"`에는 발행 월/일과 언론사명을 함께 명시하세요(예: "✓ 12/15 매일경제 보도 확인").
4. 사료, 간식, 영양제, 처방식은 절대 제외하고 강아지 용품(산책·하네스·의류·목욕·위생·배변·장난감·리빙·하우스·유모차·매트 등)만 다루세요.
5. 검색 결과에 없는 가짜 상품명이나 행사를 지어내지 마세요.
6. matBrands 배열에는 반드시 아래 10개 브랜드를 순서대로 모두 포함하되, 최신 뉴스·검색 결과가 있으면 반영하고, 신규 기사가 없는 매트사는 [기존 매트사 스펙 데이터]의 검증된 제품 사양·가격 정보를 유지하면서 updatedAt만 "{TODAY}"로 갱신하세요:
   1) 디팡 (dfang), 2) 피오르 (Fiori), 3) 리포소펫 (RIPOSOpet), 4) 올웨이즈올펫 (AlwaysAllPet), 5) 이리로 매트 (ililo),
   6) 실리어스 (SILIUS), 7) 휘슬펫 (Whistle Pet), 8) 휴팡 (Hupang), 9) 텍미홈 (TAKEMEHOM), 10) BARKY (바키)

[최신순 정렬 실시간 뉴스·웹 검색 결과]
{json.dumps(live_data, ensure_ascii=False, indent=2)}

[중복 회피용 기존 업계 동향 제목 목록]
{json.dumps(existing_titles, ensure_ascii=False, indent=2)}

[기존 매트사 스펙 데이터 (10개사)]
{json.dumps(state.get("matBrands", []), ensure_ascii=False, indent=2)}

[출력 JSON 스키마 - 반드시 아래 키 구조 준수]
{{
  "lastVerifiedDate": "{TODAY}",
  "insights": [
    "가장 최근 기사들에서 도출된 핵심 인사이트 1",
    "가장 최근 기사들에서 도출된 핵심 인사이트 2",
    "가장 최근 기사들에서 도출된 핵심 인사이트 3"
  ],
  "trends": [
    {{
      "id": "tr-{TODAY.replace('-', '')}-1",
      "brand": "카테고리 또는 브랜드명",
      "tag": "핵심 키워드",
      "priority": "핵심",
      "date": "YYYY-MM-DD (실제 기사 발행일)",
      "sourceLabel": "✓ MM/DD 언론사명 보도 확인",
      "title": "트렌드 제목",
      "background": "현상 및 시장 배경",
      "evidence": "수집된 최신 기사 근거 (발행일 포함)",
      "takeaway": "퍼핑(PUPPING) 적용 시사점",
      "url": "https://...",
      "hashtag": "해시태그"
    }}
  ],
  "products": [
    {{
      "id": "pr-{TODAY.replace('-', '')}-1",
      "brand": "브랜드명",
      "tag": "용품 카테고리",
      "priority": "핵심",
      "date": "YYYY-MM-DD (실제 기사/출시일)",
      "sourceLabel": "✓ MM/DD 출처 확인",
      "title": "실제 출시·주목 상품명",
      "summary": "상품 특징 및 판매 정보 요약",
      "takeaway": "퍼핑(PUPPING) 적용 포인트",
      "url": "https://...",
      "hashtag": "브랜드해시태그"
    }}
  ],
  "promos": [
    {{
      "id": "pm-{TODAY.replace('-', '')}-1",
      "brand": "채널·박람회 또는 브랜드명",
      "tag": "프로모션 유형",
      "priority": "핵심",
      "date": "YYYY-MM-DD (실제 기사/행사 공지일)",
      "sourceLabel": "✓ MM/DD 출처 확인",
      "title": "할인 행사 또는 펫페어 제목",
      "summary": "행사 기간 및 주요 혜택 요약",
      "takeaway": "퍼핑(PUPPING) 프로모션 대응 포인트",
      "url": "https://...",
      "hashtag": "행사해시태그"
    }}
  ],
  "instagrams": [
    {{
      "id": "ig-{TODAY.replace('-', '')}-1",
      "brand": "브랜드명",
      "handle": "@공식계정",
      "tag": "콘텐츠 유형",
      "priority": "주목",
      "date": "YYYY-MM-DD",
      "sourceLabel": "✓ MM/DD 출처 확인",
      "title": "주요 소셜·캠페인·바이럴 주제",
      "summary": "콘텐츠 구성 및 소비자 반응 요약",
      "takeaway": "퍼핑(PUPPING) 콘텐츠 참고 포인트",
      "hashtag": "브랜드해시태그",
      "url": "https://..."
    }}
  ],
  "matBrands": [
    {{
      "id": "mat-1",
      "name": "디팡",
      "enName": "dfang",
      "tag": "주력 제품군",
      "updatedAt": "{TODAY}",
      "sourceLabel": "✓ 디팡 공식몰 확인",
      "newProduct": "신제품 및 주력 라인업",
      "instaFeed": "인스타그램 피드 및 소구 포인트",
      "discountEvent": "할인 행사·프로모션",
      "puppingStrategy": "퍼핑(PUPPING) 대응 전략",
      "storeUrl": "https://...",
      "smartstoreSearch": "https://...",
      "instaTagUrl": "https://..."
    }}
  ]
}}
"""

    raw_response = None
    for idx, model in enumerate(MODELS):
        if idx > 0:
            time.sleep(3)
        try:
            print(f"Trying model: {model}...")
            raw_response = call_gemini_text(model, prompt)
            if raw_response:
                print(f"Success with model: {model}")
                break
        except Exception as e:
            print(f"Model {model} failed: {e}", file=sys.stderr)

    if not raw_response:
        print("All Gemini models failed.", file=sys.stderr)
        sys.exit(1)

    fresh = extract_json(raw_response)

    state["lastVerifiedDate"] = TODAY
    target_week = next((w for w in weeks if w.get("id") == week_meta["id"]), None)
    if not target_week:
        target_week = {
            "id": week_meta["id"],
            "label": week_meta["label"],
            "period": week_meta["period"],
            "month": week_meta["month"],
            "insights": [],
            "trends": [],
            "products": [],
            "promos": [],
            "instagrams": [],
        }
        weeks.insert(0, target_week)
        state["weeks"] = weeks
    state["activeWeekId"] = week_meta["id"]

    for key in ("insights", "trends", "products", "promos", "instagrams"):
        if isinstance(fresh.get(key), list) and len(fresh[key]) > 0:
            target_week[key] = fresh[key]

    if isinstance(fresh.get("matBrands"), list) and len(fresh["matBrands"]) >= 10:
        existing_map = {m.get("name"): m for m in state.get("matBrands", [])}
        merged_mats = []
        for idx, item in enumerate(fresh["matBrands"], start=1):
            prev = existing_map.get(item.get("name"), {})
            merged_mats.append({
                "id": item.get("id") or prev.get("id") or f"mat-{idx}",
                "name": item.get("name") or prev.get("name", ""),
                "enName": item.get("enName") or prev.get("enName", ""),
                "tag": item.get("tag") or prev.get("tag", ""),
                "updatedAt": TODAY,
                "sourceLabel": item.get("sourceLabel") or prev.get("sourceLabel") or "✓ 웹 검색 팩트체크 완료",
                "newProduct": item.get("newProduct") or prev.get("newProduct", ""),
                "instaFeed": item.get("instaFeed") or prev.get("instaFeed", ""),
                "discountEvent": item.get("discountEvent") or prev.get("discountEvent", ""),
                "puppingStrategy": item.get("puppingStrategy") or prev.get("puppingStrategy", ""),
                "storeUrl": item.get("storeUrl") or prev.get("storeUrl", ""),
                "smartstoreSearch": item.get("smartstoreSearch") or prev.get("smartstoreSearch", ""),
                "instaTagUrl": item.get("instaTagUrl") or prev.get("instaTagUrl", ""),
            })
        state["matBrands"] = merged_mats

    with open("trends-data.json", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    if os.path.exists("index.html"):
        with open("index.html", "r", encoding="utf-8") as f:
            html_text = f.read()
        serialized = json.dumps(state, ensure_ascii=False, indent=2).replace("</script>", "<\\/script>")
        html_text = re.sub(
            r"/\*__INITIAL_DATA_START__\*/[\s\S]*?/\*__INITIAL_DATA_END__\*/",
            f"/*__INITIAL_DATA_START__*/{serialized}/*__INITIAL_DATA_END__*/",
            html_text,
        )
        old_guard = "if (parsed && Array.isArray(parsed.weeks) && Array.isArray(parsed.matBrands))"
        new_guard = "if (parsed && Array.isArray(parsed.weeks) && Array.isArray(parsed.matBrands) && (!INITIAL_DATA.lastVerifiedDate || (parsed.lastVerifiedDate || '') >= INITIAL_DATA.lastVerifiedDate))"
        if old_guard in html_text and new_guard not in html_text:
            html_text = html_text.replace(old_guard, new_guard)
        with open("index.html", "w", encoding="utf-8") as f:
            f.write(html_text)

    print(f"Successfully updated trends-data.json and index.html with latest-first articles for {TODAY}.")


if __name__ == "__main__":
    main()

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

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: GEMINI_API_KEY is missing.", file=sys.stderr)
    sys.exit(1)

# 무료 등급(Free Tier) 정상 지원 모델 순서 (유료 google_search 도구 미사용)
MODELS = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}


def strip_tags(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_google_news_rss(query: str, max_items: int = 5) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko"
    results = []
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for item in root.findall(".//item")[:max_items]:
            title = strip_tags(item.findtext("title", ""))
            link = (item.findtext("link", "") or "").strip()
            pub_date = (item.findtext("pubDate", "") or "").strip()
            source = strip_tags(item.findtext("source", ""))
            if title:
                results.append({
                    "title": title,
                    "url": link,
                    "pubDate": pub_date,
                    "source": source or "Google 뉴스",
                })
    except Exception as e:
        print(f"RSS fetch warning ({query}): {e}", file=sys.stderr)
    return results


def fetch_ddg_web(query: str, max_items: int = 4) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://html.duckduckgo.com/html/?q={encoded}"
    results = []
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
        blocks = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>[\s\S]*?<a[^>]+class="result__snippet"[^>]*>([\s\S]*?)</a>',
            page,
        )
        for href, raw_title, raw_snip in blocks[:max_items]:
            title = strip_tags(raw_title)
            snippet = strip_tags(raw_snip)
            clean_url = href
            if "uddg=" in href:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                if "uddg" in parsed:
                    clean_url = parsed["uddg"][0]
            if title:
                results.append({
                    "title": title,
                    "snippet": snippet,
                    "url": clean_url,
                })
    except Exception as e:
        print(f"Web search warning ({query}): {e}", file=sys.stderr)
    return results


def gather_live_evidence() -> dict:
    return {
        "industry_news": fetch_google_news_rss("강아지 용품 신제품 OR 하네스 OR 유모차 OR 목욕용품 -사료 -영양제", 6),
        "pet_fairs_promos": fetch_google_news_rss("케이펫페어 OR 반려동물 용품 할인 기획전 -사료", 5),
        "brand_official": {
            "바잇미": fetch_ddg_web("site:biteme.co.kr 신상품 OR 연말결산", 3),
            "리카리카": fetch_ddg_web("site:likalika.com 하네스 OR 유모차", 3),
            "페스룸": fetch_ddg_web("site:pethroom.com 신상품 OR 샴푸", 3),
        },
        "mat_brands": {
            "디팡": fetch_ddg_web("site:dfang.co.kr 폴딩매트 OR 러그매트", 3),
            "피오르": fetch_ddg_web("피오르 강아지 미끄럼방지 매트", 3),
            "리포소펫": fetch_ddg_web("site:riposopet.com 매트", 3),
            "올웨이즈올펫": fetch_ddg_web("site:allwaysallpet.com 매트", 3),
            "이리로 매트": fetch_ddg_web("site:ililo.co.kr 애완매트", 3),
            "실리어스": fetch_ddg_web("site:silius.co.kr 실리콘 매트", 3),
            "휘슬펫": fetch_ddg_web("휘슬펫 강아지 매트", 3),
            "휴팡": fetch_ddg_web("site:hupang.co.kr 강아지매트", 3),
            "텍미홈": fetch_ddg_web("텍미홈 라운 펫 롤매트", 3),
            "BARKY": fetch_ddg_web("site:barky.kr 매트", 3),
        },
    }


def call_gemini_text(model_name: str, prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.15,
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
    print(f"[{TODAY}] Gathering live Korean pet industry & mat brand search results...")
    live_data = gather_live_evidence()
    state = load_existing_state()

    prompt = f"""오늘 날짜는 {TODAY} (한국 시간)입니다.
아래 [실시간 수집 웹·뉴스 검색 결과]와 [기존 검증 데이터]만을 근거로, 퍼핑(PUPPING) 주간 업계 동향 대시보드용 최신 JSON을 작성하세요.

[엄격한 작성 원칙]
1. 사료, 간식, 영양제는 절대 제외하고 강아지 용품(산책·의류·목욕·위생·장난감·리빙·하우스·유모차 등)만 포함합니다.
2. 검색 결과에 없는 가짜 상품명이나 행사를 절대 지어내지 마세요. 새로운 근거가 부족한 항목은 기존 검증 데이터의 사실 내용을 유지하고 날짜만 {TODAY}로 갱신하세요.
3. matBrands 배열에는 반드시 아래 10개 브랜드를 순서대로 모두 포함하세요:
   1) 디팡 (dfang), 2) 피오르 (Fiori), 3) 리포소펫 (RIPOSOpet), 4) 올웨이즈올펫 (AlwaysAllPet), 5) 이리로 매트 (ililo),
   6) 실리어스 (SILIUS), 7) 휘슬펫 (Whistle Pet), 8) 휴팡 (Hupang), 9) 텍미홈 (TAKEMEHOM), 10) BARKY (바키)

[실시간 수집 웹·뉴스 검색 결과]
{json.dumps(live_data, ensure_ascii=False, indent=2)}

[기존 검증 데이터]
{json.dumps(state, ensure_ascii=False, indent=2)}

[출력 JSON 스키마]
{{
  "lastVerifiedDate": "{TODAY}",
  "insights": ["핵심 인사이트 1", "핵심 인사이트 2", "핵심 인사이트 3"],
  "trends": [
    {{
      "id": "tr-{TODAY.replace('-', '')}-1",
      "brand": "카테고리 또는 브랜드명",
      "tag": "핵심 키워드",
      "priority": "핵심",
      "date": "{TODAY}",
      "sourceLabel": "✓ 출처 명시",
      "title": "트렌드 제목",
      "background": "현상 및 시장 배경",
      "evidence": "실제 검색 근거",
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
      "date": "{TODAY}",
      "sourceLabel": "✓ 공식몰/뉴스 확인",
      "title": "실제 상품명",
      "summary": "상품 특징 및 판매 정보 요약",
      "takeaway": "퍼핑(PUPPING) 적용 포인트",
      "url": "https://...",
      "hashtag": "브랜드해시태그"
    }}
  ],
  "promos": [
    {{
      "id": "pm-{TODAY.replace('-', '')}-1",
      "brand": "채널 또는 브랜드명",
      "tag": "프로모션 유형",
      "priority": "핵심",
      "date": "{TODAY}",
      "sourceLabel": "✓ 공식몰/행사 페이지 확인",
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
      "date": "{TODAY}",
      "sourceLabel": "✓ 공식 채널·태그 확인",
      "title": "주요 인스타그램 피드·캠페인 주제",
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
    active_id = state.get("activeWeekId")
    weeks = state.get("weeks", [])
    target_week = next((w for w in weeks if w.get("id") == active_id), weeks[0] if weeks else None)

    if target_week:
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

    print(f"Successfully updated trends-data.json and index.html for {TODAY}.")


if __name__ == "__main__":
    main()

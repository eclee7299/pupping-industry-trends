import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: GEMINI_API_KEY is missing.", file=sys.stderr)
    sys.exit(1)

MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
]

PROMPT = f"""오늘 날짜는 {TODAY} (한국 시간)입니다.
반드시 Google 검색 도구를 사용해 실제 존재하는 한국 반려동물(강아지) 용품 시장 및 10대 매트 브랜드의 최신 동향을 팩트 체크한 뒤, 아래 JSON 스키마에 맞춰 순수 JSON만 출력하세요. (마크다운 코드블록 없이 JSON 객체만 반환)

[엄격한 검증 규칙]
1. 사료, 간식, 영양제는 절대 제외하고 강아지 용품(산책·의류·목욕·위생·장난감·리빙·하우스·유모차 등)만 다룹니다.
2. 추측하거나 존재하지 않는 신제품·행사를 절대 지어내지 마세요. 검색으로 실제 확인된 상품명, 브랜드, 행사 일정만 작성하고 sourceLabel에 확인 출처(예: "✓ 바잇미 공식몰 확인")를 명시하세요.
3. matBrands 배열에는 반드시 아래 10개 브랜드를 순서대로 모두 포함하세요:
   1) 디팡 (dfang)
   2) 피오르 (Fiori)
   3) 리포소펫 (RIPOSOpet)
   4) 올웨이즈올펫 (AlwaysAllPet)
   5) 이리로 매트 (ililo)
   6) 실리어스 (SILIUS)
   7) 휘슬펫 (Whistle Pet)
   8) 휴팡 (Hupang)
   9) 텍미홈 (TAKEMEHOM)
   10) BARKY (바키)

[출력 JSON 형식]
{{
  "lastVerifiedDate": "{TODAY}",
  "insights": [
    "핵심 인사이트 1",
    "핵심 인사이트 2",
    "핵심 인사이트 3"
  ],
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
      "evidence": "실제 검색으로 확인된 근거 데이터",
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
      "sourceLabel": "✓ 공식몰/스마트스토어 확인",
      "title": "실제 출시 상품명",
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
      "newProduct": "실제 확인된 신제품 및 주력 라인업",
      "instaFeed": "인스타그램 피드 및 핵심 소구 포인트",
      "discountEvent": "현재 진행 중인 할인 행사·프로모션",
      "puppingStrategy": "퍼핑(PUPPING) 대응 전략",
      "storeUrl": "https://dfang.co.kr/",
      "smartstoreSearch": "https://search.shopping.naver.com/search/all?query=%EB%94%94%ED%8C%A1+%EA%B0%95%EC%95%84%EC%A7%80%EB%A7%A4%ED%8A%B8&sort=date",
      "instaTagUrl": "https://www.instagram.com/explore/tags/%EB%94%94%ED%8C%A1%EB%A7%A4%ED%8A%B8/"
    }}
  ]
}}
"""


def call_gemini(model_name: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": PROMPT}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {"temperature": 0.2},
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
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts).strip()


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
            html = f.read()
        m = re.search(r"/\*__INITIAL_DATA_START__\*/([\s\S]*?)/\*__INITIAL_DATA_END__\*/", html)
        if m:
            return json.loads(m.group(1))
    raise FileNotFoundError("Neither trends-data.json nor index.html INITIAL_DATA found.")


def main():
    raw_response = None
    for model in MODELS:
        try:
            print(f"Trying model: {model}...")
            raw_response = call_gemini(model)
            if raw_response:
                print(f"Success with model: {model}")
                break
        except Exception as e:
            print(f"Model {model} failed: {e}", file=sys.stderr)

    if not raw_response:
        print("All Gemini models failed.", file=sys.stderr)
        sys.exit(1)

    fresh = extract_json(raw_response)
    state = load_existing_state()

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
                "sourceLabel": item.get("sourceLabel") or "✓ 웹 검색 팩트체크 완료",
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
            html = f.read()
        serialized = json.dumps(state, ensure_ascii=False, indent=2).replace("</script>", "<\\/script>")
        html = re.sub(
            r"/\*__INITIAL_DATA_START__\*/[\s\S]*?/\*__INITIAL_DATA_END__\*/",
            f"/*__INITIAL_DATA_START__*/{serialized}/*__INITIAL_DATA_END__*/",
            html,
        )
        old_guard = "if (parsed && Array.isArray(parsed.weeks) && Array.isArray(parsed.matBrands))"
        new_guard = "if (parsed && Array.isArray(parsed.weeks) && Array.isArray(parsed.matBrands) && (!INITIAL_DATA.lastVerifiedDate || (parsed.lastVerifiedDate || '') >= INITIAL_DATA.lastVerifiedDate))"
        if old_guard in html and new_guard not in html:
            html = html.replace(old_guard, new_guard)
        with open("index.html", "w", encoding="utf-8") as f:
            f.write(html)

    print(f"Successfully updated trends-data.json and index.html for {TODAY}.")


if __name__ == "__main__":
    main()

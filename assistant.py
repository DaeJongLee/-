import os
import io
import streamlit as st
import pandas as pd
import anthropic
from datetime import date, datetime

# ── 페이지 설정 ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="나만의 AI 비서",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── 세션 상태 초기화 ───────────────────────────────────────────────────────────
DEFAULTS = {
    "messages": [],
    "tasks": [],
    "report": "",
    "data_internet": "",
    "data_calls": "",
    "data_kakao": "",
    "data_pharmacy": "",
}
for key, val in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = val


# ── 파일 파싱 헬퍼 ────────────────────────────────────────────────────────────
def parse_uploaded_file(uploaded) -> str:
    """업로드된 파일을 텍스트로 변환."""
    if uploaded is None:
        return ""
    name = uploaded.name.lower()
    try:
        if name.endswith((".xlsx", ".xls")):
            df = pd.read_excel(uploaded)
            return df.to_string(index=False)
        elif name.endswith(".csv"):
            df = pd.read_csv(uploaded)
            return df.to_string(index=False)
        else:  # .txt, .log, etc.
            raw = uploaded.read()
            for enc in ("utf-8", "utf-8-sig", "cp949", "euc-kr"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="replace")
    except Exception as e:
        return f"[파일 읽기 오류: {e}]"


def truncate(text: str, max_chars: int = 3000) -> str:
    """토큰 과부하 방지 – 앞부분만 사용하고 생략 표시."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n...(이하 {len(text)-max_chars}자 생략)"


# ── 사이드바 ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🤖 AI 비서")

    api_key = st.text_input(
        "Anthropic API Key",
        type="password",
        value=os.environ.get("ANTHROPIC_API_KEY", ""),
        help="https://console.anthropic.com 에서 발급",
    )

    st.divider()

    # 할 일 목록
    st.subheader("📅 오늘의 할 일")
    new_task = st.text_input("새 할 일", placeholder="내용 입력...")
    task_date = st.date_input("날짜", value=date.today(), label_visibility="collapsed")

    if st.button("➕ 추가", use_container_width=True) and new_task.strip():
        st.session_state.tasks.append(
            {"text": new_task.strip(), "date": task_date.isoformat(), "done": False}
        )
        st.rerun()

    for i, task in enumerate(st.session_state.tasks):
        c1, c2, c3 = st.columns([1, 7, 1])
        with c1:
            chk = st.checkbox("", value=task["done"], key=f"chk_{i}")
            st.session_state.tasks[i]["done"] = chk
        with c2:
            label = f"~~{task['text']}~~" if task["done"] else task["text"]
            st.markdown(f"{label}  \n`{task['date']}`")
        with c3:
            if st.button("✕", key=f"del_{i}"):
                st.session_state.tasks.pop(i)
                st.rerun()

    if st.session_state.tasks:
        done_n = sum(1 for t in st.session_state.tasks if t["done"])
        st.caption(f"완료 {done_n} / 전체 {len(st.session_state.tasks)}")

    st.divider()
    if st.button("🗑️ 채팅 초기화", use_container_width=True):
        st.session_state.messages = []
        st.session_state.report = ""
        st.rerun()


# ── 메인 탭 ───────────────────────────────────────────────────────────────────
st.title("🤖 나만의 AI 비서")
st.caption("하루 데이터를 입력하면 요약·분석·대화를 한 번에")

tab_input, tab_chat, tab_report = st.tabs(
    ["📥 데이터 입력", "💬 AI 채팅", "📋 일일 보고서"]
)

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 — 데이터 입력
# ══════════════════════════════════════════════════════════════════════════════
with tab_input:
    st.subheader("오늘 하루 데이터를 입력하세요")
    st.info("파일 업로드 또는 텍스트 직접 붙여넣기 중 하나만 사용하면 됩니다. 둘 다 입력하면 합쳐서 분석합니다.")

    col_l, col_r = st.columns(2)

    # ── 인터넷 사용기록 ────────────────────────────────────────────────────────
    with col_l:
        with st.expander("🌐 인터넷 사용기록", expanded=True):
            internet_file = st.file_uploader(
                "파일 업로드 (CSV / TXT)",
                type=["csv", "txt", "log"],
                key="up_internet",
                help="Chrome: 설정 → 방문기록 내보내기 / 기타 브라우저 내보내기 파일",
            )
            internet_text = st.text_area(
                "또는 직접 붙여넣기",
                height=150,
                placeholder="방문한 사이트, 검색어 목록 등을 붙여넣으세요.\n예)\n09:00 naver.com - 날씨 검색\n09:15 youtube.com - 유튜브 시청\n...",
                key="txt_internet",
            )
            if st.button("✅ 저장", key="save_internet"):
                combined = parse_uploaded_file(internet_file) + "\n" + internet_text
                st.session_state.data_internet = combined.strip()
                st.success("인터넷 사용기록 저장됨")

            if st.session_state.data_internet:
                st.caption(f"저장된 데이터: {len(st.session_state.data_internet)}자")
                if st.button("🗑️ 초기화", key="clr_internet"):
                    st.session_state.data_internet = ""
                    st.rerun()

    # ── 전화기록 ──────────────────────────────────────────────────────────────
    with col_r:
        with st.expander("📞 전화기록", expanded=True):
            calls_file = st.file_uploader(
                "파일 업로드 (CSV / TXT / XLSX)",
                type=["csv", "txt", "xlsx", "xls"],
                key="up_calls",
                help="전화기록 앱 내보내기, 통신사 이용내역 파일",
            )
            calls_text = st.text_area(
                "또는 직접 붙여넣기",
                height=150,
                placeholder="전화기록을 붙여넣으세요.\n예)\n10:00 홍길동 발신 3분\n11:30 모르는번호 수신 1분\n...",
                key="txt_calls",
            )
            if st.button("✅ 저장", key="save_calls"):
                combined = parse_uploaded_file(calls_file) + "\n" + calls_text
                st.session_state.data_calls = combined.strip()
                st.success("전화기록 저장됨")

            if st.session_state.data_calls:
                st.caption(f"저장된 데이터: {len(st.session_state.data_calls)}자")
                if st.button("🗑️ 초기화", key="clr_calls"):
                    st.session_state.data_calls = ""
                    st.rerun()

    # ── 카카오톡 ──────────────────────────────────────────────────────────────
    with col_l:
        with st.expander("💬 카카오톡 대화내용", expanded=True):
            kakao_file = st.file_uploader(
                "파일 업로드 (TXT)",
                type=["txt"],
                key="up_kakao",
                help="카카오톡 앱 → 대화방 → 오른쪽 상단 메뉴 → 대화내용 내보내기",
            )
            kakao_text = st.text_area(
                "또는 직접 붙여넣기",
                height=150,
                placeholder="카카오톡 대화 내용을 붙여넣으세요.\n(카카오톡 앱 → 대화방 → 메뉴 → 대화내용 내보내기)",
                key="txt_kakao",
            )
            if st.button("✅ 저장", key="save_kakao"):
                combined = parse_uploaded_file(kakao_file) + "\n" + kakao_text
                st.session_state.data_kakao = combined.strip()
                st.success("카카오톡 대화내용 저장됨")

            if st.session_state.data_kakao:
                st.caption(f"저장된 데이터: {len(st.session_state.data_kakao)}자")
                if st.button("🗑️ 초기화", key="clr_kakao"):
                    st.session_state.data_kakao = ""
                    st.rerun()

    # ── 약국 입고/판매 ────────────────────────────────────────────────────────
    with col_r:
        with st.expander("💊 약국 입고·판매 내역", expanded=True):
            pharmacy_file = st.file_uploader(
                "파일 업로드 (CSV / XLSX / TXT)",
                type=["csv", "xlsx", "xls", "txt"],
                key="up_pharmacy",
                help="약국 POS/ERP 시스템에서 내보낸 입고·판매 내역 파일",
            )
            pharmacy_text = st.text_area(
                "또는 직접 붙여넣기",
                height=150,
                placeholder="약국 입고/판매 내역을 붙여넣으세요.\n예)\n[판매] 타이레놀 500mg × 2개 / 3,000원\n[입고] 판콜에이 × 50개 / 125,000원\n...",
                key="txt_pharmacy",
            )
            if st.button("✅ 저장", key="save_pharmacy"):
                combined = parse_uploaded_file(pharmacy_file) + "\n" + pharmacy_text
                st.session_state.data_pharmacy = combined.strip()
                st.success("약국 내역 저장됨")

            if st.session_state.data_pharmacy:
                st.caption(f"저장된 데이터: {len(st.session_state.data_pharmacy)}자")
                if st.button("🗑️ 초기화", key="clr_pharmacy"):
                    st.session_state.data_pharmacy = ""
                    st.rerun()

    # 전체 현황
    st.divider()
    st.subheader("📊 입력 현황")
    status_cols = st.columns(4)
    items = [
        ("🌐 인터넷", "data_internet"),
        ("📞 전화", "data_calls"),
        ("💬 카카오톡", "data_kakao"),
        ("💊 약국", "data_pharmacy"),
    ]
    for col, (label, key) in zip(status_cols, items):
        val = st.session_state[key]
        col.metric(label, "✅ 입력됨" if val else "⬜ 없음", f"{len(val)}자" if val else "")


# ══════════════════════════════════════════════════════════════════════════════
# 공통: 시스템 프롬프트 빌더
# ══════════════════════════════════════════════════════════════════════════════
def build_system_prompt(mode: str = "chat") -> str:
    today = date.today().strftime("%Y년 %m월 %d일")

    sections = []

    if st.session_state.data_internet:
        sections.append(
            f"[인터넷 사용기록]\n{truncate(st.session_state.data_internet)}"
        )
    if st.session_state.data_calls:
        sections.append(
            f"[전화기록]\n{truncate(st.session_state.data_calls)}"
        )
    if st.session_state.data_kakao:
        sections.append(
            f"[카카오톡 대화]\n{truncate(st.session_state.data_kakao, 4000)}"
        )
    if st.session_state.data_pharmacy:
        sections.append(
            f"[약국 입고·판매 내역]\n{truncate(st.session_state.data_pharmacy)}"
        )

    if st.session_state.tasks:
        task_lines = "\n".join(
            f"- {'✅' if t['done'] else '⬜'} [{t['date']}] {t['text']}"
            for t in st.session_state.tasks
        )
        sections.append(f"[할 일 목록]\n{task_lines}")

    data_block = "\n\n".join(sections) if sections else "아직 입력된 데이터가 없습니다."

    if mode == "report":
        return f"""당신은 개인 AI 비서입니다. 오늘({today})의 데이터를 바탕으로 **일일 보고서**를 작성해주세요.

오늘의 데이터:
{data_block}

보고서 형식 (마크다운):
## 📅 {today} 일일 보고서

### 🌐 인터넷 활동 요약
(주요 방문 사이트, 검색 패턴, 특이사항)

### 📞 커뮤니케이션 요약
(전화 통화 요약, 카카오톡 주요 대화 내용 및 중요 사항)

### 💊 약국 영업 요약
(오늘의 판매·입고 현황, 주요 품목, 매출 분석)

### 📋 할 일 진행 현황
(완료/미완료 항목)

### 💡 오늘의 인사이트 & 내일을 위한 조언
(패턴 분석, 개선 제안, 주의사항)

데이터가 없는 항목은 '데이터 없음'으로 표시하세요."""

    else:  # chat mode
        return f"""당신은 사용자의 개인 AI 비서입니다. 오늘 날짜: {today}
한국어로 친절하고 간결하게 답변합니다.

역할: 업무 자동화, 일정 관리, 데이터 분석, 일반 질의응답

오늘 입력된 데이터:
{data_block}

사용자가 오늘의 활동이나 데이터에 대해 질문하면 위 데이터를 바탕으로 분석하고 인사이트를 제공하세요."""


# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — AI 채팅
# ══════════════════════════════════════════════════════════════════════════════
with tab_chat:
    if not api_key:
        st.warning("사이드바에서 Anthropic API Key를 입력해주세요.")
        st.stop()

    entered_count = sum(
        1 for k in ["data_internet", "data_calls", "data_kakao", "data_pharmacy"]
        if st.session_state[k]
    )
    if entered_count == 0:
        st.info("💡 [데이터 입력] 탭에서 오늘의 데이터를 먼저 입력하면 더 정확한 답변을 받을 수 있습니다.")
    else:
        st.success(f"✅ {entered_count}가지 데이터가 입력되어 있습니다. 자유롭게 질문하세요.")

    # 대화 출력
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # 추천 질문 버튼 (대화가 없을 때만)
    if not st.session_state.messages:
        st.markdown("**추천 질문:**")
        suggestions = [
            "오늘 하루를 요약해줘",
            "오늘 약국 매출은 어떤가요?",
            "카카오톡에서 중요한 내용 정리해줘",
            "오늘 전화한 사람 목록 알려줘",
            "내일 해야 할 일을 알려줘",
        ]
        cols = st.columns(len(suggestions))
        for col, sug in zip(cols, suggestions):
            if col.button(sug, use_container_width=True):
                st.session_state._quick_prompt = sug
                st.rerun()

    # 빠른 질문 처리
    quick = st.session_state.pop("_quick_prompt", None)

    if prompt := (st.chat_input("무엇이든 물어보세요...") or quick):
        client = anthropic.Anthropic(api_key=api_key)
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            placeholder = st.empty()
            full_response = ""
            try:
                with client.messages.stream(
                    model="claude-opus-4-6",
                    max_tokens=2048,
                    system=build_system_prompt("chat"),
                    messages=[
                        {"role": m["role"], "content": m["content"]}
                        for m in st.session_state.messages
                    ],
                ) as stream:
                    for chunk in stream.text_stream:
                        full_response += chunk
                        placeholder.markdown(full_response + "▌")
                placeholder.markdown(full_response)
            except anthropic.AuthenticationError:
                full_response = "❌ API Key가 올바르지 않습니다."
                placeholder.error(full_response)
            except anthropic.RateLimitError:
                full_response = "⏳ 요청이 너무 많습니다. 잠시 후 다시 시도해주세요."
                placeholder.warning(full_response)
            except Exception as e:
                full_response = f"❌ 오류: {e}"
                placeholder.error(full_response)

        if full_response:
            st.session_state.messages.append({"role": "assistant", "content": full_response})


# ══════════════════════════════════════════════════════════════════════════════
# TAB 3 — 일일 보고서
# ══════════════════════════════════════════════════════════════════════════════
with tab_report:
    st.subheader("📋 일일 보고서 자동 생성")

    entered_count = sum(
        1 for k in ["data_internet", "data_calls", "data_kakao", "data_pharmacy"]
        if st.session_state[k]
    )

    if entered_count == 0:
        st.warning("먼저 [데이터 입력] 탭에서 오늘의 데이터를 입력해주세요.")
    else:
        col_btn, col_info = st.columns([2, 5])
        with col_btn:
            gen_btn = st.button(
                "🤖 보고서 생성",
                use_container_width=True,
                type="primary",
                disabled=not api_key,
            )
        with col_info:
            st.caption(f"입력된 데이터: {entered_count}가지 / 버튼을 누르면 AI가 보고서를 작성합니다.")

        if gen_btn:
            if not api_key:
                st.error("API Key를 먼저 입력해주세요.")
            else:
                client = anthropic.Anthropic(api_key=api_key)
                with st.spinner("AI가 보고서를 작성 중입니다..."):
                    report_placeholder = st.empty()
                    report_text = ""
                    try:
                        with client.messages.stream(
                            model="claude-opus-4-6",
                            max_tokens=3000,
                            messages=[
                                {
                                    "role": "user",
                                    "content": "오늘의 일일 보고서를 작성해주세요.",
                                }
                            ],
                            system=build_system_prompt("report"),
                        ) as stream:
                            for chunk in stream.text_stream:
                                report_text += chunk
                                report_placeholder.markdown(report_text + "▌")
                        report_placeholder.markdown(report_text)
                        st.session_state.report = report_text
                        st.success("보고서 생성 완료!")
                    except Exception as e:
                        st.error(f"오류: {e}")

        elif st.session_state.report:
            st.markdown(st.session_state.report)

            # 다운로드 버튼
            today_str = date.today().strftime("%Y%m%d")
            st.download_button(
                label="⬇️ 보고서 다운로드 (TXT)",
                data=st.session_state.report.encode("utf-8"),
                file_name=f"일일보고서_{today_str}.txt",
                mime="text/plain",
            )

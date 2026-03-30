import os
import json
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
if "messages" not in st.session_state:
    st.session_state.messages = []
if "tasks" not in st.session_state:
    st.session_state.tasks = []

# ── 데이터 로드 ────────────────────────────────────────────────────────────────
@st.cache_data
def load_sales_data():
    frames = []
    for month, fname in [("3월", "3.csv"), ("4월", "4.csv"), ("5월", "5.csv")]:
        try:
            df = pd.read_csv(fname)
            df["월"] = month
            frames.append(df)
        except FileNotFoundError:
            pass
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

sales_data = load_sales_data()

# ── 사이드바 ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🤖 AI 비서 설정")

    api_key = st.text_input(
        "Anthropic API Key",
        type="password",
        value=os.environ.get("ANTHROPIC_API_KEY", ""),
        help="https://console.anthropic.com 에서 발급",
    )

    st.divider()

    # 데이터 분석 컨텍스트 옵션
    use_data = st.checkbox("📊 판매 데이터 분석 활성화", value=not sales_data.empty)

    if use_data and not sales_data.empty:
        month_filter = st.selectbox(
            "분석 월 선택",
            ["전체"] + sales_data["월"].unique().tolist(),
        )
    else:
        month_filter = "전체"

    st.divider()

    # 대화 초기화
    if st.button("🗑️ 대화 초기화", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    st.divider()

    # 할 일 목록
    st.subheader("📅 오늘의 할 일")
    new_task = st.text_input("새 할 일", placeholder="할 일을 입력하세요...")
    task_date = st.date_input("날짜", value=date.today())

    if st.button("➕ 추가", use_container_width=True) and new_task.strip():
        st.session_state.tasks.append(
            {
                "text": new_task.strip(),
                "date": task_date.isoformat(),
                "done": False,
                "created": datetime.now().isoformat(),
            }
        )
        st.rerun()

    # 할 일 목록 표시
    pending = [t for t in st.session_state.tasks if not t["done"]]
    done = [t for t in st.session_state.tasks if t["done"]]

    if st.session_state.tasks:
        for i, task in enumerate(st.session_state.tasks):
            col_chk, col_txt, col_del = st.columns([1, 7, 1])
            with col_chk:
                checked = st.checkbox("", value=task["done"], key=f"chk_{i}")
                st.session_state.tasks[i]["done"] = checked
            with col_txt:
                text = f"~~{task['text']}~~" if task["done"] else task["text"]
                st.markdown(f"{text}  \n`{task['date']}`")
            with col_del:
                if st.button("✕", key=f"del_{i}"):
                    st.session_state.tasks.pop(i)
                    st.rerun()

        col1, col2 = st.columns(2)
        col1.metric("남은 일", len(pending))
        col2.metric("완료", len(done))
    else:
        st.info("할 일이 없습니다.")

# ── 메인 영역: 채팅 ────────────────────────────────────────────────────────────
st.title("🤖 나만의 AI 비서")
st.caption("업무 자동화 · 일정 관리 · 데이터 분석을 한 번에")

# API 키 확인
if not api_key:
    st.warning("사이드바에서 Anthropic API Key를 입력해주세요.")
    st.stop()

client = anthropic.Anthropic(api_key=api_key)

# 이전 대화 표시
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# ── 시스템 프롬프트 구성 ───────────────────────────────────────────────────────
def build_system_prompt() -> str:
    today = date.today().strftime("%Y년 %m월 %d일")

    prompt = f"""당신은 사용자의 개인 AI 비서입니다. 오늘 날짜는 {today}입니다.
한국어로 친절하고 간결하게 답변합니다.

역할:
- 업무 자동화 및 생산성 향상 조언
- 일정 · 할 일 관리 지원
- 데이터 기반 비즈니스 인사이트 제공
- 자연스러운 일상 대화 및 질문 답변"""

    # 할 일 목록 컨텍스트
    if st.session_state.tasks:
        tasks_str = "\n".join(
            f"- {'✅' if t['done'] else '⬜'} [{t['date']}] {t['text']}"
            for t in st.session_state.tasks
        )
        prompt += f"\n\n현재 할 일 목록:\n{tasks_str}"

    # 판매 데이터 컨텍스트
    if use_data and not sales_data.empty:
        df = sales_data if month_filter == "전체" else sales_data[sales_data["월"] == month_filter]

        numeric_cols = [c for c in ["판매금액", "수량", "판매단가", "구입단가"] if c in df.columns]
        for col in numeric_cols:
            df = df.copy()
            df[col] = df[col].astype(str).str.replace(",", "").astype(float, errors="ignore")

        summary_lines = [
            f"\n\n판매 데이터 요약 ({month_filter}):",
            f"- 총 거래 건수: {len(df)}건",
        ]
        if "상품명" in df.columns:
            top = df["상품명"].value_counts().head(5)
            summary_lines.append(f"- 인기 상품 Top5: {', '.join(top.index.tolist())}")
        if "판매금액" in df.columns:
            try:
                total = pd.to_numeric(df["판매금액"].astype(str).str.replace(",", ""), errors="coerce").sum()
                summary_lines.append(f"- 총 판매금액: {total:,.0f}원")
            except Exception:
                pass
        if "월" in df.columns and month_filter == "전체":
            monthly = df.groupby("월").size().to_dict()
            summary_lines.append(f"- 월별 거래: {monthly}")

        prompt += "\n".join(summary_lines)
        prompt += "\n\n데이터에 대해 질문하면 위 정보를 바탕으로 분석하고 인사이트를 제공하세요."

    return prompt


# ── 채팅 입력 처리 ─────────────────────────────────────────────────────────────
if prompt := st.chat_input("무엇이든 물어보세요... (예: 이번 달 판매 분석해줘, 내일 회의 준비 도와줘)"):
    # 사용자 메시지 추가
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # AI 응답 (스트리밍)
    with st.chat_message("assistant"):
        response_placeholder = st.empty()
        full_response = ""

        try:
            system_prompt = build_system_prompt()

            with client.messages.stream(
                model="claude-opus-4-6",
                max_tokens=2048,
                system=system_prompt,
                messages=[
                    {"role": m["role"], "content": m["content"]}
                    for m in st.session_state.messages
                ],
            ) as stream:
                for text_chunk in stream.text_stream:
                    full_response += text_chunk
                    response_placeholder.markdown(full_response + "▌")

            response_placeholder.markdown(full_response)

        except anthropic.AuthenticationError:
            full_response = "❌ API Key가 올바르지 않습니다. 사이드바에서 다시 확인해주세요."
            response_placeholder.error(full_response)
        except anthropic.RateLimitError:
            full_response = "⏳ 요청이 너무 많습니다. 잠시 후 다시 시도해주세요."
            response_placeholder.warning(full_response)
        except Exception as e:
            full_response = f"❌ 오류가 발생했습니다: {str(e)}"
            response_placeholder.error(full_response)

    # 응답 저장
    if full_response:
        st.session_state.messages.append({"role": "assistant", "content": full_response})

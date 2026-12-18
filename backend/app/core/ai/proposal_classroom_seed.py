from __future__ import annotations

from typing import Any

# Rich 20-student Korean proposal-writing classroom dataset:
# - Preserves exact classroom triage counts: interview=2 (02, 08), recheck=3 (07, 11, 15), writing=14, sync_wait=1 (12)
# - Preserves exact 4x5 post-session growth matrix column totals: 7 | 3 | 4 | 3 | 3 = 20
# - Gives EVERY student 3-4 sentences and 3-4 chronological paper writing events (memos, additions, deletions, moves, edits)
#   reflecting 6 distinct student cognitive writing styles.

PROPOSAL_CLASS_ROSTER: list[dict[str, Any]] = [
    {
        "code": "01번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "margin_memo_right",
                "text": "운동장 벤치 - 그늘 없음, 4명.",
                "rationale": "오른쪽 여백에 관찰 키워드 초안 메모 작성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_top",
                "text": "운동장 벤치는 쉬는 시간에 그늘이 없다. 그래서 학생들이 덥다.",
                "rationale": "본문 첫 두 문장으로 문제 상황 초고 작성",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": "운동장 벤치는 쉬는 시간 10분 동안 그늘이 없어 앉아 있던 네 명이 땀을 닦으며 볕을 피하지 못했다.",
                "rationale": "AI 질문 확인 후 추상적 표현('덥다')을 지우고 시간·인원·행동 장면으로 구체화",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "운동장 벤치는 쉬는 시간 10분 동안 그늘이 없어 앉아 있던 네 명이 땀을 닦으며 볕을 피하지 못했다. "
                    "건물 그림자도 닿지 않는 자리라 손부채질만 하며 쉬는 시간을 버텨야 했다. "
                    "따라서 햇볕에 그대로 노출되는 벤치 위에 그늘막을 먼저 세워야 한다."
                ),
                "rationale": "구체적 관찰 장면에 이어 설치 필요성 결론 문장 완성",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "writing",
        "stage": "after_ai",
        "ai_q": "10분 동안 벤치에 앉아 있던 친구들은 어떤 모습이었니?",
        "gk_status": "sent_ai_question",
        "gk_note": "초고 멈춤 후 한 줄 AI 질문 전달 → 이후 장면 묘사가 구체적으로 확장되어 추가 발문 종료",
    },
    {
        "code": "02번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "운동장 벤치에 앉은 네 명에게 10분은 긴 시간이다.",
                "rationale": "본문 첫 줄에 체류 시간 인상 문장 작성",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_top",
                "text": "운동장 벤치에 앉은 네 명에게 10분은 참 긴 시간이다. 쉬는 시간이 길게 느껴진다.",
                "rationale": "'긴' 앞에 정도 부사 '참'을 삽입하고 유사한 감상 문장 추가",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": "운동장 벤치에 앉은 네 명에게 10분은 정말 긴 시간이다. 네 명 모두에게 10분은 너무 긴 시간이다.",
                "rationale": "'참'을 '정말'로 고치고 두 번째 문장도 강조 표현만 반복 수정",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "운동장 벤치에 앉은 네 명에게 10분은 아주 긴 시간이다. "
                    "앉아서 보내는 10분은 학생들에게 정말 길게 느껴지는 시간이다. "
                    "그래서 벤치를 먼저 배려해야 한다."
                ),
                "rationale": "부사를 '아주'로 다시 바꾸고 결론을 덧붙였으나 구체적 불편 장면은 추가되지 않음",
            },
        ],
        "post_final": (
            "쉬는 내내 볕을 받으며 앉아 있던 네 명에게 벤치의 10분은 피할 곳 없는 시간이었다. "
            "그늘 한 점 없는 의자에서 땀을 식히지 못한 채 다음 수업을 맞이해야 했다. "
            "따라서 피할 그늘이 전혀 없는 운동장 벤치부터 돕자고 제안한다."
        ),
        "focus": "내용 · 이유 연결",
        "triage": "interview",
        "stage": "after_teacher",
        "teacher_q": "무엇이 불편했을까?",
        "peer_note": "짝 질문: '긴 시간' 동안 거기 있던 친구들은 뭘 하고 있었어?",
        "interview_prompt": "'아주'를 가려도 10분인 건 같네. 그동안 네 명이 어떤 모습이었을까?",
        "reader_perception": "문장 수와 수정 횟수(3회)는 늘었지만 '길다'는 말만 반복되어, 학생들이 겪은 구체적인 불편 장면은 여전히 보이지 않습니다.",
        "gk_status": "suppressed_duplicate",
        "gk_note": "4단계 수정에도 의미 벡터가 제자리(표면적 맴돌기)이고 교사가 이미 같은 뜻을 물었으므로 재알림을 거두고 대면 면담으로 전환했습니다.",
        "reflection": "'길다'는 말을 세 번 쓰는 대신 '쉬는 내내 볕을 받았다'는 장면을 넣으니 왜 힘든지 바로 읽혀요.",
        "underlined": ["쉬는 내내 볕을 받으며", "피할 곳 없는 시간"],
    },
    {
        "code": "03번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "margin_memo_left",
                "text": "급식실 줄 = 순서대로 이동, 여러 명 혜택",
                "rationale": "왼쪽 여백에 순환 이용 핵심 개념 메모",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_top",
                "text": "급식실 앞 대기 줄은 한 자리를 여러 사람이 돌려 쓴다.",
                "rationale": "공간 이용 방식의 특징을 첫 문장으로 서술",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "급식실 앞은 한 자리를 여러 사람이 순서대로 돌려 쓴다. "
                    "앞사람이 3분 만에 안으로 들어가면 뒷사람이 이어서 같은 그늘에 설 수 있다."
                ),
                "rationale": "관찰표의 3분 이동 수치를 결합해 순환 원리 구체화",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "급식실 앞은 한 자리를 여러 사람이 순서대로 돌려 쓴다. "
                    "앞사람이 3분 만에 안으로 들어가면 뒷사람이 이어서 같은 그늘에 설 수 있다. "
                    "많은 친구에게 그늘 기회를 나눠야 공평하다."
                ),
                "rationale": "'기회 나눔'이라는 공평함 기준 문장으로 문단 완결",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "writing",
        "stage": "before_help",
        "gk_status": "idle",
        "gk_note": "장면 구체화와 선택 기준이 유기적으로 확장되어 자동 발문을 생략했습니다.",
    },
    {
        "code": "04번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "벤치에 그늘막이 있으면 좋겠다.",
                "rationale": "단순 희망 표현으로 초안 시작",
            },
            {
                "event_type": "WRITING_PAUSED",
                "region": "main_top",
                "text": "벤치에 그늘막이 있으면 좋겠다. 운동장에서 놀고 난 뒤에 자주 앉는다.",
                "rationale": "짝 대화 전 일상 경험 문장 추가 후 잠시 멈춤",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": (
                    "체육 시간 뒤 벤치에서 숨을 고르는 친구들이 햇볕 대신 그늘에서 쉴 수 있도록 그늘막이 필요하다. "
                    "뛰고 나서 얼굴이 달아올랐을 때 10분 동안 직사광선을 맞으면 쉽게 지친다."
                ),
                "rationale": "짝 조언 반영 후 체육 직후 휴식 장면과 10분 노출 상황으로 재구성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "체육 시간 뒤 벤치에서 숨을 고르는 친구들이 햇볕 대신 그늘에서 쉴 수 있도록 그늘막이 필요하다. "
                    "뛰고 나서 얼굴이 달아올랐을 때 10분 동안 직사광선을 맞으면 쉽게 지친다. "
                    "건강하게 열을 식힐 수 있는 그늘 쉼터를 벤치에 먼저 마련해 주기를 바란다."
                ),
                "rationale": "학생회 독자를 향한 구체적 제안 문장 마무리",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "writing",
        "stage": "after_peer",
        "peer_note": "짝이 '언제 벤치를 가장 절실하게 쓰는지 구체적 장면을 적어 보자'고 제안함",
    },
    {
        "code": "05번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "쉬는 시간에 벤치에 앉은 학생들은 편안히 쉬어야 한다.",
                "rationale": "휴식 공간의 본래 목적 제시",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "쉬는 시간에 벤치에 앉은 학생들은 편안히 쉬어야 한다. "
                    "급식실 앞은 걸어 지나가는 길이지만 벤치는 머무는 곳이다."
                ),
                "rationale": "통로와 휴식처의 공간 성격 대조 추가",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "벤치는 잠깐 지나가는 통로가 아니라 쉬는 시간 내내 머물며 지친 몸을 편안히 쉬어야 하는 자리다. "
                    "네 명이라도 10분 동안 한자리에 앉아 체력을 회복하려면 햇볕을 가려 주는 시설이 꼭 있어야 한다. "
                    "쉼터라는 목적에 맞게 운동장 벤치부터 차양을 설치하자."
                ),
                "rationale": "두 문장을 대조 구조로 통합하고 회복 기준을 분명히 밝혀 제안 완성",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "06번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "급식실 앞 줄은 3분이면 안으로 들어간다.",
                "rationale": "관찰표의 급식실 이동 시간 기록",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "급식실 앞 줄은 3분이면 안으로 들어간다. "
                    "그런데 현관 밖 첫 구간에는 건물 그림자가 닿지 않는다."
                ),
                "rationale": "세부 위치별 일조 차이 관찰 내용 추가",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "급식실 앞 줄은 3분 안에 건물 그늘로 들어가지만 밖에서 기다리는 첫 구간에는 햇볕이 바로 비친다. "
                    "열두 명이 차례로 이 햇볕 구간을 통과하므로 짧은 시간이라도 눈부심과 더위를 겪는다. "
                    "현관 처마 바로 앞 첫 대기 구간에 그늘막을 우선 설치하면 효율적이다."
                ),
                "rationale": "이동 시간 한계를 인정하면서도 구체적 설치 지점을 좁혀 실효성 논증 완성",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "07번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "급식실 앞에 사람이 열두 명으로 가장 많다.",
                "rationale": "관찰표의 인원수 비교로 첫 문장 시작",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "급식실 앞에 사람이 열두 명으로 가장 많다. "
                    "급식실 앞에 그늘막을 세우면 열두 명이 전부 그늘에 들어간다."
                ),
                "rationale": "관찰 인원수를 곧바로 수용 가능 인원으로 단정하는 문장 추가",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "관찰표에서 급식실 앞 대기 인원이 열두 명으로 벤치보다 세 배 많다. "
                    "급식실 앞에 그늘막을 세우면 열두 명이 전부 그늘에 들어간다. "
                    "한 번의 설치로 열두 명 모두의 더위 문제가 확실하게 해결된다."
                ),
                "rationale": "수치 비교를 앞세우고 '전부 들어간다·확실하게 해결된다'로 단정 강도 강화",
            },
        ],
        "focus": "내용 · 근거 범위",
        "triage": "recheck",
        "stage": "recheck",
        "interview_prompt": "관찰표에서 확인한 열두 명은 그늘막 수용 인원일까, 줄 서 있던 인원일까?",
        "reader_perception": "관찰 인원(12명)을 근거로 들었지만 시설 수용량까지 단정('전부 들어간다·확실하게 해결')해 학생회가 사실처럼 회의록에 옮길 우려가 있습니다.",
        "gk_status": "held_while_writing",
        "gk_note": "수치 인용은 정확하나 오개념 반례(수용량 단정) 벡터와 근접 — 교사 구절 재확인 및 17번과 어미 대조 추천",
    },
    {
        "code": "08번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "급식실 앞에는 처음 12명이 끝날 때까지 계속 서 있었다.",
                "rationale": "줄 유지 현상을 동일 인물의 체류로 혼동해 초안 작성",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_top",
                "text": (
                    "급식실 앞 대기 공간에 차양이 먼저 필요하다. "
                    "관찰표를 보면 처음 12명이 끝날 때까지 계속 서 있었다."
                ),
                "rationale": "앞에 주장 문장을 덧붙였으나 '처음 12명' 주어 혼동 유지",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": (
                    "급식실 앞 대기 공간에 차양이 먼저 필요하다. "
                    "관찰표를 보면 처음 12명이 쉬는 시간 내내 그대로 서 있었다."
                ),
                "rationale": "교사 첫 질문 뒤 '끝날 때까지'를 '쉬는 시간 내내 그대로'로만 표층 수정",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "급식실 앞 대기 공간에 차양이 먼저 필요하다. "
                    "관찰표를 보면 처음 12명이 쉬는 시간 내내 그대로 서 있었다. "
                    "열두 명의 학생들이 처음부터 끝까지 같은 자리에 계속 머물렀다."
                ),
                "rationale": "세 번째 문장에서도 동일 인원이 계속 서 있었다는 해석을 반복 서술",
            },
        ],
        "post_final": (
            "급식실 앞 대기 공간에 차양이 먼저 필요하다. "
            "사람은 3분마다 바뀌었지만 급식실 앞 같은 자리에 줄은 쉬는 시간 내내 이어졌다. "
            "줄이 끊이지 않는 자리이므로 차양을 세우면 지나가는 많은 학생이 차례로 그늘을 쓸 수 있다."
        ),
        "focus": "표현 · 뜻과 대상",
        "triage": "interview",
        "stage": "after_teacher",
        "teacher_q": "같은 친구 열두 명이 계속 서 있었는지 관찰표를 다시 볼까?",
        "interview_prompt": "'열두 명이' 대신 '줄이'를 주어로 읽으면 계속 있던 게 무엇으로 바뀌니?",
        "reader_perception": "네 차례 고쳐 썼지만 사람('처음 12명')과 자리('줄')를 섞어 쓴 핵심 주어 혼동이 두 문장에 걸쳐 반복되었습니다.",
        "gk_status": "suppressed_duplicate",
        "gk_note": "어휘만 바뀌고 주어 혼동 의미 벡터가 유지되어 반복 자동 질문 대신 교사 2분 면담으로 전환했습니다.",
        "underlined": ["사람은 3분마다 바뀌었지만", "같은 자리에 줄은"],
    },
    {
        "code": "09번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "벤치 그늘막 하나로 네 명을 다 가릴 수 있다.",
                "rationale": "초안에서는 그림자 범위를 단정적으로 서술",
            },
            {
                "event_type": "WRITING_PAUSED",
                "region": "main_top",
                "text": "운동장 벤치에는 네 명이 앉아 쉰다. 그늘막 하나로 네 명을 다 가릴 수 있다.",
                "rationale": "AI 질문 수신 후 두 번째 문장 끝에서 잠시 멈춤",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": (
                    "운동장 벤치에는 쉬는 시간마다 네 명이 나란히 앉아 쉰다. "
                    "벤치 길이를 고려할 때 그늘막 하나로 네 자리까지 가려질지는 그림자 폭을 재어 확인해야 한다."
                ),
                "rationale": "단정형 어미를 지우고 그림자 폭 측정 조건을 담은 확인·유보 서술로 전환",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "운동장 벤치에는 쉬는 시간마다 네 명이 나란히 앉아 쉰다. "
                    "벤치 길이를 고려할 때 그늘막 하나로 네 자리까지 가려질지는 그림자 폭을 재어 확인해야 한다. "
                    "점심 무렵 해가 비치는 각도까지 살펴 설치 위치를 정하자고 학생회에 제안한다."
                ),
                "rationale": "태양 각도 확인 절차까지 덧붙여 검증 가능한 제안문 완성",
            },
        ],
        "focus": "내용 · 근거 범위",
        "triage": "writing",
        "stage": "after_ai",
        "ai_q": "그늘막의 그림자 넓이는 관찰표만으로 알 수 있을까, 직접 재어 보아야 할까?",
    },
    {
        "code": "10번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "margin_memo_right",
                "text": "급식실 3분 이동 vs 벤치 10분 고정",
                "rationale": "여백에 두 장소 체류 시간 대조표 메모",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_top",
                "text": "급식실 줄은 짧게 머물고 벤치는 오래 머문다.",
                "rationale": "시간 차이를 첫 문장으로 요약",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": (
                    "급식실 줄은 평균 3분 머물며 이동하지만 운동장 벤치는 10분 동안 같은 자리에 머물기 때문에 벤치가 먼저다."
                ),
                "rationale": "관찰표의 정확한 시간 수치(3분·10분)와 인과 연결어 결합",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "급식실 줄은 평균 3분 머물며 이동하지만 운동장 벤치는 10분 동안 같은 자리에 머물기 때문에 벤치가 먼저다. "
                    "움직이는 줄보다 고정된 자리에 앉은 학생이 한낮 햇볕을 훨씬 길게 견뎌야 한다. "
                    "체류 시간이 세 배 이상 긴 운동장 벤치에 우선 설치할 것을 제안한다."
                ),
                "rationale": "비교 기준과 우선순위 제안을 세 문장 구조로 탄탄하게 완결",
            },
        ],
        "focus": "조직 · 견주기",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "11번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "급식실에는 열두 명이나 있었다. 줄은 금방 움직인다.",
                "rationale": "급식실 인원과 줄 이동 특징을 나열하며 시작",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": "급식실에는 열두 명이나 있었다. 줄은 금방 움직인다. 하지만 벤치가 좋다.",
                "rationale": "벤치 선호 결론을 끝에 추가",
            },
            {
                "event_type": "CONTENT_DELETED",
                "region": "main_middle",
                "text": "급식실에는 열두 명이나 있었다. 하지만 벤치가 좋다.",
                "rationale": "중간 문장('줄은 금방 움직인다')을 두 줄로 그어 지우고 문장 위치 재구성 고민",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "학생회 관찰표를 보면 급식실 앞에는 열두 명이나 있었다. "
                    "쉬는 시간마다 복도 입구가 북적인다. "
                    "하지만 벤치가 좋다."
                ),
                "rationale": "급식실 관찰 묘사만 늘리고 '하지만' 뒤 두 장소 비교 징검다리는 아직 비어 있음",
            },
        ],
        "post_final": (
            "급식실 앞에 사람이 더 많았던 건 맞다. "
            "처음 열두 명은 3분 안에 들어갔지만 벤치의 네 명은 10분 내내 볕을 받았다. "
            "나는 오래 볕을 피하지 못한 쪽부터 돕고 싶다."
        ),
        "focus": "조직 · 견주기",
        "triage": "recheck",
        "stage": "after_teacher",
        "ai_q": "두 장소에서 보낸 시간을 나란히 읽으면 뭐가 달라 보일까?",
        "peer_note": "짝 질문: 열두 명이 더 많은데 왜 네 명이 먼저야? ('3분'과 '10분'을 짚으며 우선한 이유를 대화함)",
        "teacher_q": "학생회가 두 장소를 견주기 쉽도록 어떤 문장을 붙여 놓을까?",
        "interview_prompt": "지웠던 이동 시간 문장과 벤치의 10분을 어디에 나란히 놓으면 네 선택 기준이 한눈에 보일까?",
        "reader_perception": "급식실 인원 묘사 뒤 '하지만 벤치가 좋다'로 곧장 건너뛰어, 두 장소를 견준 비교 징검다리가 비어 있습니다.",
        "gk_status": "sent_ai_question",
        "gk_note": "v3 문장 삭제 직후에는 재배치 여부를 기다려 보류했고, 문단 멈춤 확인 후 비교 질문 1회만 전달했습니다.",
        "reflection": "'하지만'만 쓰면 다른 의견이라는 것만 보여요. 두 시간을 나란히 놓으니 제가 왜 다르게 골랐는지 보여요.",
        "underlined": [
            "급식실 앞에 사람이 더 많았던 건 맞다.",
            "처음 열두 명은 3분 안에 들어갔지만 벤치의 네 명은 10분 내내 볕을 받았다.",
            "오래 볕을 피하지 못한 쪽부터 돕고 싶다.",
        ],
    },
    {
        "code": "12번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "운동장 벤치 쪽에 햇볕이 강하게 비친다.",
                "rationale": "운동장 일조 관찰 첫 문장 작성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "운동장 벤치 쪽에 햇볕이 강하게 비친다. "
                    "쉬는 시간에 앉아 있으면 눈이 부시고 덥다."
                ),
                "rationale": "두 번째 문장 작성 직후 교실 와이파이 일시 끊김(종이 필기는 계속 진행 중)",
            },
        ],
        "focus": "내용 · 이유 연결",
        "triage": "sync_wait",
        "stage": "recheck",
        "online": False,
        "reader_perception": "네트워크 동기화 대기 전까지 두 문장이 확인되었습니다. 학생은 종이에 계속 작성 중이며 연결 상태는 평가에서 제외합니다.",
        "interview_prompt": "자리에서 종이 원문을 직접 읽고 이어 쓴 비교·이유 문장을 확인합니다.",
        "gk_status": "held_queue_pending",
        "gk_note": "통신 재연결 대기 중 — 뒤늦은 알림이 학습을 방해하지 않도록 자동 발문을 차단했습니다.",
    },
    {
        "code": "13번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "인원은 급식실이 많지만 머무는 시간은 벤치가 길다.",
                "rationale": "인원 대 시간의 핵심 대조 구도로 초안 시작",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": (
                    "이용 인원은 급식실 앞이 열두 명으로 더 많지만 한 사람이 볕을 받는 시간은 벤치가 세 배 이상 길다."
                ),
                "rationale": "열두 명과 세 배 이상(3분 대 10분) 비율 수치로 정교화",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "이용 인원은 급식실 앞이 열두 명으로 더 많지만 한 사람이 볕을 받는 시간은 벤치가 세 배 이상 길다. "
                    "3분 동안 지나가는 더위보다 10분 내내 한자리에서 받는 직사광선이 건강에 더 해롭다. "
                    "따라서 개인당 노출 시간을 기준으로 운동장 벤치부터 설치해야 한다."
                ),
                "rationale": "건강 영향 근거와 명시적 우선순위 기준 문장으로 완결",
            },
        ],
        "focus": "조직 · 견주기",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "14번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "벤치 네 명이 더 오래 볕을 받았다.",
                "rationale": "벤치 노출 시간에 주목한 초안 작성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "벤치 네 명이 더 오래 볕을 받았다. "
                    "급식실 줄은 금방 지나간다."
                ),
                "rationale": "급식실 대기 줄과의 차이를 별도 문장으로 추가",
            },
            {
                "event_type": "CONTENT_MOVED",
                "region": "main_middle",
                "text": (
                    "급식실 줄은 금방 지나가지만 벤치 네 명은 10분 내내 햇볕에 있었다. "
                    "잠깐 스쳐 가는 불편보다 피할 곳 없이 버티는 어려움이 더 크다."
                ),
                "rationale": "급식실 양보 문장을 앞으로 옮겨 대조 접속 구조로 재조직",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "급식실 줄은 금방 지나가지만 벤치 네 명은 10분 내내 햇볕에 있었다. "
                    "잠깐 스쳐 가는 불편보다 피할 곳 없이 버티는 어려움이 더 크다. "
                    "오래 노출된 사람부터 돕는 게 공평하다."
                ),
                "rationale": "03번과 대비되는 '노출 시급성 기반 공평함' 기준 문장 완성",
            },
        ],
        "focus": "조직 · 견주기",
        "triage": "writing",
        "stage": "after_peer",
        "peer_note": "03번과 '공평하다' 앞에 각자의 기준('기회를 나누는 것' ↔ '오래 노출된 사람부터')을 넣어 비교 읽기 진행",
    },
    {
        "code": "15번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "쉬는 시간마다 학생들이 모여드니까 거기에 먼저 설치해야 한다.",
                "rationale": "장소 명사 없이 지시어('거기')로 초안 작성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "쉬는 시간마다 더위를 피해 학생들이 모여든다. "
                    "거기에 먼저 설치해야 한다."
                ),
                "rationale": "앞 문장을 나누었으나 구체적인 대상 장소는 여전히 생략",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "쉬는 시간마다 더위를 피해 학생들이 한곳으로 모여든다. "
                    "햇볕이 가장 강하게 내리쬐는 시간이라 불편을 겪는 친구들이 많다. "
                    "그러니까 학생회는 거기에 그늘막을 먼저 설치해야 한다."
                ),
                "rationale": "불편 이유 문장을 보탰지만 마지막 문장의 '거기'가 가리키는 장소는 특정되지 않음",
            },
        ],
        "focus": "표현 · 뜻과 대상",
        "triage": "recheck",
        "stage": "recheck",
        "interview_prompt": "'거기' 자리에 급식실 앞과 벤치 중 어느 곳을 넣어야 독자가 헷갈리지 않을까?",
        "reader_perception": "세 문장으로 분량은 갖췄으나 핵심 지시어('거기')가 가리키는 장소가 본문 어디에도 드러나지 않아 제안 위치를 알 수 없습니다.",
    },
    {
        "code": "16번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "나는 급식실 앞이 먼저라고 생각한다.",
                "rationale": "선택 결론만 적은 첫 문장",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "나는 급식실 앞이 먼저라고 생각한다. "
                    "매일 점심마다 많은 학생이 줄을 서기 때문이다."
                ),
                "rationale": "이용 빈도와 인원 근거 추가",
            },
            {
                "event_type": "CONTENT_MOVED",
                "region": "main_bottom",
                "text": (
                    "벤치에 오래 앉아 있는 불편함도 있지만 매일 전교생이 줄을 서는 급식실 입구부터 차양을 두면 더 많은 학생이 혜택을 본다. "
                    "쉬는 시간 열두 명뿐 아니라 점심시간 대기 줄까지 생각하면 활용도가 훨씬 높다. "
                    "따라서 이용 인원이 많은 급식실 입구를 1순위로 제안한다."
                ),
                "rationale": "짝의 반대 근거(벤치 체류 시간)를 첫 문장 양보절로 수용하며 설득 구조 완성",
            },
        ],
        "focus": "조직 · 견주기",
        "triage": "writing",
        "stage": "after_peer",
        "peer_note": "반대 장소를 고른 짝의 근거(벤치 체류 불편)를 앞 문장에 인정하여 설득력을 높임",
    },
    {
        "code": "17번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "margin_memo_left",
                "text": "12명 줄 길이 ≠ 그늘막 1개 크기? 확인 필요",
                "rationale": "여백에 관찰 수치와 실제 설치 면적의 차이 질문 메모",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_top",
                "text": "급식실 앞에 열두 명이 서 있었다.",
                "rationale": "관찰 사실 문장 먼저 제시",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_middle",
                "text": (
                    "급식실 앞에 열두 명이 서 있었지만 그늘막 하나에 열두 명이 다 들어갈지는 설치 넓이를 확인해야 한다."
                ),
                "rationale": "관찰 사실과 추가 확인 조건을 구분하는 대조·유보 문장 작성",
            },
            {
                "event_type": "CONTENT_ADDED",
                "region": "main_bottom",
                "text": (
                    "급식실 앞에 열두 명이 서 있었지만 그늘막 하나에 열두 명이 다 들어갈지는 설치 넓이를 확인해야 한다. "
                    "줄이 계단 쪽으로 길게 이어지므로 차양 한 칸이 가리는 실제 길이를 먼저 재어 보아야 한다. "
                    "학생회가 대기 줄 표시선 길이를 측정한 뒤 급식실 앞 설치 규격을 정하기를 제안한다."
                ),
                "rationale": "구체적 사전 측정 방법까지 포함해 학생회 실행안 제시",
            },
        ],
        "focus": "내용 · 근거 범위",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "18번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "벤치 그늘막은 운동장 벤치를 가리킨다.",
                "rationale": "설치 대상 위치 기본 언급",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": "내가 제안하는 위치는 운동장 동쪽 나무 옆 벤치다.",
                "rationale": "운동장 내 여러 벤치 중 방위와 주변 지형물 추가",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "내가 제안하는 설치 위치는 운동장 조회대 옆 나무 그늘이 닿지 않는 네 칸짜리 벤치 위다. "
                    "서쪽 벤치는 플라타너스 그늘이 드리우지만 조회대 옆 네 칸 벤치는 낮 내내 햇볕에 노출된다. "
                    "정확한 위치를 특정해 설치해야 예산 낭비 없이 네 명의 쉼터를 만들 수 있다."
                ),
                "rationale": "나무 그늘 유무까지 비교해 학생회가 즉시 시공 위치를 알 수 있도록 구체화",
            },
        ],
        "focus": "표현 · 뜻과 대상",
        "triage": "writing",
        "stage": "before_help",
    },
    {
        "code": "19번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "애들이 거기서 기다릴 때 덥다고 했다.",
                "rationale": "구어체 어휘('애들', '거기서')로 초안 작성",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": "점심시간 급식실 입구에서 기다리는 학생들이 덥다고 했다.",
                "rationale": "AI 발문 확인 후 '거기서'와 '애들'을 공식 제안문 표현과 정확한 장소명으로 수정",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "점심시간 급식실 입구 계단 앞에서 대기하는 학생들이 직사광선을 피할 수 있도록 차양 설치를 제안한다. "
                    "짧은 3분이라도 열두 명이 다닥다닥 줄을 서면 체감 온도가 빠르게 올라간다. "
                    "입구 계단 위쪽에 차양을 달면 대기 줄의 첫 구간을 효과적으로 가릴 수 있다."
                ),
                "rationale": "장소·대상·기대효과가 명확히 드러나는 공식 제안문 문체로 완성",
            },
        ],
        "focus": "표현 · 뜻과 대상",
        "triage": "writing",
        "stage": "after_ai",
        "ai_q": "'거기서'를 학생회 회의록에 적는다면 정확한 장소 이름을 무엇이라고 쓰면 좋을까?",
    },
    {
        "code": "20번",
        "steps": [
            {
                "event_type": "WRITING_STARTED",
                "region": "main_top",
                "text": "그것을 설치하면 쉬는 시간이 좋아진다.",
                "rationale": "대명사('그것')와 모호한 서술어('좋아진다')로 초안 시작",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_middle",
                "text": "그늘막을 벤치에 설치하면 쉬는 시간에 편하게 쉴 수 있다.",
                "rationale": "짝 조언 후 시설 이름과 장소 명사를 먼저 복원",
            },
            {
                "event_type": "CONTENT_MODIFIED",
                "region": "main_bottom",
                "text": (
                    "접이식 그늘막을 운동장 벤치 위에 설치하면 체육 수업 뒤 쉬는 학생들이 햇볕을 피해 호흡을 정돈할 수 있다. "
                    "10분 동안 머무는 네 명의 학생이 뜨거워진 의자 대신 서늘한 그늘에 앉을 수 있게 된다. "
                    "날씨에 따라 접고 펼 수 있는 접이식 그늘막 설치를 학생회에 건의한다."
                ),
                "rationale": "'좋아진다'를 구체적 신체 회복 장면과 시설 형태로 발전시켜 완결",
            },
        ],
        "focus": "표현 · 뜻과 대상",
        "triage": "writing",
        "stage": "after_peer",
        "peer_note": "짝이 '그것'과 '좋아진다'를 구체적인 시설 이름과 달라지는 장면으로 바꿔 보자고 조언함",
    },
]

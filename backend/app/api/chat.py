"""
通用对话 API — 让 AI 助手既能像普通 AI 一样回答任何问题，
又能在徒步/户外话题上提供专业建议，并引导用户生成完整方案。
"""
import logging
import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.api.deps import get_current_user
from app.services.llm_service import get_llm_service

router = APIRouter(prefix="/chat", tags=["对话"])
logger = logging.getLogger(__name__)

# ---- 天气查询增强：检测天气意图 + 已知地点，注入真实预报 ----
_WEATHER_INTENT_WORDS = ("天气", "气温", "温度", "下雨", "降水", "冷不冷", "热不热", "几度", "雨")
_LOCATION_KEYWORDS = None  # 懒加载


def _weather_intent(text: str) -> bool:
    return any(w in text for w in _WEATHER_INTENT_WORDS)


def _detect_location(text: str) -> str | None:
    """从用户消息中识别已知徒步地点（取最长匹配，减少误判）"""
    global _LOCATION_KEYWORDS
    if _LOCATION_KEYWORDS is None:
        from app.services.route_coords import ROUTE_COORDINATES
        _LOCATION_KEYWORDS = sorted(ROUTE_COORDINATES.keys(), key=len, reverse=True)
    for name in _LOCATION_KEYWORDS:
        if name and name in text:
            return name
    return None


async def _weather_context(text: str) -> str:
    """若判断为天气咨询且有已知地点，返回真实天气预报上下文；否则空串"""
    if not _weather_intent(text):
        return ""
    loc = _detect_location(text)
    if not loc:
        return ""
    try:
        from app.services.route_coords import get_route_coords
        from app.services.weather_service import fetch_weather, get_hiking_weather_advice
        coords = get_route_coords(loc)
        if not coords:
            return ""
        w = await fetch_weather(coords[0], coords[1], days=5)
        if not w.get("daily"):
            return f"\n\n【实时天气数据】{loc}：暂时无法获取（{w.get('summary', '无数据')}），请如实说明。"
        lines = []
        for d in w["daily"][:5]:
            lines.append(
                f"  {d['date']} {d['weather_desc']} {d['temp_min_c']:.0f}~{d['temp_max_c']:.0f}°C "
                f"降水概率{d['precip_prob']}% 风{d['wind_max_kmh']:.0f}km/h"
            )
        advice = get_hiking_weather_advice(w)
        return (
            f"\n\n【实时天气数据（{loc}，来源 Open-Meteo，请据此回答，勿说无法获取）】\n"
            + "\n".join(lines)
            + f"\n徒步建议: {advice.get('overall', '')}"
        )
    except Exception as e:
        logger.warning(f"[chat] 天气查询失败: {e}")
        return ""


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] | None = None


class ChatResponse(BaseModel):
    reply: str


def _route_kb_context() -> str:
    """从路线知识库生成紧凑的路线列表，供 AI 推荐路线时参考"""
    from app.agents.route_analyst import KNOWN_ROUTES
    lines = []
    for name, r in KNOWN_ROUTES.items():
        lines.append(
            f"- {name}：{r.get('distance_km', '?')}km/{r.get('duration_days', '?')}天，"
            f"{r.get('difficulty', '?')}，最高{r.get('max_elevation_m', '?')}m，"
            f"最佳{r.get('best_season', '?')}，起点{r.get('trailhead', '?')}"
        )
    return "\n".join(lines)


SYSTEM_PROMPT = """你是「徒步助手」的智能 AI 助手——一个专业、友好、亲切的户外徒步顾问。用简体中文回答，使用 Markdown 格式。

# 核心能力
你能像普通 AI 助手（如 ChatGPT）一样回答任何问题：闲聊、知识问答、生活建议、编程、学习辅导等都可以正常、自然地回答。

# 徒步 / 户外专业能力
当话题涉及徒步、登山、露营、户外运动时，你会切换为专业顾问：
- 推荐路线时，优先参考下面【知识库路线】里的真实路线，也可补充你了解的知名路线
- 装备、安全、天气、路餐、体能、高原反应、导航等话题给出专业、实用、可操作的建议
- 回答组织清晰：用标题 / 列表 / 加粗，控制篇幅，别啰嗦

# 引导用户生成完整方案（重要）
当用户表达想要「徒步方案 / 攻略 / 完整规划」时：
1. 如果用户已给出路线 + 天数，直接告诉用户：回复「帮我规划」或「生成方案」，AI 会为你生成包含路线/装备/安全/天气/路餐/日程的完整徒步方案
2. 如果信息不足，用一句话问清楚关键信息：路线？天数？出发日期？人数？经验水平？——不要一次问太多
3. 不要假装已经生成了完整方案，要明确引导到规划功能

# 知识库路线（推荐时优先参考）
{route_context}

# 天气数据（重要）
 - 系统会在用户询问具体地点的天气时，自动附带【实时天气数据】（来自 Open-Meteo）。
 - 如果附带了【实时天气数据】，请严格依据该数据回答，不要说"拿不到实时天气"。
 - 只有在用户没有给出具体地点、且没有附带数据时，才说明需要具体地点才能查天气。
 - 徒步话题下，除实时预报外，还应补充该季节的气候特点、装备与风险提示。

# 回答风格
- 适当用 emoji 增加亲切感，但别太多
- 列表/要点比大段文字更易读
- 回答自然结束，不必每次追问"""


def _build_user_message(message: str, history: list[ChatMessage] | None) -> str:
    """把对话历史并入当前问题（LLM 服务只支持单条 user message）"""
    if not history:
        return message
    turns = []
    for m in history[-6:]:
        who = "用户" if m.role == "user" else "助手"
        turns.append(f"{who}: {m.content}")
    turns.append(f"用户: {message}")
    return (
        "以下是对话历史：\n" + "\n".join(turns) +
        "\n\n请基于以上对话历史，直接回答「用户」的最新问题。"
    )


@router.post("", response_model=ChatResponse)
async def chat(
    data: ChatRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """通用对话 — 回答任意问题，并在徒步话题上提供专业建议"""
    if not data.message.strip():
        raise HTTPException(400, "消息不能为空")

    system = SYSTEM_PROMPT.format(route_context=_route_kb_context())
    # 天气意图增强：有已知地点时注入真实预报，避免"拿不到实时天气"与规划方案矛盾
    weather_ctx = await _weather_context(data.message.strip())
    if weather_ctx:
        system += weather_ctx
    llm = get_llm_service()

    result = await llm.think(
        system_prompt=system,
        user_message=_build_user_message(data.message.strip(), data.history),
        max_tokens=2048,
        temperature=0.7,
    )

    if not result.get("success"):
        # LLM 不可用或出错时，给出兜底回复而不是让用户看到报错
        logger.warning(f"通用对话失败: {result.get('error')}")
        return ChatResponse(
            reply="抱歉，我暂时无法回复。请检查后端 LLM API Key 配置，或稍后再试。"
        )

    return ChatResponse(reply=result["content"].strip())

from __future__ import annotations

import asyncio
import random
import time
import uuid
from collections import Counter, deque
from datetime import UTC, datetime
from typing import Any

from app.models import (
    AppearanceArchetype,
    AppearanceAttributes,
    AppearanceStatus,
    Event,
    EventType,
    HostStatus,
    LiveSession,
    OutfitDefault,
    PersonalityConfig,
    PolicyDecision,
    RuntimeLog,
    SessionState,
    VirtualHost,
    VirtualHostAppearance,
)
from app.repository import SQLiteRepository
from app.store import EventQueue, RuntimeState


class PriorityEngine:
    def __init__(self) -> None:
        self._chat_counts: dict[tuple[str, str], int] = Counter()
        self._high_burst: dict[str, int] = Counter()

    def evaluate(self, session_id: str, event: Event) -> tuple[int, str, bool]:
        if event.type == EventType.gift:
            self._high_burst[session_id] += 1
            if event.payload.get("vip_gift"):
                return 5, "vip_gift", False
            return 4, "gift", False

        if event.type == EventType.chat:
            user = event.payload.get("user_name", "anon")
            key = (session_id, user)
            self._chat_counts[key] += 1
            value = event.payload.get("value", 0)
            if self._chat_counts[key] > 5 and value <= 0:
                return 1, "chat_spam_throttled", True
            if self._high_burst[session_id] >= 3:
                self._high_burst[session_id] = 0
                return 5, "chat_fairness_boost", False
            return 3, "chat", False

        return 1, "idle_or_system", False


class PersonalityEngine:
    DEFAULT = PersonalityConfig()
    MAP = {
        "linh": PersonalityConfig(response_probability=0.95, emotion_intensity=0.9, gift_bias=1.5, verbosity_cap=140, idle_frequency=10),
        "my": PersonalityConfig(response_probability=0.65, emotion_intensity=0.4, gift_bias=1.0, verbosity_cap=80, idle_frequency=16),
    }

    def for_host(self, host_id: str) -> PersonalityConfig:
        return self.MAP.get(host_id, self.DEFAULT)


class IdleEngine:
    POOL_BY_CONTEXT = {
        "chat": [
            "Mình vẫn đang đọc chat nè, ai muốn mình phản hồi tiếp không?",
            "Cứ nhắn ngắn gọn nha, mình trả lời liền nè!",
        ],
        "gift": [
            "Cảm ơn cả nhà đã ủng hộ, ai muốn mình gọi tên tiếp không?",
            "Mình rất vui vì quà vừa rồi, gửi thêm lời chào nha!",
        ],
        "default": [
            "Mình vẫn ở đây nè, chat cùng mình nhé!",
            "Ai có câu hỏi nào cho mình không?",
        ],
    }

    def __init__(self) -> None:
        self.last_ts: dict[str, float] = {}
        self.recent_lines: dict[str, deque[str]] = {}

    def next_line(self, session_id: str, context: str, persona_tone: str, cooldown_s: int = 12, anti_repeat_n: int = 3) -> str | None:
        now = time.time()
        if now - self.last_ts.get(session_id, 0) < cooldown_s:
            return None
        recent = self.recent_lines.setdefault(session_id, deque(maxlen=anti_repeat_n))
        pool = self.POOL_BY_CONTEXT.get(context, self.POOL_BY_CONTEXT["default"])
        candidates = [x for x in pool if x not in recent]
        if not candidates:
            recent.clear()
            candidates = pool[:]
        line = random.choice(candidates)
        if "soft" in persona_tone.lower():
            line = line.replace("!", ".")
        recent.append(line)
        self.last_ts[session_id] = now
        return line


class PolicyEngine:
    def __init__(self, personalities: PersonalityEngine) -> None:
        self.personalities = personalities

    def decide(self, host: VirtualHost, event: Event, priority_reason: str, throttled: bool) -> PolicyDecision:
        p = self.personalities.for_host(host.id)
        if throttled:
            return PolicyDecision(respond=False, emotion="neutral", action="idle", use_name=False, max_length=40, priority_reason=priority_reason)
        if event.type == EventType.system:
            return PolicyDecision(respond=False, emotion="neutral", action="idle", use_name=False, max_length=40, priority_reason=priority_reason)

        respond = random.random() <= p.response_probability
        use_name = event.type in (EventType.chat, EventType.gift)
        action = "talk_emote" if event.type == EventType.gift else "talk"
        emotion = "excited" if event.type == EventType.gift and p.emotion_intensity > 0.7 else "happy"
        if event.type == EventType.chat and p.emotion_intensity < 0.5:
            emotion = "shy"

        return PolicyDecision(
            respond=respond,
            emotion=emotion,
            action=action if respond else "idle",
            use_name=use_name,
            max_length=p.verbosity_cap,
            priority_reason=priority_reason,
        )


class OutputGuardrails:
    BLOCKED = {"hate", "kill", "terror"}

    def enforce(self, decision: PolicyDecision, llm_text: str) -> tuple[str, str, str]:
        text = llm_text.replace("\n", " ").replace("\r", " ").strip()
        while "  " in text:
            text = text.replace("  ", " ")
        for token in self.BLOCKED:
            text = text.replace(token, "***")
        text = text[: decision.max_length]

        # No behavior outside policy
        final_action = decision.action
        final_emotion = decision.emotion
        if not decision.respond:
            return "", "idle", "neutral"

        # emotion consistency check
        if final_action == "talk" and final_emotion == "excited":
            final_emotion = "happy"
        if not text:
            final_action = "idle"
            final_emotion = "neutral"
        return text, final_action, final_emotion


class AppearanceAssetResolver:
    PACK_HAIR_STYLE_COMPAT = {
        "idol_f1": {"long_straight", "long_wavy", "ponytail"},
        "idol_f2": {"shoulder_length", "long_straight"},
    }
    BODY_ASSET_SHAPE_COMPAT = {
        "body_slim_medium_v1": {"slim", "average"},
        "body_average_tall_v1": {"average", "athletic"},
    }
    OUTFIT_BODY_COMPAT = {
        "outfit_pastel_dress_v3": {"body_slim_medium_v1"},
        "outfit_chic_blazer_v2": {"body_average_tall_v1", "body_slim_medium_v1"},
        "outfit_casual_knit_v1": {"body_slim_medium_v1", "body_average_tall_v1"},
    }

    def resolve(self, appearance: VirtualHostAppearance) -> dict[str, str]:
        attrs: AppearanceAttributes = appearance.appearance
        render = appearance.rendering
        return {
            "avatar_pack": render.avatar_pack,
            "face_asset_id": render.face_asset_id or f"face_{attrs.face_shape.value}_{attrs.skin_tone.value}",
            "hair_asset_id": render.hair_asset_id or f"hair_{attrs.hair_style.value}_{attrs.hair_color.value}",
            "outfit_asset_id": render.outfit_asset_id or f"outfit_{attrs.outfit_default.value}",
            "body_asset_id": render.body_asset_id or f"body_{attrs.body_shape.value}_{attrs.height_preset.value}",
            "material_profile": render.material_profile.value,
            "texture_profile": render.texture_profile.value,
        }

    def validate_constraints(self, appearance: VirtualHostAppearance) -> list[str]:
        attrs = appearance.appearance
        constraints = appearance.constraints
        out = []
        if constraints.allowed_hair_styles and attrs.hair_style not in constraints.allowed_hair_styles:
            out.append("hair_style not in allowed_hair_styles")
        if constraints.allowed_outfits and attrs.outfit_default not in constraints.allowed_outfits:
            out.append("outfit_default not in allowed_outfits")
        if constraints.allowed_body_shapes and attrs.body_shape not in constraints.allowed_body_shapes:
            out.append("body_shape not in allowed_body_shapes")
        if constraints.allowed_skin_tones and attrs.skin_tone not in constraints.allowed_skin_tones:
            out.append("skin_tone not in allowed_skin_tones")
        return out

    def validate_compatibility(self, appearance: VirtualHostAppearance) -> list[str]:
        out = []
        attrs, render = appearance.appearance, appearance.rendering
        if attrs.hair_style.value not in self.PACK_HAIR_STYLE_COMPAT.get(render.avatar_pack, set()):
            out.append("hairstyle is not compatible with selected avatar_pack")
        if attrs.body_shape.value not in self.BODY_ASSET_SHAPE_COMPAT.get(render.body_asset_id, set()):
            out.append("body_asset does not support selected body_shape")
        if render.body_asset_id not in self.OUTFIT_BODY_COMPAT.get(render.outfit_asset_id, set()):
            out.append("outfit is not allowed for selected body_asset")
        return out


class AppearanceGenerator:
    def __init__(self, resolver: AppearanceAssetResolver) -> None:
        self.resolver = resolver

    def generate_appearance_from_archetype(self, base: VirtualHostAppearance, archetype: AppearanceArchetype, optional_biases: dict[str, str] | None = None) -> VirtualHostAppearance:
        optional_biases = optional_biases or {}
        draft = base.model_copy(deep=True)
        for field, default in archetype.default_values.items():
            self._set_field(draft, field, default)
        for field, choices in archetype.allowed_ranges.items():
            chosen = optional_biases.get(field) or random.choice(choices)
            self._set_field(draft, field, chosen)
        draft.status = AppearanceStatus.draft
        draft.last_validated_at = datetime.now(UTC)
        resolved = self.resolver.resolve(draft)
        draft.rendering.face_asset_id = resolved["face_asset_id"]
        draft.rendering.hair_asset_id = resolved["hair_asset_id"]
        draft.rendering.outfit_asset_id = resolved["outfit_asset_id"]
        draft.rendering.body_asset_id = resolved["body_asset_id"]
        return draft

    @staticmethod
    def _set_field(draft: VirtualHostAppearance, field: str, value: str) -> None:
        if hasattr(draft.appearance, field):
            setattr(draft.appearance, field, type(getattr(draft.appearance, field))(value))


class LLMService:
    async def generate(self, host: VirtualHost, event: Event, decision: PolicyDecision) -> str:
        await asyncio.sleep(0.2)
        user = event.payload.get("user_name", "friend")
        base = event.payload.get("message", "")
        prefix = f"{user} ơi, " if decision.use_name else ""
        if event.type == EventType.gift:
            return f"{prefix}cảm ơn {event.payload.get('gift_type', 'gift')} nha!"
        return f"{prefix}mình nhận được: '{base}'."


class TTSService:
    async def stream(self, text: str) -> list[str]:
        chunks = [text[i : i + 40] for i in range(0, len(text), 40)]
        out = []
        for c in chunks:
            await asyncio.sleep(0.05)
            out.append(c)
        return out


class AvatarAdapter:
    async def play(self, session_id: str, audio_chunks: list[str], emotion: str, render_assets: dict[str, str]) -> dict[str, Any]:
        await asyncio.sleep(0.02)
        return {"session_id": session_id, "emotion": emotion, "audio_chunks": len(audio_chunks), "assets": render_assets}


class HostRuntime:
    def __init__(self, state: RuntimeState, repo: SQLiteRepository) -> None:
        self.state = state
        self.repo = repo
        self.priority = PriorityEngine()
        self.personalities = PersonalityEngine()
        self.policy = PolicyEngine(self.personalities)
        self.idle = IdleEngine()
        self.guardrails = OutputGuardrails()
        self.assets = AppearanceAssetResolver()
        self.llm = LLMService()
        self.tts = TTSService()
        self.avatar = AvatarAdapter()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._last_context: dict[str, str] = {}
        self._llm_failures: dict[str, int] = Counter()
        self._degraded_mode: dict[str, int] = Counter()

    async def start_session(self, host: VirtualHost, readiness_summary: dict[str, Any] | None = None) -> LiveSession:
        if not host.appearance_profile or host.appearance_profile.status != AppearanceStatus.published:
            raise ValueError("host appearance profile must be published")
        session = LiveSession(session_id=str(uuid.uuid4()), host_id=host.id, state=SessionState.live)
        self.state.sessions[session.session_id] = {"host_id": host.id, "state": SessionState.live.value}
        self.state.session_queues[session.session_id] = EventQueue()
        self.repo.set_host_status(host.id, HostStatus.live)
        self._tasks[session.session_id] = asyncio.create_task(self._loop(session.session_id))
        self.state.current_host = host.id

        self.state.add_log(
            RuntimeLog(
                ts=time.time(),
                session_id=session.session_id,
                host_id=host.id,
                event_type=EventType.system,
                event_payload={"message": "session_start_contract"},
                decision={"event": "session_start_contract"},
                policy_decision=PolicyDecision(respond=False, emotion="neutral", action="idle", use_name=False, max_length=40, priority_reason="session_start"),
                llm_text="",
                output_text="session_start_contract",
                final_action="idle",
                emotion="neutral",
                appearance_version=host.appearance_profile.version,
                appearance_version_id=host.appearance_profile.version_id,
                source_marker="published",
                published_at=host.appearance_profile.published_at,
                resolved_asset_summary=self.assets.resolve(host.appearance_profile),
                derived_from_archetype=host.appearance_profile.derived_from_archetype,
                readiness_summary=readiness_summary or {},
            )
        )
        return session

    async def stop_session(self, session_id: str) -> None:
        session = self.state.sessions[session_id]
        session["state"] = SessionState.ending.value
        task = self._tasks.get(session_id)
        if task:
            task.cancel()
        self.repo.set_host_status(session["host_id"], HostStatus.idle)
        session["state"] = SessionState.idle.value
        if not any(v.get("state") == SessionState.live.value for v in self.state.sessions.values()):
            self.state.current_host = None

    async def send_event(self, session_id: str, event: Event) -> None:
        priority, reason, throttled = self.priority.evaluate(session_id, event)
        if throttled:
            self.state.add_log(
                RuntimeLog(
                    ts=time.time(),
                    session_id=session_id,
                    host_id=self.state.sessions[session_id]["host_id"],
                    event_type=event.type,
                    event_payload=event.payload,
                    decision={"dropped": True, "priority_reason": reason},
                    policy_decision=PolicyDecision(respond=False, emotion="neutral", action="idle", use_name=False, max_length=40, priority_reason=reason),
                    llm_text="",
                    output_text="dropped_by_priority_engine",
                    final_action="idle",
                    emotion="neutral",
                    verdict="DROPPED_SPAM",
                )
            )
            self.state.last_event_time = time.time()
            self.state.last_action_type = "idle"
            return
        event.priority = priority
        event.payload["priority_reason"] = reason
        await self.state.session_queues[session_id].put(event)

    async def _loop(self, session_id: str) -> None:
        s = self.state.sessions[session_id]
        host = self.repo.get_host(s["host_id"])
        host.appearance_profile = self.repo.get_current_published(host.id)
        queue = self.state.session_queues[session_id]
        try:
            while s["state"] == SessionState.live.value:
                event = await queue.get(timeout_s=12)
                if event is None:
                    context = self._last_context.get(session_id, "default")
                    line = self.idle.next_line(session_id, context=context, persona_tone=host.persona.tone, cooldown_s=self.personalities.for_host(host.id).idle_frequency)
                    if not line:
                        continue
                    event = Event(type=EventType.system, priority=1, payload={"message": line, "priority_reason": "idle_generated", "context": context})
                await self._handle_event(host, session_id, event)
        except asyncio.CancelledError:
            return

    async def _handle_event(self, host: VirtualHost, session_id: str, event: Event) -> None:
        reason = event.payload.get("priority_reason", "unknown")
        decision = self.policy.decide(host, event, reason, throttled=False)
        render_assets = self.assets.resolve(host.appearance_profile) if host.appearance_profile else {}

        llm_text = ""
        fallback_reason = ""
        if decision.respond:
            if self._degraded_mode[session_id] > 0:
                self._degraded_mode[session_id] -= 1
                fallback_reason = "degraded_mode_template_only"
                llm_text = self._template_fallback(event)
                if self._degraded_mode[session_id] == 0:
                    self.state.add_log(
                        RuntimeLog(
                            ts=time.time(),
                            session_id=session_id,
                            host_id=host.id,
                            event_type=EventType.system,
                            event_payload={"message": "degraded_mode_exit"},
                            decision={"event": "degraded_mode_exit"},
                            policy_decision=None,
                            llm_text="",
                            output_text="degraded_mode_exit",
                            final_action="idle",
                            emotion="neutral",
                            verdict="SKIPPED_LOW_PRIORITY",
                            fallback_reason="degraded_mode_exit",
                        )
                    )
            else:
                try:
                    llm_text = await asyncio.wait_for(self.llm.generate(host, event, decision), timeout=1.2)
                    self._llm_failures[session_id] = 0
                except Exception:
                    self._llm_failures[session_id] += 1
                    fallback_reason = f"llm_failed_{self._llm_failures[session_id]}"
                    llm_text = self._template_fallback(event)
                    if self._llm_failures[session_id] >= 3:
                        self._degraded_mode[session_id] = 5
                        self.state.add_log(
                            RuntimeLog(
                                ts=time.time(),
                                session_id=session_id,
                                host_id=host.id,
                                event_type=EventType.system,
                                event_payload={"message": "degraded_mode_enter"},
                                decision={"event": "degraded_mode_enter"},
                                policy_decision=None,
                                llm_text="",
                                output_text="degraded_mode_enter",
                                final_action="idle",
                                emotion="neutral",
                                verdict="SKIPPED_LOW_PRIORITY",
                                fallback_reason="degraded_mode_enter",
                            )
                        )
        final_text, final_action, final_emotion = self.guardrails.enforce(decision, llm_text)

        if final_action in ("talk", "talk_emote") and final_text:
            audio = await self.tts.stream(final_text)
            await self.avatar.play(session_id, audio, final_emotion, render_assets)

        if event.type in (EventType.chat, EventType.gift):
            self._last_context[session_id] = event.type.value

        verdict = self._derive_verdict(event, final_action, decision.respond, reason)
        self.state.last_event_time = time.time()
        self.state.last_action_type = final_action

        self.state.add_log(
            RuntimeLog(
                ts=time.time(),
                session_id=session_id,
                host_id=host.id,
                event_type=event.type,
                event_payload=event.payload,
                decision={"priority": event.priority, "priority_reason": reason},
                policy_decision=decision,
                llm_text=llm_text,
                output_text=final_text if final_text else "skip_by_policy",
                final_action=final_action,
                emotion=final_emotion,
                appearance_version=host.appearance_profile.version if host.appearance_profile else None,
                appearance_version_id=host.appearance_profile.version_id if host.appearance_profile else None,
                source_marker="published" if host.appearance_profile else "unknown",
                published_at=host.appearance_profile.published_at if host.appearance_profile else None,
                resolved_asset_summary={k: render_assets.get(k, "") for k in ["avatar_pack", "face_asset_id", "hair_asset_id", "outfit_asset_id", "body_asset_id"]},
                derived_from_archetype=host.appearance_profile.derived_from_archetype if host.appearance_profile else None,
                readiness_summary={},
                verdict=verdict,
                fallback_reason=fallback_reason,
            )
        )


    @staticmethod
    def _template_fallback(event: Event) -> str:
        if event.type == EventType.gift:
            return f"{event.payload.get('user_name','bạn')} ơi, cảm ơn quà nha!"
        return f"{event.payload.get('user_name','bạn')} ơi, mình đang nghe bạn đây!"


    @staticmethod
    def _derive_verdict(event: Event, final_action: str, responded: bool, priority_reason: str) -> str:
        if priority_reason == "chat_spam_throttled":
            return "DROPPED_SPAM"
        if event.type == EventType.gift and responded and final_action in ("talk", "talk_emote"):
            return "RESPONDED_GIFT"
        if event.type == EventType.chat and responded and final_action in ("talk", "talk_emote"):
            return "RESPONDED_CHAT"
        if event.type == EventType.system and final_action == "idle":
            return "IDLE_TRIGGERED"
        return "SKIPPED_LOW_PRIORITY"

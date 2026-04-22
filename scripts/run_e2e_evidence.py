from __future__ import annotations

import asyncio
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models import (
    AccessoryItem,
    AppearanceAttributes,
    AppearanceConstraints,
    AppearanceIdentity,
    AppearanceStatus,
    BehaviorProfile,
    BodyShape,
    Event,
    EventType,
    EyeColor,
    EyebrowStyle,
    FaceShape,
    HairColor,
    HairStyle,
    HeightPreset,
    LipStyle,
    MaterialProfile,
    NoseShape,
    OutfitDefault,
    PersonaProfile,
    RenderingConfig,
    SkinTone,
    StyleArchetype,
    TextureProfile,
    VirtualHost,
    VirtualHostAppearance,
)
from app.repository import SQLiteRepository
from app.services import HostRuntime
from app.store import RuntimeState


def _json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


async def main() -> None:
    random.seed(7)
    db_path = "data/evidence_runtime.db"
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    repo = SQLiteRepository(db_path)
    state = RuntimeState()
    runtime = HostRuntime(state, repo)

    appearance = VirtualHostAppearance(
        identity=AppearanceIdentity(display_name="Linh", slug="linh"),
        appearance=AppearanceAttributes(
            eye_color=EyeColor.dark_brown,
            hair_color=HairColor.dark_brown,
            skin_tone=SkinTone.light_medium,
            hair_style=HairStyle.long_straight,
            face_shape=FaceShape.oval,
            nose_shape=NoseShape.soft_rounded,
            lip_style=LipStyle.soft_full,
            eyebrow_style=EyebrowStyle.natural_arch,
            body_shape=BodyShape.average,
            height_preset=HeightPreset.medium,
            style_archetype=StyleArchetype.elegant,
            outfit_default=OutfitDefault.pastel_dress,
            accessory_set=[AccessoryItem.ribbon],
        ),
        rendering=RenderingConfig(
            avatar_pack="idol_f1",
            face_asset_id="face_oval_light_medium",
            hair_asset_id="hair_long_straight_dark_brown",
            outfit_asset_id="outfit_pastel_dress_v3",
            body_asset_id="body_slim_medium_v1",
            material_profile=MaterialProfile.stylized_soft,
            texture_profile=TextureProfile.smooth,
        ),
        constraints=AppearanceConstraints(
            allowed_hair_styles=[HairStyle.long_straight, HairStyle.long_wavy],
            allowed_outfits=[OutfitDefault.pastel_dress, OutfitDefault.chic_blazer],
            allowed_body_shapes=[BodyShape.slim, BodyShape.average],
            allowed_skin_tones=[SkinTone.light, SkinTone.light_medium],
        ),
        status=AppearanceStatus.draft,
        version=1,
        published_at=None,
        last_validated_at=datetime.now(UTC),
    )

    host = VirtualHost(
        id="linh",
        name="Linh",
        voice_id="vi_f01",
        persona=PersonaProfile(style="friendly", tone="soft", topics=["chat", "music"]),
        behavior=BehaviorProfile(energy="mid", response_speed="fast", reaction_intensity="high"),
    )
    repo.upsert_host(host)
    saved_draft = repo.save_draft(host.id, appearance)
    repo.publish_draft(host.id, saved_draft)
    host.appearance_profile = repo.get_current_published(host.id)

    session = await runtime.start_session(host, readiness_summary={"publish_ready": True})

    await runtime.send_event(
        session.session_id,
        Event(type=EventType.chat, priority=3, payload={"user_name": "alice", "message": "hello host"}),
    )
    await runtime.send_event(
        session.session_id,
        Event(type=EventType.gift, priority=4, payload={"user_name": "bob", "gift_type": "rose", "value": 10}),
    )

    await asyncio.sleep(1.6)
    await asyncio.sleep(12.4)
    await runtime.stop_session(session.session_id)

    traces = [
        {
            "event": item.event_type.value,
            "decision": item.decision,
            "llm_text": item.llm_text,
            "final_action": item.final_action,
            "verdict": item.verdict,
            "output_text": item.output_text,
        }
        for item in state.recent_logs(limit=20)
    ]

    session_start = next((t for t in traces if t["output_text"] == "session_start_contract"), None)
    runtime_status = state.status_snapshot()

    artifact = {
        "session_id": session.session_id,
        "session_start_contract": session_start,
        "runtime_status": runtime_status,
        "decision_traces": traces,
    }

    sections = [
        "=== SESSION_START_CONTRACT ===",
        _json(session_start),
        "=== GET /runtime/status ===",
        _json(runtime_status),
        "=== DECISION_TRACES ===",
        _json(traces),
    ]

    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/e2e_evidence.json").write_text(_json(artifact))
    Path("artifacts/runtime_status.sample.json").write_text(_json(runtime_status))
    Path("artifacts/decision_traces.sample.json").write_text(_json(traces))
    Path("artifacts/e2e_execution.log").write_text("\n".join(sections) + "\n")

    for line in sections:
        print(line)
    print("artifact: artifacts/e2e_evidence.json")
    print("artifact: artifacts/runtime_status.sample.json")
    print("artifact: artifacts/decision_traces.sample.json")
    print("artifact: artifacts/e2e_execution.log")


if __name__ == "__main__":
    asyncio.run(main())

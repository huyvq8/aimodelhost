"""Local no-browser smoke for persisted appearance lifecycle."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from datetime import UTC, datetime

from app.models import (
    AppearanceArchetype,
    AppearanceAttributes,
    AppearanceConstraints,
    AppearanceIdentity,
    AppearanceStatus,
    ArchetypeCategory,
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
from app.services import AppearanceAssetResolver, AppearanceGenerator, HostRuntime
from app.store import RuntimeState
from app.validators import AppearanceValidator


async def main() -> None:
    fd, db = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    repo = SQLiteRepository(db)
    resolver = AppearanceAssetResolver()
    generator = AppearanceGenerator(resolver)
    validator = AppearanceValidator(resolver)
    runtime = HostRuntime(RuntimeState(), repo)

    host = VirtualHost(
        id="smoke_host",
        name="SmokeHost",
        voice_id="vi_female_01",
        persona=PersonaProfile(style="bubbly", tone="playful", topics=[]),
        behavior=BehaviorProfile(energy="high", response_speed="fast", reaction_intensity="high"),
    )
    repo.upsert_host(host)
    archetype = AppearanceArchetype(
        id="asian_female",
        name="Asian Female",
        category=ArchetypeCategory.regional_baseline,
        description="smoke",
        default_values={"skin_tone": "light_medium", "hair_color": "dark_brown", "eye_color": "dark_brown", "hair_style": "long_straight", "body_shape": "average", "style_archetype": "elegant"},
        allowed_ranges={
            "skin_tone": ["light", "light_medium", "medium"],
            "hair_color": ["black", "dark_brown"],
            "eye_color": ["dark_brown", "brown"],
            "hair_style": ["long_straight", "long_wavy", "shoulder_length"],
            "body_shape": ["slim", "average", "athletic"],
            "style_archetype": ["cute", "elegant", "casual", "soft_feminine"],
        },
        weighted_preferences={},
        compatibility_hints={},
    )
    repo.save_archetype(archetype)

    base = VirtualHostAppearance(
        identity=AppearanceIdentity(display_name="SmokeHost", slug="smoke-host"),
        appearance=AppearanceAttributes(
            eye_color=EyeColor.dark_brown,
            hair_color=HairColor.dark_brown,
            skin_tone=SkinTone.light_medium,
            hair_style=HairStyle.long_straight,
            face_shape=FaceShape.oval,
            nose_shape=NoseShape.straight,
            lip_style=LipStyle.natural,
            eyebrow_style=EyebrowStyle.natural_arch,
            body_shape=BodyShape.average,
            height_preset=HeightPreset.medium,
            style_archetype=StyleArchetype.elegant,
            outfit_default=OutfitDefault.casual_knit,
            accessory_set=[],
        ),
        rendering=RenderingConfig(
            avatar_pack="idol_f1",
            face_asset_id="face1",
            hair_asset_id="hair1",
            outfit_asset_id="outfit_casual_knit_v1",
            body_asset_id="body_slim_medium_v1",
            material_profile=MaterialProfile.stylized_soft,
            texture_profile=TextureProfile.smooth,
        ),
        constraints=AppearanceConstraints(
            allowed_hair_styles=[HairStyle.long_straight, HairStyle.long_wavy],
            allowed_outfits=[OutfitDefault.casual_knit, OutfitDefault.pastel_dress],
            allowed_body_shapes=[BodyShape.average, BodyShape.slim],
            allowed_skin_tones=[SkinTone.light, SkinTone.light_medium, SkinTone.medium],
        ),
        status=AppearanceStatus.draft,
        version=1,
    )

    draft = generator.generate_appearance_from_archetype(base, archetype, {"hair_style": "long_wavy"})
    draft.last_validated_at = datetime.now(UTC)
    repo.save_draft(host.id, draft)

    preview = repo.get_current_draft(host.id)
    v = validator.validate(preview, host)
    print("PREVIEW", {"version": preview.version, "status": preview.status.value, "publish_ready": v.publish_ready, "warning_codes": v.warning_codes})

    published = preview.model_copy(deep=True)
    published.status = AppearanceStatus.published
    published.version = 1
    published.published_at = datetime.now(UTC)
    repo.publish_draft(host.id, published)

    host = repo.get_host(host.id)
    host.appearance_profile = repo.get_current_published(host.id)
    readiness = validator.validate(host.appearance_profile, host)
    session = await runtime.start_session(host, readiness_summary={"publish_ready": readiness.publish_ready, "warning_codes": readiness.warning_codes})
    await runtime.send_event(session.session_id, Event(type=EventType.chat, priority=3, payload={"user_name": "Tester", "message": "hello"}))
    await asyncio.sleep(0.5)
    await runtime.send_event(session.session_id, Event(type=EventType.gift, priority=5, payload={"user_name": "Tester", "gift_type": "Rose", "vip_gift": True}))
    await asyncio.sleep(0.5)
    logs = runtime.state.recent_logs(10)
    start = next((l for l in logs if l.output_text == "session_start_contract"), None)
    chat = next((l for l in logs if l.event_type == EventType.chat), None)
    gift = next((l for l in logs if l.event_type == EventType.gift), None)
    print("SESSION_START_CONTRACT", start.model_dump() if start else {})
    print("SAMPLE_CHAT_RESPONSE", {"text": chat.output_text if chat else None, "verdict": chat.verdict if chat else None})
    print("SAMPLE_GIFT_REACTION", {"text": gift.output_text if gift else None, "verdict": gift.verdict if gift else None})
    print("TRACE_VERDICTS", [l.verdict for l in logs if l.verdict])


if __name__ == "__main__":
    asyncio.run(main())

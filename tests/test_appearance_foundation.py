import os
import tempfile
import unittest
from datetime import UTC, datetime

from app.models import (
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
from app.services import HostRuntime, IdleEngine, PersonalityEngine
from app.store import RuntimeState


class RuntimeDemoTests(unittest.TestCase):
    def setUp(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db_path = path
        self.repo = SQLiteRepository(path)

        for host_id, style in [("linh", "bubbly"), ("my", "calm")]:
            host = VirtualHost(
                id=host_id,
                name=host_id,
                voice_id="vi_female_01",
                persona=PersonaProfile(style=style, tone="soft", topics=[]),
                behavior=BehaviorProfile(energy="high", response_speed="fast", reaction_intensity="high"),
            )
            self.repo.upsert_host(host)
            self.repo.publish_draft(host_id, self._published_profile(host_id))

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _published_profile(self, slug: str):
        return VirtualHostAppearance(
            identity=AppearanceIdentity(display_name=slug, slug=slug),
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
                allowed_outfits=[OutfitDefault.casual_knit],
                allowed_body_shapes=[BodyShape.average, BodyShape.slim],
                allowed_skin_tones=[SkinTone.light_medium],
            ),
            status=AppearanceStatus.published,
            version=1,
            published_at=datetime.now(UTC),
        )

    def test_post_llm_enforcement(self):
        import asyncio

        runtime = HostRuntime(RuntimeState(), self.repo)
        host = self.repo.get_host("linh")
        host.appearance_profile = self.repo.get_current_published("linh")

        async def fake_generate(_host, _event, _decision):
            return "line1\n\nline2 " + ("x" * 500)

        runtime.llm.generate = fake_generate  # type: ignore

        async def run():
            s = await runtime.start_session(host, readiness_summary={"publish_ready": True})
            await runtime.send_event(s.session_id, Event(type=EventType.chat, priority=3, payload={"user_name": "U", "message": "hello"}))
            await asyncio.sleep(0.5)

        asyncio.run(run())
        log = runtime.state.recent_logs(1)[0]
        self.assertNotIn("\n", log.output_text)
        self.assertLessEqual(len(log.output_text), log.policy_decision.max_length)

    def test_chat_not_starved_under_gift_bursts(self):
        runtime = HostRuntime(RuntimeState(), self.repo)
        p = runtime.priority
        s = "abc"
        for _ in range(3):
            p.evaluate(s, Event(type=EventType.gift, priority=1, payload={}))
        prio, reason, dropped = p.evaluate(s, Event(type=EventType.chat, priority=1, payload={"user_name": "u"}))
        self.assertEqual(prio, 5)
        self.assertEqual(reason, "chat_fairness_boost")
        self.assertFalse(dropped)

    def test_idle_continuity(self):
        idle = IdleEngine()
        line1 = idle.next_line("s1", context="gift", persona_tone="soft", cooldown_s=0)
        line2 = idle.next_line("s1", context="gift", persona_tone="soft", cooldown_s=0)
        self.assertNotEqual(line1, line2)
        self.assertTrue("quà" in line1.lower() or "ủng hộ" in line1.lower())

    def test_trace_payload_completeness_with_verdict(self):
        import asyncio

        runtime = HostRuntime(RuntimeState(), self.repo)
        host = self.repo.get_host("linh")
        host.appearance_profile = self.repo.get_current_published("linh")

        async def run():
            s = await runtime.start_session(host, readiness_summary={"publish_ready": True})
            await runtime.send_event(s.session_id, Event(type=EventType.gift, priority=5, payload={"user_name": "U", "gift_type": "Rose", "vip_gift": True}))
            await asyncio.sleep(0.5)

        asyncio.run(run())
        log = runtime.state.recent_logs(1)[0]
        self.assertTrue(log.verdict in {"RESPONDED_GIFT", "SKIPPED_LOW_PRIORITY"})
        self.assertTrue(log.policy_decision is not None)
        self.assertTrue(log.session_id)
        self.assertTrue(log.host_id)

    def test_linh_my_personality_difference(self):
        pe = PersonalityEngine()
        self.assertNotEqual(pe.for_host("linh").verbosity_cap, pe.for_host("my").verbosity_cap)
        self.assertNotEqual(pe.for_host("linh").response_probability, pe.for_host("my").response_probability)


if __name__ == "__main__":
    unittest.main()

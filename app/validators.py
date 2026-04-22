from __future__ import annotations

from dataclasses import dataclass, field

from app.models import OutfitDefault, StyleArchetype, VirtualHost, VirtualHostAppearance
from app.services import AppearanceAssetResolver


@dataclass
class ValidationResult:
    publish_ready: bool
    blocking_error_codes: list[str] = field(default_factory=list)
    warning_codes: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)


class AppearanceValidator:
    def __init__(self, resolver: AppearanceAssetResolver) -> None:
        self.resolver = resolver

    def validate(self, profile: VirtualHostAppearance, host: VirtualHost | None = None) -> ValidationResult:
        result = ValidationResult(publish_ready=True)

        for msg in self.resolver.validate_compatibility(profile):
            code = self._compat_code(msg)
            result.blocking_error_codes.append(code)
            result.messages.append(msg)
        if result.blocking_error_codes:
            result.publish_ready = False

        for msg in self.resolver.validate_constraints(profile):
            result.warning_codes.append(self._constraint_code(msg))
            result.messages.append(msg)

        for code, msg in self._coherence_warnings(profile, host):
            result.warning_codes.append(code)
            result.messages.append(msg)

        return result

    @staticmethod
    def _compat_code(msg: str) -> str:
        mapping = {
            "hairstyle is not compatible with selected avatar_pack": "COMPAT_HAIR_AVATAR_PACK",
            "body_asset does not support selected body_shape": "COMPAT_BODY_ASSET_SHAPE",
            "outfit is not allowed for selected body_asset": "COMPAT_OUTFIT_BODY_ASSET",
            "rendering material profile mismatch for selected outfit style": "COMPAT_RENDER_MATERIAL_OUTFIT",
        }
        return mapping.get(msg, "COMPAT_UNKNOWN")

    @staticmethod
    def _constraint_code(msg: str) -> str:
        mapping = {
            "hair_style not in allowed_hair_styles": "CONSTRAINT_HAIR_STYLE",
            "outfit_default not in allowed_outfits": "CONSTRAINT_OUTFIT",
            "body_shape not in allowed_body_shapes": "CONSTRAINT_BODY_SHAPE",
            "skin_tone not in allowed_skin_tones": "CONSTRAINT_SKIN_TONE",
        }
        return mapping.get(msg, "CONSTRAINT_UNKNOWN")

    def _coherence_warnings(self, profile: VirtualHostAppearance, host: VirtualHost | None) -> list[tuple[str, str]]:
        warnings: list[tuple[str, str]] = []

        if host:
            persona_style = (host.persona.style or "").lower()
            persona_tone = (host.persona.tone or "").lower()
            voice = host.voice_id.lower()

            if profile.appearance.style_archetype == StyleArchetype.elegant and "bubbly" in persona_style:
                warnings.append(("COHERE_STYLE_PERSONA", "style_archetype elegant may mismatch bubbly persona style"))
            if profile.appearance.style_archetype == StyleArchetype.cute and "formal" in persona_tone:
                warnings.append(("COHERE_STYLE_TONE", "cute style_archetype may mismatch formal tone"))
            if "female" not in voice:
                warnings.append(("COHERE_VOICE_FAMILY", "voice preset family may not match host appearance preset"))

        if profile.appearance.outfit_default == OutfitDefault.pastel_dress and profile.rendering.avatar_pack == "idol_f2":
            warnings.append(("COHERE_OUTFIT_AVATAR_PACK", "pastel_dress on idol_f2 may appear visually inconsistent"))

        return warnings

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

try:
    from pydantic import BaseModel, Field
except ModuleNotFoundError:  # pragma: no cover - local constrained fallback
    from app.pydantic_stub import BaseModel, Field


class HostStatus(str, Enum):
    idle = "idle"
    live = "live"


class SessionState(str, Enum):
    warming = "warming"
    live = "live"
    idle = "idle"
    ending = "ending"


class EventType(str, Enum):
    chat = "chat"
    gift = "gift"
    system = "system"


class AppearanceStatus(str, Enum):
    draft = "draft"
    published = "published"


class EyeColor(str, Enum):
    dark_brown = "dark_brown"
    brown = "brown"
    hazel = "hazel"
    black = "black"


class HairColor(str, Enum):
    black = "black"
    dark_brown = "dark_brown"
    chestnut = "chestnut"


class SkinTone(str, Enum):
    light = "light"
    light_medium = "light_medium"
    medium = "medium"
    tan = "tan"


class HairStyle(str, Enum):
    long_straight = "long_straight"
    long_wavy = "long_wavy"
    shoulder_length = "shoulder_length"
    ponytail = "ponytail"


class FaceShape(str, Enum):
    oval = "oval"
    round = "round"
    heart = "heart"
    square = "square"


class NoseShape(str, Enum):
    straight = "straight"
    soft_rounded = "soft_rounded"
    petite = "petite"


class LipStyle(str, Enum):
    natural = "natural"
    defined = "defined"
    soft_full = "soft_full"


class EyebrowStyle(str, Enum):
    natural_arch = "natural_arch"
    straight_soft = "straight_soft"
    defined_arch = "defined_arch"


class BodyShape(str, Enum):
    slim = "slim"
    average = "average"
    full = "full"
    athletic = "athletic"


class HeightPreset(str, Enum):
    petite = "petite"
    medium = "medium"
    tall = "tall"


class StyleArchetype(str, Enum):
    cute = "cute"
    elegant = "elegant"
    casual = "casual"
    soft_feminine = "soft_feminine"


class OutfitDefault(str, Enum):
    pastel_dress = "pastel_dress"
    chic_blazer = "chic_blazer"
    casual_knit = "casual_knit"


class AccessoryItem(str, Enum):
    ribbon = "ribbon"
    stud_earrings = "stud_earrings"
    necklace = "necklace"
    bracelet = "bracelet"


class MaterialProfile(str, Enum):
    stylized_soft = "stylized_soft"
    semi_real = "semi_real"


class TextureProfile(str, Enum):
    smooth = "smooth"
    detailed = "detailed"


class AppearanceIdentity(BaseModel):
    display_name: str
    slug: str


class AppearanceAttributes(BaseModel):
    eye_color: EyeColor
    hair_color: HairColor
    skin_tone: SkinTone
    hair_style: HairStyle
    face_shape: FaceShape
    nose_shape: NoseShape
    lip_style: LipStyle
    eyebrow_style: EyebrowStyle
    body_shape: BodyShape
    height_preset: HeightPreset
    style_archetype: StyleArchetype
    outfit_default: OutfitDefault
    accessory_set: list[AccessoryItem] = Field(default_factory=list)


class RenderingConfig(BaseModel):
    avatar_pack: str
    face_asset_id: str
    hair_asset_id: str
    outfit_asset_id: str
    body_asset_id: str
    material_profile: MaterialProfile
    texture_profile: TextureProfile


class AppearanceConstraints(BaseModel):
    allowed_hair_styles: list[HairStyle] = Field(default_factory=list)
    allowed_outfits: list[OutfitDefault] = Field(default_factory=list)
    allowed_body_shapes: list[BodyShape] = Field(default_factory=list)
    allowed_skin_tones: list[SkinTone] = Field(default_factory=list)


class VirtualHostAppearance(BaseModel):
    identity: AppearanceIdentity
    appearance: AppearanceAttributes
    rendering: RenderingConfig
    constraints: AppearanceConstraints
    status: AppearanceStatus = AppearanceStatus.draft
    version: int = 1
    version_id: int | None = None
    derived_from_archetype: str | None = None
    published_at: datetime | None = None
    last_validated_at: datetime | None = None


class PersonaProfile(BaseModel):
    style: str = ""
    tone: str = ""
    topics: list[str] = Field(default_factory=list)


class BehaviorProfile(BaseModel):
    energy: str = ""
    response_speed: str = ""
    reaction_intensity: str = ""


class VirtualHost(BaseModel):
    id: str
    name: str
    appearance_profile: VirtualHostAppearance | None = None
    voice_id: str
    persona: PersonaProfile = Field(default_factory=PersonaProfile)
    behavior: BehaviorProfile = Field(default_factory=BehaviorProfile)
    schedule: str = "always"
    status: HostStatus = HostStatus.idle


class LiveSession(BaseModel):
    session_id: str
    host_id: str
    state: SessionState = SessionState.warming
    viewer_count: int = 0
    mode: Literal["demo"] = "demo"


class Event(BaseModel):
    type: EventType
    priority: int = Field(ge=1, le=5)
    payload: dict[str, Any] = Field(default_factory=dict)


class HostCreateRequest(BaseModel):
    id: str
    name: str
    voice_id: str
    persona: PersonaProfile = Field(default_factory=PersonaProfile)
    behavior: BehaviorProfile = Field(default_factory=BehaviorProfile)
    schedule: str = "always"
    appearance_profile: VirtualHostAppearance | None = None


class SessionStartRequest(BaseModel):
    host_id: str


class SessionStopRequest(BaseModel):
    session_id: str


class SendEventRequest(BaseModel):
    session_id: str
    event: Event




class PolicyDecision(BaseModel):
    respond: bool
    emotion: Literal["neutral", "happy", "shy", "excited"]
    action: Literal["talk", "talk_emote", "idle"]
    use_name: bool
    max_length: int
    priority_reason: str


class PersonalityConfig(BaseModel):
    response_probability: float = 1.0
    emotion_intensity: float = 0.5
    gift_bias: float = 1.0
    verbosity_cap: int = 120
    idle_frequency: int = 12


class RuntimeLog(BaseModel):
    ts: float
    session_id: str
    host_id: str
    event_type: EventType
    decision: dict[str, Any]
    output_text: str
    emotion: str
    event_payload: dict[str, Any] = Field(default_factory=dict)
    policy_decision: PolicyDecision | None = None
    llm_text: str = ""
    final_action: str = ""
    appearance_version: int | None = None
    appearance_version_id: int | None = None
    source_marker: Literal["published", "draft", "unknown"] = "unknown"
    published_at: datetime | None = None
    resolved_asset_summary: dict[str, str] = Field(default_factory=dict)
    derived_from_archetype: str | None = None
    readiness_summary: dict[str, Any] = Field(default_factory=dict)
    verdict: str = ""
    fallback_reason: str = ""


class AppearanceResponse(BaseModel):
    host_id: str
    identity: AppearanceIdentity
    appearance: AppearanceAttributes
    rendering: RenderingConfig
    constraints: AppearanceConstraints
    status: AppearanceStatus
    version: int
    published_at: datetime | None
    last_validated_at: datetime | None


class AppearancePreviewResponse(BaseModel):
    host_id: str
    identity: AppearanceIdentity
    appearance: AppearanceAttributes
    rendering: RenderingConfig
    constraints: AppearanceConstraints
    status: AppearanceStatus
    version: int
    resolved_assets: dict[str, str]
    validation_warnings: list[str] = Field(default_factory=list)
    blocking_error_codes: list[str] = Field(default_factory=list)
    warning_codes: list[str] = Field(default_factory=list)
    validation_messages: list[str] = Field(default_factory=list)
    publish_readiness: bool
    source_marker: Literal["draft", "published"]
    runtime_source_of_truth: bool


class AppearanceUpsertRequest(BaseModel):
    appearance_profile: VirtualHostAppearance
    changed_by: str = "admin"


class ArchetypeCategory(str, Enum):
    regional_baseline = "regional_baseline"


class AppearanceArchetype(BaseModel):
    id: str
    name: str
    category: ArchetypeCategory
    description: str
    default_values: dict[str, str]
    allowed_ranges: dict[str, list[str]]
    weighted_preferences: dict[str, dict[str, float]]
    compatibility_hints: dict[str, list[str]]


class GenerateFromArchetypeRequest(BaseModel):
    archetype_id: str
    optional_biases: dict[str, str] = Field(default_factory=dict)
    changed_by: str = "admin"


class PublishAppearanceRequest(BaseModel):
    changed_by: str = "admin"


class AppearanceHistoryEntry(BaseModel):
    timestamp: datetime
    host_id: str
    changed_by: str
    action: Literal["create", "update", "publish", "generate"]
    previous_snapshot: VirtualHostAppearance | None
    new_snapshot: VirtualHostAppearance

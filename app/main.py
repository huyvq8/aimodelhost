from __future__ import annotations

from datetime import UTC, datetime
import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.models import (
    AccessoryItem,
    AppearanceArchetype,
    AppearanceAttributes,
    AppearanceConstraints,
    AppearanceHistoryEntry,
    AppearanceIdentity,
    AppearancePreviewResponse,
    AppearanceResponse,
    AppearanceStatus,
    AppearanceUpsertRequest,
    ArchetypeCategory,
    BehaviorProfile,
    BodyShape,
    EyeColor,
    EyebrowStyle,
    FaceShape,
    GenerateFromArchetypeRequest,
    HairColor,
    HairStyle,
    HeightPreset,
    HostCreateRequest,
    LipStyle,
    MaterialProfile,
    NoseShape,
    OutfitDefault,
    PersonaProfile,
    PublishAppearanceRequest,
    RenderingConfig,
    SendEventRequest,
    SessionStartRequest,
    SessionStopRequest,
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

app = FastAPI(title="AI Virtual Host Platform", version="0.4.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

repo = SQLiteRepository(os.getenv("VIRTUAL_HOST_DB_PATH", "data/virtual_host.db"))
runtime_state = RuntimeState()
runtime = HostRuntime(runtime_state, repo)
resolver = AppearanceAssetResolver()
generator = AppearanceGenerator(resolver)
validator = AppearanceValidator(resolver)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


def _appearance_to_response(host_id: str, p: VirtualHostAppearance) -> AppearanceResponse:
    return AppearanceResponse(
        host_id=host_id,
        identity=p.identity,
        appearance=p.appearance,
        rendering=p.rendering,
        constraints=p.constraints,
        status=p.status,
        version=p.version,
        published_at=p.published_at,
        last_validated_at=p.last_validated_at,
    )


def _append_history(host_id: str, changed_by: str, action: str, previous: VirtualHostAppearance | None, new: VirtualHostAppearance) -> None:
    repo.append_history(
        AppearanceHistoryEntry(
            timestamp=datetime.now(UTC),
            host_id=host_id,
            changed_by=changed_by,
            action=action,
            previous_snapshot=previous,
            new_snapshot=new,
        )
    )


@app.on_event("startup")
async def bootstrap_demo_hosts() -> None:
    if repo.get_host("linh") and repo.get_host("my"):
        return

    repo.save_archetype(
        AppearanceArchetype(
            id="asian_female",
            name="Asian Female",
            category=ArchetypeCategory.regional_baseline,
            description="Balanced preset with controlled non-stereotyped ranges for demo hosts.",
            default_values={"skin_tone": "light_medium", "hair_color": "dark_brown", "eye_color": "dark_brown", "hair_style": "long_straight", "body_shape": "average", "style_archetype": "elegant"},
            allowed_ranges={
                "skin_tone": ["light", "light_medium", "medium"],
                "hair_color": ["black", "dark_brown"],
                "eye_color": ["dark_brown", "brown"],
                "hair_style": ["long_straight", "long_wavy", "shoulder_length"],
                "body_shape": ["slim", "average", "athletic"],
                "style_archetype": ["cute", "elegant", "casual", "soft_feminine"],
            },
            weighted_preferences={"hair_style": {"long_straight": 0.4, "long_wavy": 0.4, "shoulder_length": 0.2}},
            compatibility_hints={"idol_f1": ["long_straight", "long_wavy", "ponytail"], "idol_f2": ["shoulder_length", "long_straight"]},
        )
    )

    base = VirtualHostAppearance(
        identity=AppearanceIdentity(display_name="Template", slug="template"),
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
            accessory_set=[AccessoryItem.necklace],
        ),
        rendering=RenderingConfig(
            avatar_pack="idol_f1",
            face_asset_id="face_oval_lightmedium_v1",
            hair_asset_id="hair_longstraight_darkbrown_v1",
            outfit_asset_id="outfit_casual_knit_v1",
            body_asset_id="body_slim_medium_v1",
            material_profile=MaterialProfile.stylized_soft,
            texture_profile=TextureProfile.smooth,
        ),
        constraints=AppearanceConstraints(
            allowed_hair_styles=[HairStyle.long_straight, HairStyle.long_wavy, HairStyle.ponytail],
            allowed_outfits=[OutfitDefault.pastel_dress, OutfitDefault.casual_knit],
            allowed_body_shapes=[BodyShape.slim, BodyShape.average, BodyShape.athletic],
            allowed_skin_tones=[SkinTone.light, SkinTone.light_medium, SkinTone.medium],
        ),
        status=AppearanceStatus.draft,
        version=1,
    )

    linh = VirtualHost(id="linh", name="Linh", voice_id="vi_female_01", persona=PersonaProfile(style="bubbly", tone="playful", topics=["music", "chat"]), behavior=BehaviorProfile(energy="high", response_speed="fast", reaction_intensity="high"))
    my = VirtualHost(id="my", name="My", voice_id="vi_female_02", persona=PersonaProfile(style="calm", tone="soft", topics=["daily", "lifestyle"]), behavior=BehaviorProfile(energy="low", response_speed="normal", reaction_intensity="low"))
    repo.upsert_host(linh)
    repo.upsert_host(my)

    archetype = repo.get_archetype("asian_female")
    linh_profile = generator.generate_appearance_from_archetype(base.model_copy(deep=True), archetype, {"style_archetype": "cute", "hair_style": "long_wavy", "body_shape": "slim"})
    linh_profile.identity = AppearanceIdentity(display_name="Linh", slug="linh")
    linh_profile.appearance.outfit_default = OutfitDefault.pastel_dress
    linh_profile.rendering.outfit_asset_id = "outfit_pastel_dress_v3"
    linh_profile.status = AppearanceStatus.published
    linh_profile.version = 1
    linh_profile.published_at = datetime.now(UTC)

    my_profile = generator.generate_appearance_from_archetype(base.model_copy(deep=True), archetype, {"style_archetype": "elegant", "hair_style": "shoulder_length", "body_shape": "average", "skin_tone": "medium"})
    my_profile.identity = AppearanceIdentity(display_name="My", slug="my")
    my_profile.rendering.avatar_pack = "idol_f2"
    my_profile.rendering.body_asset_id = "body_average_tall_v1"
    my_profile.rendering.outfit_asset_id = "outfit_chic_blazer_v2"
    my_profile.appearance.outfit_default = OutfitDefault.chic_blazer
    my_profile.status = AppearanceStatus.published
    my_profile.version = 1
    my_profile.published_at = datetime.now(UTC)

    repo.publish_draft("linh", linh_profile)
    repo.publish_draft("my", my_profile)
    _append_history("linh", "system", "create", None, linh_profile)
    _append_history("my", "system", "create", None, my_profile)


@app.get("/admin")
async def admin_page():
    return FileResponse("app/static/admin.html")


@app.get("/live")
async def live_page():
    return FileResponse("app/static/live.html")


@app.post("/hosts")
async def create_host(req: HostCreateRequest) -> VirtualHost:
    if repo.get_host(req.id):
        raise HTTPException(400, "host id exists")
    host = VirtualHost(**req.model_dump())
    repo.upsert_host(host)
    if req.appearance_profile:
        saved = repo.save_draft(host.id, req.appearance_profile)
        _append_history(host.id, "system", "create", None, saved)
    return host


@app.get("/hosts")
async def list_hosts() -> list[VirtualHost]:
    hosts = repo.list_hosts()
    for h in hosts:
        h.appearance_profile = repo.get_latest_appearance(h.id)
    return hosts


@app.get("/hosts/{host_id}/appearance", response_model=AppearanceResponse)
async def get_host_appearance(host_id: str):
    host = repo.get_host(host_id)
    if not host:
        raise HTTPException(404, "host not found")
    profile = repo.get_latest_appearance(host_id)
    if not profile:
        raise HTTPException(404, "appearance profile not found")
    return _appearance_to_response(host_id, profile)


@app.put("/hosts/{host_id}/appearance", response_model=AppearanceResponse)
async def upsert_host_appearance(host_id: str, req: AppearanceUpsertRequest):
    host = repo.get_host(host_id)
    if not host:
        raise HTTPException(404, "host not found")
    previous = repo.get_latest_appearance(host_id)
    draft = req.appearance_profile.model_copy(deep=True)
    draft.status = AppearanceStatus.draft
    draft.last_validated_at = datetime.now(UTC)
    draft.version = previous.version if previous else 1
    saved = repo.save_draft(host_id, draft)
    _append_history(host_id, req.changed_by, "update", previous, saved)
    return _appearance_to_response(host_id, saved)


@app.post("/hosts/{host_id}/appearance/generate-from-archetype", response_model=AppearanceResponse)
async def generate_host_appearance(host_id: str, req: GenerateFromArchetypeRequest):
    host = repo.get_host(host_id)
    if not host:
        raise HTTPException(404, "host not found")
    archetype = repo.get_archetype(req.archetype_id)
    if not archetype:
        raise HTTPException(404, "archetype not found")
    base = repo.get_latest_appearance(host_id)
    if not base:
        raise HTTPException(400, "base appearance profile required before generation")
    generated = generator.generate_appearance_from_archetype(base, archetype, req.optional_biases)
    generated.derived_from_archetype = req.archetype_id
    generated.version = base.version
    saved = repo.save_draft(host_id, generated)
    _append_history(host_id, req.changed_by, "generate", base, saved)
    return _appearance_to_response(host_id, saved)


@app.post("/hosts/{host_id}/appearance/publish", response_model=AppearanceResponse)
async def publish_host_appearance(host_id: str, req: PublishAppearanceRequest):
    host = repo.get_host(host_id)
    if not host:
        raise HTTPException(404, "host not found")
    draft = repo.get_current_draft(host_id)
    if not draft:
        raise HTTPException(404, "draft appearance profile not found")

    result = validator.validate(draft, host)
    draft.last_validated_at = datetime.now(UTC)
    if not result.publish_ready:
        repo.save_draft(host_id, draft)
        raise HTTPException(400, {"publish_readiness": False, "blocking_error_codes": result.blocking_error_codes, "warning_codes": result.warning_codes, "validation_messages": result.messages})

    published = draft.model_copy(deep=True)
    current_published = repo.get_current_published(host_id)
    published.version = (current_published.version + 1) if current_published else 1
    published.status = AppearanceStatus.published
    published.published_at = datetime.now(UTC)
    repo.publish_draft(host_id, published)
    _append_history(host_id, req.changed_by, "publish", draft, published)
    return _appearance_to_response(host_id, published)


@app.get("/hosts/{host_id}/appearance/history")
async def appearance_history(host_id: str):
    if not repo.get_host(host_id):
        raise HTTPException(404, "host not found")
    return repo.get_history(host_id)


@app.get("/hosts/{host_id}/appearance/preview", response_model=AppearancePreviewResponse)
async def preview_host_appearance(host_id: str):
    host = repo.get_host(host_id)
    if not host:
        raise HTTPException(404, "host not found")
    draft = repo.get_current_draft(host_id)
    published = repo.get_current_published(host_id)
    source = draft or published
    if not source:
        raise HTTPException(404, "appearance profile not found")
    result = validator.validate(source, host)
    source_marker = "draft" if draft else "published"
    return AppearancePreviewResponse(
        host_id=host.id,
        identity=source.identity,
        appearance=source.appearance,
        rendering=source.rendering,
        constraints=source.constraints,
        status=source.status,
        version=source.version,
        resolved_assets=resolver.resolve(source),
        validation_warnings=[m for m in result.messages if m],
        blocking_error_codes=result.blocking_error_codes,
        warning_codes=result.warning_codes,
        validation_messages=result.messages,
        publish_readiness=result.publish_ready,
        source_marker=source_marker,
        runtime_source_of_truth=(source_marker == "published"),
    )




@app.post("/hosts/{host_id}/appearance/clone-published-to-draft", response_model=AppearanceResponse)
async def clone_published_to_draft(host_id: str, req: PublishAppearanceRequest):
    if not repo.get_host(host_id):
        raise HTTPException(404, "host not found")
    try:
        cloned = repo.clone_published_to_draft(host_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    _append_history(host_id, req.changed_by, "update", repo.get_current_published(host_id), cloned)
    return _appearance_to_response(host_id, cloned)


@app.post("/hosts/{host_id}/appearance/clone-published-version/{version_id}", response_model=AppearanceResponse)
async def clone_specific_published_version(host_id: str, version_id: int, req: PublishAppearanceRequest):
    if not repo.get_host(host_id):
        raise HTTPException(404, "host not found")
    try:
        cloned = repo.clone_historical_published_to_draft(host_id, version_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    _append_history(host_id, req.changed_by, "update", repo.get_current_published(host_id), cloned)
    return _appearance_to_response(host_id, cloned)


@app.get("/hosts/{host_id}/appearance/versions")
async def get_appearance_versions(host_id: str):
    if not repo.get_host(host_id):
        raise HTTPException(404, "host not found")
    state = repo.get_draft_and_published(host_id)
    history = repo.list_published_versions(host_id)
    return {
        "current_draft": state["draft"],
        "current_published": state["published"],
        "published_versions": history,
    }


@app.get("/archetypes")
async def list_archetypes() -> list[AppearanceArchetype]:
    return repo.list_archetypes()


@app.post("/sessions/start")
async def start_session(req: SessionStartRequest):
    host = repo.get_host(req.host_id)
    if not host:
        raise HTTPException(404, "host not found")
    host.appearance_profile = repo.get_current_published(host.id)
    if not host.appearance_profile:
        raise HTTPException(400, "published appearance profile not found")
    ready = validator.validate(host.appearance_profile, host)
    readiness_summary = {"publish_ready": ready.publish_ready, "blocking_error_codes": ready.blocking_error_codes, "warning_codes": ready.warning_codes}
    try:
        session = await runtime.start_session(host, readiness_summary=readiness_summary)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return session


@app.post("/sessions/stop")
async def stop_session(req: SessionStopRequest):
    if req.session_id not in runtime_state.sessions:
        raise HTTPException(404, "session not found")
    await runtime.stop_session(req.session_id)
    return {"ok": True}


@app.post("/events/send")
async def send_event(req: SendEventRequest):
    if req.session_id not in runtime_state.sessions:
        raise HTTPException(404, "session not found")
    await runtime.send_event(req.session_id, req.event)
    return {"queued": True}


@app.get("/logs")
async def logs(limit: int = 50):
    return runtime_state.recent_logs(limit=limit)


@app.get("/runtime/decision-traces")
async def decision_traces(limit: int = 50):
    return runtime_state.recent_logs(limit=limit)


@app.get("/runtime/status")
async def runtime_status():
    return runtime_state.status_snapshot()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)

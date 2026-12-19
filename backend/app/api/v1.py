from fastapi import APIRouter

from app.actions.router import router as actions_router
from app.agent.conversations import router as conversations_router
from app.agent.router import router as agent_router
from app.auth.passkey_router import router as passkey_router
from app.auth.router import router as auth_router
from app.compliance.router import router as compliance_router
from app.delivery.router import router as delivery_router
from app.demo.router import router as demo_router
from app.devices.router import router as devices_router
from app.household.aliases import router as household_aliases_router
from app.household.insights_router import router as insights_router
from app.household.invitations import router as invitations_router
from app.household.router import router as household_router
from app.notifications.preferences import router as notification_preferences_router
from app.notifications.router import router as notifications_router
from app.voice.natural import router as voice_natural_router
from app.voice.live import router as voice_live_router
from app.voice.router import router as voice_router
from app.voice.speak import router as voice_speak_router
from app.voice.speakers import router as voice_speakers_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(passkey_router)
api_router.include_router(devices_router)
api_router.include_router(demo_router)
api_router.include_router(agent_router)
api_router.include_router(conversations_router)
api_router.include_router(actions_router)
api_router.include_router(compliance_router)
api_router.include_router(household_router)
api_router.include_router(household_aliases_router)
api_router.include_router(insights_router)
api_router.include_router(invitations_router)
api_router.include_router(notifications_router)
api_router.include_router(notification_preferences_router)
api_router.include_router(voice_router)
api_router.include_router(voice_speak_router)
api_router.include_router(voice_natural_router)
api_router.include_router(voice_live_router)
api_router.include_router(voice_speakers_router)
api_router.include_router(delivery_router)

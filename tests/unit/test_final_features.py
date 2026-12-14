from app.core.config import Settings
from app.integrations.mydoc.factory import build_client
from app.services.auth import select_context


async def test_feature_switches_respect_branch_and_underlying_permissions():
    client = build_client(
        Settings(_env_file=None, drug_scan_branches=["arai-center"], voice_angime_branches=[])
    )
    access = await client.access("aliya")
    center = select_context(access, "patient", "arai", "arai-center")
    north = select_context(access, "patient", "arai", "arai-north")
    assert "drug_scan" in center.features and "drug_scan" not in north.features
    assert "voice_angime" not in center.features and "chat" in center.features
    doctor = select_context(await client.access("dana"), "doctor", "arai", "arai-center")
    assert "drug_scan" in doctor.features and "voice_angime" not in doctor.features
    client.grants["aliya"]["patient"]["arai-center"] = ("visits", "drug_scan", "voice_angime")
    revoked = select_context(await client.access("aliya"), "patient", "arai", "arai-center")
    assert revoked.features == ("visits",)

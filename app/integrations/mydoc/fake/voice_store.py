from dataclasses import dataclass, field

from app.domain.voice import AudioReceipt, ConsentState, Draft

from .care_store import Participants


@dataclass(repr=False)
class Recording:
    owner: Participants
    visit_id: str
    case_id: str | None
    receipt: AudioReceipt
    data: bytes


@dataclass
class VoiceStore:
    consent: dict[tuple[str, Participants], ConsentState] = field(default_factory=dict)
    recordings: dict[str, Recording] = field(default_factory=dict, repr=False)
    drafts: dict[tuple[str, Participants], Draft] = field(default_factory=dict, repr=False)
    operations: dict[tuple[str, str, str, str, str], tuple[str, object]] = field(
        default_factory=dict, repr=False
    )

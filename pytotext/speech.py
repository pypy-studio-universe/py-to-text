"""Read text aloud with the voices installed on the Mac."""
from __future__ import annotations

from .config import settings


def rate_for(percent: int, lowest: float = 0.0, normal: float = 0.5, highest: float = 1.0) -> float:
    """Map 50–200 % to AVSpeech's scale, which gets very fast long before its maximum."""
    if percent <= 100:
        return max(lowest, normal * percent / 100)
    return min(highest, normal + (percent - 100) / 100 * 0.12)


def detect_language(text: str) -> str | None:
    try:
        from Foundation import NSLinguisticTagger
        code = NSLinguisticTagger.dominantLanguageForString_(text)
        return str(code) if code and code != "und" else None
    except Exception:
        return None


def voices() -> list[tuple[str, str]]:
    """(label, identifier) of every installed voice, sorted by language."""
    try:
        import AVFoundation
        from .ocr import language_name
        found = [(f"{language_name(str(v.language()))} — {v.name()}", str(v.identifier()))
                 for v in AVFoundation.AVSpeechSynthesisVoice.speechVoices()]
        return sorted(found)
    except Exception:
        return []


class Speaker:
    def __init__(self):
        self._synth = None

    def _synthesizer(self):
        if self._synth is None:
            import AVFoundation
            self._synth = AVFoundation.AVSpeechSynthesizer.alloc().init()
        return self._synth

    @property
    def speaking(self) -> bool:
        return self._synth is not None and bool(self._synth.isSpeaking())

    def speak(self, text: str) -> bool:
        self.stop()
        if not text.strip():
            return False
        try:
            import AVFoundation as AV
            utterance = AV.AVSpeechUtterance.speechUtteranceWithString_(text)
            utterance.setRate_(rate_for(settings().get("speech/rate"), AV.AVSpeechUtteranceMinimumSpeechRate,
                                        AV.AVSpeechUtteranceDefaultSpeechRate,
                                        AV.AVSpeechUtteranceMaximumSpeechRate))
            chosen = settings().get("speech/voice")
            voice = AV.AVSpeechSynthesisVoice.voiceWithIdentifier_(chosen) if chosen else None
            if voice is None:
                lang = detect_language(text)
                voice = AV.AVSpeechSynthesisVoice.voiceWithLanguage_(lang) if lang else None
            if voice is not None:
                utterance.setVoice_(voice)
            self._synthesizer().speakUtterance_(utterance)
            return True
        except Exception:
            return False

    def stop(self) -> None:
        if self.speaking:
            self._synth.stopSpeakingAtBoundary_(0)       # immediately

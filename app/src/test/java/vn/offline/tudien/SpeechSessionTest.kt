package vn.offline.tudien

import org.junit.Assert.*
import org.junit.Test

class SpeechSessionTest {
    @Test fun oldCompletionCannotStopTheNewWordsSpeech() {
        val session = SpeechSession()
        val old = session.begin("từ cũ", SpeechSession.Part.DEFINITION)
        session.cancel()
        val next = session.begin("từ mới", SpeechSession.Part.WORD)
        assertFalse(session.complete(old.generation))
        assertTrue(session.isCurrent(next))
        assertTrue(session.complete(next.generation))
        assertNull(session.current)
    }

    @Test fun cancellationInvalidatesSpeechWaitingForEngineInitialization() {
        val session = SpeechSession()
        val pending = session.begin("ngôn ngữ", SpeechSession.Part.DEFINITION)
        session.cancel()
        assertFalse(session.isCurrent(pending))
        assertFalse(session.matches("ngôn ngữ", SpeechSession.Part.DEFINITION))
        assertFalse(session.complete(pending.generation))
    }

    @Test fun wordAndDefinitionAreIndependentReadingTargets() {
        val session = SpeechSession()
        session.begin("ngôn ngữ", SpeechSession.Part.WORD)
        assertTrue(session.matches("ngôn ngữ", SpeechSession.Part.WORD))
        assertFalse(session.matches("ngôn ngữ", SpeechSession.Part.DEFINITION))
        session.begin("ngôn ngữ", SpeechSession.Part.DEFINITION)
        assertTrue(session.matches("ngôn ngữ", SpeechSession.Part.DEFINITION))
        assertFalse(session.matches("ngôn ngữ", SpeechSession.Part.WORD))
    }
}

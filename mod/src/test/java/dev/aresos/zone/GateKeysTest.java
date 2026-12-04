package dev.aresos.zone;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class GateKeysTest {
    private static final GateKeys.Visit TERMINAL = new GateKeys.Visit("terminal", 41);
    private static final GateKeys.Visit NOTES = new GateKeys.Visit("notepad", 42);
    private static final int W = 17;
    private static final int OTHER = 33;
    private final List<Long> declined = new ArrayList<>();
    private final GateKeys gate = new GateKeys(declined::add);

    private static long ms(long milliseconds) { return milliseconds * 1_000_000; }

    @BeforeEach
    void enterWithWAlreadyHeld() {
        gate.keyDown(W);
        gate.enter(TERMINAL, 0);
    }

    @Test
    void stopsOnEntryAndWaitsForEveryKeyToBeUp() {
        assertEquals(TERMINAL, gate.stoppedVisit());
        gate.keyDown(OTHER);
        assertNull(gate.tick(ms(400), true));
        gate.keyUp(W, ms(500));
        assertNull(gate.tick(ms(800), true), "A non-movement key is still held");
        gate.keyUp(OTHER, ms(900));
        assertNull(gate.tick(ms(1099), true));
        assertEquals(TERMINAL, gate.tick(ms(1100), true));
        assertNull(gate.tick(ms(1500), true), "Only one request per visit");
    }

    @Test
    void aNewPressRestartsTheQuietPeriod() {
        gate.keyUp(W, ms(100));
        assertNull(gate.tick(ms(250), true));
        gate.keyDown(OTHER);
        gate.keyUp(OTHER, ms(280));
        gate.keyUp(W, ms(400)); // An unmatched release must not restart the quiet period.
        assertNull(gate.tick(ms(479), true));
        assertEquals(TERMINAL, gate.tick(ms(480), true));
    }

    @Test
    void aStuckKeyOnlyDelaysTheRequestForThreeSeconds() {
        assertNull(gate.tick(ms(2999), true));
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
    }

    @Test
    void keysSuppressedDuringTheStopCannotResumeWalkingOnRepeat() {
        gate.keyDown(OTHER);
        assertTrue(gate.blocksMovement(OTHER));
        gate.cancelWaiting();
        assertTrue(gate.blocksMovement(W));
        assertTrue(gate.blocksMovement(OTHER));
        gate.keyUp(W, ms(1000));
        assertFalse(gate.blocksMovement(W));
        gate.focusLost();
        gate.keyDown(OTHER);
        assertFalse(gate.blocksMovement(OTHER), "A fresh press works even if the release went to another window");
    }

    @Test
    void movementResumesFiveSecondsAfterTheRequest() {
        gate.keyUp(W, ms(1000));
        assertEquals(TERMINAL, gate.tick(ms(1200), true));
        assertNull(gate.tick(ms(6199), true));
        assertEquals(TERMINAL, gate.stoppedVisit());
        assertNull(gate.tick(ms(6200), true));
        assertNull(gate.stoppedVisit());
        assertTrue(declined.isEmpty(), "A slow app still owns its visit");
    }

    @Test
    void escapeCancelsTheWaitAndConsumesThePress() {
        assertTrue(gate.cancelWaiting());
        assertFalse(gate.cancelWaiting());
        assertDeclined();
    }

    @Test
    void escapeAfterTheRequestLeavesTheVisitAlone() {
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
        assertFalse(gate.cancelWaiting());
        assertEquals(TERMINAL, gate.stoppedVisit());
        assertTrue(declined.isEmpty());
    }

    @Test
    void deathOrBuildModeCancelsBeforeRequestingEvenAtTheDeadline() {
        assertNull(gate.tick(ms(3000), false));
        assertDeclined();
    }

    @Test
    void deathOrBuildModeEndsTheStopAfterARequest() {
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
        assertNull(gate.tick(ms(3100), false));
        assertDeclined();
        gate.keyDown(W);
        assertFalse(gate.blocksMovement(W));
    }

    @Test
    void leavingTheWorldCancelsTheWait() {
        gate.leaveWorld();
        assertDeclined();
    }

    @Test
    void focusLossBeforeRequestCancelsTheWaitAndForgetsTheKeys() {
        gate.focusLost();
        assertDeclined();
        gate.enter(NOTES, ms(5000));
        assertEquals(NOTES, gate.tick(ms(5200), true));
    }

    @Test
    void focusLossAfterRequestReleasesMovementAndKeepsTheVisit() {
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
        gate.focusLost();
        assertNull(gate.stoppedVisit());
        assertTrue(declined.isEmpty());
    }

    @Test
    void onlyFailureOfTheCurrentRequestReleasesMovement() {
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
        gate.launchFailed(NOTES.number());
        assertEquals(TERMINAL, gate.stoppedVisit());
        gate.launchFailed(TERMINAL.number());
        assertDeclined();
    }

    @Test
    void aSecondPayloadWhileWaitingDeclinesBothVisits() {
        assertFalse(gate.enter(NOTES, ms(200)));
        assertNull(gate.stoppedVisit());
        assertNull(gate.tick(ms(4000), true));
        assertEquals(List.of(TERMINAL.number(), NOTES.number()), declined);
    }

    @Test
    void aSecondPayloadAfterRequestStillHasToWaitForItsOwnQuietPeriod() {
        assertEquals(TERMINAL, gate.tick(ms(3000), true));
        assertTrue(gate.enter(NOTES, ms(3100)));
        assertFalse(gate.launchFailed(TERMINAL.number()));
        assertEquals(NOTES, gate.stoppedVisit());
        gate.keyUp(W, ms(3200));
        assertNull(gate.tick(ms(3399), true));
        assertEquals(NOTES, gate.tick(ms(3400), true));
        assertTrue(declined.isEmpty());
    }

    private void assertDeclined() {
        assertNull(gate.stoppedVisit());
        assertNull(gate.tick(ms(4000), true));
        assertEquals(List.of(TERMINAL.number()), declined);
    }
}

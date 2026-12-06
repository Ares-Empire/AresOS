package dev.aresos.focus;

import dev.aresos.config.LookMode;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

import static dev.aresos.config.LookMode.CLASSIC;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class JoinCaptureTest {
    private final Object world = new Object();
    private final JoinCapture<Object> capture = new JoinCapture<>();

    @Test void refusesThenTakesExactlyOnce() {
        assertFalse(takeWhenReady());
        owe();
        assertTrue(takeWhenReady());
        assertFalse(takeWhenReady());
    }

    @Test void waitsForTheCaptureGuard() {
        owe();
        assertFalse(capture.take(world, false, false, CLASSIC, true, false));
        assertTrue(takeWhenReady());
    }

    @Test void waitsForTheWindowToBeActive() {
        owe();
        assertFalse(capture.take(world, false, false, CLASSIC, false, true));
        assertTrue(takeWhenReady());
    }

    @Test void refusesToOweAFreePointer() {
        capture.refused(world, true, CLASSIC);
        assertFalse(takeWhenReady());
    }

    @ParameterizedTest
    @EnumSource(value = LookMode.class, names = {"CLICK", "EDGE"})
    void refusesToOweInAnotherLookMode(LookMode look) {
        capture.refused(world, false, look);
        assertFalse(takeWhenReady());
    }

    @Test void dropsWhenAScreenOpens() {
        owe();
        assertFalse(capture.take(world, true, false, CLASSIC, true, true));
        assertFalse(takeWhenReady());
    }

    @Test void dropsWhenAnAppComesInFront() {
        owe();
        assertFalse(capture.take(world, false, true, CLASSIC, true, true));
        assertFalse(takeWhenReady());
    }

    @Test void dropsWhenLeavingTheWorld() {
        owe();
        assertFalse(capture.take(null, false, false, CLASSIC, true, true));
        assertFalse(takeWhenReady());
    }

    @Test void dropsWhenAnotherWorldReplacesIt() {
        owe();
        var next = new Object();
        assertFalse(capture.take(next, false, false, CLASSIC, true, true));
        capture.refused(next, false, CLASSIC);
        assertTrue(capture.take(next, false, false, CLASSIC, true, true));
    }

    @ParameterizedTest
    @EnumSource(value = LookMode.class, names = {"CLICK", "EDGE"})
    void dropsWhenTheLookModeChanges(LookMode look) {
        owe();
        assertFalse(capture.take(world, false, false, look, true, true));
        assertFalse(takeWhenReady());
    }

    @Test void cancelsForFocusLossReleaseOrOtherCaptureBeforeTheTick() {
        owe();
        capture.cancel();
        assertFalse(takeWhenReady());
    }

    private void owe() {
        capture.refused(world, false, CLASSIC);
        assertTrue(capture.pending());
    }

    private boolean takeWhenReady() {
        return capture.take(world, false, false, CLASSIC, true, true);
    }
}

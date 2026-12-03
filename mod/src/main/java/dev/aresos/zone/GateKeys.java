package dev.aresos.zone;

import java.util.HashSet;
import java.util.Set;
import java.util.function.LongConsumer;

/** Holds movement through a walk-in launch, independently of the visit's eventual return teleport. */
public final class GateKeys {
    private static final long QUIET_NANOS = 200_000_000L;
    private static final long WAIT_NANOS = 3_000_000_000L;
    private static final long STOP_NANOS = 5_000_000_000L;

    public record Visit(String app, long number) { }

    private final LongConsumer declined;
    private final Set<Integer> down = new HashSet<>();
    private final Set<Integer> suppressed = new HashSet<>();
    private Visit stopped;
    private boolean requested;
    private long since;
    private long quietSince;

    public GateKeys(LongConsumer declined) {
        this.declined = declined;
    }

    public boolean enter(Visit visit, long now) {
        if (cancelWaiting()) {
            declined.accept(visit.number());
            return false;
        }
        stopped = visit;
        requested = false;
        since = quietSince = now;
        suppressed.addAll(down);
        return true;
    }

    public Visit stoppedVisit() { return stopped; }

    /** A fresh press can follow a release that went to another window. */
    public void keyDown(int key) {
        down.add(key);
        if (stopped != null) suppressed.add(key);
        else suppressed.remove(key);
    }

    public void keyUp(int key, long now) {
        suppressed.remove(key);
        if (down.remove(key) && down.isEmpty()) quietSince = now;
    }

    /** A held key must not restart movement through auto-repeat or a mouse regrab. */
    public boolean blocksMovement(int key) {
        return stopped != null || suppressed.contains(key);
    }

    public Visit tick(long now, boolean live) {
        if (stopped == null) return null;
        if (requested) {
            if (now - since >= STOP_NANOS) stopped = null;
        } else if (!live) {
            cancelWaiting();
        } else if (now - since >= WAIT_NANOS || down.isEmpty() && now - quietSince >= QUIET_NANOS) {
            requested = true;
            since = now;
            return stopped;
        }
        return null;
    }

    public boolean cancelWaiting() {
        if (stopped == null || requested) return false;
        decline();
        return true;
    }

    public void leaveWorld() {
        cancelWaiting();
        stopped = null;
    }

    public void focusLost() {
        down.clear();
        leaveWorld();
    }

    public boolean launchFailed(long visit) {
        if (stopped == null || !requested || stopped.number() != visit) return false;
        decline();
        return true;
    }

    private void decline() {
        long visit = stopped.number();
        stopped = null;
        declined.accept(visit);
    }
}

package dev.aresos.focus;

import dev.aresos.config.LookMode;

/** A one-shot retry for the classic mouse grab refused at the end of a world join. */
public final class JoinCapture<W> {
    private W owedTo;

    public void refused(W world, boolean freePointer, LookMode look) {
        if (world != null && !freePointer && look == LookMode.CLASSIC) owedTo = world;
    }

    public boolean pending() {
        return owedTo != null;
    }

    public boolean take(W world, boolean screenOpen, boolean appInFront, LookMode look,
                        boolean windowActive, boolean captureAllowed) {
        if (world != owedTo || screenOpen || appInFront || look != LookMode.CLASSIC) cancel();
        if (!pending() || !windowActive || !captureAllowed) return false;
        cancel();
        return true;
    }

    public void cancel() {
        owedTo = null;
    }
}

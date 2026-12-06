package dev.aresos.client;

import dev.aresos.focus.JoinCapture;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayConnectionEvents;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;

/** Client thread only. Only the loading screen of a new play connection can owe a grab. */
public final class WorldJoinCapture {
    private static final JoinCapture<ClientLevel> CAPTURE = new JoinCapture<>();
    private static ClientPacketListener joining;
    private static boolean closingJoinScreen;

    private WorldJoinCapture() { }

    static void register() {
        ClientPlayConnectionEvents.JOIN.register((handler, sender, client) -> {
            cancel();
            joining = handler;
        });
        ClientPlayConnectionEvents.DISCONNECT.register((handler, client) -> {
            joining = null;
            cancel();
        });
        ClientTickEvents.END_CLIENT_TICK.register(WorldJoinCapture::tick);
    }

    public static void closeLoadingScreen(Minecraft client, Runnable close) {
        if (joining == null || joining != client.getConnection()) {
            close.run();
            return;
        }
        joining = null;
        closingJoinScreen = true;
        try {
            close.run();
        } finally {
            closingJoinScreen = false;
        }
    }

    public static void refused(Minecraft client, boolean freePointer) {
        if (closingJoinScreen && !client.mouseHandler.isMouseGrabbed() && !screenOpen(client)
                && !HomeScreen.appInFront() && HomeScreen.active(client)) {
            CAPTURE.refused(client.level, freePointer, LookSetting.mode());
        }
    }

    /** Screens and app focus already release the mouse. Even a release of a free pointer cancels the retry. */
    public static void cancel() {
        CAPTURE.cancel();
    }

    private static boolean screenOpen(Minecraft client) {
        return client.gui.screen() != null || client.gui.overlay() != null;
    }

    private static void tick(Minecraft client) {
        if (CAPTURE.pending() && CAPTURE.take(HomeScreen.active(client) ? client.level : null,
                screenOpen(client), HomeScreen.appInFront(), LookSetting.mode(), client.isWindowActive(),
                WorldCapture.allowed(client))) {
            client.mouseHandler.grabMouse();
        }
    }
}

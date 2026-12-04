package dev.aresos.client;

import com.mojang.blaze3d.platform.InputConstants;
import dev.aresos.AresOs;
import dev.aresos.client.mixin.GateHudAccess;
import dev.aresos.client.mixin.GateKeyMappingAccess;
import dev.aresos.client.mixin.GatePlayerAccess;
import dev.aresos.zone.GateKeys;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.ToggleKeyMapping;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.network.chat.Component;
import org.lwjgl.glfw.GLFW;

/** The client thread's input and HUD for a walk-in visit. */
public final class WalkInClient {
    private static final GateKeys KEYS = new GateKeys(visit -> AresOsClient.reportZone(visit, false));
    private static Component opening;
    private static boolean consumedEscape;

    private WalkInClient() { }

    static void enter(Minecraft client, String appId, long visit) {
        if (KEYS.enter(new GateKeys.Visit(appId, visit), System.nanoTime())) {
            for (var key : ClickToLook.movementKeys(client)) release(key);
            release(client.options.keySprint);
            var player = client.player;
            player.input.tick();
            ((GatePlayerAccess) player).aresos$autoJumpTime(0);
            player.setSprinting(false);
            player.setDeltaMovement(player.getDeltaMovement().multiply(0, 1, 0));
            var app = AresOs.app(appId);
            opening = Component.literal("Opening " + (app == null ? appId : app.name()) + "…");
        }
        updateHud(client);
    }

    static boolean live(Minecraft client) {
        return AppsScreen.active(client) && client.player.isAlive() && !ModeSwitchClient.pending();
    }

    static boolean stopped() {
        return KEYS.stoppedVisit() != null;
    }

    static GateKeys.Visit tick(Minecraft client) {
        boolean live = live(client);
        if (!live) AresOsClient.cancelWalkInReturn();
        if (KEYS.stoppedVisit() == null) return null;
        if (!client.getWindow().isFocused() || HomeScreen.active(client) && HomeScreen.appInFront()) {
            focusLost(client);
            return null;
        }
        var ready = KEYS.tick(System.nanoTime(), live);
        updateHud(client);
        return ready;
    }

    public static boolean key(Minecraft client, int action, KeyEvent event) {
        int key = keyboardId(InputConstants.getKey(event));
        if (action == GLFW.GLFW_RELEASE) KEYS.keyUp(key, System.nanoTime());
        if (action == GLFW.GLFW_PRESS) KEYS.keyDown(key);
        if (!event.isEscape()) return false;
        if (action == GLFW.GLFW_RELEASE) consumedEscape = false;
        if (action == GLFW.GLFW_PRESS) {
            consumedEscape = KEYS.cancelWaiting();
            if (consumedEscape) updateHud(client);
        }
        return consumedEscape;
    }

    static boolean blocksKeyboardMovement(KeyEvent event) {
        return KEYS.blocksMovement(keyboardId(InputConstants.getKey(event)));
    }

    /** Includes the key states vanilla restores when it grabs the mouse or closes a screen. */
    public static boolean blocksMovement(KeyMapping mapping, InputConstants.Key key) {
        boolean blocked = key.getType() == InputConstants.Type.MOUSE
                ? KEYS.stoppedVisit() != null : KEYS.blocksMovement(keyboardId(key));
        if (!blocked) return false;
        var client = Minecraft.getInstance();
        if (mapping == client.options.keySprint) return true;
        for (var movement : ClickToLook.movementKeys(client)) if (movement == mapping) return true;
        return false;
    }

    public static void focusLost(Minecraft client) {
        KEYS.focusLost();
        updateHud(client);
    }

    public static void leaveWorld(Minecraft client) {
        AresOsClient.cancelWalkInReturn();
        KEYS.leaveWorld();
        updateHud(client);
    }

    static void cancelWaiting(Minecraft client) {
        if (KEYS.cancelWaiting()) updateHud(client);
    }

    static boolean launchFailed(Minecraft client, long visit) {
        boolean ended = KEYS.launchFailed(visit);
        if (ended) updateHud(client);
        return ended;
    }

    private static int keyboardId(InputConstants.Key key) {
        return key.getType() == InputConstants.Type.SCANCODE ? ~key.getValue() : key.getValue();
    }

    private static void release(KeyMapping key) {
        // Consume any state a screen saved just before the payload, as well as the current toggle.
        if (key instanceof ToggleKeyMapping toggle) toggle.shouldRestoreStateOnScreenClosed();
        ((GateKeyMappingAccess) key).aresos$setDownDirectly(false);
        while (key.consumeClick()) { }
    }

    private static void updateHud(Minecraft client) {
        if (opening == null) return;
        var hud = client.gui.hud;
        if (KEYS.stoppedVisit() != null) {
            hud.setOverlayMessage(opening, false);
        } else {
            var access = (GateHudAccess) hud;
            if (access.aresos$gateOverlayMessage() == opening) access.aresos$gateOverlayTime(0);
            opening = null;
        }
    }
}

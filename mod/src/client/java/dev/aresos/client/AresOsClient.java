package dev.aresos.client;

import com.mojang.blaze3d.platform.InputConstants;
import dev.aresos.AresOs;
import dev.aresos.client.launch.AppLauncher;
import dev.aresos.client.launch.LinuxAppLauncher;
import dev.aresos.client.launch.WindowsAppLauncher;
import dev.aresos.focus.FocusReturn;
import dev.aresos.zone.ZoneLaunchPayload;
import dev.aresos.zone.ZoneReturnPayload;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keymapping.v1.KeyMappingHelper;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;
import org.lwjgl.glfw.GLFW;

import java.util.Locale;
import java.util.Objects;

public final class AresOsClient implements ClientModInitializer {
    private enum LaunchAction { BRING_BACK, WORLD_SCREEN, NEW_WINDOW }
    public static final FocusReturn FOCUS_RETURN = new FocusReturn();
    private static long zoneFocusToken;
    private static long zoneVisit;
    // Focus tokens of launches that may still fail later, by request ID; bounded, client thread only.
    private static final java.util.Map<String, Long> LATE_TOKENS = new java.util.LinkedHashMap<>() {
        @Override protected boolean removeEldestEntry(java.util.Map.Entry<String, Long> eldest) { return size() > 32; }
    };
    private static KeyMapping modeToggle;
    private static AppLauncher launcher = System.getProperty("os.name").toLowerCase(Locale.ROOT).startsWith("windows")
            ? new WindowsAppLauncher() : new LinuxAppLauncher(AresOs::shell);

    /** Allows client game tests to substitute a launcher without ever starting a real app. */
    public static AppLauncher replaceLauncher(AppLauncher replacement) {
        AppLauncher previous = launcher;
        launcher = Objects.requireNonNull(replacement);
        return previous;
    }

    @Override
    public void onInitializeClient() {
        HomeButton.register();
        HomeSwitch.register();
        AppsScreen.register();
        WorldSearchScreen.register();
        IconReload.register(dev.aresos.item.MyAppsGame.icons());
        if (AresOs.shell() != null) ShellFocusClient.register(AresOs.shell());
        // Package 46: the supervisor's lifecycle channel saves the world on request, only where the supervisor asked
        // for it (ARESOS_DESKTOP_LIFECYCLE=1). Its own connection, so a dead app helper can't stop saving.
        WorldSaves.INSTANCE.register();
        var lifecycle = dev.aresos.shell.LifecycleClient.fromEnvironment(System.getenv(), WorldSaves.INSTANCE,
                dev.aresos.shell.LifecycleClient.Settings.DEFAULT);
        if (lifecycle != null) lifecycle.start();
        ClientPlayNetworking.registerGlobalReceiver(dev.aresos.mode.ModeSwitchStatePayload.TYPE,
                (payload, context) -> ModeSwitchClient.receive(payload));
        ClientPlayNetworking.registerGlobalReceiver(ZoneLaunchPayload.TYPE, (payload, context) -> {
            var client = context.client();
            // A remote Minecraft server must never be able to auto-launch local programs.
            if (acceptsAppCommands(client) && payload.visit() == 0) {
                launch(payload.app(), 0, LaunchAction.BRING_BACK, null);
            } else if (AppsScreen.active(client)) {
                WalkInClient.enter(client, payload.app(), payload.visit());
            } else {
                reportZone(payload.visit(), false);
                // A logo he walked into must open or say why (package 40). Not for a remote server's packet.
                if (acceptsAppCommands(client)) {
                    var app = AresOs.app(payload.app());
                    message(client, "Couldn't open " + (app == null ? payload.app() : app.name())
                            + ": logos open in Live mode");
                }
            }
        });
        net.fabricmc.fabric.api.client.networking.v1.ClientPlayConnectionEvents.DISCONNECT.register((handler, client) -> {
            WalkInClient.leaveWorld(client);
            FOCUS_RETURN.reset();
            ModeSwitchClient.reset();
        });
        var category = KeyMapping.Category.register(AresOs.id("aresos"));
        var toggle = KeyMappingHelper.registerKeyMapping(new KeyMapping("key.aresos.switch_mode",
                InputConstants.Type.KEYSYM, GLFW.GLFW_KEY_G, category));
        modeToggle = toggle;
        // Package 37: H takes him home, as /home does. Changeable in Controls, under AresOS like G.
        var home = KeyMappingHelper.registerKeyMapping(new KeyMapping("key.aresos.home",
                InputConstants.Type.KEYSYM, GLFW.GLFW_KEY_H, category));
        ClientTickEvents.END_CLIENT_TICK.register(client -> {
            AppInput.endTick(client);
            HomeOnboarding.tick(client);
            while (toggle.consumeClick()) {
                if (client.gui.screen() == null) ModeSwitchClient.requestToggle();
            }
            while (home.consumeClick()) {
                // Only in an AresOS world and only with no screen open; F3+H is the game's own (advanced tooltips).
                if (client.player != null && client.gui.screen() == null && !debugModifierHeld(client) && acceptsAppCommands(client)
                        && ClientPlayNetworking.canSend(dev.aresos.world.HomeKeyPayload.TYPE)) {
                    ClientPlayNetworking.send(dev.aresos.world.HomeKeyPayload.INSTANCE);
                }
            }
            var visit = WalkInClient.tick(client);
            if (visit != null) launch(visit.app(), visit.number(), LaunchAction.BRING_BACK, null);
        });
        WorldJoinCapture.register();
    }

    /** Whether the debug key (F3 unless he changed it) is held: then H belongs to the game's F3+H. */
    static boolean debugModifierHeld(Minecraft client) {
        var modifier = client.options.keyDebugModifier;
        if (modifier.isDown()) return true;
        var key = KeyMappingHelper.getBoundKeyOf(modifier);
        return key.getType() == InputConstants.Type.KEYSYM && key.getValue() != InputConstants.UNKNOWN.getValue()
                && InputConstants.isKeyDown(client.getWindow(), key.getValue());
    }

    public static boolean repeatsSettingAction(Minecraft client, int action, net.minecraft.client.input.KeyEvent event) {
        // Buttons answer isSelection (Enter, keypad Enter and Space), so a held Space must be caught as well.
        if (action != GLFW.GLFW_REPEAT || !event.isSelection()) return false;
        var screen = client.gui.screen();
        // Enter or Space may have opened Home style on the press that started this repeat.
        return screen instanceof HomeStyleScreen
                || screen instanceof AresOsMenuScreen menu && menu.openAppsFocused()
                || screen instanceof WorldSearchScreen search && search.pictureFramed();
    }

    public static void modeKeyInMenu(Minecraft client, int action, net.minecraft.client.input.KeyEvent event) {
        if (action == GLFW.GLFW_PRESS && modeToggle != null && modeToggle.matches(event) && client.player != null
                && client.getSingleplayerServer() != null && dev.aresos.world.DesktopWorld.isEnabled(client.getSingleplayerServer())
                && (client.gui.screen() instanceof net.minecraft.client.gui.screens.inventory.AbstractContainerScreen<?>
                    || client.gui.screen() instanceof AppsScreen
                    || client.gui.screen() instanceof AresOsMenuScreen
                    || client.gui.screen() instanceof net.minecraft.client.gui.screens.PauseScreen)) {
            client.gui.hud.setOverlayMessage(Component.literal("Close the menu before switching AresOS mode"), false);
        }
    }

    /** The Build/Live key as registered (null before the client initialized), for the AresOS menu's hint. */
    static KeyMapping modeKey() { return modeToggle; }

    public static void discardModeToggle() {
        if (modeToggle != null) while (modeToggle.consumeClick()) { }
    }

    public static boolean acceptsAppCommands(Minecraft client) {
        return client.player != null && client.getSingleplayerServer() != null
                && dev.aresos.world.DesktopWorld.isEnabled(client.getSingleplayerServer());
    }

    public static void launch(String id) {
        launch(id, 0, LaunchAction.BRING_BACK, null);
    }

    /** From the search over the world (package 53d): as {@link #launch(String)}, on the screen that shows the world. */
    public static void launchOnWorldScreen(String id) {
        launch(id, 0, LaunchAction.WORLD_SCREEN, null);
    }

    public static boolean regainedFocus(Object screen) {
        boolean close = FOCUS_RETURN.regainedFocus(screen);
        long returned = FOCUS_RETURN.takeReturnedToken();
        if (returned != 0 && returned == zoneFocusToken) finishZone(true);
        return close;
    }

    /** The app helper gave the hub its focus back (AresOS); the GLFW focus path may already have done this. */
    static void returnedFromApp() {
        if (zoneVisit != 0) finishZone(true);
    }

    static void cancelWalkInReturn() {
        finishZone(false);
    }

    private static void finishZone(boolean returned) {
        if (zoneVisit == 0) return;
        if (!returned) FOCUS_RETURN.cancel(zoneFocusToken);
        if (returned || !WalkInClient.launchFailed(Minecraft.getInstance(), zoneVisit)) reportZone(zoneVisit, returned);
        zoneVisit = 0;
        zoneFocusToken = 0;
    }

    static void reportZone(long visit, boolean returned) {
        if (ClientPlayNetworking.canSend(ZoneReturnPayload.TYPE))
            ClientPlayNetworking.send(new ZoneReturnPayload(visit, returned));
    }

    static void launchFromPointer(String id, boolean newWindow, Runnable opened) {
        launch(id, 0, newWindow ? LaunchAction.NEW_WINDOW : LaunchAction.BRING_BACK, opened);
    }

    private static void launch(String id, long visit, LaunchAction action, Runnable opened) {
        Minecraft client = Minecraft.getInstance();
        if (visit == 0) WalkInClient.cancelWaiting(client);
        finishZone(false);
        zoneVisit = visit;
        var app = AresOs.app(id);
        if (app == null) {
            finishZone(false);
            message(client, "Unknown AresOS app");
            return;
        }
        long token = FOCUS_RETURN.arm(System.nanoTime());
        zoneFocusToken = visit == 0 ? 0 : token;
        try {
            var launch = switch (action) {
                case BRING_BACK -> launcher.launchTracked(app);
                case WORLD_SCREEN -> launcher.launchOnWorldScreen(app);
                case NEW_WINDOW -> launcher.launchNewWindow(app);
            };
            launch.whenComplete((requestId, error) -> {
                if (error == null && requestId != null) client.execute(() -> LATE_TOKENS.put(requestId, token));
                if (error != null) {
                    client.execute(() -> {
                        FOCUS_RETURN.cancel(token);
                        if (zoneFocusToken == token) finishZone(false);
                        message(client, "Couldn't open " + app.name() + failureDetail(error));
                    });
                    AresOs.LOGGER.warn("Could not launch app {}", id, error);
                }
                if (error == null && opened != null) client.execute(opened);
            });
        } catch (RuntimeException error) {
            FOCUS_RETURN.cancel(token);
            if (zoneFocusToken == token) finishZone(false);
            message(client, "Couldn't open " + app.name() + failureDetail(error));
            AresOs.LOGGER.warn("Could not launch app {}", id, error);
        }
    }

    /**
     * AresOS without window tracking: a launch that already counted as opened failed after all. Only that launch's
     * focus return and logo visit end; another launch of the same app is left alone.
     */
    public static void launchFailedLater(String requestId, String id, String reason) {
        var client = Minecraft.getInstance();
        Long token = requestId == null ? null : LATE_TOKENS.remove(requestId);
        if (token != null) {
            FOCUS_RETURN.cancel(token);
            if (zoneFocusToken == token) finishZone(false);
        }
        var app = AresOs.app(id);
        message(client, "Couldn't open " + (app == null ? id : app.name()) + ": " + reason);
    }

    /** Windows keeps its plain message; on AresOS the helper's reason says what to fix. */
    private static String failureDetail(Throwable error) {
        return launcher instanceof LinuxAppLauncher ? ": " + LinuxAppLauncher.reason(error) : "";
    }

    /**
     * Why an app did not open (package 40): over the hotbar as before, and as a line in the chat, which stays. The
     * line over the hotbar is gone after three seconds, and a launch can fail half a minute after he walked in.
     */
    private static void message(Minecraft client, String text) {
        if (client.player == null) return;
        client.gui.hud.setOverlayMessage(Component.literal(text), false);
        client.gui.hud.getChat().addClientSystemMessage(Component.literal(text));
    }
}

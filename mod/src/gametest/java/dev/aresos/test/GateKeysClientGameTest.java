package dev.aresos.test;

import dev.aresos.AresOs;
import dev.aresos.client.AresOsClient;
import dev.aresos.client.HomePointer;
import dev.aresos.client.HomeScreen;
import dev.aresos.client.LookSetting;
import dev.aresos.client.ShellFocusClient;
import dev.aresos.config.AppDefinition;
import dev.aresos.config.LookMode;
import dev.aresos.shell.ShellClient;
import dev.aresos.test.mixin.AppsTestAccess;
import dev.aresos.test.mixin.HudTestAccess;
import dev.aresos.test.mixin.KeyboardTestAccess;
import dev.aresos.test.mixin.MouseTestAccess;
import dev.aresos.test.mixin.WindowTestAccess;
import dev.aresos.zone.ZoneData;
import net.fabricmc.fabric.api.client.gametest.v1.FabricClientGameTest;
import net.fabricmc.fabric.api.client.gametest.v1.context.ClientGameTestContext;
import net.fabricmc.fabric.api.client.gametest.v1.context.TestSingleplayerContext;
import net.fabricmc.fabric.api.client.gametest.v1.screenshot.TestScreenshotOptions;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.worldselection.WorldCreationUiState;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.Vec3;

import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static dev.aresos.test.WalkInLogosClientGameTest.command;
import static dev.aresos.test.WalkInLogosClientGameTest.focusRoundTrip;
import static org.lwjgl.glfw.GLFW.*;

public final class GateKeysClientGameTest implements FabricClientGameTest {
    private static final int Y = 150;
    private static final Vec3 APPROACH = new Vec3(0, Y, 20.5);
    private static final AppDefinition TERMINAL = new AppDefinition("terminal", "Terminal",
            List.of("fixture-terminal"), "minecraft:paper", false);
    private static final KeyEvent W = new KeyEvent(GLFW_KEY_W, 17, 0);
    private static final KeyEvent S = new KeyEvent(GLFW_KEY_S, 31, 0);
    private static final List<KeyEvent> OTHER_MOVEMENT = List.of(
            new KeyEvent(GLFW_KEY_A, 30, 0), new KeyEvent(GLFW_KEY_D, 32, 0),
            S, new KeyEvent(GLFW_KEY_SPACE, 57, 0),
            new KeyEvent(GLFW_KEY_LEFT_SHIFT, 42, GLFW_MOD_SHIFT),
            new KeyEvent(GLFW_KEY_LEFT_CONTROL, 29, GLFW_MOD_CONTROL));
    private static final KeyEvent OTHER = new KeyEvent(GLFW_KEY_KP_0, 82, 0);

    @Override public void runTest(ClientGameTestContext context) {
        var previousApps = AresOs.apps();
        var result = new AtomicReference<CompletableFuture<Void>>();
        var calls = new AtomicInteger();
        var previousLauncher = context.computeOnClient(client -> AresOsClient.replaceLauncher(command -> {
            check(command.equals(TERMINAL.command()), "Unexpected launch: " + command);
            calls.incrementAndGet();
            return result.get();
        }));
        var failures = new ArrayList<AssertionError>();
        try (var world = context.worldBuilder().adjustSettings(settings ->
                settings.setGameMode(WorldCreationUiState.SelectedGameMode.SURVIVAL)).create()) {
            context.runOnClient(client -> {
                AppsTestAccess.aresos$setApps(List.of(TERMINAL));
                ((WindowTestAccess) (Object) client.getWindow()).aresos$setFocused(true);
                HomeScreen.forTests(true, true);
            });
            world.getConnection().waitForChunksRender();
            world.getServer().runOnServer(server -> {
                var level = world.getConnection().getServerLevel();
                for (int x = -24; x <= 24; x++) for (int z = -12; z <= 35; z++)
                    level.setBlock(new BlockPos(x, Y - 1, z), Blocks.GRASS_BLOCK.defaultBlockState(), 2);
            });
            faceGate(context, world);
            command(context, world, "aresos desktop on");
            command(context, world, "aresos logo terminal");
            var gate = world.getServer().computeOnServer(server -> ZoneData.get(server).zones().getFirst());
            check(gate.gate().isPresent(), "The fixture must be a built gate");

            for (var look : LookMode.values()) {
                context.runOnClient(client -> LookSetting.forTests(look));
                for (boolean fail : new boolean[]{false, true}) {
                    int before = calls.get();
                    var completion = new CompletableFuture<Void>();
                    result.set(completion);
                    boolean passed = false;
                    try {
                        faceGate(context, world);
                        walkIn(context, calls, before, gate.exit().position(), completion, look, fail);
                        passed = true;
                        AresOs.LOGGER.info("384a {} {} passed", look, fail ? "failure" : "focus return");
                    } catch (AssertionError error) {
                        failures.add(error);
                        AresOs.LOGGER.error("384a {} {} failed", look, fail ? "failure" : "focus return", error);
                    } finally {
                        context.runOnClient(client -> {
                            key(client, GLFW_RELEASE, W);
                            key(client, GLFW_RELEASE, OTHER);
                            for (var event : OTHER_MOVEMENT) key(client, GLFW_RELEASE, event);
                            if (fail) completion.completeExceptionally(new IOException("Fixture launch failure"));
                            else completion.complete(null);
                        });
                        if (!passed && calls.get() > before && !fail) focusRoundTrip(context, true);
                    }
                }
            }
        } finally {
            context.runOnClient(client -> {
                HomeScreen.forTests(null, null);
                AppsTestAccess.aresos$setApps(previousApps);
                AresOsClient.replaceLauncher(previousLauncher);
            });
        }
        if (!failures.isEmpty()) {
            var failure = new AssertionError("384a gate keyboard scenarios failed: " + failures.size());
            failures.forEach(failure::addSuppressed);
            throw failure;
        }
    }

    private static void walkIn(ClientGameTestContext context, AtomicInteger calls, int before, Vec3 exit,
                               CompletableFuture<Void> completion, LookMode look, boolean fail) {
        context.runOnClient(client -> key(client, GLFW_PRESS, W));
        context.waitFor(client -> opening(client) || calls.get() > before, 100);
        check(calls.get() == before, "The app was asked for with W still held");
        var stopped = context.computeOnClient(client -> {
            check(client.gui.screen() == null, "The gate opened a screen");
            check("Opening Terminal…".equals(overlay(client)), "The gate did not name the app above the hotbar");
            check(!client.options.keyUp.isDown() && !client.player.isSprinting(), "Walking did not release on entry");
            for (var event : OTHER_MOVEMENT) key(client, GLFW_PRESS, event);
            key(client, GLFW_REPEAT, W);
            return client.player.position();
        });
        context.waitTicks(4);
        context.runOnClient(client -> {
            check(calls.get() == before, "The app was asked for while walking keys were still held");
            check(motionless(client, stopped), "A movement key moved the player while stopped");
            var options = client.options;
            check(!options.keyUp.isDown() && !options.keyDown.isDown() && !options.keyLeft.isDown()
                    && !options.keyRight.isDown() && !options.keyJump.isDown() && !options.keyShift.isDown()
                    && !options.keySprint.isDown(), "A movement binding went down during the stop");
            key(client, GLFW_PRESS, OTHER);
            key(client, GLFW_RELEASE, W);
            for (var event : OTHER_MOVEMENT) key(client, GLFW_RELEASE, event);
        });
        context.waitTicks(5);
        check(calls.get() == before, "A held non-movement key did not delay the request");
        long released = context.computeOnClient(client -> {
            key(client, GLFW_RELEASE, OTHER);
            return System.nanoTime();
        });
        context.waitFor(client -> calls.get() != before, 100);
        check(System.nanoTime() - released >= 200_000_000L, "The request followed release in less than 200 ms");
        check(calls.get() == before + 1, "The gate requested more than one launch");

        // A release during the post-request stop must reach the game too.
        context.runOnClient(client -> {
            key(client, GLFW_PRESS, W);
            check(!client.options.keyUp.isDown(), "W was accepted before focus or failure");
            key(client, GLFW_RELEASE, W);
        });
        if (fail) {
            context.runOnClient(client -> completion.completeExceptionally(new IOException("Fixture launch failure")));
            context.waitFor(client -> "Couldn't open Terminal".equals(overlay(client)), 100);
            check(context.computeOnClient(client -> motionless(client, stopped)), "Failure teleported the player");
        } else {
            if (look == LookMode.CLASSIC) {
                context.runOnClient(client -> client.gui.hud.getChat().clearMessages(false));
                var screenshots = Path.of(System.getProperty("aresos.repoDir"), "reviews",
                        "384-home-findings", "screenshots");
                context.takeScreenshot(TestScreenshotOptions.of("384a-opening-terminal").withDestinationDir(screenshots));
            }
            if (look == LookMode.CLICK) {
                // Main's return accepts the click even though a slow app has yet to take focus.
                context.runOnClient(client -> {
                    client.mouseHandler.releaseMouse();
                    ((MouseTestAccess) (Object) client.mouseHandler).aresos$onMove(client.getWindow().handle(), 20, 20);
                    check(HomePointer.button(client, GLFW_MOUSE_BUTTON_LEFT, GLFW_PRESS), "Click should choose the world");
                    HomePointer.button(client, GLFW_MOUSE_BUTTON_LEFT, GLFW_RELEASE);
                });
                context.waitFor(client -> client.player.position().distanceToSqr(exit) < 0.01, 100);
            }
            context.runOnClient(client -> completion.complete(null));
            if (look == LookMode.EDGE) {
                context.runOnClient(client -> {
                    ShellFocusClient.apply(client, new ShellClient.Focus(false, "app_activated", "terminal", false));
                    ShellFocusClient.apply(client, new ShellClient.Focus(true, "app_closed", "terminal", true));
                });
            } else {
                focusRoundTrip(context, true);
            }
            context.waitFor(client -> client.player.position().distanceToSqr(exit) < 0.01, 100);
        }
        var resumed = context.computeOnClient(client -> client.player.position());
        context.waitTicks(5);
        check(context.computeOnClient(client -> motionless(client, resumed)), "A released key walked by itself");
        context.runOnClient(client -> key(client, GLFW_PRESS, S));
        try {
            context.waitFor(client -> client.player.getZ() > resumed.z + 0.2, 80);
        } finally {
            context.runOnClient(client -> key(client, GLFW_RELEASE, S));
        }
        check(calls.get() == before + 1, "Walking away launched the app again");
    }

    private static void faceGate(ClientGameTestContext context, TestSingleplayerContext world) {
        world.getServer().runOnServer(server -> {
            var player = world.getConnection().getServerPlayer();
            player.teleportTo(player.level(), APPROACH.x, APPROACH.y, APPROACH.z, Set.of(), 180, 0, false);
            player.setDeltaMovement(Vec3.ZERO);
        });
        context.waitFor(client -> client.player.position().distanceToSqr(APPROACH) < 0.01 && client.player.onGround());
    }

    private static boolean motionless(Minecraft client, Vec3 at) {
        return client.player.position().distanceToSqr(at) < 0.0001;
    }

    private static boolean opening(Minecraft client) {
        var text = overlay(client);
        return text != null && text.startsWith("Opening ") && text.endsWith("…");
    }

    private static String overlay(Minecraft client) {
        var hud = (HudTestAccess) client.gui.hud;
        var text = hud.aresos$overlayMessage();
        return hud.aresos$overlayTime() > 0 && text != null ? text.getString() : null;
    }

    private static void key(Minecraft client, int action, KeyEvent event) {
        ((KeyboardTestAccess) (Object) client.keyboardHandler).aresos$keyPress(client.getWindow().handle(), action, event);
    }

    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
}

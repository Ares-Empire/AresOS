package dev.aresos.test;

import dev.aresos.AresOs;
import dev.aresos.client.AresOsMenuScreen;
import dev.aresos.client.HomeScreen;
import dev.aresos.client.ShellFocusClient;
import dev.aresos.client.WorldCapture;
import dev.aresos.test.WorldKeepsPointerClientGameTest.Rig;
import dev.aresos.test.mixin.WindowTestAccess;
import dev.aresos.world.DesktopWorld;
import net.fabricmc.fabric.api.client.gametest.v1.FabricClientGameTest;
import net.fabricmc.fabric.api.client.gametest.v1.context.ClientGameTestContext;
import net.fabricmc.fabric.api.client.gametest.v1.world.TestWorldSave;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static java.nio.file.StandardCopyOption.REPLACE_EXISTING;
import static dev.aresos.test.WorldKeepsPointerClientGameTest.captured;
import static dev.aresos.test.WorldKeepsPointerClientGameTest.released;
import static dev.aresos.test.WorldKeepsPointerClientGameTest.xFocused;

/** A real desktop save joins with its loading-screen grab blocked in both the simulated and native paths. */
public final class FirstClickClientGameTest implements FabricClientGameTest {
    @Override public void runTest(ClientGameTestContext context) {
        TestWorldSave save;
        try (var world = context.worldBuilder().create()) {
            save = world.getWorldSave();
            world.getServer().runOnServer(server -> DesktopWorld.setEnabled(server, true));
        }
        var failures = new ArrayList<String>();
        try (var rig = new Rig(context)) {
            context.runOnClient(client -> {
                HomeScreen.forTests(true, true);
                ((WindowTestAccess) (Object) client.getWindow()).aresos$setFocused(true);
            });
            simulated(context, save, failures);
            if (rig.enabled) nativeJoin(context, save, rig, failures);
            check(failures.isEmpty(), String.join("\n", failures));
        } finally {
            context.runOnClient(client -> {
                client.mouseHandler.releaseMouse();
                HomeScreen.forTests(null, null);
                ((WindowTestAccess) (Object) client.getWindow()).aresos$setFocused(true);
            });
        }
    }

    private static void simulated(ClientGameTestContext context, TestWorldSave save, List<String> failures) {
        context.runOnClient(client -> WorldCapture.forTests(false, false));
        try (var world = save.open()) {
            context.runOnClient(client -> check(HomeScreen.active(client) && client.gui.screen() == null
                    && client.isWindowActive() && !WorldCapture.allowed(client) && !client.mouseHandler.isMouseGrabbed(),
                    "The joined desktop world did not leave the pointer free outside the window"));
            context.runOnClient(client -> WorldCapture.forTests(true, false));
            context.waitTicks(4);
            boolean grabbed = context.computeOnClient(client -> client.mouseHandler.isMouseGrabbed());
            AresOs.LOGGER.info("403 simulated: hover captured without a click={}", grabbed);
            if (!grabbed) failures.add("Hover did not capture without a click after joining");
        }
        context.runOnClient(client -> WorldCapture.forTests(false, false));
        try (var world = save.open()) {
            context.runOnClient(client -> {
                check(!client.mouseHandler.isMouseGrabbed(), "The second join captured with the pointer outside");
                client.gui.setScreen(new AresOsMenuScreen());
                client.gui.screen().onClose();
                check(client.gui.screen() == null && !client.mouseHandler.isMouseGrabbed(),
                        "The menu did not close with the pointer free");
                WorldCapture.forTests(true, false);
            });
            context.waitTicks(4);
            check(context.computeOnClient(client -> !client.mouseHandler.isMouseGrabbed()),
                    "The world later captured after the AresOS menu closed");
            AresOs.LOGGER.info("403 simulated: opening and closing the menu canceled the retry");
        }
    }

    private static void nativeJoin(ClientGameTestContext context, TestWorldSave save, Rig rig, List<String> failures) {
        context.runOnClient(client -> WorldCapture.forTests(null, true));
        rig.start();
        rig.tool("max", "aresos-desktop");
        rig.tool("activate", "aresos-desktop");
        rig.restoreFocus();
        int[] box = rig.windowBox();
        rig.moveTo(box, 180, 120, "403 before mapping the probe on the world output");
        rig.openProbe();
        rig.input("abs " + (box[0] + box[2] / 2) + " " + (box[1] + box[3] / 2));
        rig.await(() -> rig.probe().contains("\"pointer_inside\": true"), "the probe over the world centre");
        rig.tool("activate", "aresos-desktop");
        rig.restoreFocus();
        rig.moveTo(box, 180, 120, "403 before mapping the cover on the world output");
        Process cover = null;
        try {
            Path coverDir = Files.createDirectories(rig.root.resolve("cover"));
            Files.copy(rig.root.resolve("env"), coverDir.resolve("env"), REPLACE_EXISTING);
            Path state = coverDir.resolve("probe.json");
            Files.deleteIfExists(state);
            cover = new ProcessBuilder("python3", "-I", rig.repo.resolve("reviews/328-look-around/rig/probe.py").toString(),
                    coverDir.toString(), "1280", "720", "aresos.cover")
                    .redirectErrorStream(true).redirectOutput(coverDir.resolve("cover.out").toFile()).start();
            rig.await(() -> coverState(state).contains("\"keyboard_focus\": true"), "the cover to map");
            rig.moveOffWorld(box, "403 after the cover mapped");
            rig.tool("activate", "aresos-desktop");
            rig.restoreFocus();
            rig.input("abs " + (box[0] + 180) + " " + (box[1] + 120));
            rig.await(() -> coverState(state).contains("\"pointer_inside\": true"), "the pointer on the cover");
            try (var world = save.open()) {
                context.runOnClient(client -> {
                    check(ShellFocusClient.readyWorld(client) != null && client.gui.screen() == null,
                            "The desktop world was not ready before removing the cover");
                    check(released(client) && xFocused(client) && client.isWindowActive() && !WorldCapture.allowed(client)
                                    && !WorldCapture.pointerOverWorld(client),
                            "Under the cover the ready world must have focus and be free with GLFW hover false");
                });
                check(coverState(state).contains("\"pointer_inside\": true"),
                        "The cover stopped receiving the pointer during join");
                long[] before = rig.counts();
                check(rig.count("button") == 0 && rig.count("axis") == 0 && rig.count("key") == 0,
                        "Input reached the probe during join: " + rig.probe());
                AresOs.LOGGER.info("403 rig: world ready with cover mapped, GLFW hover=false, capture=false, probe input=0");
                cover.destroy();
                check(cover.waitFor(5, TimeUnit.SECONDS), "The test cover did not exit");
                context.waitTicks(10);
                report(context, "cover removed, no motion");
                if (!context.computeOnClient(WorldKeepsPointerClientGameTest::captured)) {
                    rig.input("rel 16 0");
                    context.waitTicks(10);
                    report(context, "after one motion");
                }
                if (context.computeOnClient(WorldKeepsPointerClientGameTest::captured)) {
                    // Send input only after proving the world captured with no click.
                    rig.input("button left down");
                    context.waitTicks(2);
                    check(context.computeOnClient(client -> client.mouseHandler.isLeftPressed()),
                            "The world did not receive the click after capture");
                    rig.input("button left up");
                    int slot = context.computeOnClient(client -> client.player.getInventory().getSelectedSlot());
                    rig.input("scroll 15");
                    context.waitTicks(4);
                    check(context.computeOnClient(client -> client.player.getInventory().getSelectedSlot()) != slot,
                            "The world did not receive the scroll after capture");
                    long[] after = rig.counts();
                    check(Arrays.equals(before, after), "The hidden pointer reached the probe: " + rig.probe());
                    AresOs.LOGGER.info("403 rig: probe {} -> {} while the world received the click and scroll",
                            Arrays.toString(before), Arrays.toString(after));
                } else {
                    failures.add("The rig did not capture after the cover and one motion without a click");
                }
                context.runOnClient(client -> client.mouseHandler.releaseMouse());
                context.waitFor(client -> released(client) && WorldCapture.settled());
            }
        } catch (IOException error) { throw new UncheckedIOException(error); }
        catch (InterruptedException error) { Thread.currentThread().interrupt(); throw new AssertionError(error); }
        finally {
            if (cover != null && cover.isAlive()) cover.destroy();
        }
    }

    private static String coverState(Path path) {
        try { return Files.exists(path) ? Files.readString(path) : ""; }
        catch (IOException error) { throw new UncheckedIOException(error); }
    }

    private static void report(ClientGameTestContext context, String point) {
        context.runOnClient(client -> AresOs.LOGGER.info("403 rig: {}: GLFW hover={}, active={}, capture={}",
                point, WorldCapture.pointerOverWorld(client), client.isWindowActive(), captured(client)));
    }

    private static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }
}

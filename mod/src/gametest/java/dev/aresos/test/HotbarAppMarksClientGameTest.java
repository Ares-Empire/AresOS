package dev.aresos.test;

import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.systems.RenderSystem;
import dev.aresos.AresOs;
import dev.aresos.client.AresOsClient;
import dev.aresos.client.HomeScreen;
import dev.aresos.client.ModeSwitchClient;
import dev.aresos.item.AppItems;
import dev.aresos.shell.FakeHelper;
import dev.aresos.shell.ShellClient;
import dev.aresos.test.mixin.AppsTestAccess;
import net.fabricmc.fabric.api.client.gametest.v1.FabricClientGameTest;
import net.fabricmc.fabric.api.client.gametest.v1.context.ClientGameTestContext;
import net.fabricmc.fabric.api.client.gametest.v1.context.TestSingleplayerContext;
import net.minecraft.client.AttackIndicatorStatus;
import net.minecraft.client.CloudStatus;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.worldselection.WorldCreationUiState;
import net.minecraft.core.component.DataComponents;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.GameType;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

import static dev.aresos.test.WalkInLogosClientGameTest.command;

public final class HotbarAppMarksClientGameTest implements FabricClientGameTest {
    private static final List<String> IDS = List.of("front", "open", "minimized", "closed");
    private static final Identifier MODEL = Identifier.fromNamespaceAndPath("aresos-test", "hotbar-probe");
    private static final List<Map<String, Object>> OPEN = List.of(
            Map.of("id", "front", "windows", 2, "active", true, "hidden", false),
            Map.of("id", "open", "windows", 1, "active", false, "hidden", false),
            Map.of("id", "minimized", "windows", 2, "active", false, "hidden", true));
    // Armed and consumed on the render thread.
    private static Runnable closeDuringItem;
    private static boolean drawReviewBackground;
    private final List<String> errors = new ArrayList<>();

    @Override public void runTest(ClientGameTestContext context) {
        try {
            test(context);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        } catch (Exception e) {
            throw new AssertionError("Hotbar pixel fixture failed", e);
        }
        if (!errors.isEmpty()) throw new AssertionError("384c hotbar pixel checks failed:\n" + String.join("\n", errors));
        AresOs.LOGGER.info("384c hotbar pixels passed at scales 2, 3 and 4, including window closure and HUD guards");
    }

    private void test(ClientGameTestContext context) throws Exception {
        var oldShell = AresOs.shell();
        int oldScale = context.computeOnClient(client -> client.options.guiScale().get());
        var oldAttack = context.computeOnClient(client -> client.options.attackIndicator().get());
        var oldClouds = context.computeOnClient(client -> client.options.cloudStatus().get());
        int[] oldSize = context.computeOnClient(client -> new int[]{client.getWindow().getWidth(), client.getWindow().getHeight()});
        try (var helper = new FakeHelper(Files.createDirectories(Path.of("p384c")));
             var shell = helper.client(FakeHelper.fast())) {
            helper.minor = 3;
            var caps = new ArrayList<>(helper.capabilities);
            caps.add("apps_state");
            helper.capabilities = caps;
            shell.start();
            shell.awaitApps(Duration.ofSeconds(10));
            context.getInput().resizeWindow(1285, 961);
            context.runOnClient(client -> {
                AppsTestAccess.aresos$setShell(shell);
                HomeScreen.forTests(true, null);
                client.options.attackIndicator().set(AttackIndicatorStatus.OFF);
                client.options.cloudStatus().set(CloudStatus.OFF);
            });
            try (var world = context.worldBuilder().adjustSettings(settings -> {
                settings.setGameMode(WorldCreationUiState.SelectedGameMode.SURVIVAL);
                settings.setAllowCommands(true);
            }).create()) {
                command(context, world, "aresos desktop on");
                command(context, world, "time set noon");
                command(context, world, "weather clear");
                world.getConnection().waitForChunksRender();
                context.waitFor(HomeScreen::active);
                fixture(context, world);
                for (int scale : new int[]{2, 3, 4}) {
                    context.runOnClient(client -> {
                        client.options.guiScale().set(scale);
                        client.resizeGui();
                    });
                    states(context, helper, shell, List.of());
                    Frame plain = frame(context);
                    states(context, helper, shell, OPEN);
                    Frame marked = frame(context);
                    require(marked.scale == scale && marked.image.getWidth() % scale != 0
                            && marked.image.getHeight() % scale != 0, "Scale " + scale + " needs a non-divisible framebuffer");
                    colours(plain, marked);
                    if (scale == 4 && errors.isEmpty()) review(context);
                }
                guards(context, world, helper, shell);
            }
        } finally {
            context.getInput().resizeWindow(oldSize[0], oldSize[1]);
            context.runOnClient(client -> {
                AppsTestAccess.aresos$setShell(oldShell);
                HomeScreen.forTests(null, null);
                closeDuringItem = null;
                client.options.attackIndicator().set(oldAttack);
                client.options.cloudStatus().set(oldClouds);
                client.options.guiScale().set(oldScale);
                client.resizeGui();
            });
        }
    }

    private static void fixture(ClientGameTestContext context, TestSingleplayerContext world) {
        world.getServer().runOnServer(server -> {
            var player = world.getConnection().getServerPlayer();
            player.getInventory().clearContent();
            for (int slot = 0; slot < IDS.size(); slot++)
                player.getInventory().setItem(slot, item(IDS.get(slot), 1));
            player.setItemSlot(EquipmentSlot.OFFHAND, item("minimized", 1));
            player.inventoryMenu.broadcastChanges();
        });
        context.waitFor(client -> "closed".equals(client.player.getInventory().getItem(3).get(AppItems.APP_ID))
                && "minimized".equals(client.player.getOffhandItem().get(AppItems.APP_ID)));
        context.runOnClient(client -> {
            client.player.getInventory().setSelectedSlot(0);
            client.player.setXRot(-90);
            client.gui.hud.getChat().clearMessages(true);
            client.gui.toastManager().clear();
        });
    }

    private static ItemStack item(String id, int count) {
        var stack = new ItemStack(AppItems.APP);
        stack.set(AppItems.APP_ID, id);
        stack.set(DataComponents.ITEM_MODEL, MODEL);
        stack.set(DataComponents.MAX_STACK_SIZE, 64);
        stack.setCount(count);
        return stack;
    }

    private void colours(Frame plain, Frame marked) {
        String scale = " at scale " + marked.scale;
        int white = 0xffffff;
        int ground = 0x343215;
        int probe = plain.slot(3, 6, 6);
        require((probe & 255) > 180 && ((probe >> 16) & 255) < 120, "Test item model missing" + scale);
        double[] fills = {0.85, 0.30, 0.06, 0};
        double[] edges = {1, 0.75, 0.55, 0};
        for (int slot = 0; slot < 4; slot++) {
            double fill = fills[slot];
            double edge = edges[slot];
            String state = IDS.get(slot) + scale;
            int background = blend(plain.slot(slot, 2, 5), white, fill);
            near(slot == 2 ? blend(background, ground, 0.40) : background, marked.slot(slot, 2, 5), state + " fill");
            near(blend(plain.slot(slot, 1, 0), white, edge), marked.slot(slot, 1, 0), state + " edge");
            near(blend(probe, ground, slot == 2 ? 0.40 : 0), marked.slot(slot, 6, 6), state + " item");
            near(plain.slot(slot, 8, 17), marked.slot(slot, 8, 17), state + " below the slot");
        }
        for (int[] base : new int[][]{{0, 0, 1, 0}, {0, 15, 1, 0}, {0, 0, 0, 1}, {15, 0, 0, 1}}) {
            for (int i = 1; i < 15; i++) {
                int x = base[0] + i * base[2], y = base[1] + i * base[3];
                double dash = i % 4 < 2 ? 0.55 : 0.06;
                near(blend(plain.slot(2, x, y), white, dash),
                        marked.slot(2, x, y), "Minimized dash" + scale + " (" + x + ", " + y + ")");
            }
        }
        near(plain.slot(0, -1, 7), marked.slot(0, -1, 7), "Selected frame" + scale);
        near(plain.slot(0, 8, -1), marked.slot(0, 8, -1), "Selected frame top" + scale);
        near(plain.slot(0, -23, 6), marked.slot(0, -23, 6), "Offhand item" + scale);
        near(plain.slot(0, -28, 0), marked.slot(0, -28, 0), "Offhand edge" + scale);
        AresOs.LOGGER.info("384c sampled the four app states at scale {}", marked.scale);
    }

    private void guards(ClientGameTestContext context, TestSingleplayerContext world, FakeHelper helper,
                        ShellClient shell) throws IOException {
        states(context, helper, shell, List.of());
        Frame closed = frame(context);
        states(context, helper, shell, OPEN);
        Frame before = frame(context);
        Frame closing = closeDuringFrame(context, helper, shell);
        near(before.slot(2, 6, 6), closing.slot(2, 6, 6), "Item veil in the frame that received the close");
        near(before.slot(2, 5, 0), closing.slot(2, 5, 0), "Marked edge in the frame that received the close");
        Frame after = frame(context);
        require(before.slot(2, 6, 6) != after.slot(2, 6, 6), "Closing the last window did not remove the veil");
        near(closed.slot(2, 6, 6), after.slot(2, 6, 6), "Closed app item");
        near(closed.slot(2, 5, 0), after.slot(2, 5, 0), "Closed app edge");
        near(closed.slot(2, 2, 5), after.slot(2, 2, 5), "Closed app fill");
        states(context, helper, shell, OPEN);
        decorations(context, helper, shell);

        context.getInput().pressKey(InputConstants.KEY_F1);
        context.waitFor(client -> client.gui.hud.isHidden());
        Frame hidden = frame(context);
        states(context, helper, shell, List.of());
        Frame hiddenPlain = frame(context);
        for (int slot = 0; slot < 3; slot++) {
            near(hiddenPlain.slot(slot, 5, 0), hidden.slot(slot, 5, 0), "F1 edge");
            near(hiddenPlain.slot(slot, 6, 6), hidden.slot(slot, 6, 6), "F1 item");
        }
        context.getInput().pressKey(InputConstants.KEY_F1);
        context.waitFor(client -> !client.gui.hud.isHidden());

        context.getInput().pressKey(InputConstants.KEY_G);
        world.getConnection().waitForServerboundPackets();
        context.waitFor(client -> client.gameMode.getPlayerMode() == GameType.CREATIVE && !ModeSwitchClient.pending());
        world.getConnection().waitForServerboundPackets();
        fixture(context, world);
        unmarked(context, helper, shell, "Build");
        command(context, world, "aresos desktop off");
        context.waitFor(client -> !AresOsClient.acceptsAppCommands(client));
        world.getServer().runOnServer(server -> world.getConnection().getServerPlayer().setGameMode(GameType.SURVIVAL));
        context.waitFor(client -> client.gameMode.getPlayerMode() == GameType.SURVIVAL);
        fixture(context, world);
        unmarked(context, helper, shell, "Ordinary world");
    }

    private void decorations(ClientGameTestContext context, FakeHelper helper, ShellClient shell) throws IOException {
        states(context, helper, shell, List.of());
        Frame indicatorOff = frame(context);
        double attackSpeed = context.computeOnClient(client -> {
            var speed = client.player.getAttribute(Attributes.ATTACK_SPEED);
            double previous = speed.getBaseValue();
            speed.setBaseValue(0.01);
            client.player.resetAttackStrengthTicker();
            client.options.attackIndicator().set(AttackIndicatorStatus.HOTBAR);
            client.player.getInventory().getItem(2).setCount(8);
            return previous;
        });
        try {
            Frame plain = frame(context);
            // The black tip of the sword in the indicator's own picture. The row above it is empty.
            require(indicatorOff.slot(0, 199, 0) != 0, "The sky behind the attack indicator is black");
            near(0, plain.slot(0, 199, 0), "Attack indicator");
            states(context, helper, shell, OPEN);
            Frame marked = frame(context);
            near(plain.slot(0, 199, 0), marked.slot(0, 199, 0), "Attack indicator beside marked slots");
            int countPixels = 0;
            for (int x = 13; x < 17; x++) for (int y = 9; y < 17; y++) {
                if (plain.slot(2, x, y) != 0xffffff) continue;
                countPixels++;
                near(0xffffff, marked.slot(2, x, y), "Stack count above the veil");
            }
            require(countPixels > 0, "No count pixels sampled");
            context.runOnClient(client -> client.player.getCooldowns().addCooldown(
                    client.player.getInventory().getItem(2), 10000));
            Frame cooling = frame(context);
            near(blend(marked.slot(2, 6, 6), 0xffffff, 127.0 / 255), cooling.slot(2, 6, 6), "Cooldown above the veil");
        } finally {
            context.runOnClient(client -> {
                client.options.attackIndicator().set(AttackIndicatorStatus.OFF);
                client.player.getAttribute(Attributes.ATTACK_SPEED).setBaseValue(attackSpeed);
                var stack = client.player.getInventory().getItem(2);
                client.player.getCooldowns().removeCooldown(client.player.getCooldowns().getCooldownGroup(stack));
                stack.setCount(1);
            });
        }
    }

    private void unmarked(ClientGameTestContext context, FakeHelper helper, ShellClient shell, String label) throws IOException {
        states(context, helper, shell, List.of());
        Frame plain = frame(context);
        states(context, helper, shell, OPEN);
        Frame running = frame(context);
        for (int slot = 0; slot < 3; slot++) {
            near(plain.slot(slot, 5, 0), running.slot(slot, 5, 0), label + " edge");
            near(plain.slot(slot, 6, 6), running.slot(slot, 6, 6), label + " item");
            near(plain.slot(slot, 8, 17), running.slot(slot, 8, 17), label + " below the slot");
        }
    }

    private static void states(ClientGameTestContext context, FakeHelper helper, ShellClient shell,
                               List<Map<String, Object>> apps) throws IOException {
        helper.event("apps_state", Map.of("apps", apps));
        context.waitFor(client -> shell.appWindows().size() == apps.size());
    }

    private static Frame closeDuringFrame(ClientGameTestContext context, FakeHelper helper, ShellClient shell) {
        return frame(context, () -> {
            try {
                helper.event("apps_state", Map.of("apps", OPEN.subList(0, 2)));
                FakeHelper.await(() -> !shell.appWindows().containsKey("minimized"), "close during item extraction");
            } catch (IOException failure) {
                throw new UncheckedIOException(failure);
            } catch (InterruptedException failure) {
                Thread.currentThread().interrupt();
                throw new AssertionError("Interrupted while closing the app", failure);
            }
        });
    }

    public static void itemExtracted(ItemStack stack) {
        if (closeDuringItem == null || !"minimized".equals(stack.get(AppItems.APP_ID))) return;
        var close = closeDuringItem;
        closeDuringItem = null;
        close.run();
    }

    private static Frame frame(ClientGameTestContext context) {
        return frame(context, null);
    }

    private static Frame frame(ClientGameTestContext context, Runnable duringItem) {
        context.waitTicks(2);
        var result = new CompletableFuture<Frame>();
        context.runOnClient(client -> {
            var window = client.getWindow();
            int scale = window.getGuiScale();
            int x = window.getGuiScaledWidth() / 2 - 88;
            int y = window.getGuiScaledHeight() - 19;
            var renderer = client.gameRenderer;
            // Keep the close and the capture in the same extraction and render, even when the game is ticking fast.
            closeDuringItem = duringItem;
            try {
                renderer.update(DeltaTracker.ONE);
                renderer.extract(DeltaTracker.ONE, true);
                if (closeDuringItem != null) throw new AssertionError("The closing app's item did not extract");
                renderer.render(DeltaTracker.ONE, true);
                RenderSystem.getDevice().createCommandEncoder().submit();
                Screenshot.takeScreenshot(renderer.mainRenderTarget(), image -> {
                    try (image) {
                        var copy = new BufferedImage(image.getWidth(), image.getHeight(), BufferedImage.TYPE_INT_RGB);
                        copy.setRGB(0, 0, image.getWidth(), image.getHeight(), image.getPixels(), 0, image.getWidth());
                        result.complete(new Frame(copy, scale, x, y));
                    } catch (RuntimeException failure) {
                        result.completeExceptionally(failure);
                    }
                });
            } finally {
                closeDuringItem = null;
            }
        });
        context.waitFor(client -> result.isDone(), 100);
        return result.join();
    }

    private static void review(ClientGameTestContext context) throws IOException {
        // The pixel checks use the stock HUD. The published crop uses only the fixture's own art.
        context.runOnClient(client -> drawReviewBackground = true);
        Frame marked;
        try {
            marked = frame(context);
        } finally {
            context.runOnClient(client -> drawReviewBackground = false);
        }
        Path directory = Path.of(System.getProperty("aresos.repoDir"), "reviews", "384-home-findings", "screenshots");
        Files.createDirectories(directory);
        int scale = marked.scale;
        int top = (marked.y - 3) * scale;
        // The logical GUI rounds up at odd window sizes, so the last tray row can end past the framebuffer.
        int height = Math.min(22 * scale, marked.image.getHeight() - top);
        BufferedImage crop = marked.image.getSubimage((marked.x - 3) * scale, top, 82 * scale, height);
        ImageIO.write(crop, "png", directory.resolve("384c-hotbar-app-slots.png").toFile());
    }

    public static boolean reviewBackground(GuiGraphicsExtractor graphics, Identifier sprite, int x, int y, int width, int height) {
        if (!drawReviewBackground) return false;
        if (sprite.getPath().equals("hud/hotbar")) {
            graphics.fill(x, y, x + width, y + height, 0xff4b4840);
            for (int slot = 0; slot < 9; slot++) {
                int left = x + 3 + slot * 20;
                graphics.fill(left, y + 3, left + 16, y + 19, 0xff272505);
            }
            return true;
        }
        if (!sprite.getPath().equals("hud/hotbar_selection")) return false;
        int line = 0xffddd8c9;
        graphics.fill(x + 2, y + 2, x + 22, y + 4, line);
        graphics.fill(x + 2, y + 20, x + 22, y + 22, line);
        graphics.fill(x + 2, y + 4, x + 4, y + 20, line);
        graphics.fill(x + 20, y + 4, x + 22, y + 20, line);
        return true;
    }

    private void near(int expected, int actual, String label) {
        for (int shift : new int[]{16, 8, 0}) {
            if (Math.abs(((expected >> shift) & 255) - ((actual >> shift) & 255)) <= 3) continue;
            errors.add("%s expected #%06x, got #%06x".formatted(label, expected, actual));
            return;
        }
    }

    private void require(boolean condition, String label) {
        if (!condition) errors.add(label);
    }

    private static int blend(int base, int top, double alpha) {
        int result = 0;
        for (int shift : new int[]{16, 8, 0}) {
            int channel = (int) Math.round(((base >> shift) & 255) * (1 - alpha) + ((top >> shift) & 255) * alpha);
            result |= channel << shift;
        }
        return result;
    }

    private record Frame(BufferedImage image, int scale, int x, int y) {
        int slot(int index, int dx, int dy) {
            return image.getRGB((x + index * 20 + dx) * scale + scale / 2, (y + dy) * scale + scale / 2) & 0xffffff;
        }
    }
}
